# services/library_repair/lyrics_repairs.py
# -*- coding: utf-8 -*-
"""Verlustfreie Lyrics-Reparatur fuer M4A/MP4 via bestehendem Genius-Stack.

Die Funktion schreibt ausschliesslich das MP4-Atom ©lyr. Alle anderen
Metadaten und die Audio-Essenz werden vor dem atomaren Austausch verifiziert.
"""

from __future__ import annotations

import asyncio
import hashlib
import shutil
import time
from pathlib import Path
from typing import Optional

from mutagen.mp4 import MP4

from services.clients.genius_client import GeniusClient
from services.library_health.tag_reader import read_tags
from services.metadata.lyrics_processor import LyricsProcessor
from services.library_repair.executor import (
    ExecOutcome,
    _audio_essence_md5,
    _je_named,
    safety_check,
)
from services.library_repair.journal import RepairJournal
from services.library_repair.models import RepairCandidate

LYRICS_ISSUE_CODES = frozenset({
    "LYRICS_MISSING",
    "LYRICS_EMPTY",
    "LYRICS_INVALID",
})
_SUPPORTED = frozenset({".m4a", ".mp4", ".m4v"})


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _fallback_artists(tags) -> list[str]:
    """Liefert Feature-Artists aus dem bereits vorhandenen Freeform-Tag."""
    out: list[str] = []
    primary = (tags.artist or "").strip().casefold()
    for value in tags.artists_freeform or []:
        name = str(value).strip()
        if name and name.casefold() != primary and name not in out:
            out.append(name)
    return out


async def _fetch(artist: str, title: str, fallback_artists: list[str], logger):
    client = GeniusClient(logger=logger)
    try:
        processor = LyricsProcessor(client, logger=logger)
        return await processor.fetch_lyrics_with_fallback(
            artist, title, fallback_artists=fallback_artists
        )
    finally:
        close = getattr(client, "async_close", None)
        if close:
            await close()


