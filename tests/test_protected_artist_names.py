"""Namen mit Trennzeichen, die ein einzelner Artist sind, bleiben zusammen."""

import json

import pytest

from services.metadata.models import split_main_and_featuring
from utils import protected_artist_names as protected
from utils.artist_map import ArtistConfig, ArtistNormalizer
from utils.youtube_parser import parse_youtube_title

NAMES = ["Earth, Wind & Fire", "Tyler, The Creator", "AC/DC", "Florence + The Machine"]


@pytest.fixture(autouse=True)
def overrides(tmp_path):
    path = tmp_path / "artist_overrides.json"
    data = {name.lower(): name for name in NAMES}
    data["earth wind & fire"] = "Earth, Wind & Fire"
    path.write_text(json.dumps(data), encoding="utf-8")
    protected.set_override_file(path)
    yield
    protected.set_override_file(None)


@pytest.mark.parametrize("name", NAMES)
def test_listed_name_stays_one_artist_in_the_youtube_parser(name):
    parsed = parse_youtube_title(f"{name} - Some Song")

    assert parsed["artist"] == name
    assert parsed["all_artists"] == [name]


def test_listed_name_keeps_its_feature_artist_separate():
    assert split_main_and_featuring("Tyler, The Creator ft. Kali Uchis") == (
        "Tyler, The Creator",
        ["Kali Uchis"],
    )


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("AC/DC", "AC/DC"),
        ("AC/DC - Topic", "AC/DC"),
        ("Earth Wind & Fire", "Earth, Wind & Fire"),
    ],
)
def test_normalizer_returns_the_listed_spelling(tmp_path, raw, expected):
    config = ArtistConfig(
        library_dir=tmp_path,
        override_file=tmp_path / "artist_overrides.json",
        mapping_dir=tmp_path,
    )

    assert ArtistNormalizer(config).normalize(raw, learn=False) == expected


def test_other_spellings_of_a_duo_are_still_split(tmp_path):
    path = tmp_path / "duo.json"
    data = {"a & b": "A & B", "a/b": "A & B"}
    path.write_text(json.dumps(data), encoding="utf-8")
    protected.set_override_file(path)

    assert split_main_and_featuring("A & B") == ("A & B", [])
    assert parse_youtube_title("A/B - Song")["all_artists"] == ["A", "B"]


def test_real_collaborations_are_still_split():
    assert parse_youtube_title("Ski Aggu & Sido - Song")["all_artists"] == [
        "Ski Aggu",
        "Sido",
    ]
    assert split_main_and_featuring("Ski Aggu, Sido") == ("Ski Aggu", ["Sido"])


@pytest.mark.parametrize(
    "channel, title, expected",
    [
        ("Hall & Oates", "Hall & Oates - Maneater", "Hall & Oates"),
        ("Kool The Gang", "Kool, The Gang - Song", "Kool, The Gang"),
        ("Darryl & Don Ellis - Topic", "Goodbye Eyes", "Darryl & Don Ellis"),
    ],
)
def test_track_itself_marks_a_name_as_one_artist(channel, title, expected):
    names = protected.names_from_track(channel, title)

    with protected.protecting(names):
        assert split_main_and_featuring(expected) == (expected, [])
    assert split_main_and_featuring(expected)[1]


def test_unrelated_channel_protects_nothing():
    assert protected.names_from_track("Minimal Sounds", "A & B - Song") == {}
    assert (
        protected.names_from_track("A & B - Topic", "Song", artists=["A", "B"]) == {}
    )
