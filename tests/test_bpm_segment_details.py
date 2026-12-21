# -*- coding: utf-8 -*-
"""Segmentwerte, Tempo-Stabilitaet und ihre Darstellung in der Tag-Pruefung.

Essentia wird ersetzt; die UI laeuft echt in node.
"""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from control_center.schemas.bpm_tag_audit import TagAuditSegmentsSchema
from services.bpm import engine
from services.bpm import service as bsvc
from services.bpm import tempo_stability as tempo
from services.library_repair import bpm_repairs as b
from tests.test_bpm_segment_start import library
from tests.test_bpm_tag_audit import _HARNESS, COMMON_JS, JS, payload, requires_node, ui_row

REPO = Path(__file__).resolve().parent.parent
_NODE = shutil.which("node")


def item(i, primary, percival=None, status="VALID"):
    percival = primary if percival is None else percival
    return {"index": i, "start": (i - 1) * 30.0, "end": (i - 1) * 30.0 + 60, "primary": primary,
            "percival": percival, "ratio": None, "confidence": 2.0, "beat_cv": 0.01, "status": status}


def quality(primaries, percivals=None, status="STABLE", **kw):
    items = [item(i, p, (percivals or primaries)[i - 1]) for i, p in enumerate(primaries, 1)]
    return {"revision": engine.SEGMENT_ANALYSIS_REVISION, "status": status, "segment_count": len(items),
            "median_ratio": 1.0, "segments": items, **kw}


class TestTempo:
    def test_stable_values(self):
        t = tempo.classify_tempo(quality([120, 121, 120, 119.5]))
        assert t["status"] == tempo.TEMPO_STABLE and t["primary"]["median"] == 120

    def test_variable_values(self):
        assert tempo.classify_tempo(quality([90, 100, 112, 126, 140]))["status"] == tempo.TEMPO_VARIABLE

    def test_single_outlier(self):
        t = tempo.classify_tempo(quality([120, 120, 121, 120, 150]))
        assert t["status"] == tempo.TEMPO_STABLE_WITH_OUTLIERS

    def test_multiple_tempo_groups_are_not_folded(self):
        t = tempo.classify_tempo(quality([85, 85, 85, 170, 170]))
        assert t["status"] == tempo.TEMPO_MULTI_CLUSTER
        assert [g["bpm"] for g in t["primary"]["groups"]] == [85, 170]

    def test_constant_ratio_does_not_imply_constant_tempo(self):
        q = quality([90, 90, 130, 130], [45, 45, 65, 65], status="STABLE")
        assert tempo.classify_tempo(q)["status"] == tempo.TEMPO_MULTI_CLUSTER

    def test_varying_ratio_with_stable_primary_is_reported_per_estimator(self):
        q = quality([120] * 4, [120, 120, 60, 60], status="MULTI_CLUSTER")
        t = tempo.classify_tempo(q)
        assert t["primary"]["status"] == tempo.TEMPO_STABLE and t["status"] == tempo.TEMPO_MULTI_CLUSTER

    def test_different_ratio_with_stable_bpm_is_stable(self):
        assert tempo.classify_tempo(quality([120] * 4, [80] * 4))["status"] == tempo.TEMPO_STABLE

    @pytest.mark.parametrize("values", [[], [120], [120, 120]])
    def test_too_few_segments(self, values):
        t = tempo.classify_tempo(quality(values))
        assert t["status"] == tempo.TEMPO_INSUFFICIENT and t["reason"] == "TOO_FEW_SEGMENTS"

    def test_missing_estimator_values_do_not_count(self):
        q = quality([120, 120, 120])
        q["segments"] += [item(4, None, None, "ERROR"), item(5, None, None, "ERROR")]
        t = tempo.classify_tempo(q)
        assert t["status"] == tempo.TEMPO_INSUFFICIENT and t["reason"] == "TOO_MANY_INVALID"
        assert t["primary"]["status"] == tempo.TEMPO_INSUFFICIENT

    def test_legacy_result_without_values_is_insufficient(self):
        q = quality([120] * 4)
        del q["segments"]
        t = tempo.classify_tempo(q)
        assert t["status"] == tempo.TEMPO_INSUFFICIENT and t["reason"] == "NO_SEGMENT_VALUES"

    def test_failed(self):
        assert tempo.classify_tempo({"status": "FAILED", "segments": []})["status"] == tempo.TEMPO_FAILED

    def test_view_matches_schema_and_ignores_missing_or_old_revisions(self):
        view = tempo.segment_view(quality([120] * 4))
        assert TagAuditSegmentsSchema(**view).details_available
        assert tempo.segment_view(None) is None
        assert tempo.segment_view(quality([120] * 4, revision=0)) is None


class FakeEssentia:
    """Liefert je Fenster die naechsten Werte; None = Schaetzer wirft."""

    def __init__(self, seconds, windows):
        self.seconds, self.windows, self.current = seconds, iter(windows), None

    def MonoLoader(self, **kw):
        return lambda: np.zeros(int(self.seconds * engine.SAMPLE_RATE), dtype=np.float32)

    def RhythmExtractor2013(self, **kw):
        def run(segment):
            self.current = next(self.windows)
            if self.current is None:
                raise RuntimeError("kaputt")
            return self.current[0], [0.0, 0.5, 1.0, 1.5, 2.0], float("nan"), None, None
        return run

    def PercivalBpmEstimator(self):
        return lambda segment: self.current[1]


