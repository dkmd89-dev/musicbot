"""API für Mapping-Prüfungen und kontrollierte Whitelist-Aktionen."""

from __future__ import annotations

import logging
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from config import Config
from services.access_control import AccessLevel
from services.mapping_checks import (
    check_all,
    check_consistency,
    check_json,
    check_yaml,
    get_learn_genre,
)
from services.mapping_check_actions import (
    WhitelistActionError,
    remove_confirmation,
)
from services.artist_mapping_profile import ArtistProfileError, build_artist_profile
from services.mapping_check_consistency import analyze
from services.mapping_check_guidance import MANUAL_PRIORITY_CHECKS, describe_finding
from services.mapping_admin import mapping_file_names
from services.mapping_backups import default_backup_dir
from services.mapping_decisions import DecisionBuilder, confirm_finding, execute_decision
from services.decision_contract import DecisionError
from services.learn_genre_actions import (
    delete_learned_genre,
    ArtistAlreadyExistsError,
    LearnGenreActionError,
    LearnGenreConflictError,
    get_learn_genre_etag,
    promote_observed_to_learned,
    transfer_learn_genre_to_artist_mapping,
    update_learned_genres,
)

from ..genre_audit import GenreAudit, get_genre_audit
from ..schemas.decision import DecisionBody
from .decision_errors import decision_http_error
from ..dependencies import (
    get_current_user_id,
    require_min_access_level,
    verify_same_origin,
)

from utils.file_lock import cross_process_lock


_logger = logging.getLogger("control_center.mapping_checks")

router = APIRouter(
    prefix="/api/v1/admin/mapping-checks",
    tags=["mapping-checks"],
    dependencies=[Depends(require_min_access_level(AccessLevel.ADMIN))],
)


class FindingActionBody(BaseModel):
    check: str = Field(min_length=1, max_length=128)
    key: str = Field(min_length=1, max_length=500)


class FindingConfirmBody(FindingActionBody):
    reason: str = Field(default="", max_length=1000)


class LearnGenreUpdateBody(BaseModel):
    primary: str = Field(min_length=1, max_length=200)
    secondary: list[str] = Field(default_factory=list, max_length=100)
    expected_etag: str = Field(min_length=64, max_length=64)


class LearnGenrePromoteBody(BaseModel):
    expected_etag: str = Field(min_length=64, max_length=64)


class LearnGenreDeleteBody(BaseModel):
    expected_etag: str = Field(min_length=64, max_length=64)
    reason: str = Field(min_length=1, max_length=1000)


def _mapping_dir() -> Path:
    return Path(Config.GENRE_MAPPING_DIR)


def _whitelist_path() -> Path:
    return Path(Config.DATA_DIR) / "consistency_whitelist.json"


def _action_error(exc: WhitelistActionError) -> HTTPException:
    return HTTPException(
        status_code=400,
        detail={
            "code": "MAPPING_CHECK_ACTION_INVALID",
            "message": str(exc),
        },
    )


# Verwaltungsseite je Mapping-Datei. Die Seiten lesen ?q= als Suchbegriff.
_FILE_PAGES = {
    "genre_hierarchy.yaml": "/mappings?type=genre-hierarchy",
    "genre_aliases.yaml": "/mappings?type=genre-aliases",
    "genre_filters.yaml": "/mappings?type=genre-filters",
    "channel_genre.yaml": "/mappings?type=channel-genre",
    "special_channel.yaml": "/mappings?type=special-channels",
    "artist_genre.yaml": "/artist-genres",
    "artist_overrides.json": "/artist-identity/artist-overrides",
    "known_artists.yaml": "/artist-identity/known-artists",
    "case_preserve.yaml": "/artist-identity/case-preserve",
    "auto_learned_genre.json": "/auto-learn/learn-genre",
    "auto_learned_featured_artists.json": "/auto-learn/featured-artists",
}


def _finding_link(finding: dict) -> str | None:
    """Interner Pfad (ohne Subpath) zum betroffenen Eintrag."""
    page = _FILE_PAGES.get(finding.get("filename") or "")
    if page is None or not finding.get("subject"):
        return page
    return f"{page}{'&' if '?' in page else '?'}{urlencode({'q': finding['subject']})}"


def _resolve_links(dialog: dict, repair: list[dict] | None = None) -> dict:
    """Ersetzt Ziele der Optionen durch Pfade im Control Center; die Services kennen keine Seiten."""
    for option in dialog["options"]:
        run = option["run"]
        if run["via"] == "link":
            raw = _repair_links(run["filename"], run["line"]) if run["raw"] else []
            yaml_editor = next((way["link"] for way in raw if way["kind"] == "yaml"), None)
            option["run"] = {"via": "link", "link": yaml_editor or _finding_link(run)}
        elif run["via"] == "repair":
            option["run"] = {"via": "link", "link": next(way["link"] for way in repair or [] if way["kind"] == run["kind"])}
    return dialog


