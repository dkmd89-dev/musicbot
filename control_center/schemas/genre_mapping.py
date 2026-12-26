# control_center/schemas/genre_mapping.py
# -*- coding: utf-8 -*-
"""
Schemas fuer die Genre-Mapping-Bearbeitung (Primary + Secondary) eines Artists:

  GET  /api/v1/library/artists/{artist}/genre-mapping
  POST /api/v1/library/artists/{artist}/genre-mapping/preview
  PUT  /api/v1/library/artists/{artist}/genre-mapping

Duenne Abbildung von services/library_repair/genre.py (GenreMappingEntry /
GenreMappingPlan / ManualMappingSaveResult) — keine eigene Fachlogik.
"""

from __future__ import annotations

from dataclasses import asdict

from typing import Optional

from pydantic import BaseModel, Field

from services.artist_genre_bulk import BulkPlan
from services.artist_genre_overview import ArtistRow, Overview
from services.library_repair.genre import (
    GenreMappingEntry,
    GenreMappingPlan,
    ManualMappingSaveResult,
)

from .mapping_audit import Reason


class GenreMappingBody(BaseModel):
    primary: str
    secondary: list[str] = Field(default_factory=list)
    description: str | None = Field(default=None, max_length=1000)


class GenreMappingSaveBody(GenreMappingBody):
    """`etag` stammt aus GET/Preview: der Eintrag wird nur geschrieben, wenn er
    seitdem unveraendert ist (sonst HTTP 409)."""

    etag: str


class GenreMappingEntrySchema(BaseModel):
    key: str
    primary: str
    secondary: list[str]
    description: str | None = None


class GenreMappingResponse(BaseModel):
    artist: str
    exists: bool
    entry: GenreMappingEntrySchema | None = None
    etag: str
    known_genres: list[str]


class ArtistIssueSchema(BaseModel):
    code: str
    severity: str  # info | warning | error
    message: str
    conflict: bool = False  # Widerspruch zwischen Quellen oder doppelter Artist
    role: Optional[str] = None  # primary | secondary, nur bei Alias-Hinweisen
    value: Optional[str] = None
    replacement: Optional[str] = None


class ArtistSourceSchema(BaseModel):
    source: str  # manual | known-artists | overrides | case-preserve | auto-learn
    filename: str
    name: str
    detail: str = ""


class ArtistInfoSchema(BaseModel):
    """Status und Herkunft eines Artists; gilt mit und ohne manuelle Zuordnung."""

    key: str
    display_name: str
    status: str  # ok | info | warning | error
    issues: list[ArtistIssueSchema]
    sources: list[ArtistSourceSchema]
    spellings: list[str]


class GenreMappingListItemSchema(ArtistInfoSchema):
    primary: str  # leer, wenn die Angabe in artist_genre.yaml fehlt
    secondary: list[str]
    description: str | None = None
    description_missing: bool
    etag: str


class GenreMappingListResponse(BaseModel):
    entries: list[GenreMappingListItemSchema]
    total: int
    known_genres: list[str]
    unmapped: list[ArtistInfoSchema]  # bekannte Artists ohne Eintrag in artist_genre.yaml
    source_errors: list[str]  # nicht auswertbare Quellen: der Status ist dann unvollstaendig


class AliasReplacementSchema(BaseModel):
    role: str  # primary | secondary
    value: str


class AliasBulkItemSchema(BaseModel):
    artist: str
    etag: str
    replace: list[AliasReplacementSchema]


class AliasBulkBody(BaseModel):
    items: list[AliasBulkItemSchema]


class GenreNamesSchema(BaseModel):
    primary: str
    secondary: list[str]


class AliasBulkChangeSchema(BaseModel):
    artist: str
    before: GenreNamesSchema
    after: GenreNamesSchema


class AliasBulkResponse(BaseModel):
    changes: list[AliasBulkChangeSchema]
    changed_artists: int
    replacements: int
    removed_duplicates: int
    written: bool = False
    message: str = ""


