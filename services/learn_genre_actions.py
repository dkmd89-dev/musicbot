"""Kontrollierte Bearbeitung von OBSERVED- und LEARNED-Genre-Einträgen.

Schreibt ausschließlich auto_learned_genre.json.
artist_genre.yaml bleibt unangetastet.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from utils.file_lock import cross_process_lock


_LOCK = threading.RLock()
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
MAX_REASON_LENGTH = 500


class LearnGenreActionError(ValueError):
    """Validierungs- oder Datenfehler bei einer Learn-Genre-Aktion."""


class LearnGenreConflictError(LearnGenreActionError):
    """Die Datei wurde seit dem Laden verändert."""


def _file_etag(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def get_learn_genre_etag(mapping_dir: Path) -> str:
    path = Path(mapping_dir) / "auto_learned_genre.json"

    try:
        return _file_etag(path.read_bytes())
    except OSError as exc:
        raise LearnGenreActionError(
            f"auto_learned_genre.json kann nicht gelesen werden: {exc}"
        ) from exc


def _validate_text(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise LearnGenreActionError(f"{field} muss Text sein.")

    value = value.strip()

    if not value or len(value) > 200 or _CONTROL_CHARS.search(value):
        raise LearnGenreActionError(f"{field} ist leer oder ungültig.")

    return value


def _validate_genres(
    primary: object,
    secondary: object,
) -> tuple[str, list[str]]:
    primary_value = _validate_text(primary, "Primary-Genre")

    if not isinstance(secondary, list):
        raise LearnGenreActionError(
            "Secondary-Genres müssen eine Liste sein."
        )

    if len(secondary) > 20:
        raise LearnGenreActionError(
            "Maximal 20 Secondary-Genres erlaubt."
        )

    secondary_values: list[str] = []
    seen = {primary_value.casefold()}

    for item in secondary:
        genre = _validate_text(item, "Secondary-Genre")
        folded = genre.casefold()

        if folded in seen:
            raise LearnGenreActionError(
                f"Genre ist doppelt vorhanden: {genre}"
            )

        seen.add(folded)
        secondary_values.append(genre)

    return primary_value, secondary_values


def _load_locked(
    path: Path,
) -> tuple[dict[str, Any], dict[str, Any], bytes]:
    try:
        raw = path.read_bytes()
        payload = json.loads(raw.decode("utf-8"))
    except FileNotFoundError as exc:
        raise LearnGenreActionError(
            "auto_learned_genre.json wurde nicht gefunden."
        ) from exc
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LearnGenreActionError(
            f"auto_learned_genre.json ist nicht lesbar: {exc}"
        ) from exc

    if not isinstance(payload, dict):
        raise LearnGenreActionError(
            "Die JSON-Wurzel muss ein Objekt sein."
        )

    artist_map = payload.get("ARTIST_GENRE_MAP")

    if not isinstance(artist_map, dict):
        raise LearnGenreActionError(
            "ARTIST_GENRE_MAP fehlt oder ist kein Objekt."
        )

    return payload, artist_map, raw


def _find_artist_key(
    artist_map: dict[str, Any],
    artist: object,
) -> str:
    name = _validate_text(artist, "Artist")

    for key in artist_map:
        if isinstance(key, str) and key.casefold() == name.casefold():
            return key

    raise LearnGenreActionError(
        f"Artist '{name}' ist nicht in auto_learned_genre.json vorhanden."
    )


def _backup(path: Path) -> str:
    backup_dir = path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup_path = backup_dir / f"auto_learned_genre-{stamp}.json"

    shutil.copy2(path, backup_path)

    return backup_path.name


def _atomic_write(path: Path, payload: dict[str, Any]) -> None:
    serialized = json.dumps(
        payload,
        indent=2,
        ensure_ascii=False,
    ) + "\n"

    old_mode = path.stat().st_mode & 0o777

    fd, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())

        os.chmod(temp_name, old_mode)
        os.replace(temp_name, path)

        dir_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)

    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def _prepare_write(
    mapping_dir: Path,
    expected_etag: object,
) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    if not isinstance(expected_etag, str) or not re.fullmatch(
        r"[0-9a-f]{64}",
        expected_etag,
    ):
        raise LearnGenreActionError(
            "Ungültiger oder fehlender ETag."
        )

    path = Path(mapping_dir) / "auto_learned_genre.json"
    payload, artist_map, raw = _load_locked(path)

    if _file_etag(raw) != expected_etag:
        raise LearnGenreConflictError(
            "Die Genre-Datei wurde zwischenzeitlich geändert. "
            "Bitte Learn Genre neu laden."
        )

    return path, payload, artist_map


def _require_editable(entry: object) -> dict[str, Any]:
    if not isinstance(entry, dict):
        raise LearnGenreActionError(
            "Der Artist-Eintrag ist kein JSON-Objekt."
        )

    confidence = str(entry.get("confidence", "")).upper()

    if confidence not in {"OBSERVED", "LEARNED"}:
        raise LearnGenreActionError(
            "Der Eintrag ist nicht mehr OBSERVED oder LEARNED. "
            "Bitte Learn Genre neu laden."
        )

    return entry


def _require_observed(entry: object) -> dict[str, Any]:
    if not isinstance(entry, dict):
        raise LearnGenreActionError(
            "Der Artist-Eintrag ist kein JSON-Objekt."
        )

    confidence = str(entry.get("confidence", "")).upper()

    if confidence != "OBSERVED":
        raise LearnGenreActionError(
            "Der Eintrag ist nicht mehr OBSERVED. "
            "Eine Hochstufung ist nur für OBSERVED möglich."
        )

    return entry


def _require_deletable(entry: object) -> None:
    """Löschen ist auch bei CONFIRMED erlaubt; ändern lässt sich so ein Eintrag weiterhin nicht."""
    if isinstance(entry, dict) and str(entry.get("confidence", "")).upper() == "CONFIRMED":
        return
    _require_editable(entry)


def update_learned_genres(
    mapping_dir: Path,
    artist: object,
    primary: object,
    secondary: object,
    expected_etag: object,
    updated_by: str = "control_center",
) -> dict[str, Any]:
    """Setzt einen manuellen Genre-Override, ohne Beobachtungen zu verändern."""

    primary_value, secondary_values = _validate_genres(
        primary,
        secondary,
    )
    updated_by = _validate_text(updated_by, "updated_by")

    path = Path(mapping_dir) / "auto_learned_genre.json"

    # Derselbe prozessübergreifende Lock wie im AutoLearnManager.
    with _LOCK, cross_process_lock(path):
        path, payload, artist_map = _prepare_write(
            mapping_dir,
            expected_etag,
        )

        key = _find_artist_key(artist_map, artist)
        entry = _require_editable(artist_map[key])

        old_override = entry.get("manual_genre_override")

        if (
            isinstance(old_override, dict)
            and old_override.get("primary") == primary_value
            and old_override.get("secondary") == secondary_values
            and entry.get("primary") == primary_value
            and entry.get("secondary") == secondary_values
        ):
            return {
                "changed": False,
                "artist": key,
                "message": "Genres sind bereits identisch gespeichert.",
                "etag": get_learn_genre_etag(mapping_dir),
            }

        now = datetime.now().astimezone().isoformat(
            timespec="seconds"
        )

        entry["primary"] = primary_value
        entry["secondary"] = secondary_values
        entry["manual_genre_override"] = {
            "primary": primary_value,
            "secondary": secondary_values,
            "updated_at": now,
            "updated_by": updated_by,
        }

        backup_name = _backup(path)
        _atomic_write(path, payload)

        return {
            "changed": True,
            "artist": key,
            "message": "Genre-Override gespeichert.",
            "backup": backup_name,
            "etag": get_learn_genre_etag(mapping_dir),
        }


def promote_observed_to_learned(
    mapping_dir: Path,
    artist: object,
    expected_etag: object,
    updated_by: str = "control_center",
) -> dict[str, Any]:
    """Hebt OBSERVED manuell auf LEARNED, ohne Beobachtungen zu erfinden."""

    updated_by = _validate_text(updated_by, "updated_by")
    path = Path(mapping_dir) / "auto_learned_genre.json"

    # Derselbe prozessübergreifende Lock wie im AutoLearnManager.
    with _LOCK, cross_process_lock(path):
        path, payload, artist_map = _prepare_write(
            mapping_dir,
            expected_etag,
        )

        key = _find_artist_key(artist_map, artist)
        entry = _require_observed(artist_map[key])

        observations_before = entry.get("observations")
        log_before = entry.get("observation_log")
        counts_before = entry.get("genre_counts")

        now = datetime.now().astimezone().isoformat(
            timespec="seconds"
        )

        entry["manual_confidence_floor"] = "LEARNED"
        entry["confidence"] = "LEARNED"
        entry["manual_confidence"] = {
            "floor": "LEARNED",
            "updated_at": now,
            "updated_by": updated_by,
        }

        # Promotion darf keine Beobachtungen oder Genre-Zählungen erzeugen.
        if entry.get("observations") != observations_before:
            raise LearnGenreActionError(
                "Interner Fehler: Beobachtungszahl wurde verändert."
            )

        if entry.get("observation_log") != log_before:
            raise LearnGenreActionError(
                "Interner Fehler: Beobachtungshistorie wurde verändert."
            )

        if entry.get("genre_counts") != counts_before:
            raise LearnGenreActionError(
                "Interner Fehler: Genre-Zählungen wurden verändert."
            )

        backup_name = _backup(path)
        _atomic_write(path, payload)

        return {
            "changed": True,
            "artist": key,
            "message": "OBSERVED wurde manuell auf LEARNED hochgestuft.",
            "backup": backup_name,
            "etag": get_learn_genre_etag(mapping_dir),
        }



def _validate_reason(value: object) -> str:
    if not isinstance(value, str):
        raise LearnGenreActionError("Begründung muss Text sein.")
    # Zeilenumbrüche aus dem Eingabefeld sind erlaubt und werden zu Leerzeichen.
    text = " ".join(value.split())
    if not text or len(text) > MAX_REASON_LENGTH or _CONTROL_CHARS.search(text):
        raise LearnGenreActionError(
            f"Eine Begründung mit höchstens {MAX_REASON_LENGTH} Zeichen ist erforderlich."
        )
    return text


def delete_learned_genre(
    mapping_dir: Path,
    artist: object,
    expected_etag: object,
    reason: object,
) -> dict[str, Any]:
    """Entfernt einen OBSERVED-/LEARNED-/CONFIRMED-Eintrag samt Beobachtungen aus
    auto_learned_genre.json.

    Anders als eine Bestätigung in der Whitelist ist das eine echte Löschung.
    artist_genre.yaml wird nicht berührt. Ohne manuelles Mapping beginnt die
    Pipeline beim nächsten Download wieder bei OBSERVED.
    """
    reason_value = _validate_reason(reason)
    path = Path(mapping_dir) / "auto_learned_genre.json"

    with _LOCK, cross_process_lock(path):
        path, payload, artist_map = _prepare_write(mapping_dir, expected_etag)

        key = _find_artist_key(artist_map, artist)
        _require_deletable(artist_map[key])

        del artist_map[key]

        backup_name = _backup(path)
        _atomic_write(path, payload)

        return {
            "changed": True,
            "artist": key,
            "reason": reason_value,
            "message": "Auto-Learn-Eintrag gelöscht.",
            "backup": backup_name,
            "etag": get_learn_genre_etag(mapping_dir),
        }


class ArtistAlreadyExistsError(LearnGenreActionError):
    """Der Artist existiert bereits in artist_genre.yaml."""


def transfer_learn_genre_to_artist_mapping(
    mapping_dir: Path,
    artist: object,
    expected_etag: object,
) -> dict[str, Any]:
    """Übernimmt OBSERVED/LEARNED nach artist_genre.yaml.

    Create-only: Bestehende Artists werden niemals geändert.
    auto_learned_genre.json wird ausschließlich gelesen.

    Lock-Reihenfolge:
      1. Learn-Genre-Prozesslock und Dateilock
      2. Artist-Mapping-Prozesslock und Dateilock

    Andere bestehende Writer sperren jeweils nur eine der beiden Dateien.
    """
    import yaml

    from services.library_repair import genre as genre_domain

    artist_name = genre_domain._validate_artist_name(artist)
    mapping_dir = Path(mapping_dir)

    source_path = mapping_dir / "auto_learned_genre.json"
    target_path = mapping_dir / "artist_genre.yaml"

    with _LOCK, cross_process_lock(source_path):
        _, _, artist_map = _prepare_write(mapping_dir, expected_etag)

        source_key = _find_artist_key(artist_map, artist_name)
        source_entry = _require_editable(artist_map[source_key])

        confidence = str(
            source_entry.get("confidence", "")
        ).upper()

        primary, secondary = _validate_genres(
            source_entry.get("primary"),
            source_entry.get("secondary", []),
        )

        # Check und Write des Ziel-Mappings bleiben unter demselben Lock.
        with (
            genre_domain._MAPPING_WRITE_LOCK,
            cross_process_lock(target_path),
        ):
            if not target_path.is_file():
                raise LearnGenreActionError(
                    "artist_genre.yaml wurde nicht gefunden."
                )

            try:
                document = yaml.safe_load(
                    target_path.read_text(encoding="utf-8")
                )
            except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
                raise LearnGenreActionError(
                    f"artist_genre.yaml ist nicht lesbar: {exc}"
                ) from exc

            if not isinstance(document, dict):
                raise LearnGenreActionError(
                    "artist_genre.yaml besitzt keine gültige YAML-Struktur."
                )

            target_map = document.get("ARTIST_GENRE_MAP")
            if not isinstance(target_map, dict):
                raise LearnGenreActionError(
                    "ARTIST_GENRE_MAP fehlt oder ist kein YAML-Objekt."
                )

            # Case-insensitiver Check direkt vor dem Schreiben.
            existing_key = genre_domain._find_mapping_key(
                target_map, artist_name
            )
            if existing_key is not None:
                raise ArtistAlreadyExistsError(
                    f"{artist_name} existiert bereits als "
                    f"{existing_key!r} in artist_genre.yaml."
                )

            target_key = artist_name.lower()
            if target_key in target_map:
                # Zusätzliche Absicherung gegen ungewöhnliche Mapping-Keys.
                raise ArtistAlreadyExistsError(
                    f"{artist_name} existiert bereits in artist_genre.yaml."
                )

            new_entry = {
                "primary": primary,
                "secondary": secondary,
                "description": (
                    f"Übernommen aus Learn Genre ({confidence})"
                ),
            }

            # Backup muss erfolgreich sein, bevor die Zieldatei geschrieben wird.
            try:
                genre_domain.snapshot_mapping_file(
                    mapping_dir / "backups",
                    "artist-genre",
                    target_path,
                )
            except OSError as exc:
                raise LearnGenreActionError(
                    f"Backup vor der Übernahme fehlgeschlagen: {exc}"
                ) from exc

            target_map[target_key] = new_entry
            document["ARTIST_GENRE_MAP"] = target_map

            try:
                genre_domain.atomic_write_text(
                    target_path,
                    yaml.safe_dump(
                        document,
                        allow_unicode=True,
                        sort_keys=False,
                    ),
                )
            except OSError as exc:
                raise LearnGenreActionError(
                    f"artist_genre.yaml konnte nicht sicher gespeichert "
                    f"werden: {exc}"
                ) from exc

    return {
        "changed": True,
        "artist": target_key,
        "primary": primary,
        "secondary": secondary,
        "confidence": confidence,
        "message": f"{artist_name} wurde in Artist-Genres übernommen.",
    }
