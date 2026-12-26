# -*- coding: utf-8 -*-
"""BPM Analyzer: Empfehlung bei mehreren möglichen Werten (Regeln, API, Oberfläche)."""

import copy

import pytest

from services.bpm import cache as bcache
from services.bpm import engine, recommendation, scanner
from services.bpm import service as bsvc
from services.library_repair import bpm_repairs as b
from tests.test_bpm_segment_start import env as seg_env  # noqa: F401
from tests.test_bpm_segment_start import library, make_client  # noqa: F401
from tests.test_bpm_track_details import API, REVIEW, open_, posts, run
from tests.test_control_center_bpm_reference_page import ref
from tests.test_control_center_bpm_reference_page import row as ref_row

HD, LOW = b.STATUS_HALF_DOUBLE, b.STATUS_LOW_CONFIDENCE


def quality(slow, fast, slow_n, fast_n, revision=engine.SEGMENT_ANALYSIS_REVISION, status="VALID"):
    """slow_n/fast_n Messungen nahe dem langsamen bzw. schnellen Wert."""
    values = [slow] * slow_n + [fast] * fast_n
    return {"revision": revision, "status": "STABLE", "segments": [{"status": status, "primary": v, "percival": None} for v in values]}


def row(cands, status=HD, seg=None, action=b.ACTION_REVIEW):
    return {"action": action, "candidates": cands, "analysis": {"status": status, "segment_quality": seg}}


def reference(bpm, status="UNIQUE", relation="SMALL_DEVIATION", apply=None):
    return {"reference": {"bpm": bpm}, "assignment": {"status": status}, "comparison": {"relation": relation}, "reference_apply": apply}


def rec(*args, **kw):
    r = recommendation.recommend(*args, **kw)
    return r and (r["bpm"], r["certainty"], r["basis"])


class TestRules:
    @pytest.mark.parametrize("cands,seg,want", [
        ([84, 168], None, (84, "HIGH", "LEVEL_SLOW")),
        ([83, 165], None, (83, "MEDIUM", "LEVEL_SLOW")),
        ([82, 165], None, (165, "MEDIUM", "LEVEL_FAST")),
        ([165, 82], None, (165, "MEDIUM", "LEVEL_FAST")),
        ([72, 144], (1, 7), (144, "HIGH", "LEVEL_FAST_SEGMENTS")),
        ([80, 160], (4, 4), (160, "MEDIUM", "LEVEL_FAST")),
        ([80, 160], (6, 2), (None, None, "UNDECIDED")),
        ([79, 158], (6, 2), (158, "MEDIUM", "LEVEL_FAST")),
        ([86, 172], (0, 9), (86, "HIGH", "LEVEL_SLOW")),
    ])
    def test_tempo_level(self, cands, seg, want):
        q = seg and quality(min(cands), max(cands), *seg)
        assert rec(row(cands, seg=q)) == want

    @pytest.mark.parametrize("votes,want", [
        ((0, 5), (137, "MEDIUM", "SEGMENTS")), ((0, 4), (None, None, "UNDECIDED")), ((3, 5), (None, None, "UNDECIDED")),
        ((9, 0), (None, None, "UNDECIDED"))])
    def test_disagreeing_estimators_need_clear_segments_for_the_higher_value(self, votes, want):
        assert rec(row([91, 137], LOW, quality(91, 137, *votes))) == want

    def test_old_or_invalid_segments_do_not_count(self):
        assert rec(row([91, 137], LOW, quality(91, 137, 0, 9, revision=0)))[0] is None
        assert rec(row([91, 137], LOW, quality(91, 137, 0, 9, status="OUT_OF_RANGE")))[0] is None

    @pytest.mark.parametrize("cands,bpm,want", [
        ([80, 162], 160.0, (162, "HIGH", "REFERENCE")), ([86, 172], 172.0, (172, "HIGH", "REFERENCE")),
        ([88, 163], 124.0, (None, None, "REFERENCE_CONFLICT")), ([135], 68.0, (None, None, "REFERENCE_CONFLICT")),
        ([140], 142.0, (140, "HIGH", "REFERENCE")), ([120, 122], 121.0, (None, None, "REFERENCE_CONFLICT"))])
    def test_reference_goes_first(self, cands, bpm, want):
        assert rec(row(cands), reference(bpm)) == want

    def test_reference_step(self):
        step = lambda **kw: recommendation.recommend(row([80, 162]), reference(160.0, **kw))["reference_step"]  # noqa: E731
        assert step() == "CONFIRM" and step(status="CONFIRMED", apply=160) == "WRITE" and step(relation="HALF_DOUBLE") is None

    def test_nothing_without_an_open_choice(self):
        assert rec(row([120])) is None and rec(row([80, 160], action=b.ACTION_NONE)) is None and rec(row([])) is None
        assert rec({"action": b.ACTION_REVIEW, "candidates": [80, 160], "analysis": None}) is None


