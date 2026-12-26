# -*- coding: utf-8 -*-
"""BPM Analyzer: Feinmessung, genaue Kandidaten und automatische Vorbereitung."""

import json

import numpy as np
import pytest

from services.bpm import fine_tempo, recommendation
from services.bpm import service as bsvc
from services.library_repair import bpm_repairs as b
from tests.test_bpm_segment_start import make_entry, make_track
from tests.test_bpm_segment_valid_tags import script
from tests.test_bpm_track_details import API, READY, REVIEW, STATIC, posts, prow, run

SR = 44100
HD, LOW = b.STATUS_HALF_DOUBLE, b.STATUS_LOW_CONFIDENCE


def clicks(bpm, seconds=90, drift=0.0):
    """Kurze Klicks im Raster; drift: BPM-Unterschied zwischen erster und zweiter Haelfte."""
    x = np.random.default_rng(1).normal(0, 1e-3, SR * seconds).astype("f4")
    t = 0.0
    while t < seconds - 0.1:
        i = int(t * SR)
        x[i:i + 400] += np.hanning(400).astype("f4") * np.sin(np.arange(400) * 0.6)
        t += 60 / (bpm + (drift if t > seconds / 2 else 0))
    return x


def fine(bpm=160.0, second=None, sharp=20.0, halves=None, revision=fine_tempo.FINE_REVISION):
    return {"revision": revision, "bpm": bpm, "sharpness": sharp, "second_bpm": bpm if second is None else second, "halves": halves or [bpm, bpm]}


class TestMeasure:
    @pytest.mark.parametrize("true,primary,secondary", [(126, 123.5, 124.0), (140, 142.0, 71.0), (97, 95.7, 96.9)])
    def test_finds_the_true_tempo_from_a_rough_estimate(self, true, primary, secondary):
        out = fine_tempo.measure(clicks(true), SR, primary, secondary)
        assert abs(out["bpm"] - true) <= 0.06
        assert fine_tempo.exact_bpm(out) == fine_tempo.unambiguous(true)

    def test_fractional_or_changing_tempo_is_not_exact(self):
        assert fine_tempo.exact_bpm(fine_tempo.measure(clicks(126.4), SR, 126, 126)) is None
        assert fine_tempo.exact_bpm(fine_tempo.measure(clicks(120, drift=3.0), SR, 121, 121)) is None

    def test_silence_and_short_audio_give_no_value(self):
        for x in (np.zeros(SR * 60, "f4"), clicks(120, 10)):
            out = fine_tempo.measure(x, SR, 120, 120)
            assert out["bpm"] is None and fine_tempo.exact_bpm(out) is None


class TestExact:
    def test_all_four_proofs_are_required(self):
        assert fine_tempo.exact_bpm(fine()) == 160 and fine_tempo.exact_bpm(fine(second=80.01)) == 160
        assert fine_tempo.exact_bpm(fine(172.0)) == 86
        for bad in (fine(sharp=7.9), fine(160.2), fine(halves=[160.0, 160.3]), fine(second=120.0), fine(revision=0), None, {},
                    {"revision": 1, "bpm": None, "error": "x"}):
            assert fine_tempo.exact_bpm(bad) is None

    @pytest.mark.parametrize("exact,value,want", [(160, 162, 160), (160, 79, 80), (165, 82, 83), (86, 172, 172), (160, 120, None)])
    def test_level(self, exact, value, want):
        assert fine_tempo.on_level_of(exact, value) == want


def built(status, value, state=b.EXISTING_MISSING, raw=None, **kw):
    t = make_track(1, "A/1.m4a", state=state)
    e = make_entry(t, status, kw.pop("quality", None), fine=value)
    e["raw"].update(raw or {})
    return bsvc.build_row(t, e)


class TestRows:
    def test_candidates_become_exact_and_stay_a_single_decision(self):
        r = built(HD, fine(160.0), raw={"primary": 162.3, "secondary": 80.7})
        assert (r["candidates"], r["action"], r["bulk_eligible"]) == ([80, 160], b.ACTION_REVIEW, False)
        assert recommendation.recommend(r)["bpm"] == 160

    def test_one_level_below_120_is_recommended_with_certainty(self):
        r = built(LOW, fine(104.0), raw={"primary": 102.6, "secondary": 104.4})
        rec = recommendation.recommend(r)
        assert (r["candidates"], rec["bpm"], rec["certainty"], rec["basis"]) == ([104], 104, "HIGH", "EXACT")

    def test_reference_only_chooses_the_level(self):
        r = built(HD, fine(160.0), raw={"primary": 162.3, "secondary": 80.7})
        ref = {"reference": {"bpm": 158.0}, "assignment": {"status": "UNIQUE"}, "comparison": {"relation": "SMALL_DEVIATION"}, "reference_apply": None}
        rec = recommendation.recommend(r, ref)
        assert (rec["bpm"], rec["basis"], rec["reference_step"]) == (160, "REFERENCE", None)

    def test_safe_proposal_uses_the_exact_value(self):
        t = make_track(1, "A/1.m4a", state=b.EXISTING_MISSING)
        e = make_entry(t, b.STATUS_OK, {"revision": 1, "status": "STABLE", "segments": []}, fine=fine(118.0))
        r = bsvc.build_row(t, e)
        assert (r["action"], r["proposed_bpm"], r["candidates"]) == (b.ACTION_SET, 118, [118])

    def test_valid_tags_and_missing_measurement_stay_unchanged(self):
        assert built(b.STATUS_OK, fine(118.0), state=b.EXISTING_VALID)["action"] == b.ACTION_NONE
        assert built(HD, None)["candidates"] == [85, 170]


