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
dem Verlauf des angemeldeten Nutzers. Auch die Merkliste von Discovery gehört
immer dem angemeldeten Nutzer; eine fremde ID lässt sich nicht angeben.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, ValidationError

from config import Config
from logger import get_module_logger
from services.access_control import AccessLevel
from services.clients.musicbrainz_client import MusicBrainzUnavailable, search_new_release_groups
from services.clients.navidrome_api import NavidromeAPI
from services.music_intelligence import catalog as catalog_service
from services.music_intelligence import discovery as discovery_service
from services.music_intelligence import discovery_state
from services.music_intelligence import playlists as playlist_service
from services.music_intelligence import profile as profile_service
from services.music_intelligence import releases, similar_strategies, sound_search, sound_terms, track_picks
from services.music_intelligence.audio_similarity import get_source
from services.music_intelligence.covers import CoverIndex
from services.user_data import get_navidrome_user, load_user_data

from ..dependencies import get_current_user_id, require_min_access_level, verify_same_origin
from ..schemas.errors import ErrorDetail
from ..schemas.music_intelligence import (
    ArtistCoversResponse,
    ArtistProfileResponse,
    CountedName,
    DiscoveryEvent,
    DiscoveryEventsRequest,
    DiscoveryEventsResponse,
    DiscoveryPeriod,
    DiscoveryResponse,
    DiscoveryStateResponse,
    LibrarySummaryResponse,
    MarkedItem,
    MoodOption,
    MoodsResponse,
    NewReleasesResponse,
    PlaylistOptionsResponse,
    PlaylistPlanRequest,
    PlaylistPlanResponse,
    PlaylistPreviewResponse,
    PlaylistRulesRequest,
    PlaylistSaveRequest,
    PlaylistSaveResponse,
    PreviewTrack,
    RecommendationState,
    RecommendationStateRequest,
    RecommendationStateResponse,
    SimilarArtistsResponse,
    SimilarStrategy,
    SimilarTracksResponse,
    SoundSearchResponse,
    SoundTermGroup,
    TrackSuggestion,
)

router = APIRouter(
    prefix="/api/v1/music-intelligence",
    tags=["music-intelligence"],
    dependencies=[Depends(require_min_access_level(AccessLevel.USER))],
)
_logger = get_module_logger("control_center.music_intelligence")
_EVENTS_LISTED = 50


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


def _state_store(user_id: int) -> discovery_state.DiscoveryStateStore:
    return discovery_state.DiscoveryStateStore(Path(Config().DATA_DIR) / "discovery_state", user_id)


def _release_store() -> releases.ReleaseStore:
    return releases.ReleaseStore(Path(Config().DATA_DIR) / "new_releases.json")


def _content_index(state: dict) -> discovery_state.ContentIndex:
    """Library, aktuelle und gemerkte Veröffentlichungen."""
    current = [discovery_state.release_content(r.id, r.title, r.credit) for r in _release_store().read().releases]
    return discovery_state.ContentIndex(_catalog(), [*discovery_state.marked_releases(state), *current])


def _state_keys(index: discovery_state.ContentIndex, content_type: str, recommendation_id: str) -> list[str]:
    """Schlüssel, unter denen der Browser den Inhalt kennt; leer ohne Track in der Library."""
    if content_type != "track":
        return [recommendation_id]
    return [f"track:{track_id}" for track_id in index.track_ids.get(recommendation_id, ())]


