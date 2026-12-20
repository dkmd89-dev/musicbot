# control_center/schemas/bpm_reference.py
# -*- coding: utf-8 -*-
"""Duenne Pydantic-Modelle fuer den Referenz-Abgleich im BPM Analyzer.
Reines Mapping der Service-Ergebnisse (services/bpm/reference_service.py)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class RefEntrySchema(BaseModel):
    ref_id: Optional[str] = None
    artist: Optional[str] = None
    title: Optional[str] = None
    version: Optional[str] = None
    remixers: Optional[str] = None
    bpm: Optional[float] = None
    label: Optional[str] = None
    release: Optional[str] = None
    release_date: Optional[str] = None
    isrc: Optional[str] = None
    duration: Optional[float] = None
    source: Optional[str] = None
    source_name: Optional[str] = None
    url: Optional[str] = None
    imported_at: Optional[str] = None


class RefCandidateSchema(RefEntrySchema):
    quality: str
    note: str = ""
    artist_match: Optional[str] = None


class RefAssignmentSchema(BaseModel):
    status: str
    quality: Optional[str] = None
    confirmed: bool = False
    rejected: int = 0
    decided_at: Optional[str] = None
    candidates: list[RefCandidateSchema] = []


class RefAnalysisSchema(BaseModel):
    status: str
    failed: bool = False
    essentia: Optional[float] = None
    percival: Optional[float] = None
    confidence: Optional[float] = None
    candidates: list[int] = []
    second: Optional[float] = None
    second_consistency: Optional[float] = None


class RefComparisonSchema(BaseModel):
    relation: str
    per_estimator: dict = {}
    delta_bpm: Optional[float] = None
    note: str = ""
    supports_candidate: Optional[int] = None


class RefRowSchema(BaseModel):
    track_id: str
    rel: str
    artist: Optional[str] = None
    title: Optional[str] = None
    album: Optional[str] = None
    existing_state: str
    analysis: Optional[RefAnalysisSchema] = None
    assignment: RefAssignmentSchema
    reference: Optional[RefEntrySchema] = None
    comparison: RefComparisonSchema
    filter_class: str
    reference_apply: Optional[int] = None


class RefTracksResponse(BaseModel):
    scanned: bool
    scan_id: Optional[str] = None
    scan_has_isrc: bool = False
    open_tracks: int = 0
    rows: list[RefRowSchema]
    groups: dict


class RefProviderSchema(BaseModel):
    name: str
    label: str
    kind: str
    available: bool
    reason: Optional[str] = None


class RefOverviewResponse(BaseModel):
    providers: list[RefProviderSchema]
    scanned: bool
    scan_has_isrc: bool
    open_tracks: int
    groups: dict
    entries_total: int
    sources: list[dict]
    confirmed: int
    rejected: int
    second_method_tracks: int
    imports: list[dict]


class RefImportPreviewRequest(BaseModel):
    filename: str = Field(default="", max_length=200)
    content: str = Field(max_length=5_000_000)


class RefImportCommitRequest(RefImportPreviewRequest):
    content_sha256: str = Field(min_length=64, max_length=64)
    confirmed: bool = False
    conflict_policy: Literal["skip", "replace"] = "skip"


class RefLinkRequest(BaseModel):
    track_id: str = Field(min_length=1, max_length=64)
    action: Literal["confirm", "reject", "clear"]
    ref_id: Optional[str] = Field(default=None, max_length=64)


class RefLinkResponse(BaseModel):
    track_id: str
    confirmed: Optional[str] = None
    rejected: list[str] = []


class RefBulkItem(BaseModel):
    track_id: str = Field(min_length=1, max_length=64)
    ref_id: str = Field(min_length=1, max_length=64)


class RefBulkConfirmRequest(BaseModel):
    items: list[RefBulkItem] = Field(min_length=1, max_length=5000)
    confirmed: bool = False


class RefBulkSkipped(BaseModel):
    track_id: str
    reason: str


class RefBulkConfirmResponse(BaseModel):
    requested: int
    confirmed: int
    skipped: list[RefBulkSkipped] = []


class RefApplyRequest(BaseModel):
    scan_id: str = Field(min_length=1, max_length=64)
    track_ids: list[str] = Field(min_length=1, max_length=5000)
    confirmed: bool = False


class RefApplyResponse(BaseModel):
    job: dict
    planned: int
    skipped: list[RefBulkSkipped] = []
    remaining: int = 0
