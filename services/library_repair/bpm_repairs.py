# services/library_repair/bpm_repairs.py
# -*- coding: utf-8 -*-
"""
BPM-Domain (rein, kein I/O) fuer den Control-Center-Bereich
Music Intelligence -> BPM Analyzer.

Drei Entscheidungen, jeweils als reine Funktion:

1. classify_existing()  - ist der vorhandene tmpo-Wert fehlend, ungueltig
   oder gueltig?
2. classify_analysis()  - ist das Analyseergebnis verlaesslich, mehrdeutig
   (Half-/Double-Time), unsicher oder unplausibel?
3. plan_bpm_action()    - welcher Issue-Code und welche Aktion folgen daraus?

Leitlinien:
- Ein erkannter Wert gilt nie automatisch als sicher. Nur der Status
  STATUS_OK traegt einen vorgeschlagenen Wert (`bpm`).
- Es gibt KEINE automatische Verdopplung oder Halbierung. Bei einem
  2:1-Verhaeltnis der beiden Schaetzer werden beide Kandidaten angeboten und
  der Benutzer entscheidet pro Track.
- Ein vorhandener gueltiger Wert wird nie ueberschrieben, ausser der Benutzer
  bestaetigt einen BPM_DISAGREEMENT-Fall einzeln (ACTION_OVERRIDE_REVIEW).

Die BPM-Codes sind bewusst KEINE Health-Issue-Codes: services/library_health/
und die Planner-REGISTRY bleiben unveraendert.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

# ── Wertebereiche ────────────────────────────────────────────────────────
# Gueltiger tmpo-Bereich (Ganzzahl). tmpo ist ein 16-Bit-Integer-Atom, daher
# wird ein erkannter Dezimalwert auf die naechste ganze Zahl gerundet.
BPM_MIN = 30
BPM_MAX = 300
# Plausibilitaetsbereich einer ANALYSE (enger als der Atom-Bereich: Musik
# ausserhalb davon ist praktisch immer ein Erkennungsfehler).
PLAUSIBLE_MIN = 40.0
PLAUSIBLE_MAX = 250.0

# Essentia-Skala der multifeature-Confidence: 0 bis ca. 5,3; unter 1,5 gilt
# sie laut Essentia-Doku als niedrig bis schwach.
MIN_CONFIDENCE = 1.5
# Variationskoeffizient der Beat-Abstaende: darueber ist der Puls instabil.
MAX_BEAT_CV = 0.08
# Zwei Schaetzer gelten als einig bei hoechstens 4 % Abweichung.
AGREE_TOLERANCE = 0.04
# Verhaeltnis 2:1 (Half-/Double-Time) mit 6 % Toleranz.
HALF_DOUBLE_TOLERANCE = 0.06
# Vorhandener Wert und Analyse gelten als konsistent bis max(2 BPM, 3 %).
CONSISTENT_ABS = 2.0
CONSISTENT_REL = 0.03

# ── Issue-Codes ──────────────────────────────────────────────────────────
CODE_MISSING = "BPM_MISSING"
CODE_INVALID = "BPM_INVALID"
CODE_ANALYSIS_FAILED = "BPM_ANALYSIS_FAILED"
CODE_DISAGREEMENT = "BPM_DISAGREEMENT"
BPM_ISSUE_CODES = frozenset({CODE_MISSING, CODE_INVALID, CODE_ANALYSIS_FAILED, CODE_DISAGREEMENT})

# ── Zustand des vorhandenen Werts ────────────────────────────────────────
EXISTING_MISSING = "MISSING"
EXISTING_INVALID = "INVALID"
EXISTING_VALID = "VALID"

# ── Analyse-Status ───────────────────────────────────────────────────────
STATUS_OK = "OK"
STATUS_LOW_CONFIDENCE = "LOW_CONFIDENCE"
STATUS_HALF_DOUBLE = "HALF_DOUBLE_AMBIGUOUS"
STATUS_IMPLAUSIBLE = "IMPLAUSIBLE"
STATUS_FAILED = "FAILED"

# ── Aktionen ─────────────────────────────────────────────────────────────
ACTION_NONE = "NONE"
ACTION_SET = "SET_BPM"                       # sicher, Sammelfreigabe erlaubt
ACTION_REVIEW = "REVIEW_REQUIRED"            # unsicher, nur einzeln
ACTION_OVERRIDE_REVIEW = "OVERRIDE_REVIEW"   # gueltiger Wert, nur einzeln + Bestaetigung


@dataclass(frozen=True)
class ExistingBpm:
    state: str
    value: Optional[int] = None


@dataclass(frozen=True)
class AnalysisVerdict:
    status: str
    bpm: Optional[int]                 # nur bei STATUS_OK gesetzt
    candidates: list = field(default_factory=list)
    reason: str = ""


@dataclass(frozen=True)
class BpmProposal:
    issue_code: Optional[str]
    action: str
    proposed_bpm: Optional[int] = None
    candidates: list = field(default_factory=list)
    bulk_eligible: bool = False
    requires_single_confirmation: bool = False
    reason: str = ""


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def classify_existing(raw) -> ExistingBpm:
    """`raw` ist die mutagen-Liste des tmpo-Atoms (oder None/leer)."""
    if raw is None:
        return ExistingBpm(EXISTING_MISSING)
    values = list(raw)
    if not values:
        return ExistingBpm(EXISTING_MISSING)
    if not all(_is_int(v) and BPM_MIN <= v <= BPM_MAX for v in values):
        return ExistingBpm(EXISTING_INVALID)
    if len(set(values)) != 1:
        return ExistingBpm(EXISTING_INVALID)
    return ExistingBpm(EXISTING_VALID, values[0])


def _finite(value) -> bool:
    try:
        return value is not None and math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _plausible(value) -> bool:
    return _finite(value) and PLAUSIBLE_MIN <= float(value) <= PLAUSIBLE_MAX


def _round(value: float) -> int:
    return int(round(float(value)))


def classify_analysis(
    primary, confidence, secondary=None, beat_cv=None
) -> AnalysisVerdict:
    """Bewertet das Ergebnis zweier unabhaengiger Schaetzer.

    `primary`   BPM des Hauptschaetzers (Essentia multifeature)
    `confidence` Confidence des Hauptschaetzers
    `secondary` BPM des Zweitschaetzers (Percival) oder None
    `beat_cv`   Variationskoeffizient der Beat-Abstaende oder None
    """
    if not _plausible(primary):
        return AnalysisVerdict(
            STATUS_IMPLAUSIBLE, None, [],
            f"Erkannter Wert {primary!r} liegt ausserhalb von "
            f"{PLAUSIBLE_MIN:.0f}-{PLAUSIBLE_MAX:.0f} BPM.",
        )
    p = float(primary)

    if _plausible(secondary):
        s = float(secondary)
        ratio = max(p, s) / min(p, s)
        if abs(ratio - 2.0) <= 2.0 * HALF_DOUBLE_TOLERANCE:
            cands = sorted({_round(p), _round(s)})
            return AnalysisVerdict(
                STATUS_HALF_DOUBLE, None, cands,
                f"Die Schaetzer liefern {p:.1f} und {s:.1f} BPM (Verhaeltnis 2:1) - "
                "Half-/Double-Time moeglich, bitte manuell waehlen.",
            )
        if abs(p - s) / p > AGREE_TOLERANCE:
            cands = sorted({_round(p), _round(s)})
            return AnalysisVerdict(
                STATUS_LOW_CONFIDENCE, None, cands,
                f"Die Schaetzer sind uneinig ({p:.1f} gegen {s:.1f} BPM).",
            )

    conf = float(confidence) if _finite(confidence) else 0.0
    if conf < MIN_CONFIDENCE:
        return AnalysisVerdict(
            STATUS_LOW_CONFIDENCE, None, [_round(p)],
            f"Confidence {conf:.2f} liegt unter {MIN_CONFIDENCE}.",
        )
    if _finite(beat_cv) and float(beat_cv) > MAX_BEAT_CV:
        return AnalysisVerdict(
            STATUS_LOW_CONFIDENCE, None, [_round(p)],
            f"Unregelmaessiger Puls (Beat-Streuung {float(beat_cv):.3f}).",
        )
    return AnalysisVerdict(
        STATUS_OK, _round(p), [_round(p)],
        f"Eindeutig: {p:.1f} BPM bei Confidence {conf:.2f}.",
    )


def allowed_new_values(verdict: AnalysisVerdict) -> list:
    """Werte, die ein Benutzer fuer diese Analyse ueberhaupt freigeben darf.
    Der Server prueft jede Freigabe gegen diese Liste (nie dem Client trauen)."""
    if verdict.status == STATUS_OK:
        return [verdict.bpm]
    if verdict.status in (STATUS_HALF_DOUBLE, STATUS_LOW_CONFIDENCE):
        return [c for c in verdict.candidates if BPM_MIN <= c <= BPM_MAX]
    return []


def is_consistent(existing: int, analysed: int) -> bool:
    return abs(existing - analysed) <= max(CONSISTENT_ABS, CONSISTENT_REL * analysed)


def plan_bpm_action(
    existing: ExistingBpm,
    verdict: Optional[AnalysisVerdict],
    *,
    analysis_failed: bool,
) -> BpmProposal:
    """Leitet Issue-Code und Aktion ab. Aendert nie etwas selbst."""
    if analysis_failed:
        return BpmProposal(
            CODE_ANALYSIS_FAILED, ACTION_NONE,
            reason="Die Analyse ist fehlgeschlagen (beschaedigte oder nicht unterstuetzte Datei).",
        )

    if existing.state in (EXISTING_MISSING, EXISTING_INVALID):
        code = CODE_MISSING if existing.state == EXISTING_MISSING else CODE_INVALID
        if verdict is None:
            return BpmProposal(code, ACTION_NONE, reason="Noch nicht analysiert.")
        if verdict.status == STATUS_OK:
            return BpmProposal(
                code, ACTION_SET, verdict.bpm, list(verdict.candidates),
                bulk_eligible=True, reason=verdict.reason,
            )
        cands = allowed_new_values(verdict)
        if cands:
            return BpmProposal(code, ACTION_REVIEW, None, cands, reason=verdict.reason)
        return BpmProposal(code, ACTION_NONE, reason=verdict.reason)

    # Gueltiger vorhandener Wert: nur ein verlaesslich abweichendes Ergebnis
    # begruendet einen (Einzel-)Vorschlag - Unsicheres nie.
    if verdict is None or verdict.status != STATUS_OK or existing.value is None:
        return BpmProposal(None, ACTION_NONE, reason="Vorhandener Wert bleibt unveraendert.")
    if is_consistent(existing.value, verdict.bpm):
        return BpmProposal(None, ACTION_NONE, reason="Vorhandener Wert passt zur Analyse.")
    return BpmProposal(
        CODE_DISAGREEMENT, ACTION_OVERRIDE_REVIEW, verdict.bpm, list(verdict.candidates),
        requires_single_confirmation=True,
        reason=(
            f"Vorhanden: {existing.value} BPM, analysiert: {verdict.bpm} BPM. "
            + verdict.reason
        ),
    )

