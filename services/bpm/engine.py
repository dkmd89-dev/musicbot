# services/bpm/engine.py
# -*- coding: utf-8 -*-
"""
BPM-Engine: Essentia (lokal, kein Netzwerk, aendert nie eine Audiodatei).

Zwei unabhaengige Schaetzer liefern die Rohwerte, die services/library_repair/
bpm_repairs.py::classify_analysis() bewertet:

- RhythmExtractor2013(method="multifeature") -> BPM, Confidence, Beat-Positionen
- PercivalBpmEstimator                       -> zweiter BPM-Wert

Warum Essentia statt librosa (gemessen auf Python 3.14.4): Essentia liest
M4A/AAC nativ ueber seinen eigenen Loader, librosa/soundfile erkennt M4A nicht
und braucht einen ffmpeg-Umweg plus numba/llvmlite/scipy/scikit-learn.
Essentia steht unter AGPL-3.0; fuer dieses private, nicht verbreitete Projekt
unkritisch (siehe docs/music-intelligence/BPM_ANALYZER.md).

Essentia wird erst beim ersten Aufruf importiert. Fehlt es, meldet
engine_available() False und analyze_file() wirft EngineUnavailableError -
der Rest des Control Centers bleibt lauffaehig.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

# Erhoehen, sobald sich Parameter oder Rohwert-Definition aendern: alle
# Cache-Eintraege mit anderer Revision gelten dann als veraltet.
ANALYSIS_REVISION = 1
SAMPLE_RATE = 44100
# Begrenzt Laufzeit und RAM je Track (ein 8-Minuten-Track braucht sonst
# ca. 440 MB). Ausgewertet werden die ersten 6 Minuten.
MAX_ANALYSIS_SECONDS = 360


class AnalysisError(Exception):
    """Datei nicht lesbar/dekodierbar oder kein Audio."""


class EngineUnavailableError(Exception):
    """Essentia ist nicht installiert oder nicht ladbar."""


@dataclass(frozen=True)
class RawAnalysis:
    primary: float
    confidence: float
    secondary: Optional[float]
    beat_cv: Optional[float]
    duration: float

    def to_dict(self) -> dict:
        return asdict(self)


def _import_essentia():
    import essentia
    import essentia.standard as es

    return essentia, es


def engine_available() -> bool:
    try:
        _import_essentia()
    except Exception:  # noqa: BLE001 - jede Ladeprobleme heisst "nicht verfuegbar"
        return False
    return True


def engine_id() -> str:
    """Eindeutige Kennung der Engine-Version, Teil jedes Cache-Eintrags."""
    try:
        essentia, _ = _import_essentia()
    except Exception:  # noqa: BLE001
        return "essentia-unavailable"
    return f"essentia-{essentia.__version__}"



def _beat_cv(ticks) -> Optional[float]:
    """Variationskoeffizient der Beat-Abstaende (None bei zu wenigen Beats)."""
    if len(ticks) < 5:
        return None
    gaps = [b - a for a, b in zip(ticks[:-1], ticks[1:])]
    mean = sum(gaps) / len(gaps)
    if mean <= 0:
        return None
    return float((sum((g - mean) ** 2 for g in gaps) / len(gaps)) ** 0.5 / mean)


def _finite(value) -> Optional[float]:
    """Gerundeter Zahlenwert oder None; NaN/inf gehoeren nicht in den JSON-Cache."""
    number = float(value)
    return round(number, 4) if number == number and abs(number) != float("inf") else None


def analyze_file(path: Path) -> RawAnalysis:
    """Analysiert EINE Datei rein lesend und liefert Rohwerte."""
    try:
        essentia, es = _import_essentia()
    except Exception as e:  # noqa: BLE001
        raise EngineUnavailableError(f"Essentia nicht verfuegbar: {e!r}") from e

    path = Path(path)
    try:
        if not path.is_file() or path.stat().st_size == 0:
            raise AnalysisError(f"{path.name}: Datei fehlt oder ist leer")
    except OSError as e:
        raise AnalysisError(f"{path.name}: {e}") from e

    essentia.log.infoActive = False
    essentia.log.warningActive = False
    try:
        audio = es.MonoLoader(filename=str(path), sampleRate=SAMPLE_RATE)()
    except Exception as e:  # noqa: BLE001 - Essentia wirft RuntimeError bei defekten Dateien
        raise AnalysisError(f"{path.name}: nicht dekodierbar ({str(e)[:120]})") from e
    audio = audio[: SAMPLE_RATE * MAX_ANALYSIS_SECONDS]
    if len(audio) < SAMPLE_RATE * 5:
        raise AnalysisError(f"{path.name}: weniger als 5 Sekunden Audio")

    try:
        bpm, ticks, confidence, _est, _iv = es.RhythmExtractor2013(method="multifeature")(audio)
        secondary = float(es.PercivalBpmEstimator()(audio))
    except Exception as e:  # noqa: BLE001
        raise AnalysisError(f"{path.name}: Analyse fehlgeschlagen ({str(e)[:120]})") from e

    cv = _beat_cv(ticks)
    return RawAnalysis(
        primary=float(bpm), confidence=float(confidence), secondary=secondary,
        beat_cv=None if cv is None else float(cv), duration=len(audio) / SAMPLE_RATE,
    )


def measure_fine_tempo(path: Path, primary: float, secondary: Optional[float], wide: bool = False) -> dict:
    """Rohwerte der Feinmessung (services/bpm/fine_tempo.py) fuer EINE Datei, rein lesend.
    Mit `wide` folgt die Suche im ganzen Bereich, wenn die Schaetzer zu keinem genauen Wert fuehren."""
    from services.bpm import fine_tempo

    try:
        essentia, es = _import_essentia()
    except Exception as e:  # noqa: BLE001
        raise EngineUnavailableError(f"Essentia nicht verfuegbar: {e!r}") from e
    essentia.log.infoActive = False
    essentia.log.warningActive = False
    try:
        audio = es.MonoLoader(filename=str(path), sampleRate=SAMPLE_RATE)()
    except Exception as e:  # noqa: BLE001
        raise AnalysisError(f"{Path(path).name}: nicht dekodierbar ({str(e)[:120]})") from e
    audio = audio[: SAMPLE_RATE * MAX_ANALYSIS_SECONDS]
    fine = fine_tempo.measure(audio, SAMPLE_RATE, primary, secondary)
    if wide and fine_tempo.exact_bpm(fine) is None:
        fine["wide"] = fine_tempo.measure_wide(audio, SAMPLE_RATE)
    return fine


# Separate Segmentrevision: Full-Track-Analyse-Revision bleibt unveraendert.
SEGMENT_ANALYSIS_REVISION = 1
SEGMENT_WINDOW_SECONDS = 60
SEGMENT_HOP_SECONDS = 30
SEGMENT_RATIO_TOLERANCE = 0.03


def cluster_values(values: list[float], tolerance: float) -> list[list[float]]:
    """Gruppiert aufsteigend sortierte Werte; Bezug ist der kleinste Wert der Gruppe."""
    clusters: list[list[float]] = []
    for value in values:
        if not clusters or value / clusters[-1][0] > 1.0 + tolerance:
            clusters.append([value])
        else:
            clusters[-1].append(value)
    return clusters


def classify_segment_ratios(ratios: list[float]) -> dict:
    values = sorted(float(x) for x in ratios if x is not None and 0 < float(x) < float("inf"))
    n = len(values)
    clusters = cluster_values(values, SEGMENT_RATIO_TOLERANCE)
    largest = max((len(c) for c in clusters), default=0)
    if n < 3:
        status = "INSUFFICIENT"
    elif len(clusters) == 1:
        status = "STABLE"
    elif sum(len(c) >= 2 for c in clusters) >= 2:
        status = "MULTI_CLUSTER"
    elif largest / n >= 0.80:
        status = "STABLE_WITH_OUTLIERS"
    else:
        status = "UNSTABLE"
    med = (values[n // 2] if n % 2 else (values[n // 2 - 1] + values[n // 2]) / 2) if n else None
    return {
        "revision": SEGMENT_ANALYSIS_REVISION, "status": status, "segment_count": n,
        "ratios": [round(x, 5) for x in values],
        "median_ratio": round(med, 5) if med is not None else None,
        "largest_cluster_count": largest,
        "largest_cluster_share": round(largest / n, 4) if n else 0.0,
        "clusters": [
            {"count": len(c), "min": round(c[0], 5), "max": round(c[-1], 5),
             "median": round(c[len(c) // 2] if len(c) % 2 else
                             (c[len(c) // 2 - 1] + c[len(c) // 2]) / 2, 5)}
            for c in clusters
        ],
    }


def analyze_segments(path: Path) -> dict:
    # Read-only: 60-second windows, 30-second hop, max. first six minutes.
    try:
        essentia, es = _import_essentia()
    except Exception as e:
        raise EngineUnavailableError(f"Essentia nicht verfuegbar: {e!r}") from e
    path = Path(path)
    try:
        if not path.is_file() or path.stat().st_size == 0:
            raise AnalysisError(f"{path.name}: Datei fehlt oder ist leer")
        essentia.log.infoActive = False
        essentia.log.warningActive = False
        audio = es.MonoLoader(filename=str(path), sampleRate=SAMPLE_RATE)()
    except AnalysisError:
        raise
    except Exception as e:
        raise AnalysisError(f"{path.name}: Segment-Audio nicht dekodierbar ({str(e)[:120]})") from e
    audio = audio[:SAMPLE_RATE * MAX_ANALYSIS_SECONDS]
    duration = len(audio) / SAMPLE_RATE
    if duration < SEGMENT_WINDOW_SECONDS:
        return {**classify_segment_ratios([]), "segments": [], "duration": round(duration, 3),
                "window_seconds": SEGMENT_WINDOW_SECONDS, "hop_seconds": SEGMENT_HOP_SECONDS}
    last = duration - SEGMENT_WINDOW_SECONDS
    starts = list(range(0, int(last) + 1, SEGMENT_HOP_SECONDS))
    if not starts or last - starts[-1] > 1.0:
        starts.append(last)
    ratios, segments = [], []
    for number, start in enumerate(starts, 1):
        lo = int(round(start * SAMPLE_RATE))
        segment = audio[lo:min(len(audio), lo + SEGMENT_WINDOW_SECONDS * SAMPLE_RATE)]
        record = {"index": number, "start": round(float(start), 1),
                  "end": round(float(start) + len(segment) / SAMPLE_RATE, 1),
                  "primary": None, "percival": None, "ratio": None, "confidence": None, "beat_cv": None,
                  "status": "TOO_SHORT"}
        segments.append(record)
        if len(segment) < SEGMENT_WINDOW_SECONDS * SAMPLE_RATE * 0.98:
            continue
        try:
            p, ticks, confidence, _est, _iv = es.RhythmExtractor2013(method="multifeature")(segment)
            s = es.PercivalBpmEstimator()(segment)
            p, s = float(p), float(s)
        except Exception:  # noqa: BLE001 - ein defektes Fenster verwirft nicht den Track
            record["status"] = "ERROR"
            continue
        record.update(primary=_finite(p), percival=_finite(s), confidence=_finite(confidence),
                      beat_cv=_beat_cv(ticks), status="OUT_OF_RANGE")
        if 40.0 <= p <= 250.0 and 40.0 <= s <= 250.0:
            ratios.append(p / s)
            record.update(ratio=_finite(p / s), status="VALID")
    return {**classify_segment_ratios(ratios), "segments": segments, "duration": round(duration, 3),
            "window_seconds": SEGMENT_WINDOW_SECONDS, "hop_seconds": SEGMENT_HOP_SECONDS}
