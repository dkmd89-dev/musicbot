# tests/test_bpm_repairs.py
# -*- coding: utf-8 -*-
"""BPM-Domain (rein): Klassifizierung vorhandener tmpo-Werte, Bewertung einer
Analyse (Plausibilitaet, Half-/Double-Time, Unsicherheit) und die Entscheidung,
ob und wie ein Vorschlag entsteht.

Die Eingangswerte der Analyse-Tests stammen aus der read-only Kalibrierung an
echten Tracks (Essentia multifeature + Percival, siehe docs/music-intelligence/BPM_ANALYZER.md)."""

import math

import pytest

from services.library_repair import bpm_repairs as b


class TestClassifyExisting:
    def test_none_is_missing(self):
        assert b.classify_existing(None).state == b.EXISTING_MISSING

    def test_empty_list_is_missing(self):
        assert b.classify_existing([]).state == b.EXISTING_MISSING

    @pytest.mark.parametrize("raw", [[0], [-5], [29], [301], [1000], ["abc"], [12.5], [100, 120], [None]])
    def test_invalid_values(self, raw):
        e = b.classify_existing(raw)
        assert e.state == b.EXISTING_INVALID
        assert e.value is None

    @pytest.mark.parametrize("value", [30, 87, 128, 300])
    def test_valid_values(self, value):
        e = b.classify_existing([value])
        assert (e.state, e.value) == (b.EXISTING_VALID, value)

    def test_duplicate_identical_values_are_valid(self):
        assert b.classify_existing([120, 120]).state == b.EXISTING_VALID

    def test_bool_is_not_a_bpm(self):
        assert b.classify_existing([True]).state == b.EXISTING_INVALID


class TestClassifyAnalysis:
    def test_clear_result_is_ok_and_rounded_not_adjusted(self):
        v = b.classify_analysis(110.0, 3.36, 110.0, 0.016)
        assert v.status == b.STATUS_OK
        assert v.bpm == 110
        assert v.candidates == [110]

    def test_rounding_only_no_half_double_rewrite(self):
        v = b.classify_analysis(172.3, 3.4, 172.0, 0.02)
        assert v.status == b.STATUS_OK and v.bpm == 172

    def test_half_time_detected_real_track(self):
        # echter Track: multifeature 161.9, Percival 80.1 -> exakt 2:1
        v = b.classify_analysis(161.9, 0.94, 80.1, 0.027)
        assert v.status == b.STATUS_HALF_DOUBLE
        assert v.bpm is None  # keine automatische Entscheidung
        assert {80, 162} <= set(v.candidates)

    def test_double_time_detected_real_track(self):
        v = b.classify_analysis(137.6, 1.8, 68.9, 0.032)
        assert v.status == b.STATUS_HALF_DOUBLE
        assert v.bpm is None
        assert {69, 138} <= set(v.candidates)

    def test_half_double_wins_over_low_confidence(self):
        v = b.classify_analysis(160.0, 0.3, 80.0, 0.2)
        assert v.status == b.STATUS_HALF_DOUBLE

    @pytest.mark.parametrize("conf,cv", [(0.58, 0.111), (1.34, 0.086), (0.90, 0.103)])
    def test_real_low_confidence_tracks(self, conf, cv):
        v = b.classify_analysis(100.0, conf, 99.5, cv)
        assert v.status == b.STATUS_LOW_CONFIDENCE
        assert v.bpm is None
        assert v.candidates == [100]  # Wert bleibt zur manuellen Pruefung sichtbar

    def test_unstable_beats_alone_are_uncertain(self):
        assert b.classify_analysis(100.0, 3.0, 100.0, 0.2).status == b.STATUS_LOW_CONFIDENCE

    def test_estimators_disagreeing_without_2to1_are_uncertain(self):
        v = b.classify_analysis(120.0, 3.0, 95.0, 0.02)
        assert v.status == b.STATUS_LOW_CONFIDENCE
        assert "uneinig" in v.reason.lower()

    def test_missing_secondary_still_ok_when_confident(self):
        assert b.classify_analysis(100.0, 3.0, None, 0.02).status == b.STATUS_OK

    def test_missing_cv_is_tolerated(self):
        assert b.classify_analysis(100.0, 3.0, 100.0, None).status == b.STATUS_OK

    @pytest.mark.parametrize("primary", [0, -3, 20, 39.9, 250.1, 300, math.nan, math.inf, None])
    def test_implausible(self, primary):
        v = b.classify_analysis(primary, 3.0, primary, 0.01)
        assert v.status == b.STATUS_IMPLAUSIBLE
        assert v.bpm is None and v.candidates == []

    def test_deterministic(self):
        a = b.classify_analysis(161.9, 0.94, 80.1, 0.027)
        c = b.classify_analysis(161.9, 0.94, 80.1, 0.027)
        assert a == c

    def test_reason_is_always_given(self):
        for args in [(110, 3.4, 110, .01), (161.9, .94, 80.1, .03), (100, .5, 100, .1), (0, 1, 1, 1)]:
            assert b.classify_analysis(*args).reason


