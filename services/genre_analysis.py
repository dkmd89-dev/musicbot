# services/genre_analysis.py
# -*- coding: utf-8 -*-
"""Genre-Analyse: Navidrome-Tags gegen die Mapping-Dateien, ausschliesslich lesend.

Jede Empfehlung folgt festen Regeln. Die Konfidenz beschreibt, wie sicher die
Regel greift, nicht ob die Einordnung fachlich richtig ist. Angewendet wird nie
etwas automatisch.
"""

from __future__ import annotations

import json
import logging
import threading
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Iterable, List, Optional, Sequence, Set, Tuple

from services import mapping_check_actions as actions
from services.decision_contract import Decision, DecisionConflictError, check_reason, files_etag
from services.genre_decisions import build_genre_decision
from services.genre_resolution import SOURCE_FILES, GenreRefs, GenreResolver, GenreSourceError
from services.genre_solutions import Guidance, build_guidance
from utils.file_signature import file_signature
from utils.navidrome_db import GenreUsage, NavidromeDbUnavailable, read_genre_usage

logger = logging.getLogger(__name__)

# Status mit Handlungsbedarf -> Prueftyp in der Whitelist
_CHECK_BY_STATUS = {
    "CONFLICT": "genre_analysis_conflict",
    "POSSIBLE_DUPLICATE": "genre_analysis_duplicate",
    "POSSIBLE_ALIAS": "genre_analysis_alias",
    "POSSIBLE_SUBGENRE": "genre_analysis_subgenre",
    "UNMAPPED": "genre_analysis_unmapped",
    "UNUSED": "genre_analysis_unused",
}
_CONTRADICTION_PENALTY = 0.3
_RESTART = "Wirkt erst nach einem Bot-Neustart; vorhandene Tags in Navidrome bleiben unverändert."


@dataclass(frozen=True)
class Recommendation:
    action: str  # none | tags_stale | alias | subgenre | remove | keep | manual_review
    target: Optional[str]
    confidence: float
    confidence_reason: str
    reasons: List[str]
    sources: List[str]
    side_effects: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class GenreRow:
    genre: str
    normalized: str
    normalized_exact: str
    status: str
    flags: List[str]
    recommendation: Recommendation
    tracks: int = 0
    albums: int = 0
    artists: int = 0
    primary_tracks: int = 0
    top_artists: List[Tuple[str, int]] = field(default_factory=list)
    sample_tracks: List[str] = field(default_factory=list)
    alias: Optional[str] = None
    in_hierarchy: bool = False
    parent: Optional[str] = None
    depth: Optional[int] = None
    filtered: bool = False
    manual_artists: List[str] = field(default_factory=list)
    learned_artists: List[str] = field(default_factory=list)
    channels: List[str] = field(default_factory=list)
    topics: List[str] = field(default_factory=list)  # "alias" / "hierarchy" fuer Direktlinks
    check: Optional[str] = None
    key: str = ""
    decision: Optional[str] = None  # rejected | ignored | deferred | confirmed
    conflict_kinds: List[str] = field(default_factory=list)  # nur bei CONFLICT: runtime | filter
    guidance: Optional[Guidance] = None  # Ursache und Lösungen in Worten
    decision_dialog: Optional[Decision] = None  # nur bei offenen Befunden

    @property
    def open(self) -> bool:
        return self.check is not None and self.decision is None


@dataclass(frozen=True)
class GenreReport:
    available: bool
    message: str
    rows: Tuple[GenreRow, ...] = ()


def _squash(name: str) -> str:
    return "".join(c for c in name.casefold() if c.isalnum())


def _depth(resolver: GenreResolver, genre: str) -> int:
    depth, seen = 0, {genre}
    parent = resolver.hierarchy.get(genre)
    while parent in resolver.hierarchy and parent not in seen:
        seen.add(parent)
        depth, parent = depth + 1, resolver.hierarchy.get(parent)
    return depth


