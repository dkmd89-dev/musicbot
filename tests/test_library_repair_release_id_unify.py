# -*- coding: utf-8 -*-
"""apply_release_id_unify(): schreibt NUR das Release-ID-Atom auf alle Tracks
EINES Albums, nur mit einer bereits im Album vorhandenen ID, mit Compare-and-
Swap, Backup, Audio-Integritaet und Rollback. Echte m4a-Dateien (ffmpeg)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from mutagen.mp4 import MP4, MP4FreeForm

import services.library_repair.executor as ex
from services.library_repair.executor import apply_release_id_unify
from services.library_repair.journal import RepairJournal
from services.library_repair.models import RepairAction, RepairCandidate, RepairLevel

FFMPEG = shutil.which("ffmpeg")
requires_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg nicht auf PATH")

CODE = "ALBUM_RELEASE_ID_INCONSISTENT"
ATOM = "----:com.apple.iTunes:MusicBrainz Release Id"
RID_A = "11111111-1111-4111-8111-111111111111"
RID_B = "22222222-2222-4222-8222-222222222222"
RID_FOREIGN = "99999999-9999-4999-8999-999999999999"


def _m4a(path: Path, release_id=None, title="T"):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:a", "aac",
         "-b:a", "128k", str(path), "-y", "-loglevel", "error"],
        check=True,
    )
    a = MP4(path)
    a["©nam"] = [title]
    a["©ART"] = ["A"]
    a["©alb"] = ["Alb"]
    a["----:com.apple.iTunes:MusicBrainz Recording Id"] = [MP4FreeForm(b"rec-" + title.encode())]
    if release_id:
        a[ATOM] = [MP4FreeForm(release_id.encode())]
    a.save()


def _rid(path):
    v = (MP4(path).tags or {}).get(ATOM)
    return bytes(v[0]).decode() if v else None


def _audio_md5(path):
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a", "-f", "md5", "-"],
        capture_output=True, text=True, check=True,
    )
    return r.stdout.strip()


def _other_tags(path):
    t = dict(MP4(path).tags or {})
    t.pop(ATOM, None)
    return {k: [bytes(x) if isinstance(x, bytes) else str(x) for x in v] for k, v in t.items()}


def _cand(rels, album="2020 - Alb"):
    return RepairCandidate(
        issue_code=CODE, action=RepairAction.MANUAL_REVIEW, level=RepairLevel.MANUAL_REVIEW,
        severity="INFO", scope="album", artist="A", album=album, related_files=list(rels),
    )


@pytest.fixture
def lib(tmp_path):
    return tmp_path / "library"


@pytest.fixture
def album(lib):
    """Album mit drei Tracks: A, A, B, plus ein Track ohne ID."""
    base = lib / "A" / "2020 - Alb"
    paths = {
        "A/2020 - Alb/01 - a.m4a": RID_A,
        "A/2020 - Alb/02 - b.m4a": RID_A,
        "A/2020 - Alb/03 - c.m4a": RID_B,
        "A/2020 - Alb/04 - d.m4a": None,
    }
    for rel, rid in paths.items():
        _m4a(lib / rel, rid, title=Path(rel).stem)
    assert base.is_dir()
    return paths


def _run(lib, rels, rid, expected, *, dry=False, tmp=None):
    j = RepairJournal(lib.parent / "j.jsonl")
    out = apply_release_id_unify(
        [_cand(rels)], lib, j, rid, expected, dry_run=dry,
        backup_dir=lib.parent / "bak",
    )
    j.flush()
    return out


@requires_ffmpeg
def test_unifies_all_tracks_including_blank_and_changes_only_release_id(lib, album):
    rels = sorted(album)
    before_tags = {r: _other_tags(lib / r) for r in rels}
    before_md5 = {r: _audio_md5(lib / r) for r in rels}

    out = _run(lib, rels, RID_A, album)

    assert {o.file: o.status for o in out} == {
        rels[0]: "SKIPPED", rels[1]: "SKIPPED", rels[2]: "SUCCESS", rels[3]: "SUCCESS",
    }
    for r in rels:
        assert _rid(lib / r) == RID_A
        assert _other_tags(lib / r) == before_tags[r]  # nur das ID-Feld wurde veraendert
        assert _audio_md5(lib / r) == before_md5[r]
    written = [o for o in out if o.status == "SUCCESS"]
    assert all(Path(o.backup_path).is_file() for o in written)
    assert all(o.before is not None and o.after["mb_release_id"] == RID_A for o in written)


@requires_ffmpeg
def test_dry_run_writes_nothing(lib, album):
    rels = sorted(album)
    out = _run(lib, rels, RID_A, album, dry=True)

    assert sorted(o.status for o in out) == ["DRY_RUN", "DRY_RUN", "SKIPPED", "SKIPPED"]
    assert [_rid(lib / r) for r in rels] == [RID_A, RID_A, RID_B, None]


@requires_ffmpeg
@pytest.mark.parametrize("bad", [RID_FOREIGN, "kein-mbid", "", None])
def test_foreign_or_invalid_id_is_rejected_and_nothing_is_written(lib, album, bad):
    rels = sorted(album)
    out = _run(lib, rels, bad, album)

    assert [o.status for o in out] == ["FAILED"]
    assert [_rid(lib / r) for r in rels] == [RID_A, RID_A, RID_B, None]


@requires_ffmpeg
def test_no_majority_decision_the_chosen_minority_id_wins(lib, album):
    rels = sorted(album)
    _run(lib, rels, RID_B, album)  # RID_A ist in der Mehrheit, gewaehlt wird B

    assert {_rid(lib / r) for r in rels} == {RID_B}


@requires_ffmpeg
def test_changed_file_since_preview_is_not_written(lib, album):
    rels = sorted(album)
    a = MP4(lib / rels[2])
    a[ATOM] = [MP4FreeForm(RID_FOREIGN.encode())]  # nach der Vorschau veraendert
    a.save()

    out = {o.file: o for o in _run(lib, rels, RID_A, album)}

    assert out[rels[2]].status == "FAILED" and "veraendert" in out[rels[2]].reason
    assert _rid(lib / rels[2]) == RID_FOREIGN
    assert _rid(lib / rels[3]) == RID_A  # die uebrigen Tracks werden verarbeitet


@requires_ffmpeg
def test_other_album_is_untouched(lib, album):
    other = lib / "A" / "2021 - Other" / "01 - x.m4a"
    _m4a(other, RID_B, title="x")
    snapshot = (_rid(other), _audio_md5(other), other.stat().st_mtime_ns)

    _run(lib, sorted(album), RID_A, album)

    assert (_rid(other), _audio_md5(other), other.stat().st_mtime_ns) == snapshot


@requires_ffmpeg
def test_integrity_failure_rolls_back_and_leaves_no_temp_file(lib, album, monkeypatch):
    rels = sorted(album)
    target = lib / rels[2]
    md5_before = _audio_md5(target)
    real = ex._audio_essence_md5
    calls = {"n": 0}

    def _tampered(path):
        calls["n"] += 1
        # 1. Aufruf = Stand vor dem Schreiben, 2. = temp-Datei -> abweichend
        return real(path) if calls["n"] % 2 else "ffffffff"

    monkeypatch.setattr(ex, "_audio_essence_md5", _tampered)
    out = {o.file: o for o in _run(lib, rels, RID_A, album)}

    assert out[rels[2]].status == "FAILED" and "Audio-Essenz" in out[rels[2]].reason
    monkeypatch.undo()
    assert _rid(target) == RID_B and _audio_md5(target) == md5_before
    assert not list(target.parent.glob(".*repairtmp*"))


@requires_ffmpeg
def test_journal_records_every_track_with_hashes(lib, album):
    import json

    rels = sorted(album)
    _run(lib, rels, RID_A, album)

    entries = [json.loads(x) for x in (lib.parent / "j.jsonl").read_text().splitlines()]
    by_file = {e["file"]: e for e in entries}
    assert set(by_file) == set(rels)
    ok = by_file[rels[2]]
    assert ok["status"] == "SUCCESS" and ok["issue_code"] == CODE
    assert ok["sha256_before"] != ok["sha256_after"]
    assert ok["audio_sha256_before"] == ok["audio_sha256_after"]
    assert ok["backup_path"]


@requires_ffmpeg
def test_non_release_candidates_are_ignored(lib, album):
    c = _cand(sorted(album))
    c.issue_code = "ALBUM_COVER_INCONSISTENT"
    j = RepairJournal(lib.parent / "j.jsonl")

    assert apply_release_id_unify([c], lib, j, RID_A, album, dry_run=False) == []
