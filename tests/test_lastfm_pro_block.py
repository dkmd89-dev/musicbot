"""Last.fm-API verlangt für getTopTags eine Pro-Subscription (Fehler 33).

Der Aufruf scheitert deshalb bei jedem Download. Der Client soll das einmal
melden, dann für einen Zeitraum nicht mehr anfragen und die bisherige
Rückgabeform (leere Tags) beibehalten.
"""
from unittest.mock import MagicMock

import pylast
import pytest

from services.clients import lastfm_client
from services.clients.lastfm_client import LastFMClient

PRO_MESSAGE = "Pro Required - The owner of this API key must have an active Pro subscription to call this method"


class FakeArtist:
    def __init__(self, error=None, tags=None):
        self.calls = 0
        self.error = error
        self.tags = tags or []

    def get_top_tags(self, limit=10):
        self.calls += 1
        if self.error:
            raise self.error
        return [MagicMock(item=MagicMock(get_name=MagicMock(return_value=t))) for t in self.tags]


class FakeNetwork:
    def __init__(self, artist):
        self.artist = artist
        self.track_calls = 0

    def get_artist(self, name):
        return self.artist

    def get_track(self, artist, title):
        self.track_calls += 1
        track = MagicMock()
        track.get_top_tags.side_effect = pylast.WSError("Last.fm", "33", PRO_MESSAGE)
        return track


@pytest.fixture(autouse=True)
def reset_block():
    lastfm_client.reset_pro_block()
    yield
    lastfm_client.reset_pro_block()


def make_client(artist):
    client = LastFMClient.__new__(LastFMClient)
    client.logger = MagicMock()
    client.network = FakeNetwork(artist)
    return client


def pro_error():
    return pylast.WSError("Last.fm", "33", PRO_MESSAGE)


def test_pro_error_returns_empty_tags_and_keeps_result_shape():
    client = make_client(FakeArtist(error=pro_error()))

    info, tags = client._get_lastfm_data("Focus", "Ariana Grande")

    assert tags == []
    assert info["title"] == "Focus" and info["artist"] == "Ariana Grande"


def test_pro_error_blocks_further_requests():
    artist = FakeArtist(error=pro_error())
    client = make_client(artist)

    client._get_lastfm_data("Focus", "Ariana Grande")
    client._get_lastfm_data("Riptide", "Vance Joy")

    assert artist.calls == 1
    assert client.network.track_calls == 0
    assert lastfm_client.is_pro_blocked()


def test_pro_error_is_warned_once_not_per_download():
    client = make_client(FakeArtist(error=pro_error()))

    client._get_lastfm_data("a", "x")
    client._get_lastfm_data("b", "y")
    client._get_lastfm_data("c", "z")

    pro_warnings = [c for c in client.logger.warning.call_args_list if "Pro" in str(c)]
    assert len(pro_warnings) == 1


def test_block_expires_and_requests_resume(monkeypatch):
    artist = FakeArtist(error=pro_error())
    client = make_client(artist)
    now = [1000.0]
    monkeypatch.setattr(lastfm_client.time, "monotonic", lambda: now[0])

    client._get_lastfm_data("a", "x")
    now[0] += lastfm_client.PRO_BLOCK_SECONDS + 1
    client._get_lastfm_data("b", "y")

    assert artist.calls == 2


def test_other_api_errors_do_not_block():
    other = pylast.WSError("Last.fm", "11", "Service Offline")
    artist = FakeArtist(error=other)
    client = make_client(artist)

    client._get_lastfm_data("a", "x")
    client._get_lastfm_data("b", "y")

    assert artist.calls == 2
    assert not lastfm_client.is_pro_blocked()


def test_working_api_still_returns_tags():
    client = make_client(FakeArtist(tags=["Pop", "R&B"]))

    _info, tags = client._get_lastfm_data("a", "x")

    assert tags[:2] == ["pop", "r&b"]
    assert not lastfm_client.is_pro_blocked()
