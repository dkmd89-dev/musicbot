# services/music_intelligence/playlists.py
# -*- coding: utf-8 -*-
"""
Regelbasierte Playlists auf dem gemeinsamen Katalog.

`build_playlist()` ist rein (keine I/O) und liefert nur eine Vorschau;
`save_playlist()` schreibt ausschließlich eine Navidrome-Playlist - Musikdateien
werden weder kopiert noch verändert.
"""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Iterable, List, Optional, Sequence, Tuple

from logger import get_module_logger
from services.music_intelligence.catalog import Catalog, Track
from services.music_intelligence.discovery import build_profiles, similar_artists

MAX_PLAYLIST_SIZE = 200
SORTS = ("random", "most_played", "least_played", "bpm_rising", "newest")

_logger = get_module_logger("music_intelligence.playlists")


class PlaylistError(RuntimeError):
    """Navidrome hat das Speichern nicht bestätigt."""


@dataclass(frozen=True)
class PlaylistRules:
    genres: Tuple[str, ...] = ()
    exclude_genres: Tuple[str, ...] = ()
    artists: Tuple[str, ...] = ()
    exclude_artists: Tuple[str, ...] = ()
    similar_to: str = ""
    album: str = ""
    bpm_min: Optional[int] = None
    bpm_max: Optional[int] = None
    year_min: Optional[int] = None
    year_max: Optional[int] = None
    min_bitrate: Optional[int] = None
    min_plays: Optional[int] = None
    max_plays: Optional[int] = None
    favorites_only: bool = False
    added_within_days: Optional[int] = None
    sort: str = "random"
    limit: int = 50
    max_per_artist: Optional[int] = None


@dataclass(frozen=True)
class PlaylistPreview:
    tracks: Tuple[Track, ...]
    matched: int
    duplicates_removed: int = 0
    plays: dict = field(default_factory=dict)


# "Stimmung" wird nicht geraten: die Presets benennen, wonach sie filtern.
PRESETS: Tuple[dict, ...] = (
    {"id": "deutschrap_discovery", "label": "Deutschrap Discovery",
     "description": "Deutschrap, den du höchstens einmal gehört hast.",
     "rules": {"genres": ["Deutschrap"], "max_plays": 1, "max_per_artist": 3}},
    {"id": "workout", "label": "Workout",
     "description": "Schnelle Tracks, 125–180 BPM laut Tag.",
     "rules": {"bpm_min": 125, "bpm_max": 180, "max_per_artist": 4}},
    {"id": "driving", "label": "Driving",
     "description": "Mittleres Tempo, 95–125 BPM laut Tag.",
     "rules": {"bpm_min": 95, "bpm_max": 125, "max_per_artist": 4}},
    {"id": "slow", "label": "Ruhiges Tempo",
     "description": "Höchstens 95 BPM laut Tag (Tempo, keine Stimmungsanalyse).",
     "rules": {"bpm_max": 95, "max_per_artist": 4}},
    {"id": "new_discoveries", "label": "Neu und kaum gehört",
     "description": "In den letzten 60 Tagen hinzugefügt, höchstens zweimal gehört.",
     "rules": {"added_within_days": 60, "max_plays": 2, "sort": "newest"}},
    {"id": "rising_tempo", "label": "Steigendes Tempo",
     "description": "Zufallsauswahl, vom langsamsten zum schnellsten Track sortiert.",
     "rules": {"bpm_min": 70, "sort": "bpm_rising", "max_per_artist": 3}},
    {"id": "favorites", "label": "Persönliche Favoriten",
     "description": "Favorisiert oder mit mindestens 4 Sternen, meistgehörte zuerst.",
     "rules": {"favorites_only": True, "sort": "most_played"}},
)


def _folded(values: Iterable[str]) -> set:
    return {v.strip().casefold() for v in values if v and v.strip()}


