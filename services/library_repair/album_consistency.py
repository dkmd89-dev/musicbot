# services/library_repair/album_consistency.py
# -*- coding: utf-8 -*-
"""
Album-Konsistenz (Control Center, Health-Reiter "Album-Konsistenz").

Zwei getrennte, benutzergefuehrte Reparaturen pro Album:

- ALBUM_COVER_INCONSISTENT: vereinheitlicht die Cover eines Albums mit dem
  bestehenden Executor apply_album_cover_unify() (kein zweiter Cover-Writer).
- ALBUM_RELEASE_ID_INCONSISTENT: setzt auf allen Tracks eines Albums die vom
  Benutzer gewaehlte, bereits im Album vorhandene MusicBrainz Release-ID
  (Executor apply_release_id_unify()). Es gibt keine automatische Auswahl.

Wie bei der Cover- und Metadaten-Reparatur arbeitet alles auf dem
GESPEICHERTEN Health-Report (kein Health-Scan vor oder nach dem Lauf, die
Findings-Registry wird nur gelesen). Die Vorschau (build_*_preview) ist
read-only; die Ausfuehrung (execute_*) validiert ALLES serverseitig: Report-
Zeitpunkt, Album-Zuordnung, Release-ID gegen die im Album gefundenen IDs und
den Dateistand gegen den Stand der Vorschau. Geschrieben wird im Subprozess
(doctor_runner.run_album_consistency_repair()).
"""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from config import Config
from services.library_health.findings import generate_finding_id
from services.library_repair import cover_repairs
from services.library_repair.doctor_runner import run_album_consistency_repair
from services.library_repair.executor import safety_check
from services.library_repair.external_metadata import _MBID_RE
from services.library_repair.repair_service import (
    CoverReportChangedError,
    _changed_files,
    _drop_non_open_in_registry,
    _open_issues,
    _overall_status,
    _process_error_message,
    _title_from_filename,
    load_stored_report,
    stored_report_scanned_at,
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

COVER_CODE = "ALBUM_COVER_INCONSISTENT"
RELEASE_CODE = "ALBUM_RELEASE_ID_INCONSISTENT"
ALBUM_CONSISTENCY_CODES = frozenset({COVER_CODE, RELEASE_CODE})

ALBUM_CONSISTENCY_NOTE = (
    "Die Album-Reparatur wurde ausgeführt. Der gespeicherte Health-Report und "
    "die Findings werden erst beim nächsten manuell gestarteten Health-Scan "
    "aktualisiert."
)


class AlbumNotFoundError(RepairServiceError):
    """Kein offenes Finding dieses Typs für die übermittelte Album-Kennung."""


class InvalidReleaseIdError(RepairServiceError):
    """Release-ID ist ungültig oder gehört nicht zu den im Album gefundenen IDs."""


class AlbumPreviewChangedError(RepairServiceError):
    """Die Dateien des Albums entsprechen nicht mehr dem Stand der Vorschau."""


def _norm(value) -> str:
    return str(value).strip().lower() if value else ""


def _library_root(library_root: Optional[Path]) -> Path:
    return Path(library_root) if library_root is not None else Path(Config.LIBRARY_DIR)


# ─────────────────────────────────────────────────────────────────────────
# Report-Auswertung (read-only)
# ─────────────────────────────────────────────────────────────────────────


def filter_open_album_issues(report: dict, code: str) -> list[dict]:
    """Offene Album-Issues dieses Codes: Report-Status OPEN und (falls
    bekannt) in der aktuellen Findings-Registry noch OPEN."""
    if code not in ALBUM_CONSISTENCY_CODES:
        raise RepairServiceError(f"Ungültiger Album-Konsistenz-Code: {code!r}")
    issues = [i for i in _open_issues(report) if i.get("issue_code") == code]
    return _drop_non_open_in_registry(issues) if issues else []


def album_id_for(issue: dict) -> str:
    """Stabile, eindeutige Kennung des Albums (Finding-ID aus Code, Artist-
    und Album-Ordner)."""
    return generate_finding_id(issue)


def _find_album_issue(report: dict, code: str, album_id: str) -> dict:
    for issue in filter_open_album_issues(report, code):
        if album_id_for(issue) == album_id:
            return issue
    raise AlbumNotFoundError(
        "Für dieses Album gibt es im gespeicherten Report kein offenes Finding. "
        "Bitte die Vorschau aktualisieren."
    )


def _files_by_path(report: dict) -> dict[str, dict]:
    return {f["relative_path"]: f for f in report.get("files") or [] if f.get("relative_path")}


def _track_meta(rel: str, files: dict[str, dict]) -> dict:
    f = files.get(rel) or {}
    return {
        "path": rel,
        "title": f.get("title") or _title_from_filename(f.get("filename") or rel),
        "track_number": f.get("track_number"),
    }


def _sorted_tracks(issue: dict, files: dict[str, dict]) -> list[dict]:
    rows = [_track_meta(rel, files) for rel in sorted(set(issue.get("related_files") or []))]
    rows.sort(key=lambda r: (r["track_number"] is None, r["track_number"] or 0, r["path"]))
    return rows


def _album_head(issue: dict) -> dict:
    return {
        "album_id": album_id_for(issue),
        "artist": issue.get("artist"),
        "album": issue.get("album"),
    }


# ─────────────────────────────────────────────────────────────────────────
# Vorschau: Release-ID (nur Report-Daten)
# ─────────────────────────────────────────────────────────────────────────


def build_release_preview(report: dict) -> list[dict]:
    """Je Album: Tracks mit aktueller Release-ID, Gruppierung nach ID mit
    Anzahl. Keine Vorauswahl und keine Mehrheitsentscheidung — die Gruppen
    sind nur nach ID sortiert."""
    files = _files_by_path(report)
    out = []
    for issue in filter_open_album_issues(report, RELEASE_CODE):
        tracks = _sorted_tracks(issue, files)
        groups: dict[str, dict] = {}
        for t in tracks:
            rid = (files.get(t["path"]) or {}).get("mb_release_id")
            t["release_id"] = str(rid).strip() if _norm(rid) else None
            if t["release_id"]:
                g = groups.setdefault(
                    _norm(rid), {"release_id": t["release_id"], "count": 0, "tracks": []}
                )
                g["count"] += 1
                g["tracks"].append(t["path"])
        out.append({
            **_album_head(issue),
            "tracks": tracks,
            "groups": sorted(groups.values(), key=lambda g: g["release_id"].lower()),
            "tracks_without_id": sum(1 for t in tracks if not t["release_id"]),
        })
    return sorted(out, key=lambda a: (a["artist"] or "", a["album"] or ""))


# ─────────────────────────────────────────────────────────────────────────
# Vorschau: Cover (liest die Cover-Maße read-only von den Dateien)
# ─────────────────────────────────────────────────────────────────────────


def _default_artwork_reader(path: Path) -> dict:
    from services.library_health.tag_reader import read_artwork

    a = read_artwork(path)
    return {
        "present": a.present,
        "decodable": a.state.value == "PRESENT",
        "w": a.width,
        "h": a.height,
        "sha256": a.sha256,
    }


def _read_album_covers(
    issue: dict, root: Path, reader: Callable[[Path], dict],
) -> list[dict]:
    arts = []
    for rel in sorted(set(issue.get("related_files") or [])):
        p = root / rel
        if safety_check(p, root):
            arts.append({"rel": rel, "present": False, "decodable": False})
            continue
        try:
            arts.append({"rel": rel, **reader(p)})
        except Exception:  # noqa: BLE001
            arts.append({"rel": rel, "present": False, "decodable": False})
    return arts


def _cover_label(a: dict) -> str:
    return f"{a['w']}x{a['h']}" if a.get("present") and a.get("w") else "fehlt"


def build_cover_preview(
    report: dict, *, library_root: Optional[Path] = None,
    artwork_reader: Optional[Callable[[Path], dict]] = None,
) -> list[dict]:
    """Je Album: erkannte Cover-Unterschiede, das vom Executor gewählte
    gemeinsame Cover (größtes quadratisches, dekodierbares Cover im Album)
    und je Track, ob er angepasst würde. Nur Lesezugriffe auf die Dateien,
    kein Scan."""
    root = _library_root(library_root)
    reader = artwork_reader or _default_artwork_reader
    files = _files_by_path(report)
    out = []
    for issue in filter_open_album_issues(report, COVER_CODE):
        arts = _read_album_covers(issue, root, reader)
        best_idx = cover_repairs.pick_album_cover(arts)
        best = arts[best_idx] if best_idx is not None else None
        by_rel = {a["rel"]: a for a in arts}
        tracks = _sorted_tracks(issue, files)
        for t in tracks:
            a = by_rel[t["path"]]
            t["cover"] = _cover_label(a)
            t["sha256"] = a.get("sha256")
            if best is None:
                t["action"], t["reason"] = "SKIP", "kein brauchbares Cover im Album"
            elif a["rel"] == best["rel"]:
                t["action"], t["reason"] = "KEEP", "Zielcover des Albums"
            elif a.get("present") and not a.get("decodable"):
                t["action"], t["reason"] = "SKIP", "Track-Cover nicht dekodierbar — manuell"
            else:
                act, why = cover_repairs.should_unify_track(
                    a, {"w": best.get("w"), "h": best.get("h"), "sha256": best.get("sha256")},
                )
                t["action"] = "UNIFY" if act == cover_repairs.REPLACE else "SKIP"
                t["reason"] = why
        changes = sum(1 for t in tracks if t["action"] == "UNIFY")
        out.append({
            **_album_head(issue),
            "dimensions": (issue.get("details") or {}).get("dimensions") or [],
            "tracks": tracks,
            "target": None if best is None else {
                "path": best["rel"], "width": best["w"], "height": best["h"],
                "sha256": best["sha256"],
            },
            "tracks_to_change": changes,
            "can_execute": best is not None and changes > 0,
        })
    return sorted(out, key=lambda a: (a["artist"] or "", a["album"] or ""))


# ─────────────────────────────────────────────────────────────────────────
# Ausführung
# ─────────────────────────────────────────────────────────────────────────


@dataclass
class AlbumRepairResult:
    repair_id: str
    status: str  # SUCCESS | UNRESOLVED | FAILED | SKIPPED
    started_at: str
    finished_at: str
    issue_code: str
    album_id: str
    artist: Optional[str] = None
    album: Optional[str] = None
    release_id: Optional[str] = None
    candidates_total: int = 0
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
    note: str = ALBUM_CONSISTENCY_NOTE


def validate_release_id_format(release_id: Optional[str]) -> str:
    rid = (release_id or "").strip()
    if not _MBID_RE.match(rid):
        raise InvalidReleaseIdError("Ungültige MusicBrainz Release-ID.")
    return rid


def _check_release_choice(issue: dict, report: dict, release_id: str) -> None:
    """Die gewählte ID muss bei einem Track DIESES Albums im Report stehen."""
    files = _files_by_path(report)
    known = {
        _norm((files.get(rel) or {}).get("mb_release_id"))
        for rel in issue.get("related_files") or []
    } - {""}
    if _norm(release_id) not in known:
        raise InvalidReleaseIdError(
            "Die Release-ID gehört nicht zu den im Album gefundenen IDs."
        )


def _check_files_unchanged_release(issue: dict, report: dict, root: Path) -> None:
    """Live gelesene Release-IDs müssen dem Report (= Vorschau) entsprechen."""
    from services.library_health.tag_reader import read_tags

    files = _files_by_path(report)
    for rel in sorted(set(issue.get("related_files") or [])):
        try:
            live = read_tags(root / rel).mb_release_id
        except Exception as e:  # noqa: BLE001
            raise AlbumPreviewChangedError(f"Datei nicht lesbar: {rel} ({e!r})") from e
        if _norm(live) != _norm((files.get(rel) or {}).get("mb_release_id")):
            raise AlbumPreviewChangedError(
                "Eine Datei des Albums wurde seit der Vorschau verändert. "
                "Bitte die Vorschau aktualisieren."
            )


def _check_cover_target(
    issue: dict, root: Path, target_sha256: str,
    reader: Optional[Callable[[Path], dict]] = None,
) -> None:
    arts = _read_album_covers(issue, root, reader or _default_artwork_reader)
    idx = cover_repairs.pick_album_cover(arts)
    if idx is None or not target_sha256 or arts[idx].get("sha256") != target_sha256:
        raise AlbumPreviewChangedError(
            "Das gemeinsame Cover des Albums entspricht nicht mehr der Vorschau. "
            "Bitte die Vorschau aktualisieren."
        )


async def _run_album_repair(
    *, report: dict, issue: dict, code: str, release_id: Optional[str],
    triggered_by: str, timeout: Optional[float], started_at: str, repair_id: str,
) -> AlbumRepairResult:
    """Snapshot (nur dieses Album) → Subprozess → Journal-Fenster → Run-Record."""
    album_id = album_id_for(issue)
    related = set(issue.get("related_files") or [])
    snapshot = dict(report)
    snapshot["issues"] = [issue]
    snapshot["files"] = [f for f in report.get("files") or [] if f.get("relative_path") in related]

    snapshot_path: Optional[Path] = None
    try:
        fd, tmp_name = tempfile.mkstemp(
            prefix="album_consistency_report_", suffix=".json", dir=str(data_dir()),
        )
        snapshot_path = Path(tmp_name)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, ensure_ascii=False)

        jpath = journal_path()
        offset_before = jpath.stat().st_size if jpath.exists() else 0
        run_kwargs = {} if timeout is None else {"timeout": timeout}
        repair_result = await run_album_consistency_repair(
            snapshot_path, code, release_id, **run_kwargs,
        )
        offset_after = jpath.stat().st_size if jpath.exists() else offset_before
        entries = read_journal_window(offset_before, offset_after)
    finally:
        if snapshot_path is not None:
            snapshot_path.unlink(missing_ok=True)

    status_counts = dict(Counter(e.get("status") for e in entries))
    finished_at = now_iso()
    affected = sorted({e.get("file") for e in entries if e.get("file")})
    changed = _changed_files(entries)
    error_message = _process_error_message(repair_result, entries)
    overall = _overall_status(
        status_counts, exit_code=repair_result.exit_code,
        timed_out=repair_result.timed_out, error_message=error_message,
    )
    append_run_record({
        "repair_id": repair_id, "started_at": started_at, "finished_at": finished_at,
        "triggered_by": triggered_by, "level": "ALBUM_CONSISTENCY", "kind": KIND_REPAIR,
        "exit_code": repair_result.exit_code, "status": overall,
        "finding_ids": [album_id], "resolved_finding_ids": [],
        "issue_codes": [code], "status_counts": status_counts,
        "affected_files": affected, "changed_files": changed,
    })
    return AlbumRepairResult(
        repair_id=repair_id, status=overall, started_at=started_at,
        finished_at=finished_at, issue_code=code, album_id=album_id,
        artist=issue.get("artist"), album=issue.get("album"), release_id=release_id,
        candidates_total=len(related),
        success=status_counts.get(STATUS_SUCCESS, 0),
        failed=status_counts.get(STATUS_FAILED, 0),
        skipped=status_counts.get(STATUS_SKIPPED, 0),
        unresolved=status_counts.get(STATUS_UNRESOLVED, 0),
        entries=entries, affected_files=affected, changed_files=changed,
        exit_code=repair_result.exit_code, error_message=error_message,
        stdout_tail=repair_result.stdout_tail, stderr_tail=repair_result.stderr_tail,
    )


