# services/library_repair/bpm_service.py
# -*- coding: utf-8 -*-
"""
BPM-Apply-Orchestrierung (Control Center, Music Intelligence -> BPM Analyzer).

Gleiche Bausteine wie album_consistency.py: gemeinsamer Repair-Lock,
serverseitige Validierung, Snapshot, Subprozess (doctor_runner), Journal-
Fenster, Run-Record - keine zweite Repair-Architektur.

Der Client schickt nur Track-ID, gewuenschten Wert und seine Bestaetigungen.
ALLES andere (Pfad, SHA-256 der Analyse, vorhandener Wert, erlaubte Werte,
Bewertung der Analyse) stammt aus dem serverseitigen Scan und Analyse-Cache.

Regeln:
- Sichere Treffer (ACTION_SET) duerfen im Stapel freigegeben werden.
- Unsichere Treffer (ACTION_REVIEW) brauchen je Track `individually_confirmed`
  und einen der angebotenen Kandidaten.
- Ein vorhandener gueltiger Wert (BPM_DISAGREEMENT) braucht
  `individually_confirmed` UND `overwrite_confirmed`, und die Anfrage darf
  dann nur diesen einen Track enthalten (keine Sammelfreigabe).
"""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable, Optional

from config import Config
from services.bpm import scanner
from services.bpm import service as bsvc
from services.bpm import cache as bcache
from services.library_repair import bpm_repairs as bpm
from services.library_repair import doctor_runner
from services.library_repair.repair_service import (
    _changed_files,
    _overall_status,
    _process_error_message,
)
from services.library_repair.run_tracking import (
    KIND_REPAIR,
    STATUS_FAILED,
    STATUS_SKIPPED,
    STATUS_SUCCESS,
    STATUS_UNRESOLVED,
    RepairServiceError,
    acquire_repair_lock,
    append_run_record,
    data_dir,
    journal_path,
    now_iso,
    read_journal_window,
    release_repair_lock,
)

MAX_ITEMS = 500
REFERENCE_SOURCE = "reference_match"
TAG_AUDIT_SOURCE = "tag_audit"
TAG_AUDIT_BULK_SOURCE = "tag_audit_bulk"
TAG_PRECISION_SOURCE = "tag_precision"
_TAG_AUDIT_SOURCES = (TAG_AUDIT_SOURCE, TAG_AUDIT_BULK_SOURCE)
LEVEL = "BPM"

APPLY_NOTE = (
    "Die BPM-Werte wurden geschrieben. Health-Report und Findings bleiben "
    "unveraendert; die Analyse-Ansicht nutzt den aktualisierten Scan-Stand."
)


class BpmApplyError(RepairServiceError):
    """Ungueltige Anfrage (422)."""


class BpmScanChangedError(RepairServiceError):
    """Kein oder ein anderer Scan als bei der Vorschau (409)."""


@dataclass
class ApplyItem:
    track_id: str
    new_bpm: object
    individually_confirmed: bool = False
    overwrite_confirmed: bool = False
    source: Optional[str] = None


@dataclass
class BpmApplyResult:
    repair_id: str
    status: str
    started_at: str
    finished_at: str
    scan_id: str
    dry_run: bool
    requested: int
    rejected: list = field(default_factory=list)
    success: int = 0
    failed: int = 0
    skipped: int = 0
    unresolved: int = 0
    entries: list = field(default_factory=list)
    affected_files: list = field(default_factory=list)
    changed_files: list = field(default_factory=list)
    exit_code: Optional[int] = None
    error_message: Optional[str] = None
    stdout_tail: str = ""
    stderr_tail: str = ""
    note: str = APPLY_NOTE


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_request(items: list) -> None:
    if not items:
        raise BpmApplyError("Keine Tracks ausgewaehlt.")
    if len(items) > MAX_ITEMS:
        raise BpmApplyError(f"Zu viele Tracks in einer Freigabe (max. {MAX_ITEMS}).")
    ids = [i.track_id for i in items]
    if len(set(ids)) != len(ids):
        raise BpmApplyError("Ein Track darf nur einmal in der Freigabe stehen.")
    for i in items:
        if not _is_int(i.new_bpm) or not bpm.BPM_MIN <= i.new_bpm <= bpm.BPM_MAX:
            raise BpmApplyError(
                f"Ungueltiger BPM-Wert {i.new_bpm!r} (erlaubt: ganze Zahl {bpm.BPM_MIN}-{bpm.BPM_MAX})."
            )
    # Ausnahmen: die Sammeluebernahme der klaren Faelle aus der Tag-Pruefung, die Korrektur ungenauer
    # Tags und Werte der Tag-Pruefung, die der Benutzer je Track selbst gewaehlt hat. In allen drei
    # prueft der Server den Wert je Track selbst nach.
    bulk_audit = any(all(i.source == s for i in items) for s in (TAG_AUDIT_BULK_SOURCE, TAG_PRECISION_SOURCE))
    chosen = all(i.source == TAG_AUDIT_SOURCE and i.individually_confirmed for i in items)
    if len(items) > 1 and not (bulk_audit or chosen) and any(i.overwrite_confirmed for i in items):
        raise BpmApplyError(
            "Das Ueberschreiben eines vorhandenen BPM-Werts ist nur einzeln moeglich "
            "(keine Sammelfreigabe)."
        )


