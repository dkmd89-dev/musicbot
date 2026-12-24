# tests/test_statistics_dashboard_data.py
# -*- coding: utf-8 -*-
"""Additive Felder für das Statistics-Dashboard: Höraktivität, heutige Songs,
Vorperiode, Tageszeit im Rückblick und Cover-Zuordnung über den Katalog."""

from __future__ import annotations

from datetime import datetime

import pytest

from services.music_intelligence.catalog import Catalog, Track, _to_track
from services.music_intelligence.covers import CoverIndex
from services.music_intelligence.durations import DurationIndex
from services.statistik.play_history_repository import PlayHistoryRepository
from services.statistik.statistics_calculator import StatisticsCalculator

NOW = datetime(2026, 12, 23, 20, 0)  # Mittwoch


def _entry(when, artist="A", title="T", duration=60, album="Album", song_id="1"):
    return {"timestamp": when, "tracks": [{
        "artist": artist, "title": title, "album": album, "duration": duration, "id": song_id,
    }]}


@pytest.fixture
def make(tmp_path):
    def _make(*entries):
        repository = PlayHistoryRepository(tmp_path)
        repository.save(list(entries), "u")
        return StatisticsCalculator(repository, tmp_path)
    return _make


# --- Höraktivität -----------------------------------------------------------

def test_activity_week_has_seven_days_and_marks_future(make):
    calc = make(_entry("2026-12-20T23:59:59"), _entry("2026-12-21T00:00:00"),
                _entry("2026-12-23T08:00:00"), _entry("2026-12-23T09:00:00", duration=None))
    activity = calc.generate_stats("week", "u", now=NOW)["activity"]
    assert [a["label"] for a in activity] == ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
    # Sonntag davor zählt nicht; Tage nach heute sind None statt 0.
    assert [a["plays"] for a in activity] == [1, 0, 2, None, None, None, None]
    assert activity[2]["listening_seconds"] == 60


def test_activity_month_and_year_buckets(make):
    calc = make(_entry("2026-01-31T10:00:00"), _entry("2026-12-01T10:00:00"))
    month = calc.generate_stats("month", "u", now=NOW)["activity"]
    assert len(month) == 31 and month[0] == {"label": "1", "plays": 1, "listening_seconds": 60,
                                              "plays_with_duration": 1}
    year = calc.generate_stats("year", "u", now=NOW)["activity"]
    assert [a["label"] for a in year][:3] == ["Jan", "Feb", "Mär"] and len(year) == 12
    assert year[0]["plays"] == 1 and year[1]["plays"] == 0 and year[11]["plays"] == 1


def test_activity_sums_to_total_plays(make):
    calc = make(*[_entry(f"2026-12-{d:02d}T12:00:00") for d in range(1, 24)])
    stats = calc.generate_stats("month", "u", now=NOW)
    assert sum(a["plays"] or 0 for a in stats["activity"]) == stats["total_plays"] == 23


# --- Timeline ---------------------------------------------------------------

def test_timeline_lists_todays_tracks_newest_first(make):
    calc = make(_entry("2026-12-22T23:00:00", title="Gestern"),
                _entry("2026-12-23T08:00:00", title="Früh", song_id="7"),
                _entry("2026-12-23T19:00:00", title="Spät"))
    recent = calc.generate_timeline_stats("u", now=NOW)["today"]["recent_tracks"]
    assert [t["title"] for t in recent] == ["Spät", "Früh"]
    assert recent[1] == {"title": "Früh", "artist": "A", "album": "Album", "id": "7",
                         "played_at": datetime(2026, 12, 23, 8, 0)}


def test_timeline_recent_tracks_are_capped(make):
    calc = make(*[_entry(f"2026-12-23T10:{m:02d}:00", title=str(m)) for m in range(60)])
    today = calc.generate_timeline_stats("u", now=NOW)["today"]
    assert today["track_count"] == 60 and len(today["recent_tracks"]) == 50


# --- Rückblick --------------------------------------------------------------

def test_recap_time_of_day_and_month_listening_time(make):
    calc = make(_entry("2025-01-01T01:00:00"), _entry("2026-02-01T07:00:00"),
                _entry("2026-02-02T13:00:00"), _entry("2026-02-03T23:30:00"))
    recap = calc.generate_recap("u", year=2026, now=NOW)
    assert recap["time_of_day"] == {"morgens": 1, "nachmittags": 1, "abends": 0, "nachts": 1}
    assert recap["months"][0]["listening_seconds"] == 180


