# tests/test_music_intelligence_discovery.py
# -*- coding: utf-8 -*-
"""Empfehlungen: Belege, Ausschluss etablierter Artists, keine Zufallstreffer."""

from __future__ import annotations

from collections import Counter

from services.music_intelligence import catalog as cat
from services.music_intelligence import discovery as dc
from services.music_intelligence.playlists import PlaylistRules, build_playlist


def _track(track_id, *artists, genres=("Hip Hop",), bpm=100):
    return cat.Track(id=track_id, title=track_id, artist=" • ".join(artists),
                     artists=artists, genres=genres, bpm=bpm)


def _catalog():
    tracks = [
        *[_track(f"a{i}", "Alpha", genres=("Hip Hop", "Cloud Rap")) for i in range(3)],
        _track("a3", "Alpha", "Gast", genres=("Hip Hop", "Cloud Rap")),
        _track("a4", "Alpha", "Gast"),
        _track("a5", "Alpha", "Einmalig"),
        *[_track(f"b{i}", "Beta", genres=("Hip Hop", "Cloud Rap"), bpm=102) for i in range(3)],
        *[_track(f"c{i}", "Gamma", genres=("Schlager",), bpm=180) for i in range(3)],
    ]
    return cat.Catalog(tuple(tracks), {})


def _plays():
    return Counter({("alpha", "a0"): 20, ("alpha • gast", "a3"): 4})


def test_similar_artists_require_shared_genre_or_track():
    profiles = dc.build_profiles(_catalog(), _plays())
    similar = dc.similar_artists(profiles, "alpha")
    assert similar[0]["name"] == "Beta"
    assert "Gamma" not in [e["name"] for e in similar]
    assert any("Cloud Rap" in r for r in similar[0]["reasons"])
    assert dc.similar_artists(profiles, "unbekannt") == []


def test_mapping_genres_win_over_track_tags():
    catalog = cat.Catalog(_catalog().tracks, {"gamma": cat.ArtistGenres("Gamma", "Hip Hop", ("Cloud Rap",))})
    profiles = dc.build_profiles(catalog, Counter())
    assert profiles["gamma"].genre_source == "mapping"
    assert "Gamma" in [e["name"] for e in dc.similar_artists(profiles, "Alpha")]


def test_new_artists_are_guests_with_evidence_only():
    plays = _plays()
    result = dc.recommend_new_artists(dc.build_profiles(_catalog(), plays), plays)
    assert [e["name"] for e in result] == ["Gast"]  # "Einmalig": ein Auftritt, nie gehört
    entry = result[0]
    assert entry["own_tracks"] == 0 and entry["genre_source"] == "shared_tracks"
    assert any("Alpha" in r for r in entry["reasons"])
    assert any("4-mal" in r for r in entry["reasons"])


def test_rediscover_needs_history_and_names_the_match():
    profiles = dc.build_profiles(_catalog(), _plays())
    result = dc.rediscover_artists(profiles, _plays())
    assert [e["name"] for e in result] == ["Beta"]
    assert "Alpha" in result[0]["reasons"][0]
    assert dc.rediscover_artists(dc.build_profiles(_catalog(), Counter()), Counter()) == []


def test_playlist_similar_to_limits_to_artist_and_neighbours():
    result = build_playlist(_catalog(), PlaylistRules(similar_to="Beta", limit=200), _plays())
    assert {t.primary_artist for t in result.tracks} == {"Alpha", "Beta"}
