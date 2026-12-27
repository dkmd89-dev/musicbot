# -*- coding: utf-8 -*-
"""Einzelkorrektur und Pruefvermerk der Tag-Pruefung: angebotene Werte, Schreiben ueber den
echten Executor auf temporaeren M4A-Dateien, API-Schutz und UI."""

import asyncio
import json
import shutil
import subprocess

import httpx
import pytest
import pytest_asyncio
from mutagen.mp4 import MP4

from config import Config
from services.access_control import AccessLevel
from services.bpm import cache as bcache
from services.bpm import scanner, tag_audit, tag_reviews
from services.bpm import service as bsvc
from services.library_repair import bpm_repairs as b
from services.library_repair import bpm_service as svc
from services.library_repair import run_tracking as rt
from tests.test_bpm_apply_service import cache_entry, inproc_runner
from tests.test_bpm_executor import make_m4a, requires_ffmpeg
from tests.test_bpm_tag_audit import _HARNESS, COMMON_JS, JS, payload, requires_node, ui_row

_NODE = shutil.which("node")
CORRECT_JS = JS.parent / "bpm_tag_correct.js"
RELEASE_JS = JS.parent / "bpm_release.js"
API = "/api/v1/music-intelligence/bpm"
ORIGIN = {"origin": "http://testserver"}


@pytest.fixture
def env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(Config, "DATA_DIR", data)
    root = tmp_path / "library"
    # half: Tag auf der hohen Ebene (170 gegen 85); weak: unsicher ohne zweite Ebene
    make_m4a(root / "A" / "half.m4a", tmpo=[170])
    make_m4a(root / "A" / "weak.m4a", tmpo=[120])
    make_m4a(root / "A" / "sure.m4a", tmpo=[100])
    monkeypatch.setattr(Config, "LIBRARY_DIR", root)
    scan = scanner.scan_library(root)
    scanner.save_scan(bsvc.scan_path(), scan)
    raw = {"A/half.m4a": dict(primary=170.0, secondary=85.0), "A/weak.m4a": dict(primary=120.0, conf=0.5),
           "A/sure.m4a": dict(primary=100.0)}
    bcache.save_cache(bsvc.cache_path(), {r: cache_entry(r, root / r, **kw) for r, kw in raw.items()})
    ids = {t["rel"].split("/")[-1][:-4]: t["id"] for t in scan["tracks"]}
    return type("Env", (), {"root": root, "data": data, "scan": scan, "ids": ids})()


def tmpo(env, name):
    return MP4(env.root / "A" / f"{name}.m4a").tags.get("tmpo")


def item(env, name, value, individually=True, overwrite=True):
    return svc.ApplyItem(env.ids[name], value, individually, overwrite, svc.TAG_AUDIT_SOURCE)


def apply(env, *items):
    return asyncio.run(svc.execute_bpm_apply(scan_id=env.scan["scan_id"], items=list(items),
                                             triggered_by="control_center:1", library_root=env.root,
                                             runner=inproc_runner))


def rows():
    return {r["rel"]: r for r in tag_audit.current_tag_audit()["rows"]}


@requires_ffmpeg
class TestOptions:
    def test_only_the_other_tempo_level_is_offered(self, env):
        r = rows()
        assert r["A/half.m4a"]["options"] == [{"bpm": 85, "kinds": ["LEVEL_LOW"]}]
        assert r["A/weak.m4a"]["options"] == [] and "A/sure.m4a" not in r
        assert not r["A/half.m4a"]["reviewed"]

    def test_usable_reference_is_offered_only_as_whole_number(self):
        ref = {"bpm": 85.0}
        assert tag_audit._correction_options(170, {}, ref) == [{"bpm": 85, "kinds": ["REFERENCE"]}]
        assert tag_audit._correction_options(170, {}, {"bpm": 85.5}) == []
        assert tag_audit._correction_options(85, {}, ref) == []


