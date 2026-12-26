# services/genre_decisions.py
# -*- coding: utf-8 -*-
"""Entscheidungsdialog zu einem offenen Befund der Genre-Analyse (reine Beschreibung).

Die Lösungen und ihre Wirkung stammen aus services/genre_solutions.py. Hier kommen nur
Empfehlung, Prüfschritte und die Optionen ohne Regeländerung dazu.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional, Tuple

from services import decision_contract as dc
from services.genre_candidates import MAX_CANDIDATES, containing
from services.genre_resolution import GenreResolver
from services.genre_solutions import direct_assignments

if TYPE_CHECKING:
    from services.genre_analysis import GenreRow

# Ab hier beruht ein Vorschlag auf einem eindeutigen Namensvergleich, darunter auf einem Teiltreffer.
_RULE_CONFIDENCE = 0.9
_TITLES = {
    "CONFLICT": "Widersprüchliche Genre-Regeln", "POSSIBLE_DUPLICATE": "Schreibvariante eines Genres",
    "POSSIBLE_ALIAS": "Möglicher Alias", "POSSIBLE_SUBGENRE": "Mögliches Untergenre",
    "UNMAPPED": "Ohne Zuordnung", "UNUSED": "Unbenutztes Genre",
}
_LABELS = {"alias": "Als Alias zuordnen", "subgenre": "Als Subgenre einordnen", "remove": "Aus der Hierarchie löschen"}


def _solutions(row: GenreRow) -> List[dc.Option]:
    options = []
    for solution in row.guidance.solutions:
        changed = [change for change in solution.changes if change.before != change.after]
        options.append(dc.Option(
            id=solution.id, label=_LABELS.get(solution.id, solution.title), kind=dc.MUTATE_GENRE,
            effect=" ".join([solution.effect, *solution.notes]),
            diff=dc.Diff("; ".join(c.before for c in changed), "; ".join(c.after for c in changed)),
            run={"via": "solution", "solution": solution.id, "target": solution.target},
            destructive=solution.destructive, blocked=solution.blocked))
    return options


def _unchanged(row: GenreRow) -> List[dc.Option]:
    """Optionen, die nur den Befund vermerken."""
    before = "Befund offen"
    keep = "So lassen" if row.status == "CONFLICT" else "Eigenständig behalten"
    run = lambda reason: {"via": "genre-decision", "reason": reason}  # noqa: E731
    return [
        dc.Option(dc.DEFER, "Zurückstellen", dc.NOOP, "Keine Regel ändert sich. Der Befund lässt sich jederzeit wieder öffnen.",
                  dc.Diff(before, "Befund zurückgestellt, Regeln unverändert"), run("deferred")),
        dc.Option("keep", keep, dc.NOOP, "Keine Regel ändert sich. Das Genre bleibt, wie es ist.",
                  dc.Diff(before, "Befund entschieden, Regeln unverändert"), run("rejected")),
        dc.Option("ignore", "Ignorieren", dc.IGNORE, "Für falsche oder bedeutungslose Tags. Gespeichert wird nur die Entscheidung.",
                  dc.Diff(before, "Befund ignoriert, Regeln unverändert"), run("ignored")),
    ]


def _recommend(row: GenreRow, options: List[dc.Option], candidates: List[str]) -> Tuple[str, str, str]:
    """(Option, Sicherheit, Begründung)"""
    data = f"{row.tracks} Track(s) bei {row.artists} Artist(s)"
    if row.status == "CONFLICT":
        best = next((s for s in row.guidance.solutions if s.recommended and not s.blocked), None)
        if best:
            return best.id, dc.HEURISTIC, f"Bisher überwiegt diese Verwendung. {best.basis}."
        return dc.DEFER, dc.NONE, "Die Regeln widersprechen sich, und die Daten sprechen für keine Lösung."
    if row.status == "UNUSED":
        return dc.DEFER, dc.FALLBACK, (
            "Kein Track trägt das Genre, und nichts verweist darauf. Ob es noch gebraucht wird, sagt keine Regel; "
            "deshalb gilt die vorsichtige Vorgabe.")
    rec = row.recommendation
    direct = next((o for o in options if o.id in ("alias", "subgenre") and not o.blocked), None)
    if direct:
        confidence = dc.RULE if rec.confidence >= _RULE_CONFIDENCE else dc.HEURISTIC
        return direct.id, confidence, f"{' '.join(rec.reasons)} {rec.confidence_reason}"
    if row.filtered:
        owners = [*row.manual_artists, *row.learned_artists, *row.channels]
        if owners:
            return dc.DEFER, dc.HEURISTIC, (
                f"Der Genre-Filter führt „{row.genre}“ als unbrauchbar, aber {', '.join(owners[:3])}"
                f"{' und weitere' if len(owners) > 3 else ''} ordnet es direkt zu. Zuerst dort entfernen oder ersetzen; "
                "sonst entsteht der Tag bei neuen Downloads wieder.")
        return "ignore", dc.RULE, (
            f"Der Genre-Filter führt „{row.genre}“ als unbrauchbar, und nichts ordnet es zu. Vorhanden sind nur alte Tags.")
    hint = (f" Ähnlich {'heißt' if len(candidates) == 1 else 'heißen'} {', '.join(candidates)}; "
            "was gemeint ist, ist nicht belegt." if candidates else "")
    return dc.DEFER, dc.FALLBACK, f"Keine Regel trifft zu, und die Datenbasis ist {data}.{hint}"


def _trace(row: GenreRow, candidates: List[str]) -> List[str]:
    exact = row.normalized_exact if row.normalized_exact.lower() != row.genre.lower() else None
    trace = [
        f"Hierarchie: {'Eintrag vorhanden' if row.in_hierarchy else 'kein Eintrag'}",
        f"Exakter Alias: {row.alias or exact or 'kein Treffer'}",
        f"Laufzeit-Auflösung: {row.genre} → {row.normalized}",
        f"Genre-Filter: {'enthalten' if row.filtered else 'nicht enthalten'}",
        f"Datenbasis: {row.tracks} Track(s), {row.artists} Artist(s)",
        f"Zuordnungen: {len(row.manual_artists)} manuell, {len(row.learned_artists)} gelernt, {len(row.channels)} Kanäle",
    ]
    if row.status == "UNMAPPED":
        trace.append(f"Genres mit diesem Wort: {', '.join(candidates) or 'keine'}")
    return trace


def build_genre_decision(row: GenreRow, resolver: GenreResolver, etag: str) -> Optional[dc.Decision]:
    """Dialog zu einer bewerteten Zeile; None, wenn es nichts zu entscheiden gibt.

    @example build_genre_decision(row, resolver, etag).recommended_option_id  # "defer"
    """
    if not row.open or row.guidance is None:
        return None
    candidates = containing(row.genre, resolver.hierarchy)[:MAX_CANDIDATES] if row.status == "UNMAPPED" else []
    options = _solutions(row) + [dc.Option(
        f"alias:{target}", f"Als Alias zu „{target}“ zuordnen", dc.MUTATE_GENRE,
        " ".join([f"Neue Downloads mit „{row.genre}“ bekommen „{target}“. Vorhandene Tags bleiben unverändert.",
                  *direct_assignments(row)]),
        dc.Diff("kein Alias", f"{row.genre} → {target}"),
        {"via": "solution", "solution": "alias", "target": target},
    ) for target in candidates] + _unchanged(row)
    recommended, confidence, reason = _recommend(row, options, candidates)
    return dc.build_decision(
        finding_type=_TITLES.get(row.status, row.status), severity="error" if row.status == "CONFLICT" else "warning",
        subject=row.genre, sources=row.recommendation.sources, etag=etag, recommended=recommended,
        confidence=confidence, reason=reason, rule_trace=_trace(row, candidates), options=options)