def _decision(user: str, scan_id: str, item: ApplyItem, track: dict, row: dict) -> dict:
    a = row["analysis"] or {}
    extra = {"source": item.source} if item.source else {}
    return {
        **extra,
        "user": user, "decided_at": now_iso(), "scan_id": scan_id,
        "individually_confirmed": item.individually_confirmed,
        "overwrite_confirmed": item.overwrite_confirmed,
        "existing_bpm": track.get("existing_bpm"), "existing_state": track["existing_state"],
        "new_bpm": item.new_bpm,
        "analysis": {
            "status": a.get("status"), "raw_bpm": a.get("raw_bpm"),
            "secondary_bpm": a.get("secondary_bpm"), "confidence": a.get("confidence"),
            "candidates": a.get("candidates"), "reason": a.get("reason"),
            "analysed_at": a.get("analysed_at"),
        },
    }


def _live_file_changed(root: Path, track: dict) -> Optional[str]:
    """Fruehe, guenstige TOCTOU-Pruefung gegen den Scan-Stand; die
    massgebliche SHA-256-Pruefung macht der Executor unmittelbar vor dem Schreiben."""
    try:
        st = (root / track["rel"]).stat()
    except OSError:
        return "Datei nicht mehr vorhanden"
    if st.st_size != track["size"] or st.st_mtime_ns != track["mtime_ns"]:
        return "Datei seit dem Scan veraendert - bitte neu scannen"
    return None


def _check_item(item: ApplyItem, row: dict) -> Optional[str]:
    """Grund der Ablehnung oder None. Der Client wird nie als Wahrheit behandelt."""
    if row["cache_state"] != bsvc.CACHE_CURRENT:
        return "Analyse fehlt oder ist veraltet - bitte neu analysieren"
    action = row["action"]
    if action == bpm.ACTION_NONE:
        return "Fuer diesen Track gibt es keinen Vorschlag"
    entry_candidates = row["candidates"]
    if item.new_bpm not in entry_candidates:
        return f"Wert {item.new_bpm} gehoert nicht zu den angebotenen Werten {entry_candidates}"
    if action == bpm.ACTION_SET:
        return None if item.new_bpm == row["proposed_bpm"] else "Wert weicht vom sicheren Vorschlag ab"
    if not item.individually_confirmed:
        return "Unsicheres Ergebnis: Einzelbestaetigung erforderlich"
    if action == bpm.ACTION_OVERRIDE_REVIEW and not item.overwrite_confirmed:
        return "Vorhandener gueltiger Wert: ausdrueckliche Ueberschreib-Bestaetigung erforderlich"
    return None


def _check_reference_item(item: ApplyItem, row: dict, track: dict, cache_entry: Optional[dict], checker) -> Optional[str]:
    """Pruefung fuer Auftraege mit Herkunft `reference_match`. Der Wert muss genau der ganzen BPM der vom Benutzer
    bestaetigten Referenz dieses Tracks entsprechen; der Client wird nie als Wahrheit behandelt. Nur offene Tracks
    (BPM fehlt oder ungueltig) sind zulaessig, ein vorhandener gueltiger Wert wird nie ueberschrieben."""
    if row["cache_state"] != bsvc.CACHE_CURRENT:
        return "Analyse fehlt oder ist veraltet - bitte neu analysieren"
    if row["action"] not in (bpm.ACTION_SET, bpm.ACTION_REVIEW):
        return "Referenz-Schreiben ist nur fuer Tracks ohne gueltigen BPM-Wert moeglich"
    allowed = checker(track, cache_entry)
    if allowed is None:
        return "Keine bestaetigte Referenz-Zuordnung mit passender Uebereinstimmung"
    if item.new_bpm != allowed:
        return f"Wert {item.new_bpm} entspricht nicht der bestaetigten Referenz ({allowed})"
    return None


