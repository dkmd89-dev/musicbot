# tests/test_music_intelligence_discovery_state.py
# -*- coding: utf-8 -*-
"""Merkliste und Verlauf von Discovery: Speichern, Schutz der Datei, Filter, Tagesvorschlag."""

from __future__ import annotations

import json
import multiprocessing
from collections import Counter
from datetime import date, datetime, timedelta

import pytest

from services.music_intelligence import discovery_state as ds
from services.music_intelligence.catalog import Catalog, Track
from services.music_intelligence.discovery import (
    Dismissed, build_profiles, long_unplayed, recommend_new_artists, rediscover_artists, similar_artists,
)
from services.music_intelligence.play_matching import PlayMatcher
from services.music_intelligence.track_picks import recommend_tracks

NOW = datetime(2026, 6, 1, 12, 0)


def _track(track_id, artist, title=None, *guests, genres=("Soul",)):
    return Track(id=track_id, title=title or f"T{track_id}", artist=" • ".join((artist, *guests)),
                 artists=(artist, *guests), genres=genres, bpm=100, duration=200)


CATALOG = Catalog((
    _track("1", "Nina", "Eins"), _track("2", "Nina", "Zwei"), _track("2b", "Nina", "Zwei"),
    _track("3", "Omar", "Drei"), _track("4", "Omar", "Drei (Instrumental)"),
), {})
INDEX = ds.ContentIndex(CATALOG)


def _content(track_id):
    return INDEX.resolve("track", track_id)


@pytest.fixture
def store(tmp_path):
    return ds.DiscoveryStateStore(tmp_path / "discovery_state", 7)


def _mark(store, track_id, status, now=NOW):
    store.update(lambda s: ds.set_status(s, _content(track_id), status, now))


def test_status_survives_a_new_store_and_keeps_the_history(store):
    _mark(store, "1", "later")
    _mark(store, "1", "discovered")
    _mark(store, "1", "discovered")  # gleicher Status: kein weiteres Ereignis
    _mark(store, "1", None)
    state, complete = ds.DiscoveryStateStore(store.path.parent, 7).read()
    assert complete and state["schema_version"] == 1 and state["user_id"] == "7"
    assert state["recommendations"] == {}
    assert [e["event_type"] for e in state["events"]] == ["later", "discovered", "reopened"]
    assert len({e["event_id"] for e in state["events"]}) == 3


def test_users_are_separated(store, tmp_path):
    _mark(store, "1", "later")
    assert ds.DiscoveryStateStore(tmp_path / "discovery_state", 8).read()[0]["recommendations"] == {}


def test_status_belongs_to_the_track_not_to_its_id(store):
    _mark(store, "2", "later")
    key = _content("2b").recommendation_id
    assert key in store.read()[0]["recommendations"] and INDEX.track_ids[key] == ["2", "2b"]
    renewed = ds.ContentIndex(Catalog((_track("neu", "Nina", "Zwei"),), {}))
    assert renewed.by_key(key).content_id == "neu"
    assert INDEX.resolve("track", "fehlt") is None and INDEX.resolve("artist", "nina ").name == "Nina"


@pytest.mark.parametrize("content", [b"{kaputt", b"[]", b"\xff\xfe", b'{"schema_version": 1, "recommendations": []}'])
def test_broken_file_is_kept_aside_and_never_lost(store, content):
    store.path.parent.mkdir(parents=True)
    store.path.write_bytes(content)
    assert store.read() == (store._empty(), False)
    assert store.path.read_bytes() == content  # Lesen verändert nichts
    _mark(store, "1", "later")
    assert [p.read_bytes() for p in store.path.parent.glob("*.corrupt-*")] == [content]
    assert store.read()[1] is True


def test_single_broken_entries_do_not_hide_the_valid_ones(store):
    _mark(store, "1", "later")
    raw = json.loads(store.path.read_text(encoding="utf-8"))
    raw["recommendations"]["track:x"] = {"status": "unbekannt"}
    raw["events"].append({"event_type": "later"})
    store.path.write_text(json.dumps(raw), encoding="utf-8")
    state, complete = store.read()
    assert not complete and list(state["recommendations"]) == [_content("1").recommendation_id] and len(state["events"]) == 1


def test_newer_format_is_not_overwritten(store):
    store.path.parent.mkdir(parents=True)
    store.path.write_text('{"schema_version": 2}', encoding="utf-8")
    assert store.read()[1] is False
    with pytest.raises(ds.DiscoveryStateError):
        _mark(store, "1", "later")
    assert store.path.read_text(encoding="utf-8") == '{"schema_version": 2}'


def test_failed_write_keeps_the_previous_state(store, monkeypatch):
    _mark(store, "1", "later")
    before = store.path.read_bytes()

    def _full(*_):
        raise OSError("voll")

    monkeypatch.setattr("utils.atomic_file.os.replace", _full)
    with pytest.raises(ds.DiscoveryStateError):
        _mark(store, "3", "later")
    assert store.path.read_bytes() == before and not list(store.path.parent.glob("*.tmp"))


def _write_many(directory, worker):
    store = ds.DiscoveryStateStore(directory, 7)
    for i in range(15):
        content = ds.Content("artist", f"a{worker}-{i}", "n", "n", f"artist:a{worker}-{i}")
        store.update(lambda s, c=content: ds.set_status(s, c, "later", NOW))


