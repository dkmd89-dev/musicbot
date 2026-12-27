# services/music_intelligence/audio_similarity.py
# -*- coding: utf-8 -*-
"""
Klangähnliche Titel von AudioMuse: Abruf mit Ausfallpause und Zuordnung zur Library.

AudioMuse nennt Navidrome-IDs, kann aber veraltete liefern, wenn eine Datei seit
der Analyse ersetzt wurde. Was sich nicht sicher zuordnen lässt, wird nur gezählt.
"""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable, List, Literal, Optional, Sequence, Tuple

from logger import get_module_logger
from services.clients.audiomuse_client import AudioMuseClient, AudioMuseError, SimilarHit, TextSearchOff, TrackNotAnalyzed
from services.music_intelligence.catalog import Track
from services.music_intelligence.play_matching import MatchStatus, PlayMatcher

SourceStatus = Literal["ok", "not_configured", "not_analyzed", "unavailable"]
SearchStatus = Literal["ok", "not_configured", "search_off", "unavailable"]

SIMILAR_HITS, RADIUS_HITS = 100, 60
# Weiter hinten beschreibt der Suchtext die Titel kaum noch, auch wenn ein Filter viel aussortiert.
TEXT_HITS = 300
# Für kombinierte Begriffe mehr, denn davon bleibt nur, was auch zur Stimmung passt.
COMBINED_HITS = 500
# So lange wird nach einer Störung nicht gefragt. Sonst wartete jeder Klick bis zur Zeitgrenze.
OUTAGE_PAUSE = 60.0

_logger = get_module_logger("audio_similarity")


class AudioSource:
    """AudioMuse aus Sicht der Empfehlungen: liefert Treffer oder den Grund, warum nicht."""

    def __init__(self, client: Optional[AudioMuseClient], clock: Callable[[], float] = time.monotonic):
        self._client, self._clock = client, clock
        self._paused_until: Optional[float] = None

    @property
    def configured(self) -> bool:
        return self._client is not None

    def fetch(self, track_id: str, *, radius: bool) -> Tuple[SourceStatus, List[SimilarHit]]:
        try:
            status, hits = self._ask(lambda client: client.radius(track_id, RADIUS_HITS) if radius
                                     else client.similar(track_id, SIMILAR_HITS))
        except TrackNotAnalyzed:
            status, hits = "ok", []
        if status == "ok" and not hits:
            _logger.info(f"AudioMuse hat nichts zu Titel {track_id}")
            return "not_analyzed", []
        return status, hits

    def search(self, text: str, hits: int = TEXT_HITS) -> Tuple[SearchStatus, List[SimilarHit]]:
        """Titel, deren Klang zu `text` passt. Eine abgeschaltete Textsuche hält den Klangvergleich nicht an."""
        try:
            return self._ask(lambda client: client.matching_text(text, hits))
        except TextSearchOff as err:
            _logger.warning(f"⚠️ {err}")
            return "search_off", []

    def _ask(self, call: Callable[[AudioMuseClient], List[SimilarHit]]) -> tuple:
        if self._client is None:
            return "not_configured", []
        start = self._clock()
        if self._paused_until is not None and start < self._paused_until:
            return "unavailable", []
        try:
            return "ok", call(self._client)
        except (TrackNotAnalyzed, TextSearchOff):
            raise
        except AudioMuseError as err:
            self._paused_until = self._clock() + OUTAGE_PAUSE
            _logger.warning(f"⚠️ {err} (Grund: {err.reason}, nach {self._clock() - start:.1f} s), "
                            f"nächster Versuch in {OUTAGE_PAUSE:.0f} s")
            return "unavailable", []


@lru_cache(maxsize=1)
def get_source() -> AudioSource:
    """Eine Quelle je Prozess, sie hält Sitzung und Ausfallpause."""
    try:
        return AudioSource(AudioMuseClient.from_config())
    except AudioMuseError as err:
        _logger.error(f"❌ AudioMuse bleibt aus: {err}")
        return AudioSource(None)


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
