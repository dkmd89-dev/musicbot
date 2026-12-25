"""Offizielle Artist-Namen aus den Song-Einträgen von MusicBrainz."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import musicbrainzngs
import pytest

from services.clients import musicbrainz_client as mbc
from services.metadata.artist_identity_resolver import ArtistIdentityResolver
from services.metadata.artist_processor import ArtistProcessor
from services.metadata.enhanced_metadata_processor import EnhancedMetadataProcessor
from services.metadata.models import split_main_and_featuring
from utils.artist_map import ArtistConfig, ArtistNormalizer
from utils.filenamefixer import FilenameFixerTool
from utils.protected_artist_names import (
    canonical,
    comparable,
    names_from_credits,
    names_in_text,
    protecting,
)
from utils.youtube_parser import parse_youtube_title


@pytest.mark.parametrize(
    "written, credits, expected",
    [
        (["A-Ha"], [("a-ha", "a\u2010ha")], {"a-ha": "a-ha"}),
        (["KE$HA"], [("Ke$ha", "Kesha")], {"ke$ha": "Ke$ha"}),
        (["motrip", "LARY"], [("MoTrip", "MoTrip"), ("Lary", "LARY")],
         {"motrip": "MoTrip", "lary": "LARY"}),
        (["Simon & Garfunkel feat. Sia"], [("Simon & Garfunkel", "Simon & Garfunkel")],
         {"simon & garfunkel": "Simon & Garfunkel"}),
        (["Fritz & Paul Kalkbrenner"],
         [("Fritz Kalkbrenner", "Fritz Kalkbrenner"), ("Paul Kalkbrenner", "Paul Kalkbrenner")], {}),
        (["Juli"], [("Julia Engelmann", "Julia Engelmann")], {}),
        (["!!!", "", None], [("!!!", "!!!"), ("", "")], {}),
        (["Sia"], [], {}),
    ],
)
def test_only_the_spelling_is_taken_from_the_credits(written, credits, expected):
    assert names_from_credits(written, credits) == expected


def test_comparable_ignores_accents_case_and_symbols():
    assert comparable("Beyoncé") == comparable("BEYONCE")
    assert comparable("AC/DC") == comparable("acdc")
    assert comparable(None) == ""


def test_library_artists_are_recognised_in_a_title():
    known = {"Simon & Garfunkel", "Sia", "Earth, Wind & Fire"}

    assert names_in_text("SIMON & GARFUNKEL - The Boxer", known) == {
        "simon & garfunkel": "Simon & Garfunkel"
    }
    assert names_in_text(None, known) == {} == names_in_text("Sia - X", None)


def _client(monkeypatch, recordings):
    search = MagicMock(return_value={"recording-list": recordings})
    monkeypatch.setattr(musicbrainzngs, "search_recordings", search)
    mbc._musicbrainz_result_cache.clear()
    client = object.__new__(mbc.MusicBrainzClient)
    client.logger = MagicMock()
    return client, search


def test_client_returns_each_credited_artist_most_frequent_first(monkeypatch):
    kesha = {"name": "Ke$ha", "artist": {"id": "k", "name": "Kesha"}}
    pitbull = {"artist": {"id": "p", "name": "Pitbull"}}
    client, search = _client(
        monkeypatch,
        [
            {"artist-credit": [pitbull, " feat. ", kesha]},
            {"artist-credit": [kesha]},
            {},
        ],
    )

    credits = asyncio.run(client.fetch_artist_credits('Tik "Tok"', "Ke$ha"))

    assert credits == [("Ke$ha", "Kesha"), ("Pitbull", "Pitbull")]
    assert search.call_args.kwargs["query"] == 'recording:"Tik  Tok " AND artist:"Ke$ha"'


@pytest.mark.parametrize("title, artist", [("", "Sia"), ("Song", ""), (None, None)])
def test_client_does_not_search_without_title_or_artist(monkeypatch, title, artist):
    client, search = _client(monkeypatch, [])

    assert asyncio.run(client.fetch_artist_credits(title, artist)) == []
    search.assert_not_called()


def test_client_reports_an_unanswered_lookup(monkeypatch):
    client, search = _client(monkeypatch, [])
    search.side_effect = musicbrainzngs.NetworkError("503")

    assert asyncio.run(client.fetch_artist_credits("The Boxer", "Simon & Garfunkel")) == []
    client.logger.warning.assert_called_once()


def test_artist_id_is_found_despite_typographic_spelling():
    credits = [
        {"artist": {"id": "guest", "name": "Gast"}},
        " & ",
        {"artist": {"id": "a-ha-id", "name": "a\u2010ha"}},
    ]
    find = mbc.MusicBrainzClient._extract_exact_credit_artist_id

    assert find(credits, "A-Ha") == "a-ha-id"
    assert find(credits, "Niemand") is None
    assert find(credits, "!!!") is None


@pytest.fixture
def processor(tmp_path):
    normalizer = ArtistNormalizer(
        ArtistConfig(
            library_dir=tmp_path,
            override_file=tmp_path / "artist_overrides.json",
            mapping_dir=tmp_path,
        )
    )
    built = object.__new__(EnhancedMetadataProcessor)
    built.logger = MagicMock()
    built.artist_normalizer = normalizer
    built.artist_processor = ArtistProcessor(normalizer)
    built.artist_identity_resolver = ArtistIdentityResolver(normalizer, tmp_path)
    built._mb_client = SimpleNamespace(fetch_artist_credits=AsyncMock(return_value=[]))
    return built


def _names_during_track(processor, title, raw_artist, credits, read):
    processor._mb_client.fetch_artist_credits.return_value = credits

    async def run():
        with protecting({}):
            await processor._protect_official_names(title, raw_artist)
            return read()

    return asyncio.run(run())


@pytest.mark.parametrize(
    "name", ["Simon & Garfunkel", "Bob Marley & The Wailers", "P!nk", "a-ha", "will.i.am"]
)
def test_official_name_survives_parsing_and_normalizing(processor, name):
    def read():
        parsed = parse_youtube_title(f"{name} - Some Song")
        return parsed["all_artists"], processor.artist_normalizer.normalize(name)

    assert _names_during_track(
        processor, f"{name} - Some Song", "Some Channel", [(name, name)], read
    ) == ([name], name)
    assert processor._mb_client.fetch_artist_credits.await_args.args == ("Some Song", name)
    assert canonical(name) is None, "gilt nur für die Dauer des Tracks"


def test_two_credited_artists_are_still_split(processor):
    parsed = _names_during_track(
        processor,
        "MOTRIP & LARY - Song",
        "Kanal",
        [("MoTrip", "MoTrip"), ("Lary", "LARY")],
        lambda: parse_youtube_title("MOTRIP & LARY - Song")["all_artists"],
    )

    assert parsed == ["MoTrip", "LARY"]


def test_topic_channel_searches_with_channel_and_title(processor):
    name = _names_during_track(
        processor, "Take On Me", "a-ha - Topic", [("a-ha", "a-ha")], lambda: canonical("A-HA")
    )

    assert name == "a-ha"
    assert processor._mb_client.fetch_artist_credits.await_args.args == ("Take On Me", "a-ha")


def test_failing_lookup_keeps_the_parser_result(processor):
    processor._mb_client.fetch_artist_credits.side_effect = OSError("503")

    assert _names_during_track(
        processor, "P!nk - So What", "PinkVEVO", [], lambda: canonical("P!nk")
    ) is None


def test_manual_entry_and_library_folder_win_over_musicbrainz(processor, tmp_path):
    (tmp_path / "artist_overrides.json").write_text('{"motrip": "MOTRIP"}', "utf-8")
    (tmp_path / "A-Ha").mkdir()
    processor.artist_normalizer.refresh_library_index()
    resolver = ArtistIdentityResolver(processor.artist_normalizer, tmp_path)

    with protecting({"motrip": "MoTrip", "a-ha": "a-ha"}):
        assert resolver.resolve("motrip").canonical == "MOTRIP"
        assert resolver.resolve("a-ha").canonical == "A-Ha"


@pytest.mark.parametrize("entry", ["case_preserve", "override", "folder"])
def test_known_spelling_also_decides_the_folder_and_feature_names(
    processor, tmp_path, entry
):
    """Tag und Ordner müssen dieselbe Schreibweise tragen."""
    if entry == "case_preserve":
        processor.artist_normalizer.case_preserve["ion miles"] = "ION MILES"
    elif entry == "override":
        (tmp_path / "artist_overrides.json").write_text(
            '{"ion miles": "ION MILES"}', "utf-8"
        )
    else:
        (tmp_path / "ION MILES").mkdir()
    processor.artist_identity_resolver.refresh()

    config = SimpleNamespace(
        LIBRARY_DIR=tmp_path,
        DOWNLOAD_DIR=tmp_path / "downloads",
        FAIL_DIR=tmp_path / "fail",
        PROCESSED_DIR=tmp_path / "processed",
        GENRE_MAPPING_DIR=tmp_path,
        ARTIST_OVERRIDE_FILE=tmp_path / "artist_overrides.json",
    )
    fixer = FilenameFixerTool(config)
    path, feature = _names_during_track(
        processor,
        "Ion Miles - POWERADE",
        "Ion Miles",
        [("Ion Miles", "Ion Miles")],
        lambda: (
            fixer.build_final_path("ION MILES", "POWERADE", album="Album", year="2022"),
            split_main_and_featuring("Sira feat. Ion Miles")[1],
        ),
    )

    assert path.relative_to(tmp_path).parts[0] == "ION MILES"
    assert feature == ["ION MILES"]


def test_entry_for_a_different_name_does_not_replace_the_official_one(
    processor, tmp_path
):
    (tmp_path / "artist_overrides.json").write_text(
        '{"fritz & paul": "Fritz Kalkbrenner"}', "utf-8"
    )
    processor.artist_identity_resolver.refresh()

    assert _names_during_track(
        processor,
        "Fritz & Paul - Song",
        "Kanal",
        [("Fritz & Paul", "Fritz & Paul")],
        lambda: canonical("fritz & paul"),
    ) == "Fritz & Paul"


def test_protected_name_keeps_a_word_that_looks_like_a_channel_suffix(processor):
    clean = processor.artist_processor.clean_artist_before_normalization

    assert clean("Roxy Music") == "Roxy"
    with protecting({"roxy music": "Roxy Music"}):
        assert clean("Roxy Music") == "Roxy Music"
        assert split_main_and_featuring("Roxy Music feat. Sia") == ("Roxy Music", ["Sia"])
