# -*- coding: utf-8 -*-
"""Service für Auto Learn › Discogs Artist (discogs_artist_ids.json)."""
from __future__ import annotations

import json

import pytest

from services.auto_learn_admin import AutoLearnAdminError, AutoLearnConflictError, AutoLearnNotFoundError
from services.discogs_ids_admin import delete_discogs_artist, get_discogs_artist_ids

CONFIRMED = {
    "artist_name": "Ariana Grande",
    "discogs_artist_id": 3310737,
    "discogs_artist_name": "Ariana Grande",
    "status": "confirmed",
    "credit_role": "main",
    "search_source": "release",
    "track_title": "Focus",
    "last_checked": "2026-12-18T23:53:21+00:00",
    "evidence": {"release_id": 1, "release_title": "X", "role": "main"},
    "genre_evidence": {
        "source": "release_tags",
        "release_count": 16,
        "excluded_compilations": 3,
        "genres": {"Pop": 16, "Hip Hop": 8},
        "styles": {"Europop": 1},
    },
}
UNRESOLVED = {
    "artist_name": "Juju",
    "status": "unresolved",
    "discogs_artist_id": None,
    "candidates": [],
    "reason": "no_matching_track_credit",
    "track_title": "Wildberry Lillet Remix",
    "last_checked": "2026-12-19T01:00:49+00:00",
}


@pytest.fixture
def mapping(tmp_path):
    folder = tmp_path / "mapping"
    folder.mkdir()
    store = {"version": 1, "artists": {"main:ariana grande": CONFIRMED, "featured:juju": UNRESOLVED}}
    (folder / "discogs_artist_ids.json").write_text(json.dumps(store, indent=2), encoding="utf-8")
    return folder


def test_listing_exposes_safe_fields_counts_and_etag(mapping):
    data = get_discogs_artist_ids(mapping)

    assert data["total"] == 2
    assert data["counts"] == {"confirmed": 1, "unresolved": 1}
    assert len(data["etag"]) == 64
    ariana = next(r for r in data["results"] if r["key"] == "main:ariana grande")
    assert ariana["artist"] == "Ariana Grande"
    assert ariana["role"] == "main"
    assert ariana["discogs_artist_id"] == 3310737
    assert ariana["discogs_url"] == "https://www.discogs.com/artist/3310737"
    assert ariana["search_source"] == "release"
    assert ariana["genre_evidence"]["release_count"] == 16
    assert ariana["genre_evidence"]["genres"][0]["name"] == "Pop"
    assert ariana["genre_evidence"]["genres"][0]["count"] == 16
    juju = next(r for r in data["results"] if r["key"] == "featured:juju")
    assert juju["role"] == "featured"
    assert juju["reason"] == "no_matching_track_credit"
    assert juju["discogs_url"] is None and juju["genre_evidence"] is None


def test_listing_never_exposes_raw_evidence_blob(mapping):
    data = get_discogs_artist_ids(mapping)

    assert all("evidence" not in item for item in data["results"])


def test_missing_file_gives_empty_listing_without_error(tmp_path):
    data = get_discogs_artist_ids(tmp_path)

    assert data["total"] == 0 and data["results"] == []
    assert data.get("error") is None


def test_corrupt_file_is_reported_not_raised(tmp_path):
    (tmp_path / "discogs_artist_ids.json").write_text("{kaputt", encoding="utf-8")

    data = get_discogs_artist_ids(tmp_path)

    assert data["error"] and data["results"] == []


def test_malformed_entries_are_skipped(tmp_path):
    (tmp_path / "discogs_artist_ids.json").write_text(
        json.dumps({"version": 1, "artists": {"main:x": "kein dict", "main:ok": UNRESOLVED}}), encoding="utf-8"
    )

    data = get_discogs_artist_ids(tmp_path)

    assert [r["key"] for r in data["results"]] == ["main:ok"]