@requires_ffmpeg
class TestWrite:
    def test_offered_value_is_written_with_backup_journal_and_refreshed_cache(self, env):
        res = apply(env, item(env, "half", 85))
        assert res.status == "SUCCESS" and tmpo(env, "half") == [85]
        entry = [json.loads(x) for x in rt.journal_path().read_text().splitlines()][-1]
        assert entry["issue_code"] == b.CODE_DISAGREEMENT and entry["after"]["decision"]["source"] == "tag_audit"
        assert entry["backup_path"]
        row = rows()["A/half.m4a"]
        assert row["tag_bpm"] == 85 and row["reviewed"] and row["origin"]["source"] == "tag_audit"
        assert not rt.is_repair_running()

    @pytest.mark.parametrize("name,value,individually,overwrite", [
        ("half", 99, True, True),     # nicht angeboten
        ("half", 85, False, True),    # ohne Einzelbestaetigung
        ("half", 85, True, False),    # ohne Ueberschreib-Bestaetigung
        ("weak", 60, True, True),     # keine Option
        ("sure", 50, True, True),     # sichere Analyse
    ])
    def test_everything_else_is_rejected(self, env, name, value, individually, overwrite):
        before = (env.root / "A" / f"{name}.m4a").read_bytes()
        res = apply(env, item(env, name, value, individually, overwrite))
        assert res.rejected and res.success == 0
        assert (env.root / "A" / f"{name}.m4a").read_bytes() == before

    def test_several_tracks_need_a_choice_for_each_one(self, env):
        with pytest.raises(svc.BpmApplyError):
            apply(env, item(env, "half", 85), item(env, "weak", 60, individually=False))

    def test_every_chosen_value_is_still_checked_on_its_own(self, env):
        res = apply(env, item(env, "half", 85), item(env, "weak", 60), item(env, "sure", 50))
        assert res.success == 1 and len(res.rejected) == 2 and tmpo(env, "half") == [85]

    def test_changed_file_is_not_written(self, env):
        f = env.root / "A" / "half.m4a"
        a = MP4(f)
        a["\xa9nam"] = ["neu"]
        a.save()
        assert apply(env, item(env, "half", 85)).rejected and tmpo(env, "half") == [170]


@pytest_asyncio.fixture
async def client():
    from control_center.app import create_app
    from control_center.dependencies import get_current_access_level, get_current_user_id
    from control_center.routers.jobs import get_job_registry
    from services.jobs.job_registry import JobRegistry

    clients = []

    def make(level=AccessLevel.ADMIN):
        app = create_app()
        registry = JobRegistry()
        app.dependency_overrides[get_current_access_level] = lambda: level
        app.dependency_overrides[get_current_user_id] = lambda: 1
        app.dependency_overrides[get_job_registry] = lambda: registry
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        c.registry = registry
        clients.append(c)
        return c

    yield make
    for c in clients:
        await c.aclose()


@requires_ffmpeg
class TestReviewApi:
    def body(self, env, name="weak", reviewed=True, scan_id=None):
        return {"scan_id": scan_id or env.scan["scan_id"], "track_id": env.ids[name], "reviewed": reviewed}

    @pytest.mark.asyncio
    async def test_mark_and_unmark_without_touching_audio(self, env, client):
        before = (env.root / "A" / "weak.m4a").read_bytes()
        c = client()
        assert (await c.post(f"{API}/tag-review", json=self.body(env), headers=ORIGIN)).status_code == 200
        audit = (await c.get(f"{API}/tag-audit")).json()
        assert [r["reviewed"] for r in audit["rows"] if r["rel"] == "A/weak.m4a"] == [True]
        await c.post(f"{API}/tag-review", json=self.body(env, reviewed=False), headers=ORIGIN)
        assert tag_reviews.load_reviews() == {}
        assert (env.root / "A" / "weak.m4a").read_bytes() == before

    def test_review_expires_when_the_tag_changes(self, env):
        tag_reviews.set_review("A/weak.m4a", 90, "x", True)
        assert rows()["A/weak.m4a"]["reviewed"] is False

    @pytest.mark.asyncio
    async def test_guards(self, env, client):
        url = f"{API}/tag-review"
        assert (await client().post(url, json=self.body(env, scan_id="alt"), headers=ORIGIN)).status_code == 409
        assert (await client(AccessLevel.USER).post(url, json=self.body(env), headers=ORIGIN)).status_code == 403
        assert (await client().post(url, json=self.body(env), headers={"origin": "http://evil"})).status_code == 403

    @pytest.mark.asyncio
    async def test_correction_is_blocked_while_an_analysis_runs(self, env, client):
        c = client()
        c.registry.create(kind="bpm_analyze", initiator="1")
        r = await c.post(f"{API}/apply", headers=ORIGIN, json={
            "scan_id": env.scan["scan_id"], "confirmed": True,
            "items": [{"track_id": env.ids["half"], "new_bpm": 85, "individually_confirmed": True,
                       "overwrite_confirmed": True, "source": "tag_audit"}]})
        assert r.status_code == 409 and tmpo(env, "half") == [170]


