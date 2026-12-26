# services/music_intelligence/catalog.py
# -*- coding: utf-8 -*-
"""
Gemeinsamer, rein lesender Track-Katalog für Smart Playlists, Discovery und
Artist-Profile.

Quellen:
  - Navidrome (`search3` mit leerer Suche liefert alle Songs): IDs, Artists,
    Genres, BPM, Jahr, Bitrate, Play-Zähler, Favoriten, Bewertungen. Die IDs
    sind genau die, die `createPlaylist` erwartet.
  - `mapping/artist_genre.yaml`: kanonische Artist-Genres und Beschreibung.
  - Wiedergabeverlauf je Nutzer (PlayHistoryRepository).

Der Katalog wird nicht persistiert (keine zweite Datenbank), nur kurz im
Speicher gehalten, damit eine Seite nicht pro Kachel neu lädt.
"""

from __future__ import annotations

import threading
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import yaml

from config import Config
from logger import get_module_logger
from services.clients.navidrome_api import NavidromeAPI
from services.music_intelligence.play_matching import LinkedHistory, PlayMatcher, track_key
from services.statistik.play_history_repository import PlayHistoryRepository

_PAGE_SIZE = 500
_MAX_PAGES = 100
_CACHE_SECONDS = 120.0

_logger = get_module_logger("music_intelligence.catalog")


class CatalogError(RuntimeError):
    """Navidrome hat keinen vollständigen Songbestand geliefert."""


@dataclass(frozen=True)
class Track:
    id: str
    title: str
    artist: str
    artists: Tuple[str, ...]
    album: str = ""
    album_artist: str = ""
    year: Optional[int] = None
    genres: Tuple[str, ...] = ()
    bpm: Optional[int] = None
    bitrate: Optional[int] = None
    duration: int = 0
    play_count: int = 0
    starred: bool = False
    rating: int = 0
    created: Optional[datetime] = None
    # Navidrome-IDs zu `artists`, gleiche Reihenfolge ("" = keine ID geliefert).
    artist_ids: Tuple[str, ...] = ()

    @property
    def primary_artist(self) -> str:
        return self.artists[0] if self.artists else self.artist

    @property
    def key(self) -> Tuple[str, str]:
        return track_key(self.artist, self.title)


@dataclass(frozen=True)
class ArtistGenres:
    name: str
    primary: str = ""
    secondary: Tuple[str, ...] = ()
    description: str = ""

    @property
    def all(self) -> Tuple[str, ...]:
        return tuple(g for g in (self.primary, *self.secondary) if g)


@dataclass(frozen=True)
class Catalog:
    tracks: Tuple[Track, ...]
    artist_genres: Dict[str, ArtistGenres]


def _parse_datetime(value: object) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")[:19])
    except ValueError:
        return None


def _to_track(raw: dict) -> Track:
    named = [a for a in raw.get("artists") or [] if a.get("name")]
    artists = tuple(a["name"] for a in named)
    artist = raw.get("displayArtist") or raw.get("artist") or ""
    genres = tuple(g["name"] for g in raw.get("genres") or [] if g.get("name"))
    return Track(
        id=str(raw.get("id", "")),
        title=raw.get("title") or "",
        artist=artist,
        artists=artists or ((artist,) if artist else ()),
        album=raw.get("album") or "",
        album_artist=next((a.get("name") or "" for a in raw.get("albumArtists") or []), ""),
        year=raw.get("year") or None,
        genres=genres,
        bpm=raw.get("bpm") or None,
        bitrate=raw.get("bitRate") or None,
        duration=raw.get("duration") or 0,
        play_count=raw.get("playCount") or 0,
        starred=bool(raw.get("starred")),
        rating=raw.get("userRating") or 0,
        created=_parse_datetime(raw.get("created")),
        artist_ids=tuple(str(a.get("id") or "") for a in named),
    )


