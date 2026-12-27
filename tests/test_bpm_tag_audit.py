# -*- coding: utf-8 -*-
"""Tag-Pruefung (Phase 14): Auswahl, Pruefstufen, Referenz- und Journal-Auswertung, API, Berechtigung,
UI und Nachweis, dass nichts geschrieben wird.

Scan, Cache, Referenzspeicher und Journal sind synthetisch in temporaeren Verzeichnissen; kein Netzwerk,
keine Bibliothek."""

import hashlib
import inspect
import json
import shutil
import socket
import subprocess
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

import services.bpm.reference_store as rstore
import services.bpm.tag_audit as ta
from config import Config
from services.access_control import AccessLevel
from services.bpm import cache as bcache
from services.bpm import engine
from services.bpm import service as bsvc
from services.library_repair import bpm_repairs as b

API = "/api/v1/music-intelligence/bpm/tag-audit"
CC = Path(__file__).resolve().parent.parent / "control_center"
JS = CC / "static" / "pages" / "bpm_tag_audit.js"
TPL = CC / "templates" / "bpm_analyzer.html"
COMMON_JS = CC / "static" / "common.js"
_NODE = shutil.which("node")
requires_node = pytest.mark.skipif(not _NODE, reason="node nicht auf PATH")


@pytest.fixture(autouse=True)
def no_network(request, monkeypatch):
    # Die Event-Loop der Async-Tests braucht lokale Sockets; die Sperre gilt fuer die uebrigen Tests.
    if request.node.get_closest_marker("asyncio"):
        return

    def refuse(*a, **k):
        raise AssertionError("Netzwerkzugriff in der Tag-Pruefung")
    monkeypatch.setattr(socket, "socket", refuse)


def track(n, artist="Artist", title=None, tag=100, state="VALID", isrc=None):
    return {"id": f"id{n:03d}", "rel": f"A/{n:02d}.m4a", "size": 1000 + n, "mtime_ns": 5000 + n, "artist": artist,
            "title": title or f"Song {n}", "album": "Album", "isrc": isrc, "duration": 200.0,
            "existing_state": state, "existing_bpm": tag if state == "VALID" else None, "read_error": None}


def entry(t, primary, conf=0.8, secondary=None, cv=0.02, ok=True, size_delta=0):
    return {"rel": t["rel"], "size": t["size"] + size_delta, "mtime_ns": t["mtime_ns"], "sha256": "0" * 64,
            "engine": engine.engine_id(), "revision": engine.ANALYSIS_REVISION,
            "analysed_at": "2026-12-20T00:00:00+00:00", "ok": ok, "error": None if ok else "kaputt",
            "raw": {"primary": primary, "confidence": conf, "secondary": primary if secondary is None else secondary,
                    "beat_cv": cv, "duration": 200.0} if ok else None}


def ref_entry(artist, title, bpm, isrc=None, version="", release="R"):
    from services.bpm import reference_csv as rcsv
    from services.bpm import reference_text as rt
    base, v = rt.title_key(title, version)
    e = {"artist": artist, "title": title, "version": version, "bpm": bpm, "isrc": isrc, "release": release,
         "source": rcsv.SOURCE_ID, "source_name": rcsv.SOURCE_NAME, "_base_title": base, "_version_norm": v}
    e["ref_id"] = rstore.ref_id_for(e)
    return e


def store_with(*refs, decisions=None):
    return {"version": rstore.STORE_VERSION, "entries": {r["ref_id"]: r for r in refs}, "decisions": decisions or {},
            "imports": []}


def audit(tracks, entries, store=None, journal=None):
    cache = {e["rel"]: e for e in entries}
    return ta.build_tag_audit({"scan_id": "s", "scanned_at": "x", "tracks": tracks}, cache,
                              store or store_with(), journal)


def by_id(result):
    return {r["track_id"]: r for r in result["rows"]}


