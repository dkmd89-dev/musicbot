# services/discogs_ids_admin.py
# -*- coding: utf-8 -*-
"""Verwaltung von discogs_artist_ids.json (Control Center › Auto Learn › Discogs Artist).

Die Datei wird vom DiscogsArtistIdResolver befüllt. Hier gibt es nur zwei
Operationen: lesen und einen einzelnen Eintrag verwerfen (der Bot löst den
Künstler beim nächsten Download neu auf). Zusätzlich lassen sich Genres aus der
Evidenz von Hand als Secondary-Genres in einen vorhandenen Eintrag von
artist_genre.yaml übernehmen (über den bestehenden, abgesicherten Schreibpfad
von library_repair.genre: Etag, Sperre, Backup). Neue Einträge werden dabei nie
angelegt, weil ein Primary-Genre nicht aus der Evidenz folgt. Gelesen und
geschrieben wird über
DiscogsArtistIdStore, also unter derselben Prozess-Sperre und im selben Format
wie im Bot. Vor dem Schreiben wird ein Backup angelegt; schlägt es fehl, bleibt
die Datei unverändert. Rohdaten der Discogs-Antworten (``evidence``,
``candidates``) werden nicht ausgeliefert.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from services import mapping_backups
from services.library_repair.genre import (
    GenreDomainError,
    GenreMappingConflictError,
    GenreMappingUnavailableError,
    apply_manual_genre_mapping,
    get_genre_mapping,
)
from services.auto_learn_admin import (
    AutoLearnAdminError,
    AutoLearnConflictError,
    AutoLearnNotFoundError,
)
from services.metadata.discogs_artist_id_store import DiscogsArtistIdStore
from services.metadata.discogs_genre_candidates import DISCOGS_UMBRELLA_GENRES, tidy_genre_name

BACKUP_ID = "discogs-artist-ids"
DISCOGS_ARTIST_URL = "https://www.discogs.com/artist/{id}"
_ETAG_LENGTH = 64
_TOP_TAGS = 8


def _str(value: object) -> str:
    return value if isinstance(value, str) else ""


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _folded(name: str) -> str:
    return tidy_genre_name(name).casefold()


def _ranked(counts: object, mapped: set[str] | None = None) -> list[dict[str, Any]]:
    if not isinstance(counts, dict):
        return []
    rows = [
        {"name": name, "count": count}
        for name, count in counts.items()
        if isinstance(name, str) and _int(count) is not None
    ]
    rows.sort(key=lambda row: (-row["count"], row["name"]))
    rows = rows[:_TOP_TAGS]
    if mapped is not None:
        for row in rows:
            row["in_mapping"] = _folded(row["name"]) in mapped
            row["umbrella"] = _folded(row["name"]) in DISCOGS_UMBRELLA_GENRES
    return rows


def _safe_evidence(raw: object, mapped: set[str] | None = None) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    return {
        "source": _str(raw.get("source")),
        "release_count": _int(raw.get("release_count")) or 0,
        "excluded_compilations": _int(raw.get("excluded_compilations")) or 0,
        "genres": _ranked(raw.get("genres"), mapped),
        "styles": _ranked(raw.get("styles"), mapped),
    }


def _manual_mapping(mapping_dir: Path, artist: str):
    """(Eintrag oder None, Etag) aus artist_genre.yaml; (None, "") bei Lesefehlern."""
    try:
        return get_genre_mapping(artist, mapping_dir)
    except GenreDomainError:
        return None, ""


def _manual_block(mapping_dir: Path, artist: str) -> tuple[dict[str, Any], set[str]]:
    entry, etag = _manual_mapping(mapping_dir, artist)
    if entry is None:
        return {"exists": False, "primary": "", "secondary": [], "etag": etag}, set()
    mapped = {_folded(entry.primary), *(_folded(g) for g in entry.secondary)}
    block = {"exists": True, "primary": entry.primary, "secondary": list(entry.secondary), "etag": etag}
    return block, mapped


def _safe_entry(key: str, entry: dict[str, Any], mapping_dir: Path | None = None) -> dict[str, Any]:
    role, _, _name = key.partition(":")
    artist_id = _int(entry.get("discogs_artist_id"))
    candidates = entry.get("candidates")
    manual: dict[str, Any] | None = None
    mapped: set[str] | None = None
    # Nur bestätigte Main-Künstler mit Evidenz können Genres übernehmen.
    if (
        mapping_dir is not None
        and role == "main"
        and artist_id
        and isinstance(entry.get("genre_evidence"), dict)
    ):
        manual, mapped = _manual_block(mapping_dir, _str(entry.get("artist_name")) or key.partition(":")[2])
    item = {
        "key": key,
        "artist": _str(entry.get("artist_name")) or key.partition(":")[2],
        "role": role if role in {"main", "featured"} else "",
        "status": _str(entry.get("status")),
        "discogs_artist_id": artist_id,
        "discogs_artist_name": _str(entry.get("discogs_artist_name")),
        "discogs_url": DISCOGS_ARTIST_URL.format(id=artist_id) if artist_id else None,
        "search_source": _str(entry.get("search_source")),
        "reason": _str(entry.get("reason")),
        "track_title": _str(entry.get("track_title")),
        "last_checked": _str(entry.get("last_checked")),
        "candidate_count": len(candidates) if isinstance(candidates, list) else 0,
        "genre_evidence": _safe_evidence(entry.get("genre_evidence"), mapped),
    }
    if manual is not None:
        item["manual"] = manual
    return item


def get_discogs_artist_ids(mapping_dir: Path) -> dict[str, Any]:
    """Alle Einträge (read-only) mit Zählern pro Status und Etag."""
    store = DiscogsArtistIdStore(mapping_dir)
    try:
        data, etag = store.read_snapshot()
    except (ValueError, OSError) as exc:
        return {"kind": "discogs_artist_ids", "total": 0, "counts": {}, "results": [], "error": str(exc)}
    results = [
        _safe_entry(key, entry, mapping_dir)
        for key, entry in data["artists"].items()
        if isinstance(key, str) and isinstance(entry, dict)
    ]
    counts: dict[str, int] = {}
    for item in results:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return {"kind": "discogs_artist_ids", "total": len(results), "counts": counts, "results": results, "etag": etag}


def delete_discogs_artist(mapping_dir: Path, key: str, expected_etag: str, *, backup_dir: Path) -> dict[str, Any]:
    """Verwirft einen Eintrag; der Künstler wird beim nächsten Download neu aufgelöst."""
    if not isinstance(key, str) or not key.strip() or len(key) > 220:
        raise AutoLearnAdminError("Der Schlüssel ist leer oder ungültig.")
    if not isinstance(expected_etag, str) or len(expected_etag) != _ETAG_LENGTH:
        raise AutoLearnAdminError("Ungültiger oder fehlender ETag.")
    backups: list[str] = []

    def backup(path: Path) -> None:
        version = mapping_backups.snapshot(Path(backup_dir), BACKUP_ID, path)
        if version:
            backups.append(version.version_id)

    try:
        new_etag = DiscogsArtistIdStore(mapping_dir).delete_entry(key, expected_etag, before_write=backup)
    except KeyError as exc:
        raise AutoLearnNotFoundError(f"'{key}' ist nicht vorhanden.") from exc
    except ValueError as exc:
        raise AutoLearnAdminError(str(exc)) from exc
    if new_etag is None:
        raise AutoLearnConflictError("discogs_artist_ids.json wurde zwischenzeitlich geändert. Bitte neu laden.")
    return {
        "changed": True,
        "message": "Eintrag verworfen; der Künstler wird beim nächsten Download neu aufgelöst.",
        "etag": new_etag,
        "backup": backups[0] if backups else None,
    }


def _evidence_names(entry: dict[str, Any]) -> dict[str, str]:
    """Genre-/Style-Namen der Evidenz, casefold -> Schreibweise (Genres vor Styles)."""
    evidence = entry.get("genre_evidence")
    names: dict[str, str] = {}
    if isinstance(evidence, dict):
        for section in ("genres", "styles"):
            counts = evidence.get(section)
            for name in counts if isinstance(counts, dict) else []:
                if isinstance(name, str) and name.strip():
                    names.setdefault(_folded(name), tidy_genre_name(name))
    return names


def add_manual_secondary_genres(
    mapping_dir: Path, key: str, genres: Any, expected_etag: str, *, backup_dir: Path
) -> dict[str, Any]:
    """Übernimmt gewählte Evidenz-Genres als Secondary in den Eintrag von artist_genre.yaml.

    ``expected_etag`` ist der Etag des Mapping-Eintrags aus der Auflistung
    (``manual.etag``), nicht der der Discogs-Datei. Der Eintrag muss existieren;
    Primary und Beschreibung bleiben unverändert. Wirkt im Bot erst nach einem Neustart.
    """
    if not isinstance(genres, list) or not genres or not all(isinstance(g, str) for g in genres):
        raise AutoLearnAdminError("Bitte mindestens ein Genre auswählen.")
    entry = DiscogsArtistIdStore(mapping_dir).get_by_key(key)
    role = key.partition(":")[0]
    if entry is None or role != "main" or not _int(entry.get("discogs_artist_id")) or not _evidence_names(entry):
        raise AutoLearnAdminError("Nur bestätigte Main-Künstler mit Genre-Evidenz können Genres übernehmen.")

    evidence = _evidence_names(entry)
    chosen: list[str] = []
    for raw in genres:
        folded = _folded(raw)
        if folded not in evidence:
            raise AutoLearnAdminError(f"'{raw}' steht nicht in der Genre-Evidenz dieses Künstlers.")
        if folded in DISCOGS_UMBRELLA_GENRES:
            raise AutoLearnAdminError(f"'{raw}' ist ein Discogs-Sammelbegriff und kein nutzbares Genre.")
        if folded not in {_folded(c) for c in chosen}:
            chosen.append(evidence[folded])

    artist = _str(entry.get("artist_name")) or key.partition(":")[2]
    current, _etag = _manual_mapping(mapping_dir, artist)
    if current is None:
        raise AutoLearnNotFoundError(
            f"'{artist}' hat keinen Eintrag in artist_genre.yaml; es wird keiner automatisch angelegt."
        )
    taken = {_folded(current.primary), *(_folded(g) for g in current.secondary)}
    new = [g for g in chosen if _folded(g) not in taken]
    if not new:
        return {"changed": False, "added": [], "message": "Alle gewählten Genres stehen bereits im Mapping."}

    try:
        apply_manual_genre_mapping(
            current.key, current.primary, current.secondary + new, mapping_dir,
            expected_etag=expected_etag, backup_dir=Path(backup_dir),
            default_description="Secondary-Genres ergänzt via Discogs-Genre-Evidenz",
        )
    except GenreMappingConflictError as exc:
        raise AutoLearnConflictError(str(exc)) from exc
    except GenreMappingUnavailableError as exc:
        raise OSError(str(exc)) from exc
    except GenreDomainError as exc:
        raise AutoLearnAdminError(str(exc)) from exc
    entry_after, etag_after = _manual_mapping(mapping_dir, artist)
    return {
        "changed": True,
        "added": new,
        "message": f"Als Secondary ergänzt: {', '.join(new)}. Der Bot übernimmt die Änderung nach einem Neustart.",
        "manual_etag": etag_after,
    }
