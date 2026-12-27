# tests/test_music_intelligence_hybrid.py
# -*- coding: utf-8 -*-
"""Rangfusion und Klangverlauf gegen von Hand gerechnete Werte."""

from __future__ import annotations

import itertools

import pytest

from services.music_intelligence.audio_similarity import Candidate
from services.music_intelligence.catalog import Track
from services.music_intelligence.discovery import Dismissed
from services.music_intelligence.hybrid import (
    FusionSettings, fuse, limit_per_artist, order_flow, smooth_tempo, usable,
)
from services.music_intelligence.play_matching import MatchStatus


def _track(track_id, artist=None, title=None, **extra):
    artist = f"Artist {track_id}" if artist is None else artist
    return Track(id=track_id, title=title or f"Titel {track_id}", artist=artist, artists=(artist,), **extra)


A, B, C, D = (_track(i) for i in "abcd")
BASE = _track("basis", "Basis", "Lied")


def _ids(items):
    return [i.track.id for i in items]


# --- Rangfusion --------------------------------------------------------------------------

def test_scores_match_the_formula():
    fused = fuse([A, B], [B, C])
    assert _ids(fused) == ["b", "a", "c"]
    assert [f.score for f in fused] == pytest.approx([1 / 22 + 1 / 21, 1 / 21, 1 / 22])
    assert [(f.local_rank, f.audio_rank) for f in fused] == [(2, 1), (1, None), (None, 2)]


def test_weights_shift_the_order_and_zero_switches_a_source_off():
    assert _ids(fuse([A], [B], FusionSettings(weight_audio=2))) == ["b", "a"]
    assert _ids(fuse([A], [B], FusionSettings(weight_local=2))) == ["a", "b"]
    only_audio = fuse([A, B], [C, B], FusionSettings(weight_local=0))
    assert _ids(only_audio) == ["c", "b"] and only_audio[1].score == pytest.approx(1 / 22)


def test_smaller_k_favours_a_single_top_rank():
    fillers = [_track(f"l{i}") for i in range(28)]
    others = [_track(f"r{i}") for i in range(39)]
    local, audio = [A, *fillers, B], [*others, B]  # A: 1/–, B: 30/40
    order = {60: _ids(fuse(local, audio, FusionSettings(k=60))), 20: _ids(fuse(local, audio))}  # 20 ist Standard
    assert order[60].index("b") < order[60].index("a") and order[20].index("a") < order[20].index("b")


def test_missing_sources_and_identical_lists():
    assert _ids(fuse([A, B], [])) == ["a", "b"] == _ids(fuse([], [A, B])) == _ids(fuse([A, B], [A, B]))
    assert fuse([], []) == []


def test_only_the_first_candidates_count():
    assert _ids(fuse([A, B, C], [D, C], FusionSettings(candidates=1))) == ["a", "d"]


def test_ties_are_always_resolved_the_same_way():
    # gleicher Wert und gleicher bester Rang: Artist und Titel entscheiden
    assert _ids(fuse([B], [A])) == ["a", "b"] == _ids(fuse([A], [B]))


def test_same_title_in_two_files_adds_up_but_other_versions_do_not():
    album, single = _track("album", "X", "Song"), _track("single", "X", "Song")
    fused = fuse([album], [single])
    assert _ids(fused) == ["album"] and fused[0].score == pytest.approx(2 / 21)
    live = _track("live", "X", "Song (Live)")
    fused = fuse([A, album], [live])
    assert _ids(fused) == ["a", "live"] and fused[1].score == pytest.approx(1 / 21)


@pytest.mark.parametrize("values", [
    {"k": 0}, {"k": -1}, {"k": float("nan")}, {"k": float("inf")}, {"weight_local": -1}, {"weight_audio": float("nan")},
    {"weight_local": 0, "weight_audio": 0}, {"candidates": 0},
])
def test_invalid_settings_are_refused(values):
    with pytest.raises(ValueError):
        FusionSettings(**values)


def test_artist_limit_keeps_the_order():
    tracks = [_track(f"x{i}", "X" if i % 2 else "x") for i in range(4)]
    fused = fuse([*tracks, A], [])
    assert _ids(limit_per_artist(fused)) == ["x0", "x1", "a"] and _ids(limit_per_artist(fused, 1)) == ["x0", "a"]


# --- Ausschlüsse ---------------------------------------------------------------------------

def test_excluded_tracks_leave_no_gap_in_the_ranking():
    tracks = [BASE, _track("live", "Basis", "Lied (Live)"), _track("schlecht", rating=1), _track("nein", "Nein"),
              _track("stück", "Y", "Weg (Remix)"), A, _track("a2", A.artist, A.title + " (Live)"), B]
    refused = Dismissed(artists=frozenset({"nein"}), songs=frozenset({("y", "weg")}))
    kept = usable(tracks, BASE, use_likes=True, dismissed=refused)
    assert [t.id for t in kept] == ["a", "b"]
    assert [f.local_rank for f in fuse(kept, [])] == [1, 2]
    assert "schlecht" in [t.id for t in usable(tracks, BASE, use_likes=False, dismissed=refused)]