class TestSelection:
    def test_only_valid_tags_with_current_uncertain_analysis(self):
        ts = [track(1), track(2), track(3), track(4, state="MISSING"), track(5), track(6)]
        es = [entry(ts[0], 100.0, conf=3.0),                 # sicher: nicht geprueft
              entry(ts[1], 100.0, conf=0.5),                  # unsicher: geprueft
              entry(ts[2], 100.0, conf=0.5, ok=False),        # fehlgeschlagen: nicht geprueft
              entry(ts[3], 100.0, conf=0.5),                  # kein gueltiger Tag: nicht geprueft
              entry(ts[4], 100.0, conf=0.5, size_delta=1)]    # veraltete Analyse: nicht geprueft
        r = audit(ts, es)
        assert [x["track_id"] for x in r["rows"]] == ["id002"]
        assert r["totals"] == {"tracks": 6, "valid_tags": 5, "audited": 1, "analysis_ok": 1, "stale": r["totals"]["stale"]}

    def test_no_scan_gives_empty_result(self):
        r = ta.build_tag_audit(None, {}, store_with())
        assert r["scanned"] is False and r["rows"] == [] and set(r["groups"]) == set(ta.LEVELS)

    def test_rows_are_sorted_by_priority(self):
        a, b_, c = track(1, artist="A1"), track(2, artist="A2", tag=100), track(3, artist="A3")
        es = [entry(a, 100.0, conf=0.5), entry(b_, 200.0, conf=0.5, secondary=210.0), entry(c, 100.0, conf=0.5)]
        store = store_with(ref_entry("A3", "Song 3", 50.0))
        r = audit([a, b_, c], es, store)
        assert [x["priority"] for x in r["rows"]] == ["HIGH", "MEDIUM", "LOW"]


class TestAuditLevels:
    def test_reference_conflict_when_tag_is_double_of_reference(self):
        t = track(1, artist="Artist", title="Song", tag=172)
        r = audit([t], [entry(t, 172.0, conf=0.8, secondary=86.0)], store_with(ref_entry("Artist", "Song", 85.0)))
        row = r["rows"][0]
        assert row["audit_level"] == ta.LEVEL_REFERENCE_CONFLICT and row["priority"] == "HIGH"
        assert row["reference"]["tag_relation"] == "HALF_DOUBLE" and row["reference"]["bpm"] == 85.0

    def test_reference_conflict_for_other_deviation(self):
        t = track(1, artist="Artist", title="Song", tag=100)
        r = audit([t], [entry(t, 100.0, conf=0.8)], store_with(ref_entry("Artist", "Song", 130.0)))
        assert r["rows"][0]["audit_level"] == ta.LEVEL_REFERENCE_CONFLICT

    def test_reference_supports_matching_tag(self):
        t = track(1, artist="Artist", title="Song", tag=100)
        r = audit([t], [entry(t, 100.0, conf=0.8)], store_with(ref_entry("Artist", "Song", 100.0)))
        row = r["rows"][0]
        assert row["audit_level"] == ta.LEVEL_REFERENCE_SUPPORTED and row["priority"] == "LOW"

    def test_tag_that_matches_no_estimator_without_reference(self):
        t = track(1, tag=150)
        row = audit([t], [entry(t, 100.0, conf=0.8, secondary=102.0)])["rows"][0]
        assert row["audit_level"] == ta.LEVEL_TAG_OFF_ANALYSIS and row["tag_vs_primary"] != "MATCH"

    def test_unclear_level_names_the_tag_level(self):
        t = track(1, tag=162)
        row = audit([t], [entry(t, 161.9, conf=2.0, secondary=80.1)])["rows"][0]
        assert row["audit_level"] == ta.LEVEL_LEVEL_UNCLEAR and row["tag_level"] == "HIGH"
        assert (row["analysis"]["levels"]["high"]["bpm"], row["analysis"]["levels"]["low"]["bpm"]) == (162, 80)
        t2 = track(2, tag=80)
        assert audit([t2], [entry(t2, 161.9, conf=2.0, secondary=80.1)])["rows"][0]["tag_level"] == "LOW"

    def test_weak_quality_when_estimators_support_the_tag(self):
        t = track(1, tag=100)
        row = audit([t], [entry(t, 100.0, conf=0.6, secondary=100.5, cv=0.2)])["rows"][0]
        assert row["audit_level"] == ta.LEVEL_WEAK_QUALITY
        assert {x["code"] for x in row["analysis"]["reasons"]} == {"LOW_CONFIDENCE", "UNSTABLE_PULSE"}

    def test_groups_count_every_level(self):
        ts = [track(1, artist="A1", tag=100), track(2, tag=150), track(3, tag=100)]
        es = [entry(ts[0], 100.0, conf=0.5), entry(ts[1], 100.0, conf=0.5), entry(ts[2], 100.0, conf=0.5)]
        r = audit(ts, es, store_with(ref_entry("A1", "Song 1", 100.0)))
        assert r["groups"][ta.LEVEL_REFERENCE_SUPPORTED] == 1 and r["groups"][ta.LEVEL_TAG_OFF_ANALYSIS] == 1
        assert sum(r["groups"].values()) == len(r["rows"]) == 3

    def test_every_level_has_a_priority(self):
        assert set(ta._PRIORITY) == set(ta.LEVELS)


