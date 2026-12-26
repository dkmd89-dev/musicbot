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

import json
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
FILE_ARTISTS = "artist_genre.yaml"
FILE_LEARNED = "auto_learned_genre.json"
_LEARN_STATES = ("OBSERVED", "LEARNED", "CONFIRMED")

# Dateien, in denen ein doppelter YAML-Schluessel Daten verschluckt.
_KEYED_FILES = (
    FILE_HIERARCHY, FILE_ALIASES, FILE_CHANNELS, FILE_SPECIAL, FILE_ARTISTS, "case_preserve.yaml",
)


# Art des Problems im Schlüssel von `artist_genre_reference`: "<artist>:<art>:<genre>"
UNKNOWN, DUPLICATE, MISSING = "unbekannt", "doppelt", "primary"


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


def load_genres(mapping_dir: Path) -> Dict[str, Optional[str]]:
    """Genres der Hierarchie mit ihrem Elternteil; leer, wenn die Datei fehlt."""
    return _hierarchy(mapping_dir)


def alias_targets(mapping_dir: Path) -> Dict[str, str]:
    """Alias in Kleinschreibung → Ziel."""
    return _alias_lookup(_aliases(mapping_dir))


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


def _known_names(mapping_dir: Path) -> set:
    """Namen, die auf ein Genre der Hierarchie auflösen: Genres selbst und Aliase mit gültigem Ziel."""
    genres = _hierarchy(mapping_dir)
    names = {genre.casefold() for genre in genres}
    return names | {alias.casefold() for alias, target in _alias_lookup(_aliases(mapping_dir)).items() if target in genres}


def _artist_entries(mapping_dir: Path) -> dict:
    path = Path(mapping_dir) / FILE_ARTISTS
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    entries = data.get("ARTIST_GENRE_MAP", data) if isinstance(data, dict) else {}
    return entries if isinstance(entries, dict) else {}


def check_artist_duplicates(mapping_dir: Path) -> List[RawFinding]:
    """Artists, die in unterschiedlicher Schreibung mehrfach in artist_genre.yaml stehen."""
    spellings: Dict[str, List[str]] = {}
    for artist in map(str, _artist_entries(mapping_dir)):
        spellings.setdefault(artist.casefold(), []).append(artist)
    return [RawFinding(
        folded, f"Mehrere Einträge für denselben Artist: {', '.join(repr(name) for name in names)}.", FILE_ARTISTS, names[0], "error")
        for folded, names in spellings.items() if len(names) > 1]


def check_artist_references(mapping_dir: Path) -> List[RawFinding]:
    """Manuelle Zuordnungen ohne Primary, mit unbekannten oder doppelten Genres."""
    entries = _artist_entries(mapping_dir)
    known = _known_names(mapping_dir) if entries else set()
    if not known:
        return []
    findings: List[RawFinding] = []
    for artist, entry in entries.items():
        artist = str(artist)
        entry = entry if isinstance(entry, dict) else {"primary": entry}
        primary, secondary = entry.get("primary"), entry.get("secondary")
        if not primary:
            findings.append(RawFinding(
                f"{artist}:{MISSING}:", f"'{artist}': Das Primary-Genre fehlt.", FILE_ARTISTS, artist, "error"))
        seen, reported = set(), set()
        for name in [primary, *(secondary if isinstance(secondary, list) else [])]:
            if not isinstance(name, str) or not name:
                continue
            fold = name.casefold()
            if fold in seen and fold not in reported:
                reported.add(fold)
                findings.append(RawFinding(
                    f"{artist}:{DUPLICATE}:{name}", f"'{artist}': Genre '{name}' ist mehrfach eingetragen.", FILE_ARTISTS, artist))
            elif fold not in seen and fold not in known:
                role = "Primary" if name is primary else "Secondary"
                findings.append(RawFinding(
                    f"{artist}:{UNKNOWN}:{name}",
                    f"'{artist}': {role}-Genre '{name}' ist weder in der Hierarchie noch als Alias bekannt.", FILE_ARTISTS, artist))
            seen.add(fold)
    return findings


def check_learned_orphans(mapping_dir: Path) -> List[RawFinding]:
    """Gelernte Einträge, die auf kein verwertbares Genre verweisen oder kein gültiges Schema haben."""
    path = Path(mapping_dir) / FILE_LEARNED
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = data.get("ARTIST_GENRE_MAP") if isinstance(data, dict) else None
    known = _known_names(mapping_dir)
    findings: List[RawFinding] = []
    for artist, entry in (entries if isinstance(entries, dict) else {}).items():
        primary = entry.get("primary") if isinstance(entry, dict) else None
        if not isinstance(entry, dict):
            problem = "Der Eintrag ist kein Objekt."
        elif str(entry.get("confidence", "")).upper() not in _LEARN_STATES:
            problem = f"Der Lernstatus '{entry.get('confidence')}' ist unbekannt."
        elif not isinstance(primary, str) or not primary.strip():
            problem = "Das Primary-Genre fehlt."
        elif known and primary.casefold() not in known:
            problem = f"Primary-Genre '{primary}' ist weder in der Hierarchie noch als Alias bekannt."
        else:
            continue
        findings.append(RawFinding(artist, f"'{artist}': {problem}", FILE_LEARNED))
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
    "artist_genre_reference": ("Artist-Genres — Genre-Verweis", "warning", check_artist_references),
    "artist_genre_duplicate": ("Artist-Genres — doppelter Artist", "error", check_artist_duplicates),
    "learned_genre_orphan": ("Auto Learn — verwaister Eintrag", "warning", check_learned_orphans),
}