def _daily_pick(store, state: dict, complete: bool, for_you: list[dict], index) -> Optional[TrackSuggestion]:
    """Tagesvorschlag; ohne ihn bleibt die Seite vollständig, daher nie ein Fehler."""
    today = datetime.now().date()
    try:
        # Eine beschädigte Datei schreibt erst eine Aktion des Nutzers neu.
        entry = store.update(lambda s: discovery_state.pick_daily(s, for_you, index, today)) if complete \
            else discovery_state.pick_daily(state, for_you, index, today)
        if not entry:
            return None
        # Der Eintrag ist vom Morgen, das Herz kann sich seither geändert haben.
        track = index.track(entry["id"])
        return TrackSuggestion(**{**entry, "album": track.album, "duration": track.duration, "starred": track.starred})
    except (discovery_state.DiscoveryStateError, ValidationError) as err:
        _logger.warning(f"⚠️ Kein Tagesvorschlag: {type(err).__name__}")
        return None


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
    "/playlists/plan",
    response_model=PlaylistPlanResponse,
    dependencies=[Depends(verify_same_origin)],
)
def playlist_plan(body: PlaylistPlanRequest) -> PlaylistPlanResponse:
    """Zeigt vor dem Speichern, was neu wäre und was schon enthalten ist."""
    try:
        plan = playlist_service.plan_playlist(
            NavidromeAPI(), _catalog(), track_ids=body.track_ids, playlist_id=body.playlist_id)
    except ValueError as err:
        raise _error(422, "INVALID_PLAYLIST", str(err)) from err
    except playlist_service.PlaylistError as err:
        raise _error(502, "NAVIDROME_REQUEST_FAILED", str(err)) from err
    return PlaylistPlanResponse(
        name=plan.name, song_count=plan.song_count, changed=plan.changed, readonly=plan.readonly,
        new_tracks=len(plan.new_ids), already_in=[f"{t.artist} – {t.title}" for t in plan.already_in],
    )


