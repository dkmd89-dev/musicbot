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


class DiscoveryPeriod(BaseModel):
    """Ausgewerteter Zeitraum bis zum letzten aufgezeichneten Play."""

    days: int
    start: Optional[str] = None
    end: Optional[str] = None
    plays: int = 0


class DiscoveryResponse(BaseModel):
    history_available: bool
    period: DiscoveryPeriod
    for_you: list[TrackSuggestion] = Field(default_factory=list)
    unheard: list[TrackSuggestion] = Field(default_factory=list)
    unheard_total: int = 0
    favorites: list[ArtistSuggestion]
    new_artists: list[ArtistSuggestion]
    rediscover: list[ArtistSuggestion]
    long_unplayed: list[LongUnplayed] = Field(default_factory=list)
    artists: list[str]


class SimilarArtistsResponse(BaseModel):
    artist: str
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
