# tests/test_bpm_executor.py
# -*- coding: utf-8 -*-
"""BPM-Schreib-Executor gegen ECHTE temporaere M4A-Dateien (kein Mocking des
Schreibens): tmpo schreiben, wieder lesen, andere Tags und Audio unveraendert,
Backup, SHA-256/TOCTOU, Compare-and-Swap, Rollback, Journal."""

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from mutagen.mp4 import MP4, MP4Cover

import services.library_repair.bpm_executor as bx
from services.library_repair import bpm_repairs as b
from services.library_repair.executor import _audio_essence_md5, _sha256
from services.library_repair.journal import RepairJournal

FFMPEG = shutil.which("ffmpeg")
requires_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg nicht auf PATH")
JPEG = bytes.fromhex(
    "ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c140d0c0b0b0c1912130f141d1a1f1e1d1a1c1c20242e2720222c231c1c2837292c30313434341f27393d38323c2e333432ffc0000b080001000101011100ffc4001f0000010501010101010100000000000000000102030405060708090a0bffda00080101000003f0ffd9"
)


def make_m4a(path: Path, *, tmpo=None, title="Titel", seconds=2):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
         "-c:a", "aac", "-b:a", "96k", str(path), "-y", "-loglevel", "error"],
        check=True,
    )
    a = MP4(path)
    a["\xa9nam"] = [title]
    a["\xa9ART"] = ["Artist"]
    a["\xa9alb"] = ["Album"]
    a["\xa9gen"] = ["Hip Hop; Rap"]
    a["covr"] = [MP4Cover(JPEG, imageformat=MP4Cover.FORMAT_JPEG)]
    a["----:com.apple.iTunes:MusicBrainz Track Id"] = [b"abc-123"]
    if tmpo is not None:
        a["tmpo"] = tmpo
    a.save()


@pytest.fixture
def lib(tmp_path):
    root = tmp_path / "library"
    root.mkdir()
    return root


def item(path: Path, root: Path, *, new=128, existing=None, **kw):
    rel = str(path.relative_to(root))
    return bx.BpmWriteItem(
        rel=rel,
        analysis_sha256=kw.pop("sha", _sha256(path)),
        expected_existing=existing or {"state": b.EXISTING_MISSING, "value": None},
        new_bpm=new,
        issue_code=kw.pop("issue_code", b.CODE_MISSING),
        **kw,
    )


def journal_lines(jpath: Path):
    return [json.loads(x) for x in jpath.read_text(encoding="utf-8").splitlines() if x.strip()]


def tags_without_tmpo(path: Path):
    t = MP4(path).tags
    return {k: repr(list(v)) for k, v in t.items() if k != "tmpo"}


