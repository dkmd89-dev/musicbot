# -*- coding: utf-8 -*-
"""API der Genre-Analyse und zum Entfernen einzelner Genre-Aliase (nur Admins).

Die Analyse liest ausschliesslich. Geschrieben werden nur Entscheidungen zu
Befunden (Whitelist) und, nach ausdruecklicher Anfrage, entfernte Aliase und
ungenutzte Hierarchie-Genres sowie das Zusammenfuehren eines Genres mit seinem
Alias-Ziel.
"""

from __future__ import annotations

import logging
from dataclasses import asdict
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query

from config import Config
from services import genre_audit, mapping_backups
from services.access_control import AccessLevel
from services.decision_contract import DecisionError
from services.genre_alias_removal import AliasDependencyError, preview_alias_removal, remove_alias
from services.genre_analysis import GenreRow, get_report, record_decision, revoke_decision
from services.genre_bulk_removal import remove_unused_genres
from services.genre_merge import merge_genre, preview_merge, undo_merge
from services.mapping_admin import MappingDomainError
from services.mapping_check_actions import GENRE_ANALYSIS_CHECKS, WhitelistActionError

from ..dependencies import get_current_user_id, require_min_access_level, verify_same_origin
from ..genre_audit import GenreAudit, get_genre_audit
from ..schemas.mapping_audit import DeleteReasonBody
from ..schemas.errors import ErrorDetail
from ..schemas.genre_analysis import (
    AliasRemovalPreviewResponse,
    AliasRemovalResponse,
    GenreAnalysisResponse,
    GenreAuditResponse,
    GenreDecisionBody,
    GenreDecisionResponse,
    GenreFindingBody,
    GenreMergeBody,
    GenreMergePreviewResponse,
    GenreMergeResponse,
    GenreMergeUndo,
    GenreMergeUndoResponse,
    GenreRemovalBody,
    GenreRemovalResponse,
    GenreRowResponse,
)
from ..schemas.mapping_admin import COMMENT_LOSS_WARNING
from .decision_errors import decision_http_error
from .mapping_admin import _mapping_http_error

_logger = logging.getLogger("control_center.genre_analysis")

router = APIRouter(
    prefix="/api/v1/admin",
    tags=["genre-analysis"],
    dependencies=[Depends(require_min_access_level(AccessLevel.ADMIN))],
)

_ALIASES = "/mappings/genre-aliases"


def _paths() -> dict:
    return {"whitelist_path": Path(Config.DATA_DIR) / "consistency_whitelist.json"}


def _mapping_dir() -> Path:
    return Path(Config.GENRE_MAPPING_DIR)


def _action_error(exc: WhitelistActionError) -> HTTPException:
    return HTTPException(
        status_code=400,
        detail=ErrorDetail(code="GENRE_DECISION_INVALID", message=str(exc)).model_dump(),
    )


def _finding_label(check: str) -> str:
    return f"Befund: {GENRE_ANALYSIS_CHECKS.get(check, check).removeprefix('Genre-Analyse — ')}"


def _row(row: GenreRow) -> GenreRowResponse:
    data = asdict(row)
    data["top_artists"] = [{"name": name, "tracks": tracks} for name, tracks in row.top_artists]
    return GenreRowResponse(**data, open=row.open)


@router.get("/genre-analysis", response_model=GenreAnalysisResponse)
def get_genre_analysis():
    report = get_report(_mapping_dir(), Config().NAVIDROME_DB_PATH, **_paths())
    return GenreAnalysisResponse(
        available=report.available, message=report.message, rows=[_row(r) for r in report.rows])


@router.get("/genre-analysis/audit", response_model=GenreAuditResponse)
def get_genre_audit_log(limit: int = Query(default=50, ge=1, le=500)):
    entries, total = genre_audit.read_entries(
        genre_audit.audit_path(Config.DATA_DIR), limit, genre_audit.GENRE_ANALYSIS_AREAS)
    return GenreAuditResponse(entries=entries, total=total)


@router.post(
    "/genre-analysis/decision", response_model=GenreDecisionResponse,
    dependencies=[Depends(verify_same_origin)],
)
def post_genre_decision(
    body: GenreDecisionBody, user_id: int = Depends(get_current_user_id),
    audit: GenreAudit = Depends(get_genre_audit),
):
    try:
        result = record_decision(
            _mapping_dir(), Config().NAVIDROME_DB_PATH, **_paths(),
            check=body.check, key=body.key, reason=body.reason, note=body.note, etag=body.etag)
    except DecisionError as exc:
        raise decision_http_error(exc) from exc
    except WhitelistActionError as exc:
        raise _action_error(exc) from exc
    if result["changed"]:
        _logger.info("[control_center] Genre-Befund vermerkt: check=%s key=%r reason=%s user_id=%s",
                     body.check, body.key, body.reason, user_id)
        audit.record(
            genre_audit.AREA_ANALYSIS, body.reason, genre=body.key, detail=_finding_label(body.check),
            reason=body.note.strip(), ref=genre_audit.finding_ref(body.check, body.key))
    return result


@router.post(
    "/genre-analysis/decision/remove", response_model=GenreDecisionResponse,
    dependencies=[Depends(verify_same_origin)],
)
def post_genre_decision_remove(
    body: GenreFindingBody, user_id: int = Depends(get_current_user_id),
    audit: GenreAudit = Depends(get_genre_audit),
):
    try:
        result = revoke_decision(_paths()["whitelist_path"], body.check, body.key)
    except WhitelistActionError as exc:
        raise _action_error(exc) from exc
    if result["changed"]:
        _logger.info("[control_center] Genre-Entscheidung zurückgenommen: check=%s key=%r user_id=%s",
                     body.check, body.key, user_id)
        audit.record(
            genre_audit.AREA_ANALYSIS, "reopened", genre=body.key, detail=_finding_label(body.check),
            ref=genre_audit.finding_ref(body.check, body.key))
    return result


