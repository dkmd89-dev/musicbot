# services/music_intelligence/sound_search.py
# -*- coding: utf-8 -*-
"""
Titel nach Stimmung oder Klangbeschreibung, z. B. "Ruhig, 70 bis 100 BPM".

Wie gut ein Titel passt, sagt AudioMuse. Das Tempo kommt aus den eigenen Tags:
AudioMuse misst es selbst und liegt dabei oft um den Faktor 2 oder 1,5 daneben.
Ohne AudioMuse gibt es keine Treffer, geraten wird nicht.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Optional

from logger import get_module_logger
from services.music_intelligence.audio_similarity import COMBINED_HITS, TEXT_HITS, AudioSource, Candidate, match_hits
from services.music_intelligence.catalog import Catalog, Track
from services.music_intelligence.discovery import NOTHING_DISMISSED, Dismissed
from services.music_intelligence.hybrid import limit_participation, usable
from services.music_intelligence.play_matching import LinkedHistory, PlayMatcher
from services.music_intelligence.track_picks import describe, last_plays

SOUND_LIMIT = 30
_logger = get_module_logger("sound_search")


@dataclass(frozen=True)
class Mood:
    """`prompt`: Suchtext für AudioMuse. Englisch, weil das Modell Deutsch kaum versteht."""

    key: str
    label: str
    prompt: str


# Ausgewählt an der eigenen Library: Trefferlisten, die bei ähnlicher Formulierung
# stabil bleiben und sich mit den anderen Stimmungen wenig überschneiden.
MOODS = (
    Mood("calm", "Ruhig", "slow gentle peaceful song"),
    Mood("sad", "Traurig", "sad melancholic song"),
    Mood("happy", "Fröhlich", "cheerful feel-good summer song"),
    Mood("party", "Party", "energetic party song"),
    Mood("aggressive", "Aggressiv", "aggressive hard rap with heavy bass"),
    Mood("acoustic", "Akustisch", "unplugged acoustic song"),
    Mood("electronic", "Elektronisch", "electronic dance music with four on the floor beat"),
    Mood("evening", "Abends", "late night chill atmospheric rap"),
)
_BY_KEY: Dict[str, Mood] = {mood.key: mood for mood in MOODS}


def find_mood(key: str) -> Optional[Mood]:
    return _BY_KEY.get(key)


def _in_tempo(track: Track, bpm_min: Optional[int], bpm_max: Optional[int]) -> bool:
    if bpm_min is None and bpm_max is None:
        return True
    return bool(track.bpm) and (bpm_min or 0) <= track.bpm <= (bpm_max if bpm_max is not None else track.bpm)


def search(
    catalog: Catalog,
    plays: Counter,
    linked: LinkedHistory,
    source: AudioSource,
    *,
    prompt: str,
    label: str,
    mood_prompt: Optional[str] = None,
    bpm_min: Optional[int] = None,
    bpm_max: Optional[int] = None,
    limit: int = SOUND_LIMIT,
    use_likes: bool = False,
    dismissed: Dismissed = NOTHING_DISMISSED,
) -> dict:
    """Passendste Titel zuerst, höchstens drei je Artist, ohne Abgelehntes und sehr Kurzes.
    Mit `mood_prompt` bleiben nur Titel, die auch dort unter den ersten 300 sind.

    @example
        search(catalog, plays, linked, get_source(), prompt="sad song", label="Traurig", bpm_max=100)
    """
    status, hits = source.search(prompt, COMBINED_HITS if mood_prompt else TEXT_HITS)
    in_mood = None
    if mood_prompt and status == "ok":
        status, mood_hits = source.search(mood_prompt)
        in_mood = {hit.item_id for hit in mood_hits}
        if status != "ok":
            hits = []
    matched = match_hits(PlayMatcher(catalog), hits)
    if hits and not matched.candidates:
        _logger.warning(f"⚠️ Kein Treffer von AudioMuse passt zur Library: {matched.ambiguous} mehrdeutig, "
                        f"{matched.unmatched} unbekannt")
        status = "unavailable"
    found: Dict[tuple, Candidate] = {}
    for candidate in matched.candidates:
        if in_mood is None or hits[candidate.position].item_id in in_mood:
            found.setdefault(candidate.track.key, candidate)

    fitting = [c.track for c in found.values() if _in_tempo(c.track, bpm_min, bpm_max)]
    chosen = limit_participation(usable(fitting, None, use_likes=use_likes, dismissed=dismissed), None)[:limit]
    last = last_plays(linked)
    tracks: List[dict] = []
    for track in chosen:
        reason = f"Klingt nach „{label}“, Platz {found[track.key].position + 1} von {len(hits)}"
        tracks.append(describe(track, plays[track.key], last.get(track.key), [reason]))
    return {"status": status, "label": label, "tracks": tracks}
