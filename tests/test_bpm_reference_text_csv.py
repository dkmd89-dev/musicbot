# -*- coding: utf-8 -*-
"""BPM-Referenz: Textnormalisierung, CSV-Validierung und BPM-Vergleich.
Reine Funktionen, nur Testdaten."""

import pytest

from services.bpm import reference_compare as rcmp
from services.bpm import reference_csv as rcsv
from services.bpm import reference_text as rt

HEADER = "Track URL,Title,Mix Name,Artists,Remixers,Label,Release,BPM,ISRC,Length,Release Date"


def csv_of(*rows, header=HEADER):
    return "\n".join([header, *rows]) + "\n"


class TestText:
    def test_title_split_version_and_featured(self):
        base, version, feat = rt.split_title("Song (feat. Gast) [Radio Edit]")
        assert (base, version, feat) == ("song", "radio edit", ["Gast"])

    def test_original_mix_equals_no_version(self):
        assert rt.title_key("Song", "Original Mix") == rt.title_key("Song")

    def test_trailing_dash_version(self):
        assert rt.split_title("Song - Extended Mix")[:2] == ("song", "extended mix")

    def test_non_version_parenthesis_stays_in_title(self):
        assert rt.split_title("Song (Intro)")[0] == "song intro"

    def test_mix_column_beats_title_version(self):
        assert rt.title_key("Song (Radio Edit)", "Extended Mix")[1] == "extended mix"

    def test_artist_set_and_relation(self):
        a = rt.artist_set("Makko & Okfella")
        assert a == rt.artist_set("okfella, MAKKO")
        assert rt.artist_relation(rt.artist_set("Makko"), a) == "partial"
        assert rt.artist_relation(a, a) == "exact"
        assert rt.artist_relation(rt.artist_set("Makko"), rt.artist_set("Souly")) is None

    def test_accents_and_punctuation_are_ignored(self):
        assert rt.norm_text("Ünïcode – Don’t Stop!") == "unicode dont stop"

    @pytest.mark.parametrize("raw,expected", [("DE-ABC-23-12345", "DEABC2312345"), ("de abc 2312345", "DEABC2312345"),
                                               ("kaputt", None), ("", None), (None, None)])
    def test_isrc(self, raw, expected):
        assert rt.norm_isrc(raw) == expected

    @pytest.mark.parametrize("raw,expected", [("3:45", 225.0), ("1:02:03", 3723.0), ("225", 225.0),
                                               ("225,5", 225.5), ("abc", None), ("", None), ("-5", None), ("0", None)])
    def test_duration(self, raw, expected):
        assert rt.parse_duration(raw) == expected


