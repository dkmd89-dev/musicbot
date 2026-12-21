# -*- coding: utf-8 -*-
"""Segmentanalyse fuer Tracks mit bereits gueltigem BPM-Tag (reine Diagnose).

Ohne Essentia/ffmpeg: Engine-Aufrufe werden ersetzt, geprueft wird allein die
Entscheidungslogik, die Wiederverwendung der Vollanalyse und die Cache-Integritaet.
"""

import hashlib
import importlib.util
import sys
from pathlib import Path

import pytest

from services.bpm import cache as bcache
from services.bpm import engine
from services.library_repair import bpm_repairs as b

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("bpm_analyze_script_segvalid", REPO / "scripts" / "bpm_analyze.py")
script = importlib.util.module_from_spec(_spec)
sys.modules["bpm_analyze_script_segvalid"] = script
_spec.loader.exec_module(script)

REL = "A/x.m4a"
OLD_ANALYSED_AT = "2026-01-01T00:00:00+00:00"

# (primary, confidence, secondary, beat_cv) je Verdikt, laut classify_analysis
RAW_BY_VERDICT = {
    b.STATUS_OK: (120.0, 3.0, 120.0, 0.01),
    b.STATUS_LOW_CONFIDENCE: (120.0, 0.5, 120.0, 0.01),
    b.STATUS_HALF_DOUBLE: (85.0, 3.0, 170.0, 0.01),
    b.STATUS_IMPLAUSIBLE: (400.0, 3.0, 400.0, 0.01),
}


def raw_for(status):
    p, c, s, cv = RAW_BY_VERDICT[status]
    return {"primary": p, "confidence": c, "secondary": s, "beat_cv": cv, "duration": 100.0}


def sha_of(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seg(status="STABLE", revision=None):
    return {"revision": engine.SEGMENT_ANALYSIS_REVISION if revision is None else revision,
            "status": status, "segment_count": 4, "ratios": [], "clusters": [], "segments": []}


@pytest.fixture
def lib(tmp_path):
    root = tmp_path / "lib"
    f = root / "A" / "x.m4a"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"not-really-audio" * 50)
    return root, f


def make_track(f, state):
    st = f.stat()
    return {"rel": REL, "size": st.st_size, "mtime_ns": st.st_mtime_ns, "existing_state": state}


def make_entry(f, verdict, segment_quality=None, **kw):
    st = f.stat()
    e = {"rel": REL, "size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": sha_of(f),
         "engine": engine.engine_id(), "revision": engine.ANALYSIS_REVISION,
         "analysed_at": OLD_ANALYSED_AT, "ok": True, "raw": raw_for(verdict),
         "segment_quality": segment_quality, "error": None}
    e.update(kw)
    return e


@pytest.fixture
def calls(monkeypatch):
    c = {"full": 0, "seg": 0}

    def fake_full(path):
        c["full"] += 1
        return engine.RawAnalysis(**raw_for(b.STATUS_LOW_CONFIDENCE))

    def fake_seg(path):
        c["seg"] += 1
        return seg("STABLE")

    monkeypatch.setattr(script.engine, "analyze_file", fake_full)
    monkeypatch.setattr(script.engine, "analyze_segments", fake_seg)
    return c


class TestDecision:
    @pytest.mark.parametrize("verdict", [b.STATUS_LOW_CONFIDENCE, b.STATUS_HALF_DOUBLE])
    def test_valid_tag_unsure_verdicts_want_segments(self, verdict):
        assert script._wants_segment_quality(b.EXISTING_VALID, verdict)

    @pytest.mark.parametrize("verdict", [b.STATUS_OK, b.STATUS_IMPLAUSIBLE, b.STATUS_FAILED])
    def test_valid_tag_other_verdicts_do_not(self, verdict):
        assert not script._wants_segment_quality(b.EXISTING_VALID, verdict)

    @pytest.mark.parametrize("state", [b.EXISTING_MISSING, b.EXISTING_INVALID])
    def test_missing_or_invalid_keeps_previous_behaviour(self, state):
        assert script._wants_segment_quality(state, b.STATUS_OK)
        for v in (b.STATUS_LOW_CONFIDENCE, b.STATUS_HALF_DOUBLE, b.STATUS_IMPLAUSIBLE, b.STATUS_FAILED):
            assert not script._wants_segment_quality(state, v)

    def test_unknown_state_never(self):
        assert not script._wants_segment_quality("UNREADABLE", b.STATUS_OK)
        assert not script._wants_segment_quality(None, b.STATUS_LOW_CONFIDENCE)