def test_delete_backs_up_removes_only_that_entry_and_keeps_format(mapping, tmp_path):
    etag = get_discogs_artist_ids(mapping)["etag"]
    backups = tmp_path / "backups"

    result = delete_discogs_artist(mapping, "featured:juju", etag, backup_dir=backups)

    assert result["changed"] is True and len(result["etag"]) == 64
    raw = (mapping / "discogs_artist_ids.json").read_text(encoding="utf-8")
    assert raw.endswith("\n")
    stored = json.loads(raw)
    assert list(stored["artists"]) == ["main:ariana grande"]
    assert stored["artists"]["main:ariana grande"]["discogs_artist_id"] == 3310737
    assert len(list((backups / "discogs-artist-ids").glob("*.yaml"))) == 1


def test_delete_with_stale_etag_conflicts_and_changes_nothing(mapping, tmp_path):
    before = (mapping / "discogs_artist_ids.json").read_bytes()

    with pytest.raises(AutoLearnConflictError):
        delete_discogs_artist(mapping, "featured:juju", "0" * 64, backup_dir=tmp_path / "b")

    assert (mapping / "discogs_artist_ids.json").read_bytes() == before


def test_delete_unknown_key_is_not_found(mapping, tmp_path):
    etag = get_discogs_artist_ids(mapping)["etag"]

    with pytest.raises(AutoLearnNotFoundError):
        delete_discogs_artist(mapping, "main:gibtsnicht", etag, backup_dir=tmp_path / "b")


def test_delete_rejects_bad_etag_format(mapping, tmp_path):
    with pytest.raises(AutoLearnAdminError):
        delete_discogs_artist(mapping, "featured:juju", "zz", backup_dir=tmp_path / "b")


def test_backup_failure_leaves_file_untouched(mapping, tmp_path, monkeypatch):
    from services import discogs_ids_admin

    def boom(*a, **k):
        raise OSError("kein Platz")

    monkeypatch.setattr(discogs_ids_admin.mapping_backups, "snapshot", boom)
    etag = get_discogs_artist_ids(mapping)["etag"]
    before = (mapping / "discogs_artist_ids.json").read_bytes()

    with pytest.raises(OSError):
        delete_discogs_artist(mapping, "featured:juju", etag, backup_dir=tmp_path / "b")

    assert (mapping / "discogs_artist_ids.json").read_bytes() == before


def test_resolver_store_still_reads_the_file_after_a_delete(mapping, tmp_path):
    from services.metadata.discogs_artist_id_store import DiscogsArtistIdStore

    etag = get_discogs_artist_ids(mapping)["etag"]
    delete_discogs_artist(mapping, "featured:juju", etag, backup_dir=tmp_path / "b")

    store = DiscogsArtistIdStore(mapping)
    assert store.get("Juju", "featured") is None
    assert store.get("Ariana Grande", "main")["discogs_artist_id"] == 3310737


# ── Genres aus der Evidenz manuell als Secondary übernehmen ─────────────────

import yaml

from services.discogs_ids_admin import add_manual_secondary_genres

VANCE = {
    "artist_name": "Vance Joy",
    "discogs_artist_id": 3425910,
    "status": "confirmed",
    "credit_role": "main",
    "genre_evidence": {
        "source": "release_tags",
        "release_count": 3,
        "excluded_compilations": 0,
        "genres": {"Pop": 3, "Folk, World, & Country": 2},
        "styles": {"Indie Pop": 1, "Folk Rock": 1, "Indie Rock": 1},
    },
}


@pytest.fixture
def with_yaml(mapping):
    store = json.loads((mapping / "discogs_artist_ids.json").read_text(encoding="utf-8"))
    store["artists"]["main:vance joy"] = VANCE
    store["artists"]["main:ariana grande"]["genre_evidence"]["styles"] = {"Dance": 2}
    (mapping / "discogs_artist_ids.json").write_text(json.dumps(store), encoding="utf-8")
    (mapping / "artist_genre.yaml").write_text(yaml.safe_dump({"ARTIST_GENRE_MAP": {
        "ariana grande": {"primary": "R&B", "secondary": ["Jazz", "Hip Hop"], "description": "Eigene Notiz"},
        "other": {"primary": "Rock", "secondary": []},
    }}, allow_unicode=True), encoding="utf-8")
    return mapping


