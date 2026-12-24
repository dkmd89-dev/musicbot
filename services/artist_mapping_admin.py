# services/artist_mapping_admin.py
# -*- coding: utf-8 -*-
"""Kontrollierte Verwaltung der manuellen Artist-Mapping-Dateien.

Verwaltet ausschliesslich drei Dateien aus einer festen Allowlist:

  overrides       artist_overrides.json   {rohname: kanonischer Name}
  known-artists   known_artists.yaml      known_artists: [Name, ...]
  case-preserve   case_preserve.yaml      case_preserve: {kleinschreibung: Schreibweise}

Alle anderen Mapping-Dateien (artist_genre.yaml, auto_learned_*.json,
special_channel.yaml, ...) werden hier nie geschrieben. Die Artist-Erkennung
(utils/artist_map.py, services/metadata/artist_identity_resolver.py) wird nicht
veraendert; dieses Modul schreibt nur das Format, das sie bereits lesen.

Schutzmechanismen (wie services/auto_learn_admin.py):
  - Etag = SHA-256 der Rohbytes (409 bei Aenderung seit dem Laden)
  - Thread-Lock + cross_process_lock auf derselben Datei, die auch die
    Bot-Writer (ArtistNormalizer, AutoLearnManager) sperren
  - Backup der Vorgaengerdatei vor jedem Schreiben; schlaegt es fehl, wird
    nichts geschrieben
  - atomarer Write mit fsync (utils.atomic_file)

Schreibweisen bleiben unveraendert: Namen und Zielwerte werden nur getrimmt,
nie umgeschrieben. Einzige Ausnahme ist eine Ablehnung: ein case_preserve-
Schluessel mit Grossbuchstaben wird nicht stillschweigend klein geschrieben,
sondern mit Hinweis zurueckgewiesen (der Bot sucht per ``name.lower()``).
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from services import mapping_backups
from utils.atomic_file import atomic_write_text
from utils.file_lock import cross_process_lock

MAX_NAME_LENGTH = 200

AREA_OVERRIDES = "overrides"
AREA_KNOWN_ARTISTS = "known-artists"
AREA_CASE_PRESERVE = "case-preserve"

_LOCK = threading.RLock()
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_ETAG = re.compile(r"[0-9a-f]{64}")
_GROUP_SEPARATORS = (" & ", "/", ",")


class ArtistMappingError(ValueError):
    """Validierungs- oder Datenfehler."""


class ArtistMappingConflictError(ArtistMappingError):
    """Die Datei wurde seit dem Laden veraendert."""


class ArtistMappingNotFoundError(ArtistMappingError):
    """Der Eintrag existiert nicht (mehr)."""


@dataclass(frozen=True)
class _Spec:
    area: str
    filename: str
    backup_id: str
    fmt: str  # "json-map" | "yaml-map" | "yaml-list"
    root_key: str | None

    @property
    def has_value(self) -> bool:
        return self.fmt != "yaml-list"


_SPECS: dict[str, _Spec] = {
    AREA_OVERRIDES: _Spec(AREA_OVERRIDES, "artist_overrides.json", "artist-overrides", "json-map", None),
    AREA_KNOWN_ARTISTS: _Spec(AREA_KNOWN_ARTISTS, "known_artists.yaml", "known-artists", "yaml-list", "known_artists"),
    AREA_CASE_PRESERVE: _Spec(AREA_CASE_PRESERVE, "case_preserve.yaml", "case-preserve", "yaml-map", "case_preserve"),
}

AREAS = tuple(_SPECS)


def _spec(area: str) -> _Spec:
    try:
        return _SPECS[area]
    except KeyError as exc:
        raise ArtistMappingNotFoundError(f"Unbekannter Bereich: {area!r}") from exc


# ── Grundbausteine ──────────────────────────────────────────────────────────


def _etag_of(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def norm_key(value: str) -> str:
    """Vergleichsschluessel wie ArtistNormalizer._normalize_key (lower, NFKD, ohne Akzente)."""
    text = unicodedata.normalize("NFKD", value.lower().strip())
    return "".join(c for c in text if not unicodedata.combining(c))


def _text(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise ArtistMappingError(f"{field} muss Text sein.")
    value = value.strip()
    if not value or len(value) > MAX_NAME_LENGTH or _CONTROL_CHARS.search(value):
        raise ArtistMappingError(f"{field} ist leer, zu lang oder enthält Steuerzeichen.")
    return value


def _check_etag(expected_etag: object) -> str:
    if not isinstance(expected_etag, str) or not _ETAG.fullmatch(expected_etag):
        raise ArtistMappingError("Ungültiger oder fehlender ETag.")
    return expected_etag


def _path(spec: _Spec, mapping_dir: Path) -> Path:
    return Path(mapping_dir) / spec.filename


def _read(spec: _Spec, path: Path) -> tuple[dict[str, str] | list[str], bytes]:
    """Liest und prueft die Datei; (daten, rohbytes). Jede Abweichung vom Schema ist ein Fehler."""
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        parsed = json.loads(text) if spec.fmt == "json-map" else yaml.safe_load(text)
    except FileNotFoundError as exc:
        raise ArtistMappingError(f"{spec.filename} wurde nicht gefunden.") from exc
    except (OSError, UnicodeDecodeError, ValueError, yaml.YAMLError) as exc:
        raise ArtistMappingError(f"{spec.filename} ist nicht lesbar: {exc}") from exc

    if spec.root_key is not None:
        if not isinstance(parsed, dict) or spec.root_key not in parsed:
            raise ArtistMappingError(f"{spec.filename}: Wurzelschlüssel '{spec.root_key}' fehlt.")
        parsed = parsed[spec.root_key]
    if spec.fmt == "yaml-list":
        if not isinstance(parsed, list) or not all(isinstance(v, str) for v in parsed):
            raise ArtistMappingError(f"{spec.filename}: erwartet wird eine Liste von Texten.")
    elif not isinstance(parsed, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in parsed.items()):
        raise ArtistMappingError(f"{spec.filename}: erwartet wird eine Zuordnung Text → Text.")
    return parsed, raw


def _serialize(spec: _Spec, data: dict[str, str] | list[str]) -> str:
    """Exakt das Format der vorhandenen Dateien/Bot-Writer (Roundtrip ist byte-identisch)."""
    if spec.fmt == "json-map":
        return json.dumps(data, indent=2, ensure_ascii=False)
    return yaml.dump(
        {spec.root_key: data}, allow_unicode=True, default_flow_style=False, sort_keys=True
    )


def _names(data: dict[str, str] | list[str]) -> list[str]:
    return list(data)


def _prepare_write(spec: _Spec, path: Path, expected_etag: object):
    expected = _check_etag(expected_etag)
    data, raw = _read(spec, path)
    if _etag_of(raw) != expected:
        raise ArtistMappingConflictError(f"{spec.filename} wurde zwischenzeitlich geändert. Bitte neu laden.")
    return data


def _commit(spec: _Spec, path: Path, data, backup_dir: Path, message: str, **extra: Any) -> dict[str, Any]:
    """Backup, dann atomarer Write. Backup-Fehler (OSError) brechen vor dem Write ab."""
    version = mapping_backups.snapshot(Path(backup_dir), spec.backup_id, path)
    atomic_write_text(path, _serialize(spec, data))
    return {
        "changed": True,
        "message": message,
        "etag": _etag_of(path.read_bytes()),
        "backup_version": version.version_id if version else None,
        **extra,
    }


def _find_exact(data, name: object, label: str = "Eintrag") -> str:
    wanted = _text(name, label)
    if wanted not in data:
        raise ArtistMappingNotFoundError(f"'{wanted}' ist nicht vorhanden.")
    return wanted


def _check_duplicate(data, new_name: str, ignore: str | None = None) -> None:
    wanted = norm_key(new_name)
    for existing in _names(data):
        if existing != ignore and norm_key(existing) == wanted:
            raise ArtistMappingError(
                f"'{new_name}' existiert bereits (als '{existing}'; Groß-/Kleinschreibung und Akzente zählen nicht)."
            )


def _validate_name(spec: _Spec, name: object) -> str:
    clean = _text(name, "Name")
    if spec.area == AREA_CASE_PRESERVE and clean != clean.lower():
        raise ArtistMappingError(
            "Der Schlüssel muss kleingeschrieben sein (der Bot sucht in Kleinschreibung). "
            "Die gewünschte Schreibweise gehört in das Feld „Schreibweise“."
        )
    return clean


# ── Lesen (read-only Querverweise fuer Warnungen) ───────────────────────────


def _peer(spec_area: str, mapping_dir: Path) -> dict[str, str] | list[str]:
    spec = _spec(spec_area)
    try:
        return _read(spec, _path(spec, mapping_dir))[0]
    except ArtistMappingError:
        return {} if spec.has_value else []


def _warnings(spec: _Spec, name: str, value: str | None, mapping_dir: Path, cache: dict[str, Any]) -> list[str]:
    def peer(area: str):
        if area not in cache:
            cache[area] = _peer(area, mapping_dir)
        return cache[area]

    found: list[str] = []
    if spec.area == AREA_OVERRIDES:
        if name.lower() == (value or "").lower():
            found.append("identity")
        cp = {k.lower(): v for k, v in peer(AREA_CASE_PRESERVE).items()}
        if name.lower() in cp and cp[name.lower()] != value:
            found.append("case_preserve_differs")
    elif spec.area == AREA_CASE_PRESERVE:
        ov = {k.lower(): v for k, v in peer(AREA_OVERRIDES).items()}
        if name.lower() in ov and ov[name.lower()] != value:
            found.append("overrides_differs")
        if (value or "").lower() != name.lower() and any(s in (value or "") for s in _GROUP_SEPARATORS):
            found.append("solo_group")
    else:
        keys = {norm_key(k) for k in peer(AREA_OVERRIDES)}
        if norm_key(name) in keys:
            found.append("also_override_key")
    return found


# Hinweis auf einen Widerspruch -> Bereich, in dem der gleichnamige Eintrag steht.
_PEER_AREAS = {"case_preserve_differs": AREA_CASE_PRESERVE, "overrides_differs": AREA_OVERRIDES}


def _peer_name(name: str, warnings: list[str], cache: dict[str, Any]) -> str | None:
    """Exakter Schlüssel des widersprechenden Eintrags in der anderen Datei."""
    for warning in warnings:
        if warning in _PEER_AREAS:
            # Der letzte Treffer gilt, wie beim Vergleich in _warnings.
            return [k for k in cache[_PEER_AREAS[warning]] if k.lower() == name.lower()][-1]
    return None


def read_area(area: str, mapping_dir: Path) -> dict[str, str] | list[str]:
    """Rohdaten eines Bereichs (nur lesend); wirft ArtistMappingError bei unlesbarer Datei."""
    spec = _spec(area)
    return _read(spec, _path(spec, mapping_dir))[0]


def get_entries(area: str, mapping_dir: Path) -> dict[str, Any]:
    """Alle Eintraege (read-only) samt Etag und Warnungen; Datenfehler kommen als ``error``."""
    spec = _spec(area)
    path = _path(spec, mapping_dir)
    with _LOCK, cross_process_lock(path):
        try:
            data, raw = _read(spec, path)
        except ArtistMappingError as exc:
            return {"kind": area, "filename": spec.filename, "total": 0, "results": [], "error": str(exc)}
    cache: dict[str, Any] = {}
    items = list(data.items()) if spec.has_value else [(n, None) for n in data]
    results = []
    for n, v in sorted(items, key=lambda kv: kv[0].casefold()):
        warnings = _warnings(spec, n, v, mapping_dir, cache)
        results.append({"name": n, "value": v, "warnings": warnings, "peer": _peer_name(n, warnings, cache),
                        "same_name": v is None or n.lower() == v.lower()})
    return {
        "kind": area, "filename": spec.filename, "has_value": spec.has_value,
        "total": len(results), "results": results, "etag": _etag_of(raw),
    }


# ── Schreiben ───────────────────────────────────────────────────────────────


def create_entry(
    area: str, mapping_dir: Path, name: object, value: object, expected_etag: object, *, backup_dir: Path,
) -> dict[str, Any]:
    spec = _spec(area)
    clean = _validate_name(spec, name)
    target = _text(value, "Zielwert") if spec.has_value else None
    path = _path(spec, mapping_dir)
    with _LOCK, cross_process_lock(path):
        data = _prepare_write(spec, path, expected_etag)
        _check_duplicate(data, clean)
        if spec.has_value:
            data[clean] = target
        else:
            data.append(clean)
        return _commit(spec, path, data, backup_dir, "Eintrag angelegt.", name=clean)


def update_entry(
    area: str, mapping_dir: Path, name: object, new_name: object, value: object, expected_etag: object,
    *, backup_dir: Path,
) -> dict[str, Any]:
    """Aendert Zielwert und/oder Namen eines bestehenden Eintrags (Reihenfolge bleibt erhalten)."""
    spec = _spec(area)
    path = _path(spec, mapping_dir)
    with _LOCK, cross_process_lock(path):
        data = _prepare_write(spec, path, expected_etag)
        key = _find_exact(data, name)
        renamed = key if new_name is None else _validate_name(spec, new_name)
        target = (data[key] if value is None else _text(value, "Zielwert")) if spec.has_value else None
        if not spec.has_value and new_name is None:
            raise ArtistMappingError("Es gibt nichts zu ändern (neuer Name fehlt).")
        if renamed == key and (not spec.has_value or data[key] == target):
            return {"changed": False, "message": "Keine Änderung.", "name": key, "etag": _etag_of(path.read_bytes())}
        if renamed != key:
            _check_duplicate(data, renamed, ignore=key)
        if spec.has_value:
            updated = {(renamed if k == key else k): (target if k == key else v) for k, v in data.items()}
        else:
            updated = [renamed if n == key else n for n in data]
        return _commit(spec, path, updated, backup_dir, "Eintrag gespeichert.", name=renamed, previous_name=key)


def delete_entry(
    area: str, mapping_dir: Path, name: object, expected_etag: object, *, backup_dir: Path,
) -> dict[str, Any]:
    spec = _spec(area)
    path = _path(spec, mapping_dir)
    with _LOCK, cross_process_lock(path):
        data = _prepare_write(spec, path, expected_etag)
        key = _find_exact(data, name)
        if spec.has_value:
            del data[key]
        else:
            data.remove(key)
        return _commit(spec, path, data, backup_dir, "Eintrag gelöscht.", name=key)
