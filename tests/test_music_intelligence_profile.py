# tests/test_music_intelligence_profile.py
# -*- coding: utf-8 -*-
"""Artist-Profil und Library-Kennzahlen."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime

from config import Config
from services.music_intelligence import catalog as cat
from services.music_intelligence import profile as pf


def _catalog():
    tracks = (
        cat.Track(id="1", title="a", artist="A • B", artists=("A", "B"), album="X", bpm=101, year=2024,
                  genres=("Pop",), created=datetime(2026, 1, 1)),
        cat.Track(id="2", title="b", artist="A", artists=("A",), album="X", bpm=119, year=2025,
                  genres=("Pop",), created=datetime(2026, 2, 1)),
    )
    return cat.Catalog(tracks, {"a": cat.ArtistGenres("A", "Pop", (), "Text")})


def test_artist_profile(monkeypatch, tmp_path):
    (tmp_path / "discogs_artist_ids.json").write_text(json.dumps({"version": 1, "artists": {
        "main:a": {"genre_evidence": {"genres": {"Rock": 3}, "release_count": 4}},
    }}), encoding="utf-8")
    monkeypatch.setattr(Config, "GENRE_MAPPING_DIR", tmp_path)
    profile = pf.artist_profile(_catalog(), Counter(), "a")
    assert profile["description"] == "Text" and profile["genre_source"] == "mapping"
    assert profile["genres"] == ["Pop"]  # Discogs bleibt getrennt
    assert profile["discogs"]["genres"] == [{"name": "Rock", "count": 3}]
    assert profile["bpm_distribution"] == [{"name": "100–119", "count": 2}]
    assert [y["name"] for y in profile["years"]] == ["2024", "2025"]
    assert profile["collaborators"] == [{"name": "B", "count": 1}]
    assert pf.artist_profile(_catalog(), Counter(), "unbekannt") is None


def test_library_summary():
    summary = pf.library_summary(_catalog())
    assert (summary["tracks"], summary["artists"], summary["albums"]) == (2, 1, 1)
    assert summary["recently_added"][0]["title"] == "b"


def test_genre_distribution_counts_own_tracks_and_leaves_canonical_genres_alone():
    tracks = tuple(
        cat.Track(id=str(i), title=str(i), artist="A", artists=("A",), genres=genres)
        for i, genres in enumerate([("Pop", "Rap"), ("Rap", "Rap"), ("Rap",), ()])
    ) + (cat.Track(id="g", title="g", artist="B • A", artists=("B", "A"), genres=("Jazz",)),)
    profile = pf.artist_profile(cat.Catalog(tracks, {"a": cat.ArtistGenres("A", "Pop", (), "")}), Counter(), "A")
    assert profile["genre_distribution"] == [{"name": "Rap", "count": 3}, {"name": "Pop", "count": 1}]
    assert profile["genres"] == ["Pop"]
