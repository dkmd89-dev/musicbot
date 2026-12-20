# -*- coding: utf-8 -*-
"""Arbeitsliste fuer die Beatport-Recherche: Auswahl, CSV-Format, Importkompatibilitaet
(Arbeitsblatt-Modus des Referenz-Importers) und Nachweis, dass keine Datei veraendert wird.

Scan und Cache sind synthetisch; fuer den Unveraendert-Nachweis liegen echte M4A-Dateien
in einem temporaeren Verzeichnis. Kein Netzwerk."""

import csv
import hashlib
import io
import socket

import pytest

import services.bpm.reference_store as rstore
from config import Config
from services.bpm import cache as bcache
from services.bpm import engine
from services.bpm import reference_csv as rcsv
from services.bpm import reference_service as rsvc
from services.bpm import reference_worksheet as ws
from services.bpm import scanner
from services.bpm import service as bsvc
from services.library_repair import bpm_repairs as bpm
from tests.test_bpm_executor import make_m4a, requires_ffmpeg

EMPTY_STORE = {"entries": {}, "decisions": {}, "imports": []}


def track(n, artist="Artist", title=None, isrc=None, duration=200.0, existing=100, rel=None):
    rel = rel or f"A/{n:02d}.m4a"
    return {"id": f"id{n:04d}", "rel": rel, "size": 1000 + n, "mtime_ns": 5000 + n, "artist": artist,
            "title": title or f"Song {n}", "album": "Album", "isrc": isrc, "duration": duration,
            "existing_state": "VALID", "existing_bpm": existing, "read_error": None}


def entry(t, primary, conf=3.0, secondary=None, cv=0.01, ok=True):
    return {"rel": t["rel"], "size": t["size"], "mtime_ns": t["mtime_ns"], "sha256": "0" * 64,
            "engine": engine.engine_id(), "revision": engine.ANALYSIS_REVISION,
            "analysed_at": "2026-12-20T00:00:00+00:00", "ok": ok, "error": None if ok else "kaputt",
            "raw": {"primary": primary, "confidence": conf, "secondary": primary if secondary is None else secondary,
                    "beat_cv": cv, "duration": 200.0} if ok else None}


def sheet(tracks, entries):
    return ws.build_worksheet({"tracks": tracks}, {e["rel"]: e for e in entries})


def parse(text):
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"), newline=""), delimiter=";"))


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("Netzwerkzugriff in der Arbeitsliste")
    monkeypatch.setattr(socket, "socket", refuse)


class TestSelection:
    def test_only_uncertain_tracks_are_exported(self):
        ts = [track(1), track(2), track(3), track(4), track(5)]
        es = [entry(ts[0], 100.0),                               # sicher
              entry(ts[1], 100.0, conf=0.8),                     # niedrige Confidence
              entry(ts[2], 100.0, secondary=50.0),               # Halb-/Doppeltempo
              entry(ts[3], 100.0, ok=False)]                     # fehlgeschlagen: keine Unsicherheit
        r = sheet(ts, es)  # ts[4] hat keinen Cache
        assert [x["track_id"] for x in r["rows"]] == ["id0002", "id0003"]
        assert r["summary"]["uncertain"] == 2
        assert r["summary"]["no_current_analysis"] == 1 and r["summary"]["failed"] == 1

    def test_stale_cache_is_not_used(self):
        t = track(1)
        e = entry(t, 100.0, conf=0.5)
        e["size"] += 1
        assert sheet([t], [e])["rows"] == []

    def test_duplicate_scan_path_exported_once(self):
        t = track(1)
        r = sheet([t, dict(t, id="other")], [entry(t, 100.0, conf=0.5)])
        assert len(r["rows"]) == 1 and r["summary"]["duplicate_path"] == 1

    def test_uses_current_scan_not_stale_state(self):
        t = track(1)
        e = entry(t, 100.0, conf=0.5)
        assert sheet([t], [e])["summary"]["uncertain"] == 1
        assert sheet([], [e])["summary"]["uncertain"] == 0


