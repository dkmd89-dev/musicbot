"""Kontrollierte Schreibaktionen für die Mapping-Konsistenzprüfung.

Die Analyse bleibt read-only. Dieses Modul verwaltet ausschließlich
Bestätigungen in consistency_whitelist.json.
"""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import tempfile
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from services.mapping_check_consistency import CHECK_LABELS, analyze


_LOCK = threading.RLock()


@contextmanager
def _process_lock(whitelist_path: Path) -> Iterator[None]:
    """Sperrt Whitelist-Schreibzugriffe auch zwischen mehreren Prozessen."""
    whitelist_path = Path(whitelist_path)
    whitelist_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = whitelist_path.with_name(
        f".{whitelist_path.name}.lock"
    )

    with lock_path.open("a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


class WhitelistActionError(ValueError):
    """Validierungs- oder Datenfehler bei einer Whitelist-Aktion."""


def _load(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"confirmed": []}

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WhitelistActionError(
            f"Whitelist kann nicht gelesen werden: {exc}"
        ) from exc

    if not isinstance(data, dict):
        raise WhitelistActionError("Whitelist muss ein JSON-Objekt sein.")

    entries = data.get("confirmed", [])
    if not isinstance(entries, list):
        raise WhitelistActionError(
            "Whitelist-Feld 'confirmed' muss eine Liste sein."
        )

    if any(not isinstance(item, dict) for item in entries):
        raise WhitelistActionError(
            "Whitelist enthält ungültige Einträge."
        )

    return data


def _validate_identity(check: object, key: object) -> tuple[str, str]:
    if not isinstance(check, str) or check not in CHECK_LABELS:
        raise WhitelistActionError("Unbekannter Prüftyp.")

    if not isinstance(key, str) or not key.strip() or len(key) > 500:
        raise WhitelistActionError("Ungültiger Befundschlüssel.")

    return check, key


def _backup(path: Path) -> str | None:
    if not path.is_file():
        return None

    backup_dir = path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup_path = backup_dir / f"consistency_whitelist-{stamp}.json"
    shutil.copy2(path, backup_path)
    return str(backup_path.name)


def _atomic_write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"

    old_mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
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


def add_confirmation(
    mapping_dir: Path,
    whitelist_path: Path,
    check: object,
    key: object,
) -> dict[str, Any]:
    check, key = _validate_identity(check, key)
    mapping_dir = Path(mapping_dir)
    whitelist_path = Path(whitelist_path)

    with _LOCK, _process_lock(whitelist_path):
        data = _load(whitelist_path)
        entries = data["confirmed"]

        if any(
            item.get("check") == check and item.get("key") == key
            for item in entries
        ):
            return {
                "changed": False,
                "check": check,
                "key": key,
                "message": "Befund ist bereits bestätigt.",
                "count": len(entries),
            }

        # Nur Befunde bestätigen, die die aktuelle Analyse tatsächlich liefert.
        analysis = analyze(mapping_dir, whitelist_path)
        if not any(
            item.check == check and item.key == key
            for item in analysis.findings
        ):
            raise WhitelistActionError(
                "Der Befund ist in der aktuellen Analyse nicht mehr vorhanden. "
                "Bitte die Prüfung aktualisieren."
            )

        data["confirmed"].append(
            {
                "check": check,
                "key": key,
                "at": datetime.now().isoformat(timespec="seconds"),
            }
        )

        backup_name = _backup(whitelist_path)
        _atomic_write(whitelist_path, data)

        return {
            "changed": True,
            "check": check,
            "key": key,
            "message": "Befund als korrekt bestätigt.",
            "count": len(data["confirmed"]),
            "backup": backup_name,
        }


def remove_confirmation(
    whitelist_path: Path,
    check: object,
    key: object,
) -> dict[str, Any]:
    check, key = _validate_identity(check, key)
    whitelist_path = Path(whitelist_path)

    with _LOCK, _process_lock(whitelist_path):
        data = _load(whitelist_path)
        entries = data["confirmed"]
        remaining = [
            item for item in entries
            if not (item.get("check") == check and item.get("key") == key)
        ]

        if len(remaining) == len(entries):
            return {
                "changed": False,
                "check": check,
                "key": key,
                "message": "Keine passende Bestätigung vorhanden.",
                "count": len(entries),
            }

        data["confirmed"] = remaining
        backup_name = _backup(whitelist_path)
        _atomic_write(whitelist_path, data)

        return {
            "changed": True,
            "check": check,
            "key": key,
            "message": "Bestätigung zurückgenommen.",
            "count": len(remaining),
            "backup": backup_name,
        }
