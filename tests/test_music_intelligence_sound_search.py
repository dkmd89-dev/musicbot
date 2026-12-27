# tests/test_music_intelligence_sound_search.py
# -*- coding: utf-8 -*-
"""Titel nach Stimmung: Auswahlregeln und Tempo aus den eigenen Tags."""

from __future__ import annotations

from collections import Counter

import pytest

from services.clients.audiomuse_client import AudioMuseError, SimilarHit, TextSearchOff
from services.music_intelligence import sound_search
from services.music_intelligence.audio_similarity import OUTAGE_PAUSE, TEXT_HITS, AudioSource
from services.music_intelligence.catalog import Catalog, Track, link_history


def _track(track_id, artist="", bpm=None, title="", **extra):
    artist = artist or f"Artist {track_id}"
    return Track(id=track_id, title=title or f"Titel {track_id}", artist=artist, artists=(artist,), bpm=bpm,
                 **{"duration": 200, **extra})


class _Client:
    def __init__(self, *ids, error=None):
        self.ids, self.error, self.calls = ids, error, []

    def matching_text(self, text, n):
        self.calls.append((text, n))
        if self.error:
            raise self.error
        return [SimilarHit(i, "Fremder Text", "Fremd", "", 0.5) for i in self.ids]

    def similar(self, track_id, n):
        return [SimilarHit("1", "x", "x", "", 0.1)]


def _search(tracks, client=None, **options):
    catalog = Catalog(tuple(tracks), {})
    source = AudioSource(client or _Client(*(t.id for t in tracks)))
    return sound_search.search(catalog, Counter(), link_history(catalog, []), source, prompt="sad", label="Traurig", **options)


def _ids(found):
    return [t["id"] for t in found["tracks"]]


def test_order_of_audiomuse_stays_and_an_artist_appears_three_times_at_most():
    tracks = [_track(str(i), "Viel") for i in range(5)] + [_track("x"), _track("y")]
    assert _ids(_search(tracks)) == ["0", "1", "2", "x", "y"]
    assert _ids(_search(tracks, limit=4)) == ["0", "1", "2", "x"]


def test_short_refused_and_repeated_songs_are_left_out():
    tracks = [_track("kurz", duration=30), _track("schlecht", rating=1), _track("a", "A", title="Lied"),
              _track("live", "A", title="Lied (Live)"), _track("b")]
    assert _ids(_search(tracks, use_likes=True)) == ["a", "b"]


@pytest.mark.parametrize("low, high, ids", [
    (None, None, ["80", "100", "150", "ohne"]), (80, 100, ["80", "100"]), (101, None, ["150"]), (None, 99, ["80"]), (0, 0, [])])
def test_tempo_limits_include_their_borders_and_need_a_tag(low, high, ids):
    tracks = [_track("80", bpm=80), _track("100", bpm=100), _track("150", bpm=150), _track("ohne")]
    assert _ids(_search(tracks, bpm_min=low, bpm_max=high)) == ids


def test_text_search_that_is_off_does_not_pause_the_comparison():
    client = _Client(error=TextSearchOff())
    source = AudioSource(client)
    assert source.search("sad") == ("search_off", []) == source.search("sad") and len(client.calls) == 2
    assert client.calls[0] == ("sad", TEXT_HITS)
    assert source.fetch("1", radius=False)[0] == "ok"


def test_outage_pauses_both():
    now = [0.0]
    client = _Client("1", error=AudioMuseError("unreachable", "x"))
    source = AudioSource(client, clock=lambda: now[0])
    assert source.search("sad")[0] == source.search("sad")[0] == source.fetch("1", radius=False)[0] == "unavailable"
    assert len(client.calls) == 1
    now[0], client.error = OUTAGE_PAUSE, None
    assert source.search("sad")[0] == "ok"


def test_only_unknown_titles_count_as_an_outage_and_no_hit_does_not():
    assert _search([_track("1")], _Client("weg"))["status"] == "unavailable"
    assert _search([_track("1")], _Client()) == {"status": "ok", "label": "Traurig", "tracks": []}


def test_moods_are_unique_and_described_in_english():
    assert len({m.key for m in sound_search.MOODS}) == len({m.label for m in sound_search.MOODS}) == len(sound_search.MOODS)
    assert all(m.prompt.isascii() and len(m.prompt) > 5 for m in sound_search.MOODS)
