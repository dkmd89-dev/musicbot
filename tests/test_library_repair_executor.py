# tests/test_library_repair_executor.py
# -*- coding: utf-8 -*-
"""Level-1 Repair Executor gegen echte m4a-Dateien (Prompt Abschnitt 13-17).

Prüft: Safety-Blockade, DRY-RUN schreibt nichts, echter Lauf ändert nur
die Ziel-Atome, Audio-Essenz bleibt byte-identisch, Backup + Journal
vorhanden, Rollback bei Verifikationsfehler."""

import shutil
import subprocess
import uuid
from pathlib import Path

import pytest
from mutagen.mp4 import MP4, MP4FreeForm

from services.library_repair.executor import (
    apply_album_artist_edit,
    apply_album_cover_unify,
    apply_album_edit,
    apply_artist_casing,
    apply_artist_rename,
    apply_cover_repairs,
    apply_external_metadata,
    apply_legacy_genre_cleanup,
    apply_level1,
    apply_level1_rename,
    apply_replaygain,
    apply_set_genre,
    apply_title_edit,
    read_current_album,
    read_current_album_artist,
    read_current_title,
    safety_check,
    tags_fingerprint,
)
from services.library_repair.journal import RepairJournal
from services.library_repair.models import RepairAction, RepairCandidate, RepairLevel

FFMPEG = shutil.which("ffmpeg")
requires_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg nicht auf PATH")


def _m4a(path: Path, *, genre=None, artist=None, artists_ff=None, album_artist=None, album=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(path),
            "-y",
            "-loglevel",
            "error",
        ],
        check=True,
    )
    a = MP4(path)
    a["©nam"] = ["T"]
    if genre:
        a["©gen"] = [genre]
    if artist:
        a["©ART"] = artist if isinstance(artist, list) else [artist]
    if album_artist:
        a["aART"] = [album_artist]
    if album:
        a["©alb"] = [album]
    if artists_ff:
        a["----:com.apple.iTunes:ARTISTS"] = [
            MP4FreeForm(x.encode()) for x in artists_ff
        ]
    a.save()


def _cand(rel, code):
    return RepairCandidate(
        issue_code=code,
        action=RepairAction.MULTI_ARTIST_SPLIT,
        level=RepairLevel.SAFE_AUTOMATIC,
        severity="INFO",
        scope="file",
        path=rel,
    )


def _read(path):
    t = MP4(path).tags or {}

    def _x(v):
        return [b.decode() if isinstance(b, bytes) else str(b) for b in (v or [])]

    return {
        "gen": _x(t.get("©gen")),
        "art": _x(t.get("©ART")),
        "aart": _x(t.get("aART")),
        "ff": _x(t.get("----:com.apple.iTunes:ARTISTS")),
    }


def _audio_md5(path):
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a", "-f", "md5", "-"],
        capture_output=True,
        text=True,
        check=True,
    )
    return r.stdout.strip()


@pytest.fixture
def lib(tmp_path):
    return tmp_path / "library"


@requires_ffmpeg
def test_dry_run_changes_nothing(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p, genre="Pop / Rock")
    md5_before = _audio_md5(p)
    j = RepairJournal(lib / "journal.jsonl")
    outcomes = apply_level1(
        [_cand("A/Singles/2020 - x.m4a", "GENRE_DELIMITER_INCONSISTENT")],
        lib,
        j,
        dry_run=True,
    )
    assert outcomes[0].status == "DRY_RUN"
    assert _read(p)["gen"] == ["Pop / Rock"]  # unverändert
    assert _audio_md5(p) == md5_before
    assert not (lib.parent / ".library_repair_backups").exists()
    assert j.entries[0].status == "DRY_RUN"


@requires_ffmpeg
def test_genre_delimiter_applied_audio_untouched(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p, genre="Pop / Rock / Indie")
    md5_before = _audio_md5(p)
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_level1(
        [_cand("A/Singles/2020 - x.m4a", "GENRE_DELIMITER_INCONSISTENT")],
        lib,
        j,
        dry_run=False,
    )
    assert outcomes[0].status == "SUCCESS"
    assert _read(p)["gen"] == ["Pop; Rock; Indie"]
    assert _audio_md5(p) == md5_before  # Ton unverändert
    backups = list((lib.parent / ".library_repair_backups").rglob("*.bak"))
    assert len(backups) == 1  # Rollback möglich, ausserhalb der Library
    assert not list(lib.rglob("*.bak")) and not list(lib.rglob("*.repair*"))
    j.flush()
    assert (lib / "j.jsonl").exists()


@requires_ffmpeg
def test_multi_artist_split_and_align(lib):
    p = lib / "makko" / "2020 - Album" / "01 - t.m4a"
    _m4a(p, artist=["makko & toobrokeforfiji"], artists_ff=["makko", "toobrokeforfiji"])
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_level1(
        [_cand("makko/2020 - Album/01 - t.m4a", "MULTI_ARTIST_INCONSISTENT")],
        lib,
        j,
        dry_run=False,
    )
    assert outcomes[0].status == "SUCCESS"
    r = _read(p)
    assert r["art"] == ["makko", "toobrokeforfiji"]
    assert r["ff"] == ["makko", "toobrokeforfiji"]


@requires_ffmpeg
def test_nothing_to_do_is_skipped(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p, genre="Pop; Rock")
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_level1(
        [_cand("A/Singles/2020 - x.m4a", "GENRE_DELIMITER_INCONSISTENT")],
        lib,
        j,
        dry_run=False,
    )
    assert outcomes[0].status == "SKIPPED"
    assert not (lib.parent / ".library_repair_backups").exists()


@requires_ffmpeg
def test_safety_blocks_symlink(lib):
    real = lib / "_outside" / "r.m4a"
    _m4a(real)
    link_dir = lib / "A" / "Singles"
    link_dir.mkdir(parents=True)
    link = link_dir / "2020 - x.m4a"
    try:
        link.symlink_to(real)
    except OSError:
        pytest.skip("keine Symlinks")
    assert safety_check(link, lib) == "Symlink"
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_level1(
        [_cand("A/Singles/2020 - x.m4a", "GENRE_DELIMITER_INCONSISTENT")],
        lib,
        j,
        dry_run=False,
    )
    assert outcomes[0].status == "SKIPPED"
    assert "Safety" in outcomes[0].reason


def test_safety_blocks_path_outside_library(tmp_path):
    outside = tmp_path / "elsewhere" / "x.m4a"
    outside.parent.mkdir(parents=True)
    outside.write_bytes(b"x")
    lib = tmp_path / "library"
    lib.mkdir()
    assert "außerhalb" in (safety_check(outside, lib) or "")


def test_safety_blocks_unsupported_extension(tmp_path):
    lib = tmp_path / "library"
    (lib / "A").mkdir(parents=True)
    f = lib / "A" / "x.flac"
    f.write_bytes(b"x" * 10)
    assert "nicht unterstütztes Format" in (safety_check(f, lib) or "")


@requires_ffmpeg
def test_rename_removes_producer_cruft_content_unchanged(lib):
    p = lib / "makko" / "Singles" / "2020 - Gelb prod. Xarbeats.m4a"
    _m4a(p)
    a = MP4(p)
    a["©nam"] = ["Gelb"]
    a["©day"] = ["2020"]
    a.save()
    md5_before = _audio_md5(p)
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_level1_rename(
        [
            _cand(
                "makko/Singles/2020 - Gelb prod. Xarbeats.m4a",
                "FILENAME_TITLE_MISMATCH",
            )
        ],
        lib,
        j,
        dry_run=False,
    )
    assert outcomes[0].status == "SUCCESS"
    new = lib / "makko" / "Singles" / "2020 - Gelb.m4a"
    assert new.exists() and not p.exists()
    assert _audio_md5(new) == md5_before
    assert outcomes[0].after == {"path": "makko/Singles/2020 - Gelb.m4a"}


@requires_ffmpeg
def test_rename_dry_run_does_not_move(lib):
    p = lib / "A" / "Singles" / "2021 -  Song.m4a"
    _m4a(p)
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_level1_rename(
        [_cand("A/Singles/2021 -  Song.m4a", "FILENAME_SUSPICIOUS")],
        lib,
        j,
        dry_run=True,
    )
    assert outcomes[0].status == "DRY_RUN"
    assert p.exists()


@requires_ffmpeg
def test_rename_skips_when_target_exists(lib):
    p = lib / "A" / "Singles" / "2020 - Song prod. X.m4a"
    _m4a(p)
    a = MP4(p)
    a["©nam"] = ["Song"]
    a["©day"] = ["2020"]
    a.save()
    _m4a(lib / "A" / "Singles" / "2020 - Song.m4a")  # Zielname existiert schon
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_level1_rename(
        [_cand("A/Singles/2020 - Song prod. X.m4a", "FILENAME_TITLE_MISMATCH")],
        lib,
        j,
        dry_run=False,
    )
    assert outcomes[0].status == "SKIPPED"
    assert p.exists()


@requires_ffmpeg
def test_rename_stays_in_same_directory(lib):
    p = lib / "A" / "Singles" / "2021 -  Song.m4a"
    _m4a(p)
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_level1_rename(
        [_cand("A/Singles/2021 -  Song.m4a", "FILENAME_SUSPICIOUS")],
        lib,
        j,
        dry_run=False,
    )
    assert outcomes[0].status == "SUCCESS"
    moved = list((lib / "A" / "Singles").glob("*.m4a"))
    assert len(moved) == 1 and moved[0].parent == p.parent


def _png_bytes(px):
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (px, px), (5, 6, 7)).save(buf, "PNG")
    return buf.getvalue()


