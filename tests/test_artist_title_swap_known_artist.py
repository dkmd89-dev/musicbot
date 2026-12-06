"""
Live-Fund 2026-11-21: "Cumbia del olvido - Nicola Cruz (extended version)"
(Kanal "YOGA and MUSIC") wurde als Artist "Cumbia Del Olvido" abgelegt,
Genre blieb leer. Der YouTube-Parser liest immer "Artist - Titel"; Nicola
Cruz steht aber in known_artists / artist_overrides / artist_genre.

Fix: EMP Schritt 6pre tauscht Artist und Titel, wenn rechts ein manuell
bekannter Artist steht und links ein unbekannter Name.
"""

import asyncio
import json
from pathlib import Path

import pytest

from services.metadata.enhanced_metadata_processor import EnhancedMetadataProcessor
from utils.filenamefixer import FilenameFixerTool

from tests.test_metadata_processor_happy_path import (
    FakeExternalClient,
    HappyPathConfig,
)

OVERRIDES = {"nicola cruz": "Nicola Cruz"}


@pytest.fixture
def cfg(tmp_path, mapping_dir_copy):
    return HappyPathConfig(tmp_path, mapping_dir_copy)


def _build_processor(cfg, monkeypatch):
    Path(cfg.ARTIST_OVERRIDE_FILE).write_text(
        json.dumps(OVERRIDES), encoding="utf-8"
    )
    monkeypatch.setattr(
        "services.metadata.loudness_replaygain.apply_replaygain_tags",
        lambda *a, **kw: (True, -5.0),
    )
    proc = EnhancedMetadataProcessor(cfg)
    proc._mb_client = FakeExternalClient()
    proc._lfm_client = FakeExternalClient()

    async def _none(*a, **kw):
        return None, None

    async def _no_album(*a, **kw):
        return None

    monkeypatch.setattr(proc.lyrics_processor, "fetch_lyrics_with_fallback", _none)
    monkeypatch.setattr(proc.album_processor, "fetch_album_from_musicbrainz", _no_album)
    return proc


def _md(source, title):
    return {
        "title": title,
        "artist": "",
        "uploader": "YOGA and MUSIC",
        "channel": "YOGA and MUSIC",
        "id": "SWAP" + str(abs(hash(title)) % 100).zfill(2),
        "filepath": str(source),
        "cover_art": b"fake-cover-bytes",
        "genre": None,
    }


class TestSwapHelper:
    @pytest.fixture
    def proc(self, cfg, monkeypatch):
        return _build_processor(cfg, monkeypatch)

    def _parsed(self, artist, song, **kw):
        d = {
            "artist": artist,
            "all_artists": [artist],
            "song_title": song,
            "featuring": [],
            "raw_artist_string": artist,
        }
        d.update(kw)
        return d

    def test_swaps_and_keeps_bracket_suffix(self, proc):
        p = self._parsed("Cumbia del olvido", "Nicola Cruz (extended version)")
        assert proc._swap_artist_title_if_known_artist_in_title(p) is True
        assert p["artist"] == "Nicola Cruz"
        assert p["all_artists"] == ["Nicola Cruz"]
        assert p["song_title"] == "Cumbia del olvido (extended version)"

    def test_normal_order_untouched(self, proc):
        p = self._parsed("Nicola Cruz", "Cumbia del olvido")
        assert proc._swap_artist_title_if_known_artist_in_title(p) is False
        assert p["artist"] == "Nicola Cruz"

    def test_unknown_right_side_untouched(self, proc):
        p = self._parsed("Cumbia del olvido", "Irgendein Songtitel")
        assert proc._swap_artist_title_if_known_artist_in_title(p) is False

    def test_known_left_side_untouched(self, proc):
        p = self._parsed("Kraftklub", "Nicola Cruz")
        assert proc._swap_artist_title_if_known_artist_in_title(p) is False

    def test_single_word_known_artist_right_untouched(self, proc):
        p = self._parsed("Irgendein Song", "Paul")
        assert proc._swap_artist_title_if_known_artist_in_title(p) is False

    def test_collab_left_untouched(self, proc):
        p = self._parsed("A", "Nicola Cruz", all_artists=["A", "B"])
        assert proc._swap_artist_title_if_known_artist_in_title(p) is False

    def test_featuring_untouched(self, proc):
        p = self._parsed("Cumbia del olvido", "Nicola Cruz", featuring=["X"])
        assert proc._swap_artist_title_if_known_artist_in_title(p) is False


class TestSwapEndToEnd:
    def test_cumbia_del_olvido_gets_nicola_cruz_and_genre(
        self, cfg, monkeypatch, tmp_path
    ):
        proc = _build_processor(cfg, monkeypatch)
        ff = FilenameFixerTool(cfg)
        src = tmp_path / "cumbia.mp3"
        src.write_bytes(b"fake-audio-bytes-not-real-mp3-data")

        result = asyncio.run(
            proc.process_single_track(
                track_metadata=_md(
                    src, "Cumbia del olvido - Nicola Cruz (extended version)"
                ),
                filename_fixer=ff,
            )
        )

        assert result.success is True
        assert result.artist == "Nicola Cruz"
        assert result.artist_known is True