def test_parallel_processes_lose_nothing(store):
    context = multiprocessing.get_context("spawn")
    workers = [context.Process(target=_write_many, args=(store.path.parent, n)) for n in range(3)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(60)
    state, complete = store.read()
    assert complete and len(state["recommendations"]) == 45 and len(state["events"]) == 45


def test_shown_counts_once_a_day_and_never_displaces_decisions(store, monkeypatch):
    items = [_content("1"), _content("2"), _content("2b")]
    assert store.update(lambda s: ds.record_events(s, items, "shown", NOW)) == 2
    assert store.update(lambda s: ds.record_events(s, items, "shown", NOW)) == 0
    assert store.update(lambda s: ds.record_events(s, items, "shown", NOW + timedelta(days=1))) == 2
    _mark(store, "1", "later")
    monkeypatch.setattr(ds, "MAX_SHOWN_EVENTS", 3)
    store.update(lambda s: ds.record_events(s, items, "shown", NOW + timedelta(days=2)))
    events = store.read()[0]["events"]
    assert Counter(e["event_type"] for e in events) == {"shown": 3, "later": 1}
    assert [e["timestamp"][:10] for e in events if e["event_type"] == "shown"] == ["2026-06-02", "2026-06-03", "2026-06-03"]


def test_playlist_marks_only_recommended_tracks_and_respects_own_choices(store):
    store.update(lambda s: ds.record_events(s, [_content("1")], "shown", NOW))
    _mark(store, "3", "later")
    count = store.update(lambda s: ds.record_playlist(s, [_content(i) for i in ("1", "2", "3", "3")], NOW))
    marks = {k: v["status"] for k, v in store.read()[0]["recommendations"].items()}
    assert count == 2
    assert marks == {_content("1").recommendation_id: "in_playlist", _content("3").recommendation_id: "later"}


def test_dismissed_track_covers_its_versions_and_artist_covers_its_tracks(store):
    _mark(store, "3", "not_interested")
    refused = ds.dismissed(store.read()[0])
    assert [refused.track(t) for t in CATALOG.tracks] == [False, False, False, True, True]
    store.update(lambda s: ds.set_status(s, INDEX.resolve("artist", "Nina"), "not_interested", NOW))
    assert all(ds.dismissed(store.read()[0]).track(t) for t in CATALOG.tracks)
    _mark(store, "3", "discovered")
    assert not ds.dismissed(store.read()[0]).track(CATALOG.tracks[3])


def test_every_recommendation_leaves_out_what_was_dismissed():
    catalog = Catalog((
        *(_track(f"n{i}", "Nina") for i in range(4)), *(_track(f"o{i}", "Omar") for i in range(4)),
        *(_track(f"p{i}", "Pia") for i in range(4)),
        _track("g1", "Nina", "Duett", "Gast"), _track("g2", "Nina", "Duett 2", "Gast"),
        *(_track(f"f{i}", f"F{i}", genres=(f"G{i}",)) for i in range(20)),
    ), {})
    history = [(NOW - timedelta(days=100), {"artist": "Pia", "title": "Tp0"})] * 12 \
        + [(NOW, {"artist": "Nina", "title": "Tn0"})] * 5
    linked = PlayMatcher(catalog).link(history)
    plays = Counter(t.key for _, t in linked.plays)
    profiles = build_profiles(catalog, plays)
    since = NOW - timedelta(days=30)

    def names(refused):
        tracks = recommend_tracks(catalog, plays, linked, since, 30, dismissed=refused)
        return {
            "similar": {e["name"] for e in similar_artists(profiles, "Nina", dismissed=refused)},
            "new": {e["name"] for e in recommend_new_artists(profiles, plays, dismissed=refused)},
            "taste": {e["name"] for e in rediscover_artists(profiles, plays, dismissed=refused)},
            "long": {e["artist"] for e in long_unplayed(catalog, history, linked=linked, dismissed=refused)},
            "tracks": {e["artist"] for row in ("for_you", "unheard") for e in tracks[row]},
        }

    everything, less = names(Dismissed()), names(Dismissed(artists=frozenset({"omar", "gast", "pia"})))
    assert "Omar" in everything["similar"] and "Gast" in everything["new"] and "Omar" in everything["taste"]
    assert everything["long"] == {"Pia"} and {"Nina", "Omar"} <= everything["tracks"]
    assert all(not {"Omar", "Gast", "Pia"} & found for found in less.values())
    assert "Nina" in less["tracks"]


def _entries(*ids):
    return [{"id": i, "title": i, "reasons": ["Grund"]} for i in ids]


def test_daily_pick_is_the_best_one_stays_for_the_day_and_changes_tomorrow(store):
    state = store._empty()
    first, second = date(2026, 6, 1), date(2026, 6, 2)
    assert ds.pick_daily(state, _entries("1", "2", "3"), INDEX, first)["id"] == "1"
    # Andere Reihenfolge oder ein Play am selben Tag ändert nichts.
    assert ds.pick_daily(state, _entries("3", "2"), INDEX, first)["id"] == "1"
    assert ds.pick_daily(state, _entries("1", "2", "3"), INDEX, second)["id"] == "2"
    assert [p["date"] for p in state["daily"]] == ["2026-06-01", "2026-06-02"]


def test_daily_pick_repeats_the_oldest_and_never_the_dismissed(store):
    state = store._empty()
    for day in (1, 2):
        ds.pick_daily(state, _entries("1", "3"), INDEX, date(2026, 6, day))
    assert ds.pick_daily(state, _entries("3", "1"), INDEX, date(2026, 6, 3))["id"] == "1"
    ds.set_status(state, _content("1"), "not_interested", NOW)
    assert ds.pick_daily(state, _entries("3", "1"), INDEX, date(2026, 6, 3))["id"] == "3"
    ds.set_status(state, INDEX.resolve("artist", "Omar"), "not_interested", NOW)
    assert ds.pick_daily(state, _entries("3", "1"), INDEX, date(2026, 6, 3)) is None
    assert ds.pick_daily(store._empty(), [], INDEX, date(2026, 6, 3)) is None
