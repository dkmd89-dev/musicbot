# services/bpm/reference_service.py
# -*- coding: utf-8 -*-
"""
BPM Analyzer - Abgleich der offenen Tracks mit externen Referenzwerten.

Verknuepft Library-Scan, Analyse-Cache und Referenzspeicher. Dieser Service
liest Scan und Cache, schreibt ausschliesslich in den Referenzspeicher
(Zuordnungsentscheidungen, Import) und nie in die Musikbibliothek. Er ruft weder
den Executor noch bpm_repairs.plan_bpm_action auf: der Referenzwert ist eine
zusaetzliche Information und aendert weder Analyse-Status noch Schwellen.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from services.bpm import reference_compare as rcmp
from services.bpm import reference_matcher as rmatch
from services.bpm import reference_provider as rprov
from services.bpm import reference_store as rstore
from services.bpm import service as bsvc
from services.library_repair import bpm_repairs as bpm
from services.library_repair.run_tracking import data_dir

SECOND_METHOD_FILENAME = "bpm_consistency_result.json"
OPEN_STATES = (bpm.EXISTING_MISSING, bpm.EXISTING_INVALID)

F_MATCH = "match"
F_DEVIATION = "deviation"
F_HALF_DOUBLE = "half_double"
F_AMBIGUOUS = "ambiguous"
F_SUGGESTION = "suggestion"
F_NONE = "none"
F_NOT_COMPARABLE = "not_comparable"
FILTER_CLASSES = (F_MATCH, F_DEVIATION, F_HALF_DOUBLE, F_AMBIGUOUS, F_SUGGESTION, F_NONE, F_NOT_COMPARABLE)

_PUBLIC_FIELDS = ("artist", "title", "version", "remixers", "bpm", "label", "release", "release_date",
                  "isrc", "duration", "source", "source_name", "url", "imported_at")


class ReferenceLinkError(Exception):
    """Unbekannter Track bzw. Referenzeintrag oder ungueltige Aktion."""


def load_second_methods(path: Optional[Path] = None) -> dict:
    """Ergebnisse des unabhaengigen Konsistenztests (scripts/bpm_consistency_check.py),
    soweit vorhanden: rel -> {bpm, consistency}. Fehlt die Datei, gibt es keine Werte."""
    try:
        data = json.loads(Path(path or data_dir() / SECOND_METHOD_FILENAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: dict = {}
    for key in ("sample", "control"):
        for r in data.get(key, []) if isinstance(data, dict) else []:
            if isinstance(r, dict) and r.get("rel") and r.get("second") is not None:
                out[r["rel"]] = {"bpm": r["second"], "consistency": r.get("second_consistency")}
    return out


def _public(entry: dict) -> dict:
    return {k: entry.get(k) for k in _PUBLIC_FIELDS} | {"ref_id": entry.get("ref_id")}


def _cand_payload(cand: rmatch.Candidate, entries: dict) -> dict:
    return {"ref_id": cand.ref_id, "quality": cand.quality, "note": cand.note,
            "artist_match": cand.artist_match, **_public(entries[cand.ref_id])}


def _analysis_view(track: dict, cache_entry: Optional[dict], second: Optional[dict]) -> Optional[dict]:
    row = bsvc.build_row(track, cache_entry)
    a = row["analysis"]
    if a is None:
        return None
    return {"status": a["status"], "failed": a.get("failed", False), "essentia": a.get("raw_bpm"),
            "percival": a.get("secondary_bpm"), "confidence": a.get("confidence"),
            "candidates": list(a.get("candidates") or []),
            "second": (second or {}).get("bpm"), "second_consistency": (second or {}).get("consistency")}


def _track_input(track: dict, cache_entry: Optional[dict]) -> dict:
    duration = track.get("duration")
    if duration is None and cache_entry and cache_entry.get("ok"):
        duration = (cache_entry.get("raw") or {}).get("duration")
    return {"artist": track.get("artist"), "title": track.get("title"), "album": track.get("album"),
            "isrc": track.get("isrc"), "duration": duration}


def _filter_class(relation: str, status: str) -> str:
    if relation == rcmp.REL_MATCH:
        return F_MATCH
    if relation in (rcmp.REL_SMALL, rcmp.REL_OTHER):
        return F_DEVIATION
    if relation == rcmp.REL_HALF_DOUBLE:
        return F_HALF_DOUBLE
    if relation == rcmp.REL_AMBIGUOUS:
        return F_AMBIGUOUS
    if relation == rcmp.REL_NOT_COMPARABLE:
        return F_NOT_COMPARABLE
    return F_SUGGESTION if status == rmatch.S_SUGGESTION else F_NONE


WRITE_RELATIONS = (rcmp.REL_MATCH, rcmp.REL_SMALL)


def _writable_value(track: dict, cache_entry: Optional[dict], status: str, cmp_: dict,
                    ref: Optional[dict]) -> Optional[int]:
    """Die ganze BPM der bestaetigten Referenz, die ueber den Schreibpfad geschrieben werden darf, oder None.

    Voraussetzung: vom Benutzer bestaetigte Zuordnung, der Vergleich mit den eigenen Schaetzern ergibt
    Uebereinstimmung oder geringe Abweichung (bis 4 %) und der Track ist offen (BPM fehlt oder ungueltig).
    Halb-/Doppeltempo und sonstige Abweichungen sind ausgeschlossen. Ob die Datei tatsaechlich geschrieben
    werden darf, prueft der Executor unabhaengig davon erneut."""
    if ref is None or status != rmatch.S_CONFIRMED or cmp_.get("relation") not in WRITE_RELATIONS:
        return None
    if bsvc.build_row(track, cache_entry)["action"] not in (bpm.ACTION_SET, bpm.ACTION_REVIEW):
        return None
    value = int(float(ref["bpm"]) + 0.5)
    return value if bpm.BPM_MIN <= value <= bpm.BPM_MAX else None


def reference_write_checker():
    """Liefert `check(track, cache_entry) -> Optional[int]`: den erlaubten Referenzwert eines Tracks nach
    aktuellem Stand des Referenzspeichers, oder None. Der Speicher wird einmal geladen. Der Executor-Pfad
    nutzt das, um einen Schreibauftrag mit Herkunft `reference_match` unabhaengig vom Client zu pruefen."""
    store = rstore.load_store()
    entries = rprov.active_entries(store)
    index = rmatch.ReferenceIndex(entries)
    second_methods = load_second_methods()

    def check(track: dict, cache_entry: Optional[dict]) -> Optional[int]:
        if track.get("existing_state") not in OPEN_STATES:
            return None
        return _build_row(track, cache_entry, store, index, entries,
                          second_methods.get(track["rel"]))["reference_apply"]

    return check


def _build_row(track: dict, cache_entry: Optional[dict], store: dict, index: rmatch.ReferenceIndex,
               entries: dict, second: Optional[dict]) -> dict:
    dec = store["decisions"].get(track["id"]) or {}
    rejected = frozenset(r for r in (dec.get("rejected") or []) if r in entries)
    confirmed = dec.get("confirmed") if dec.get("confirmed") in entries else None

    if confirmed:
        status, quality = rmatch.S_CONFIRMED, dec.get("quality") or rmatch.Q_MANUAL
        cands = [rmatch.Candidate(confirmed, quality)]
    else:
        m = rmatch.match_track(_track_input(track, cache_entry), index, exclude=rejected)
        status, quality, cands = m.status, m.quality, m.candidates

    ref = entries[cands[0].ref_id] if status in (rmatch.S_CONFIRMED, rmatch.S_UNIQUE) else None
    analysis = _analysis_view(track, cache_entry, second)
    if status == rmatch.S_AMBIGUOUS:
        cmp_ = {"relation": rcmp.REL_AMBIGUOUS, "per_estimator": {}, "delta_bpm": None,
                "note": f"{len(cands)} mögliche Treffer. Bitte den passenden auswählen."}
    elif ref is None:
        cmp_ = {"relation": rcmp.REL_NO_REFERENCE, "per_estimator": {}, "delta_bpm": None, "note": ""}
    else:
        a = analysis or {}
        cmp_ = rcmp.compare(ref["bpm"], a.get("essentia"), a.get("percival"), a.get("second"))
        cmp_["supports_candidate"] = next(
            (c for c in (a.get("candidates") or []) if rcmp.pair_relation(ref["bpm"], c) == rcmp.REL_MATCH), None)
    apply_bpm = _writable_value(track, cache_entry, status, cmp_, ref)
    return {
        "track_id": track["id"], "rel": track["rel"], "artist": track.get("artist"), "title": track.get("title"),
        "album": track.get("album"), "existing_state": track["existing_state"], "analysis": analysis,
        "assignment": {
            "status": status, "quality": quality, "confirmed": status == rmatch.S_CONFIRMED,
            "rejected": len(rejected), "decided_at": dec.get("decided_at") if confirmed else None,
            "candidates": [_cand_payload(c, entries) for c in cands],
        },
        "reference": _public(ref) if ref else None,
        "comparison": cmp_,
        "filter_class": _filter_class(cmp_["relation"], status),
        "reference_apply": apply_bpm,
    }


def reference_row(track: dict, cache_entry: Optional[dict], store: dict, index: rmatch.ReferenceIndex,
                  entries: dict, second: Optional[dict] = None) -> dict:
    """Zuordnung und Vergleich eines einzelnen Tracks (lesend). Fuer andere Auswertungen, die dieselbe
    Regel wie der Referenz-Abgleich brauchen, ohne sie zu duplizieren; unabhaengig vom Track-Zustand."""
    return _build_row(track, cache_entry, store, index, entries, second)


def build_reference_view(scan: Optional[dict], cache: dict, store: dict, second_methods: Optional[dict] = None) -> dict:
    """Alle offenen Tracks (BPM fehlt oder ungueltig) mit Zuordnung und Vergleich."""
    groups = {c: 0 for c in FILTER_CLASSES}
    if scan is None:
        return {"scanned": False, "scan_id": None, "scan_has_isrc": False, "rows": [], "groups": groups,
                "open_tracks": 0}
    entries = rprov.active_entries(store)
    index = rmatch.ReferenceIndex(entries)
    second_methods = second_methods or {}
    rows = []
    for track in scan["tracks"]:
        if track["existing_state"] not in OPEN_STATES:
            continue
        row = _build_row(track, cache.get(track["rel"]), store, index, entries, second_methods.get(track["rel"]))
        groups[row["filter_class"]] += 1
        rows.append(row)
    return {"scanned": True, "scan_id": scan.get("scan_id"),
            "scan_has_isrc": any("isrc" in t for t in scan["tracks"][:1]),
            "rows": rows, "groups": groups, "open_tracks": len(rows)}


def build_reference_overview(scan: Optional[dict], cache: dict, store: dict, second_methods: Optional[dict] = None) -> dict:
    view = build_reference_view(scan, cache, store, second_methods)
    sources: dict = {}
    for e in store["entries"].values():
        sources[e.get("source_name") or e.get("source") or "unbekannt"] = \
            sources.get(e.get("source_name") or e.get("source") or "unbekannt", 0) + 1
    decisions = store["decisions"].values()
    return {
        "providers": rprov.provider_status(), "scanned": view["scanned"], "scan_has_isrc": view["scan_has_isrc"],
        "open_tracks": view["open_tracks"], "groups": view["groups"],
        "entries_total": len(store["entries"]),
        "sources": [{"name": k, "count": v} for k, v in sorted(sources.items())],
        "confirmed": sum(1 for d in decisions if d.get("confirmed")),
        "rejected": sum(len(d.get("rejected") or []) for d in decisions),
        "second_method_tracks": len(second_methods or {}),
        "imports": list(reversed(store["imports"][-5:])),
    }


def set_link(scan: Optional[dict], cache: dict, track_id: str, action: str, ref_id: Optional[str],
             decided_by: str) -> dict:
    """Bestaetigt/lehnt ab/nimmt zurueck (nur Referenzspeicher). Die Qualitaet der Zuordnung
    stammt aus dem Matching; ein Treffer ausserhalb der Kandidaten gilt als MANUAL."""
    track = next((t for t in (scan or {}).get("tracks", []) if t["id"] == track_id), None)
    if track is None:
        raise ReferenceLinkError("Track nicht im aktuellen Scan.")
    with rstore.LOCK:
        store = rstore.load_store()
        quality = None
        if action == rstore.ACTION_CONFIRM:
            if ref_id not in store["entries"]:
                raise ReferenceLinkError("Referenzeintrag nicht gefunden.")
            index = rmatch.ReferenceIndex(rprov.active_entries(store))
            m = rmatch.match_track(_track_input(track, cache.get(track["rel"])), index)
            quality = next((c.quality for c in m.candidates if c.ref_id == ref_id), rmatch.Q_MANUAL)
        try:
            return rstore.apply_decision(track_id, action, ref_id, quality=quality, decided_by=decided_by)
        except rstore.ReferenceStoreError as e:
            raise ReferenceLinkError(str(e)) from e


def plan_reference_apply(scan: Optional[dict], cache: dict, store: dict, track_ids: list, limit: int,
                         second_methods: Optional[dict] = None) -> dict:
    """Welche der angefragten Tracks mit bestaetigter Referenz-Uebereinstimmung geschrieben werden koennen.

    Jede Anfrage wird gegen den aktuellen Stand neu berechnet (der Client wird nie als Wahrheit behandelt).
    Rein lesend: nichts wird geschrieben, auch nicht im Referenzspeicher."""
    rows = {r["track_id"]: r for r in build_reference_view(scan, cache, store, second_methods)["rows"]}
    items, skipped, seen = [], [], set()
    for tid in track_ids:
        r = rows.get(tid)
        if tid in seen:
            continue
        seen.add(tid)
        if r is None:
            skipped.append({"track_id": tid, "reason": "Track nicht offen oder nicht im Scan"})
        elif r["reference_apply"] is None:
            skipped.append({"track_id": tid, "reason": "keine bestaetigte Uebereinstimmung mit passendem Analyse-Wert"})
        else:
            items.append({"track_id": tid, "new_bpm": r["reference_apply"]})
    remaining = max(0, len(items) - limit)
    return {"items": items[:limit], "skipped": skipped, "remaining": remaining}


MAX_BULK_ITEMS = 5000


def bulk_confirm_matches(scan: Optional[dict], cache: dict, items: list, decided_by: str,
                         second_methods: Optional[dict] = None) -> dict:
    """Bestaetigt viele eindeutige Treffer mit Uebereinstimmung auf einmal (nur Referenzspeicher).

    Jeder Eintrag (track_id, ref_id) wird gegen den aktuellen Stand neu geprueft: Er muss genau ein
    Kandidat sein (nicht mehrdeutig, kein Vorschlag, noch nicht bestaetigt), der Kandidat muss `ref_id`
    sein und der Vergleich muss `MATCH` ergeben. Alles andere wird uebersprungen und mit Grund gemeldet.
    Es wird nie ein BPM-Wert in die Bibliothek geschrieben.
    """
    if len(items) > MAX_BULK_ITEMS:
        raise ReferenceLinkError(f"Zu viele Eintraege (maximal {MAX_BULK_ITEMS}).")
    skipped: list = []
    todo: list = []
    with rstore.LOCK:
        store = rstore.load_store()
        rows = {r["track_id"]: r for r in build_reference_view(scan, cache, store, second_methods)["rows"]}
        seen: set = set()
        for it in items:
            tid, ref_id = it["track_id"], it["ref_id"]
            r = rows.get(tid)
            if tid in seen:
                skipped.append({"track_id": tid, "reason": "doppelt in der Anfrage"})
            elif r is None:
                skipped.append({"track_id": tid, "reason": "Track nicht offen oder nicht im Scan"})
            elif r["assignment"]["status"] != rmatch.S_UNIQUE:
                skipped.append({"track_id": tid, "reason": "kein eindeutiger, unbestaetigter Treffer"})
            elif r["assignment"]["candidates"][0]["ref_id"] != ref_id:
                skipped.append({"track_id": tid, "reason": "Treffer hat sich geaendert"})
            elif r["filter_class"] != F_MATCH:
                skipped.append({"track_id": tid, "reason": "keine Uebereinstimmung mehr"})
            else:
                todo.append((tid, ref_id, r["assignment"]["quality"]))
            seen.add(tid)
        try:
            confirmed = rstore.confirm_many(todo, decided_by=decided_by)
        except rstore.ReferenceStoreError as e:
            raise ReferenceLinkError(str(e)) from e
    return {"requested": len(items), "confirmed": confirmed, "skipped": skipped}


# ── CSV-Import (Vorschau und Uebernahme) ─────────────────────────────────

MAX_LISTED = 200


class ReferenceImportError(Exception):
    """Import nicht moeglich. `code` ist der API-Fehlercode."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _short(entry: dict) -> dict:
    return {"artist": entry["artist"], "title": entry["title"], "version": entry.get("version"),
            "bpm": entry["bpm"], "release": entry.get("release"), "isrc": entry.get("isrc")}


