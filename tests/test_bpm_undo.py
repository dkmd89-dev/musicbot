# -*- coding: utf-8 -*-
"""BPM-Schreibläufe: Vorher/Nachher und Rückgängig, mit echten M4A-Dateien und dem echten Executor."""

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest
from mutagen.mp4 import MP4

import services.library_repair.bpm_service as svc
from services.access_control import AccessLevel
from services.bpm import cache as bcache
from services.bpm import scanner, tag_audit
from services.bpm import service as bsvc
from services.library_repair import bpm_executor as bx
from services.library_repair import bpm_repairs as b
from services.library_repair import bpm_undo as undo
from services.library_repair import doctor_runner
from services.library_repair import run_tracking as rt
from services.library_repair.executor import _audio_essence_md5, _sha256
from services.library_repair.journal import RepairJournal
from tests.test_bpm_apply_service import env, inproc_runner, req, run, tmpo  # noqa: F401
from tests.test_bpm_executor import requires_ffmpeg, tags_without_tmpo
from tests.test_control_center_bpm_api import BASE, ORIGIN, client_factory, wait_job  # noqa: F401
from tests.test_control_center_bpm_api import env as api_env  # noqa: F401

pytestmark = requires_ffmpeg
REPO = Path(__file__).resolve().parent.parent


def scan():
    return scanner.load_scan(bsvc.scan_path())


def detail(repair_id):
    return {t["rel"].split("/")[-1][:-4]: t for t in undo.build_run_detail(repair_id, scan())["tracks"]}


def do_undo(env, repair_id, *names, **kw):
    return asyncio.run(undo.execute_bpm_undo(
        repair_id=repair_id, track_ids=[env.ids[n] for n in names], scan_id=kw.pop("scan_id", env.scan["scan_id"]),
        triggered_by="control_center:1", library_root=env.root, runner=kw.pop("runner", inproc_runner), **kw))


def isolated_cli(data):
    """Echte CLI als Subprozess, aber mit dem Datenverzeichnis des Tests und ohne Navidrome-Scan. Der normale
    Runner würde die echte Konfiguration laden und damit ins echte Journal schreiben."""
    async def runner(snapshot_path, *, library_root, dry_run=False, timeout=None):
        code = ("import sys,runpy;from pathlib import Path;from config import Config;"
                f"Config.DATA_DIR=Path({str(data)!r});"
                f"sys.argv=['library_repair.py','--bpm-only','--bpm-snapshot',{str(snapshot_path)!r},"
                f"'--library',{str(library_root)!r},'--apply','--no-navidrome-scan','--lock-held-by-caller'];"
                "runpy.run_path('scripts/library_repair.py',run_name='__main__')")
        r = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, timeout=120)
        return doctor_runner.DoctorRepairResult(exit_code=r.returncode, stdout_tail=r.stdout, stderr_tail=r.stderr)
    return runner


@pytest.fixture
def written(env):  # noqa: F811
    """Ein Lauf ohne vorherigen Wert (zwei Tracks), einer mit überschriebenem Wert 90 -> 120."""
    env.r1 = run(env, [req(env, "missing", 110), req(env, "missing2", 95)]).repair_id
    env.r2 = run(env, [req(env, "valid", 120, individually_confirmed=True, overwrite_confirmed=True)]).repair_id
    assert tmpo(env, "A/valid.m4a") == [120]
    return env


class TestDetail:
    def test_lists_only_the_tracks_of_the_run(self, written):
        d = detail(written.r1)
        assert set(d) == {"missing", "missing2"}
        assert (d["missing"]["before_bpm"], d["missing"]["before_state"], d["missing"]["after_bpm"]) == (None, "MISSING", 110)
        assert d["missing"]["title"] == "Titel" and d["missing"]["undoable"]
        assert detail(written.r2)["valid"]["before_bpm"] == 90

    def test_reading_changes_nothing(self, written):
        before = {p: p.read_bytes() for p in [*written.data.iterdir(), *written.root.rglob("*.m4a")] if p.is_file()}
        detail(written.r1)
        assert before == {p: p.read_bytes() for p in before}

    def test_unknown_run_and_foreign_runs(self, written):
        with pytest.raises(undo.BpmRunNotFoundError):
            undo.find_run("nope")
        rt.append_run_record({"repair_id": "x", "level": "GENRE", "status": "SUCCESS"})
        with pytest.raises(undo.BpmRunNotFoundError):
            undo.find_run("x")

    def test_broken_journal_lines_are_skipped(self, written):
        with open(rt.journal_path(), "a", encoding="utf-8") as fh:
            fh.write("kaputt\n[]\n")
        assert len(detail(written.r1)) == 2

    def test_invalid_former_value_is_not_undoable(self, env):  # noqa: F811
        rid = run(env, [req(env, "invalid", 100)]).repair_id
        assert "ungültig" in detail(rid)["invalid"]["undo_blocker"]


