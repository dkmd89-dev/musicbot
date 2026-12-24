# services/artist_genre_overview.py
# -*- coding: utf-8 -*-
"""Uebersicht der Artist-Genre-Zuordnungen (nur lesend): Status, Hinweise, Herkunft.

Ergaenzt die Eintraege aus artist_genre.yaml um das, was die uebrigen Quellen ueber
denselben Artist wissen. artist_genre.yaml bleibt die einzige Quelle fuer Genres und
Beschreibungen; gelernte Werte erscheinen nur als Herkunftsangabe und werden nie
uebernommen.

Status je Artist ist der hoechste Schweregrad seiner Hinweise:
  error    fachlich ungueltig (Primary fehlt, Artist doppelt eingetragen)
  warning  sollte geprueft werden (unbekanntes Genre, offener Widerspruch ...)
  info     optionale Angabe fehlt oder Genre ist nur ein Alias
  ok       kein Hinweis

Widersprueche zwischen Dateien stammen aus der Konsistenzpruefung
(services/mapping_check_consistency.py); dort bestaetigte Befunde zaehlen nicht.
"""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from services import artist_mapping_admin as ama
from services import mapping_hierarchy
from services.library_repair.genre import GenreMappingEntry, list_genre_mappings
from services.mapping_admin import list_genre_aliases
from services.mapping_check_consistency import analyze

logger = logging.getLogger(__name__)

SEVERITIES = ("ok", "info", "warning", "error")

# Konsistenzregeln, die eine Aussage ueber einen einzelnen Artist treffen.
_CONFLICT_CHECKS = (
    "auto_learned_vs_manual", "auto_learned_observed_with_manual", "case_preserve_vs_overrides",
)

# Platzhalter, die beim Anlegen ohne Beschreibung gespeichert werden: kein Text ueber den Artist.
_PLACEHOLDER_PREFIXES = ("Manuell gesetzt via ", "Secondary-Genres ergänzt via ")

_SOURCE_FILES = (
    "artist_genre.yaml", "genre_hierarchy.yaml", "genre_aliases.yaml", "artist_overrides.json",
    "known_artists.yaml", "case_preserve.yaml", "auto_learned_genre.json", "auto_learned_artist_aliases.json",
)


@dataclass(frozen=True)
class Issue:
    code: str
    severity: str
    message: str
    conflict: bool = False
    # Nur bei Alias-Hinweisen: welcher Name in welcher Rolle wodurch ersetzt werden kann.
    role: str | None = None  # primary | secondary
    value: str | None = None
    replacement: str | None = None


@dataclass(frozen=True)
class Source:
    source: str  # manual | known-artists | overrides | case-preserve | auto-learn
    filename: str
    name: str  # Schreibweise bzw. Schluessel in dieser Datei
    detail: str = ""


@dataclass
class ArtistRow:
    key: str
    display_name: str
    entry: GenreMappingEntry | None = None  # None: keine manuelle Zuordnung
    etag: str | None = None
    issues: list[Issue] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    spellings: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        return max((issue.severity for issue in self.issues), key=SEVERITIES.index, default="ok")

    @property
    def description_missing(self) -> bool:
        return self.entry is not None and is_missing_description(self.entry.description)


@dataclass(frozen=True)
class Overview:
    rows: tuple[ArtistRow, ...]  # Reihenfolge der Datei
    unmapped: tuple[ArtistRow, ...]  # bekannte Artists ohne Eintrag in artist_genre.yaml
    known_genres: tuple[str, ...]
    source_errors: tuple[str, ...]


def is_missing_description(value: object) -> bool:
    text = str(value or "").strip()
    return not text or text.startswith(_PLACEHOLDER_PREFIXES)


class _GenreLookup:
    """Beurteilt Genre-Namen anhand von Hierarchie und Aliasen."""

    def __init__(self, genres: dict[str, Any], aliases: dict[str, str]) -> None:
        self._genres = genres
        self._by_fold = {genre.casefold(): genre for genre in genres}
        self._aliases = {alias.strip().lower(): target for alias, target in aliases.items()}

    def issue(self, name: str, role: str) -> Issue | None:
        if not self._genres or name in self._genres:
            return None
        canonical = self._by_fold.get(name.casefold())
        if canonical is None:
            target = self._aliases.get(name.strip().lower())
            canonical = target if target in self._genres else None
        if canonical is None:
            return Issue("genre_unknown", "warning",
                         f"{role} „{name}“ ist weder in der Genre-Hierarchie noch als Alias bekannt.")
        return Issue("genre_alias", "info", f"{role} „{name}“ ist nur eine andere Bezeichnung für „{canonical}“.",
                     role="primary" if role.startswith("Primary") else "secondary", value=name, replacement=canonical)