def _recommend(
    action: str, confidence: float, basis: str, reasons: Sequence[str], sources: Sequence[str],
    *, target: Optional[str] = None, side_effects: Sequence[str] = (), contradictions: Sequence[str] = (),
) -> Recommendation:
    if contradictions:
        confidence = max(0.0, confidence - _CONTRADICTION_PENALTY)
        basis = f"{basis} Abzug {_CONTRADICTION_PENALTY} wegen Widerspruch: {'; '.join(contradictions)}."
    return Recommendation(action, target, round(confidence, 2), basis, [*reasons],
                          list(dict.fromkeys(sources)), [*side_effects])


def _contradictions(resolver: GenreResolver, name: str, refs: GenreRefs) -> List[str]:
    result = []
    if name.lower() in resolver.filters:
        result.append("der Name steht im Genre-Filter")
    if refs:
        result.append("der Name wird in Artist- oder Channel-Zuordnungen als Genre verwendet")
    return result


def _conflict_kinds(resolver: GenreResolver, genre: str) -> List[str]:
    """Ursachen eines Widerspruchs: `runtime` (Laufzeit schreibt um), `filter` (Untergenre im Filter)."""
    kinds = []
    if resolver.normalize(genre).lower() != genre.lower():
        kinds.append("runtime")
    if genre.lower() in resolver.filters and resolver.hierarchy.get(genre) is not None:
        kinds.append("filter")
    return kinds


def _conflict_reasons(resolver: GenreResolver, genre: str) -> Tuple[List[str], List[str]]:
    """Widersprueche eines Hierarchie-Genres: (Begruendungen, Quellen)."""
    reasons, sources = [], []
    kinds = _conflict_kinds(resolver, genre)
    if "runtime" in kinds:
        normalized = resolver.normalize(genre)
        deeper = ""
        target = resolver.by_lower.get(normalized.lower())
        if target is not None and _depth(resolver, target) < _depth(resolver, genre):
            deeper = " und damit durch ein flacheres Genre ersetzt"
        reasons.append(f"Externe Tags '{genre}' werden zur Laufzeit zu '{normalized}' umgeschrieben{deeper}.")
        sources += ["genre_aliases.yaml", "genre_hierarchy.yaml"]
    if "filter" in kinds:
        reasons.append(f"'{genre}' ist ein Untergenre der Hierarchie und steht zugleich im Genre-Filter.")
        sources += ["genre_filters.yaml", "genre_hierarchy.yaml"]
    return reasons, sources


def _conflict(reasons: List[str], sources: List[str]) -> Recommendation:
    return _recommend(
        "manual_review", 0.0, "Widersprüchliche Regeln: keine automatische Einordnung.", reasons, sources,
        side_effects=["Die Laufzeit-Normalisierung wird durch diese Analyse nicht geändert."])