@requires_ffmpeg
def test_cover_added_when_missing_audio_untouched(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p)
    a = MP4(p)
    a["©ART"] = ["A"]
    a["©nam"] = ["x"]
    a.save()
    md5_before = _audio_md5(p)
    big = _png_bytes(1000)
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_cover_repairs(
        [_cand("A/Singles/2020 - x.m4a", "ARTWORK_MISSING")],
        lib,
        j,
        cover_fetcher=lambda ctx: (big, "test-source"),
        dry_run=False,
    )
    assert outcomes[0].status == "SUCCESS"
    assert bool(MP4(p).tags.get("covr"))
    assert _audio_md5(p) == md5_before
    assert list((lib.parent / ".library_repair_backups").rglob("*.bak"))


@requires_ffmpeg
def test_cover_not_replaced_when_candidate_not_better(lib):
    import io

    from mutagen.mp4 import MP4Cover
    from PIL import Image

    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p)
    buf = io.BytesIO()
    Image.new("RGB", (900, 900), (1, 2, 3)).save(buf, "JPEG")
    a = MP4(p)
    a["©ART"] = ["A"]
    a["©nam"] = ["x"]
    a["covr"] = [MP4Cover(buf.getvalue(), imageformat=MP4Cover.FORMAT_JPEG)]
    a.save()
    before_sha = _read(p)  # sanity
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_cover_repairs(
        [_cand("A/Singles/2020 - x.m4a", "ARTWORK_LOW_RESOLUTION")],
        lib,
        j,
        cover_fetcher=lambda ctx: (_png_bytes(950), "s"),
        dry_run=False,
    )
    assert outcomes[0].status == "SKIPPED"  # 900 -> 950 zu wenig Zugewinn
    assert not (lib.parent / ".library_repair_backups").exists()


@requires_ffmpeg
def test_cover_dry_run_writes_nothing(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p)
    a = MP4(p)
    a["©ART"] = ["A"]
    a["©nam"] = ["x"]
    a.save()
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_cover_repairs(
        [_cand("A/Singles/2020 - x.m4a", "ARTWORK_MISSING")],
        lib,
        j,
        cover_fetcher=lambda ctx: (_png_bytes(1200), "s"),
        dry_run=True,
    )
    assert outcomes[0].status == "DRY_RUN"
    assert not bool(MP4(p).tags.get("covr"))


@requires_ffmpeg
def test_cover_skips_when_fetcher_returns_none(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p)
    a = MP4(p)
    a["©ART"] = ["A"]
    a["©nam"] = ["x"]
    a.save()
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_cover_repairs(
        [_cand("A/Singles/2020 - x.m4a", "ARTWORK_MISSING")],
        lib,
        j,
        cover_fetcher=lambda ctx: (None, None),
        dry_run=False,
    )
    assert outcomes[0].status == "SKIPPED"


def _m4a_with_cover(p, px, colour):
    import io

    from mutagen.mp4 import MP4Cover
    from PIL import Image

    _m4a(p)
    buf = io.BytesIO()
    Image.new("RGB", (px, px), colour).save(buf, "JPEG")
    a = MP4(p)
    a["©ART"] = ["A"]
    a["©nam"] = [p.stem]
    a["covr"] = [MP4Cover(buf.getvalue(), imageformat=MP4Cover.FORMAT_JPEG)]
    a.save()


@requires_ffmpeg
def test_album_cover_unify_lifts_small_to_biggest(lib):
    base = "A/2020 - Rec"
    p1 = lib / "A" / "2020 - Rec" / "01 - a.m4a"
    p2 = lib / "A" / "2020 - Rec" / "02 - b.m4a"
    p3 = lib / "A" / "2020 - Rec" / "03 - c.m4a"
    _m4a_with_cover(p1, 300, (1, 1, 1))
    _m4a_with_cover(p2, 1400, (2, 2, 2))  # bestes
    _m4a_with_cover(p3, 300, (3, 3, 3))
    md5_before = {p: _audio_md5(p) for p in (p1, p2, p3)}
    c = RepairCandidate(
        issue_code="ALBUM_COVER_INCONSISTENT",
        action=RepairAction.COVER_FETCH,
        level=RepairLevel.COVER,
        severity="INFO",
        scope="album",
        artist="A",
        album="2020 - Rec",
        related_files=[
            f"{base}/01 - a.m4a",
            f"{base}/02 - b.m4a",
            f"{base}/03 - c.m4a",
        ],
    )
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_album_cover_unify([c], lib, j, dry_run=False)
    ok = [o for o in outcomes if o.status == "SUCCESS"]
    assert len(ok) == 2  # p1 + p3 angehoben, p2 unberuehrt
    from mutagen.mp4 import MP4

    def dim(p):
        import io

        from PIL import Image

        return Image.open(io.BytesIO(bytes(MP4(p).tags["covr"][0]))).size

    assert dim(p1) == dim(p2) == dim(p3) == (1400, 1400)
    for p in (p1, p2, p3):
        assert _audio_md5(p) == md5_before[p]


@requires_ffmpeg
def test_album_cover_unify_skips_when_no_usable_cover(lib):
    base = "A/2020 - Rec"
    p1 = lib / "A" / "2020 - Rec" / "01 - a.m4a"
    p2 = lib / "A" / "2020 - Rec" / "02 - b.m4a"
    _m4a(p1)
    _m4a(p2)  # gar keine Cover
    c = RepairCandidate(
        issue_code="ALBUM_COVER_INCONSISTENT",
        action=RepairAction.COVER_FETCH,
        level=RepairLevel.COVER,
        severity="INFO",
        scope="album",
        artist="A",
        album="2020 - Rec",
        related_files=[f"{base}/01 - a.m4a", f"{base}/02 - b.m4a"],
    )
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_album_cover_unify([c], lib, j, dry_run=False)
    assert all(o.status == "SKIPPED" for o in outcomes)


@requires_ffmpeg
def test_external_metadata_adds_missing_ids_audio_untouched(lib):
    p = lib / "A" / "Singles" / "2020 - Real Song.m4a"
    _m4a(p)
    a = MP4(p)
    a["©ART"] = ["Real Artist"]
    a["©nam"] = ["Real Song"]
    a.save()
    md5_before = _audio_md5(p)
    mb = {
        "title": "Real Song",
        "artist": "Real Artist",
        "recording_id": "12345678-1234-1234-1234-1234567890ab",
        "artist_id": "12345678-1234-1234-1234-1234567890ab",
        "release_id": "abcdef01-2345-6789-abcd-ef0123456789",
        "release_group_id": "abcdef01-2345-6789-abcd-ef0123456789",
        "isrc": "DEA123456789",
    }
    j = RepairJournal(lib / "j.jsonl")
    c = RepairCandidate(
        issue_code="META_MB_RECORDING_MISSING",
        action=RepairAction.EXTERNAL_ID_LOOKUP,
        level=RepairLevel.EXTERNAL_METADATA,
        severity="INFO",
        scope="file",
        path="A/Singles/2020 - Real Song.m4a",
    )
    outcomes = apply_external_metadata(
        [c], lib, j, mb_lookup=lambda ar, ti: mb, dry_run=False
    )
    assert outcomes[0].status == "SUCCESS"
    from mutagen.mp4 import MP4 as _MP4

    t = _MP4(p).tags
    assert (
        bytes(t["----:com.apple.iTunes:MusicBrainz Recording Id"][0]).decode()
        == "12345678-1234-1234-1234-1234567890ab"
    )
    assert bytes(t["----:com.apple.iTunes:ISRC"][0]).decode() == "DEA123456789"
    assert _audio_md5(p) == md5_before


@requires_ffmpeg
def test_external_metadata_skips_dirty_title(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p)
    a = MP4(p)
    a["©ART"] = ["A"]
    a["©nam"] = ["Song prod. Xarbeats"]
    a.save()
    j = RepairJournal(lib / "j.jsonl")
    c = RepairCandidate(
        issue_code="META_ISRC_MISSING",
        action=RepairAction.EXTERNAL_ID_LOOKUP,
        level=RepairLevel.EXTERNAL_METADATA,
        severity="INFO",
        scope="file",
        path="A/Singles/2020 - x.m4a",
    )
    called = []
    outcomes = apply_external_metadata(
        [c], lib, j, mb_lookup=lambda ar, ti: called.append(1) or {}, dry_run=False
    )
    assert outcomes[0].status == "SKIPPED"
    assert not called  # unsauberer Titel -> gar keine externe Suche


@requires_ffmpeg
def test_external_metadata_no_match_skips(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p)
    a = MP4(p)
    a["©ART"] = ["A"]
    a["©nam"] = ["Clean Title"]
    a.save()
    j = RepairJournal(lib / "j.jsonl")
    c = RepairCandidate(
        issue_code="META_MB_RELEASE_MISSING",
        action=RepairAction.EXTERNAL_ID_LOOKUP,
        level=RepairLevel.EXTERNAL_METADATA,
        severity="INFO",
        scope="file",
        path="A/Singles/2020 - x.m4a",
    )
    outcomes = apply_external_metadata(
        [c], lib, j, mb_lookup=lambda ar, ti: {}, dry_run=False
    )
    assert outcomes[0].status == "SKIPPED"
    assert not (lib.parent / ".library_repair_backups").exists()


