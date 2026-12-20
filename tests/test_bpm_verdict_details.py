# -*- coding: utf-8 -*-
"""BPM-Verdict: additive Erklaerung (reasons, agreement, quality, levels).

Die Felder sind reine Darstellung. Diese Tests belegen, dass Status, Kandidaten, erlaubte Werte,
Aktionsplan, Journal-Eintrag und Executor-Pfad davon unabhaengig bleiben.

Kein Netzwerk, keine Bibliothek; Scan und Cache sind synthetisch."""

import inspect
import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

from control_center.schemas.bpm import BpmAnalysisSchema, BpmPreviewResponse
from services.bpm import engine
from services.bpm import service as bsvc
from services.library_repair import bpm_repairs as b
from services.library_repair import bpm_service

CC = Path(__file__).resolve().parent.parent / "control_center"
JS = CC / "static" / "pages" / "bpm_analyzer.js"
COMMON_JS = CC / "static" / "common.js"
_NODE = shutil.which("node")
requires_node = pytest.mark.skipif(not _NODE, reason="node nicht auf PATH")

LEGACY_KEYS = {"status", "failed", "bpm", "raw_bpm", "secondary_bpm", "confidence", "beat_cv", "candidates",
               "reason", "analysed_at", "sha256", "error"}
NEW_KEYS = {"reasons", "agreement", "quality", "levels"}


def codes(p, c, s=None, cv=None):
    return [r["code"] for r in b.explain_analysis(p, c, s, cv)["reasons"]]


# Frozen: Rohwerte -> (Status, bpm, Kandidaten). Die Werte stammen aus dem Stand vor der Erweiterung.
GOLDEN = [
    ((110.0, 3.36, 110.0, 0.016), b.STATUS_OK, 110, [110]),
    ((172.3, 3.4, 172.0, 0.02), b.STATUS_OK, 172, [172]),
    ((100.0, 3.0, None, 0.02), b.STATUS_OK, 100, [100]),
    ((100.0, 3.0, 100.0, None), b.STATUS_OK, 100, [100]),
    ((161.9, 0.94, 80.1, 0.027), b.STATUS_HALF_DOUBLE, None, [80, 162]),
    ((137.6, 1.8, 68.9, 0.032), b.STATUS_HALF_DOUBLE, None, [69, 138]),
    ((160.0, 0.3, 80.0, 0.2), b.STATUS_HALF_DOUBLE, None, [80, 160]),
    ((100.0, 0.58, 99.5, 0.111), b.STATUS_LOW_CONFIDENCE, None, [100]),
    ((100.0, 1.34, 99.5, 0.086), b.STATUS_LOW_CONFIDENCE, None, [100]),
    ((100.0, 3.0, 100.0, 0.2), b.STATUS_LOW_CONFIDENCE, None, [100]),
    ((120.0, 3.0, 95.0, 0.02), b.STATUS_LOW_CONFIDENCE, None, [95, 120]),
    ((100.0, 1.49, 100.0, 0.02), b.STATUS_LOW_CONFIDENCE, None, [100]),
    ((100.0, 1.5, 100.0, 0.08), b.STATUS_OK, 100, [100]),
    ((39.9, 3.0, 39.9, 0.01), b.STATUS_IMPLAUSIBLE, None, []),
    ((None, 3.0, None, 0.01), b.STATUS_IMPLAUSIBLE, None, []),
]


