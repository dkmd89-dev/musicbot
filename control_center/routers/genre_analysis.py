# -*- coding: utf-8 -*-
"""API der Genre-Analyse und zum Entfernen einzelner Genre-Aliase (nur Admins).

Die Analyse liest ausschliesslich. Geschrieben werden nur Entscheidungen zu
Befunden (Whitelist) und, nach ausdruecklicher Anfrage, ein entfernter Alias.
"""

from __future__ import annotations

import logging
from dataclasses import asdict
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query

from config import Config
from services import mapping_backups
from services.access_control import AccessLevel
from services.genre_alias_removal import AliasDependencyError, preview_alias_removal, remove_alias
from services.genre_analysis import GenreRow, get_report, record_decision, revoke_decision
from services.mapping_admin import MappingDomainError
from services.mapping_check_actions import WhitelistActionError

from ..dependencies import get_current_user_id, require_min_access_level, verify_same_origin
from ..schemas.errors import ErrorDetail
from ..schemas.genre_analysis import (
    AliasRemovalPreviewResponse,
    AliasRemovalResponse,
    GenreAnalysisResponse,
    GenreDecisionBody,
    GenreDecisionResponse,
    GenreFindingBody,
    GenreRowResponse,
)
from ..schemas.mapping_admin import COMMENT_LOSS_WARNING
from .mapping_admin import _mapping_http_error

_logger = logging.getLogger("control_center.genre_analysis")

router = APIRouter(
    prefix="/api/v1/admin",
    tags=["genre-analysis"],
    dependencies=[Depends(require_min_access_level(AccessLevel.ADMIN))],
)

_ALIASES = "/mappings/genre-aliases"


def _paths() -> dict:
    data_dir = Path(Config.DATA_DIR)
    return {
        "whitelist_path": data_dir / "consistency_whitelist.json",
        # Ausnahmen des Kommandozeilen-Checks, hier nur gelesen.
        "cli_whitelist_path": data_dir / "genre_consistency_whitelist.json",
    }


def _mapping_dir() -> Path:
    return Path(Config.GENRE_MAPPING_DIR)


def _action_error(exc: WhitelistActionError) -> HTTPException:
    return HTTPException(
        status_code=400,
        detail=ErrorDetail(code="GENRE_DECISION_INVALID", message=str(exc)).model_dump(),
    )


def _row(row: GenreRow) -> GenreRowResponse:
    data = asdict(row)
    data["top_artists"] = [{"name": name, "tracks": tracks} for name, tracks in row.top_artists]
    return GenreRowResponse(**data, open=row.open)


@router.get("/genre-analysis", response_model=GenreAnalysisResponse)
def get_genre_analysis():
    report = get_report(_mapping_dir(), Config().NAVIDROME_DB_PATH, **_paths())
    return GenreAnalysisResponse(
        available=report.available, message=report.message, rows=[_row(r) for r in report.rows])


@router.post(
    "/genre-analysis/decision", response_model=GenreDecisionResponse,
    dependencies=[Depends(verify_same_origin)],
)
def post_genre_decision(body: GenreDecisionBody, user_id: int = Depends(get_current_user_id)):
    try:
        result = record_decision(
            _mapping_dir(), Config().NAVIDROME_DB_PATH, **_paths(),
            check=body.check, key=body.key, reason=body.reason)
    except WhitelistActionError as exc:
        raise _action_error(exc) from exc
    if result["changed"]:
        _logger.info("[control_center] Genre-Befund vermerkt: check=%s key=%r reason=%s user_id=%s",
                     body.check, body.key, body.reason, user_id)
    return result


@router.post(
    "/genre-analysis/decision/remove", response_model=GenreDecisionResponse,
    dependencies=[Depends(verify_same_origin)],
)
def post_genre_decision_remove(body: GenreFindingBody, user_id: int = Depends(get_current_user_id)):
    try:
        result = revoke_decision(_paths()["whitelist_path"], body.check, body.key)
    except WhitelistActionError as exc:
        raise _action_error(exc) from exc
    if result["changed"]:
        _logger.info("[control_center] Genre-Entscheidung zurückgenommen: check=%s key=%r user_id=%s",
                     body.check, body.key, user_id)
    return result


@router.get(f"{_ALIASES}/removal-preview", response_model=AliasRemovalPreviewResponse)
def get_alias_removal_preview(key: str = Query(max_length=200)):
    try:
        impact = preview_alias_removal(_mapping_dir(), key, Config().NAVIDROME_DB_PATH)
    except MappingDomainError as exc:
        raise _mapping_http_error(exc) from exc
    return AliasRemovalPreviewResponse(
        **asdict(impact), requires_acknowledgement=impact.requires_acknowledgement,
        comment_warning=COMMENT_LOSS_WARNING)


@router.delete(_ALIASES, response_model=AliasRemovalResponse, dependencies=[Depends(verify_same_origin)])
def delete_alias(
    key: str = Query(max_length=200),
    etag: str = Query(min_length=1, max_length=64),
    acknowledged: bool = False,
    user_id: int = Depends(get_current_user_id),
):
    try:
        result = remove_alias(
            _mapping_dir(), key, Config().NAVIDROME_DB_PATH, expected_etag=etag,
            acknowledged=acknowledged, backup_dir=mapping_backups.default_backup_dir(Config))
    except AliasDependencyError as exc:
        raise HTTPException(
            status_code=409,
            detail=ErrorDetail(code="MAPPING_ACKNOWLEDGEMENT_REQUIRED", message=str(exc)).model_dump(),
        ) from exc
    except MappingDomainError as exc:
        raise _mapping_http_error(exc) from exc
    _logger.info("[control_center] Genre-Alias entfernt: key=%r canonical=%r outcome=%s user_id=%s",
                 result.impact.key, result.impact.canonical, result.impact.outcome, user_id)
    return AliasRemovalResponse(
        removed=result.removed, new_etag=result.new_etag,
        message=f"Alias „{result.impact.key}“ wurde entfernt. Wirkt erst nach einem Bot-Neustart.")
