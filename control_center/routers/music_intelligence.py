# control_center/routers/music_intelligence.py
# -*- coding: utf-8 -*-
"""
/api/v1/music-intelligence — Smart Playlists, Discovery, Artist-Profil,
Library-Kennzahlen.

Dünne Orchestrierung: Auswahl und Speichern liegen in
services/music_intelligence/. Die Endpunkte sind bewusst synchron (`def`),
damit die blockierenden Navidrome-Abfragen im Threadpool laufen.

Rechte wie beim bestehenden Playlist-CRUD (routers/navidrome.py): ab USER.
Playlists gehören dem konfigurierten Navidrome-Konto; Play-Zahlen stammen aus
dem Verlauf des angemeldeten Nutzers.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from config import Config
from logger import get_module_logger
from services.access_control import AccessLevel
from services.clients.navidrome_api import NavidromeAPI
from services.music_intelligence import catalog as catalog_service
from services.music_intelligence import discovery as discovery_service
from services.music_intelligence import playlists as playlist_service
from services.music_intelligence import profile as profile_service
from services.music_intelligence import track_picks
from services.music_intelligence.covers import CoverIndex
from services.user_data import get_navidrome_user, load_user_data

from ..dependencies import get_current_user_id, require_min_access_level, verify_same_origin
from ..schemas.errors import ErrorDetail
from ..schemas.music_intelligence import (
    ArtistCoversResponse,
    ArtistProfileResponse,
    CountedName,
    DiscoveryPeriod,
    DiscoveryResponse,
    LibrarySummaryResponse,
    PlaylistOptionsResponse,
    PlaylistPreviewResponse,
    PlaylistRulesRequest,
    PlaylistSaveRequest,
    PlaylistSaveResponse,
    PreviewTrack,
    SimilarArtistsResponse,
)

router = APIRouter(
    prefix="/api/v1/music-intelligence",
    tags=["music-intelligence"],
    dependencies=[Depends(require_min_access_level(AccessLevel.USER))],
)
_logger = get_module_logger("control_center.music_intelligence")


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail=ErrorDetail(code=code, message=message).model_dump())


def _catalog():
    try:
        return catalog_service.get_catalog()
    except catalog_service.CatalogError as err:
        raise _error(502, "NAVIDROME_REQUEST_FAILED", str(err)) from err


def _own_username(user_id: int) -> Optional[str]:
    """None, wenn kein Navidrome-Benutzer hinterlegt ist - dann ohne Verlauf."""
    user_data = load_user_data(Path(Config().DATA_DIR) / "user_data.json", logger=_logger)
    return get_navidrome_user(user_data, user_id)


def _taste(catalog, user_id: int):
    """(Plays je Track, Verlauf vorhanden?) des angemeldeten Nutzers."""
    username = _own_username(user_id)
    plays = catalog_service.play_counts(catalog, catalog_service.load_user_history(username), username)
    return plays, bool(plays)


def _counted(counter: Counter) -> list[CountedName]:
    ranked = sorted(counter.items(), key=lambda item: (-item[1], item[0].casefold()))
    return [CountedName(name=name, count=count) for name, count in ranked]


@router.get("/playlists/options", response_model=PlaylistOptionsResponse)
def playlist_options(user_id: int = Depends(get_current_user_id)) -> PlaylistOptionsResponse:
    catalog = _catalog()
    _, history_available = _taste(catalog, user_id)
    genres: Counter = Counter()
    artists: Counter = Counter()
    for track in catalog.tracks:
        genres.update(track.genres)
        artists.update(track.artists)
    return PlaylistOptionsResponse(
        total_tracks=len(catalog.tracks),
        history_available=history_available,
        genres=_counted(genres),
        artists=_counted(artists),
        presets=list(playlist_service.PRESETS),
    )


@router.post(
    "/playlists/preview",
    response_model=PlaylistPreviewResponse,
    dependencies=[Depends(verify_same_origin)],
)
def playlist_preview(
    body: PlaylistRulesRequest, user_id: int = Depends(get_current_user_id),
) -> PlaylistPreviewResponse:
    catalog = _catalog()
    plays, history_available = _taste(catalog, user_id)
    preview = playlist_service.build_playlist(catalog, body.to_rules(), plays)
    return PlaylistPreviewResponse(
        tracks=[
            PreviewTrack(
                id=t.id, title=t.title, artist=t.artist, album=t.album, year=t.year,
                bpm=t.bpm, genres=list(t.genres), plays=preview.plays[t.id], duration=t.duration,
            )
            for t in preview.tracks
        ],
        matched=preview.matched,
        duplicates_removed=preview.duplicates_removed,
        duration=sum(t.duration for t in preview.tracks),
        history_available=history_available,
    )


@router.post(
    "/playlists/save",
    response_model=PlaylistSaveResponse,
    dependencies=[Depends(verify_same_origin)],
)
def playlist_save(
    body: PlaylistSaveRequest, user_id: int = Depends(get_current_user_id),
) -> PlaylistSaveResponse:
    catalog = _catalog()
    _logger.info(f"📋 Smart Playlist speichern von User {user_id}: {len(body.track_ids)} Songs")
    try:
        playlist_id = playlist_service.save_playlist(
            NavidromeAPI(), catalog,
            track_ids=body.track_ids, name=body.name, playlist_id=body.playlist_id,
        )
    except ValueError as err:
        raise _error(422, "INVALID_PLAYLIST", str(err)) from err
    except playlist_service.PlaylistError as err:
        raise _error(502, "NAVIDROME_REQUEST_FAILED", str(err)) from err
    return PlaylistSaveResponse(
        success=True, playlist_id=playlist_id, song_count=len(set(body.track_ids)),
    )


@router.get("/discovery", response_model=DiscoveryResponse)
def discovery(
    days: int = Query(default=discovery_service.LONG_UNPLAYED_DAYS),
    user_id: int = Depends(get_current_user_id),
) -> DiscoveryResponse:
    """`days` (7, 30, 90): Zeitraum für den Geschmack hinter `for_you` und
    `unheard` und Mindestabstand für `long_unplayed`."""
    if days not in discovery_service.PERIODS:
        raise _error(422, "INVALID_PERIOD", "Zeitraum muss 7, 30 oder 90 Tage sein")
    catalog = _catalog()
    username = _own_username(user_id)
    history = catalog_service.load_user_history(username)
    linked = catalog_service.link_history(catalog, history)
    plays = catalog_service.play_counts(catalog, history, username, linked=linked)
    start, end = discovery_service.period(history, days)
    found = discovery_service.discover(catalog, plays, history, days=days, linked=linked)
    tracks = track_picks.recommend_tracks(
        catalog, plays, linked, start, days,
        use_likes=catalog_service.is_configured_account(username),
        # Steht schon unter "Wiederentdecken".
        exclude=frozenset(e["cover_id"] for e in found["long_unplayed"] if e["cover_id"]),
    )
    return DiscoveryResponse(
        history_available=bool(plays),
        period=DiscoveryPeriod(
            days=days,
            start=start.date().isoformat() if start else None,
            end=end.date().isoformat() if end else None,
            plays=sum(1 for when, _ in history if start and when >= start),
        ),
        **found, **tracks,
    )


@router.get("/similar-artists", response_model=SimilarArtistsResponse)
def similar_artists(
    artist: str = Query(min_length=1, max_length=200),
    limit: int = Query(default=10, ge=1, le=30),
    user_id: int = Depends(get_current_user_id),
) -> SimilarArtistsResponse:
    catalog = _catalog()
    plays, _ = _taste(catalog, user_id)
    profiles = discovery_service.build_profiles(catalog, plays)
    if artist.casefold() not in profiles:
        raise _error(404, "ARTIST_NOT_FOUND", "Artist nicht in Navidrome gefunden")
    return SimilarArtistsResponse(
        artist=profiles[artist.casefold()].name,
        similar=discovery_service.similar_artists(profiles, artist, limit),
    )


@router.get("/artist-profile", response_model=ArtistProfileResponse)
def artist_profile(
    artist: str = Query(min_length=1, max_length=200),
    user_id: int = Depends(get_current_user_id),
) -> ArtistProfileResponse:
    catalog = _catalog()
    plays, _ = _taste(catalog, user_id)
    profile = profile_service.artist_profile(catalog, plays, artist)
    if profile is None:
        raise _error(404, "ARTIST_NOT_FOUND", "Artist nicht in Navidrome gefunden")
    return ArtistProfileResponse(**profile)


@router.get("/library-summary", response_model=LibrarySummaryResponse)
def library_summary() -> LibrarySummaryResponse:
    return LibrarySummaryResponse(**profile_service.library_summary(_catalog()))


@router.get("/artist-covers", response_model=ArtistCoversResponse)
def artist_covers() -> ArtistCoversResponse:
    """Bild-Zuordnung in einem Abruf, statt je Artist eine Navidrome-Suche."""
    return ArtistCoversResponse(artists=CoverIndex(_catalog()).artists)