class TestWorker:
    def test_only_open_tracks_are_measured_and_only_once(self):
        entry = {"fine": None}
        assert script._needs_fine_tempo(entry, {"existing_state": b.EXISTING_MISSING})
        assert not script._needs_fine_tempo(entry, {"existing_state": b.EXISTING_VALID})
        assert not script._needs_fine_tempo({"fine": {"revision": 1, "bpm": None}}, {"existing_state": b.EXISTING_MISSING})

    def test_failure_keeps_the_analysis(self, tmp_path):
        out = script._fine_tempo(tmp_path / "fehlt.m4a", script.engine.RawAnalysis(120.0, 1.0, 120.0, 0.1, 60.0))
        assert out["bpm"] is None and "fehlgeschlagen" in out["error"]


SCAN, ANALYZE, SEG = f"POST {API}/scan", f"POST {API}/analyze", f"POST {API}/segment-check"
TIP = {**REVIEW, "recommendation": {"bpm": 160, "certainty": "HIGH", "basis": "EXACT", "reference_bpm": None, "reference_step": None}}
MAYBE = prow("maybe", bulk_eligible=False, action="REVIEW_REQUIRED", proposed_bpm=None, candidates=[80, 160],
             recommendation={**TIP["recommendation"], "certainty": "MEDIUM"})


def auto(tmp_path, analyze="SUCCEEDED", startable=False, rows=(READY, TIP, MAYBE), ops=(), **kw):
    ov = {"scanned": True, "scan_id": "s1", "scanned_at": None, "engine_available": True, "engine": "e", "analysis_running": False,
          **{k: 0 for k in ("tracks_total", "with_bpm", "invalid", "analysed", "analysis_ok", "uncertain", "failed", "disagreements",
                            "pending", "stale", "unreadable")}, "missing": 3}
    def job(i, kind, status="SUCCEEDED"):
        return {"status": 200, "body": {"job_id": i, "kind": kind, "status": status, "progress": 100, "result": {}, "error": None}}
    resp = {f"GET {API}/overview": {"status": 200, "body": ov}, SCAN: job("j1", "bpm_scan"), "GET /api/v1/jobs/j1": job("j1", "bpm_scan"),
            ANALYZE: job("j2", "bpm_analyze"), "GET /api/v1/jobs/j2": job("j2", "bpm_analyze", analyze),
            f"GET {API}/segment-check?scope=open": {"status": 200, "body": {"scanned": True, "scan_id": "s1", "selected": 2, "startable": startable}},
            SEG: job("j3", "bpm_analyze"), "GET /api/v1/jobs/j3": job("j3", "bpm_analyze")}
    return run(tmp_path, [{"op": "dom"}, *(ops or [{"op": "auto"}])], rows=list(rows), responses=resp, **kw)


class TestAutopilot:
    def test_runs_all_steps_collects_certain_values_and_opens_the_release(self, tmp_path):
        out = auto(tmp_path, startable=True)
        writes = [c["call"] for c in out["calls"] if c["call"].startswith(f"POST {API}")]
        assert writes == [SCAN, ANALYZE, SEG]
        assert json.loads(out["store"]["cc-bpm-collected"]) == {"ready": 128, "review": 160}
        assert out["steps"][-1]["release_open"] and out["confirms"] == []

    def test_skips_segments_when_nothing_is_left(self, tmp_path):
        assert SEG not in [c["call"] for c in auto(tmp_path)["calls"]]

    @pytest.mark.parametrize("status", ["FAILED", "CANCELLED"])
    def test_stops_after_a_failed_step(self, tmp_path, status):
        out = auto(tmp_path, analyze=status)
        assert not out["steps"][-1]["release_open"] and out["collected"] == "" and "error|Vorbereitung angehalten" in out["toasts"]

    def test_overview_redraw_keeps_the_explanation(self):
        js = (STATIC / "pages" / "bpm_overview.js").read_text(encoding="utf-8")
        body = js[js.index("function _bpmRenderOverview"):js.index("function _bovCount")]
        assert body.rindex("_bautoSync()") > body.rindex("innerHTML")

    def test_own_choice_is_kept(self, tmp_path):
        out = auto(tmp_path, store={"cc-bpm-collected": json.dumps({"review": 80})})
        assert json.loads(out["store"]["cc-bpm-collected"])["review"] == 80

    def test_pick_buttons(self, tmp_path):
        for button, want in (("bpm-pick-certain", {"ready", "review"}), ("bpm-pick-all", {"ready", "review", "maybe"})):
            out = auto(tmp_path, ops=[{"op": "nav", "id": button}])
            assert set(json.loads(out["store"]["cc-bpm-collected"])) == want and posts(out) == []