class TestNeedsSegmentQuality:
    def need(self, lib, verdict, q, state=b.EXISTING_VALID):
        root, f = lib
        return script._needs_segment_quality(make_entry(f, verdict, q), make_track(f, state))

    @pytest.mark.parametrize("verdict", [b.STATUS_LOW_CONFIDENCE, b.STATUS_HALF_DOUBLE])
    def test_missing_segment_quality_is_requested(self, lib, verdict):
        assert self.need(lib, verdict, None)

    def test_ok_with_valid_tag_is_never_requested(self, lib):
        assert not self.need(lib, b.STATUS_OK, None)

    def test_implausible_with_valid_tag_is_never_requested(self, lib):
        assert not self.need(lib, b.STATUS_IMPLAUSIBLE, None)

    def test_current_revision_is_reused(self, lib):
        assert not self.need(lib, b.STATUS_LOW_CONFIDENCE, seg("STABLE"))
        assert not self.need(lib, b.STATUS_HALF_DOUBLE, seg("MULTI_CLUSTER"))

    def test_old_revision_is_requested_again(self, lib):
        assert self.need(lib, b.STATUS_LOW_CONFIDENCE, seg("STABLE", revision=engine.SEGMENT_ANALYSIS_REVISION - 1))

    def test_failed_segment_status_is_retried(self, lib):
        assert self.need(lib, b.STATUS_HALF_DOUBLE, seg("FAILED"))

    def test_missing_tag_with_status_ok_unchanged(self, lib):
        assert self.need(lib, b.STATUS_OK, None, state=b.EXISTING_MISSING)
        assert not self.need(lib, b.STATUS_OK, seg("STABLE"), state=b.EXISTING_MISSING)