class TestUnchangedClassification:
    @pytest.mark.parametrize("raw,status,bpm,cands", GOLDEN)
    def test_status_and_candidates_are_frozen(self, raw, status, bpm, cands):
        v = b.classify_analysis(*raw)
        assert (v.status, v.bpm, v.candidates) == (status, bpm, cands)
        b.explain_analysis(*raw)  # darf nichts davon veraendern
        v2 = b.classify_analysis(*raw)
        assert v2 == v

    @pytest.mark.parametrize("raw,status,bpm,cands", GOLDEN)
    def test_allowed_new_values_unchanged(self, raw, status, bpm, cands):
        v = b.classify_analysis(*raw)
        expected = [bpm] if status == b.STATUS_OK else (cands if status != b.STATUS_IMPLAUSIBLE else [])
        assert b.allowed_new_values(v) == expected

    def test_thresholds_are_unchanged(self):
        assert (b.MIN_CONFIDENCE, b.MAX_BEAT_CV, b.AGREE_TOLERANCE, b.HALF_DOUBLE_TOLERANCE) == (1.5, 0.08, 0.04, 0.06)
        assert (b.PLAUSIBLE_MIN, b.PLAUSIBLE_MAX, b.BPM_MIN, b.BPM_MAX) == (40.0, 250.0, 30, 300)

    def test_status_names_unchanged(self):
        assert (b.STATUS_OK, b.STATUS_LOW_CONFIDENCE, b.STATUS_HALF_DOUBLE, b.STATUS_IMPLAUSIBLE, b.STATUS_FAILED) == (
            "OK", "LOW_CONFIDENCE", "HALF_DOUBLE_AMBIGUOUS", "IMPLAUSIBLE", "FAILED")

    def test_decision_functions_do_not_use_the_explanation(self):
        for fn in (b.classify_analysis, b.allowed_new_values, b.plan_bpm_action, b.classify_existing, b.is_consistent):
            assert "explain_analysis" not in inspect.getsource(fn)

    def test_write_path_does_not_use_the_explanation(self):
        import services.library_repair.bpm_executor as ex
        for mod in (bpm_service, ex):
            src = inspect.getsource(mod)
            assert "explain_analysis" not in src and "agreement" not in src and "levels" not in src

    @pytest.mark.parametrize("raw,status,bpm,cands", GOLDEN)
    def test_plan_action_unchanged(self, raw, status, bpm, cands):
        v = b.classify_analysis(*raw)
        for existing in (b.ExistingBpm(b.EXISTING_MISSING), b.ExistingBpm(b.EXISTING_VALID, 100)):
            p1 = b.plan_bpm_action(existing, v, analysis_failed=False)
            b.explain_analysis(*raw)
            assert b.plan_bpm_action(existing, v, analysis_failed=False) == p1


class TestReasons:
    def test_status_ok_has_no_reasons(self):
        assert b.explain_analysis(110.0, 3.36, 110.0, 0.016)["reasons"] == []

    def test_all_applicable_reasons_are_listed_in_status_priority(self):
        assert codes(160.0, 0.3, 80.0, 0.2) == [b.REASON_HALF_DOUBLE, b.REASON_LOW_CONFIDENCE, b.REASON_UNSTABLE_PULSE]
        assert codes(120.0, 0.4, 95.0, 0.2) == [b.REASON_DISAGREE, b.REASON_LOW_CONFIDENCE, b.REASON_UNSTABLE_PULSE]
        assert codes(100.0, 1.0, 100.0, 0.02) == [b.REASON_LOW_CONFIDENCE]
        assert codes(100.0, 3.0, 100.0, 0.2) == [b.REASON_UNSTABLE_PULSE]
        assert codes(30.0, 0.2, 30.0, 0.2) == [b.REASON_IMPLAUSIBLE, b.REASON_LOW_CONFIDENCE, b.REASON_UNSTABLE_PULSE]

    def test_reason_values_and_limits_are_exposed(self):
        r = {x["code"]: x for x in b.explain_analysis(120.0, 0.4, 95.0, 0.2)["reasons"]}
        assert r[b.REASON_LOW_CONFIDENCE] == {"code": "LOW_CONFIDENCE", "value": 0.4, "limit": 1.5}
        assert r[b.REASON_UNSTABLE_PULSE] == {"code": "UNSTABLE_PULSE", "value": 0.2, "limit": 0.08}
        assert r[b.REASON_DISAGREE]["limit"] == 4.0 and r[b.REASON_DISAGREE]["value"] > 4.0

    def test_boundary_values_follow_the_classifier(self):
        assert codes(100.0, 1.5, 100.0, 0.08) == []
        assert codes(100.0, 1.4999, 100.0, 0.08) == [b.REASON_LOW_CONFIDENCE]
        assert codes(100.0, 1.5, 100.0, 0.0801) == [b.REASON_UNSTABLE_PULSE]

    def test_first_reason_matches_status_and_ok_iff_no_reasons_over_a_grid(self):
        values = [None, math.nan, math.inf, 0, 20, 40, 55.5, 70.0, 100.0, 103.9, 104.1, 125.0, 150.0, 200.0, 250.0, 260]
        confs = [None, math.nan, -1.0, 0.0, 1.49, 1.5, 3.0]
        cvs = [None, math.nan, 0.0, 0.08, 0.0801, 0.5]
        seen = set()
        for p in values:
            for s in values:
                for c in confs:
                    for cv in cvs:
                        v = b.classify_analysis(p, c, s, cv)
                        reasons = [r["code"] for r in b.explain_analysis(p, c, s, cv)["reasons"]]
                        assert (v.status == b.STATUS_OK) == (not reasons), (p, c, s, cv)
                        if reasons:
                            first = {b.REASON_IMPLAUSIBLE: b.STATUS_IMPLAUSIBLE,
                                     b.REASON_HALF_DOUBLE: b.STATUS_HALF_DOUBLE}.get(reasons[0], b.STATUS_LOW_CONFIDENCE)
                            assert v.status == first, (p, c, s, cv, reasons)
                        seen.add(v.status)
        assert seen == {b.STATUS_OK, b.STATUS_LOW_CONFIDENCE, b.STATUS_HALF_DOUBLE, b.STATUS_IMPLAUSIBLE}


