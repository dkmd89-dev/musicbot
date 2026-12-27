# tests/test_music_intelligence_audio_similarity.py
# -*- coding: utf-8 -*-
"""AudioMuse-Treffer: Ausfallpause und Zuordnung, sicher oder gar nicht."""

from __future__ import annotations

import pytest

from services.clients.audiomuse_client import AudioMuseError, SimilarHit, TrackNotAnalyzed
from services.music_intelligence.audio_similarity import OUTAGE_PAUSE, AudioSource, get_source, match_hits
from services.music_intelligence.catalog import Catalog, Track
from services.music_intelligence.play_matching import MatchStatus, PlayMatcher


def _track(track_id, title, *artists, album="", duration=200):
    return Track(id=track_id, title=title, artist=" • ".join(artists), artists=artists, album=album, duration=duration)


_MATCHER = PlayMatcher(Catalog((
    _track("1", "Atlantis", "Paula", "Gast"),
    _track("2", "Song", "Alpha"),
    _track("3", "Song (Live)", "Alpha"),
    _track("4", "Doppelt", "Beta", "X", album="Erstes"),
    _track("5", "Doppelt", "Beta", "Y", album="Zweites"),
    _track("6", "Intro", "Alpha", album="Erstes"),
    _track("7", "September", "Earth, Wind & Fire"),
    _track("8", "Einzeln", "Gamma", album="Album"),
    _track("9", "Einzeln", "Gamma", album="Single"),
), {}))


def _hit(title, artist, item_id="veraltet", album="", distance=0.1):
    return SimilarHit(item_id, title, artist, album, distance)


@pytest.mark.parametrize("hit, track_id, status", [
    (_hit("Ganz anders", "Jemand", "2"), "2", "exact"),              # die ID gewinnt
    (_hit("Intro", "Alpha", "6"), "6", "exact"),
    (_hit("SONG", "alpha"), "2", "matched"),
    (_hit("Atlantis (feat. Gast)", "Paula"), "1", "matched"),
    (_hit("Atlantis", "Paula • Neuer Gast"), "1", "matched"),
    (_hit("Song (Live)", "Alpha"), "3", "matched"),
    (_hit("September", "Earth, Wind & Fire"), "7", "matched"),
    (_hit("Einzeln", "Gamma", album="Single"), "8", "matched"),      # gleicher Name: der erste im Katalog
    (_hit("Song (Remix)", "Alpha"), None, "unmatched"),
    (_hit("Song (Acoustic)", "Alpha"), None, "unmatched"),
    (_hit("September", "Earth"), None, "unmatched"),
    (_hit("Intro", "Alpha", album="Erstes"), None, "unmatched"),
    (_hit("Song", "Beta"), None, "unmatched"),
    (_hit("Doppelt", "Beta", album="Erstes"), None, "ambiguous"),    # ohne Dauer nicht zu entscheiden
    (_hit("???", "", ""), None, "unmatched"),
])
def test_match_status(hit, track_id, status):
    track, found = _MATCHER.identify({"id": hit.item_id, "artist": hit.artist, "title": hit.title, "album": hit.album})
    assert (track.id if track else None, found) == (track_id, status)


def test_order_and_positions_survive_and_the_rest_is_counted():
    matched = match_hits(_MATCHER, [
        _hit("x", "x", "3", distance=0.4), _hit("Fremd", "Niemand"), _hit("Doppelt", "Beta"), _hit("Song", "Alpha", distance=0.2)])
    assert [(c.track.id, c.position, c.distance, c.status) for c in matched.candidates] == [
        ("3", 0, 0.4, MatchStatus.EXACT), ("2", 3, 0.2, MatchStatus.MATCHED)]
    assert (matched.ambiguous, matched.unmatched) == (1, 1)
    assert match_hits(_MATCHER, []).candidates == ()


# --- Ausfallpause --------------------------------------------------------------------------

class _Client:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), 0

    def similar(self, track_id, n):
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_after_an_outage_there_is_a_pause_and_then_a_new_attempt():
    now, hits = [100.0], [_hit("Song", "Alpha")]
    client = _Client(AudioMuseError("timeout", "zu langsam"), hits, hits)
    source = AudioSource(client, clock=lambda: now[0])
    assert source.fetch("1", radius=False) == ("unavailable", [])
    now[0] += OUTAGE_PAUSE - 1
    assert source.fetch("2", radius=False) == ("unavailable", []) and client.calls == 1
    now[0] += 1
    assert source.fetch("2", radius=False) == ("ok", hits) == source.fetch("2", radius=False)


def test_unknown_tracks_do_not_pause_the_others():
    hits = [_hit("Song", "Alpha")]
    source = AudioSource(_Client(TrackNotAnalyzed(), [], hits), clock=lambda: 0.0)
    assert [source.fetch(i, radius=False)[0] for i in "123"] == ["not_analyzed", "not_analyzed", "ok"]


@pytest.mark.parametrize("url, configured", [("", False), ("http://192.168.1.5:8000", False), ("http://127.0.0.1:8000", True)])
def test_source_stays_off_without_a_usable_setup(monkeypatch, url, configured):
    for name, value in (("URL", url), ("USER", "u"), ("PASSWORD", "p")):
        monkeypatch.setenv(f"AUDIOMUSE_{name}", value)
    get_source.cache_clear()
    try:
        assert get_source().configured is configured and get_source() is get_source()
    finally:
        get_source.cache_clear()