# ── UI ────────────────────────────────────────────────────────────────

_EXTRA = r"""
    if (op.op === "confirm") fire("bpm-apply-confirm", "click");
    if (op.op === "check") {
      document.getElementById("bpm-apply-check").checked = true;
      fire("bpm-apply-body", "change", { target: { classList: { contains: () => false } } });
    }
    if (op.op === "picks") fire("bpm-tag-collect-review", "click");
    if (op.op === "click") fire("bpm-audit-content", "click", { target: { closest: (s) => (s === op.sel ? { dataset: op.data } : null) } });
    await tick(); await tick();
"""


def run_ui(tmp_path, audit_rows, ops=(), confirm=True):
    harness = _HARNESS.replace("    await tick();\n  }", _EXTRA + "  }")
    harness = harness.replace(
        "const api = new Function(src + ",
        f"global.ccConfirm = async () => {'true' if confirm else 'false'};\nconst posts = [], jobs = [];\n"
        "global.__jobs = jobs;\n"
        "const realFetch = global.fetch;\n"
        "global.fetch = async (u, o) => { if (o && o.method === 'POST') { posts.push([u, JSON.parse(o.body)]);"
        " return { status: 200, ok: true, text: async () => JSON.stringify({ job_id: 'j1' }) }; } return realFetch(u, o); };\n"
        "const api = new Function('const _bpm = { busy: false }; const _bpmTrackJob = (i) => __jobs.push(i);\\n' + src + "
    ).replace('fs.readFileSync(jsPath, "utf-8");',
              'fs.readFileSync(jsPath, "utf-8") + "\\n" + fs.readFileSync(' + json.dumps(str(RELEASE_JS))
              + ', "utf-8") + "\\n" + fs.readFileSync(' + json.dumps(str(CORRECT_JS)) + ', "utf-8");')
    harness = harness.replace("JSON.stringify({ calls,",
                              "JSON.stringify({ picked: (els['bpm-tag-collect-count'] || {}).textContent, bulk: (els['bpm-audit-bulk'] || {}).innerHTML,"
                              " panel: (els['bpm-apply-body'] || {}).innerHTML, posts, jobs, calls,")
    # common.js bringt ein eigenes ccConfirm mit: nach dem Laden durch die Attrappe ersetzen
    harness = harness.replace("return { _baud, _baudLoad, _baudRenderRows };",
                              "ccConfirm = global.ccConfirm; return { _baud, _baudLoad, _baudRenderRows };")
    script, spec = tmp_path / "h.js", tmp_path / "s.json"
    script.write_text(harness, encoding="utf-8")
    spec.write_text(json.dumps({"response": {"status": 200, "body": payload(audit_rows)}, "ops": list(ops)}),
                    encoding="utf-8")
    res = subprocess.run([_NODE, str(script), str(COMMON_JS), str(JS), str(spec)], capture_output=True, text=True,
                         timeout=60, check=True)
    return json.loads(res.stdout.strip().splitlines()[-1])


def audit_rows():
    return [ui_row(1, title="Alpha", options=[{"bpm": 86, "kinds": ["LEVEL_LOW", "REFERENCE"]}], reviewed=False),
            ui_row(2, title="Beta", options=[], reviewed=True)]


