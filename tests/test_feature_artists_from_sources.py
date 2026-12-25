"""Gast-Artists aus YouTube Music, MusicBrainz und Titeln ohne Artist."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import musicbrainzngs
import pytest

from services.clients import musicbrainz_client as mbc
from services.metadata.artist_identity_resolver import ArtistIdentityResolver
from services.metadata.enhanced_metadata_processor import EnhancedMetadataProcessor
from utils.artist_map import ArtistConfig, ArtistNormalizer
from utils.feature_artists import (
    guests_from_artist_list,
    guests_from_recordings,
    merge_guests,
)
from utils.protected_artist_names import protecting
from utils.youtube_parser import parse_youtube_title


def _recording(title, *names):
    credit = []
    for name in names:
        credit += [{"artist": {"name": name}}, " & "]
    return {"title": title, "artist-credit": credit[:-1]}


@pytest.mark.parametrize(
    "artists, main, expected",
    [
        (["Whitey en vogue", "Ikkimel"], "Whitey En Vogue", ["Ikkimel"]),
        (["BHZ", "Monk", "Ion Miles"], "ION MILES", ["BHZ", "Monk"]),
        (["Alligatoah", "Alligatoah"], "Alligatoah", []),
        (["t-low", "Miksu / Macloud"], "Miksu & Macloud", ["t-low"]),
        (["LUGATTI", "9ine"], "LUGATTI & 9INE", []),
        (["Ganz", "Anders"], "Sia", []),
        (["Sia", "", None, 3], "Sia", []),
        ("Sia, Flo Rida", "Sia", []),
        (None, "Sia", []),
        (["Sia"], "", []),
    ],
)
def test_guests_from_the_youtube_music_list(artists, main, expected):
    assert guests_from_artist_list(artists, main) == expected


def test_musicbrainz_guest_needs_the_same_title_and_main_artist():
    recordings = [
        _recording("Zoom Call", "Whitey en vogue", "Ikkimel"),
        _recording("Zoom Call (Remix)", "Whitey en vogue", "Remixer"),
        _recording("Zoom Call", "Coverband", "Sängerin"),
        {},
    ]

    assert guests_from_recordings(recordings, "ZOOM CALL", "Whitey En Vogue") == ["Ikkimel"]
    assert guests_from_recordings(recordings, "", "Whitey En Vogue") == []
    assert guests_from_recordings(None, "Zoom Call", "Whitey") == []


def test_solo_version_prevents_a_wrong_guest():
    recordings = [_recording("Song", "Sia", "Flo Rida"), _recording("Song", "Sia")]

    assert guests_from_recordings(recordings, "Song", "Sia") == []


def test_guest_note_in_the_title_does_not_prevent_the_match():
    recordings = [_recording("NAWW (feat. Uschi Brüning)", "Trettmann", "Uschi Brüning")]

    assert guests_from_recordings(recordings, "NAWW", "Trettmann") == ["Uschi Brüning"]


@pytest.mark.parametrize(
    "main, known, additional, expected",
    [
        ("Sia", ["Flo Rida"], ["FLO RIDA", "Sean Paul"], ["Flo Rida", "Sean Paul"]),
        ("Sia", [], ["sia", "!!!"], []),
        ("t-low", ["Miksu", "Macloud"], ["Miksu & Macloud"], ["Miksu", "Macloud"]),
        ("t-low", ["Miksu & Macloud"], ["Miksu"], ["Miksu & Macloud"]),
        ("Miksu & Macloud", [], ["Macloud", "makko"], ["makko"]),
    ],
)
def test_merged_guests_are_unique(main, known, additional, expected):
    assert merge_guests(main, known, additional) == expected


@pytest.mark.parametrize(
    "title, song, guests",
    [
        ("NAWW (feat. Uschi Brüning)", "NAWW", ["Uschi Brüning"]),
        ("TÖTE MICH [ft. Levin Liam]", "TÖTE MICH", ["Levin Liam"]),
        ("Dance (with Nemzzz, Skillibeng & Stefflon Don)", "Dance",
         ["Nemzzz", "Skillibeng", "Stefflon Don"]),
        ("Narben feat. Okfella", "Narben", ["Okfella"]),
        ("Stay With Me", "Stay With Me", []),
        ("Nimm mich mit", "Nimm mich mit", []),
        ("Featherweight", "Featherweight", []),
    ],
)
def test_title_without_artist_keeps_its_guest(title, song, guests):
    parsed = parse_youtube_title(title)

    assert (parsed["artist"], parsed["song_title"], parsed["featuring"]) == (None, song, guests)


@pytest.mark.parametrize(
    "title, song, guests",
    [
        ("Sam Smith - Stay With Me", "Stay With Me", []),
        ("Sam Smith - Dancing With A Stranger", "Dancing With A Stranger", []),
        ("KitschKrieg - Dance (with Nemzzz)", "Dance", ["Nemzzz"]),
        ("Akon - Smack That ft. Eminem", "Smack That", ["Eminem"]),
        ("Akon - Smack That [feat. Eminem] [Official Video]", "Smack That", ["Eminem"]),
    ],
)
def test_with_counts_as_guest_only_in_brackets(title, song, guests):
    parsed = parse_youtube_title(title)

    assert (parsed["song_title"], parsed["featuring"]) == (song, guests)


def test_client_reads_guests_from_the_same_search(monkeypatch):
    search = MagicMock(
        return_value={"recording-list": [_recording("Zoom Call", "Whitey", "Ikkimel")]}
    )
    monkeypatch.setattr(musicbrainzngs, "search_recordings", search)
    mbc._musicbrainz_result_cache.clear()
    client = object.__new__(mbc.MusicBrainzClient)
    client.logger = MagicMock()

    async def run():
        await client.fetch_artist_credits("Zoom Call", "Whitey")
        return await client.fetch_guest_artists("Zoom Call", "Whitey")

    assert asyncio.run(run()) == ["Ikkimel"]
    assert search.call_count == 1


@pytest.fixture
def processor(tmp_path):
    (tmp_path / "artist_overrides.json").write_text(
        '{"miksu / macloud": "Miksu & Macloud", "bhz": "BHZ"}', "utf-8"
    )
    built = object.__new__(EnhancedMetadataProcessor)
    built.logger = MagicMock()
    built.artist_normalizer = ArtistNormalizer(
        ArtistConfig(
            library_dir=tmp_path,
            override_file=tmp_path / "artist_overrides.json",
            mapping_dir=tmp_path,
        )
    )
    built.artist_identity_resolver = ArtistIdentityResolver(
        built.artist_normalizer, tmp_path
    )
    built._mb_client = SimpleNamespace(fetch_guest_artists=AsyncMock(return_value=[]))
    return built


def _complete(processor, main, found, listed, *, ask=True, read=lambda guests: guests):
    async def run():
        with protecting({}):
            return read(
                await processor._complete_feature_artists(
                    main, "Song", found, listed, ask_musicbrainz=ask
                )
            )

    return asyncio.run(run())


def test_all_sources_are_combined_with_own_spelling_first(processor):
    processor._mb_client.fetch_guest_artists.return_value = ["Monk", "bhz"]

    assert _complete(processor, "ION MILES", ["Sira"], ["bhz", "Ion Miles"]) == [
        "Sira",
        "BHZ",
        "Monk",
    ]


def test_duo_from_the_list_uses_the_maintained_name(processor):
    assert _complete(processor, "t-low", [], ["t-low", "Miksu / Macloud"]) == [
        "Miksu & Macloud"
    ]


def test_added_guest_survives_the_normalizing_before_tagging(processor):
    normalize = processor.artist_normalizer.normalize

    assert _complete(
        processor, "Whitey", [], ["Whitey", "futurebae", "Tyler, The Creator"],
        read=lambda guests: [normalize(guest) for guest in guests],
    ) == ["futurebae", "Tyler, The Creator"]


def test_guest_does_not_change_the_main_artist(processor):
    assert _complete(
        processor, "Sean Paul", [], ["Sean Paul", "PAUL"],
        read=lambda _: processor.artist_normalizer.normalize("Sean Paul"),
    ) == "Sean Paul"


def test_outage_keeps_the_guests_found_so_far(processor):
    processor._mb_client.fetch_guest_artists.side_effect = OSError("503")

    assert _complete(processor, "Sia", ["Flo Rida"], None) == ["Flo Rida"]


def test_musicbrainz_is_not_asked_again_after_an_empty_first_search(processor):
    assert _complete(processor, "Sia", [], ["Sia", "Flo Rida"], ask=False) == ["Flo Rida"]
    processor._mb_client.fetch_guest_artists.assert_not_called()
