# tests/test_bpm_analysis.py
# -*- coding: utf-8 -*-
"""BPM-Engine (Essentia), Analyse-Cache, Library-Scanner und Vorschau.

Engine-Tests nutzen synthetische Click-Tracks (echte M4A/AAC per ffmpeg) und
werden uebersprungen, wenn Essentia oder ffmpeg fehlen."""

import hashlib
import os
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from mutagen.mp4 import MP4

from services.bpm import cache as bcache
from services.bpm import engine, scanner, service
from services.library_repair import bpm_repairs as b

FFMPEG = shutil.which("ffmpeg")
requires_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg nicht auf PATH")
requires_essentia = pytest.mark.skipif(not engine.engine_available(), reason="essentia fehlt")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def click_m4a(path: Path, bpm: float, seconds: int = 24) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sr = 44100
    n = sr * seconds
    x = np.zeros(n)
    k = np.arange(2000)
    burst = np.sin(2 * np.pi * 80 * k / sr) * np.exp(-k / 300)
    for t in np.arange(0, seconds, 60.0 / bpm):
        i = int(t * sr)
        m = min(2000, n - i)
        if m > 0:
            x[i:i + m] += burst[:m]
    x = (x / np.abs(x).max() * 0.8 * 32767).astype("<i2")
    wav = path.with_suffix(".wav")
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(x.tobytes())
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-c:a", "aac", str(path)], check=True)
    wav.unlink()


@pytest.fixture(scope="module")
def clicks(tmp_path_factory):
    d = tmp_path_factory.mktemp("clicks")
    out = {}
    for bpm in (87, 120, 170):
        p = d / f"c{bpm}.m4a"
        click_m4a(p, bpm)
        out[bpm] = p
    return out


@requires_ffmpeg
@requires_essentia
class TestEngine:
    @pytest.mark.parametrize("target", [87, 120])
    def test_clear_click_tracks_are_ok(self, clicks, target):
        raw = engine.analyze_file(clicks[target])
        v = b.classify_analysis(raw.primary, raw.confidence, raw.secondary, raw.beat_cv)
        assert v.status == b.STATUS_OK
        assert abs(v.bpm - target) <= 1

    def test_fast_click_track_flags_half_double_instead_of_guessing(self, clicks):
        # Essentia: 172 BPM, Percival: ~85 BPM -> 2:1, wird NICHT automatisch entschieden
        raw = engine.analyze_file(clicks[170])
        v = b.classify_analysis(raw.primary, raw.confidence, raw.secondary, raw.beat_cv)
        assert v.status == b.STATUS_HALF_DOUBLE and v.bpm is None
        assert any(abs(c - 170) <= 3 for c in v.candidates)
        assert any(abs(c - 85) <= 2 for c in v.candidates)

    def test_analysis_does_not_modify_the_file(self, clicks):
        before = (sha(clicks[120]), clicks[120].stat().st_mtime_ns)
        engine.analyze_file(clicks[120])
        assert (sha(clicks[120]), clicks[120].stat().st_mtime_ns) == before

    def test_corrupt_file_raises_analysis_error(self, tmp_path):
        bad = tmp_path / "bad.m4a"
        bad.write_bytes(os.urandom(500))
        with pytest.raises(engine.AnalysisError):
            engine.analyze_file(bad)

    def test_empty_file_raises_analysis_error(self, tmp_path):
        bad = tmp_path / "empty.m4a"
        bad.write_bytes(b"")
        with pytest.raises(engine.AnalysisError):
            engine.analyze_file(bad)

    def test_missing_file_raises_analysis_error(self, tmp_path):
        with pytest.raises(engine.AnalysisError):
            engine.analyze_file(tmp_path / "nope.m4a")

    def test_engine_identity(self):
        assert engine.engine_id().startswith("essentia")
        assert engine.ANALYSIS_REVISION >= 1


class TestEngineUnavailable:
    def test_missing_engine_is_reported_not_crashed(self, monkeypatch):
        monkeypatch.setattr(engine, "_import_essentia", lambda: (_ for _ in ()).throw(ImportError("x")))
        assert engine.engine_available() is False
        with pytest.raises(engine.EngineUnavailableError):
            engine.analyze_file(Path("/nonexistent.m4a"))