def _with_links(consistency: dict) -> dict:
    decisions = DecisionBuilder(_mapping_dir())
    for finding in consistency["findings"]:
        finding["link"] = _finding_link(finding)
        finding.update(describe_finding(finding))
        finding["decision_dialog"] = _resolve_links(asdict(decisions.consistency(finding)))
    return consistency


# Die Hierarchie ist ein Baum und hat bewusst keinen Rohtext-Editor.
_NO_RAW_EDITOR = frozenset({"genre_hierarchy.yaml"})


def _repair_links(filename: str, line: int | None) -> list[dict]:
    """Wege im Control Center, eine fehlerhafte Datei zu korrigieren (leer: nur auf dem Server)."""
    mapping_id = next((mid for mid, name in mapping_file_names().items() if name == filename), None)
    if mapping_id is None:
        return []
    page = f"/mappings?type={mapping_id}"
    links = [{"kind": "versions", "link": f"{page}&open=versions"}]
    if filename not in _NO_RAW_EDITOR:
        at = f"&line={line}" if line else ""
        links.insert(0, {"kind": "yaml", "link": f"{page}&open=yaml{at}"})
    return links


def _with_repair(result: dict) -> dict:
    decisions = DecisionBuilder(_mapping_dir())
    for item in result["results"]:
        if not item["ok"]:
            item["repair"] = _repair_links(item["filename"], item.get("line"))
            dialog = decisions.syntax(item, [way["kind"] for way in item["repair"]])
            item["decision_dialog"] = _resolve_links(asdict(dialog), item["repair"])
    return result


def _with_findings(result: dict) -> dict:
    """Ergänzt die inhaltlichen Befunde zu den Dateien dieses Formats, wie in der Konsistenzprüfung."""
    consistency = _with_links(check_consistency(_mapping_dir(), _whitelist_path()))
    suffix = f".{result['kind']}"
    result["findings"] = [f for f in consistency["findings"] if (f["filename"] or "").endswith(suffix)]
    result["finding_errors"] = consistency["errors"]
    return result


@router.get("/yaml")
def get_yaml_checks():
    return _with_findings(_with_repair(check_yaml(_mapping_dir())))


@router.get("/json")
def get_json_checks():
    return _with_findings(_with_repair(check_json(_mapping_dir())))


@router.get("/consistency")
def get_consistency_checks():
    return _with_links(check_consistency(_mapping_dir(), _whitelist_path()))


@router.get("/all")
def get_all_mapping_checks():
    result = check_all(_mapping_dir(), _whitelist_path())
    _with_repair(result["yaml"])
    _with_repair(result["json"])
    _with_links(result["consistency"])
    return result



def _mark_conflicts(entries: list[dict], mapping_dir: Path) -> None:
    """Ergänzt je gelerntem Eintrag den Widerspruch zum manuellen Mapping, sonst None."""
    analysis = analyze(mapping_dir, _whitelist_path(), checks=MANUAL_PRIORITY_CHECKS)
    found = {finding.key: finding.to_dict() for finding in analysis.findings}
    for entry in entries:
        finding = found.get(entry["artist"])
        entry["conflict"] = finding and {
            # OBSERVED wird nicht verwendet: eine Abweichung ohne Wirkung.
            "effective": finding["check"] == "auto_learned_vs_manual",
            "state": describe_finding(finding)["state"],
        }


@router.get("/artist-profile")
def get_artist_mapping_profile(artist: str = Query(min_length=1, max_length=200)):
    """Alles, was die Mapping-Dateien über einen Artist sagen (nur lesend)."""
    try:
        profile = build_artist_profile(artist, _mapping_dir(), _whitelist_path())
    except ArtistProfileError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "ARTIST_PROFILE_UNAVAILABLE", "message": str(exc)},
        ) from exc
    for finding in profile["findings"]:
        finding["link"] = _finding_link(finding)
        _resolve_links(finding["decision_dialog"])
    return profile


@router.get("/learn-genre")
def get_learn_genre_entries(include_confirmed: bool = False):
    mapping_dir = _mapping_dir()
    source_path = mapping_dir / "auto_learned_genre.json"

    with cross_process_lock(source_path):
        result = get_learn_genre(mapping_dir, include_confirmed=include_confirmed)
        if result.get("error"):
            return result
        if include_confirmed:
            _mark_conflicts(result["results"], mapping_dir)

        try:
            result["etag"] = get_learn_genre_etag(mapping_dir)
        except LearnGenreActionError as exc:
            _logger.error(
                "Learn-Genre-ETag konnte nicht gelesen werden: %s", exc
            )
            raise HTTPException(
                status_code=500,
                detail="Learn-Genre-Daten konnten nicht vollständig gelesen werden.",
            ) from exc

    return result


