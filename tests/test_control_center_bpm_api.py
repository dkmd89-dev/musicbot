# -*- coding: utf-8 -*-
"""Music Intelligence -> BPM Analyzer API: Scan, Analyse, Vorschau, Apply,
Fehlerpfade, Berechtigung, CSRF, 409/422, Abbruch.

Echte Router, echter Service, echte M4A-Dateien. Nur zwei Dinge sind ersetzt:
der Analyse-Subprozess (schreibt Cache-Eintraege, braucht kein Essentia) und
der Schreib-Subprozess (ruft in-process denselben Executor)."""

import asyncio
import hashlib
import json
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from mutagen.mp4 import MP4

import control_center.routers.bpm as bpm_router
import services.library_repair.doctor_runner as doctor_runner
from config import Config
from services.access_control import AccessLevel
from services.bpm import cache as bcache
from services.bpm import engine, runner
from services.bpm import service as bsvc
from services.library_repair import run_tracking as rt
from tests.test_bpm_apply_service import cache_entry, inproc_runner
from tests.test_bpm_executor import make_m4a, requires_ffmpeg

pytestmark = requires_ffmpeg
ORIGIN = {"Origin": "http://testserver"}
BASE = "/api/v1/music-intelligence/bpm"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def lib_snapshot(root: Path):
    return {str(p): (sha(p), p.stat().st_mtime_ns) for p in root.rglob("*.m4a")}


@pytest.fixture
def env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    root = tmp_path / "library"
    make_m4a(root / "A" / "missing.m4a")
    make_m4a(root / "A" / "valid.m4a", tmpo=[90])
    make_m4a(root / "A" / "ambiguous.m4a")
    monkeypatch.setattr(Config, "DATA_DIR", data)
    monkeypatch.setattr(Config, "LIBRARY_DIR", root)
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: True))
    monkeypatch.setattr(engine, "engine_available", lambda: True)
    monkeypatch.setattr(doctor_runner, "run_bpm_repair", inproc_runner)

    class E:
        pass

    e = E()
    e.root, e.data = root, data
    return e


@pytest_asyncio.fixture
async def client_factory():
    from control_center.app import create_app
    from control_center.dependencies import get_current_access_level

    clients = []

    def make(level=AccessLevel.ADMIN):
        app = create_app()
        if level is not None:
            app.dependency_overrides[get_current_access_level] = lambda: level
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        clients.append(c)
        return c

    yield make
    for c in clients:
        await c.aclose()


