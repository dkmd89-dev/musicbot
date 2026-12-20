# -*- coding: utf-8 -*-
"""BPM-Referenz: Scanner-Felder, Import, Zuordnung, Vergleich, Abbruch/Wiederaufnahme
und Nachweis, dass weder Bibliothek noch Analyse/Cache/Scan veraendert werden.

Echte M4A-Dateien in einem temporaeren Verzeichnis, kein Netzwerk."""

import hashlib
import json
import socket
from pathlib import Path

import pytest
from mutagen.mp4 import MP4

import services.bpm.reference_store as rstore
from config import Config
from services.bpm import cache as bcache
from services.bpm import reference_matcher as rm
from services.bpm import reference_provider as rprov
from services.bpm import reference_service as rsvc
from services.bpm import scanner
from services.bpm import service as bsvc
from tests.test_bpm_apply_service import cache_entry
from tests.test_bpm_executor import make_m4a, requires_ffmpeg

pytestmark = requires_ffmpeg
HEADER = "Title,Mix Name,Artists,Release,BPM,ISRC,Length,Track URL"


def tag(path, artist, title, album="Album", isrc=None):
    a = MP4(path)
    a["\xa9ART"], a["\xa9nam"], a["\xa9alb"] = [artist], [title], [album]
    if isrc:
        a["----:com.apple.iTunes:ISRC"] = [isrc.encode()]
    a.save()


def csv_text(*rows):
    return "\n".join([HEADER, *rows]) + "\n"


def do_import(text, policy="skip"):
    return rsvc.commit_csv_import(text, "ref.csv", rstore.content_sha256(text), policy, "test")


def fingerprints(root):
    return {str(p): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns) for p in root.rglob("*.m4a")}


@pytest.fixture
def env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(Config, "DATA_DIR", data)
    root = tmp_path / "library"
    make_m4a(root / "A/open1.m4a"); tag(root / "A/open1.m4a", "Artist A", "Song One", isrc="DE-ABC-23-00001")
    make_m4a(root / "A/open2.m4a"); tag(root / "A/open2.m4a", "Artist B", "Song Two")
    make_m4a(root / "A/open3.m4a", tmpo=[0]); tag(root / "A/open3.m4a", "Artist C", "Song Three")
    make_m4a(root / "A/valid.m4a", tmpo=[90]); tag(root / "A/valid.m4a", "Artist D", "Song Four")
    scan = scanner.scan_library(root)
    scanner.save_scan(bsvc.scan_path(), scan)
    cache = {
        "A/open1.m4a": cache_entry("A/open1.m4a", root / "A/open1.m4a", 128.2),
        "A/open2.m4a": cache_entry("A/open2.m4a", root / "A/open2.m4a", 65.0),
    }
    bcache.save_cache(bsvc.cache_path(), cache)

    class E:
        pass

    e = E()
    e.root, e.data, e.scan, e.cache = root, data, scan, cache
    e.ids = {t["rel"].split("/")[-1][:-4]: t["id"] for t in scan["tracks"]}
    return e


def view(env):
    return rsvc.build_reference_view(scanner.load_scan(bsvc.scan_path()), bcache.load_cache(bsvc.cache_path()),
                                     rstore.load_store())


def row(env, name):
    return next(r for r in view(env)["rows"] if r["track_id"] == env.ids[name])


class TestScanner:
    def test_scan_reads_isrc_and_duration(self, env):
        t = {x["rel"]: x for x in env.scan["tracks"]}
        assert t["A/open1.m4a"]["isrc"] == "DEABC2300001"
        assert t["A/open2.m4a"]["isrc"] is None
        assert 1.5 < t["A/open1.m4a"]["duration"] < 2.5

    def test_invalid_isrc_is_ignored(self, env):
        tag(env.root / "A/open2.m4a", "Artist B", "Song Two", isrc="KEINE-ISRC")
        t = {x["rel"]: x for x in scanner.scan_library(env.root)["tracks"]}
        assert t["A/open2.m4a"]["isrc"] is None