class TestRows:
    def test_analysis_values_and_flags(self):
        t = track(1, existing=107)
        r = sheet([t], [entry(t, 106.6, conf=0.79, secondary=80.12, cv=0.205)])["rows"][0]
        assert (r["existing_bpm"], r["essentia_bpm"], r["percival_bpm"]) == ("107", "106,60", "80,12")
        assert (r["confidence"], r["beat_spread"]) == ("0,79", "0,205")
        assert r["analysis_status"] == bpm.STATUS_LOW_CONFIDENCE
        assert r["match_status"] == ws.MATCH_NO_REFERENCE and r["review_status"] == "OPEN"
        assert r["track_path"] == "A/01.m4a" and r["duration"] == "3:20"

    def test_half_double_is_flagged(self):
        t = track(1, existing=90)
        r = sheet([t], [entry(t, 180.0, secondary=90.0)])["rows"][0]
        assert r["analysis_status"] == bpm.STATUS_HALF_DOUBLE and r["half_double"] == "ja"

    def test_existing_value_double_of_analysis_is_flagged(self):
        t = track(1, existing=200)
        r = sheet([t], [entry(t, 100.0, conf=0.5)])["rows"][0]
        assert r["half_double"] == "ja"

    def test_external_columns_are_empty(self):
        t = track(1)
        r = sheet([t], [entry(t, 100.0, conf=0.5)])["rows"][0]
        assert all(r[c] == "" for c in ("beatport_bpm", "beatport_version", "beatport_release", "beatport_isrc"))

    def test_missing_isrc_counted(self):
        a, b = track(1, isrc="DEABC2300001"), track(2, isrc=None)
        r = sheet([a, b], [entry(a, 100.0, conf=0.5), entry(b, 100.0, conf=0.5)])
        assert r["summary"]["without_isrc"] == 1
        assert r["rows"][0]["isrc"] == "DEABC2300001" and r["rows"][1]["isrc"] == ""

    def test_search_link_is_a_plain_encoded_link(self):
        t = track(1, artist="Björk & Co", title="Ü-Song (Radio Edit)")
        r = sheet([t], [entry(t, 100.0, conf=0.5)])["rows"][0]
        assert r["beatport_search_url"].startswith("https://www.beatport.com/search/tracks?q=")
        assert " " not in r["beatport_search_url"] and "&" not in r["beatport_search_url"].split("?q=")[1]
        assert r["title"] == "Ü-Song" and r["version"] == "Radio Edit"

    def test_versions_are_separated_and_marked(self):
        a, b = track(1, title="Song (Club Mix)"), track(2, title="Song (Radio Edit)")
        r = sheet([a, b], [entry(a, 100.0, conf=0.5), entry(b, 100.0, conf=0.5)])
        assert [x["version"] for x in r["rows"]] == ["Club Mix", "Radio Edit"]
        assert {x["match_status"] for x in r["rows"]} == {ws.MATCH_VERSION_CHECK}

    def test_same_artist_title_version_is_duplicate_key(self):
        a, b = track(1, title="Same"), track(2, title="Same")
        r = sheet([a, b], [entry(a, 100.0, conf=0.5), entry(b, 100.0, conf=0.5)])
        assert {x["match_status"] for x in r["rows"]} == {ws.MATCH_DUPLICATE_KEY}
        assert r["summary"]["duplicate_keys"] == 2


class TestCsvFormat:
    def test_excel_compatible_utf8_with_umlauts_and_special_characters(self):
        t = track(1, artist="Mötley; \"Crüe\"", title="Größe,\nZeile")
        text, _ = ws.build_csv_text({"tracks": [t]}, {t["rel"]: entry(t, 100.0, conf=0.5)})
        assert text.startswith("\ufeff") and "\r\n" in text
        row = parse(text)[0]
        assert row["artist"] == "Mötley; \"Crüe\"" and row["title"] == "Größe, Zeile"
        assert tuple(parse(text)[0].keys()) == ws.COLUMNS

    def test_required_columns_present(self):
        for c in ("track_path", "artist", "title", "version", "isrc", "duration", "existing_bpm", "essentia_bpm",
                  "percival_bpm", "confidence", "beat_spread", "beatport_search_url", "beatport_bpm",
                  "beatport_version", "beatport_release", "beatport_isrc", "match_status", "review_status"):
            assert c in ws.COLUMNS

    def test_formula_injection_is_guarded(self):
        t = track(1, artist="=cmd()", title="-1+1")
        row = parse(ws.build_csv_text({"tracks": [t]}, {t["rel"]: entry(t, 100.0, conf=0.5)})[0])[0]
        assert row["artist"] == "'=cmd()" and row["title"] == "'-1+1"

    def test_no_scan_gives_header_only(self):
        text, summary = ws.build_csv_text(None, {})
        assert parse(text) == [] and summary["uncertain"] == 0


