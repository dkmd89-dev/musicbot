# services/music_intelligence/play_matching.py
# -*- coding: utf-8 -*-
"""
Ordnet Wiedergaben aus dem Verlauf den Tracks der Library zu.

Der Verlauf hält fest, was Navidrome beim Abspielen gemeldet hat. Wird eine
Datei später umbenannt, neu getaggt oder ersetzt, passen Titel oder ID nicht
mehr. Reihenfolge der Zuordnung:

  1. gleiche Navidrome-ID
  2. gleicher Artist und Titel
  3. gleicher Hauptartist, Basistitel und gleiche Version ("Song (feat. X)"
     und "Song" sind derselbe Titel, "Song" und "Song (Live)" nicht)

Kommen in Stufe 3 mehrere Tracks infrage, entscheiden Album und Dauer. Bleibt es
mehrdeutig, wird nicht zugeordnet. Der Verlauf selbst wird nie verändert.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Dict, List, Optional, Sequence, Tuple

from services.bpm.reference_text import norm_text, split_title

if TYPE_CHECKING:
    from services.music_intelligence.catalog import Catalog, Track

# Gleich lang heißt: dieselbe Aufnahme, nicht nur derselbe Titel.
_TOLERANCE_SECONDS = 5
# Solche Titel tragen auf jedem Album andere Stücke.
_GENERIC_TITLES = frozenset({"intro", "outro", "skit", "interlude", "prolog", "epilog"})
_ARTIST_SEPARATOR = re.compile(r"\s*[•;]\s*|\s+(?:feat|ft)\.?\s+", re.IGNORECASE)
_OPEN_CREDITS = re.compile(r"\s+(?:feat|ft|prod)\.\s.*$", re.IGNORECASE)

Play = Tuple[datetime, dict]


def track_key(artist: str, title: str) -> Tuple[str, str]:
    """Artist und Titel in Kleinschreibung: Schlüssel für Plays je Track."""
    return (str(artist or "").strip().casefold(), str(title or "").strip().casefold())


@dataclass(frozen=True)
class SongName:
    """Titel, zerlegt in das Stück (Artist, Basistitel) und seine Version."""

    artist: str
    base: str
    version: str

    @property
    def song(self) -> Tuple[str, str]:
        return self.artist, self.base


def song_name(artist: str, title: str) -> Optional[SongName]:
    """None, wenn nach der Normalisierung kein Artist oder Titel übrig bleibt.

    `artist` darf Gäste enthalten ("A • B"), es zählt der Hauptartist. Komma und
    "&" trennen nicht, sie gehören oft zum Namen ("Earth, Wind & Fire")."""
    main = norm_text(_ARTIST_SEPARATOR.split(str(artist or ""))[0].replace("&", " "))
    base, version, _ = split_title(_OPEN_CREDITS.sub("", str(title or "")))
    return SongName(main, base, version) if main and base else None


def _same_length(first: object, second: object) -> bool:
    return bool(first and second) and abs(float(first) - float(second)) <= _TOLERANCE_SECONDS


class MatchStatus(str, Enum):
    EXACT = "exact"          # gleiche Navidrome-ID
    MATCHED = "matched"      # über Artist und Titel gefunden
    AMBIGUOUS = "ambiguous"  # mehrere passen
    UNMATCHED = "unmatched"


@dataclass(frozen=True)
class LinkedHistory:
    """`plays`: zugeordnet. `missing`: kein passender Track in der Library.
    `ambiguous`: mehrere passende Tracks, bewusst nicht zugeordnet."""

    plays: Tuple[Tuple[datetime, "Track"], ...]
    missing: Tuple[Play, ...]
    ambiguous: Tuple[Play, ...]


class PlayMatcher:
    def __init__(self, catalog: "Catalog"):
        self._by_id: Dict[str, "Track"] = {}
        self._by_key: Dict[Tuple[str, str], "Track"] = {}
        self._by_name: Dict[SongName, List["Track"]] = defaultdict(list)
        for track in catalog.tracks:
            if track.id:
                self._by_id[track.id] = track
            self._by_key.setdefault(track.key, track)
        for track in self._by_key.values():
            name = song_name(track.primary_artist, track.title)
            if name:
                self._by_name[name].append(track)

    def match(self, entry: dict) -> Tuple[Optional["Track"], bool]:
        """(Track oder None, mehrdeutig?) zu einem Eintrag aus dem Verlauf."""
        artist, title = entry.get("artist") or "", entry.get("title") or ""
        found = self._by_id.get(str(entry.get("id") or "")) or self._by_key.get(track_key(artist, title))
        if found:
            return found, False
        name = song_name(artist, title)
        candidates = self._by_name.get(name, []) if name else []
        if len(candidates) > 1:
            album = norm_text(entry.get("album"))
            narrowed = [t for t in candidates
                        if album and norm_text(t.album) == album and _same_length(t.duration, entry.get("duration"))]
            if len(narrowed) != 1:
                return None, True
            candidates = narrowed
        return (candidates[0], False) if candidates else (None, False)

    def identify(self, entry: dict) -> Tuple[Optional["Track"], MatchStatus]:
        """Wie `match()`, nennt aber die Art der Zuordnung und ist bei "Intro" und
        Ähnlichem strenger: Hier zählt nur die ID, der Name sagt zu wenig."""
        found = self._by_id.get(str(entry.get("id") or ""))
        if found:
            return found, MatchStatus.EXACT
        name = song_name(entry.get("artist") or "", entry.get("title") or "")
        if name and name.base in _GENERIC_TITLES:
            return None, MatchStatus.UNMATCHED
        track, unclear = self.match(entry)
        if track:
            return track, MatchStatus.MATCHED
        return None, MatchStatus.AMBIGUOUS if unclear else MatchStatus.UNMATCHED

    def link(self, history: Sequence[Play]) -> LinkedHistory:
        known: Dict[tuple, Tuple[Optional["Track"], bool]] = {}
        plays, missing, ambiguous = [], [], []
        for when, entry in history:
            key = tuple(entry.get(f) for f in ("id", "artist", "title", "album", "duration"))
            if key not in known:
                known[key] = self.match(entry)
            track, unclear = known[key]
            if track:
                plays.append((when, track))
            else:
                (ambiguous if unclear else missing).append((when, entry))
        return LinkedHistory(tuple(plays), tuple(missing), tuple(ambiguous))


class HeardSongs:
    """Beantwortet, ob ein ungehörter Track in einer anderen Version schon lief.

    Sicher ist das nur bei gleichem Hauptartist und Basistitel und wenn entweder
    der Titel die Version nennt ("Song (Instrumental)") oder beide Aufnahmen
    gleich lang sind. Alles andere kann ein anderes Stück sein."""

    def __init__(self, heard_tracks: Sequence["Track"], missing: Sequence[Play]):
        self._heard: Dict[Tuple[str, str], List[Tuple[str, object]]] = defaultdict(list)
        for track in heard_tracks:
            self._add(track.primary_artist, track.title, track.duration)
        for _, entry in missing:
            self._add(entry.get("artist") or "", entry.get("title") or "", entry.get("duration"))

    def _add(self, artist: str, title: str, duration: object) -> None:
        name = song_name(artist, title)
        if name and name.base not in _GENERIC_TITLES:
            self._heard[name.song].append((name.version, duration))

    def includes(self, track: "Track") -> bool:
        name = song_name(track.primary_artist, track.title)
        if not name:
            return False
        return any(version != name.version or _same_length(duration, track.duration)
                   for version, duration in self._heard.get(name.song, ()))
