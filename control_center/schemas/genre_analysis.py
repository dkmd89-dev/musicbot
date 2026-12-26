# -*- coding: utf-8 -*-
"""Antwort- und Anfragemodelle der Genre-Analyse und der Alias-Entfernung."""

from __future__ import annotations

from typing import Annotated, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from services.genre_bulk_removal import MAX_GENRES

from .decision import DecisionDialogResponse


class _FromService(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RecommendationResponse(_FromService):
    action: str
    target: Optional[str]
    confidence: float
    confidence_reason: str
    reasons: List[str]
    sources: List[str]
    side_effects: List[str]


class TopArtistResponse(BaseModel):
    name: str
    tracks: int


class RuleChangeResponse(_FromService):
    rule: str
    before: str
    after: str


class SolutionResponse(_FromService):
    id: str
    title: str
    steps: List[str]
    effect: str
    basis: str
    target: Optional[str]
    recommended: bool
    destructive: bool
    notes: List[str]
    blocked: Optional[str]
    changes: List[RuleChangeResponse]
    genres: List[str]


class GuidanceResponse(_FromService):
    title: str
    summary: str
    todo: str
    today: List[str]
    solutions: List[SolutionResponse]


class GenreRowResponse(_FromService):
    genre: str
    normalized: str
    normalized_exact: str
    status: str
    flags: List[str]
    recommendation: RecommendationResponse
    tracks: int
    albums: int
    artists: int
    primary_tracks: int
    top_artists: List[TopArtistResponse]
    sample_tracks: List[str]
    alias: Optional[str]
    in_hierarchy: bool
    parent: Optional[str]
    depth: Optional[int]
    filtered: bool
    manual_artists: List[str]
    learned_artists: List[str]
    channels: List[str]
    topics: List[str]
    check: Optional[str]
    key: str
    decision: Optional[str]
    conflict_kinds: List[str]
    guidance: GuidanceResponse
    decision_dialog: Optional[DecisionDialogResponse] = None
    open: bool


class GenreAnalysisResponse(BaseModel):
    available: bool
    message: str
    rows: List[GenreRowResponse]


class GenreFindingBody(BaseModel):
    check: str = Field(min_length=1, max_length=128)
    key: str = Field(min_length=1, max_length=500)


class GenreDecisionBody(GenreFindingBody):
    reason: str = Field(min_length=1, max_length=32)
    note: str = Field(default="", max_length=1000)
    # ETag aus `decision_dialog`; ohne ihn entfällt nur der Vergleich mit der Anzeige.
    etag: Optional[str] = Field(default=None, max_length=64)


class GenreDecisionResponse(BaseModel):
    changed: bool
    message: str


class GenreRemovalBody(BaseModel):
    genres: List[Annotated[str, Field(min_length=1, max_length=200)]] = Field(min_length=1, max_length=MAX_GENRES)
    etag: str = Field(min_length=1, max_length=64)
    # Leer erlaubt das Modell; der Service lehnt es mit einer lesbaren Meldung ab.
    reason: str = Field(default="", max_length=1000)


class GenreRemovalResponse(BaseModel):
    removed: List[str]
    written: bool
    new_etag: str
    backup_version_id: Optional[str]
    message: str


class ArtistMoveResponse(_FromService):
    artist: str
    before: List[str]
    after: List[str]


class GenreMergePreviewResponse(_FromService):
    genre: str
    target: str
    parent: Optional[str]
    tracks: int
    artists: List[ArtistMoveResponse]
    etag: str


class GenreMergeBody(BaseModel):
    genre: str = Field(min_length=1, max_length=200)
    etag: str = Field(min_length=1, max_length=64)
    # Leer erlaubt das Modell; der Service lehnt es mit einer lesbaren Meldung ab.
    reason: str = Field(default="", max_length=1000)


class GenreMergeUndo(BaseModel):
    """Alles, was „Rückgängig“ braucht; der Client schickt es unverändert zurück."""

    genre: str = Field(min_length=1, max_length=200)
    target: str = Field(min_length=1, max_length=200)
    hierarchy_version: str = Field(min_length=1, max_length=64)
    artists_version: Optional[str] = Field(default=None, max_length=64)
    etag: str = Field(min_length=1, max_length=64)


class GenreMergeResponse(BaseModel):
    genre: str
    target: str
    artists: List[str]
    undo: GenreMergeUndo
    message: str


class GenreMergeUndoResponse(BaseModel):
    artists: List[str]
    message: str


class GenreAuditEntryResponse(BaseModel):
    id: str = ""
    ts: str
    user_id: Optional[int] = None
    role: str = ""
    area: str = ""
    action: str
    genre: str = ""
    detail: str = ""
    reason: str = ""
    reverted: bool = False


class GenreAuditResponse(BaseModel):
    entries: List[GenreAuditEntryResponse]
    total: int


class AliasRemovalPreviewResponse(_FromService):
    key: str
    canonical: str
    after: str
    outcome: str
    after_exact: str
    pipeline_before: str
    pipeline_after: str
    tracks: Optional[int]
    artists: List[str]
    manual_artists: List[str]
    learned_artists: List[str]
    channels: List[str]
    filtered: bool
    requires_acknowledgement: bool
    etag: str
    comment_warning: str


class AliasRemovalResponse(BaseModel):
    removed: List[str]
    new_etag: str
    backup_version_id: Optional[str]
    message: str
