# control_center/routers/library_artist_lyrics.py
# -*- coding: utf-8 -*-
"""Artistbezogene Lyrics-Suche und -Reparatur im Control Center.

Die Suche und das Schreiben werden ausschliesslich an den bestehenden
Library-Repair-Executor delegiert. GeniusClient, LyricsProcessor,
LyricsCache, Sicherheitspruefungen, Backups, Audio-Verifikation und Journal
bleiben damit dieselbe Implementierung wie im CLI-Flow.
"""
from __future__ import annotations

import tempfile
import threading
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from config import Config
from logger import get_module_logger
from services.access_control import AccessLevel
from services.library_repair.journal import RepairJournal
from services.library_repair.lyrics_repairs import (
    LYRICS_ISSUE_CODES,
    apply_lyrics_repairs,
)
from services.library_repair.planner import plan_repairs

from .._library_scan import run_library_scan
from ..dependencies import (
    get_current_user_id,
    require_min_access_level,
    verify_same_origin,
)

router = APIRouter(
    prefix="/api/v1/library/artists",
    tags=["library-artist-lyrics"],
    dependencies=[Depends(require_min_access_level(AccessLevel.ADMIN))],
)
_logger = get_module_logger("control_center.library_artist_lyrics")
_run_lock = threading.Lock()


def _artist_candidates(report: dict, artist: str):
    """Nur Lyrics-Findings des angeforderten Artists zulassen."""
    config = Config()
    root = Path(config.LIBRARY_DIR)
    plan = plan_repairs(report)
    wanted = artist.strip().casefold()
    selected = []
    for candidate in plan.candidates:
        if candidate.issue_code not in LYRICS_ISSUE_CODES or not candidate.path:
            continue
        path_artist = Path(candidate.path).parts[0] if Path(candidate.path).parts else ""
        candidate_artist = (candidate.artist or "").strip().casefold()
        if candidate_artist == wanted or path_artist.strip().casefold() == wanted:
            selected.append(candidate)
    return root, selected


def _outcome_payload(outcome) -> dict:
    return {
        "file": outcome.file,
        "issue_code": outcome.issue_code,
        "status": outcome.status,
        "reason": outcome.reason,
        "before": outcome.before,
        "after": outcome.after,
        "backup": getattr(outcome, "backup_path", None),
    }


def _run_artist_lyrics(artist: str, *, execute: bool, user_id: int | None = None) -> dict:
    if not artist or not artist.strip():
        raise HTTPException(status_code=400, detail="Artist fehlt.")
    if not _run_lock.acquire(blocking=False):
        raise HTTPException(
            status_code=409,
            detail="Eine Lyrics-Suche oder -Reparatur läuft bereits. Bitte warten.",
        )

    try:
        report = run_library_scan(logger=_logger)
        library_root, candidates = _artist_candidates(report, artist)
        if not candidates:
            return {
                "artist": artist,
                "candidate_count": 0,
                "found_count": 0,
                "success_count": 0,
                "skipped_count": 0,
                "failed_count": 0,
                "outcomes": [],
                "message": "Für diesen Artist wurden keine fehlenden oder ungültigen Lyrics gefunden.",
            }

        if execute:
            config = Config()
            journal_path = Path(config.DATA_DIR) / "library_repair_journal.jsonl"
            journal = RepairJournal(journal_path)
            outcomes = apply_lyrics_repairs(
                candidates,
                library_root,
                journal,
                dry_run=False,
                logger=_logger,
            )
            journal.flush()
            _logger.info(
                "Lyrics-Reparatur im Control Center: artist=%r user=%s candidates=%d",
                artist,
                user_id,
                len(candidates),
            )
        else:
            # Preview darf das produktive Repair-Journal nicht veraendern.
            with tempfile.TemporaryDirectory(prefix="cc-lyrics-preview-") as temp_dir:
                journal = RepairJournal(Path(temp_dir) / "preview.jsonl")
                outcomes = apply_lyrics_repairs(
                    candidates,
                    library_root,
                    journal,
                    dry_run=True,
                    logger=_logger,
                )
                journal.flush()

        payloads = [_outcome_payload(item) for item in outcomes]
        found = sum(item["status"] == ("SUCCESS" if execute else "DRY_RUN") for item in payloads)
        skipped = sum(item["status"] == "SKIPPED" for item in payloads)
        failed = sum(item["status"] == "FAILED" for item in payloads)
        return {
            "artist": artist,
            "candidate_count": len(candidates),
            "found_count": found if not execute else 0,
            "success_count": found if execute else 0,
            "skipped_count": skipped,
            "failed_count": failed,
            "outcomes": payloads,
            "message": (
                "Lyrics-Suche abgeschlossen. Es wurde nichts an Mediendateien geändert."
                if not execute
                else "Lyrics-Reparatur abgeschlossen."
            ),
        }
    finally:
        _run_lock.release()


@router.post(
    "/{artist}/lyrics/preview",
    dependencies=[Depends(verify_same_origin)],
)
def preview_artist_lyrics(artist: str):
    """Genius-Suche als Vorschau; keine Mediendatei und kein Produktiv-Journal wird beschrieben."""
    return _run_artist_lyrics(artist, execute=False)


@router.post(
    "/{artist}/lyrics/execute",
    dependencies=[Depends(verify_same_origin)],
)
def execute_artist_lyrics(
    artist: str,
    user_id: int = Depends(get_current_user_id),
):
    """Erneute Suche und explizites verlustfreies Einbetten der Lyrics."""
    return _run_artist_lyrics(artist, execute=True, user_id=user_id)