def preview_import(text: str, filename: str = "", store: Optional[dict] = None) -> dict:
    """Prueft eine CSV vollstaendig, ohne etwas zu speichern."""
    from services.bpm import reference_csv as rcsv

    parsed = rcsv.parse_csv(text)
    sha = rstore.content_sha256(text) if isinstance(text, str) else None
    out = {
        "filename": filename, "content_sha256": sha, "valid": not parsed.file_errors,
        "file_errors": parsed.file_errors, "delimiter": parsed.delimiter,
        "columns": sorted(parsed.columns), "source_name": rcsv.SOURCE_NAME,
        "worksheet": parsed.worksheet, "unfilled": parsed.unfilled,
        "totals": {"rows": len(parsed.rows), "valid": len(parsed.valid_rows), "invalid": len(parsed.invalid_rows),
                   "new": 0, "already_present": 0, "conflict_existing": 0, "duplicate_in_file": 0,
                   "conflict_in_file": 0},
        "invalid_rows": [], "conflicts": [], "warnings": [], "new_sample": [],
    }
    if parsed.file_errors:
        return out
    plan = rstore.plan_import(store if store is not None else rstore.load_store(), parsed)
    out["totals"].update(plan["counts"])
    out["invalid_rows"] = [{"line": r.line, "errors": r.errors} for r in parsed.invalid_rows[:MAX_LISTED]]
    out["warnings"] = [{"line": r.line, "text": w} for r in parsed.rows for w in r.warnings][:MAX_LISTED]
    for item in plan["items"]:
        if item["result"] in ("conflict_existing", "conflict_in_file", "duplicate_in_file"):
            if len(out["conflicts"]) < MAX_LISTED:
                out["conflicts"].append({
                    "line": item["line"], "kind": item["result"], **_short(item["entry"]),
                    "other_bpm": item.get("existing_bpm", item.get("other_bpm"))})
        elif item["result"] == "new" and len(out["new_sample"]) < 10:
            out["new_sample"].append({"line": item["line"], **_short(item["entry"])})
    return out


