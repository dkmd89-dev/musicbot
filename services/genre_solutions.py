# services/genre_solutions.py
# -*- coding: utf-8 -*-
"""Anleitung zu einem Befund der Genre-Analyse: was ist los, was passiert heute, wie lässt es sich lösen.

Reine Beschreibung ohne Schreibzugriff. Jede Lösung nennt ihre Schritte und den Zustand davor und
danach, damit Oberflächen die Vorschau nicht selbst herleiten müssen. „Empfohlen“ ist ein Hinweis,
keine Entscheidung. Eine Lösung, die andere Regeln beschädigen würde, bleibt sichtbar, ist aber
gesperrt (`blocked` nennt den Grund).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Dict, List, Mapping, Optional, Sequence

from services.genre_resolution import GenreResolver

if TYPE_CHECKING:
    from services.genre_analysis import GenreRow

MERGE, SEPARATE = "merge", "separate"
UNFILTER, UNLIST = "unfilter", "unlist"
_MAX_NAMES = 3


@dataclass(frozen=True)
class RuleChange:
    """Eine Regel des Genres vor und nach der Lösung; gleiche Werte bedeuten: bleibt so."""

    rule: str  # alias | hierarchy | filter | artists
    before: str
    after: str


@dataclass(frozen=True)
class Solution:
    id: str  # merge | separate | unfilter | unlist | alias | subgenre | remove
    title: str
    steps: List[str]
    effect: str
    basis: str = ""
    target: Optional[str] = None
    recommended: bool = False
    destructive: bool = False  # nimmt eine bestehende Regel weg
    notes: List[str] = field(default_factory=list)
    blocked: Optional[str] = None
    changes: List[RuleChange] = field(default_factory=list)
    genres: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class Guidance:
    title: str
    summary: str
    today: List[str]
    solutions: List[Solution] = field(default_factory=list)
    todo: str = "Nichts zu tun"  # Aufgabe in einem Satz, für Listen


def _q(name: object) -> str:
    return f"„{name}“"


def _count(value: int, one: str, many: str) -> str:
    return f"{value} {one if value == 1 else many}"


def _tracks(value: int) -> str:
    return _count(value, "Track", "Tracks")


def _names(values: Sequence[str]) -> str:
    more = f" und {len(values) - _MAX_NAMES} weitere" if len(values) > _MAX_NAMES else ""
    return ", ".join(values[:_MAX_NAMES]) + more


def _old_tags(row: GenreRow) -> str:
    if not row.tracks:
        return ""
    return f" {_tracks(row.tracks)} {'behält' if row.tracks == 1 else 'behalten'} den alten Tag {_q(row.genre)}."


def _changes(row: GenreRow, **after: str) -> List[RuleChange]:
    """Alle vier Regeln des Genres; `after` nennt nur, was sich ändert."""
    if not row.in_hierarchy:
        place = "nicht enthalten"
    else:
        place = f"eigenes Genre unter {_q(row.parent)}" if row.parent else "Hauptgenre"
    before = {
        "alias": f"{row.genre} → {row.alias}" if row.alias else "kein Alias",
        "hierarchy": place,
        "filter": "wird als Nebengenre verworfen" if row.filtered else "nicht gefiltert",
        "artists": f"{_names(row.manual_artists)} → {row.genre}" if row.manual_artists else "keine",
    }
    return [RuleChange(rule, value, after.get(rule, value)) for rule, value in before.items()]


def removal_blocker(resolver: GenreResolver, genre: str) -> Optional[str]:
    """Warum `genre` nicht aus der Hierarchie genommen werden darf, sonst None.

    @example removal_blocker(resolver, "Pop")  # "„Pop“ hat noch Untergenres: Indie Pop, …"
    """
    children = [child for child, parent in resolver.hierarchy.items() if parent == genre]
    if children:
        return f"{_q(genre)} hat noch Untergenres: {_names(children)}. Bitte zuerst umhängen."
    aliases = [key for key, target in resolver.aliases.items()
               if target.lower() == genre.lower() and key != genre.lower()]
    if aliases:
        return f"Andere Aliase zeigen noch auf {_q(genre)}: {_names(aliases)}. Bitte zuerst ändern."
    return None


def merge_target(row: GenreRow, resolver: GenreResolver) -> Optional[str]:
    """Genre der Hierarchie, auf das der Alias eines Laufzeit-Konflikts zeigt."""
    if "runtime" not in row.conflict_kinds or not row.alias:
        return None
    return resolver.by_lower.get(row.normalized.lower())


def merge_blocker(row: GenreRow, resolver: GenreResolver) -> Optional[str]:
    if merge_target(row, resolver) is None:
        return f"Das Ziel {_q(row.normalized)} steht nicht in der Hierarchie."
    return removal_blocker(resolver, resolver.by_lower.get(row.key, row.genre))


def _untouched(row: GenreRow) -> List[str]:
    """Zuordnungen, die keine Lösung ändert."""
    result = []
    if row.learned_artists:
        result.append(f"Gelernte Zuordnungen nennen weiter {_q(row.genre)}: {_names(row.learned_artists)}. "
                      "Sie werden hier nicht geändert.")
    if row.channels:
        result.append(f"Channel-Zuordnungen nennen weiter {_q(row.genre)}: {_names(row.channels)}. "
                      "Sie werden hier nicht geändert.")
    return result


def _direct_assignments(row: GenreRow) -> List[str]:
    """Artist-Zuordnungen übernimmt die Laufzeit wörtlich, ohne den Alias anzuwenden."""
    artists = [*row.manual_artists, *row.learned_artists]
    if not artists:
        return []
    return [f"Ausnahme: {_names(artists)}. Dort ist {_q(row.genre)} direkt zugeordnet und wird unverändert übernommen."]


def _runtime(row: GenreRow, resolver: GenreResolver, tracks: Mapping[str, int]) -> Guidance:
    target = row.normalized
    refs = resolver.refs(target)
    own = (tracks.get(row.key, 0), len(row.manual_artists))
    other = (tracks.get(target.lower(), 0), len(refs.manual_artists))
    prefer_merge = sum(other) >= sum(own)
    blocked = merge_blocker(row, resolver)
    after_removal = resolver.without_alias(row.key).normalize(row.genre)
    rest = ["Der Filter-Konflikt bleibt danach offen."] if "filter" in row.conflict_kinds else []

    def basis(counts) -> str:
        return f"Bisher: {_tracks(counts[0])}, {_count(counts[1], 'Artist-Zuordnung', 'Artist-Zuordnungen')}"

    steps = [f"{_names(row.manual_artists)}: Zuordnung von {_q(row.genre)} auf {_q(target)} ändern"] if row.manual_artists else []
    after = {"hierarchy": "nicht enthalten"}
    if row.manual_artists:
        after["artists"] = f"{_names(row.manual_artists)} → {target}"
    merge = Solution(
        MERGE, f"{_q(target)} – beides zusammenführen", [*steps, f"{_q(row.genre)} aus der Genre-Hierarchie entfernen"],
        f"Neue Downloads bekommen {_q(target)}.{_old_tags(row)}", basis(other), target,
        recommended=prefer_merge and blocked is None, destructive=True, notes=_untouched(row), blocked=blocked,
        changes=_changes(row, **after), genres=[row.genre, target])
    separate = Solution(
        SEPARATE, f"{_q(row.genre)} – als eigenes Genre behalten", [f"Den Alias {_q(row.genre)} → {_q(target)} entfernen"],
        f"Neue Downloads mit diesem Tag bekommen {_q(after_removal)}. {_q(target)} bleibt daneben bestehen.", basis(own),
        recommended=not prefer_merge, destructive=True, notes=rest, changes=_changes(row, alias="kein Alias"),
        genres=[row.genre, target])
    place = f"ein eigenes Genre unter {_q(row.parent)}" if row.parent else "ein eigenes Hauptgenre"
    return Guidance(
        "Zwei Regeln widersprechen sich",
        f"Der Alias macht aus {_q(row.genre)} das Genre {_q(target)}, in der Hierarchie ist {_q(row.genre)} aber {place}.",
        [f"Kommt {_q(row.genre)} von MusicBrainz oder Last.fm, gewinnt der Alias: Der Track bekommt {_q(target)}.",
         *_direct_assignments(row)],
        [merge, separate],
        f"Entscheiden: {_q(target)} oder {_q(row.genre)}?")


def _filter(row: GenreRow, resolver: GenreResolver) -> Guidance:
    genre = resolver.by_lower.get(row.key, row.genre)
    later = [f"Solange Tracks den Tag tragen, erscheint {_q(row.genre)} danach als „Ohne Zuordnung“."] if row.tracks else []
    return Guidance(
        "Hierarchie und Filter widersprechen sich",
        f"{_q(row.genre)} steht in der Hierarchie, wird vom Genre-Filter aber als Nebengenre verworfen.",
        [f"Als Hauptgenre ist {_q(row.genre)} möglich, als Nebengenre verschwindet es."],
        [Solution(
            UNFILTER, f"{_q(row.genre)} verwenden", [f"{_q(row.genre)} aus dem Genre-Filter entfernen"],
            f"{_q(row.genre)} bleibt auch als Nebengenre erhalten.", f"Bisher: {_tracks(row.tracks)}",
            recommended=row.tracks > 0, destructive=True, changes=_changes(row, filter="nicht gefiltert"), genres=[row.genre]),
         Solution(
            UNLIST, f"{_q(row.genre)} ausfiltern", [f"{_q(row.genre)} aus der Genre-Hierarchie entfernen"],
            f"{_q(row.genre)} wird nicht mehr als eigenes Genre erkannt.", destructive=True, notes=[*later, *_untouched(row)],
            blocked=removal_blocker(resolver, genre), changes=_changes(row, hierarchy="nicht enthalten"), genres=[row.genre])],
        "Entscheiden: verwenden oder ausfiltern?")


def _proposal(row: GenreRow) -> Guidance:
    """Befunde mit genau einem Vorschlag: Alias, Untergenre oder Entfernen."""
    rec = row.recommendation
    target = rec.target
    basis = f"Konfidenz {round(rec.confidence * 100)} % – {rec.confidence_reason}"
    if rec.action == "alias":
        indirect = row.normalized.lower() == str(target).lower()
        return Guidance(
            "Dieses Genre ist noch nicht zugeordnet", f"{_q(row.genre)} hat keinen eigenen Eintrag. Vermutlich ist {_q(target)} gemeint.",
            [f"Neue Downloads werden schon jetzt zu {_q(target)}, aber nur, weil ein anderer Alias auf einen Teil des Namens passt."
             if indirect else f"Für {_q(row.genre)} gibt es noch keine Regel.", *_direct_assignments(row)],
            [Solution("alias", f"{_q(row.genre)} ist {_q(target)}", [f"Alias {_q(row.genre)} → {_q(target)} anlegen"],
                      f"Neue Downloads bekommen fest {_q(target)}.{_old_tags(row)}", basis, target, recommended=True,
                      changes=_changes(row, alias=f"{row.genre} → {target}"), genres=[row.genre, str(target)])],
            f"Prüfen, ob {_q(target)} gemeint ist")
    if rec.action == "subgenre":
        return Guidance(
            "Dieses Genre fehlt in der Hierarchie", f"Der Name {_q(row.genre)} passt als Untergenre zu {_q(target)}.",
            [f"{_q(row.genre)} wird bisher nicht als eigenes Genre erkannt."],
            [Solution("subgenre", f"{_q(row.genre)} unter {_q(target)} einordnen",
                      [f"{_q(row.genre)} in der Genre-Hierarchie unter {_q(target)} eintragen"],
                      f"Neue Downloads können {_q(row.genre)} bekommen. Es hat dann Vorrang vor {_q(target)}.", basis, target,
                      recommended=True, changes=_changes(row, hierarchy=f"eigenes Genre unter {_q(target)}"),
                      genres=[row.genre, str(target)])],
            f"Prüfen, ob es unter {_q(target)} gehört")
    return Guidance(
        "Dieses Genre wird nicht gebraucht", f"Kein Track nutzt {_q(row.genre)}, und nichts verweist darauf.",
        ["Es stört nicht, macht die Hierarchie aber unübersichtlicher."],
        [Solution("remove", f"{_q(row.genre)} entfernen", [f"{_q(row.genre)} aus der Genre-Hierarchie entfernen"],
                  f"Tags mit {_q(row.genre)} werden danach nicht mehr als eigenes Genre erkannt.", basis, recommended=True,
                  destructive=True, changes=_changes(row, hierarchy="nicht enthalten"), genres=[row.genre])],
        "Prüfen, ob es weg kann")


def _settled(row: GenreRow) -> Guidance:
    """Zeilen ohne offenen Befund."""
    if row.decision:
        return Guidance("Dazu gibt es schon eine Entscheidung", "Der Befund ist vermerkt und zählt nicht als offen.",
                        ["An den Regeln hat die Entscheidung nichts geändert."])
    action, target = row.recommendation.action, row.recommendation.target
    if action == "tags_stale":
        return Guidance(
            "Nichts zu tun", f"Neue Downloads mit diesem Tag bekommen {_q(target)}; vorhandene Tags sind nur alt.",
            [f"{_tracks(row.tracks)} {'trägt' if row.tracks == 1 else 'tragen'} noch den alten Tag. Das ist kein Fehler.",
             *_direct_assignments(row)])
    if action == "keep":
        return Guidance("Nichts zu tun", f"Kein Track nutzt {_q(row.genre)}, aber andere Regeln brauchen es.", list(row.recommendation.reasons))
    return Guidance("Nichts zu tun", f"{_q(row.genre)} steht in der Genre-Hierarchie.", [])


def build_guidance(row: GenreRow, resolver: GenreResolver, tracks: Dict[str, int]) -> Guidance:
    """Anleitung zu einer bewerteten Zeile. `tracks`: Zahl der Tracks je Genre in Kleinschreibung."""
    if not row.open:
        return _settled(row)
    if row.status == "CONFLICT":
        return _runtime(row, resolver, tracks) if "runtime" in row.conflict_kinds else _filter(row, resolver)
    if row.recommendation.action in ("alias", "subgenre", "remove"):
        return _proposal(row)
    return Guidance("Für dieses Genre gibt es keine Regel", f"Für {_q(row.genre)} passt keine Regel, und einen Vorschlag gibt es nicht.",
                    ["Der Tag wird keinem Genre der Hierarchie zugeordnet.", *_direct_assignments(row)],
                    todo="Selbst einordnen, behalten oder zurückstellen")