class TestReferenceHandling:
    def test_rejected_reference_is_not_used_and_is_counted(self):
        t = track(1, artist="Artist", title="Song", tag=100)
        ref = ref_entry("Artist", "Song", 130.0)
        store = store_with(ref, decisions={t["id"]: {"confirmed": None, "rejected": [ref["ref_id"]]}})
        row = audit([t], [entry(t, 100.0, conf=0.5)], store)["rows"][0]
        assert row["reference"]["bpm"] is None and row["reference"]["rejected"] == 1
        assert row["audit_level"] == ta.LEVEL_WEAK_QUALITY

    def test_ambiguous_reference_is_never_used(self):
        t = track(1, artist="Artist", title="Song", tag=100)
        store = store_with(ref_entry("Artist", "Song", 130.0, release="R1"), ref_entry("Artist", "Song", 100.0, release="R2"))
        row = audit([t], [entry(t, 100.0, conf=0.5)], store)["rows"][0]
        assert row["reference"]["bpm"] is None and row["reference"]["status"] == "AMBIGUOUS"
        assert row["audit_level"] != ta.LEVEL_REFERENCE_CONFLICT

    def test_wrong_version_reference_does_not_match(self):
        t = track(1, artist="Artist", title="Song (Radio Edit)", tag=100)
        store = store_with(ref_entry("Artist", "Song", 130.0, version="Extended Mix"))
        assert audit([t], [entry(t, 100.0, conf=0.5)], store)["rows"][0]["reference"]["bpm"] is None

    def test_confirmed_reference_is_used(self):
        t = track(1, artist="Artist", title="Other Title", tag=100)
        ref = ref_entry("Artist", "Song", 100.0)
        store = store_with(ref, decisions={t["id"]: {"confirmed": ref["ref_id"], "rejected": [], "quality": "MANUAL"}})
        row = audit([t], [entry(t, 100.0, conf=0.5)], store)["rows"][0]
        assert row["reference"]["status"] == "CONFIRMED" and row["audit_level"] == ta.LEVEL_REFERENCE_SUPPORTED


