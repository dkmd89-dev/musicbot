# tests/test_music_intelligence_play_matching.py
# -*- coding: utf-8 -*-
"""Zuordnung von Plays zu Tracks: sicher oder gar nicht, Verlauf unverändert."""

from __future__ import annotations

import copy
from datetime import datetime

import pytest

from services.music_intelligence import catalog as cat
from services.music_intelligence.play_matching import HeardSongs, PlayMatcher, song_name

_WHEN = datetime(2026, 12, 1)


def _track(track_id, title, *artists, album="", duration=200, play_count=0):
    return cat.Track(id=track_id, title=title, artist=" • ".join(artists), artists=artists,
                     album=album, duration=duration, play_count=play_count)


def _play(title, artist, **extra):
    return {"title": title, "artist": artist, **extra}


_TRACKS = (
    _track("1", "Atlantis", "Paula", "Gast"),
    _track("2", "Laufen", "01099"),
    _track("3", "Song", "Alpha"),
    _track("4", "Song (Live)", "Alpha"),
    _track("5", "Doppelt", "Beta", "X", album="Erstes", duration=180),
    _track("6", "Doppelt", "Beta", "Y", album="Zweites", duration=240),
    _track("7", "Sehnsucht", "Miksu & Macloud"),
    _track("8", "Regen", "Tyler, The Creator"),
)


def _match(entry):
    track, ambiguous = PlayMatcher(cat.Catalog(_TRACKS, {})).match(entry)
    return track.id if track else None, ambiguous


@pytest.mark.parametrize("entry, expected", [
    (_play("Früherer Titel", "Früherer Artist", id="2"), "2"),       # ID gewinnt nach Umbenennen
    (_play("LAUFEN", "01099", id="veraltet"), "2"),                   # Artist und Titel
    (_play("Atlantis", "Paula", id="veraltet"), "1"),                 # Gäste erst später getaggt
    (_play("Atlantis (feat. Gast)", "Paula"), "1"),
    (_play("Atlantis prod. Wer Auch Immer", "Paula feat. Gast"), "1"),
    (_play("Sehnsucht", "Miksu/Macloud"), "7"),
    (_play("Regen", "Tyler, The Creator"), "8"),                      # Komma gehört zum Namen
    (_play("Song (Live)", "Alpha"), "4"),
    (_play("Song (Remix)", "Alpha"), None),                           # Version fehlt in der Library
    (_play("Laufen", "Anderer Artist"), None),
    (_play("Lauf", "01099"), None),
    (_play("???", "01099"), None),
    ({}, None),
])
def test_play_is_linked_only_when_certain(entry, expected):
    assert _match(entry) == (expected, False)


def test_ambiguous_play_needs_album_and_duration():
    assert _match(_play("Doppelt", "Beta")) == (None, True)
    assert _match(_play("Doppelt", "Beta", album="Zweites")) == (None, True)
    assert _match(_play("Doppelt", "Beta", album="Zweites", duration=181)) == (None, True)
    assert _match(_play("Doppelt", "Beta", album="Zweites", duration=241)) == ("6", False)


def test_unlinked_plays_are_kept_and_the_history_is_not_changed(monkeypatch):
    history = [(_WHEN, _play("Atlantis", "Paula")), (_WHEN, _play("Fehlt", "Weg")), (_WHEN, _play("Doppelt", "Beta"))]
    before = copy.deepcopy(history)
    catalog = cat.Catalog(_TRACKS, {})
    linked = cat.link_history(catalog, history)
    assert [t.id for _, t in linked.plays] == ["1"]
    assert [e["title"] for _, e in linked.missing] == ["Fehlt"] and [e["title"] for _, e in linked.ambiguous] == ["Doppelt"]
    counts = cat.play_counts(catalog, history, "other", linked=linked)
    assert counts == cat.play_counts(catalog, history, "other")
    assert sum(counts.values()) == 3 and counts[("weg", "fehlt")] == 1 and counts[("paula • gast", "atlantis")] == 1
    assert history == before


def test_song_name_separates_song_and_version():
    assert song_name("A • B", "Titel (feat. C) [Instrumental]") == song_name("a", "Titel - Instrumental")
    assert song_name("A", "Titel (Und nichts)").song != song_name("A", "Titel").song
    assert song_name("", "Titel") is None and song_name("A", "!!!") is None


@pytest.mark.parametrize("heard, candidate, expected", [
    (("Song (Instrumental)", "A", 200), ("Song", "A", 260), True),
    (("Song", "A", 200), ("Song (Live)", "A • Gast", 300), True),
    (("Song", "A", 200), ("Song", "A • Gast", 203), True),             # gleiche Aufnahme
    (("Song", "A", 200), ("Song", "A • Gast", 260), False),            # mehrdeutig
    (("Song", "A", 200), ("Song (Live)", "B", 200), False),
    (("Song", "A", 200), ("Song Zwei", "A", 200), False),
    (("Intro", "A", 60), ("Intro (Live)", "A", 60), False),
])
def test_other_version_counts_as_heard_only_when_certain(heard, candidate, expected):
    def build(track_id, title, artist, duration):
        return _track(track_id, title, *artist.split(" • "), duration=duration)

    track = build("c", *candidate)
    assert HeardSongs([build("h", *heard)], []).includes(track) is expected
    missing = [(_WHEN, _play(heard[0], heard[1], duration=heard[2]))]
    assert HeardSongs([], missing).includes(track) is expected
