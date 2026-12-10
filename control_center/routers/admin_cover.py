# control_center/routers/admin_cover.py
# -*- coding: utf-8 -*-
"""Manuelles Cover-Embedding aus dem Artist-Metadaten-Editor."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from services.access_control import AccessLevel
from services.library_repair.cover_embed import (
    CoverEmbedError, MAX_COVER_BYTES, apply_cover, preview_cover,
)
from ..dependencies import get_current_user_id, require_min_access_level, verify_same_origin

router = APIRouter(
    prefix="/api/v1/admin/maintenance/cover-edit",
    tags=["admin-cover"],
    dependencies=[Depends(require_min_access_level(AccessLevel.ADMIN))],
)


async def _read_cover(request: Request) -> tuple[bytes, str]:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type not in {"image/jpeg", "image/png"}:
        raise HTTPException(status_code=415, detail="Nur JPEG- und PNG-Cover sind erlaubt.")
    data = await request.body()
    if not data or len(data) > MAX_COVER_BYTES:
        raise HTTPException(status_code=413, detail="Cover fehlt oder überschreitet 15 MB.")
    return data, content_type


@router.post("/preview", dependencies=[Depends(verify_same_origin)])
async def post_cover_preview(
    request: Request,
    artist: str = Query(...),
    target: str = Query(...),
    scope: str = Query(..., pattern="^(track|album)$"),
):
    data, _mime = await _read_cover(request)
    # Vollständige Bildprüfung bereits in apply_cover; Preview darf nichts schreiben.
    from services.library_repair.cover_embed import _cover_format
    try:
        _cover_format(data)
        result = preview_cover(artist, target, scope)
    except CoverEmbedError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result["message"] = "Vorschau – es wurde nichts geschrieben."
    return result


@router.post("/execute", dependencies=[Depends(verify_same_origin)])
async def post_cover_execute(
    request: Request,
    artist: str = Query(...),
    target: str = Query(...),
    scope: str = Query(..., pattern="^(track|album)$"),
    user_id: int = Depends(get_current_user_id),
):
    data, _mime = await _read_cover(request)
    try:
        result = apply_cover(artist, target, scope, data)
    except CoverEmbedError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result["triggered_by"] = f"control_center:{user_id}"
    return result
