# services/bpm/tag_verdict.py
# -*- coding: utf-8 -*-
"""
Urteil ueber einen gueltigen, aber unsicher analysierten BPM-Tag (reine Berechnung, liest und schreibt nichts).

Die Pruefstufen der Tag-Pruefung vergleichen den Tag nur mit den beiden groben Schaetzern. Hier zaehlen alle Belege:
eine verwendbare Referenz, sonst der gemessene Takt und die uebliche Tempoebene. Daraus folgt eines von vier Urteilen:

- CONFIRMED  Tag entspricht der Referenz oder der sicheren Empfehlung; niemand muss ihn ansehen
- PLAUSIBLE  der gemessene Takt passt, nur die Zaehlweise (halb oder doppelt) ist weniger sicher
- CHANGE     ein anderer Wert ist wahrscheinlicher: andere Zaehlweise, genauer gemessen oder ein anderer Takt
- OPEN       die Belege reichen nicht aus

Blindtest an 378 unsicher analysierten Tracks mit Referenz (2026-12-27, ohne Blick auf den Tag, hoechstens 2 BPM
Abstand): sichere Empfehlungen 169 von 185 richtig (91 %), mittlere 106 von 137 (77 %). Der Takt selbst stimmte bei
329 von 338 (97 %); die uebrigen Fehler sind Halb/Doppelt. Deshalb aendert kein Urteil von sich aus einen Tag.

Weite Suche an 75 Tracks mit Referenz, aber ohne genauen Messwert: 46 eindeutige Ergebnisse, 45 davon mit dem richtigen
Takt. Dass sie einen ganz anderen Takt nennt als der Hauptschaetzer, kam dabei nur einmal vor, und dort widersprach die
Referenz. Ein anderer Takt wird deshalb nur einzeln vorgeschlagen, nie fuer die Sammeluebernahme.
"""

from __future__ import annotations

from typing import Optional

from services.bpm import engine, fine_tempo
from services.bpm import recommendation as rec
from services.bpm import reference_compare as rcmp

CONFIRMED, PLAUSIBLE, CHANGE, OPEN = "CONFIRMED", "PLAUSIBLE", "CHANGE", "OPEN"
STATES = (CHANGE, PLAUSIBLE, OPEN, CONFIRMED)

# Woher der Takt stammt
PULSE_FINE = "FINE"              # Feinmessung mit allen Belegen
PULSE_WIDE = "WIDE"              # eindeutige weite Suche
PULSE_ESTIMATORS = "ESTIMATORS"  # beide Schaetzer nennen dasselbe Tempo
PULSE_RATIO = "RATIO"            # beide Schaetzer nennen denselben Takt im Verhaeltnis 2:1

# Gruende, die es nur hier gibt; die uebrigen stammen aus recommendation.py
BASIS_REFERENCE_NEAR = "REFERENCE_NEAR"
BASIS_NO_PULSE = "NO_PULSE"      # Schaetzer uneinig, weite Suche fehlt noch
BASIS_NO_BEAT = "NO_BEAT"        # auch die weite Suche fand keinen eindeutigen Takt
BASIS_OTHER_PULSE = "OTHER_PULSE"
BASIS_IMPRECISE = "IMPRECISE"

SAME, HALF, DOUBLE, OTHER = "SAME", "HALF", "DOUBLE", "OTHER"
_FACTORS = ((SAME, 1), (HALF, 0.5), (DOUBLE, 2))

ESTIMATOR_TOLERANCE = 0.03
MEASURED_TOLERANCE = 0.5  # Rundung auf die ganze Zahl im Tag
WIDE_MIN_SHARPNESS = 5.0  # ab hier 45 von 46 richtig; strenger (8,0) 42 von 43


def relation(value: Optional[float], tag: float, tolerance: Optional[float] = None) -> Optional[str]:
    """Meint `value` das Tempo des Tags, das halbe, das doppelte oder etwas anderes?

    @example relation(78.0, 156)  # HALF
    """
    if not value or not tag:
        return None
    for name, factor in _FACTORS:
        limit = ESTIMATOR_TOLERANCE * tag * factor if tolerance is None else tolerance * max(1, factor)
        if abs(value - tag * factor) <= limit:
            return name
    return OTHER


def pulse(analysis: dict, fine: Optional[dict]) -> tuple:
    """(Tempo auf der Ebene 83,5 bis 167, Herkunft) aus dem staerksten vorhandenen Beleg, sonst (None, None)."""
    for value, source in ((fine_tempo.exact_bpm(fine), PULSE_FINE), (fine_tempo.wide_bpm(fine, WIDE_MIN_SHARPNESS), PULSE_WIDE)):
        if value:
            return fine_tempo.unambiguous(value), source
    primary, secondary = analysis.get("raw_bpm"), analysis.get("secondary_bpm")
    between = relation(secondary, primary) if primary and secondary else None
    if between == SAME:
        return fine_tempo.unambiguous(primary), PULSE_ESTIMATORS
    if between in (HALF, DOUBLE):
        return fine_tempo.unambiguous(primary), PULSE_RATIO
    return None, None


def _expected(value: float, source: str, quality: Optional[dict]) -> dict:
    """Uebliche Tempoebene dieses Takts, ohne den Tag zu kennen."""
    levels = fine_tempo.usual_levels(value)
    out = ({"bpm": levels[0], "certainty": rec.HIGH, "basis": rec.BASIS_EXACT} if len(levels) == 1
           else rec.level_recommendation(*levels, quality))
    if source == PULSE_RATIO and out["certainty"] == rec.HIGH:
        return {**out, "certainty": rec.MEDIUM}  # nur grobe Werte im Verhaeltnis 2:1, wenige Vergleichsfaelle
    return out