class TestPlanAction:
    def ok(self, bpm=120):
        return b.classify_analysis(float(bpm), 3.0, float(bpm), 0.02)

    def test_missing_with_ok_analysis_is_bulk_eligible_set(self):
        p = b.plan_bpm_action(b.classify_existing(None), self.ok(120), analysis_failed=False)
        assert p.issue_code == b.CODE_MISSING
        assert p.action == b.ACTION_SET
        assert p.proposed_bpm == 120
        assert p.bulk_eligible and not p.requires_single_confirmation

    def test_invalid_with_ok_analysis_is_set(self):
        p = b.plan_bpm_action(b.classify_existing([0]), self.ok(90), analysis_failed=False)
        assert p.issue_code == b.CODE_INVALID and p.action == b.ACTION_SET and p.bulk_eligible

    def test_valid_and_consistent_has_no_issue(self):
        p = b.plan_bpm_action(b.classify_existing([120]), self.ok(121), analysis_failed=False)
        assert p.issue_code is None and p.action == b.ACTION_NONE
        assert not p.bulk_eligible

    def test_valid_and_different_is_disagreement_single_confirmation_only(self):
        p = b.plan_bpm_action(b.classify_existing([90]), self.ok(120), analysis_failed=False)
        assert p.issue_code == b.CODE_DISAGREEMENT
        assert p.action == b.ACTION_OVERRIDE_REVIEW
        assert p.proposed_bpm == 120
        assert not p.bulk_eligible and p.requires_single_confirmation

    def test_valid_with_uncertain_analysis_never_proposes_overwrite(self):
        for v in (
            b.classify_analysis(100.0, 0.5, 100.0, 0.2),
            b.classify_analysis(160.0, 3.0, 80.0, 0.02),
            b.classify_analysis(0, 3.0, 0, 0.02),
        ):
            p = b.plan_bpm_action(b.classify_existing([77]), v, analysis_failed=False)
            assert p.issue_code is None and p.action == b.ACTION_NONE

    def test_missing_with_uncertain_analysis_needs_review_not_bulk(self):
        v = b.classify_analysis(161.9, 0.94, 80.1, 0.027)
        p = b.plan_bpm_action(b.classify_existing(None), v, analysis_failed=False)
        assert p.issue_code == b.CODE_MISSING
        assert p.action == b.ACTION_REVIEW
        assert not p.bulk_eligible
        assert p.proposed_bpm is None
        assert {80, 162} <= set(p.candidates)

    def test_missing_with_implausible_analysis_has_no_candidates(self):
        v = b.classify_analysis(0, 3.0, 0, 0.02)
        p = b.plan_bpm_action(b.classify_existing(None), v, analysis_failed=False)
        assert p.action == b.ACTION_NONE and p.candidates == []
        assert p.issue_code == b.CODE_MISSING

    def test_failed_analysis(self):
        p = b.plan_bpm_action(b.classify_existing(None), None, analysis_failed=True)
        assert p.issue_code == b.CODE_ANALYSIS_FAILED and p.action == b.ACTION_NONE

    def test_not_analysed_valid_has_no_issue(self):
        p = b.plan_bpm_action(b.classify_existing([100]), None, analysis_failed=False)
        assert p.issue_code is None

    def test_not_analysed_missing_reports_missing_without_action(self):
        p = b.plan_bpm_action(b.classify_existing(None), None, analysis_failed=False)
        assert p.issue_code == b.CODE_MISSING and p.action == b.ACTION_NONE


class TestAllowedValues:
    def test_ok_allows_only_proposed(self):
        v = b.classify_analysis(110.0, 3.4, 110.0, 0.01)
        assert b.allowed_new_values(v) == [110]

    def test_ambiguous_allows_candidates(self):
        v = b.classify_analysis(161.9, 0.94, 80.1, 0.027)
        assert set(b.allowed_new_values(v)) == set(v.candidates)

    def test_implausible_allows_nothing(self):
        assert b.allowed_new_values(b.classify_analysis(0, 3, 0, 0.01)) == []