@requires_node
class TestUi:
    CLICK = {"op": "click", "sel": ".baud-apply", "data": {"id": "id001", "bpm": "86"}}
    WRITE = [CLICK, {"op": "picks"}, {"op": "confirm"}]

    def test_buttons_and_default_hides_reviewed(self, tmp_path):
        out = run_ui(tmp_path, audit_rows())
        assert "86 BPM vormerken" in out["content"] and "Tag ist richtig" in out["content"]
        assert "Beta" not in out["content"] and out["posts"] == []
        assert "Beta" in run_ui(tmp_path, audit_rows(), [{"op": "filter", "value": "REVIEWED"}])["content"]

    def test_confirmed_click_sends_exactly_one_item_and_tracks_the_job(self, tmp_path):
        out = run_ui(tmp_path, audit_rows(), self.WRITE)
        url, body = out["posts"][0]
        assert url.endswith("/apply") and len(out["posts"]) == 1 and out["jobs"] == ["j1"]
        assert body["items"] == [{"track_id": "id001", "new_bpm": 86, "individually_confirmed": True,
                                  "overwrite_confirmed": True, "source": "tag_audit"}]

    def test_declined_dialog_sends_nothing(self, tmp_path):
        assert run_ui(tmp_path, audit_rows(), self.WRITE, confirm=False)["posts"] == []

    def test_marking_a_value_sends_nothing_and_can_be_undone(self, tmp_path):
        out = run_ui(tmp_path, audit_rows(), [self.CLICK])
        assert out["picked"] == "1 Wert vorgemerkt" and out["posts"] == [] and not out["panel"]
        assert run_ui(tmp_path, audit_rows(), [self.CLICK, self.CLICK])["picked"] == ""

    def test_preview_shows_old_and_new_value_before_the_confirmation(self, tmp_path):
        out = run_ui(tmp_path, audit_rows(), [self.CLICK, {"op": "picks"}])
        assert "172 BPM" in out["panel"] and "86 BPM" in out["panel"] and out["posts"] == []

    def test_saying_the_tag_is_right_drops_the_mark(self, tmp_path):
        note = {"op": "click", "sel": ".baud-review", "data": {"id": "id001", "reviewed": "true"}}
        assert run_ui(tmp_path, audit_rows(), [self.CLICK, note])["picked"] == ""

    def test_marking_hides_the_row(self, tmp_path):
        out = run_ui(tmp_path, audit_rows(), [{"op": "click", "sel": ".baud-review",
                                              "data": {"id": "id001", "reviewed": "true"}}])
        assert out["posts"][0][0].endswith("/tag-review") and "Alpha" not in out["content"]

    def test_script_follows_ui_standard(self):
        js = CORRECT_JS.read_text(encoding="utf-8")
        assert "_brelOpen({" in js and "fetch(" not in js and "style=" not in js and "onclick" not in js


# ── Sammeluebernahme der klaren Faelle ────────────────────────────────


@pytest.fixture
def bulk_env(env, monkeypatch):
    """Zwei klare Faelle (170 bei Referenz 85) und ein Fall, den nur die Referenz stuetzt."""
    for name, value in (("half2", 170), ("onlyref", 134)):
        make_m4a(env.root / "A" / f"{name}.m4a", tmpo=[value])
    scan = scanner.scan_library(env.root)
    scanner.save_scan(bsvc.scan_path(), scan)
    cache = bcache.load_cache(bsvc.cache_path())
    cache["A/half2.m4a"] = cache_entry("A/half2.m4a", env.root / "A/half2.m4a", 170.0, secondary=85.0)
    cache["A/onlyref.m4a"] = cache_entry("A/onlyref.m4a", env.root / "A/onlyref.m4a", 134.0, conf=0.5)
    bcache.save_cache(bsvc.cache_path(), cache)
    refs = {"A/half.m4a": 85.0, "A/half2.m4a": 85.0, "A/onlyref.m4a": 67.0}
    real = tag_audit.rsvc.reference_row

    def fake(track, *args):
        row = real(track, *args)
        if track["rel"] in refs:
            row["assignment"] = {**row["assignment"], "status": "UNIQUE"}
            row["reference"] = {"bpm": refs[track["rel"]]}
        return row

    monkeypatch.setattr(tag_audit.rsvc, "reference_row", fake)
    env.scan = scan
    env.ids = {t["rel"].split("/")[-1][:-4]: t["id"] for t in scan["tracks"]}
    return env


def bulk_item(env, name, value, overwrite=True):
    return svc.ApplyItem(env.ids[name], value, False, overwrite, svc.TAG_AUDIT_BULK_SOURCE)


