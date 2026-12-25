"""Songtitel dürfen nicht als Artist-Schreibweise in case_preserve.yaml landen.

Live-Fund 2026-12-25: Beim Download von "t-low - RED WINE" entstand der Eintrag
`red wine: RED Wine`. Die Erkennung vertauschter Titel ("Titel - Artist") schlägt
den Titel als möglichen Artist nach, und das Normalisieren speicherte ihn dabei.
"""

from unittest.mock import MagicMock

import pytest
import yaml

from services.clients.musicbrainz_client import MusicBrainzClient
from services.duplicate.detector import DuplicateDetector
from services.metadata.artist_identity_resolver import ArtistIdentityResolver
from tests.test_artist_title_swap_known_artist import _build_processor, cfg  # noqa: F401
from utils.artist_map import ArtistConfig, ArtistNormalizer
from utils.learning_candidates import observing


def _learned(mapping_dir):
    path = mapping_dir / "case_preserve.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))["case_preserve"] if path.exists() else {}


def _parsed(artist, title):
    return {"artist": artist, "all_artists": [artist], "song_title": title,
            "featuring": [], "raw_artist_string": artist}


@pytest.fixture
def normalizer(tmp_path):
    return ArtistNormalizer(ArtistConfig(
        library_dir=tmp_path / "library", override_file=tmp_path / "overrides.json",
        mapping_dir=tmp_path / "mapping"))


@pytest.mark.parametrize("title", ["XQ ZWEITER SONG", "WIR TESTEN DAS", "XQ LIED (Official Video)"])
def test_swap_check_does_not_learn_the_song_title(cfg, monkeypatch, title):  # noqa: F811
    processor = _build_processor(cfg, monkeypatch)
    before = _learned(cfg.GENRE_MAPPING_DIR)
    assert processor._swap_artist_title_if_known_artist_in_title(_parsed("t-low", title)) is False
    assert _learned(cfg.GENRE_MAPPING_DIR) == before


def test_swapped_title_on_the_left_is_not_learned_either(cfg, monkeypatch):  # noqa: F811
    processor = _build_processor(cfg, monkeypatch)
    before = _learned(cfg.GENRE_MAPPING_DIR)
    parsed = _parsed("XQ ZWEITER SONG", "Nicola Cruz")
    assert processor._swap_artist_title_if_known_artist_in_title(parsed) is True
    assert (parsed["artist"], parsed["song_title"]) == ("Nicola Cruz", "XQ ZWEITER SONG")
    assert _learned(cfg.GENRE_MAPPING_DIR) == before


def test_duplicate_check_compares_without_learning(cfg):  # noqa: F811
    detector = DuplicateDetector(cfg)
    before = _learned(cfg.GENRE_MAPPING_DIR)
    detector.check_for_duplicates("https://youtu.be/abcdefghijk", raw_title="XQ ZWEITER SONG - Nicola Cruz")
    assert detector._normalize_artist_for_comparison("XQ stylewarz") == "XQ Stylewarz"
    assert _learned(cfg.GENRE_MAPPING_DIR) == before


def test_real_artists_are_still_learned(normalizer, tmp_path):
    for song in ("Song A", "Song B"):
        with observing(song):
            assert normalizer.normalize("DJ stylewarz") == "DJ Stylewarz"
            assert normalizer.normalize("SQP") == "SQP"
    assert _learned(tmp_path / "mapping") == {"dj stylewarz": "DJ Stylewarz", "sqp": "SQP"}


def test_lookup_first_does_not_block_learning_the_artist_later(normalizer, tmp_path):
    resolver = ArtistIdentityResolver(normalizer, tmp_path / "mapping")
    assert resolver.resolve("DJ stylewarz", learn=False).canonical == "DJ Stylewarz"
    assert _learned(tmp_path / "mapping") == {}
    for song in ("Song A", "Song B"):
        with observing(song):
            assert resolver.resolve("DJ stylewarz").canonical == "DJ Stylewarz"
    assert _learned(tmp_path / "mapping") == {"dj stylewarz": "DJ Stylewarz"}


def test_lookup_of_a_collaboration_learns_no_part(normalizer, tmp_path):
    assert normalizer.normalize("DJ stylewarz & SQP", learn=False) == "DJ Stylewarz, SQP"
    assert _learned(tmp_path / "mapping") == {}


def test_musicbrainz_candidates_are_not_learned(normalizer, tmp_path):
    client = object.__new__(MusicBrainzClient)
    client.artist_normalizer = normalizer
    client.logger = MagicMock()
    candidates = [{"title": "XQ Titel", "artist-credit-phrase": name} for name in ("XQZV", "DJ stylewarz")]
    client._get_best_match(candidates, "XQ Titel", "XQ Gesucht")
    assert _learned(tmp_path / "mapping") == {}