def commit_csv_import(text: str, filename: str, expected_sha256: str, policy: str, imported_by: str) -> dict:
    """Uebernimmt die CSV (erneut serverseitig geprueft). Wiederholbar: bereits vorhandene
    Eintraege bleiben unveraendert, ein Import ohne Neues schreibt nichts."""
    from services.bpm import reference_csv as rcsv

    if rstore.content_sha256(text) != expected_sha256:
        raise ReferenceImportError("REFERENCE_CONTENT_CHANGED", "Der Dateiinhalt weicht von der geprüften Vorschau ab.")
    parsed = rcsv.parse_csv(text)
    if parsed.file_errors:
        raise ReferenceImportError("REFERENCE_CSV_INVALID", " ".join(parsed.file_errors))
    with rstore.LOCK:
        plan = rstore.plan_import(rstore.load_store(), parsed)
        counts = plan["counts"]
        nothing_to_do = not counts.get("new") and not (policy == rstore.POLICY_REPLACE and counts.get("conflict_existing"))
        if nothing_to_do:
            return {"written": False, "added": 0, "replaced": 0, "invalid": len(parsed.invalid_rows),
                    "skipped_conflicts": counts.get("conflict_existing", 0),
                    "already_present": counts.get("already_present", 0)}
        record = rstore.commit_import(plan, filename=filename, sha256=expected_sha256, policy=policy,
                                      imported_by=imported_by, invalid_count=len(parsed.invalid_rows))
    return {"written": True, **record}