@requires_ffmpeg
class TestBulk:
    def test_only_clear_cases_get_a_bulk_value(self, bulk_env):
        r = rows()
        assert r["A/half.m4a"]["bulk_value"] == 85 and r["A/half2.m4a"]["bulk_value"] == 85
        assert r["A/onlyref.m4a"]["bulk_value"] is None and r["A/weak.m4a"]["bulk_value"] is None

    def test_clear_cases_are_written_with_one_journal_entry_each(self, bulk_env):
        res = apply(bulk_env, bulk_item(bulk_env, "half", 85), bulk_item(bulk_env, "half2", 85))
        assert res.status == "SUCCESS" and res.success == 2
        assert tmpo(bulk_env, "half") == [85] and tmpo(bulk_env, "half2") == [85]
        entries = [json.loads(x) for x in rt.journal_path().read_text().splitlines()]
        assert len(entries) == 2 and all(e["backup_path"] for e in entries)
        assert rows()["A/half.m4a"]["reviewed"]

    def test_other_tracks_and_reviewed_tags_are_rejected(self, bulk_env):
        tag_reviews.set_review("A/half2.m4a", 170, "x", True)
        res = apply(bulk_env, bulk_item(bulk_env, "half2", 85), bulk_item(bulk_env, "onlyref", 67))
        assert res.success == 0 and len(res.rejected) == 2
        assert tmpo(bulk_env, "half2") == [170] and tmpo(bulk_env, "onlyref") == [134]

    def test_overwrite_confirmation_is_still_required(self, bulk_env):
        assert apply(bulk_env, bulk_item(bulk_env, "half", 85, overwrite=False)).rejected

    def test_chosen_values_are_written_in_one_run(self, bulk_env):
        res = apply(bulk_env, item(bulk_env, "half", 85), item(bulk_env, "onlyref", 67))
        assert res.status == "SUCCESS" and res.success == 2
        assert tmpo(bulk_env, "half") == [85] and tmpo(bulk_env, "onlyref") == [67]
        entries = [json.loads(x) for x in rt.journal_path().read_text().splitlines()]
        assert len(entries) == 2 and all(e["backup_path"] and e["after"]["decision"]["individually_confirmed"] for e in entries)

    def test_mixed_sources_keep_the_single_overwrite_rule(self, bulk_env):
        with pytest.raises(svc.BpmApplyError):
            apply(bulk_env, bulk_item(bulk_env, "half", 85), item(bulk_env, "half2", 85))


@requires_node
class TestBulkUi:
    HOOK = r"""
    if (op.op === "bulk") fire("bpm-audit-bulk", "click", { target: { closest: (s) => (s === op.sel ? { dataset: {} } : null) } });
    if (op.op === "unpick") fire("bpm-apply-body", "change", { target: { checked: false, dataset: { id: op.id }, classList: { contains: (c) => c === "brel-pick" } } });
    await tick(); await tick();
"""

    def run(self, tmp_path, ops, confirm=True):
        data = [ui_row(1, title="Alpha", bulk_value=86), ui_row(2, title="Beta", bulk_value=80),
                ui_row(3, title="Gamma", bulk_value=70, reviewed=True), ui_row(4, title="Delta")]
        global _EXTRA
        old = _EXTRA
        _EXTRA = old + self.HOOK
        try:
            harness_out = run_ui(tmp_path, data, ops, confirm)
        finally:
            _EXTRA = old
        return harness_out

    def test_list_excludes_reviewed_and_nothing_is_sent_without_confirmation(self, tmp_path):
        ops = [{"op": "bulk", "sel": ".bcor-review"}]
        out = self.run(tmp_path, ops)
        assert "<strong>2</strong> klare Fälle" in out["bulk"] and out["posts"] == []
        assert "Alpha" in out["panel"] and "Beta" in out["panel"] and "Gamma" not in out["panel"] and "Delta" not in out["panel"]
        assert self.run(tmp_path, ops + [{"op": "confirm"}], confirm=False)["posts"] == []

    def test_unpicked_tracks_are_not_sent(self, tmp_path):
        out = self.run(tmp_path, [{"op": "bulk", "sel": ".bcor-review"}, {"op": "unpick", "id": "id002"},
                                  {"op": "confirm"}])
        (url, body), = out["posts"]
        assert url.endswith("/apply") and body["items"] == [
            {"track_id": "id001", "new_bpm": 86, "individually_confirmed": False,
             "overwrite_confirmed": True, "source": "tag_audit_bulk"}]
