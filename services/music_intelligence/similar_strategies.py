# services/music_intelligence/similar_strategies.py
# -*- coding: utf-8 -*-
"""
Ähnliche Tracks nach gewählter Strategie:

  local       gemeinsame Genres, Tempo und Artist (wie immer)
  similarity  lokale Liste und Klang von AudioMuse zusammengeführt
  hybrid      wie similarity, höchstens zwei Tracks je Artist
  flow        Klangverlauf von AudioMuse, im Tempo leicht geglättet, höchstens drei Tracks
              mit demselben Artist; die Reihenfolge ist das Ergebnis

Ohne brauchbare Antwort von AudioMuse kommt immer die lokale Liste, und
`fallback_reason` sagt es. Gründe nennen nur, was in die Auswahl eingegangen ist.
"""

from __future__ import annotations

from collections import Counter
from typing import Dict, List, Literal, Optional

from logger import get_module_logger
from services.music_intelligence.audio_similarity import AudioSource, Candidate, MatchedHits, match_hits
from services.music_intelligence.catalog import Catalog, Track
from services.music_intelligence.discovery import NOTHING_DISMISSED, Dismissed
from services.music_intelligence.hybrid import FusionSettings, fuse, limit_per_artist, order_flow, usable
from services.music_intelligence.play_matching import LinkedHistory, PlayMatcher
from services.music_intelligence.track_picks import SIMILAR_LIMIT, describe, last_plays, rank_similar
from services.music_intelligence.track_picks import similar_tracks as local_similar_tracks

Strategy = Literal["local", "similarity", "flow", "hybrid"]
STRATEGIES: tuple = ("local", "similarity", "flow", "hybrid")

_SETTINGS = FusionSettings()
_logger = get_module_logger("similar_strategies")


def similar_tracks(
    catalog: Catalog,
    plays: Counter,
    linked: LinkedHistory,
    track_id: str,
    limit: int = SIMILAR_LIMIT,
    *,
    strategy: Strategy,
    source: AudioSource,
    use_likes: bool = False,
    dismissed: Dismissed = NOTHING_DISMISSED,
) -> Optional[dict]:
    """Der Track, ähnliche Tracks und woher sie kommen; None, wenn er fehlt."""
    base = next((t for t in catalog.tracks if t.id == track_id), None)
    if base is None:
        return None
    options = {"use_likes": use_likes, "dismissed": dismissed}
    info = {"requested": strategy, "strategies": list(STRATEGIES if source.configured else STRATEGIES[:1])}

    def local(**extra) -> dict:
        return {**local_similar_tracks(catalog, plays, linked, track_id, limit, **options), **info,
                "strategy": "local", **extra}

    if strategy == "local":
        return local()
    status, hits = source.fetch(base.id, radius=strategy == "flow")
    matched = match_hits(PlayMatcher(catalog), hits)
    if status == "ok" and not matched.candidates:
        _logger.warning(f"⚠️ Kein Treffer von AudioMuse passt zur Library: {matched.ambiguous} mehrdeutig, "
                        f"{matched.unmatched} unbekannt")
        status = "unavailable"
    audio_info = {"name": "audiomuse", "status": status, "candidates": len(hits), "matched": len(matched.candidates),
                  "ambiguous": matched.ambiguous, "unmatched": matched.unmatched}
    if status != "ok":
        return local(fallback_reason=status, sources=[audio_info])

    last = last_plays(linked)

    def entry(track: Track, reasons: List[str], names: List[str], candidate: Optional[Candidate]) -> dict:
        return {**describe(track, plays[track.key], last.get(track.key), reasons), "sources": names,
                "shared_genres": len(set(base.genres) & set(track.genres)),
                "match": candidate.status.value if candidate else None}

    if strategy == "flow":
        by_key = _by_key(matched)
        tracks, previous = [], base
        for step in order_flow(matched.candidates, base, limit, **options):
            reason = f"Folgt im Klangverlauf direkt auf „{previous.title}“" if step.direct \
                else f"Teil des Klangverlaufs ab „{base.title}“"
            tracks.append(entry(step.track, [reason], ["audiomuse"], by_key[step.track.key]))
            previous = step.track
        sources = [audio_info]
    else:
        ranked = rank_similar(catalog, plays, base, **options)
        tracks = _fused(base, ranked, matched, limit, per_artist=strategy == "hybrid", options=options, entry=entry)
        sources = [{"name": "local", "status": "ok", "candidates": len(ranked), "matched": len(ranked)}, audio_info]
    return {**info, "strategy": strategy, "track": describe(base, plays[base.key], last.get(base.key), []),
            "tracks": tracks, "sources": sources}


def _by_key(matched: MatchedHits) -> Dict[tuple, Candidate]:
    first: Dict[tuple, Candidate] = {}
    for candidate in matched.candidates:
        first.setdefault(candidate.track.key, candidate)
    return first


def _fused(base: Track, ranked: list, matched: MatchedHits, limit: int, *, per_artist: bool, options: dict, entry) -> List[dict]:
    local = usable([r.track for r in ranked], base, **options)[:_SETTINGS.candidates]
    audio = usable([c.track for c in matched.candidates], base, **options)[:_SETTINGS.candidates]
    fused = fuse(local, audio, _SETTINGS)
    if per_artist:
        fused = limit_per_artist(fused)
    local_reasons = {}
    for item in ranked:
        local_reasons.setdefault(item.track.key, item.reasons)
    by_key, tracks = _by_key(matched), []
    for item in fused[:limit]:
        key, reasons, names, candidate = item.track.key, [], [], None
        if item.audio_rank:
            candidate = by_key[key]
            names.append("audiomuse")
            reasons.append(f"Klingt ähnlich, Platz {item.audio_rank} von {len(audio)}")
        if item.local_rank:
            names.insert(0, "local")
            reasons.extend(local_reasons[key])
        tracks.append(entry(item.track, reasons, names, candidate))
    return tracks