@requires_ffmpeg
class TestWrite:
    def test_writes_tmpo_and_preserves_everything_else(self, lib, tmp_path):
        f = lib / "A" / "Album" / "01 - T.m4a"
        make_m4a(f)
        before_tags = tags_without_tmpo(f)
        before_audio = _audio_essence_md5(f)
        before_sha = _sha256(f)
        j = RepairJournal(tmp_path / "journal.jsonl")

        out = bx.apply_bpm_write([item(f, lib)], lib, j, dry_run=False, backup_dir=tmp_path / "bak")

        assert [o.status for o in out] == ["SUCCESS"]
        assert MP4(f).tags["tmpo"] == [128]                      # wieder auslesbar
        assert tags_without_tmpo(f) == before_tags               # Titel, Cover, MBID ...
        assert _audio_essence_md5(f) == before_audio             # keine Rekodierung
        assert MP4(f).info.length > 1.5                          # Datei weiter lesbar
        assert subprocess.run(["ffprobe", "-v", "error", str(f)]).returncode == 0
        assert _sha256(f) != before_sha

        bak = Path(out[0].backup_path)
        assert bak.exists() and _sha256(bak) == before_sha       # Backup = Original
        assert bak.parent.is_relative_to(tmp_path / "bak")
        assert not list(f.parent.glob(".*repairtmp*"))           # keine Reste

    def test_journal_records_before_after_hashes_and_decision(self, lib, tmp_path):
        f = lib / "A" / "x.m4a"
        make_m4a(f)
        jp = tmp_path / "journal.jsonl"
        j = RepairJournal(jp)
        decision = {"user": "control_center:1", "analysis_status": "OK", "confidence": 3.1}
        bx.apply_bpm_write([item(f, lib, decision=decision)], lib, j, dry_run=False,
                           backup_dir=tmp_path / "bak")
        (e,) = journal_lines(jp)
        assert e["issue_code"] == b.CODE_MISSING and e["action"] == "BPM_WRITE"
        assert e["status"] == "SUCCESS" and not e["dry_run"]
        assert e["before"]["bpm"] is None and e["after"]["bpm"] == 128
        assert e["after"]["decision"] == decision
        assert e["sha256_before"] != e["sha256_after"]
        assert e["audio_sha256_before"] == e["audio_sha256_after"]
        assert e["backup_path"]

    def test_journal_is_flushed_per_file(self, lib, tmp_path):
        fs = []
        for n in range(2):
            f = lib / "A" / f"{n}.m4a"
            make_m4a(f)
            fs.append(f)
        jp = tmp_path / "journal.jsonl"
        seen = []
        orig = bx._write_tmpo_copy

        def spy(path, value):
            seen.append(len(journal_lines(jp)) if jp.exists() else 0)
            return orig(path, value)

        bx._write_tmpo_copy, restore = spy, orig
        try:
            bx.apply_bpm_write([item(f, lib) for f in fs], lib, RepairJournal(jp),
                               dry_run=False, backup_dir=tmp_path / "bak")
        finally:
            bx._write_tmpo_copy = restore
        assert seen == [0, 1]  # erster Eintrag steht schon vor dem zweiten Schreiben

    def test_dry_run_writes_nothing(self, lib, tmp_path):
        f = lib / "A" / "x.m4a"
        make_m4a(f)
        sha = _sha256(f)
        out = bx.apply_bpm_write([item(f, lib)], lib, RepairJournal(tmp_path / "j.jsonl"),
                                 dry_run=True, backup_dir=tmp_path / "bak")
        assert out[0].status == "DRY_RUN" and out[0].after["bpm"] == 128
        assert _sha256(f) == sha and not (tmp_path / "bak").exists()

    def test_invalid_existing_value_is_replaced(self, lib, tmp_path):
        f = lib / "A" / "x.m4a"
        make_m4a(f, tmpo=[0])
        out = bx.apply_bpm_write(
            [item(f, lib, existing={"state": b.EXISTING_INVALID, "value": None},
                  issue_code=b.CODE_INVALID)],
            lib, RepairJournal(tmp_path / "j.jsonl"), dry_run=False, backup_dir=tmp_path / "bak")
        assert out[0].status == "SUCCESS" and MP4(f).tags["tmpo"] == [128]


@requires_ffmpeg
class TestOverwriteProtection:
    def test_valid_value_is_never_overwritten_without_confirmation(self, lib, tmp_path):
        f = lib / "A" / "x.m4a"
        make_m4a(f, tmpo=[90])
        sha = _sha256(f)
        it = item(f, lib, existing={"state": b.EXISTING_VALID, "value": 90},
                  issue_code=b.CODE_DISAGREEMENT, new=120)
        out = bx.apply_bpm_write([it], lib, RepairJournal(tmp_path / "j.jsonl"),
                                 dry_run=False, backup_dir=tmp_path / "bak")
        assert out[0].status == "SKIPPED"
        assert _sha256(f) == sha and MP4(f).tags["tmpo"] == [90]

    def test_valid_value_overwritten_with_single_confirmation(self, lib, tmp_path):
        f = lib / "A" / "x.m4a"
        make_m4a(f, tmpo=[90])
        jp = tmp_path / "j.jsonl"
        it = item(f, lib, existing={"state": b.EXISTING_VALID, "value": 90},
                  issue_code=b.CODE_DISAGREEMENT, new=120, overwrite_confirmed=True,
                  decision={"user": "control_center:7", "overwrite_confirmed": True})
        out = bx.apply_bpm_write([it], lib, RepairJournal(jp), dry_run=False,
                                 backup_dir=tmp_path / "bak")
        assert out[0].status == "SUCCESS" and MP4(f).tags["tmpo"] == [120]
        (e,) = journal_lines(jp)
        assert e["before"]["bpm"] == 90 and e["after"]["bpm"] == 120
        assert e["after"]["decision"]["overwrite_confirmed"] is True

    def test_confirmation_flag_does_not_allow_overwriting_a_missing_expectation(self, lib, tmp_path):
        # Analyse ging von "fehlt" aus, inzwischen steht ein gueltiger Wert in der Datei
        f = lib / "A" / "x.m4a"
        make_m4a(f, tmpo=[90])
        out = bx.apply_bpm_write(
            [item(f, lib, overwrite_confirmed=True)], lib,
            RepairJournal(tmp_path / "j.jsonl"), dry_run=False, backup_dir=tmp_path / "bak")
        assert out[0].status == "FAILED" and "seit der Analyse" in out[0].reason
        assert MP4(f).tags["tmpo"] == [90]


