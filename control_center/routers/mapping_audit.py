# control_center/routers/mapping_audit.py
# -*- coding: utf-8 -*-
"""Lesender Zugriff auf das gemeinsame Änderungsprotokoll der Mappings (nur ADMIN)."""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, Query

from config import Config
from services import genre_audit
from services.access_control import AccessLevel

from ..dependencies import require_min_access_level
from ..schemas.mapping_audit import MappingAuditEntry, MappingAuditResponse

router = APIRouter(
    prefix="/api/v1/admin/mapping-audit",
    tags=["mapping-audit"],
    dependencies=[Depends(require_min_access_level(AccessLevel.ADMIN))],
)


@router.get("", response_model=MappingAuditResponse)
def get_mapping_audit(
    area: List[str] = Query(default=[], max_length=30), limit: int = Query(default=50, ge=1, le=500),
):
    """Neueste Vorgänge zuerst; ohne `area` alle Bereiche."""
    entries, total = genre_audit.read_entries(genre_audit.audit_path(Config.DATA_DIR), limit, frozenset(area))
    return MappingAuditResponse(
        entries=[MappingAuditEntry(**{**entry, "subject": entry.get("genre", "")}) for entry in entries], total=total)
