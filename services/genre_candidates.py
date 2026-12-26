# services/genre_candidates.py
# -*- coding: utf-8 -*-
"""Welche Genres der Hierarchie mit einem unbekannten Namen gemeint sein könnten.

Reiner Namensvergleich ohne Dateizugriff. Er belegt nur eine Schreibvariante; alle übrigen
Treffer sind Kandidaten, zwischen denen ein Mensch entscheidet.
"""

from __future__ import annotations

from typing import Iterable, List, NamedTuple, Optional

MAX_CANDIDATES = 3


class Suggestion(NamedTuple):
    variant: Optional[str]  # gleich bis auf Leer-, Satzzeichen und Groß-/Kleinschreibung
    similar: List[str]  # enthalten den Namen als ganzes Wort („UK Garage“ zu „Garage“)
    broader: Optional[str]  # Genre, auf das der Name endet („Indie Pop“ zu „Dark Indie Pop“)

    @property
    def names(self) -> List[str]:
        """Kandidaten für die Auswahl, der beste zuerst."""
        return list(dict.fromkeys(filter(None, [self.variant, *self.similar[:MAX_CANDIDATES], self.broader])))


def squash(name: str) -> str:
    return "".join(c for c in name.casefold() if c.isalnum())


def containing(name: str, genres: Iterable[str]) -> List[str]:
    """Genres, die den Namen als ganzes Wort oder ganze Wortfolge enthalten."""
    words = name.casefold().split()
    size = len(words)

    def contains(genre: str) -> bool:
        parts = genre.casefold().split()
        return len(parts) > size and any(parts[i:i + size] == words for i in range(len(parts) - size + 1))

    return sorted(filter(contains, genres), key=str.casefold) if words else []


def suggest(name: str, genres: Iterable[str]) -> Suggestion:
    """@example suggest("Garage", ["UK Garage", "Pop"]).similar  # ["UK Garage"]"""
    genres = list(genres)
    squashed = squash(name)
    variants = [genre for genre in genres if squashed and squash(genre) == squashed]
    by_fold = {genre.casefold(): genre for genre in genres}
    words = name.casefold().split()
    broader = next((by_fold[tail] for start in range(1, len(words))
                    if (tail := " ".join(words[start:])) in by_fold), None)
    return Suggestion(variants[0] if len(variants) == 1 else None, containing(name, genres), broader)
