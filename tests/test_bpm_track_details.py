# -*- coding: utf-8 -*-
"""BPM Analyzer: Track-Details, Blättern, Filter der Vorschau und die zweistufige Freigabe.

Alle Skripte der Seite laufen zusammen in node gegen ein kleines Fake-DOM; nur Netz und
Tabler-Seitenpanels sind ersetzt."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_bpm_tag_audit import payload, ui_row, ui_verdict
from tests.test_control_center_bpm_reference_page import overview as ref_overview
from tests.test_control_center_bpm_reference_page import ref, tracks
from tests.test_control_center_bpm_reference_page import row as ref_row

STATIC = Path(__file__).resolve().parent.parent / "control_center" / "static"
SCRIPTS = [STATIC / "common.js"] + [STATIC / "pages" / f"{n}.js" for n in (
    "bpm_release", "bpm_preview_filters", "bpm_overview", "bpm_recommend", "bpm_collect", "bpm_autopilot", "bpm_analyzer", "bpm_history", "bpm_reference", "bpm_tag_audit", "bpm_segment_start", "bpm_tag_correct", "bpm_precision",
    "bpm_track_summary", "bpm_track_details")]
_NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(_NODE is None, reason="node nicht installiert")

API = "/api/v1/music-intelligence/bpm"
APPLY = f"POST {API}/apply"

_HARNESS = r"""
const fs = require("fs");
const sc = JSON.parse(fs.readFileSync(process.argv[2], "utf-8"));
const els = {}; const docL = {}; const calls = [], toasts = [], confirms = [], shown = [];
const mk = (id) => { const L = {};
  return { id, innerHTML: "", textContent: "", value: "", dataset: {}, disabled: false, checked: false, isConnected: true,
    classList: { add() {}, remove() {}, contains: () => false, toggle() {} }, setAttribute() {}, getAttribute: () => null,
    querySelector: () => null, addEventListener: (t, f) => { (L[t] = L[t] || []).push(f); }, appendChild() {}, append() {}, remove() {},
    focus() {}, _l: L }; };
const el = (id) => (els[id] = els[id] || mk(id));
// Reiter aus der Adresse: von Tabler schon geöffnet, bevor die Skripte zuhören
const tabLink = { ...mk("tab"), classList: { contains: (c) => c === "active" } }; tabLink.dispatchEvent = (e) => (tabLink._l[e.type] || []).forEach((f) => f(e));
const store = sc.store || {};
global.localStorage = { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; }, removeItem: (k) => { delete store[k]; } };
global.document = { activeElement: null, querySelector: (s) => (sc.hash && s === `a[href="${sc.hash}"]` ? tabLink : s === ".offcanvas.show" ? Object.values(els).find((e) => e._oc && e._oc.open) || null : null), querySelectorAll: () => [], getElementById: el, createElement: () => mk("c"),
  addEventListener: (t, f) => { (docL[t] = docL[t] || []).push(f); }, removeEventListener: (t, f) => { docL[t] = (docL[t] || []).filter((x) => x !== f); }, dispatchEvent: (e) => (docL[e.type] || []).forEach((f) => f(e)),
  documentElement: { getAttribute: () => "dark", setAttribute() {} }, body: { appendChild() {}, classList: { toggle() {}, remove() {}, contains: () => false } } };
const fire = (id, type, ev) => (el(id)._l[type] || []).map((f) => f(ev || {}));
class Offcanvas { constructor(e) { this.e = e; this.open = false; }
  static getOrCreateInstance(e) { return (e._oc = e._oc || new Offcanvas(e)); }
  show() { this.open = true; shown.push(this.e.id); }
  hide() { if (this.open) { this.open = false; fire(this.e.id, "hidden.bs.offcanvas"); } } }
global.window = { addEventListener() {}, location: { pathname: "/bpm-analyzer", hash: sc.hash || "", search: "" }, tabler: { Offcanvas } };
global.setInterval = () => 0;
global.fetch = async (url, opts) => {
  const method = (opts && opts.method) || "GET";
  calls.push({ call: method + " " + url, body: opts && opts.body ? JSON.parse(opts.body) : null });
  const r = sc.responses[method + " " + url] || { status: 500, body: { error: { message: "unerwartet" } } };
  return { status: r.status, ok: r.status < 300, text: async () => JSON.stringify(r.body) };
};
const src = sc.scripts.map((p) => fs.readFileSync(p, "utf-8")).join("\n").replace(/\ninitBpmPage\(\);\s*\n/, "\n")
  + "\nccToast = (k, t) => { toasts.push(k + '|' + t); }; ccConfirm = async (o) => { confirms.push(o); return sc.confirm !== false; };"
  + "\nreturn { load_only: _bpmLoadAll, history: _bpmLoadHistory, audit: _baudLoad, seg: _bsegLoad, guide: _brefLoad, precision: _bpreLoad, load: async () => { _bpmBind(); await _bpmLoadAll(); }, state: () => ({ details: _bdet.id, release: Boolean(_brel.current) }) };";
