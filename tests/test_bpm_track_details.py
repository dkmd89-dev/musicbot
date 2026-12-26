# -*- coding: utf-8 -*-
"""BPM Analyzer: Track-Details und die zweistufige Freigabe.

Alle Skripte der Seite laufen zusammen in node gegen ein kleines Fake-DOM; nur Netz und
Tabler-Seitenpanels sind ersetzt."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_bpm_tag_audit import payload, ui_row
from tests.test_control_center_bpm_reference_page import overview as ref_overview
from tests.test_control_center_bpm_reference_page import ref, tracks
from tests.test_control_center_bpm_reference_page import row as ref_row

STATIC = Path(__file__).resolve().parent.parent / "control_center" / "static"
SCRIPTS = [STATIC / "common.js"] + [STATIC / "pages" / f"{n}.js" for n in (
    "bpm_release", "bpm_analyzer", "bpm_reference", "bpm_tag_audit", "bpm_segment_start", "bpm_tag_correct",
    "bpm_track_details")]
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
global.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
global.document = { activeElement: null, querySelector: () => null, querySelectorAll: () => [], getElementById: el, createElement: () => mk("c"),
  addEventListener: (t, f) => { (docL[t] = docL[t] || []).push(f); }, dispatchEvent: (e) => (docL[e.type] || []).forEach((f) => f(e)),
  documentElement: { getAttribute: () => "dark", setAttribute() {} }, body: { appendChild() {}, classList: { toggle() {}, remove() {}, contains: () => false } } };
const fire = (id, type, ev) => (el(id)._l[type] || []).map((f) => f(ev || {}));
class Offcanvas { constructor(e) { this.e = e; this.open = false; }
  static getOrCreateInstance(e) { return (e._oc = e._oc || new Offcanvas(e)); }
  show() { this.open = true; shown.push(this.e.id); }
  hide() { if (this.open) { this.open = false; fire(this.e.id, "hidden.bs.offcanvas"); } } }
global.window = { addEventListener() {}, tabler: { Offcanvas } };
global.setInterval = () => 0;
global.fetch = async (url, opts) => {
  const method = (opts && opts.method) || "GET";
  calls.push({ call: method + " " + url, body: opts && opts.body ? JSON.parse(opts.body) : null });
  const r = sc.responses[method + " " + url] || { status: 500, body: { error: { message: "unerwartet" } } };
  return { status: r.status, ok: r.status < 300, text: async () => JSON.stringify(r.body) };
};
const src = sc.scripts.map((p) => fs.readFileSync(p, "utf-8")).join("\n").replace(/\ninitBpmPage\(\);\s*\n/, "\n")
  + "\nccToast = (k, t) => { toasts.push(k + '|' + t); }; ccConfirm = async (o) => { confirms.push(o); return sc.confirm !== false; };"
  + "\nreturn { load: async () => { _bpmBind(); await _bpmLoadAll(); }, state: () => ({ details: _bdet.id, release: Boolean(_brel.current) }) };";
const api = new Function("toasts", "confirms", "sc", src)(toasts, confirms, sc);
const tick = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setImmediate(r)); };
const button = (cls, dataset) => ({ disabled: false, dataset, classList: { contains: (c) => c === cls } });
(async () => {
  await api.load(); await tick();
  const steps = [];
  for (const op of sc.ops) {
    if (op.op === "open") (docL.click || []).forEach((f) => f({ target: { closest: (s) => (s === ".bpm-details-open" ? { dataset: { key: op.id } } : null) } }));
    if (op.op === "act") fire("bpm-details-body", "click", { target: { closest: () => button("bdet-act", { act: op.act, bpm: String(op.bpm) }) } });
    if (op.op === "choose") fire("bpm-details-body", "click", { target: { closest: () => button("bref-choose", { act: op.act, id: op.id, ref: op.ref }) } });
    if (op.op === "check") { el("bpm-apply-check").checked = true; fire("bpm-apply-body", "change", { target: { dataset: {}, classList: { contains: () => false } } }); }
    if (op.op === "confirm") fire("bpm-apply-confirm", "click");
    if (op.op === "close") el(op.id)._oc.hide();
    await tick();
    steps.push({ ...api.state(), details_open: Boolean(el("bpm-details-panel")._oc?.open), release_open: Boolean(el("bpm-apply-panel")._oc?.open),
      disabled: el("bpm-apply-confirm").disabled });
  }
  console.log(JSON.stringify({ steps, calls, toasts, confirms, shown, details: el("bpm-details-body").innerHTML, release: el("bpm-apply-body").innerHTML }));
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
    return [c for c in out["calls"] if c["call"].startswith("POST")]


class TestContent:
    @pytest.mark.parametrize("tid", ["ready", "review", "over", "failed", "id001"])
    def test_every_track_shows_the_six_sections(self, tmp_path, tid):
        html = run(tmp_path, [open_(tid)])["details"]
        for n, title in enumerate(("Kennzahlen", "Tempoebenen", "Analyse-Kandidaten", "Referenz", "Segmentanalyse", "Entscheidung"), 1):
            assert f"{n}. {title}" in html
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

    @pytest.mark.parametrize("tid,name", [("review", "review"), ("over", "overwrite"), ("id001", "audit")])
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

    def test_audit_correction_sends_the_known_request(self, tmp_path):
        out = run(tmp_path, [open_("id001"), act("audit", 86), CHECK, CONFIRM])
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
