# services/genre_bulk_removal.py
# -*- coding: utf-8 -*-
"""Ungenutzte Genres aus der Hierarchie entfernen, einzeln oder mehrere auf einmal.

Entfernt wird nur, was die Genre-Analyse im Moment des Schreibens selbst zum Entfernen
vorschlägt und wozu es keine Entscheidung gibt. Passt ein Genre nicht, wird nichts
geschrieben. Lock, ETag, Version und atomarer Write liegen in services/mapping_hierarchy.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Sequence, Tuple

from services import mapping_admin as ma
from services.genre_analysis import get_report
from services.mapping_hierarchy import HierarchyPlan, HierarchySaveResult, apply_hierarchy_update, load_hierarchy

MAX_GENRES = 500


def remove_unused_genres(
    mapping_dir: Path, db_path: str, genres: Sequence[str], *, reason: str, expected_etag: str,
    whitelist_path: Optional[Path] = None, cli_whitelist_path: Optional[Path] = None,
    backup_dir: Optional[Path] = None,
) -> Tuple[HierarchyPlan, HierarchySaveResult]:
    """Entfernt alle genannten Genres in einem Schreibvorgang oder keines.

    @example remove_unused_genres(Path("mapping"), db, ["Chillwave"], reason="Nie genutzt", expected_etag=etag)
    """
    if not reason.strip():
        raise ma.MappingInvalidInputError("Für das Entfernen ist eine Begründung nötig.")
    report = get_report(mapping_dir, db_path, whitelist_path=whitelist_path, cli_whitelist_path=cli_whitelist_path)
    if not report.available:
        raise ma.MappingUnavailableError(report.message)
    removable = {row.genre for row in report.rows if row.open and row.recommendation.action == "remove"}
    refused = [genre for genre in dict.fromkeys(genres) if genre not in removable]
    if refused:
        raise ma.MappingConflictError(
            f"Die Analyse schlägt das Entfernen nicht (mehr) vor: {', '.join(refused)}. Es wurde nichts entfernt.")
    gone = set(genres)
    entries = [{"genre": genre, "parent": parent} for genre, parent in load_hierarchy(mapping_dir).items() if genre not in gone]
    # Hat sich der Baum seit dem Laden geändert, passt das ETag nicht und es wird nichts geschrieben.
    return apply_hierarchy_update(entries, mapping_dir, expected_etag=expected_etag, backup_dir=backup_dir)