def _classify(
    resolver: GenreResolver, name: str, refs: GenreRefs, squashed: dict,
) -> Tuple[str, List[str], Recommendation]:
    """Status, Flags und Empfehlung eines verwendeten Tags; die erste zutreffende Regel gilt."""
    low = name.lower()
    genre = resolver.by_lower.get(low)
    if genre is not None:
        reasons, sources = _conflict_reasons(resolver, genre)
        if reasons:
            return "CONFLICT", [], _conflict(reasons, sources)
        flags = ["VARIANT"] if genre != name else []
        return "MAPPED", flags, _recommend(
            "none", 1.0, "Exakter Eintrag in der Hierarchie.",
            [f"'{name}' steht in der Genre-Hierarchie."], ["genre_hierarchy.yaml"])

    alias = resolver.aliases.get(low)
    if alias is not None:
        return "MAPPED", ["STALE_TAG"], _recommend(
            "tags_stale", 1.0, "Exakter Alias.",
            [f"Das Mapping wirkt bereits ('{name}' → '{alias}'), der Tag in Navidrome ist alt."],
            ["genre_aliases.yaml", "Navidrome"], target=alias,
            side_effects=["Ein weiterer Alias ändert nichts; die Tags selbst werden hier nicht geschrieben."])

    matches = squashed.get(_squash(name), [])
    if len(matches) == 1:
        target = matches[0]
        return "POSSIBLE_DUPLICATE", [], _recommend(
            "alias", 0.95, "Gleich bis auf Leer- und Satzzeichen.",
            [f"'{name}' und '{target}' unterscheiden sich nur in der Schreibweise."],
            ["genre_hierarchy.yaml", "Navidrome"], target=target, side_effects=[_RESTART],
            contradictions=_contradictions(resolver, name, refs))

    # Diese Regel geht dem Teilwort-Alias vor: das Ende eines Namens ist die stärkere Aussage.
    words = name.split()
    for start in range(1, len(words)):
        parent = resolver.by_lower.get(" ".join(words[start:]).lower())
        if parent is None:
            continue
        side_effects = [_RESTART, "Die Tiefe im Baum ist die Priorität: das neue Genre gewinnt vor dem Elternteil."]
        return "POSSIBLE_SUBGENRE", [], _recommend(
            "subgenre", 0.6, "Der Name endet auf ein Genre der Hierarchie.",
            [f"'{name}' ist eine nähere Bestimmung von '{parent}'."],
            ["genre_hierarchy.yaml", "Navidrome"], target=parent, side_effects=side_effects,
            contradictions=_contradictions(resolver, name, GenreRefs()))

    normalized = resolver.normalize(name)
    target = resolver.by_lower.get(normalized.lower())
    if normalized.lower() != low and target is not None:
        return "POSSIBLE_ALIAS", [], _recommend(
            "alias", 0.5, "Nur ein Teilwort-Treffer eines Alias.",
            [f"Ein Alias trifft als ganzes Wort in '{name}' und führt zu '{target}'."],
            ["genre_aliases.yaml", "Navidrome"], target=target, side_effects=[_RESTART],
            contradictions=_contradictions(resolver, name, refs))

    reasons = [f"Für '{name}' gibt es weder Hierarchie-Eintrag noch Alias, und keine Regel trifft."]
    if low in resolver.filters:
        reasons.append("Der Name steht im Genre-Filter und wird als Secondary-Genre verworfen.")
    return "UNMAPPED", [], _recommend(
        "manual_review", 0.0, "Zu wenig Information für eine Einordnung.", reasons,
        ["genre_hierarchy.yaml", "genre_aliases.yaml", "Navidrome"])


def _classify_unused(resolver: GenreResolver, genre: str, refs: GenreRefs) -> Tuple[str, Recommendation]:
    reasons, sources = _conflict_reasons(resolver, genre)
    if reasons:
        return "CONFLICT", _conflict(reasons, sources)

    keep = []
    if resolver.hierarchy.get(genre) is None:
        keep.append("Wurzel-Genre")
    if any(parent == genre for parent in resolver.hierarchy.values()):
        keep.append("hat Untergenres")
    if any(str(target).lower() == genre.lower() for target in resolver.aliases.values()):
        keep.append("ist Ziel eines Alias")
    if refs:
        keep.append("wird in Artist- oder Channel-Zuordnungen verwendet")
    sources = ["genre_hierarchy.yaml", "Navidrome"]
    if keep:
        return "UNUSED", _recommend(
            "keep", 1.0, "Abhängigkeiten vorhanden.",
            [f"Kein Track trägt '{genre}', aber das Genre bleibt nötig: {', '.join(keep)}."], sources)
    return "UNUSED", _recommend(
        "remove", 0.7, "Kein Track, keine Untergenres, keine Referenz.",
        [f"'{genre}' wird weder verwendet noch referenziert."], sources,
        side_effects=[_RESTART, f"Externe Tags '{genre}' werden danach nicht mehr als eigenes Genre erkannt."],
        contradictions=["der Name steht im Genre-Filter"] if genre.lower() in resolver.filters else [])


