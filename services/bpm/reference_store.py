# services/bpm/reference_store.py
# -*- coding: utf-8 -*-
"""
Speicher fuer externe BPM-Referenzen und Zuordnungsentscheidungen.

Eigene Datei (data/bpm_reference.json), getrennt von Scan, Analyse-Cache und
Journal. Hier wird nie in die Musikbibliothek geschrieben und nie ein tmpo-Wert
veraendert. Schreibzugriffe laufen atomar (Temp-Datei + replace) unter einem
Prozess-Lock; ein abgebrochener Import hinterlaesst deshalb nichts Halbes, und
ein erneuter Import desselben Inhalts ist wirkungslos (Wiederaufnahme).

Aufbau:
  entries[ref_id]   Referenzwert samt Quelle, Import-ID und Abrufdatum
  decisions[track]  bestaetigter Treffer, abgelehnte Treffer, Zuordnungsqualitaet
  imports[]         Protokoll jedes Imports (Datei, SHA-256, Zaehler)
"""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from services.bpm import reference_text as rt
from services.library_repair.run_tracking import data_dir, write_json_atomic

STORE_FILENAME = "bpm_reference.json"
STORE_VERSION = 1
MAX_HISTORY_PER_ENTRY = 10

POLICY_SKIP = "skip"
POLICY_REPLACE = "replace"

ACTION_CONFIRM = "confirm"
ACTION_REJECT = "reject"
ACTION_CLEAR = "clear"

LOCK = threading.RLock()


class ReferenceStoreError(Exception):
    """Fachlicher Fehler (unbekannter Eintrag, ungueltige Aktion)."""


def store_path() -> Path:
    return data_dir() / STORE_FILENAME


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def empty_store() -> dict:
    return {"version": STORE_VERSION, "entries": {}, "decisions": {}, "imports": []}