class TestOrigin:
    def test_journal_states(self):
        ts = [track(1, tag=100), track(2, tag=100), track(3, tag=100)]
        es = [entry(t, 100.0, conf=0.5) for t in ts]
        journal = {ts[0]["rel"]: {"bpm": 100, "timestamp": "t", "source": "reference_match", "individually_confirmed": True},
                   ts[1]["rel"]: {"bpm": 90, "timestamp": "t", "source": None, "individually_confirmed": False}}
        rows = by_id(audit(ts, es, journal=journal))
        assert rows["id001"]["origin"]["state"] == ta.ORIGIN_JOURNAL and rows["id001"]["origin"]["source"] == "reference_match"
        assert rows["id002"]["origin"]["state"] == ta.ORIGIN_JOURNAL_CHANGED
        assert rows["id003"]["origin"]["state"] == ta.ORIGIN_UNJOURNALED

    def test_origin_counts(self):
        ts = [track(1), track(2)]
        r = audit(ts, [entry(t, 100.0, conf=0.5) for t in ts], journal={ts[0]["rel"]: {"bpm": 100}})
        assert r["origins"] == {"JOURNAL": 1, "JOURNAL_CHANGED": 0, "UNJOURNALED": 1}

    def test_load_journal_index_reads_only_successful_bpm_writes_and_tolerates_garbage(self, tmp_path):
        p = tmp_path / "journal.jsonl"
        good = {"file": "A/1.m4a", "issue_code": "BPM_MISSING", "status": "SUCCESS", "timestamp": "t1",
                "after": {"bpm": 95, "decision": {"source": "reference_match", "individually_confirmed": True}}}
        later = {**good, "timestamp": "t2", "after": {"bpm": 96, "decision": {}}}
        p.write_text("\n".join([
            json.dumps(good), "kein json", json.dumps([1, 2]), json.dumps({**good, "status": "FAILED", "file": "A/2.m4a"}),
            json.dumps({**good, "issue_code": "GENRE_X", "file": "A/3.m4a"}), json.dumps({"issue_code": "BPM_MISSING"}),
            json.dumps(later)]), encoding="utf-8")
        idx = ta.load_journal_index(p)
        assert set(idx) == {"A/1.m4a"} and idx["A/1.m4a"]["bpm"] == 96 and idx["A/1.m4a"]["timestamp"] == "t2"
        assert ta.load_journal_index(tmp_path / "fehlt.jsonl") == {}


class TestReadOnly:
    def test_module_has_no_write_calls(self):
        src = inspect.getsource(ta)
        for forbidden in ("save_store", "save_cache", "save_scan", "write_text", "write_bytes", "mutagen",
                          "\"w\"", "'w'", "\"a\"", "os.replace", "unlink", "rename"):
            assert forbidden not in src

    def test_real_files_are_not_touched(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Config, "DATA_DIR", tmp_path)
        t = track(1, artist="Artist", title="Song", tag=172)
        from services.bpm import scanner
        scanner.save_scan(bsvc.scan_path(), {"scan_id": "s", "scanned_at": "x", "library_root": "/x", "tracks": [t], "counts": {}})
        bcache.save_cache(bsvc.cache_path(), {t["rel"]: entry(t, 172.0, conf=0.5, secondary=86.0)})
        rstore.save_store(store_with(ref_entry("Artist", "Song", 85.0)))
        (tmp_path / "library_repair_journal.jsonl").write_text(json.dumps(
            {"file": t["rel"], "issue_code": "BPM_MISSING", "status": "SUCCESS", "after": {"bpm": 172}}) + "\n", encoding="utf-8")
        files = list(tmp_path.iterdir())
        before = {f.name: (hashlib.sha256(f.read_bytes()).hexdigest(), f.stat().st_mtime_ns) for f in files}
        result = ta.current_tag_audit()
        assert result["rows"][0]["audit_level"] == ta.LEVEL_REFERENCE_CONFLICT
        assert result["rows"][0]["origin"]["state"] == ta.ORIGIN_JOURNAL
        after = {f.name: (hashlib.sha256(f.read_bytes()).hexdigest(), f.stat().st_mtime_ns) for f in tmp_path.iterdir()}
        assert after == before

    def test_classification_functions_are_unchanged_by_the_audit(self):
        t = track(1, tag=100)
        e = entry(t, 100.0, conf=0.5)
        before = b.classify_analysis(100.0, 0.5, 100.0, 0.02)
        audit([t], [e])
        assert b.classify_analysis(100.0, 0.5, 100.0, 0.02) == before


# ── API ────────────────────────────────────────────────────────────────────

