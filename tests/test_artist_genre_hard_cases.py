"""Characterization: schwierige Artist-Namen und Genre-Stimmen im heutigen Stand.

Offizielle Namen aus MusicBrainz prüft `test_artist_official_names.py`.
"""

import json
from types import SimpleNamespace

import pytest
import yaml
from musicbrainzngs import musicbrainz

from services.clients.musicbrainz_client import parse_with_genres
from services.metadata.genre_processor import GenreProcessor
from utils.artist_map import ArtistConfig, ArtistNormalizer
from utils.genre_map import GenreMapper
from utils.learning_candidates import observing

HIERARCHY = {
    "Rock": None,
    "Pop": None,
    "Hip Hop": None,
    "Metal": None,
    "Pop Rock": "Rock",
    "Hard Rock": "Rock",
    "Blues Rock": "Rock",
    "Black Metal": "Metal",
}
ARTISTS = {
    "julia engelmann": {"primary": "Pop", "secondary": []},
    "okfella": {"primary": "Hip Hop", "secondary": []},
    "guest": {"primary": "Hip Hop", "secondary": []},
}


@pytest.fixture
def processor(tmp_path):
    files = {
        "genre_hierarchy.yaml": {"GENRE_HIERARCHY": HIERARCHY},
        "artist_genre.yaml": {"ARTIST_GENRE_MAP": ARTISTS},
        "genre_aliases.yaml": {"GENRE_ALIASES": {"pagan black metal": "Black Metal"}},
    }
    for name, data in files.items():
        (tmp_path / name).write_text(yaml.safe_dump(data), encoding="utf-8")
    GenreMapper._instance = None
    mapper = GenreMapper(str(tmp_path))
    yield GenreProcessor(SimpleNamespace(GENRE_MAPPING_DIR=str(tmp_path)), mapper)
    GenreMapper._instance = None


@pytest.fixture
def normalizer(tmp_path):
    override_file = tmp_path / "artist_overrides.json"
    override_file.write_text(json.dumps({}), encoding="utf-8")
    return ArtistNormalizer(
        ArtistConfig(
            library_dir=tmp_path, override_file=override_file, mapping_dir=tmp_path
        )
    )


class FakeMusicBrainz:
    def __init__(self, **fields):
        self.fields = fields

    async def fetch_metadata(self, title, artist):
        return {"artist_id": "id", **self.fields}


@pytest.mark.asyncio
async def test_most_voted_genre_wins_and_a_single_vote_is_dropped(processor):
    client = FakeMusicBrainz(
        artist_community_tags=[
            {"name": "pop rock", "count": "9"},
            {"name": "rock", "count": "8"},
            {"name": "hard rock", "count": "2"},
            {"name": "pagan black metal", "count": "1"},
        ]
    )

    result = await processor._fetch_genre_from_musicbrainz("Toto", "Africa", client)

    assert result.primary == "Pop Rock"
    assert result.secondary == ["Hard Rock"]


@pytest.mark.asyncio
async def test_votes_decide_between_equally_specific_genres(processor):
    client = FakeMusicBrainz(
        artist_community_tags=[
            {"name": "hard rock", "count": "50"},
            {"name": "blues rock", "count": "12"},
        ]
    )

    result = await processor._fetch_genre_from_musicbrainz("AC/DC", "Song", client)

    assert (result.primary, result.secondary) == ("Hard Rock", ["Blues Rock"])


@pytest.mark.parametrize(
    "votes, expected",
    [
        ({"rock": 2, "hard rock": 2}, ("Hard Rock", [])),
        ({"rock": 5, "hard rock": 2}, ("Rock", ["Hard Rock"])),
        ({"hard rock": 5, "rock": 4}, ("Hard Rock", [])),
        ({"hard rock": 0, "pop": 1}, ("Pop", [])),
        ({"pop rock": -1}, ("Unknown", [])),
        ({"toto": 9, "american": 3}, ("Unknown", [])),
        ({}, ("Unknown", [])),
    ],
)
def test_genre_votes(processor, votes, expected):
    assert processor.prioritize_by_votes(votes, artist_name="Toto") == expected


@pytest.mark.parametrize("entity", ["artist", "release-group"])
def test_curated_genres_survive_parsing(entity):
    response = parse_with_genres(
        f'<metadata xmlns="http://musicbrainz.org/ns/mmd-2.0#"><{entity} id="1">'
        '<tag-list><tag count="2"><name>american</name></tag></tag-list>'
        '<genre-list><genre count="9" id="g"><name>pop rock</name></genre>'
        f"</genre-list></{entity}></metadata>".encode()
    )

    assert response[entity]["tag-list"] == [{"count": "2", "name": "american"}]
    assert response[entity]["genre-list"] == [{"name": "pop rock", "count": "9"}]


def test_parser_with_genres_is_active_for_all_requests():
    assert musicbrainz.parser_fun is parse_with_genres


@pytest.mark.parametrize("name", ["Juli", "Ella", "Julia"])
def test_similar_name_does_not_take_the_genre_of_another_artist(processor, name):
    result = processor.genre_mapper.determine_genre(raw_genre=None, artist_name=name)

    assert result is None or result.source != "artist_fuzzy"


def test_typo_in_a_long_name_still_finds_the_artist(processor):
    result = processor.genre_mapper.determine_genre(
        raw_genre=None, artist_name="Julia Engelman"
    )

    assert (result.primary, result.source) == ("Pop", "artist_fuzzy")


def test_genre_guessed_from_a_guest_is_not_learned(processor):
    result = processor._infer_genre_from_feat_artists(["Guest"])

    assert result.source == "feature_inference"
    assert result.auto_learn_disabled is True


@pytest.mark.parametrize(
    "name, offline",
    [
        ("a-ha", "A-Ha"),
        ("will.i.am", "Will.i.am"),
        ("Simon & Garfunkel", "Simon, Garfunkel"),
        ("+44", "44"),
    ],
)
def test_without_musicbrainz_some_names_keep_the_parser_spelling(
    normalizer, name, offline
):
    assert normalizer.normalize(name, learn=False) == offline


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Sigala!!! ", "Sigala!!!"),
        ("Sia ! $", "Sia"),
        ("kraftklub", "Kraftklub"),
        ("MARTERIA", "Marteria"),
    ],
)
def test_loose_symbols_and_plain_casing_are_still_cleaned(normalizer, raw, expected):
    assert normalizer.normalize(raw, learn=False) == expected


def test_result_does_not_depend_on_an_earlier_spelling(normalizer):
    assert normalizer.normalize("TOTO") == "TOTO"
    assert normalizer.normalize("Toto") == "Toto"


@pytest.mark.parametrize(
    "name",
    [
        "MGMT",
        "JAY-Z",
        "K.I.Z",
        "Sigur Rós",
        "Die Ärzte",
        "Guns N' Roses",
        "P!nk",
        "Ke$ha",
        "A$AP Rocky",
        "Panic! At The Disco",
        "$uicideboy$",
        "AnnenMayKantereit",
        "MoTrip",
        "The Notorious B.I.G.",
    ],
)
def test_unlisted_name_keeps_its_official_spelling(normalizer, name):
    assert normalizer.normalize(name, learn=False) == name


def test_uppercase_channel_name_is_not_stored_on_first_sight(
    normalizer, tmp_path
):
    with observing("Toto - Africa"):
        normalizer.normalize("TOTO")

    assert not (tmp_path / "case_preserve.yaml").exists()
