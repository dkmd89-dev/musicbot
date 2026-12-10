# control_center/routers/admin_cover.py
# -*- coding: utf-8 -*-
"""Manuelles Cover-Embedding aus dem Artist-Metadaten-Editor."""
from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Body

from config import Config
from logger import get_module_logger
from services.access_control import AccessLevel
from services.metadata.cover_processor import CoverProcessor
from services.library_health.tag_reader import read_tags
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


# --- Automatische Cover-Suche via Bot-Engine (CoverProcessor) ---

class AutoCoverRequest(BaseModel):
    artist: str
    target: str
    scope: str


@router.post("/fetch-auto", dependencies=[Depends(verify_same_origin)])
async def post_cover_fetch_auto(
    req: AutoCoverRequest,
    user_id: int = Depends(get_current_user_id),
):
    config = Config()
    logger = get_module_logger("control_center.cover_auto")
    library_root = Path(config.LIBRARY_DIR)

    track_title = None

    if req.scope == "track":
        # Versuche, den echten Titel aus den Metadaten der Datei zu lesen
        file_path = library_root / req.target
        if file_path.is_file():
            try:
                tags = read_tags(file_path)
                track_title = tags.title
                if track_title:
                    logger.info(f"Tags gelesen: Titel='{track_title}'")
            except Exception as e:
                logger.warning(f"Konnte Tags nicht lesen ({e}), nutze Dateinamen.")

        if not track_title:
            # Fallback: Dateiname ohne Endung und ohne fuehrende Jahreszahl
            stem = req.target.split("/")[-1].rsplit(".", 1)[0]
            track_title = re.sub(r"^\d{4}\s*-\s*", "", stem)
            logger.info(f"Fallback auf Dateinamen: '{track_title}'")
    else:
        track_title = req.target

    if not track_title:
        raise HTTPException(status_code=400, detail="Kein Suchbegriff gefunden.")

    logger.info(f"Auto-Cover Suche: Artist='{req.artist}', Titel='{track_title}'")
    cp = CoverProcessor(fanart_api_key=getattr(config, "FANART_API_KEY", None), logger=logger)

    try:
        cover_bytes, source = cp.get_cover_art(
            artist_name=req.artist,
            track_title=track_title,
        )
        if not cover_bytes:
            raise HTTPException(status_code=404, detail="Kein Cover über die Bot-Engine gefunden.")

        result = apply_cover(req.artist, req.target, req.scope, cover_bytes)
        result["source"] = source
        result["triggered_by"] = f"control_center:{user_id}"
        return result
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(f"Cover-Suche fehlgeschlagen: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))


# --- Debug-Logging vom Frontend ---

@router.post("/debug-log", dependencies=[Depends(verify_same_origin)])
async def js_debug_log(payload: dict = Body(...)):
    logger = get_module_logger("js_debug")
    logger.warning(f"[JS-DEBUG] {payload.get('msg')} | Extra: {payload.get('data')}")
    return {"status": "ok"}
