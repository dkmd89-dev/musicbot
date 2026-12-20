# -*- coding: utf-8 -*-
"""BPM-Referenz: Track-Zuordnung (ISRC, Artist+Titel+Version, Release+Laufzeit,
Vorschlag) mit Gegenbeispielen. Reine Funktionen, nur Testdaten."""

import time

from services.bpm import reference_csv as rcsv
from services.bpm import reference_matcher as rm
from services.bpm import reference_store as rstore

HEADER = "Title,Mix Name,Artists,Release,BPM,ISRC,Length"


def index_of(*rows):
    parsed = rcsv.parse_csv("\n".join([HEADER, *rows]) + "\n")
    assert not parsed.file_errors and not parsed.invalid_rows, [r.errors for r in parsed.invalid_rows]
    entries = {}
    for r in parsed.valid_rows:
        rid = rstore.ref_id_for(r.entry)
        entries[rid] = {**r.entry, "ref_id": rid}
    return rm.ReferenceIndex(entries), entries


def tr(artist="Artist", title="Song", album="Album", isrc=None, duration=None):
    return {"artist": artist, "title": title, "album": album, "isrc": isrc, "duration": duration}


def only(res):
    assert len(res.candidates) == 1
    return res.candidates[0]


class TestIsrc:
    def test_exact_isrc_wins_even_if_text_differs(self):
        idx, entries = index_of("Other Name,,Someone Else,Rel,128,DEABC2312345,5:00")
        res = rm.match_track(tr(title="Totally Different", isrc="de-abc-23-12345"), idx)
        assert (res.status, res.quality) == (rm.S_UNIQUE, rm.Q_ISRC)
        assert only(res).ref_id in entries

    def test_other_isrc_does_not_match_by_isrc(self):
        idx, _ = index_of("Song,,Artist,Rel,128,DEABC2312345,5:00")
        res = rm.match_track(tr(isrc="DEXYZ2399999"), idx)
        assert res.quality == rm.Q_VERSION   # faellt auf Artist+Titel zurueck, nicht auf ISRC


class TestArtistTitleVersion:
    def test_unique_match_is_unconfirmed_unique(self):
        idx, _ = index_of("Song,,Artist,Rel,128,,")
        res = rm.match_track(tr(), idx)
        assert (res.status, res.quality) == (rm.S_UNIQUE, rm.Q_VERSION)

    def test_original_mix_equals_plain_title(self):
        idx, _ = index_of("Song,Original Mix,Artist,Rel,128,,")
        assert rm.match_track(tr(), idx).status == rm.S_UNIQUE

    def test_namesake_tracks_by_other_artist_do_not_match(self):
        idx, entries = index_of("Song,,Other Artist,Rel,100,,", "Song,,Artist,Rel,128,,")
        res = rm.match_track(tr(artist="Artist"), idx)
        assert res.status == rm.S_UNIQUE and entries[only(res).ref_id]["bpm"] == 128.0

    def test_namesake_by_unrelated_artist_only_gives_no_unique(self):
        idx, _ = index_of("Song,,Someone Totally Else,Rel,100,,")
        res = rm.match_track(tr(artist="Artist"), idx)
        assert res.status != rm.S_UNIQUE

    def test_same_track_on_two_releases_is_ambiguous(self):
        idx, _ = index_of("Song,,Artist,Single,128,,", "Song,,Artist,Album,129,,")
        res = rm.match_track(tr(), idx)
        assert res.status == rm.S_AMBIGUOUS and len(res.candidates) == 2

    def test_featured_artist_partial_match(self):
        idx, _ = index_of("Song,,Artist & Gast,Rel,128,,")
        res = rm.match_track(tr(artist="Artist"), idx)
        assert res.status == rm.S_UNIQUE and only(res).artist_match == "partial"

    def test_spelling_variants_of_artist_and_title(self):
        idx, _ = index_of("Don't Stop,,Beyoncé,Rel,128,,")
        assert rm.match_track(tr(artist="Beyonce", title="Dont Stop"), idx).status == rm.S_UNIQUE

    def test_title_with_feat_and_version_in_brackets(self):
        idx, _ = index_of("Song,Radio Edit,Artist,Rel,128,,")
        assert rm.match_track(tr(title="Song (feat. Gast) [Radio Edit]"), idx).status == rm.S_UNIQUE