@requires_ffmpeg
def test_external_metadata_lookup_exception_is_failed_not_crash(lib):
    """Production-Audit 2026-09-08, Test-Gap: externe Service-Fehler
    (Timeout/Verbindungsfehler) im Repair-Kontext waren ungetestet. Eine
    Exception aus mb_lookup() (z.B. MusicBrainz-Timeout) darf die
    Ausfuehrung nicht crashen, sondern muss als FAILED landen - ohne
    Datei-/Backup-Aenderung."""
    p = lib / "A" / "Singles" / "2020 - Clean Title.m4a"
    _m4a(p)
    a = MP4(p)
    a["©ART"] = ["A"]
    a["©nam"] = ["Clean Title"]
    a.save()
    j = RepairJournal(lib / "j.jsonl")
    c = RepairCandidate(
        issue_code="META_ISRC_MISSING",
        action=RepairAction.EXTERNAL_ID_LOOKUP,
        level=RepairLevel.EXTERNAL_METADATA,
        severity="INFO",
        scope="file",
        path="A/Singles/2020 - Clean Title.m4a",
    )

    def _boom(artist, title):
        raise TimeoutError("MusicBrainz nicht erreichbar")

    outcomes = apply_external_metadata([c], lib, j, mb_lookup=_boom, dry_run=False)
    assert outcomes[0].status == "FAILED"
    assert "MusicBrainz-Suche" in outcomes[0].reason
    assert not (lib.parent / ".library_repair_backups").exists()


@requires_ffmpeg
def test_l1_batch_yields_independent_mixed_outcomes(lib):
    """Production-Audit 2026-09-08, Test-Gap: mehrere Kandidaten in EINEM
    apply_level1()-Aufruf mit gemischten Ergebnissen (SUCCESS + SKIPPED)
    waren ungetestet - jeder Executor-Test uebergab bisher nur einen
    einzelnen Kandidaten."""
    p_dirty = lib / "A" / "Singles" / "2020 - dirty.m4a"
    p_clean = lib / "A" / "Singles" / "2020 - clean.m4a"
    _m4a(p_dirty, genre="Pop / Rock")
    _m4a(p_clean, genre="Pop; Rock")  # bereits korrekt -> nichts zu tun
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_level1(
        [
            _cand("A/Singles/2020 - dirty.m4a", "GENRE_DELIMITER_INCONSISTENT"),
            _cand("A/Singles/2020 - clean.m4a", "GENRE_DELIMITER_INCONSISTENT"),
        ],
        lib,
        j,
        dry_run=False,
    )
    by_file = {o.file: o.status for o in outcomes}
    assert by_file == {
        "A/Singles/2020 - dirty.m4a": "SUCCESS",
        "A/Singles/2020 - clean.m4a": "SKIPPED",
    }


@requires_ffmpeg
def test_non_l1_codes_are_ignored(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p, genre="Pop / Rock")
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_level1(
        [
            _cand("A/Singles/2020 - x.m4a", "META_ISRC_MISSING"),
            _cand("A/Singles/2020 - x.m4a", "DUPLICATE_EXACT"),
        ],
        lib,
        j,
        dry_run=False,
    )
    assert outcomes == []  # nichts aus L1_TAG_CODES


# ─────────────────────────────────────────────────────────────────────────
# Level 2 (METADATA_REPROCESSING) — in CC-LIB-FINAL entfernt
# ─────────────────────────────────────────────────────────────────────────


def test_level2_metadata_reprocessing_executor_is_removed():
    """Regression: apply_level2()/L2_CODES (volle Pipeline erneut auf
    Bestandsdateien) duerfen nicht zurueckkehren — sie koennten manuell
    gesetzte Artist-/Titel-/Album-/Genre-Tags ueberschreiben."""
    from services.library_repair import executor

    assert not hasattr(executor, "apply_level2")
    assert not hasattr(executor, "L2_CODES")
    assert not hasattr(executor, "_L2_ISSUE_TARGET_FIELDS")


# ─────────────────────────────────────────────────────────────────────────
# Level LOUDNESS — verlustfreier ReplayGain-Tag (measure_fn injiziert)
# ─────────────────────────────────────────────────────────────────────────


def _rg_cand(rel):
    return RepairCandidate(
        issue_code="LOUDNESS_OFF_TARGET",
        action=RepairAction.LOUDNESS_NORMALIZE,
        level=RepairLevel.LOUDNESS,
        severity="INFO",
        scope="file",
        path=rel,
    )


def _rg(path):
    from mutagen.mp4 import MP4

    t = MP4(path).tags or {}

    def _x(k):
        v = t.get(k)
        return bytes(v[0]).decode() if v else None

    return (
        _x("----:com.apple.iTunes:replaygain_track_gain"),
        _x("----:com.apple.iTunes:replaygain_track_peak"),
    )


@requires_ffmpeg
def test_replaygain_dry_run_writes_nothing(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p, genre="Pop")
    md5 = _audio_md5(p)
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_replaygain(
        [_rg_cand("A/Singles/2020 - x.m4a")],
        lib,
        j,
        measure_fn=lambda p: (-9.0, -1.0),
        dry_run=True,
    )
    assert outcomes[0].status == "DRY_RUN"
    assert outcomes[0].after["replaygain_track_gain"] == "-7.00 dB"
    assert _rg(p) == (None, None)
    assert _audio_md5(p) == md5
    assert not (lib.parent / ".library_repair_backups").exists()


@requires_ffmpeg
def test_replaygain_on_target_is_skipped(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p)
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_replaygain(
        [_rg_cand("A/Singles/2020 - x.m4a")],
        lib,
        j,
        measure_fn=lambda p: (-16.4, -1.0),
        dry_run=False,
    )
    assert outcomes[0].status == "SKIPPED"
    assert _rg(p) == (None, None)


@requires_ffmpeg
def test_replaygain_execute_writes_tag_audio_untouched(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p, genre="Pop", artist="A")
    md5_before = _audio_md5(p)
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_replaygain(
        [_rg_cand("A/Singles/2020 - x.m4a")],
        lib,
        j,
        measure_fn=lambda p: (-11.2, -1.0),
        dry_run=False,
    )
    assert outcomes[0].status == "SUCCESS", outcomes[0].reason
    gain, peak = _rg(p)
    assert gain == "-4.80 dB"  # -16 - (-11.2)
    assert peak is not None
    assert _audio_md5(p) == md5_before  # Audio BYTE-identisch
    assert MP4(p).tags["©gen"] == ["Pop"]  # andere Tags unberührt
    assert outcomes[0].backup_path


@requires_ffmpeg
def test_replaygain_no_measurement_is_skipped(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p)
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_replaygain(
        [_rg_cand("A/Singles/2020 - x.m4a")],
        lib,
        j,
        measure_fn=lambda p: (None, None),
        dry_run=False,
    )
    assert outcomes[0].status == "SKIPPED"
    assert "keine LUFS-Messung" in outcomes[0].reason


@requires_ffmpeg
def test_replaygain_safety_blocks_symlink(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p)
    link = lib / "A" / "Singles" / "2020 - l.m4a"
    link.symlink_to(p)
    j = RepairJournal(lib / "j.jsonl")
    called = []
    outcomes = apply_replaygain(
        [_rg_cand("A/Singles/2020 - l.m4a")],
        lib,
        j,
        measure_fn=lambda p: called.append(1) or (-9.0, -1.0),
        dry_run=False,
    )
    assert outcomes[0].status == "SKIPPED"
    assert "Safety" in outcomes[0].reason
    assert not called


@requires_ffmpeg
def test_replaygain_clears_stale_tag_when_file_on_target(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p)
    a = MP4(p)
    a["----:com.apple.iTunes:replaygain_track_gain"] = [MP4FreeForm(b"-4.26 dB")]
    a["----:com.apple.iTunes:replaygain_track_peak"] = [MP4FreeForm(b"0.812")]
    a.save()
    md5 = _audio_md5(p)
    j = RepairJournal(lib / "j.jsonl")
    # Datei liegt bereits auf -16.03 -> Tag ist irreführend -> CLEAR
    outcomes = apply_replaygain(
        [_rg_cand("A/Singles/2020 - x.m4a")],
        lib,
        j,
        measure_fn=lambda p: (-16.03, -4.0),
        dry_run=False,
    )
    assert outcomes[0].status == "SUCCESS", outcomes[0].reason
    assert _rg(p) == (None, None)  # RG-Atome entfernt
    assert _audio_md5(p) == md5


@requires_ffmpeg
def test_replaygain_overwrites_wrong_existing_tag(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p)
    a = MP4(p)
    a["----:com.apple.iTunes:replaygain_track_gain"] = [MP4FreeForm(b"-2.00 dB")]
    a.save()
    j = RepairJournal(lib / "j.jsonl")
    # -9.4 LUFS, Tag -2 -> effektiv -11.4 -> daneben -> neuer Gain -6.60
    outcomes = apply_replaygain(
        [_rg_cand("A/Singles/2020 - x.m4a")],
        lib,
        j,
        measure_fn=lambda p: (-9.4, -1.0),
        dry_run=False,
    )
    assert outcomes[0].status == "SUCCESS"
    assert _rg(p)[0] == "-6.60 dB"


@requires_ffmpeg
def test_replaygain_skips_when_existing_tag_already_correct(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p)
    a = MP4(p)
    a["----:com.apple.iTunes:replaygain_track_gain"] = [MP4FreeForm(b"-5.00 dB")]
    a.save()
    j = RepairJournal(lib / "j.jsonl")
    # -11 LUFS + -5 dB = -16 -> passt schon
    outcomes = apply_replaygain(
        [_rg_cand("A/Singles/2020 - x.m4a")],
        lib,
        j,
        measure_fn=lambda p: (-11.0, -1.0),
        dry_run=False,
    )
    assert outcomes[0].status == "SKIPPED"
    assert _rg(p)[0] == "-5.00 dB"  # unangetastet


# ─────────────────────────────────────────────────────────────────────────
# Post-Repair-Verification je Datei (Library-Closure-Phase, Auftrag §9/§16)
# ─────────────────────────────────────────────────────────────────────────

from services.library_repair import executor as _exec  # noqa: E402


@requires_ffmpeg
def test_verification_keeps_success_when_issue_is_actually_gone(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p, genre="Pop / Rock")
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_level1(
        [_cand("A/Singles/2020 - x.m4a", "GENRE_DELIMITER_INCONSISTENT")],
        lib, j, dry_run=False,
    )
    assert outcomes[0].status == "SUCCESS"
    assert j.entries[-1].status == "SUCCESS"


