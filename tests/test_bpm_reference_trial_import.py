# -*- coding: utf-8 -*-
"""Kontrollierter Testimport der Arbeitsliste: Import und erneuter Import, Konflikte, falsche und
mehrdeutige Zuordnung, Dezimalkomma und Sonderzeichen, fehlende ISRC, Halb-/Doppeltempo und der
Nachweis, dass eine Test-M4A (SHA-256, mtime) und die Bestaetigungen unberuehrt bleiben.

Alles in temporaeren Verzeichnissen, ohne Netzwerk."""

import hashlib

import pytest

import services.bpm.reference_store as rstore
from config import Config
from services.bpm import reference_compare as rc
from services.bpm import reference_matcher as rm
from services.bpm import reference_provider as rprov
from services.bpm import reference_service as rsvc
from services.bpm import reference_worksheet as ws
from services.bpm import scanner
from services.bpm import service as bsvc
from tests.test_bpm_executor import make_m4a, requires_ffmpeg
from tests.test_bpm_reference_worksheet import entry, no_network, parse, sheet, track, worksheet_text  # noqa: F401


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path)
    return tmp_path


def do_import(text, policy="skip"):
    return rsvc.commit_csv_import(text, "t.csv", rstore.content_sha256(text), policy, "test")


def make(tracks, fill):
    return worksheet_text(tracks, [entry(t, 100.0, conf=0.5) for t in tracks], fill)


def match(index, **kw):
    return rm.match_track({"artist": "Artist", "title": "Song", **kw}, index)


def current_index():
    return rm.ReferenceIndex(rprov.active_entries(rstore.load_store()))


class TestImportAndReimport:
    def test_import_then_reimport_writes_nothing_new(self, data):
        ts = [track(1), track(2)]
        text = make(ts, {"id0001": {"beatport_bpm": "100,5"}, "id0002": {"beatport_bpm": "120"}})
        assert do_import(text)["added"] == 2
        again = do_import(text)
        assert again["written"] is False and again["already_present"] == 2
        assert len(rstore.load_store()["entries"]) == 2

    def test_decimal_comma_and_dot_both_work(self, data):
        ts = [track(1), track(2)]
        text = make(ts, {"id0001": {"beatport_bpm": "100,5"}, "id0002": {"beatport_bpm": "120.25"}})
        bpms = sorted(e["bpm"] for e in rcsv_entries(text))
        assert bpms == [100.5, 120.25]

    def test_changed_value_is_conflict_and_skipped_by_default(self, data):
        t = track(1)
        do_import(make([t], {"id0001": {"beatport_bpm": "100"}}))
        changed = make([t], {"id0001": {"beatport_bpm": "99"}})
        assert rsvc.preview_import(changed)["totals"]["conflict_existing"] == 1
        res = do_import(changed)
        assert res["written"] is False and res["skipped_conflicts"] == 1
        assert next(iter(rstore.load_store()["entries"].values()))["bpm"] == 100.0

    def test_duplicate_rows_in_file_are_reported_once(self, data):
        t = track(1)
        text = make([t], {"id0001": {"beatport_bpm": "100"}})
        lines = text.split("\r\n")
        doubled = "\r\n".join([lines[0], lines[1], lines[1], ""])
        totals = rsvc.preview_import(doubled)["totals"]
        assert totals["duplicate_in_file"] == 1 and totals["new"] == 1

    def test_special_characters_survive_import(self, data):
        t = track(1, artist="Mötley \"Crüe\"; Band", title="Größe, Teil 2")
        do_import(make([t], {"id0001": {"beatport_bpm": "100", "beatport_release": "Ünder; \"Release\""}}))
        e = next(iter(rstore.load_store()["entries"].values()))
        assert (e["artist"], e["title"], e["release"]) == ("Mötley \"Crüe\"; Band", "Größe, Teil 2", "Ünder; \"Release\"")


def rcsv_entries(text):
    from services.bpm import reference_csv as rcsv
    return [r.entry for r in rcsv.parse_csv(text).valid_rows]


