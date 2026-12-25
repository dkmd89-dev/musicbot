"""Characterization: schwierige Artist-Namen und Genre-Stimmen im heutigen Stand.

Die Tests halten auch Verhalten fest, das fachlich falsch ist. Diese Fälle
heißen `test_known_defect_…`; ein Fix ändert dort bewusst die Erwartung.
"""

import json
from types import SimpleNamespace

import pytest
import yaml
from musicbrainzngs import mbxml

from services.metadata.genre_processor import GenreProcessor
from utils.artist_map import ArtistConfig, ArtistNormalizer
from utils.genre_map import GenreMapper, GenreResult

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
async def test_known_defect_single_vote_beats_the_most_voted_genre(processor):
    client = FakeMusicBrainz(
        artist_community_tags=[
            {"name": "pop rock", "count": "9"},
            {"name": "rock", "count": "8"},
            {"name": "hard rock", "count": "2"},
            {"name": "pagan black metal", "count": "1"},
        ]
    )

    result = await processor._fetch_genre_from_musicbrainz("Toto", "Africa", client)

    assert result.primary == "Black Metal"


@pytest.mark.asyncio
async def test_known_defect_equally_specific_genres_win_alphabetically(processor):
    client = FakeMusicBrainz(
        artist_community_tags=[
            {"name": "hard rock", "count": "50"},
            {"name": "blues rock", "count": "12"},
        ]
    )

    result = await processor._fetch_genre_from_musicbrainz("AC/DC", "Song", client)

    assert result.primary == "Blues Rock"


def test_known_defect_client_library_drops_the_curated_genre_list():
    response = mbxml.parse_message(
        b'<metadata xmlns="http://musicbrainz.org/ns/mmd-2.0#"><artist id="1">'
        b'<tag-list><tag count="9"><name>pop rock</name></tag></tag-list>'
        b'<genre-list><genre count="9" id="g"><name>pop rock</name></genre>'
        b"</genre-list></artist></metadata>"
    )

    assert response["artist"]["tag-list"] == [{"count": "9", "name": "pop rock"}]
    assert "genre-list" not in response["artist"]


@pytest.mark.parametrize("name, genre", [("Juli", "Pop"), ("Ella", "Hip Hop")])
def test_known_defect_short_name_takes_the_genre_of_a_longer_one(
    processor, name, genre
):
    result = processor.genre_mapper.determine_genre(raw_genre=None, artist_name=name)

    assert (result.primary, result.source) == (genre, "artist_fuzzy")


def test_known_defect_genre_guessed_from_a_guest_may_be_learned(processor):
    result = processor._infer_genre_from_feat_artists(["Guest"])

    assert isinstance(result, GenreResult)
    assert result.source == "feature_inference"
    assert result.auto_learn_disabled is False


@pytest.mark.parametrize(
    "name, current",
    [
        ("P!nk", "Pnk"),
        ("Ke$ha", "Keha"),
        ("A$AP Rocky", "AAP Rocky"),
        ("Panic! At The Disco", "Panic At The Disco"),
        ("a-ha", "A-Ha"),
        ("AnnenMayKantereit", "Annenmaykantereit"),
        ("The Notorious B.I.G.", "The Notorious B.i.g."),
        ("Simon & Garfunkel", "Simon, Garfunkel"),
    ],
)
def test_known_defect_unlisted_name_loses_its_official_spelling(
    normalizer, name, current
):
    assert normalizer.normalize(name, learn=False) == current


@pytest.mark.parametrize(
    "name", ["MGMT", "JAY-Z", "K.I.Z", "Sigur Rós", "Die Ärzte", "Guns N' Roses"]
)
def test_unlisted_name_keeps_its_official_spelling(normalizer, name):
    assert normalizer.normalize(name, learn=False) == name


def test_known_defect_uppercase_channel_name_is_stored_on_first_sight(
    normalizer, tmp_path
):
    normalizer.normalize("TOTO")

    stored = yaml.safe_load((tmp_path / "case_preserve.yaml").read_text("utf-8"))
    assert "TOTO" in str(stored)
