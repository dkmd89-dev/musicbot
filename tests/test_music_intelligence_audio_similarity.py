# tests/test_music_intelligence_audio_similarity.py
# -*- coding: utf-8 -*-
"""Zuordnung der AudioMuse-Treffer: sicher oder gar nicht."""

from __future__ import annotations

import pytest

from services.clients.audiomuse_client import SimilarHit
from services.music_intelligence.audio_similarity import match_hits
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
