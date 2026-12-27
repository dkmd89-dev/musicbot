# services/music_intelligence/hybrid.py
# -*- coding: utf-8 -*-
"""
Verbindet die lokale Rangliste ähnlicher Tracks mit der von AudioMuse und ordnet
Klangverläufe. Reines Rechnen: keine Dateien, kein Netzwerk, keine Uhrzeit.

Zusammengeführt werden Ränge, nicht Werte (Reciprocal Rank Fusion). Der lokale
Wert und der Klangabstand haben keine gemeinsame Skala:

    Wert(Track) = Σ  Gewicht(Quelle) / (k + Rang(Quelle, Track))
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from typing import Dict, List, Optional, Sequence, Tuple

from services.music_intelligence.audio_similarity import Candidate
from services.music_intelligence.catalog import Track
from services.music_intelligence.discovery import NOTHING_DISMISSED, Dismissed
from services.music_intelligence.track_picks import SIMILAR_LIMIT, SIMILAR_PER_ARTIST, is_refused, is_short, song_of

FLOW_PER_ARTIST = 3
_FLOW_MAX_SHIFT = 2
_UNKNOWN_BPM_GAP = 20  # fehlt ein Tempo, zählt der Übergang wie ein mittlerer


@dataclass(frozen=True)
class FusionSettings:
    """`k`: je kleiner, desto stärker zählen die vordersten Plätze einer einzelnen Liste.
    Mit 20 kommen die klanglich nächsten Tracks nach vorn, auch wenn die lokale Liste sie
    nicht nennt; mit dem oft üblichen Wert 60 stünden fast nur Übereinstimmungen vorn.
    `candidates`: so viele Tracks je Quelle gehen ein."""

    k: float = 20.0
    weight_local: float = 1.0
    weight_audio: float = 1.0
    candidates: int = 100

    def __post_init__(self) -> None:
        if not all(math.isfinite(v) for v in (self.k, self.weight_local, self.weight_audio)):
            raise ValueError("k und Gewichte müssen endliche Zahlen sein")
        if self.k <= 0 or self.candidates < 1:
            raise ValueError("k und die Zahl der Kandidaten müssen größer als 0 sein")
        if min(self.weight_local, self.weight_audio) < 0 or not (self.weight_local or self.weight_audio):
            raise ValueError("Gewichte dürfen nicht negativ und nicht beide 0 sein")


@dataclass(frozen=True)
class FusedTrack:
    """Ränge ab 1; None, wenn die Quelle den Track nicht nennt."""

    track: Track
    score: float
    local_rank: Optional[int]
    audio_rank: Optional[int]


@dataclass(frozen=True)
class FlowStep:
    """`direct`: AudioMuse hat diesen Track unmittelbar hinter den vorigen gesetzt.
    Nur dann ist der Klangübergang zwischen beiden belegt."""

    track: Track
    direct: bool


def usable(
    tracks: Sequence[Track], base: Optional[Track], *, use_likes: bool = False, dismissed: Dismissed = NOTHING_DISMISSED,
) -> List[Track]:
    """Ohne den Ausgangstrack (falls es einen gibt), ohne Abgelehntes und sehr Kurzes, jedes Stück nur in der vordersten Version."""
    seen, result = {song_of(base)} if base else set(), []
    for track in tracks:
        song = song_of(track)
        if song not in seen and not is_short(track) and not is_refused(track, dismissed, use_likes):
            seen.add(song)
            result.append(track)
    return result


def fuse(
    local: Sequence[Track], audio: Sequence[Track], settings: FusionSettings = FusionSettings(),
) -> List[FusedTrack]:
    """Eine Rangliste aus zwei bereits mit `usable()` bereinigten Listen.

    Stehen von einem Stück verschiedene Versionen in den Listen, bleibt die mit dem
    besseren Wert; ihre Beiträge werden nicht addiert.

    @example
        fuse(usable(local, base), usable(audio, base))[:12]
    """
    tracks: Dict[tuple, Track] = {}
    ranks: List[Dict[tuple, int]] = []
    for source in (local, audio):
        rank = {track.key: number for number, track in enumerate(source[:settings.candidates], 1)}
        ranks.append(rank)
        for track in source[:settings.candidates]:
            tracks.setdefault(track.key, track)

    fused = []
    for key, track in tracks.items():
        first, second = ranks[0].get(key), ranks[1].get(key)
        score = sum(weight / (settings.k + rank) for weight, rank in
                    ((settings.weight_local, first), (settings.weight_audio, second)) if rank)
        if score:  # eine Quelle mit Gewicht 0 bringt keine eigenen Tracks ein
            fused.append(FusedTrack(track, score, first, second))
    fused.sort(key=lambda f: (-f.score, min(r for r in (f.local_rank, f.audio_rank) if r), f.track.key))

    seen, result = set(), []
    for item in fused:
        song = song_of(item.track)
        if song not in seen:
            seen.add(song)
            result.append(item)
    return result


def limit_per_artist(ranked: Sequence[FusedTrack], per_artist: int = SIMILAR_PER_ARTIST) -> List[FusedTrack]:
    counts: Counter = Counter()
    result = []
    for item in ranked:
        artist = item.track.primary_artist.casefold()
        if counts[artist] < per_artist:
            counts[artist] += 1
            result.append(item)
    return result


def limit_participation(tracks: Sequence[Track], base: Optional[Track], per_artist: int = FLOW_PER_ARTIST) -> List[Track]:
    """Höchstens `per_artist` Tracks mit demselben Artist, auch als Gast. `base` zählt mit,
    denn eine Playlist aus dem Klangverlauf beginnt mit ihm."""
    counts = Counter({artist.casefold() for artist in base.artists} if base else ())
    result = []
    for track in tracks:
        artists = {artist.casefold() for artist in track.artists}
        if all(counts[artist] < per_artist for artist in artists):
            counts.update(artists)
            result.append(track)
    return result


def _tempo_gap(previous: Track, following: Track) -> int:
    if previous.bpm and following.bpm:
        return abs(previous.bpm - following.bpm)
    return _UNKNOWN_BPM_GAP


def smooth_tempo(tracks: Sequence[Track], base: Track, max_shift: int = _FLOW_MAX_SHIFT) -> List[Track]:
    """Dieselben Tracks mit der kleinsten Summe der Temposprünge ab `base`.

    Kein Track rückt um mehr als `max_shift` Plätze, so bleibt der Verlauf erkennbar.
    Bei gleicher Summe gewinnt die Folge, die näher am Original beginnt."""
    count = len(tracks)

    @lru_cache(maxsize=None)
    def best(place: int, used: int, last: int) -> Optional[Tuple[int, Tuple[int, ...]]]:
        if place == count:
            return 0, ()
        overdue = place - max_shift
        if overdue >= 0 and not used >> overdue & 1:
            choices = [overdue]  # darf nicht weiter nach hinten
        else:
            choices = [i for i in range(max(0, overdue), min(count, place + max_shift + 1)) if not used >> i & 1]
        previous, options = base if last < 0 else tracks[last], []
        for i in choices:
            rest = best(place + 1, used | 1 << i, i)
            if rest is not None:
                options.append((_tempo_gap(previous, tracks[i]) + rest[0], (i, *rest[1])))
        return min(options, default=None)

    return [tracks[i] for i in best(0, 0, -1)[1]]


def order_flow(
    walk: Sequence[Candidate], base: Track, limit: int = SIMILAR_LIMIT, *, use_likes: bool = False,
    dismissed: Dismissed = NOTHING_DISMISSED,
) -> List[FlowStep]:
    """Die ersten `limit` Tracks des Klangverlaufs von AudioMuse, bereinigt und im Tempo
    leicht geglättet. Das Glätten ändert nur die Folge, nicht die Auswahl."""
    position: Dict[tuple, int] = {}
    for candidate in walk:
        position.setdefault(candidate.track.key, candidate.position)
    kept = usable([c.track for c in walk], base, use_likes=use_likes, dismissed=dismissed)
    steps, previous = [], -1
    for track in smooth_tempo(limit_participation(kept, base)[:limit], base):
        steps.append(FlowStep(track, position[track.key] == previous + 1))
        previous = position[track.key]
    return steps