def test_recap_previous_only_when_fully_recorded(make):
    entries = [_entry("2025-06-01T10:00:00", artist="Alt"), _entry("2026-02-01T10:00:00")]
    assert make(*entries).generate_recap("u", year=2026, now=NOW)["previous"] is None
    recap = make(_entry("2024-12-31T10:00:00"), *entries).generate_recap("u", year=2026, now=NOW)
    assert recap["previous"] == {
        "total_plays": 1, "listening_seconds": 60, "plays_with_duration": 1,
        "total_artists": 1, "total_albums": 1,
    }
    assert recap["previous_total_plays"] == 1


# --- Cover ------------------------------------------------------------------

def _track(track_id, title, artists, album, artist_ids=()):
    return Track(id=track_id, title=title, artist=" • ".join(artists), artists=tuple(artists),
                 album=album, artist_ids=tuple(artist_ids))


@pytest.fixture
def covers():
    return CoverIndex(Catalog((
        _track("s1", "Song", ["Aa", "Bb"], "Hits", ["ar1", "ar2"]),
        _track("s2", "Andere", ["Cc"], "Hits", ["ar3"]),
    ), {}))


def test_cover_index_resolves_case_insensitively(covers):
    assert covers.artists == {"aa": "ar1", "bb": "ar2", "cc": "ar3"}
    assert covers.track("AA • bb", "song") == "s1"
    assert covers.track("Aa", "Song") is None


def test_cover_index_does_not_mix_albums_with_the_same_name(covers):
    assert covers.album("Cc", "Hits") == "s2"
    assert covers.album("Aa • Bb", "Hits") == "s1"
    assert covers.album("Bb", "Hits") == "s1"  # beteiligter Artist genügt
    assert covers.album("Fremd", "Hits") is None


def test_catalog_track_carries_artist_ids_aligned_with_names():
    track = _to_track({"id": "1", "title": "T", "artists": [
        {"id": "x", "name": "Aa"}, {"id": "y"}, {"name": "Bb"},
    ]})
    assert track.artists == ("Aa", "Bb") and track.artist_ids == ("x", "")


# --- Fehlende Songdauer -------------------------------------------------------

def test_recorded_duration_wins_and_gaps_are_filled(make):
    calc = make(_entry("2026-01-05T10:00:00", duration=None, title="Alt"),
                _entry("2026-01-06T10:00:00", duration=None, title="Weg"),
                _entry("2026-02-01T10:00:00", duration=60))
    asked = []

    def lookup(track):
        asked.append(track["title"])
        return {"Alt": 200}.get(track["title"])

    recap = calc.generate_recap("u", year=2026, now=NOW, duration_lookup=lookup)
    assert set(asked) == {"Alt", "Weg"}, "vorhandene Dauer wird nicht nachgeschlagen"
    assert (recap["listening_seconds"], recap["plays_with_duration"], recap["total_plays"]) == (260, 2, 3)
    assert [(m["listening_seconds"], m["plays_with_duration"]) for m in recap["months"]] == [(200, 1), (60, 1)]

    year = calc.generate_stats("year", "u", now=NOW, duration_lookup=lookup)["activity"]
    assert year[0] == {"label": "Jan", "plays": 2, "listening_seconds": 200, "plays_with_duration": 1}


def test_without_lookup_missing_durations_stay_missing(make):
    recap = make(_entry("2026-01-05T10:00:00", duration=None)).generate_recap("u", year=2026, now=NOW)
    assert (recap["listening_seconds"], recap["plays_with_duration"]) == (0, 0)


def _timed(track_id, title, album, duration):
    return Track(id=track_id, title=title, artist="A", artists=("A",), album=album, duration=duration)


def test_duration_index_only_answers_unambiguous_matches():
    index = DurationIndex(Catalog((
        _timed("1", "Song", "Album", 180), _timed("2", "Song", "Live", 300),
        _timed("3", "Fast gleich", "X", 200), _timed("4", "Fast gleich", "Y", 203),
        _timed("5", "Ohne", "Z", 0),
    ), {}))
    assert index.lookup({"id": "2", "artist": "fremd", "title": "fremd"}) == 300
    assert index.lookup({"id": "alt", "artist": "a", "title": "SONG", "album": "album"}) == 180
    assert index.lookup({"artist": "A", "title": "Song", "album": "Anderes"}) is None  # 180 oder 300?
    assert index.lookup({"artist": "A", "title": "Fast gleich", "album": None}) == 200
    assert index.lookup({"id": "5", "artist": "A", "title": "Ohne"}) is None
    assert index.lookup({"artist": "A & B", "title": "Song"}) is None
