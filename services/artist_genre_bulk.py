# services/artist_genre_bulk.py
# -*- coding: utf-8 -*-
"""
Alias-Hinweise mehrerer Artists gesammelt übernehmen.

Der Client nennt je Artist nur, welche gemeldeten Namen ersetzt werden sollen. Den
Ersatz bestimmt dieses Modul aus Hierarchie und Aliasen. Gespeichert wird mit einer
Sicherung und einem Schreibvorgang: Ist ein Eintrag veraltet, wird nichts geschrieben.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from services.artist_genre_overview import alias_replacements
from services.library_repair.genre import (
    GenreDomainError,
    GenreMappingConflictError,
    apply_genre_updates,
    list_genre_mappings,
    normalize_genre_fields,
)

MAX_ITEMS = 500

_STALE = "Die Einträge wurden seit dem Laden geändert. Bitte neu laden und erneut prüfen."


@dataclass(frozen=True)
class ArtistChange:
    artist: str
    etag: str
    before_primary: str
    before_secondary: list[str]
    after_primary: str
    after_secondary: list[str]


@dataclass(frozen=True)
class BulkPlan:
    changes: tuple[ArtistChange, ...]
    replacements: int
    removed_duplicates: int  # Einträge, die nach dem Ersetzen doppelt wären und entfallen


def _requested(items: object) -> list[tuple[str, str, list[tuple[str, str]]]]:
    if not isinstance(items, list) or not items or len(items) > MAX_ITEMS:
        raise GenreDomainError(f"Es braucht 1 bis {MAX_ITEMS} Einträge.")
    result, seen = [], set()
    for item in items:
        try:
            artist, etag = str(item["artist"]), str(item["etag"])
            chosen = [(str(r["role"]), str(r["value"])) for r in item["replace"]]
        except (KeyError, TypeError) as exc:
            raise GenreDomainError("Eintrag braucht artist, etag und replace.") from exc
        if not chosen or artist in seen:
            raise GenreDomainError("Jeder Artist braucht genau einen Eintrag mit mindestens einer Ersetzung.")
        seen.add(artist)
        result.append((artist, etag, chosen))
    return result


def plan_alias_replacements(items: Any, mapping_dir: Path) -> BulkPlan:
    """Reine Vorschau. Wirft GenreMappingConflictError, sobald ein Eintrag oder
    ein Hinweis nicht mehr dem gemeldeten Stand entspricht."""
    requested = _requested(items)
    mapping_dir = Path(mapping_dir)
    current = {entry.key: (entry, etag) for entry, etag in list_genre_mappings(mapping_dir)}
    changes: list[ArtistChange] = []
    replacements = removed = 0
    for artist, etag, chosen in requested:
        entry, actual = current.get(artist, (None, None))
        if entry is None or actual != etag:
            raise GenreMappingConflictError(_STALE)
        known = alias_replacements(entry, mapping_dir)
        if any(choice not in known for choice in chosen):
            raise GenreMappingConflictError(_STALE)

        swap = {choice: known[choice] for choice in chosen}
        primary = swap.get(("primary", entry.primary), entry.primary)
        secondary = [swap.get(("secondary", name), name) for name in entry.secondary]
        new_primary, new_secondary = normalize_genre_fields(primary, secondary)
        replacements += len(swap)
        removed += len(entry.secondary) - len(new_secondary)
        changes.append(ArtistChange(artist, etag, entry.primary, list(entry.secondary), new_primary, new_secondary))
    return BulkPlan(tuple(changes), replacements, removed)


def apply_alias_replacements(items: Any, mapping_dir: Path, *, backup_dir: Path) -> BulkPlan:
    plan = plan_alias_replacements(items, mapping_dir)
    # Die ETags werden unter dem Schreib-Lock noch einmal geprüft.
    apply_genre_updates(
        [(c.artist, c.after_primary, c.after_secondary, c.etag) for c in plan.changes],
        Path(mapping_dir), backup_dir=backup_dir,
    )
    return plan
