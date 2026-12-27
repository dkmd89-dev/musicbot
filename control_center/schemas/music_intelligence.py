# control_center/schemas/music_intelligence.py
# -*- coding: utf-8 -*-
"""Request-/Response-Modelle für /api/v1/music-intelligence (Playlists)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from services.music_intelligence.playlists import MAX_PLAYLIST_SIZE, PlaylistRules


class PlaylistRulesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    genres: list[str] = Field(default_factory=list, max_length=50)
    exclude_genres: list[str] = Field(default_factory=list, max_length=50)
    artists: list[str] = Field(default_factory=list, max_length=200)
    exclude_artists: list[str] = Field(default_factory=list, max_length=200)
    similar_to: str = Field(default="", max_length=200)
    album: str = Field(default="", max_length=200)
    bpm_min: Optional[int] = Field(default=None, ge=0, le=400)
    bpm_max: Optional[int] = Field(default=None, ge=0, le=400)
    year_min: Optional[int] = Field(default=None, ge=1900, le=2100)
    year_max: Optional[int] = Field(default=None, ge=1900, le=2100)
    min_bitrate: Optional[int] = Field(default=None, ge=0, le=10000)
    min_plays: Optional[int] = Field(default=None, ge=0)
    max_plays: Optional[int] = Field(default=None, ge=0)
    favorites_only: bool = False
    added_within_days: Optional[int] = Field(default=None, ge=1, le=3650)
    sort: Literal["random", "most_played", "least_played", "bpm_rising", "newest"] = "random"
    limit: int = Field(default=50, ge=1, le=MAX_PLAYLIST_SIZE)
    max_per_artist: Optional[int] = Field(default=None, ge=1, le=MAX_PLAYLIST_SIZE)

    def to_rules(self) -> PlaylistRules:
        data = self.model_dump()
        for key in ("genres", "exclude_genres", "artists", "exclude_artists"):
            data[key] = tuple(data[key])
        return PlaylistRules(**data)


class PlaylistSaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    track_ids: list[str] = Field(min_length=1, max_length=MAX_PLAYLIST_SIZE)
    name: str = Field(default="", max_length=200)
    playlist_id: str = Field(default="", max_length=100)
    # Ohne Angabe wie bisher: mit playlist_id ersetzen, sonst neu anlegen.
    mode: Optional[Literal["create", "append", "replace"]] = None
    allow_duplicates: bool = False
    # `changed` aus /playlists/plan: schreibt nur, wenn die Playlist noch so ist.
    expected_changed: str = Field(default="", max_length=64)


class PlaylistPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    track_ids: list[str] = Field(min_length=1, max_length=MAX_PLAYLIST_SIZE)
    playlist_id: str = Field(min_length=1, max_length=100)


class PlaylistPlanResponse(BaseModel):
    """Vergleich der Auswahl mit einer bestehenden Playlist, ohne Änderung."""

    name: str
    song_count: int
    changed: str
    readonly: bool
    new_tracks: int
    already_in: list[str]


class CountedName(BaseModel):
    name: str
    count: int


class PlaylistOptionsResponse(BaseModel):
    total_tracks: int
    history_available: bool
    genres: list[CountedName]
    artists: list[CountedName]
    presets: list[dict]


class PreviewTrack(BaseModel):
    id: str
    title: str
    artist: str
    album: str
    year: Optional[int] = None
    bpm: Optional[int] = None
    genres: list[str]
    plays: int
    duration: int


class PlaylistPreviewResponse(BaseModel):
    tracks: list[PreviewTrack]
    matched: int
    duplicates_removed: int
    duration: int
    history_available: bool


class ArtistSuggestion(BaseModel):
    name: str
    score: float
    reasons: list[str]
    own_tracks: int
    appearances: int
    plays: int
    genres: list[str]
    genre_source: Literal["mapping", "tracks", "shared_tracks"]
    bpm: Optional[int] = None
    sample_tracks: list[str] = Field(default_factory=list)
    # Nur, wo die Zahl ermittelt wird; None heißt "nicht bekannt", nicht 0.
    shared_genres: Optional[int] = None
    unheard_tracks: Optional[int] = None
    # Nur bei mehreren gewählten Artists: zu wie vielen davon er passt.
    matched_artists: Optional[int] = None


class LongUnplayed(BaseModel):
    """Früher oft gehört, im gewählten Zeitraum nicht mehr."""

    kind: Literal["artist", "track"]
    name: str
    artist: str
    cover_id: Optional[str] = None
    bpm: Optional[int] = None
    plays: int
    last_played: str


class TrackSuggestion(BaseModel):
    """Vorschlag aus der Library; `id` ist zugleich die Cover-ID."""

    id: str
    title: str
    artist: str
    year: Optional[int] = None
    bpm: Optional[int] = None
    genres: list[str]
    plays: int
    reasons: list[str]
    # Genres des Tracks, die im Zeitraum oft liefen.
    matching_genres: int = 0
    # Nur bei ähnlichen Tracks: gemeinsame Genres mit dem Ausgangstrack.
    shared_genres: Optional[int] = None
    # Für den Player.
    album: str = ""
    duration: int = 0
    starred: bool = False


class DiscoveryPeriod(BaseModel):
    """Ausgewerteter Zeitraum bis zum letzten aufgezeichneten Play."""

    days: int
    start: Optional[str] = None
    end: Optional[str] = None
    plays: int = 0


class RecommendationState(BaseModel):
    status: Literal["later", "not_interested", "discovered", "in_playlist"]
    updated_at: str


class DiscoveryResponse(BaseModel):
    history_available: bool
    period: DiscoveryPeriod
    daily: Optional[TrackSuggestion] = None
    # Schlüssel: "track:<Navidrome-ID>", "artist:<Name in Kleinschreibung>" oder "release:<MusicBrainz-ID>".
    states: dict[str, RecommendationState] = Field(default_factory=dict)
    state_available: bool = True
    for_you: list[TrackSuggestion] = Field(default_factory=list)
    unheard: list[TrackSuggestion] = Field(default_factory=list)
    unheard_total: int = 0
    # Genres, die im Zeitraum oft liefen, mit der Zahl nie abgespielter Titel.
    genres: list[CountedName] = Field(default_factory=list)
    favorites: list[ArtistSuggestion]
    new_artists: list[ArtistSuggestion]
    rediscover: list[ArtistSuggestion]
    long_unplayed: list[LongUnplayed] = Field(default_factory=list)
    artists: list[str]


class NewRelease(BaseModel):
    """Veröffentlichung, die in der Library fehlt. `artist`: so heißt der
    meistgehörte beteiligte Künstler dort, `credit`: Angabe von MusicBrainz."""

    id: str
    title: str
    kind: Literal["album", "ep", "single"]
    note: str = ""
    date: str
    credit: str
    artist: str
    plays: int = 0
    groups: list[Literal["favorite", "often", "discovered"]] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


class NewReleasesResponse(BaseModel):
    releases: list[NewRelease] = Field(default_factory=list)
    in_library: int = 0
    checked_at: Optional[str] = None
    # True: Der Browser soll eine Prüfung anstoßen.
    stale: bool = False
    # False: Die letzte Prüfung erreichte nicht alle Künstler.
    complete: bool = True
    artists_total: int = 0
    artists_known: int = 0


class RecommendationRef(BaseModel):
    """`content_id`: Navidrome-ID des Tracks, Name des Artists oder MusicBrainz-ID."""

    model_config = ConfigDict(extra="forbid")

    content_type: Literal["track", "artist", "release"]
    content_id: str = Field(min_length=1, max_length=300)


class RecommendationStateRequest(RecommendationRef):
    # null öffnet die Empfehlung wieder. "in_playlist" setzt nur der Server.
    status: Optional[Literal["later", "not_interested", "discovered"]]


class RecommendationStateResponse(BaseModel):
    success: bool
    # Tracks, die mehrfach vorliegen (Single und Album), teilen sich den Status.
    keys: list[str]
    state: Optional[RecommendationState] = None


class DiscoveryEventsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_type: Literal["shown", "viewed"]
    items: list[RecommendationRef] = Field(min_length=1, max_length=200)


class DiscoveryEventsResponse(BaseModel):
    recorded: int


class MarkedItem(RecommendationState):
    """`content_id` ist None, wenn der Inhalt nicht mehr in der Library liegt."""

    recommendation_id: str
    content_type: Literal["track", "artist", "release"]
    content_id: Optional[str] = None
    name: str
    artist: str


class DiscoveryEvent(BaseModel):
    event_type: str
    name: str
    content_type: str
    timestamp: str


class DiscoveryStateResponse(BaseModel):
    items: list[MarkedItem]
    events: list[DiscoveryEvent]
    shown_total: int
    state_available: bool


SimilarStrategy = Literal["local", "similarity", "flow", "hybrid"]


class SimilarTrack(TrackSuggestion):
    # Welche Quelle den Track genannt hat; leer bei "local".
    sources: list[Literal["local", "audiomuse"]] = []
    # Nur mit AudioMuse: über die ID oder über Artist und Titel zugeordnet.
    match: Optional[Literal["exact", "matched"]] = None


class SimilarSource(BaseModel):
    name: Literal["local", "audiomuse"]
    status: Literal["ok", "not_configured", "not_analyzed", "unavailable"]
    candidates: int = 0
    matched: int = 0
    ambiguous: int = 0
    unmatched: int = 0


class SimilarTracksResponse(BaseModel):
    """`strategy` ist die angewendete Auswahl. Weicht sie von `requested` ab, nennt
    `fallback_reason` den Grund. `strategies`: was derzeit wählbar ist."""

    track: TrackSuggestion
    tracks: list[SimilarTrack]
    requested: SimilarStrategy = "local"
    strategy: SimilarStrategy = "local"
    fallback_reason: Optional[Literal["not_configured", "not_analyzed", "unavailable"]] = None
    strategies: list[SimilarStrategy] = ["local"]
    sources: list[SimilarSource] = []


class MoodOption(BaseModel):
    key: str
    label: str


class SoundTermGroup(BaseModel):
    """Begriffe zum Kombinieren, je Gruppe höchstens einer."""

    label: str
    terms: list[MoodOption]


class MoodsResponse(BaseModel):
    """`available`: AudioMuse ist eingerichtet. Ob es antwortet, zeigt erst die Suche."""

    available: bool
    moods: list[MoodOption]
    groups: list[SoundTermGroup]


class SoundSearchResponse(BaseModel):
    """Bei jedem `status` außer "ok" ist `tracks` leer. `searched`: Suchtext, den AudioMuse bekam.
    `unknown`: Wörter, die MusicBot nicht übersetzen konnte und weggelassen hat."""

    status: Literal["ok", "not_configured", "search_off", "unavailable", "not_understood"]
    label: str
    searched: str
    unknown: list[str]
    tracks: list[TrackSuggestion]


class SimilarArtistsResponse(BaseModel):
    """`artist`: der erste gewählte, `artists`: alle."""

    artist: str
    artists: list[str]
    similar: list[ArtistSuggestion]


class DiscogsEvidence(BaseModel):
    genres: list[CountedName]
    styles: list[CountedName]
    release_count: int


class ArtistProfileResponse(BaseModel):
    name: str
    description: str
    genres: list[str]
    genre_source: Literal["mapping", "tracks"]
    genre_distribution: list[CountedName] = Field(default_factory=list)
    own_tracks: int
    appearances: int
    albums: int
    plays: int
    median_bpm: Optional[int] = None
    bpm_distribution: list[CountedName]
    years: list[CountedName]
    collaborators: list[CountedName]
    similar: list[ArtistSuggestion]
    discogs: Optional[DiscogsEvidence] = None


class RecentTrack(BaseModel):
    title: str
    artist: str
    added: str


class LibrarySummaryResponse(BaseModel):
    tracks: int
    artists: int
    albums: int
    genres: list[CountedName]
    bpm_distribution: list[CountedName]
    recently_added: list[RecentTrack]


class ArtistCoversResponse(BaseModel):
    """Artist-Name (casefold) -> Cover-ID für /api/v1/navidrome/cover/{id}."""

    artists: dict[str, str]


class PlaylistSaveResponse(BaseModel):
    success: bool
    playlist_id: str
    song_count: int