@router.post(
    "/genre-analysis/remove-genres", response_model=GenreRemovalResponse,
    dependencies=[Depends(verify_same_origin)],
)
def post_remove_genres(
    body: GenreRemovalBody, user_id: int = Depends(get_current_user_id),
    audit: GenreAudit = Depends(get_genre_audit),
):
    try:
        plan, result = remove_unused_genres(
            _mapping_dir(), Config().NAVIDROME_DB_PATH, body.genres, **_paths(), reason=body.reason,
            expected_etag=body.etag, backup_dir=mapping_backups.default_backup_dir(Config))
    except MappingDomainError as exc:
        raise _mapping_http_error(exc) from exc
    removed = [change.genre for change in plan.changes]
    _logger.info("[control_center] Ungenutzte Genres entfernt: %r user_id=%s", removed, user_id)
    # Vollständig und ungekürzt: Das Protokoll ist die einzige Liste der entfernten Namen.
    audit.mapping(
        plan.mapping_id, "removed", plan, written=result.written,
        detail=f"Entfernt: {', '.join(plan.removed)}", reason=body.reason.strip())
    what = f"„{removed[0]}“ wurde" if len(removed) == 1 else f"{len(removed)} Genres wurden"
    return GenreRemovalResponse(
        removed=removed, written=result.written, new_etag=result.new_etag,
        backup_version_id=result.backup_version_id,
        message=f"{what} aus der Hierarchie entfernt. Wirkt erst nach einem Bot-Neustart.")


@router.get("/genre-analysis/merge-preview", response_model=GenreMergePreviewResponse)
def get_merge_preview(genre: str = Query(min_length=1, max_length=200)):
    try:
        return preview_merge(_mapping_dir(), Config().NAVIDROME_DB_PATH, genre, **_paths())
    except MappingDomainError as exc:
        raise _mapping_http_error(exc) from exc


@router.post(
    "/genre-analysis/merge", response_model=GenreMergeResponse, dependencies=[Depends(verify_same_origin)],
)
def post_merge(
    body: GenreMergeBody, user_id: int = Depends(get_current_user_id),
    audit: GenreAudit = Depends(get_genre_audit),
):
    try:
        result = merge_genre(
            _mapping_dir(), Config().NAVIDROME_DB_PATH, body.genre, **_paths(), reason=body.reason,
            expected_etag=body.etag, backup_dir=mapping_backups.default_backup_dir(Config))
    except MappingDomainError as exc:
        raise _mapping_http_error(exc) from exc
    plan = result.plan
    artists = [move.artist for move in plan.artists]
    _logger.info("[control_center] Genre zusammengeführt: %r -> %r artists=%d user_id=%s",
                 plan.genre, plan.target, len(artists), user_id)
    moved = f" · Artists umgestellt: {', '.join(artists)}" if artists else ""
    audit.record(
        "genre-hierarchy", "merged", genre=plan.genre, detail=f"Zusammengeführt mit „{plan.target}“{moved}",
        reason=body.reason.strip())
    return GenreMergeResponse(
        genre=plan.genre, target=plan.target, artists=artists,
        undo=GenreMergeUndo(
            genre=plan.genre, target=plan.target, hierarchy_version=result.hierarchy_version,
            artists_version=result.artists_version, etag=result.undo_etag),
        message=f"„{plan.genre}“ wurde mit „{plan.target}“ zusammengeführt. Wirkt erst nach einem Bot-Neustart.")


@router.post(
    "/genre-analysis/merge/undo", response_model=GenreMergeUndoResponse, dependencies=[Depends(verify_same_origin)],
)
def post_merge_undo(
    body: GenreMergeUndo, user_id: int = Depends(get_current_user_id),
    audit: GenreAudit = Depends(get_genre_audit),
):
    try:
        artists = undo_merge(
            _mapping_dir(), body.genre, body.target, hierarchy_version=body.hierarchy_version,
            artists_version=body.artists_version, expected_etag=body.etag,
            backup_dir=mapping_backups.default_backup_dir(Config))
    except MappingDomainError as exc:
        raise _mapping_http_error(exc) from exc
    _logger.info("[control_center] Zusammenführen zurückgenommen: %r artists=%d user_id=%s",
                 body.genre, len(artists), user_id)
    audit.record(
        "genre-hierarchy", "restored", genre=body.genre, detail=f"Zusammenführen mit „{body.target}“ zurückgenommen")
    return GenreMergeUndoResponse(
        artists=artists, message=f"„{body.genre}“ gilt wieder wie vor dem Zusammenführen.")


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
    *,
    body: DeleteReasonBody,
    user_id: int = Depends(get_current_user_id),
    audit: GenreAudit = Depends(get_genre_audit),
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
    audit.record(
        "genre-aliases", "removed", genre=result.impact.key, detail=f"Alias-Ziel war „{result.impact.canonical}“",
        reason=body.reason)
    return AliasRemovalResponse(
        removed=result.removed, new_etag=result.new_etag, backup_version_id=result.backup_version_id,
        message=f"Alias „{result.impact.key}“ wurde entfernt. Wirkt erst nach einem Bot-Neustart.")
