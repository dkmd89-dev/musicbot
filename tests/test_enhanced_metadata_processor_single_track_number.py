"""
Tracknummer 1 fuer eigenstaendige Single-Downloads.

EnhancedMetadataProcessor.process_single_track() setzt bei
playlist_metadata=None und fehlender Tracknummer track_number=1, bevor
TagWriter.write_tags() aufgerufen wird. Playlist-Downloads, vorhandene
Nummern und Spezialkanaele/Podcasts bleiben unveraendert.

Echte Produktionsklassen, gefakt werden nur externe Dienste (siehe
test_metadata_processor_happy_path.py).
"""

import asyncio
import logging
from pathlib import Path

import pytest

import services.metadata.enhanced_metadata_processor as emp_module
from services.metadata.enhanced_metadata_processor import EnhancedMetadataProcessor
from utils.filenamefixer import FilenameFixerTool

LOG_MARKER = "fehlende Tracknummer wird auf 1 gesetzt"


class _Config:
    def __init__(self, tmp_path: Path, mapping_dir: Path):
        self.LIBRARY_DIR = tmp_path / "library"
        self.DOWNLOAD_DIR = tmp_path / "downloads"
        self.FAIL_DIR = tmp_path / "fail"
        self.PROCESSED_DIR = tmp_path / "processed"
        self.TEMP_DIR = tmp_path / "temp"
        self.LOG_DIR = tmp_path / "logs"
        self.GENRE_MAPPING_DIR = mapping_dir
        self.ARTIST_OVERRIDE_FILE = tmp_path / "artist_overrides.json"
        self.METADATA_CACHE_DIR = tmp_path / "metadata_cache"
        self.DUPLICATE_CACHE_DIR = tmp_path / "duplicate_cache"
        self.FANART_API_KEY = None


class _FakeClient:
    async def fetch_metadata(self, *args, **kwargs):
        return {}


@pytest.fixture
def config(tmp_path, mapping_dir_copy):
    return _Config(tmp_path, mapping_dir_copy)


@pytest.fixture
def processor(config, monkeypatch):
    monkeypatch.setattr(
        "services.metadata.loudness_replaygain.apply_replaygain_tags",
        lambda *a, **kw: (True, -5.0),
    )
    proc = EnhancedMetadataProcessor(config)
    proc._mb_client = _FakeClient()
    proc._lfm_client = _FakeClient()

    async def no_lyrics(*a, **kw):
        return None, None

    async def no_album(*a, **kw):
        return None

    monkeypatch.setattr(proc.lyrics_processor, "fetch_lyrics_with_fallback", no_lyrics)
    monkeypatch.setattr(proc.album_processor, "fetch_album_from_musicbrainz", no_album)
    return proc


@pytest.fixture
def filename_fixer(config):
    return FilenameFixerTool(config)


@pytest.fixture
def captured(processor):
    """Spion auf write_tags: haelt die tatsaechlich uebergebenen kwargs fest."""
    data = {}
    original = processor.tag_writer.write_tags

    def _spy(**kwargs):
        data.update(kwargs)
        return original(**kwargs)

    processor.tag_writer.write_tags = _spy
    return data


def _run(processor, filename_fixer, tmp_path, vid, extra=None, playlist=None,
         channel="Normaler Kanal"):
    source = tmp_path / f"{vid}.mp3"
    source.write_bytes(b"fake-audio-bytes-not-real-mp3-data")
    meta = {
        "title": f"{channel} - Irgendein Titel {vid}",
        "artist": channel,
        "uploader": channel,
        "channel": channel,
        "id": vid,
        "filepath": str(source),
    }
    meta.update(extra or {})
    return asyncio.run(
        processor.process_single_track(
            track_metadata=meta,
            playlist_metadata=playlist,
            filename_fixer=filename_fixer,
        )
    )


def test_standalone_without_track_number_gets_1(
    processor, filename_fixer, tmp_path, captured, caplog
):
    with caplog.at_level(logging.INFO):
        result = _run(processor, filename_fixer, tmp_path, "SGL0001")
    assert result.success is True
    assert result.track_number == 1
    assert captured["track_number"] == 1
    assert any(LOG_MARKER in r.getMessage() for r in caplog.records)


def test_standalone_with_existing_track_number_is_kept(
    processor, filename_fixer, tmp_path, captured, caplog
):
    with caplog.at_level(logging.INFO):
        result = _run(processor, filename_fixer, tmp_path, "SGL0002",
                      extra={"track_number": 5})
    assert result.track_number == 5
    assert captured["track_number"] == 5
    assert not any(LOG_MARKER in r.getMessage() for r in caplog.records)


def test_playlist_with_track_number_is_kept(
    processor, filename_fixer, tmp_path, captured, caplog
):
    with caplog.at_level(logging.INFO):
        result = _run(processor, filename_fixer, tmp_path, "PL000003",
                      playlist={"track_number": 4, "album": "Mix"})
    assert result.track_number == 4
    assert captured["track_number"] == 4
    assert not any(LOG_MARKER in r.getMessage() for r in caplog.records)


def test_playlist_without_track_number_gets_no_automatic_1(
    processor, filename_fixer, tmp_path, captured, caplog
):
    with caplog.at_level(logging.INFO):
        result = _run(processor, filename_fixer, tmp_path, "PL000004",
                      playlist={"album": "Mix"})
    assert result.success is True
    assert result.track_number is None
    assert captured["track_number"] is None
    assert not any(LOG_MARKER in r.getMessage() for r in caplog.records)


def test_special_channel_standalone_is_excluded(
    processor, filename_fixer, tmp_path, captured, caplog, monkeypatch
):
    monkeypatch.setattr(
        emp_module,
        "load_special_channels_merged",
        lambda cfg: {"Podcast": ["Backstage Boxengasse"]},
    )
    with caplog.at_level(logging.INFO):
        result = _run(processor, filename_fixer, tmp_path, "POD00005",
                      channel="Backstage Boxengasse")
    assert result.success is True
    assert result.track_number is None
    assert captured["track_number"] is None
    assert not any(LOG_MARKER in r.getMessage() for r in caplog.records)
