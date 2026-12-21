# tests/test_bpm_apply_service.py
# -*- coding: utf-8 -*-
"""Apply-Orchestrierung: serverseitige Validierung jeder Freigabe, Lock,
Snapshot, Journal-Fenster, Run-Record. Der Schreib-Subprozess ist hier durch
einen In-Process-Runner ersetzt, der DENSELBEN Executor mit echten M4A-Dateien
aufruft; ein Test laeuft zusaetzlich ueber die echte CLI."""

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest
from mutagen.mp4 import MP4

import services.library_repair.bpm_service as svc
from config import Config
from services.bpm import cache as bcache
from services.bpm import engine, scanner
from services.bpm import service as bsvc
from services.library_repair import bpm_executor as bx
from services.library_repair import bpm_repairs as b
from services.library_repair import run_tracking as rt
from services.library_repair.doctor_runner import DoctorRepairResult
from services.library_repair.journal import RepairJournal
from tests.test_bpm_executor import make_m4a, requires_ffmpeg
from tests.test_bpm_executor import _sha256

pytestmark = requires_ffmpeg
REPO = Path(__file__).resolve().parent.parent


def cache_entry(rel, path: Path, primary, conf=3.0, secondary=None, cv=0.01):
    st = path.stat()
    return {"rel": rel, "size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": _sha256(path),
            "engine": engine.engine_id(), "revision": engine.ANALYSIS_REVISION,
            "analysed_at": "2026-01-01T00:00:00+00:00", "ok": True, "error": None,
            "raw": {"primary": primary, "confidence": conf, "secondary": primary if secondary is None else secondary,
                    "beat_cv": cv, "duration": 120.0},
            "segment_quality": {
                "revision": engine.SEGMENT_ANALYSIS_REVISION,
                "status": "STABLE",
            }}


@pytest.fixture
def env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(Config, "DATA_DIR", data)
    root = tmp_path / "library"
    make_m4a(root / "A" / "missing.m4a")
    make_m4a(root / "A" / "invalid.m4a", tmpo=[0])
    make_m4a(root / "A" / "valid.m4a", tmpo=[90])
    make_m4a(root / "A" / "ambiguous.m4a")
    make_m4a(root / "A" / "missing2.m4a")
    scan = scanner.scan_library(root)
    scanner.save_scan(bsvc.scan_path(), scan)
    ids = {t["rel"].split("/")[-1][:-4]: t["id"] for t in scan["tracks"]}
    cache = {
        "A/missing.m4a": cache_entry("A/missing.m4a", root / "A/missing.m4a", 110.0),
        "A/missing2.m4a": cache_entry("A/missing2.m4a", root / "A/missing2.m4a", 95.2),
        "A/invalid.m4a": cache_entry("A/invalid.m4a", root / "A/invalid.m4a", 100.0),
        "A/valid.m4a": cache_entry("A/valid.m4a", root / "A/valid.m4a", 120.0),
        "A/ambiguous.m4a": cache_entry("A/ambiguous.m4a", root / "A/ambiguous.m4a", 161.9, conf=0.9, secondary=80.1),
    }
    bcache.save_cache(bsvc.cache_path(), cache)

    class Env:
        pass

    e = Env()
    e.root, e.scan, e.ids, e.data = root, scan, ids, data
    return e


async def inproc_runner(snapshot_path, *, library_root, dry_run=False, timeout=None):
    """Ersetzt nur den Subprozess; der Executor ist der echte."""
    snap = json.loads(Path(snapshot_path).read_text())
    items = [bx.BpmWriteItem(**i) for i in snap["items"]]
    j = RepairJournal(rt.journal_path())
    outs = bx.apply_bpm_write(items, Path(library_root), j, dry_run=dry_run,
                              backup_dir=Path(library_root).parent / "bak")
    return DoctorRepairResult(exit_code=1 if any(o.status == "FAILED" for o in outs) else 0)


