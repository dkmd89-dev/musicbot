# services/bpm/reference_compare.py
# -*- coding: utf-8 -*-
"""
Vergleich eines externen Referenz-BPM mit den eigenen Schaetzern (rein).

Das Ergebnis ist eine Information fuer die manuelle Einzelpruefung. Es gibt
keinen Rueckweg: weder wird aus dem Referenzwert ein Schreibwert, noch werden
Half-/Double-Time-Faelle korrigiert oder Analyse-Schwellen veraendert.
"""

from __future__ import annotations

from typing import Optional

from services.library_repair import bpm_repairs as bpm

REL_MATCH = "MATCH"
REL_SMALL = "SMALL_DEVIATION"
REL_HALF_DOUBLE = "HALF_DOUBLE"
REL_OTHER = "OTHER_DEVIATION"
REL_NOT_COMPARABLE = "NOT_COMPARABLE"
REL_AMBIGUOUS = "AMBIGUOUS_REFERENCE"
REL_NO_REFERENCE = "NO_REFERENCE"

# Referenzwerte sind meist ganzzahlig: bis 1 BPM oder 1 % gilt als direkte Uebereinstimmung.
MATCH_ABS = 1.0
MATCH_REL = 0.01
SMALL_REL = bpm.AGREE_TOLERANCE

ESTIMATORS = ("essentia", "percival", "second")


def pair_relation(reference: Optional[float], estimate: Optional[float]) -> Optional[str]:
    """Beziehung einer Schaetzung zum Referenzwert (None, wenn nicht vergleichbar)."""
    if reference is None or estimate is None:
        return None
    try:
        ref, est = float(reference), float(estimate)
    except (TypeError, ValueError):
        return None
    if not (bpm.PLAUSIBLE_MIN <= ref <= bpm.PLAUSIBLE_MAX and bpm.PLAUSIBLE_MIN <= est <= bpm.PLAUSIBLE_MAX):
        return None
    diff = abs(est - ref)
    if diff <= max(MATCH_ABS, MATCH_REL * ref):
        return REL_MATCH
    if diff / ref <= SMALL_REL:
        return REL_SMALL
    ratio = max(ref, est) / min(ref, est)
    if abs(ratio - 2.0) <= 2.0 * bpm.HALF_DOUBLE_TOLERANCE:
        return REL_HALF_DOUBLE
    return REL_OTHER


def compare(reference: Optional[float], essentia: Optional[float], percival: Optional[float],
            second: Optional[float]) -> dict:
    """Gesamtbeziehung (massgeblich ist Essentia, ersatzweise Percival) und je Schaetzer."""
    per = {
        "essentia": pair_relation(reference, essentia),
        "percival": pair_relation(reference, percival),
        "second": pair_relation(reference, second),
    }
    overall = per["essentia"] or per["percival"]
    if overall is None:
        return {"relation": REL_NOT_COMPARABLE, "per_estimator": per, "delta_bpm": None,
                "note": "Kein vergleichbarer Schaetzwert vorhanden."}
    basis = essentia if per["essentia"] else percival
    note = ""
    if overall == REL_HALF_DOUBLE:
        word = "doppelt" if float(reference) > float(basis) else "halb"
        note = f"Referenz ist etwa {word} so hoch wie der Schaetzer. Keine automatische Korrektur."
    return {"relation": overall, "per_estimator": per,
            "delta_bpm": round(float(reference) - float(basis), 2), "note": note}