@requires_ffmpeg
def test_verification_downgrades_to_unresolved_when_issue_persists(lib, monkeypatch):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p, genre="Pop / Rock / Indie")
    monkeypatch.setattr(
        _exec, "_single_file_issue_codes",
        lambda *a, **k: {"GENRE_DELIMITER_INCONSISTENT", "GENRE_INVALID"},
    )
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_level1(
        [_cand("A/Singles/2020 - x.m4a", "GENRE_DELIMITER_INCONSISTENT")],
        lib, j, dry_run=False,
    )
    assert outcomes[0].status == "UNRESOLVED"
    assert "Verification" in (outcomes[0].reason or "")
    assert j.entries[-1].status == "UNRESOLVED"
    # der Tag wurde trotzdem geschrieben (nur nicht als behoben gewertet)
    assert _read(p)["gen"] == ["Pop; Rock; Indie"]
    # Backup bleibt für Rollback erhalten
    assert len(list((lib.parent / ".library_repair_backups").rglob("*.bak"))) == 1


@requires_ffmpeg
def test_verification_none_result_keeps_success(lib, monkeypatch):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p, genre="Pop / Rock")
    monkeypatch.setattr(_exec, "_single_file_issue_codes", lambda *a, **k: None)
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_level1(
        [_cand("A/Singles/2020 - x.m4a", "GENRE_DELIMITER_INCONSISTENT")],
        lib, j, dry_run=False,
    )
    assert outcomes[0].status == "SUCCESS"


@requires_ffmpeg
def test_verification_ignores_album_scope_code(lib, monkeypatch):
    p = lib / "A" / "2020 - Alb" / "01 - x.m4a"
    _m4a(p, artist="A")
    monkeypatch.setattr(
        _exec, "_single_file_issue_codes",
        lambda *a, **k: {"ALBUM_ARTIST_INCONSISTENT"},
    )
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_level1(
        [_cand("A/2020 - Alb/01 - x.m4a", "ALBUM_ARTIST_INCONSISTENT")],
        lib, j, dry_run=False,
    )
    # album-scope wird bewusst NICHT per Einzeldatei-Recheck herabgestuft
    assert outcomes[0].status == "SUCCESS"


@requires_ffmpeg
def test_rename_verification_downgrades_but_file_stays_moved(lib, monkeypatch):
    p = lib / "A" / "Singles" / "2020 - Song prod. X.m4a"
    _m4a(p)
    a = MP4(p)
    a["©nam"] = ["Song"]
    a.save()
    monkeypatch.setattr(
        _exec, "_single_file_issue_codes", lambda *a, **k: {"FILENAME_TITLE_MISMATCH"},
    )
    j = RepairJournal(lib / "j.jsonl")
    outcomes = apply_level1_rename(
        [_cand("A/Singles/2020 - Song prod. X.m4a", "FILENAME_TITLE_MISMATCH")],
        lib, j, dry_run=False,
    )
    assert outcomes[0].status == "UNRESOLVED"
    # Rename hat trotzdem stattgefunden -> Datei liegt am neuen Namen
    assert not p.exists()
    assert (lib / "A" / "Singles" / "2020 - Song.m4a").exists()
    assert j.entries[-1].status == "UNRESOLVED"


def test_verify_issue_resolved_unit(monkeypatch, tmp_path):
    from services.library_repair.executor import ExecOutcome, _verify_issue_resolved

    monkeypatch.setattr(
        _exec, "_single_file_issue_codes", lambda *a, **k: {"FILENAME_SUSPICIOUS"}
    )
    oc = ExecOutcome(
        file="A/x.m4a", issue_code="FILENAME_SUSPICIOUS",
        action="FILENAME_RENAME_IN_PLACE", status="SUCCESS",
    )
    _verify_issue_resolved(oc, tmp_path / "x.m4a", tmp_path)
    assert oc.status == "UNRESOLVED"

    monkeypatch.setattr(_exec, "_single_file_issue_codes", lambda *a, **k: set())
    oc2 = ExecOutcome(
        file="A/x.m4a", issue_code="FILENAME_SUSPICIOUS",
        action="FILENAME_RENAME_IN_PLACE", status="SUCCESS",
    )
    _verify_issue_resolved(oc2, tmp_path / "x.m4a", tmp_path)
    assert oc2.status == "SUCCESS"


def test_verify_issue_resolved_skips_non_success():
    from services.library_repair.executor import ExecOutcome, _verify_issue_resolved

    for status in ("SKIPPED", "FAILED", "DRY_RUN"):
        oc = ExecOutcome(
            file="x", issue_code="FILENAME_SUSPICIOUS", action="a", status=status
        )
        _verify_issue_resolved(oc, "/nonexistent", "/lib")
        assert oc.status == status


def test_file_scope_verifiable_codes_excludes_album_and_loudness():
    from services.library_repair.executor import (
        _file_scope_verifiable_codes,
        LOUDNESS_ISSUE_CODES,
    )

    codes = _file_scope_verifiable_codes()
    assert "ALBUM_ARTIST_INCONSISTENT" not in codes
    assert "ALBUM_COVER_INCONSISTENT" not in codes
    assert not (codes & LOUDNESS_ISSUE_CODES)
    assert "GENRE_DELIMITER_INCONSISTENT" in codes
    assert "FILENAME_TITLE_MISMATCH" in codes
    assert "META_MB_RECORDING_MISSING" in codes


# ─────────────────────────────────────────────────────────────────────────
# Idempotenz (Library-Closure-Phase, Auftrag §35): repair -> repair -> keine
# unnoetige zweite Aenderung, kein Schaden.
# ─────────────────────────────────────────────────────────────────────────


@requires_ffmpeg
def test_level1_tag_repair_is_idempotent(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p, genre="Pop / Rock / Indie")
    j = RepairJournal(lib / "j.jsonl")
    cand = [_cand("A/Singles/2020 - x.m4a", "GENRE_DELIMITER_INCONSISTENT")]

    o1 = apply_level1(cand, lib, j, dry_run=False)
    assert o1[0].status == "SUCCESS"
    tag_after = _read(p)["gen"]
    md5_after = _audio_md5(p)

    o2 = apply_level1(cand, lib, j, dry_run=False)
    assert o2[0].status == "SKIPPED"
    assert _read(p)["gen"] == tag_after  # keine zweite Aenderung
    assert _audio_md5(p) == md5_after
    # nur EIN Backup (der erste, erfolgreiche Lauf)
    assert len(list((lib.parent / ".library_repair_backups").rglob("*.bak"))) == 1


@requires_ffmpeg
def test_level1_rename_is_idempotent(lib):
    p = lib / "A" / "Singles" / "2020 - Song prod. X.m4a"
    _m4a(p)
    a = MP4(p)
    a["©nam"] = ["Song"]
    a.save()
    j = RepairJournal(lib / "j.jsonl")

    o1 = apply_level1_rename(
        [_cand("A/Singles/2020 - Song prod. X.m4a", "FILENAME_TITLE_MISMATCH")],
        lib, j, dry_run=False,
    )
    assert o1[0].status == "SUCCESS"
    new = lib / "A" / "Singles" / "2020 - Song.m4a"
    assert new.exists()
    md5_after = _audio_md5(new)

    o2 = apply_level1_rename(
        [_cand("A/Singles/2020 - Song.m4a", "FILENAME_TITLE_MISMATCH")],
        lib, j, dry_run=False,
    )
    assert o2[0].status == "SKIPPED"
    assert new.exists()
    assert _audio_md5(new) == md5_after


# ═════════════════════════════════════════════════════════════════════════
# ARCH-032 Phase 2 — Maintenance Actions (ARCH-031 B.3/B.4)
# ═════════════════════════════════════════════════════════════════════════

LEGACY_GENRE_ATOM = "----:com.apple.iTunes:GENRE"


def _set_legacy_genre(path: Path, value: str) -> None:
    a = MP4(path)
    a[LEGACY_GENRE_ATOM] = [MP4FreeForm(value.encode("utf-8"))]
    a.save()


class TestTagsFingerprint:
    def test_deterministic_for_same_tags(self):
        tags = {"©gen": ["Pop"], "©ART": ["X"]}
        assert tags_fingerprint(tags, exclude=set()) == tags_fingerprint(tags, exclude=set())

    def test_changes_when_included_atom_changes(self):
        a = tags_fingerprint({"©gen": ["Pop"]}, exclude=set())
        b = tags_fingerprint({"©gen": ["Rock"]}, exclude=set())
        assert a != b

    def test_stable_when_only_excluded_atom_changes(self):
        a = tags_fingerprint({"©gen": ["Pop"], "©ART": ["X"]}, exclude={"©gen"})
        b = tags_fingerprint({"©gen": ["Rock"], "©ART": ["X"]}, exclude={"©gen"})
        assert a == b