def worksheet_text(tracks, entries, fill=None):
    """Arbeitsliste als Text; `fill` setzt beatport_*-Werte je track_id."""
    rows = sheet(tracks, entries)["rows"]
    for r in rows:
        r.update((fill or {}).get(r["track_id"], {}))
    return ws.render_csv(rows)


class TestImportCompatibility:
    def test_unfilled_sheet_is_valid_and_imports_nothing(self):
        t = track(1)
        pv = rsvc.preview_import(worksheet_text([t], [entry(t, 100.0, conf=0.5)]), "x", store=EMPTY_STORE)
        assert pv["valid"] and pv["worksheet"] and pv["unfilled"] == 1
        assert pv["totals"]["rows"] == 0 and pv["totals"]["invalid"] == 0

    def test_filled_rows_are_imported_with_beatport_values_only(self):
        t = track(1, artist="Björk", title="Größe", isrc="DEABC2300001", duration=200.0)
        text = worksheet_text([t], [entry(t, 100.0, conf=0.5)],
                              {"id0001": {"beatport_bpm": "98,5", "beatport_release": "Album X"}})
        parsed = rcsv.parse_csv(text)
        e = parsed.valid_rows[0].entry
        assert (e["artist"], e["title"], e["bpm"], e["release"]) == ("Björk", "Größe", 98.5, "Album X")
        assert e["isrc"] is None, "Bibliotheks-ISRC darf nie als Referenz-ISRC gelten"
        assert e["duration"] is None, "Bibliotheks-Laufzeit darf nie als Referenz-Laufzeit gelten"
        assert e["library_rel"] == "A/01.m4a" and e["version"] == ""
        assert parsed.unfilled == 0

    def test_only_filled_rows_count_others_are_unfilled(self):
        ts = [track(1), track(2)]
        text = worksheet_text(ts, [entry(t, 100.0, conf=0.5) for t in ts], {"id0002": {"beatport_bpm": "120"}})
        parsed = rcsv.parse_csv(text)
        assert len(parsed.valid_rows) == 1 and parsed.unfilled == 1 and not parsed.invalid_rows

    def test_invalid_user_value_is_reported_per_row(self):
        t = track(1)
        text = worksheet_text([t], [entry(t, 100.0, conf=0.5)], {"id0001": {"beatport_bpm": "abc"}})
        parsed = rcsv.parse_csv(text)
        assert len(parsed.invalid_rows) == 1 and "keine Zahl" in parsed.invalid_rows[0].errors[0]

    def test_beatport_isrc_is_used_and_library_version_is_not_inherited(self):
        t = track(1, title="Song (Radio Edit)")
        text = worksheet_text([t], [entry(t, 100.0, conf=0.5)],
                              {"id0001": {"beatport_bpm": "100", "beatport_isrc": "DE-ABC-23-00001"}})
        e = rcsv.parse_csv(text).valid_rows[0].entry
        assert e["isrc"] == "DEABC2300001"
        assert e["_version_norm"] == "", "Version kommt nur aus beatport_version"
        text = worksheet_text([t], [entry(t, 100.0, conf=0.5)],
                              {"id0001": {"beatport_bpm": "100", "beatport_version": "Radio Edit"}})
        assert rcsv.parse_csv(text).valid_rows[0].entry["_version_norm"] == "radio edit"

    def test_formula_guard_is_removed_on_import(self):
        t = track(1, artist="=Artist", title="Song")
        text = worksheet_text([t], [entry(t, 100.0, conf=0.5)], {"id0001": {"beatport_bpm": "100"}})
        assert rcsv.parse_csv(text).valid_rows[0].entry["artist"] == "=Artist"

    def test_other_csv_formats_are_unaffected(self):
        parsed = rcsv.parse_csv("Title,Mix Name,Artists,BPM,ISRC,Length\nSong,Radio Edit,Artist,120,DEABC2300001,3:30\n")
        e = parsed.valid_rows[0].entry
        assert not parsed.worksheet and e["isrc"] == "DEABC2300001" and e["duration"] == 210.0

    def test_version_mismatch_is_not_matched_by_title_alone(self):
        from services.bpm import reference_matcher as rm
        t = track(1, artist="Artist", title="Song (Radio Edit)")
        text = worksheet_text([t], [entry(t, 100.0, conf=0.5)], {"id0001": {"beatport_bpm": "100"}})
        e = rcsv.parse_csv(text).valid_rows[0].entry
        index = rm.ReferenceIndex({"r1": e})
        m = rm.match_track({"artist": "Artist", "title": "Song (Radio Edit)"}, index)
        assert m.status != rm.S_UNIQUE

    def test_duplicate_keys_become_ambiguous_never_unique(self):
        from services.bpm import reference_matcher as rm
        a, b = track(1, title="Same"), track(2, title="Same")
        text = worksheet_text([a, b], [entry(a, 100.0, conf=0.5), entry(b, 100.0, conf=0.5)],
                              {"id0001": {"beatport_bpm": "100", "beatport_release": "R1"},
                               "id0002": {"beatport_bpm": "100", "beatport_release": "R2"}})
        entries = {f"r{i}": r.entry for i, r in enumerate(rcsv.parse_csv(text).valid_rows)}
        m = rm.match_track({"artist": "Artist", "title": "Same"}, rm.ReferenceIndex(entries))
        assert m.status == rm.S_AMBIGUOUS


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestNoWrites:
    @requires_ffmpeg
    def test_script_leaves_m4a_files_untouched_and_writes_only_the_csv(self, tmp_path, monkeypatch):
        data = tmp_path / "data"
        data.mkdir()
        monkeypatch.setattr(Config, "DATA_DIR", data)
        root = tmp_path / "library"
        make_m4a(root / "A/one.m4a", tmpo=[90])
        scan = scanner.scan_library(root)
        scanner.save_scan(bsvc.scan_path(), scan)
        t = scan["tracks"][0]
        e = entry(t, 90.0, conf=0.4)
        bcache.save_cache(bsvc.cache_path(), {t["rel"]: e})
        before = {p: (sha(p), p.stat().st_mtime_ns) for p in root.rglob("*")if p.is_file()}
        data_before = {p.name for p in data.iterdir()}

        from scripts import bpm_reference_worksheet as script
        assert script.main([]) == 0
        out = data / ws.DEFAULT_FILENAME
        assert out.exists() and len(parse(out.read_text(encoding="utf-8"))) == 1
        assert {p: (sha(p), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()} == before
        assert {p.name for p in data.iterdir()} - data_before == {ws.DEFAULT_FILENAME}

    def test_script_does_not_overwrite_filled_sheet_without_force(self, tmp_path, monkeypatch):
        data = tmp_path / "data"
        data.mkdir()
        monkeypatch.setattr(Config, "DATA_DIR", data)
        t = track(1)
        scanner.save_scan(bsvc.scan_path(), {"scan_id": "s", "scanned_at": "x", "library_root": "/x", "tracks": [t],
                                             "counts": {}})
        bcache.save_cache(bsvc.cache_path(), {t["rel"]: entry(t, 100.0, conf=0.5)})
        out = data / ws.DEFAULT_FILENAME
        out.write_text(worksheet_text([t], [entry(t, 100.0, conf=0.5)], {"id0001": {"beatport_bpm": "99"}}),
                       encoding="utf-8")
        from scripts import bpm_reference_worksheet as script
        before = out.read_bytes()
        assert script.main([]) == 3 and out.read_bytes() == before
        assert script.main(["--force"]) == 0 and out.read_bytes() != before

    def test_script_without_scan_fails_cleanly(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Config, "DATA_DIR", tmp_path)
        from scripts import bpm_reference_worksheet as script
        assert script.main([]) == 2
