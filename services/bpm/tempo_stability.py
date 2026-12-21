# services/bpm/tempo_stability.py
# -*- coding: utf-8 -*-
"""
Tempo-Stabilitaet ueber die Laufzeit (reine Diagnose, strikt lesend).

Die Segmentklasse der Engine sagt nur, ob das Verhaeltnis PRIMARY/PERCIVAL gleich
bleibt. Hier wird davon unabhaengig geprueft, ob die BPM-Werte selbst gleich
bleiben. Bewertet werden die gespeicherten Rohwerte beim Lesen, damit sich
Schwellen ohne Neuanalyse aendern lassen. Werte werden nie halbiert oder verdoppelt.
"""

from __future__ import annotations

from statistics import median
from typing import Optional

from services.bpm import engine
from services.library_repair import bpm_repairs as bpm

TEMPO_STABLE = "TEMPO_STABLE"
TEMPO_STABLE_WITH_OUTLIERS = "TEMPO_STABLE_WITH_OUTLIERS"
TEMPO_MULTI_CLUSTER = "TEMPO_MULTI_CLUSTER"
TEMPO_VARIABLE = "TEMPO_VARIABLE"
TEMPO_INSUFFICIENT = "TEMPO_INSUFFICIENT"
TEMPO_FAILED = "TEMPO_FAILED"

# Aufsteigend nach Auffaelligkeit: der Track erhaelt den schlechteren Schaetzer.
_SEVERITY = (TEMPO_STABLE, TEMPO_STABLE_WITH_OUTLIERS, TEMPO_MULTI_CLUSTER, TEMPO_VARIABLE)

# Dieselbe Grenze, ab der zwei Schaetzungen als verschiedenes Tempo gelten.
TEMPO_TOLERANCE = bpm.AGREE_TOLERANCE
MIN_SEGMENTS = 3
MIN_SHARE = 0.80  # Anteil gueltiger Segmente und Anteil der Hauptgruppe


def _estimator(values: list) -> dict:
    ordered = sorted(values)
    clusters = engine.cluster_values(ordered, TEMPO_TOLERANCE)
    if len(clusters) == 1:
        status = TEMPO_STABLE
    elif sum(len(c) >= 2 for c in clusters) >= 2:
        status = TEMPO_MULTI_CLUSTER
    elif max(len(c) for c in clusters) / len(ordered) >= MIN_SHARE:
        status = TEMPO_STABLE_WITH_OUTLIERS
    else:
        status = TEMPO_VARIABLE
    mid = median(ordered)
    return {"status": status, "median": round(mid, 2), "min": ordered[0], "max": ordered[-1],
            "spread_pct": round((ordered[-1] - ordered[0]) / mid * 100, 1),
            "groups": [{"count": len(c), "bpm": round(median(c), 2)} for c in clusters]}


def classify_tempo(quality: dict) -> dict:
    """Tempo-Stabilitaet eines Segmentergebnisses.

    @example classify_tempo({"status": "STABLE"})["status"]  # TEMPO_INSUFFICIENT
    """
    items = quality.get("segments")
    valid = [s for s in items or [] if s.get("status") == "VALID"]
    out = {"status": TEMPO_INSUFFICIENT, "reason": None, "valid_segments": len(valid),
           "total_segments": len(items or []), "primary": None, "percival": None}
    if quality.get("status") == "FAILED" or (items and all(s.get("status") == "ERROR" for s in items)):
        return {**out, "status": TEMPO_FAILED, "reason": "ANALYSIS_FAILED"}
    if items is None:
        return {**out, "reason": "NO_SEGMENT_VALUES"}
    if valid:
        out["primary"] = _estimator([s["primary"] for s in valid])
        out["percival"] = _estimator([s["percival"] for s in valid])
    reason = None
    if len(valid) < MIN_SEGMENTS:
        reason = "TOO_FEW_SEGMENTS"
    elif len(valid) / len(items) < MIN_SHARE:
        reason = "TOO_MANY_INVALID"
    if reason:
        # Keine Stabilitaet behaupten, auch nicht je Schaetzer.
        for key in ("primary", "percival"):
            if out[key]:
                out[key]["status"] = TEMPO_INSUFFICIENT
        return {**out, "reason": reason}
    out["status"] = max(out["primary"]["status"], out["percival"]["status"], key=_SEVERITY.index)
    return out


def segment_view(quality: Optional[dict]) -> Optional[dict]:
    """Darstellung eines gespeicherten Segmentergebnisses; None ohne aktuelles Ergebnis."""
    if not quality or quality.get("revision") != engine.SEGMENT_ANALYSIS_REVISION:
        return None
    return {"status": quality.get("status"), "segment_count": quality.get("segment_count") or 0,
            "median_ratio": quality.get("median_ratio"), "details_available": "segments" in quality,
            "tempo": classify_tempo(quality), "items": quality.get("segments") or []}
