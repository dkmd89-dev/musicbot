# control_center/schemas/jobs.py
# -*- coding: utf-8 -*-
"""Response-Schemas für GET /api/v1/jobs (+ /{job_id}), POST /demo,
POST /{job_id}/cancel."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel

from services.jobs.models import Job


class JobEventSchema(BaseModel):
    """D.12b: ein Eintrag im Schritt-Verlauf (services/jobs/models.py::JobEvent)."""

    at: str
    message: str
    progress: Optional[float] = None


class JobSchema(BaseModel):
    job_id: str
    kind: str
    initiator: str
    status: str
    progress: float
    message: str
    created_at: str
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    result: Optional[dict] = None
    error: Optional[str] = None
    context: Optional[dict] = None
    # D.12b: additiv, älteste zuerst - `message` bleibt die letzte Meldung.
    events: list[JobEventSchema] = []


class JobListResponse(BaseModel):
    jobs: list[JobSchema]


def job_to_schema(job: Job) -> JobSchema:
    """Reines Mapping, keine Fachlogik — identisches Prinzip wie
    control_center/schemas/health.py::report_to_health_response()."""
    return JobSchema(
        job_id=job.job_id,
        kind=job.kind,
        initiator=job.initiator,
        status=job.status.value,
        progress=job.progress,
        message=job.message,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        result=job.result,
        error=job.error,
        context=job.context,
        events=[
            JobEventSchema(at=e.at, message=e.message, progress=e.progress)
            for e in job.events
        ],
    )


def jobs_to_response(jobs: list[Job]) -> JobListResponse:
    return JobListResponse(jobs=[job_to_schema(j) for j in jobs])


class CoverRepairRequest(BaseModel):
    """Body für POST /repair-cover: Report-Kennung der geladenen Vorschau
    (scan.completed_at) und optional genau ein ARTWORK_*-Issue-Code."""

    report_scanned_at: str
    issue_code: Optional[str] = None


class MetadataRepairRequest(BaseModel):
    """Body für POST /repair-metadata: Report-Kennung der geladenen Vorschau
    (scan.completed_at) und optional genau ein MusicBrainz-Issue-Code."""

    report_scanned_at: str
    issue_code: Optional[str] = None


class AlbumCoverUnifyRequest(BaseModel):
    """Body für POST /repair-album-cover: Report-Kennung und Album der
    Vorschau, SHA-256 des in der Vorschau gezeigten Zielcovers und die
    ausdrückliche Bestätigung (`confirmed` muss true sein)."""

    report_scanned_at: str
    album_id: str
    target_sha256: str
    confirmed: bool = False


class ReleaseIdUnifyRequest(BaseModel):
    """Body für POST /repair-album-release-id: Report-Kennung und Album der
    Vorschau, die gewählte (bereits im Album vorhandene) Release-ID und die
    ausdrückliche Bestätigung. Der Server prüft die ID gegen die im Album
    gefundenen IDs."""

    report_scanned_at: str
    album_id: str
    release_id: str
    confirmed: bool = False


class ArtistLevelRepairRequest(BaseModel):
    """Body für POST /repair-level3 (und die Genre-Revalidierung) — Artist als Body-
    statt Pfad-Parameter (identisches Muster wie AcceptFindingRequest in
    schemas/findings.py), da Artist-Namen beliebige Zeichen enthalten
    können."""

    artist: str


class DownloadJobRequest(BaseModel):
    """Body für POST /download (Client Consolidation Phase D/E) — die
    URL, die heruntergeladen werden soll (YouTube-Domain-Allowlist wird
    serverseitig geprüft, siehe
    services/downloader/download_pipeline_core.py::is_supported_download_url())."""

    url: str
