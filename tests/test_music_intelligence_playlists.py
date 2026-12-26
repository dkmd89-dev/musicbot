# tests/test_music_intelligence_playlists.py
# -*- coding: utf-8 -*-
"""Katalog und Smart-Playlist-Regeln (echter Produktionscode, Navidrome als Fake)."""

from __future__ import annotations

import random
from collections import Counter
from datetime import datetime

import pytest

from config import Config
from services.music_intelligence import playlists as pl
from services.music_intelligence import catalog as cat
from services.music_intelligence.playlists import (
    PRESETS, PlaylistError, PlaylistRules, build_playlist, save_playlist,
)

NOW = datetime(2026, 12, 21, 12, 0)


def _track(track_id, artist="A", title=None, **kwargs):
    return cat.Track(id=track_id, title=title or track_id, artist=artist,
                     artists=kwargs.pop("artists", (artist,)), **kwargs)


def _catalog(*tracks):
    return cat.Catalog(tracks, {})


def _ids(catalog, rules, plays=None, seed=1):
    result = build_playlist(catalog, rules, plays or Counter(), now=NOW, rng=random.Random(seed))
    return [t.id for t in result.tracks]


class _FakeApi:
    def __init__(self, songs=(), status="ok"):
        self.songs, self.status, self.calls = list(songs), status, []

    def make_request(self, endpoint, params=None):
        self.calls.append((endpoint, params))
        if endpoint == "search3":
            page = self.songs[params["songOffset"]:params["songOffset"] + params["songCount"]]
            return {"subsonic-response": {"status": self.status, "searchResult3": {"song": page}}}
        return {"subsonic-response": {"status": self.status, "playlist": {"id": "pl-1"}}}


def test_fetch_tracks_reads_all_pages_and_fields():
    songs = [{"id": str(i), "title": "t", "artist": "A"} for i in range(501)]
    songs[0] = {
        "id": "x", "title": "Song", "displayArtist": "A • B", "bpm": 120,
        "artists": [{"name": "A"}, {"name": "B"}], "genres": [{"name": "Deutschrap"}],
        "userRating": 5, "starred": "2026-01-01T00:00:00Z", "created": "2026-12-01T10:00:00.5Z",
    }
    tracks = cat.fetch_tracks(_FakeApi(songs))
    assert len(tracks) == 501
    first = tracks[0]
    assert (first.artists, first.primary_artist, first.genres) == (("A", "B"), "A", ("Deutschrap",))
    assert first.starred and first.rating == 5 and first.created.month == 12


def test_fetch_tracks_rejects_failed_response():
    with pytest.raises(cat.CatalogError):
        cat.fetch_tracks(_FakeApi(status="failed"))


def test_load_artist_genres(tmp_path):
    (tmp_path / "artist_genre.yaml").write_text(
        "ARTIST_GENRE_MAP:\n  Nina:\n    primary: Pop\n    secondary: [Deutschrap]\n    description: Text\n",
        encoding="utf-8",
    )
    entry = cat.load_artist_genres(tmp_path)["nina"]
    assert entry.all == ("Pop", "Deutschrap") and entry.description == "Text"
    assert cat.load_artist_genres(tmp_path / "fehlt") == {}


def test_play_counts_add_navidrome_count_only_for_configured_account(monkeypatch):
    monkeypatch.setattr(Config, "NAVIDROME_USER", property(lambda self: "owner"))
    catalog = _catalog(_track("1", title="Song", play_count=7))
    history = [(NOW, {"artist": "a", "title": "SONG"})]
    assert cat.play_counts(catalog, history, "owner")[("a", "song")] == 7
    assert cat.play_counts(catalog, history, "other")[("a", "song")] == 1


def test_filters_combine_and_exclude():
    catalog = _catalog(
        _track("ok", genres=("Deutschrap",), bpm=130, year=2024),
        _track("slow", genres=("Deutschrap",), bpm=80, year=2024),
        _track("pop", genres=("Deutschrap", "Pop"), bpm=130, year=2024),
        _track("banned", artist="B", genres=("Deutschrap",), bpm=130, year=2024),
        _track("nobpm", genres=("Deutschrap",), year=2024),
    )
    rules = PlaylistRules(genres=("deutschrap",), exclude_genres=("Pop",), exclude_artists=("b",), bpm_min=120)
    assert _ids(catalog, rules) == ["ok"]


def test_plays_and_favorites_filters():
    heard = _track("heard", starred=True)
    rated = _track("rated", rating=4)
    fresh = _track("fresh")
    catalog = _catalog(heard, rated, fresh)
    plays = Counter({heard.key: 5})
    assert set(_ids(catalog, PlaylistRules(max_plays=0), plays)) == {"rated", "fresh"}
    assert _ids(catalog, PlaylistRules(favorites_only=True, sort="most_played"), plays) == ["heard", "rated"]


def test_same_artist_title_is_not_added_twice():
    catalog = _catalog(_track("single", title="X"), _track("album", title="x"), _track("remix", title="X (Remix)"))
    result = build_playlist(catalog, PlaylistRules(), Counter(), now=NOW)
    assert len(result.tracks) == 2 and result.duplicates_removed == 1
    assert "remix" in [t.id for t in result.tracks]