def req(env, name, bpm_value, **kw):
    return svc.ApplyItem(track_id=env.ids[name], new_bpm=bpm_value, **kw)


def run(env, items, **kw):
    return asyncio.run(svc.execute_bpm_apply(
        scan_id=env.scan["scan_id"], items=items, triggered_by="control_center:1",
        library_root=env.root, runner=inproc_runner, **kw))


def tmpo(env, rel):
    return (MP4(env.root / rel).tags or {}).get("tmpo")


class TestBulkApply:
    def test_sure_items_are_written(self, env):
        res = run(env, [req(env, "missing", 110), req(env, "invalid", 100), req(env, "missing2", 95)])
        assert res.status == "SUCCESS" and res.success == 3 and not res.rejected
        assert tmpo(env, "A/missing.m4a") == [110] and tmpo(env, "A/invalid.m4a") == [100]
        assert tmpo(env, "A/missing2.m4a") == [95]   # 95.2 gerundet

    def test_journal_has_user_decision_and_run_record(self, env):
        res = run(env, [req(env, "missing", 110)])
        entries = [json.loads(x) for x in rt.journal_path().read_text().splitlines()]
        d = entries[-1]["after"]["decision"]
        assert d["user"] == "control_center:1" and d["scan_id"] == env.scan["scan_id"]
        assert d["analysis"]["status"] == "OK" and d["analysis"]["confidence"] == 3.0
        assert d["existing_bpm"] is None and d["new_bpm"] == 110
        rec = rt.load_runs_index()["runs"][-1]
        assert rec["level"] == "BPM" and rec["status"] == "SUCCESS" and rec["repair_id"] == res.repair_id
        assert rec["issue_codes"] == [b.CODE_MISSING]

    def test_lock_is_released_and_snapshot_removed(self, env):
        run(env, [req(env, "missing", 110)])
        assert not rt.is_repair_running()
        assert not list(env.data.glob("bpm_apply_snapshot*"))

    def test_scan_record_is_refreshed_after_write(self, env):
        run(env, [req(env, "missing", 110)])
        t = {x["rel"]: x for x in scanner.load_scan(bsvc.scan_path())["tracks"]}["A/missing.m4a"]
        assert (t["existing_state"], t["existing_bpm"]) == (b.EXISTING_VALID, 110)
        assert t["size"] == (env.root / "A/missing.m4a").stat().st_size