@requires_ffmpeg
class TestToctouAndSafety:
    def test_file_changed_since_analysis_is_rejected(self, lib, tmp_path):
        f = lib / "A" / "x.m4a"
        make_m4a(f)
        it = item(f, lib)
        a = MP4(f)
        a["\xa9nam"] = ["Anderer Titel"]  # Datei nach der Analyse veraendert
        a.save()
        sha = _sha256(f)
        out = bx.apply_bpm_write([it], lib, RepairJournal(tmp_path / "j.jsonl"),
                                 dry_run=False, backup_dir=tmp_path / "bak")
        assert out[0].status == "FAILED" and "SHA-256" in out[0].reason
        assert _sha256(f) == sha and "tmpo" not in MP4(f).tags

    def test_path_outside_library_is_skipped(self, lib, tmp_path):
        f = tmp_path / "outside.m4a"
        make_m4a(f)
        it = bx.BpmWriteItem(rel="../outside.m4a", analysis_sha256=_sha256(f),
                             expected_existing={"state": b.EXISTING_MISSING, "value": None},
                             new_bpm=100, issue_code=b.CODE_MISSING)
        out = bx.apply_bpm_write([it], lib, RepairJournal(tmp_path / "j.jsonl"),
                                 dry_run=False, backup_dir=tmp_path / "bak")
        assert out[0].status == "SKIPPED" and "tmpo" not in MP4(f).tags

    def test_symlink_is_skipped(self, lib, tmp_path):
        real = tmp_path / "real.m4a"
        make_m4a(real)
        link = lib / "link.m4a"
        link.symlink_to(real)
        it = bx.BpmWriteItem(rel="link.m4a", analysis_sha256=_sha256(real),
                             expected_existing={"state": b.EXISTING_MISSING, "value": None},
                             new_bpm=100, issue_code=b.CODE_MISSING)
        out = bx.apply_bpm_write([it], lib, RepairJournal(tmp_path / "j.jsonl"),
                                 dry_run=False, backup_dir=tmp_path / "bak")
        assert out[0].status == "SKIPPED" and "tmpo" not in MP4(real).tags

    def test_missing_file_is_skipped(self, lib, tmp_path):
        it = bx.BpmWriteItem(rel="gone.m4a", analysis_sha256="0" * 64,
                             expected_existing={"state": b.EXISTING_MISSING, "value": None},
                             new_bpm=100, issue_code=b.CODE_MISSING)
        out = bx.apply_bpm_write([it], lib, RepairJournal(tmp_path / "j.jsonl"),
                                 dry_run=False, backup_dir=tmp_path / "bak")
        assert out[0].status == "SKIPPED"

    @pytest.mark.parametrize("bad", [0, 29, 301, -1, 12.5, "120", None, True])
    def test_new_value_must_be_a_valid_integer(self, lib, tmp_path, bad):
        f = lib / "A" / "x.m4a"
        make_m4a(f)
        sha = _sha256(f)
        out = bx.apply_bpm_write([item(f, lib, new=bad)], lib,
                                 RepairJournal(tmp_path / "j.jsonl"), dry_run=False,
                                 backup_dir=tmp_path / "bak")
        assert out[0].status == "SKIPPED" and _sha256(f) == sha

    def test_non_m4a_is_skipped(self, lib, tmp_path):
        f = lib / "A" / "x.mp3"
        f.parent.mkdir(parents=True)
        f.write_bytes(b"not audio")
        it = bx.BpmWriteItem(rel="A/x.mp3", analysis_sha256=_sha256(f),
                             expected_existing={"state": b.EXISTING_MISSING, "value": None},
                             new_bpm=100, issue_code=b.CODE_MISSING)
        out = bx.apply_bpm_write([it], lib, RepairJournal(tmp_path / "j.jsonl"),
                                 dry_run=False, backup_dir=tmp_path / "bak")
        assert out[0].status == "SKIPPED" and f.read_bytes() == b"not audio"