def test_limit_per_artist_and_rising_tempo():
    catalog = _catalog(*[_track(str(i), artist="A", bpm=200 - i) for i in range(10)], _track("b", artist="B", bpm=90))
    result = build_playlist(catalog, PlaylistRules(max_per_artist=3, sort="bpm_rising"), Counter(), now=NOW)
    assert len(result.tracks) == 4
    assert [t.bpm for t in result.tracks] == sorted(t.bpm for t in result.tracks)


def test_added_within_days():
    catalog = _catalog(_track("new", created=datetime(2026, 12, 1)), _track("old", created=datetime(2026, 1, 1)), _track("unknown"))
    assert _ids(catalog, PlaylistRules(added_within_days=60)) == ["new"]


def test_presets_are_valid_rules():
    for preset in PRESETS:
        data = dict(preset["rules"])
        if "genres" in data:
            data["genres"] = tuple(data["genres"])
        build_playlist(_catalog(_track("1")), PlaylistRules(**data), Counter(), now=NOW)


def test_save_new_and_replace_keep_order():
    catalog = _catalog(_track("1"), _track("2"))
    api = _FakeApi()
    assert save_playlist(api, catalog, track_ids=["2", "1", "2"], name=" Mix ") == "pl-1"
    assert api.calls[-1] == ("createPlaylist", {"songId": ["2", "1"], "name": "Mix"})
    save_playlist(api, catalog, track_ids=["1"], playlist_id="pl-9")
    assert api.calls[-1] == ("createPlaylist", {"songId": ["1"], "playlistId": "pl-9"})


@pytest.mark.parametrize("kwargs", [
    {"track_ids": [], "name": "x"},
    {"track_ids": ["unknown"], "name": "x"},
    {"track_ids": ["1"], "name": "  "},
])
def test_save_rejects_invalid_input_without_request(kwargs):
    api = _FakeApi()
    with pytest.raises(ValueError):
        save_playlist(api, _catalog(_track("1")), **kwargs)
    assert api.calls == []


def test_save_reports_navidrome_failure():
    with pytest.raises(PlaylistError):
        save_playlist(_FakeApi(status="failed"), _catalog(_track("1")), track_ids=["1"], name="x")


class _PlaylistApi:
    """Eine Playlist wie Navidrome sie liefert; merkt sich alle schreibenden Aufrufe."""

    def __init__(self, *entries, **extra):
        self.playlist = {"id": "p", "name": "Mix", "changed": "c1", "entry": list(entries), **extra}
        self.writes = []

    def make_request(self, endpoint, params=None):
        if endpoint != "getPlaylist":
            self.writes.append((endpoint, params))
        return {"subsonic-response": {"status": "ok", "playlist": self.playlist}}


def _three():
    return _catalog(_track("1", title="Eins"), _track("2", title="Zwei"), _track("3", title="Drei"))


def test_plan_finds_the_same_song_in_another_file_and_changes_nothing():
    api = _PlaylistApi({"id": "1", "title": "Eins", "artist": "A"}, {"id": "alt", "title": "zwei", "artist": "a"})
    plan = pl.plan_playlist(api, _three(), track_ids=["3", "2", "1", "3"], playlist_id="p")
    assert plan.new_ids == ("3",) and [t.id for t in plan.already_in] == ["2", "1"]
    assert (plan.name, plan.song_count, plan.changed, plan.readonly) == ("Mix", 2, "c1", False)
    assert api.writes == []


def test_append_only_adds_and_repeats_songs_only_on_request():
    api = _PlaylistApi({"id": "1", "title": "Eins", "artist": "A"})
    assert pl.append_to_playlist(api, _three(), track_ids=["2", "1", "3"], playlist_id="p", expected_changed="c1") == ["2", "3"]
    assert pl.append_to_playlist(api, _three(), track_ids=["2", "1"], playlist_id="p", allow_duplicates=True) == ["2", "1"]
    assert api.writes == [("updatePlaylist", {"playlistId": "p", "songIdToAdd": ["2", "3"]}),
                          ("updatePlaylist", {"playlistId": "p", "songIdToAdd": ["2", "1"]})]


@pytest.mark.parametrize("extra, options, error", [
    ({"readonly": True}, {}, ValueError),
    ({}, {"expected_changed": "älter"}, pl.PlaylistConflict),
])
def test_generated_or_changed_playlists_are_never_written(extra, options, error):
    api = _PlaylistApi(**extra)
    with pytest.raises(error):
        pl.append_to_playlist(api, _three(), track_ids=["1"], playlist_id="p", **options)
    with pytest.raises(error):
        save_playlist(api, _three(), track_ids=["1"], playlist_id="p", **options)
    assert api.writes == []


def test_append_without_new_songs_writes_nothing():
    api = _PlaylistApi({"id": "1", "title": "Eins", "artist": "A"})
    with pytest.raises(ValueError):
        pl.append_to_playlist(api, _three(), track_ids=["1"], playlist_id="p")
    assert api.writes == []


def test_unreadable_playlist_is_not_replaced():
    with pytest.raises(PlaylistError):
        save_playlist(_FakeApi(status="failed"), _three(), track_ids=["1"], playlist_id="p")
    api = _PlaylistApi()
    api.playlist = {}
    with pytest.raises(PlaylistError):
        save_playlist(api, _three(), track_ids=["1"], playlist_id="p")
    assert api.writes == []
