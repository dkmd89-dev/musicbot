# -*- coding: utf-8 -*-
"""Korrekturen nach dem Patch-Review:
1. Cache-Validierung ueber SHA-256 (Schnellcheck reicht nicht)
2. TOCTOU-Schutz im Executor (Vorpruefung, Backup, Austausch)
3. doppelte Bestaetigung beim Ueberschreiben (UI) und Sammelfreigabe-Schutz"""

import importlib.util
import os
import re
import shutil
import sys
from pathlib import Path

import pytest
from mutagen.mp4 import MP4

import services.library_repair.bpm_executor as bx
from services.bpm import cache as bcache
from services.bpm import engine
from services.bpm import scanner
from services.bpm import service as bsvc
from services.library_repair import bpm_repairs as b
from services.library_repair.executor import _sha256
from services.library_repair.journal import RepairJournal
from tests.test_bpm_executor import item, journal_lines, lib, make_m4a, requires_ffmpeg  # noqa: F401

REPO = Path(__file__).resolve().parent.parent
JS = (REPO / "control_center" / "static" / "pages" / "bpm_analyzer.js").read_text(encoding="utf-8")

_spec = importlib.util.spec_from_file_location("bpm_analyze_script_fix", REPO / "scripts" / "bpm_analyze.py")
script = importlib.util.module_from_spec(_spec)
sys.modules["bpm_analyze_script_fix"] = script
_spec.loader.exec_module(script)


# ── 1. Cache / SHA-256 ────────────────────────────────────────────────

def entry(**kw):
    base = dict(rel="A/x.m4a", size=10, mtime_ns=5, sha256="ab" * 32, engine="e-1", revision=1, ok=True,
                raw={"primary": 120.0, "confidence": 3.0, "secondary": 120.0, "beat_cv": 0.01}, error=None)
    base.update(kw)
    return base


class TestCacheHash:
    ident = dict(size=10, mtime_ns=5, engine_id="e-1", revision=1)

    def test_successful_entry_without_hash_is_never_current(self):
        assert not bcache.entry_is_current(entry(sha256=None), **self.ident)
        assert not bcache.entry_is_current(entry(sha256=""), **self.ident)

    def test_failed_entry_needs_no_hash(self):
        assert bcache.entry_is_current(entry(ok=False, sha256=None, raw=None), **self.ident)

    def test_sha_parameter_is_compared(self):
        assert bcache.entry_is_current(entry(), sha256="ab" * 32, **self.ident)
        assert not bcache.entry_is_current(entry(), sha256="cd" * 32, **self.ident)

    def test_hash_match_rejects_missing_expected_hash(self, tmp_path):
        f = tmp_path / "x"
        f.write_bytes(b"1")
        assert not bcache.entry_hash_matches(entry(sha256=None), f)


@requires_ffmpeg
class TestStaleDetectionByContent:
    """Gleiche Groesse UND gleiche mtime, anderer Inhalt: nur der Hash erkennt es."""

    def make(self, tmp_path):
        root = tmp_path / "lib"
        f = root / "A" / "x.m4a"
        make_m4a(f)
        st = f.stat()
        track = {"id": "t1", "rel": "A/x.m4a", "size": st.st_size, "mtime_ns": st.st_mtime_ns,
                 "existing_state": b.EXISTING_MISSING, "existing_bpm": None}
        e = entry(size=st.st_size, mtime_ns=st.st_mtime_ns, sha256=_sha256(f),
                  engine=engine.engine_id(), revision=engine.ANALYSIS_REVISION)
        return root, f, track, e

    def tamper_same_size_and_mtime(self, f):
        st = f.stat()
        data = bytearray(f.read_bytes())
        data[-1] ^= 0xFF
        f.write_bytes(bytes(data))
        os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
        assert f.stat().st_size == st.st_size and f.stat().st_mtime_ns == st.st_mtime_ns

    def test_quick_check_alone_is_fooled_hash_check_is_not(self, tmp_path):
        root, f, track, e = self.make(tmp_path)
        assert bsvc.build_row(track, e, root)["cache_state"] == bsvc.CACHE_CURRENT
        self.tamper_same_size_and_mtime(f)
        assert bsvc.build_row(track, e)["cache_state"] == bsvc.CACHE_CURRENT  # Schnellcheck
        row = bsvc.build_row(track, e, root)
        assert row["cache_state"] == bsvc.CACHE_STALE
        assert row["analysis"] is None and row["proposed_bpm"] is None and not row["bulk_eligible"]

    def test_analysis_result_is_discarded_when_content_changes_during_analysis(self, tmp_path, monkeypatch):
        root, f, track, _ = self.make(tmp_path)

        def fake_analyze(path):
            self.tamper_same_size_and_mtime(Path(path))
            return engine.RawAnalysis(120.0, 3.0, 120.0, 0.01, 2.0)

        monkeypatch.setattr(script.engine, "analyze_file", fake_analyze)
        out = script._analyze_task(str(root), track)
        assert out["ok"] is False and "waehrend der Analyse" in out["error"] and out["sha256"] is None

    def test_cached_hit_is_reanalysed_when_content_differs(self, tmp_path):
        root, f, track, e = self.make(tmp_path)
        args = type("A", (), {"cache": str(tmp_path / "c.json"), "progress": str(tmp_path / "p.json")})()
        bcache.save_cache(Path(args.cache), {"A/x.m4a": e})
        t = {"rel": "A/x.m4a", "size": track["size"], "mtime_ns": track["mtime_ns"]}
        assert script._Run(args, [t], root).state["cached"] == 1
        self.tamper_same_size_and_mtime(f)
        run = script._Run(args, [t], root)
        assert run.state["cached"] == 0 and len(run.pending_tracks) == 1