@router.put(
    "/learn-genre/{artist}",
    dependencies=[Depends(verify_same_origin)],
)
def put_learn_genre(
    artist: str,
    body: LearnGenreUpdateBody,
    user_id: int = Depends(get_current_user_id),
    audit: GenreAudit = Depends(get_genre_audit),
):
    """Ändert Genres eines OBSERVED- oder LEARNED-Eintrags mit ETag-Konfliktschutz."""
    try:
        result = update_learned_genres(
            _mapping_dir(),
            artist,
            body.primary,
            body.secondary,
            body.expected_etag,
            updated_by=str(user_id),
        )
    except LearnGenreConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "LEARN_GENRE_CONFLICT",
                "message": str(exc),
            },
        ) from exc
    except LearnGenreActionError as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "LEARN_GENRE_UPDATE_INVALID",
                "message": str(exc),
            },
        ) from exc

    _logger.info(
        "[control_center] Learn-Genre geändert: artist=%r user_id=%s",
        artist,
        user_id,
    )
    if result["changed"]:
        secondary = f" (+ {', '.join(body.secondary)})" if body.secondary else ""
        audit.record("learn-genre", "saved", genre=result["artist"], detail=f"Genre: {body.primary}{secondary}")
    return result


@router.delete(
    "/learn-genre/{artist:path}",
    dependencies=[Depends(verify_same_origin)],
)
def delete_learn_genre(
    artist: str,
    body: LearnGenreDeleteBody,
    user_id: int = Depends(get_current_user_id),
    audit: GenreAudit = Depends(get_genre_audit),
):
    """Löscht einen Auto-Learn-Eintrag samt Beobachtungen (mit Backup), auch CONFIRMED."""
    try:
        result = delete_learned_genre(
            _mapping_dir(), artist, body.expected_etag, body.reason,
        )
    except LearnGenreConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "LEARN_GENRE_CONFLICT", "message": str(exc)},
        ) from exc
    except LearnGenreActionError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "LEARN_GENRE_DELETE_INVALID", "message": str(exc)},
        ) from exc
    except OSError as exc:
        _logger.error("[control_center] Learn-Genre-Löschfehler: %s", type(exc).__name__)
        raise HTTPException(
            status_code=500,
            detail={
                "code": "LEARN_GENRE_WRITE_FAILED",
                "message": "Löschen fehlgeschlagen; die Datei blieb unverändert.",
            },
        ) from exc

    _logger.info(
        "[control_center] Learn-Genre gelöscht: artist=%r user_id=%s reason=%r backup=%s",
        result["artist"], user_id, result["reason"], result["backup"],
    )
    audit.record("learn-genre", "removed", genre=result["artist"], reason=result["reason"])
    return result


@router.post(
    "/learn-genre/{artist}/transfer",
    dependencies=[Depends(verify_same_origin)],
)
def post_transfer_learn_genre(
    artist: str,
    body: LearnGenrePromoteBody,
    user_id: int = Depends(get_current_user_id),
    audit: GenreAudit = Depends(get_genre_audit),
):
    """Übernimmt einen OBSERVED-/LEARNED-Artist create-only ins Mapping."""
    try:
        result = transfer_learn_genre_to_artist_mapping(
            _mapping_dir(),
            artist,
            body.expected_etag,
        )
    except ArtistAlreadyExistsError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "ARTIST_ALREADY_EXISTS",
                "message": str(exc),
            },
        ) from exc
    except LearnGenreConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "LEARN_GENRE_CONFLICT",
                "message": str(exc),
            },
        ) from exc
    except LearnGenreActionError as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "LEARN_GENRE_TRANSFER_INVALID",
                "message": str(exc),
            },
        ) from exc

    _logger.info(
        "[control_center] Learn-Genre übernommen: "
        "artist=%r user_id=%s",
        artist,
        user_id,
    )
    if result.get("changed", True):
        audit.record("artist-genre", "saved", genre=result.get("artist", artist), detail="Aus Auto Learn in artist_genre.yaml übernommen")
    return result