class TestCache:
    def entry(self, rel="A/x.m4a", **kw):
        base = dict(rel=rel, size=100, mtime_ns=5, sha256="ab" * 32, engine="essentia-1",
                    revision=1, analysed_at="2026-01-01T00:00:00+00:00", ok=True,
                    raw={"primary": 120.0, "confidence": 3.0, "secondary": 120.0,
                         "beat_cv": 0.01, "duration": 200.0}, error=None)
        base.update(kw)
        return base

    def test_roundtrip_and_atomic_write(self, tmp_path):
        p = tmp_path / "cache.json"
        bcache.save_cache(p, {"A/x.m4a": self.entry()})
        assert bcache.load_cache(p)["A/x.m4a"]["raw"]["primary"] == 120.0
        assert not list(tmp_path.glob("*.tmp*"))

    @pytest.mark.parametrize("content", [None, "", "{not json", '{"entries": []}', "[]", '{"version": 99, "entries": {}}'])
    def test_invalid_or_missing_cache_is_empty(self, tmp_path, content):
        p = tmp_path / "cache.json"
        if content is not None:
            p.write_text(content)
        assert bcache.load_cache(p) == {}

    def test_entry_current_only_for_same_identity(self):
        e = self.entry()
        assert bcache.entry_is_current(e, size=100, mtime_ns=5, engine_id="essentia-1", revision=1)
        assert not bcache.entry_is_current(e, size=101, mtime_ns=5, engine_id="essentia-1", revision=1)
        assert not bcache.entry_is_current(e, size=100, mtime_ns=6, engine_id="essentia-1", revision=1)
        assert not bcache.entry_is_current(e, size=100, mtime_ns=5, engine_id="essentia-2", revision=1)
        assert not bcache.entry_is_current(e, size=100, mtime_ns=5, engine_id="essentia-1", revision=2)

    def test_hash_check_detects_modified_content(self, tmp_path):
        f = tmp_path / "x.m4a"
        f.write_bytes(b"abc")
        e = self.entry(sha256=hashlib.sha256(b"abc").hexdigest())
        assert bcache.entry_hash_matches(e, f)
        f.write_bytes(b"abd")
        assert not bcache.entry_hash_matches(e, f)
        assert not bcache.entry_hash_matches(e, tmp_path / "missing.m4a")


@requires_ffmpeg
class TestScanner:
    def build(self, root: Path):
        from tests.test_bpm_executor import make_m4a

        make_m4a(root / "A" / "Album" / "01.m4a")                         # fehlt
        make_m4a(root / "A" / "Album" / "02.m4a", tmpo=[128])             # gueltig
        make_m4a(root / "B" / "03.m4a", tmpo=[0])                         # ungueltig
        (root / "B" / "04.m4a").write_bytes(b"\x00" * 100)                # unlesbar
        (root / "B" / "notes.txt").write_text("x")
        make_m4a(root / ".hidden" / "05.m4a")
        (root / "B" / "link.m4a").symlink_to(root / "A" / "Album" / "01.m4a")

    def test_scan_classifies_and_ignores_hidden_symlinks_and_other_files(self, tmp_path):
        root = tmp_path / "lib"
        self.build(root)
        res = scanner.scan_library(root)
        by_rel = {t["rel"]: t for t in res["tracks"]}
        assert set(by_rel) == {"A/Album/01.m4a", "A/Album/02.m4a", "B/03.m4a", "B/04.m4a"}
        assert by_rel["A/Album/01.m4a"]["existing_state"] == b.EXISTING_MISSING
        assert by_rel["A/Album/02.m4a"]["existing_state"] == b.EXISTING_VALID
        assert by_rel["A/Album/02.m4a"]["existing_bpm"] == 128
        assert by_rel["B/03.m4a"]["existing_state"] == b.EXISTING_INVALID
        assert by_rel["B/04.m4a"]["existing_state"] == scanner.STATE_UNREADABLE
        c = res["counts"]
        assert (c["total"], c["missing"], c["valid"], c["invalid"], c["unreadable"]) == (4, 1, 1, 1, 1)
        assert by_rel["A/Album/01.m4a"]["artist"] == "Artist"
        assert by_rel["A/Album/01.m4a"]["album"] == "Album"

    def test_scan_never_writes_to_the_library(self, tmp_path):
        root = tmp_path / "lib"
        self.build(root)
        snap = {p: (p.stat().st_mtime_ns, sha(p)) for p in root.rglob("*") if p.is_file() and not p.is_symlink()}
        listing = sorted(str(p) for p in root.rglob("*"))
        scanner.scan_library(root)
        assert sorted(str(p) for p in root.rglob("*")) == listing
        assert snap == {p: (p.stat().st_mtime_ns, sha(p)) for p in snap}

    def test_track_ids_are_stable_and_unique(self, tmp_path):
        root = tmp_path / "lib"
        self.build(root)
        a = scanner.scan_library(root)
        c = scanner.scan_library(root)
        ids = [t["id"] for t in a["tracks"]]
        assert ids == [t["id"] for t in c["tracks"]] and len(set(ids)) == len(ids)

    def test_progress_callback(self, tmp_path):
        root = tmp_path / "lib"
        self.build(root)
        seen = []
        scanner.scan_library(root, progress=lambda done, total: seen.append((done, total)))
        assert seen and seen[-1][0] == seen[-1][1] == 4

    def test_missing_root_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            scanner.scan_library(tmp_path / "nope")

    def test_save_and_load_scan(self, tmp_path):
        p = tmp_path / "scan.json"
        scanner.save_scan(p, {"scan_id": "x", "tracks": [], "counts": {}})
        assert scanner.load_scan(p)["scan_id"] == "x"
        assert scanner.load_scan(tmp_path / "none.json") is None