class TestAgreementAndLevels:
    def test_agreement_states(self):
        assert b.explain_analysis(100.0, 3.0, 101.0, 0.01)["agreement"]["state"] == b.AGREEMENT_AGREE
        assert b.explain_analysis(120.0, 3.0, 95.0, 0.01)["agreement"]["state"] == b.AGREEMENT_DISAGREE
        assert b.explain_analysis(160.0, 3.0, 80.0, 0.01)["agreement"]["state"] == b.AGREEMENT_HALF_DOUBLE
        assert b.explain_analysis(100.0, 3.0, None, 0.01)["agreement"]["state"] == b.AGREEMENT_UNKNOWN
        assert b.explain_analysis(30.0, 3.0, 100.0, 0.01)["agreement"]["state"] == b.AGREEMENT_UNKNOWN

    def test_agreement_numbers(self):
        a = b.explain_analysis(100.0, 3.0, 102.0, 0.01)["agreement"]
        assert (a["difference_bpm"], a["difference_pct"], a["tolerance_pct"]) == (2.0, 2.0, 4.0)
        assert a["ratio"] == 1.02

    def test_levels_for_half_time_real_track(self):
        # echter Track: multifeature 161.9, Percival 80.1
        lv = b.explain_analysis(161.9, 0.94, 80.1, 0.027)["levels"]
        assert lv["high"] == {"bpm": 162, "raw": 161.9, "source": "primary"}
        assert lv["low"] == {"bpm": 80, "raw": 80.1, "source": "secondary"}

    def test_levels_when_secondary_is_the_higher_one(self):
        lv = b.explain_analysis(68.9, 1.8, 137.6, 0.03)["levels"]
        assert (lv["high"]["bpm"], lv["high"]["source"]) == (138, "secondary")
        assert (lv["low"]["bpm"], lv["low"]["source"]) == (69, "primary")

    @pytest.mark.parametrize("raw", [g[0] for g in GOLDEN if g[1] == b.STATUS_HALF_DOUBLE])
    def test_levels_equal_the_candidates(self, raw):
        lv = b.explain_analysis(*raw)["levels"]
        assert sorted([lv["high"]["bpm"], lv["low"]["bpm"]]) == b.classify_analysis(*raw).candidates

    def test_no_levels_without_2_to_1(self):
        for raw in [(100.0, 3.0, 100.0, 0.01), (120.0, 3.0, 95.0, 0.01), (100.0, 3.0, None, None)]:
            assert b.explain_analysis(*raw)["levels"] is None


class TestQuality:
    def test_confidence_and_cv_are_separate_with_values_and_limits(self):
        q = b.explain_analysis(100.0, 0.94, 100.0, 0.027)["quality"]
        assert q["confidence"] == {"value": 0.94, "limit": 1.5, "ok": False}
        assert q["beat_cv"] == {"value": 0.027, "limit": 0.08, "ok": True}

    def test_missing_cv_is_not_judged(self):
        q = b.explain_analysis(100.0, 3.0, 100.0, None)["quality"]
        assert q["beat_cv"] == {"value": None, "limit": 0.08, "ok": None}

    def test_missing_confidence_counts_as_zero_like_the_classifier(self):
        q = b.explain_analysis(100.0, None, 100.0, 0.01)["quality"]
        assert q["confidence"] == {"value": None, "limit": 1.5, "ok": False}
        assert b.classify_analysis(100.0, None, 100.0, 0.01).status == b.STATUS_LOW_CONFIDENCE

    def test_output_is_json_safe_for_non_finite_input(self):
        out = b.explain_analysis(math.nan, math.inf, math.nan, math.inf)
        json.dumps(out, allow_nan=False)


