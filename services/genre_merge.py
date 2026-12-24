# services/genre_merge.py
# -*- coding: utf-8 -*-
"""Ein Genre mit dem Ziel seines Alias zusammenführen und das wieder zurücknehmen.

Betroffen sind zwei Dateien: Manuelle Artist-Zuordnungen wechseln zum Zielgenre
(artist_genre.yaml), das Genre verlässt die Hierarchie (genre_hierarchy.yaml). Nur die Hierarchie
zu ändern reicht nicht, weil die Laufzeit Artist-Zuordnungen wörtlich übernimmt.

Beide Dateien haben eigene Locks, ETags, Versionen und atomare Writes. Zuerst werden die Artists
geschrieben; scheitert danach die Hierarchie, werden sie zurückgesetzt. Bricht der Prozess
dazwischen ab, bleibt der Konflikt gemeldet und lässt sich erneut lösen.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple, TypeVar

from services import mapping_admin as ma
from services import mapping_backups, mapping_restore
from services.genre_analysis import get_report
from services.genre_resolution import GenreResolver, GenreSourceError
from services.genre_solutions import merge_blocker, merge_target
from services.library_repair.genre import (
    GenreDomainError,
    GenreMappingConflictError,
    GenreMappingEntry,
    apply_genre_updates,
    list_genre_mappings,
    normalize_genre_fields,
)
from services.mapping_hierarchy import apply_hierarchy_update, load_hierarchy

_ARTIST_BACKUPS = "artist-genre"
_HIERARCHY = ma.MAPPING_ID_GENRE_HIERARCHY
_STALE = "Der Stand hat sich seit der Vorschau geändert. Es wurde nichts geschrieben; bitte neu laden und erneut prüfen."
_T = TypeVar("_T")
_Update = Tuple[str, str, List[str], str]  # Artist, Primary, Secondary, erwarteter ETag


@dataclass(frozen=True)
class ArtistMove:
    artist: str
    before: List[str]  # Primary zuerst
    after: List[str]


@dataclass(frozen=True)
class MergePlan:
    genre: str
    target: str
    parent: Optional[str]
    tracks: int
    artists: List[ArtistMove]
    etag: str  # umfasst Hierarchie, Ziel und jeden betroffenen Artist


@dataclass(frozen=True)
class MergeResult:
    plan: MergePlan
    hierarchy_version: Optional[str]
    artists_version: Optional[str]
    undo_etag: str


def _entries(mapping_dir: Path) -> List[Tuple[GenreMappingEntry, str]]:
    try:
        return list_genre_mappings(mapping_dir)
    except GenreDomainError as exc:
        raise ma.MappingUnavailableError(str(exc)) from exc


def _using(entries: Sequence[Tuple[GenreMappingEntry, str]], genre: str) -> List[Tuple[GenreMappingEntry, str]]:
    wanted = genre.lower()
    return [(e, etag) for e, etag in entries if any(name.lower() == wanted for name in (e.primary, *e.secondary))]


def _token(mapping_dir: Path, genre: str, target: str, artists: Sequence[Tuple[str, str]]) -> str:
    return ma.etag_of([ma.get_current_etag(_HIERARCHY, mapping_dir), genre, target, sorted(map(list, artists))])


def _prepare(mapping_dir: Path, db_path: str, genre: str, whitelists: dict) -> Tuple[MergePlan, List[_Update], List[_Update]]:
    """(Plan, Änderungen der Artists, deren Rücknahme ohne ETag)."""
    report = get_report(mapping_dir, db_path, **whitelists)
    if not report.available:
        raise ma.MappingUnavailableError(report.message)
    row = next((r for r in report.rows if r.genre == genre and r.open and "runtime" in r.conflict_kinds), None)
    if row is None:
        raise ma.MappingConflictError(f"Für „{genre}“ meldet die Analyse keinen offenen Laufzeit-Konflikt (mehr).")
    try:
        resolver = GenreResolver(mapping_dir)
    except GenreSourceError as exc:
        raise ma.MappingUnavailableError(str(exc)) from exc
    blocked = merge_blocker(row, resolver)
    target = merge_target(row, resolver)
    if blocked or target is None:
        raise ma.MappingInvalidInputError(blocked or "Zusammenführen ist hier nicht möglich.")

    moves, updates, reverse = [], [], []
    for entry, etag in _using(_entries(mapping_dir), genre):
        swap = [target if name.lower() == row.key else name for name in (entry.primary, *entry.secondary)]
        try:
            primary, secondary = normalize_genre_fields(swap[0], swap[1:])
        except GenreDomainError as exc:
            raise ma.MappingInvalidInputError(f"{entry.key}: {exc}") from exc
        moves.append(ArtistMove(entry.key, [entry.primary, *entry.secondary], [primary, *secondary]))
        updates.append((entry.key, primary, secondary, etag))
        reverse.append((entry.key, entry.primary, list(entry.secondary), ""))
    # Der Name in der Hierarchie kann anders geschrieben sein als der Tag in Navidrome.
    listed = resolver.by_lower[row.key]
    plan = MergePlan(listed, target, resolver.hierarchy[listed], row.tracks, moves,
                     _token(mapping_dir, listed, target, [(u[0], u[3]) for u in updates]))
    return plan, updates, reverse


def _write_artists(updates: Sequence[_Update], mapping_dir: Path, backup_dir: Path) -> Optional[str]:
    if not updates:
        return None
    try:
        return apply_genre_updates(list(updates), mapping_dir, backup_dir=backup_dir)
    except GenreMappingConflictError as exc:
        raise ma.MappingConflictError(_STALE) from exc
    except GenreDomainError as exc:
        raise ma.MappingUnavailableError(str(exc)) from exc


def _write_both(
    updates: Sequence[_Update], reverse: Sequence[_Update], mapping_dir: Path, backup_dir: Path,
    write_hierarchy: Callable[[], _T],
) -> Tuple[Optional[str], _T]:
    """Artists, dann Hierarchie. Scheitert die Hierarchie, gilt für die Artists wieder der alte Stand."""
    version = _write_artists(updates, mapping_dir, backup_dir)
    try:
        return version, write_hierarchy()
    except Exception as exc:
        if updates:
            current = {e.key: etag for e, etag in _entries(mapping_dir)}
            try:
                _write_artists([(k, p, s, current.get(k, "")) for k, p, s, _ in reverse], mapping_dir, backup_dir)
            except ma.MappingDomainError as failed:
                raise ma.MappingUnavailableError(
                    "Die Hierarchie wurde nicht geändert, die Artist-Zuordnungen aber schon, und sie ließen sich nicht "
                    f"zurücksetzen: {', '.join(u[0] for u in updates)}. Bitte unter „Artist-Genres“ prüfen.") from failed
        if isinstance(exc, OSError):
            raise ma.MappingUnavailableError("genre_hierarchy.yaml konnte nicht geschrieben werden. Es wurde nichts geändert.") from exc
        raise


def preview_merge(mapping_dir: Path, db_path: str, genre: str, **whitelists: Optional[Path]) -> MergePlan:
    """Was das Zusammenführen ändern würde, ohne zu schreiben.

    @example preview_merge(Path("mapping"), db, "Deutsch Pop").target  # "Deutscher Pop"
    """
    return _prepare(Path(mapping_dir), db_path, genre, whitelists)[0]


def merge_genre(
    mapping_dir: Path, db_path: str, genre: str, *, reason: str, expected_etag: str, backup_dir: Path,
    **whitelists: Optional[Path],
) -> MergeResult:
    """Führt `genre` mit dem Ziel seines Alias zusammen; `expected_etag` stammt aus der Vorschau."""
    if not reason.strip():
        raise ma.MappingInvalidInputError("Für das Zusammenführen ist eine Begründung nötig.")
    mapping_dir = Path(mapping_dir)
    hierarchy_etag = ma.get_current_etag(_HIERARCHY, mapping_dir)
    plan, updates, reverse = _prepare(mapping_dir, db_path, genre, whitelists)
    if plan.etag != expected_etag:
        raise ma.MappingConflictError(_STALE)
    remaining = [{"genre": g, "parent": p} for g, p in load_hierarchy(mapping_dir).items() if g != plan.genre]
    artists_version, (_plan, saved) = _write_both(
        updates, reverse, mapping_dir, backup_dir,
        lambda: apply_hierarchy_update(remaining, mapping_dir, expected_etag=hierarchy_etag, backup_dir=backup_dir))
    keys = {u[0] for u in updates}
    after = [(e.key, etag) for e, etag in _entries(mapping_dir) if e.key in keys]
    return MergeResult(plan, saved.backup_version_id, artists_version,
                       _token(mapping_dir, plan.genre, plan.target, after))


def _version(backup_dir: Path, mapping_id: str, version_id: str) -> str:
    try:
        return mapping_backups.read_version(backup_dir, mapping_id, version_id)
    except mapping_backups.BackupNotFoundError as exc:
        raise ma.MappingBackupNotFoundError(str(exc)) from exc


def undo_merge(
    mapping_dir: Path, genre: str, target: str, *, hierarchy_version: str, artists_version: Optional[str],
    expected_etag: str, backup_dir: Path,
) -> List[str]:
    """Stellt Hierarchie und Artist-Zuordnungen von vor dem Zusammenführen wieder her; liefert die Artists.

    Nur wenn sich beides seitdem nicht geändert hat. Zuordnungen anderer Artists bleiben, wie sie sind.
    """
    mapping_dir = Path(mapping_dir)
    before: List[Tuple[GenreMappingEntry, str]] = []
    if artists_version:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "artist_genre.yaml").write_text(
                _version(backup_dir, _ARTIST_BACKUPS, artists_version), encoding="utf-8")
            before = _using(_entries(Path(tmp)), genre)
    hierarchy_etag = ma.get_current_etag(_HIERARCHY, mapping_dir)
    current = {e.key: (e, etag) for e, etag in _entries(mapping_dir)}
    affected = [(e, *current[e.key]) for e, _ in before if e.key in current]
    now = [(old.key, etag) for old, _entry, etag in affected]
    if len(affected) != len(before) or _token(mapping_dir, genre, target, now) != expected_etag:
        raise ma.MappingConflictError(_STALE)
    _write_both(
        [(old.key, old.primary, old.secondary, etag) for old, _entry, etag in affected],
        [(entry.key, entry.primary, entry.secondary, "") for _old, entry, _etag in affected], mapping_dir, backup_dir,
        lambda: mapping_restore.apply_restore(
            _HIERARCHY, hierarchy_version, mapping_dir, backup_dir, expected_etag=hierarchy_etag))
    return [old.key for old, _entry, _etag in affected]
