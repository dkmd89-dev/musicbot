# services/library_repair/bpm_undo.py
# -*- coding: utf-8 -*-
"""
BPM-Schreiblaeufe: Vorher/Nachher je Track und Rueckgaengig.

Quelle ist das vorhandene Repair-Journal; es gibt keinen zweiten Speicher. Ein
Lauf (Run-Record) und seine Journal-Eintraege gehoeren ueber das Zeitfenster
des Laufs zusammen: der gemeinsame Repair-Lock schliesst parallele Laeufe aus.

Rueckgaengig ist selbst ein normaler Schreiblauf (bpm_service._write_accepted,
bpm_executor mit `undo`): gleicher Lock, Backup, Verifikation, Journal. Je Track
gilt er nur, wenn
- der Lauf den Track erfolgreich geschrieben hat,
- seither kein weiterer BPM-Schreibvorgang protokolliert ist,
- der Tag noch genau den damals geschriebenen Wert traegt,
- der fruehere Zustand bekannt ist (Wert oder fehlendes Atom).
Alles andere bleibt unangetastet und wird mit Grund gemeldet.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Awaitable, Callable, Optional

from config import Config
from services.bpm import cache as bcache
from services.bpm import scanner
from services.bpm import service as bsvc
from services.library_repair import bpm_executor
from services.library_repair import bpm_repairs as bpm
from services.library_repair import bpm_service as svc
from services.library_repair import doctor_runner
from services.library_repair.executor import _sha256
from services.library_repair.run_tracking import (
    STATUS_SUCCESS,
    acquire_repair_lock,
    journal_path,
    load_repair_history,
    now_iso,
    release_repair_lock,
)

UNDO_SOURCE = "undo"


class BpmRunNotFoundError(svc.BpmApplyError):
    """Kein BPM-Schreiblauf mit dieser ID (404)."""


def _time(value) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _journal_entries(path: Optional[Path] = None) -> list:
    """Alle echten BPM-Schreibversuche in Reihenfolge; Unlesbares und Probelaeufe entfallen."""
    entries = []
    try:
        with open(path or journal_path(), encoding="utf-8") as fh:
            for line in fh:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if (isinstance(entry, dict) and entry.get("action") == bpm_executor.ACTION
                        and entry.get("file") and not entry.get("dry_run")):
                    entries.append(entry)
    except OSError:
        return []
    return entries


def _decision(entry: dict) -> dict:
    decision = (entry.get("after") or {}).get("decision")
    return decision if isinstance(decision, dict) else {}


def find_run(repair_id: str) -> dict:
    for run in load_repair_history():
        if run.get("repair_id") == repair_id and run.get("level") == svc.LEVEL:
            return run
    raise BpmRunNotFoundError("Dieser BPM-Schreiblauf wurde nicht gefunden.")


def _undo_blocker(entry: dict, newest: Optional[dict], track: Optional[dict], repair_id: str) -> Optional[str]:
    """Grund, warum der Eintrag nicht rueckgaengig gemacht werden kann, oder None."""
    if entry.get("status") != STATUS_SUCCESS:
        return "In diesem Lauf nicht geschrieben"
    if _decision(entry).get("source") == UNDO_SOURCE:
        return "Dieser Lauf hat selbst etwas rückgängig gemacht"
    if newest is not entry:
        later = _decision(newest or {})
        if later.get("source") == UNDO_SOURCE and later.get("undo_of") == repair_id:
            return "Bereits rückgängig gemacht"
        return "Später erneut geschrieben"
    before = entry.get("before") or {}
    known = before.get("state") == bpm.EXISTING_MISSING or (
        before.get("state") == bpm.EXISTING_VALID and before.get("bpm") is not None)
    if not known:
        return "Der frühere Wert war ungültig und ist nicht protokolliert"
    if track is None:
        return "Datei nicht im aktuellen Scan (verschoben oder gelöscht)"
    if track["existing_state"] != bpm.EXISTING_VALID or track.get("existing_bpm") != (entry.get("after") or {}).get("bpm"):
        return "Der Tag wurde inzwischen anders gesetzt"
    return None


def _run_rows(run: dict, scan: Optional[dict]) -> list:
    """Je Journal-Eintrag des Laufs eine Zeile, mit dem Eintrag selbst unter `entry`."""
    start, end = _time(run.get("started_at")), _time(run.get("finished_at"))
    if start is None or end is None:
        return []
    entries = _journal_entries()
    newest = {e["file"]: e for e in entries if e.get("status") == STATUS_SUCCESS}
    tracks = {t["rel"]: t for t in (scan or {}).get("tracks", [])}
    rows = []
    for entry in entries:
        at = _time(entry.get("timestamp"))
        if at is None or not start <= at <= end:
            continue
        rel, track = entry["file"], tracks.get(entry["file"])
        before, after = entry.get("before") or {}, entry.get("after") or {}
        blocker = _undo_blocker(entry, newest.get(rel), track, run["repair_id"])
        rows.append({
            "track_id": scanner.track_id_for(rel), "rel": rel,
            **{k: (track or {}).get(k) for k in ("artist", "title", "album")},
            "status": entry.get("status") or "", "error": entry.get("error"),
            "before_bpm": before.get("bpm"), "before_state": before.get("state"),
            "after_bpm": after.get("bpm"), "source": _decision(entry).get("source"),
            "undoable": blocker is None, "undo_blocker": blocker, "entry": entry,
        })
    return rows


def build_run_detail(repair_id: str, scan: Optional[dict]) -> dict:
    """Nur lesend: ein Lauf mit seinen Tracks. Unbekannte ID -> BpmRunNotFoundError."""
    run = find_run(repair_id)
    rows = [{k: v for k, v in r.items() if k != "entry"} for r in _run_rows(run, scan)]
    return {"run": run, "scan_id": (scan or {}).get("scan_id"), "tracks": rows}


def validate_undo(track_ids: list) -> None:
    if not track_ids:
        raise svc.BpmApplyError("Keine Tracks ausgewaehlt.")
    if len(track_ids) > svc.MAX_ITEMS:
        raise svc.BpmApplyError(f"Zu viele Tracks in einem Durchgang (max. {svc.MAX_ITEMS}).")
    if len(set(track_ids)) != len(track_ids):
        raise svc.BpmApplyError("Ein Track darf nur einmal vorkommen.")


def _plan(run: dict, track_ids: list, scan: dict, root: Path, triggered_by: str) -> tuple:
    """Berechnet die Auftraege aus Journal und Scan. Der Client nennt nur Track-IDs, nie Werte."""
    rows = {r["track_id"]: r for r in _run_rows(run, scan)}
    tracks = {t["id"]: t for t in scan["tracks"]}
    accepted, rejected = [], []
    for track_id in track_ids:
        row = rows.get(track_id)
        reason = "Track gehört nicht zu diesem Lauf" if row is None else row["undo_blocker"]
        reason = reason or svc._live_file_changed(root, tracks[track_id])
        digest = None
        if not reason:
            try:
                digest = _sha256(root / row["rel"])
            except OSError:
                reason = "Datei nicht lesbar"
        if reason:
            rejected.append({"track_id": track_id, "rel": row and row["rel"], "reason": reason})
            continue
        accepted.append({
            "rel": row["rel"], "analysis_sha256": digest,
            "expected_existing": {"state": bpm.EXISTING_VALID, "value": row["after_bpm"]},
            "new_bpm": row["before_bpm"], "issue_code": row["entry"]["issue_code"],
            "overwrite_confirmed": True, "undo": True,
            "decision": {
                "source": UNDO_SOURCE, "undo_of": run["repair_id"], "user": triggered_by,
                "decided_at": now_iso(), "scan_id": scan["scan_id"],
                "existing_bpm": row["after_bpm"], "new_bpm": row["before_bpm"],
            },
        })
    return accepted, rejected


async def execute_bpm_undo(
    *,
    repair_id: str,
    track_ids: list,
    scan_id: str,
    triggered_by: str,
    library_root: Optional[Path] = None,
    timeout: Optional[float] = None,
    runner: Optional[Callable[..., Awaitable]] = None,
) -> svc.BpmApplyResult:
    validate_undo(track_ids)
    runner = runner or doctor_runner.run_bpm_repair
    acquire_repair_lock()
    try:
        started_at, new_id = now_iso(), str(uuid.uuid4())
        run = find_run(repair_id)
        scan = scanner.load_scan(bsvc.scan_path())
        if scan is None or scan.get("scan_id") != scan_id:
            raise svc.BpmScanChangedError("Der Library-Scan hat sich geaendert. Bitte den Verlauf neu laden.")
        root = Path(library_root or scan.get("library_root") or Config.LIBRARY_DIR)
        # SHA-256 ueber viele Dateien: nicht im Event-Loop.
        accepted, rejected = await asyncio.to_thread(_plan, run, track_ids, scan, root, triggered_by)
        return await svc._write_accepted(
            accepted, rejected, requested=len(track_ids), scan=scan, root=root,
            cache=bcache.load_cache(bsvc.cache_path()), repair_id=new_id, started_at=started_at,
            triggered_by=triggered_by, timeout=timeout, dry_run=False, runner=runner,
            extra_record={"undo_of": repair_id},
        )
    finally:
        release_repair_lock()