const api = new Function("toasts", "confirms", "sc", src)(toasts, confirms, sc);
const tick = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setImmediate(r)); };
const button = (cls, dataset) => ({ disabled: false, dataset, classList: { contains: (c) => c === cls } });
(async () => {
  await api.load(); await tick();
  const steps = [];
  for (const op of sc.ops) {
    if (op.op === "open") (docL.click || []).forEach((f) => f({ target: { closest: (s) => (s === ".bpm-details-open" ? { dataset: { key: op.id }, closest: (h) => (h === op.host ? {} : null) } : null) } }));
    if (op.op === "run") { await api.history(); fire("bpm-history-content", "click", { target: { closest: () => ({ dataset: { key: op.id } }) } }); }
    if (op.op === "dom") (docL.DOMContentLoaded || []).forEach((f) => f());
    if (op.op === "go") fire("bpm-overview-content", "click", { target: { closest: (s) => (s === ".bov-go" ? { dataset: { tab: op.tab, filter: op.filter } } : null) } });
    if (op.op === "auto") { fire("bpm-overview-content", "click", { target: { closest: (s) => (s === ".bauto-start" ? {} : null) } }); for (let i = 0; i < 12; i++) await tick(); }
    if (op.op === "precise") fire("bpm-precision", "click", { target: { closest: (s) => (s === op.cls ? {} : null) } });
    if (op.op === "stale") fire("bpm-stale-content", "click", { target: { closest: () => ({}) } });
    if (op.op === "audit") await api.audit();
    if (op.op === "picks") fire("bpm-tag-collect-review", "click");
    if (op.op === "beatless") fire("bpm-audit-bulk", "click", { target: { closest: (s) => (s === ".bcor-beatless" ? {} : null) } });
    if (op.op === "supported") fire("bpm-audit-bulk", "click", { target: { closest: (s) => (s === ".bcor-plausible" ? {} : null) } });
    if (op.op === "seg") { await api.seg(op.scope); if (op.start) fire(op.host, "click", { target: { closest: () => ({}) } }); }
    if (op.op === "precision") await api.precision();
    if (op.op === "guide") await api.guide();
    if (op.op === "unpick") fire("bpm-apply-body", "change", { target: { checked: false, dataset: { id: op.id }, classList: { contains: (c) => c === "brel-pick" } } });
    if (op.op === "nav") fire(op.id, "click");
    if (op.op === "key") (docL.keydown || []).forEach((f) => f({ key: op.key, preventDefault() {}, ctrlKey: Boolean(op.ctrl), target: { closest: () => (op.typing ? {} : null) } }));
    if (op.op === "next_after") { el("bpm-apply-next").checked = true; fire("bpm-apply-body", "change", { target: { id: "bpm-apply-next", checked: true, dataset: {}, classList: { contains: () => false } } }); }
    if (op.op === "set") fire(op.id, op.type || "change", { target: { value: op.value } });
    if (op.op === "audit_group") fire("bpm-audit-pills", "click", { target: { closest: () => ({ dataset: { group: op.group } }) } });
    if (op.op === "pill") fire("bpm-preview-pills", "click", { target: { closest: () => ({ dataset: { group: op.group } }) } });
    if (op.op === "list") { const b = { id: op.id, disabled: false, dataset: op.data || {}, classList: { contains: (c) => c === op.cls } }; fire("bpm-preview-content", "click", { target: { closest: () => b } }); }
    if (op.op === "sel") fire("bpm-preview-content", "change", { target: { checked: true, dataset: { id: op.id }, classList: { contains: (c) => c === "bpm-sel-ready" } } });
    if (op.op === "mark") fire("bpm-details-body", "click", { target: { closest: () => button("bpm-review-pick", { id: op.id, bpm: String(op.bpm) }) } });
    if (op.op === "reload") { sc.responses["GET /api/v1/music-intelligence/bpm/preview"].body.rows = op.rows; await api.load_only(); }
    if (op.op === "act") fire("bpm-details-body", "click", { target: { closest: () => button("bdet-act", { act: op.act, bpm: String(op.bpm) }) } });
    if (op.op === "choose") fire("bpm-details-body", "click", { target: { closest: () => button("bref-choose", { act: op.act, id: op.id, ref: op.ref }) } });
    if (op.op === "check") { el("bpm-apply-check").checked = true; fire("bpm-apply-body", "change", { target: { dataset: {}, classList: { contains: () => false } } }); }
    if (op.op === "confirm") fire("bpm-apply-confirm", "click");
    if (op.op === "close") el(op.id)._oc.hide();
    await tick();
    steps.push({ ...api.state(), details_open: Boolean(el("bpm-details-panel")._oc?.open), release_open: Boolean(el("bpm-apply-panel")._oc?.open),
      disabled: el("bpm-apply-confirm").disabled, position: el("bpm-details-position").textContent, next_off: el("bpm-details-next").disabled });
  }
  console.log(JSON.stringify({ store, collected: el("bpm-collect-count").textContent, tag_picks: el("bpm-tag-collect-count").textContent, steps, calls, toasts, confirms, shown, details: el("bpm-details-body").innerHTML, release: el("bpm-apply-body").innerHTML,
    overview: el("bpm-overview-content").innerHTML, counts: [el("bpm-count-preview").innerHTML, el("bpm-count-audit").innerHTML], stale: el("bpm-stale-content").innerHTML,
    audit: el("bpm-audit-content").innerHTML, audit_pills: el("bpm-audit-pills").innerHTML, audit_bulk: el("bpm-audit-bulk").innerHTML, precision: el("bpm-precision").innerHTML, segments: [el("bpm-segment-start").innerHTML, el("bpm-segment-open").innerHTML],
    guide: el("bpm-ref-guide").innerHTML, run: el("bpm-run-body").innerHTML, undo: el("bpm-run-undo").textContent, run_open: Boolean(el("bpm-run-panel")._oc?.open), history: el("bpm-history-content").innerHTML, list: el("bpm-preview-content").innerHTML, pills: el("bpm-preview-pills").innerHTML, reasons: el("bpm-preview-reason").innerHTML }));
  process.exit(0);
})().catch((e) => { process.stderr.write(String((e && e.stack) || e)); process.exit(1); });
"""


def analysis(status="OK", **kw):
    a = {"status": status, "failed": False, "bpm": 128, "raw_bpm": 128.1, "secondary_bpm": 127.9, "confidence": 2.4, "beat_cv": 0.031,
         "candidates": [128], "reason": "", "reasons": [], "levels": None, "segment_quality": None,
         "quality": {"confidence": {"value": 2.4, "limit": 1.5, "ok": True}, "beat_cv": {"value": 0.031, "limit": 0.08, "ok": True}}}
    return {**a, **kw}


def prow(tid, **kw):
    r = {"track_id": tid, "rel": f"A/{tid}.m4a", "artist": "Artist", "title": f"Titel {tid}", "album": "Album", "existing_bpm": None,
         "existing_state": "MISSING", "cache_state": "CURRENT", "analysis": analysis(), "issue_code": "BPM_MISSING", "action": "SET_BPM",
         "proposed_bpm": 128, "candidates": [128], "bulk_eligible": True, "requires_single_confirmation": False, "reason": "Eindeutig."}
    return {**r, **kw}


SEGMENTS = {"revision": 1, "status": "MULTI_CLUSTER", "segment_count": 2, "median_ratio": 1.5, "segments": [
    {"index": 1, "start": 0.0, "end": 60.0, "primary": 160.0, "percival": 80.0, "ratio": 2.0, "confidence": 1.0, "beat_cv": 0.05, "status": "VALID"},
    {"index": 2, "start": 30.0, "end": 90.0, "primary": 260.0, "percival": 80.0, "ratio": 3.25, "confidence": 1.0, "beat_cv": 0.05, "status": "OUT_OF_RANGE"}]}
LEVELS = {"high": {"bpm": 160, "raw": 160.2, "source": "primary"}, "low": {"bpm": 80, "raw": 80.1, "source": "secondary"}}
READY = prow("ready")
REVIEW = prow("review", bulk_eligible=False, action="REVIEW_REQUIRED", proposed_bpm=None, candidates=[80, 160], reason="Halb oder doppelt?",
              analysis=analysis("HALF_DOUBLE_AMBIGUOUS", levels=LEVELS, segment_quality=SEGMENTS, candidates=[80, 160],
                                reasons=[{"code": "HALF_DOUBLE", "value": 2.0, "limit": 2.0}]))
OVER = prow("over", bulk_eligible=False, action="OVERRIDE_REVIEW", issue_code="BPM_DISAGREEMENT", existing_bpm=100, existing_state="VALID")
FAILED = prow("failed", bulk_eligible=False, action="NONE", issue_code="BPM_ANALYSIS_FAILED", proposed_bpm=None, candidates=[],
              analysis=analysis("FAILED", failed=True, confidence=None, beat_cv=None, raw_bpm=None, secondary_bpm=None, candidates=[], quality=None))
AUDITED = prow("id001", bulk_eligible=False, action="NONE", issue_code=None, existing_bpm=172, existing_state="VALID", proposed_bpm=None)


def run(tmp_path, ops, rows=(READY, REVIEW, OVER, FAILED, AUDITED), refs=(), responses=None, **kw):
    groups = {"ready": 1, "review": 1, "disagreement": 1, "failed": 1}
    ov = {"scanned": True, "scan_id": "s1", "scanned_at": None, "engine_available": True, "engine": "e", "analysis_running": False,
          **{k: 0 for k in ("tracks_total", "with_bpm", "missing", "invalid", "analysed", "analysis_ok", "uncertain", "failed",
                            "disagreements", "pending", "stale", "unreadable")}}
    audit = ui_row(1, options=[{"bpm": 86, "kinds": ["LEVEL_LOW"]}], reviewed=False)
    resp = {f"GET {API}/overview": {"status": 200, "body": ov},
            f"GET {API}/preview": {"status": 200, "body": {"scanned": True, "scan_id": "s1", "rows": list(rows), "groups": groups}},
            f"GET {API}/reference/overview": ref_overview(), f"GET {API}/reference/tracks": tracks(list(refs)),
            f"GET {API}/tag-audit": {"status": 200, "body": payload([audit])},
            APPLY: {"status": 200, "body": {"job_id": "j1"}}, **(responses or {})}
    script, spec = tmp_path / "h.js", tmp_path / "s.json"
    script.write_text(_HARNESS, encoding="utf-8")
    spec.write_text(json.dumps({"scripts": [str(p) for p in SCRIPTS], "responses": resp, "ops": ops, **kw}), encoding="utf-8")
    res = subprocess.run([_NODE, str(script), str(spec)], capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


def open_(tid):
    return {"op": "open", "id": tid}


def act(name, bpm=0):
    return {"op": "act", "act": name, "bpm": bpm}


CHECK, CONFIRM = {"op": "check"}, {"op": "confirm"}


def posts(out):
    # Das Seitenprotokoll aus common.js gehört nicht zum BPM Analyzer.
    return [c for c in out["calls"] if c["call"].startswith("POST") and "/debug-log" not in c["call"]]


class TestContent:
    @pytest.mark.parametrize("tid", ["ready", "review", "over", "failed", "id001"])
    def test_result_and_decision_come_first_and_measurements_are_folded(self, tmp_path, tid):
        html = run(tmp_path, [open_(tid)])["details"]
        more = html.index("Messdetails")
        assert html.index('class="cc-bpm-number') < html.index(">Entscheidung<") < more and ">Referenz<" in html
        assert '<details class="card card-sm" id="bpm-details-more">' in html
        for title in ("Kennzahlen", "Tempoebenen", "Analyse-Kandidaten", "Segmentanalyse"):
            assert html.index(f">{title}<") > more
        assert "undefined" not in html and "NaN" not in html and "[object" not in html

    def test_levels_segments_and_both_quality_statements(self, tmp_path):
        html = run(tmp_path, [open_("review")])["details"]
        assert "160 BPM" in html and "hohe Ebene" in html and "gemessen von Percival (80.1)" in html
        assert "Verhältnis in Gruppen" in html and "Tempo-Stabilität" in html and "Nicht bewertet" in html
        assert "gültige Segmente: 1 von 2" in html and "außerhalb 40–250 BPM" in html

    def test_confidence_is_a_number_on_its_scale_not_a_percentage(self, tmp_path):
        html = run(tmp_path, [open_("ready")])["details"]
        assert "Confidence 2.40 auf der Skala 0 bis 5.3, Schwelle 1.5" in html
        assert "width: 45.3%" in html and "width: 28.3%" in html and "2.40 %" not in html

    def test_tag_shows_verdict_evidence_and_the_recommended_button_first(self, tmp_path):
        v = ui_verdict(bpm=86, basis="EXACT", segments={"fits": [True, None, False, True], "matching": 2, "valid": 3})
        v["evidence"]["measured"] = {"bpm": 86.0, "relation": "HALF"}
        row = ui_row(1, options=[{"bpm": 80, "kinds": ["REFERENCE"]}, {"bpm": 86, "kinds": ["MEASURED"]}], verdict=v)
        html = run(tmp_path, [open_("id001")], responses={f"GET {API}/tag-audit": {"status": 200, "body": payload([row])}})["details"]
        assert "Anderes Tempo empfohlen" in html and "Der Takt liegt bei 86 BPM" in html
        assert "gleicher Takt, halb gezählt" in html and "2 von 3 Abschnitten treffen den Takt" in html
        assert html.count("btn-primary") == 1 and html.index("86 BPM vormerken") < html.index("80 BPM vormerken") < html.index("172 BPM ist richtig")
        assert "halb gezählt)" in html and "(Referenz)" in html

    def test_failed_track_offers_nothing_to_write(self, tmp_path):
        html = run(tmp_path, [open_("failed")])["details"]
        assert "Es gibt keinen verwertbaren Wert" in html and "bdet-act" not in html

    def test_only_the_missing_source_is_loaded(self, tmp_path):
        calls = [c["call"] for c in run(tmp_path, [open_("ready")])["calls"]]
        assert f"GET {API}/reference/tracks" in calls and f"GET {API}/tag-audit" not in calls
        calls = [c["call"] for c in run(tmp_path, [open_("id001")])["calls"]]
        assert f"GET {API}/tag-audit" in calls and f"GET {API}/reference/tracks" not in calls

    def test_unreachable_source_shows_an_error_and_keeps_the_rest(self, tmp_path):
        out = run(tmp_path, [open_("ready")], responses={f"GET {API}/reference/tracks": {"status": 503, "body": {}}})
        assert "Referenzdaten nicht geladen" in out["details"] and "Erneut versuchen" in out["details"] and "128 BPM prüfen" in out["details"]

    def test_foreign_text_is_escaped(self, tmp_path):
        bad = prow("x", title="<img src=x>", album="<b>", rel="<i>", reason="<script>")
        html = run(tmp_path, [open_("x")], rows=[bad])["details"]
        assert "<img" not in html and "<b>" not in html and "<i>" not in html and "<script>" not in html


class TestRelease:
    def test_details_make_way_for_the_preview_and_nothing_is_sent(self, tmp_path):
        out = run(tmp_path, [open_("ready"), act("ready", 128)])
        assert out["steps"][-1]["release_open"] and not out["steps"][-1]["details_open"]
        assert "kein gültiger Wert" in out["release"] and "128 BPM" in out["release"] and posts(out) == [] and out["confirms"] == []

    @pytest.mark.parametrize("tid,name,bpm,flags", [
        ("ready", "ready", 128, (False, False)), ("review", "review", 80, (True, False)), ("over", "overwrite", 128, (True, True))])
    def test_two_steps_then_exactly_one_request(self, tmp_path, tid, name, bpm, flags):
        out = run(tmp_path, [open_(tid), act(name, bpm), CHECK, CONFIRM])
        assert len(out["confirms"]) == 1 and posts(out) == [{"call": APPLY, "body": {"scan_id": "s1", "confirmed": True, "items": [
            {"track_id": tid, "new_bpm": bpm, "individually_confirmed": flags[0], "overwrite_confirmed": flags[1]}]}}]
        assert not out["steps"][-1]["release_open"] and not out["steps"][-1]["details_open"]

    @pytest.mark.parametrize("tid,name", [("review", "review"), ("over", "overwrite")])
    def test_uncertain_and_overwriting_need_the_checkbox_first(self, tmp_path, tid, name):
        out = run(tmp_path, [open_(tid), act(name, 86), CONFIRM])
        assert out["steps"][-1]["disabled"] and out["confirms"] == [] and posts(out) == []

    def test_declined_confirmation_keeps_the_preview(self, tmp_path):
        out = run(tmp_path, [open_("over"), act("overwrite", 128), CHECK, CONFIRM], confirm=False)
        assert len(out["confirms"]) == 1 and posts(out) == [] and out["steps"][-1]["release_open"]

    def test_back_returns_to_the_details(self, tmp_path):
        out = run(tmp_path, [open_("ready"), act("ready", 128), {"op": "close", "id": "bpm-apply-panel"}])
        assert out["steps"][-1] == {**out["steps"][-1], "details": "ready", "details_open": True, "release_open": False, "release": False}
        assert posts(out) == []

    def test_audit_correction_is_marked_first_and_sends_the_known_request(self, tmp_path):
        out = run(tmp_path, [open_("id001"), act("audit", 86)])
        assert posts(out) == [] and "86 BPM vorgemerkt" in out["details"] and "1 Wert vorgemerkt: prüfen und schreiben" in out["details"]
        out = run(tmp_path, [open_("id001"), act("audit", 86), act("picks", None), CONFIRM])
        assert len(out["confirms"]) == 1
        assert posts(out)[0]["body"]["items"] == [{"track_id": "id001", "new_bpm": 86, "individually_confirmed": True,
                                                   "overwrite_confirmed": True, "source": "tag_audit"}]

    def test_confirmed_value_is_written_for_this_track_only(self, tmp_path):
        refs = [ref_row("ready", status="CONFIRMED", reference_apply=127), ref_row("other", status="CONFIRMED", reference_apply=90)]
        url = f"POST {API}/reference/apply"
        out = run(tmp_path, [open_("ready"), act("reference", 127), CONFIRM], refs=refs,
                  responses={url: {"status": 200, "body": {"job": {"job_id": "j"}, "planned": 1, "skipped": [], "remaining": 0}}})
        assert posts(out) == [{"call": url, "body": {"scan_id": "s1", "track_ids": ["ready"], "confirmed": True}}]


class TestReference:
    def test_confirming_a_match_changes_no_bpm_choice(self, tmp_path):
        url = f"POST {API}/reference/link"
        out = run(tmp_path, [open_("review"), {"op": "choose", "act": "confirm", "id": "review", "ref": "r1"}],
                  refs=[ref_row("review", cands=[ref()])], responses={url: {"status": 200, "body": {}}})
        assert posts(out) == [{"call": url, "body": {"track_id": "review", "action": "confirm", "ref_id": "r1"}}]
        assert out["steps"][-1]["details_open"] and "128.0" in out["details"]
        assert "80 BPM prüfen" in out["details"] and "128 BPM prüfen" not in out["details"]


def names(html):
    return re.findall(r'data-key="([^"]+)"', html)


class TestNavigation:
    def test_pages_through_the_list_in_its_order(self, tmp_path):
        out = run(tmp_path, [open_("ready"), {"op": "nav", "id": "bpm-details-next"}, {"op": "key", "key": "n"}, {"op": "key", "key": "v"}])
        assert [s["details"] for s in out["steps"]] == ["ready", "review", "over", "review"]
        assert out["steps"][0]["position"] == "Track 1 von 4" and posts(out) == []

    def test_last_track_has_no_next(self, tmp_path):
        out = run(tmp_path, [open_("failed"), {"op": "key", "key": "n"}])
        assert out["steps"][-1]["details"] == "failed" and out["steps"][-1]["next_off"]

    def test_uses_the_list_of_the_tab(self, tmp_path):
        out = run(tmp_path, [open_("id001"), {"op": "close", "id": "bpm-details-panel"}, {**open_("id001"), "host": "#bpm-audit-content"}])
        assert out["steps"][-1]["position"] == "Track 1 von 1"

    @pytest.mark.parametrize("op", [{"ctrl": True}, {"typing": True}])
    def test_shortcuts_stay_out_of_the_way(self, tmp_path, op):
        out = run(tmp_path, [open_("ready"), {"op": "key", "key": "n", **op}])
        assert out["steps"][-1]["details"] == "ready"

    def test_no_shortcut_works_in_the_release_panel(self, tmp_path):
        out = run(tmp_path, [open_("ready"), act("ready", 128), {"op": "key", "key": "n"}, {"op": "key", "key": "1"}])
        assert out["steps"][-1]["release_open"] and out["confirms"] == [] and posts(out) == []

    @pytest.mark.parametrize("reviewed,after", [(False, "id002"), (True, "id001")])
    def test_marking_a_tag_moves_on_and_unmarking_stays(self, tmp_path, reviewed, after):
        rows = [ui_row(1, reviewed=reviewed), ui_row(2, reviewed=reviewed)]
        resp = {f"GET {API}/tag-audit": {"status": 200, "body": payload(rows)}, f"POST {API}/tag-review": {"status": 200, "body": {}}}
        ops = [{"op": "audit"}, {"op": "audit_group", "group": "REVIEWED" if reviewed else "todo"}, {**open_("id001"), "host": "#bpm-audit-content"}, act("note")]
        out = run(tmp_path, ops, responses=resp)
        assert out["steps"][-1]["details"] == after and posts(out)[0]["body"]["reviewed"] is not reviewed

    ROWS = [ui_row(1, options=[{"bpm": 86, "kinds": ["MEASURED"]}]), ui_row(2, options=[{"bpm": 90, "kinds": ["MEASURED"]}])]
    IN_LIST = [{"op": "audit"}, {**open_("id001"), "host": "#bpm-audit-content"}]

    def tags(self, rows):
        return {f"GET {API}/tag-audit": {"status": 200, "body": payload(rows)}}

    def test_marked_values_move_on_and_are_written_with_one_confirmation(self, tmp_path):
        ops = [*self.IN_LIST, act("audit", 86), act("audit", 90)]
        out = run(tmp_path, ops, responses=self.tags(self.ROWS))
        assert out["steps"][2]["details"] == "id002" and out["tag_picks"] == "2 Werte vorgemerkt" and posts(out) == []
        out = run(tmp_path, ops + [act("picks", None), CONFIRM], responses=self.tags(self.ROWS))
        assert len(out["confirms"]) == 1 and [(i["track_id"], i["new_bpm"]) for i in posts(out)[0]["body"]["items"]] == [("id001", 86), ("id002", 90)]
        assert all(i["individually_confirmed"] and i["source"] == "tag_audit" for i in posts(out)[0]["body"]["items"])

    def test_tab_from_the_address_loads_after_a_page_reload(self, tmp_path):
        out = run(tmp_path, [{"op": "dom"}], responses=self.tags(self.ROWS), hash="#bpm-tab-audit",
                  store={"cc-bpm-tag-picks": json.dumps({"id001": 86})})
        assert "86 BPM vorgemerkt" in out["audit"] and out["tag_picks"] == "1 Wert vorgemerkt"

    def test_only_the_marked_value_is_highlighted(self, tmp_path):
        rows = [ui_row(1, options=[{"bpm": 86, "kinds": ["MEASURED"]}, {"bpm": 80, "kinds": ["LEVEL_LOW"]}])]
        html = run(tmp_path, [*self.IN_LIST, act("audit", 80)], responses=self.tags(rows))["details"]
        filled = re.findall(r'btn-primary[^>]*data-act="audit" data-bpm="(\d+)"', html)
        assert filled == ["80"]

    def test_unpicked_track_is_not_sent_and_stays_marked(self, tmp_path):
        store = {"cc-bpm-tag-picks": json.dumps({"id001": 86, "id002": 90})}
        out = run(tmp_path, [{"op": "audit"}, {"op": "picks"}, {"op": "unpick", "id": "id002"}, CONFIRM], responses=self.tags(self.ROWS), store=store)
        assert [i["track_id"] for i in posts(out)[0]["body"]["items"]] == ["id001"]
        assert "id002" in json.loads(out["store"]["cc-bpm-tag-picks"])

    def test_outdated_marks_are_dropped_and_only_surprises_are_reported(self, tmp_path):
        rows = [ui_row(1, tag_bpm=86, options=[]), ui_row(2, options=[]), ui_row(3, reviewed=True)]
        store = {"cc-bpm-tag-picks": json.dumps({"id001": 86, "id002": 90, "id003": 70, "weg": 100})}
        out = run(tmp_path, [{"op": "audit"}], responses=self.tags(rows), store=store)
        assert out["tag_picks"] == "" and "warning|2 Vormerkungen entfallen" in out["toasts"]

    def test_small_deviation_is_not_called_another_beat(self, tmp_path):
        v = ui_verdict(bpm=82, basis="IMPRECISE")
        v["evidence"]["measured"] = {"bpm": 164.0, "relation": "OTHER"}
        html = run(tmp_path, self.IN_LIST, responses=self.tags([ui_row(1, tag_bpm=85, options=[{"bpm": 82, "kinds": ["MEASURED"]}], verdict=v)]))["details"]
        assert "wenige BPM daneben" in html and "genauer gemessen" in html

    NEXT = {"op": "next_after"}

    def test_opens_the_next_track_after_sending(self, tmp_path):
        out = run(tmp_path, [open_("ready"), act("ready", 128), self.NEXT, CONFIRM], responses={
            "GET /api/v1/jobs/j1": {"status": 200, "body": {"job_id": "j1", "kind": "bpm_apply", "status": "RUNNING", "progress": 0}}})
        assert len(posts(out)) == 1 and out["steps"][-1]["details"] == "review" and out["steps"][-1]["details_open"]
        assert "Ein Auftrag läuft" in out["details"]

    def test_stays_when_sending_failed_or_was_declined(self, tmp_path):
        ops = [open_("ready"), act("ready", 128), self.NEXT, CONFIRM]
        out = run(tmp_path, ops, responses={APPLY: {"status": 500, "body": {}}})
        assert not out["steps"][-1]["details_open"] and any("nicht gestartet" in t for t in out["toasts"])
        out = run(tmp_path, ops, confirm=False)
        assert posts(out) == [] and out["steps"][-1]["release_open"] and not out["steps"][-1]["details_open"]

    def test_choice_is_missing_without_a_next_track(self, tmp_path):
        assert "bpm-apply-next" in run(tmp_path, [open_("ready"), act("ready", 128)])["release"]
        assert "bpm-apply-next" not in run(tmp_path, [open_("ready"), act("ready", 128)], rows=[READY])["release"]

    def test_rejected_write_is_reported_over_the_panel(self, tmp_path):
        job = {"job_id": "j1", "kind": "bpm_apply", "status": "SUCCEEDED", "progress": 100,
               "result": {"success": 0, "failed": 0, "skipped": 0, "rejected": [{"track_id": "ready", "reason": "x"}], "tracks": []}}
        out = run(tmp_path, [open_("ready"), act("ready", 128), self.NEXT, CONFIRM],
                  responses={"GET /api/v1/jobs/j1": {"status": 200, "body": job}})
        assert "warning|1 Track nicht geschrieben" in out["toasts"] and "Ein Auftrag läuft" not in out["details"]


class TestPreviewFilters:
    def test_pills_count_every_section(self, tmp_path):
        pills = re.sub(r"\s+", " ", re.sub("<[^>]+>", "", run(tmp_path, [])["pills"]))
        assert pills == "Alle 4Bereit 1Unsicher 1Abweichung 1Fehlgeschlagen 1Nicht analysiert 0"

    def test_section_reason_and_search_narrow_the_list(self, tmp_path):
        assert names(run(tmp_path, [{"op": "pill", "group": "disagreement"}])["list"]) == ["over"]
        assert names(run(tmp_path, [{"op": "set", "id": "bpm-preview-reason", "value": "HALF_DOUBLE"}])["list"]) == ["review"]
        assert names(run(tmp_path, [{"op": "set", "id": "bpm-search", "type": "input", "value": "titel fail"}])["list"]) == ["failed"]

    def test_reasons_show_only_what_occurs(self, tmp_path):
        html = run(tmp_path, [])["reasons"]
        assert "Halb-/Doppeltempo (1)" in html and "Segmente nicht stabil (1)" in html and "Schätzer uneinig" not in html

    def test_empty_result_can_be_reset(self, tmp_path):
        ops = [{"op": "pill", "group": "pending"}]
        assert "Filter zurücksetzen" in run(tmp_path, ops)["list"]
        assert len(names(run(tmp_path, ops + [{"op": "list", "id": "bpm-filter-reset"}])["list"])) == 4

    @pytest.mark.parametrize("sort,order", [
        ("", ["b", "none", "a", "c"]), ("artist", ["a", "b", "c", "none"]),
        ("confidence-desc", ["a", "c", "b", "none"]), ("confidence-asc", ["b", "c", "a", "none"]), ("bpm-asc", ["c", "b", "a", "none"])])
    def test_sorting_keeps_missing_values_last(self, tmp_path, sort, order):
        def r(tid, artist, conf, raw):
            return prow(tid, artist=artist, bulk_eligible=False, action="REVIEW_REQUIRED", analysis=analysis(confidence=conf, raw_bpm=raw))
        rows = [r("b", "Beta", 1.0, 100), r("none", "Zeta", None, None), r("a", "alpha", 3.0, 120), r("c", "Ceta", 2.0, 90)]
        assert names(run(tmp_path, [{"op": "set", "id": "bpm-preview-sort", "value": sort}], rows=rows)["list"]) == order

    def test_filter_hides_selected_tracks_from_the_release(self, tmp_path):
        rows = [prow("r1", title="Eins"), prow("r2", title="Zwei")]
        ops = [{"op": "sel", "id": "r1"}, {"op": "sel", "id": "r2"}, {"op": "set", "id": "bpm-search", "type": "input", "value": "Eins"}]
        out = run(tmp_path, ops + [{"op": "list", "id": "bpm-ready-apply"}, CONFIRM], rows=rows)
        assert "Auswahl freigeben (1)" in out["list"] and "1 ausgewählte Tracks sind durch die Filter ausgeblendet" in out["list"]
        assert [i["track_id"] for i in posts(out)[0]["body"]["items"]] == ["r1"]


class TestHistory:
    RUN = {"repair_id": "r1", "started_at": "2026-01-01T10:00:00+00:00", "status": "SUCCESS", "status_counts": {"SUCCESS": 3}}
    UNDO = f"POST {API}/history/r1/undo"

    def track(self, tid, **kw):
        return {"track_id": tid, "rel": f"A/{tid}.m4a", "artist": "Artist", "title": f"Titel {tid}", "album": "Album", "status": "SUCCESS", "error": None,
                "before_bpm": None, "before_state": "MISSING", "after_bpm": 128, "source": None, "undoable": True, "undo_blocker": None, **kw}

    def go(self, tmp_path, ops, tracks=None, **kw):
        tracks = tracks if tracks is not None else [self.track("a"), self.track("b", before_bpm=172, before_state="VALID", after_bpm=86),
                                                    self.track("c", undoable=False, undo_blocker="Später erneut geschrieben")]
        resp = {f"GET {API}/history": {"status": 200, "body": {"runs": [self.RUN, {**self.RUN, "repair_id": "r0", "undo_of": "r1"}]}},
                f"GET {API}/history/r1": {"status": 200, "body": {"run": self.RUN, "scan_id": "s1", "tracks": tracks}},
                self.UNDO: {"status": 200, "body": {"job_id": "j1"}}}
        return run(tmp_path, [{"op": "run", "id": "r1"}, *ops], responses={**resp, **kw.pop("responses", {})}, **kw)

    def test_run_shows_before_and_after_and_why_not(self, tmp_path):
        out = self.go(tmp_path, [])
        assert "172 BPM" in out["run"] and "<strong>86 BPM</strong>" in out["run"] and "ohne BPM-Tag" in out["run"]
        assert "Später erneut geschrieben" in out["run"] and out["undo"] == "2 Tracks rückgängig machen …"
        assert "Rückgängig: Lauf vom" in out["history"] and posts(out) == []

    def test_undo_previews_confirms_and_sends_only_ids(self, tmp_path):
        ops = [{"op": "nav", "id": "bpm-run-undo"}]
        out = self.go(tmp_path, ops)
        assert out["steps"][-1]["release_open"] and not out["run_open"] and posts(out) == [] and "Titel c" not in out["release"]
        out = self.go(tmp_path, ops + [{"op": "unpick", "id": "b"}, CONFIRM])
        assert out["confirms"][0]["title"] == "BPM-Wert zurücksetzen?" and "der BPM-Tag wird entfernt" in out["confirms"][0]["text"]
        assert posts(out) == [{"call": self.UNDO, "body": {"scan_id": "s1", "track_ids": ["a"], "confirmed": True}}]

    def test_declining_sends_nothing_and_back_returns_to_the_run(self, tmp_path):
        ops = [{"op": "nav", "id": "bpm-run-undo"}]
        assert posts(self.go(tmp_path, ops + [CONFIRM], confirm=False)) == []
        out = self.go(tmp_path, ops + [{"op": "close", "id": "bpm-apply-panel"}])
        assert out["run_open"] and posts(out) == []

    def test_nothing_to_undo_and_errors(self, tmp_path):
        out = self.go(tmp_path, [{"op": "nav", "id": "bpm-run-undo"}], tracks=[self.track("c", undoable=False, undo_blocker="x")])
        assert out["undo"] == "Nichts rückgängig zu machen" and not out["steps"][-1]["release_open"]
        out = self.go(tmp_path, [], responses={f"GET {API}/history/r1": {"status": 404, "body": {"error": {"message": "nicht gefunden"}}}})
        assert "nicht gefunden" in out["run"]

    def test_foreign_text_is_escaped(self, tmp_path):
        out = self.go(tmp_path, [], tracks=[self.track("a", title="<img src=x>", rel="<b>", status="FAILED", error="<script>", undoable=False)])
        assert "<img" not in out["run"] and "<b>" not in out["run"] and "<script>" not in out["run"]


class TestConfirmDialog:
    """ccConfirm aus common.js: Schritt 2 jeder Freigabe."""

    HARNESS = r"""
