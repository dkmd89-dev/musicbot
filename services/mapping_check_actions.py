"""Kontrollierte Schreibaktionen für die Mapping-Konsistenzprüfung.

Die Analyse bleibt read-only. Dieses Modul verwaltet ausschließlich
Bestätigungen in consistency_whitelist.json. Control Center und die beiden
Kommandozeilen-Prüfungen (scripts/check_*_consistency.py) teilen sich diese Datei.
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
from typing import Any, Collection, Iterable, Iterator

from services.mapping_check_consistency import CHECK_LABELS, analyze


_LOCK = threading.RLock()

# Befunde der Genre-Analyse teilen sich die Whitelist mit der Konsistenzpruefung.
GENRE_ANALYSIS_CHECKS = {
    "genre_analysis_conflict": "Genre-Analyse — Konflikt",
    "genre_analysis_duplicate": "Genre-Analyse — Schreibvariante",
    "genre_analysis_alias": "Genre-Analyse — Alias-Kandidat",
    "genre_analysis_subgenre": "Genre-Analyse — Subgenre-Kandidat",
    "genre_analysis_unmapped": "Genre-Analyse — ohne Zuordnung",
    "genre_analysis_unused": "Genre-Analyse — ungenutzt",
}
DECISION_REASONS = ("rejected", "ignored", "deferred")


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
    if not isinstance(check, str) or not (check in CHECK_LABELS or check in GENRE_ANALYSIS_CHECKS):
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
    *,
    reason: str | None = None,
) -> dict[str, Any]:
    """Vermerkt einen bestehenden Befund: bestätigt, oder mit `reason` zurückgestellt bzw. ignoriert."""
    check, key = _validate_identity(check, key)
    if reason is not None and reason not in DECISION_REASONS:
        raise WhitelistActionError("Unbekannte Begründung.")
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
                **({"reason": reason} if reason else {}),
                "at": datetime.now().isoformat(timespec="seconds"),
            }
        )

        backup_name = _backup(whitelist_path)
        _atomic_write(whitelist_path, data)

        return {
            "changed": True,
            "check": check,
            "key": key,
            "message": "Entscheidung gespeichert." if reason else "Befund als korrekt bestätigt.",
            "count": len(data["confirmed"]),
            "backup": backup_name,
        }


def read_confirmations(whitelist_path: Path) -> list[dict[str, Any]]:
    """Alle Einträge der Whitelist; eine beschädigte Datei ist ein Fehler, keine leere Liste."""
    return _load(Path(whitelist_path)).get("confirmed", [])


def add_known_confirmations(whitelist_path: Path, entries: Iterable[dict[str, Any]]) -> int:
    """Trägt bereits geprüfte Bestätigungen in einem Schreibvorgang ein und liefert die Zahl der neuen.

    Für die Kommandozeilen-Prüfungen: Sie haben den Befund selbst gerade ermittelt,
    deshalb entfällt der Abgleich mit `analyze()`.

    @example add_known_confirmations(path, [{"check": "genre_alias_target", "key": "neo pop"}])
    """
    whitelist_path = Path(whitelist_path)
    with _LOCK, _process_lock(whitelist_path):
        data = _load(whitelist_path)
        stored = data.setdefault("confirmed", [])
        known = {(e.get("check"), e.get("key")) for e in stored}
        added = 0
        for entry in entries:
            identity = (entry["check"], entry["key"])
            if identity in known:
                continue
            known.add(identity)
            stored.append({"at": datetime.now().isoformat(timespec="seconds"), **entry})
            added += 1
        if added:
            _backup(whitelist_path)
            _atomic_write(whitelist_path, data)
        return added


def clear_confirmations(whitelist_path: Path, checks: Collection[str]) -> int:
    """Entfernt nur die Bestätigungen der genannten Prüftypen und liefert ihre Zahl."""
    whitelist_path = Path(whitelist_path)
    with _LOCK, _process_lock(whitelist_path):
        data = _load(whitelist_path)
        stored = data.get("confirmed", [])
        remaining = [e for e in stored if e.get("check") not in checks]
        if len(remaining) != len(stored):
            _backup(whitelist_path)
            _atomic_write(whitelist_path, {**data, "confirmed": remaining})
        return len(stored) - len(remaining)


def set_decision(
    whitelist_path: Path,
    check: object,
    key: object,
    reason: object,
) -> dict[str, Any]:
    """Haelt fest, warum ein Befund der Genre-Analyse nicht mehr offen ist.

    Ob der Befund aktuell besteht, prueft der Aufrufer: dafuer braucht es den
    Navidrome-Stand, den die Konsistenzpruefung nicht kennt.
    """
    check, key = _validate_identity(check, key)
    if check not in GENRE_ANALYSIS_CHECKS:
        raise WhitelistActionError("Unbekannter Prüftyp.")
    if reason not in DECISION_REASONS:
        raise WhitelistActionError("Unbekannte Begründung.")
    whitelist_path = Path(whitelist_path)

    with _LOCK, _process_lock(whitelist_path):
        data = _load(whitelist_path)
        entries = data.setdefault("confirmed", [])
        same = [e for e in entries if e.get("check") == check and e.get("key") == key]
        if len(same) == 1 and same[0].get("reason") == reason:
            return {"changed": False, "check": check, "key": key, "message": "Bereits so vermerkt."}

        data["confirmed"] = [e for e in entries if e not in same] + [{
            "check": check,
            "key": key,
            "reason": reason,
            "at": datetime.now().isoformat(timespec="seconds"),
        }]
        _backup(whitelist_path)
        _atomic_write(whitelist_path, data)
        return {"changed": True, "check": check, "key": key, "message": "Entscheidung gespeichert."}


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