@requires_ffmpeg
class TestApplyArtistCasing:
    def test_dry_run_writes_nothing(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, artist=["bausa"])
        j = RepairJournal(lib / "j.jsonl")
        md5_before = _audio_md5(p)

        outs = apply_artist_casing(
            ["A/Singles/song.m4a"], lib, j,
            casing_map={"bausa": "Bausa"}, dry_run=True,
        )
        assert outs[0].status == "DRY_RUN"
        assert _read(p)["art"] == ["bausa"]
        assert _audio_md5(p) == md5_before

    def test_success_normalizes_art_and_artists_freeform(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, artist=["bausa"], artists_ff=["bausa"])
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_artist_casing(
            ["A/Singles/song.m4a"], lib, j,
            casing_map={"bausa": "Bausa"}, dry_run=False,
        )
        assert outs[0].status == "SUCCESS"
        assert outs[0].backup_path and Path(outs[0].backup_path).exists()
        tags = _read(p)
        assert tags["art"] == ["Bausa"]
        assert tags["ff"] == ["Bausa"]

    def test_skipped_when_already_correct(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, artist=["Bausa"])
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_artist_casing(
            ["A/Singles/song.m4a"], lib, j,
            casing_map={"bausa": "Bausa"}, dry_run=False,
        )
        assert outs[0].status == "SKIPPED"

    def test_safety_blocks_symlink(self, lib, tmp_path):
        real = tmp_path / "outside.m4a"
        _m4a(real, artist=["bausa"])
        link = lib / "A" / "Singles" / "song.m4a"
        link.parent.mkdir(parents=True)
        link.symlink_to(real)
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_artist_casing(
            ["A/Singles/song.m4a"], lib, j,
            casing_map={"bausa": "Bausa"}, dry_run=False,
        )
        assert outs[0].status == "SKIPPED"
        assert "Safety" in outs[0].reason

    def test_audio_essence_unchanged(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, artist=["bausa"])
        md5_before = _audio_md5(p)
        j = RepairJournal(lib / "j.jsonl")

        apply_artist_casing(
            ["A/Singles/song.m4a"], lib, j,
            casing_map={"bausa": "Bausa"}, dry_run=False,
        )
        assert _audio_md5(p) == md5_before

    def test_non_target_atoms_unchanged(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, artist=["bausa"], genre="Pop", album_artist="Someone Else")
        j = RepairJournal(lib / "j.jsonl")

        apply_artist_casing(
            ["A/Singles/song.m4a"], lib, j,
            casing_map={"bausa": "Bausa"}, dry_run=False,
        )
        tags = _read(p)
        assert tags["gen"] == ["Pop"]
        assert tags["aart"] == ["Someone Else"]

    def test_journal_entry_written_on_success(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, artist=["bausa"])
        jpath = lib / "j.jsonl"
        j = RepairJournal(jpath)

        apply_artist_casing(
            ["A/Singles/song.m4a"], lib, j,
            casing_map={"bausa": "Bausa"}, dry_run=False,
        )
        j.flush()
        assert jpath.exists()
        assert "ARTIST_CASING" in jpath.read_text(encoding="utf-8")

    def test_rollback_on_audio_essence_mismatch(self, lib, monkeypatch):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, artist=["bausa"])
        original_bytes = p.read_bytes()
        j = RepairJournal(lib / "j.jsonl")

        real_md5 = _exec._audio_essence_md5
        calls = {"n": 0}

        def _flaky(path):
            calls["n"] += 1
            if calls["n"] == 1:
                return real_md5(path)
            return "DIFFERENT-ESSENCE"

        monkeypatch.setattr(_exec, "_audio_essence_md5", _flaky)

        outs = apply_artist_casing(
            ["A/Singles/song.m4a"], lib, j,
            casing_map={"bausa": "Bausa"}, dry_run=False,
        )
        assert outs[0].status == "FAILED"
        assert p.read_bytes() == original_bytes


@requires_ffmpeg
class TestApplyLegacyGenreCleanup:
    def test_dry_run_writes_nothing(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, genre="Pop; Rock")
        _set_legacy_genre(p, "Pop; Rock")
        j = RepairJournal(lib / "j.jsonl")
        md5_before = _audio_md5(p)

        outs = apply_legacy_genre_cleanup(["A/Singles/song.m4a"], lib, j, dry_run=True)
        assert outs[0].status == "DRY_RUN"
        assert _audio_md5(p) == md5_before

    def test_success_removes_legacy_keeps_canonical(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, genre="Pop; Rock")
        _set_legacy_genre(p, "Pop; Rock")
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_legacy_genre_cleanup(["A/Singles/song.m4a"], lib, j, dry_run=False)
        assert outs[0].status == "SUCCESS"
        tags = MP4(p).tags
        assert LEGACY_GENRE_ATOM not in tags
        assert tags["©gen"] == ["Pop; Rock"]

    def test_skipped_when_no_legacy_atom(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, genre="Pop")
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_legacy_genre_cleanup(["A/Singles/song.m4a"], lib, j, dry_run=False)
        assert outs[0].status == "SKIPPED"
        assert outs[0].reason == "kein Legacy-Atom"

    def test_skipped_when_no_canonical_atom(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p)
        _set_legacy_genre(p, "Pop")
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_legacy_genre_cleanup(["A/Singles/song.m4a"], lib, j, dry_run=False)
        assert outs[0].status == "SKIPPED"
        assert "würde Information verlieren" in outs[0].reason
        assert MP4(p).tags.get(LEGACY_GENRE_ATOM) is not None

    def test_safety_blocks_symlink(self, lib, tmp_path):
        real = tmp_path / "outside.m4a"
        _m4a(real, genre="Pop")
        _set_legacy_genre(real, "Pop")
        link = lib / "A" / "Singles" / "song.m4a"
        link.parent.mkdir(parents=True)
        link.symlink_to(real)
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_legacy_genre_cleanup(["A/Singles/song.m4a"], lib, j, dry_run=False)
        assert outs[0].status == "SKIPPED"
        assert "Safety" in outs[0].reason

    def test_audio_essence_unchanged(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, genre="Pop")
        _set_legacy_genre(p, "Pop")
        md5_before = _audio_md5(p)
        j = RepairJournal(lib / "j.jsonl")

        apply_legacy_genre_cleanup(["A/Singles/song.m4a"], lib, j, dry_run=False)
        assert _audio_md5(p) == md5_before

    def test_non_target_atoms_unchanged(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, genre="Pop", artist=["Bausa"])
        _set_legacy_genre(p, "Pop")
        j = RepairJournal(lib / "j.jsonl")

        apply_legacy_genre_cleanup(["A/Singles/song.m4a"], lib, j, dry_run=False)
        assert _read(p)["art"] == ["Bausa"]

    def test_rollback_on_audio_essence_mismatch(self, lib, monkeypatch):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, genre="Pop")
        _set_legacy_genre(p, "Pop")
        original_bytes = p.read_bytes()
        j = RepairJournal(lib / "j.jsonl")

        real_md5 = _exec._audio_essence_md5
        calls = {"n": 0}

        def _flaky(path):
            calls["n"] += 1
            if calls["n"] == 1:
                return real_md5(path)
            return "DIFFERENT-ESSENCE"

        monkeypatch.setattr(_exec, "_audio_essence_md5", _flaky)

        outs = apply_legacy_genre_cleanup(["A/Singles/song.m4a"], lib, j, dry_run=False)
        assert outs[0].status == "FAILED"
        assert p.read_bytes() == original_bytes


@requires_ffmpeg
class TestApplySetGenre:
    def test_dry_run_writes_nothing(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p)
        j = RepairJournal(lib / "j.jsonl")
        md5_before = _audio_md5(p)

        outs = apply_set_genre(
            ["A/Singles/song.m4a"], lib, j, target_genre="Pop; Rock", dry_run=True,
        )
        assert outs[0].status == "DRY_RUN"
        assert _audio_md5(p) == md5_before
        assert MP4(p).tags.get("©gen") is None

    def test_success_writes_canonical_and_removes_legacy(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, genre="Old")
        _set_legacy_genre(p, "Old")
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_set_genre(
            ["A/Singles/song.m4a"], lib, j, target_genre="Pop; Rock", dry_run=False,
        )
        assert outs[0].status == "SUCCESS"
        tags = MP4(p).tags
        assert tags["©gen"] == ["Pop; Rock"]
        assert LEGACY_GENRE_ATOM not in tags

    def test_only_if_missing_skips_when_genre_present(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, genre="Existing")
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_set_genre(
            ["A/Singles/song.m4a"], lib, j, target_genre="Pop",
            only_if_missing=True, dry_run=False,
        )
        assert outs[0].status == "SKIPPED"
        assert MP4(p).tags["©gen"] == ["Existing"]

    def test_only_if_missing_writes_when_genre_absent(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p)
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_set_genre(
            ["A/Singles/song.m4a"], lib, j, target_genre="Pop",
            only_if_missing=True, dry_run=False,
        )
        assert outs[0].status == "SUCCESS"
        assert MP4(p).tags["©gen"] == ["Pop"]

    def test_skipped_when_already_correct(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, genre="Pop")
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_set_genre(
            ["A/Singles/song.m4a"], lib, j, target_genre="Pop", dry_run=False,
        )
        assert outs[0].status == "SKIPPED"

    def test_safety_blocks_symlink(self, lib, tmp_path):
        real = tmp_path / "outside.m4a"
        _m4a(real)
        link = lib / "A" / "Singles" / "song.m4a"
        link.parent.mkdir(parents=True)
        link.symlink_to(real)
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_set_genre(
            ["A/Singles/song.m4a"], lib, j, target_genre="Pop", dry_run=False,
        )
        assert outs[0].status == "SKIPPED"
        assert "Safety" in outs[0].reason

    def test_audio_essence_unchanged(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p)
        md5_before = _audio_md5(p)
        j = RepairJournal(lib / "j.jsonl")

        apply_set_genre(["A/Singles/song.m4a"], lib, j, target_genre="Pop", dry_run=False)
        assert _audio_md5(p) == md5_before

    def test_non_target_atoms_unchanged(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, artist=["Bausa"])
        j = RepairJournal(lib / "j.jsonl")

        apply_set_genre(["A/Singles/song.m4a"], lib, j, target_genre="Pop", dry_run=False)
        assert _read(p)["art"] == ["Bausa"]

    def test_rollback_on_audio_essence_mismatch(self, lib, monkeypatch):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p)
        original_bytes = p.read_bytes()
        j = RepairJournal(lib / "j.jsonl")

        real_md5 = _exec._audio_essence_md5
        calls = {"n": 0}

        def _flaky(path):
            calls["n"] += 1
            if calls["n"] == 1:
                return real_md5(path)
            return "DIFFERENT-ESSENCE"

        monkeypatch.setattr(_exec, "_audio_essence_md5", _flaky)

        outs = apply_set_genre(
            ["A/Singles/song.m4a"], lib, j, target_genre="Pop", dry_run=False,
        )
        assert outs[0].status == "FAILED"
        assert p.read_bytes() == original_bytes