def _matches(track: Track, rules: PlaylistRules, plays: int, newer_than: Optional[datetime]) -> bool:
    genres = _folded(track.genres)
    artists = _folded(track.artists)
    if rules.genres and not genres & _folded(rules.genres):
        return False
    if genres & _folded(rules.exclude_genres):
        return False
    if rules.artists and not artists & _folded(rules.artists):
        return False
    if artists & _folded(rules.exclude_artists):
        return False
    if rules.album and rules.album.casefold() not in track.album.casefold():
        return False
    # Ein Bereichsfilter schließt Tracks ohne den Wert aus.
    for value, low, high in (
        (track.bpm, rules.bpm_min, rules.bpm_max),
        (track.year, rules.year_min, rules.year_max),
        (track.bitrate, rules.min_bitrate, None),
    ):
        if low is not None and (value is None or value < low):
            return False
        if high is not None and (value is None or value > high):
            return False
    if rules.min_plays is not None and plays < rules.min_plays:
        return False
    if rules.max_plays is not None and plays > rules.max_plays:
        return False
    if rules.favorites_only and not (track.starred or track.rating >= 4):
        return False
    if newer_than and (track.created is None or track.created < newer_than):
        return False
    return True


def build_playlist(
    catalog: Catalog,
    rules: PlaylistRules,
    plays: Counter,
    *,
    now: Optional[datetime] = None,
    rng: Optional[random.Random] = None,
) -> PlaylistPreview:
    if rules.sort not in SORTS:
        raise ValueError(f"Unbekannte Sortierung: {rules.sort!r}")
    now = now or datetime.now()
    rng = rng or random.Random()
    newer_than = now - timedelta(days=rules.added_within_days) if rules.added_within_days else None

    matched = [t for t in catalog.tracks if _matches(t, rules, plays[t.key], newer_than)]
    if rules.similar_to:
        similar = similar_artists(build_profiles(catalog, plays), rules.similar_to)
        allowed = _folded([rules.similar_to, *(entry["name"] for entry in similar)])
        matched = [t for t in matched if t.primary_artist.casefold() in allowed]

    # Zufall als Grundreihenfolge: Gleichstände werden nicht alphabetisch.
    ordered = matched[:]
    rng.shuffle(ordered)
    if rules.sort == "most_played":
        ordered.sort(key=lambda t: -plays[t.key])
    elif rules.sort == "least_played":
        ordered.sort(key=lambda t: plays[t.key])
    elif rules.sort == "newest":
        ordered.sort(key=lambda t: t.created or datetime.min, reverse=True)

    limit = max(1, min(rules.limit, MAX_PLAYLIST_SIZE))
    selected: List[Track] = []
    seen: set = set()
    per_artist: Counter = Counter()
    duplicates = 0
    for track in ordered:
        if len(selected) >= limit:
            break
        if track.key in seen:
            duplicates += 1
            continue
        artist = track.primary_artist.casefold()
        if rules.max_per_artist and per_artist[artist] >= rules.max_per_artist:
            continue
        seen.add(track.key)
        per_artist[artist] += 1
        selected.append(track)

    if rules.sort == "bpm_rising":
        selected.sort(key=lambda t: t.bpm or 0)

    return PlaylistPreview(
        tracks=tuple(selected),
        matched=len(matched),
        duplicates_removed=duplicates,
        plays={t.id: plays[t.key] for t in selected},
    )


def save_playlist(
    api,
    catalog: Catalog,
    *,
    track_ids: Sequence[str],
    name: str = "",
    playlist_id: str = "",
) -> str:
    """Legt eine Navidrome-Playlist an oder ersetzt den Inhalt einer bestehenden.

    Nur IDs aus dem Katalog werden gesendet; Reihenfolge bleibt wie übergeben."""
    ids = list(dict.fromkeys(track_ids))
    if not ids or len(ids) > MAX_PLAYLIST_SIZE:
        raise ValueError(f"1 bis {MAX_PLAYLIST_SIZE} Songs erlaubt")
    unknown = set(ids) - {t.id for t in catalog.tracks}
    if unknown:
        raise ValueError("Die Auswahl enthält Songs, die es in Navidrome nicht (mehr) gibt")
    if not playlist_id and not name.strip():
        raise ValueError("Name darf nicht leer sein")

    params: dict = {"songId": ids}
    if playlist_id:
        params["playlistId"] = playlist_id
    else:
        params["name"] = name.strip()
    try:
        payload = api.make_request("createPlaylist", params)
    except RuntimeError as err:
        raise PlaylistError("Navidrome ist nicht erreichbar") from err
    response = (payload or {}).get("subsonic-response") or {}
    if response.get("status") != "ok":
        raise PlaylistError("Navidrome hat das Speichern abgelehnt")
    saved_id = str((response.get("playlist") or {}).get("id") or playlist_id)
    _logger.info(f"Playlist gespeichert: id={saved_id}, {len(ids)} Songs")
    return saved_id
