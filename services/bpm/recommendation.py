# services/bpm/recommendation.py
# -*- coding: utf-8 -*-
"""
BPM Analyzer - Empfehlung, welcher der angebotenen Werte wahrscheinlich stimmt (read-only).

Nur eine Entscheidungshilfe: Kandidaten, Verdikt, Sammelfreigabe und Schreibpruefung bleiben
unveraendert, und nichts wird automatisch ausgewaehlt.

Die Regeln und ihre Trefferquoten stammen aus dem Vergleich mit den importierten Referenzwerten
der Bibliothek (2026-12-26: 171 Tracks im Verhaeltnis 1:2 und 40 mit uneinigen Schaetzern). Sie
geben damit die Zaehlweise dieser Referenzquelle wieder, keine musikalische Wahrheit:

- langsamer Wert ab 84 BPM: der langsame stimmt (21 von 21), bei genau 83 meist (13 von 15)
- darunter: der schnelle stimmt meist (80 von 110), mit Segmenten dafuer oefter (92 von 107)
- 80 bis 82 BPM und Segmente fuer den langsamen: unentschieden (5 von 9), keine Empfehlung
- Feinmessung unter 120 BPM (fine_tempo.exact_bpm): Halb/Doppelt kam bei 84 Tracks nie vor; darueber gelten
  die Regeln fuer 1:2 mit den genauen Werten
- uneinige Schaetzer: nur wenn die Segmente den hoeheren Wert stuetzen (7 von 7), sonst keine
"""

from __future__ import annotations

from typing import Optional

from services.bpm import engine, fine_tempo
from services.bpm import reference_compare as rcmp
from services.bpm import reference_matcher as rmatch
from services.bpm import reference_provider as rprov
from services.bpm import reference_service as rsvc
from services.library_repair import bpm_repairs as bpm

HIGH = "HIGH"      # in der Auswertung mindestens 85 % richtig, oder durch eine Referenz belegt
MEDIUM = "MEDIUM"  # rund drei von vier richtig, oder nur wenige Vergleichsfaelle

BASIS_REFERENCE = "REFERENCE"
BASIS_REFERENCE_CONFLICT = "REFERENCE_CONFLICT"
BASIS_EXACT = "EXACT"
BASIS_SLOW = "LEVEL_SLOW"
BASIS_FAST = "LEVEL_FAST"
BASIS_FAST_SEGMENTS = "LEVEL_FAST_SEGMENTS"
BASIS_SEGMENTS = "SEGMENTS"
BASIS_UNDECIDED = "UNDECIDED"

SLOW_FROM = 83         # ab hier stimmt eher der langsame Wert
SLOW_SURE_FROM = 84
SEGMENT_OPEN_FROM = 80  # 80-82: Segmente fuer den langsamen Wert heben die Tendenz auf

SEGMENT_TOLERANCE = 0.03
SEGMENT_MIN_VOTES = 5
SEGMENT_FACTOR = 2


def segment_votes(quality: Optional[dict], candidates: list) -> list:
    """Je Kandidat: wie viele Segmentmessungen (beide Schaetzer) hoechstens 3 % daneben liegen."""
    if not quality or quality.get("revision") != engine.SEGMENT_ANALYSIS_REVISION:
        return [0] * len(candidates)
    values = [v for s in quality.get("segments") or [] if s.get("status") == "VALID"
              for v in (s.get("primary"), s.get("percival")) if v]
    return [sum(abs(v - c) / c <= SEGMENT_TOLERANCE for v in values) for c in candidates]


def _segments_favour(votes: list) -> Optional[int]:
    """Index des klar bevorzugten von zwei Kandidaten oder None."""
    for i, other in ((0, 1), (1, 0)):
        if votes[i] >= SEGMENT_MIN_VOTES and votes[i] >= SEGMENT_FACTOR * votes[other]:
            return i
    return None


def _result(value: Optional[int], certainty: Optional[str], basis: str) -> dict:
    return {"bpm": value, "certainty": certainty, "basis": basis, "reference_bpm": None, "reference_step": None}