class TestVersions:
    def test_radio_edit_is_not_extended_mix(self):
        idx, _ = index_of("Song,Extended Mix,Artist,Rel,128,,")
        res = rm.match_track(tr(title="Song (Radio Edit)"), idx)
        assert res.status == rm.S_SUGGESTION and "andere Version" in res.candidates[0].note

    def test_remix_is_not_original(self):
        idx, _ = index_of("Song,Dj X Remix,Artist,Rel,128,,")
        assert rm.match_track(tr(title="Song"), idx).status == rm.S_SUGGESTION

    def test_matching_remix_matches(self):
        idx, _ = index_of("Song,Dj X Remix,Artist,Rel,128,,", "Song,,Artist,Rel,100,,")
        res = rm.match_track(tr(title="Song (Dj X Remix)"), idx)
        assert res.status == rm.S_UNIQUE and res.quality == rm.Q_VERSION

    def test_live_and_remaster_differ_from_studio(self):
        idx, _ = index_of("Song,Live,Artist,Rel,128,,")
        assert rm.match_track(tr(title="Song"), idx).status == rm.S_SUGGESTION
        idx, _ = index_of("Song,2011 Remaster,Artist,Rel,128,,")
        assert rm.match_track(tr(title="Song"), idx).status == rm.S_SUGGESTION


class TestReleaseDuration:
    def test_release_and_duration_when_version_differs(self):
        idx, _ = index_of("Song,Extended Mix,Artist,Album,128,,3:20")
        res = rm.match_track(tr(duration=200.8), idx)
        assert (res.status, res.quality) == (rm.S_UNIQUE, rm.Q_RELEASE)

    def test_duration_too_far_apart_is_only_suggestion(self):
        idx, _ = index_of("Song,Extended Mix,Artist,Album,128,,6:00")
        res = rm.match_track(tr(duration=200.0), idx)
        assert res.status == rm.S_SUGGESTION

    def test_different_release_is_not_matched_by_stage_three(self):
        idx, _ = index_of("Song,Extended Mix,Artist,Compilation,128,,3:20")
        assert rm.match_track(tr(duration=200.0), idx).status == rm.S_SUGGESTION

    def test_unknown_duration_never_matches_stage_three(self):
        idx, _ = index_of("Song,Extended Mix,Artist,Album,128,,3:20")
        assert rm.match_track(tr(duration=None), idx).status == rm.S_SUGGESTION


class TestSuggestionsAndExclusion:
    def test_typo_gives_suggestion_not_unique(self):
        idx, _ = index_of("Hold Me Closer,,Elton John,Rel,128,,")
        res = rm.match_track(tr(artist="Elton John", title="Hold Me Closr"), idx)
        assert (res.status, res.quality) == (rm.S_SUGGESTION, rm.Q_FUZZY)

    def test_unrelated_track_has_no_candidates(self):
        idx, _ = index_of("Hold Me Closer,,Elton John,Rel,128,,")
        assert rm.match_track(tr(artist="Zzz", title="Qqqq Wwww"), idx).status == rm.S_NONE

    def test_empty_index_and_missing_tags(self):
        idx = rm.ReferenceIndex({})
        assert rm.match_track(tr(), idx).status == rm.S_NONE
        idx, _ = index_of("Song,,Artist,Rel,128,,")
        assert rm.match_track({"artist": None, "title": None}, idx).status == rm.S_NONE

    def test_rejected_candidates_are_excluded(self):
        idx, entries = index_of("Song,,Artist,Single,128,,", "Song,,Artist,Album,129,,")
        first = sorted(entries)[0]
        res = rm.match_track(tr(), idx, exclude=frozenset({first}))
        assert res.status == rm.S_UNIQUE and only(res).ref_id != first

    def test_suggestions_are_capped(self):
        rows = [f"Hold Me Closer {chr(97 + i)},,Elton John,Rel,128,," for i in range(12)]
        idx, _ = index_of(*rows)
        res = rm.match_track(tr(artist="Elton John", title="Hold Me Closer"), idx)
        assert len(res.candidates) <= rm.MAX_SUGGESTIONS


def test_large_reference_set_is_fast_enough():
    rows = [f"Track Nummer {i},,Kuenstler {i % 400},Release {i % 50},{100 + i % 80},," for i in range(5000)]
    idx, _ = index_of(*rows)
    start = time.perf_counter()
    for i in range(704):
        rm.match_track(tr(artist=f"Kuenstler {i % 400}", title=f"Trakc Nummer {i}"), idx)
    assert time.perf_counter() - start < 20
