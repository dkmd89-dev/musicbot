# tests/test_music_intelligence_discovery.py
# -*- coding: utf-8 -*-
"""Empfehlungen: Belege, Ausschluss etablierter Artists, keine Zufallstreffer."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta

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


def test_shared_genres_are_counted_completely():
    """Der Satz nennt höchstens vier Genres, die Zahl zählt alle."""
    genres = tuple(f"G{i}" for i in range(6))
    mapping = {"alpha": cat.ArtistGenres("Alpha", "G0", genres[1:]), "beta": cat.ArtistGenres("Beta", "G0", genres[1:])}
    profiles = dc.build_profiles(cat.Catalog(_catalog().tracks, mapping), Counter())
    found = {e["name"]: e for e in dc.similar_artists(profiles, "Alpha")}
    assert found["Beta"]["shared_genres"] == 6
    assert found["Beta"]["reasons"][0].count(",") == 3


def _crowd(*special):
    tracks = [_track(f"x{i}", f"Xeno{i}") for i in range(12)]
    return cat.Catalog((*tracks, *special), {})


def test_a_genre_almost_everyone_has_does_not_connect_artists():
    catalog = _crowd(_track("p1", "Pia", genres=("Hip Hop", "Trap")), _track("q1", "Quin", genres=("Hip Hop", "Trap")),
                     _track("duo", "Xeno1", "Xeno2"))
    profiles = dc.build_profiles(catalog, Counter())
    assert dc.broad_genres(profiles) == {"Hip Hop"}
    assert [e["name"] for e in dc.similar_artists(profiles, "Pia")] == ["Quin"]
    # Ein gemeinsamer Track verbindet weiterhin, auch ohne besonderes Genre.
    assert [e["name"] for e in dc.similar_artists(profiles, "Xeno1")] == ["Xeno2"]
    # In einer kleinen Library sagt die Häufigkeit nichts aus.
    assert dc.broad_genres(dc.build_profiles(_catalog(), Counter())) == frozenset()


def test_group_needs_a_match_with_at_least_two_of_the_chosen():
    catalog = _crowd(_track("a", "Ada", genres=("Trap",)), _track("b", "Bo", genres=("Pop",)), _track("c", "Cy", genres=("Rock",)),
                     _track("m", "Mia", genres=("Trap", "Pop")), _track("t", "Tom", genres=("Trap",)))
    profiles = dc.build_profiles(catalog, Counter())
    found = dc.similar_to_group(profiles, ["Ada", "bo", "Cy", "unbekannt"])
    assert [(e["name"], e["matched_artists"]) for e in found] == [("Mia", 2)]
    assert found[0]["reasons"] == ["Passt zu 2 von 3 gewählten Künstlern", "Mit Ada: Trap", "Mit Bo: Pop"]
    refused = dc.Dismissed(artists=frozenset({"mia"}))
    assert dc.similar_to_group(profiles, ["Ada", "Bo"], dismissed=refused) == []


def test_shared_track_without_shared_genre_counts_zero():
    tracks = (_track("a", "Alpha", "Beta", genres=()), _track("b", "Beta", genres=()))
    mapping = {"alpha": cat.ArtistGenres("Alpha", "Rap", ()), "beta": cat.ArtistGenres("Beta", "Pop", ())}
    entry, = dc.similar_artists(dc.build_profiles(cat.Catalog(tracks, mapping), Counter()), "Alpha")
    assert entry["shared_genres"] == 0 and entry["reasons"] == ["Ähnliches Tempo (100 zu 100 BPM im Mittel)", "1 gemeinsamer Track mit Alpha"]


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
    assert result[0]["unheard_tracks"] == result[0]["own_tracks"] == 3
    assert dc.rediscover_artists(dc.build_profiles(_catalog(), Counter()), Counter()) == []


def test_unheard_tracks_count_own_tracks_and_never_exceed_them():
    """Zähler und Nenner zählen dieselben Titel; Gastauftritte und der Zeitraum spielen keine Rolle."""
    favorites = [_track(f"f{i}", f"Fav{i}", genres=("Cloud Rap",)) for i in range(10)]
    guest = _track("fg", "Fav0", "Beta", genres=("Cloud Rap",))  # Gastauftritt, kein eigener Titel
    catalog = cat.Catalog((*favorites, guest, *(t for t in _catalog().tracks if t.primary_artist == "Beta")), {})
    heard_guest = Counter({**{(f"fav{i}", f"f{i}"): 20 for i in range(10)}, ("beta", "b0"): 3})
    entry, = dc.rediscover_artists(dc.build_profiles(catalog, heard_guest), heard_guest, limit=5)
    assert (entry["name"], entry["unheard_tracks"], entry["own_tracks"]) == ("Beta", 2, 3)
    history = [(_NOW - timedelta(days=n), {"artist": "Fav0", "title": "f0"}) for n in range(1, 60)]
    counts = {days: [(e["name"], e["unheard_tracks"]) for e in dc.discover(catalog, heard_guest, history, days=days)["rediscover"]]
              for days in dc.PERIODS}
    assert counts[7] == counts[30] == counts[90] == [("Beta", 2)]


def test_unheard_tracks_of_an_empty_library():
    assert dc.rediscover_artists(dc.build_profiles(cat.Catalog((), {}), Counter()), Counter()) == []


def test_playlist_similar_to_limits_to_artist_and_neighbours():
    result = build_playlist(_catalog(), PlaylistRules(similar_to="Beta", limit=200), _plays())
    assert {t.primary_artist for t in result.tracks} == {"Alpha", "Beta"}


# --- lange nicht gehört -------------------------------------------------------

_NOW = datetime(2026, 12, 24, 12, 0)


def _heard(artist, title, times, days_ago):
    """`times` Plays, der letzte vor `days_ago` Tagen."""
    return [(_NOW - timedelta(days=days_ago + i), {"artist": artist, "title": title}) for i in range(times)]


def _history(*parts):
    return sorted((p for part in parts for p in part), key=lambda p: p[0])


def test_long_unplayed_lists_former_favorites_with_date_and_count():
    history = _history(
        _heard("Beta", "b0", 7, 60), _heard("Beta", "b1", 4, 80),  # Artist: 11 Plays, zuletzt vor 60 Tagen
        _heard("Gamma", "c0", 5, 45),                              # nur der Track reicht
        _heard("Alpha", "a0", 30, 0),                              # läuft noch
    )
    result = dc.long_unplayed(_catalog(), history)
    assert [(e["kind"], e["name"]) for e in result] == [("artist", "Beta"), ("track", "c0")]
    beta, track = result
    assert beta["plays"] == 11 and beta["last_played"] == "2026-10-25"
    assert track["artist"] == "Gamma" and track["cover_id"] == "c0" and track["plays"] == 5


def test_long_unplayed_ignores_rarely_heard_missing_and_recent_tracks():
    history = _history(
        _heard("Beta", "b0", 4, 60),         # zu selten
        _heard("Nicht da", "Weg", 50, 60),   # nicht mehr in der Library
        _heard("Gamma", "c0", 20, 29),       # noch keine 30 Tage
        _heard("Alpha", "a0", 1, 0),
    )
    assert dc.long_unplayed(_catalog(), history) == []
    assert dc.long_unplayed(_catalog(), []) == []


def test_long_unplayed_measures_from_the_last_recorded_play():
    """Fällt die Aufzeichnung aus, gilt nicht plötzlich alles als vergessen."""
    assert dc.long_unplayed(_catalog(), _heard("Beta", "b0", 40, 200)) == []


def test_discover_keeps_existing_fields_without_history():
    result = dc.discover(_catalog(), _plays())
    assert set(result) == {"favorites", "new_artists", "rediscover", "long_unplayed", "artists"}
    assert [e["name"] for e in result["rediscover"]] == ["Beta"] and result["long_unplayed"] == []
