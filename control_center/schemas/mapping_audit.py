# control_center/schemas/mapping_audit.py
# -*- coding: utf-8 -*-
"""Gemeinsames Änderungsprotokoll der Mappings und die Pflichtbegründung für Löschungen."""

from __future__ import annotations

from typing import Annotated, List, Optional

from pydantic import BaseModel, StringConstraints

from services.genre_audit import MAX_REASON_LENGTH

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_REASON_LENGTH)]


class DeleteReasonBody(BaseModel):
    reason: Reason


class MappingAuditEntry(BaseModel):
    id: str = ""
    ts: str
    user_id: Optional[int] = None
    role: str = ""
    area: str = ""
    action: str
    subject: str = ""
    detail: str = ""
    reason: str = ""
    reverted: bool = False


class MappingAuditResponse(BaseModel):
    entries: List[MappingAuditEntry]
    total: int
