# -*- coding: utf-8 -*-
"""Entscheidungsdialog: gemeinsamer Vertrag aller Befunde (services/decision_contract.py)."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class DecisionDiffResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    before: str
    after: str


class DecisionOptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    label: str
    kind: Literal["noop", "mutate_manual", "mutate_auto", "delete_auto", "mutate_genre", "ignore"]
    badge: str
    effect: str
    diff: DecisionDiffResponse
    requires_reason: bool
    destructive: bool
    blocked: Optional[str]
    run: Dict[str, Any]


class DecisionDialogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    finding_type: str
    severity: str
    subject: str
    sources: List[str]
    etag: str
    recommended_option_id: str
    confidence: Literal["rule", "heuristic", "fallback", "none"]
    is_fallback: bool
    reason: str
    rule_trace: List[str]
    options: List[DecisionOptionResponse]


class DecisionBody(BaseModel):
    """Gewählte Option zu einem Konsistenzbefund; der ETag stammt aus der Anzeige."""

    check: str = Field(min_length=1, max_length=128)
    key: str = Field(min_length=1, max_length=500)
    option_id: str = Field(min_length=1, max_length=200)  # kann einen Genre-Namen enthalten
    etag: str = Field(min_length=64, max_length=64)
    # Leer erlaubt das Modell; ob eine Begründung Pflicht ist, entscheidet der Service.
    reason: str = Field(default="", max_length=1000)
