# control_center/routers/bpm_tag_audit.py
# -*- coding: utf-8 -*-
"""
Music Intelligence -> BPM Analyzer -> Tag-Pruefung.

Duenne Orchestrierung, keine Fachlogik (services/bpm/tag_audit.py). Ein einziger, strikt lesender
Endpunkt; es gibt keine Schreib-, Freigabe- oder Korrekturfunktion:

    GET /tag-audit   gueltige, aber unsicher analysierte BPM-Tags mit Pruefstufe

Gelesen werden Scan, Analyse-Cache, Referenzspeicher und Repair-Journal. ADMIN.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from services.access_control import AccessLevel
from services.bpm import tag_audit

from ..dependencies import require_min_access_level
from ..schemas.bpm_tag_audit import TagAuditResponse

router = APIRouter(
    prefix="/api/v1/music-intelligence/bpm",
    tags=["music-intelligence"],
    dependencies=[Depends(require_min_access_level(AccessLevel.ADMIN))],
)


@router.get("/tag-audit", response_model=TagAuditResponse)
def get_tag_audit() -> TagAuditResponse:
    return TagAuditResponse(**tag_audit.current_tag_audit())
