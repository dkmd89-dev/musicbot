# control_center/genre_audit.py
# -*- coding: utf-8 -*-
"""Bindet das Genre-Protokoll an angemeldete Anfragen: Nutzer, Rolle und Ablageort."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, HTTPException

from config import Config
from services import genre_audit
from services.access_control import AccessLevel

from .dependencies import get_current_access_level, get_current_user_id
from .schemas.errors import ErrorDetail


class GenreAudit:
    """Schreibt Vorgänge im Namen der angemeldeten Person."""

    def __init__(self, user_id: int, role: str):
        self._who = {"user_id": user_id, "role": role}

    def record(self, area: str, action: str, **fields: str) -> None:
        genre_audit.record(genre_audit.audit_path(Config.DATA_DIR), area=area, action=action, **self._who, **fields)

    def mapping(
        self, mapping_id: str, action: str, plan: Any, *, written: bool,
        genre: str = "", detail: str = "", reason: str = "",
    ) -> None:
        """Vermerkt eine geschriebene Mapping-Änderung; andere Mappings und Leerläufe bleiben draußen."""
        if not written or mapping_id not in genre_audit.AUDITED_MAPPINGS:
            return
        added, removed, changed = (list(getattr(plan, name, None) or []) for name in ("added", "removed", "changed"))
        changed += list(getattr(plan, "moved", None) or [])
        names = [item.genre for item in getattr(plan, "changes", None) or []]
        if action == "saved" and removed and not added and not changed:
            action = "removed"
        self.record(
            mapping_id, action, genre=genre or (names[0] if len(names) == 1 else ""),
            detail=detail or genre_audit.describe_changes(added, removed, changed) or "Nur Kommentare oder Formatierung",
            reason=reason)


def get_genre_audit(
    user_id: int = Depends(get_current_user_id), level: AccessLevel = Depends(get_current_access_level),
) -> GenreAudit:
    return GenreAudit(user_id, level.name)


def pop_reason(payload: dict) -> str:
    """Nimmt die freiwillige Begründung aus einem Mapping-Body; sie gehört nicht zum Mapping."""
    reason: Optional[Any] = payload.pop("reason", None)
    if reason is None:
        return ""
    if not isinstance(reason, str) or len(reason) > genre_audit.MAX_REASON_LENGTH:
        raise HTTPException(status_code=422, detail=ErrorDetail(
            code="MAPPING_INVALID_INPUT",
            message=f"Die Begründung muss Text mit höchstens {genre_audit.MAX_REASON_LENGTH} Zeichen sein.").model_dump())
    return reason.strip()