# --- Klangverlauf --------------------------------------------------------------------------

def _walk(*tracks):
    return [Candidate(t, 0.9 - i / 100, MatchStatus.EXACT, i) for i, t in enumerate(tracks)]


def test_walk_is_kept_and_never_sorted_by_distance():
    steps = order_flow(_walk(D, A, C, B), BASE)  # Abstände fallen, ohne Tempo zählt nur die Folge
    assert _ids(steps) == ["d", "a", "c", "b"] and all(s.direct for s in steps)
    even = [_track(str(i), bpm=100) for i in range(12)]
    assert _ids(order_flow(_walk(*even), _track("s", bpm=100))) == [str(i) for i in range(12)]


def test_smoother_transition_moves_up_and_is_not_called_direct():
    base = _track("s", bpm=100)
    fast, near = _track("fast", bpm=180), _track("near", bpm=102)
    steps = order_flow(_walk(fast, near), base)
    assert [(s.track.id, s.direct) for s in steps] == [("near", False), ("fast", False)]


def test_real_flow_loses_its_largest_jump():
    """„7 Mädchen“ mit der Folge vom 2026-12-27: 79 auf 140 BPM verschwindet."""
    tempos = (112, 135, 153, 79, 140, 79, 120, 117, 140, 90, 124, 144)
    pool = [_track(str(i), bpm=bpm) for i, bpm in enumerate(tempos)]
    smooth = [t.bpm for t in smooth_tempo(pool, _track("s", bpm=136))]
    assert smooth == [112, 135, 153, 140, 120, 79, 79, 90, 117, 124, 140, 144]


def test_a_removed_track_breaks_the_direct_link():
    refused = Dismissed(artists=frozenset({A.artist.casefold()}))
    steps = order_flow(_walk(D, A, C, B), BASE, dismissed=refused)
    assert [(s.track.id, s.direct) for s in steps] == [("d", True), ("c", False), ("b", True)]
    assert order_flow([], BASE) == []


def _jumps(base, tracks):
    return sum(abs(a.bpm - b.bpm) for a, b in zip([base, *tracks], tracks))


def test_smoothing_is_the_best_order_within_two_places():
    base = _track("s", bpm=100)
    pool = [_track(str(i), bpm=bpm) for i, bpm in enumerate((180, 170, 100, 101, 140, 103))]
    for order in itertools.islice(itertools.permutations(pool), 0, None, 7):
        result = smooth_tempo(order, base)
        assert sorted(t.id for t in result) == sorted(t.id for t in order)
        allowed = [p for p in itertools.permutations(order) if all(abs(order.index(t) - i) <= 2 for i, t in enumerate(p))]
        assert result in [list(p) for p in allowed] and _jumps(base, result) == min(_jumps(base, p) for p in allowed)


def test_smoothing_changes_the_order_but_not_the_choice():
    pool = [_track(str(i), bpm=bpm) for i, bpm in enumerate((180, 60, 175, 65, 120, 100))]
    assert sorted(_ids(order_flow(_walk(*pool), _track("s", bpm=100), 4))) == ["0", "1", "2", "3"]


def test_flow_has_at_most_three_tracks_with_an_artist_including_the_start():
    base = Track(id="s", title="Start", artist="Paula • Gast", artists=("Paula", "Gast"))
    guest = Track(id="gast", title="Als Gast", artist="Haft • PAULA", artists=("Haft", "PAULA"))
    walk = _walk(_track("p1", "Paula"), guest, _track("p2", "Paula"), A, *[_track(f"x{i}", "X") for i in range(4)], B)
    assert _ids(order_flow(walk, base)) == ["p1", "gast", "a", "x0", "x1", "x2", "b"]


def test_very_short_tracks_are_left_out_unknown_length_stays():
    tracks = [_track("skit", duration=44), _track("lied", duration=45), _track("offen", duration=0)]
    assert [t.id for t in usable(tracks, BASE)] == ["lied", "offen"]
    assert _ids(order_flow(_walk(*tracks), BASE)) == ["lied", "offen"]


def test_versions_and_repeats_appear_once_at_their_first_place():
    first, live = _track("1", "X", "Song"), _track("2", "X", "Song (Live)")
    assert _ids(order_flow(_walk(first, A, live, A, B), BASE)) == ["1", "a", "b"]


def test_order_does_not_depend_on_the_call():
    walk = _walk(*[_track(str(i), bpm=90 + 7 * i % 40) for i in range(20)])
    assert order_flow(walk, BASE) == order_flow(walk, BASE)