@pytest.fixture
def env(tmp_path, monkeypatch):
    from services.bpm import scanner
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path)
    ts = [track(1, artist="Artist", title="Song", tag=172), track(2, tag=100), track(3, tag=100)]
    scanner.save_scan(bsvc.scan_path(), {"scan_id": "scan-1", "scanned_at": "x", "library_root": "/x", "tracks": ts, "counts": {}})
    bcache.save_cache(bsvc.cache_path(), {
        ts[0]["rel"]: entry(ts[0], 172.0, conf=0.5, secondary=86.0),
        ts[1]["rel"]: entry(ts[1], 100.0, conf=0.5),
        ts[2]["rel"]: entry(ts[2], 100.0, conf=3.0)})
    rstore.save_store(store_with(ref_entry("Artist", "Song", 85.0)))
    return ts


@pytest_asyncio.fixture
async def client_factory():
    from control_center.app import create_app
    from control_center.dependencies import get_current_access_level

    clients = []

    def make(level=AccessLevel.ADMIN):
        app = create_app()
        app.dependency_overrides[get_current_access_level] = lambda: level
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        clients.append(c)
        return c

    yield make
    for c in clients:
        await c.aclose()


class TestApi:
    @pytest.mark.asyncio
    async def test_response_contains_audited_rows_and_groups(self, env, client_factory):
        r = await client_factory().get(API)
        assert r.status_code == 200
        body = r.json()
        assert body["scanned"] is True and body["scan_id"] == "scan-1"
        assert body["totals"] == {"tracks": 3, "valid_tags": 3, "audited": 2, "analysis_ok": 1, "stale": 0}
        assert body["groups"]["REFERENCE_CONFLICT"] == 1 and body["origins"]["UNJOURNALED"] == 2
        row = body["rows"][0]
        assert row["audit_level"] == "REFERENCE_CONFLICT" and row["priority"] == "HIGH"
        assert row["analysis"]["reasons"][0]["code"] in {"HALF_DOUBLE", "LOW_CONFIDENCE"}
        assert row["reference"]["tag_relation"] == "HALF_DOUBLE" and row["analysis"]["levels"]["low"]["bpm"] == 86

    @pytest.mark.asyncio
    async def test_without_scan_the_endpoint_answers_empty(self, tmp_path, monkeypatch, client_factory):
        monkeypatch.setattr(Config, "DATA_DIR", tmp_path)
        r = await client_factory().get(API)
        assert r.status_code == 200 and r.json()["scanned"] is False and r.json()["rows"] == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize("level", [AccessLevel.USER, AccessLevel.MODERATOR] if hasattr(AccessLevel, "MODERATOR") else [AccessLevel.USER])
    async def test_non_admin_is_forbidden(self, env, client_factory, level):
        assert (await client_factory(level).get(API)).status_code == 403

    @pytest.mark.asyncio
    @pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
    async def test_endpoint_is_read_only(self, env, client_factory, method):
        c = client_factory()
        r = await getattr(c, method)(API, headers={"Origin": "http://testserver"})
        assert r.status_code in (404, 405)

    def test_router_exposes_only_get(self):
        from control_center.routers import bpm_tag_audit
        assert {m for route in bpm_tag_audit.router.routes for m in route.methods} == {"GET"}

    @pytest.mark.asyncio
    async def test_calling_the_endpoint_leaves_data_untouched(self, env, client_factory, tmp_path):
        before = {f.name: (hashlib.sha256(f.read_bytes()).hexdigest(), f.stat().st_mtime_ns) for f in tmp_path.iterdir()}
        await client_factory().get(API)
        after = {f.name: (hashlib.sha256(f.read_bytes()).hexdigest(), f.stat().st_mtime_ns) for f in tmp_path.iterdir()}
        assert after == before

    @pytest.mark.asyncio
    async def test_existing_bpm_endpoints_are_unchanged(self, env, client_factory):
        c = client_factory()
        r = await c.get("/api/v1/music-intelligence/bpm/preview")
        assert r.status_code == 200 and r.json()["groups"] == {"ready": 0, "review": 0, "disagreement": 0, "failed": 0}
        assert (await c.get("/api/v1/music-intelligence/bpm/reference/tracks")).status_code == 200

    @pytest.mark.asyncio
    async def test_page_has_the_tab_and_script_without_a_new_page(self, client_factory):
        html = (await client_factory().get("/bpm-analyzer")).text
        for needle in ('href="#bpm-tab-audit"', 'id="bpm-tab-audit"', "bpm_tag_audit.js", 'id="bpm-audit-content"'):
            assert needle in html
        assert (await client_factory().get("/bpm-tag-audit")).status_code == 404


