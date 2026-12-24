# services/genre_alias_removal.py
# -*- coding: utf-8 -*-
"""Einzelnen Genre-Alias entfernen: vorab zeigen, was sich aendert, dann schreiben.

Geschrieben wird ausschliesslich ueber services/mapping_admin.py (Lock, Etag,
Backup, atomarer Write). Navidrome-Tags und Auto-Learn-Daten bleiben unberuehrt.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from services import mapping_admin
from services.genre_resolution import GenreResolver, GenreSourceError
from utils.navidrome_db import NavidromeDbUnavailable, read_genre_usage


class AliasDependencyError(mapping_admin.MappingDomainError):
    """Der Alias hat Abhaengigkeiten, die noch nicht bestaetigt wurden."""


@dataclass(frozen=True)
class AliasRemovalImpact:
    key: str
    canonical: str
    after: str  # wohin die Schreibweise danach aufloest
    outcome: str  # same | case_only | other_genre | unresolved
    after_exact: str  # Ergebnis der Library-Pruefung
    pipeline_before: str  # "Unknown": der externe Tag wird verworfen
    pipeline_after: str
    tracks: Optional[int]  # None: Navidrome nicht lesbar
    artists: List[str]
    manual_artists: List[str]
    learned_artists: List[str]
    channels: List[str]
    filtered: bool
    etag: str

    @property
    def requires_acknowledgement(self) -> bool:
        return (self.outcome != "same" or self.tracks != 0
                or bool(self.manual_artists or self.learned_artists or self.channels))


@dataclass(frozen=True)
class AliasRemovalResult:
    removed: List[str]
    new_etag: str
    impact: AliasRemovalImpact
    backup_version_id: Optional[str] = None


def preview_alias_removal(mapping_dir: Path, alias: str, db_path: str) -> AliasRemovalImpact:
    """Wirkung der Entfernung, ohne etwas zu schreiben.

    @example preview_alias_removal(Path("mapping"), "german pop", db).after
    """
    mapping, keys, etag = mapping_admin.get_genre_alias_state(alias, mapping_dir)
    key = keys[-1].strip().lower()
    try:
        resolver = GenreResolver(mapping_dir)
    except GenreSourceError as exc:
        raise mapping_admin.MappingUnavailableError(str(exc)) from exc
    without = resolver.without_alias(key)
    canonical = str(mapping[keys[-1]]).strip()
    after = without.normalize(key)
    if after == canonical:
        outcome = "same"
    elif after.lower() == canonical.lower():
        outcome = "case_only"
    else:
        outcome = "other_genre" if after.lower() in without.by_lower else "unresolved"

    tracks, artists = None, []
    try:
        used = [u for u in read_genre_usage(db_path) if u.name.strip().lower() == key]
        tracks = sum(u.tracks for u in used)
        artists = sorted({name for u in used for name, _count in u.top_artists}, key=str.casefold)
    except NavidromeDbUnavailable:
        pass  # tracks bleibt None und verlangt damit eine Bestaetigung

    refs = resolver.refs(key)
    return AliasRemovalImpact(
        key=key, canonical=canonical, after=after, outcome=outcome, after_exact=without.normalize_exact(key),
        pipeline_before=resolver.pipeline_primary(key), pipeline_after=without.pipeline_primary(key),
        tracks=tracks, artists=artists, manual_artists=refs.manual_artists,
        learned_artists=refs.learned_artists, channels=refs.channels,
        filtered=key in resolver.filters, etag=etag)


def remove_alias(
    mapping_dir: Path, alias: str, db_path: str, *, expected_etag: str,
    acknowledged: bool = False, backup_dir: Optional[Path] = None,
) -> AliasRemovalResult:
    """Entfernt genau diesen Alias; Abhaengigkeiten brauchen `acknowledged=True`."""
    impact = preview_alias_removal(mapping_dir, alias, db_path)
    if impact.etag != expected_etag:
        raise mapping_admin.MappingConflictError(
            "Der Mapping-Stand wurde seit der Vorschau geaendert. Bitte neu laden und erneut pruefen.")
    if impact.requires_acknowledgement and not acknowledged:
        raise AliasDependencyError(
            "Der Alias hat Abhaengigkeiten; die Entfernung muss ausdruecklich bestaetigt werden.")
    removed, new_etag, version = mapping_admin.delete_genre_alias(
        alias, mapping_dir, expected_etag=expected_etag, backup_dir=backup_dir)
    return AliasRemovalResult(removed, new_etag, impact, version)
