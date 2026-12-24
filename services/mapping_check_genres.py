# services/mapping_check_genres.py
# -*- coding: utf-8 -*-
"""Konsistenzregeln der Genre-Mappings (nur lesend, ohne Nebenwirkungen).

Geprueft werden Hierarchie, Aliase, Channel-Genre, Filter und Spezialkanaele.
Gelesen wird ueber services/mapping_admin.py und services/mapping_hierarchy.py,
damit Dateinamen, Wurzelschluessel und Baumregeln nur an einer Stelle stehen.

Die Regeln folgen dem Verhalten der Laufzeit:
- Alias-Namen werden kleingeschrieben nachgeschlagen und einstufig aufgeloest
  (GenreMapper.normalize_genre_name); ein Alias auf einen Alias bleibt stehen.
- Eltern-Namen der Hierarchie muessen exakt stimmen; die Tiefe ist die Prioritaet.
- Bei Spezialkanaelen gewinnt die fruehere Kategorie.

Bewusst kein Befund, weil so gewollt:
- Wurzel-Genres im Filter (pop, rock ...): zu allgemein als Secondary.
- Aliase, die auf ihren eigenen Namen zeigen, und gleiche Aliase mit gleichem Ziel.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional

import yaml

from services import mapping_admin as ma
from services import mapping_hierarchy

FILE_HIERARCHY = ma.MAPPING_FILENAME_GENRE_HIERARCHY
FILE_ALIASES = ma.MAPPING_FILENAME_GENRE_ALIASES
FILE_CHANNELS = ma.MAPPING_FILENAME_CHANNEL_GENRE
FILE_FILTERS = ma.MAPPING_FILENAME_GENRE_FILTERS
FILE_SPECIAL = ma.MAPPING_FILENAME_SPECIAL_CHANNELS

# Dateien, in denen ein doppelter YAML-Schluessel Daten verschluckt.
_KEYED_FILES = (
    FILE_HIERARCHY, FILE_ALIASES, FILE_CHANNELS, FILE_SPECIAL, "artist_genre.yaml", "case_preserve.yaml",
)


class RawFinding(NamedTuple):
    key: str
    message: str
    filename: str
    subject: Optional[str] = None  # Suchbegriff fuer die Verwaltungsseite, sonst key
    severity: Optional[str] = None  # abweichend vom Standard der Regel
    line: Optional[int] = None


def _section(mapping_id: str, mapping_dir: Path) -> Dict[str, Any]:
    """Rohdaten eines Mappings; eine fehlende Datei ist kein Konsistenzbefund."""
    descriptor = ma.get_descriptor(mapping_id)
    if not ma.mapping_file_path(descriptor, mapping_dir).is_file():
        return {}
    return ma.load_raw_mapping(descriptor, mapping_dir)


def _hierarchy(mapping_dir: Path) -> Dict[str, Optional[str]]:
    if not (Path(mapping_dir) / FILE_HIERARCHY).is_file():
        return {}
    return mapping_hierarchy.load_hierarchy(mapping_dir)


def _aliases(mapping_dir: Path) -> Dict[str, str]:
    raw = _section(ma.MAPPING_ID_GENRE_ALIASES, mapping_dir)
    return {str(key): value for key, value in raw.items() if isinstance(value, str)}


def _alias_lookup(aliases: Dict[str, str]) -> Dict[str, str]:
    return {key.strip().lower(): target for key, target in aliases.items()}


def check_duplicate_keys(mapping_dir: Path) -> List[RawFinding]:
    """Doppelte Schluessel im selben YAML-Abschnitt: der letzte ueberschreibt still."""
    findings: List[RawFinding] = []
    for filename in _KEYED_FILES:
        path = Path(mapping_dir) / filename
        if not path.is_file():
            continue
        try:
            root = yaml.compose(path.read_text(encoding="utf-8"), Loader=yaml.SafeLoader)
        except yaml.YAMLError:
            continue  # Syntaxfehler meldet die YAML-Pruefung
        stack = [root] if root is not None else []
        visited = set()
        while stack:
            node = stack.pop()
            if id(node) in visited:
                continue
            visited.add(id(node))
            if isinstance(node, yaml.SequenceNode):
                stack.extend(node.value)
            if not isinstance(node, yaml.MappingNode):
                continue
            seen: Dict[str, int] = {}
            for key_node, value_node in node.value:
                stack.append(value_node)
                key, line = str(key_node.value), key_node.start_mark.line + 1
                if key in seen:
                    findings.append(RawFinding(
                        f"{filename}:{key}",
                        f"'{key}' steht mehrfach in der Datei (Zeile {seen[key]} und {line}); nur der letzte Eintrag wirkt.",
                        filename, key, line=line,
                    ))
                seen.setdefault(key, line)
    return findings


def check_hierarchy(mapping_dir: Path) -> List[RawFinding]:
    hierarchy = _hierarchy(mapping_dir)
    findings = [
        RawFinding(genre or "(Baum)", message, FILE_HIERARCHY, genre)
        for genre, message in mapping_hierarchy.tree_problems(hierarchy)
    ]
    seen: Dict[str, str] = {}
    for genre in hierarchy:
        first = seen.setdefault(genre.casefold(), genre)
        if first != genre:
            findings.append(RawFinding(
                genre, f"'{genre}' und '{first}' unterscheiden sich nur in der Schreibweise.",
                FILE_HIERARCHY, severity="warning",
            ))
    return findings


def check_alias_targets(mapping_dir: Path) -> List[RawFinding]:
    """Ziele, die es nicht gibt, Alias-Ketten und widerspruechliche Schreibvarianten."""
    aliases = _aliases(mapping_dir)
    lookup = _alias_lookup(aliases)
    genres = _hierarchy(mapping_dir)
    by_fold = {genre.casefold(): genre for genre in genres}
    findings: List[RawFinding] = []
    seen: Dict[str, str] = {}
    for alias, target in aliases.items():
        first = seen.setdefault(alias.strip().lower(), alias)
        if first != alias and aliases[first] != target:
            findings.append(RawFinding(
                alias, f"'{alias}' → '{target}', aber '{first}' → '{aliases[first]}': gleicher Alias, verschiedene Ziele.",
                FILE_ALIASES,
            ))
            continue
        onward = lookup.get(target.strip().lower())
        if onward is not None and onward != target:
            back = onward.strip().lower() == alias.strip().lower()
            findings.append(RawFinding(
                alias, f"'{alias}' → '{target}' → '{onward}': "
                + ("Zyklus aus Aliasen." if back else f"Kette; aufgelöst wird nur bis '{target}'."), FILE_ALIASES,
            ))
        elif genres and target not in genres:
            hint = by_fold.get(target.casefold())
            findings.append(RawFinding(
                alias, f"'{alias}' → '{target}': Ziel fehlt in der Genre-Hierarchie"
                + (f" (dort steht '{hint}')." if hint else "."), FILE_ALIASES,
            ))
    return findings


def check_alias_shadows_genre(mapping_dir: Path) -> List[RawFinding]:
    by_fold = {genre.lower(): genre for genre in _hierarchy(mapping_dir)}
    return [
        RawFinding(
            alias, f"'{alias}' → '{target}', aber '{genre}' ist selbst ein Genre der Hierarchie und wird beim Normalisieren ersetzt.",
            FILE_ALIASES,
        )
        for alias, target in _aliases(mapping_dir).items()
        if (genre := by_fold.get(alias.strip().lower())) and genre != target
    ]


def check_channel_genres(mapping_dir: Path) -> List[RawFinding]:
    genres = _hierarchy(mapping_dir)
    if not genres:
        return []
    lookup = _alias_lookup(_aliases(mapping_dir))
    findings: List[RawFinding] = []
    for channel, entry in _section(ma.MAPPING_ID_CHANNEL_GENRE, mapping_dir).items():
        entry = entry if isinstance(entry, dict) else {"primary": entry}
        secondary = entry.get("secondary")
        names = [entry.get("primary"), *(secondary if isinstance(secondary, list) else [])]
        for name in dict.fromkeys(n for n in names if isinstance(n, str) and n):
            if name in genres:
                continue
            target = lookup.get(name.strip().lower())
            known = target in genres
            findings.append(RawFinding(
                f"{channel}:{name}",
                f"Kanal '{channel}': '{name}' ist nur ein Alias für '{target}'." if known
                else f"Kanal '{channel}': Genre '{name}' ist weder in der Hierarchie noch als Alias bekannt.",
                FILE_CHANNELS, str(channel), "info" if known else None,
            ))
    return findings


def check_filtered_genres(mapping_dir: Path) -> List[RawFinding]:
    """Untergenres im Filter: sie gehen als Secondary verloren. Wurzeln sind gewollt."""
    children = {genre.casefold(): genre for genre, parent in _hierarchy(mapping_dir).items() if parent is not None}
    descriptor = ma.get_descriptor(ma.MAPPING_ID_GENRE_FILTERS)
    if not ma.mapping_file_path(descriptor, mapping_dir).is_file():
        return []
    return [
        RawFinding(value, f"'{value}' wird als Secondary-Genre verworfen, ist aber ein Untergenre der Hierarchie.", FILE_FILTERS)
        for value in ma.list_genre_filters(mapping_dir) if value.casefold() in children
    ]


def check_special_channels(mapping_dir: Path) -> List[RawFinding]:
    findings: List[RawFinding] = []
    owner: Dict[str, str] = {}
    for category, channels in _section(ma.MAPPING_ID_SPECIAL_CHANNELS, mapping_dir).items():
        if not isinstance(channels, list) or not channels:
            findings.append(RawFinding(
                f"{category}:(leer)", f"Kategorie '{category}' enthält keine Kanäle.", FILE_SPECIAL, str(category), "info",
            ))
            continue
        for channel in channels:
            first = owner.setdefault(str(channel).strip().casefold(), str(category))
            if first != str(category):
                findings.append(RawFinding(
                    f"{category}:{channel}",
                    f"Kanal '{channel}' steht in '{first}' und '{category}'; '{first}' gewinnt.", FILE_SPECIAL, str(channel),
                ))
        names = [str(channel).strip().casefold() for channel in channels]
        for name in sorted({n for n in names if names.count(n) > 1}):
            findings.append(RawFinding(
                f"{category}:{name}:doppelt", f"Kanal '{name}' steht mehrfach in '{category}'.", FILE_SPECIAL, name, "info",
            ))
    return findings


# Regel -> (Bezeichnung, Schweregrad, Funktion)
GENRE_CHECKS = {
    "mapping_duplicate_keys": ("Doppelte YAML-Schlüssel", "error", check_duplicate_keys),
    "genre_hierarchy_structure": ("Genre-Hierarchie — Aufbau", "error", check_hierarchy),
    "genre_alias_target": ("Genre-Aliase — Ziel", "warning", check_alias_targets),
    "genre_alias_shadows_genre": ("Genre-Aliase — verdecktes Genre", "warning", check_alias_shadows_genre),
    "channel_genre_unknown": ("Channel-Genre — Genre", "warning", check_channel_genres),
    "genre_filter_child_genre": ("Genre-Filter — Untergenre", "info", check_filtered_genres),
    "special_channels_conflict": ("Spezialkanäle — Zuordnung", "warning", check_special_channels),
}
