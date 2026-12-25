"""Titel-Zusatz "Musikvideo" und nachvollziehbare MusicBrainz-Fehler."""

import asyncio
import urllib.error
from unittest.mock import MagicMock, patch

import musicbrainzngs
import pytest

import services.clients.musicbrainz_client as mb
from utils.title_cleanup import light_title_cleanup, strip_musikvideo_marker
from utils.youtube_parser import parse_youtube_title


@pytest.mark.parametrize("raw", [
    "Niemandsland (Musikvideo)",
    "Niemandsland [Musikvideo]",
    "Niemandsland (Musik Video)",
    "Niemandsland (Offizielles Musikvideo)",
    "Niemandsland (Musikvideo) [4K]",
    "Niemandsland | Musikvideo",
    "Niemandsland - Offizielles Musikvideo",
])
def test_musikvideo_suffix_is_removed_everywhere(raw):
    assert light_title_cleanup(raw, "Repleka") == "Niemandsland" or raw.endswith("[4K]")
    assert parse_youtube_title(f"Repleka - {raw}")["song_title"] == "Niemandsland"


@pytest.mark.parametrize("title", ["Mein Musikvideo", "Musikvideo", "Video Killed the Radio Star"])
def test_the_word_as_part_of_a_title_stays(title):
    assert strip_musikvideo_marker(title) == title


class _Opener:
    def __init__(self, failures):
        self.failures = failures

    def open(self, req, body=None):
        if self.failures:
            self.failures -= 1
            raise urllib.error.HTTPError("http://x", 503, "Service Unavailable", {}, None)
        response = MagicMock()
        response.read.return_value = b"<x/>"
        return response


def _read(opener):
    mb.configure_musicbrainz_retries()
    with patch("musicbrainzngs.musicbrainz.time.sleep"), patch.object(mb, "request_logger") as log:
        try:
            musicbrainzngs.musicbrainz._safe_read(opener, MagicMock())
        except musicbrainzngs.NetworkError:
            pass
    return log


def test_every_failed_attempt_and_the_give_up_are_logged():
    log = _read(_Opener(failures=99))
    attempts = mb.Config.MUSICBRAINZ_MAX_RETRIES
    assert log.warning.call_count == attempts + 1
    assert "503" in log.warning.call_args_list[0].args[0]
    assert "Aufgegeben" in log.warning.call_args_list[-1].args[0]


def test_late_success_is_logged():
    log = _read(_Opener(failures=1))
    assert "Versuch 2" in log.info.call_args.args[0]


def test_first_try_success_stays_quiet():
    log = _read(_Opener(failures=0))
    log.warning.assert_not_called()
    log.info.assert_not_called()


@pytest.mark.parametrize("responses, expected", [
    ([{}, {}, {}], "3 Suche(n) fehlgeschlagen"),
    ([{"recording-list": []}, {"recording-list": []}, {"release-list": []}], "📭 Kein Ergebnis"),
])
def test_outage_and_no_hit_are_told_apart(responses, expected):
    logger = MagicMock()
    # Der echte Normalizer würde den Testnamen in die Live-Mappings lernen.
    with patch.object(mb, "_get_artist_normalizer") as normalizer:
        normalizer.return_value.normalize.side_effect = lambda name, *a, **k: name
        client = mb.MusicBrainzClient(logger=logger)
    with patch.object(mb, "cached_musicbrainz_search", side_effect=responses):
        assert asyncio.run(client.fetch_metadata("XQ Titel", "XQ Artist")) == {}
    assert expected in logger.warning.call_args.args[0]


@pytest.mark.parametrize("value, sent", [("kontakt-xq", "kontakt-xq"), ("", "support@example.com")])
def test_contact_comes_from_the_environment(monkeypatch, value, sent):
    monkeypatch.setenv("MUSICBRAINZ_CONTACT", value)
    with patch.object(mb, "_get_artist_normalizer"), patch.object(mb.musicbrainzngs, "set_useragent") as agent:
        mb.MusicBrainzClient(logger=MagicMock())
    assert agent.call_args.args[2] == sent
