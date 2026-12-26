# -*- coding: utf-8 -*-
"""Start der Segmentanalyse fuer gueltige, aber unsichere BPM-Tags (Auswahl, Sperren, API, UI-Vertrag).

Ohne Essentia/ffmpeg: der Analyse-Job wird abgefangen, die Dateien sind Attrappen.
"""

import asyncio
import hashlib
import importlib.util
import subprocess
import shutil
import sys
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from config import Config
from services.access_control import AccessLevel
from services.bpm import cache as bcache
from services.bpm import engine, scanner
from services.bpm import service as bsvc
from services.library_repair import bpm_repairs as b

REPO = Path(__file__).resolve().parent.parent
JS = REPO / "control_center" / "static" / "pages" / "bpm_segment_start.js"
API = "/api/v1/music-intelligence/bpm/segment-check"
ORIGIN = {"origin": "http://testserver"}

RAW = {
    b.STATUS_OK: (120.0, 3.0, 120.0),
    b.STATUS_LOW_CONFIDENCE: (120.0, 0.5, 120.0),
    b.STATUS_HALF_DOUBLE: (85.0, 3.0, 170.0),
    b.STATUS_IMPLAUSIBLE: (400.0, 3.0, 400.0),
}


def seg(status="STABLE", revision=None):
    return {"revision": engine.SEGMENT_ANALYSIS_REVISION if revision is None else revision, "status": status, "segments": []}


def make_track(i, rel, state=b.EXISTING_VALID, size=10, mtime_ns=5):
    return {"id": f"t{i}", "rel": rel, "artist": "A", "title": rel, "album": "Al", "size": size,
            "mtime_ns": mtime_ns, "existing_state": state, "existing_bpm": 120, "read_error": None}


def make_entry(track, verdict, quality=None, sha="a" * 64, **kw):
    ok = verdict != b.STATUS_FAILED
    primary, conf, secondary = RAW.get(verdict, (0, 0, 0))
    e = {"rel": track["rel"], "size": track["size"], "mtime_ns": track["mtime_ns"], "sha256": sha if ok else None,
         "engine": engine.engine_id(), "revision": engine.ANALYSIS_REVISION, "ok": ok, "analysed_at": "x",
         "raw": {"primary": primary, "confidence": conf, "secondary": secondary, "beat_cv": 0.01} if ok else None,
         "segment_quality": quality, "error": None}
    e.update(kw)
    return e


def library(spec):
    """spec: Liste (verdict, anzahl, kwargs) -> (scan, cache)."""
    tracks, cache, i = [], {}, 0
    for verdict, n, kw in spec:
        for _ in range(n):
            i += 1
            t = make_track(i, f"A/{i:05d}.m4a", state=kw.get("state", b.EXISTING_VALID))
            tracks.append(t)
            if verdict is not None:
                cache[t["rel"]] = make_entry(t, verdict, kw.get("quality"), **kw.get("entry", {}))
    return {"scan_id": "s1", "scanned_at": "x", "library_root": "/x", "tracks": tracks}, cache


