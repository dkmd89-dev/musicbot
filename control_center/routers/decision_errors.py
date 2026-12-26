# -*- coding: utf-8 -*-
"""HTTP-Fehler der Entscheidungsdialoge, gemeinsam für Mapping Checks und Genre-Analyse."""

from __future__ import annotations

from fastapi import HTTPException

from services.decision_contract import DecisionConflictError, DecisionError, DecisionReasonError

from ..schemas.errors import ErrorDetail


def decision_http_error(exc: DecisionError) -> HTTPException:
    """409 bei geändertem Stand, 422 bei fehlender Begründung, sonst 400."""
    status, code = 400, "DECISION_INVALID"
    if isinstance(exc, DecisionConflictError):
        status, code = 409, "DECISION_CONFLICT"
    elif isinstance(exc, DecisionReasonError):
        status, code = 422, "MAPPING_REASON_REQUIRED"
    return HTTPException(status_code=status, detail=ErrorDetail(code=code, message=str(exc)).model_dump())