class TestCsv:
    GOOD = "https://www.beatport.com/track/x/1,Song,Extended Mix,Artist A,,Label,Rel,128,DEABC2312345,5:00,2023-05-01"

    def test_parses_beatport_columns(self):
        res = rcsv.parse_csv(csv_of(self.GOOD))
        assert not res.file_errors and len(res.valid_rows) == 1
        e = res.valid_rows[0].entry
        assert (e["artist"], e["title"], e["version"], e["bpm"]) == ("Artist A", "Song", "Extended Mix", 128.0)
        assert e["isrc"] == "DEABC2312345" and e["duration"] == 300.0 and e["release_date"] == "2023-05-01"
        assert e["url"].startswith("https://www.beatport.com/")
        assert e["source"] == rcsv.SOURCE_ID and "manuell" in e["source_name"]

    def test_semicolon_decimal_comma_and_bom(self):
        text = "\ufeffartist;title;bpm\nA;T;127,5\n"
        res = rcsv.parse_csv(text)
        assert res.delimiter == ";" and res.valid_rows[0].entry["bpm"] == 127.5

    @pytest.mark.parametrize("bpm,fragment", [("0", "ausserhalb"), ("500", "ausserhalb"), ("39.9", "ausserhalb"),
                                              ("abc", "keine Zahl"), ("", "fehlt"), ("nan", "endliche"), ("inf", "endliche")])
    def test_invalid_bpm_rows_are_reported_individually(self, bpm, fragment):
        res = rcsv.parse_csv(csv_of(f",Song,,Artist,,,,{bpm},,,", self.GOOD))
        assert len(res.invalid_rows) == 1 and len(res.valid_rows) == 1
        assert res.invalid_rows[0].line == 2
        assert any(fragment in e for e in res.invalid_rows[0].errors)

    def test_missing_artist_or_title(self):
        res = rcsv.parse_csv(csv_of(",,,Artist,,,,128,,,", ",Song,,,,,,128,,,"))
        assert len(res.invalid_rows) == 2
        assert "Titel fehlt" in res.invalid_rows[0].errors and "Artist fehlt" in res.invalid_rows[1].errors

    def test_warnings_do_not_invalidate_row(self):
        res = rcsv.parse_csv(csv_of("http://evil.example/x,Song,,Artist,,,,128,KAPUTT,xx,gestern"))
        row = res.valid_rows[0]
        assert row.entry["url"] is None and row.entry["isrc"] is None and row.entry["duration"] is None
        assert len(row.warnings) == 4

    @pytest.mark.parametrize("url", ["javascript:alert(1)", "http://www.beatport.com/x",
                                     "https://beatport.com.evil.example/x", "https://evilbeatport.com/x"])
    def test_only_https_beatport_links_survive(self, url):
        row = rcsv.parse_csv(csv_of(f"{url},Song,,Artist,,,,128,,,")).valid_rows[0]
        assert row.entry["url"] is None

    @pytest.mark.parametrize("text,fragment", [("", "leer"), ("   \n", "leer"), ("a,b\n1,2\n", "Pflichtspalte"),
                                               ("artist,title\nA,T\n", "bpm"), ("artist,title,bpm\x00\n", "Binaer")])
    def test_broken_files(self, text, fragment):
        res = rcsv.parse_csv(text)
        assert res.file_errors and fragment in " ".join(res.file_errors) and not res.rows

    def test_too_many_rows(self, monkeypatch):
        monkeypatch.setattr(rcsv, "MAX_ROWS", 2)
        res = rcsv.parse_csv("artist,title,bpm\nA,T1,120\nA,T2,120\nA,T3,120\n")
        assert res.file_errors and not res.rows

    def test_short_rows_and_blank_lines(self):
        res = rcsv.parse_csv("artist,title,bpm\n\nA,T\nA,T2,130\n")
        assert len(res.invalid_rows) == 1 and len(res.valid_rows) == 1

    def test_not_a_string(self):
        assert rcsv.parse_csv(None).file_errors


class TestCompare:
    @pytest.mark.parametrize("ref,est,expected", [
        (128, 128.4, rcmp.REL_MATCH), (128, 127.2, rcmp.REL_MATCH), (128, 130.5, rcmp.REL_SMALL),
        (128, 64, rcmp.REL_HALF_DOUBLE), (64, 128.2, rcmp.REL_HALF_DOUBLE), (128, 96, rcmp.REL_OTHER),
        (128, None, None), (None, 128, None), (300, 128, None)])
    def test_pair(self, ref, est, expected):
        assert rcmp.pair_relation(ref, est) == expected

    def test_half_double_is_reported_never_corrected(self):
        out = rcmp.compare(130, 65.0, 65.1, None)
        assert out["relation"] == rcmp.REL_HALF_DOUBLE and "Keine automatische Korrektur" in out["note"]
        assert out["delta_bpm"] == 65.0

    def test_per_estimator_and_percival_fallback(self):
        out = rcmp.compare(120, None, 120.2, 60.0)
        assert out["relation"] == rcmp.REL_MATCH
        assert out["per_estimator"] == {"essentia": None, "percival": rcmp.REL_MATCH, "second": rcmp.REL_HALF_DOUBLE}

    def test_not_comparable_without_estimates(self):
        assert rcmp.compare(120, None, None, 120)["relation"] == rcmp.REL_NOT_COMPARABLE
