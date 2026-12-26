"""API für die Auto-Learn-Verwaltung: Featured Artists, Artist Aliases und Discogs Artist.

Dünne Orchestrierung über services/auto_learn_admin.py. Learn Genre bleibt
unter /api/v1/admin/mapping-checks/learn-genre (unverändert). Namen laufen als
Query-Parameter, nicht im Pfad: Artist-Namen können "/" enthalten.
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from config import Config
from services.access_control import AccessLevel
from services.auto_learn_admin import (
    AutoLearnAdminError,
    AutoLearnConflictError,
    AutoLearnNotFoundError,
    create_artist_alias,
    delete_artist_alias,
    delete_featured_artist,
    get_artist_aliases,
    get_featured_artists,
    promote_featured_artist,
    update_artist_alias,
    update_featured_artist,
)
from services.discogs_ids_admin import (
    add_manual_secondary_genres,
    delete_discogs_artist,
    get_discogs_artist_ids,
)
from services.mapping_backups import default_backup_dir

from ..genre_audit import GenreAudit, get_genre_audit
from ..schemas.mapping_audit import DeleteReasonBody
from ..dependencies import (
    get_current_user_id,
    require_min_access_level,
    verify_same_origin,
)

_logger = logging.getLogger("control_center.auto_learn")

router = APIRouter(
    prefix="/api/v1/admin/auto-learn",
    tags=["auto-learn"],
    dependencies=[Depends(require_min_access_level(AccessLevel.ADMIN))],
)

_ETAG = Field(min_length=64, max_length=64)
_NAME = Query(min_length=1, max_length=200)
_KEY = Query(min_length=3, max_length=220)
_ETAG_QUERY = Query(min_length=64, max_length=64)


class FeaturedUpdateBody(BaseModel):
    canonical: str = Field(min_length=1, max_length=200)
    primary_artists: list[str] = Field(default_factory=list, max_length=50)
    expected_etag: str = _ETAG


class EtagBody(BaseModel):
    expected_etag: str = _ETAG


class AliasCreateBody(BaseModel):
    raw: str = Field(min_length=1, max_length=200)
    canonical: str = Field(min_length=1, max_length=200)
    expected_etag: str = _ETAG


class DiscogsSecondaryBody(BaseModel):
    key: str = Field(min_length=3, max_length=220)
    genres: list[str] = Field(min_length=1, max_length=20)
    expected_etag: str = Field(min_length=16, max_length=16)


class AliasUpdateBody(BaseModel):
    canonical: str = Field(min_length=1, max_length=200)
    expected_etag: str = _ETAG


def _mapping_dir() -> Path:
    return Path(Config.GENRE_MAPPING_DIR)


def _backup_dir() -> Path:
    return default_backup_dir(Config)


def _run(action, code: str, *args, **kwargs):
    """Übersetzt Service-Fehler in HTTP-Fehler (409 Konflikt, 404, 400)."""
    try:
        return action(*args, **kwargs)
    except AutoLearnConflictError as exc:
        raise HTTPException(409, {"code": "AUTO_LEARN_CONFLICT", "message": str(exc)}) from exc
    except AutoLearnNotFoundError as exc:
        raise HTTPException(404, {"code": "AUTO_LEARN_NOT_FOUND", "message": str(exc)}) from exc
    except AutoLearnAdminError as exc:
        raise HTTPException(400, {"code": code, "message": str(exc)}) from exc
    except OSError as exc:
        # Backup- oder Schreibfehler: nichts wurde geschrieben (Backup zuerst).
        _logger.error("[control_center] Auto-Learn-Schreibfehler: %s", type(exc).__name__)
        raise HTTPException(
            500, {"code": "AUTO_LEARN_WRITE_FAILED", "message": "Speichern fehlgeschlagen; die Datei blieb unverändert."}
        ) from exc


# ── Featured Artists ────────────────────────────────────────────────────────


@router.get("/featured-artists")
def get_featured():
    return get_featured_artists(_mapping_dir())


@router.put("/featured-artists", dependencies=[Depends(verify_same_origin)])
def put_featured(
    body: FeaturedUpdateBody, name: str = _NAME, user_id: int = Depends(get_current_user_id), audit: GenreAudit = Depends(get_genre_audit),
):
    result = _run(
        update_featured_artist, "AUTO_LEARN_FEATURED_INVALID",
        _mapping_dir(), name, body.canonical, body.primary_artists, body.expected_etag,
        backup_dir=_backup_dir(),
    )
    _logger.info("[control_center] Featured Artist geändert: artist=%r user_id=%s", name, user_id)
    if result["changed"]:
        audit.record(
            "featured-artists", "saved", genre=result["artist"],
            detail=f"Primary Artists: {', '.join(body.primary_artists)}"
            + (f" (vorher „{name}“)" if result["artist"] != name else ""))
    return result


@router.post("/featured-artists/promote", dependencies=[Depends(verify_same_origin)])
def post_featured_promote(
    body: EtagBody, name: str = _NAME, user_id: int = Depends(get_current_user_id), audit: GenreAudit = Depends(get_genre_audit),
):
    result = _run(
        promote_featured_artist, "AUTO_LEARN_FEATURED_INVALID",
        _mapping_dir(), name, body.expected_etag, str(user_id), backup_dir=_backup_dir(),
    )
    _logger.info("[control_center] Featured Artist auf LEARNED: artist=%r user_id=%s", name, user_id)
    audit.record("featured-artists", "promoted", genre=result["artist"], detail="OBSERVED → LEARNED")
    return result


@router.delete("/featured-artists", dependencies=[Depends(verify_same_origin)])
def delete_featured(
    body: DeleteReasonBody, name: str = _NAME, expected_etag: str = _ETAG_QUERY,
    user_id: int = Depends(get_current_user_id), audit: GenreAudit = Depends(get_genre_audit),
):
    result = _run(
        delete_featured_artist, "AUTO_LEARN_FEATURED_INVALID",
        _mapping_dir(), name, expected_etag, backup_dir=_backup_dir(),
    )
    _logger.info("[control_center] Featured Artist verworfen: artist=%r user_id=%s", name, user_id)
    audit.record("featured-artists", "removed", genre=result["artist"], reason=body.reason)
    return result


# ── Artist Aliases ──────────────────────────────────────────────────────────


@router.get("/artist-aliases")
def get_aliases():
    return get_artist_aliases(_mapping_dir())


@router.post("/artist-aliases", dependencies=[Depends(verify_same_origin)])
def post_alias(
    body: AliasCreateBody, user_id: int = Depends(get_current_user_id), audit: GenreAudit = Depends(get_genre_audit),
):
    result = _run(
        create_artist_alias, "AUTO_LEARN_ALIAS_INVALID",
        _mapping_dir(), body.raw, body.canonical, body.expected_etag, backup_dir=_backup_dir(),
    )
    _logger.info("[control_center] Alias angelegt: alias=%r user_id=%s", body.raw, user_id)
    audit.record("artist-aliases", "saved", genre=result["raw"], detail=f"Angelegt: Ziel „{body.canonical}“")
    return result


@router.put("/artist-aliases", dependencies=[Depends(verify_same_origin)])
def put_alias(
    body: AliasUpdateBody, name: str = _NAME, user_id: int = Depends(get_current_user_id), audit: GenreAudit = Depends(get_genre_audit),
):
    result = _run(
        update_artist_alias, "AUTO_LEARN_ALIAS_INVALID",
        _mapping_dir(), name, body.canonical, body.expected_etag, backup_dir=_backup_dir(),
    )
    _logger.info("[control_center] Alias geändert: alias=%r user_id=%s", name, user_id)
    if result["changed"]:
        audit.record("artist-aliases", "saved", genre=result["raw"], detail=f"Ziel: „{body.canonical}“")
    return result


@router.delete("/artist-aliases", dependencies=[Depends(verify_same_origin)])
def delete_alias(
    body: DeleteReasonBody, name: str = _NAME, expected_etag: str = _ETAG_QUERY,
    user_id: int = Depends(get_current_user_id), audit: GenreAudit = Depends(get_genre_audit),
):
    result = _run(
        delete_artist_alias, "AUTO_LEARN_ALIAS_INVALID",
        _mapping_dir(), name, expected_etag, backup_dir=_backup_dir(),
    )
    _logger.info("[control_center] Alias gelöscht: alias=%r user_id=%s", name, user_id)
    audit.record("artist-aliases", "removed", genre=result["raw"], reason=body.reason)
    return result


# ── Discogs Artist (discogs_artist_ids.json) ────────────────────────────────


@router.get("/discogs-artists")
def get_discogs_artists():
    return get_discogs_artist_ids(_mapping_dir())


@router.delete("/discogs-artists", dependencies=[Depends(verify_same_origin)])
def delete_discogs_artists(
    body: DeleteReasonBody, key: str = _KEY, expected_etag: str = _ETAG_QUERY,
    user_id: int = Depends(get_current_user_id), audit: GenreAudit = Depends(get_genre_audit),
):
    result = _run(
        delete_discogs_artist, "AUTO_LEARN_DISCOGS_INVALID",
        _mapping_dir(), key, expected_etag, backup_dir=_backup_dir(),
    )
    _logger.info("[control_center] Discogs-Artist verworfen: key=%r user_id=%s", key, user_id)
    audit.record("discogs-artists", "removed", genre=key, reason=body.reason)
    return result


@router.post("/discogs-artists/secondary-genres", dependencies=[Depends(verify_same_origin)])
def post_discogs_secondary(
    body: DiscogsSecondaryBody, user_id: int = Depends(get_current_user_id), audit: GenreAudit = Depends(get_genre_audit),
):
    result = _run(
        add_manual_secondary_genres, "AUTO_LEARN_DISCOGS_INVALID",
        _mapping_dir(), body.key, body.genres, body.expected_etag, backup_dir=_backup_dir(),
    )
    _logger.info(
        "[control_center] Discogs-Genres als Secondary übernommen: key=%r genres=%s user_id=%s",
        body.key, result.get("added"), user_id,
    )
    if result.get("added"):
        audit.record(
            "discogs-artists", "saved", genre=body.key,
            detail=f"Als Secondary übernommen: {', '.join(result['added'])}")
    return result
