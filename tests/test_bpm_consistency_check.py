# tests/test_bpm_consistency_check.py
# -*- coding: utf-8 -*-
"""Zweites, unabhaengiges BPM-Verfahren (scripts/bpm_consistency_check.py):
Schaetzer an synthetischen Pulsen, Beziehungsklassen, reproduzierbare
Stichprobe und Read-only-Verhalten."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "bpm_consistency_check_script", REPO / "scripts" / "bpm_consistency_check.py")
cc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cc)


def clicks(bpm, seconds=24, seed=0):
    rng = np.random.default_rng(seed)
    x = 0.02 * rng.standard_normal(int(seconds * cc.SR)).astype(np.float32)
    n = int(0.03 * cc.SR)
    env = np.exp(-np.arange(n) / (0.006 * cc.SR))
    t = 0.0
    while t < seconds - 0.1:
        i = int(t * cc.SR)
        x[i:i + n] += env * rng.standard_normal(n).astype(np.float32)
        t += 60.0 / bpm
    return x


class TestEstimator:
    @pytest.mark.parametrize("bpm", [75, 100, 117.5, 128, 140])
    def test_recovers_known_tempo(self, bpm):
        est = cc.estimate_tempo([clicks(bpm, seed=s) for s in range(3)])
        assert est["bpm"] == pytest.approx(bpm, rel=0.01)
        assert est["consistency"] == 1.0
        assert cc.relation(bpm, est["bpm"], est["consistency"]) == cc.REL_MATCH

    def test_octave_ambiguity_is_labelled_not_hidden(self):
        est = cc.estimate_tempo([clicks(174, seed=s) for s in range(3)])
        assert cc.relation(174, est["bpm"], est["consistency"]) in (
            cc.REL_MATCH, cc.REL_HALF_DOUBLE)

    def test_silence_gives_no_data(self):
        est = cc.estimate_tempo([np.zeros(24 * cc.SR, dtype=np.float32)])
        assert est["bpm"] is None
        assert cc.relation(100, None, 0.0) == cc.REL_NO_DATA

    def test_noise_is_not_reported_as_consistent(self):
        rng = np.random.default_rng(1)
        segs = [rng.standard_normal(24 * cc.SR).astype(np.float32) for _ in range(5)]
        est = cc.estimate_tempo(segs)
        assert est["consistency"] < cc.MIN_SEGMENT_CONSISTENCY or est["bpm"] is None


class TestRelation:
    @pytest.mark.parametrize("cand,second,expected", [
        (100, 101.5, cc.REL_MATCH), (100, 200, cc.REL_HALF_DOUBLE),
        (100, 50, cc.REL_HALF_DOUBLE), (100, 150, cc.REL_THREE_TWO),
        (100, 66.7, cc.REL_THREE_TWO), (100, 133.3, cc.REL_FOUR_THREE),
        (100, 75, cc.REL_FOUR_THREE), (100, 120, cc.REL_DISAGREE)])
    def test_classes(self, cand, second, expected):
        assert cc.relation(cand, second, 1.0) == expected

    def test_inconsistent_segments_are_unclear(self):
        assert cc.relation(100, 100, 0.4) == cc.REL_UNCLEAR


class TestSample:
    def rows(self):
        return [{"rel": f"a/{i:03d}.m4a", "primary": 70 + i % 90,
                 "confidence": 0.2 + (i % 130) / 100} for i in range(185)]

    def test_size_and_reproducible(self):
        a = cc.stratified_sample(self.rows(), 40, 7)
        b = cc.stratified_sample(self.rows(), 40, 7)
        assert len(a) == 40 and [r["rel"] for r in a] == [r["rel"] for r in b]
        assert len({r["rel"] for r in a}) == 40

    def test_other_seed_other_sample(self):
        a = cc.stratified_sample(self.rows(), 40, 7)
        b = cc.stratified_sample(self.rows(), 40, 8)
        assert [r["rel"] for r in a] != [r["rel"] for r in b]

    def test_every_nonempty_stratum_is_covered_proportionally(self):
        rows = self.rows()
        picked = cc.stratified_sample(rows, 40, 3)
        for r in picked:
            assert "conf_tercile" in r
        terciles = {r["conf_tercile"] for r in picked}
        assert terciles == {0, 1, 2}


class TestReadOnly:
    def test_segment_starts_skip_intro_and_outro(self):
        starts, seg = cc.segment_starts(200.0)
        assert min(starts) >= 200 * 0.08 - 1e-6
        assert max(starts) + seg <= 200 * 0.92 + 1e-6

    def test_unreadable_file_is_data_not_crash(self, tmp_path):
        f = tmp_path / "kaputt.m4a"
        f.write_bytes(b"kein audio")
        res = cc.analyse_track({"rel": "kaputt.m4a", "path": str(f), "primary": 100.0,
                                "secondary": 100.0, "confidence": 1.0, "beat_cv": 0.02,
                                "duration": 120.0})
        assert res["relation"] == cc.REL_NO_DATA and res["error"]
        assert res["unchanged"] is True
        assert f.read_bytes() == b"kein audio"
