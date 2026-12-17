"""
Patch B: Vier-Quellen-Prioritaet in
GenreProcessor._fetch_genre_from_musicbrainz().

Reihenfolge (genre_processor.py Z.775-783):
  1. artist_genres
  2. artist_community_tags
  3. release_group_genres
  4. release_group_community_tags

Frueher Return pro Quelle: erste Quelle mit verwertbarem Genre gewinnt
(Z.826-836). Legacy "tags" nur, wenn keines der vier neuen Felder im
mb_data vorhanden ist (Z.785-790).

IDs: bei leerem Genre liefert die Funktion
GenreResult(primary="", source="musicbrainz_ids_only", mb_ids=...)
zurueck (Z.839-846). determine_genre_with_fallbacks() haengt diese IDs
spaeter an den lokalen Fallback (Z.216-223).
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from services.metadata.genre_processor import GenreProcessor
from utils.genre_map import GenreMapper


@pytest.fixture
def genre_processor(config):
    genre_mapper = GenreMapper(str(config.GENRE_MAPPING_DIR))
    return GenreProcessor(config, genre_mapper)


MB_IDS = {
    "recording_id": "11111111-1111-1111-1111-111111111111",
    "release_id": "22222222-2222-2222-2222-222222222222",
    "release_group_id": "33333333-3333-3333-3333-333333333333",
    "artist_id": "44444444-4444-4444-4444-444444444444",
    "isrc": "DE-XXX-00-00001",
}


def _mb_client(mb_data):
    client = MagicMock(name="mb_client")
    client.fetch_metadata = AsyncMock(return_value=mb_data)
    return client


def _mb_data(**genre_sources):
    data = dict(MB_IDS)
    data.update(genre_sources)
    return data


def _fetch(genre_processor, mb_data):
    return asyncio.run(
        genre_processor._fetch_genre_from_musicbrainz(
            "Some Artist", "Some Title", _mb_client(mb_data)
        )
    )


@pytest.mark.parametrize(
    "sources, expected_primary",
    [
        pytest.param(
            dict(
                artist_genres=[{"name": "hip hop"}],
                artist_community_tags=[{"name": "deutschrap"}],
                release_group_genres=[{"name": "ruhrpott rap"}],
                release_group_community_tags=[{"name": "pop"}],
            ),
            "Hip Hop",
            id="artist_genres_win",
        ),
        pytest.param(
            dict(
                artist_community_tags=[{"name": "deutschrap"}],
                release_group_genres=[{"name": "hip hop"}],
                release_group_community_tags=[{"name": "pop"}],
            ),
            "Deutschrap",
            id="artist_tags_before_rg_genres",
        ),
        pytest.param(
            dict(
                release_group_genres=[{"name": "deutschrap"}],
                release_group_community_tags=[{"name": "hip hop"}],
            ),
            "Deutschrap",
            id="rg_genres_before_rg_tags",
        ),
        pytest.param(
            dict(release_group_community_tags=[{"name": "hip hop"}]),
            "Hip Hop",
            id="rg_tags_alone",
        ),
    ],
)
def test_priority_order(genre_processor, sources, expected_primary):
    result = _fetch(genre_processor, _mb_data(**sources))
    assert result is not None
    assert result.primary == expected_primary


@pytest.mark.parametrize(
    "broken_artist_genres",
    [
        pytest.param(None, id="none"),
        pytest.param("hip hop", id="string_not_list"),
        pytest.param({}, id="dict_not_list"),
        pytest.param([], id="empty_list"),
        pytest.param([{"name": ""}], id="empty_name"),
        pytest.param([{"name": "  "}], id="whitespace_name"),
        pytest.param([{"genre": "x"}], id="dict_without_name"),
        pytest.param([123, None, True], id="non_string_entries"),
    ],
)
def test_first_source_unusable_falls_through(genre_processor, broken_artist_genres):
    mb_data = _mb_data(
        artist_genres=broken_artist_genres,
        artist_community_tags=[{"name": "deutschrap"}],
        release_group_genres=[{"name": "hip hop"}],
    )
    result = _fetch(genre_processor, mb_data)
    assert result is not None
    assert result.primary == "Deutschrap"


def test_all_four_empty_returns_ids_only_result(genre_processor):
    mb_data = _mb_data(
        artist_genres=[],
        artist_community_tags=[],
        release_group_genres=[],
        release_group_community_tags=[],
    )
    result = _fetch(genre_processor, mb_data)
    assert result is not None
    assert result.primary == ""
    assert result.secondary == []
    assert result.source == "musicbrainz_ids_only"
    assert result.mb_ids == MB_IDS


def test_local_fallback_receives_mb_ids(genre_processor, monkeypatch):
    monkeypatch.setattr(
        genre_processor.genre_mapper, "get_artist_entry", lambda k: None
    )

    local_result = SimpleNamespace(
        primary="Pop",
        secondary=[],
        source="local_test",
        confidence=1.0,
        matched_key=None,
        matched_score=None,
        raw_tags=[],
    )
    monkeypatch.setattr(
        genre_processor.genre_mapper, "determine_genre",
        lambda **kw: local_result,
    )

    mb_client = _mb_client(_mb_data())

    result = asyncio.run(
        genre_processor.determine_genre_with_fallbacks(
            track_metadata={"title": "Some Title"},
            artist_name="Some Artist",
            channel_name="__nonexistent_channel__",
            mb_client=mb_client,
            lfm_client=None,
        )
    )

    assert result is not None
    assert result.primary == "Pop"
    assert result.source == "local_test"
    assert result.mb_ids == MB_IDS


def test_legacy_tags_used_when_no_new_field_present(genre_processor):
    mb_data = _mb_data(tags=[{"name": "hip hop"}])
    result = _fetch(genre_processor, mb_data)
    assert result is not None
    assert result.primary == "Hip Hop"


def test_legacy_tags_ignored_when_any_new_field_present_but_empty(genre_processor):
    mb_data = _mb_data(tags=[{"name": "hip hop"}], artist_genres=[])
    result = _fetch(genre_processor, mb_data)
    assert result is not None
    assert result.primary == ""
    assert result.source == "musicbrainz_ids_only"