@router.post(
    "/playlists/save",
    response_model=PlaylistSaveResponse,
    dependencies=[Depends(verify_same_origin)],
)
def playlist_save(
    body: PlaylistSaveRequest, user_id: int = Depends(get_current_user_id),
) -> PlaylistSaveResponse:
    if body.mode and (body.mode == "create") == bool(body.playlist_id):
        raise _error(422, "INVALID_PLAYLIST", "Ziel und Art des Speicherns passen nicht zusammen")
    catalog = _catalog()
    _logger.info(f"📋 Smart Playlist speichern von User {user_id}: {len(body.track_ids)} Songs")
    try:
        if body.mode == "append":
            playlist_id = body.playlist_id
            saved = playlist_service.append_to_playlist(
                NavidromeAPI(), catalog, track_ids=body.track_ids, playlist_id=playlist_id,
                allow_duplicates=body.allow_duplicates, expected_changed=body.expected_changed,
            )
        else:
            saved = list(dict.fromkeys(body.track_ids))
            playlist_id = playlist_service.save_playlist(
                NavidromeAPI(), catalog, track_ids=saved, name=body.name, playlist_id=body.playlist_id,
                expected_changed=body.expected_changed,
            )
    except playlist_service.PlaylistConflict as err:
        raise _error(409, "PLAYLIST_CHANGED", str(err)) from err
    except ValueError as err:
        raise _error(422, "INVALID_PLAYLIST", str(err)) from err
    except playlist_service.PlaylistError as err:
        raise _error(502, "NAVIDROME_REQUEST_FAILED", str(err)) from err
    index = discovery_state.ContentIndex(catalog)
    contents = [c for c in (index.resolve("track", i) for i in saved) if c]
    try:
        _state_store(user_id).update(lambda s: discovery_state.record_playlist(s, contents, datetime.now()))
    except discovery_state.DiscoveryStateError:
        _logger.warning("⚠️ Playlist gespeichert, aber nicht in der Merkliste vermerkt")
    return PlaylistSaveResponse(
        success=True, playlist_id=playlist_id, song_count=len(saved),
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
    store = _state_store(user_id)
    state, complete = store.read()
    dismissed = discovery_state.dismissed(state)
    found = discovery_service.discover(catalog, plays, history, days=days, linked=linked, dismissed=dismissed)
    tracks = track_picks.recommend_tracks(
        catalog, plays, linked, start, days,
        use_likes=catalog_service.is_configured_account(username),
        dismissed=dismissed,
    )
    index = discovery_state.ContentIndex(catalog)
    return DiscoveryResponse(
        history_available=bool(plays),
        period=DiscoveryPeriod(
            days=days,
            start=start.date().isoformat() if start else None,
            end=end.date().isoformat() if end else None,
            plays=sum(1 for when, _ in history if start and when >= start),
        ),
        daily=_daily_pick(store, state, complete, tracks["for_you"], index),
        states={
            key: RecommendationState(status=item["status"], updated_at=item["updated_at"])
            for recommendation_id, item in state["recommendations"].items()
            for key in _state_keys(index, item["content_type"], recommendation_id)
        },
        state_available=complete,
        **found, **tracks,
    )


@router.get("/discovery/state", response_model=DiscoveryStateResponse)
def discovery_marks(user_id: int = Depends(get_current_user_id)) -> DiscoveryStateResponse:
    """Merkliste und Verlauf des angemeldeten Nutzers, neueste zuerst."""
    state, complete = _state_store(user_id).read()
    index = _content_index(state)
    items = []
    for key, item in state["recommendations"].items():
        content = index.by_key(key)
        items.append(MarkedItem(
            recommendation_id=key, content_type=item["content_type"],
            content_id=content.content_id if content else None,
            name=item["name"], artist=item["artist"], status=item["status"], updated_at=item["updated_at"],
        ))
    items.sort(key=lambda i: i.updated_at, reverse=True)

    def name(key: str) -> str:
        content = index.by_key(key)
        if content is None and key.startswith("release:") and key not in state["recommendations"]:
            return "Veröffentlichung"  # die MusicBrainz-ID sagt niemandem etwas
        item = state["recommendations"].get(key)
        return content.name if content else item["name"] if item else key.partition(":")[2].split("\t")[-1]

    events = [e for e in state["events"] if e["event_type"] != "shown"]
    return DiscoveryStateResponse(
        items=items,
        events=[
            DiscoveryEvent(event_type=e["event_type"], name=name(e["recommendation_id"]),
                           content_type=e["recommendation_id"].partition(":")[0], timestamp=e["timestamp"])
            for e in reversed(events[-_EVENTS_LISTED:])
        ],
        shown_total=len(state["events"]) - len(events),
        state_available=complete,
    )


@router.put(
    "/discovery/state",
    response_model=RecommendationStateResponse,
    dependencies=[Depends(verify_same_origin)],
)
def discovery_mark(
    body: RecommendationStateRequest, user_id: int = Depends(get_current_user_id),
) -> RecommendationStateResponse:
    store = _state_store(user_id)
    index = _content_index(store.read()[0])
    content = index.resolve(body.content_type, body.content_id)
    if content is None:
        raise _error(404, "CONTENT_NOT_FOUND", "Nicht mehr in der Library")

    def change(state: dict) -> Optional[dict]:
        discovery_state.set_status(state, content, body.status, datetime.now())
        return state["recommendations"].get(content.recommendation_id)

    try:
        item = store.update(change)
    except discovery_state.DiscoveryStateError as err:
        raise _error(500, "DISCOVERY_STATE_FAILED", str(err)) from err
    return RecommendationStateResponse(
        success=True,
        keys=_state_keys(index, body.content_type, content.recommendation_id),
        state=RecommendationState(status=item["status"], updated_at=item["updated_at"]) if item else None,
    )


@router.post(
    "/discovery/events",
    response_model=DiscoveryEventsResponse,
    dependencies=[Depends(verify_same_origin)],
)
def discovery_events(
    body: DiscoveryEventsRequest, user_id: int = Depends(get_current_user_id),
) -> DiscoveryEventsResponse:
    """Angezeigte und angesehene Empfehlungen, je Inhalt höchstens einmal am Tag."""
    store = _state_store(user_id)
    index = _content_index(store.read()[0])
    contents = [c for c in (index.resolve(i.content_type, i.content_id) for i in body.items) if c]
    try:
        recorded = store.update(
            lambda s: discovery_state.record_events(s, contents, body.event_type, datetime.now()))
    except discovery_state.DiscoveryStateError as err:
        raise _error(500, "DISCOVERY_STATE_FAILED", str(err)) from err
    return DiscoveryEventsResponse(recorded=recorded)


def _releases_response(snapshot: releases.Snapshot, user_id: int) -> NewReleasesResponse:
    catalog = _catalog()
    username = _own_username(user_id)
    plays = catalog_service.play_counts(catalog, catalog_service.load_user_history(username), username)
    state, _ = _state_store(user_id).read()
    marks = state["recommendations"]
    found = releases.new_releases(
        snapshot, catalog, plays,
        use_likes=catalog_service.is_configured_account(username),
        discovered={key.partition(":")[2] for key, item in marks.items()
                    if item["content_type"] == "artist" and item["status"] in ("later", "discovered")},
        dismissed=discovery_state.dismissed(state),
        refused={key.partition(":")[2] for key, item in marks.items()
                 if item["content_type"] == "release" and item["status"] == "not_interested"},
    )
    return NewReleasesResponse(
        **found,
        checked_at=snapshot.checked_at.isoformat(timespec="seconds") if snapshot.checked_at else None,
        stale=snapshot.stale(datetime.now()), complete=snapshot.complete,
        artists_total=snapshot.artists_total, artists_known=snapshot.artists_known,
    )


def _search_releases(artist_ids, since, until) -> list:
    try:
        return search_new_release_groups(artist_ids, since, until)
    except MusicBrainzUnavailable as err:
        raise releases.ReleasesError(str(err)) from err


@router.get("/new-releases", response_model=NewReleasesResponse)
def new_releases(user_id: int = Depends(get_current_user_id)) -> NewReleasesResponse:
    """Abgelegter Stand, ohne Anfrage nach außen."""
    return _releases_response(_release_store().read(), user_id)


@router.post(
    "/new-releases/refresh",
    response_model=NewReleasesResponse,
    dependencies=[Depends(verify_same_origin)],
)
def refresh_new_releases(user_id: int = Depends(get_current_user_id)) -> NewReleasesResponse:
    """Fragt MusicBrainz, höchstens alle zehn Minuten. Lädt keine Musik."""
    try:
        snapshot = releases.refresh(
            _release_store(), lambda: releases.fetch_artist_ids(NavidromeAPI()), _search_releases, datetime.now())
    except releases.ReleasesError as err:
        raise _error(502, "RELEASES_FAILED", str(err)) from err
    return _releases_response(snapshot, user_id)


@router.get("/similar-artists", response_model=SimilarArtistsResponse)
def similar_artists(
    artist: list[Annotated[str, Field(min_length=1, max_length=200)]] = Query(
        min_length=1, max_length=discovery_service.MAX_GROUP),
    limit: int = Query(default=10, ge=1, le=30),
    user_id: int = Depends(get_current_user_id),
) -> SimilarArtistsResponse:
    """Mehrfach angegebenes `artist`: Artists, die zu mehreren davon passen."""
    catalog = _catalog()
    plays, _ = _taste(catalog, user_id)
    profiles = discovery_service.build_profiles(catalog, plays)
    if any(name.casefold() not in profiles for name in artist):
        raise _error(404, "ARTIST_NOT_FOUND", "Artist nicht in Navidrome gefunden")
    names = list(dict.fromkeys(profiles[name.casefold()].name for name in artist))
    dismissed = discovery_state.dismissed(_state_store(user_id).read()[0])
    similar = discovery_service.similar_artists(profiles, names[0], limit, dismissed=dismissed) if len(names) == 1 \
        else discovery_service.similar_to_group(profiles, names, limit, dismissed=dismissed)
    return SimilarArtistsResponse(artist=names[0], artists=names, similar=similar)


@router.get("/similar-tracks", response_model=SimilarTracksResponse)
def similar_tracks(
    track: str = Query(min_length=1, max_length=100),
    limit: int = Query(default=track_picks.SIMILAR_LIMIT, ge=1, le=30),
    strategy: SimilarStrategy = Query(default="local"),
    user_id: int = Depends(get_current_user_id),
) -> SimilarTracksResponse:
    """Fällt AudioMuse aus, kommt die lokale Liste mit `fallback_reason` statt eines Fehlers."""
    catalog = _catalog()
    username = _own_username(user_id)
    history = catalog_service.load_user_history(username)
    linked = catalog_service.link_history(catalog, history)
    found = similar_strategies.similar_tracks(
        catalog, catalog_service.play_counts(catalog, history, username, linked=linked), linked, track, limit,
        strategy=strategy, source=get_source(),
        use_likes=catalog_service.is_configured_account(username),
        dismissed=discovery_state.dismissed(_state_store(user_id).read()[0]),
    )
    if found is None:
        raise _error(404, "TRACK_NOT_FOUND", "Track nicht in Navidrome gefunden")
    return SimilarTracksResponse(**found)


@router.get("/moods", response_model=MoodsResponse)
def moods() -> MoodsResponse:
    return MoodsResponse(
        available=get_source().configured,
        moods=[MoodOption(key=mood.key, label=mood.label) for mood in sound_search.MOODS],
        groups=[
            SoundTermGroup(label=label, terms=[MoodOption(key=t.key, label=t.label) for t in sound_terms.TERMS if t.group == group])
            for group, label in sound_terms.GROUPS
        ],
    )


@router.get("/sound-search", response_model=SoundSearchResponse)
def sound_tracks(
    mood: Optional[str] = Query(default=None, max_length=40),
    q: Optional[str] = Query(default=None, max_length=200),
    term: list[str] = Query(default=[], max_length=len(sound_terms.GROUPS)),
    bpm_min: Optional[int] = Query(default=None, ge=0, le=400),
    bpm_max: Optional[int] = Query(default=None, ge=0, le=400),
    limit: int = Query(default=sound_search.SOUND_LIMIT, ge=1, le=100),
    user_id: int = Depends(get_current_user_id),
) -> SoundSearchResponse:
    """Genau eines von `mood`, `q` und `term` (je Gruppe höchstens ein Begriff). Antwortet AudioMuse nicht, steht der Grund in `status`."""
    text = (q or "").strip()
    chosen = sound_search.find_mood(mood) if mood else None
    terms = [sound_terms.find_term(key) for key in term]
    if (
        bool(mood) + bool(text) + bool(term) != 1
        or (mood and not chosen)
        or (text and len(text) < 2)
        or None in terms
        or len({t.group for t in terms if t}) != len(terms)
    ):
        raise _error(422, "INVALID_SOUND_SEARCH", "Bitte eine Stimmung oder Begriffe wählen oder den Klang beschreiben")
    if bpm_min is not None and bpm_max is not None and bpm_min > bpm_max:
        raise _error(422, "INVALID_SOUND_SEARCH", "„BPM von“ darf nicht über „BPM bis“ liegen")
    if chosen:
        query = sound_terms.SoundQuery(chosen.prompt, chosen.label)
    else:
        query = sound_terms.read_text(text) if text else sound_terms.combine(terms)
    if not query.text:
        return SoundSearchResponse(status="not_understood", label=query.label, searched="", unknown=query.unknown, tracks=[])
    catalog = _catalog()
    username = _own_username(user_id)
    history = catalog_service.load_user_history(username)
    linked = catalog_service.link_history(catalog, history)
    return SoundSearchResponse(searched=query.text, unknown=query.unknown, **sound_search.search(
        catalog, catalog_service.play_counts(catalog, history, username, linked=linked), linked, get_source(),
        prompt=query.text, label=query.label, mood_prompt=query.mood,
        bpm_min=bpm_min, bpm_max=bpm_max, limit=limit,
        use_likes=catalog_service.is_configured_account(username),
        dismissed=discovery_state.dismissed(_state_store(user_id).read()[0]),
    ))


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
