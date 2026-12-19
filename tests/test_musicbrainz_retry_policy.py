"""Begrenzte Retries für musicbrainzngs.

Live-Befund: Antwortet MusicBrainz mit HTTP 503 (Drosselung), wiederholt
musicbrainzngs standardmäßig 8-mal mit wachsender Pause (0+2+4+...+14 s = 56 s).
Der Download blockierte dadurch pro MusicBrainz-Aufruf ~1 Minute, bevor der
Last.fm-Fallback griff.
"""
import urllib.error
from unittest.mock import MagicMock, patch

import musicbrainzngs
import pytest

from config import Config
from services.clients import musicbrainz_client
from services.clients.musicbrainz_client import (
    MusicBrainzClient,
    configure_musicbrainz_retries,
)


class Always503:
    def __init__(self):
        self.calls = 0

    def open(self, req, body=None):
        self.calls += 1
        raise urllib.error.HTTPError("http://x", 503, "Service Unavailable", {}, None)


def run_safe_read(opener):
    with patch("musicbrainzngs.musicbrainz.time.sleep") as sleep:
        with pytest.raises(musicbrainzngs.NetworkError):
            musicbrainzngs.musicbrainz._safe_read(opener, MagicMock())
    return sleep


def test_retries_are_limited_to_configured_value():
    configure_musicbrainz_retries()
    opener = Always503()

    run_safe_read(opener)

    assert opener.calls == Config.MUSICBRAINZ_MAX_RETRIES
    assert Config.MUSICBRAINZ_MAX_RETRIES < 8


def test_worst_case_wait_is_far_below_the_old_56_seconds():
    configure_musicbrainz_retries()

    sleep = run_safe_read(Always503())

    total = sum(call.args[0] for call in sleep.call_args_list)
    assert total <= 15


def test_configuring_twice_does_not_stack_wrappers():
    configure_musicbrainz_retries()
    configure_musicbrainz_retries()
    opener = Always503()

    run_safe_read(opener)

    assert opener.calls == Config.MUSICBRAINZ_MAX_RETRIES


def test_client_init_applies_the_policy():
    MusicBrainzClient(logger=MagicMock())
    opener = Always503()

    run_safe_read(opener)

    assert opener.calls == Config.MUSICBRAINZ_MAX_RETRIES


def test_successful_request_is_not_retried():
    configure_musicbrainz_retries()
    ok = MagicMock()
    ok.open.return_value.read.return_value = b"<x/>"

    with patch("musicbrainzngs.musicbrainz.time.sleep") as sleep:
        result = musicbrainzngs.musicbrainz._safe_read(ok, MagicMock())

    assert result == b"<x/>"
    assert ok.open.call_count == 1
    sleep.assert_not_called()