class _Reader:
    """Liest Nebenquellen; eine unlesbare Datei macht nur den Status unvollstaendig."""

    def __init__(self) -> None:
        self.errors: list[str] = []

    def read(self, filename: str, load: Callable[[], Any], default: Any) -> Any:
        try:
            return load()
        except Exception as exc:  # jede Quelle ist hier optional; der Ausfall wird gemeldet
            logger.warning("Artist-Genre-Uebersicht: %s nicht auswertbar: %s", filename, exc)
            self.errors.append(filename)
            return default


def _load_json_map(path: Path, root: str) -> dict[str, Any]:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    value = data.get(root) if isinstance(data, dict) else None
    if not isinstance(value, dict):
        raise ValueError(f"Wurzelschlüssel '{root}' fehlt")
    return value


def _genre_lookup(reader: _Reader, mapping_dir: Path) -> _GenreLookup:
    def hierarchy() -> dict[str, Any]:
        return mapping_hierarchy.load_hierarchy(mapping_dir) if (mapping_dir / "genre_hierarchy.yaml").is_file() else {}

    def aliases() -> dict[str, str]:
        if not (mapping_dir / "genre_aliases.yaml").is_file():
            return {}
        return {entry.key: entry.canonical for entry in list_genre_aliases(mapping_dir)}

    return _GenreLookup(
        reader.read("genre_hierarchy.yaml", hierarchy, {}), reader.read("genre_aliases.yaml", aliases, {}))


def unknown_genre_notes(names: list[str], mapping_dir: Path) -> list[str]:
    """Hinweise fuer die Vorschau: Genres, die weder Hierarchie noch Aliase kennen."""
    lookup = _genre_lookup(_Reader(), Path(mapping_dir))
    issues = (lookup.issue(name, "Genre") for name in names)
    return [issue.message for issue in issues if issue and issue.code == "genre_unknown"]


def alias_replacements(entry: GenreMappingEntry, mapping_dir: Path) -> dict[tuple[str, str], str]:
    """Ersetzbare Namen eines Eintrags: (Rolle, Name) -> Zielgenre, wie in den Hinweisen."""
    lookup = _genre_lookup(_Reader(), Path(mapping_dir))
    return {(issue.role, issue.value): issue.replacement
            for issue in _entry_issues(entry, lookup) if issue.replacement}


def _entry_issues(entry: GenreMappingEntry, lookup: _GenreLookup) -> list[Issue]:
    issues: list[Issue] = []
    if not entry.primary:
        issues.append(Issue("primary_missing", "error", "Das Primary-Genre fehlt."))
    seen: set[str] = set()
    for index, name in enumerate([entry.primary, *entry.secondary]):
        if not name:
            continue
        if name.casefold() in seen:
            issues.append(Issue("genre_duplicate", "warning", f"„{name}“ ist mehrfach eingetragen."))
            continue
        seen.add(name.casefold())
        issue = lookup.issue(name, "Primary-Genre" if index == 0 else "Secondary-Genre")
        if issue:
            issues.append(issue)
    if is_missing_description(entry.description):
        issues.append(Issue("description_missing", "info", "Es ist keine Beschreibung hinterlegt."))
    return issues