class TestSelection:
    def test_exactly_708_are_selected_and_everything_else_is_excluded(self):
        scan, cache = library([
            (b.STATUS_LOW_CONFIDENCE, 421, {}), (b.STATUS_HALF_DOUBLE, 287, {}), (b.STATUS_OK, 461, {}),
            (b.STATUS_IMPLAUSIBLE, 2, {}), (b.STATUS_FAILED, 3, {}), (None, 4, {}),
            (b.STATUS_LOW_CONFIDENCE, 5, {"entry": {"revision": engine.ANALYSIS_REVISION - 1}}),
            (b.STATUS_LOW_CONFIDENCE, 6, {"state": b.EXISTING_MISSING}),
            (b.STATUS_HALF_DOUBLE, 7, {"state": b.EXISTING_INVALID}),
            (b.STATUS_HALF_DOUBLE, 8, {"quality": seg("MULTI_CLUSTER")}),
        ])
        sel = bsvc.select_segment_tracks(scan, cache)
        assert len(sel["tracks"]) == 708
        assert sel["by_status"] == {b.STATUS_LOW_CONFIDENCE: 421, b.STATUS_HALF_DOUBLE: 287}
        assert sel["excluded"] == {"ok": 461, "implausible": 2, "failed": 3, "cache_missing": 4,
                                   "cache_stale": 5, "done": 8}
        assert sel["segments"] == {"MULTI_CLUSTER": 8}

    def test_failed_or_old_segment_result_is_pending_again(self):
        scan, cache = library([
            (b.STATUS_LOW_CONFIDENCE, 1, {"quality": seg("FAILED")}),
            (b.STATUS_LOW_CONFIDENCE, 1, {"quality": seg(revision=engine.SEGMENT_ANALYSIS_REVISION - 1)}),
        ])
        assert len(bsvc.select_segment_tracks(scan, cache)["tracks"]) == 2

    def test_selection_agrees_with_the_analysis_script(self):
        spec = importlib.util.spec_from_file_location("bpm_analyze_sel", REPO / "scripts" / "bpm_analyze.py")
        script = importlib.util.module_from_spec(spec)
        sys.modules["bpm_analyze_sel"] = script
        spec.loader.exec_module(script)
        scan, cache = library([(v, 1, {"quality": q}) for v in RAW
                               for q in (None, seg("STABLE"), seg("FAILED"))])
        chosen = {t["rel"] for t in bsvc.select_segment_tracks(scan, cache)["tracks"]}
        assert chosen == {t["rel"] for t in scan["tracks"] if script._needs_segment_quality(cache[t["rel"]], t)}

    def test_start_path_excludes_changed_content(self, tmp_path):
        (tmp_path / "A").mkdir()
        files = [tmp_path / "A" / n for n in ("1.m4a", "2.m4a")]
        tracks, cache = [], {}
        for i, f in enumerate(files):
            f.write_bytes(b"0123456789")
            t = make_track(i, f"A/{f.name}")
            tracks.append(t)
            cache[t["rel"]] = make_entry(t, b.STATUS_LOW_CONFIDENCE, sha=hashlib.sha256(f.read_bytes()).hexdigest())
        files[1].write_bytes(b"9876543210")
        sel = bsvc.select_segment_tracks({"tracks": tracks}, cache, tmp_path)
        assert [t["rel"] for t in sel["tracks"]] == ["A/1.m4a"] and sel["excluded"]["cache_stale"] == 1


@pytest.fixture
def env(tmp_path, monkeypatch):
    from control_center.routers import bpm as router

    data, lib = tmp_path / "data", tmp_path / "lib"
    data.mkdir()
    (lib / "A").mkdir(parents=True)
    monkeypatch.setattr(Config, "DATA_DIR", data)
    monkeypatch.setattr(Config, "LIBRARY_DIR", lib)
    monkeypatch.setattr(engine, "engine_available", lambda: True)
    scan, cache = library([(b.STATUS_LOW_CONFIDENCE, 1, {}), (b.STATUS_HALF_DOUBLE, 1, {}), (b.STATUS_OK, 1, {})])
    for t in scan["tracks"]:
        f = lib / t["rel"]
        f.write_bytes(t["rel"].encode()[:10].ljust(10, b"x"))
        cache[t["rel"]]["sha256"] = hashlib.sha256(f.read_bytes()).hexdigest()
    scanner.save_scan(bsvc.scan_path(), scan)
    bcache.save_cache(bsvc.cache_path(), cache)
    started = []

    async def fake_job(registry, job_id, tracks):
        started.append(tracks)

    monkeypatch.setattr(router, "_run_analyze_job", fake_job)
    return {"lib": lib, "data": data, "started": started, "router": router}


@pytest_asyncio.fixture
async def make_client():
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


def start(client, scan_id="s1", confirmed=True, headers=ORIGIN, count=2):
    body = {"scan_id": scan_id, "expected_count": count, "confirmed": confirmed}
    return client.post(API, json=body, headers=headers)


def snapshot(root):
    return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted(root.rglob("*")) if p.is_file()}