def bulk_to_response(plan: BulkPlan, *, written: bool = False) -> AliasBulkResponse:
    return AliasBulkResponse(
        changes=[AliasBulkChangeSchema(
            artist=c.artist,
            before=GenreNamesSchema(primary=c.before_primary, secondary=c.before_secondary),
            after=GenreNamesSchema(primary=c.after_primary, secondary=c.after_secondary),
        ) for c in plan.changes],
        changed_artists=len(plan.changes), replacements=plan.replacements,
        removed_duplicates=plan.removed_duplicates, written=written,
        message=(f"{len(plan.changes)} Artists gespeichert. Der laufende Bot lädt artist_genre.yaml beim Start: "
                 "die Änderung wirkt für neue Downloads erst nach einem Bot-Neustart.") if written else "",
    )


class GenreMappingDeleteBody(BaseModel):
    etag: str
    reason: Reason


class GenreMappingDeleteResponse(BaseModel):
    artist: str
    key: str
    deleted: bool
    bot_reload_required: bool = True
    message: str


class GenreMappingPreviewResponse(BaseModel):
    artist: str
    artist_key: str
    change: str  # create | update | unchanged
    existing: GenreMappingEntrySchema | None = None
    primary: str
    secondary: list[str]
    description: str | None = None
    primary_changed: bool
    added: list[str]
    removed: list[str]
    warnings: list[str]
    etag: str


class GenreMappingSaveResponse(GenreMappingPreviewResponse):
    written: bool
    unchanged: bool
    new_etag: str
    bot_reload_required: bool = True
    message: str


def entry_to_schema(entry: GenreMappingEntry | None) -> GenreMappingEntrySchema | None:
    if entry is None:
        return None
    return GenreMappingEntrySchema(
        key=entry.key, primary=entry.primary, secondary=list(entry.secondary),
        description=None if entry.description is None else str(entry.description),
    )


def _artist_info(row: ArtistRow) -> dict:
    return {
        "key": row.key, "display_name": row.display_name, "status": row.status,
        "issues": [asdict(issue) for issue in row.issues],
        "sources": [asdict(source) for source in row.sources], "spellings": row.spellings,
    }


def overview_to_response(overview: Overview) -> GenreMappingListResponse:
    entries = [
        GenreMappingListItemSchema(
            **_artist_info(row), **entry_to_schema(row.entry).model_dump(exclude={"key"}),
            description_missing=row.description_missing, etag=row.etag,
        )
        for row in overview.rows
    ]
    return GenreMappingListResponse(
        entries=entries, total=len(entries), known_genres=list(overview.known_genres),
        unmapped=[ArtistInfoSchema(**_artist_info(row)) for row in overview.unmapped],
        source_errors=list(overview.source_errors),
    )


def plan_to_preview(artist: str, plan: GenreMappingPlan) -> GenreMappingPreviewResponse:
    return GenreMappingPreviewResponse(
        artist=artist, artist_key=plan.artist_key, change=plan.change,
        existing=entry_to_schema(plan.existing), primary=plan.primary,
        secondary=list(plan.secondary), description=plan.description,
        primary_changed=plan.primary_changed,
        added=list(plan.added), removed=list(plan.removed),
        warnings=list(plan.warnings), etag=plan.etag,
    )


SAVE_MESSAGE_WRITTEN = (
    "Mapping gespeichert. Der laufende Bot lädt artist_genre.yaml beim Start: "
    "für NEUE Downloads wirkt die Änderung erst nach einem Bot-Neustart. "
    "Bereits getaggte Dateien werden über „Genre setzen“ angepasst."
)
SAVE_MESSAGE_UNCHANGED = "Mapping war bereits identisch — nichts geschrieben."


def save_to_response(
    artist: str, plan: GenreMappingPlan, result: ManualMappingSaveResult, new_etag: str,
) -> GenreMappingSaveResponse:
    base = plan_to_preview(artist, plan)
    return GenreMappingSaveResponse(
        **base.model_dump(),
        written=result.written, unchanged=result.unchanged, new_etag=new_etag,
        bot_reload_required=result.written,
        message=SAVE_MESSAGE_WRITTEN if result.written else SAVE_MESSAGE_UNCHANGED,
    )