def _by_measurement(status: str, slow: int, fast: int, quality: Optional[dict]) -> dict:
    favoured = _segments_favour(segment_votes(quality, [slow, fast]))
    if status == bpm.STATUS_HALF_DOUBLE:
        if slow >= SLOW_FROM:
            return _result(slow, HIGH if slow >= SLOW_SURE_FROM else MEDIUM, BASIS_SLOW)
        if favoured == 1:
            return _result(fast, HIGH, BASIS_FAST_SEGMENTS)
        if favoured == 0 and slow >= SEGMENT_OPEN_FROM:
            return _result(None, None, BASIS_UNDECIDED)
        return _result(fast, MEDIUM, BASIS_FAST)
    if favoured == 1:
        return _result(fast, MEDIUM, BASIS_SEGMENTS)
    return _result(None, None, BASIS_UNDECIDED)


def level_recommendation(slow: int, fast: int, quality: Optional[dict]) -> dict:
    """Uebliche Tempoebene eines Takts mit zwei moeglichen Zaehlweisen (bpm None: unentschieden)."""
    return _by_measurement(bpm.STATUS_HALF_DOUBLE, slow, fast, quality)


def recommend(row: dict, reference_row: Optional[dict] = None) -> Optional[dict]:
    """Empfehlung fuer eine Vorschauzeile mit offener Einzelentscheidung, sonst None.

    Eine eindeutige oder bestaetigte Referenz geht vor. Passt sie zu keinem Kandidaten, gibt es
    bewusst keine Empfehlung. Bei nur einem Kandidaten zaehlt allein die Referenz."""
    if row["action"] != bpm.ACTION_REVIEW or not row["analysis"] or not row["candidates"]:
        return None
    candidates = sorted(row["candidates"])
    reference = (reference_row or {}).get("reference")
    if reference:
        value = float(reference["bpm"])
        fits = [c for c in candidates if rcmp.pair_relation(value, c) in rsvc.WRITE_RELATIONS]
        out = _result(fits[0], HIGH, BASIS_REFERENCE) if len(fits) == 1 else _result(None, None, BASIS_REFERENCE_CONFLICT)
        out["reference_bpm"] = value
        if row["analysis"].get("exact_bpm") is not None:
            pass  # Der gemessene Wert ist genauer als die Referenz; sie waehlt nur die Tempoebene.
        elif reference_row.get("reference_apply") is not None:
            out["reference_step"] = "WRITE"
        elif (reference_row["assignment"]["status"] == rmatch.S_UNIQUE
              and reference_row["comparison"]["relation"] in rsvc.WRITE_RELATIONS):
            out["reference_step"] = "CONFIRM"
        return out
    exact = row["analysis"].get("exact_bpm")
    if exact is not None:
        levels = fine_tempo.usual_levels(exact)
        if len(levels) == 1:
            return _result(levels[0], HIGH, BASIS_EXACT)
        return _by_measurement(bpm.STATUS_HALF_DOUBLE, *levels, row["analysis"].get("segment_quality"))
    if len(candidates) != 2:
        return None
    return _by_measurement(row["analysis"]["status"], *candidates, row["analysis"].get("segment_quality"))


def with_recommendations(preview: dict, scan: dict, cache: dict, store: dict) -> dict:
    """Ergaenzt jede Vorschauzeile um `recommendation`. Verglichen wird nur, was offen ist."""
    entries = rprov.active_entries(store)
    index = rmatch.ReferenceIndex(entries)
    second = rsvc.load_second_methods()
    tracks = {t["id"]: t for t in scan["tracks"]}

    def one(row: dict) -> dict:
        if row["action"] != bpm.ACTION_REVIEW:
            return {**row, "recommendation": None}
        track = tracks[row["track_id"]]
        ref = rsvc.reference_row(track, cache.get(row["rel"]), store, index, entries, second.get(row["rel"]))
        return {**row, "recommendation": recommend(row, ref)}

    return {**preview, "rows": [one(r) for r in preview["rows"]]}
