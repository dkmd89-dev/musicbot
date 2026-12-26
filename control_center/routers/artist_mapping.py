"""API für die manuellen Artist-Mappings unter Mapping Checks.

Dünne Orchestrierung über services/artist_mapping_admin.py. Bereiche (``area``):
``overrides`` (artist_overrides.json), ``known-artists`` (known_artists.yaml),
``case-preserve`` (case_preserve.yaml). Namen laufen als Query-Parameter, nicht
im Pfad: Artist-Namen können "/" enthalten (z. B. "ac/dc").
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from config import Config
from services.access_control import AccessLevel
from services.artist_mapping_admin import (
    ArtistMappingConflictError,
    ArtistMappingError,
    ArtistMappingNotFoundError,
    create_entry,
    delete_entry,
    get_entries,
    update_entry,
)
from services.mapping_backups import default_backup_dir

from ..genre_audit import GenreAudit, get_genre_audit
from ..schemas.mapping_audit import DeleteReasonBody
from ..dependencies import (
    get_current_user_id,
    require_min_access_level,
    verify_same_origin,
)

_logger = logging.getLogger("control_center.artist_mapping")

router = APIRouter(
    prefix="/api/v1/admin/artist-mapping",
    tags=["artist-mapping"],
    dependencies=[Depends(require_min_access_level(AccessLevel.ADMIN))],
)

_ETAG = Field(min_length=64, max_length=64)
_NAME = Query(min_length=1, max_length=200)
_ETAG_QUERY = Query(min_length=64, max_length=64)


class CreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    value: str | None = Field(default=None, max_length=200)
    expected_etag: str = _ETAG


class UpdateBody(BaseModel):
    new_name: str | None = Field(default=None, min_length=1, max_length=200)
    value: str | None = Field(default=None, max_length=200)
    expected_etag: str = _ETAG


def _audit_area(area: str) -> str:
    """Bereichsname im Änderungsprotokoll: die Seiten filtern nach "artist-overrides"."""
    return "artist-overrides" if area == "overrides" else area


def _target(value: str | None) -> str:
    return f": Zielwert „{value}“" if value else ""


def _mapping_dir() -> Path:
    return Path(Config.GENRE_MAPPING_DIR)


def _backup_dir() -> Path:
    return default_backup_dir(Config)


def _run(action, *args, **kwargs):
    """Übersetzt Service-Fehler in HTTP-Fehler (409 Konflikt, 404, 400)."""
    try:
        return action(*args, **kwargs)
    except ArtistMappingConflictError as exc:
        raise HTTPException(409, {"code": "ARTIST_MAPPING_CONFLICT", "message": str(exc)}) from exc
    except ArtistMappingNotFoundError as exc:
        raise HTTPException(404, {"code": "ARTIST_MAPPING_NOT_FOUND", "message": str(exc)}) from exc
    except ArtistMappingError as exc:
        raise HTTPException(400, {"code": "ARTIST_MAPPING_INVALID", "message": str(exc)}) from exc
    except OSError as exc:
        # Backup- oder Schreibfehler: nichts wurde geschrieben (Backup zuerst).
        _logger.error("[control_center] Artist-Mapping-Schreibfehler: %s", type(exc).__name__)
        raise HTTPException(
            500, {"code": "ARTIST_MAPPING_WRITE_FAILED", "message": "Speichern fehlgeschlagen; die Datei blieb unverändert."}
        ) from exc


@router.get("/{area}")
def get_area(area: str):
    return _run(get_entries, area, _mapping_dir())


@router.post("/{area}", dependencies=[Depends(verify_same_origin)])
def post_entry(
    area: str, body: CreateBody, user_id: int = Depends(get_current_user_id),
    audit: GenreAudit = Depends(get_genre_audit),
):
    result = _run(create_entry, area, _mapping_dir(), body.name, body.value, body.expected_etag, backup_dir=_backup_dir())
    _logger.info("[control_center] Artist-Mapping angelegt: area=%s name=%r user_id=%s", area, body.name, user_id)
    audit.record(_audit_area(area), "saved", genre=result["name"], detail=f"Angelegt{_target(body.value)}")
    return result


@router.put("/{area}", dependencies=[Depends(verify_same_origin)])
def put_entry(
    area: str, body: UpdateBody, name: str = _NAME, user_id: int = Depends(get_current_user_id),
    audit: GenreAudit = Depends(get_genre_audit),
):
    result = _run(
        update_entry, area, _mapping_dir(), name, body.new_name, body.value, body.expected_etag, backup_dir=_backup_dir(),
    )
    if result["changed"]:
        _logger.info("[control_center] Artist-Mapping geändert: area=%s name=%r user_id=%s", area, name, user_id)
        renamed = f" (vorher „{result['previous_name']}“)" if result["previous_name"] != result["name"] else ""
        audit.record(_audit_area(area), "saved", genre=result["name"], detail=f"Geändert{renamed}{_target(body.value)}")
    return result


@router.delete("/{area}", dependencies=[Depends(verify_same_origin)])
def delete_one(
    area: str, body: DeleteReasonBody, name: str = _NAME, expected_etag: str = _ETAG_QUERY,
    user_id: int = Depends(get_current_user_id), audit: GenreAudit = Depends(get_genre_audit),
):
    result = _run(delete_entry, area, _mapping_dir(), name, expected_etag, backup_dir=_backup_dir())
    _logger.info("[control_center] Artist-Mapping gelöscht: area=%s name=%r user_id=%s", area, name, user_id)
    audit.record(_audit_area(area), "removed", genre=result["name"], reason=body.reason)
    return result