def load_store(path: Optional[Path] = None) -> dict:
    try:
        data = json.loads(Path(path or store_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty_store()
    if not isinstance(data, dict) or data.get("version") != STORE_VERSION:
        return empty_store()
    out = empty_store()
    for key in ("entries", "decisions"):
        if isinstance(data.get(key), dict):
            out[key] = data[key]
    if isinstance(data.get("imports"), list):
        out["imports"] = data["imports"]
    return out


def save_store(store: dict, path: Optional[Path] = None) -> None:
    write_json_atomic(Path(path or store_path()), store)


def public_entry(entry: dict) -> dict:
    """Eintrag ohne interne Vergleichsfelder (Praefix _)."""
    return {k: v for k, v in entry.items() if not k.startswith("_")}


def entry_key(entry: dict) -> str:
    """Identitaet eines Referenzeintrags: ISRC, sonst Artist+Basistitel+Version+Release."""
    if entry.get("isrc"):
        return "isrc:" + entry["isrc"]
    artists = ",".join(sorted(rt.artist_set(entry.get("artist"))))
    return "|".join((
        "txt", artists, entry.get("_base_title") or rt.title_key(entry.get("title"), entry.get("version"))[0],
        entry.get("_version_norm") if entry.get("_version_norm") is not None
        else rt.title_key(entry.get("title"), entry.get("version"))[1],
        rt.norm_text(entry.get("release")),
    ))


def ref_id_for(entry: dict) -> str:
    return hashlib.sha1(entry_key(entry).encode("utf-8")).hexdigest()[:16]


def content_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ── Import ───────────────────────────────────────────────────────────────


def plan_import(store: dict, parsed) -> dict:
    """Bewertet die gueltigen Zeilen gegen Datei und Bestand (aendert nichts).

    Je Zeile genau ein Ergebnis: new, already_present (gleicher Wert),
    conflict_existing (anderer BPM-Wert als im Bestand), duplicate_in_file
    (gleiche Zeile mit gleichem Wert) oder conflict_in_file (gleiche Zeile mit
    abweichendem Wert; beide Zeilen werden nicht importiert)."""
    seen: dict = {}
    for row in parsed.valid_rows:
        seen.setdefault(ref_id_for(row.entry), []).append(row)
    items = []
    for ref_id, rows in seen.items():
        values = {r.entry["bpm"] for r in rows}
        existing = store["entries"].get(ref_id)
        if len(values) > 1:
            for r in rows:
                items.append({"line": r.line, "ref_id": ref_id, "result": "conflict_in_file",
                              "entry": r.entry, "other_bpm": sorted(values - {r.entry["bpm"]})[0]})
            continue
        first, dups = rows[0], rows[1:]
        for r in dups:
            items.append({"line": r.line, "ref_id": ref_id, "result": "duplicate_in_file", "entry": r.entry})
        if existing is None:
            items.append({"line": first.line, "ref_id": ref_id, "result": "new", "entry": first.entry})
        elif float(existing.get("bpm")) == float(first.entry["bpm"]):
            items.append({"line": first.line, "ref_id": ref_id, "result": "already_present", "entry": first.entry})
        else:
            items.append({"line": first.line, "ref_id": ref_id, "result": "conflict_existing",
                          "entry": first.entry, "existing_bpm": existing.get("bpm")})
    items.sort(key=lambda i: i["line"])
    counts: dict = {}
    for i in items:
        counts[i["result"]] = counts.get(i["result"], 0) + 1
    return {"items": items, "counts": counts}


def commit_import(
    plan: dict, *, filename: str, sha256: str, policy: str, imported_by: str,
    invalid_count: int = 0, path: Optional[Path] = None,
) -> dict:
    """Uebernimmt `new` (und bei policy=replace die Konflikte mit dem Bestand).

    Ohne Replace wird nie ein vorhandener Wert veraendert. Ersetzte Werte bleiben
    als Verlauf am Eintrag erhalten. Schlaegt das Speichern fehl, bleibt der
    Bestand unveraendert und der Import kann wiederholt werden."""
    if policy not in (POLICY_SKIP, POLICY_REPLACE):
        raise ReferenceStoreError("Unbekannte Konfliktregel.")
    stamp = _now()
    import_id = uuid.uuid4().hex[:12]
    with LOCK:
        store = load_store(path)
        added = replaced = skipped_conflicts = 0
        for item in plan["items"]:
            if item["result"] == "new":
                store["entries"][item["ref_id"]] = {
                    **item["entry"], "ref_id": item["ref_id"], "imported_at": stamp, "import_id": import_id,
                    "history": [],
                }
                added += 1
            elif item["result"] == "conflict_existing":
                if policy != POLICY_REPLACE:
                    skipped_conflicts += 1
                    continue
                old = store["entries"].get(item["ref_id"])
                if old is None:
                    continue
                hist = ([{"bpm": old.get("bpm"), "imported_at": old.get("imported_at"),
                          "import_id": old.get("import_id")}] + list(old.get("history") or []))
                store["entries"][item["ref_id"]] = {
                    **item["entry"], "ref_id": item["ref_id"], "imported_at": stamp, "import_id": import_id,
                    "history": hist[:MAX_HISTORY_PER_ENTRY],
                }
                replaced += 1
        counts = plan["counts"]
        record = {
            "import_id": import_id, "filename": rt.clean(filename, 200) or "unbenannt.csv",
            "sha256": sha256, "imported_at": stamp, "imported_by": imported_by, "policy": policy,
            "added": added, "replaced": replaced, "skipped_conflicts": skipped_conflicts,
            "already_present": counts.get("already_present", 0),
            "duplicates_in_file": counts.get("duplicate_in_file", 0),
            "conflicts_in_file": counts.get("conflict_in_file", 0),
            "invalid": invalid_count,
        }
        store["imports"] = (store["imports"] + [record])[-100:]
        save_store(store, path)
    return record


# ── Zuordnungsentscheidungen ─────────────────────────────────────────────


def apply_decision(
    track_id: str, action: str, ref_id: Optional[str], *, quality: Optional[str],
    decided_by: str, path: Optional[Path] = None,
) -> dict:
    """Bestaetigen, Ablehnen oder Zuruecknehmen einer Zuordnung (nur im Referenzspeicher)."""
    if action not in (ACTION_CONFIRM, ACTION_REJECT, ACTION_CLEAR):
        raise ReferenceStoreError("Unbekannte Aktion.")
    with LOCK:
        store = load_store(path)
        if action != ACTION_CLEAR:
            if not ref_id or ref_id not in store["entries"]:
                raise ReferenceStoreError("Referenzeintrag nicht gefunden.")
        dec = store["decisions"].get(track_id) or {"confirmed": None, "rejected": []}
        if action == ACTION_CONFIRM:
            dec["confirmed"] = ref_id
            dec["rejected"] = [r for r in dec["rejected"] if r != ref_id]
            dec["quality"] = quality or "MANUAL"
        elif action == ACTION_REJECT:
            if ref_id not in dec["rejected"]:
                dec["rejected"].append(ref_id)
            if dec.get("confirmed") == ref_id:
                dec["confirmed"] = None
                dec["quality"] = None
        else:
            dec = None
        if dec is None or (not dec["confirmed"] and not dec["rejected"]):
            store["decisions"].pop(track_id, None)
            out = {"confirmed": None, "rejected": []}
        else:
            dec.update(decided_at=_now(), decided_by=decided_by)
            store["decisions"][track_id] = dec
            out = dec
        save_store(store, path)
    return out


def confirm_many(items: list, *, decided_by: str, path: Optional[Path] = None) -> int:
    """Bestaetigt mehrere Zuordnungen in einem einzigen atomaren Schreibvorgang.

    `items` sind Tupel (track_id, ref_id, quality). Alle Eintraege muessen im Speicher
    existieren, sonst wird nichts geschrieben. Gibt die Anzahl bestaetigter Zuordnungen zurueck.
    """
    if not items:
        return 0
    with LOCK:
        store = load_store(path)
        now = _now()
        for track_id, ref_id, quality in items:
            if ref_id not in store["entries"]:
                raise ReferenceStoreError("Referenzeintrag nicht gefunden.")
            dec = store["decisions"].get(track_id) or {"confirmed": None, "rejected": []}
            dec["confirmed"] = ref_id
            dec["rejected"] = [r for r in dec["rejected"] if r != ref_id]
            dec["quality"] = quality or "MANUAL"
            dec.update(decided_at=now, decided_by=decided_by)
            store["decisions"][track_id] = dec
        save_store(store, path)
    return len(items)
