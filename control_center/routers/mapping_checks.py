"""API für Mapping-Prüfungen und kontrollierte Whitelist-Aktionen."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from config import Config
from services.access_control import AccessLevel
from services.mapping_checks import (
    check_all,
    check_consistency,
    check_json,
    check_yaml,
    get_learn_genre,
)
from services.mapping_check_actions import (
    WhitelistActionError,
    add_confirmation,
    remove_confirmation,
)

from ..dependencies import (
    get_current_user_id,
    require_min_access_level,
    verify_same_origin,
)


_logger = logging.getLogger("control_center.mapping_checks")

router = APIRouter(
    prefix="/api/v1/admin/mapping-checks",
    tags=["mapping-checks"],
    dependencies=[Depends(require_min_access_level(AccessLevel.ADMIN))],
)


class FindingActionBody(BaseModel):
    check: str = Field(min_length=1, max_length=128)
    key: str = Field(min_length=1, max_length=500)


def _mapping_dir() -> Path:
    return Path(Config.GENRE_MAPPING_DIR)


def _whitelist_path() -> Path:
    return Path(Config.DATA_DIR) / "consistency_whitelist.json"


def _action_error(exc: WhitelistActionError) -> HTTPException:
    return HTTPException(
        status_code=400,
        detail={
            "code": "MAPPING_CHECK_ACTION_INVALID",
            "message": str(exc),
        },
    )


@router.get("/yaml")
def get_yaml_checks():
    return check_yaml(_mapping_dir())


@router.get("/json")
def get_json_checks():
    return check_json(_mapping_dir())


@router.get("/consistency")
def get_consistency_checks():
    return check_consistency(_mapping_dir(), _whitelist_path())


@router.get("/all")
def get_all_mapping_checks():
    return check_all(_mapping_dir(), _whitelist_path())



@router.get("/learn-genre")
def get_learn_genre_entries():
    """Liefert OBSERVED-Einträge ausschließlich lesend."""
    return get_learn_genre(_mapping_dir())


@router.post(
    "/consistency/confirm",
    dependencies=[Depends(verify_same_origin)],
)
def post_confirm_finding(
    body: FindingActionBody,
    user_id: int = Depends(get_current_user_id),
):
    try:
        result = add_confirmation(
            _mapping_dir(),
            _whitelist_path(),
            body.check,
            body.key,
        )
    except WhitelistActionError as exc:
        raise _action_error(exc) from exc

    if result["changed"]:
        _logger.info(
            "[control_center] Mapping-Befund bestätigt: "
            "check=%s key=%r user_id=%s",
            body.check,
            body.key,
            user_id,
        )

    return result


@router.post(
    "/consistency/unconfirm",
    dependencies=[Depends(verify_same_origin)],
)
def post_unconfirm_finding(
    body: FindingActionBody,
    user_id: int = Depends(get_current_user_id),
):
    try:
        result = remove_confirmation(
            _whitelist_path(),
            body.check,
            body.key,
        )
    except WhitelistActionError as exc:
        raise _action_error(exc) from exc

    if result["changed"]:
        _logger.info(
            "[control_center] Mapping-Bestätigung zurückgenommen: "
            "check=%s key=%r user_id=%s",
            body.check,
            body.key,
            user_id,
        )

    return result