@requires_ffmpeg
class TestApplyArtistRename:
    """Manual Artist Editing (ARCH-032 Manual Metadata Editing v1, Auftrag
    Abschnitt 5-7/15) - bewusst getrennt von TestApplyArtistCasing oben:
    gleiche Multi-Artist-Tag-Semantik (normalize_values()), aber ein
    expliziter Nutzer-Zielwert statt eines Casing-Mappings, eigene
    issue_code/action-Labels."""

    def test_dry_run_writes_nothing(self, lib):
        p = lib / "Hardtekk Tutorial" / "Singles" / "song.m4a"
        _m4a(p, artist=["Hardtekk Tutorial"])
        j = RepairJournal(lib / "j.jsonl")
        md5_before = _audio_md5(p)

        outs = apply_artist_rename(
            ["Hardtekk Tutorial/Singles/song.m4a"], lib, j,
            old_artist="Hardtekk Tutorial", new_artist="Hardtekk Tutorial Records",
            dry_run=True,
        )
        assert outs[0].status == "DRY_RUN"
        assert _read(p)["art"] == ["Hardtekk Tutorial"]
        assert _audio_md5(p) == md5_before

    def test_success_renames_art_and_artists_freeform(self, lib):
        p = lib / "Macloud" / "Singles" / "song.m4a"
        _m4a(p, artist=["Macloud"], artists_ff=["Macloud"])
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_artist_rename(
            ["Macloud/Singles/song.m4a"], lib, j,
            old_artist="Macloud", new_artist="Miksu & Macloud", dry_run=False,
        )
        assert outs[0].status == "SUCCESS"
        assert outs[0].issue_code == "ARTIST_MANUAL_RENAME"
        assert outs[0].backup_path and Path(outs[0].backup_path).exists()
        tags = _read(p)
        assert tags["art"] == ["Miksu & Macloud"]
        assert tags["ff"] == ["Miksu & Macloud"]

    def test_skipped_when_tag_does_not_match_old_value(self, lib):
        """Tag-wert-getrieben (ARCH-031 B.8): eine Datei, deren
        tatsaechlicher Artist-Tag NICHT dem gewaehlten Ausgangswert
        entspricht, bleibt unangetastet."""
        p = lib / "Macloud" / "Singles" / "song.m4a"
        _m4a(p, artist=["Someone Else"])
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_artist_rename(
            ["Macloud/Singles/song.m4a"], lib, j,
            old_artist="Macloud", new_artist="Miksu & Macloud", dry_run=False,
        )
        assert outs[0].status == "SKIPPED"
        assert MP4(p).tags["©ART"] == ["Someone Else"]

    def test_identical_value_yields_no_changes(self, lib):
        p = lib / "Macloud" / "Singles" / "song.m4a"
        _m4a(p, artist=["Macloud"])
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_artist_rename(
            ["Macloud/Singles/song.m4a"], lib, j,
            old_artist="Macloud", new_artist="Macloud", dry_run=True,
        )
        assert outs[0].status == "SKIPPED"

    def test_safety_blocks_symlink(self, lib, tmp_path):
        real = tmp_path / "outside.m4a"
        _m4a(real, artist=["Macloud"])
        link = lib / "Macloud" / "Singles" / "song.m4a"
        link.parent.mkdir(parents=True)
        link.symlink_to(real)
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_artist_rename(
            ["Macloud/Singles/song.m4a"], lib, j,
            old_artist="Macloud", new_artist="Miksu & Macloud", dry_run=False,
        )
        assert outs[0].status == "SKIPPED"
        assert "Safety" in outs[0].reason

    def test_audio_essence_unchanged(self, lib):
        p = lib / "Macloud" / "Singles" / "song.m4a"
        _m4a(p, artist=["Macloud"])
        md5_before = _audio_md5(p)
        j = RepairJournal(lib / "j.jsonl")

        apply_artist_rename(
            ["Macloud/Singles/song.m4a"], lib, j,
            old_artist="Macloud", new_artist="Miksu & Macloud", dry_run=False,
        )
        assert _audio_md5(p) == md5_before

    def test_non_target_atoms_unchanged(self, lib):
        p = lib / "Macloud" / "Singles" / "song.m4a"
        _m4a(p, artist=["Macloud"], genre="Pop", album_artist="Someone Else")
        j = RepairJournal(lib / "j.jsonl")

        apply_artist_rename(
            ["Macloud/Singles/song.m4a"], lib, j,
            old_artist="Macloud", new_artist="Miksu & Macloud", dry_run=False,
        )
        tags = _read(p)
        assert tags["gen"] == ["Pop"]
        assert tags["aart"] == ["Someone Else"]

    def test_journal_entry_written_on_success(self, lib):
        p = lib / "Macloud" / "Singles" / "song.m4a"
        _m4a(p, artist=["Macloud"])
        jpath = lib / "j.jsonl"
        j = RepairJournal(jpath)

        apply_artist_rename(
            ["Macloud/Singles/song.m4a"], lib, j,
            old_artist="Macloud", new_artist="Miksu & Macloud", dry_run=False,
        )
        j.flush()
        assert jpath.exists()
        assert "ARTIST_MANUAL_RENAME" in jpath.read_text(encoding="utf-8")

    def test_rollback_on_audio_essence_mismatch(self, lib, monkeypatch):
        p = lib / "Macloud" / "Singles" / "song.m4a"
        _m4a(p, artist=["Macloud"])
        original_bytes = p.read_bytes()
        j = RepairJournal(lib / "j.jsonl")

        real_md5 = _exec._audio_essence_md5
        calls = {"n": 0}

        def _flaky(path):
            calls["n"] += 1
            if calls["n"] == 1:
                return real_md5(path)
            return "DIFFERENT-ESSENCE"

        monkeypatch.setattr(_exec, "_audio_essence_md5", _flaky)

        outs = apply_artist_rename(
            ["Macloud/Singles/song.m4a"], lib, j,
            old_artist="Macloud", new_artist="Miksu & Macloud", dry_run=False,
        )
        assert outs[0].status == "FAILED"
        assert p.read_bytes() == original_bytes


@requires_ffmpeg
class TestApplyTitleEdit:
    """Manual Title Editing (Auftrag Abschnitt 8/9) - IMMER track-
    spezifisch, KEIN TitleCleaner (der manuell eingegebene Zielwert ist
    die explizite Nutzerentscheidung, keine automatische Bereinigung)."""

    def test_dry_run_writes_nothing(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p)  # ©nam == "T" per _m4a()-Default
        j = RepairJournal(lib / "j.jsonl")
        md5_before = _audio_md5(p)

        outs = apply_title_edit(
            ["A/Singles/song.m4a"], lib, j, new_title="Bass im Blut 2026", dry_run=True,
        )
        assert outs[0].status == "DRY_RUN"
        assert MP4(p).tags["©nam"] == ["T"]
        assert _audio_md5(p) == md5_before

    def test_success_writes_new_title(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p)
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_title_edit(
            ["A/Singles/song.m4a"], lib, j, new_title="Bass im Blut 2026", dry_run=False,
        )
        assert outs[0].status == "SUCCESS"
        assert outs[0].issue_code == "TITLE_MANUAL_EDIT"
        assert outs[0].backup_path and Path(outs[0].backup_path).exists()
        assert MP4(p).tags["©nam"] == ["Bass im Blut 2026"]

    def test_skipped_when_already_correct(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p)
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_title_edit(["A/Singles/song.m4a"], lib, j, new_title="T", dry_run=False)
        assert outs[0].status == "SKIPPED"

    def test_no_automatic_title_cleanup_applied(self, lib):
        """Auftrag Abschnitt 8: KEIN TitleCleaner auf den manuell
        eingegebenen Wert - ein absichtlich "unsauberer" Titel (Marketing-
        Suffix, wie ihn der TitleCleaner sonst entfernen wuerde) wird
        unveraendert uebernommen."""
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p)
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_title_edit(
            ["A/Singles/song.m4a"], lib, j,
            new_title='"Bass im Blut" prod. XY', dry_run=False,
        )
        assert outs[0].status == "SUCCESS"
        assert MP4(p).tags["©nam"] == ['"Bass im Blut" prod. XY']

    def test_safety_blocks_symlink(self, lib, tmp_path):
        real = tmp_path / "outside.m4a"
        _m4a(real)
        link = lib / "A" / "Singles" / "song.m4a"
        link.parent.mkdir(parents=True)
        link.symlink_to(real)
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_title_edit(
            ["A/Singles/song.m4a"], lib, j, new_title="Neu", dry_run=False,
        )
        assert outs[0].status == "SKIPPED"
        assert "Safety" in outs[0].reason

    def test_audio_essence_unchanged(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p)
        md5_before = _audio_md5(p)
        j = RepairJournal(lib / "j.jsonl")

        apply_title_edit(["A/Singles/song.m4a"], lib, j, new_title="Neu", dry_run=False)
        assert _audio_md5(p) == md5_before

    def test_non_target_atoms_unchanged(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p, artist=["Bausa"], genre="Pop")
        j = RepairJournal(lib / "j.jsonl")

        apply_title_edit(["A/Singles/song.m4a"], lib, j, new_title="Neu", dry_run=False)
        tags = _read(p)
        assert tags["art"] == ["Bausa"]
        assert tags["gen"] == ["Pop"]

    def test_journal_entry_written_on_success(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p)
        jpath = lib / "j.jsonl"
        j = RepairJournal(jpath)

        apply_title_edit(["A/Singles/song.m4a"], lib, j, new_title="Neu", dry_run=False)
        j.flush()
        assert jpath.exists()
        assert "TITLE_MANUAL_EDIT" in jpath.read_text(encoding="utf-8")

    def test_rollback_on_audio_essence_mismatch(self, lib, monkeypatch):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p)
        original_bytes = p.read_bytes()
        j = RepairJournal(lib / "j.jsonl")

        real_md5 = _exec._audio_essence_md5
        calls = {"n": 0}

        def _flaky(path):
            calls["n"] += 1
            if calls["n"] == 1:
                return real_md5(path)
            return "DIFFERENT-ESSENCE"

        monkeypatch.setattr(_exec, "_audio_essence_md5", _flaky)

        outs = apply_title_edit(["A/Singles/song.m4a"], lib, j, new_title="Neu", dry_run=False)
        assert outs[0].status == "FAILED"
        assert p.read_bytes() == original_bytes


