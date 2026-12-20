# tests/test_bpm_runner.py
# -*- coding: utf-8 -*-
"""scripts/bpm_analyze.py (echter Subprozess mit Essentia) und der async Runner:
Cache-Nutzung, veraltete Eintraege, beschaedigte Dateien, Abbruch, begrenzte
Parallelitaet. Die Library-Dateien bleiben in allen Faellen unveraendert."""

import asyncio
import hashlib
import importlib.util
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from services.bpm import cache as bcache
from services.bpm import engine, runner
from tests.test_bpm_analysis import click_m4a, requires_essentia, requires_ffmpeg

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "bpm_analyze.py"

_spec = importlib.util.spec_from_file_location("bpm_analyze_script", SCRIPT)
script = importlib.util.module_from_spec(_spec)
sys.modules["bpm_analyze_script"] = script
_spec.loader.exec_module(script)

pytestmark = [requires_ffmpeg, requires_essentia]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def snapshot(root: Path):
    return {str(p): (sha(p), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}


def tracks_for(root: Path):
    out = []
    for p in sorted(root.rglob("*.m4a")):
        st = p.stat()
        out.append({"rel": p.relative_to(root).as_posix(), "size": st.st_size, "mtime_ns": st.st_mtime_ns})
    return out


def run_script(root: Path, tmp: Path, tracks, workers=2, wait=True):
    manifest = tmp / "manifest.json"
    manifest.write_text(json.dumps({"library_root": str(root), "tracks": tracks}))
    cmd = [sys.executable, str(SCRIPT), "--manifest", str(manifest), "--cache", str(tmp / "cache.json"),
           "--progress", str(tmp / "progress.json"), "--workers", str(workers)]
    if wait:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def progress(tmp: Path):
    return json.loads((tmp / "progress.json").read_text())


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    root = tmp_path_factory.mktemp("lib")
    click_m4a(root / "A" / "slow.m4a", 87)
    click_m4a(root / "A" / "mid.m4a", 120)
    (root / "B").mkdir()
    (root / "B" / "broken.m4a").write_bytes(os.urandom(4000))
    return root


class TestWorkerPolicy:
    def test_requested_is_capped_and_at_least_one(self):
        assert script.choose_workers(2, 16 * 1024**3) == 2
        assert script.choose_workers(99, 64 * 1024**3) == script.MAX_WORKERS
        assert script.choose_workers(0, 16 * 1024**3) == 1

    def test_low_memory_reduces_workers(self):
        assert script.choose_workers(4, 1 * 1024**3) == 1
        assert script.choose_workers(4, 3 * 1024**3) == 2


class TestScript:
    def test_analyses_and_caches_without_touching_the_library(self, library, tmp_path):
        before = snapshot(library)
        r = run_script(library, tmp_path, tracks_for(library))
        assert r.returncode == 0, r.stderr
        assert snapshot(library) == before                       # kein Schreibzugriff
        cache = bcache.load_cache(tmp_path / "cache.json")
        assert set(cache) == {"A/slow.m4a", "A/mid.m4a", "B/broken.m4a"}
        mid = cache["A/mid.m4a"]
        assert mid["ok"] and abs(mid["raw"]["primary"] - 120) < 1.5
        assert mid["sha256"] == sha(library / "A" / "mid.m4a")
        assert mid["engine"] == engine.engine_id() and mid["revision"] == engine.ANALYSIS_REVISION
        assert mid["size"] == (library / "A" / "mid.m4a").stat().st_size
        assert cache["B/broken.m4a"]["ok"] is False and cache["B/broken.m4a"]["error"]
        p = progress(tmp_path)
        assert p["state"] == "finished" and p["total"] == 3 and p["done"] == 3
        assert (p["ok"], p["failed"], p["cached"]) == (2, 1, 0)

    def test_second_run_uses_cache_and_retries_failures(self, library, tmp_path):
        run_script(library, tmp_path, tracks_for(library))
        first = bcache.load_cache(tmp_path / "cache.json")
        run_script(library, tmp_path, tracks_for(library))
        p = progress(tmp_path)
        assert p["cached"] == 2 and p["failed"] == 1 and p["state"] == "finished"
        second = bcache.load_cache(tmp_path / "cache.json")
        assert second["A/mid.m4a"]["analysed_at"] == first["A/mid.m4a"]["analysed_at"]  # nicht neu analysiert

    def test_changed_file_is_reanalysed(self, tmp_path):
        root = tmp_path / "lib"
        click_m4a(root / "x.m4a", 87)
        run_script(root, tmp_path, tracks_for(root))
        old = bcache.load_cache(tmp_path / "cache.json")["x.m4a"]
        click_m4a(root / "x.m4a", 120)  # neuer Inhalt
        run_script(root, tmp_path, tracks_for(root))
        new = bcache.load_cache(tmp_path / "cache.json")["x.m4a"]
        assert new["sha256"] != old["sha256"] and abs(new["raw"]["primary"] - 120) < 1.5
        assert progress(tmp_path)["cached"] == 0

    def test_path_traversal_in_manifest_is_rejected(self, library, tmp_path):
        outside = tmp_path / "outside.m4a"
        click_m4a(outside, 100)
        lib = tmp_path / "lib2"
        lib.mkdir()
        tr = [{"rel": "../outside.m4a", "size": 1, "mtime_ns": 1}]
        r = run_script(lib, tmp_path, tr)
        assert r.returncode == 0
        e = bcache.load_cache(tmp_path / "cache.json")["../outside.m4a"]
        assert e["ok"] is False and "Safety" in e["error"]

    def test_file_changed_while_waiting_is_not_cached_as_current(self, library, tmp_path):
        tr = tracks_for(library)
        for t in tr:
            t["size"] += 1  # Manifest passt nicht mehr zur Datei
        run_script(library, tmp_path, tr)
        e = bcache.load_cache(tmp_path / "cache.json")["A/mid.m4a"]
        assert e["ok"] is False and "veraendert" in e["error"]

    def test_sigterm_stops_cleanly_and_keeps_finished_results(self, tmp_path):
        root = tmp_path / "lib"
        for n in range(14):
            click_m4a(root / f"t{n:02d}.m4a", 100)
        proc = run_script(root, tmp_path, tracks_for(root), workers=1, wait=False)
        deadline = time.time() + 120
        while time.time() < deadline:
            if (tmp_path / "progress.json").exists() and progress(tmp_path).get("done", 0) >= 2:
                break
            time.sleep(0.2)
        proc.send_signal(signal.SIGTERM)
        out, err = proc.communicate(timeout=120)
        assert proc.returncode == 0, err
        p = progress(tmp_path)
        assert p["state"] == "cancelled" and 2 <= p["done"] < 14
        assert len(bcache.load_cache(tmp_path / "cache.json")) == p["done"]  # fertige Ergebnisse bleiben
        assert len(snapshot(root)) == 14  # Library unveraendert

    def test_engine_unavailable_reports_failure(self, tmp_path, monkeypatch):
        monkeypatch.setattr(script.engine, "engine_available", lambda: False)
        manifest = tmp_path / "m.json"
        manifest.write_text(json.dumps({"library_root": str(tmp_path), "tracks": []}))
        code = script.main(["--manifest", str(manifest), "--cache", str(tmp_path / "c.json"),
                            "--progress", str(tmp_path / "p.json")])
        assert code == 2
        assert json.loads((tmp_path / "p.json").read_text())["state"] == "failed"

    def test_bad_manifest_fails_cleanly(self, tmp_path):
        manifest = tmp_path / "m.json"
        manifest.write_text("{kaputt")
        code = script.main(["--manifest", str(manifest), "--cache", str(tmp_path / "c.json"),
                            "--progress", str(tmp_path / "p.json")])
        assert code == 2


class TestAsyncRunner:
    def test_runs_and_reports_progress(self, library, tmp_path, monkeypatch):
        monkeypatch.setattr("config.Config.DATA_DIR", tmp_path)
        seen = []
        tr = [{"id": "i", **t} for t in tracks_for(library)]
        res = asyncio.run(runner.run_analysis(tr, library, workers=2, on_progress=seen.append, poll_seconds=0.2))
        assert res.exit_code == 0 and res.progress["state"] == "finished"
        assert seen and seen[-1]["done"] == 3
        assert not list(tmp_path.glob("bpm_manifest*"))  # Manifest aufgeraeumt

    def test_cancel_terminates_and_keeps_results(self, tmp_path, monkeypatch):
        monkeypatch.setattr("config.Config.DATA_DIR", tmp_path)
        root = tmp_path / "lib"
        for n in range(14):
            click_m4a(root / f"t{n:02d}.m4a", 100)
        tr = [{"id": str(n), **t} for n, t in enumerate(tracks_for(root))]

        async def go():
            ev = asyncio.Event()

            def on_progress(p):
                if p.get("done", 0) >= 2:
                    ev.set()

            return await runner.run_analysis(tr, root, workers=1, on_progress=on_progress,
                                             cancel_event=ev, poll_seconds=0.2)

        res = asyncio.run(go())
        assert res.progress["state"] == "cancelled" and res.progress["done"] < 14
        assert len(bcache.load_cache(tmp_path / "bpm_analysis_cache.json")) == res.progress["done"]