def _row(resolver: GenreResolver, name: str, status: str, flags: List[str],
         recommendation: Recommendation, refs: GenreRefs, usage: Optional[GenreUsage]) -> GenreRow:
    genre = resolver.by_lower.get(name.lower())
    topics = []
    if status in ("POSSIBLE_ALIAS", "POSSIBLE_DUPLICATE") or "STALE_TAG" in flags or (
            status == "CONFLICT" and "genre_aliases.yaml" in recommendation.sources):
        topics.append("alias")
    if status in ("POSSIBLE_SUBGENRE", "UNUSED", "CONFLICT"):
        topics.append("hierarchy")
    # Ein ungenutztes Genre, das bleiben muss, ist kein offener Punkt.
    check = None if recommendation.action == "keep" else _CHECK_BY_STATUS.get(status)
    counts = dict(tracks=usage.tracks, albums=usage.albums, artists=usage.artists,
                  primary_tracks=usage.primary_tracks, top_artists=list(usage.top_artists),
                  sample_tracks=list(usage.sample_tracks)) if usage else {}
    return GenreRow(
        genre=name, normalized=resolver.normalize(name), normalized_exact=resolver.normalize_exact(name),
        status=status, flags=flags, recommendation=recommendation,
        alias=resolver.aliases.get(name.lower()), in_hierarchy=genre is not None,
        parent=resolver.hierarchy.get(genre) if genre else None,
        depth=_depth(resolver, genre) if genre else None, filtered=name.lower() in resolver.filters,
        manual_artists=refs.manual_artists, learned_artists=refs.learned_artists, channels=refs.channels,
        topics=topics, check=check, key=name.lower(),
        conflict_kinds=_conflict_kinds(resolver, genre) if status == "CONFLICT" and genre else [], **counts)


def _confirmed_entries(path: Optional[Path]) -> List[dict]:
    """Bestaetigungen einer Whitelist; eine unlesbare Datei bestaetigt nichts."""
    if path is None or not Path(path).is_file():
        return []
    try:
        entries = json.loads(Path(path).read_text(encoding="utf-8")).get("confirmed", [])
        return [e for e in entries if isinstance(e, dict)]
    except (OSError, ValueError, AttributeError) as exc:
        logger.warning("Genre-Analyse: Whitelist %s nicht lesbar: %s", Path(path).name, exc)
        return []


def _decision(row: GenreRow, confirmed: List[dict]) -> Optional[str]:
    """Entscheidung zum Befund, bei Konflikten auch die Bestaetigung aus der Konsistenzpruefung."""
    for entry in confirmed:
        if entry.get("check") == row.check and str(entry.get("key", "")).lower() == row.key:
            return entry.get("reason") or "confirmed"
    if row.status != "CONFLICT":
        return None
    elsewhere: Set[Tuple[Any, str]] = {(e.get("check"), str(e.get("key", "")).lower()) for e in confirmed}
    known = {("genre_alias_shadows_genre", row.key), ("genre_filter_child_genre", row.key)}
    return "confirmed" if elsewhere & known else None


def analyze_genres(
    mapping_dir: Path, usage: Iterable[GenreUsage], *,
    whitelist_path: Optional[Path] = None,
) -> List[GenreRow]:
    """Bewertet alle verwendeten Tags und alle ungenutzten Hierarchie-Genres.

    @example analyze_genres(Path("mapping"), read_genre_usage(db))[0].status
    """
    resolver = GenreResolver(mapping_dir)
    usage = list(usage)
    squashed: dict[str, List[str]] = {}
    for genre in resolver.hierarchy:
        squashed.setdefault(_squash(genre), []).append(genre)
    spellings: dict[str, set] = {}
    for item in usage:
        spellings.setdefault(_squash(item.name), set()).add(item.name)

    rows = []
    for item in usage:
        refs = resolver.refs(item.name)
        status, flags, recommendation = _classify(resolver, item.name, refs, squashed)
        if len(spellings[_squash(item.name)]) > 1 and "VARIANT" not in flags:
            flags = [*flags, "VARIANT"]
        rows.append(_row(resolver, item.name, status, flags, recommendation, refs, item))
    used = {item.name.lower() for item in usage}
    for genre in sorted(resolver.hierarchy, key=str.casefold):
        if genre.lower() in used:
            continue
        refs = resolver.refs(genre)
        status, recommendation = _classify_unused(resolver, genre, refs)
        rows.append(_row(resolver, genre, status, [], recommendation, refs, None))

    confirmed = _confirmed_entries(whitelist_path)
    rows = [replace(row, decision=_decision(row, confirmed)) if row.check else row for row in rows]
    # Schreibweisen desselben Genres zählen für die Empfehlung zusammen.
    tracks: Counter = Counter()
    for row in rows:
        tracks[row.key] += row.tracks
    rows = [replace(row, guidance=build_guidance(row, resolver, tracks)) for row in rows]
    etag = files_etag(mapping_dir, SOURCE_FILES)
    return [replace(row, decision_dialog=build_genre_decision(row, resolver, etag)) for row in rows]