def track(n=1):
    return {"id": f"id{n}", "rel": f"A/{n}.m4a", "size": 10, "mtime_ns": 20, "artist": "A", "title": "T",
            "album": "Al", "existing_state": "MISSING", "existing_bpm": None, "read_error": None}


def entry(t, primary, conf, secondary, cv, ok=True):
    return {"rel": t["rel"], "size": t["size"], "mtime_ns": t["mtime_ns"], "sha256": "0" * 64,
            "engine": engine.engine_id(), "revision": engine.ANALYSIS_REVISION,
            "analysed_at": "2026-12-20T00:00:00+00:00", "ok": ok, "error": None if ok else "kaputt",
            "raw": {"primary": primary, "confidence": conf, "secondary": secondary, "beat_cv": cv,
                    "duration": 100.0} if ok else None}


class TestApiCompatibility:
    def test_legacy_keys_keep_their_values_and_new_keys_are_added(self):
        t = track()
        row = bsvc.build_row(t, entry(t, 161.9, 0.94, 80.1, 0.027))
        a = row["analysis"]
        assert LEGACY_KEYS <= set(a) and NEW_KEYS <= set(a)
        assert (a["status"], a["bpm"], a["candidates"], a["raw_bpm"], a["secondary_bpm"], a["confidence"],
                a["beat_cv"]) == (b.STATUS_HALF_DOUBLE, None, [80, 162], 161.9, 80.1, 0.94, 0.027)
        assert (row["action"], row["candidates"], row["bulk_eligible"], row["issue_code"]) == (
            b.ACTION_REVIEW, [80, 162], False, b.CODE_MISSING)

    def test_failed_analysis_block_is_unchanged(self):
        t = track()
        a = bsvc.build_row(t, entry(t, 0, 0, 0, 0, ok=False))["analysis"]
        assert a["status"] == b.STATUS_FAILED and not (NEW_KEYS & set(a))

    def test_schema_accepts_old_and_new_payloads(self):
        old = BpmAnalysisSchema(**{k: v for k, v in {"status": "OK", "bpm": 100, "candidates": [100]}.items()})
        assert old.reasons == [] and old.agreement is None and old.quality is None and old.levels is None
        t = track()
        a = bsvc.build_row(t, entry(t, 161.9, 0.94, 80.1, 0.027))["analysis"]
        new = BpmAnalysisSchema(**a)
        assert [r.code for r in new.reasons] == ["HALF_DOUBLE", "LOW_CONFIDENCE"]
        assert new.levels.high.bpm == 162 and new.quality.beat_cv.ok is True

    def test_preview_response_serialises_with_new_fields(self):
        t = track()
        scan = {"scan_id": "s", "scanned_at": "x", "tracks": [t]}
        prev = bsvc.build_preview(scan, {t["rel"]: entry(t, 161.9, 0.94, 80.1, 0.027)})
        res = BpmPreviewResponse(scanned=True, **prev).model_dump()
        a = res["rows"][0]["analysis"]
        assert a["levels"]["low"]["bpm"] == 80 and a["agreement"]["state"] == "HALF_DOUBLE"
        assert res["rows"][0]["candidates"] == [80, 162]

    def test_journal_decision_has_no_new_keys(self):
        t = track()
        t["existing_state"] = "MISSING"
        row = bsvc.build_row(t, entry(t, 161.9, 0.94, 80.1, 0.027))
        item = bpm_service.ApplyItem(track_id=t["id"], new_bpm=162, individually_confirmed=True, overwrite_confirmed=False)
        d = bpm_service._decision("tester", "s", item, t, row)
        assert set(d["analysis"]) == {"status", "raw_bpm", "secondary_bpm", "confidence", "candidates", "reason",
                                      "analysed_at"}

    def test_overview_counts_are_unchanged(self):
        ts = [track(1), track(2), track(3)]
        es = {ts[0]["rel"]: entry(ts[0], 100.0, 3.0, 100.0, 0.01),
              ts[1]["rel"]: entry(ts[1], 160.0, 3.0, 80.0, 0.01),
              ts[2]["rel"]: entry(ts[2], 100.0, 0.5, 100.0, 0.01)}
        o = bsvc.build_overview({"scan_id": "s", "scanned_at": "x", "tracks": ts}, es)
        assert (o["analysed"], o["analysis_ok"], o["uncertain"]) == (3, 1, 2)