def _load_checked_report(report_scanned_at: str) -> dict:
    report = load_stored_report()
    if report_scanned_at != stored_report_scanned_at(report):
        raise CoverReportChangedError(
            "Der gespeicherte Report hat sich seit der Vorschau geändert. "
            "Bitte die Vorschau aktualisieren."
        )
    return report


async def execute_album_cover_unify(
    *, report_scanned_at: str, album_id: str, target_sha256: str, triggered_by: str,
    timeout: Optional[float] = None, library_root: Optional[Path] = None,
    artwork_reader: Optional[Callable[[Path], dict]] = None,
) -> AlbumRepairResult:
    """Vereinheitlicht die Cover EINES Albums (nur ALBUM_COVER_INCONSISTENT).
    Lock → Report + Zeitstempel prüfen → Album/Zielcover gegen die Vorschau
    prüfen → Subprozess mit apply_album_cover_unify(). Kein Health-Scan."""
    acquire_repair_lock()
    try:
        started_at, repair_id = now_iso(), str(uuid.uuid4())
        report = _load_checked_report(report_scanned_at)
        issue = _find_album_issue(report, COVER_CODE, album_id)
        _check_cover_target(issue, _library_root(library_root), target_sha256, artwork_reader)
        return await _run_album_repair(
            report=report, issue=issue, code=COVER_CODE, release_id=None,
            triggered_by=triggered_by, timeout=timeout,
            started_at=started_at, repair_id=repair_id,
        )
    finally:
        release_repair_lock()


async def execute_release_id_unify(
    *, report_scanned_at: str, album_id: str, release_id: str, triggered_by: str,
    timeout: Optional[float] = None, library_root: Optional[Path] = None,
) -> AlbumRepairResult:
    """Setzt die gewählte, im Album vorhandene Release-ID auf allen Tracks
    EINES Albums (nur ALBUM_RELEASE_ID_INCONSISTENT). Lock → Report +
    Zeitstempel prüfen → ID gegen die Album-IDs prüfen → Dateistand gegen
    die Vorschau prüfen → Subprozess mit apply_release_id_unify()."""
    rid = validate_release_id_format(release_id)
    acquire_repair_lock()
    try:
        started_at, repair_id = now_iso(), str(uuid.uuid4())
        report = _load_checked_report(report_scanned_at)
        issue = _find_album_issue(report, RELEASE_CODE, album_id)
        _check_release_choice(issue, report, rid)
        _check_files_unchanged_release(issue, report, _library_root(library_root))
        return await _run_album_repair(
            report=report, issue=issue, code=RELEASE_CODE, release_id=rid,
            triggered_by=triggered_by, timeout=timeout,
            started_at=started_at, repair_id=repair_id,
        )
    finally:
        release_repair_lock()
