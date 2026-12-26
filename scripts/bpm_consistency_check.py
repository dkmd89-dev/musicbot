#!/usr/bin/env python3
# scripts/bpm_consistency_check.py
# -*- coding: utf-8 -*-
"""
Unabhaengiger BPM-Konsistenztest (strikt read-only).

Vergleicht die gespeicherten Essentia-Rohwerte (RhythmExtractor2013 und
Percival, aus data/bpm_analysis_cache.json) mit einem zweiten, bewusst anders
gebauten Verfahren:

- anderer Decoder: ffmpeg (mono, 22,05 kHz) statt Essentia-Loader
- anderer Algorithmus: Spektralfluss ueber logarithmische Baender und ein
  Autokorrelations-Tempogramm statt Essentia-Beat-Tracking/Percival
- andere Signalausschnitte: mehrere kurze Fenster ueber den Track verteilt,
  der Anfang (Intro) und das Ende (Outro) bleiben ausgespart

Das Ergebnis ist ein Konsistenztest, KEIN Beweis fuer den musikalisch
richtigen Wert. Das Script schreibt, verschiebt und benennt nichts in der
Musikbibliothek; ffmpeg liest die Originale nur ueber eine Pipe. Vor und nach
dem Lauf werden Groesse, mtime und SHA-256 jeder gelesenen Datei verglichen.

Aufruf (aus dem Repo-Root):

    python3 scripts/bpm_consistency_check.py --out /pfad/ergebnis.json \
        [--n 40] [--seed 20261220] [--control 40]

Es aendert keine Grenzwerte und gibt keinen Track frei.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import subprocess
import sys
from pathlib import Path
from typing import Optional

import numpy as np

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from services.library_repair.bpm_repairs import classify_analysis  # noqa: E402

SR = 22050
N_FFT = 1024
HOP = 256
FRAME_RATE = SR / HOP
SEGMENT_SECONDS = 24.0
SEGMENT_CENTERS = (0.15, 0.32, 0.50, 0.68, 0.85)
BPM_GRID = np.arange(50.0, 220.0 + 1e-9, 0.1)
HARMONIC_LAGS = (1, 2, 3, 4)
# Schwacher Tempo-Prior: bei perfekt regelmaessigen Signalen sind Oktaven ein
# echtes Unentschieden; der Prior (Log-Normalverteilung, sigma in Oktaven) bricht
# nur dieses Unentschieden. Der Wert ohne Prior wird zusaetzlich ausgewiesen.
PRIOR_CENTER_BPM = 110.0
PRIOR_SIGMA_OCTAVES = 1.5
_PRIOR = np.exp(-0.5 * (np.log2(BPM_GRID / PRIOR_CENTER_BPM) / PRIOR_SIGMA_OCTAVES) ** 2)

AGREE_TOL = 0.03
RATIO_TOL = 0.04
MIN_SEGMENT_CONSISTENCY = 0.6

REL_MATCH = "MATCH"
REL_HALF_DOUBLE = "HALF_DOUBLE"
REL_THREE_TWO = "THREE_TWO"
REL_FOUR_THREE = "FOUR_THREE"
REL_DISAGREE = "DISAGREE"
REL_UNCLEAR = "UNCLEAR"
REL_NO_DATA = "NO_DATA"


# --------------------------------------------------------------------------
# Zweites Verfahren
# --------------------------------------------------------------------------

def _band_matrix(n_bins: int) -> np.ndarray:
    """Dreiecksfreie, logarithmisch verteilte Baender (30 Hz - 8 kHz)."""
    edges = np.geomspace(30.0, 8000.0, 25)
    freqs = np.fft.rfftfreq(N_FFT, 1.0 / SR)
    m = np.zeros((len(edges) - 1, n_bins), dtype=np.float32)
    for i in range(len(edges) - 1):
        sel = (freqs >= edges[i]) & (freqs < edges[i + 1])
        if sel.any():
            m[i, sel] = 1.0 / sel.sum()
    return m


_BANDS = _band_matrix(N_FFT // 2 + 1)
_WINDOW = np.hanning(N_FFT).astype(np.float32)


def onset_envelope(samples: np.ndarray) -> np.ndarray:
    """Spektralfluss: halbwellen-gleichgerichtete Differenz der log-Bandenergie."""
    x = np.asarray(samples, dtype=np.float32)
    if len(x) < N_FFT * 4:
        return np.zeros(0, dtype=np.float32)
    n_frames = 1 + (len(x) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n_frames)[:, None]
    spec = np.abs(np.fft.rfft(x[idx] * _WINDOW, axis=1))
    bands = np.log1p(100.0 * (spec @ _BANDS.T))
    flux = np.maximum(0.0, np.diff(bands, axis=0)).sum(axis=1)
    win = int(0.5 * FRAME_RATE)
    kernel = np.ones(win) / win
    flux = flux - np.convolve(flux, kernel, mode="same")
    return np.maximum(flux, 0.0).astype(np.float32)


def tempo_score(env: np.ndarray) -> Optional[np.ndarray]:
    """Score je BPM der Rasterung BPM_GRID (None bei zu kurzem/stillem Signal).

    Autokorrelation der Huellkurve; der Score eines Tempos ist der Mittelwert
    der Autokorrelation an den ersten vier Vielfachen der Schlagperiode. Das
    schaerft die Aufloesung gegenueber einem einzelnen Lag."""
    if len(env) < int(8 * FRAME_RATE) or not np.any(env > 0):
        return None
    n = len(env)
    size = 1 << (2 * n - 1).bit_length()
    f = np.fft.rfft(env - env.mean(), size)
    acf = np.fft.irfft(f * np.conj(f), size)[:n]
    acf = acf / (n - np.arange(n))
    if acf[0] <= 0:
        return None
    acf = acf / acf[0]
    max_lag = int(12 * FRAME_RATE)
    acf = acf[: min(n, max_lag)]
    lags = 60.0 * FRAME_RATE / BPM_GRID
    score = np.zeros(len(BPM_GRID))
    used = np.zeros(len(BPM_GRID))
    for k in HARMONIC_LAGS:
        pos = lags * k
        ok = pos < len(acf) - 1
        score[ok] += np.interp(pos[ok], np.arange(len(acf)), acf)
        used[ok] += 1
    with np.errstate(invalid="ignore", divide="ignore"):
        score = np.where(used > 0, score / np.maximum(used, 1), 0.0)
    return score


def _fold(a: float, ref: float) -> float:
    """Oktavgefaltetes Verhaeltnis a/ref im Bereich [0.75, 1.5)."""
    r = a / ref
    while r >= 1.5:
        r /= 2.0
    while r < 0.75:
        r *= 2.0
    return r


def estimate_tempo(segments: list) -> dict:
    """Zweites Verfahren ueber mehrere Ausschnitte (float32-Mono, SR).

    Liefert den aggregierten Wert (Summe der Segment-Scores), die Werte je
    Segment und den Anteil der Segmente, die mit dem Aggregat uebereinstimmen
    (Streuung/Konsistenz des zweiten Verfahrens selbst)."""
    scores, per_seg = [], []
    for seg in segments:
        s = tempo_score(onset_envelope(seg))
        if s is None:
            continue
        scores.append(s)
        per_seg.append(float(BPM_GRID[int(np.argmax(s * _PRIOR))]))
    if not scores:
        return {"bpm": None, "bpm_no_prior": None, "segments": [], "consistency": 0.0,
                "scores": None}
    total = np.sum(scores, axis=0)
    bpm = float(BPM_GRID[int(np.argmax(total * _PRIOR))])
    raw = float(BPM_GRID[int(np.argmax(total))])
    agree = sum(1 for b in per_seg if abs(b - bpm) / bpm <= AGREE_TOL)
    return {
        "bpm": round(bpm, 1),
        "bpm_no_prior": round(raw, 1),
        "segments": [round(b, 1) for b in per_seg],
        "consistency": round(agree / len(per_seg), 2),
        "scores": total,
    }


def support_at(scores: Optional[np.ndarray], bpm: float) -> Optional[float]:
    """Score beim Kandidaten relativ zum Maximum (1.0 = Kandidat ist Spitze)."""
    if scores is None or not np.max(scores) > 0 or not (BPM_GRID[0] <= bpm <= BPM_GRID[-1]):
        return None
    i = int(round((bpm - BPM_GRID[0]) / 0.1))
    window = scores[max(0, i - 15): i + 16]
    return round(float(np.max(window) / np.max(scores)), 2)


def relation(candidate: float, second: Optional[float], consistency: float) -> str:
    """Beziehung des zweiten Verfahrens zum Kandidaten (Essentia)."""
    if second is None:
        return REL_NO_DATA
    if consistency < MIN_SEGMENT_CONSISTENCY:
        return REL_UNCLEAR
    ratio = second / candidate
    if abs(ratio - 1.0) <= AGREE_TOL:
        return REL_MATCH
    if abs(ratio - 2.0) <= 2.0 * RATIO_TOL or abs(ratio - 0.5) <= 0.5 * RATIO_TOL * 2:
        return REL_HALF_DOUBLE
    if abs(ratio - 1.5) <= 1.5 * RATIO_TOL or abs(ratio - 2.0 / 3.0) <= RATIO_TOL:
        return REL_THREE_TWO
    if abs(ratio - 4.0 / 3.0) <= 4.0 / 3.0 * RATIO_TOL or abs(ratio - 0.75) <= 0.75 * RATIO_TOL:
        return REL_FOUR_THREE
    return REL_DISAGREE


# --------------------------------------------------------------------------
# Dekodierung (read-only)
# --------------------------------------------------------------------------

def decode_segment(path: Path, start: float, seconds: float) -> np.ndarray:
    """Dekodiert einen Ausschnitt per ffmpeg-Pipe; die Datei wird nur gelesen."""
    cmd = [
        "ffmpeg", "-nostdin", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{seconds:.3f}",
        "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-",
    ]
    res = subprocess.run(cmd, capture_output=True, timeout=90, check=False)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.decode("utf-8", "replace")[:200] or "ffmpeg-Fehler")
    return np.frombuffer(res.stdout, dtype=np.float32)


def segment_starts(duration: float) -> list:
    """Startzeiten der Ausschnitte: um feste Anteile der Spieldauer zentriert,
    Intro/Outro (je 8 %) bleiben ausgespart."""
    seg = min(SEGMENT_SECONDS, max(10.0, duration * 0.25))
    lo, hi = duration * 0.08, duration * 0.92
    starts = []
    for c in SEGMENT_CENTERS:
        s = duration * c - seg / 2
        s = min(max(s, lo), max(lo, hi - seg))
        starts.append(round(max(s, 0.0), 2))
    return sorted(set(starts)), seg


# --------------------------------------------------------------------------
# Stichprobe
# --------------------------------------------------------------------------

def fingerprint(path: Path) -> dict:
    st = path.stat()
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": h.hexdigest()}


def tempo_class(bpm: float) -> int:
    return 0 if bpm < 95 else (1 if bpm < 125 else 2)


def stratified_sample(rows: list, n: int, seed: int) -> list:
    """Geschichtete, reproduzierbare Stichprobe.

    Schichten: Confidence-Terzil x Tempoklasse (<95, 95-125, >=125 BPM).
    Proportionale Zuteilung (Largest Remainder), Auswahl je Schicht mit
    random.Random(seed) aus der nach `rel` sortierten Schicht."""
    rows = sorted(rows, key=lambda r: r["rel"])
    by_conf = sorted(rows, key=lambda r: (r["confidence"], r["rel"]))
    third = len(by_conf) / 3.0
    for i, r in enumerate(by_conf):
        r["conf_tercile"] = min(2, int(i // third))
    strata = {}
    for r in rows:
        strata.setdefault((r["conf_tercile"], tempo_class(r["primary"])), []).append(r)
    total = len(rows)
    quotas = {k: n * len(v) / total for k, v in strata.items()}
    alloc = {k: int(q) for k, q in quotas.items()}
    rest = n - sum(alloc.values())
    for k in sorted(quotas, key=lambda k: (-(quotas[k] - alloc[k]), k))[:rest]:
        alloc[k] += 1
    rng = random.Random(seed)
    picked = []
    for k in sorted(strata):
        pool = strata[k]
        picked += rng.sample(pool, min(alloc[k], len(pool)))
    return sorted(picked, key=lambda r: r["rel"])


def load_groups(repo: Path) -> tuple:
    """(Gruppe 185 offen, Kontrollgruppe aus bestaetigten Journal-Schreibungen)."""
    scan = json.loads((repo / "data" / "bpm_scan.json").read_text("utf-8"))
    cache = json.loads((repo / "data" / "bpm_analysis_cache.json").read_text("utf-8"))["entries"]
    root = Path(scan["library_root"])
    states = {t["rel"]: t["existing_state"] for t in scan["tracks"]}
    written = set()
    for line in (repo / "data" / "library_repair_journal.jsonl").read_text("utf-8").splitlines():
        try:
            j = json.loads(line)
        except ValueError:
            continue
        if j.get("action") == "BPM_WRITE" and j.get("status") == "SUCCESS" and not j.get("dry_run"):
            decision = (j.get("after") or {}).get("decision") or {}
            if decision.get("source") == "undo":
                written.discard(j["file"])  # rueckgaengig gemacht, kein bestaetigter Wert mehr
            else:
                written.add(j["file"])

    def row(rel, e):
        r = e["raw"]
        return {
            "rel": rel, "path": str(root / rel), "primary": r["primary"],
            "secondary": r["secondary"], "confidence": r["confidence"],
            "beat_cv": r["beat_cv"], "duration": r["duration"],
        }

    open_group, control = [], []
    for rel, e in cache.items():
        if not e.get("ok") or not e.get("raw"):
            continue
        r = e["raw"]
        if rel in written:
            control.append(row(rel, e))
            continue
        if states.get(rel) != "MISSING" or r.get("secondary") is None:
            continue
        v = classify_analysis(r["primary"], r["confidence"], r["secondary"], r["beat_cv"])
        if v.status != "LOW_CONFIDENCE":
            continue
        if abs(r["primary"] - r["secondary"]) / r["primary"] > 0.04:
            continue
        if abs(r["primary"] - r["secondary"]) <= 0.5 and r["confidence"] < 1.5:
            open_group.append(row(rel, e))
    return open_group, control


def analyse_track(row: dict) -> dict:
    path = Path(row["path"])
    out = dict(row)
    before = fingerprint(path)
    try:
        starts, seg = segment_starts(row["duration"])
        segments = [decode_segment(path, s, seg) for s in starts]
        est = estimate_tempo(segments)
        scores = est.pop("scores")
        out.update(second=est["bpm"], second_no_prior=est["bpm_no_prior"], second_segments=est["segments"],
                   second_consistency=est["consistency"],
                   segment_relations=[relation(row["primary"], b, 1.0) for b in est["segments"]],
                   segment_starts=starts, segment_seconds=seg,
                   support_primary=support_at(scores, row["primary"]),
                   relation=relation(row["primary"], est["bpm"], est["consistency"]),
                   error=None)
        if est["bpm"]:
            out["delta_bpm"] = round(est["bpm"] - row["primary"], 2)
            out["delta_pct"] = round(100 * (est["bpm"] - row["primary"]) / row["primary"], 2)
    except Exception as exc:  # Einzelfehler sind Daten, kein Abbruch
        out.update(second=None, relation=REL_NO_DATA, error=f"{type(exc).__name__}: {exc}")
    after = fingerprint(path)
    out["unchanged"] = before == after
    out["sha256"] = before["sha256"]
    return out


def summarize(results: list) -> dict:
    counts = {}
    for r in results:
        counts[r["relation"]] = counts.get(r["relation"], 0) + 1
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--control", type=int, default=40)
    ap.add_argument("--seed", type=int, default=20261220)
    ap.add_argument("--repo", default=str(REPO))
    args = ap.parse_args(argv)

    open_group, control = load_groups(Path(args.repo))
    sample = stratified_sample(open_group, args.n, args.seed)
    ctrl = stratified_sample(control, args.control, args.seed) if args.control else []
    print(f"Gruppe: {len(open_group)} | Stichprobe: {len(sample)} | "
          f"Kontrolle: {len(ctrl)} von {len(control)}", flush=True)

    result = {"seed": args.seed, "group_size": len(open_group), "control_pool": len(control),
              "sample": [], "control": []}
    for key, rows in (("sample", sample), ("control", ctrl)):
        for i, row in enumerate(rows, 1):
            res = analyse_track(row)
            result[key].append(res)
            print(f"[{key} {i}/{len(rows)}] {res['relation']:<11} {row['primary']:.1f} -> "
                  f"{res.get('second')}  {row['rel']}", flush=True)
    result["summary"] = {"sample": summarize(result["sample"]),
                         "control": summarize(result["control"])}
    result["all_unchanged"] = all(r["unchanged"] for r in result["sample"] + result["control"])
    Path(args.out).write_text(json.dumps(result, indent=1, ensure_ascii=False), "utf-8")
    print(json.dumps(result["summary"], ensure_ascii=False), "unveraendert:", result["all_unchanged"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