def test_recommendation_changes_nothing_else(seg_env):  # noqa: F811
    scan, cache = library([(HD, 1, {"state": b.EXISTING_MISSING}), (LOW, 1, {}), (b.STATUS_OK, 1, {"state": b.EXISTING_MISSING})])
    before = bsvc.build_preview(scan, cache)
    frozen = copy.deepcopy(before)
    after = recommendation.with_recommendations(before, scan, cache, {"entries": {}, "decisions": {}, "imports": []})
    assert before == frozen and after["groups"] == before["groups"]
    assert [{k: v for k, v in r.items() if k != "recommendation"} for r in after["rows"]] == before["rows"]


@pytest.mark.asyncio
async def test_preview_api_carries_the_recommendation(seg_env, make_client):  # noqa: F811
    scan = scanner.load_scan(bsvc.scan_path())
    for t in scan["tracks"]:
        t["existing_state"], t["existing_bpm"] = b.EXISTING_MISSING, None
    scanner.save_scan(bsvc.scan_path(), scan)
    rows = (await make_client().get(f"{API}/preview")).json()["rows"]
    cache = bcache.load_cache(bsvc.cache_path())
    half = next(r for r in rows if r["analysis"]["status"] == HD)
    assert half["recommendation"]["bpm"] in half["candidates"] and cache
    assert all(r["recommendation"] is None for r in rows if r["action"] != "REVIEW_REQUIRED")


def ui(bpm, certainty, basis, ref_bpm=None, step=None):
    return {**REVIEW, "recommendation": {"bpm": bpm, "certainty": certainty, "basis": basis, "reference_bpm": ref_bpm, "reference_step": step}}


class TestUi:
    @pytest.mark.parametrize("args,texts", [
        ((160, "HIGH", "LEVEL_FAST_SEGMENTS"), ["Empfohlen: 160", "Segmente stützen ihn"]),
        ((80, "MEDIUM", "LEVEL_SLOW"), ["Eher 80", "übliche Tempoebene"]),
        ((160, "HIGH", "REFERENCE", 158.5), ["Empfohlen: 160", "Referenz 158.5 BPM"]),
        ((None, None, "REFERENCE_CONFLICT", 124.0), ["Keine Empfehlung", "Referenz 124 BPM passt zu keinem Wert"]),
        ((None, None, "UNDECIDED"), ["Keine Empfehlung", "Messung unentschieden"])])
    def test_list_names_value_and_reason_but_selects_nothing(self, tmp_path, args, texts):
        out = run(tmp_path, [open_("review")], rows=[ui(*args)])
        assert all(t in out["list"] for t in texts) and 'aria-pressed="true"' not in out["list"]
        assert out["list"].count('data-tip="true"') == (args[0] is not None)
        assert texts[0] in out["details"] and "undefined" not in out["list"] + out["details"]
        assert out["collected"] == "" and posts(out) == []

    def test_unknown_or_missing_recommendation_shows_nothing(self, tmp_path):
        for r in (REVIEW, ui(160, "HIGH", "NEU")):
            out = run(tmp_path, [open_("review")], rows=[r])
            assert "Empfohlen" not in out["list"] + out["details"] and "160 BPM" in out["list"]

    def test_reference_is_confirmed_in_the_decision_section_and_preview_follows(self, tmp_path):
        url = f"POST {API}/reference/link"
        refs = [ref_row("review", cands=[ref()])]
        ops = [open_("review"), {"op": "choose", "act": "confirm", "id": "review", "ref": "r1"}]
        rows = [ui(160, "HIGH", "REFERENCE", 158.0, "CONFIRM")]
        assert "Referenz 158 BPM bestätigen" in run(tmp_path, ops[:1], rows=rows, refs=refs)["details"]
        out = run(tmp_path, ops, rows=rows, refs=refs, responses={url: {"status": 200, "body": {}}})
        calls = [c["call"] for c in out["calls"]]
        assert calls.index(url) < len(calls) - 1 - calls[::-1].index(f"GET {API}/preview")

    def test_release_names_a_deviating_choice(self, tmp_path):
        pick = {"op": "list", "cls": "bpm-review-pick", "data": {"id": "review", "bpm": "80"}}
        out = run(tmp_path, [pick, {"op": "nav", "id": "bpm-collect-review"}], rows=[ui(160, "HIGH", "LEVEL_FAST_SEGMENTS")])
        assert "empfohlen war 160 BPM" in out["release"]
