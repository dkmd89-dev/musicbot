# control_center/schemas/bpm_tag_audit.py
# -*- coding: utf-8 -*-
"""Duenne Pydantic-Modelle fuer Music Intelligence -> BPM Analyzer -> Tag-Pruefung.
Reines Mapping der Service-Ergebnisse (services/bpm/tag_audit.py), keine Fachlogik."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel

from .bpm import BpmLevelsSchema, BpmReasonSchema


class TagAuditAnalysisSchema(BaseModel):
    status: str
    raw_bpm: Optional[float] = None
    secondary_bpm: Optional[float] = None
    confidence: Optional[float] = None
    beat_cv: Optional[float] = None
    candidates: list[int] = []
    reasons: list[BpmReasonSchema] = []
    levels: Optional[BpmLevelsSchema] = None


class TagAuditReferenceSchema(BaseModel):
    status: str
    bpm: Optional[float] = None
    quality: Optional[str] = None
    tag_relation: Optional[str] = None
    rejected: int = 0


class TagAuditOriginSchema(BaseModel):
    state: str
    timestamp: Optional[str] = None
    source: Optional[str] = None
    individually_confirmed: bool = False


class TagAuditSegmentSchema(BaseModel):
    index: int
    start: Optional[float] = None
    end: Optional[float] = None
    primary: Optional[float] = None
    percival: Optional[float] = None
    ratio: Optional[float] = None
    confidence: Optional[float] = None
    beat_cv: Optional[float] = None
    status: str


class TagAuditTempoGroupSchema(BaseModel):
    count: int
    bpm: float


class TagAuditTempoEstimatorSchema(BaseModel):
    status: str
    median: Optional[float] = None
    min: Optional[float] = None
    max: Optional[float] = None
    spread_pct: Optional[float] = None
    groups: list[TagAuditTempoGroupSchema] = []


class TagAuditTempoSchema(BaseModel):
    status: str
    reason: Optional[str] = None
    valid_segments: int = 0
    total_segments: int = 0
    primary: Optional[TagAuditTempoEstimatorSchema] = None
    percival: Optional[TagAuditTempoEstimatorSchema] = None


class TagAuditSegmentsSchema(BaseModel):
    status: str
    segment_count: int = 0
    median_ratio: Optional[float] = None
    details_available: bool
    tempo: TagAuditTempoSchema
    items: list[TagAuditSegmentSchema] = []


class TagAuditOptionSchema(BaseModel):
    bpm: int
    kinds: list[str]


class TagVerdictEvidenceSchema(BaseModel):
    bpm: Optional[float] = None
    relation: Optional[str] = None


class TagVerdictSegmentsSchema(BaseModel):
    fits: list[Optional[bool]]
    matching: int
    valid: int


class TagVerdictSchema(BaseModel):
    state: str
    bpm: Optional[int] = None
    certainty: Optional[str] = None
    basis: str
    pulse: Optional[str] = None
    evidence: dict[str, TagVerdictEvidenceSchema]
    segments: Optional[TagVerdictSegmentsSchema] = None


class TagAuditRowSchema(BaseModel):
    track_id: str
    rel: str
    artist: Optional[str] = None
    title: Optional[str] = None
    album: Optional[str] = None
    tag_bpm: int
    analysis: TagAuditAnalysisSchema
    tag_vs_primary: Optional[str] = None
    tag_vs_secondary: Optional[str] = None
    tag_level: Optional[str] = None
    reference: TagAuditReferenceSchema
    origin: TagAuditOriginSchema
    segments: Optional[TagAuditSegmentsSchema] = None
    audit_level: str
    priority: str
    options: list[TagAuditOptionSchema] = []
    reviewed: bool = False
    bulk_value: Optional[int] = None
    confirmable: bool = False
    verdict: TagVerdictSchema
    open: bool


class TagAuditTotalsSchema(BaseModel):
    tracks: int
    valid_tags: int
    audited: int
    analysis_ok: int
    stale: int = 0


class TagAuditResponse(BaseModel):
    scanned: bool
    scan_id: Optional[str] = None
    scanned_at: Optional[str] = None
    rows: list[TagAuditRowSchema]
    groups: dict[str, int]
    origins: dict[str, int]
    decisions: dict[str, int]
    totals: TagAuditTotalsSchema
