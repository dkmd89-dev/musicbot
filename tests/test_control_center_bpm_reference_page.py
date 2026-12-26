# -*- coding: utf-8 -*-
"""BPM Analyzer -> Referenz-Abgleich: Seite, UI-Standard und echte Ausfuehrung von
static/pages/bpm_reference.js (zusammen mit static/common.js) in node gegen ein
Fake-DOM und eine Fake-API (Muster wie tests/test_control_center_admin_page.py)."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

ROOT = Path(__file__).resolve().parent.parent
CC = ROOT / "control_center"
COMMON_JS = CC / "static" / "common.js"
JS = CC / "static" / "pages" / "bpm_reference.js"
TPL = CC / "templates" / "bpm_analyzer.html"
BPM_JS = CC / "static" / "pages" / "bpm_analyzer.js"
_NODE = shutil.which("node")
needs_node = pytest.mark.skipif(_NODE is None, reason="node nicht verfuegbar")
_EMOJI = re.compile(r"[\U0001F300-\U0001FAFF☀-➿]")
API = "/api/v1/music-intelligence/bpm/reference"


@pytest_asyncio.fixture
async def client():
    from control_center.app import create_app

    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()), base_url="http://testserver")
    try:
        yield c
    finally:
        await c.aclose()


# ── Seite und Standard ────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_page_has_reference_tab_inside_bpm_analyzer(client):
    html = (await client.get("/bpm-analyzer")).text
    for needle in ("bpm-tab-reference", "Referenz-Abgleich", "bpm-ref-content", "bpm-ref-bulk-btn", "bpm-ref-filter", "bpm-ref-file",
                   "bpm-ref-import-panel", "bpm-ref-pick-panel", "bpm_reference.js", "bpm_analyzer.js",
                   "bpm-tab-overview", "bpm-tab-preview", "bpm-apply-panel"):
        assert needle in html, needle


@pytest.mark.asyncio
async def test_no_new_parallel_page_or_sidebar_entry(client):
    side = (await client.get("/bpm-analyzer")).text
    side = side[side.index('id="sidebar"'): side.index("</aside>")]
    assert side.count('href="/bpm-analyzer"') == 1 and "bpm-reference" not in side and "referenz" not in side.lower()
    assert (await client.get("/bpm-reference")).status_code == 404


def test_template_and_script_follow_ui_standard():
    html, js = TPL.read_text(encoding="utf-8"), JS.read_text(encoding="utf-8")
    assert "style=" not in html and "onclick=" not in html and "<script>" not in html
    assert not _EMOJI.search(js) and not _EMOJI.search(html)
    assert "confirm(" not in js.replace("ccConfirm(", "") and "alert(" not in js
    assert "fetch(" not in js and "onclick" not in js and "innerHTML" in js and "_escapeHtml" in js
    for m in re.finditer(r'style="([^"]*)"', js):
        assert m.group(1).startswith("width:"), m.group(0)
    assert 'role="dialog"' in html and html.count("offcanvas offcanvas-end") >= 3


def test_script_never_touches_write_or_analysis_endpoints():
    js = JS.read_text(encoding="utf-8")
    # Schreiben nur ueber den Referenz-Endpunkt (der serverseitig neu prueft und den bestehenden Job startet),
    # nie direkt ueber die Endpunkte des BPM Analyzers.
    assert "_BPM_API" not in js and "/bpm/apply" not in js and "/analyze" not in js and "/scan" not in js
    assert "/jobs" not in js and js.count("/apply`") == 1
    calls = set(re.findall(r'ccApi\("(GET|POST)",\s*`\$\{_BREF_API\}(/[a-z/]+)`', js))
    assert calls == {("GET", "/overview"), ("GET", "/tracks"), ("POST", "/link"), ("POST", "/link/bulk"), ("POST", "/apply"),
                     ("POST", "/import/preview"), ("POST", "/import/commit")}
    assert js.count("/import/commit`") == 1


def test_existing_bpm_script_is_untouched_by_reference_feature():
    js = BPM_JS.read_text(encoding="utf-8")
    assert "reference" not in js.lower() and js.count("/apply`") == 1


@needs_node
def test_script_has_valid_syntax():
    assert subprocess.run([_NODE, "--check", str(JS)], capture_output=True).returncode == 0


# ── Echte Ausfuehrung in node ──────────────────────────────────────────────

_HARNESS = r"""
const fs = require("fs");
const [commonPath, jsPath, scenarioJson] = process.argv.slice(2);
const sc = JSON.parse(fs.readFileSync(scenarioJson, "utf-8"));
const els = {};
const mkEl = (id) => {
  const cls = new Set(); const attrs = {}; const listeners = {};
  return { id, hidden: false, textContent: "", innerHTML: "", className: "", style: {}, disabled: false, checked: false,
    value: "", dataset: {}, files: [],
    classList: { add: (c) => cls.add(c), remove: (...cs) => cs.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c), toggle: () => {} },
    setAttribute: (k, v) => { attrs[k] = v; }, getAttribute: (k) => attrs[k], querySelector: () => null,
    addEventListener: (t, f) => { (listeners[t] = listeners[t] || []).push(f); }, appendChild: () => {}, remove: () => {},
    click: () => {}, _listeners: listeners };
};
global.localStorage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
global.document = {
  querySelector: (sel) => (sel.includes("bpm-ref-policy") && sc.policy ? { value: sc.policy } : null),
  querySelectorAll: () => [], getElementById: (id) => (els[id] = els[id] || mkEl(id)),
  createElement: () => mkEl("created"), addEventListener: () => {},
  documentElement: { getAttribute: () => "dark", setAttribute: () => {} },
  body: { appendChild: () => {}, classList: { toggle() {}, remove() {}, contains: () => false } },
};
global.window = { addEventListener() {} };
global.console = { ...console, error: () => {} };
const realSetTimeout = setTimeout;
global.setTimeout = (fn, ms) => realSetTimeout(fn, Math.min(ms || 0, 1));
const calls = []; const toasts = []; const confirms = [];
const responses = sc.responses;
global.fetch = async (url, opts) => {
  const method = (opts && opts.method) || "GET";
  calls.push({ call: method + " " + url, body: opts && opts.body ? JSON.parse(opts.body) : null });
  let r = responses[method + " " + url.split("?")[0]];
  if (Array.isArray(r)) r = r.length > 1 ? r.shift() : r[0];
  if (!r) r = { status: 500, body: { error: { message: "unerwartet" } } };
  return { status: r.status, ok: r.status >= 200 && r.status < 300, text: async () => (r.body === undefined ? "" : JSON.stringify(r.body)) };
};
const src = "const _bpm = { busy: false };\n" + fs.readFileSync(commonPath, "utf-8") + "\n"
  + fs.readFileSync(jsPath.replace("bpm_reference.js", "bpm_release.js"), "utf-8") + "\n" + fs.readFileSync(jsPath, "utf-8")
  + "\n;ccToast = (k, t, x) => { toasts.push([k, t, x || ''].join('|')); };"
  + "\nccConfirm = async (o) => { confirms.push(o); return sc.confirm !== false; };";