# ── UI (echte Ausfuehrung in node) ─────────────────────────────────────────

_HARNESS = r"""
const fs = require("fs");
const [commonPath, jsPath, scenarioJson] = process.argv.slice(2);
const sc = JSON.parse(fs.readFileSync(scenarioJson, "utf-8"));
const els = {};
const mk = (id) => { const listeners = {};
  return { id, innerHTML: "", textContent: "", value: "", dataset: {}, disabled: false,
    classList: { add() {}, remove() {}, contains: () => false, toggle() {} }, setAttribute() {}, getAttribute: () => null,
    querySelector: () => null, addEventListener: (t, f) => { (listeners[t] = listeners[t] || []).push(f); }, appendChild() {}, remove() {},
    _listeners: listeners }; };
global.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
global.document = { querySelector: () => null, querySelectorAll: () => [], getElementById: (id) => (els[id] = els[id] || mk(id)),
  createElement: () => mk("c"), addEventListener() {}, documentElement: { getAttribute: () => "dark", setAttribute() {} },
  body: { appendChild() {}, classList: { toggle() {}, remove() {}, contains: () => false } } };
global.window = { addEventListener() {} };
global.console = { ...console, error: () => {} };
const calls = [];
global.fetch = async (url, opts) => {
  calls.push(((opts && opts.method) || "GET") + " " + url);
  const r = sc.response;
  return { status: r.status, ok: r.status < 300, text: async () => JSON.stringify(r.body) };
};
const src = fs.readFileSync(commonPath, "utf-8") + "\n" + fs.readFileSync(jsPath, "utf-8");
const api = new Function(src + "\nreturn { _baud, _baudLoad, _baudRenderRows };")();
const fire = (id, type, ev) => (document.getElementById(id)._listeners[type] || []).forEach((f) => f(ev || {}));
const tick = () => new Promise((r) => setTimeout(r, 20));
(async () => {
  await api._baudLoad(); await tick();
  for (const op of sc.ops || []) {
    if (op.op === "filter") fire("bpm-audit-pills", "click", { target: { closest: () => ({ dataset: { group: op.value } }) } });
    if (op.op === "search") fire("bpm-audit-search", "input", { target: { value: op.value } });
    if (op.op === "page") fire("bpm-audit-content", "click", { target: { closest: () => ({ dataset: { dir: String(op.dir) } }) } });
    await tick();
  }
  console.log(JSON.stringify({ calls, summary: els["bpm-audit-summary"].innerHTML, content: els["bpm-audit-content"].innerHTML, pills: (els["bpm-audit-pills"] || {}).innerHTML }));
})().catch((e) => { process.stderr.write(String((e && e.stack) || e)); process.exit(1); });
"""


def ui_verdict(state="CHANGE", bpm=86, basis="REFERENCE", certainty="HIGH", **kw):
    return {"state": state, "bpm": bpm, "certainty": certainty, "basis": basis, "pulse": "RATIO", "segments": None,
            "evidence": {"measured": {"bpm": None, "relation": None}, "primary": {"bpm": 172.0, "relation": "SAME"},
                         "secondary": {"bpm": 86.0, "relation": "HALF"}}, **kw}


