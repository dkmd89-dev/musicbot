# services/bpm/fine_tempo.py
# -*- coding: utf-8 -*-
"""
BPM Analyzer - Feinmessung des Tempos ueber den ganzen Track (reine Berechnung).

Die Essentia-Schaetzer treffen die Groessenordnung, liegen aber oft 1 bis 3 BPM neben dem wahren
Wert. Hier wird das Tempo gesucht, dessen Raster ueber den gesamten Track am besten zu den
Anschlaegen passt: Schon 0,1 BPM Abweichung verschieben das Raster nach drei Minuten um einen
Drittelschlag, falsche Werte heben sich dadurch selbst auf.

Gemessen an 388 Tracks mit Referenz (2026-12-26, Halb/Doppelt ausgeklammert): auf die ganze Zahl
genau 57 % beim Hauptschaetzer, 81 % bei der Feinmessung, 86 % bei `exact_bpm`.
Ob der langsame oder schnelle Wert gemeint ist, entscheidet die Feinmessung nicht.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

FINE_REVISION = 1
SEARCH_RANGE = 0.04        # Suche hoechstens 4 % um den Schaetzwert
MIN_SHARPNESS = 8.0        # Spitze gegenueber dem Mittel der Umgebung
MAX_INTEGER_DISTANCE = 0.06
MAX_HALF_DIFFERENCE = 0.15  # erste gegen zweite Trackhaelfte
MAX_ESTIMATOR_DIFFERENCE = 0.1
UNAMBIGUOUS_FROM, UNAMBIGUOUS_TO = 83.5, 167.0  # eine Tempoebene, jeder Wert kommt genau einmal vor
BOTH_LEVELS_FROM = 120   # darunter wich die Referenz in keinem von 84 Faellen auf Halb/Doppelt aus

_HOP, _FRAME, _CHUNK = 256, 1024, 4000
_BANDS_HZ = (0, 150, 400, 1000, 2500, 6000, 11026)


def onset_envelope(audio, sample_rate: int) -> tuple:
    """(Anschlagsstaerke, Bilder je Sekunde) ueber sechs gleich gewichtete Frequenzbaender."""
    x = np.asarray(audio, dtype="f4")
    x = x[: len(x) // 2 * 2].reshape(-1, 2).mean(axis=1)
    rate = sample_rate / 2
    window = np.hanning(_FRAME).astype("f4")
    freqs = np.fft.rfftfreq(_FRAME, 1 / rate)
    bands = [(freqs >= lo) & (freqs < hi) for lo, hi in zip(_BANDS_HZ, _BANDS_HZ[1:])]
    count = (len(x) - _FRAME) // _HOP
    flux, last = [], None
    for start in range(0, count, _CHUNK):
        idx = np.arange(start, min(start + _CHUNK, count))[:, None] * _HOP + np.arange(_FRAME)
        spec = np.log1p(100 * np.abs(np.fft.rfft(x[idx] * window, axis=1)))
        joined = spec if last is None else np.concatenate([last, spec])
        rise = np.maximum(joined[1:] - joined[:-1], 0)
        flux.append(np.stack([rise[:, b].mean(axis=1) for b in bands]))
        last = spec[-1:]
    if not flux:
        return np.zeros(0), rate / _HOP
    env = np.concatenate(flux, axis=1)
    env = (env / (env.std(axis=1, keepdims=True) + 1e-6)).sum(axis=0)
    return env - env.mean(), rate / _HOP


def _grid_fit(env, fps: float, bpms):
    t = np.arange(len(env)) / fps
    return sum(np.abs(np.exp(-2j * np.pi * np.outer(bpms / 60 * h, t)).dot(env)) for h in (1, 2, 4))


def _refine(env, fps: float, around: float) -> tuple:
    coarse = np.arange(around * (1 - SEARCH_RANGE), around * (1 + SEARCH_RANGE), 0.1)
    fit = _grid_fit(env, fps, coarse)
    peak = coarse[fit.argmax()]
    fine = np.arange(peak - 0.12, peak + 0.12, 0.02)
    fine_fit = _grid_fit(env, fps, fine)
    return float(fine[fine_fit.argmax()]), float(fine_fit.max() / (np.median(fit) + 1e-9))


def measure(audio, sample_rate: int, primary: float, secondary: Optional[float]) -> dict:
    """Rohwerte der Feinmessung; bewertet werden sie erst von `exact_bpm`."""
    env, fps = onset_envelope(audio, sample_rate)
    out = {"revision": FINE_REVISION, "bpm": None, "sharpness": None, "second_bpm": None, "halves": None}
    if len(env) < fps * 30 or not np.any(env):
        return out
    bpm, sharpness = _refine(env, fps, primary)
    half = len(env) // 2
    halves = [_refine(part - part.mean(), fps, primary)[0] for part in (env[:half], env[half:])]
    second = _refine(env, fps, secondary)[0] if secondary else None
    return {**out, "bpm": round(bpm, 3), "sharpness": round(sharpness, 2),
            "second_bpm": None if second is None else round(second, 3), "halves": [round(h, 3) for h in halves]}


def exact_bpm(fine: Optional[dict]) -> Optional[float]:
    """Gemessenes Tempo, wenn alle vier Belege stimmen, sonst None: deutliche Spitze, ganze Zahl,
    beide Trackhaelften gleich, zweiter Schaetzer gleich (bis auf Halb/Doppelt)."""
    if not fine or fine.get("revision") != FINE_REVISION or not fine.get("bpm") or not fine.get("second_bpm"):
        return None
    value, second = fine["bpm"], fine["second_bpm"]
    level = unambiguous(value)
    first_half, second_half = fine["halves"]
    if (fine["sharpness"] < MIN_SHARPNESS or abs(level - round(level)) > MAX_INTEGER_DISTANCE
            or abs(first_half - second_half) > MAX_HALF_DIFFERENCE
            or not any(abs(value * k - second) <= MAX_ESTIMATOR_DIFFERENCE * max(1, k) for k in (0.5, 1, 2))):
        return None
    return float(round(level))


def unambiguous(value: float) -> float:
    """Derselbe Puls auf der Ebene von 83,5 bis 167 BPM."""
    while value < UNAMBIGUOUS_FROM:
        value *= 2
    while value >= UNAMBIGUOUS_TO:
        value /= 2
    return value


def usual_levels(exact: float) -> list:
    """[Wert] oder [halber, ganzer Wert], wo beide Zaehlweisen vorkommen."""
    return [int(exact)] if exact < BOTH_LEVELS_FROM else [int(exact / 2 + 0.5), int(exact)]


def on_level_of(exact: float, value: float) -> Optional[int]:
    """Der genaue Wert auf der Tempoebene von `value`; None, wenn beide nicht denselben Puls meinen."""
    near = min((exact * k for k in (0.25, 0.5, 1, 2)), key=lambda v: abs(v - value))
    return int(near + 0.5) if abs(near - value) <= SEARCH_RANGE * value + 0.5 else None
