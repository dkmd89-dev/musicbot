# control_center/routers/bpm.py
# -*- coding: utf-8 -*-
"""
Music Intelligence -> BPM Analyzer.

Duenne Orchestrierung, keine Fachlogik (services/bpm/*, services/library_repair/
bpm_*). Strikte Trennung:

    Scan (POST /scan)       liest tmpo-Werte, schreibt nichts
    Analyse (POST /analyze) Subprozess, read-only, Ergebnisse im Cache
    Vorschau (GET /preview) read-only
    Segmente (POST /segment-check) Analyse nur fuer gueltige, aber unsichere Tags;
                            Auswahl serverseitig, ergaenzt nur den Analyse-Cache
    Bestaetigen (POST /tag-review) merkt "Tag ist richtig", aendert keine Datei
    Apply (POST /apply)     schreibt BPM-Werte, nur mit confirmed=true und
                            serverseitig validierten Freigaben
    Rueckgaengig (POST /history/{id}/undo) stellt den protokollierten Wert vor
                            einem Lauf wieder her, gleicher Schreibweg wie Apply

Scan/Analyse/Apply sind Jobs der gemeinsamen JobRegistry (Fortschritt und
Abbruch ueber /api/v1/jobs/{id}). Abbrechen einer Analyse loest nie einen
Schreibvorgang aus. Alle Endpunkte erfordern ADMIN, schreibende zusaetzlich
einen Same-Origin-Check.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request

from config import Config
from logger import get_module_logger
from services.access_control import AccessLevel
from services.bpm import engine, next_steps, recommendation, runner, scanner
from services.bpm import reference_store as rstore
from services.bpm import cache as bcache
from services.bpm import service as bsvc
from services.bpm import tag_audit, tag_precision, tag_reviews
from services.jobs.job_registry import JobRegistry
from services.jobs.models import JobStatus
from services.library_repair import bpm_service, bpm_undo
from services.library_repair.run_tracking import (
    RepairAlreadyRunningError,
    is_repair_running,
    load_repair_history,
)

from ..dependencies import get_current_user_id, require_min_access_level, verify_same_origin
from ..schemas.bpm import (
    BpmAnalyzeRequest,
    BpmApplyRequest,
    BpmHistoryEntry,
    BpmHistoryResponse,
    BpmNextStepsResponse,
    BpmOverviewResponse,
    BpmPreviewResponse,
    BpmRunDetailResponse,
    BpmSegmentCheckResponse,
    BpmSegmentStartRequest,
    BpmTagPrecisionResponse,
    BpmTagReviewBulkRequest,
    BpmTagReviewBulkResponse,
    BpmTagReviewRequest,
    BpmUndoRequest,
)
from ..schemas.errors import ErrorDetail
from ..schemas.jobs import JobSchema, job_to_schema
from .jobs import get_job_registry

router = APIRouter(
    prefix="/api/v1/music-intelligence/bpm",
    tags=["music-intelligence"],
    dependencies=[Depends(require_min_access_level(AccessLevel.ADMIN))],
)
_logger = get_module_logger("control_center.bpm")

KIND_SCAN = "bpm_scan"
KIND_ANALYZE = "bpm_analyze"
KIND_APPLY = "bpm_apply"
_ACTIVE = (JobStatus.PENDING, JobStatus.RUNNING)
ANALYSIS_WORKERS = 2


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail=ErrorDetail(code=code, message=message).model_dump())


def _running(registry: JobRegistry, *kinds: str) -> bool:
    return any(j.kind in kinds and j.status in _ACTIVE for j in registry.list(limit=500))


def _library_root() -> Path:
    return Path(Config.LIBRARY_DIR)


@router.get("/overview", response_model=BpmOverviewResponse)
def get_overview(registry: JobRegistry = Depends(get_job_registry)) -> BpmOverviewResponse:
    scan = scanner.load_scan(bsvc.scan_path())
    data = bsvc.build_overview(scan, bcache.load_cache(bsvc.cache_path()))
    running = _running(registry, KIND_ANALYZE)
    return BpmOverviewResponse(
        **data, analysis_running=running, repair_running=is_repair_running(),
        progress=runner.read_progress() if running else None,
    )


@router.get("/next-steps", response_model=BpmNextStepsResponse)
def get_next_steps() -> BpmNextStepsResponse:
    scan = scanner.load_scan(bsvc.scan_path())
    cache = bcache.load_cache(bsvc.cache_path())
    groups = bsvc.build_preview(scan, cache)["groups"] if scan else None
    return BpmNextStepsResponse(**next_steps.build_next_steps(
        bsvc.build_overview(scan, cache), groups, tag_audit.current_tag_audit(),
        tag_precision.count_corrections(scan, cache)))


@router.get("/preview", response_model=BpmPreviewResponse)
def get_preview() -> BpmPreviewResponse:
    scan = scanner.load_scan(bsvc.scan_path())
    if scan is None:
        return BpmPreviewResponse(
            scanned=False, rows=[], groups={"ready": 0, "review": 0, "disagreement": 0, "failed": 0},
        )
    cache = bcache.load_cache(bsvc.cache_path())
    return BpmPreviewResponse(scanned=True, **recommendation.with_recommendations(
        bsvc.build_preview(scan, cache), scan, cache, rstore.load_store()))


@router.get("/history", response_model=BpmHistoryResponse)
def get_history() -> BpmHistoryResponse:
    runs = [r for r in load_repair_history() if r.get("level") == bpm_service.LEVEL][:50]
    return BpmHistoryResponse(runs=[_history_entry(r) for r in runs])


def _history_entry(run: dict) -> BpmHistoryEntry:
    return BpmHistoryEntry(**{k: run.get(k) for k in BpmHistoryEntry.model_fields if run.get(k) is not None})


@router.get("/history/{repair_id}", response_model=BpmRunDetailResponse)
def get_run_detail(repair_id: str) -> BpmRunDetailResponse:
    try:
        data = bpm_undo.build_run_detail(repair_id, scanner.load_scan(bsvc.scan_path()))
    except bpm_undo.BpmRunNotFoundError as e:
        raise _err(404, "BPM_RUN_NOT_FOUND", str(e)) from e
    return BpmRunDetailResponse(run=_history_entry(data["run"]), scan_id=data["scan_id"], tracks=data["tracks"])


# ── Scan ────────────────────────────────────────────────────────────────


async def _run_scan_job(registry: JobRegistry, job_id: str) -> None:
    registry.mark_running(job_id)
    registry.update_progress(job_id, 1.0, "Library wird gelesen …")

    def progress(done: int, total: int) -> None:
        registry.update_progress(job_id, 1.0 + 98.0 * done / max(total, 1), f"{done} von {total} Dateien gelesen")

    try:
        scan = await asyncio.to_thread(scanner.scan_library, _library_root(), progress=progress)
        scanner.save_scan(bsvc.scan_path(), scan)
    except FileNotFoundError as e:
        registry.mark_failed(job_id, str(e))
        return
    except Exception as e:  # noqa: BLE001
        _logger.error(f"BPM-Scan {job_id} fehlgeschlagen: {e!r}")
        registry.mark_failed(job_id, "Interner Fehler beim Scan.")
        return
    registry.mark_succeeded(job_id, result={"scan_id": scan["scan_id"], "counts": scan["counts"]})


@router.post("/scan", response_model=JobSchema, dependencies=[Depends(verify_same_origin)])
async def start_scan(
    user_id: int = Depends(get_current_user_id), registry: JobRegistry = Depends(get_job_registry),
) -> JobSchema:
    if _running(registry, KIND_SCAN, KIND_ANALYZE, KIND_APPLY) or is_repair_running():
        raise _err(409, "BPM_JOB_RUNNING", "Es läuft bereits ein Scan, eine Analyse oder eine Reparatur.")
    job = registry.create(kind=KIND_SCAN, initiator=str(user_id))
    asyncio.create_task(_run_scan_job(registry, job.job_id))
    return job_to_schema(job)


# ── Analyse ─────────────────────────────────────────────────────────────


async def _run_analyze_job(registry: JobRegistry, job_id: str, tracks: list) -> None:
    registry.mark_running(job_id)
    registry.update_progress(job_id, 1.0, f"Analyse von {len(tracks)} Tracks startet …")
    cancel = asyncio.Event()

    def on_progress(p: dict) -> None:
        total = max(int(p.get("total") or 0), 1)
        done = int(p.get("done") or 0)
        registry.update_progress(
            job_id, 1.0 + 98.0 * done / total,
            f"{done} von {total} analysiert ({p.get('failed', 0)} fehlgeschlagen, {p.get('cached', 0)} aus Cache)",
        )
        if registry.is_cancel_requested(job_id):
            cancel.set()

    try:
        result = await runner.run_analysis(
            tracks, _library_root(), workers=ANALYSIS_WORKERS, on_progress=on_progress, cancel_event=cancel,
        )
    except Exception as e:  # noqa: BLE001
        _logger.error(f"BPM-Analyse {job_id} fehlgeschlagen: {e!r}")
        registry.mark_failed(job_id, "Interner Fehler in der Analyse.")
        return
    summary = {k: result.progress.get(k) for k in ("state", "total", "done", "cached", "ok", "failed", "workers")}
    if result.progress.get("state") == "cancelled":
        registry.mark_cancelled(job_id)
    elif result.error or result.exit_code != 0:
        registry.mark_failed(job_id, result.error or "Analyse fehlgeschlagen.", result=summary)
    else:
        registry.mark_succeeded(job_id, result=summary)


@router.post("/analyze", response_model=JobSchema, dependencies=[Depends(verify_same_origin)])
async def start_analyze(
    payload: BpmAnalyzeRequest,
    user_id: int = Depends(get_current_user_id),
    registry: JobRegistry = Depends(get_job_registry),
) -> JobSchema:
    if not engine.engine_available():
        raise _err(503, "BPM_ENGINE_UNAVAILABLE", "Die BPM-Engine (Essentia) ist nicht installiert.")
    scan = scanner.load_scan(bsvc.scan_path())
    if scan is None:
        raise _err(409, "BPM_SCAN_REQUIRED", "Bitte zuerst die Bibliothek scannen.")
    if _running(registry, KIND_SCAN, KIND_ANALYZE):
        raise _err(409, "BPM_JOB_RUNNING", "Es läuft bereits ein Scan oder eine Analyse.")
    if payload.scope == "selected" and not payload.track_ids:
        raise _err(422, "BPM_NO_TRACKS", "Keine Tracks ausgewählt.")
    tracks = bsvc.select_tracks(scan, payload.scope, payload.track_ids, payload.include_valid,
                                bcache.load_cache(bsvc.cache_path()))
    if not tracks:
        raise _err(422, "BPM_NO_TRACKS", "Keine geeigneten Tracks gefunden.")
    job = registry.create(kind=KIND_ANALYZE, initiator=str(user_id), context={"tracks": len(tracks), "scope": payload.scope})
    asyncio.create_task(_run_analyze_job(registry, job.job_id, tracks))
    return job_to_schema(job)


# ── Segmentlauf fuer unsichere Analysen (gueltige Tags oder offene Tracks) ──


def _ensure_segment_idle(registry: JobRegistry) -> None:
    if _running(registry, KIND_SCAN, KIND_ANALYZE, KIND_APPLY) or is_repair_running():
        raise _err(409, "BPM_JOB_RUNNING", "Es läuft bereits ein Scan, eine Analyse oder eine Reparatur.")


@router.get("/segment-check", response_model=BpmSegmentCheckResponse)
def get_segment_check(scope: Literal["tags", "open"] = "tags") -> BpmSegmentCheckResponse:
    scan = scanner.load_scan(bsvc.scan_path())
    if scan is None:
        return BpmSegmentCheckResponse(scanned=False)
    sel = bsvc.select_segment_tracks(scan, bcache.load_cache(bsvc.cache_path()), scope=scope)
    selected = len(sel["tracks"])
    return BpmSegmentCheckResponse(
        scanned=True, scan_id=scan.get("scan_id"), selected=selected,
        startable=selected > 0, by_status=sel["by_status"], excluded=sel["excluded"],
        segments=sel["segments"],
    )


@router.post("/segment-check", response_model=JobSchema, dependencies=[Depends(verify_same_origin)])
async def start_segment_check(
    payload: BpmSegmentStartRequest,
    user_id: int = Depends(get_current_user_id),
    registry: JobRegistry = Depends(get_job_registry),
) -> JobSchema:
    if not payload.confirmed:
        raise _err(422, "CONFIRMATION_REQUIRED", "Der Segmentlauf wurde nicht ausdrücklich bestätigt.")
    if not engine.engine_available():
        raise _err(503, "BPM_ENGINE_UNAVAILABLE", "Die BPM-Engine (Essentia) ist nicht installiert.")
    scan = scanner.load_scan(bsvc.scan_path())
    if scan is None or scan.get("scan_id") != payload.scan_id:
        raise _err(409, "BPM_SCAN_CHANGED", "Der Scan hat sich geändert. Bitte die Ansicht neu laden.")
    _ensure_segment_idle(registry)
    cache = bcache.load_cache(bsvc.cache_path())
    # SHA-256 ueber hunderte Dateien: nicht im Event-Loop.
    sel = await asyncio.to_thread(bsvc.select_segment_tracks, scan, cache, _library_root(), scope=payload.scope)
    tracks = sel["tracks"]
    if len(tracks) != payload.expected_count:
        detail = ", ".join(f"{k}: {v}" for k, v in {**sel["by_status"], **sel["excluded"]}.items() if v)
        raise _err(409, "BPM_SEGMENT_SELECTION_CHANGED",
                   f"Bestätigt waren {payload.expected_count} Titel, gefunden {len(tracks)} ({detail}). Nichts gestartet. "
                   "Bitte die Ansicht neu laden; veraltete Analysen erneuert eine normale Analyse.")
    # Nach dem await erneut pruefen; zwischen Pruefung und create liegt kein await.
    _ensure_segment_idle(registry)
    job = registry.create(kind=KIND_ANALYZE, initiator=str(user_id),
                          context={"tracks": len(tracks), "scope": "segment_check"})
    asyncio.create_task(_run_analyze_job(registry, job.job_id, tracks))
    return job_to_schema(job)


@router.get("/tag-precision", response_model=BpmTagPrecisionResponse)
def get_tag_precision() -> BpmTagPrecisionResponse:
    return BpmTagPrecisionResponse(**tag_precision.current_tag_precision())


@router.post("/tag-review", dependencies=[Depends(verify_same_origin)])
async def review_tag(payload: BpmTagReviewRequest, user_id: int = Depends(get_current_user_id)) -> dict:
    scan = scanner.load_scan(bsvc.scan_path())
    if scan is None or scan.get("scan_id") != payload.scan_id:
        raise _err(409, "BPM_SCAN_CHANGED", "Der Scan hat sich geändert. Bitte die Ansicht neu laden.")
    track = next((t for t in scan["tracks"] if t["id"] == payload.track_id), None)
    if track is None or track["existing_state"] != "VALID":
        raise _err(422, "BPM_NO_TRACKS", "Kein Track mit gültigem BPM-Tag.")
    tag_reviews.set_review(track["rel"], track["existing_bpm"], f"control_center:{user_id}", payload.reviewed)
    return {"track_id": payload.track_id, "reviewed": payload.reviewed}


@router.post("/tag-review/bulk", response_model=BpmTagReviewBulkResponse, dependencies=[Depends(verify_same_origin)])
async def review_supported_tags(
    payload: BpmTagReviewBulkRequest, user_id: int = Depends(get_current_user_id),
) -> BpmTagReviewBulkResponse:
    """Vermerkt Tags, mit denen die Referenz uebereinstimmt. Aendert keine Audiodatei."""
    if not payload.confirmed:
        raise _err(422, "CONFIRMATION_REQUIRED", "Der Sammelvermerk wurde nicht ausdrücklich bestätigt.")
    try:
        result = await asyncio.to_thread(
            tag_audit.confirm_supported, payload.track_ids, payload.scan_id, f"control_center:{user_id}")
    except ValueError as e:
        raise _err(409, "BPM_SCAN_CHANGED", str(e)) from e
    return BpmTagReviewBulkResponse(**result)


# ── Schreiben (Apply und Rückgängig) ────────────────────────────────────


async def _run_write_job(registry: JobRegistry, job_id: str, message: str, write) -> None:
    """`write` ist die Coroutine des Schreiblaufs (Apply oder Rückgängig)."""
    registry.mark_running(job_id)
    registry.update_progress(job_id, 10.0, message)
    try:
        res = await write
    except (RepairAlreadyRunningError, bpm_service.BpmScanChangedError, bpm_service.BpmApplyError) as e:
        registry.mark_failed(job_id, str(e))
        return
    except Exception as e:  # noqa: BLE001
        _logger.error(f"BPM-Apply {job_id} fehlgeschlagen: {e!r}")
        registry.mark_failed(job_id, "Interner Fehler im Schreib-Job.")
        return
    result = {
        "repair_id": res.repair_id, "status": res.status, "requested": res.requested,
        "success": res.success, "failed": res.failed, "skipped": res.skipped,
        "unresolved": res.unresolved, "rejected": res.rejected,
        "tracks": [
            {"file": e.get("file"), "status": e.get("status"), "before": e.get("before"),
             "after": {"bpm": (e.get("after") or {}).get("bpm")}, "error": e.get("error")}
            for e in res.entries
        ],
        "changed_files": res.changed_files, "exit_code": res.exit_code,
        "error_message": res.error_message, "note": res.note,
    }
    if res.status == "FAILED":
        registry.mark_failed(job_id, res.error_message or "Schreiben fehlgeschlagen.", result=result)
    else:
        registry.mark_succeeded(job_id, result=result)


@router.post("/apply", response_model=JobSchema, dependencies=[Depends(verify_same_origin)])
async def start_apply(
    payload: BpmApplyRequest,
    user_id: int = Depends(get_current_user_id),
    registry: JobRegistry = Depends(get_job_registry),
) -> JobSchema:
    if not payload.confirmed:
        raise _err(422, "CONFIRMATION_REQUIRED", "Das Schreiben wurde nicht ausdrücklich bestätigt.")
    items = [
        bpm_service.ApplyItem(i.track_id, i.new_bpm, i.individually_confirmed, i.overwrite_confirmed, i.source)
        for i in payload.items
    ]
    try:
        bpm_service.validate_request(items)
    except bpm_service.BpmApplyError as e:
        raise _err(422, "BPM_APPLY_INVALID", str(e)) from e
    scan = scanner.load_scan(bsvc.scan_path())
    if scan is None or scan.get("scan_id") != payload.scan_id:
        raise _err(409, "BPM_SCAN_CHANGED", "Der Scan hat sich seit der Vorschau geändert. Bitte Vorschau neu laden.")
    # Ein laufender Analyse-Job wuerde den nachgefuehrten Cache-Eintrag ueberschreiben.
    audit_sources = (bpm_service.TAG_AUDIT_SOURCE, bpm_service.TAG_AUDIT_BULK_SOURCE, bpm_service.TAG_PRECISION_SOURCE)
    if (any(i.source in audit_sources for i in items)
            and _running(registry, KIND_SCAN, KIND_ANALYZE)):
        raise _err(409, "BPM_JOB_RUNNING", "Es läuft gerade ein Scan oder eine Analyse - bitte warten.")
    if is_repair_running() or _running(registry, KIND_APPLY):
        raise _err(409, "REPAIR_ALREADY_RUNNING", "Es läuft bereits eine Reparatur - bitte warten.")
    job = registry.create(
        kind=KIND_APPLY, initiator=str(user_id),
        context={"scan_id": payload.scan_id, "tracks": len(items)},
    )
    asyncio.create_task(_run_write_job(registry, job.job_id, "BPM-Werte werden geschrieben …",
        bpm_service.execute_bpm_apply(
            scan_id=payload.scan_id, items=items, triggered_by=f"control_center:{user_id}")))
    return job_to_schema(job)


@router.post("/history/{repair_id}/undo", response_model=JobSchema, dependencies=[Depends(verify_same_origin)])
async def start_undo(
    repair_id: str,
    payload: BpmUndoRequest,
    user_id: int = Depends(get_current_user_id),
    registry: JobRegistry = Depends(get_job_registry),
) -> JobSchema:
    if not payload.confirmed:
        raise _err(422, "CONFIRMATION_REQUIRED", "Das Rückgängigmachen wurde nicht ausdrücklich bestätigt.")
    try:
        bpm_undo.validate_undo(payload.track_ids)
        bpm_undo.find_run(repair_id)
    except bpm_undo.BpmRunNotFoundError as e:
        raise _err(404, "BPM_RUN_NOT_FOUND", str(e)) from e
    except bpm_service.BpmApplyError as e:
        raise _err(422, "BPM_APPLY_INVALID", str(e)) from e
    scan = scanner.load_scan(bsvc.scan_path())
    if scan is None or scan.get("scan_id") != payload.scan_id:
        raise _err(409, "BPM_SCAN_CHANGED", "Der Scan hat sich geändert. Bitte den Verlauf neu laden.")
    # Ein laufender Scan oder eine Analyse wuerde den nachgefuehrten Stand ueberschreiben.
    if _running(registry, KIND_SCAN, KIND_ANALYZE):
        raise _err(409, "BPM_JOB_RUNNING", "Es läuft gerade ein Scan oder eine Analyse - bitte warten.")
    if is_repair_running() or _running(registry, KIND_APPLY):
        raise _err(409, "REPAIR_ALREADY_RUNNING", "Es läuft bereits eine Reparatur - bitte warten.")
    job = registry.create(
        kind=KIND_APPLY, initiator=str(user_id),
        context={"undo_of": repair_id, "tracks": len(payload.track_ids)},
    )
    asyncio.create_task(_run_write_job(registry, job.job_id, "Frühere BPM-Werte werden wiederhergestellt …",
        bpm_undo.execute_bpm_undo(
            repair_id=repair_id, track_ids=payload.track_ids, scan_id=payload.scan_id,
            triggered_by=f"control_center:{user_id}")))
    return job_to_schema(job)