def _check_tag_audit_item(item: ApplyItem, row: dict, track: dict, cache_entry: Optional[dict], checker) -> Optional[str]:
    """Korrektur eines gueltigen, aber unsicheren Tags aus der Tag-Pruefung. Erlaubt ist nur ein Wert, den
    der Server selbst fuer diesen Track anbietet (Tempoebene oder verwendbare Referenz)."""
    if row["cache_state"] != bsvc.CACHE_CURRENT:
        return "Analyse fehlt oder ist veraltet - bitte neu analysieren"
    bulk = item.source == TAG_AUDIT_BULK_SOURCE
    if not (item.overwrite_confirmed and (bulk or item.individually_confirmed)):
        return "Vorhandener gueltiger Wert: ausdrueckliche Ueberschreib-Bestaetigung erforderlich"
    allowed = checker(track, cache_entry, bulk)
    if item.new_bpm not in allowed:
        return f"Wert {item.new_bpm} gehoert nicht zu den angebotenen Werten {allowed}"
    return None


def _check_precision_item(item: ApplyItem, row: dict, track: dict, cache_entry: Optional[dict], checker) -> Optional[str]:
    """Korrektur eines ungenauen gueltigen Tags. Erlaubt ist nur der Wert, den die Feinmessung jetzt
    fuer diesen Track auf derselben Tempoebene ergibt."""
    if row["cache_state"] != bsvc.CACHE_CURRENT:
        return "Analyse fehlt oder ist veraltet - bitte neu analysieren"
    if not item.overwrite_confirmed:
        return "Vorhandener gueltiger Wert: ausdrueckliche Ueberschreib-Bestaetigung erforderlich"
    allowed = checker(track, cache_entry)
    if allowed is None:
        return "Fuer diesen Tag gibt es keine Korrektur (mehr)"
    return None if item.new_bpm == allowed else f"Wert {item.new_bpm} entspricht nicht der Feinmessung ({allowed})"


def _refresh_cache_after_write(cache: dict, root: Path, changed: list, accepted: list) -> None:
    """Stellt die Analyse-Eintraege geschriebener Tracks auf die neue Datei um,
    damit sie nach dem eigenen Schreiben nicht als veraltet erscheinen. Ein
    Fehler hier darf den (bereits abgeschlossenen) Apply nie beeintraechtigen."""
    analysed = {a["rel"]: a["analysis_sha256"] for a in accepted}
    touched = False
    for rel in changed:
        if rel not in analysed:
            continue
        fresh = bcache.refreshed_after_write(cache.get(rel), root / rel, analysed_sha256=analysed[rel])
        if fresh is not None:
            cache[rel] = fresh
            touched = True
    if touched:
        try:
            bcache.save_cache(bsvc.cache_path(), cache)
        except OSError:
            pass


async def _write_accepted(
    accepted: list, rejected: list, *, requested: int, scan: dict, root: Path, cache: dict,
    repair_id: str, started_at: str, triggered_by: str, timeout: Optional[float], dry_run: bool,
    runner: Callable[..., Awaitable], extra_record: Optional[dict] = None,
) -> BpmApplyResult:
    """Fuehrt bereits validierte Auftraege aus: Snapshot, Subprozess, Journal-Fenster, Scan- und
    Cache-Nachfuehrung, Run-Record. Der Aufrufer haelt den Repair-Lock."""
    snapshot_path: Optional[Path] = None
    try:
        entries: list = []
        repair_result = doctor_runner.DoctorRepairResult(exit_code=0)
        if accepted:
            fd, name = tempfile.mkstemp(prefix="bpm_apply_snapshot_", suffix=".json", dir=str(data_dir()))
            snapshot_path = Path(name)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"items": accepted}, f, ensure_ascii=False)
            jpath = journal_path()
            before = jpath.stat().st_size if jpath.exists() else 0
            kw = {} if timeout is None else {"timeout": timeout}
            repair_result = await runner(snapshot_path, library_root=root, dry_run=dry_run, **kw)
            after = jpath.stat().st_size if jpath.exists() else before
            entries = read_journal_window(before, after)

        status_counts = dict(Counter(e.get("status") for e in entries))
        changed = _changed_files(entries)
        if changed and not dry_run:
            scanner.save_scan(bsvc.scan_path(), scanner.refresh_tracks(scan, root, changed))
            _refresh_cache_after_write(cache, root, changed, accepted)
        error_message = _process_error_message(repair_result, entries)
        overall = _overall_status(
            status_counts, exit_code=repair_result.exit_code,
            timed_out=repair_result.timed_out, error_message=error_message,
        )
        finished_at = now_iso()
        affected = sorted({e.get("file") for e in entries if e.get("file")})
        if accepted:
            append_run_record({
                "repair_id": repair_id, "started_at": started_at, "finished_at": finished_at,
                "triggered_by": triggered_by, "level": LEVEL, "kind": KIND_REPAIR,
                "exit_code": repair_result.exit_code, "status": overall,
                "finding_ids": [], "resolved_finding_ids": [],
                "issue_codes": sorted({a["issue_code"] for a in accepted}),
                "status_counts": status_counts, "affected_files": affected,
                "changed_files": changed, "dry_run": dry_run, "rejected": len(rejected),
                **(extra_record or {}),
            })
        return BpmApplyResult(
            repair_id=repair_id, status=overall, started_at=started_at, finished_at=finished_at,
            scan_id=scan["scan_id"], dry_run=dry_run, requested=requested, rejected=rejected,
            success=status_counts.get(STATUS_SUCCESS, 0), failed=status_counts.get(STATUS_FAILED, 0),
            skipped=status_counts.get(STATUS_SKIPPED, 0) + len(rejected),
            unresolved=status_counts.get(STATUS_UNRESOLVED, 0), entries=entries,
            affected_files=affected, changed_files=changed, exit_code=repair_result.exit_code,
            error_message=error_message, stdout_tail=repair_result.stdout_tail,
            stderr_tail=repair_result.stderr_tail,
        )
    finally:
        if snapshot_path is not None:
            snapshot_path.unlink(missing_ok=True)