@router.post(
    "/learn-genre/{artist}/promote",
    dependencies=[Depends(verify_same_origin)],
)
def post_promote_learn_genre(
    artist: str,
    body: LearnGenrePromoteBody,
    user_id: int = Depends(get_current_user_id),
    audit: GenreAudit = Depends(get_genre_audit),
):
    """Setzt einen OBSERVED-Eintrag ausdrücklich auf LEARNED."""
    try:
        result = promote_observed_to_learned(
            _mapping_dir(),
            artist,
            body.expected_etag,
            updated_by=str(user_id),
        )
    except LearnGenreConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "LEARN_GENRE_CONFLICT",
                "message": str(exc),
            },
        ) from exc
    except LearnGenreActionError as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "LEARN_GENRE_PROMOTION_INVALID",
                "message": str(exc),
            },
        ) from exc

    _logger.info(
        "[control_center] Learn-Genre auf LEARNED gesetzt: "
        "artist=%r user_id=%s",
        artist,
        user_id,
    )
    audit.record("learn-genre", "promoted", genre=result["artist"], detail="OBSERVED → LEARNED")
    return result


# Aktion einer Entscheidung -> (Bereich, Vorgang) im Protokoll
_DECISION_AUDIT = {
    "confirm": ("mapping-checks", "confirmed"), "defer": ("mapping-checks", "deferred"), "ignore": ("mapping-checks", "ignored"),
    "delete_auto": ("learn-genre", "removed"), "remove_reference": ("artist-genre", "removed"),
    "replace_reference": ("artist-genre", "saved"),
}


@router.post("/decision", dependencies=[Depends(verify_same_origin)])
def post_decision(
    body: DecisionBody, user_id: int = Depends(get_current_user_id), audit: GenreAudit = Depends(get_genre_audit),
):
    """Führt eine Option aus dem Entscheidungsdialog aus; Befund, ETag und Begründung prüft der Service."""
    try:
        result = execute_decision(
            _mapping_dir(), _whitelist_path(), check=body.check, key=body.key, option_id=body.option_id,
            etag=body.etag, reason=body.reason, backup_dir=default_backup_dir(Config))
    except DecisionError as exc:
        raise decision_http_error(exc) from exc
    except LearnGenreActionError as exc:
        raise decision_http_error(DecisionError(str(exc))) from exc
    except OSError as exc:
        _logger.error("[control_center] Entscheidung nicht schreibbar: %s", type(exc).__name__)
        raise HTTPException(status_code=500, detail={
            "code": "DECISION_WRITE_FAILED", "message": "Speichern fehlgeschlagen; die Datei blieb unverändert."}) from exc
    if result["changed"]:
        _logger.info("[control_center] Mapping-Entscheidung: check=%s key=%r option=%s user_id=%s",
                     body.check, body.key, body.option_id, user_id)
        area, action = _DECISION_AUDIT[result["action"]]
        audit.record(area, action, genre=result["subject"], detail=f"{result['label']} · Befund: {body.check}", reason=result["reason"])
    return {key: result.get(key) for key in ("changed", "message", "backup", "restart_required")}


@router.post(
    "/consistency/confirm",
    dependencies=[Depends(verify_same_origin)],
)
def post_confirm_finding(
    body: FindingConfirmBody,
    user_id: int = Depends(get_current_user_id),
    audit: GenreAudit = Depends(get_genre_audit),
):
    # Bereits bestätigt oder unbekannt: Das meldet die Whitelist selbst. Sonst gilt dieselbe
    # Begründungspflicht wie im Entscheidungsdialog.
    try:
        result = confirm_finding(_mapping_dir(), _whitelist_path(), body.check, body.key, body.reason)
    except DecisionError as exc:
        raise decision_http_error(exc) from exc
    except WhitelistActionError as exc:
        raise _action_error(exc) from exc

    if result["changed"]:
        _logger.info(
            "[control_center] Mapping-Befund bestätigt: "
            "check=%s key=%r user_id=%s",
            body.check,
            body.key,
            user_id,
        )
        audit.record("mapping-checks", "confirmed", genre=body.key, detail=f"Befund: {body.check}", reason=body.reason.strip())

    return result


@router.post(
    "/consistency/unconfirm",
    dependencies=[Depends(verify_same_origin)],
)
def post_unconfirm_finding(
    body: FindingActionBody,
    user_id: int = Depends(get_current_user_id),
    audit: GenreAudit = Depends(get_genre_audit),
):
    try:
        result = remove_confirmation(
            _whitelist_path(),
            body.check,
            body.key,
        )
    except WhitelistActionError as exc:
        raise _action_error(exc) from exc

    if result["changed"]:
        _logger.info(
            "[control_center] Mapping-Bestätigung zurückgenommen: "
            "check=%s key=%r user_id=%s",
            body.check,
            body.key,
            user_id,
        )
        audit.record("mapping-checks", "unconfirmed", genre=body.key, detail=f"Befund: {body.check}")

    return result