async def wait_job(c, job_id, timeout=20):
    for _ in range(int(timeout / 0.05)):
        j = (await c.get(f"/api/v1/jobs/{job_id}")).json()
        if j["status"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            return j
        await asyncio.sleep(0.05)
    raise AssertionError("Job wurde nicht fertig")


async def do_scan(c):
    r = await c.post(f"{BASE}/scan", headers=ORIGIN)
    assert r.status_code == 200, r.text
    return await wait_job(c, r.json()["job_id"])


def fake_analysis(monkeypatch, env, values, hold=None):
    """Ersetzt nur den Analyse-Subprozess: schreibt Cache-Eintraege wie das Script."""
    calls = []

    async def fake(tracks, library_root, *, workers=2, on_progress=None, cancel_event=None, poll_seconds=2.0):
        calls.append([t["rel"] for t in tracks])
        entries = bcache.load_cache(bsvc.cache_path())
        if hold is not None:
            await hold.wait()
        for t in tracks:
            primary, conf, sec = values[t["rel"]]
            entries[t["rel"]] = cache_entry(t["rel"], Path(library_root) / t["rel"], primary, conf, sec)
        if cancel_event is not None and cancel_event.is_set():
            return runner.AnalysisRunResult(0, {"state": "cancelled", "done": 0, "total": len(tracks)})
        bcache.save_cache(bsvc.cache_path(), entries)
        p = {"state": "finished", "total": len(tracks), "done": len(tracks), "cached": 0, "ok": len(tracks),
             "failed": 0, "workers": 2}
        if on_progress:
            on_progress(p)
        return runner.AnalysisRunResult(0, p)

    monkeypatch.setattr(runner, "run_analysis", fake)
    return calls


VALUES = {"A/missing.m4a": (110.0, 3.0, 110.0), "A/valid.m4a": (120.0, 3.0, 120.0),
          "A/ambiguous.m4a": (161.9, 0.9, 80.1)}


class TestAuth:
    @pytest.mark.parametrize("method,path", [
        ("get", "/overview"), ("get", "/preview"), ("get", "/history"),
        ("post", "/scan"), ("post", "/analyze"), ("post", "/apply"),
    ])
    @pytest.mark.asyncio
    async def test_user_level_is_forbidden(self, env, client_factory, method, path):
        c = client_factory(AccessLevel.USER)
        r = await getattr(c, method)(f"{BASE}{path}", headers=ORIGIN, **({"json": {}} if method == "post" else {}))
        assert r.status_code == 403

    @pytest.mark.parametrize("path", ["/scan", "/analyze", "/apply"])
    @pytest.mark.asyncio
    async def test_post_without_same_origin_is_rejected(self, env, client_factory, path):
        c = client_factory()
        r = await c.post(f"{BASE}{path}", json={})
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "ORIGIN_CHECK_FAILED"


class TestScan:
    @pytest.mark.asyncio
    async def test_overview_without_scan(self, env, client_factory):
        r = await client_factory().get(f"{BASE}/overview")
        assert r.status_code == 200
        j = r.json()
        assert j["scanned"] is False and j["tracks_total"] == 0 and j["engine_available"] is True

    @pytest.mark.asyncio
    async def test_scan_job_reads_but_never_writes(self, env, client_factory):
        before = lib_snapshot(env.root)
        files = sorted(str(p) for p in env.root.rglob("*"))
        c = client_factory()
        job = await do_scan(c)
        assert job["status"] == "SUCCEEDED" and job["result"]["counts"]["total"] == 3
        assert lib_snapshot(env.root) == before and sorted(str(p) for p in env.root.rglob("*")) == files
        o = (await c.get(f"{BASE}/overview")).json()
        assert (o["scanned"], o["tracks_total"], o["with_bpm"], o["missing"]) == (True, 3, 1, 2)
        assert o["pending"] == 2

    @pytest.mark.asyncio
    async def test_scan_of_missing_library_fails_cleanly(self, env, client_factory, monkeypatch):
        monkeypatch.setattr(Config, "LIBRARY_DIR", env.root / "nope")
        job = await do_scan(client_factory())
        assert job["status"] == "FAILED" and "nicht gefunden" in job["error"]


class TestAnalyze:
    @pytest.mark.asyncio
    async def test_requires_scan(self, env, client_factory):
        r = await client_factory().post(f"{BASE}/analyze", headers=ORIGIN, json={})
        assert r.status_code == 409 and r.json()["error"]["code"] == "BPM_SCAN_REQUIRED"

    @pytest.mark.asyncio
    async def test_engine_unavailable(self, env, client_factory, monkeypatch):
        c = client_factory()
        await do_scan(c)
        monkeypatch.setattr(engine, "engine_available", lambda: False)
        r = await c.post(f"{BASE}/analyze", headers=ORIGIN, json={})
        assert r.status_code == 503

    @pytest.mark.asyncio
    async def test_eligible_scope_analyses_missing_only_and_never_writes(self, env, client_factory, monkeypatch):
        calls = fake_analysis(monkeypatch, env, VALUES)
        c = client_factory()
        await do_scan(c)
        before = lib_snapshot(env.root)
        r = await c.post(f"{BASE}/analyze", headers=ORIGIN, json={"scope": "eligible"})
        job = await wait_job(c, r.json()["job_id"])
        assert job["status"] == "SUCCEEDED" and job["progress"] == 100.0
        assert sorted(calls[0]) == ["A/ambiguous.m4a", "A/missing.m4a"]
        assert lib_snapshot(env.root) == before  # Analyse schreibt nie

    @pytest.mark.asyncio
    async def test_selected_scope_and_include_valid(self, env, client_factory, monkeypatch):
        calls = fake_analysis(monkeypatch, env, VALUES)
        c = client_factory()
        await do_scan(c)
        ids = {r["rel"]: r["track_id"] for r in (await c.get(f"{BASE}/preview")).json()["rows"]}
        r = await c.post(f"{BASE}/analyze", headers=ORIGIN, json={"scope": "eligible", "include_valid": True})
        await wait_job(c, r.json()["job_id"])
        assert sorted(calls[-1]) == sorted(VALUES)
        one = [t["id"] for t in json.loads(bsvc.scan_path().read_text())["tracks"] if t["rel"] == "A/valid.m4a"]
        r = await c.post(f"{BASE}/analyze", headers=ORIGIN, json={"scope": "selected", "track_ids": one})
        await wait_job(c, r.json()["job_id"])
        assert calls[-1] == ["A/valid.m4a"]
        bad = await c.post(f"{BASE}/analyze", headers=ORIGIN, json={"scope": "selected", "track_ids": []})
        assert bad.status_code == 422
        none = await c.post(f"{BASE}/analyze", headers=ORIGIN, json={"scope": "selected", "track_ids": ["zzz"]})
        assert none.status_code == 422

    @pytest.mark.asyncio
    async def test_second_analysis_while_running_is_409_and_progress_visible(self, env, client_factory, monkeypatch):
        hold = asyncio.Event()
        fake_analysis(monkeypatch, env, VALUES, hold=hold)
        c = client_factory()
        await do_scan(c)
        r = await c.post(f"{BASE}/analyze", headers=ORIGIN, json={})
        assert r.status_code == 200
        await asyncio.sleep(0.2)
        assert (await c.get(f"{BASE}/overview")).json()["analysis_running"] is True
        r2 = await c.post(f"{BASE}/analyze", headers=ORIGIN, json={})
        assert r2.status_code == 409 and r2.json()["error"]["code"] == "BPM_JOB_RUNNING"
        assert (await c.post(f"{BASE}/scan", headers=ORIGIN)).status_code == 409
        hold.set()
        assert (await wait_job(c, r.json()["job_id"]))["status"] == "SUCCEEDED"

    @pytest.mark.asyncio
    async def test_cancel_stops_analysis_and_writes_nothing(self, env, client_factory, monkeypatch):
        async def fake(tracks, library_root, *, workers=2, on_progress=None, cancel_event=None, poll_seconds=2.0):
            for _ in range(200):
                if on_progress:
                    on_progress({"total": 5, "done": 1})  # loest die Abbruch-Pruefung aus
                if cancel_event.is_set():
                    return runner.AnalysisRunResult(0, {"state": "cancelled", "done": 1, "total": 5})
                await asyncio.sleep(0.02)
            raise AssertionError("nicht abgebrochen")

        monkeypatch.setattr(runner, "run_analysis", fake)
        c = client_factory()
        await do_scan(c)
        before = lib_snapshot(env.root)
        r = await c.post(f"{BASE}/analyze", headers=ORIGIN, json={})
        await asyncio.sleep(0.1)
        assert (await c.post(f"/api/v1/jobs/{r.json()['job_id']}/cancel", headers=ORIGIN)).status_code == 200
        assert (await wait_job(c, r.json()["job_id"]))["status"] == "CANCELLED"
        assert lib_snapshot(env.root) == before and not rt.journal_path().exists()

    @pytest.mark.asyncio
    async def test_failed_analysis_process_marks_job_failed(self, env, client_factory, monkeypatch):
        async def fake(*a, **k):
            return runner.AnalysisRunResult(2, {"state": "failed", "message": "Engine fehlt"}, error="Engine fehlt")

        monkeypatch.setattr(runner, "run_analysis", fake)
        c = client_factory()
        await do_scan(c)
        r = await c.post(f"{BASE}/analyze", headers=ORIGIN, json={})
        j = await wait_job(c, r.json()["job_id"])
        assert j["status"] == "FAILED" and "Engine" in j["error"]


async def prepared(c, monkeypatch, env):
    fake_analysis(monkeypatch, env, VALUES)
    await do_scan(c)
    r = await c.post(f"{BASE}/analyze", headers=ORIGIN, json={"scope": "eligible", "include_valid": True})
    await wait_job(c, r.json()["job_id"])
    pv = (await c.get(f"{BASE}/preview")).json()
    return pv, {row["rel"]: row for row in pv["rows"]}


class TestPreview:
    @pytest.mark.asyncio
    async def test_preview_without_scan(self, env, client_factory):
        j = (await client_factory().get(f"{BASE}/preview")).json()
        assert j["scanned"] is False and j["rows"] == []

    @pytest.mark.asyncio
    async def test_preview_rows_and_groups(self, env, client_factory, monkeypatch):
        pv, rows = await prepared(client_factory(), monkeypatch, env)
        assert pv["groups"] == {"ready": 1, "review": 1, "disagreement": 1, "failed": 0}
        m = rows["A/missing.m4a"]
        assert m["issue_code"] == "BPM_MISSING" and m["proposed_bpm"] == 110 and m["bulk_eligible"]
        assert m["artist"] == "Artist" and m["title"] == "Titel" and m["album"] == "Album"
        assert m["analysis"]["confidence"] == 3.0 and m["analysis"]["status"] == "OK"
        a = rows["A/ambiguous.m4a"]
        assert a["analysis"]["status"] == "HALF_DOUBLE_AMBIGUOUS" and not a["bulk_eligible"]
        assert set(a["candidates"]) == {80, 162}
        v = rows["A/valid.m4a"]
        assert v["issue_code"] == "BPM_DISAGREEMENT" and v["existing_bpm"] == 90
        assert v["requires_single_confirmation"] and not v["bulk_eligible"]


def item(rows, rel, bpm_value, **kw):
    return {"track_id": rows[rel]["track_id"], "new_bpm": bpm_value, **kw}


class TestApply:
    @pytest.mark.asyncio
    async def test_unconfirmed_request_creates_no_job(self, env, client_factory, monkeypatch):
        c = client_factory()
        pv, rows = await prepared(c, monkeypatch, env)
        before = lib_snapshot(env.root)
        r = await c.post(f"{BASE}/apply", headers=ORIGIN, json={
            "scan_id": pv["scan_id"], "confirmed": False, "items": [item(rows, "A/missing.m4a", 110)]})
        assert r.status_code == 422 and r.json()["error"]["code"] == "CONFIRMATION_REQUIRED"
        assert lib_snapshot(env.root) == before
        assert (await c.get("/api/v1/jobs")).json()["jobs"][0]["kind"] != "bpm_apply"

    @pytest.mark.asyncio
    async def test_bulk_apply_of_sure_tracks(self, env, client_factory, monkeypatch):
        c = client_factory()
        pv, rows = await prepared(c, monkeypatch, env)
        r = await c.post(f"{BASE}/apply", headers=ORIGIN, json={
            "scan_id": pv["scan_id"], "confirmed": True, "items": [item(rows, "A/missing.m4a", 110)]})
        assert r.status_code == 200
        j = await wait_job(c, r.json()["job_id"])
        assert j["status"] == "SUCCEEDED" and j["result"]["success"] == 1
        assert j["result"]["tracks"][0]["after"]["bpm"] == 110
        assert MP4(env.root / "A/missing.m4a").tags["tmpo"] == [110]
        assert MP4(env.root / "A/valid.m4a").tags["tmpo"] == [90]       # unberuehrt
        hist = (await c.get(f"{BASE}/history")).json()["runs"]
        assert hist and hist[0]["status"] == "SUCCESS" and hist[0]["changed_files"] == ["A/missing.m4a"]
        pv2 = (await c.get(f"{BASE}/preview")).json()
        row = {r["rel"]: r for r in pv2["rows"]}["A/missing.m4a"]
        assert row["existing_bpm"] == 110 and row["issue_code"] is None

    @pytest.mark.asyncio
    async def test_uncertain_and_overwrite_need_individual_confirmation(self, env, client_factory, monkeypatch):
        c = client_factory()
        pv, rows = await prepared(c, monkeypatch, env)
        r = await c.post(f"{BASE}/apply", headers=ORIGIN, json={
            "scan_id": pv["scan_id"], "confirmed": True,
            "items": [item(rows, "A/ambiguous.m4a", 162), item(rows, "A/valid.m4a", 120)]})
        j = await wait_job(c, r.json()["job_id"]) if r.status_code == 200 else None
        assert r.status_code == 200 and j["result"]["success"] == 0 and len(j["result"]["rejected"]) == 2
        assert MP4(env.root / "A/valid.m4a").tags["tmpo"] == [90]
        assert "tmpo" not in MP4(env.root / "A/ambiguous.m4a").tags

    @pytest.mark.asyncio
    async def test_overwrite_only_as_single_request(self, env, client_factory, monkeypatch):
        c = client_factory()
        pv, rows = await prepared(c, monkeypatch, env)
        multi = await c.post(f"{BASE}/apply", headers=ORIGIN, json={
            "scan_id": pv["scan_id"], "confirmed": True, "items": [
                item(rows, "A/valid.m4a", 120, individually_confirmed=True, overwrite_confirmed=True),
                item(rows, "A/missing.m4a", 110)]})
        assert multi.status_code == 422 and multi.json()["error"]["code"] == "BPM_APPLY_INVALID"
        single = await c.post(f"{BASE}/apply", headers=ORIGIN, json={
            "scan_id": pv["scan_id"], "confirmed": True,
            "items": [item(rows, "A/valid.m4a", 120, individually_confirmed=True, overwrite_confirmed=True)]})
        j = await wait_job(c, single.json()["job_id"])
        assert j["result"]["success"] == 1 and MP4(env.root / "A/valid.m4a").tags["tmpo"] == [120]
        entry = json.loads(rt.journal_path().read_text().splitlines()[-1])
        assert entry["after"]["decision"]["overwrite_confirmed"] is True and entry["before"]["bpm"] == 90

    @pytest.mark.asyncio
    @pytest.mark.parametrize("bad", ["abc", 0, 12.5, 999, None, True])
    async def test_invalid_values_are_422(self, env, client_factory, monkeypatch, bad):
        c = client_factory()
        pv, rows = await prepared(c, monkeypatch, env)
        r = await c.post(f"{BASE}/apply", headers=ORIGIN, json={
            "scan_id": pv["scan_id"], "confirmed": True, "items": [item(rows, "A/missing.m4a", bad)]})
        assert r.status_code == 422

    @pytest.mark.asyncio
    async def test_empty_items_and_duplicates_are_422(self, env, client_factory, monkeypatch):
        c = client_factory()
        pv, rows = await prepared(c, monkeypatch, env)
        for items in ([], [item(rows, "A/missing.m4a", 110)] * 2):
            r = await c.post(f"{BASE}/apply", headers=ORIGIN, json={
                "scan_id": pv["scan_id"], "confirmed": True, "items": items})
            assert r.status_code == 422

    @pytest.mark.asyncio
    async def test_running_repair_gives_409_and_writes_nothing(self, env, client_factory, monkeypatch):
        c = client_factory()
        pv, rows = await prepared(c, monkeypatch, env)
        rt.acquire_repair_lock()
        try:
            r = await c.post(f"{BASE}/apply", headers=ORIGIN, json={
                "scan_id": pv["scan_id"], "confirmed": True, "items": [item(rows, "A/missing.m4a", 110)]})
        finally:
            rt.release_repair_lock()
        assert r.status_code == 409 and r.json()["error"]["code"] == "REPAIR_ALREADY_RUNNING"
        assert "tmpo" not in MP4(env.root / "A/missing.m4a").tags

    @pytest.mark.asyncio
    async def test_stale_scan_id_is_409(self, env, client_factory, monkeypatch):
        c = client_factory()
        pv, rows = await prepared(c, monkeypatch, env)
        r = await c.post(f"{BASE}/apply", headers=ORIGIN, json={
            "scan_id": "old", "confirmed": True, "items": [item(rows, "A/missing.m4a", 110)]})
        assert r.status_code == 409 and r.json()["error"]["code"] == "BPM_SCAN_CHANGED"

    @pytest.mark.asyncio
    async def test_unreadable_request_body(self, env, client_factory):
        r = await client_factory().post(f"{BASE}/apply", headers=ORIGIN, json={"items": "x"})
        assert r.status_code == 422