def fetch_tracks(api) -> List[Track]:
    """Lädt alle Songs seitenweise. Ein Teilbestand wäre irreführend, deshalb
    führt jede fehlgeschlagene Seite zu CatalogError."""
    tracks: List[Track] = []
    for page in range(_MAX_PAGES):
        try:
            payload = api.make_request("search3", {
                "query": "", "artistCount": 0, "albumCount": 0,
                "songCount": _PAGE_SIZE, "songOffset": page * _PAGE_SIZE,
            })
        except (RuntimeError, ValueError) as err:
            raise CatalogError("Navidrome ist nicht erreichbar") from err
        response = (payload or {}).get("subsonic-response") or {}
        if response.get("status") != "ok":
            raise CatalogError("Navidrome hat die Songabfrage abgelehnt")
        songs = (response.get("searchResult3") or {}).get("song") or []
        tracks.extend(_to_track(s) for s in songs)
        if len(songs) < _PAGE_SIZE:
            break
    return tracks


def load_artist_genres(mapping_dir: Optional[Path] = None) -> Dict[str, ArtistGenres]:
    """Liest artist_genre.yaml read-only; Schlüssel ist der casefold-Name."""
    path = Path(mapping_dir or Config.GENRE_MAPPING_DIR) / "artist_genre.yaml"
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as err:
        _logger.warning(f"artist_genre.yaml nicht lesbar: {type(err).__name__}")
        return {}
    result: Dict[str, ArtistGenres] = {}
    for name, entry in (data.get("ARTIST_GENRE_MAP") or {}).items():
        if not isinstance(entry, dict):
            continue
        result[str(name).casefold()] = ArtistGenres(
            name=str(name),
            primary=str(entry.get("primary") or ""),
            secondary=tuple(str(g) for g in entry.get("secondary") or [] if g),
            description=str(entry.get("description") or "").strip(),
        )
    return result


_cache_lock = threading.Lock()
_cached: Optional[Tuple[float, Catalog]] = None


def get_catalog(*, refresh: bool = False) -> Catalog:
    global _cached
    with _cache_lock:
        if not refresh and _cached and time.monotonic() - _cached[0] < _CACHE_SECONDS:
            return _cached[1]
        catalog = Catalog(tuple(fetch_tracks(NavidromeAPI())), load_artist_genres())
        _cached = (time.monotonic(), catalog)
        return catalog


def clear_cache() -> None:
    global _cached
    with _cache_lock:
        _cached = None


def load_user_history(navidrome_username: Optional[str]) -> List[Tuple[datetime, dict]]:
    """(Zeitpunkt, Track-Dict) je Play, aufsteigend; ungültige Einträge entfallen."""
    if not navidrome_username:
        return []
    repository = PlayHistoryRepository(Config.PLAY_HISTORY_FILE)
    plays: List[Tuple[datetime, dict]] = []
    for entry in repository.load(navidrome_username):
        try:
            when = datetime.fromisoformat(entry["timestamp"])
            plays.append((when, entry["tracks"][0]))
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    plays.sort(key=lambda pair: pair[0])
    return plays


def is_configured_account(navidrome_username: Optional[str]) -> bool:
    """Navidromes `playCount`, Herzen und Bewertungen im Katalog gehören dem
    konfigurierten Konto. Für andere Nutzer sagen sie nichts aus."""
    return bool(navidrome_username) and navidrome_username == Config().NAVIDROME_USER


def link_history(catalog: Catalog, history: Sequence[Tuple[datetime, dict]]) -> LinkedHistory:
    return PlayMatcher(catalog).link(history)


def play_counts(
    catalog: Catalog,
    history: Sequence[Tuple[datetime, dict]],
    navidrome_username: Optional[str],
    *,
    linked: Optional[LinkedHistory] = None,
) -> Counter:
    """Plays je Track-Schlüssel für GENAU diesen Nutzer.

    Nicht zuordenbare Plays bleiben unter ihrem eigenen Artist und Titel stehen.
    `playCount` zählt länger zurück als der Verlauf und wird nur dem
    konfigurierten Konto angerechnet. `linked` erspart eine zweite Zuordnung."""
    linked = linked or link_history(catalog, history)
    counts: Counter = Counter(track.key for _, track in linked.plays)
    counts.update(
        track_key(entry.get("artist"), entry.get("title"))
        for _, entry in (*linked.missing, *linked.ambiguous)
    )
    if is_configured_account(navidrome_username):
        for track in catalog.tracks:
            if track.play_count > counts[track.key]:
                counts[track.key] = track.play_count
    return counts