class TestUndo:
    def test_removes_the_tag_and_keeps_everything_else(self, written):
        f = written.root / "A/missing.m4a"
        # Eine spätere Änderung an einem anderen Tag darf nicht verloren gehen.
        a = MP4(f)
        a["\xa9nam"] = ["Neuer Titel"]
        a.save()
        scanner.save_scan(bsvc.scan_path(), scanner.refresh_tracks(scan(), written.root, ["A/missing.m4a"]))
        tags, audio = tags_without_tmpo(f), _audio_essence_md5(f)
        res = do_undo(written, written.r1, "missing")
        assert res.status == "SUCCESS" and res.success == 1 and tmpo(written, "A/missing.m4a") is None
        assert tags_without_tmpo(f) == tags and _audio_essence_md5(f) == audio
        assert MP4(f)["\xa9nam"] == ["Neuer Titel"] and tmpo(written, "A/missing2.m4a") == [95]

    def test_restores_the_overwritten_value(self, written):
        assert do_undo(written, written.r2, "valid").success == 1
        assert tmpo(written, "A/valid.m4a") == [90]

    def test_run_record_journal_scan_and_cache_follow(self, written):
        res = do_undo(written, written.r1, "missing", "missing2")
        rec = rt.load_runs_index()["runs"][-1]
        assert rec["repair_id"] == res.repair_id and rec["undo_of"] == written.r1 and rec["level"] == "BPM"
        entry = json.loads(rt.journal_path().read_text().splitlines()[-1])
        assert entry["after"]["decision"]["source"] == "undo" and entry["after"]["decision"]["undo_of"] == written.r1
        assert entry["backup_path"] and entry["before"] == {"bpm": 95, "state": "VALID"}
        track = next(t for t in scan()["tracks"] if t["rel"] == "A/missing.m4a")
        assert track["existing_state"] == b.EXISTING_MISSING
        # Die Analyse gilt weiter: der Track ist wieder zur Freigabe bereit.
        row = bsvc.build_row(track, bcache.load_cache(bsvc.cache_path())["A/missing.m4a"], written.root)
        assert row["cache_state"] == "CURRENT" and row["bulk_eligible"]
        assert tag_audit.load_journal_index()["A/missing.m4a"]["source"] == "undo"
        assert not rt.is_repair_running() and not list(written.data.glob("bpm_apply_snapshot*"))

    def test_second_undo_and_undo_of_undo_are_refused(self, written):
        rid = do_undo(written, written.r1, "missing").repair_id
        assert detail(written.r1)["missing"]["undo_blocker"] == "Bereits rückgängig gemacht"
        assert detail(written.r1)["missing2"]["undoable"]
        assert "selbst" in detail(rid)["missing"]["undo_blocker"]
        res = do_undo(written, written.r1, "missing")
        assert res.success == 0 and res.rejected[0]["reason"] == "Bereits rückgängig gemacht"

    def test_same_value_written_again_blocks_the_older_run(self, written):
        do_undo(written, written.r1, "missing")
        run(written, [req(written, "missing", 110)])
        assert detail(written.r1)["missing"]["undo_blocker"] == "Später erneut geschrieben"

    def test_other_value_in_the_file_is_never_touched(self, written):
        f = written.root / "A/missing.m4a"
        a = MP4(f)
        a["tmpo"] = [77]
        a.save()
        res = do_undo(written, written.r1, "missing")
        assert res.success == 0 and "neu scannen" in res.rejected[0]["reason"] and tmpo(written, "A/missing.m4a") == [77]
        scanner.save_scan(bsvc.scan_path(), scanner.refresh_tracks(scan(), written.root, ["A/missing.m4a"]))
        assert detail(written.r1)["missing"]["undo_blocker"] == "Der Tag wurde inzwischen anders gesetzt"

    def test_foreign_track_and_missing_file(self, written):
        assert "gehört nicht" in do_undo(written, written.r1, "valid").rejected[0]["reason"]
        (written.root / "A/missing.m4a").unlink()
        assert "nicht mehr vorhanden" in do_undo(written, written.r1, "missing").rejected[0]["reason"]

    def test_wrong_scan_lock_and_bad_requests(self, written):
        with pytest.raises(svc.BpmScanChangedError):
            do_undo(written, written.r1, "missing", scan_id="alt")
        assert not rt.is_repair_running()
        rt.acquire_repair_lock()
        try:
            with pytest.raises(rt.RepairAlreadyRunningError):
                do_undo(written, written.r1, "missing")
        finally:
            rt.release_repair_lock()
        for ids in ([], ["a", "a"], [str(i) for i in range(501)]):
            with pytest.raises(svc.BpmApplyError):
                undo.validate_undo(ids)

    def test_real_cli_subprocess(self, written):
        res = do_undo(written, written.r2, "valid", runner=isolated_cli(written.data))
        assert res.status == "SUCCESS", res.stderr_tail
        assert detail(written.r2)["valid"]["undo_blocker"] == "Bereits rückgängig gemacht"
        assert tmpo(written, "A/valid.m4a") == [90]


