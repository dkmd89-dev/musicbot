# services/auto_learn_admin.py
# -*- coding: utf-8 -*-
"""Kontrollierte Verwaltung der Auto-Learn-Dateien Featured Artists und Artist Aliases.

Schreibt ausschliesslich
  - auto_learned_featured_artists.json
  - auto_learned_artist_aliases.json
Die Genre-Datei (auto_learned_genre.json) verwaltet services/learn_genre_actions.py.
Manuelle/kanonische Dateien (artist_genre.yaml, artist_overrides.json,
known_artists.yaml, case_preserve.yaml, special_channel.yaml) werden hier nie
geschrieben; fuer Alias-Konfliktpruefungen werden sie nur gelesen.

Schutzmechanismen (wie Learn Genre / Mapping-Administration):
  - Etag = SHA-256 der Rohbytes (409 bei Aenderung seit dem Laden)
  - Thread-Lock + cross_process_lock (derselbe Lock wie der AutoLearnManager)
  - Backup der Vorgaengerdatei nach `<backup_dir>/<mapping_id>/` vor jedem
    Schreiben; schlaegt das Backup fehl, wird nichts geschrieben
  - atomarer Write mit fsync (utils.atomic_file)
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from services import mapping_backups
from utils.atomic_file import atomic_write_text
from utils.file_lock import cross_process_lock

FEATURED_FILE = "auto_learned_featured_artists.json"
ALIASES_FILE = "auto_learned_artist_aliases.json"

FEATURED_BACKUP_ID = "auto-learned-featured-artists"
ALIASES_BACKUP_ID = "auto-learned-artist-aliases"

# Entspricht auto_learn._MAX_PRIMARY_ARTISTS_SEEN: laenger wuerde die Pipeline
# die Liste beim naechsten Treffer ohnehin wieder kuerzen.
MAX_PRIMARY_ARTISTS = 10
EDITABLE_STATUSES = ("OBSERVED", "LEARNED")

_LOCK = threading.RLock()
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_ETAG = re.compile(r"[0-9a-f]{64}")


class AutoLearnAdminError(ValueError):
    """Validierungs- oder Datenfehler."""


class AutoLearnConflictError(AutoLearnAdminError):
    """Die Datei wurde seit dem Laden veraendert."""


class AutoLearnNotFoundError(AutoLearnAdminError):
    """Der Eintrag existiert nicht (mehr)."""


# ── Grundbausteine ──────────────────────────────────────────────────────────


def _etag_of(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _text(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise AutoLearnAdminError(f"{field} muss Text sein.")
    value = value.strip()
    if not value or len(value) > 200 or _CONTROL_CHARS.search(value):
        raise AutoLearnAdminError(f"{field} ist leer oder ungültig.")
    return value


def _check_etag(expected_etag: object) -> str:
    if not isinstance(expected_etag, str) or not _ETAG.fullmatch(expected_etag):
        raise AutoLearnAdminError("Ungültiger oder fehlender ETag.")
    return expected_etag


def _read(path: Path, root_key: str) -> tuple[dict[str, Any], dict[str, Any], bytes]:
    """Liest Datei + Wurzelobjekt; (payload, bereich, rohbytes)."""
    try:
        raw = path.read_bytes()
        payload = json.loads(raw.decode("utf-8"))
    except FileNotFoundError as exc:
        raise AutoLearnAdminError(f"{path.name} wurde nicht gefunden.") from exc
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AutoLearnAdminError(f"{path.name} ist nicht lesbar: {exc}") from exc
    if not isinstance(payload, dict):
        raise AutoLearnAdminError("Die JSON-Wurzel muss ein Objekt sein.")
    section = payload.get(root_key)
    if not isinstance(section, dict):
        raise AutoLearnAdminError(f"{root_key} fehlt oder ist kein Objekt.")
    return payload, section, raw


def _prepare_write(path: Path, root_key: str, expected_etag: object):
    expected = _check_etag(expected_etag)
    payload, section, raw = _read(path, root_key)
    if _etag_of(raw) != expected:
        raise AutoLearnConflictError(
            f"{path.name} wurde zwischenzeitlich geändert. Bitte neu laden."
        )
    return payload, section


def _commit(path: Path, payload: dict[str, Any], backup_dir: Path, backup_id: str) -> tuple[str, str | None]:
    """Backup, dann atomarer Write. Gibt (neuer Etag, Backup-Version) zurueck."""
    version = mapping_backups.snapshot(Path(backup_dir), backup_id, path)
    # Dasselbe Format wie AutoLearnManager._write_json_atomic (sortiert, 2 Spaces).
    text = json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True)
    atomic_write_text(path, text)
    return _etag_of(path.read_bytes()), (version.version_id if version else None)


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _find_key(section: dict[str, Any], name: object, label: str) -> str:
    wanted = _text(name, label)
    for key in section:
        if isinstance(key, str) and key.casefold() == wanted.casefold():
            return key
    raise AutoLearnNotFoundError(f"'{wanted}' ist nicht vorhanden.")


def _result(changed: bool, message: str, **extra: Any) -> dict[str, Any]:
    return {"changed": changed, "message": message, **extra}


def _commit_result(path, payload, backup_dir, backup_id, message, **extra):
    etag, backup = _commit(path, payload, backup_dir, backup_id)
    return _result(True, message, etag=etag, backup=backup, **extra)


def _file_etag(path: Path) -> str:
    try:
        return _etag_of(path.read_bytes())
    except OSError as exc:
        raise AutoLearnAdminError(f"{path.name} kann nicht gelesen werden: {exc}") from exc


# ── Featured Artists ────────────────────────────────────────────────────────


def _safe_featured(name: str, entry: dict[str, Any]) -> dict[str, Any]:
    primaries = entry.get("primary_artists")
    sources = entry.get("sources")
    observations = entry.get("observations")
    return {
        "artist": name,
        "canonical": entry.get("canonical") if isinstance(entry.get("canonical"), str) else name,
        "status": str(entry.get("status", "")).upper(),
        "role": entry.get("role") if isinstance(entry.get("role"), str) else "",
        "observations": observations if isinstance(observations, int) and not isinstance(observations, bool) else 0,
        "primary_artists": [p for p in primaries if isinstance(p, str)] if isinstance(primaries, list) else [],
        "sources": [s for s in sources if isinstance(s, str)] if isinstance(sources, list) else [],
        "last_observed_track": entry.get("last_observed_track") if isinstance(entry.get("last_observed_track"), str) else "",
        "manual_floor": str(entry.get("manual_confidence_floor", "")).upper() or None,
    }


def get_featured_artists(mapping_dir: Path) -> dict[str, Any]:
    """Alle Featured-Artist-Eintraege (read-only) samt Etag."""
    path = Path(mapping_dir) / FEATURED_FILE
    with _LOCK, cross_process_lock(path):
        try:
            _payload, section, raw = _read(path, "featured_artists")
        except AutoLearnAdminError as exc:
            return {"kind": "featured_artists", "total": 0, "results": [], "counts": {}, "error": str(exc)}
        results = [
            _safe_featured(name, entry)
            for name, entry in section.items()
            if isinstance(name, str) and isinstance(entry, dict)
        ]
        counts: dict[str, int] = {}
        for item in results:
            counts[item["status"]] = counts.get(item["status"], 0) + 1
        return {
            "kind": "featured_artists",
            "total": len(results),
            "counts": counts,
            "results": results,
            "etag": _etag_of(raw),
        }


def _require_editable_featured(entry: object) -> dict[str, Any]:
    if not isinstance(entry, dict):
        raise AutoLearnAdminError("Der Eintrag ist kein JSON-Objekt.")
    if str(entry.get("status", "")).upper() not in EDITABLE_STATUSES:
        raise AutoLearnAdminError(
            "Der Eintrag ist nicht mehr OBSERVED oder LEARNED. Bitte neu laden."
        )
    return entry


def _validate_primary_artists(value: object) -> list[str]:
    if not isinstance(value, list):
        raise AutoLearnAdminError("primary_artists muss eine Liste sein.")
    if len(value) > MAX_PRIMARY_ARTISTS:
        raise AutoLearnAdminError(f"Maximal {MAX_PRIMARY_ARTISTS} Primary Artists erlaubt.")
    result: list[str] = []
    seen: set[str] = set()
    for item in value:
        name = _text(item, "Primary Artist")
        if name.casefold() in seen:
            raise AutoLearnAdminError(f"Primary Artist ist doppelt vorhanden: {name}")
        seen.add(name.casefold())
        result.append(name)
    return result


def update_featured_artist(
    mapping_dir: Path, artist: object, canonical: object, primary_artists: object,
    expected_etag: object, *, backup_dir: Path,
) -> dict[str, Any]:
    """Aendert Name (canonical) und Primary Artists eines OBSERVED/LEARNED-Eintrags.
    Beobachtungszahl, Status und Quellen bleiben unveraendert."""
    new_name = _text(canonical, "Artist")
    primaries = _validate_primary_artists(primary_artists)
    path = Path(mapping_dir) / FEATURED_FILE
    with _LOCK, cross_process_lock(path):
        payload, section = _prepare_write(path, "featured_artists", expected_etag)
        key = _find_key(section, artist, "Artist")
        entry = _require_editable_featured(section[key])

        if new_name.casefold() != key.casefold() or new_name != key:
            clash = [k for k in section if isinstance(k, str) and k != key and k.casefold() == new_name.casefold()]
            if clash:
                raise AutoLearnAdminError(f"'{clash[0]}' existiert bereits als Featured Artist.")
            if new_name.casefold() in {p.casefold() for p in primaries}:
                raise AutoLearnAdminError("Der Name darf nicht in den eigenen Primary Artists stehen.")

        if new_name == key and entry.get("canonical") == new_name and entry.get("primary_artists") == primaries:
            return _result(False, "Daten sind bereits identisch gespeichert.", artist=key, etag=_etag_of(path.read_bytes()))

        entry["canonical"] = new_name
        entry["primary_artists"] = primaries
        if new_name != key:
            del section[key]
            section[new_name] = entry
        return _commit_result(path, payload, backup_dir, FEATURED_BACKUP_ID,
                              "Featured Artist gespeichert.", artist=new_name)


def promote_featured_artist(
    mapping_dir: Path, artist: object, expected_etag: object, updated_by: str,
    *, backup_dir: Path,
) -> dict[str, Any]:
    """Hebt OBSERVED manuell auf LEARNED (wie Learn Genre): Status plus
    `manual_confidence_floor`, damit die Pipeline den Status nicht zurueckstuft.
    Beobachtungen werden nicht erfunden."""
    by = _text(updated_by, "updated_by")
    path = Path(mapping_dir) / FEATURED_FILE
    with _LOCK, cross_process_lock(path):
        payload, section = _prepare_write(path, "featured_artists", expected_etag)
        key = _find_key(section, artist, "Artist")
        entry = section[key]
        if not isinstance(entry, dict) or str(entry.get("status", "")).upper() != "OBSERVED":
            raise AutoLearnAdminError(
                "Der Eintrag ist nicht mehr OBSERVED. Eine Hochstufung ist nur für OBSERVED möglich."
            )
        observations = entry.get("observations")
        entry["status"] = "LEARNED"
        entry["manual_confidence_floor"] = "LEARNED"
        entry["manual_confidence"] = {"floor": "LEARNED", "updated_at": _now(), "updated_by": by}
        if entry.get("observations") != observations:  # Schutz: keine erfundenen Beobachtungen
            raise AutoLearnAdminError("Interner Fehler: Beobachtungszahl wurde verändert.")
        return _commit_result(path, payload, backup_dir, FEATURED_BACKUP_ID,
                              "OBSERVED wurde manuell auf LEARNED hochgestuft.", artist=key)


def delete_featured_artist(
    mapping_dir: Path, artist: object, expected_etag: object, *, backup_dir: Path,
) -> dict[str, Any]:
    """Verwirft einen OBSERVED/LEARNED-Eintrag. Taucht der Name spaeter erneut
    auf, beginnt die Pipeline wieder bei OBSERVED."""
    path = Path(mapping_dir) / FEATURED_FILE
    with _LOCK, cross_process_lock(path):
        payload, section = _prepare_write(path, "featured_artists", expected_etag)
        key = _find_key(section, artist, "Artist")
        _require_editable_featured(section[key])
        del section[key]
        return _commit_result(path, payload, backup_dir, FEATURED_BACKUP_ID,
                              "Featured Artist verworfen.", artist=key)


# ── Artist Aliases ──────────────────────────────────────────────────────────


def _manual_identity_names(mapping_dir: Path) -> dict[str, set[str]]:
    """Read-only: manuelle Identitaets-Quellen (casefold) fuer die Konfliktanzeige."""
    mapping_dir = Path(mapping_dir)
    names: dict[str, set[str]] = {"overrides": set(), "known_artists": set()}
    try:
        data = json.loads((mapping_dir / "artist_overrides.json").read_text(encoding="utf-8"))
        if isinstance(data, dict):
            names["overrides"] = {str(k).casefold() for k in data}
    except (OSError, ValueError):
        pass
    try:
        data = yaml.safe_load((mapping_dir / "known_artists.yaml").read_text(encoding="utf-8")) or {}
        listed = data.get("known_artists") if isinstance(data, dict) else None
        if isinstance(listed, list):
            names["known_artists"] = {str(v).casefold() for v in listed}
    except (OSError, yaml.YAMLError):
        pass
    return names


def _alias_warnings(raw: str, canonical: str, aliases: dict[str, str], manual: dict[str, set[str]]) -> list[str]:
    warnings: list[str] = []
    raw_key, canonical_key = raw.casefold(), canonical.casefold()
    if raw_key == canonical_key:
        warnings.append("self_alias")
    if raw_key in manual["overrides"]:
        warnings.append("raw_in_overrides")
    if raw_key in manual["known_artists"]:
        warnings.append("raw_in_known_artists")
    keys = {k.casefold() for k in aliases}
    if canonical_key in keys:
        warnings.append("canonical_is_alias")
    if raw_key in {v.casefold() for v in aliases.values()}:
        warnings.append("raw_is_target")
    return warnings


def get_artist_aliases(mapping_dir: Path) -> dict[str, Any]:
    """Alle Alias-Zuordnungen (read-only) samt Etag und Konfliktwarnungen."""
    path = Path(mapping_dir) / ALIASES_FILE
    with _LOCK, cross_process_lock(path):
        try:
            _payload, section, raw = _read(path, "auto_learned")
        except AutoLearnAdminError as exc:
            return {"kind": "artist_aliases", "total": 0, "results": [], "error": str(exc)}
        aliases = {k: v for k, v in section.items() if isinstance(k, str) and isinstance(v, str)}
        manual = _manual_identity_names(mapping_dir)
        results = [
            {"raw": k, "canonical": v, "warnings": _alias_warnings(k, v, aliases, manual)}
            for k, v in sorted(aliases.items(), key=lambda kv: kv[0].casefold())
        ]
        return {"kind": "artist_aliases", "total": len(results), "results": results, "etag": _etag_of(raw)}


def _validate_alias(
    raw: str, canonical: str, section: dict[str, Any], manual: dict[str, set[str]],
    ignore_key: str | None = None,
) -> None:
    if raw.casefold() == canonical.casefold():
        raise AutoLearnAdminError("Ein Alias darf nicht auf sich selbst zeigen.")
    others = {k: v for k, v in section.items() if k != ignore_key and isinstance(v, str)}
    if canonical.casefold() in {k.casefold() for k in others}:
        raise AutoLearnAdminError("Das Ziel ist selbst ein Alias (Alias-Kette nicht erlaubt).")
    if raw.casefold() in {v.casefold() for v in others.values()}:
        raise AutoLearnAdminError("Der Alias ist bereits Ziel eines anderen Alias (Alias-Kette nicht erlaubt).")
    if raw.casefold() in manual["overrides"] or raw.casefold() in manual["known_artists"]:
        raise AutoLearnAdminError(
            "Für diesen Namen existiert eine manuelle Zuordnung (artist_overrides/known_artists); sie hat Vorrang."
        )


def create_artist_alias(
    mapping_dir: Path, raw: object, canonical: object, expected_etag: object, *, backup_dir: Path,
) -> dict[str, Any]:
    raw_name = _text(raw, "Alias")
    target = _text(canonical, "Ziel")
    path = Path(mapping_dir) / ALIASES_FILE
    with _LOCK, cross_process_lock(path):
        payload, section = _prepare_write(path, "auto_learned", expected_etag)
        if any(isinstance(k, str) and k.casefold() == raw_name.casefold() for k in section):
            raise AutoLearnAdminError(f"Alias '{raw_name}' existiert bereits.")
        _validate_alias(raw_name, target, section, _manual_identity_names(mapping_dir))
        section[raw_name] = target
        return _commit_result(path, payload, backup_dir, ALIASES_BACKUP_ID, "Alias angelegt.", raw=raw_name)


def update_artist_alias(
    mapping_dir: Path, raw: object, canonical: object, expected_etag: object, *, backup_dir: Path,
) -> dict[str, Any]:
    """Aendert das Ziel eines bestehenden Alias."""
    target = _text(canonical, "Ziel")
    path = Path(mapping_dir) / ALIASES_FILE
    with _LOCK, cross_process_lock(path):
        payload, section = _prepare_write(path, "auto_learned", expected_etag)
        key = _find_key(section, raw, "Alias")
        if section[key] == target:
            return _result(False, "Ziel ist bereits identisch gespeichert.", raw=key, etag=_etag_of(path.read_bytes()))
        _validate_alias(key, target, section, _manual_identity_names(mapping_dir), ignore_key=key)
        section[key] = target
        return _commit_result(path, payload, backup_dir, ALIASES_BACKUP_ID, "Alias-Ziel gespeichert.", raw=key)


def delete_artist_alias(
    mapping_dir: Path, raw: object, expected_etag: object, *, backup_dir: Path,
) -> dict[str, Any]:
    path = Path(mapping_dir) / ALIASES_FILE
    with _LOCK, cross_process_lock(path):
        payload, section = _prepare_write(path, "auto_learned", expected_etag)
        key = _find_key(section, raw, "Alias")
        del section[key]
        return _commit_result(path, payload, backup_dir, ALIASES_BACKUP_ID, "Alias gelöscht.", raw=key)
