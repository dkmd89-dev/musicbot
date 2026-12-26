# control_center/routers/metadata_actions.py
# -*- coding: utf-8 -*-
"""
GET /api/v1/library/artists/{artist}/genre-preview,
POST /api/v1/library/artists/{artist}/set-genre — erste schreibende
Fähigkeit in Metadata Management (Master-Prompt Abschnitt 7, "Metadata
bearbeiten").

Spiegelt die bestehende, bereits produktive Telegram-/CLI-Fähigkeit
"✏️ Genre setzen" (ARCH-032, docs/library/LIBRARY_REPAIR.md §11.3/§14.1) — ruft
ausschließlich services/library_repair/maintenance_service.py::
preview_set_genre()/execute_set_genre() auf, die wiederum
executor.py::apply_set_genre() nutzen (Backup + SHA-256- +
Audio-Essenz-Verifikation + Rollback + Journal, bereits produktiv).
Keine neue Ausführungslogik.

Preview und Execute rufen denselben Executor-Pfad auf (dry_run=True/
False) — garantiert identische Domain-Entscheidung, kein eigenes "Was
würde passieren"-Nachbauen (maintenance_service.py-Docstring). Das ist
der Preview→Diff→Confirmation→Execution→Verification-Zyklus aus
Master-Prompt Abschnitt 7: Preview liefert bereits das vollständige
Vorher/Nachher (`before`/`after` je Datei) für eine Diff-Ansicht,
Confirmation ist bewusst Frontend-Verantwortung (wie bei allen
bisherigen destruktiven Control-Center-Fähigkeiten), Verification läuft
bereits innerhalb von apply_set_genre() selbst (Tag-Rücklesen + Audio-
Essenz-Vergleich vor dem endgültigen Replace).

Bewusst NUR `from_mapping=True` (kein Freitext-Genre-Eingabefeld) —
identische Einschränkung wie die bestehende Telegram-Fähigkeit ("set-
genre über Telegram bewusst nur im --from-mapping-Modus", §14.1) — keine
neue, in Telegram nirgends existierende Fähigkeit (identisches Prinzip
wie die Cover-Scope-Entscheidung bei ARCH-033/L2-L3).

`RepairAlreadyRunningError` (gemeinsamer Lock mit Telegram/CLI/Repair)
wird kontrolliert als 409 gemeldet. `MaintenanceServiceError` (Artist
nicht in artist_genre.yaml) wird als 404 gemeldet.

Bewusst synchron (kein Job/Polling wie bei repair-safe-automatic/L2-L3)
— apply_set_genre() schreibt direkt in-process per Mutagen, kein
Subprozess, kein Netzwerk; für die Dateien eines einzelnen Artists
ausreichend schnell für eine normale Request/Response-Antwort.

Authentifiziert mit mindestens AccessLevel.ADMIN. POST ist über
verify_same_origin() CSRF-geschützt, identisches Muster wie Findings
Accept/Unaccept.

Response-Schema (Nachtrag): nach schemas/maintenance.py verschoben
(MaintenancePreviewResponse/MaintenanceExecuteResponse, vormals
GenrePreviewResponse/GenreExecuteResponse) — die Datenform war bereits
generisch, wird jetzt zusätzlich von
control_center/routers/admin_maintenance.py wiederverwendet (Artist-
Casing/Legacy-Genre-Cleanup/Artist-Rename/Titel bearbeiten).
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from config import Config
from services.access_control import AccessLevel
from logger import get_module_logger
from services.artist_genre_bulk import apply_alias_replacements, plan_alias_replacements
from services.genre_audit import describe_changes
from services.artist_genre_overview import get_overview, unknown_genre_notes
from services.library_repair.genre import (
    GenreDomainError,
    GenreMappingConflictError,
    GenreMappingNotFoundError,
    GenreMappingUnavailableError,
    apply_manual_genre_mapping,
    delete_manual_genre_mapping,
    get_genre_mapping,
    known_genres,
    plan_manual_genre_mapping,
)
from services.library_repair.maintenance_service import (
    MaintenanceServiceError,
    execute_set_genre,
    preview_set_genre,
)
from services.library_repair.run_tracking import RepairAlreadyRunningError
from services.mapping_backups import default_backup_dir

from ..genre_audit import GenreAudit, get_genre_audit
from ..dependencies import get_current_user_id, require_min_access_level, verify_same_origin
from ..schemas.errors import ErrorDetail
from ..schemas.genre_mapping import (
    AliasBulkBody,
    AliasBulkResponse,
    bulk_to_response,
    GenreMappingBody,
    GenreMappingDeleteBody,
    GenreMappingDeleteResponse,
    GenreMappingListResponse,
    GenreMappingPreviewResponse,
    GenreMappingResponse,
    GenreMappingSaveBody,
    GenreMappingSaveResponse,
    entry_to_schema,
    overview_to_response,
    plan_to_preview,
    save_to_response,
)
from ..schemas.maintenance import (
    MaintenanceExecuteResponse,
    MaintenancePreviewResponse,
    maintenance_execute_to_response,
    maintenance_preview_to_response,
)

router = APIRouter(
    prefix="/api/v1/library",
    tags=["library-metadata-actions"],
    dependencies=[Depends(require_min_access_level(AccessLevel.ADMIN))],
)
_logger = get_module_logger("control_center.metadata_actions")


@router.get("/artists/{artist}/genre-preview", response_model=MaintenancePreviewResponse)
def get_genre_preview(artist: str) -> MaintenancePreviewResponse:
    try:
        preview = preview_set_genre(artist, from_mapping=True)
    except MaintenanceServiceError as e:
        raise HTTPException(
            status_code=404,
            detail=ErrorDetail(code="ARTIST_NOT_IN_MAPPING", message=str(e)).model_dump(),
        ) from e
    return maintenance_preview_to_response(preview)


@router.post(
    "/artists/{artist}/set-genre",
    response_model=MaintenanceExecuteResponse,
    dependencies=[Depends(verify_same_origin)],
)
def post_set_genre(
    artist: str, user_id: int = Depends(get_current_user_id)
) -> MaintenanceExecuteResponse:
    try:
        result = execute_set_genre(
            artist, triggered_by=f"control_center:{user_id}", from_mapping=True,
        )
    except MaintenanceServiceError as e:
        raise HTTPException(
            status_code=404,
            detail=ErrorDetail(code="ARTIST_NOT_IN_MAPPING", message=str(e)).model_dump(),
        ) from e
    except RepairAlreadyRunningError as e:
        raise HTTPException(
            status_code=409,
            detail=ErrorDetail(code="REPAIR_ALREADY_RUNNING", message=str(e)).model_dump(),
        ) from e
    return maintenance_execute_to_response(result)


# ── Genre-Mapping bearbeiten (Primary + Secondary) ─────────────────────────
#
# Duenne Wrapper um services/library_repair/genre.py (get_genre_mapping /
# plan_manual_genre_mapping / apply_manual_genre_mapping). Das Mapping
# (mapping/artist_genre.yaml) ist Fachlogik (CLAUDE.md §10): erst Vorschau,
# dann Schreiben mit Etag (Konflikt -> 409). Die Tags der Dateien werden NICHT
# hier geaendert, sondern weiter ueber genre-preview/set-genre (aus dem
# Mapping). Der laufende Bot laedt das Mapping beim Start (GenreMapper) —
# `bot_reload_required` sagt das ehrlich.


def _mapping_dir() -> Path:
    return Path(Config.GENRE_MAPPING_DIR)


def _genre_mapping_http_error(e: GenreDomainError) -> HTTPException:
    if isinstance(e, GenreMappingNotFoundError):
        status, code = 404, "GENRE_MAPPING_NOT_FOUND"
    elif isinstance(e, GenreMappingUnavailableError):
        status, code = 503, "GENRE_MAPPING_UNAVAILABLE"
    elif isinstance(e, GenreMappingConflictError):
        status, code = 409, "GENRE_MAPPING_CHANGED"
    else:
        status, code = 422, "GENRE_INPUT_INVALID"
    return HTTPException(
        status_code=status, detail=ErrorDetail(code=code, message=str(e)).model_dump(),
    )


@router.get("/artists/genre-mappings", response_model=GenreMappingListResponse)
def get_all_artist_genre_mappings() -> GenreMappingListResponse:
    """Gesamtliste mit Status und Herkunft fuer die Artist-Genres-Verwaltung."""
    try:
        overview = get_overview(_mapping_dir(), Path(Config.DATA_DIR) / "consistency_whitelist.json")
    except GenreDomainError as e:
        raise _genre_mapping_http_error(e) from e
    return overview_to_response(overview)


@router.post(
    "/artists/genre-mappings/alias-replacements/preview",
    response_model=AliasBulkResponse,
    dependencies=[Depends(verify_same_origin)],
)
def post_alias_replacements_preview(body: AliasBulkBody) -> AliasBulkResponse:
    """Reine Vorschau (schreibt nichts) fuer das gesammelte Uebernehmen."""
    try:
        plan = plan_alias_replacements(body.model_dump()["items"], _mapping_dir())
    except GenreDomainError as e:
        raise _genre_mapping_http_error(e) from e
    return bulk_to_response(plan)


@router.post(
    "/artists/genre-mappings/alias-replacements",
    response_model=AliasBulkResponse,
    dependencies=[Depends(verify_same_origin)],
)
def post_alias_replacements(
    body: AliasBulkBody, user_id: int = Depends(get_current_user_id), audit: GenreAudit = Depends(get_genre_audit),
) -> AliasBulkResponse:
    try:
        plan = apply_alias_replacements(
            body.model_dump()["items"], _mapping_dir(), backup_dir=default_backup_dir(Config),
        )
    except GenreDomainError as e:
        raise _genre_mapping_http_error(e) from e
    _logger.info(
        f"🎭 [control_center] {plan.replacements} Alias-Ersetzungen bei {len(plan.changes)} Artists von User {user_id}"
    )
    if plan.changes:
        names = [change.artist for change in plan.changes]
        audit.record(
            "artist-genre", "saved",
            detail=f"{plan.replacements} Alias-Ersetzungen: {describe_changes(changed=names)}")
    return bulk_to_response(plan, written=True)


@router.get("/artists/{artist}/genre-mapping", response_model=GenreMappingResponse)
def get_artist_genre_mapping(artist: str) -> GenreMappingResponse:
    try:
        entry, etag = get_genre_mapping(artist, _mapping_dir())
    except GenreDomainError as e:
        raise _genre_mapping_http_error(e) from e
    return GenreMappingResponse(
        artist=artist, exists=entry is not None, entry=entry_to_schema(entry), etag=etag,
        known_genres=known_genres(_mapping_dir() / "artist_genre.yaml"),
    )


@router.post(
    "/artists/{artist}/genre-mapping/preview",
    response_model=GenreMappingPreviewResponse,
    dependencies=[Depends(verify_same_origin)],
)
def post_genre_mapping_preview(artist: str, body: GenreMappingBody) -> GenreMappingPreviewResponse:
    """Reine Vorschau (schreibt nichts): was aendert sich im Mapping?"""
    try:
        plan = plan_manual_genre_mapping(
            artist, body.primary, body.secondary, _mapping_dir(),
            description=body.description,
        )
    except GenreDomainError as e:
        raise _genre_mapping_http_error(e) from e
    preview = plan_to_preview(artist, plan)
    preview.warnings += unknown_genre_notes(preview.added, _mapping_dir())
    return preview


@router.put(
    "/artists/{artist}/genre-mapping",
    response_model=GenreMappingSaveResponse,
    dependencies=[Depends(verify_same_origin)],
)
def put_artist_genre_mapping(
    artist: str, body: GenreMappingSaveBody, user_id: int = Depends(get_current_user_id), audit: GenreAudit = Depends(get_genre_audit),
) -> GenreMappingSaveResponse:
    try:
        plan, result = apply_manual_genre_mapping(
            artist, body.primary, body.secondary, _mapping_dir(),
            expected_etag=body.etag,
            default_description="Manuell gesetzt via Control Center",
            backup_dir=default_backup_dir(Config),
            description=body.description,
        )
        _, new_etag = get_genre_mapping(artist, _mapping_dir())
    except GenreDomainError as e:
        raise _genre_mapping_http_error(e) from e
    _logger.info(
        f"🎭 [control_center] Genre-Mapping {plan.change} für Artist-Key {plan.artist_key!r} "
        f"von User {user_id} (geschrieben={result.written})"
    )
    if result.written:
        secondary = f" (+ {', '.join(plan.secondary)})" if plan.secondary else ""
        audit.record("artist-genre", "saved", genre=plan.artist_key, detail=f"Genre: {plan.primary}{secondary}")
    return save_to_response(artist, plan, result, new_etag)


@router.delete(
    "/artists/{artist}/genre-mapping",
    response_model=GenreMappingDeleteResponse,
    dependencies=[Depends(verify_same_origin)],
)
def delete_artist_genre_mapping(
    artist: str,
    body: GenreMappingDeleteBody,
    user_id: int = Depends(get_current_user_id),
    audit: GenreAudit = Depends(get_genre_audit),
) -> GenreMappingDeleteResponse:
    try:
        deleted_entry = delete_manual_genre_mapping(
            artist,
            _mapping_dir(),
            expected_etag=body.etag,
            backup_dir=default_backup_dir(Config),
        )
    except GenreDomainError as e:
        raise _genre_mapping_http_error(e) from e

    _logger.info(
        f"[control_center] Genre-Mapping geloescht: "
        f"{deleted_entry.key!r} von User {user_id}"
    )
    audit.record(
        "artist-genre", "removed", genre=deleted_entry.key,
        detail=f"Genre war „{deleted_entry.primary}“", reason=body.reason)
    return GenreMappingDeleteResponse(
        artist=artist,
        key=deleted_entry.key,
        deleted=True,
        bot_reload_required=True,
        message=(
            "Artist wurde geloescht. Der laufende Bot laedt das Mapping "
            "erst nach einem Neustart neu."
        ),
    )