const api = new Function("toasts", "confirms", "sc", src + "\nreturn { _bref, _brefLoad, _brefChooseFile, _brefCommitImport };")(toasts, confirms, sc);
const tick = () => new Promise((r) => realSetTimeout(r, 15));
const fire = (id, type, ev) => (document.getElementById(id)._listeners[type] || []).forEach((f) => f(ev || {}));
(async () => {
  await tick();
  for (const op of sc.ops || []) {
    if (op.op === "load") await api._brefLoad();
    if (op.op === "file") await api._brefChooseFile({ name: op.name, text: async () => op.content });
    if (op.op === "commit") await api._brefCommitImport();
    if (op.op === "set") document.getElementById(op.id)[op.key] = op.value;
    if (op.op === "fire") fire(op.id, op.type, op.event);
    if (op.op === "click") {
      const cl = new Set(op.classes);
      fire(op.id, "click", { target: { closest: () => ({ classList: { contains: (c) => cl.has(c) }, dataset: op.dataset || {} }) } });
    }
    await tick(); await tick();
  }
  const out = {};
  for (const [id, e] of Object.entries(els)) out[id] = { html: e.innerHTML, disabled: e.disabled, text: e.textContent };
  console.log(JSON.stringify({ els: out, calls, toasts, confirms }));
})().catch((e) => { process.stderr.write(String((e && e.stack) || e)); process.exit(1); });
"""

PROVIDERS = [
    {"name": "manual_csv", "label": "CSV-Import (manuell)", "kind": "manual_csv", "available": True, "reason": None},
    {"name": "beatport_api", "label": "Beatport API (offiziell)", "kind": "official_api", "available": False,
     "reason": "Nicht freigeschaltet: Die offizielle Beatport-API erfordert eine vorherige Genehmigung."},
]


def ref(bpm=128.0, url="https://www.beatport.com/track/x/1", title="Song <b>", **kw):
    return {"ref_id": "r1", "artist": "Artist", "title": title, "version": "Extended Mix", "bpm": bpm, "label": "Label",
            "release": "Release", "source": "beatport_csv_manual", "source_name": "Beatport (manueller CSV-Import)",
            "url": url, "quality": "ARTIST_TITLE_VERSION", "note": "", **kw}


def row(tid, *, artist="Artist", status="UNIQUE", relation="MATCH", fclass="match", reference=True, cands=None,
        analysis=True, **extra):
    r = {
        "track_id": tid, "rel": f"A/{tid}.m4a", "artist": artist, "title": f"Titel {tid}", "album": "Album",
        "existing_state": "MISSING",
        "analysis": {"status": "OK", "essentia": 128.2, "percival": 128.0, "second": None, "confidence": 2.1,
                     "candidates": [128], "failed": False} if analysis else None,
        "assignment": {"status": status, "quality": "ARTIST_TITLE_VERSION", "confirmed": status == "CONFIRMED",
                       "rejected": 0, "candidates": cands if cands is not None else [ref()]},
        "reference": ref() if reference else None,
        "comparison": {"relation": relation, "per_estimator": {"essentia": "MATCH"}, "delta_bpm": -0.2, "note": ""},
        "filter_class": fclass,
    }
    r.update(extra)
    return r


def overview(**kw):
    o = {"providers": PROVIDERS, "scanned": True, "scan_has_isrc": True, "open_tracks": 3,
         "groups": {"match": 1}, "entries_total": 2, "sources": [], "confirmed": 0, "rejected": 0,
         "second_method_tracks": 0, "imports": []}
    o.update(kw)
    return {"status": 200, "body": o}


def tracks(rows, scanned=True):
    return {"status": 200, "body": {"scanned": scanned, "scan_id": "s1", "scan_has_isrc": True,
                                    "open_tracks": len(rows), "rows": rows, "groups": {}}}


def run(tmp_path, responses, ops, **kw):
    script = tmp_path / "harness.js"
    script.write_text(_HARNESS, encoding="utf-8")
    scenario = {"responses": responses, "ops": ops, **kw}
    spec = tmp_path / "scenario.json"
    spec.write_text(json.dumps(scenario), encoding="utf-8")
    res = subprocess.run([_NODE, str(script), str(COMMON_JS), str(JS), str(spec)],
                         capture_output=True, text=True, timeout=60, check=True)
    return json.loads(res.stdout.strip().splitlines()[-1])


def posts(out):
    return [c for c in out["calls"] if c["call"].startswith("POST")]


BASE = lambda rows: {f"GET {API}/overview": overview(), f"GET {API}/tracks": tracks(rows)}  # noqa: E731


@needs_node
class TestRendering:
    def test_rows_reference_source_link_and_providers(self, tmp_path):
        out = run(tmp_path, BASE([row("t1")]), [{"op": "load"}])
        html = out["els"]["bpm-ref-content"]["html"]
        assert "128.0" in html and "Beatport (manueller CSV-Import)" in html and "Übereinstimmung" in html
        assert 'href="https://www.beatport.com/track/x/1"' in html and 'rel="noopener noreferrer"' in html
        assert "Eindeutig, unbestätigt" in html          # nie als bestaetigt dargestellt
        ov = out["els"]["bpm-ref-overview"]["html"]
        assert "Beatport API (offiziell)" in ov and "Deaktiviert" in ov and "Genehmigung" in ov

    def test_html_in_data_is_escaped_and_unsafe_links_are_not_rendered(self, tmp_path):
        evil = row("t1", artist="<img src=x onerror=alert(1)>", reference=True)
        evil["reference"] = ref(url="javascript:alert(1)", title="<script>x</script>")
        out = run(tmp_path, BASE([evil]), [{"op": "load"}])
        html = out["els"]["bpm-ref-content"]["html"]
        assert "<img src=x" not in html and "<script>x" not in html and "&lt;script&gt;" in html
        assert "javascript:" not in html and "<a " not in html

    def test_other_domain_link_is_not_rendered(self, tmp_path):
        r = row("t1")
        r["reference"] = ref(url="https://beatport.com.evil.example/x")
        html = run(tmp_path, BASE([r]), [{"op": "load"}])["els"]["bpm-ref-content"]["html"]
        assert "evil.example" not in html

    def test_half_double_and_ambiguous_are_labelled_without_correction(self, tmp_path):
        hd = row("t1", relation="HALF_DOUBLE", fclass="half_double")
        hd["comparison"].update(note="Referenz ist etwa doppelt so hoch wie der Schaetzer. Keine automatische Korrektur.",
                                supports_candidate=128)
        amb = row("t2", status="AMBIGUOUS", relation="AMBIGUOUS_REFERENCE", fclass="ambiguous", reference=False,
                  cands=[ref(), ref(bpm=100.0, ref_id="r2")])
        html = run(tmp_path, BASE([hd, amb]), [{"op": "load"}])["els"]["bpm-ref-content"]["html"]
        assert "Halb-/Doppeltempo" in html and "Keine automatische Korrektur" in html and "Entspricht dem Kandidaten 128" in html
        assert "Mehrdeutiger Treffer" in html and "2 mögliche Treffer" in html and "Treffer wählen" in html
        assert "bpm-apply" not in html and "BPM schreiben" not in html

    def test_filter_search_and_empty_state(self, tmp_path):
        rows = [row("t1"), row("t2", relation="HALF_DOUBLE", fclass="half_double", artist="Anders")]
        ops = [{"op": "load"}, {"op": "set", "id": "bpm-ref-filter", "key": "value", "value": "half_double"},
               {"op": "fire", "id": "bpm-ref-filter", "type": "change", "event": {"target": {"value": "half_double"}}}]
        html = run(tmp_path, BASE(rows), ops)["els"]["bpm-ref-content"]["html"]
        assert "Titel t2" in html and "Titel t1" not in html
        ops2 = ops[:1] + [{"op": "fire", "id": "bpm-ref-search", "type": "input", "event": {"target": {"value": "zzz"}}}]
        assert "Keine Tracks" in run(tmp_path, BASE(rows), ops2)["els"]["bpm-ref-content"]["html"]

    def test_hint_when_scan_lacks_isrc_and_no_data(self, tmp_path):
        resp = BASE([row("t1", reference=False, status="NONE", relation="NO_REFERENCE", fclass="none", cands=[])])
        resp[f"GET {API}/overview"] = overview(scan_has_isrc=False, entries_total=0)
        html = run(tmp_path, resp, [{"op": "load"}])["els"]["bpm-ref-overview"]["html"]
        assert "neu scannen" in html and "noch keine Referenzdaten" in html

    def test_not_scanned_state(self, tmp_path):
        resp = {f"GET {API}/overview": overview(scanned=False), f"GET {API}/tracks": tracks([], scanned=False)}
        out = run(tmp_path, resp, [{"op": "load"}])
        assert "Noch kein Scan" in out["els"]["bpm-ref-content"]["html"]

    def test_server_error_and_denied(self, tmp_path):
        err = {f"GET {API}/overview": {"status": 500, "body": {"error": {"message": "kaputt"}}},
               f"GET {API}/tracks": {"status": 500, "body": {"error": {"message": "kaputt"}}}}
        assert "kaputt" in run(tmp_path, err, [{"op": "load"}])["els"]["bpm-ref-content"]["html"]
        den = {k: {"status": 403, "body": {"error": {"message": "x"}}} for k in err}
        assert "Keine Berechtigung" in run(tmp_path, den, [{"op": "load"}])["els"]["bpm-ref-content"]["html"]


@needs_node
class TestLinkActions:
    def test_confirm_posts_link_then_reloads(self, tmp_path):
        resp = BASE([row("t1")])
        resp[f"POST {API}/link"] = {"status": 200, "body": {"track_id": "t1", "confirmed": "r1", "rejected": []}}
        ops = [{"op": "load"}, {"op": "click", "id": "bpm-ref-content", "classes": ["bref-act"],
                                "dataset": {"act": "confirm", "id": "t1", "ref": "r1"}}]
        out = run(tmp_path, resp, ops)
        assert posts(out) == [{"call": f"POST {API}/link", "body": {"track_id": "t1", "action": "confirm", "ref_id": "r1"}}]
        assert [c["call"] for c in out["calls"]].count(f"GET {API}/tracks") == 2
        assert any(t.startswith("ok|Zuordnung bestätigt") for t in out["toasts"])

    def test_reject_and_failure_toast(self, tmp_path):
        resp = BASE([row("t1")])
        resp[f"POST {API}/link"] = {"status": 404, "body": {"error": {"message": "Track nicht im aktuellen Scan."}}}
        ops = [{"op": "load"}, {"op": "click", "id": "bpm-ref-content", "classes": ["bref-act"],
                                "dataset": {"act": "reject", "id": "t1", "ref": "r1"}}]
        out = run(tmp_path, resp, ops)
        assert posts(out)[0]["body"]["action"] == "reject"
        assert any(t.startswith("error|Zuordnung nicht gespeichert|Track nicht im aktuellen Scan") for t in out["toasts"])

    def test_pick_panel_lists_all_candidates_without_choosing_for_the_user(self, tmp_path):
        amb = row("t2", status="AMBIGUOUS", relation="AMBIGUOUS_REFERENCE", fclass="ambiguous", reference=False,
                  cands=[ref(), ref(bpm=100.0, ref_id="r2", title="Andere Version")])
        out = run(tmp_path, BASE([amb]), [{"op": "load"}, {"op": "click", "id": "bpm-ref-content",
                                                           "classes": ["bref-pick"], "dataset": {"id": "t2"}}])
        html = out["els"]["bpm-ref-pick-body"]["html"]
        assert html.count("Bestätigen") == 2 and "128.0" in html and "100.0" in html and "Andere Version" in html
        assert "wird kein Referenzwert verwendet" in html and not posts(out)


def cand(rid):
    return [ref(ref_id=rid)]


@needs_node
class TestBulkConfirm:
    BULK = f"POST {API}/link/bulk"

    def rows(self):
        return [
            row("m1", cands=cand("r1")), row("m2", cands=cand("r2")),
            row("c1", status="CONFIRMED", cands=cand("r3")),
            row("d1", relation="OTHER_DEVIATION", fclass="deviation", cands=cand("r4")),
            row("a1", status="AMBIGUOUS", relation="AMBIGUOUS_REFERENCE", fclass="ambiguous", reference=False,
                cands=[ref(ref_id="r5"), ref(ref_id="r6")]),
            row("s1", status="SUGGESTION", relation="NO_REFERENCE", fclass="suggestion", reference=False,
                cands=cand("r7")),
        ]

    def test_button_counts_only_unique_unconfirmed_matches(self, tmp_path):
        out = run(tmp_path, BASE(self.rows()), [{"op": "load"}])
        btn = out["els"]["bpm-ref-bulk-btn"]
        assert btn["disabled"] is False
        assert out["els"]["bpm-ref-bulk-label"]["text"] == "2 Übereinstimmungen bestätigen"

    def test_button_is_disabled_without_candidates(self, tmp_path):
        rows = [row("c1", status="CONFIRMED", cands=cand("r3")),
                row("d1", relation="OTHER_DEVIATION", fclass="deviation", cands=cand("r4"))]
        out = run(tmp_path, BASE(rows), [{"op": "load"}])
        assert out["els"]["bpm-ref-bulk-btn"]["disabled"] is True
        assert "Keine" in out["els"]["bpm-ref-bulk-label"]["text"]

    def test_click_asks_confirmation_then_posts_exactly_the_shown_matches(self, tmp_path):
        resp = BASE(self.rows())
        resp[self.BULK] = {"status": 200, "body": {"requested": 2, "confirmed": 2, "skipped": []}}
        out = run(tmp_path, resp, [{"op": "load"}, {"op": "fire", "id": "bpm-ref-bulk-btn", "type": "click"}])
        assert len(out["confirms"]) == 1 and "2 Übereinstimmungen" in out["confirms"][0]["title"]
        assert "keine BPM-Werte" in out["confirms"][0]["text"] and not out["confirms"][0].get("danger")
        assert posts(out) == [{"call": self.BULK, "body": {
            "items": [{"track_id": "m1", "ref_id": "r1"}, {"track_id": "m2", "ref_id": "r2"}], "confirmed": True}}]
        assert [c["call"] for c in out["calls"]].count(f"GET {API}/tracks") == 2
        assert any(t.startswith("ok|2 Zuordnungen bestätigt") for t in out["toasts"])

    def test_declined_confirmation_sends_nothing(self, tmp_path):
        out = run(tmp_path, BASE(self.rows()), [{"op": "load"}, {"op": "fire", "id": "bpm-ref-bulk-btn", "type": "click"}],
                  confirm=False)
        assert len(out["confirms"]) == 1 and posts(out) == []

    def test_skipped_rows_are_reported(self, tmp_path):
        resp = BASE(self.rows())
        resp[self.BULK] = {"status": 200, "body": {"requested": 2, "confirmed": 1,
                                                    "skipped": [{"track_id": "m2", "reason": "Treffer hat sich geaendert"}]}}
        out = run(tmp_path, resp, [{"op": "load"}, {"op": "fire", "id": "bpm-ref-bulk-btn", "type": "click"}])
        assert any("1 Zuordnungen bestätigt|1 übersprungen" in t for t in out["toasts"])

    def test_server_error_is_shown_and_button_stays_usable(self, tmp_path):
        resp = BASE(self.rows())
        resp[self.BULK] = {"status": 500, "body": {"error": {"message": "Die Zuordnungen konnten nicht gespeichert werden."}}}
        out = run(tmp_path, resp, [{"op": "load"}, {"op": "fire", "id": "bpm-ref-bulk-btn", "type": "click"}])
        assert any(t.startswith("error|Sammelbestätigung nicht gespeichert|Die Zuordnungen") for t in out["toasts"])
        assert out["els"]["bpm-ref-bulk-btn"]["disabled"] is False

    def test_search_and_filter_do_not_change_what_is_confirmed(self, tmp_path):
        resp = BASE(self.rows())
        resp[self.BULK] = {"status": 200, "body": {"requested": 2, "confirmed": 2, "skipped": []}}
        ops = [{"op": "load"}, {"op": "set", "id": "bpm-ref-search", "key": "value", "value": "nichts"},
               {"op": "fire", "id": "bpm-ref-search", "type": "input", "event": {"target": {"value": "nichts"}}},
               {"op": "fire", "id": "bpm-ref-bulk-btn", "type": "click"}]
        out = run(tmp_path, resp, ops)
        assert [i["track_id"] for i in posts(out)[0]["body"]["items"]] == ["m1", "m2"]


@needs_node
class TestWriteConfirmed:
    APPLY = f"POST {API}/apply"
    # Schritt 1 (Vorschau) und Schritt 2 (Bestätigung)
    REVIEW = {"op": "fire", "id": "bpm-ref-write-btn", "type": "click"}
    WRITE = [{"op": "load"}, REVIEW, {"op": "fire", "id": "bpm-apply-confirm", "type": "click"}]

    def test_preview_lists_every_value_and_sends_nothing(self, tmp_path):
        out = run(tmp_path, BASE(self.rows()), [{"op": "load"}, self.REVIEW])
        body = out["els"]["bpm-apply-body"]["html"]
        assert "Titel w1" in body and "128 BPM" in body and "Titel w2" in body and "65 BPM" in body and "Titel n1" not in body
        assert "ganze BPM der bestätigten Referenz" in body and "Schritt 1 von 2" in body
        assert out["confirms"] == [] and posts(out) == []

    def rows(self):
        return [row("w1", reference_apply=128), row("w2", status="CONFIRMED", reference_apply=65),
                row("n1"), row("d1", relation="OTHER_DEVIATION", fclass="deviation", reference_apply=None)]

    def test_button_counts_only_rows_with_a_server_computed_value(self, tmp_path):
        out = run(tmp_path, BASE(self.rows()), [{"op": "load"}])
        assert out["els"]["bpm-ref-write-btn"]["disabled"] is False
        assert out["els"]["bpm-ref-write-label"]["text"] == "2 bestätigte Werte schreiben"

    def test_button_disabled_without_writable_rows(self, tmp_path):
        out = run(tmp_path, BASE([row("n1")]), [{"op": "load"}])
        assert out["els"]["bpm-ref-write-btn"]["disabled"] is True

    def test_click_needs_danger_confirmation_then_posts_ids_and_scan(self, tmp_path):
        resp = BASE(self.rows())
        resp[self.APPLY] = {"status": 200, "body": {"job": {"job_id": "j1"}, "planned": 2, "skipped": [], "remaining": 0}}
        out = run(tmp_path, resp, self.WRITE)
        c = out["confirms"][0]
        assert c["danger"] is True and "2 BPM-Werte in die Musikdateien" in c["title"] and "ganze BPM der bestätigten Referenz" in c["text"]
        assert len(out["confirms"]) == 1
        assert posts(out) == [{"call": self.APPLY, "body": {"scan_id": "s1", "track_ids": ["w1", "w2"], "confirmed": True}}]
        assert any(t.startswith("ok|Schreiben von 2 Werten gestartet") for t in out["toasts"])

    def test_declined_confirmation_sends_nothing(self, tmp_path):
        out = run(tmp_path, BASE(self.rows()), self.WRITE,
                  confirm=False)
        assert posts(out) == []

    def test_remaining_is_announced(self, tmp_path):
        resp = BASE(self.rows())
        resp[self.APPLY] = {"status": 200, "body": {"job": {"job_id": "j1"}, "planned": 1, "skipped": [], "remaining": 3}}
        out = run(tmp_path, resp, self.WRITE)
        assert any("3 weitere folgen" in t for t in out["toasts"])

    def test_conflict_reloads_and_error_is_shown(self, tmp_path):
        resp = BASE(self.rows())
        resp[self.APPLY] = {"status": 409, "body": {"error": {"message": "Es läuft bereits eine Reparatur - bitte warten."}}}
        out = run(tmp_path, resp, self.WRITE)
        assert any(t.startswith("error|Schreiben nicht gestartet|Es läuft bereits") for t in out["toasts"])
        assert [c["call"] for c in out["calls"]].count(f"GET {API}/tracks") == 2

    def test_table_never_offers_a_direct_write_for_a_single_row(self, tmp_path):
        out = run(tmp_path, BASE(self.rows()), [{"op": "load"}])
        assert "bref-write" not in out["els"]["bpm-ref-content"]["html"]


@needs_node
class TestImportFlow:
    PREVIEW = {"filename": "ref.csv", "content_sha256": "a" * 64, "valid": True, "file_errors": [], "delimiter": ",",
               "columns": ["artist", "bpm", "title"], "source_name": "Beatport (manueller CSV-Import)",
               "totals": {"rows": 4, "valid": 3, "invalid": 1, "new": 2, "already_present": 0, "conflict_existing": 1,
                          "duplicate_in_file": 0, "conflict_in_file": 0},
               "invalid_rows": [{"line": 3, "errors": ["BPM fehlt"]}], "warnings": [{"line": 2, "text": "ISRC ungueltig"}],
               "conflicts": [{"line": 4, "kind": "conflict_existing", "artist": "A", "title": "T", "bpm": 100.0, "other_bpm": 128.0}],
               "new_sample": [{"line": 2, "artist": "A", "title": "<i>X</i>", "version": None, "bpm": 128.0}]}

    def base(self, preview=None, commit=None):
        r = BASE([row("t1")])
        r[f"POST {API}/import/preview"] = {"status": 200, "body": preview or self.PREVIEW}
        r[f"POST {API}/import/commit"] = {"status": 200, "body": commit or {"written": True, "added": 2, "replaced": 0, "invalid": 1}}
        return r

    FILE = {"op": "file", "name": "ref.csv", "content": "artist,title,bpm\nA,T,128\n"}

    def test_preview_shows_counts_invalid_rows_conflicts_and_blocks_until_checked(self, tmp_path):
        out = run(tmp_path, self.base(), [{"op": "load"}, self.FILE])
        html = out["els"]["bpm-ref-import-body"]["html"]
        assert "Zeile" in html and "BPM fehlt" in html and "Konflikte und Doppelte" in html and "ISRC ungueltig" in html
        assert "Originaldatei wird nicht verändert" in html and "&lt;i&gt;X&lt;/i&gt;" in html and "<i>X</i>" not in html
        assert 'value="skip" checked' in html and "Vorhandene Werte ersetzen" in html
        assert out["els"]["bpm-ref-import-confirm"]["disabled"] is True
        assert not [p for p in posts(out) if p["call"].endswith("/import/commit")]
        assert posts(out)[0]["body"] == {"filename": "ref.csv", "content": self.FILE["content"]}

    def test_checking_the_box_enables_import_and_commit_sends_hash_and_confirmation(self, tmp_path):
        ops = [{"op": "load"}, self.FILE, {"op": "set", "id": "bpm-ref-import-check", "key": "checked", "value": True},
               {"op": "fire", "id": "bpm-ref-import-body", "type": "change"}]
        assert run(tmp_path, self.base(), ops)["els"]["bpm-ref-import-confirm"]["disabled"] is False
        out = run(tmp_path, self.base(), ops + [{"op": "commit"}])
        commit = [p for p in posts(out) if p["call"].endswith("/import/commit")][0]["body"]
        assert commit == {"filename": "ref.csv", "content": self.FILE["content"], "content_sha256": "a" * 64,
                          "confirmed": True, "conflict_policy": "skip"}
        assert not out["confirms"] and any(t.startswith("ok|Referenzdaten importiert") for t in out["toasts"])
        assert [c["call"] for c in out["calls"]].count(f"GET {API}/tracks") == 2

    def test_replace_needs_extra_confirmation(self, tmp_path):
        ops = [{"op": "load"}, self.FILE, {"op": "set", "id": "bpm-ref-import-check", "key": "checked", "value": True},
               {"op": "commit"}]
        out = run(tmp_path, self.base(), ops, policy="replace")
        assert out["confirms"] and out["confirms"][0]["danger"] is True and "ersetzt" in out["confirms"][0]["text"]
        assert [p for p in posts(out) if p["call"].endswith("/import/commit")][0]["body"]["conflict_policy"] == "replace"
        declined = run(tmp_path, self.base(), ops, policy="replace", confirm=False)
        assert not [p for p in posts(declined) if p["call"].endswith("/import/commit")]

    def test_nothing_new_is_reported(self, tmp_path):
        ops = [{"op": "load"}, self.FILE, {"op": "commit"}]
        out = run(tmp_path, self.base(commit={"written": False, "added": 0, "replaced": 0, "invalid": 0}), ops)
        assert any(t.startswith("ok|Nichts Neues") for t in out["toasts"])

    def test_invalid_file_cannot_be_imported(self, tmp_path):
        bad = dict(self.PREVIEW, valid=False, file_errors=["Pflichtspalte(n) fehlen: bpm"])
        out = run(tmp_path, self.base(preview=bad), [{"op": "load"}, self.FILE])
        assert "Pflichtspalte(n) fehlen: bpm" in out["els"]["bpm-ref-import-body"]["html"]
        assert out["els"]["bpm-ref-import-confirm"]["disabled"] is True

    def test_commit_error_is_shown(self, tmp_path):
        r = self.base()
        r[f"POST {API}/import/commit"] = {"status": 409, "body": {"error": {"message": "Der Dateiinhalt weicht ab."}}}
        out = run(tmp_path, r, [{"op": "load"}, self.FILE, {"op": "commit"}])
        assert any(t.startswith("error|Import fehlgeschlagen|Der Dateiinhalt weicht ab.") for t in out["toasts"])

    def test_oversized_file_is_refused_before_upload(self, tmp_path):
        big = {"op": "file", "name": "gross.csv", "content": "x" * 5000001}
        out = run(tmp_path, self.base(), [{"op": "load"}, big])
        assert not posts(out) and any(t.startswith("error|Datei zu groß") for t in out["toasts"])


def test_import_preview_shows_unfilled_worksheet_rows():
    js = JS.read_text(encoding="utf-8")
    assert "pv.worksheet" in js and "pv.unfilled" in js and "Noch nicht ausgefüllt" in js