async def execute_bpm_apply(
    *,
    scan_id: str,
    items: list,
    triggered_by: str,
    library_root: Optional[Path] = None,
    timeout: Optional[float] = None,
    dry_run: bool = False,
    runner: Optional[Callable[..., Awaitable]] = None,
) -> BpmApplyResult:
    validate_request(items)
    runner = runner or doctor_runner.run_bpm_repair
    acquire_repair_lock()
    try:
        started_at, repair_id = now_iso(), str(uuid.uuid4())
        scan = scanner.load_scan(bsvc.scan_path())
        if scan is None or scan.get("scan_id") != scan_id:
            raise BpmScanChangedError(
                "Der Library-Scan hat sich seit der Vorschau geaendert. Bitte Vorschau neu laden."
            )
        root = Path(library_root or scan.get("library_root") or Config.LIBRARY_DIR)
        cache = bcache.load_cache(bsvc.cache_path())
        by_id = {t["id"]: t for t in scan["tracks"]}

        accepted, rejected = [], []
        reference_checker = audit_checker = precision_checker = None
        for item in items:
            track = by_id.get(item.track_id)
            if track is None:
                rejected.append({"track_id": item.track_id, "rel": None, "reason": "Track nicht im Scan"})
                continue
            # library_root: Freigabe nur mit per SHA-256 bestaetigter Analyse
            row = bsvc.build_row(track, cache.get(track["rel"]), root)
            if item.source == REFERENCE_SOURCE:
                if reference_checker is None:
                    from services.bpm import reference_service as rsvc

                    reference_checker = rsvc.reference_write_checker()
                reason = _live_file_changed(root, track) or _check_reference_item(
                    item, row, track, cache.get(track["rel"]), reference_checker)
            elif item.source in _TAG_AUDIT_SOURCES:
                if audit_checker is None:
                    from services.bpm import tag_audit

                    audit_checker = tag_audit.correction_checker()
                reason = _live_file_changed(root, track) or _check_tag_audit_item(
                    item, row, track, cache.get(track["rel"]), audit_checker)
            elif item.source == TAG_PRECISION_SOURCE:
                if precision_checker is None:
                    from services.bpm import tag_precision

                    precision_checker = tag_precision.correction_checker()
                reason = _live_file_changed(root, track) or _check_precision_item(
                    item, row, track, cache.get(track["rel"]), precision_checker)
            else:
                reason = _live_file_changed(root, track) or _check_item(item, row)
            if reason:
                rejected.append({"track_id": item.track_id, "rel": track["rel"], "reason": reason})
                continue
            # Der Executor ueberschreibt nur mit Abweichungs-Code und Bestaetigung.
            audit_item = item.source in (*_TAG_AUDIT_SOURCES, TAG_PRECISION_SOURCE)
            accepted.append({
                "rel": track["rel"], "analysis_sha256": row["analysis"]["sha256"],
                "expected_existing": {"state": track["existing_state"], "value": track.get("existing_bpm")},
                "new_bpm": item.new_bpm,
                "issue_code": bpm.CODE_DISAGREEMENT if audit_item else row["issue_code"],
                "overwrite_confirmed": bool(item.overwrite_confirmed
                                            and (audit_item or row["action"] == bpm.ACTION_OVERRIDE_REVIEW)),
                "decision": _decision(triggered_by, scan_id, item, track, row),
            })

        return await _write_accepted(
            accepted, rejected, requested=len(items), scan=scan, root=root, cache=cache,
            repair_id=repair_id, started_at=started_at, triggered_by=triggered_by,
            timeout=timeout, dry_run=dry_run, runner=runner,
        )
    finally:
        release_repair_lock()