# ── 2. Executor / TOCTOU ──────────────────────────────────────────────

@requires_ffmpeg
class TestExecutorToctou:
    def run(self, lib, tmp_path, f, it=None):
        jp = tmp_path / "j.jsonl"
        out = bx.apply_bpm_write([it or item(f, lib)], lib, RepairJournal(jp), dry_run=False,
                                 backup_dir=tmp_path / "bak")
        return out[0], jp

    def assert_untouched(self, f, original, tmp_path):
        assert f.read_bytes() == original and "tmpo" not in MP4(f).tags
        assert not list(f.parent.glob(".*repairtmp*"))
        assert not list((tmp_path / "bak").rglob("*.bak"))  # Backup aufgeraeumt

    def test_sha_before_is_checked_against_analysis_sha_in_do_write(self, lib, tmp_path):
        f = lib / "A" / "x.m4a"
        make_m4a(f)
        original = f.read_bytes()
        it = item(f, lib, sha="0" * 64)
        oc = bx.ExecOutcome(file=it.rel, issue_code=it.issue_code, action=bx.ACTION, status="SKIPPED")
        bx._do_write(f, it, tmp_path / "bak", oc)  # direkter Aufruf: umgeht _check_one
        assert oc.status == "FAILED" and "SHA-256" in oc.reason
        assert f.read_bytes() == original
        assert not (tmp_path / "bak").exists() or not list((tmp_path / "bak").rglob("*.bak"))

    def test_corrupt_backup_aborts_before_any_change(self, lib, tmp_path, monkeypatch):
        f = lib / "A" / "x.m4a"
        make_m4a(f)
        original = f.read_bytes()
        real_copy = shutil.copy2

        def bad_copy(src, dst, *a, **k):
            real_copy(src, dst, *a, **k)
            data = bytearray(Path(dst).read_bytes())
            data[-1] ^= 0xFF
            Path(dst).write_bytes(bytes(data))

        monkeypatch.setattr(bx.shutil, "copy2", bad_copy)
        oc, jp = self.run(lib, tmp_path, f)
        assert oc.status == "FAILED" and "Backup" in oc.reason
        self.assert_untouched(f, original, tmp_path)
        assert journal_lines(jp)[0]["status"] == "FAILED"

    def test_change_between_backup_and_swap_aborts_and_keeps_foreign_change(self, lib, tmp_path, monkeypatch):
        f = lib / "A" / "x.m4a"
        make_m4a(f)
        real = bx._write_tmpo_copy

        def racing(path, value):
            tmp = real(path, value)
            a = MP4(path)  # fremder Schreibzugriff nach Backup und Kopie
            a["\xa9nam"] = ["Von jemand anderem"]
            a.save()
            return tmp

        monkeypatch.setattr(bx, "_write_tmpo_copy", racing)
        oc, _ = self.run(lib, tmp_path, f)
        assert oc.status == "FAILED" and "vor dem Austausch" in oc.reason
        a = MP4(f)
        assert a["\xa9nam"] == ["Von jemand anderem"] and "tmpo" not in a  # nichts ueberschrieben
        assert not list(f.parent.glob(".*repairtmp*"))
        assert not list((tmp_path / "bak").rglob("*.bak"))

    def test_change_between_precheck_and_backup_aborts(self, lib, tmp_path, monkeypatch):
        f = lib / "A" / "x.m4a"
        make_m4a(f)
        real = bx._check_one

        def check_then_change(path, root, it, oc):
            r = real(path, root, it, oc)
            a = MP4(path)
            a["\xa9nam"] = ["Nach der Vorpruefung"]
            a.save()
            return r

        monkeypatch.setattr(bx, "_check_one", check_then_change)
        oc, _ = self.run(lib, tmp_path, f)
        assert oc.status == "FAILED" and "SHA-256" in oc.reason
        assert MP4(f)["\xa9nam"] == ["Nach der Vorpruefung"] and "tmpo" not in MP4(f)
        assert not list((tmp_path / "bak").rglob("*.bak"))

    def test_happy_path_still_writes_and_keeps_backup(self, lib, tmp_path):
        f = lib / "A" / "x.m4a"
        make_m4a(f)
        oc, _ = self.run(lib, tmp_path, f)
        assert oc.status == "SUCCESS" and MP4(f).tags["tmpo"] == [128]
        assert Path(oc.backup_path).exists()