class TestRejections:
    def test_wrong_value_for_sure_item_is_rejected_not_written(self, env):
        res = run(env, [req(env, "missing", 220)])
        assert res.success == 0 and len(res.rejected) == 1
        assert tmpo(env, "A/missing.m4a") is None

    def test_uncertain_item_needs_individual_confirmation(self, env):
        res = run(env, [req(env, "ambiguous", 162)])
        assert res.rejected and "Einzelbest" in res.rejected[0]["reason"]
        assert tmpo(env, "A/ambiguous.m4a") is None

    def test_uncertain_item_with_confirmation_only_with_offered_candidate(self, env):
        bad = run(env, [req(env, "ambiguous", 121, individually_confirmed=True)])
        assert bad.rejected and tmpo(env, "A/ambiguous.m4a") is None
        ok = run(env, [req(env, "ambiguous", 81 - 1, individually_confirmed=True)])  # 80 ist Kandidat
        assert ok.success == 1 and tmpo(env, "A/ambiguous.m4a") == [80]

    def test_disagreement_requires_both_flags(self, env):
        for kw in ({}, {"individually_confirmed": True}, {"overwrite_confirmed": True}):
            res = run(env, [req(env, "valid", 120, **kw)])
            assert res.rejected and tmpo(env, "A/valid.m4a") == [90]

    def test_disagreement_overwrite_with_explicit_single_confirmation(self, env):
        res = run(env, [req(env, "valid", 120, individually_confirmed=True, overwrite_confirmed=True)])
        assert res.success == 1 and tmpo(env, "A/valid.m4a") == [120]
        e = json.loads(rt.journal_path().read_text().splitlines()[-1])
        assert e["before"]["bpm"] == 90 and e["after"]["bpm"] == 120
        assert e["after"]["decision"]["overwrite_confirmed"] is True

    def test_overwrite_is_never_part_of_a_multi_item_request(self, env):
        with pytest.raises(svc.BpmApplyError):
            run(env, [req(env, "valid", 120, individually_confirmed=True, overwrite_confirmed=True),
                      req(env, "missing", 110)])
        assert tmpo(env, "A/valid.m4a") == [90] and tmpo(env, "A/missing.m4a") is None

    def test_valid_track_with_consistent_analysis_has_nothing_to_write(self, env):
        cache = bcache.load_cache(bsvc.cache_path())
        cache["A/valid.m4a"] = cache_entry("A/valid.m4a", env.root / "A/valid.m4a", 90.4)
        bcache.save_cache(bsvc.cache_path(), cache)
        res = run(env, [req(env, "valid", 90, individually_confirmed=True, overwrite_confirmed=True)])
        assert res.rejected and tmpo(env, "A/valid.m4a") == [90]

    def test_unknown_track_and_duplicates_and_empty(self, env):
        with pytest.raises(svc.BpmApplyError):
            run(env, [])
        with pytest.raises(svc.BpmApplyError):
            run(env, [req(env, "missing", 110), req(env, "missing", 110)])
        res = run(env, [svc.ApplyItem(track_id="doesnotexist", new_bpm=100)])
        assert res.rejected and res.success == 0

    @pytest.mark.parametrize("bad", [0, -4, 12.5, "110", None, True, 10**9])
    def test_value_types_are_validated(self, env, bad):
        with pytest.raises(svc.BpmApplyError):
            run(env, [svc.ApplyItem(track_id=env.ids["missing"], new_bpm=bad)])

    def test_too_many_items(self, env):
        items = [svc.ApplyItem(track_id=f"t{i}", new_bpm=100) for i in range(svc.MAX_ITEMS + 1)]
        with pytest.raises(svc.BpmApplyError):
            run(env, items)

    def test_stale_cache_is_rejected(self, env):
        make_m4a(env.root / "A/missing.m4a")  # Datei neu geschrieben -> mtime/size anders
        res = run(env, [req(env, "missing", 110)])
        assert res.rejected and "seit dem scan" in res.rejected[0]["reason"].lower()

    def test_scan_mismatch_is_reported(self, env):
        with pytest.raises(svc.BpmScanChangedError):
            asyncio.run(svc.execute_bpm_apply(scan_id="other", items=[req(env, "missing", 110)],
                                              triggered_by="x", library_root=env.root, runner=inproc_runner))

    def test_no_scan_at_all(self, env):
        bsvc.scan_path().unlink()
        with pytest.raises(svc.BpmScanChangedError):
            run(env, [req(env, "missing", 110)])


