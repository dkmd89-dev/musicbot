# services/music_intelligence/audio_similarity.py
# -*- coding: utf-8 -*-
"""
Ordnet Treffer von AudioMuse den Tracks der Library zu.

AudioMuse nennt Navidrome-IDs, kann aber veraltete liefern, wenn eine Datei seit
der Analyse ersetzt wurde. Was sich nicht sicher zuordnen lässt, wird nur gezählt.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import List, Sequence, Tuple

from services.clients.audiomuse_client import SimilarHit
from services.music_intelligence.catalog import Track
from services.music_intelligence.play_matching import MatchStatus, PlayMatcher


@dataclass(frozen=True)
class Candidate:
    """`position`: Platz in der gelieferten Liste ab 0, auch wenn davor Treffer entfallen sind."""

    track: Track
    distance: float
    status: MatchStatus
    position: int


@dataclass(frozen=True)
class MatchedHits:
    candidates: Tuple[Candidate, ...]
    ambiguous: int
    unmatched: int


def match_hits(matcher: PlayMatcher, hits: Sequence[SimilarHit]) -> MatchedHits:
    """Behält die gelieferte Reihenfolge."""
    candidates: List[Candidate] = []
    missed: Counter = Counter()
    for position, hit in enumerate(hits):
        track, status = matcher.identify(
            {"id": hit.item_id, "artist": hit.artist, "title": hit.title, "album": hit.album})
        if track:
            candidates.append(Candidate(track, hit.distance, status, position))
        else:
            missed[status] += 1
    return MatchedHits(tuple(candidates), missed[MatchStatus.AMBIGUOUS], missed[MatchStatus.UNMATCHED])
