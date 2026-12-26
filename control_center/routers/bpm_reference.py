# control_center/routers/bpm_reference.py
# -*- coding: utf-8 -*-
"""
Music Intelligence -> BPM Analyzer -> Referenz-Abgleich.

Duenne Orchestrierung, keine Fachlogik (services/bpm/reference_*). Diese Endpunkte
schreiben ausschliesslich in den Referenzspeicher (data/bpm_reference.json):

    GET  /reference/overview         Quellen, Zaehler, Importverlauf
    GET  /reference/tracks           offene Tracks mit Zuordnung und Vergleich
    POST /reference/import/preview   CSV pruefen, nichts speichern
    POST /reference/import/commit    gepruefte CSV uebernehmen (confirmed=true)
    POST /reference/apply            bestaetigte Uebereinstimmungen ueber den bestehenden Schreibpfad schreiben
    POST /reference/link/bulk        viele eindeutige Uebereinstimmungen bestaetigen (confirmed=true)
    POST /reference/link             Treffer bestaetigen / ablehnen / zuruecknehmen

Nie in die Musikbibliothek, nie ein tmpo-Wert. Einzige Ausnahme ist `POST /apply`: Er startet
denselben Schreib-Job wie der BPM Analyzer (bestehender Executor) und schreibt nie den Referenzwert selbst.
Es gibt keine Beatport-Netzwerkanbindung. ADMIN, schreibende Aufrufe mit Same-Origin-Check.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Response

from logger import get_module_logger
from services.access_control import AccessLevel
from services.bpm import cache as bcache
from services.bpm import reference_service as rsvc
from services.bpm import reference_store as rstore
from services.bpm import reference_worksheet
from services.bpm import scanner
from services.bpm import service as bsvc
from services.jobs.job_registry import JobRegistry
from services.library_repair import bpm_service

from ..dependencies import get_current_user_id, require_min_access_level, verify_same_origin
from ..schemas.bpm_reference import (
    RefApplyRequest,
    RefApplyResponse,
    RefBulkConfirmRequest,
    RefBulkConfirmResponse,
    RefImportCommitRequest,
    RefImportPreviewRequest,
    RefLinkRequest,
    RefLinkResponse,
    RefOverviewResponse,
    RefTracksResponse,
)
from ..schemas.bpm import BpmApplyItemRequest, BpmApplyRequest
from ..schemas.errors import ErrorDetail
from ..schemas.jobs import JobSchema
from . import bpm as bpm_router
from .jobs import get_job_registry

router = APIRouter(
    prefix="/api/v1/music-intelligence/bpm/reference",
    tags=["music-intelligence"],
    dependencies=[Depends(require_min_access_level(AccessLevel.ADMIN))],
)
_logger = get_module_logger("control_center.bpm_reference")


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail=ErrorDetail(code=code, message=message).model_dump())


def _inputs():
    return (scanner.load_scan(bsvc.scan_path()), bcache.load_cache(bsvc.cache_path()),
            rstore.load_store(), rsvc.load_second_methods())


@router.get("/overview", response_model=RefOverviewResponse)
def get_overview() -> RefOverviewResponse:
    return RefOverviewResponse(**rsvc.build_reference_overview(*_inputs()))


@router.get("/tracks", response_model=RefTracksResponse)
def get_tracks() -> RefTracksResponse:
    return RefTracksResponse(**rsvc.build_reference_view(*_inputs()))


@router.get("/worksheet")
def get_worksheet() -> Response:
    """Arbeitsliste der offenen Tracks als CSV-Download; ausgefuellt nimmt sie der normale Import an."""
    text, _ = reference_worksheet.build_csv_text(
        scanner.load_scan(bsvc.scan_path()), bcache.load_cache(bsvc.cache_path()), open_only=True)
    return Response(text.encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="bpm_offene_tracks.csv"'})


@router.post("/import/preview", dependencies=[Depends(verify_same_origin)])
def import_preview(payload: RefImportPreviewRequest) -> dict:
    return rsvc.preview_import(payload.content, payload.filename)


@router.post("/import/commit", dependencies=[Depends(verify_same_origin)])
async def import_commit(payload: RefImportCommitRequest, user_id: int = Depends(get_current_user_id)) -> dict:
    if not payload.confirmed:
        raise _err(422, "CONFIRMATION_REQUIRED", "Der Import wurde nicht ausdrücklich bestätigt.")
    try:
        return await asyncio.to_thread(
            rsvc.commit_csv_import, payload.content, payload.filename, payload.content_sha256,
            payload.conflict_policy, f"control_center:{user_id}",
        )
    except rsvc.ReferenceImportError as e:
        raise _err(409 if e.code == "REFERENCE_CONTENT_CHANGED" else 422, e.code, str(e)) from e
    except OSError as e:
        _logger.error(f"Referenz-Import fehlgeschlagen: {e!r}")
        raise _err(500, "REFERENCE_STORE_WRITE_FAILED",
                   "Der Import konnte nicht gespeichert werden. Es wurde nichts verändert.") from e


@router.post("/link", response_model=RefLinkResponse, dependencies=[Depends(verify_same_origin)])
def set_link(payload: RefLinkRequest, user_id: int = Depends(get_current_user_id)) -> RefLinkResponse:
    scan = scanner.load_scan(bsvc.scan_path())
    if scan is None:
        raise _err(409, "BPM_SCAN_REQUIRED", "Bitte zuerst die Bibliothek scannen.")
    try:
        dec = rsvc.set_link(scan, bcache.load_cache(bsvc.cache_path()), payload.track_id, payload.action,
                            payload.ref_id, f"control_center:{user_id}")
    except rsvc.ReferenceLinkError as e:
        raise _err(404, "REFERENCE_LINK_NOT_FOUND", str(e)) from e
    except OSError as e:
        _logger.error(f"Referenz-Zuordnung fehlgeschlagen: {e!r}")
        raise _err(500, "REFERENCE_STORE_WRITE_FAILED", "Die Zuordnung konnte nicht gespeichert werden.") from e
    return RefLinkResponse(track_id=payload.track_id, confirmed=dec.get("confirmed"), rejected=dec.get("rejected") or [])


@router.post("/link/bulk", response_model=RefBulkConfirmResponse, dependencies=[Depends(verify_same_origin)])
async def bulk_confirm(payload: RefBulkConfirmRequest, user_id: int = Depends(get_current_user_id)) -> RefBulkConfirmResponse:
    """Bestaetigt eindeutige Treffer mit Uebereinstimmung gesammelt. Nur der Referenzspeicher wird geschrieben."""
    if not payload.confirmed:
        raise _err(422, "CONFIRMATION_REQUIRED", "Die Sammelbestätigung wurde nicht ausdrücklich bestätigt.")
    scan = scanner.load_scan(bsvc.scan_path())
    if scan is None:
        raise _err(409, "BPM_SCAN_REQUIRED", "Bitte zuerst die Bibliothek scannen.")
    try:
        result = await asyncio.to_thread(
            rsvc.bulk_confirm_matches, scan, bcache.load_cache(bsvc.cache_path()),
            [i.model_dump() for i in payload.items], f"control_center:{user_id}", rsvc.load_second_methods())
    except rsvc.ReferenceLinkError as e:
        raise _err(422, "REFERENCE_BULK_INVALID", str(e)) from e
    except OSError as e:
        _logger.error(f"Referenz-Sammelbestätigung fehlgeschlagen: {e!r}")
        raise _err(500, "REFERENCE_STORE_WRITE_FAILED",
                   "Die Zuordnungen konnten nicht gespeichert werden. Es wurde nichts verändert.") from e
    return RefBulkConfirmResponse(**result)


@router.post("/apply", response_model=RefApplyResponse, dependencies=[Depends(verify_same_origin)])
async def apply_confirmed(
    payload: RefApplyRequest,
    user_id: int = Depends(get_current_user_id),
    registry: JobRegistry = Depends(get_job_registry),
) -> RefApplyResponse:
    """Schreibt den Analyse-Wert aller bestaetigten Referenz-Uebereinstimmungen.

    Dieser Endpunkt schreibt nicht selbst: Er berechnet serverseitig neu, welche Tracks in Frage kommen,
    und startet damit denselben Schreib-Job wie `POST /bpm/apply` (Repair-Lock, 409 bei laufender Reparatur,
    Backup, Journal, SHA-256, Audio-Essence). Der Executor prueft jeden Track unabhaengig erneut."""
    if not payload.confirmed:
        raise _err(422, "CONFIRMATION_REQUIRED", "Das Schreiben wurde nicht ausdrücklich bestätigt.")
    scan = scanner.load_scan(bsvc.scan_path())
    if scan is None or scan.get("scan_id") != payload.scan_id:
        raise _err(409, "BPM_SCAN_CHANGED", "Der Scan hat sich seit der Ansicht geändert. Bitte neu laden.")
    plan = await asyncio.to_thread(
        rsvc.plan_reference_apply, scan, bcache.load_cache(bsvc.cache_path()), rstore.load_store(),
        payload.track_ids, bpm_service.MAX_ITEMS, rsvc.load_second_methods())
    if not plan["items"]:
        raise _err(422, "REFERENCE_APPLY_EMPTY", "Keine bestätigte Übereinstimmung mit passendem Analyse-Wert gefunden.")
    request = BpmApplyRequest(scan_id=payload.scan_id, confirmed=True, items=[
        BpmApplyItemRequest(track_id=i["track_id"], new_bpm=i["new_bpm"], individually_confirmed=True,
                            source="reference_match") for i in plan["items"]])
    job: JobSchema = await bpm_router.start_apply(request, user_id, registry)
    return RefApplyResponse(job=job.model_dump(mode="json"), planned=len(plan["items"]),
                            skipped=plan["skipped"], remaining=plan["remaining"])
