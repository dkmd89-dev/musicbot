# services/genre_audit.py
# -*- coding: utf-8 -*-
"""Protokoll der Mapping-Änderungen im Control Center: wer hat wann was entschieden oder geschrieben.

Eine JSON-Zeile je Vorgang, nur angehängt und nie überschrieben. Ein zurückgenommener
Vorgang bleibt stehen; die Rücknahme ist ein eigener Eintrag, `reverted` entsteht beim Lesen.
Das Protokoll steuert nichts: Ein Fehler beim Schreiben bricht die bereits erfolgte Änderung
nicht ab, er landet im Log.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Collection, Dict, List, Sequence, Tuple

logger = logging.getLogger(__name__)

AUDIT_FILENAME = "genre_audit.jsonl"
AREA_ANALYSIS = "genre-analysis"
# Bereiche, die das Protokoll der Genre-Analyse zeigt: ihre Entscheidungen und die Mappings,
# aus denen sie ihre Befunde bildet. Andere Bereiche erscheinen nur im gemeinsamen Protokoll.
GENRE_ANALYSIS_AREAS = frozenset({AREA_ANALYSIS, "genre-aliases", "genre-hierarchy", "genre-filters"})
DECISIONS = frozenset({"rejected", "ignored", "deferred"})
MAX_REASON_LENGTH = 1000
_MAX_LISTED = 20

_lock = threading.Lock()


def audit_path(data_dir: Path) -> Path:
    return Path(data_dir) / AUDIT_FILENAME


def finding_ref(check: str, key: str) -> str:
    """Verbindet eine Entscheidung mit ihrer Rücknahme."""
    return f"{check}:{key}"


def describe_changes(added: Sequence[str] = (), removed: Sequence[str] = (), changed: Sequence[str] = ()) -> str:
    """Lesbare Kurzfassung eines Diffs; lange Listen werden mit Anzahl gekürzt.

    @example describe_changes(["Synthpop"], [], [])  # "Neu: Synthpop"
    """
    parts = []
    for label, items in (("Neu", added), ("Entfernt", removed), ("Geändert", changed)):
        if items:
            more = f" (+{len(items) - _MAX_LISTED} weitere)" if len(items) > _MAX_LISTED else ""
            parts.append(f"{label}: {', '.join(map(str, items[:_MAX_LISTED]))}{more}")
    return " · ".join(parts)


def _append(path: Path, line: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        size = os.fstat(fd).st_size
        # Eine beim Absturz abgeschnittene Zeile darf den neuen Eintrag nicht mitreißen.
        if size and os.pread(fd, 1, size - 1) != b"\n":
            line = "\n" + line
        os.write(fd, (line + "\n").encode("utf-8"))
    finally:
        os.close(fd)


def record(
    path: Path, *, user_id: int, role: str, area: str, action: str,
    genre: str = "", detail: str = "", reason: str = "", ref: str = "",
) -> bool:
    """Hängt einen Vorgang an. False, wenn das nicht gelang; die Änderung selbst gilt trotzdem."""
    entry = {
        "id": uuid.uuid4().hex, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "user_id": user_id, "role": role, "area": area, "action": action,
        "genre": genre, "detail": detail, "reason": reason, "ref": ref,
    }
    try:
        with _lock:
            _append(Path(path), json.dumps(entry, ensure_ascii=False))
        return True
    except OSError as exc:
        logger.error("Genre-Protokoll nicht schreibbar: area=%s action=%s user_id=%s: %s", area, action, user_id, exc)
        return False


def _read_all(path: Path) -> List[Dict[str, Any]]:
    entries = []
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict) and entry.get("ts") and entry.get("action"):
                    entries.append(entry)
    except FileNotFoundError:
        pass
    return entries


def read_entries(path: Path, limit: int, areas: Collection[str] = ()) -> Tuple[List[Dict[str, Any]], int]:
    """Neueste Vorgänge zuerst und die Gesamtzahl. Unlesbare Zeilen werden übersprungen.

    `areas` beschränkt Einträge und Gesamtzahl auf diese Bereiche; leer bedeutet alle.

    `reverted` gilt für die Entscheidung, die durch „wieder geöffnet“ aufgehoben wurde.
    """
    entries = _read_all(Path(path))
    if areas:
        entries = [entry for entry in entries if entry.get("area") in areas]
    reopened = set()
    result = []
    for entry in reversed(entries):
        ref = entry.get("ref")
        reverted = False
        if ref and entry["action"] == "reopened":
            reopened.add(ref)
        elif ref in reopened and entry["action"] in DECISIONS:
            reopened.discard(ref)
            reverted = True
        result.append({**entry, "reverted": reverted})
    return result[:limit], len(entries)