# Zuletzt berechneter Stand. Der Schluessel enthaelt alle Quelldateien, sodass jede
# Aenderung an Datenbank, Mappings oder Whitelist neu gerechnet wird.
_cache_lock = threading.Lock()
_cached: Optional[Tuple[Any, GenreReport]] = None


def get_report(
    mapping_dir: Path, db_path: str, *,
    whitelist_path: Optional[Path] = None,
) -> GenreReport:
    """Gecachte Analyse; ohne lesbare Datenbank oder Mappings `available=False` statt Fehler."""
    global _cached
    mapping_dir = Path(mapping_dir)
    paths = [mapping_dir / name for name in SOURCE_FILES]
    if whitelist_path:
        paths.append(Path(whitelist_path))
    if db_path:
        paths += [Path(db_path), Path(f"{db_path}-wal")]
    with _cache_lock:
        signature = (str(db_path), file_signature(paths))
        if _cached is not None and _cached[0] == signature:
            return _cached[1]
        try:
            rows = analyze_genres(mapping_dir, read_genre_usage(db_path),
                                  whitelist_path=whitelist_path)
        except (NavidromeDbUnavailable, GenreSourceError) as exc:
            return GenreReport(False, str(exc))  # nicht cachen: kann sich ohne Dateiaenderung erholen
        report = GenreReport(True, "", tuple(rows))
        _cached = (signature, report)
        return report


def record_decision(
    mapping_dir: Path, db_path: str, *, whitelist_path: Path,
    check: str, key: str, reason: str, note: str = "", etag: Optional[str] = None,
) -> dict:
    """Vermerkt Ablehnen/Ignorieren/Zurueckstellen, aber nur fuer einen aktuell bestehenden Befund.

    Verlangt die Entscheidung eine Begruendung (`note`), wird sie ohne nicht gespeichert.
    """
    report = get_report(mapping_dir, db_path, whitelist_path=whitelist_path)
    if not report.available:
        raise actions.WhitelistActionError(report.message)
    row = next((row for row in report.rows if row.check == check and row.key == key), None)
    if row is None:
        raise actions.WhitelistActionError(
            "Der Befund ist in der aktuellen Analyse nicht mehr vorhanden. Bitte die Analyse aktualisieren.")
    dialog = row.decision_dialog
    if dialog is not None:
        if etag is not None and etag != dialog.etag:
            raise DecisionConflictError("Die Mapping-Dateien wurden zwischenzeitlich geändert. Es wurde nichts gespeichert.")
        option = next((o for o in dialog.options if o.run.get("reason") == reason), None)
        if option is not None:
            check_reason(option, note)
    return actions.set_decision(whitelist_path, check, key, reason)


def revoke_decision(whitelist_path: Path, check: str, key: str) -> dict:
    """Macht einen vermerkten Befund wieder offen."""
    if check not in actions.GENRE_ANALYSIS_CHECKS:
        raise actions.WhitelistActionError("Unbekannter Prüftyp.")
    return actions.remove_confirmation(whitelist_path, check, key)