class TestReadCurrentTitle:
    def test_reads_title_tag(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p)
        assert read_current_title(p) == "T"

    def test_empty_when_no_title_tag(self, lib):
        p = lib / "A" / "Singles" / "song.m4a"
        _m4a(p)
        a = MP4(p)
        del a["©nam"]
        a.save()
        assert read_current_title(p) == ""


# ═════════════════════════════════════════════════════════════════════
# Manual Metadata Editing v2 — Album Edit + Album Artist Edit
# ═════════════════════════════════════════════════════════════════════


@requires_ffmpeg
class TestApplyAlbumEdit:
    """Album-Scope ist bereits server-seitig aufgeloest (Verzeichnis) -
    apply_album_edit() schreibt UNBEDINGT pro Datei im Scope (Auftrag
    §23: der Ordner kann inkonsistente ©alb-Werte enthalten, genau die
    sollen vereinheitlicht werden), skipt nur bei bereits korrektem Wert."""

    def test_dry_run_writes_nothing(self, lib):
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p, album="Album X")
        j = RepairJournal(lib / "j.jsonl")
        md5_before = _exec._audio_essence_md5(p)

        outs = apply_album_edit(
            ["Bausa/2020 - Album X/01.m4a"], lib, j, new_album="Album X (Deluxe)", dry_run=True,
        )
        assert outs[0].status == "DRY_RUN"
        assert MP4(p).tags["©alb"] == ["Album X"]
        assert _exec._audio_essence_md5(p) == md5_before

    def test_success_writes_new_album_for_all_targets(self, lib):
        p1 = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        p2 = lib / "Bausa" / "2020 - Album X" / "02.m4a"
        _m4a(p1, album="Album X")
        _m4a(p2, album="Album X")
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_album_edit(
            ["Bausa/2020 - Album X/01.m4a", "Bausa/2020 - Album X/02.m4a"], lib, j,
            new_album="Album X (Deluxe)", dry_run=False,
        )
        assert all(o.status == "SUCCESS" for o in outs)
        assert outs[0].issue_code == "ALBUM_MANUAL_EDIT"
        assert MP4(p1).tags["©alb"] == ["Album X (Deluxe)"]
        assert MP4(p2).tags["©alb"] == ["Album X (Deluxe)"]

    def test_inconsistent_album_tags_all_get_unified(self, lib):
        """Auftrag §23-Kernszenario: Ordner mit uneinheitlichen ©alb-
        Werten - Album Editing schreibt trotzdem ALLE Dateien im
        Verzeichnis-Scope, nicht nur die mit dem "mehrheitlichen" Wert."""
        p1 = lib / "Bausa" / "2025 - Album X" / "01.m4a"
        p2 = lib / "Bausa" / "2025 - Album X" / "02.m4a"
        p3 = lib / "Bausa" / "2025 - Album X" / "03.m4a"
        _m4a(p1, album="Album X")
        _m4a(p2, album="Album X")
        _m4a(p3, album="Album X (Deluxe)")  # bereits abweichend
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_album_edit(
            [
                "Bausa/2025 - Album X/01.m4a", "Bausa/2025 - Album X/02.m4a",
                "Bausa/2025 - Album X/03.m4a",
            ],
            lib, j, new_album="Album X (Remastered)", dry_run=False,
        )
        assert all(o.status == "SUCCESS" for o in outs)
        for p in (p1, p2, p3):
            assert MP4(p).tags["©alb"] == ["Album X (Remastered)"]

    def test_skipped_when_already_correct(self, lib):
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p, album="Album X")
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_album_edit(
            ["Bausa/2020 - Album X/01.m4a"], lib, j, new_album="Album X", dry_run=False,
        )
        assert outs[0].status == "SKIPPED"

    def test_safety_blocks_symlink(self, lib, tmp_path):
        real = tmp_path / "outside.m4a"
        _m4a(real, album="Album X")
        link = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        link.parent.mkdir(parents=True)
        link.symlink_to(real)
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_album_edit(
            ["Bausa/2020 - Album X/01.m4a"], lib, j, new_album="Neu", dry_run=False,
        )
        assert outs[0].status == "SKIPPED"
        assert "Safety" in outs[0].reason

    def test_audio_essence_unchanged(self, lib):
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p, album="Album X")
        md5_before = _exec._audio_essence_md5(p)
        j = RepairJournal(lib / "j.jsonl")

        apply_album_edit(["Bausa/2020 - Album X/01.m4a"], lib, j, new_album="Neu", dry_run=False)
        assert _exec._audio_essence_md5(p) == md5_before

    def test_non_target_atoms_unchanged(self, lib):
        """Tag-Invarianten (Auftrag §31): ©ART/aART/©nam bleiben
        unveraendert."""
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p, album="Album X", artist=["Bausa"], album_artist="Bausa", genre="Pop")
        j = RepairJournal(lib / "j.jsonl")

        apply_album_edit(["Bausa/2020 - Album X/01.m4a"], lib, j, new_album="Neu", dry_run=False)
        tags = MP4(p).tags
        assert tags["©ART"] == ["Bausa"]
        assert tags["aART"] == ["Bausa"]
        assert tags["©nam"] == ["T"]
        assert tags["©gen"] == ["Pop"]

    def test_journal_entry_written_on_success(self, lib):
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p, album="Album X")
        jpath = lib / "j.jsonl"
        j = RepairJournal(jpath)

        apply_album_edit(["Bausa/2020 - Album X/01.m4a"], lib, j, new_album="Neu", dry_run=False)
        j.flush()
        assert jpath.exists()
        assert "ALBUM_MANUAL_EDIT" in jpath.read_text(encoding="utf-8")

    def test_rollback_on_audio_essence_mismatch(self, lib, monkeypatch):
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p, album="Album X")
        original_bytes = p.read_bytes()
        j = RepairJournal(lib / "j.jsonl")

        real_md5 = _exec._audio_essence_md5
        calls = {"n": 0}

        def _flaky(path):
            calls["n"] += 1
            if calls["n"] == 1:
                return real_md5(path)
            return "DIFFERENT-ESSENCE"

        monkeypatch.setattr(_exec, "_audio_essence_md5", _flaky)

        outs = apply_album_edit(
            ["Bausa/2020 - Album X/01.m4a"], lib, j, new_album="Neu", dry_run=False,
        )
        assert outs[0].status == "FAILED"
        assert p.read_bytes() == original_bytes


@requires_ffmpeg
class TestApplyAlbumArtistEdit:
    """Auftrag §11/§13: schreibt ausschliesslich aART - ©ART/©alb/©nam
    bleiben garantiert unveraendert (Fingerprint-Diff erzwingt das)."""

    def test_dry_run_writes_nothing(self, lib):
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p, album_artist="Bausa")
        j = RepairJournal(lib / "j.jsonl")
        md5_before = _exec._audio_essence_md5(p)

        outs = apply_album_artist_edit(
            ["Bausa/2020 - Album X/01.m4a"], lib, j,
            new_album_artist="Bausa & Friends", dry_run=True,
        )
        assert outs[0].status == "DRY_RUN"
        assert MP4(p).tags["aART"] == ["Bausa"]
        assert _exec._audio_essence_md5(p) == md5_before

    def test_success_writes_only_album_artist(self, lib):
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p, album_artist="Bausa", artist=["Bausa"], album="Album X")
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_album_artist_edit(
            ["Bausa/2020 - Album X/01.m4a"], lib, j,
            new_album_artist="Bausa & Friends", dry_run=False,
        )
        assert outs[0].status == "SUCCESS"
        assert outs[0].issue_code == "ALBUM_ARTIST_MANUAL_EDIT"
        tags = MP4(p).tags
        assert tags["aART"] == ["Bausa & Friends"]
        # ©ART bleibt garantiert unveraendert (Auftrag §11/§13 - Kernregel):
        assert tags["©ART"] == ["Bausa"]
        assert tags["©alb"] == ["Album X"]
        assert tags["©nam"] == ["T"]

    def test_artist_tag_never_touched_even_when_identical_to_album_artist(self, lib):
        """Auftrag §11-Beispiel: ©ART == aART vor der Aenderung - nach
        Album-Artist-Edit bleibt ©ART trotzdem exakt der alte Wert."""
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p, artist=["Bausa"], album_artist="Bausa")
        j = RepairJournal(lib / "j.jsonl")

        apply_album_artist_edit(
            ["Bausa/2020 - Album X/01.m4a"], lib, j,
            new_album_artist="Bausa & Friends", dry_run=False,
        )
        tags = MP4(p).tags
        assert tags["©ART"] == ["Bausa"]
        assert tags["aART"] == ["Bausa & Friends"]

    def test_skipped_when_already_correct(self, lib):
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p, album_artist="Bausa & Friends")
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_album_artist_edit(
            ["Bausa/2020 - Album X/01.m4a"], lib, j,
            new_album_artist="Bausa & Friends", dry_run=False,
        )
        assert outs[0].status == "SKIPPED"

    def test_safety_blocks_symlink(self, lib, tmp_path):
        real = tmp_path / "outside.m4a"
        _m4a(real, album_artist="Bausa")
        link = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        link.parent.mkdir(parents=True)
        link.symlink_to(real)
        j = RepairJournal(lib / "j.jsonl")

        outs = apply_album_artist_edit(
            ["Bausa/2020 - Album X/01.m4a"], lib, j,
            new_album_artist="Neu", dry_run=False,
        )
        assert outs[0].status == "SKIPPED"
        assert "Safety" in outs[0].reason

    def test_audio_essence_unchanged(self, lib):
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p, album_artist="Bausa")
        md5_before = _exec._audio_essence_md5(p)
        j = RepairJournal(lib / "j.jsonl")

        apply_album_artist_edit(
            ["Bausa/2020 - Album X/01.m4a"], lib, j, new_album_artist="Neu", dry_run=False,
        )
        assert _exec._audio_essence_md5(p) == md5_before

    def test_journal_entry_written_on_success(self, lib):
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p, album_artist="Bausa")
        jpath = lib / "j.jsonl"
        j = RepairJournal(jpath)

        apply_album_artist_edit(
            ["Bausa/2020 - Album X/01.m4a"], lib, j, new_album_artist="Neu", dry_run=False,
        )
        j.flush()
        assert jpath.exists()
        assert "ALBUM_ARTIST_MANUAL_EDIT" in jpath.read_text(encoding="utf-8")

    def test_rollback_on_audio_essence_mismatch(self, lib, monkeypatch):
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p, album_artist="Bausa")
        original_bytes = p.read_bytes()
        j = RepairJournal(lib / "j.jsonl")

        real_md5 = _exec._audio_essence_md5
        calls = {"n": 0}

        def _flaky(path):
            calls["n"] += 1
            if calls["n"] == 1:
                return real_md5(path)
            return "DIFFERENT-ESSENCE"

        monkeypatch.setattr(_exec, "_audio_essence_md5", _flaky)

        outs = apply_album_artist_edit(
            ["Bausa/2020 - Album X/01.m4a"], lib, j, new_album_artist="Neu", dry_run=False,
        )
        assert outs[0].status == "FAILED"
        assert p.read_bytes() == original_bytes


