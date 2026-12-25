"""Gelernt wird erst, wenn mehrere verschiedene Songs dasselbe belegen."""

import asyncio
import json
from types import SimpleNamespace

import pytest
import yaml

from services.metadata.auto_learn import AutoLearnManager
from utils.artist_map import ArtistConfig, ArtistNormalizer
from utils.genre_map import GenreMapper
from utils.learning_candidates import (
    FILE_NAME,
    MAX_CANDIDATES,
    confirm,
    is_pending,
    observing,
)


def _confirm(path, title, value="Eminem", name="EminemMusic"):
    with observing(title):
        return confirm(path, "alias", name, value)


def test_second_song_confirms_and_clears_the_candidate(tmp_path):
    assert _confirm(tmp_path, "Eminem - Without Me") is False
    assert is_pending(tmp_path, "eminem") is True
    assert _confirm(tmp_path, "Eminem - Stan") is True
    assert is_pending(tmp_path, "Eminem") is False


@pytest.mark.parametrize(
    "title", ["Eminem - Stan", "EMINEM – Stan", "Eminem - Stan (Official Video) [HD]"]
)
def test_same_song_counts_once(tmp_path, title):
    assert _confirm(tmp_path, "Eminem - Stan") is False
    assert _confirm(tmp_path, title) is False


def test_contradicting_value_starts_over(tmp_path):
    assert _confirm(tmp_path, "Song A", value="Eminem") is False
    assert _confirm(tmp_path, "Song B", value="Someone") is False
    assert _confirm(tmp_path, "Song C", value="Eminem") is False


def test_without_a_song_nothing_is_recorded(tmp_path):
    assert confirm(tmp_path, "alias", "EminemMusic", "Eminem") is False
    assert not (tmp_path / FILE_NAME).exists()


@pytest.mark.parametrize("broken", ["{", "[]", '{"alias:eminemmusic": 5}'])
def test_broken_file_does_not_stop_learning(tmp_path, broken):
    (tmp_path / FILE_NAME).write_text(broken, encoding="utf-8")

    assert _confirm(tmp_path, "Song A") is False
    assert _confirm(tmp_path, "Song B") is True


def test_file_size_is_limited(tmp_path):
    full = {f"alias:{i}": {"value": "x", "songs": ["s"]} for i in range(MAX_CANDIDATES)}
    (tmp_path / FILE_NAME).write_text(json.dumps(full), encoding="utf-8")

    _confirm(tmp_path, "Song A")

    data = json.loads((tmp_path / FILE_NAME).read_text(encoding="utf-8"))
    assert len(data) == MAX_CANDIDATES
    assert "alias:0" not in data and "alias:eminemmusic" in data


@pytest.fixture
def normalizer(tmp_path):
    return ArtistNormalizer(
        ArtistConfig(
            library_dir=tmp_path / "library",
            override_file=tmp_path / "artist_overrides.json",
            mapping_dir=tmp_path,
        )
    )


@pytest.fixture
def manager(tmp_path, normalizer):
    GenreMapper._instance = None
    yield AutoLearnManager(
        SimpleNamespace(GENRE_MAPPING_DIR=str(tmp_path)),
        normalizer,
        GenreMapper(str(tmp_path)),
    )
    GenreMapper._instance = None


def _learn(manager, title, raw, canonical):
    with observing(title):
        return asyncio.run(
            manager.learn_artist(
                raw_name=raw, canonical_name=canonical, source="youtube_parsed"
            )
        )


def test_wrong_split_of_a_single_song_never_becomes_an_alias(manager, tmp_path):
    assert _learn(manager, "AC/DC - Thunderstruck", "AC/DC", "AC") is False
    assert not (tmp_path / "auto_learned_artist_aliases.json").exists()


def test_library_folder_of_the_first_song_does_not_block_confirmation(
    manager, normalizer, tmp_path
):
    assert _learn(manager, "Eminem - Stan", "EminemMusic", "Eminem") is False
    normalizer.library_artists.add("Eminem")

    assert _learn(manager, "Eminem - Without Me", "EminemMusic", "Eminem") is True
    stored = json.loads((tmp_path / "auto_learned_artist_aliases.json").read_text())
    assert stored["auto_learned"] == {"EminemMusic": "Eminem"}


def test_known_artist_needs_two_songs(manager, tmp_path):
    assert _learn(manager, "Song A", "Kygo", "Kygo") is False
    assert _learn(manager, "Song B", "Kygo", "Kygo") is True
    stored = yaml.safe_load((tmp_path / "known_artists.yaml").read_text())
    assert stored["known_artists"] == ["Kygo"]


def test_uppercase_spelling_needs_two_songs_despite_the_cache(normalizer, tmp_path):
    path = tmp_path / "case_preserve.yaml"
    with observing("SQP - Song A"):
        assert normalizer.normalize("SQP") == "SQP"
        assert normalizer.normalize("SQP") == "SQP"
    assert not path.exists()

    with observing("SQP - Song B"):
        assert normalizer.normalize("SQP") == "SQP"
    assert yaml.safe_load(path.read_text())["case_preserve"] == {"sqp": "SQP"}