def _build(mapping_dir: Path, whitelist_path: Path | None) -> Overview:
    norm = ama.norm_key
    reader = _Reader()
    lookup = _genre_lookup(reader, mapping_dir)

    def area(name: str, filename: str, default: Any) -> Any:
        if not (mapping_dir / filename).is_file():
            return default
        return reader.read(filename, lambda: ama.read_area(name, mapping_dir), default)

    known: list[str] = area(ama.AREA_KNOWN_ARTISTS, "known_artists.yaml", [])
    overrides: dict[str, str] = area(ama.AREA_OVERRIDES, "artist_overrides.json", {})
    case_preserve: dict[str, str] = area(ama.AREA_CASE_PRESERVE, "case_preserve.yaml", {})
    learned: dict[str, Any] = reader.read(
        "auto_learned_genre.json",
        lambda: _load_json_map(mapping_dir / "auto_learned_genre.json", "ARTIST_GENRE_MAP"), {})
    aliases: dict[str, Any] = reader.read(
        "auto_learned_artist_aliases.json",
        lambda: _load_json_map(mapping_dir / "auto_learned_artist_aliases.json", "auto_learned"), {})

    # Was jede Quelle zu einem Artist sagt, nach dem Vergleichsschluessel des Bots.
    sources: dict[str, list[Source]] = {}
    spellings: dict[str, dict[str, None]] = {}
    display: dict[str, str] = {}

    def add(artist: str, source: Source, *forms: str) -> None:
        key = norm(artist)
        sources.setdefault(key, []).append(source)
        spellings.setdefault(key, {}).update(dict.fromkeys(forms))

    for name in known:
        display.setdefault(norm(name), name)
        add(name, Source("known-artists", "known_artists.yaml", name), name)
    for raw, target in overrides.items():
        display.setdefault(norm(target), target)
        add(target, Source("overrides", "artist_overrides.json", raw, f"→ {target}"), raw, target)
    for raw, target in case_preserve.items():
        display.setdefault(norm(target), target)
        add(target, Source("case-preserve", "case_preserve.yaml", raw, f"→ {target}"), raw, target)
    for raw, target in aliases.items():
        if isinstance(target, str):
            add(target, Source("auto-learn", "auto_learned_artist_aliases.json", raw, f"→ {target}"), raw, target)
    for name, data in learned.items():
        if not isinstance(data, dict):
            continue
        display.setdefault(norm(name), name)
        genres = " · ".join(str(g) for g in [data.get("primary"), *(data.get("secondary") or [])] if g)
        add(name, Source("auto-learn", "auto_learned_genre.json", name,
                         f"{data.get('confidence') or 'ohne Status'}: {genres or '–'}"), name)

    conflicts: dict[str, list[Issue]] = {}
    analysis = analyze(mapping_dir, whitelist_path, checks=_CONFLICT_CHECKS)
    reader.errors.extend(error.check for error in analysis.errors)
    override_fold = {raw.lower(): target for raw, target in overrides.items()}
    case_fold = {raw.lower(): target for raw, target in case_preserve.items()}
    for finding in analysis.findings:
        if finding.whitelisted:
            continue
        issue = Issue(finding.check, finding.severity, finding.message, conflict=True)
        related = {finding.key}
        if finding.check == "case_preserve_vs_overrides":
            related |= {override_fold.get(finding.key, finding.key), case_fold.get(finding.key, finding.key)}
        for key in {norm(name) for name in related}:
            conflicts.setdefault(key, []).append(issue)

    entries = list_genre_mappings(mapping_dir)
    same_key: dict[str, list[str]] = {}
    for entry, _etag in entries:
        same_key.setdefault(entry.key.casefold(), []).append(entry.key)

    def row(key: str, entry: GenreMappingEntry | None, etag: str | None) -> ArtistRow:
        wanted = norm(key)
        forms = {**dict.fromkeys([key] if entry else []), **spellings.get(wanted, {})}
        result = ArtistRow(key, display.get(wanted, key), entry, etag, list(conflicts.get(wanted, [])),
                           list(sources.get(wanted, [])), list(forms))
        if entry is None:
            result.issues.insert(0, Issue("no_manual_mapping", "info", "Es gibt keine manuelle Genre-Zuordnung."))
            return result
        result.sources.insert(0, Source("manual", "artist_genre.yaml", key))
        others = [other for other in same_key[key.casefold()] if other != key]
        if others:
            result.issues.append(Issue(
                "artist_duplicate", "error", f"Der Artist steht mehrfach in artist_genre.yaml (auch als „{others[0]}“).",
                conflict=True))
        result.issues.extend(_entry_issues(entry, lookup))
        return result

    rows = tuple(row(entry.key, entry, etag) for entry, etag in entries)
    mapped = {norm(entry.key) for entry, _etag in entries}
    candidates = {norm(name): name for name in [*learned, *known]}
    unmapped = tuple(row(name, None, None) for key, name in candidates.items() if key not in mapped)

    genres: dict[str, str] = {}
    for entry, _etag in entries:
        for name in [entry.primary, *entry.secondary]:
            if name:
                genres.setdefault(name.casefold(), name)
    return Overview(rows, unmapped, tuple(sorted(genres.values(), key=str.casefold)),
                    tuple(dict.fromkeys(reader.errors)))


# Zuletzt berechneter Stand. Der Schluessel enthaelt Groesse, Zeit und Inode aller
# Quelldateien, sodass jede Aenderung (auch durch den Bot) neu gerechnet wird.
_cache_lock = threading.Lock()
_cached: tuple[Any, Overview] | None = None


def _signature(paths: list[Path]) -> tuple[Any, ...]:
    result = []
    for path in paths:
        try:
            stat = path.stat()
            result.append((str(path), stat.st_mtime_ns, stat.st_size, stat.st_ino))
        except OSError:
            result.append((str(path), None))
    return tuple(result)


def get_overview(mapping_dir: Path, whitelist_path: Path | None = None) -> Overview:
    """Alle Artists mit Status und Herkunft. Wirft wie list_genre_mappings() bei unlesbarer Hauptdatei."""
    global _cached
    mapping_dir = Path(mapping_dir)
    paths = [mapping_dir / name for name in _SOURCE_FILES] + ([Path(whitelist_path)] if whitelist_path else [])
    with _cache_lock:
        # Vor dem Lesen bestimmt: Aendert sich waehrenddessen etwas, gilt das Ergebnis beim naechsten Aufruf als alt.
        signature = _signature(paths)
        if _cached is None or _cached[0] != signature:
            _cached = (signature, _build(mapping_dir, whitelist_path))
        return _cached[1]
