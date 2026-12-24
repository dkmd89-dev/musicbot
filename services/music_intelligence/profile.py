# services/music_intelligence/profile.py
# -*- coding: utf-8 -*-
"""
Artist-Profil und Library-Kennzahlen aus dem gemeinsamen Katalog.

Keine eigene Artist-Datenbank: Genres und Beschreibung kommen aus
artist_genre.yaml, Discogs-Werte aus dem vorhandenen Store und werden getrennt
als externe Belege ausgegeben - sie fließen nicht in die kanonischen Genres ein.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import List, Optional

from config import Config
from logger import get_module_logger
from services.metadata.discogs_artist_id_store import DiscogsArtistIdStore
from services.music_intelligence.catalog import Catalog
from services.music_intelligence.discovery import build_profiles, similar_artists

_BPM_STEP = 20

_logger = get_module_logger("music_intelligence.profile")


def _bpm_distribution(tempos: List[int]) -> List[dict]:
    buckets = Counter(bpm // _BPM_STEP * _BPM_STEP for bpm in tempos)
    return [{"name": f"{low}–{low + _BPM_STEP - 1}", "count": buckets[low]} for low in sorted(buckets)]


def _ranked(counts: Counter, limit: Optional[int] = None) -> List[dict]:
    ordered = sorted(counts.items(), key=lambda item: (-item[1], str(item[0]).casefold()))
    return [{"name": str(name), "count": count} for name, count in ordered[:limit]]


def discogs_evidence(artist: str, mapping_dir: Optional[Path] = None) -> Optional[dict]:
    store = DiscogsArtistIdStore(mapping_dir or Config.GENRE_MAPPING_DIR)
    try:
        entry = store.get(artist, "main") or store.get(artist)
    except (OSError, ValueError) as err:
        _logger.warning(f"Discogs-Store nicht lesbar: {type(err).__name__}")
        return None
    evidence = (entry or {}).get("genre_evidence")
    if not isinstance(evidence, dict):
        return None
    return {
        "genres": _ranked(Counter(evidence.get("genres") or {}), 6),
        "styles": _ranked(Counter(evidence.get("styles") or {}), 8),
        "release_count": evidence.get("release_count") or 0,
    }


def artist_profile(catalog: Catalog, plays: Counter, name: str) -> Optional[dict]:
    """None, wenn der Artist in Navidrome nicht vorkommt."""
    profiles = build_profiles(catalog, plays)
    profile = profiles.get(name.casefold())
    if profile is None:
        return None
    tracks = profile.own_tracks or profile.all_tracks
    partners = Counter({profiles[k].name: n for k, n in profile.collaborators.items()})
    return {
        "name": profile.name,
        "description": profile.description,
        "genres": list(profile.genres),
        "genre_source": profile.genre_source,
        # Track-Tags, unabhängig von den kanonischen Genres oben. Ein Track hat
        # oft mehrere Genres, die Summe liegt daher über der Trackzahl.
        "genre_distribution": _ranked(Counter(g for t in tracks for g in set(t.genres)), 8),
        "own_tracks": len(profile.own_tracks),
        "appearances": len(profile.all_tracks),
        "albums": len({t.album for t in profile.own_tracks if t.album}),
        "plays": profile.plays,
        "median_bpm": profile.bpm,
        "bpm_distribution": _bpm_distribution([t.bpm for t in tracks if t.bpm]),
        "years": [
            {"name": str(year), "count": count}
            for year, count in sorted(Counter(t.year for t in tracks if t.year).items())
        ],
        "collaborators": _ranked(partners, 15),
        "similar": similar_artists(profiles, name, 6),
        "discogs": discogs_evidence(profile.name),
    }


def library_summary(catalog: Catalog) -> dict:
    tracks = catalog.tracks
    recent = sorted((t for t in tracks if t.created), key=lambda t: t.created, reverse=True)[:5]
    return {
        "tracks": len(tracks),
        "artists": len({(t.album_artist or t.primary_artist).casefold() for t in tracks}),
        "albums": len({
            ((t.album_artist or t.primary_artist).casefold(), t.album.casefold()) for t in tracks if t.album
        }),
        "genres": _ranked(Counter(g for t in tracks for g in t.genres), 8),
        "bpm_distribution": _bpm_distribution([t.bpm for t in tracks if t.bpm]),
        "recently_added": [
            {"title": t.title, "artist": t.artist, "added": t.created.date().isoformat()} for t in recent
        ],
    }