class TestToctouAndLock:
    def test_file_modified_after_analysis_is_not_written(self, env):
        # Gleiche Groesse und mtime, anderer Inhalt: nur der Hash faengt das ab.
        cache = bcache.load_cache(bsvc.cache_path())
        cache["A/missing.m4a"]["sha256"] = "0" * 64
        bcache.save_cache(bsvc.cache_path(), cache)
        res = run(env, [req(env, "missing", 110)])
        assert res.rejected and "veraltet" in res.rejected[0]["reason"].lower()
        assert tmpo(env, "A/missing.m4a") is None

    def test_concurrent_repair_raises_and_writes_nothing(self, env):
        rt.acquire_repair_lock()
        try:
            with pytest.raises(rt.RepairAlreadyRunningError):
                run(env, [req(env, "missing", 110)])
        finally:
            rt.release_repair_lock()
        assert tmpo(env, "A/missing.m4a") is None

    def test_lock_released_after_runner_crash(self, env):
        async def boom(*a, **k):
            raise RuntimeError("kaputt")

        with pytest.raises(RuntimeError):
            asyncio.run(svc.execute_bpm_apply(scan_id=env.scan["scan_id"], items=[req(env, "missing", 110)],
                                              triggered_by="x", library_root=env.root, runner=boom))
        assert not rt.is_repair_running() and not list(env.data.glob("bpm_apply_snapshot*"))

    def test_interrupted_run_leaves_a_trace_of_completed_writes(self, env):
        """Runner bricht nach der ersten Datei ab (z. B. Prozess getoetet): die
        bereits geschriebene Datei steht im Journal, die zweite ist unberuehrt."""
        async def dying(snapshot_path, *, library_root, dry_run=False, timeout=None):
            snap = json.loads(Path(snapshot_path).read_text())
            first = [bx.BpmWriteItem(**snap["items"][0])]
            bx.apply_bpm_write(first, Path(library_root), RepairJournal(rt.journal_path()),
                               dry_run=False, backup_dir=Path(library_root).parent / "bak")
            return DoctorRepairResult(exit_code=None, error_message="Prozess beendet")

        res = asyncio.run(svc.execute_bpm_apply(
            scan_id=env.scan["scan_id"], items=[req(env, "missing", 110), req(env, "missing2", 95)],
            triggered_by="x", library_root=env.root, runner=dying))
        assert res.status in ("FAILED", "UNRESOLVED") and res.error_message
        assert res.success == 1 and len(res.changed_files) == 1
        written = [n for n in ("A/missing.m4a", "A/missing2.m4a") if tmpo(env, n)]
        assert len(written) == 1


class TestDryRun:
    def test_dry_run_changes_nothing(self, env):
        before = _sha256(env.root / "A/missing.m4a")
        res = run(env, [req(env, "missing", 110)], dry_run=True)
        assert _sha256(env.root / "A/missing.m4a") == before
        assert res.status != "SUCCESS" or res.success == 0


class TestRealCli:
    def test_cli_bpm_only_end_to_end(self, env):
        """Echte CLI als Subprozess gegen die temporaere Library."""
        item = {"rel": "A/missing.m4a", "analysis_sha256": _sha256(env.root / "A/missing.m4a"),
                "expected_existing": {"state": b.EXISTING_MISSING, "value": None}, "new_bpm": 111,
                "issue_code": b.CODE_MISSING, "overwrite_confirmed": False, "decision": {"user": "cli-test"}}
        snap = env.data / "snap.json"
        snap.write_text(json.dumps({"items": [item]}))
        code = ("import sys,runpy;"
                "from config import Config;from pathlib import Path;"
                f"Config.DATA_DIR=Path({str(env.data)!r});"
                f"sys.argv=['library_repair.py','--bpm-only','--bpm-snapshot',{str(snap)!r},"
                f"'--library',{str(env.root)!r},'--apply','--no-navidrome-scan','--lock-held-by-caller'];"
                "runpy.run_path('scripts/library_repair.py',run_name='__main__')")
        r = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stdout + r.stderr
        assert tmpo(env, "A/missing.m4a") == [111]
        last = json.loads((env.data / "library_repair_journal.jsonl").read_text().splitlines()[-1])
        assert last["status"] == "SUCCESS" and last["after"]["decision"]["user"] == "cli-test"

    @pytest.mark.parametrize("extra", [[], ["--bpm-snapshot", "x.json"], ["--bpm-snapshot", "x.json", "--level", "COVER", "--apply"],
                                       ["--bpm-snapshot", "x.json", "--artist", "A", "--apply"]])
    def test_cli_rejects_incomplete_or_mixed_arguments(self, env, extra):
        r = subprocess.run([sys.executable, "scripts/library_repair.py", "--bpm-only", *extra],
                           cwd=REPO, capture_output=True, text=True, timeout=60)
        assert r.returncode == 2
