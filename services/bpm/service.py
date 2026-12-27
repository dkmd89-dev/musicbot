# services/bpm/service.py
# -*- coding: utf-8 -*-
"""
BPM Analyzer - reine Aufbereitung fuer Uebersicht und Vorschau (read-only).

Verknuepft den Library-Scan (vorhandene tmpo-Werte) mit dem Analyse-Cache
(Rohwerte der Engine) und laesst bpm_repairs entscheiden, was daraus folgt.
Hier wird nichts geschrieben und nichts analysiert.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Optional

from services.bpm import cache as bcache
from services.bpm import engine, fine_tempo
from services.bpm.scanner import STATE_UNREADABLE
from services.library_repair import bpm_repairs as bpm
from services.library_repair.run_tracking import data_dir

SCAN_FILENAME = "bpm_scan.json"
CACHE_FILENAME = "bpm_analysis_cache.json"
PROGRESS_FILENAME = "bpm_analysis_progress.json"

CACHE_NONE = "NONE"
CACHE_CURRENT = "CURRENT"
CACHE_STALE = "STALE"

_UNCERTAIN = (bpm.STATUS_LOW_CONFIDENCE, bpm.STATUS_HALF_DOUBLE, bpm.STATUS_IMPLAUSIBLE)


def scan_path() -> Path:
    return data_dir() / SCAN_FILENAME


def cache_path() -> Path:
    return data_dir() / CACHE_FILENAME


def progress_path() -> Path:
    return data_dir() / PROGRESS_FILENAME


def verdict_for_entry(entry: dict) -> Optional[bpm.AnalysisVerdict]:
    """Bewertung eines erfolgreichen Cache-Eintrags (None bei fehlgeschlagener Analyse)."""
    raw = entry.get("raw") if entry.get("ok") else None
    if not raw:
        return None
    return bpm.classify_analysis(
        raw.get("primary"), raw.get("confidence"), raw.get("secondary"), raw.get("beat_cv")
    )


def _cache_state(track: dict, entry: Optional[dict], library_root: Optional[Path] = None) -> str:
    """Mit `library_root` wird zusaetzlich der Dateiinhalt per SHA-256 gegen den
    Eintrag geprueft (Freigabepfad). Ohne bleibt es beim Schnellcheck, damit die
    Vorschau bei tausenden Tracks keine Bibliothek lesen muss."""
    if entry is None:
        return CACHE_NONE
    ok = bcache.entry_is_current(
        entry, size=track["size"], mtime_ns=track["mtime_ns"],
        engine_id=engine.engine_id(), revision=engine.ANALYSIS_REVISION,
    )
    if ok and library_root is not None and entry.get("ok"):
        ok = bcache.entry_hash_matches(entry, Path(library_root) / track["rel"])
    return CACHE_CURRENT if ok else CACHE_STALE


def _analysis_block(entry: dict, verdict: Optional[bpm.AnalysisVerdict]) -> dict:
    if verdict is None:
        return {"status": bpm.STATUS_FAILED, "failed": True, "error": entry.get("error"),
                "analysed_at": entry.get("analysed_at"), "sha256": entry.get("sha256"),
                "candidates": [], "reason": entry.get("error") or "Analyse fehlgeschlagen"}
    raw = entry["raw"]
    return {"status": verdict.status, "failed": False, "bpm": verdict.bpm,
            "raw_bpm": raw.get("primary"), "secondary_bpm": raw.get("secondary"),
            "confidence": raw.get("confidence"), "beat_cv": raw.get("beat_cv"),
            "candidates": list(verdict.candidates), "reason": verdict.reason,
            "analysed_at": entry.get("analysed_at"), "sha256": entry.get("sha256"), "error": None,
            "segment_quality": entry.get("segment_quality"),
            "exact_bpm": fine_tempo.exact_bpm(entry.get("fine")) or fine_tempo.wide_bpm(entry.get("fine")),
            **bpm.explain_analysis(raw.get("primary"), raw.get("confidence"), raw.get("secondary"),
                                   raw.get("beat_cv"))}


def _with_exact_values(p: bpm.BpmProposal, exact: Optional[float]) -> bpm.BpmProposal:
    """Ersetzt gerundete Schaetzwerte durch den fein gemessenen Wert auf derselben Tempoebene.

    Aktion und Freigaberegeln bleiben gleich. Wo beide Ebenen ueblich sind (ab 120 BPM), stehen
    beide zur Wahl, auch wenn die Schaetzer nur eine genannt haben."""
    if exact is None or p.action not in (bpm.ACTION_SET, bpm.ACTION_REVIEW):
        return p
    values = {fine_tempo.on_level_of(exact, c) or c for c in p.candidates}
    if p.action == bpm.ACTION_SET:
        value = fine_tempo.on_level_of(exact, p.proposed_bpm) or p.proposed_bpm
        return replace(p, proposed_bpm=value, candidates=[value])
    values |= set(fine_tempo.usual_levels(exact))
    return replace(p, candidates=sorted(values))


def build_row(track: dict, entry: Optional[dict], library_root: Optional[Path] = None) -> dict:
    state = _cache_state(track, entry, library_root)
    current = entry if state == CACHE_CURRENT else None
    verdict = verdict_for_entry(current) if current else None
    failed = bool(current) and verdict is None
    existing = bpm.ExistingBpm(track["existing_state"], track.get("existing_bpm"))
    base = {
        "track_id": track["id"], "rel": track["rel"], "artist": track.get("artist"),
        "title": track.get("title"), "album": track.get("album"),
        "existing_bpm": track.get("existing_bpm"), "existing_state": track["existing_state"],
        "cache_state": state,
        "analysis": _analysis_block(current, verdict) if current else None,
    }
    if track["existing_state"] == STATE_UNREADABLE:
        return {**base, "issue_code": None, "action": bpm.ACTION_NONE, "proposed_bpm": None,
                "candidates": [], "bulk_eligible": False, "requires_single_confirmation": False,
                "reason": track.get("read_error") or "Datei nicht lesbar"}
    p = bpm.plan_bpm_action(existing, verdict, analysis_failed=failed)
    if existing.state in (bpm.EXISTING_MISSING, bpm.EXISTING_INVALID):
        fine = (current or {}).get("fine")
        exact = fine_tempo.exact_bpm(fine)
        # Die weite Suche hilft nur bei offener Entscheidung, nie bei einem sicheren Vorschlag.
        p = _with_exact_values(p, exact or (fine_tempo.wide_bpm(fine) if p.action == bpm.ACTION_REVIEW else None))
    # Nur offene Tags, die sonst sicher waeren, erhalten die Segment-Sammelfreigabe.
    if p.action == bpm.ACTION_SET and existing.state in (bpm.EXISTING_MISSING, bpm.EXISTING_INVALID):
        q = (current or {}).get("segment_quality") or {}
        q_status = q.get("status") if q.get("revision") == engine.SEGMENT_ANALYSIS_REVISION else "INSUFFICIENT"
        if q_status != "STABLE":
            detail = {"INSUFFICIENT": "zu wenige Segmente oder nicht gemessen",
                      "MULTI_CLUSTER": "mehrere stabile Segmentgruppen",
                      "STABLE_WITH_OUTLIERS": "Hauptgruppe mit Ausreissern",
                      "UNSTABLE": "keine stabile Segmentgruppe",
                      "FAILED": "Segmentanalyse fehlgeschlagen"}.get(q_status, "Segmentqualitaet nicht bestaetigt")
            return {**base, "issue_code": p.issue_code, "action": bpm.ACTION_REVIEW,
                    "proposed_bpm": None, "candidates": list(p.candidates), "bulk_eligible": False,
                    "requires_single_confirmation": True,
                    "reason": f"{p.reason} Segmentpruefung: {detail}; bitte einzeln pruefen."}
    return {**base, "issue_code": p.issue_code, "action": p.action, "proposed_bpm": p.proposed_bpm,
            "candidates": p.candidates, "bulk_eligible": p.bulk_eligible,
            "requires_single_confirmation": p.requires_single_confirmation, "reason": p.reason}


def build_preview(scan: dict, cache: dict) -> dict:
    """Zeilen fuer alle Tracks mit Handlungsbedarf oder aktueller Analyse."""
    rows = []
    for track in scan["tracks"]:
        row = build_row(track, cache.get(track["rel"]))
        if track["existing_state"] == bpm.EXISTING_VALID and row["cache_state"] == CACHE_NONE:
            continue  # gueltig und nie analysiert: nichts zu zeigen
        rows.append(row)
    groups = {
        "ready": sum(r["bulk_eligible"] for r in rows),
        "review": sum(r["action"] == bpm.ACTION_REVIEW for r in rows),
        "disagreement": sum(r["issue_code"] == bpm.CODE_DISAGREEMENT for r in rows),
        "failed": sum(r["issue_code"] == bpm.CODE_ANALYSIS_FAILED for r in rows),
    }
    return {"scan_id": scan.get("scan_id"), "scanned_at": scan.get("scanned_at"),
            "rows": rows, "groups": groups}


def build_overview(scan: Optional[dict], cache: dict) -> dict:
    out = {
        "scanned": scan is not None, "scan_id": None, "scanned_at": None, "tracks_total": 0,
        "with_bpm": 0, "missing": 0, "invalid": 0, "unreadable": 0, "analysed": 0,
        "analysis_ok": 0, "uncertain": 0, "failed": 0, "stale": 0, "disagreements": 0,
        "pending": 0, "engine_available": engine.engine_available(), "engine": engine.engine_id(),
    }
    if scan is None:
        return out
    out.update(scan_id=scan.get("scan_id"), scanned_at=scan.get("scanned_at"),
               tracks_total=len(scan["tracks"]))
    for t in scan["tracks"]:
        st = t["existing_state"]
        out["with_bpm"] += st == bpm.EXISTING_VALID
        out["missing"] += st == bpm.EXISTING_MISSING
        out["invalid"] += st == bpm.EXISTING_INVALID
        out["unreadable"] += st == STATE_UNREADABLE
        if st == STATE_UNREADABLE:
            continue
        row = build_row(t, cache.get(t["rel"]))
        if row["cache_state"] == CACHE_STALE:
            out["stale"] += 1
        if row["cache_state"] != CACHE_CURRENT:
            out["pending"] += st in (bpm.EXISTING_MISSING, bpm.EXISTING_INVALID)
            continue
        out["analysed"] += 1
        status = row["analysis"]["status"]
        out["analysis_ok"] += status == bpm.STATUS_OK
        out["uncertain"] += status in _UNCERTAIN
        out["failed"] += status == bpm.STATUS_FAILED
        out["disagreements"] += row["issue_code"] == bpm.CODE_DISAGREEMENT
    return out


def needs_precision(track: dict, entry: Optional[dict]) -> bool:
    """Gueltiger Tag mit aktueller Analyse, dessen Tempo noch nicht fein gemessen wurde oder bei
    unsicherer Analyse ohne genauen Wert noch nicht im ganzen Bereich gesucht wurde."""
    if (track["existing_state"] != bpm.EXISTING_VALID or _cache_state(track, entry) != CACHE_CURRENT
            or not entry.get("ok")):
        return False
    fine = entry.get("fine") or {}
    return (fine.get("revision") != fine_tempo.FINE_REVISION
            or (_is_uncertain(entry) and fine_tempo.needs_wide(fine)))


def _is_uncertain(entry: dict) -> bool:
    verdict = verdict_for_entry(entry)
    return verdict is not None and verdict.status in _UNCERTAIN


def select_tracks(scan: dict, scope: str, track_ids: Optional[list], include_valid: bool,
                  cache: Optional[dict] = None) -> list:
    """Tracks fuer einen Analyselauf: `eligible` (fehlend/ungueltig, optional
    auch gueltige zur Abweichungspruefung), `selected` (explizite IDs),
    `stale` (vorhandene Analyse passt nicht mehr zur Datei) oder `precision`
    (gueltige Tags, denen eine Messung fehlt); die beiden letzten brauchen `cache`."""
    tracks = [t for t in scan["tracks"] if t["existing_state"] != STATE_UNREADABLE]
    if scope == "selected":
        wanted = set(track_ids or [])
        return [t for t in tracks if t["id"] in wanted]
    if scope == "stale":
        return [t for t in tracks if _cache_state(t, (cache or {}).get(t["rel"])) == CACHE_STALE]
    if scope == "precision":
        cache = cache or {}
        return [{**t, "fine_check": True, "wide_check": _is_uncertain(cache[t["rel"]])}
                for t in tracks if needs_precision(t, cache.get(t["rel"]))]
    allowed = {bpm.EXISTING_MISSING, bpm.EXISTING_INVALID}
    if include_valid:
        allowed.add(bpm.EXISTING_VALID)
    return [t for t in tracks if t["existing_state"] in allowed]


_SEGMENT_VERDICTS = (bpm.STATUS_LOW_CONFIDENCE, bpm.STATUS_HALF_DOUBLE)


SEGMENT_SCOPE_TAGS = "tags"  # gueltige Tags mit unsicherer Analyse
SEGMENT_SCOPE_OPEN = "open"  # Tracks ohne gueltigen Tag mit unsicherer Analyse
_SEGMENT_STATES = {
    SEGMENT_SCOPE_TAGS: (bpm.EXISTING_VALID,),
    SEGMENT_SCOPE_OPEN: (bpm.EXISTING_MISSING, bpm.EXISTING_INVALID),
}


def select_segment_tracks(scan: dict, cache: dict, library_root: Optional[Path] = None,
                          scope: str = SEGMENT_SCOPE_TAGS) -> dict:
    """Unsichere Tracks ohne aktuelle Segmentbewertung, je nach `scope` mit oder ohne gueltigen Tag.

    Offene Tracks tragen `segment_check`: Eine normale Analyse misst ihre Segmente nicht, nur dieser Lauf.

    Ohne `library_root` genuegt der Schnellcheck (Anzeige); mit `library_root`
    wird jeder Kandidat zusaetzlich per SHA-256 geprueft (Startpfad). Rein lesend.
    """
    tracks, by_status, segments = [], {}, {}
    excluded = {"ok": 0, "implausible": 0, "failed": 0, "cache_missing": 0, "cache_stale": 0, "done": 0}
    for track in scan["tracks"]:
        if track["existing_state"] not in _SEGMENT_STATES[scope]:
            continue
        entry = cache.get(track["rel"])
        state = _cache_state(track, entry)
        if state != CACHE_CURRENT:
            excluded["cache_missing" if state == CACHE_NONE else "cache_stale"] += 1
            continue
        verdict = verdict_for_entry(entry)
        status = verdict.status if verdict else bpm.STATUS_FAILED
        if status not in _SEGMENT_VERDICTS:
            key = {bpm.STATUS_OK: "ok", bpm.STATUS_IMPLAUSIBLE: "implausible"}.get(status, "failed")
            excluded[key] += 1
            continue
        quality = entry.get("segment_quality") or {}
        # Ergebnisse ohne Einzelwerte ("segments") gelten als nachzuholen.
        if (quality.get("revision") == engine.SEGMENT_ANALYSIS_REVISION and quality.get("status") != "FAILED"
                and "segments" in quality):
            excluded["done"] += 1
            segments[quality.get("status")] = segments.get(quality.get("status"), 0) + 1
            continue
        if library_root is not None and not bcache.entry_hash_matches(entry, Path(library_root) / track["rel"]):
            excluded["cache_stale"] += 1
            continue
        by_status[status] = by_status.get(status, 0) + 1
        tracks.append({**track, "segment_check": True} if scope == SEGMENT_SCOPE_OPEN else track)
    return {"tracks": tracks, "by_status": by_status, "excluded": excluded, "segments": segments}