class TestReadCurrentAlbumAndAlbumArtist:
    def test_reads_album_tag(self, lib):
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p, album="Album X")
        assert read_current_album(p) == "Album X"

    def test_empty_when_no_album_tag(self, lib):
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p)
        assert read_current_album(p) == ""

    def test_reads_album_artist_tag(self, lib):
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p, album_artist="Bausa")
        assert read_current_album_artist(p) == "Bausa"

    def test_empty_when_no_album_artist_tag(self, lib):
        p = lib / "Bausa" / "2020 - Album X" / "01.m4a"
        _m4a(p)
        assert read_current_album_artist(p) == ""


# ── META_TRACK_NUMBER_MISSING: Backfill nur fuer Standalone-Singles ──────


def _tn_cand(rel, *, album_context=False, status="OPEN"):
    return RepairCandidate(
        issue_code="META_TRACK_NUMBER_MISSING",
        action=RepairAction.TRACK_NUMBER_FIX,
        level=RepairLevel.SAFE_AUTOMATIC,
        severity="INFO",
        scope="file",
        path=rel,
        album_context=album_context,
        finding_status=status,
    )


def _trkn(path):
    return (MP4(path).tags or {}).get("trkn")


@requires_ffmpeg
def test_track_number_backfill_standalone_single_gets_1(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p, artist="A")
    md5_before = _audio_md5(p)
    j = RepairJournal(lib / "j.jsonl")
    oc = apply_level1([_tn_cand("A/Singles/2020 - x.m4a")], lib, j, dry_run=False)
    assert oc[0].status == "SUCCESS"
    assert _trkn(p) == [(1, 0)]
    assert _audio_md5(p) == md5_before
    assert _read(p)["art"] == ["A"]  # andere Atome unveraendert
    assert len(list((lib.parent / ".library_repair_backups").rglob("*.bak"))) == 1


@requires_ffmpeg
def test_track_number_backfill_dry_run_writes_nothing(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p)
    j = RepairJournal(lib / "j.jsonl")
    oc = apply_level1([_tn_cand("A/Singles/2020 - x.m4a")], lib, j, dry_run=True)
    assert oc[0].status == "DRY_RUN"
    assert oc[0].after == {"track_number": [(1, 0)]}
    assert _trkn(p) is None


@requires_ffmpeg
def test_track_number_backfill_album_context_is_skipped_file_untouched(lib):
    p = lib / "Compilations" / "Highontracks" / "x.m4a"
    _m4a(p)
    sha = p.read_bytes()
    j = RepairJournal(lib / "j.jsonl")
    oc = apply_level1(
        [_tn_cand("Compilations/Highontracks/x.m4a", album_context=True)],
        lib, j, dry_run=False,
    )
    assert oc[0].status == "SKIPPED"
    assert "album context" in oc[0].reason
    assert p.read_bytes() == sha
    assert not (lib.parent / ".library_repair_backups").exists()


@requires_ffmpeg
def test_track_number_backfill_unclear_album_context_is_skipped(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p)
    j = RepairJournal(lib / "j.jsonl")
    oc = apply_level1(
        [_tn_cand("A/Singles/2020 - x.m4a", album_context=None)], lib, j, dry_run=False
    )
    assert oc[0].status == "SKIPPED"
    assert _trkn(p) is None


@requires_ffmpeg
def test_track_number_backfill_accepted_finding_is_not_touched(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p)
    j = RepairJournal(lib / "j.jsonl")
    oc = apply_level1(
        [_tn_cand("A/Singles/2020 - x.m4a", status="FALSE_POSITIVE")],
        lib, j, dry_run=False,
    )
    assert oc[0].status == "SKIPPED"
    assert _trkn(p) is None


@requires_ffmpeg
def test_track_number_backfill_existing_trkn_is_not_overwritten(lib):
    p = lib / "A" / "Singles" / "2020 - x.m4a"
    _m4a(p)
    a = MP4(p)
    a["trkn"] = [(7, 12)]
    a.save()
    j = RepairJournal(lib / "j.jsonl")
    oc = apply_level1([_tn_cand("A/Singles/2020 - x.m4a")], lib, j, dry_run=False)
    assert oc[0].status == "SKIPPED"
    assert _trkn(p) == [(7, 12)]


def _mb_candidate(code, rel):
    return RepairCandidate(
        issue_code=code,
        action=RepairAction.EXTERNAL_ID_LOOKUP,
        level=RepairLevel.EXTERNAL_METADATA,
        severity="INFO",
        scope="file",
        path=rel,
    )


_MB_ALL = {
    "title": "Real Song",
    "artist": "Real Artist",
    "recording_id": "12345678-1234-1234-1234-1234567890ab",
    "artist_id": "12345678-1234-1234-1234-1234567890ab",
    "release_id": "abcdef01-2345-6789-abcd-ef0123456789",
    "release_group_id": "abcdef01-2345-6789-abcd-ef0123456789",
    "isrc": "DEA123456789",
}


def _tagged_song(lib):
    p = lib / "A" / "Singles" / "2020 - Real Song.m4a"
    _m4a(p)
    a = MP4(p)
    a["©ART"] = ["Real Artist"]
    a["©nam"] = ["Real Song"]
    a.save()
    return p


@requires_ffmpeg
def test_external_metadata_only_codes_writes_only_selected_field(lib):
    p = _tagged_song(lib)
    md5_before = _audio_md5(p)
    c = _mb_candidate("META_MB_RECORDING_MISSING", "A/Singles/2020 - Real Song.m4a")
    outcomes = apply_external_metadata(
        [c], lib, RepairJournal(lib / "j.jsonl"),
        mb_lookup=lambda ar, ti: _MB_ALL, dry_run=False,
        only_codes=frozenset({"META_MB_RECORDING_MISSING"}),
    )
    assert outcomes[0].status == "SUCCESS"
    t = MP4(p).tags
    assert "----:com.apple.iTunes:MusicBrainz Recording Id" in t
    for other in ("MusicBrainz Release Id", "MusicBrainz Artist Id",
                  "MusicBrainz Release Group Id", "ISRC"):
        assert f"----:com.apple.iTunes:{other}" not in t
    assert _audio_md5(p) == md5_before


@requires_ffmpeg
def test_external_metadata_only_codes_ignores_other_candidates(lib):
    p = _tagged_song(lib)
    calls = []
    c = _mb_candidate("META_ISRC_MISSING", "A/Singles/2020 - Real Song.m4a")
    outcomes = apply_external_metadata(
        [c], lib, RepairJournal(lib / "j.jsonl"),
        mb_lookup=lambda ar, ti: calls.append(1) or _MB_ALL, dry_run=False,
        only_codes=frozenset({"META_MB_RELEASE_MISSING"}),
    )
    assert outcomes == [] and not calls
    assert "----:com.apple.iTunes:ISRC" not in (MP4(p).tags or {})


@requires_ffmpeg
def test_external_metadata_three_codes_one_file_one_lookup(lib):
    _tagged_song(lib)
    calls = []
    cands = [
        _mb_candidate(code, "A/Singles/2020 - Real Song.m4a")
        for code in ("META_MB_RECORDING_MISSING", "META_MB_RELEASE_MISSING", "META_ISRC_MISSING")
    ]
    outcomes = apply_external_metadata(
        cands, lib, RepairJournal(lib / "j.jsonl"),
        mb_lookup=lambda ar, ti: calls.append(1) or _MB_ALL, dry_run=False,
    )
    assert len(calls) == 1 and len(outcomes) == 1 and outcomes[0].status == "SUCCESS"