class TestApi:
    @pytest.mark.asyncio
    async def test_check_reports_counts_and_writes_nothing(self, env, make_client):
        before = snapshot(env["data"]), snapshot(env["lib"])
        body = (await make_client().get(API)).json()
        assert body["selected"] == 2 and body["startable"] is True and body["scan_id"] == "s1"
        assert body["excluded"]["ok"] == 1
        assert (snapshot(env["data"]), snapshot(env["lib"])) == before

    @pytest.mark.asyncio
    async def test_start_runs_only_the_selected_tracks_and_leaves_audio_untouched(self, env, make_client):
        before = snapshot(env["lib"])
        r = await start(make_client())
        assert r.status_code == 200 and r.json()["kind"] == "bpm_analyze"
        await asyncio.sleep(0)
        assert [t["rel"] for t in env["started"][0]] == ["A/00001.m4a", "A/00002.m4a"]
        assert snapshot(env["lib"]) == before

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind", ["bpm_scan", "bpm_analyze", "bpm_apply"])
    async def test_active_job_blocks(self, env, make_client, kind):
        c = make_client()
        c.registry.create(kind=kind, initiator="1")
        assert (await start(c)).status_code == 409 and env["started"] == []

    @pytest.mark.asyncio
    async def test_repair_lock_blocks(self, env, make_client, monkeypatch):
        monkeypatch.setattr(env["router"], "is_repair_running", lambda: True)
        assert (await start(make_client())).status_code == 409 and env["started"] == []

    @pytest.mark.asyncio
    async def test_job_appearing_during_hashing_blocks(self, env, make_client, monkeypatch):
        c = make_client()
        real = bsvc.select_segment_tracks

        def racing(*args, **kw):
            c.registry.create(kind="bpm_apply", initiator="2")
            return real(*args, **kw)

        monkeypatch.setattr(bsvc, "select_segment_tracks", racing)
        assert (await start(c)).status_code == 409 and env["started"] == []

    @pytest.mark.asyncio
    async def test_changed_scan_id_blocks(self, env, make_client):
        r = await start(make_client(), scan_id="alt")
        assert r.status_code == 409 and r.json()["error"]["code"] == "BPM_SCAN_CHANGED"

    @pytest.mark.asyncio
    async def test_deviating_count_blocks_and_names_the_distribution(self, env, make_client):
        r = await start(make_client(), count=3)
        assert r.status_code == 409 and r.json()["error"]["code"] == "BPM_SEGMENT_SELECTION_CHANGED"
        assert "gefunden 2" in r.json()["error"]["message"] and env["started"] == []

    @pytest.mark.asyncio
    async def test_partial_run_can_be_resumed_with_the_remaining_tracks(self, env, make_client):
        cache = bcache.load_cache(bsvc.cache_path())
        cache["A/00001.m4a"]["segment_quality"] = seg("STABLE")
        bcache.save_cache(bsvc.cache_path(), cache)
        c = make_client()
        body = (await c.get(API)).json()
        assert body["selected"] == 1 and body["startable"] is True and body["excluded"]["done"] == 1
        assert (await start(c, count=1)).status_code == 200
        await asyncio.sleep(0)
        assert [t["rel"] for t in env["started"][0]] == ["A/00002.m4a"]

    @pytest.mark.asyncio
    async def test_nothing_pending_cannot_be_started(self, env, make_client):
        assert (await start(make_client(), count=0)).status_code == 422 and env["started"] == []

    @pytest.mark.asyncio
    async def test_unconfirmed_foreign_origin_and_non_admin_are_rejected(self, env, make_client):
        assert (await start(make_client(), confirmed=False)).status_code == 422
        assert (await start(make_client(), headers={"origin": "http://evil.example"})).status_code == 403
        assert (await start(make_client(AccessLevel.USER))).status_code == 403
        assert env["started"] == []


class TestUiContract:
    def test_script_is_mobile_and_follows_the_ui_standard(self):
        js = JS.read_text(encoding="utf-8")
        assert "Unsichere BPM-Tags segmentweise prüfen" in js and "w-100" in js and "ccConfirm(" in js
        assert "style=" not in js and "fetch(" not in js and "onclick" not in js
        assert "/apply" not in js
        node = shutil.which("node")
        if node:
            assert subprocess.run([node, "--check", str(JS)], capture_output=True).returncode == 0

    def test_template_has_host_element_and_script(self):
        html = (REPO / "control_center" / "templates" / "bpm_analyzer.html").read_text(encoding="utf-8")
        assert 'id="bpm-segment-start"' in html and "bpm_segment_start.js" in html