def track(rel, state, value=None, size=100, mtime_ns=5, tid=None):
    return {"id": tid or rel, "rel": rel, "artist": "A", "title": rel, "album": "Al", "size": size,
            "mtime_ns": mtime_ns, "existing_state": state, "existing_bpm": value, "read_error": None}


def centry(rel, primary, conf=3.0, secondary=None, cv=0.01, ok=True, size=100, mtime_ns=5, **kw):
    return {"rel": rel, "size": size, "mtime_ns": mtime_ns, "sha256": "f" * 64, "engine": engine.engine_id(),
            "revision": engine.ANALYSIS_REVISION, "analysed_at": "2026-01-01T00:00:00+00:00", "ok": ok,
            "raw": {"primary": primary, "confidence": conf,
                    "secondary": primary if secondary is None else secondary,
                    "beat_cv": cv, "duration": 100.0} if ok else None,
            "segment_quality": {"revision": engine.SEGMENT_ANALYSIS_REVISION, "status": "STABLE",
                                "segment_count": 4, "median_ratio": 1.34,
                                "largest_cluster_share": 1.0, "clusters": []},
            "error": None if ok else "kaputt", **kw}


class TestPreviewAndOverview:
    def scan(self, *tracks):
        return {"scan_id": "s1", "scanned_at": "2026-01-01T00:00:00+00:00", "library_root": "/lib",
                "tracks": list(tracks), "counts": {}}

    def rows(self, scan, cache):
        return {r["rel"]: r for r in service.build_preview(scan, cache)["rows"]}

    def test_rows_cover_all_issue_types(self):
        scan = self.scan(
            track("m.m4a", b.EXISTING_MISSING), track("i.m4a", b.EXISTING_INVALID),
            track("v.m4a", b.EXISTING_VALID, 90), track("f.m4a", b.EXISTING_MISSING),
            track("h.m4a", b.EXISTING_MISSING), track("ok.m4a", b.EXISTING_VALID, 120),
        )
        cache = {
            "m.m4a": centry("m.m4a", 110), "i.m4a": centry("i.m4a", 100),
            "v.m4a": centry("v.m4a", 120), "f.m4a": centry("f.m4a", 0, ok=False),
            "h.m4a": centry("h.m4a", 161.9, conf=0.9, secondary=80.1),
            "ok.m4a": centry("ok.m4a", 121),
        }
        r = self.rows(scan, cache)
        assert r["m.m4a"]["issue_code"] == b.CODE_MISSING and r["m.m4a"]["bulk_eligible"]
        assert r["i.m4a"]["issue_code"] == b.CODE_INVALID and r["i.m4a"]["bulk_eligible"]
        assert r["v.m4a"]["issue_code"] == b.CODE_DISAGREEMENT and not r["v.m4a"]["bulk_eligible"]
        assert r["v.m4a"]["requires_single_confirmation"]
        assert r["v.m4a"]["existing_bpm"] == 90 and r["v.m4a"]["proposed_bpm"] == 120
        assert r["f.m4a"]["issue_code"] == b.CODE_ANALYSIS_FAILED
        assert r["h.m4a"]["analysis"]["status"] == b.STATUS_HALF_DOUBLE
        assert not r["h.m4a"]["bulk_eligible"] and {80, 162} <= set(r["h.m4a"]["candidates"])
        assert r["ok.m4a"]["issue_code"] is None

    def test_stale_cache_entry_is_not_used(self):
        scan = self.scan(track("m.m4a", b.EXISTING_MISSING, size=100, mtime_ns=5))
        for kw in ({"size": 999}, {"mtime_ns": 6}, {"engine": "other"}, {"revision": 99}):
            e = centry("m.m4a", 110)
            e.update(kw)
            row = self.rows(scan, {"m.m4a": e})["m.m4a"]
            assert row["analysis"] is None and row["cache_state"] == "STALE"
            assert not row["bulk_eligible"] and row["proposed_bpm"] is None

    def test_not_analysed_track_has_no_proposal(self):
        row = self.rows(self.scan(track("m.m4a", b.EXISTING_MISSING)), {})["m.m4a"]
        assert row["cache_state"] == "NONE" and row["proposed_bpm"] is None and not row["bulk_eligible"]

    def test_nonstable_segments_require_single_review(self):
        q = {"revision": engine.SEGMENT_ANALYSIS_REVISION, "status": "MULTI_CLUSTER",
             "segment_count": 5, "median_ratio": 1.34, "largest_cluster_share": 0.6}
        row = self.rows(self.scan(track("m.m4a", b.EXISTING_MISSING)),
                        {"m.m4a": centry("m.m4a", 110, segment_quality=q)})["m.m4a"]
        assert row["action"] == b.ACTION_REVIEW and row["candidates"] == [110]
        assert not row["bulk_eligible"] and row["requires_single_confirmation"]

    def test_unreadable_tracks_have_no_action(self):
        row = self.rows(self.scan(track("u.m4a", scanner.STATE_UNREADABLE)), {})["u.m4a"]
        assert row["action"] == b.ACTION_NONE and not row["bulk_eligible"]

    def test_overview_counts(self):
        scan = self.scan(
            track("m.m4a", b.EXISTING_MISSING), track("i.m4a", b.EXISTING_INVALID),
            track("v.m4a", b.EXISTING_VALID, 90), track("f.m4a", b.EXISTING_MISSING),
            track("h.m4a", b.EXISTING_MISSING), track("n.m4a", b.EXISTING_MISSING),
        )
        cache = {
            "m.m4a": centry("m.m4a", 110), "i.m4a": centry("i.m4a", 100),
            "v.m4a": centry("v.m4a", 120), "f.m4a": centry("f.m4a", 0, ok=False),
            "h.m4a": centry("h.m4a", 161.9, conf=0.9, secondary=80.1),
        }
        o = service.build_overview(scan, cache)
        assert o["scanned"] and o["tracks_total"] == 6
        assert (o["with_bpm"], o["missing"], o["invalid"]) == (1, 4, 1)
        assert o["analysed"] == 5 and o["analysis_ok"] == 3
        assert o["uncertain"] == 1 and o["failed"] == 1 and o["disagreements"] == 1
        assert o["pending"] == 1  # n.m4a: fehlt und ist noch nicht analysiert

    def test_overview_without_scan(self):
        o = service.build_overview(None, {})
        assert o["scanned"] is False and o["tracks_total"] == 0

    def test_eligible_selection(self):
        scan = self.scan(
            track("m.m4a", b.EXISTING_MISSING, tid="m"), track("i.m4a", b.EXISTING_INVALID, tid="i"),
            track("v.m4a", b.EXISTING_VALID, 90, tid="v"), track("u.m4a", scanner.STATE_UNREADABLE, tid="u"),
        )
        assert [t["id"] for t in service.select_tracks(scan, "eligible", None, False)] == ["m", "i"]
        assert [t["id"] for t in service.select_tracks(scan, "eligible", None, True)] == ["m", "i", "v"]
        assert [t["id"] for t in service.select_tracks(scan, "selected", ["v", "zzz", "u"], False)] == ["v"]
