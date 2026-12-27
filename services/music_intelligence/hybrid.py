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
from typing import Dict, List, Optional, Sequence, Tuple

from services.music_intelligence.audio_similarity import Candidate
from services.music_intelligence.catalog import Track
from services.music_intelligence.discovery import NOTHING_DISMISSED, Dismissed
from services.music_intelligence.track_picks import SIMILAR_PER_ARTIST, is_refused, song_of

_FLOW_MAX_SKIPS = 2
_FLOW_BPM, _FLOW_GENRE, _FLOW_ARTIST = 0.5, 0.3, 0.2
_FLOW_BPM_SPREAD = 40.0
_UNKNOWN = 0.5  # fehlt Tempo oder Genre, zählt der Teil weder für noch gegen den Track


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
    tracks: Sequence[Track], base: Track, *, use_likes: bool = False, dismissed: Dismissed = NOTHING_DISMISSED,
) -> List[Track]:
    """Ohne den Ausgangstrack, ohne Abgelehntes, jedes Stück nur in der vordersten Version."""
    seen, result = {song_of(base)}, []
    for track in tracks:
        song = song_of(track)
        if song not in seen and not is_refused(track, dismissed, use_likes):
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


def transition_cost(previous: Track, following: Track) -> float:
    """0 (fließend) bis 1 (harter Wechsel) nach Tempo, Genres und Artist."""
    tempo = genre = _UNKNOWN
    if previous.bpm and following.bpm:
        tempo = min(1.0, abs(previous.bpm - following.bpm) / _FLOW_BPM_SPREAD)
    if previous.genres and following.genres:
        first, second = set(previous.genres), set(following.genres)
        genre = 1 - len(first & second) / len(first | second)
    same_artist = previous.primary_artist.casefold() == following.primary_artist.casefold()
    return _FLOW_BPM * tempo + _FLOW_GENRE * genre + _FLOW_ARTIST * same_artist


def order_flow(
    walk: Sequence[Candidate], base: Track, *, window: int = 1, use_likes: bool = False,
    dismissed: Dismissed = NOTHING_DISMISSED,
) -> List[FlowStep]:
    """Klangverlauf von AudioMuse, bereinigt und sonst in unveränderter Reihenfolge.

    Mit `window` > 1 darf für jeden Platz einer der vordersten Tracks mit dem
    weichsten Übergang vorrücken. Wer zweimal übergangen wurde, ist als Nächster dran."""
    first: Dict[tuple, Candidate] = {}
    for candidate in walk:
        first.setdefault(candidate.track.key, candidate)
    kept = usable([c.track for c in walk], base, use_likes=use_likes, dismissed=dismissed)
    waiting = [[first[track.key], 0] for track in kept]  # [Kandidat, wie oft übergangen]

    steps: List[FlowStep] = []
    previous, position = base, -1
    while waiting:
        front = waiting[:window]
        index = next((i for i, (_, skips) in enumerate(front) if skips >= _FLOW_MAX_SKIPS), None)
        if index is None:
            index = min(range(len(front)), key=lambda i: transition_cost(previous, front[i][0].track))
        for entry in waiting[:index]:
            entry[1] += 1
        candidate = waiting.pop(index)[0]
        steps.append(FlowStep(candidate.track, candidate.position == position + 1))
        previous, position = candidate.track, candidate.position
    return steps