def yaml_map(folder):
    return yaml.safe_load((folder / "artist_genre.yaml").read_text(encoding="utf-8"))["ARTIST_GENRE_MAP"]


def listing_item(folder, key):
    return next(r for r in get_discogs_artist_ids(folder)["results"] if r["key"] == key)


def test_listing_shows_manual_mapping_state_and_flags_per_tag(with_yaml):
    ariana = listing_item(with_yaml, "main:ariana grande")
    vance = listing_item(with_yaml, "main:vance joy")

    assert ariana["manual"]["exists"] is True
    assert ariana["manual"]["primary"] == "R&B" and ariana["manual"]["secondary"] == ["Jazz", "Hip Hop"]
    assert len(ariana["manual"]["etag"]) == 16
    pop = next(t for t in ariana["genre_evidence"]["genres"] if t["name"] == "Pop")
    assert pop["in_mapping"] is False
    assert vance["manual"]["exists"] is False
    folk = next(t for t in vance["genre_evidence"]["genres"] if t["name"] == "Folk, World, & Country")
    assert folk["umbrella"] is True
    indie = next(t for t in vance["genre_evidence"]["styles"] if t["name"] == "Indie Pop")
    assert indie["umbrella"] is False


def test_in_mapping_flag_covers_primary_and_secondary_case_insensitive(with_yaml):
    store = json.loads((with_yaml / "discogs_artist_ids.json").read_text(encoding="utf-8"))
    store["artists"]["main:ariana grande"]["genre_evidence"]["genres"] = {"r&b": 2, "JAZZ": 2}
    (with_yaml / "discogs_artist_ids.json").write_text(json.dumps(store), encoding="utf-8")

    tags = listing_item(with_yaml, "main:ariana grande")["genre_evidence"]["genres"]

    assert all(t["in_mapping"] for t in tags)


def test_unresolved_and_featured_entries_get_no_manual_block(with_yaml):
    assert listing_item(with_yaml, "featured:juju").get("manual") is None


def test_add_secondary_appends_keeps_primary_and_description_and_backs_up(with_yaml, tmp_path):
    etag = listing_item(with_yaml, "main:ariana grande")["manual"]["etag"]

    result = add_manual_secondary_genres(
        with_yaml, "main:ariana grande", ["Dance"], etag, backup_dir=tmp_path / "bk"
    )

    entry = yaml_map(with_yaml)["ariana grande"]
    assert entry["primary"] == "R&B"
    assert entry["secondary"] == ["Jazz", "Hip Hop", "Dance"]
    assert entry["description"] == "Eigene Notiz"
    assert yaml_map(with_yaml)["other"] == {"primary": "Rock", "secondary": []}
    assert result["changed"] is True and result["added"] == ["Dance"]
    assert len(list((tmp_path / "bk" / "artist-genre").glob("*.yaml"))) == 1


def test_add_secondary_is_idempotent_and_does_not_rewrite(with_yaml, tmp_path):
    store = json.loads((with_yaml / "discogs_artist_ids.json").read_text(encoding="utf-8"))
    store["artists"]["main:ariana grande"]["genre_evidence"]["styles"] = {"Dance": 2, "Jazz": 2}
    (with_yaml / "discogs_artist_ids.json").write_text(json.dumps(store), encoding="utf-8")
    etag = listing_item(with_yaml, "main:ariana grande")["manual"]["etag"]

    result = add_manual_secondary_genres(
        with_yaml, "main:ariana grande", ["jazz"], etag, backup_dir=tmp_path / "bk"
    )

    assert result["changed"] is False and result["added"] == []
    assert not (tmp_path / "bk").exists()


