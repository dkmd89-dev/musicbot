"""
Jahr eines Einzel-Downloads: erstes Erscheinen der Release-Gruppe (Single,
EP, Album ohne Live/Sampler/Remix), sonst das Jahr aus YouTube.
"""

import asyncio
import logging
from types import SimpleNamespace

import pytest

from services.clients import musicbrainz_client as mbc
from services.metadata.album_processor import AlbumProcessor


def _group(title, artist, date, primary="Single", secondary=()):
    return {
        "title": title,
        "first-release-date": date,
        "primary-type": primary,
        "secondary-type-list": list(secondary),
        "artist-credit-phrase": artist,
    }


def _client(monkeypatch, *groups):
    async def search(query, search_type):
        assert search_type == "release-group"
        return {"release-group-list": list(groups)}

    monkeypatch.setattr(mbc, "cached_musicbrainz_search", search)
    client = mbc.MusicBrainzClient.__new__(mbc.MusicBrainzClient)
    client.logger = logging.getLogger("test")
    return client


def _year(client, title="September", artist="Earth, Wind & Fire"):
    return asyncio.run(client.fetch_original_year(title, artist))


def test_earliest_studio_release_group_wins(monkeypatch):
    client = _client(
        monkeypatch,
        _group("September", "Earth, Wind & Fire", "2015-11-13"),
        _group("September", "Earth, Wind & Fire", "1978"),
    )

    assert _year(client) == 1978


@pytest.mark.parametrize(
    "group",
    [
        _group("September", "Earth, Wind & Fire", "1996", "Album", ["Live"]),
        _group("September", "Earth, Wind & Fire", "1970", "Album", ["Compilation"]),
        _group("September", "Earth, Wind & Fire", "1970", "Broadcast"),
        _group("September Song", "Earth, Wind & Fire", "1970"),
        _group("September", "Somebody Else", "1970"),
        _group("September", "Earth, Wind & Fire", ""),
    ],
)
def test_unsuitable_release_groups_are_ignored(monkeypatch, group):
    assert _year(_client(monkeypatch, group)) is None


def test_spelling_of_the_artist_credit_does_not_matter(monkeypatch):
    client = _client(
        monkeypatch,
        _group("Dog Days Are Over", "Florence + the Machine", "2008-11-23"),
    )

    assert _year(client, "Dog Days Are Over", "Florence + The Machine") == 2008


@pytest.mark.parametrize("title", ["Song (Remix)", "Song (Live)", "Song (2010 Version)"])
def test_other_versions_do_not_get_the_original_year(monkeypatch, title):
    client = _client(monkeypatch, _group(title, "A", "1980"))

    assert _year(client, title, "A") is None


def _processor(original):
    async def fetch_original_year(title, artist):
        if isinstance(original, Exception):
            raise original
        return original

    processor = AlbumProcessor.__new__(AlbumProcessor)
    processor.logger = logging.getLogger("test")
    processor._mb_client = SimpleNamespace(fetch_original_year=fetch_original_year)
    return processor


@pytest.mark.parametrize(
    "original, youtube, expected",
    [
        (1978, 2013, 1978),
        (2018, 2017, 2017),
        (None, 2012, 2012),
        (RuntimeError("503"), 2012, 2012),
    ],
)
def test_youtube_year_is_the_fallback(original, youtube, expected):
    year = asyncio.run(_processor(original).resolve_single_year("A", "T", youtube))

    assert year == expected


def _recording(recording_id, *secondary):
    release_group = {"secondary-type-list": list(secondary)}
    return {"id": recording_id, "release-list": [{"release-group": release_group}]}


@pytest.mark.parametrize(
    "title, expected", [("Song", "studio"), ("Song (Live)", "live")]
)
def test_live_recording_loses_a_tie_unless_the_title_asks_for_it(title, expected):
    candidates = [_recording("live", "Live"), _recording("studio")]

    ordered = mbc.MusicBrainzClient.studio_first(candidates, title)

    assert ordered[0]["id"] == expected