class TestEngineRecords:
    def run(self, tmp_path, monkeypatch, seconds, windows):
        f = tmp_path / "x.m4a"
        f.write_bytes(b"x")
        es = FakeEssentia(seconds, windows)
        fake = type("E", (), {"log": type("L", (), {})()})()
        monkeypatch.setattr(engine, "_import_essentia", lambda: (fake, es))
        return engine.analyze_segments(f)

    def test_values_are_kept_per_segment_and_ratios_as_before(self, tmp_path, monkeypatch):
        r = self.run(tmp_path, monkeypatch, 150, [(120, 90), None, (300, 100), (121, 121)])
        assert [s["status"] for s in r["segments"]] == ["VALID", "ERROR", "OUT_OF_RANGE", "VALID"]
        assert r["segments"][0] == {"index": 1, "start": 0.0, "end": 60.0, "primary": 120, "percival": 90,
                                    "ratio": 1.3333, "confidence": None, "beat_cv": 0.0, "status": "VALID"}
        assert r["segment_count"] == 2 and r["ratios"] == [1.0, 1.33333]
        json.dumps(r, allow_nan=False)

    def test_short_track_has_empty_segment_list(self, tmp_path, monkeypatch):
        r = self.run(tmp_path, monkeypatch, 30, [])
        assert r["segments"] == [] and r["status"] == "INSUFFICIENT"


class TestRerun:
    def test_results_without_values_are_pending_but_preview_keeps_their_status(self):
        old = {"revision": engine.SEGMENT_ANALYSIS_REVISION, "status": "STABLE", "segment_count": 4}
        scan, cache = library([(b.STATUS_LOW_CONFIDENCE, 1, {"quality": old})])
        track = scan["tracks"][0]
        assert len(bsvc.select_segment_tracks(scan, cache)["tracks"]) == 1
        spec = importlib.util.spec_from_file_location("bpm_analyze_det", REPO / "scripts" / "bpm_analyze.py")
        script = importlib.util.module_from_spec(spec)
        sys.modules["bpm_analyze_det"] = script
        spec.loader.exec_module(script)
        assert script._needs_segment_quality(cache[track["rel"]], track)
        row = bsvc.build_row(track, cache[track["rel"]])
        assert row["analysis"]["segment_quality"] == old


# ── UI ────────────────────────────────────────────────────────────────

_EXTRA_OPS = r"""
    if (op.op === "segment") fire("bpm-audit-segment-filter", "change", { target: { value: op.value } });
    if (op.op === "toggle") fire("bpm-audit-content", "click", { target: { closest: (s) => (s === ".baud-toggle" ? { dataset: { id: op.id } } : null) } });
    await tick();
"""


def run_ui(tmp_path, rows, ops=()):
    script, spec = tmp_path / "h.js", tmp_path / "s.json"
    script.write_text(_HARNESS.replace("    await tick();\n  }", _EXTRA_OPS + "  }"), encoding="utf-8")
    spec.write_text(json.dumps({"response": {"status": 200, "body": payload(rows)}, "ops": list(ops)}),
                    encoding="utf-8")
    res = subprocess.run([_NODE, str(script), str(COMMON_JS), str(JS), str(spec)], capture_output=True, text=True,
                         timeout=60, check=True)
    return json.loads(res.stdout.strip().splitlines()[-1])


def rows():
    stable = tempo.segment_view(quality([120] * 4, [80] * 4, median_ratio=1.5))
    multi = tempo.segment_view(quality([85, 85, 170, 170], status="MULTI_CLUSTER"))
    return [ui_row(1, title="Alpha", segments=stable),
            ui_row(2, title="Beta", segments=multi, level="WEAK_QUALITY"),
            ui_row(3, title="Gamma")]


@requires_node
class TestUi:
    def test_compact_view_keeps_estimators_apart_and_details_are_collapsed(self, tmp_path):
        out = run_ui(tmp_path, rows())["content"]
        assert "PRIMARY 120.0 · PERCIVAL 80.0" in out and "Tempo stabil" in out and "Mehrere Tempogruppen" in out
        assert "keine Segmentdaten" in out and "3 Treffer" in out and "<th>Zeit</th>" not in out

    def test_expanding_shows_segments_without_any_further_request(self, tmp_path):
        out = run_ui(tmp_path, rows(), [{"op": "toggle", "id": "id001"}])
        assert "<th>Zeit</th>" in out["content"] and "0:30–1:30" in out["content"] and "fehlt" in out["content"]
        assert "Schätzerverhältnis (Median): 1.5000" in out["content"]
        assert len(out["calls"]) == 1 and out["calls"][0].startswith("GET ")

    def test_segment_filter_combines_with_level_filter(self, tmp_path):
        out = run_ui(tmp_path, rows(), [{"op": "segment", "value": "MULTI_CLUSTER"}])["content"]
        assert "Beta" in out and "Alpha" not in out and "1 Treffer" in out
        out = run_ui(tmp_path, rows(), [{"op": "segment", "value": "NONE"}])["content"]
        assert "Gamma" in out and "Beta" not in out
        out = run_ui(tmp_path, rows(), [{"op": "segment", "value": "MULTI_CLUSTER"},
                                        {"op": "filter", "value": "REFERENCE_CONFLICT"}])["content"]
        assert "0 Treffer" in out

    def test_legacy_result_is_explained(self, tmp_path):
        view = tempo.segment_view({"revision": engine.SEGMENT_ANALYSIS_REVISION, "status": "STABLE",
                                   "segment_count": 4, "median_ratio": 1.34})
        out = run_ui(tmp_path, [ui_row(1, segments=view)], [{"op": "toggle", "id": "id001"}])["content"]
        assert "Einzelwerte noch nicht gespeichert" in out and "Tempo nicht belegbar" in out