const fs = require("fs");
const L = {}, parts = {};
const node = () => ({ className: "", textContent: "", _l: {}, addEventListener(t, f) { (this._l[t] = this._l[t] || new Set()).add(f); },
  removeEventListener(t, f) { this._l[t]?.delete(f); }, fire(t) { [...(this._l[t] || [])].forEach((f) => f()); } });
const el = Object.assign(node(), { querySelector: (s) => (parts[s] = parts[s] || node()) });
global.document = { getElementById: (id) => (id === "cc-confirm-modal" ? el : null), addEventListener() {}, querySelector: () => null, querySelectorAll: () => [],
  documentElement: { getAttribute: () => "dark", setAttribute() {} }, body: { appendChild() {} } };
// Wie Bootstrap: hide() waehrend der Einblendung bleibt ohne Wirkung.
const modal = { busy: false, open: false, show() { this.open = this.busy = true; }, shown() { this.busy = false; el.fire("shown.bs.modal"); },
  hide() { if (this.busy || !this.open) return; this.open = false; el.fire("hidden.bs.modal"); } };
global.window = { addEventListener() {}, tabler: { Modal: { getOrCreateInstance: () => modal } } };
global.localStorage = { getItem: () => null, setItem() {} };
const ccConfirm = new Function(fs.readFileSync(process.argv[2], "utf-8") + "\nreturn ccConfirm;")();
(async () => {
  const out = {};
  let p = ccConfirm({}); parts[".cc-confirm-ok"].fire("click"); modal.shown(); out.quick = modal.open ? "offen" : await p;
  if (modal.open) { modal.hide(); out.afterBack = await p; }
  p = ccConfirm({}); modal.shown(); modal.hide(); out.back = await p;
  p = ccConfirm({}); modal.shown(); parts[".cc-confirm-ok"].fire("click"); out.ok = await p;
  console.log(JSON.stringify(out)); process.exit(0);
})();
"""

    def test_quick_ok_closes_the_dialog_and_back_is_never_consent(self, tmp_path):
        script = tmp_path / "c.js"
        script.write_text(self.HARNESS, encoding="utf-8")
        res = subprocess.run([_NODE, str(script), str(STATIC / "common.js")], capture_output=True, text=True, timeout=60)
        assert res.returncode == 0, res.stderr
        assert json.loads(res.stdout.strip().splitlines()[-1]) == {"quick": True, "back": False, "ok": True}