def ui_row(n, level="REFERENCE_CONFLICT", artist="Artist", title="Song", **kw):
    r = {"track_id": f"id{n:03d}", "rel": f"A/{n:02d}.m4a", "artist": artist, "title": title, "album": "Album", "tag_bpm": 172,
         "analysis": {"status": "HALF_DOUBLE_AMBIGUOUS", "raw_bpm": 172.0, "secondary_bpm": 86.0, "confidence": 0.5,
                      "beat_cv": 0.02, "candidates": [86, 172], "reasons": [{"code": "HALF_DOUBLE", "value": 2.0, "limit": 2.0},
                                                                            {"code": "LOW_CONFIDENCE", "value": 0.5, "limit": 1.5}],
                      "levels": {"high": {"bpm": 172, "raw": 172.0, "source": "primary"},
                                 "low": {"bpm": 86, "raw": 86.0, "source": "secondary"}}},
         "tag_vs_primary": "MATCH", "tag_vs_secondary": "HALF_DOUBLE", "tag_level": "HIGH",
         "reference": {"status": "UNIQUE", "bpm": 85.0, "quality": "ISRC_EXACT", "tag_relation": "HALF_DOUBLE", "rejected": 0},
         "origin": {"state": "UNJOURNALED", "timestamp": None, "source": None, "individually_confirmed": False},
         "audit_level": level, "priority": "HIGH", "reviewed": False, "options": [], "bulk_value": None, "verdict": ui_verdict()}
    r.update(kw)
    r.setdefault("open", not r["reviewed"] and r["verdict"]["state"] != "CONFIRMED")
    return r


def payload(rows, scanned=True):
    groups = {k: 0 for k in ta.LEVELS}
    for r in rows:
        groups[r["audit_level"]] += 1
    return {"scanned": scanned, "scan_id": "s", "scanned_at": "x", "rows": rows, "groups": groups,
            "origins": {"JOURNAL": 0, "JOURNAL_CHANGED": 0, "UNJOURNALED": len(rows)}, "decisions": {},
            "totals": {"tracks": len(rows), "valid_tags": len(rows), "audited": len(rows), "analysis_ok": 0}}


def run_ui(tmp_path, body, ops=None, status=200):
    script, spec = tmp_path / "h.js", tmp_path / "s.json"
    # Die Knöpfe der Zeilen stammen aus bpm_tag_correct.js
    correct = json.dumps(str(JS.with_name("bpm_tag_correct.js")))
    harness = _HARNESS.replace('fs.readFileSync(jsPath, "utf-8");', f'fs.readFileSync(jsPath, "utf-8") + "\\nconst _bpm = {{ busy: false }};\\n" + fs.readFileSync({correct}, "utf-8");')
    script.write_text(harness, encoding="utf-8")
    spec.write_text(json.dumps({"response": {"status": status, "body": body}, "ops": ops or []}), encoding="utf-8")
    res = subprocess.run([_NODE, str(script), str(COMMON_JS), str(JS), str(spec)], capture_output=True, text=True,
                         timeout=60, check=True)
    return json.loads(res.stdout.strip().splitlines()[-1])