@requires_ffmpeg
class TestRollback:
    def test_audio_change_triggers_rollback(self, lib, tmp_path, monkeypatch):
        f = lib / "A" / "x.m4a"
        make_m4a(f)
        original = f.read_bytes()
        calls = {"n": 0}

        def fake_md5(path):
            calls["n"] += 1
            return "AAAA" if calls["n"] == 1 else "BBBB"  # vorher != nachher

        monkeypatch.setattr(bx, "_audio_essence_md5", fake_md5)
        jp = tmp_path / "j.jsonl"
        out = bx.apply_bpm_write([item(f, lib)], lib, RepairJournal(jp), dry_run=False,
                                 backup_dir=tmp_path / "bak")
        assert out[0].status == "FAILED" and "Audio-Essenz" in out[0].reason
        assert f.read_bytes() == original
        assert not list(f.parent.glob(".*repairtmp*"))
        assert journal_lines(jp)[0]["status"] == "FAILED"

    def test_write_error_triggers_rollback(self, lib, tmp_path, monkeypatch):
        f = lib / "A" / "x.m4a"
        make_m4a(f)
        original = f.read_bytes()

        def boom(path, value):
            raise OSError("Platte voll")

        monkeypatch.setattr(bx, "_write_tmpo_copy", boom)
        out = bx.apply_bpm_write([item(f, lib)], lib, RepairJournal(tmp_path / "j.jsonl"),
                                 dry_run=False, backup_dir=tmp_path / "bak")
        assert out[0].status == "FAILED" and "Platte voll" in out[0].reason
        assert f.read_bytes() == original

    def test_other_tag_change_triggers_rollback(self, lib, tmp_path, monkeypatch):
        f = lib / "A" / "x.m4a"
        make_m4a(f)
        original = f.read_bytes()
        orig = bx._write_tmpo_copy

        def sneaky(path, value):
            tmp = orig(path, value)
            a = MP4(tmp)
            a["\xa9nam"] = ["Verfaelscht"]
            a.save()
            return tmp

        monkeypatch.setattr(bx, "_write_tmpo_copy", sneaky)
        out = bx.apply_bpm_write([item(f, lib)], lib, RepairJournal(tmp_path / "j.jsonl"),
                                 dry_run=False, backup_dir=tmp_path / "bak")
        assert out[0].status == "FAILED" and "Metadaten" in out[0].reason
        assert f.read_bytes() == original

    def test_one_failure_does_not_stop_other_items(self, lib, tmp_path):
        good = lib / "A" / "good.m4a"
        make_m4a(good)
        bad = bx.BpmWriteItem(rel="A/gone.m4a", analysis_sha256="0" * 64,
                              expected_existing={"state": b.EXISTING_MISSING, "value": None},
                              new_bpm=100, issue_code=b.CODE_MISSING)
        out = bx.apply_bpm_write([bad, item(good, lib)], lib,
                                 RepairJournal(tmp_path / "j.jsonl"), dry_run=False,
                                 backup_dir=tmp_path / "bak")
        assert [o.status for o in out] == ["SKIPPED", "SUCCESS"]


@requires_ffmpeg
class TestReadExisting:
    def test_read_existing_bpm(self, lib):
        f = lib / "x.m4a"
        make_m4a(f)
        assert bx.read_existing_bpm(f).state == b.EXISTING_MISSING
        a = MP4(f)
        a["tmpo"] = [133]
        a.save()
        e = bx.read_existing_bpm(f)
        assert (e.state, e.value) == (b.EXISTING_VALID, 133)
        a["tmpo"] = [0]
        a.save()
        assert bx.read_existing_bpm(f).state == b.EXISTING_INVALID

    def test_read_is_read_only(self, lib):
        f = lib / "x.m4a"
        make_m4a(f, tmpo=[100])
        h = hashlib.sha256(f.read_bytes()).hexdigest()
        bx.read_existing_bpm(f)
        assert hashlib.sha256(f.read_bytes()).hexdigest() == h

    def test_unreadable_file_is_reported_not_raised(self, lib):
        f = lib / "broken.m4a"
        f.write_bytes(b"\x00" * 64)
        with pytest.raises(bx.BpmReadError):
            bx.read_existing_bpm(f)