class TestExecutorGuards:
    def write(self, env, tmp_path, **kw):  # noqa: F811
        f = env.root / "A/valid.m4a"
        item = bx.BpmWriteItem(**{"rel": "A/valid.m4a", "analysis_sha256": _sha256(f), "issue_code": b.CODE_MISSING,
                                  "expected_existing": {"state": "VALID", "value": 90}, "new_bpm": None, "overwrite_confirmed": True, **kw})
        return bx.apply_bpm_write([item], env.root, RepairJournal(tmp_path / "j.jsonl"), dry_run=False, backup_dir=tmp_path / "bak")[0]

    def test_removal_needs_the_undo_mark(self, env, tmp_path):  # noqa: F811
        assert self.write(env, tmp_path).status == "SKIPPED" and tmpo(env, "A/valid.m4a") == [90]
        assert self.write(env, tmp_path, undo=True).status == "SUCCESS" and tmpo(env, "A/valid.m4a") is None

    def test_changed_value_or_file_is_refused(self, env, tmp_path):  # noqa: F811
        assert self.write(env, tmp_path, undo=True, expected_existing={"state": "VALID", "value": 91}).status == "FAILED"
        assert self.write(env, tmp_path, undo=True, analysis_sha256="0" * 64).status == "FAILED"
        assert self.write(env, tmp_path, undo=True, overwrite_confirmed=False).status == "SKIPPED"
        assert tmpo(env, "A/valid.m4a") == [90]

    def test_failure_after_replace_rolls_back(self, env, tmp_path, monkeypatch):  # noqa: F811
        f = env.root / "A/valid.m4a"
        before, real, calls = f.read_bytes(), bx.read_existing_bpm, []

        def second_call_lies(path):
            calls.append(path)
            return real(path) if len(calls) == 1 else b.ExistingBpm("VALID", 1)

        monkeypatch.setattr(bx, "read_existing_bpm", second_call_lies)
        assert self.write(env, tmp_path, undo=True).status == "FAILED" and f.read_bytes() == before


class TestApi:
    @pytest.mark.asyncio
    async def test_write_view_undo(self, api_env, client_factory):  # noqa: F811
        c = client_factory()
        await wait_job(c, (await c.post(f"{BASE}/scan", headers=ORIGIN)).json()["job_id"])
        from tests.test_bpm_apply_service import cache_entry

        rel = "A/missing.m4a"
        bcache.save_cache(bsvc.cache_path(), {rel: cache_entry(rel, api_env.root / rel, 110.0)})
        pv = (await c.get(f"{BASE}/preview")).json()
        tid = next(r["track_id"] for r in pv["rows"] if r["rel"] == rel)
        job = await c.post(f"{BASE}/apply", headers=ORIGIN, json={
            "scan_id": pv["scan_id"], "confirmed": True, "items": [{"track_id": tid, "new_bpm": 110}]})
        rid = (await wait_job(c, job.json()["job_id"]))["result"]["repair_id"]
        d = (await c.get(f"{BASE}/history/{rid}")).json()
        assert d["tracks"][0]["undoable"] and d["tracks"][0]["after_bpm"] == 110 and "entry" not in d["tracks"][0]

        url, body = f"{BASE}/history/{rid}/undo", {"scan_id": d["scan_id"], "track_ids": [tid], "confirmed": True}
        for change, status, code in (({"confirmed": False}, 422, "CONFIRMATION_REQUIRED"), ({"track_ids": []}, 422, "BPM_APPLY_INVALID"),
                                     ({"scan_id": "alt"}, 409, "BPM_SCAN_CHANGED")):
            r = await c.post(url, headers=ORIGIN, json={**body, **change})
            assert r.status_code == status and code in r.text
        assert (await c.post(url, json=body, headers={"Origin": "http://evil"})).status_code == 403
        rt.acquire_repair_lock()
        try:
            assert (await c.post(url, headers=ORIGIN, json=body)).status_code == 409
        finally:
            rt.release_repair_lock()
        assert MP4(api_env.root / rel).tags["tmpo"] == [110]

        done = await wait_job(c, (await c.post(url, headers=ORIGIN, json=body)).json()["job_id"])
        assert done["status"] == "SUCCEEDED" and done["result"]["success"] == 1
        assert "tmpo" not in MP4(api_env.root / rel).tags
        assert (await c.get(f"{BASE}/history")).json()["runs"][0]["undo_of"] == rid

    @pytest.mark.asyncio
    async def test_unknown_run_and_role(self, api_env, client_factory):  # noqa: F811
        c = client_factory()
        body = {"scan_id": "s", "track_ids": ["x"], "confirmed": True}
        assert (await c.get(f"{BASE}/history/nope")).status_code == 404
        assert (await c.post(f"{BASE}/history/nope/undo", headers=ORIGIN, json=body)).status_code == 404
        low = client_factory(AccessLevel.USER)
        assert (await low.get(f"{BASE}/history/nope")).status_code == 403
        assert (await low.post(f"{BASE}/history/nope/undo", headers=ORIGIN, json=body)).status_code == 403
