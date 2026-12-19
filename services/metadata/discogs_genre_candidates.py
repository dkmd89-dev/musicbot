# services/metadata/discogs_genre_candidates.py
# -*- coding: utf-8 -*-
"""
Reine Auswahllogik: aus Discogs-Genre-Evidenz werden Secondary-Genre-Kandidaten.

Bewusst ohne Datei-/Netzwerkzugriff und ohne schwere Imports, damit sowohl der
Updater für artist_genre.yaml als auch der AutoLearnManager dieselben Regeln
verwenden können.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

# Ein Genre/Style gilt erst ab dieser Zahl unabhängiger Discogs-Releases als
# belastbar; ein einzelner Release-Tag kann Zufall oder Fehltagging sein.
MIN_OBSERVATIONS = 2

# Schutz vor unkontrolliertem Wachsen gepflegter Listen: Discogs vergibt
# pro Release viele Styles.
MAX_ADDITIONS_PER_RUN = 3
MAX_SECONDARY_TOTAL = 8


# Top-Level-Kategorien von Discogs, die Sammelbegriffe statt nutzbarer Genres
# sind: In der Genre-Hierarchie des Projekts gibt es sie nicht, und sie wären
# als Secondary-Genre in artist_genre.yaml unbrauchbar. Die übrigen Discogs-
# Kategorien (Pop, Rock, Jazz, ...) laufen über die Ignorier-Liste bzw. sind
# gängige Genre-Namen.
DISCOGS_UMBRELLA_GENRES = frozenset({
    "folk, world, & country",
    "funk / soul",
    "stage & screen",
    "non-music",
    "children's",
    "brass & military",
})


def tidy_genre_name(name: str) -> str:
    """Bereinigt nur Leerraum und lässt den Discogs-Namen sonst unverändert.

    Die Alias-Normalisierung der Genre-Pipeline ist hier bewusst NICHT
    gewünscht: sie bildet Sub-Genres auf Oberbegriffe ab ("Trap" und
    "Cloud Rap" -> "Hip Hop"), die spezifischen Styles sollen aber als
    Secondary-Genre erhalten bleiben.
    """
    return " ".join(str(name).split())


def _count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value


def select_candidates(
    genre_evidence: Any,
    normalize_genre: Callable[[str], str],
    ignore_secondary: Iterable[str],
    min_observations: int = MIN_OBSERVATIONS,
) -> List[str]:
    """
    Liefert normalisierte Genre-Namen, die Discogs mindestens
    `min_observations`-mal getaggt hat (Genres UND Styles), absteigend nach
    Häufigkeit.

    - `normalize_genre` bereinigt die Namen (siehe tidy_genre_name).
    - Was die Pipeline als Secondary ignoriert (genre_filters.yaml,
      IGNORE_SECONDARY, z. B. "pop"), wird auch hier nicht vorgeschlagen; die
      Prüfung erfolgt gegen den Discogs-Namen, nicht gegen einen Alias.
    - Discogs-Sammelbegriffe (DISCOGS_UMBRELLA_GENRES) werden nie vorgeschlagen.
    - Dasselbe Genre als Genre und als Style zählt einmal (Maximum, keine
      Summe): beide Zähler stammen aus denselben Releases.
    """
    if not isinstance(genre_evidence, dict):
        return []

    ignored: Set[str] = {str(item).strip().casefold() for item in ignore_secondary}
    ignored |= DISCOGS_UMBRELLA_GENRES
    best: Dict[str, Tuple[str, int]] = {}

    for field in ("genres", "styles"):
        counts = genre_evidence.get(field)
        if not isinstance(counts, dict):
            continue
        for raw_name, raw_count in counts.items():
            count = _count(raw_count)
            if not isinstance(raw_name, str) or count < 1:
                continue
            if raw_name.strip().casefold() in ignored:
                continue
            name = normalize_genre(raw_name)
            if not isinstance(name, str) or not name.strip():
                continue
            name = name.strip()
            fold = name.casefold()
            if fold in ignored:
                continue
            previous = best.get(fold)
            if previous is None or count > previous[1]:
                best[fold] = (name, count)

    selected = [item for item in best.values() if item[1] >= min_observations]
    selected.sort(key=lambda item: (-item[1], item[0].casefold()))
    return [name for name, _ in selected]


def pick_new_secondary_genres(
    candidates: Iterable[str],
    primary: str,
    secondary: Iterable[str],
    already_offered: Optional[Iterable[str]] = None,
    max_additions: int = MAX_ADDITIONS_PER_RUN,
    max_total: int = MAX_SECONDARY_TOTAL,
) -> List[str]:
    """
    Wählt aus `candidates` die Genres, die noch nirgends stehen: weder als
    Primary, noch in Secondary, noch in der Historie bereits von Discogs
    angebotener Genres (so kommt ein vom Nutzer entferntes Genre nicht
    zurück). Begrenzt auf `max_additions` je Lauf und `max_total` Einträge.
    """
    current = [str(item).strip() for item in secondary if str(item).strip()]
    seen: Set[str] = {str(primary or "").strip().casefold()}
    seen.update(item.casefold() for item in current)
    seen.update(str(item).strip().casefold() for item in (already_offered or []))

    limit = min(max_additions, max_total - len(current))
    if limit <= 0:
        return []

    picked: List[str] = []
    for candidate in candidates:
        name = str(candidate).strip()
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        picked.append(name)
        if len(picked) >= limit:
            break
    return picked