def _segments(tag: int, quality: Optional[dict]) -> Optional[dict]:
    """Je Abschnitt, ob mindestens ein Schaetzer den Takt des Tags trifft (None: nicht auswertbar)."""
    if not quality or quality.get("revision") != engine.SEGMENT_ANALYSIS_REVISION or not quality.get("segments"):
        return None
    fits = [any(relation(s.get(k), tag) in (SAME, HALF, DOUBLE) for k in ("primary", "percival"))
            if s.get("status") == "VALID" else None for s in quality["segments"]]
    return {"fits": fits, "matching": sum(f is True for f in fits), "valid": sum(f is not None for f in fits)}


def _by_reference(tag: int, reference: dict, confirmed_by_estimator: bool) -> dict:
    value = reference["bpm"]
    rel = rcmp.pair_relation(value, tag)
    if rel == rcmp.REL_MATCH:
        return {"state": CONFIRMED, "bpm": tag, "certainty": rec.HIGH, "basis": rec.BASIS_REFERENCE}
    if rel == rcmp.REL_SMALL:
        return {"state": PLAUSIBLE, "bpm": tag, "certainty": rec.MEDIUM, "basis": BASIS_REFERENCE_NEAR}
    if rel == rcmp.REL_HALF_DOUBLE and abs(value - round(value)) < 0.01:
        return {"state": CHANGE, "bpm": int(round(value)), "basis": rec.BASIS_REFERENCE,
                "certainty": rec.HIGH if confirmed_by_estimator else rec.MEDIUM}
    return {"state": OPEN, "bpm": None, "certainty": None, "basis": rec.BASIS_REFERENCE_CONFLICT}


def _by_measurement(tag: int, value: Optional[float], source: Optional[str], quality: Optional[dict]) -> dict:
    nothing = {"state": OPEN, "bpm": None, "certainty": None}
    if value is None:
        return {**nothing, "basis": BASIS_NO_PULSE}
    measured = source in (PULSE_FINE, PULSE_WIDE)
    if not any(relation(value * k, tag, MEASURED_TOLERANCE if measured else None) == SAME for k in (0.25, 0.5, 1, 2)):
        return _corrected(tag, value, _expected(value, source, quality)) if measured else {**nothing, "basis": BASIS_OTHER_PULSE}
    expected = _expected(value, source, quality)
    if expected["bpm"] is None:
        return {"state": PLAUSIBLE, "bpm": tag, "certainty": None, "basis": expected["basis"]}
    same = relation(expected["bpm"], tag) == SAME
    state = CHANGE if not same else CONFIRMED if expected["certainty"] == rec.HIGH else PLAUSIBLE
    return {"state": state, "bpm": tag if same else expected["bpm"],
            "certainty": expected["certainty"], "basis": expected["basis"]}


def _corrected(tag: int, value: float, expected: dict) -> dict:
    """Vorschlag, wenn der gemessene Takt den Tag nicht trifft: wenige BPM daneben oder ein ganz anderer Takt."""
    near = fine_tempo.on_level_of(value, tag)
    other_level = expected["certainty"] == rec.HIGH and relation(expected["bpm"], tag) != SAME
    if near is not None and not other_level:
        return {"state": CHANGE, "bpm": near, "certainty": rec.MEDIUM, "basis": BASIS_IMPRECISE}
    basis = expected["basis"] if near is not None else BASIS_OTHER_PULSE
    if expected["bpm"] is None:
        return {"state": OPEN, "bpm": None, "certainty": None, "basis": basis}
    return {"state": CHANGE, "bpm": expected["bpm"], "certainty": rec.MEDIUM, "basis": basis}


def judge(tag: int, analysis: dict, fine: Optional[dict], reference: Optional[dict] = None) -> dict:
    """Urteil samt Belegen fuer einen Tag. `reference` nur, wenn sie eindeutig oder bestaetigt ist.

    Liefert state, bpm (empfohlener Wert), certainty, basis, pulse, evidence und segments."""
    value, source = pulse(analysis, fine)
    quality = analysis.get("segment_quality")
    if reference is not None:
        supported = rcmp.pair_relation(reference["bpm"], analysis.get("secondary_bpm")) in (rcmp.REL_MATCH, rcmp.REL_SMALL)
        out = _by_reference(tag, reference, supported)
    else:
        out = _by_measurement(tag, value, source, quality)
        if value is None and fine_tempo.has_wide(fine):
            out["basis"] = BASIS_NO_BEAT
    measured = value if source in (PULSE_FINE, PULSE_WIDE) else None
    return {**out, "pulse": source, "segments": _segments(tag, quality), "evidence": {
        "measured": _evidence(measured, tag), "primary": _evidence(analysis.get("raw_bpm"), tag),
        "secondary": _evidence(analysis.get("secondary_bpm"), tag)}}


def _evidence(value: Optional[float], tag: int) -> dict:
    return {"bpm": None if value is None else round(value, 1), "relation": relation(value, tag)}


def measured_options(tag: int, fine: Optional[dict]) -> list:
    """Werte, die der gemessene Takt fuer diesen Tag zulaesst: die ueblichen Tempoebenen und der genaue
    Wert auf der Ebene des Tags. Leer ohne Messung."""
    value, _ = pulse({}, fine)
    if value is None:
        return []
    near = fine_tempo.on_level_of(value, tag)
    return sorted({*fine_tempo.usual_levels(value), *([] if near is None else [near])})