def test_genres_not_in_evidence_are_rejected(with_yaml, tmp_path):
    etag = listing_item(with_yaml, "main:ariana grande")["manual"]["etag"]

    with pytest.raises(AutoLearnAdminError, match="Evidenz"):
        add_manual_secondary_genres(with_yaml, "main:ariana grande", ["Schlager"], etag, backup_dir=tmp_path / "bk")

    assert yaml_map(with_yaml)["ariana grande"]["secondary"] == ["Jazz", "Hip Hop"]


def test_umbrella_genres_are_rejected(with_yaml, tmp_path):
    store = json.loads((with_yaml / "discogs_artist_ids.json").read_text(encoding="utf-8"))
    store["artists"]["main:ariana grande"]["genre_evidence"]["genres"] = {"Funk / Soul": 3}
    (with_yaml / "discogs_artist_ids.json").write_text(json.dumps(store), encoding="utf-8")
    etag = listing_item(with_yaml, "main:ariana grande")["manual"]["etag"]

    with pytest.raises(AutoLearnAdminError, match="Sammelbegriff"):
        add_manual_secondary_genres(with_yaml, "main:ariana grande", ["Funk / Soul"], etag, backup_dir=tmp_path / "bk")


def test_artist_without_manual_entry_is_not_created(with_yaml, tmp_path):
    before = (with_yaml / "artist_genre.yaml").read_bytes()

    with pytest.raises(AutoLearnNotFoundError, match="artist_genre.yaml"):
        add_manual_secondary_genres(with_yaml, "main:vance joy", ["Indie Pop"], "0" * 16, backup_dir=tmp_path / "bk")

    assert (with_yaml / "artist_genre.yaml").read_bytes() == before


def test_stale_mapping_etag_conflicts_and_changes_nothing(with_yaml, tmp_path):
    before = (with_yaml / "artist_genre.yaml").read_bytes()

    with pytest.raises(AutoLearnConflictError):
        add_manual_secondary_genres(with_yaml, "main:ariana grande", ["Dance"], "0" * 16, backup_dir=tmp_path / "bk")

    assert (with_yaml / "artist_genre.yaml").read_bytes() == before


def test_only_confirmed_main_entries_with_evidence_qualify(with_yaml, tmp_path):
    with pytest.raises(AutoLearnAdminError):
        add_manual_secondary_genres(with_yaml, "featured:juju", ["Dance"], "0" * 16, backup_dir=tmp_path / "bk")


def test_empty_or_invalid_genre_list_is_rejected(with_yaml, tmp_path):
    etag = listing_item(with_yaml, "main:ariana grande")["manual"]["etag"]

    for bad in ([], [""], ["a;b"], "Dance", None):
        with pytest.raises(AutoLearnAdminError):
            add_manual_secondary_genres(with_yaml, "main:ariana grande", bad, etag, backup_dir=tmp_path / "bk")


def test_multiple_genres_keep_order_and_skip_duplicates(with_yaml, tmp_path):
    store = json.loads((with_yaml / "discogs_artist_ids.json").read_text(encoding="utf-8"))
    store["artists"]["main:ariana grande"]["genre_evidence"]["styles"] = {"Dance": 2, "Trap": 2, "Jazz": 1}
    (with_yaml / "discogs_artist_ids.json").write_text(json.dumps(store), encoding="utf-8")
    etag = listing_item(with_yaml, "main:ariana grande")["manual"]["etag"]

    result = add_manual_secondary_genres(
        with_yaml, "main:ariana grande", ["Trap", "Dance", "trap", "Jazz"], etag, backup_dir=tmp_path / "bk"
    )

    assert result["added"] == ["Trap", "Dance"]
    assert yaml_map(with_yaml)["ariana grande"]["secondary"] == ["Jazz", "Hip Hop", "Trap", "Dance"]