# ── UI (echte Ausfuehrung in node) ─────────────────────────────────────────

_HARNESS = r"""
const fs = require("fs");
const [commonPath, jsPath, payload] = process.argv.slice(2);
const mkEl = (id) => ({ id, hidden: false, textContent: "", innerHTML: "", className: "", style: {}, disabled: false,
  dataset: {}, classList: { add() {}, remove() {}, contains: () => false, toggle() {} }, setAttribute() {},
  getAttribute: () => null, querySelector: () => null, addEventListener() {}, appendChild() {}, remove() {} });
const els = {};
global.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
global.document = { querySelector: () => null, querySelectorAll: () => [], getElementById: (id) => (els[id] = els[id] || mkEl(id)),
  createElement: () => mkEl("c"), addEventListener() {}, documentElement: { getAttribute: () => "dark", setAttribute() {} },
  body: { appendChild() {}, classList: { toggle() {}, remove() {}, contains: () => false } } };
global.window = { addEventListener() {} };
global.console = { ...console, error: () => {} };
global.fetch = async () => ({ status: 500, ok: false, text: async () => "" });
const src = fs.readFileSync(commonPath, "utf-8") + "\n" + fs.readFileSync(jsPath, "utf-8");
const api = new Function(src + "\nreturn { _bpmDetails, _bpmReasonText };")();
const a = JSON.parse(fs.readFileSync(payload, "utf-8"));
console.log(JSON.stringify({ html: api._bpmDetails(a) }));
"""


def render(tmp_path, analysis):
    script, spec = tmp_path / "h.js", tmp_path / "a.json"
    script.write_text(_HARNESS, encoding="utf-8")
    spec.write_text(json.dumps(analysis), encoding="utf-8")
    res = subprocess.run([_NODE, str(script), str(COMMON_JS), str(JS), str(spec)], capture_output=True, text=True,
                         timeout=60, check=True)
    return json.loads(res.stdout.strip().splitlines()[-1])["html"]


@requires_node
class TestUi:
    def analysis(self, *raw):
        return {**b.explain_analysis(*raw), "status": "X"}

    def test_both_tempo_levels_confidence_and_cv_are_shown_separately(self, tmp_path):
        html = render(tmp_path, self.analysis(161.9, 0.94, 80.1, 0.027))
        assert "Hohe Ebene <strong>162</strong> BPM (Schätzer A)" in html
        assert "Tiefe Ebene <strong>80</strong> BPM (Schätzer B)" in html
        assert "Confidence 0.94" in html and "Beat-CV 0.027" in html
        assert "Halb-/Doppeltempo möglich" in html and "Niedrige Confidence" in html
        assert "Unregelmäßiger Puls" not in html

    def test_all_reasons_are_listed(self, tmp_path):
        html = render(tmp_path, self.analysis(120.0, 0.4, 95.0, 0.2))
        for text in ("Die Schätzer sind uneinig", "Niedrige Confidence", "Unregelmäßiger Puls"):
            assert text in html
        assert "Hohe Ebene" not in html

    def test_nothing_is_rendered_for_old_payloads_and_ok_has_no_reason_list(self, tmp_path):
        assert render(tmp_path, {"status": "OK"}) == ""
        html = render(tmp_path, self.analysis(110.0, 3.36, 110.0, 0.016))
        assert "<li>" not in html and "Confidence 3.36" in html

    def test_server_values_are_escaped(self, tmp_path):
        a = self.analysis(110.0, 3.0, 110.0, 0.01)
        a["reasons"] = [{"code": "<img src=x onerror=1>", "value": None, "limit": None}]
        html = render(tmp_path, a)
        assert "<img" not in html and "&lt;img" in html

    def test_ui_adds_no_new_action_or_endpoint(self):
        js = JS.read_text(encoding="utf-8")
        start, end = js.index("// ── Details zur Unsicherheit"), js.index("function _bpmTrackCell")
        block = js[start:end]
        for forbidden in ("ccApi", "fetch(", "<button", "<input", "data-bpm", "confirm("):
            assert forbidden not in block