class TestView:
    def test_only_open_tracks_are_listed(self, env):
        v = view(env)
        assert v["scanned"] and v["scan_has_isrc"] and v["open_tracks"] == 3
        assert {r["rel"] for r in v["rows"]} == {"A/open1.m4a", "A/open2.m4a", "A/open3.m4a"}

    def test_no_scan_is_reported(self, env):
        v = rsvc.build_reference_view(None, {}, rstore.empty_store())
        assert v == {"scanned": False, "scan_id": None, "scan_has_isrc": False, "rows": [],
                     "groups": {c: 0 for c in rsvc.FILTER_CLASSES}, "open_tracks": 0}

    def test_no_reference_data_yet(self, env):
        r = row(env, "open1")
        assert r["reference"] is None and r["comparison"]["relation"] == "NO_REFERENCE"
        assert r["filter_class"] == rsvc.F_NONE
        assert r["analysis"]["essentia"] == 128.2

    def test_missing_analysis_is_not_comparable(self, env):
        do_import(csv_text("Song Three,,Artist C,Album,120,,,"))
        r = row(env, "open3")
        assert r["analysis"] is None and r["comparison"]["relation"] == "NOT_COMPARABLE"
        assert r["filter_class"] == rsvc.F_NOT_COMPARABLE


class TestImportAndMatch:
    def test_isrc_match_is_unique_but_unconfirmed(self, env):
        do_import(csv_text("Anderer Titel,,Anderer Artist,Rel,128,DEABC2300001,,https://www.beatport.com/track/x/1"))
        r = row(env, "open1")
        a = r["assignment"]
        assert (a["status"], a["quality"], a["confirmed"]) == ("UNIQUE", "ISRC_EXACT", False)
        assert r["reference"]["url"].startswith("https://www.beatport.com/")
        assert r["reference"]["source_name"].endswith("(manueller CSV-Import)")
        assert r["comparison"]["relation"] == "MATCH" and r["filter_class"] == rsvc.F_MATCH

    def test_half_double_is_shown_but_nothing_is_corrected(self, env):
        before = bsvc.build_row(env.scan["tracks"][1], env.cache["A/open2.m4a"])
        do_import(csv_text("Song Two,,Artist B,Album,130,,,"))
        r = row(env, "open2")
        assert r["comparison"]["relation"] == "HALF_DOUBLE" and r["filter_class"] == rsvc.F_HALF_DOUBLE
        assert "Keine automatische Korrektur" in r["comparison"]["note"]
        after = bsvc.build_row(env.scan["tracks"][1], env.cache["A/open2.m4a"])
        assert before == after   # Analyse-Entscheidung und Schreibvorschlag unveraendert

    def test_ambiguous_match_is_not_used_for_comparison(self, env):
        do_import(csv_text("Song One,,Artist A,Single,128,,,", "Song One,,Artist A,Album,100,,,"))
        r = row(env, "open1")
        assert r["assignment"]["status"] == "AMBIGUOUS" and len(r["assignment"]["candidates"]) == 2
        assert r["reference"] is None and r["comparison"]["relation"] == "AMBIGUOUS_REFERENCE"
        assert r["filter_class"] == rsvc.F_AMBIGUOUS

    def test_suggestion_is_not_used_for_comparison(self, env):
        do_import(csv_text("Song One,Extended Mix,Artist A,Other,128,,9:00,"))
        r = row(env, "open1")
        assert r["assignment"]["status"] == "SUGGESTION" and r["reference"] is None
        assert r["filter_class"] == rsvc.F_SUGGESTION

    def test_group_counts(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128,,,", "Song Two,,Artist B,Album,130,,,"))
        g = view(env)["groups"]
        assert g[rsvc.F_MATCH] == 1 and g[rsvc.F_HALF_DOUBLE] == 1 and g[rsvc.F_NONE] == 1


class TestDecisions:
    def pick(self, env, name, action, ref_id=None):
        return rsvc.set_link(scanner.load_scan(bsvc.scan_path()), bcache.load_cache(bsvc.cache_path()),
                             env.ids[name], action, ref_id, "test")

    def test_confirm_one_of_ambiguous(self, env):
        do_import(csv_text("Song One,,Artist A,Single,128,,,", "Song One,,Artist A,Album,100,,,"))
        cands = row(env, "open1")["assignment"]["candidates"]
        chosen = next(c for c in cands if c["bpm"] == 128.0)
        self.pick(env, "open1", "confirm", chosen["ref_id"])
        r = row(env, "open1")
        assert r["assignment"]["status"] == "CONFIRMED" and r["assignment"]["confirmed"]
        assert r["assignment"]["quality"] == "ARTIST_TITLE_VERSION"
        assert r["reference"]["bpm"] == 128.0 and r["comparison"]["relation"] == "MATCH"

    def test_reject_removes_candidate_and_clear_restores(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128,,,"))
        ref = row(env, "open1")["assignment"]["candidates"][0]["ref_id"]
        self.pick(env, "open1", "reject", ref)
        r = row(env, "open1")
        assert r["assignment"]["status"] == "NONE" and r["assignment"]["rejected"] == 1
        self.pick(env, "open1", "clear")
        assert row(env, "open1")["assignment"]["status"] == "UNIQUE"

    def test_confirming_a_suggestion_keeps_its_fuzzy_quality(self, env):
        do_import(csv_text("Song One,Extended Mix,Artist A,Other,128,,9:00,"))
        ref = row(env, "open1")["assignment"]["candidates"][0]["ref_id"]
        self.pick(env, "open1", "confirm", ref)
        assert row(env, "open1")["assignment"]["quality"] == "FUZZY_SUGGESTION"

    def test_confirming_unrelated_entry_is_manual(self, env):
        do_import(csv_text("Voellig Anders,,Wer Anders,Rel,128,,,"))
        ref = next(iter(rstore.load_store()["entries"]))
        self.pick(env, "open1", "confirm", ref)
        r = row(env, "open1")
        assert r["assignment"]["quality"] == "MANUAL" and r["reference"]["title"] == "Voellig Anders"

    def test_decision_survives_reload(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128,,,"))
        ref = row(env, "open1")["assignment"]["candidates"][0]["ref_id"]
        self.pick(env, "open1", "confirm", ref)
        assert json.loads(rstore.store_path().read_text())["decisions"][env.ids["open1"]]["confirmed"] == ref

    @pytest.mark.parametrize("track,action,ref", [("nope", "confirm", "x"), ("open1", "confirm", "unbekannt"),
                                                  ("open1", "reject", None), ("open1", "dance", None)])
    def test_invalid_requests_raise(self, env, track, action, ref):
        env.ids["nope"] = "gibtsnicht"
        with pytest.raises(rsvc.ReferenceLinkError):
            self.pick(env, track, action, ref)


class TestBulkConfirm:
    def bulk(self, env, items):
        return rsvc.bulk_confirm_matches(scanner.load_scan(bsvc.scan_path()), bcache.load_cache(bsvc.cache_path()),
                                         items, "test")

    def item(self, env, name):
        return {"track_id": env.ids[name], "ref_id": row(env, name)["assignment"]["candidates"][0]["ref_id"]}

    def test_confirms_unique_match_with_its_matching_quality(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128,,,"))
        res = self.bulk(env, [self.item(env, "open1")])
        assert res == {"requested": 1, "confirmed": 1, "skipped": []}
        r = row(env, "open1")
        assert r["assignment"]["status"] == "CONFIRMED" and r["assignment"]["quality"] == "ARTIST_TITLE_VERSION"

    def test_deviation_is_not_confirmed(self, env):
        do_import(csv_text("Song One,,Artist A,Album,140,,,"))
        assert row(env, "open1")["filter_class"] != "match"
        res = self.bulk(env, [self.item(env, "open1")])
        assert res["confirmed"] == 0 and rstore.load_store()["decisions"] == {}

    def test_half_double_is_not_confirmed(self, env):
        do_import(csv_text("Song One,,Artist A,Album,64,,,"))
        assert row(env, "open1")["filter_class"] == "half_double"
        assert self.bulk(env, [self.item(env, "open1")])["confirmed"] == 0

    def test_no_reference_and_unknown_items_are_skipped(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128,,,"))
        res = self.bulk(env, [{"track_id": env.ids["open2"], "ref_id": "x"}, {"track_id": "nope", "ref_id": "y"}])
        assert res["confirmed"] == 0 and len(res["skipped"]) == 2

    def test_valid_track_is_not_open_and_is_skipped(self, env):
        do_import(csv_text("Song Four,,Artist D,Album,90,,,"))
        entry = next(iter(rstore.load_store()["entries"]))
        res = self.bulk(env, [{"track_id": env.ids["valid"], "ref_id": entry}])
        assert res["confirmed"] == 0 and rstore.load_store()["decisions"] == {}

    def test_already_confirmed_is_skipped_and_changes_nothing(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128,,,"))
        it = self.item(env, "open1")
        self.bulk(env, [it])
        before = rstore.store_path().read_bytes()
        assert self.bulk(env, [it])["confirmed"] == 0
        assert rstore.store_path().read_bytes() == before

    def test_ambiguous_is_never_confirmed(self, env):
        do_import(csv_text("Song One,,Artist A,Single,128,,,", "Song One,,Artist A,Album,128,,,"))
        assert row(env, "open1")["assignment"]["status"] == "AMBIGUOUS"
        cand = row(env, "open1")["assignment"]["candidates"][0]["ref_id"]
        assert self.bulk(env, [{"track_id": env.ids["open1"], "ref_id": cand}])["confirmed"] == 0

    def test_rejected_entry_is_not_resurrected(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128,,,"))
        it = self.item(env, "open1")
        rsvc.set_link(scanner.load_scan(bsvc.scan_path()), bcache.load_cache(bsvc.cache_path()),
                      it["track_id"], "reject", it["ref_id"], "test")
        assert self.bulk(env, [it])["confirmed"] == 0
        assert rstore.load_store()["decisions"][it["track_id"]]["confirmed"] is None

    def test_many_items_are_written_in_one_save(self, env, monkeypatch):
        do_import(csv_text("Song One,,Artist A,Album,128,,,", "Song Two,,Artist B,Album,65,,,"))
        calls = []
        real = rstore.save_store
        monkeypatch.setattr(rstore, "save_store", lambda *a, **k: (calls.append(1), real(*a, **k))[1])
        res = self.bulk(env, [self.item(env, "open1"), self.item(env, "open2")])
        assert res["confirmed"] == 2 and len(calls) == 1

    def test_too_many_items_are_refused(self, env):
        with pytest.raises(rsvc.ReferenceLinkError):
            self.bulk(env, [{"track_id": str(i), "ref_id": "x"} for i in range(rsvc.MAX_BULK_ITEMS + 1)])

    def test_store_write_error_leaves_store_unchanged(self, env, monkeypatch):
        do_import(csv_text("Song One,,Artist A,Album,128,,,"))
        it = self.item(env, "open1")
        before = rstore.store_path().read_bytes()
        monkeypatch.setattr(rstore, "save_store", lambda *a, **k: (_ for _ in ()).throw(OSError("voll")))
        with pytest.raises(OSError):
            self.bulk(env, [it])
        assert rstore.store_path().read_bytes() == before

    def test_music_files_are_not_touched(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128,,,"))
        before = fingerprints(env.root)
        self.bulk(env, [self.item(env, "open1")])
        assert fingerprints(env.root) == before


class TestPlanReferenceApply:
    def confirm(self, env, name):
        r = row(env, name)
        rsvc.set_link(scanner.load_scan(bsvc.scan_path()), bcache.load_cache(bsvc.cache_path()),
                      env.ids[name], "confirm", r["assignment"]["candidates"][0]["ref_id"], "test")

    def plan(self, env, names, limit=500):
        return rsvc.plan_reference_apply(scanner.load_scan(bsvc.scan_path()), bcache.load_cache(bsvc.cache_path()),
                                         rstore.load_store(), [env.ids.get(n, n) for n in names], limit)

    def test_confirmed_match_plans_the_analysis_candidate_not_the_reference_value(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128.4,,,"))
        self.confirm(env, "open1")
        assert row(env, "open1")["reference_apply"] == 128
        assert self.plan(env, ["open1"])["items"] == [{"track_id": env.ids["open1"], "new_bpm": 128}]

    def test_small_deviation_plans_the_reference_value(self, env):
        do_import(csv_text("Song One,,Artist A,Album,130,,,"))               # Analyse 128.2, Kandidat 128
        self.confirm(env, "open1")
        r = row(env, "open1")
        assert r["comparison"]["relation"] == "SMALL_DEVIATION" and r["reference_apply"] == 130
        assert self.plan(env, ["open1"])["items"] == [{"track_id": env.ids["open1"], "new_bpm": 130}]

    def test_other_deviation_is_not_planned_even_when_confirmed(self, env):
        do_import(csv_text("Song One,,Artist A,Album,140,,,"))
        self.confirm(env, "open1")
        assert row(env, "open1")["comparison"]["relation"] == "OTHER_DEVIATION"
        assert row(env, "open1")["reference_apply"] is None

    def test_checker_follows_the_current_store_state(self, env):
        do_import(csv_text("Song One,,Artist A,Album,130,,,"))
        scan = scanner.load_scan(bsvc.scan_path())
        cache = bcache.load_cache(bsvc.cache_path())
        track = next(t for t in scan["tracks"] if t["id"] == env.ids["open1"])
        check = rsvc.reference_write_checker()
        assert check(track, cache.get(track["rel"])) is None              # nicht bestaetigt
        self.confirm(env, "open1")
        assert rsvc.reference_write_checker()(track, cache.get(track["rel"])) == 130
        valid = next(t for t in scan["tracks"] if t["id"] == env.ids["valid"])
        assert rsvc.reference_write_checker()(valid, cache.get(valid["rel"])) is None   # nicht offen

    def test_unconfirmed_deviation_and_half_double_are_not_planned(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128,,,", "Song Two,,Artist B,Album,130,,,"))
        assert row(env, "open1")["reference_apply"] is None            # nur UNIQUE, nicht bestaetigt
        self.confirm(env, "open2")                                      # 130 gegen 65.0: Doppeltempo, kein MATCH
        assert row(env, "open2")["comparison"]["relation"] == "HALF_DOUBLE"
        assert row(env, "open2")["reference_apply"] is None
        plan = self.plan(env, ["open1", "open2"])
        assert plan["items"] == [] and len(plan["skipped"]) == 2

    def test_track_without_current_analysis_is_not_planned(self, env):
        do_import(csv_text("Song Three,,Artist C,Album,100,,,"))
        self.confirm(env, "open3")
        assert row(env, "open3")["comparison"]["relation"] == "NOT_COMPARABLE"
        assert row(env, "open3")["reference_apply"] is None

    def test_valid_and_unknown_tracks_are_skipped_with_reason(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128,,,"))
        self.confirm(env, "open1")
        plan = self.plan(env, ["open1", "valid", "unbekannt", "open1"])
        assert [i["track_id"] for i in plan["items"]] == [env.ids["open1"]]       # doppelt zaehlt einmal
        assert {s["track_id"] for s in plan["skipped"]} == {env.ids["valid"], "unbekannt"}

    def test_limit_and_remaining(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128,,,", "Song Two,,Artist B,Album,65,,,"))
        self.confirm(env, "open1")
        self.confirm(env, "open2")
        plan = self.plan(env, ["open1", "open2"], limit=1)
        assert len(plan["items"]) == 1 and plan["remaining"] == 1

    def test_planning_writes_nothing(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128,,,"))
        self.confirm(env, "open1")
        files, store = fingerprints(env.root), rstore.store_path().read_bytes()
        scan_b, cache_b = bsvc.scan_path().read_bytes(), bsvc.cache_path().read_bytes()
        self.plan(env, ["open1"])
        assert fingerprints(env.root) == files and rstore.store_path().read_bytes() == store
        assert bsvc.scan_path().read_bytes() == scan_b and bsvc.cache_path().read_bytes() == cache_b


class TestImport:
    def test_preview_writes_nothing(self, env):
        text = csv_text("Song One,,Artist A,Album,128,,,", ",,,,abc,,,")
        pv = rsvc.preview_import(text, "ref.csv")
        assert pv["valid"] and pv["totals"]["new"] == 1 and pv["totals"]["invalid"] == 1
        assert pv["invalid_rows"][0]["line"] == 3 and not rstore.store_path().exists()

    def test_preview_of_broken_file(self, env):
        pv = rsvc.preview_import("nur,quatsch\n1,2\n")
        assert not pv["valid"] and pv["file_errors"]

    def test_commit_then_reimport_changes_nothing(self, env):
        text = csv_text("Song One,,Artist A,Album,128,,,", "Song Two,,Artist B,Album,130,,,")
        first = do_import(text)
        assert first["written"] and first["added"] == 2
        raw = rstore.store_path().read_bytes()
        second = do_import(text)
        assert second["written"] is False and second["added"] == 0 and second["already_present"] == 2
        assert rstore.store_path().read_bytes() == raw      # nichts geschrieben, nichts doppelt
        assert len(rstore.load_store()["imports"]) == 1

    def test_duplicate_rows_in_file(self, env):
        pv = rsvc.preview_import(csv_text("Song One,,Artist A,Album,128,,,", "Song One,,Artist A,Album,128,,,"))
        assert pv["totals"]["new"] == 1 and pv["totals"]["duplicate_in_file"] == 1
        assert do_import(csv_text("Song One,,Artist A,Album,128,,,", "Song One,,Artist A,Album,128,,,"))["added"] == 1

    def test_contradicting_rows_in_file_are_not_imported(self, env):
        text = csv_text("Song One,,Artist A,Album,128,,,", "Song One,,Artist A,Album,64,,,", "Song Two,,Artist B,Album,130,,,")
        pv = rsvc.preview_import(text)
        assert pv["totals"]["conflict_in_file"] == 2
        assert do_import(text)["added"] == 1 and len(rstore.load_store()["entries"]) == 1

    def test_conflict_with_existing_is_skipped_by_default(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128,,,"))
        text = csv_text("Song One,,Artist A,Album,100,,,")
        pv = rsvc.preview_import(text)
        assert pv["totals"]["conflict_existing"] == 1 and pv["conflicts"][0]["other_bpm"] == 128.0
        res = do_import(text)
        assert res["written"] is False and res["skipped_conflicts"] == 1
        assert next(iter(rstore.load_store()["entries"].values()))["bpm"] == 128.0

    def test_new_rows_are_imported_but_conflicts_never_overwrite_by_default(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128,,,"))
        res = do_import(csv_text("Song One,,Artist A,Album,100,,,", "Song Two,,Artist B,Album,130,,,"))
        assert res["written"] and res["added"] == 1 and res["replaced"] == 0 and res["skipped_conflicts"] == 1
        bpms = sorted(e["bpm"] for e in rstore.load_store()["entries"].values())
        assert bpms == [128.0, 130.0]

    def test_replace_requires_explicit_policy_and_keeps_history(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128,,,"))
        res = do_import(csv_text("Song One,,Artist A,Album,100,,,"), policy="replace")
        assert res["written"] and res["replaced"] == 1
        e = next(iter(rstore.load_store()["entries"].values()))
        assert e["bpm"] == 100.0 and e["history"][0]["bpm"] == 128.0

    def test_changed_content_is_rejected(self, env):
        text = csv_text("Song One,,Artist A,Album,128,,,")
        with pytest.raises(rsvc.ReferenceImportError) as exc:
            rsvc.commit_csv_import(text + "x", "f.csv", rstore.content_sha256(text), "skip", "t")
        assert exc.value.code == "REFERENCE_CONTENT_CHANGED" and not rstore.store_path().exists()

    def test_invalid_file_is_rejected(self, env):
        bad = "a,b\n1,2\n"
        with pytest.raises(rsvc.ReferenceImportError) as exc:
            rsvc.commit_csv_import(bad, "f.csv", rstore.content_sha256(bad), "skip", "t")
        assert exc.value.code == "REFERENCE_CSV_INVALID"

    def test_interrupted_import_leaves_store_untouched_and_can_resume(self, env, monkeypatch):
        first_text = csv_text("Song One,,Artist A,Album,128,,,")
        do_import(first_text)
        before = rstore.store_path().read_bytes()
        text = csv_text("Song One,,Artist A,Album,128,,,", "Song Two,,Artist B,Album,130,,,")

        def boom(*a, **k):
            raise OSError("Platte voll")

        with monkeypatch.context() as m:
            m.setattr(rstore, "write_json_atomic", boom)
            with pytest.raises(OSError):
                do_import(text)
        assert rstore.store_path().read_bytes() == before
        assert rstore.store_path().parent == env.data
        resumed = do_import(text)
        assert resumed["added"] == 1 and resumed["already_present"] == 1
        assert len(rstore.load_store()["entries"]) == 2

    def test_import_log_names_source_file_and_hash(self, env):
        text = csv_text("Song One,,Artist A,Album,128,,,")
        do_import(text)
        rec = rstore.load_store()["imports"][0]
        assert rec["filename"] == "ref.csv" and rec["sha256"] == rstore.content_sha256(text) and rec["imported_by"] == "test"
        e = next(iter(rstore.load_store()["entries"].values()))
        assert e["import_id"] == rec["import_id"] and e["imported_at"]


class TestSecondMethodAndProviders:
    def test_second_method_values_are_loaded_when_present(self, env):
        (env.data / "bpm_consistency_result.json").write_text(json.dumps({
            "sample": [{"rel": "A/open2.m4a", "second": 130.0, "second_consistency": 0.8}], "control": []}))
        do_import(csv_text("Song Two,,Artist B,Album,130,,,"))
        sm = rsvc.load_second_methods()
        v = rsvc.build_reference_view(scanner.load_scan(bsvc.scan_path()), bcache.load_cache(bsvc.cache_path()),
                                      rstore.load_store(), sm)
        r = next(x for x in v["rows"] if x["rel"] == "A/open2.m4a")
        assert r["analysis"]["second"] == 130.0
        assert r["comparison"]["per_estimator"]["second"] == "MATCH" and r["comparison"]["relation"] == "HALF_DOUBLE"

    def test_missing_second_method_file_is_fine(self, env):
        assert rsvc.load_second_methods() == {}

    def test_beatport_api_provider_is_disabled_and_makes_no_requests(self, env, monkeypatch):
        def no_network(*a, **k):
            raise AssertionError("Netzwerkzugriff nicht erlaubt")

        monkeypatch.setattr(socket.socket, "connect", no_network)
        status = {p["name"]: p for p in rprov.provider_status()}
        assert status["manual_csv"]["available"] and not status["beatport_api"]["available"]
        assert "Genehmigung" in status["beatport_api"]["reason"]
        with pytest.raises(rprov.ProviderUnavailableError):
            rprov.BeatportApiProvider().entries()
        do_import(csv_text("Song One,,Artist A,Album,128,,,"))
        assert view(env)["open_tracks"] == 3     # ganzer Ablauf ohne Netzwerk

    def test_overview_counts(self, env):
        do_import(csv_text("Song One,,Artist A,Album,128,,,"))
        ov = rsvc.build_reference_overview(scanner.load_scan(bsvc.scan_path()), bcache.load_cache(bsvc.cache_path()),
                                           rstore.load_store())
        assert ov["entries_total"] == 1 and ov["open_tracks"] == 3 and ov["sources"][0]["count"] == 1
        assert ov["imports"][0]["added"] == 1 and ov["confirmed"] == 0


class TestNothingElseChanges:
    def test_music_files_scan_cache_and_journal_stay_untouched(self, env):
        scan_raw = bsvc.scan_path().read_bytes()
        cache_raw = bsvc.cache_path().read_bytes()
        music = fingerprints(env.root)
        tmpo_before = {p: (MP4(p).tags or {}).get("tmpo") for p in env.root.rglob("*.m4a")}

        text = csv_text("Song One,,Artist A,Album,128,DEABC2300001,,", "Song Two,,Artist B,Album,130,,,",
                        "Song Two,,Artist B,Album,70,,,", ",,,,,,,")
        rsvc.preview_import(text)
        do_import(text)
        ref = row(env, "open1")["assignment"]["candidates"][0]["ref_id"]
        rsvc.set_link(scanner.load_scan(bsvc.scan_path()), bcache.load_cache(bsvc.cache_path()),
                      env.ids["open1"], "confirm", ref, "test")
        rsvc.set_link(scanner.load_scan(bsvc.scan_path()), bcache.load_cache(bsvc.cache_path()),
                      env.ids["open1"], "reject", ref, "test")
        view(env)

        assert fingerprints(env.root) == music
        assert {p: (MP4(p).tags or {}).get("tmpo") for p in env.root.rglob("*.m4a")} == tmpo_before
        assert bsvc.scan_path().read_bytes() == scan_raw and bsvc.cache_path().read_bytes() == cache_raw
        assert not (env.data / "library_repair_journal.jsonl").exists()
        assert {p.name for p in env.data.iterdir()} <= {"bpm_scan.json", "bpm_analysis_cache.json", "bpm_reference.json"}
        assert not list(env.root.parent.glob(".library_repair_backups*"))

    def test_existing_valid_value_is_not_part_of_the_view(self, env):
        do_import(csv_text("Song Four,,Artist D,Album,60,,,"))
        assert env.ids["valid"] not in {r["track_id"] for r in view(env)["rows"]}