# ── 3. Doppelte Bestaetigung (UI) ─────────────────────────────────────

class TestOverwriteDoubleConfirmation:
    def body(self):
        return JS[JS.index("async function _bpmConfirmApply()"):]

    def test_second_confirmation_dialog_precedes_the_apply_request(self):
        body = self.body()
        assert body.index("ccConfirm(") < body.index('"POST", `${_BPM_API}/apply`')
        assert "p.kind === \"overwrite\"" in body.split("ccConfirm(")[0]
        assert "if (!sure" in body

    def test_first_confirmation_is_a_checkbox_in_the_panel(self):
        assert "bpm-apply-check" in JS
        assert 'btn.disabled = kind !== "bulk"' in JS  # overwrite/review startet erst nach Haken

    def test_cancelling_the_second_dialog_sends_nothing(self):
        body = self.body()
        assert re.search(r"if \(!sure[^)]*\) return;", body)

    def test_bulk_path_never_overwrites_valid_values(self):
        body = self.body()
        assert 'p.kind === "bulk" && p.entries.some(({ row }) => row.existing_state === "VALID")' in body
        assert "overwrite_confirmed: p.kind === \"overwrite\"" in body
        # Sammelauswahl kommt nur aus bulk_eligible-Zeilen
        assert "ready: rows.filter((r) => r.bulk_eligible)" in JS
        # genau ein Eintrag je Ueberschreiben
        assert '_bpmOpenApply("overwrite", [{ row, bpm: row.proposed_bpm }])' in JS


# ── Cache nach eigenem Schreiben ─────────────────────────────────────────

from tests.test_bpm_apply_service import env, req, run  # noqa: E402,F401


class TestCacheRefreshAfterApply:
    def test_written_track_stays_current_with_new_hash(self, env):
        before = bcache.load_cache(bsvc.cache_path())["A/missing.m4a"]
        res = run(env, [req(env, "missing", 110)])
        assert res.success == 1
        path = env.root / "A/missing.m4a"
        after = bcache.load_cache(bsvc.cache_path())["A/missing.m4a"]
        st = path.stat()
        assert after["sha256"] == _sha256(path) != before["sha256"]
        assert (after["size"], after["mtime_ns"]) == (st.st_size, st.st_mtime_ns)
        assert after["raw"] == before["raw"]          # Analyse selbst unveraendert
        track = next(t for t in scanner.load_scan(bsvc.scan_path())["tracks"] if t["rel"] == "A/missing.m4a")
        assert bsvc.build_row(track, after, env.root)["cache_state"] == bsvc.CACHE_CURRENT

    def test_unwritten_and_rejected_entries_stay_untouched(self, env):
        before = bcache.load_cache(bsvc.cache_path())
        run(env, [req(env, "missing", 110), req(env, "ambiguous", 162)])   # ambiguous: nicht bestaetigt
        after = bcache.load_cache(bsvc.cache_path())
        for rel in ("A/missing2.m4a", "A/ambiguous.m4a", "A/valid.m4a", "A/invalid.m4a"):
            assert after[rel] == before[rel]

    def test_dry_run_does_not_touch_cache(self, env):
        before = bcache.load_cache(bsvc.cache_path())
        run(env, [req(env, "missing", 110)], dry_run=True)
        assert bcache.load_cache(bsvc.cache_path()) == before

    def test_entry_for_other_content_is_not_refreshed(self, env):
        path = env.root / "A/missing.m4a"
        entry = bcache.load_cache(bsvc.cache_path())["A/missing.m4a"]
        assert bcache.refreshed_after_write(entry, path, analysed_sha256="0" * 64) is None
        assert bcache.refreshed_after_write({**entry, "ok": False}, path, analysed_sha256=entry["sha256"]) is None
        assert bcache.refreshed_after_write(None, path, analysed_sha256="x") is None
        assert bcache.refreshed_after_write(entry, path.with_name("gone.m4a"), analysed_sha256=entry["sha256"]) is None
