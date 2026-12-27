# -*- coding: utf-8 -*-
"""Segmentwerte, Tempo-Stabilitaet und ihre Darstellung in der Tag-Pruefung.

Essentia wird ersetzt; die UI laeuft echt in node.
"""

import importlib.util
import json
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
from tests.test_bpm_tag_audit import payload, requires_node, ui_row

REPO = Path(__file__).resolve().parent.parent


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


# ── UI: Einzelwerte in den Track-Details ──────────────────────────────


@requires_node
class TestUi:
    def panel(self, tmp_path, segments):
        from tests.test_bpm_track_details import API, open_, run

        body = payload([ui_row(1, segments=segments)])
        return run(tmp_path, [open_("id001")], responses={f"GET {API}/tag-audit": {"status": 200, "body": body}})["details"]

    def test_estimators_stay_apart_and_every_segment_is_listed(self, tmp_path):
        html = self.panel(tmp_path, tempo.segment_view(quality([120] * 4, [80] * 4, median_ratio=1.5)))
        assert "PRIMARY: Median 120.0" in html and "PERCIVAL: Median 80.0" in html and "Tempo stabil" in html
        assert "<th>Zeit</th>" in html and "0:30–1:30" in html and "fehlt" in html
        assert "Schätzerverhältnis (Median): 1.5000" in html

    def test_several_tempo_groups_are_named(self, tmp_path):
        view = tempo.segment_view(quality([85, 85, 170, 170], status="MULTI_CLUSTER"))
        assert "Mehrere Tempogruppen" in self.panel(tmp_path, view)

    def test_legacy_and_missing_results_are_explained(self, tmp_path):
        view = tempo.segment_view({"revision": engine.SEGMENT_ANALYSIS_REVISION, "status": "STABLE",
                                   "segment_count": 4, "median_ratio": 1.34})
        html = self.panel(tmp_path, view)
        assert "keine Einzelwerte gespeichert" in html and "Tempo nicht belegbar" in html
        assert "gibt es keine Segmentanalyse" in self.panel(tmp_path, None)
