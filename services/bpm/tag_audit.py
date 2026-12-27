# services/bpm/tag_audit.py
# -*- coding: utf-8 -*-
"""
Qualitaetspruefung gueltiger, aber unsicherer BPM-Tags (strikt lesend).

Die Vorschau des BPM Analyzers zeigt nur, was sich jetzt aendern laesst. Ein gueltiger tmpo-Wert
mit unsicherer Analyse erzeugt dort bewusst keinen Vorschlag. Dieses Modul beantwortet die
andere Frage: Wie belastbar ist ein solcher Tag? Es verbindet fuer jeden Track mit gueltigem Wert
und aktueller, unsicherer Analyse vier Informationen:

- Tag gegen die beiden Schaetzer (Essentia, Percival),
- Tag gegen eine eindeutige oder bestaetigte Referenz (nie gegen Vorschlaege oder Mehrdeutiges),
- Herkunft laut Repair-Journal (protokolliert und freigegeben oder ohne Eintrag),
- die Erklaerung der Analyse (Gruende, Tempoebenen).

Daraus folgen eine Pruefstufe (Vergleich mit den Schaetzern) und das Urteil aus `tag_verdict`, das alle Belege
wertet. Bestaetigte Tags gelten als erledigt, ohne dass etwas gespeichert wird. Beides ist eine
Information: nichts wird geschrieben, freigegeben oder korrigiert; Analyse, Schwellen, Cache,
Referenzspeicher und Journal bleiben unberuehrt.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from services.bpm import reference_compare as rcmp
from services.bpm import reference_matcher as rmatch
from services.bpm import reference_provider as rprov
from services.bpm import reference_service as rsvc
from services.bpm import reference_store as rstore
from services.bpm import service as bsvc
from services.bpm import tag_reviews, tag_verdict
from services.bpm import tempo_stability as tempo
from services.library_repair import bpm_repairs as bpm
from services.library_repair.run_tracking import journal_path

# ── Pruefstufen ──────────────────────────────────────────────────────────
LEVEL_REFERENCE_CONFLICT = "REFERENCE_CONFLICT"      # Referenz und Tag passen nicht zusammen
LEVEL_TAG_OFF_ANALYSIS = "TAG_OFF_ANALYSIS"          # Tag passt zu keinem Schaetzer
LEVEL_LEVEL_UNCLEAR = "LEVEL_UNCLEAR"                # Tempoebene (Halb-/Doppeltempo) offen
LEVEL_REFERENCE_SUPPORTED = "REFERENCE_SUPPORTED"    # Referenz stuetzt den Tag
LEVEL_WEAK_QUALITY = "WEAK_QUALITY"                  # Schaetzer stuetzen den Tag, Analyse aber schwach
LEVELS = (LEVEL_REFERENCE_CONFLICT, LEVEL_TAG_OFF_ANALYSIS, LEVEL_LEVEL_UNCLEAR,
          LEVEL_REFERENCE_SUPPORTED, LEVEL_WEAK_QUALITY)

PRIORITY_HIGH, PRIORITY_MEDIUM, PRIORITY_LOW = "HIGH", "MEDIUM", "LOW"
_PRIORITY = {
    LEVEL_REFERENCE_CONFLICT: PRIORITY_HIGH, LEVEL_TAG_OFF_ANALYSIS: PRIORITY_MEDIUM,
    LEVEL_LEVEL_UNCLEAR: PRIORITY_MEDIUM, LEVEL_REFERENCE_SUPPORTED: PRIORITY_LOW,
    LEVEL_WEAK_QUALITY: PRIORITY_LOW,
}
_PRIORITY_ORDER = {PRIORITY_HIGH: 0, PRIORITY_MEDIUM: 1, PRIORITY_LOW: 2}

# ── Herkunft laut Journal ────────────────────────────────────────────────
ORIGIN_JOURNAL = "JOURNAL"                  # Tag entspricht dem protokollierten Schreibvorgang
ORIGIN_JOURNAL_CHANGED = "JOURNAL_CHANGED"  # Eintrag vorhanden, Tag wurde danach anders gesetzt
ORIGIN_UNJOURNALED = "UNJOURNALED"          # kein Schreibvorgang protokolliert

TAG_LEVEL_HIGH, TAG_LEVEL_LOW = "HIGH", "LOW"
# Herkunft eines Schreibauftrags aus der Einzelkorrektur dieser Pruefung (steht im Journal).
CORRECTION_SOURCE = "tag_audit"
# Sammeluebernahme der klaren Faelle (siehe _bulk_value).
BULK_CORRECTION_SOURCE = "tag_audit_bulk"
_UNCERTAIN = (bpm.STATUS_LOW_CONFIDENCE, bpm.STATUS_HALF_DOUBLE, bpm.STATUS_IMPLAUSIBLE)
_MATCHING = (rcmp.REL_MATCH, rcmp.REL_SMALL)
_REFERENCE_USED = (rmatch.S_CONFIRMED, rmatch.S_UNIQUE)


def load_journal_index(path: Optional[Path] = None) -> dict:
    """rel -> letzter erfolgreicher BPM-Schreibvorgang aus dem Repair-Journal (nur Lesen).

    Unlesbare Zeilen und fremde Eintraege werden uebersprungen; fehlt die Datei, ist das Ergebnis leer."""
    index: dict = {}
    try:
        with open(path or journal_path(), encoding="utf-8") as fh:
            for line in fh:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if (not isinstance(entry, dict) or entry.get("issue_code") not in bpm.BPM_ISSUE_CODES
                        or entry.get("status") != "SUCCESS" or not entry.get("file")):
                    continue
                after = entry.get("after") or {}
                decision = after.get("decision") if isinstance(after, dict) else None
                decision = decision if isinstance(decision, dict) else {}
                index[entry["file"]] = {
                    "bpm": after.get("bpm") if isinstance(after, dict) else None,
                    "timestamp": entry.get("timestamp"),
                    "source": decision.get("source"),
                    "individually_confirmed": bool(decision.get("individually_confirmed")),
                }
    except OSError:
        return {}
    return index


def _origin(tag: Optional[int], journaled: Optional[dict]) -> dict:
    if not journaled:
        return {"state": ORIGIN_UNJOURNALED, "timestamp": None, "source": None, "individually_confirmed": False}
    state = ORIGIN_JOURNAL if journaled.get("bpm") == tag else ORIGIN_JOURNAL_CHANGED
    return {"state": state, "timestamp": journaled.get("timestamp"), "source": journaled.get("source"),
            "individually_confirmed": journaled.get("individually_confirmed", False)}


def _tag_level(tag: float, analysis: dict, status: str) -> Optional[str]:
    """Auf welcher Tempoebene liegt der Tag bei Halb-/Doppeltempo? (sonst None)"""
    levels = analysis.get("levels")
    if status != bpm.STATUS_HALF_DOUBLE or not levels:
        return None
    to_high = rcmp.pair_relation(levels["high"]["raw"], tag)
    to_low = rcmp.pair_relation(levels["low"]["raw"], tag)
    if to_high in _MATCHING:
        return TAG_LEVEL_HIGH
    if to_low in _MATCHING:
        return TAG_LEVEL_LOW
    return None


def _correction_options(tag: int, analysis: dict, ref: Optional[dict], fine: Optional[dict] = None) -> list:
    """Werte, die fuer diesen Tag einzeln uebernommen werden duerfen: die ueblichen
    Tempoebenen des genau gemessenen Takts und sein Wert auf der Ebene des Tags, ohne Messung die beiden Ebenen der Schaetzer, und eine
    verwendbare ganzzahlige Referenz, ohne den jetzigen Wert."""
    candidates = []
    levels = analysis.get("levels")
    measured = tag_verdict.measured_options(tag, fine)
    if measured:
        candidates += [("MEASURED", value) for value in measured]
    elif levels:
        candidates += [("LEVEL_HIGH", levels["high"]["bpm"]), ("LEVEL_LOW", levels["low"]["bpm"])]
    if ref is not None and abs(ref["bpm"] - round(ref["bpm"])) < 0.01:
        candidates.append(("REFERENCE", ref["bpm"]))
    options: dict = {}
    for kind, value in candidates:
        value = int(round(value))
        if value != tag and bpm.BPM_MIN <= value <= bpm.BPM_MAX:
            options.setdefault(value, []).append(kind)
    return [{"bpm": value, "kinds": kinds} for value, kinds in sorted(options.items())]


def _bulk_value(tag: int, analysis: dict, ref: Optional[dict], verdict: Optional[dict] = None) -> Optional[int]:
    """Wert fuer die Sammeluebernahme, nur im klaren Fall, sonst None:

    - der Tag steht auf dem doppelten Tempo der Referenz und Percival bestaetigt die Referenz, oder
    - ohne Referenz: genau gemessener Takt und eine sichere Empfehlung fuer die andere Zaehlweise."""
    if ref is None and verdict is not None:
        clear = (verdict["state"] == tag_verdict.CHANGE and verdict["certainty"] == "HIGH"
                 and verdict["pulse"] == tag_verdict.PULSE_FINE)
        return verdict["bpm"] if clear else None
    if ref is None or abs(ref["bpm"] - round(ref["bpm"])) >= 0.01 or tag <= ref["bpm"]:
        return None
    value = int(round(ref["bpm"]))
    if (rcmp.pair_relation(ref["bpm"], tag) != rcmp.REL_HALF_DOUBLE
            or rcmp.pair_relation(ref["bpm"], analysis.get("secondary_bpm")) not in _MATCHING
            or not bpm.BPM_MIN <= value <= bpm.BPM_MAX):
        return None
    return value


def _is_reviewed(tag: int, review: Optional[dict], origin: dict) -> bool:
    if review and review.get("bpm") == tag:
        return True
    return origin["state"] == ORIGIN_JOURNAL and origin["source"] in (CORRECTION_SOURCE, BULK_CORRECTION_SOURCE)


def _audit_row(track: dict, row: dict, ref_row: dict, journaled: Optional[dict],
               review: Optional[dict] = None, fine: Optional[dict] = None) -> dict:
    tag = track["existing_bpm"]
    a = row["analysis"]
    to_primary = rcmp.pair_relation(tag, a.get("raw_bpm"))
    to_secondary = rcmp.pair_relation(tag, a.get("secondary_bpm"))
    assignment = ref_row["assignment"]
    ref = ref_row["reference"] if assignment["status"] in _REFERENCE_USED else None
    tag_to_ref = rcmp.pair_relation(ref["bpm"], tag) if ref else None

    if ref is not None and tag_to_ref in (rcmp.REL_HALF_DOUBLE, rcmp.REL_OTHER):
        level = LEVEL_REFERENCE_CONFLICT
    elif ref is not None and tag_to_ref in _MATCHING:
        level = LEVEL_REFERENCE_SUPPORTED
    elif to_primary not in _MATCHING and to_secondary not in _MATCHING:
        level = LEVEL_TAG_OFF_ANALYSIS
    elif a["status"] == bpm.STATUS_HALF_DOUBLE:
        level = LEVEL_LEVEL_UNCLEAR
    else:
        level = LEVEL_WEAK_QUALITY

    origin = _origin(tag, journaled)
    reviewed = _is_reviewed(tag, review, origin)
    verdict = tag_verdict.judge(tag, a, fine, ref)
    options = _correction_options(tag, a, ref, fine)
    if verdict["state"] == tag_verdict.CHANGE and verdict["bpm"] not in {o["bpm"] for o in options}:
        # Empfohlen wird nur, was der Schreibpfad fuer diesen Track auch annimmt.
        verdict = {**verdict, "state": tag_verdict.OPEN, "bpm": None, "certainty": None,
                   "basis": tag_verdict.BASIS_NO_PULSE}
    return {
        "options": options, "reviewed": reviewed, "verdict": verdict,
        "open": not reviewed and verdict["state"] != tag_verdict.CONFIRMED,
        # Gesammelt vermerkbar: der Takt passt und nur die Zaehlweise ist nicht ganz sicher, oder es
        # laesst sich gar kein Takt messen und der Tag bleibt, wie er ist.
        "confirmable": not reviewed and (verdict["state"] == tag_verdict.PLAUSIBLE
                                         or verdict["basis"] == tag_verdict.BASIS_NO_BEAT),
        "bulk_value": _bulk_value(tag, a, ref, verdict),
        "track_id": track["id"], "rel": track["rel"], "artist": track.get("artist"),
        "title": track.get("title"), "album": track.get("album"), "tag_bpm": tag,
        "analysis": {
            "status": a["status"], "raw_bpm": a.get("raw_bpm"), "secondary_bpm": a.get("secondary_bpm"),
            "confidence": a.get("confidence"), "beat_cv": a.get("beat_cv"),
            "candidates": list(a.get("candidates") or []), "reasons": a.get("reasons") or [],
            "levels": a.get("levels"),
        },
        "tag_vs_primary": to_primary, "tag_vs_secondary": to_secondary,
        "tag_level": _tag_level(tag, a, a["status"]),
        "reference": {
            "status": assignment["status"], "bpm": ref["bpm"] if ref else None,
            "quality": assignment.get("quality"), "tag_relation": tag_to_ref,
            "rejected": assignment.get("rejected", 0),
        },
        "origin": origin,
        "segments": tempo.segment_view(a.get("segment_quality")),
        "audit_level": level, "priority": _PRIORITY[level],
    }


def build_tag_audit(scan: Optional[dict], cache: dict, store: dict, journal: Optional[dict] = None,
                    reviews: Optional[dict] = None) -> dict:
    """Alle Tracks mit gueltigem Tag und aktueller, unsicherer Analyse samt Pruefstufe."""
    empty_groups = {level: 0 for level in LEVELS}
    if scan is None:
        return {"scanned": False, "scan_id": None, "scanned_at": None, "rows": [], "groups": empty_groups,
                "origins": {}, "decisions": {}, "totals": {"tracks": 0, "valid_tags": 0, "audited": 0, "analysis_ok": 0, "stale": 0}}
    journal, reviews = journal or {}, reviews or {}
    entries = rprov.active_entries(store)
    index = rmatch.ReferenceIndex(entries)
    second_methods = rsvc.load_second_methods()
    rows, groups = [], dict(empty_groups)
    origins = {ORIGIN_JOURNAL: 0, ORIGIN_JOURNAL_CHANGED: 0, ORIGIN_UNJOURNALED: 0}
    totals = {"tracks": len(scan["tracks"]), "valid_tags": 0, "audited": 0, "analysis_ok": 0, "stale": 0}
    for track in scan["tracks"]:
        if track["existing_state"] != bpm.EXISTING_VALID:
            continue
        totals["valid_tags"] += 1
        entry = cache.get(track["rel"])
        row = bsvc.build_row(track, entry)
        analysis = row["analysis"]
        if analysis is None:
            totals["stale"] += row["cache_state"] == bsvc.CACHE_STALE
            continue
        if analysis["status"] == bpm.STATUS_OK:
            totals["analysis_ok"] += 1
            continue
        if analysis["status"] not in _UNCERTAIN:
            continue
        ref_row = rsvc.reference_row(track, entry, store, index, entries, second_methods.get(track["rel"]))
        audited = _audit_row(track, row, ref_row, journal.get(track["rel"]), reviews.get(track["rel"]),
                             entry.get("fine"))
        groups[audited["audit_level"]] += 1
        origins[audited["origin"]["state"]] += 1
        rows.append(audited)
    totals["audited"] = len(rows)
    decisions = {state: sum(r["verdict"]["state"] == state and not r["reviewed"] for r in rows) for state in tag_verdict.STATES}
    decisions["REVIEWED"] = sum(r["reviewed"] for r in rows)
    rows.sort(key=lambda r: (_PRIORITY_ORDER[r["priority"]], LEVELS.index(r["audit_level"]), r["rel"]))
    return {"scanned": True, "scan_id": scan.get("scan_id"), "scanned_at": scan.get("scanned_at"),
            "rows": rows, "groups": groups, "origins": origins, "decisions": decisions, "totals": totals}


def correction_checker():
    """Liefert `check(track, cache_entry, bulk=False) -> list[int]`: die Werte, die fuer diesen Track
    jetzt uebernommen werden duerfen. Der Schreibpfad prueft damit unabhaengig vom Client. Im
    Sammelfall ist das hoechstens der Wert des klaren Falls, nie fuer als richtig vermerkte Tags."""
    store = rstore.load_store()
    entries = rprov.active_entries(store)
    index = rmatch.ReferenceIndex(entries)
    second_methods = rsvc.load_second_methods()
    reviews = tag_reviews.load_reviews()

    def check(track: dict, cache_entry: Optional[dict], bulk: bool = False) -> list:
        row = bsvc.build_row(track, cache_entry)
        if (track["existing_state"] != bpm.EXISTING_VALID or row["analysis"] is None
                or row["analysis"]["status"] not in _UNCERTAIN):
            return []
        ref_row = rsvc.reference_row(track, cache_entry, store, index, entries, second_methods.get(track["rel"]))
        audited = _audit_row(track, row, ref_row, None, reviews.get(track["rel"]), cache_entry.get("fine"))
        if not bulk:
            return [o["bpm"] for o in audited["options"]]
        if audited["reviewed"] or audited["bulk_value"] is None:
            return []
        return [audited["bulk_value"]]

    return check


def current_tag_audit() -> dict:
    """Pruefung auf Basis des gespeicherten Scans, Analyse-Caches, Referenzspeichers und Journals."""
    from services.bpm import cache as bcache
    from services.bpm import scanner

    scan = scanner.load_scan(bsvc.scan_path())
    return build_tag_audit(scan, bcache.load_cache(bsvc.cache_path()), rstore.load_store(), load_journal_index(),
                           tag_reviews.load_reviews())


def confirm_plausible(track_ids: list, scan_id: str, user: str) -> dict:
    """Vermerkt gesammelt, dass Tags bleiben: plausible und solche ohne messbaren Takt.

    Rechnet je Track neu und uebernimmt nichts vom Client. Schreibt nur den Pruefvermerk, nie eine
    Audiodatei. ValueError, wenn der Scan nicht mehr der angezeigte ist."""
    audit = current_tag_audit()
    if not audit["scanned"] or audit["scan_id"] != scan_id:
        raise ValueError("Der Scan hat sich geändert. Bitte die Ansicht neu laden.")
    rows = {r["track_id"]: r for r in audit["rows"]}
    tags, skipped = {}, []
    for track_id in dict.fromkeys(track_ids):
        row = rows.get(track_id)
        if row is not None and row["confirmable"]:
            tags[row["rel"]] = row["tag_bpm"]
        else:
            skipped.append(track_id)
    tag_reviews.add_reviews(tags, user)
    return {"reviewed": len(tags), "skipped": skipped}
