# tests/test_music_intelligence_releases.py
# -*- coding: utf-8 -*-
"""Neue Veröffentlichungen: Abruf, Ablage und Auswertung je Nutzer."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta

import musicbrainzngs
import pytest

from services.clients import musicbrainz_client as mb
from services.music_intelligence import catalog as cat
from services.music_intelligence import discovery_state as ds
from services.music_intelligence import releases as rl
from services.music_intelligence.discovery import Dismissed

_NOW = datetime(2026, 12, 27, 12, 0)
_NAMES = {"id-a": "Alpha", "id-b": "Beta"}


def _group(group_id="g1", title="Neu", artist=("id-a", "Alpha"), released="2026-12-18", kind="Album", secondary=(), **extra):
    return {"id": group_id, "title": title, "primary-type": kind, "secondary-type-list": list(secondary),
            "first-release-date": released, "artist-credit-phrase": artist[1],
            "artist-credit": [{"artist": {"id": artist[0], "name": artist[1]}}], **extra}


def _track(track_id, artist, title, album="", **extra):
    return cat.Track(id=track_id, title=title, artist=artist, artists=(artist,), album=album, **extra)


def _view(groups, *tracks, plays=None, **options):
    found = [rl.parse_group(g, _NAMES) for g in groups]
    snapshot = rl.Snapshot(releases=tuple(r for r in found if r))
    return rl.new_releases(snapshot, cat.Catalog(tuple(tracks), {}), plays or Counter(), **options)


# --- Was als Veröffentlichung zählt ---------------------------------------------------

def test_group_becomes_a_release_with_the_library_name():
    credit = {"artist-credit": [{"artist": {"id": "id-x", "name": "Gast"}}, " & ", {"artist": {"id": "id-a", "name": "ALPHA"}}],
              "artist-credit-phrase": "Gast & ALPHA"}
    release = rl.parse_group(_group(secondary=["Live"], **credit), _NAMES)
    assert release == rl.Release("g1", "Neu", "album", "Live", "2026-12-18", "Gast & ALPHA", ("Alpha",))


@pytest.mark.parametrize("change", [
    {"released": "2026"}, {"released": "2026-12"}, {"released": ""}, {"released": "2026-13-40"},
    {"kind": "Broadcast"}, {"kind": None}, {"secondary": ["Compilation"]}, {"secondary": ["Live", "Interview"]},
    {"artist": ("id-fremd", "Alpha")}, {"title": ""},
    # Die Kennung in den Tags gehört jemand anderem.
    {"artist": ("id-a", "Paul")},
])
def test_unusable_groups_are_left_out(change):
    assert rl.parse_group(_group(**change), _NAMES) is None


def test_spelling_of_the_same_name_does_not_matter():
    assert rl.parse_group(_group(artist=("id-a", "Älpha!")), {"id-a": "ALPHA"}).artists == ("ALPHA",)


# --- Abruf und Ablage -------------------------------------------------------------------

@pytest.fixture
def store(tmp_path):
    return rl.ReleaseStore(tmp_path / "data" / "new_releases.json")


def _ids(count):
    return {f"Artist{i}": f"id-{i}" for i in range(count)}


def _by_artist(ids, since, until):
    return [_group(f"g-{i}", f"Titel {i}", (i, f"Artist{i[3:]}")) for i in ids]


def test_many_artists_share_few_requests_and_the_result_is_kept(store):
    asked = []

    def search(ids, since, until):
        asked.append((len(ids), since.isoformat(), until.isoformat()))
        return _by_artist(ids, since, until)

    snapshot = rl.refresh(store, lambda: {**_ids(60), "Ohne Kennung": ""}, search, _NOW)
    assert asked == [(n, "2026-06-30", "2027-12-27") for n in (25, 25, 10)]
    assert (snapshot.artists_total, snapshot.artists_known, len(snapshot.releases), snapshot.complete) == (61, 60, 60, True)
    assert store.read() == snapshot and not snapshot.stale(_NOW + timedelta(hours=23))
    assert snapshot.stale(_NOW + timedelta(hours=24))


def test_no_second_request_within_the_pause(store):
    rl.refresh(store, lambda: _ids(1), _by_artist, _NOW)

    def forbidden(*_):
        raise AssertionError("zu früh gefragt")

    assert len(rl.refresh(store, forbidden, forbidden, _NOW + timedelta(minutes=9)).releases) == 1


def test_failed_part_keeps_its_old_releases_and_is_tried_again_soon(store):
    rl.refresh(store, lambda: _ids(50), _by_artist, _NOW)
    later = _NOW + timedelta(days=2)

    def half(ids, since, until):
        if "id-0" in ids:
            raise rl.ReleasesError("überlastet")
        return []

    snapshot = rl.refresh(store, lambda: _ids(50), half, later)
    # Beantwortet und leer: weg. Nicht beantwortet: alter Stand.
    assert {r.artists[0] for r in snapshot.releases} == {f"Artist{i}" for i in range(25)}
    assert not snapshot.complete and snapshot.checked_at == later
    assert not snapshot.stale(later + timedelta(minutes=5)) and snapshot.stale(later + timedelta(minutes=10))


def test_overloaded_server_is_left_alone_after_two_failures(store):
    rl.refresh(store, lambda: _ids(1), _by_artist, _NOW)
    asked = []

    def down(ids, since, until):
        asked.append(len(ids))
        raise rl.ReleasesError("überlastet")

    snapshot = rl.refresh(store, lambda: _ids(100), down, _NOW + timedelta(days=1))
    assert len(asked) == 2 and len(snapshot.releases) == 1 and snapshot.checked_at == _NOW
    assert not snapshot.may_check(_NOW + timedelta(days=1, minutes=1))


def test_next_check_asks_only_for_the_missing_artists(store):
    """MusicBrainz lehnt mal hier, mal dort ab; trotzdem kommt jeder an die Reihe."""
    asked, down = [], True

    def flaky(ids, since, until):
        asked.append(ids[0])
        if down and ids[0] in ("id-0", "id-25"):
            raise rl.ReleasesError("überlastet")
        return _by_artist(ids, since, until)

    first = rl.refresh(store, lambda: _ids(60), flaky, _NOW)
    assert (asked, first.releases, len(first.pending)) == (["id-0", "id-25"], (), 60)
    down = False
    rl.refresh(store, lambda: _ids(60), lambda ids, *a: flaky(ids, *a) if ids[0] == "id-0" else _raise(), _NOW + timedelta(minutes=10))
    asked.clear()
    done = rl.refresh(store, lambda: _ids(60), flaky, _NOW + timedelta(minutes=20))
    assert asked == ["id-25", "id-50"] and len(done.releases) == 60 and done.complete
    # Die Tagesfrist läuft ab der Prüfung aller Künstler, nicht ab dem Nachfragen.
    assert done.stale(_NOW + timedelta(hours=24)) and not done.stale(_NOW + timedelta(hours=23))


def _raise():
    raise rl.ReleasesError("überlastet")


def test_running_check_is_not_started_twice(store):
    def search(ids, since, until):
        assert rl.refresh(store, lambda: _ids(1), search, _NOW).releases == ()
        return _by_artist(ids, since, until)

    assert len(rl.refresh(store, lambda: _ids(1), search, _NOW).releases) == 1


@pytest.mark.parametrize("content", ["", "{", "[]", '{"schema_version": 99}', '{"schema_version": 1, "releases": [{"id": 1}]}'])
def test_unreadable_file_counts_as_empty(store, content):
    store.path.parent.mkdir(parents=True)
    store.path.write_text(content, encoding="utf-8")
    assert store.read() == rl.Snapshot() and store.read().stale(_NOW)


def test_artist_ids_come_from_navidrome():
    class Api:
        status = "ok"

        def make_request(self, endpoint, params):
            artists = [{"name": "Alpha", "musicBrainzId": "id-a"}, {"name": "Beta"}]
            return {"subsonic-response": {"status": self.status, "artists": {"index": [{"artist": artists}]}}}

    assert rl.fetch_artist_ids(Api()) == {"Alpha": "id-a", "Beta": ""}
    Api.status = "failed"
    with pytest.raises(rl.ReleasesError):
        rl.fetch_artist_ids(Api())


def test_client_asks_for_all_artists_at_once_and_translates_errors(monkeypatch):
    asked = {}
    monkeypatch.setattr(mb, "identify_to_musicbrainz", lambda: None)
    monkeypatch.setattr(musicbrainzngs, "search_release_groups", lambda **kw: asked.update(kw) or {"release-group-list": [1]})
    assert mb.search_new_release_groups(["x", "y"], _NOW.date(), _NOW.date()) == [1]
    assert asked == {"query": "arid:(x OR y) AND firstreleasedate:[2026-12-27 TO 2026-12-27]", "limit": 100}

    def fail(**_):
        raise musicbrainzngs.NetworkError("503")

    monkeypatch.setattr(musicbrainzngs, "search_release_groups", fail)
    with pytest.raises(mb.MusicBrainzUnavailable):
        mb.search_new_release_groups(["x"], _NOW.date(), _NOW.date())


# --- Auswertung je Nutzer ----------------------------------------------------------------

def test_what_the_library_has_is_counted_but_not_listed():
    library = [_track("1", "Alpha", "Lied (feat. Beta)", album="Sammlung"), _track("2", "Alpha", "Platte")]
    groups = [_group("a", "sammlung"), _group("b", "Lied", kind="Single"),
              _group("c", "Platte"),  # nur ein Titel heißt so, das Album fehlt
              _group("d", "Lied (Remix)", kind="Single")]  # andere Fassung
    result = _view(groups, *library)
    assert [r["id"] for r in result["releases"]] == ["c", "d"] and result["in_library"] == 2


def test_double_entries_appear_once_but_single_and_album_stay_apart():
    groups = [_group("a", "Wir"), _group("b", "WIR"), _group("c", "Wir", kind="Single")]
    assert [r["id"] for r in _view(groups, _track("1", "Alpha", "x"))["releases"]] == ["a", "c"]


def test_reasons_and_groups_use_true_numbers():
    heard = _track("1", "Alpha", "x", starred=True)
    entry = _view([_group()], heard, _track("2", "Alpha", "y"), plays=Counter({heard.key: 12}),
                  use_likes=True, discovered={"alpha"})["releases"][0]
    assert entry["groups"] == ["favorite", "often", "discovered"] and entry["plays"] == 12
    assert entry["reasons"] == ["Alpha: 12 Plays", "1 Titel mit Herz oder ab 4 Sternen",
                                "Alpha hast du vorgemerkt oder entdeckt", "2 Tracks mit Alpha in deiner Library"]
    # Herzen gehören dem eingerichteten Konto, andere Nutzer sehen sie nicht als Grund.
    plain = _view([_group()], heard)["releases"][0]
    assert plain["groups"] == [] and plain["reasons"] == ["1 Track mit Alpha in deiner Library"]


def test_refused_releases_and_artists_stay_away():
    library = [_track("1", "Alpha", "x"), _track("2", "Beta", "y")]
    groups = [_group("a"), _group("b", "Anderes"), _group("c", artist=("id-b", "Beta"))]
    result = _view(groups, *library, refused={"b"}, dismissed=Dismissed(artists=frozenset({"beta"})))
    assert [r["id"] for r in result["releases"]] == ["a"]
    # Künstler nicht mehr in der Library: keine Veröffentlichung ohne Bezug.
    assert _view(groups)["releases"] == []


def test_marked_release_survives_and_never_blocks_tracks():
    state = {"recommendations": {}, "events": [], "daily": []}
    content = ds.release_content("g1", "Lied", "Alpha")
    ds.set_status(state, content, "not_interested", _NOW)
    index = ds.ContentIndex(cat.Catalog((), {}), ds.marked_releases(state))
    assert index.resolve("release", "g1") == content == index.by_key("release:g1")
    assert index.resolve("release", "fremd") is None
    # Eine abgelehnte Single ist kein abgelehnter Titel der Library.
    assert ds.dismissed(state) == Dismissed()
