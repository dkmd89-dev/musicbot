import json

import pytest

from services.metadata.discogs_artist_id_store import (
    DiscogsArtistIdStore,
)


def test_store_roundtrip_and_case_insensitive_lookup(tmp_path):
    store = DiscogsArtistIdStore(tmp_path)

    store.upsert(
        "Makko",
        {
            "artist_name": "Makko",
            "discogs_artist_id": 11550347,
            "status": "confirmed",
        },
    )

    result = store.get("MAKKO")

    assert result is not None
    assert result["discogs_artist_id"] == 11550347
    assert result["status"] == "confirmed"


def test_store_rejects_invalid_confirmed_id(tmp_path):
    store = DiscogsArtistIdStore(tmp_path)

    with pytest.raises(ValueError):
        store.upsert(
            "Example",
            {
                "status": "confirmed",
                "discogs_artist_id": None,
            },
        )


def test_corrupt_database_is_not_overwritten(tmp_path):
    store = DiscogsArtistIdStore(tmp_path)
    store.path.write_text("{broken", encoding="utf-8")

    with pytest.raises(ValueError):
        store.upsert(
            "Example",
            {
                "status": "unresolved",
                "artist_name": "Example",
            },
        )

    assert store.path.read_text(encoding="utf-8") == "{broken"



def test_store_keeps_main_and_featured_entries_separate(tmp_path):
    store = DiscogsArtistIdStore(tmp_path)

    store.upsert(
        "Example",
        {
            "artist_name": "Example",
            "discogs_artist_id": 100,
            "status": "confirmed",
            "credit_role": "main",
        },
        role="main",
    )
    store.upsert(
        "Example",
        {
            "artist_name": "Example",
            "discogs_artist_id": 200,
            "status": "confirmed",
            "credit_role": "featured",
        },
        role="featured",
    )

    main = store.get("EXAMPLE", role="main")
    featured = store.get("EXAMPLE", role="featured")

    assert main["discogs_artist_id"] == 100
    assert featured["discogs_artist_id"] == 200
    assert main["credit_role"] == "main"
    assert featured["credit_role"] == "featured"
    assert store.get("Example") is None


def test_store_rejects_invalid_role(tmp_path):
    store = DiscogsArtistIdStore(tmp_path)

    with pytest.raises(ValueError):
        store.get("Example", role="producer")

    with pytest.raises(ValueError):
        store.upsert(
            "Example",
            {"status": "unresolved"},
            role="producer",
        )
