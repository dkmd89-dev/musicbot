# control_center/schemas/bpm.py
# -*- coding: utf-8 -*-
"""Duenne Pydantic-Modelle fuer Music Intelligence -> BPM Analyzer.
Reines Mapping der Service-Ergebnisse (services/bpm/service.py), keine Fachlogik."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class BpmOverviewResponse(BaseModel):
    scanned: bool
    scan_id: Optional[str] = None
    scanned_at: Optional[str] = None
    tracks_total: int
    with_bpm: int
    missing: int
    invalid: int
    unreadable: int
    analysed: int
    analysis_ok: int
    uncertain: int
    failed: int
    stale: int
    disagreements: int
    pending: int
    engine_available: bool
    engine: str
    analysis_running: bool
    repair_running: bool
    progress: Optional[dict] = None


class BpmReasonSchema(BaseModel):
    code: str
    value: Optional[float] = None
    limit: Optional[float] = None


class BpmAgreementSchema(BaseModel):
    state: str
    ratio: Optional[float] = None
    difference_bpm: Optional[float] = None
    difference_pct: Optional[float] = None
    tolerance_pct: Optional[float] = None


class BpmQualityValueSchema(BaseModel):
    value: Optional[float] = None
    limit: float
    ok: Optional[bool] = None


class BpmQualitySchema(BaseModel):
    confidence: BpmQualityValueSchema
    beat_cv: BpmQualityValueSchema


class BpmLevelSchema(BaseModel):
    bpm: int
    raw: float
    source: str


class BpmLevelsSchema(BaseModel):
    high: BpmLevelSchema
    low: BpmLevelSchema


class BpmAnalysisSchema(BaseModel):
    status: str
    failed: bool = False
    bpm: Optional[int] = None
    raw_bpm: Optional[float] = None
    secondary_bpm: Optional[float] = None
    confidence: Optional[float] = None
    beat_cv: Optional[float] = None
    candidates: list[int] = []
    reason: str = ""
    error: Optional[str] = None
    analysed_at: Optional[str] = None
    # Darstellung der Entscheidung (additiv; Status und Kandidaten bleiben massgeblich).
    reasons: list[BpmReasonSchema] = []
    agreement: Optional[BpmAgreementSchema] = None
    quality: Optional[BpmQualitySchema] = None
    levels: Optional[BpmLevelsSchema] = None
    segment_quality: Optional[dict] = None
    exact_bpm: Optional[float] = None  # Feinmessung, nur wenn alle Belege stimmen


class BpmRecommendationSchema(BaseModel):
    """Entscheidungshilfe, keine Freigabe. bpm None: bewusst keine Empfehlung."""
    bpm: Optional[int] = None
    certainty: Optional[Literal["HIGH", "MEDIUM"]] = None
    basis: str
    reference_bpm: Optional[float] = None
    reference_step: Optional[Literal["CONFIRM", "WRITE"]] = None


class BpmRowSchema(BaseModel):
    track_id: str
    rel: str
    artist: Optional[str] = None
    title: Optional[str] = None
    album: Optional[str] = None
    existing_bpm: Optional[int] = None
    existing_state: str
    cache_state: str
    analysis: Optional[BpmAnalysisSchema] = None
    issue_code: Optional[str] = None
    action: str
    proposed_bpm: Optional[int] = None
    candidates: list[int] = []
    bulk_eligible: bool
    requires_single_confirmation: bool
    reason: str = ""
    recommendation: Optional[BpmRecommendationSchema] = None


class BpmGroupsSchema(BaseModel):
    ready: int
    review: int
    disagreement: int
    failed: int


class BpmPreviewResponse(BaseModel):
    scanned: bool
    scan_id: Optional[str] = None
    scanned_at: Optional[str] = None
    rows: list[BpmRowSchema]
    groups: BpmGroupsSchema


class BpmNextStepSchema(BaseModel):
    code: str
    count: int


class BpmNextStepsResponse(BaseModel):
    steps: list[BpmNextStepSchema]  # empfohlene Reihenfolge, erster = naechster Schritt
    open_conflicts: int
    open_reviews: int


class BpmTagPrecisionRowSchema(BaseModel):
    track_id: str
    rel: str
    artist: Optional[str] = None
    title: Optional[str] = None
    album: Optional[str] = None
    tag_bpm: int
    exact_bpm: int
    reference_bpm: Optional[float] = None


class BpmTagPrecisionResponse(BaseModel):
    scanned: bool
    scan_id: Optional[str] = None
    measurable: int  # gueltige Tags, die noch nicht fein gemessen sind
    rows: list[BpmTagPrecisionRowSchema]


class BpmAnalyzeRequest(BaseModel):
    scope: Literal["eligible", "selected", "stale", "precision"] = "eligible"
    track_ids: list[str] = Field(default_factory=list, max_length=5000)
    include_valid: bool = False


class BpmSegmentCheckResponse(BaseModel):
    scanned: bool
    scan_id: Optional[str] = None
    selected: int = 0
    startable: bool = False
    by_status: dict[str, int] = Field(default_factory=dict)
    excluded: dict[str, int] = Field(default_factory=dict)
    segments: dict[str, int] = Field(default_factory=dict)


class BpmSegmentStartRequest(BaseModel):
    scan_id: str
    expected_count: int = Field(ge=1)  # die im Dialog bestaetigte Anzahl
    confirmed: bool = False
    scope: Literal["tags", "open"] = "tags"


class BpmTagReviewRequest(BaseModel):
    scan_id: str
    track_id: str
    reviewed: bool = True


class BpmTagReviewBulkRequest(BaseModel):
    scan_id: str = Field(min_length=1, max_length=64)
    track_ids: list[str] = Field(min_length=1, max_length=5000)
    confirmed: bool = False


class BpmTagReviewBulkResponse(BaseModel):
    reviewed: int
    skipped: list[str]


class BpmApplyItemRequest(BaseModel):
    track_id: str = Field(min_length=1, max_length=64)
    # bewusst ungetypt: der Service lehnt Nicht-Ganzzahlen mit eigener Meldung ab
    new_bpm: object
    individually_confirmed: bool = False
    overwrite_confirmed: bool = False
    # Herkunftsmarke fuer das Journal; nur dieser eine Wert ist zulaessig
    source: Optional[Literal["reference_match", "tag_audit", "tag_audit_bulk", "tag_precision"]] = None


class BpmApplyRequest(BaseModel):
    scan_id: str = Field(min_length=1, max_length=64)
    confirmed: bool = False
    items: list[BpmApplyItemRequest] = Field(default_factory=list, max_length=1000)


class BpmHistoryEntry(BaseModel):
    repair_id: str
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    triggered_by: Optional[str] = None
    status: str
    status_counts: dict = {}
    issue_codes: list[str] = []
    changed_files: list[str] = []
    rejected: int = 0
    dry_run: bool = False
    undo_of: Optional[str] = None  # repair_id des rueckgaengig gemachten Laufs


class BpmHistoryResponse(BaseModel):
    runs: list[BpmHistoryEntry]


class BpmRunTrackSchema(BaseModel):
    track_id: str
    rel: str
    artist: Optional[str] = None
    title: Optional[str] = None
    album: Optional[str] = None
    status: str
    error: Optional[str] = None
    before_bpm: Optional[int] = None
    before_state: Optional[str] = None
    after_bpm: Optional[int] = None  # None: Tag entfernt
    source: Optional[str] = None
    undoable: bool = False
    undo_blocker: Optional[str] = None


class BpmRunDetailResponse(BaseModel):
    run: BpmHistoryEntry
    scan_id: Optional[str] = None
    tracks: list[BpmRunTrackSchema]


class BpmUndoRequest(BaseModel):
    scan_id: str = Field(min_length=1, max_length=64)
    track_ids: list[str] = Field(default_factory=list, max_length=1000)
    confirmed: bool = False
