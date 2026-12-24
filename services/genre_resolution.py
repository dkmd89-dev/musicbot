# services/genre_resolution.py
# -*- coding: utf-8 -*-
"""Wie die Laufzeit Genre-Namen aufloest, gelesen aus dem aktuellen Dateistand.

Verwendet die Produktionslogik unveraendert. Bewusst nicht das
GenreMapper-Singleton: es laedt die Dateien nur beim ersten Zugriff und saehe
spaetere Aenderungen nicht.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import yaml

from services import mapping_admin as ma
from services import mapping_hierarchy
from services.metadata.genre_processor import GenreProcessor
from utils.genre_map import GenreMapper

logger = logging.getLogger(__name__)

SOURCE_FILES = (
    ma.MAPPING_FILENAME_GENRE_HIERARCHY, ma.MAPPING_FILENAME_GENRE_ALIASES,
    ma.MAPPING_FILENAME_GENRE_FILTERS, ma.MAPPING_FILENAME_CHANNEL_GENRE,
    "artist_genre.yaml", "auto_learned_genre.json",
)


class GenreSourceError(Exception):
    """Eine Mapping-Datei ist vorhanden, aber nicht auswertbar."""


@dataclass(frozen=True)
class GenreRefs:
    """Wo ein Genre-Name in Zuordnungen vorkommt, manuell und gelernt getrennt."""

    manual_artists: List[str] = field(default_factory=list)
    learned_artists: List[str] = field(default_factory=list)
    channels: List[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.manual_artists or self.learned_artists or self.channels)


class GenreResolver:
    """Momentaufnahme der Genre-Mappings samt Laufzeit-Normalisierung."""

    def __init__(self, mapping_dir: Path) -> None:
        self.mapping_dir = Path(mapping_dir)
        # Selbst lesen: GenreProcessor faellt bei defekten Dateien still auf Vorgaben zurueck.
        try:
            self.hierarchy: Dict[str, Optional[str]] = mapping_hierarchy.load_hierarchy(self.mapping_dir)
            raw = self._load(ma.MAPPING_FILENAME_GENRE_ALIASES, ma.MAPPING_ROOT_KEY_GENRE_ALIASES)
            self.aliases = {str(k).lower(): v for k, v in raw.items() if isinstance(v, str)}
            self._manual = self._load("artist_genre.yaml", "ARTIST_GENRE_MAP")
            self._learned = self._load("auto_learned_genre.json", "ARTIST_GENRE_MAP")
            self._channels = self._load(ma.MAPPING_FILENAME_CHANNEL_GENRE, ma.MAPPING_ROOT_KEY_CHANNEL_GENRE)
            self._processor = GenreProcessor(
                SimpleNamespace(GENRE_MAPPING_DIR=self.mapping_dir), None, logger=logger)
        except (ma.MappingDomainError, OSError, ValueError, yaml.YAMLError) as exc:
            raise GenreSourceError(f"Mapping-Dateien nicht auswertbar: {exc}") from exc
        self.filters = {str(v).lower().strip() for v in self._processor.IGNORE_SECONDARY}
        self.by_lower = {genre.lower(): genre for genre in self.hierarchy}

    def _load(self, filename: str, root: str) -> Dict[str, Any]:
        path = self.mapping_dir / filename
        if not path.is_file():
            return {}
        text = path.read_text(encoding="utf-8")
        data = (json.loads(text) if filename.endswith(".json") else yaml.safe_load(text)) or {}
        value = data.get(root, data) if isinstance(data, dict) else None
        if not isinstance(value, dict):
            raise ValueError(f"{filename}: '{root}' ist keine Zuordnung.")
        return value

    def normalize(self, name: str) -> str:
        """Ergebnis fuer externe Tags (exakter Alias, sonst Alias als ganzes Wort)."""
        return self._processor.normalize_genre_name(name)

    def normalize_exact(self, name: str) -> str:
        """Ergebnis der Library-Pruefung (nur exakter Alias, sonst Gross-/Kleinschreibung)."""
        # Ohne den lru_cache und das Singleton von GenreMapper aufrufen.
        return GenreMapper.normalize_genre_name.__wrapped__(
            SimpleNamespace(genre_aliases=self.aliases), name)

    def pipeline_primary(self, tag: str) -> str:
        """Primary-Genre, das aus diesem einen externen Tag entsteht ("Unknown": verworfen)."""
        return self._processor.prioritize_genres([tag])[0]

    def without_alias(self, alias: str) -> "GenreResolver":
        """Kopie ohne diesen Alias, um die Wirkung einer Entfernung vorab zu zeigen."""
        clone = object.__new__(GenreResolver)
        clone.__dict__.update(self.__dict__)
        clone.aliases = {k: v for k, v in self.aliases.items() if k != alias.lower()}
        processor = object.__new__(GenreProcessor)
        processor.__dict__.update(self._processor.__dict__)
        processor.GENRE_NORMALIZATION = {
            k: v for k, v in self._processor.GENRE_NORMALIZATION.items() if k != alias.lower()}
        clone._processor = processor
        return clone

    def refs(self, name: str) -> GenreRefs:
        """Manuelle, gelernte und Channel-Zuordnungen, die diesen Namen als Genre nennen."""
        wanted = name.lower()

        def matching(data: Dict[str, Any]) -> List[str]:
            result = []
            for owner, entry in data.items():
                entry = entry if isinstance(entry, dict) else {"primary": entry}
                secondary = entry.get("secondary")
                names = [entry.get("primary"), *(secondary if isinstance(secondary, list) else [])]
                if any(str(n).lower() == wanted for n in names if n):
                    result.append(str(owner))
            return sorted(result, key=str.casefold)

        return GenreRefs(matching(self._manual), matching(self._learned), matching(self._channels))