class TestWorker:
    @pytest.mark.parametrize("verdict", [b.STATUS_LOW_CONFIDENCE, b.STATUS_HALF_DOUBLE])
    def test_valid_tag_unsure_verdict_runs_segments_and_reuses_full_analysis(self, lib, calls, verdict):
        root, f = lib
        e = make_entry(f, verdict)
        out = script._analyze_task(str(root), {**make_track(f, b.EXISTING_VALID), "_cached_entry": e})
        assert out["ok"] and calls == {"full": 0, "seg": 1}
        assert out["segment_quality"]["status"] == "STABLE"
        # Vollanalyse unveraendert uebernommen
        assert out["raw"] == e["raw"] and out["sha256"] == e["sha256"]
        assert out["analysed_at"] == OLD_ANALYSED_AT
        assert out["revision"] == e["revision"] and out["engine"] == e["engine"]

    @pytest.mark.parametrize("verdict", [b.STATUS_OK, b.STATUS_IMPLAUSIBLE])
    def test_valid_tag_other_verdict_runs_no_segments(self, lib, calls, verdict):
        root, f = lib
        out = script._analyze_task(str(root), {**make_track(f, b.EXISTING_VALID),
                                               "_cached_entry": make_entry(f, verdict)})
        assert calls["seg"] == 0 and out["segment_quality"] is None

    def test_failed_full_analysis_runs_no_segments(self, lib, calls, monkeypatch):
        root, f = lib

        def boom(path):
            raise engine.AnalysisError("kaputt")

        monkeypatch.setattr(script.engine, "analyze_file", boom)
        out = script._analyze_task(str(root), make_track(f, b.EXISTING_VALID))
        assert out["ok"] is False and calls["seg"] == 0

    def test_missing_tag_with_ok_verdict_runs_segments_as_before(self, lib, calls):
        root, f = lib
        e = make_entry(f, b.STATUS_OK)
        out = script._analyze_task(str(root), {**make_track(f, b.EXISTING_MISSING), "_cached_entry": e})
        assert calls == {"full": 0, "seg": 1} and out["segment_quality"]["status"] == "STABLE"

    def test_stale_hash_triggers_new_full_analysis(self, lib, calls):
        root, f = lib
        e = make_entry(f, b.STATUS_LOW_CONFIDENCE, sha256="0" * 64)
        out = script._analyze_task(str(root), {**make_track(f, b.EXISTING_VALID), "_cached_entry": e})
        assert calls["full"] == 1 and out["analysed_at"] != OLD_ANALYSED_AT

    def test_segment_exception_becomes_failed_status(self, lib, calls, monkeypatch):
        root, f = lib

        def boom(path):
            raise RuntimeError("x")

        monkeypatch.setattr(script.engine, "analyze_segments", boom)
        out = script._analyze_task(str(root), {**make_track(f, b.EXISTING_VALID),
                                               "_cached_entry": make_entry(f, b.STATUS_HALF_DOUBLE)})
        assert out["ok"] and out["segment_quality"]["status"] == "FAILED"

    def test_sha_change_during_analysis_discards_result_and_leaves_file(self, lib, calls, monkeypatch):
        root, f = lib
        st = f.stat()

        def tamper(path):
            import os

            data = bytearray(Path(path).read_bytes())
            data[-1] ^= 0xFF
            Path(path).write_bytes(bytes(data))
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
            return seg("STABLE")

        monkeypatch.setattr(script.engine, "analyze_segments", tamper)
        out = script._analyze_task(str(root), {**make_track(f, b.EXISTING_VALID),
                                               "_cached_entry": make_entry(f, b.STATUS_LOW_CONFIDENCE)})
        assert out["ok"] is False and "waehrend der Analyse" in out["error"]
        assert out["sha256"] is None and out["raw"] is None and not out.get("segment_quality")


class TestRunScheduling:
    def run(self, lib, tmp_path, entry, state=b.EXISTING_VALID):
        root, f = lib
        args = type("A", (), {"cache": str(tmp_path / "c.json"), "progress": str(tmp_path / "p.json")})()
        bcache.save_cache(Path(args.cache), {REL: entry})
        return script._Run(args, [make_track(f, state)], root)

    def test_missing_segments_schedule_worker_with_cached_entry(self, lib, tmp_path):
        run = self.run(lib, tmp_path, make_entry(lib[1], b.STATUS_LOW_CONFIDENCE))
        assert run.state["cached"] == 0 and len(run.pending_tracks) == 1
        assert run.pending_tracks[0]["_cached_entry"]["raw"]["primary"] == 120.0

    def test_current_segments_are_reused_without_work(self, lib, tmp_path):
        run = self.run(lib, tmp_path, make_entry(lib[1], b.STATUS_HALF_DOUBLE, seg("STABLE")))
        assert run.state["cached"] == 1 and run.pending_tracks == []

    def test_ok_with_valid_tag_is_not_scheduled(self, lib, tmp_path):
        run = self.run(lib, tmp_path, make_entry(lib[1], b.STATUS_OK))
        assert run.state["cached"] == 1 and run.pending_tracks == []


class TestTagsStayUntouched:
    def test_script_never_writes_audio_or_tags(self, lib, calls):
        root, f = lib
        before = (f.read_bytes(), f.stat().st_mtime_ns)
        script._analyze_task(str(root), {**make_track(f, b.EXISTING_VALID),
                                         "_cached_entry": make_entry(f, b.STATUS_LOW_CONFIDENCE)})
        assert (f.read_bytes(), f.stat().st_mtime_ns) == before

    def test_script_source_has_no_tag_writer(self):
        src = (REPO / "scripts" / "bpm_analyze.py").read_text(encoding="utf-8")
        for needle in ("mutagen", "apply_bpm_write", "bpm_executor", ".save("):
            assert needle not in src
