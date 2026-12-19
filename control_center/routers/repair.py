# control_center/routers/repair.py
# -*- coding: utf-8 -*-
"""
GET /api/v1/library/repair-plan — Reparatur-Vorschau (read-only).

Reine Orchestrierung: fuehrt einen frischen Library-Health-Scan aus
(control_center/_library_scan.py — identischer Aufrufpfad wie
routers/health.py) und uebergibt den Report unveraendert an
services/library_repair/planner.py::plan_repairs() (per eigenem
Modul-Docstring: "Reine Funktion... Kein Dateisystem-Zugriff, keine
Ausfuehrung, keine externen Aufrufe"). Mappt das Ergebnis auf das duenne
API-Schema (control_center/schemas/repair.py). Keine eigene Planungs-
/Reparaturlogik hier (CLAUDE.md Abschnitt 4).

Zeigt nur, WAS eine Reparatur tun WUERDE (Master-Prompt Abschnitt 7/21:
Preview vor Execution) — kein Executor wird aufgerufen, keine Datei wird
veraendert. Ausfuehrende Endpunkte (Repair-Execution) sind bewusst NICHT
Teil dieses Schritts (Scope: "Preview, read-only").

Authentifiziert mit mindestens AccessLevel.ADMIN — identische Schwelle
wie routers/findings.py (Repair-Planung ist mindestens so sensibel wie
reine Findings-Anzeige: enthaelt zusaetzlich requires_approval/
is_destructive-Flags, die klar in den Administrations-/Reparaturbereich
gehoeren).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query

from services.access_control import AccessLevel
from logger import get_module_logger
from services.library_repair.album_consistency import (
    build_cover_preview,
    build_release_preview,
)
from services.library_repair.planner import plan_repairs
from services.library_repair.repair_service import (
    COVER_ARTWORK_CODES,
    METADATA_ISSUE_CODES,
    RepairServiceError,
    cover_display_metadata,
    select_cover_candidates,
    select_metadata_candidates,
    stored_report_scanned_at,
)
from services.library_repair.run_tracking import compute_repair_statistics, load_repair_history

from .._library_scan import load_cached_report, run_library_scan
from ..dependencies import require_min_access_level
from ..schemas.errors import ErrorDetail
from ..schemas.repair import (
    AlbumCoverPreviewResponse,
    AlbumReleasePreviewResponse,
    CoverRepairPreviewResponse,
    MetadataRepairPreviewResponse,
    cover_candidates_to_response,
    ArtistRepairPlanResponse,
    RepairHistoryResponse,
    RepairPlanResponse,
    RepairStatisticsResponse,
    plan_to_artist_response,
    plan_to_response,
    repair_history_to_response,
    repair_statistics_to_response,
)

router = APIRouter(
    prefix="/api/v1/library",
    tags=["library-repair"],
    dependencies=[Depends(require_min_access_level(AccessLevel.ADMIN))],
)
_logger = get_module_logger("control_center.repair")


@router.get("/repair-plan", response_model=RepairPlanResponse)
def get_repair_plan() -> RepairPlanResponse:
    report = run_library_scan(logger=_logger)
    plan = plan_repairs(report)
    return plan_to_response(plan)


@router.get("/repair-plan/by-artist", response_model=ArtistRepairPlanResponse)
def get_repair_plan_by_artist() -> ArtistRepairPlanResponse:
    """Pendant zur Telegram-Pro-Artist-Auswahl (ARCH-033 §12) — L2/L3 sind
    bewusst NICHT als globaler Batch wie SAFE_AUTOMATIC ausführbar,
    sondern nur pro Artist (docs/adr/0003). Eigener, frischer Scan (wie
    GET /repair-plan) statt Wiederverwendung eines evtl. veralteten
    Client-Zustands."""
    report = run_library_scan(logger=_logger)
    plan = plan_repairs(report)
    return plan_to_artist_response(plan)


@router.get("/repair-plan/cover", response_model=CoverRepairPreviewResponse)
def get_cover_repair_plan() -> CoverRepairPreviewResponse:
    """Cover-Vorschau aus dem GESPEICHERTEN Health-Report — bewusst
    load_cached_report() statt run_library_scan(): kein Scan beim Öffnen,
    Laden oder Aktualisieren. Nur offene ARTWORK_*-Findings (Report-Status
    und aktuelle Findings-Registry)."""
    report, stale = load_cached_report(logger=_logger)
    if report is None:
        request_id = uuid.uuid4().hex
        _logger.warning(f"[{request_id}] Kein persistenter Library-Report vorhanden")
        raise HTTPException(
            status_code=404,
            detail=ErrorDetail(
                code="LIBRARY_REPORT_MISSING",
                message=(
                    "Noch kein Library-Report vorhanden. Bitte zuerst einen "
                    "Health-Scan ausführen."
                ),
                request_id=request_id,
            ).model_dump(),
        )
    try:
        candidates = select_cover_candidates(report)
    except RepairServiceError as e:
        request_id = uuid.uuid4().hex
        _logger.error(f"[{request_id}] Cover-Vorschau nicht möglich: {e}")
        raise HTTPException(
            status_code=500,
            detail=ErrorDetail(
                code="COVER_PLAN_FAILED",
                message="Die Cover-Vorschau konnte nicht erstellt werden.",
                request_id=request_id,
            ).model_dump(),
        ) from e
    return cover_candidates_to_response(
        candidates, sorted(COVER_ARTWORK_CODES),
        report_scanned_at=stored_report_scanned_at(report), stale=stale,
        display_metadata=cover_display_metadata(report),
    )


@router.get("/repair-plan/metadata", response_model=MetadataRepairPreviewResponse)
def get_metadata_repair_plan() -> MetadataRepairPreviewResponse:
    """MusicBrainz-Metadaten-Vorschau aus dem GESPEICHERTEN Health-Report —
    wie /repair-plan/cover bewusst load_cached_report() statt eines Scans.
    Nur offene META_MB_RECORDING/RELEASE_MISSING- und META_ISRC_MISSING-
    Findings; META_TRACK_NUMBER_MISSING ist nicht enthalten."""
    report, stale = load_cached_report(logger=_logger)
    if report is None:
        request_id = uuid.uuid4().hex
        _logger.warning(f"[{request_id}] Kein persistenter Library-Report vorhanden")
        raise HTTPException(
            status_code=404,
            detail=ErrorDetail(
                code="LIBRARY_REPORT_MISSING",
                message=(
                    "Noch kein Library-Report vorhanden. Bitte zuerst einen "
                    "Health-Scan ausführen."
                ),
                request_id=request_id,
            ).model_dump(),
        )
    try:
        candidates = select_metadata_candidates(report)
    except RepairServiceError as e:
        request_id = uuid.uuid4().hex
        _logger.error(f"[{request_id}] Metadaten-Vorschau nicht möglich: {e}")
        raise HTTPException(
            status_code=500,
            detail=ErrorDetail(
                code="METADATA_PLAN_FAILED",
                message="Die Metadaten-Vorschau konnte nicht erstellt werden.",
                request_id=request_id,
            ).model_dump(),
        ) from e
    return MetadataRepairPreviewResponse(**cover_candidates_to_response(
        candidates, sorted(METADATA_ISSUE_CODES),
        report_scanned_at=stored_report_scanned_at(report), stale=stale,
        display_metadata=cover_display_metadata(report),
    ).model_dump())


def _album_report_or_404() -> tuple[dict, bool]:
    report, stale = load_cached_report(logger=_logger)
    if report is None:
        request_id = uuid.uuid4().hex
        _logger.warning(f"[{request_id}] Kein persistenter Library-Report vorhanden")
        raise HTTPException(
            status_code=404,
            detail=ErrorDetail(
                code="LIBRARY_REPORT_MISSING",
                message=(
                    "Noch kein Library-Report vorhanden. Bitte zuerst einen "
                    "Health-Scan ausführen."
                ),
                request_id=request_id,
            ).model_dump(),
        )
    return report, stale


def _album_preview_or_500(build, report: dict, what: str) -> list[dict]:
    try:
        return build(report)
    except RepairServiceError as e:
        request_id = uuid.uuid4().hex
        _logger.error(f"[{request_id}] {what}-Vorschau nicht möglich: {e}")
        raise HTTPException(
            status_code=500,
            detail=ErrorDetail(
                code="ALBUM_PLAN_FAILED",
                message=f"Die {what}-Vorschau konnte nicht erstellt werden.",
                request_id=request_id,
            ).model_dump(),
        ) from e


@router.get("/repair-plan/album-cover", response_model=AlbumCoverPreviewResponse)
def get_album_cover_plan() -> AlbumCoverPreviewResponse:
    """Vorschau „Album-Cover vereinheitlichen“ (nur ALBUM_COVER_INCONSISTENT)
    aus dem GESPEICHERTEN Health-Report — load_cached_report(), kein Scan.
    Die Cover-Maße der Album-Tracks werden nur gelesen."""
    report, stale = _album_report_or_404()
    albums = _album_preview_or_500(build_cover_preview, report, "Album-Cover")
    return AlbumCoverPreviewResponse(
        report_scanned_at=stored_report_scanned_at(report), stale=stale,
        total=len(albums), albums=albums,
    )


@router.get("/repair-plan/album-release-id", response_model=AlbumReleasePreviewResponse)
def get_album_release_id_plan() -> AlbumReleasePreviewResponse:
    """Vorschau „Release-ID vereinheitlichen“ (nur
    ALBUM_RELEASE_ID_INCONSISTENT) aus dem GESPEICHERTEN Health-Report —
    ohne Scan, ohne Vorauswahl einer ID."""
    report, stale = _album_report_or_404()
    albums = _album_preview_or_500(build_release_preview, report, "Release-ID")
    return AlbumReleasePreviewResponse(
        report_scanned_at=stored_report_scanned_at(report), stale=stale,
        total=len(albums), albums=albums,
    )


@router.get("/repairs/history", response_model=RepairHistoryResponse)
def get_repair_history(
    limit: int = Query(default=50, ge=1, le=500),
) -> RepairHistoryResponse:
    """Repair-/Maintenance-History (services/library_repair/run_tracking.py::
    load_repair_history()) — gemeinsamer Run-Index ueber beide Flows,
    neueste zuerst (bereits so sortiert von load_repair_history()). Read-only,
    kein Scan. `total` ist die ungekuerzte Gesamtzahl alter Runs, `runs` die
    auf `limit` gekuerzte Teilmenge — identisches Prinzip wie GET
    .../findings/accepted (routers/findings.py)."""
    all_runs = load_repair_history()
    return repair_history_to_response(all_runs[:limit], total=len(all_runs))


@router.get("/repairs/statistics", response_model=RepairStatisticsResponse)
def get_repair_statistics() -> RepairStatisticsResponse:
    """services/library_repair/run_tracking.py::compute_repair_statistics()
    unveraendert uebernommen — reines Mapping, keine eigene Aggregation
    hier (CLAUDE.md Abschnitt 4)."""
    return repair_statistics_to_response(compute_repair_statistics())
