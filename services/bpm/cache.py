# services/bpm/cache.py
# -*- coding: utf-8 -*-
"""
Analyse-Cache (JSON, atomar geschrieben). Speichert nur ROHWERTE der Engine;
die Bewertung (OK/unsicher/Half-Double) berechnet bpm_repairs.classify_analysis()
beim Lesen neu, damit angepasste Schwellwerte ohne Neuanalyse wirken.

Dateiidentitaet: ein Eintrag gilt nur, wenn Groesse, mtime_ns, Engine-Kennung
und Analyse-Revision zur Datei passen UND ein erfolgreicher Eintrag seinen
SHA-256 mitbringt. Groesse/mtime sind der guenstige Schnellcheck (Vorschau);
wo ein Ergebnis weiterverwendet oder freigegeben wird, wird zusaetzlich der
Inhalt per SHA-256 geprueft (entry_hash_matches bzw. der sha256-Parameter).
Ein Eintrag ohne Hash kann nie als aktuell gelten.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from services.library_repair.run_tracking import write_json_atomic

CACHE_VERSION = 1


def load_cache(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("version") != CACHE_VERSION:
        return {}
    entries = data.get("entries")
    return entries if isinstance(entries, dict) else {}


def save_cache(path: Path, entries: dict) -> None:
    write_json_atomic(Path(path), {"version": CACHE_VERSION, "entries": entries})


def entry_is_current(
    entry: dict, *, size: int, mtime_ns: int, engine_id: str, revision: int, sha256: str | None = None
) -> bool:
    """Schnellcheck der Identitaet. Mit `sha256` (Hash der Datei, vom Aufrufer
    berechnet) wird zusaetzlich der Inhalt verglichen."""
    if not (
        entry.get("size") == size
        and entry.get("mtime_ns") == mtime_ns
        and entry.get("engine") == engine_id
        and entry.get("revision") == revision
    ):
        return False
    if entry.get("ok") and not entry.get("sha256"):
        return False
    return sha256 is None or entry.get("sha256") == sha256


def _file_sha256(path: Path) -> str | None:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def entry_hash_matches(entry: dict, path: Path) -> bool:
    expected = entry.get("sha256")
    if not expected:
        return False
    return _file_sha256(path) == expected


def refreshed_after_write(entry: dict | None, path: Path, *, analysed_sha256: str) -> dict | None:
    """Cache-Eintrag nach einem erfolgreichen tmpo-Schreiben auf die neue Datei umgestellt.

    Das Schreiben aendert Groesse, mtime und Hash der Datei, nicht aber den
    Audiostrom (der Executor prueft die Audio-Essence vor und nach dem
    Schreiben). Die Analyse bleibt deshalb gueltig - aber nur, wenn der
    Eintrag genau die Datei beschreibt, die geschrieben wurde. Sonst (kein
    erfolgreicher Eintrag, anderer Hash, Datei nicht lesbar) gibt es None und
    der Eintrag bleibt unveraendert veraltet."""
    if not entry or not entry.get("ok") or entry.get("sha256") != analysed_sha256:
        return None
    digest = _file_sha256(path)
    try:
        st = Path(path).stat()
    except OSError:
        return None
    if digest is None:
        return None
    return {**entry, "size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": digest}