def apply_lyrics_repairs(
    candidates: list[RepairCandidate],
    library_root: Path,
    journal: RepairJournal,
    *,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
    logger=None,
) -> list[ExecOutcome]:
    """Sucht Lyrics bei Genius und bettet sie nur nach explizitem Apply ein.

    Es werden ausschliesslich Health-Findings LYRICS_MISSING/EMPTY/INVALID
    verarbeitet. Ein erneutes Lesen direkt vor dem Fetch verhindert, dass
    inzwischen vorhandene Lyrics ueberschrieben werden.
    """
    from logger import get_module_logger

    logger = logger or get_module_logger("library_repair.lyrics")
    library_root = Path(library_root)
    backup_dir = Path(backup_dir) if backup_dir else (
        library_root.parent / ".library_repair_backups"
    )
    outcomes: list[ExecOutcome] = []
    by_path: dict[str, RepairCandidate] = {}

    for candidate in candidates:
        if candidate.issue_code in LYRICS_ISSUE_CODES and candidate.path:
            by_path.setdefault(candidate.path, candidate)

    for rel, candidate in sorted(by_path.items()):
        path = library_root / rel
        outcome = ExecOutcome(
            file=rel,
            issue_code=candidate.issue_code,
            action="LYRICS_FETCH",
            status="SKIPPED",
        )
        reason = safety_check(path, library_root)
        if reason:
            outcome.reason = f"Safety: {reason}"
            outcomes.append(outcome)
            journal.record(_je_named(rel, outcome, dry_run))
            continue
        if path.suffix.lower() not in _SUPPORTED:
            outcome.reason = f"Nicht unterstuetztes Lyrics-Format: {path.suffix}"
            outcomes.append(outcome)
            journal.record(_je_named(rel, outcome, dry_run))
            continue

        tags = read_tags(path)
        if tags.state.value not in {"PRESENT", "MISSING"}:
            outcome.reason = f"Tags nicht lesbar: {tags.error or tags.state}"
            outcomes.append(outcome)
            journal.record(_je_named(rel, outcome, dry_run))
            continue

        # Nie vorhandene, nichtleere Lyrics ersetzen.
        if tags.lyrics and tags.lyrics.strip():
            outcome.reason = "Lyrics sind inzwischen vorhanden; Datei wird nicht ueberschrieben"
            outcome.before = {"lyrics_chars": len(tags.lyrics)}
            outcomes.append(outcome)
            journal.record(_je_named(rel, outcome, dry_run))
            continue

        artist = (tags.artist or candidate.artist or "").strip()
        title = (tags.title or candidate.title or "").strip()
        if not artist or not title:
            outcome.reason = "Artist oder Titel fehlt; Genius-Suche nicht eindeutig moeglich"
            outcomes.append(outcome)
            journal.record(_je_named(rel, outcome, dry_run))
            continue

        try:
            lyrics, source = asyncio.run(
                _fetch(artist, title, _fallback_artists(tags), logger)
            )
        except Exception as exc:  # noqa: BLE001
            outcome.status, outcome.reason = "FAILED", f"Genius-Fetch: {exc!r}"
            outcomes.append(outcome)
            journal.record(_je_named(rel, outcome, dry_run))
            continue

        if not lyrics or len(lyrics.strip()) < 40:
            outcome.reason = "Bei Genius keine gueltigen Lyrics gefunden"
            outcomes.append(outcome)
            journal.record(_je_named(rel, outcome, dry_run))
            continue

        lyrics = lyrics.strip()
        outcome.before = {"lyrics": "fehlend/leer"}
        outcome.after = {"lyrics_chars": len(lyrics), "source": source or "genius"}
        if dry_run:
            outcome.status = "DRY_RUN"
            outcomes.append(outcome)
            journal.record(_je_named(rel, outcome, dry_run))
            continue

        backup = backup_dir / f"{rel}.{int(time.time() * 1000)}.bak"
        tmp = path.with_name(f".{path.stem}.lyrics-tmp{path.suffix}")
        audio_before = None
        sha_before = None
        try:
            # Noch einmal unmittelbar vor dem Schreiben gegen TOCTOU pruefen.
            current = read_tags(path)
            if current.lyrics and current.lyrics.strip():
                raise RuntimeError("Lyrics wurden waehrend des Fetchs bereits ergaenzt")
            sha_before = _sha256(path)
            audio_before = _audio_essence_md5(path)
            if audio_before.startswith("ERROR"):
                raise RuntimeError(f"Audio-Essenz nicht pruefbar: {audio_before}")

            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            shutil.copy2(path, tmp)
            audio = MP4(tmp)
            if audio.tags is None:
                audio.add_tags()
            audio.tags["©lyr"] = [lyrics]
            audio.save()

            verify = read_tags(tmp)
            if not verify.lyrics or verify.lyrics.strip() != lyrics:
                raise RuntimeError("Lyrics-Atom konnte nach dem Schreiben nicht verifiziert werden")
            audio_after = _audio_essence_md5(tmp)
            if audio_after != audio_before:
                raise RuntimeError(
                    f"Audio-Essenz veraendert: {audio_before} -> {audio_after}"
                )

            tmp.replace(path)
            outcome.status = "SUCCESS"
            outcome.backup_path = str(backup)
        except Exception as exc:  # noqa: BLE001
            outcome.status, outcome.reason = "FAILED", repr(exc)
            try:
                if backup.exists():
                    shutil.copy2(backup, path)
            except OSError:
                outcome.reason += " | ROLLBACK FEHLGESCHLAGEN"
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            try:
                backup.unlink(missing_ok=True)
            except OSError:
                pass
            outcome.backup_path = None

        entry = _je_named(rel, outcome, dry_run)
        entry.sha256_before = sha_before
        entry.sha256_after = _sha256(path) if path.exists() else None
        entry.audio_sha256_before = audio_before
        entry.audio_sha256_after = (
            _audio_essence_md5(path) if outcome.status == "SUCCESS" else audio_before
        )
        entry.backup_path = outcome.backup_path
        journal.record(entry)
        outcomes.append(outcome)

    return outcomes