@requires_node
class TestUi:
    def test_row_shows_the_verdict_and_only_what_is_needed_to_decide(self, tmp_path):
        out = run_ui(tmp_path, payload([ui_row(1)]))
        assert out["calls"] == ["GET " + API]
        html = out["content"]
        assert "Anderes Tempo empfohlen" in html and "172 →" in html and "<strong>86</strong>" in html
        assert "86 BPM vormerken" in html and "Tag ist richtig" in html
        for detail in ("Confidence", "PRIMARY", "Percival", "Protokolliert", "Ebenen:"):
            assert detail not in html  # Messwerte stehen in den Track-Details
        assert "0 von 1 Tags erledigt" in out["summary"] and "1 offen" in out["summary"]

    def test_confirmed_and_reviewed_tags_are_not_open_work(self, tmp_path):
        rows = [ui_row(1, title="Offen", verdict=ui_verdict("OPEN", None, "NO_PULSE", None), level="WEAK_QUALITY"),
                ui_row(2, title="Sicher", verdict=ui_verdict("CONFIRMED", 172, "EXACT"), level="WEAK_QUALITY"),
                ui_row(3, title="Geprueft", reviewed=True)]
        out = run_ui(tmp_path, payload(rows))
        assert "Offen" in out["content"] and "Sicher" not in out["content"] and "Geprueft" not in out["content"]
        assert "2 von 3 Tags erledigt" in out["summary"] and "Widerspruch" not in out["pills"]
        html = run_ui(tmp_path, payload(rows), ops=[{"op": "filter", "value": "CONFIRMED"}])["content"]
        assert "Sicher" in html and "Tag bestätigt" in html and "baud-review" not in html

    def test_nothing_left_to_do(self, tmp_path):
        html = run_ui(tmp_path, payload([ui_row(1, reviewed=True)]))["content"]
        assert "Alles erledigt. Kein Tag wartet auf Sie." in html

    def test_only_a_get_request_is_ever_sent(self, tmp_path):
        out = run_ui(tmp_path, payload([ui_row(i) for i in range(1, 60)]),
                     ops=[{"op": "filter", "value": "CONFLICT"}, {"op": "page", "dir": 1}, {"op": "search", "value": "song"}])
        assert out["calls"] == ["GET " + API]

    def test_filter_and_search(self, tmp_path):
        rows = [ui_row(1, title="Alpha"), ui_row(2, level="WEAK_QUALITY", title="Beta", verdict=ui_verdict("PLAUSIBLE", 172, "UNDECIDED"))]
        out = run_ui(tmp_path, payload(rows), ops=[{"op": "filter", "value": "PLAUSIBLE"}])
        assert "Beta" in out["content"] and "Alpha" not in out["content"]
        out = run_ui(tmp_path, payload(rows), ops=[{"op": "search", "value": "alpha"}])
        assert "Alpha" in out["content"] and "Beta" not in out["content"]
        out = run_ui(tmp_path, payload(rows), ops=[{"op": "search", "value": "gibt es nicht"}])
        assert "Kein Track passt zu Filter und Suche." in out["content"]

    def test_paging(self, tmp_path):
        rows = [ui_row(i, title=f"Titel{i:03d}") for i in range(1, 31)]
        out = run_ui(tmp_path, payload(rows))
        assert "Seite 1 von 2" in out["content"] and "Titel026" not in out["content"]
        out = run_ui(tmp_path, payload(rows), ops=[{"op": "page", "dir": 1}])
        assert "Seite 2 von 2" in out["content"] and "Titel026" in out["content"]

    def test_empty_and_not_scanned_and_error_states(self, tmp_path):
        assert "Kein gültiger Tag hat eine unsichere Analyse." in run_ui(tmp_path, payload([]))["content"]
        assert "Noch kein Scan" in run_ui(tmp_path, payload([], scanned=False))["content"]
        out = run_ui(tmp_path, {"error": {"message": "kaputt"}}, status=500)
        assert "kaputt" in out["content"] and out["summary"] == ""

    def test_server_values_are_escaped(self, tmp_path):
        row = ui_row(1, artist="<img src=x onerror=1>", title="<b>x</b>")
        row["verdict"] = ui_verdict("<script>", basis="<script>")
        html = run_ui(tmp_path, payload([row]))["content"]
        assert "&lt;script&gt;" in html and "<script>" not in html
        assert "<img" not in html and "<b>x" not in html and "&lt;img" in html

    def test_script_follows_ui_standard_and_has_no_write_calls(self):
        js = JS.read_text(encoding="utf-8")
        assert "style=" not in js and "confirm(" not in js.replace("ccConfirm(", "") and "alert(" not in js
        assert "fetch(" not in js and "onclick" not in js and "_escapeHtml" in js
        assert 'ccApi("POST"' not in js and 'ccApi("PUT"' not in js and 'ccApi("DELETE"' not in js and "<button" in js
        assert js.count("ccApi(") == 1 and "<input" not in js
        assert subprocess.run([_NODE, "--check", str(JS)], capture_output=True).returncode == 0
        html = TPL.read_text(encoding="utf-8")
        assert "style=" not in html and "onclick=" not in html
