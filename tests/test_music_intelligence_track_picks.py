# tests/test_music_intelligence_track_picks.py
# -*- coding: utf-8 -*-
"""„Für dich“ und „Noch nicht gehört“: Auswahl und Gründe folgen den Daten."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta

import pytest

from services.music_intelligence import catalog as cat
from services.music_intelligence import discovery as dc
from services.music_intelligence import track_picks as tp

_NOW = datetime(2026, 12, 24, 12, 0)


def _track(track_id, artist, genres=("Hip Hop",), title=None, **extra):
    return cat.Track(id=track_id, title=title or track_id, artist=artist, artists=(artist,), genres=genres,
                     **{"bpm": 100, "duration": 200, **extra})


def _catalog(*extra):
    return cat.Catalog((
        *[_track(f"a{i}", "Alpha", ("Hip Hop", "Cloud Rap")) for i in range(5)],
        *[_track(f"b{i}", "Beta", ("Hip Hop", "Cloud Rap"), bpm=180) for i in range(3)],
        *[_track(f"g{i}", "Gamma", ("Schlager",)) for i in range(3)],
        *[_track(f"d{i}", f"Delta{i}", ("Hip Hop",)) for i in range(4)],
        *extra,
    ), {})


def _heard(artist, title, times, days_ago):
    return [(_NOW - timedelta(days=days_ago), {"artist": artist, "title": title})] * times


def _run(catalog, *parts, days=30, **options):
    history = sorted((p for part in parts for p in part), key=lambda p: p[0])
    linked = cat.link_history(catalog, history)
    plays = cat.play_counts(catalog, history, "other", linked=linked)
    since, _ = dc.period(history, days)
    return tp.recommend_tracks(catalog, plays, linked, since, days, **options)


def _ids(entries):
    return [e["id"] for e in entries]


def _all(result):
    return {e["id"]: e for e in (*result["for_you"], *result["unheard"])}


def test_heard_artist_and_similar_artist_are_suggested_with_true_numbers():
    found = _all(_run(_catalog(), _heard("Alpha", "a0", 7, 1), _heard("Alpha", "a1", 2, 40)))
    assert found["a2"]["reasons"] == [
        "Alpha: 7 Plays in den letzten 30 Tagen", "1 Genre, das du gerade hörst: Cloud Rap",
        "Ähnliches Tempo wie zuletzt gehört (100 zu 100 BPM im Mittel)", "Noch nie abgespielt"]
    assert found["b0"]["reasons"][0] == "Beta ist ähnlich wie Alpha (Cloud Rap, Hip Hop)"
    assert not any("Tempo" in r for r in found["b0"]["reasons"])
    assert found["a1"]["plays"] == 2 and found["a1"]["reasons"][-1] == "2-mal gehört, zuletzt am 14.11.2026"
    assert found["a2"]["matching_genres"] == 1  # "Hip Hop" ist zu verbreitet und zählt nicht
    assert "a0" not in found and "g0" not in found  # lief im Zeitraum, kein Bezug


def test_period_decides_what_counts_as_taste():
    parts = _heard("Gamma", "g0", 20, 60), _heard("Alpha", "a0", 3, 2)
    assert not any(i.startswith("g") for i in _all(_run(_catalog(), *parts, days=30)))
    assert _all(_run(_catalog(), *parts, days=90))["g1"]["reasons"][0] == "Gamma: 20 Plays in den letzten 90 Tagen"


def test_rows_do_not_repeat_and_are_limited_per_artist():
    result = _run(_catalog(), _heard("Alpha", "a0", 7, 1))
    ids = _ids(result["for_you"]) + _ids(result["unheard"])
    assert len(ids) == len(set(ids))
    for row in ("for_you", "unheard"):
        assert max(Counter(e["artist"] for e in result[row]).values()) <= 2
    assert all(e["plays"] == 0 for e in result["unheard"])


def test_heard_versions_are_no_discovery():
    catalog = _catalog(_track("i", "Alpha", title="a0 (Instrumental)"), _track("w", "Alpha", title="Weg"))
    result = _run(catalog, _heard("Alpha", "a0", 7, 1), _heard("Alpha", "Weg (Remix)", 1, 1))
    assert not {"i", "w"} & set(_all(result))
    assert result["unheard_total"] == len(catalog.tracks) - 3


def test_hearts_and_ratings_count_only_when_allowed():
    catalog = _catalog(_track("h", "Gamma", ("Schlager",), starred=True), _track("r", "Beta", rating=1),
                       _track("s", "Beta", rating=4))
    history = _heard("Alpha", "a0", 7, 1)
    without, with_likes = _all(_run(catalog, history)), _all(_run(catalog, history, use_likes=True))
    assert "h" not in without
    assert with_likes["h"]["reasons"] == [
        "Von dir mit Herz markiert", "Ähnliches Tempo wie zuletzt gehört (100 zu 100 BPM im Mittel)", "Noch nie abgespielt"]
    assert "1 Track von Gamma mit Herz oder guter Bewertung" in with_likes["g0"]["reasons"]
    assert "Von dir mit 4 Sternen bewertet" in with_likes["s"]["reasons"]
    assert "r" not in with_likes
    assert not any("Herz" in r or "Stern" in r for e in without.values() for r in e["reasons"])


def test_broad_genre_alone_is_no_reason():
    found = _all(_run(_catalog(), _heard("Alpha", "a0", 7, 1)))
    assert not any("du gerade hörst" in r and "Hip Hop" in r for e in found.values() for r in e["reasons"])


def test_without_dated_plays_nothing_is_invented():
    catalog = _catalog()
    result = tp.recommend_tracks(catalog, Counter(), cat.link_history(catalog, []), None, 30, use_likes=True)
    assert result == {"for_you": [], "unheard": [], "unheard_total": len(catalog.tracks)}


def test_excluded_tracks_do_not_appear_in_for_you():
    history = _heard("Alpha", "a0", 7, 1), _heard("Alpha", "a1", 6, 40)
    assert "a1" in _ids(_run(_catalog(), *history)["for_you"])
    assert "a1" not in _all(_run(_catalog(), *history, exclude=frozenset({"a1"})))


@pytest.mark.parametrize("days, expected", [(7, ["c0", "b0"]), (30, ["b0"]), (90, [])])
def test_long_unplayed_follows_the_period(days, expected):
    catalog = cat.Catalog((_track("b0", "B"), _track("c0", "C"), _track("a0", "A")), {})
    history = sorted(_heard("B", "b0", 5, 50) + _heard("C", "c0", 6, 10) + _heard("A", "a0", 1, 0), key=lambda p: p[0])
    assert [e["name"] for e in dc.long_unplayed(catalog, history, days=days)] == expected