class TestMatching:
    def test_missing_isrc_matches_on_artist_title_version_and_is_not_confirmed(self, data):
        t = track(1, artist="Artist", title="Song", isrc=None)
        do_import(make([t], {"id0001": {"beatport_bpm": "100"}}))
        m = match(current_index())
        assert (m.status, m.quality) == (rm.S_UNIQUE, rm.Q_VERSION)
        assert rstore.load_store()["decisions"] == {}, "Import bestaetigt nichts"

    def test_isrc_match_wins(self, data):
        t = track(1, artist="Other", title="Else", isrc="DEABC2300001")
        do_import(make([t], {"id0001": {"beatport_bpm": "100", "beatport_isrc": "DE-ABC-23-00001"}}))
        m = rm.match_track({"artist": "Nobody", "title": "Nothing", "isrc": "DEABC2300001"}, current_index())
        assert (m.status, m.quality) == (rm.S_UNIQUE, rm.Q_ISRC)

    def test_wrong_version_is_not_a_match(self, data):
        t = track(1, title="Song (Radio Edit)")
        do_import(make([t], {"id0001": {"beatport_bpm": "100", "beatport_version": "Extended Mix"}}))
        m = match(current_index(), title="Song (Radio Edit)")
        assert m.status != rm.S_UNIQUE
        assert match(current_index(), title="Song (Extended Mix)").status == rm.S_UNIQUE

    def test_wrong_artist_is_not_a_match(self, data):
        do_import(make([track(1)], {"id0001": {"beatport_bpm": "100"}}))
        assert match(current_index(), artist="Someone Else").status != rm.S_UNIQUE

    def test_two_releases_of_same_song_are_ambiguous_never_unique(self, data):
        a, b = track(1, title="Song"), track(2, title="Song")
        do_import(make([a, b], {"id0001": {"beatport_bpm": "100", "beatport_release": "R1"},
                                "id0002": {"beatport_bpm": "101", "beatport_release": "R2"}}))
        assert match(current_index()).status == rm.S_AMBIGUOUS
        assert rstore.load_store()["decisions"] == {}


class TestComparison:
    @pytest.mark.parametrize("ref,ess,perc,relation", [
        (100.0, 100.4, 100.6, rc.REL_MATCH),
        (102.0, 100.0, 100.0, rc.REL_SMALL),
        (50.0, 100.0, 99.0, rc.REL_HALF_DOUBLE),
        (200.0, 100.0, 100.0, rc.REL_HALF_DOUBLE),
        (130.0, 100.0, 100.0, rc.REL_OTHER),
    ])
    def test_relation(self, ref, ess, perc, relation):
        assert rc.compare(ref, ess, perc, None)["relation"] == relation


class TestNothingWritten:
    @requires_ffmpeg
    def test_test_m4a_is_unchanged_by_import_and_matching(self, data, tmp_path):
        root = tmp_path / "library"
        make_m4a(root / "A/one.m4a", tmpo=[90])
        p = root / "A/one.m4a"
        before = (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
        scan = scanner.scan_library(root)
        t = scan["tracks"][0]
        do_import(make([track(1)], {"id0001": {"beatport_bpm": "100"}}))
        do_import(make([track(1)], {"id0001": {"beatport_bpm": "100"}}))
        rm.match_track({"artist": t["artist"] or "A", "title": t["title"] or "one"}, current_index())
        after = (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
        assert after == before
        assert not (root / "A/one.m4a.bak").exists()
        assert scanner.scan_library(root)["tracks"][0]["existing_bpm"] == 90

    def test_import_has_no_write_path_for_tags(self):
        import inspect
        import services.bpm.reference_csv as a
        import services.bpm.reference_store as b
        import services.bpm.reference_worksheet as c
        for mod in (a, b, c):
            src = inspect.getsource(mod)
            assert "mutagen" not in src and "tmpo" not in src.replace("tmpo-", "")
