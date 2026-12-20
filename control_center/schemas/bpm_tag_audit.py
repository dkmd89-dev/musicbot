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
    audit_level: str
    priority: str


class TagAuditTotalsSchema(BaseModel):
    tracks: int
    valid_tags: int
    audited: int
    analysis_ok: int


class TagAuditResponse(BaseModel):
    scanned: bool
    scan_id: Optional[str] = None
    scanned_at: Optional[str] = None
    rows: list[TagAuditRowSchema]
    groups: dict[str, int]
    origins: dict[str, int]
    totals: TagAuditTotalsSchema
