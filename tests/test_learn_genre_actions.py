
import json

import pytest

from services.learn_genre_actions import (
    LearnGenreConflictError,
    get_learn_genre_etag,
    promote_observed_to_learned,
    transfer_learn_genre_to_artist_mapping,
    update_learned_genres,
)


@pytest.fixture
def mapping_dir(tmp_path):
    path = tmp_path / "mapping"
    path.mkdir()

    payload = {
        "ARTIST_GENRE_MAP": {
            "Test Artist": {
                "primary": "Pop",
                "secondary": ["Indie"],
                "confidence": "OBSERVED",
                "observations": 1,
                "observation_log": [
                    {"primary": "Pop", "secondary": ["Indie"]}
                ],
                "genre_counts": {"Pop": 1},
                "locked_primary": None,
                "description": "Test source",
            }
        }
    }

    (path / "auto_learned_genre.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def _read(mapping_dir):
    return json.loads(
        (mapping_dir / "auto_learned_genre.json").read_text(encoding="utf-8")
    )["ARTIST_GENRE_MAP"]["Test Artist"]


def test_edit_genres_creates_override_backup_and_preserves_observations(
    mapping_dir,
):
    before = _read(mapping_dir)
    etag = get_learn_genre_etag(mapping_dir)

    result = update_learned_genres(
        mapping_dir,
        "Test Artist",
        "Deutschrap",
        ["Hip Hop", "Trap"],
        etag,
        updated_by="test-user",
    )

    after = _read(mapping_dir)

    assert result["changed"] is True
    assert result["backup"]
    assert (mapping_dir / "backups" / result["backup"]).is_file()
    assert after["primary"] == "Deutschrap"
    assert after["secondary"] == ["Hip Hop", "Trap"]
    assert after["manual_genre_override"]["primary"] == "Deutschrap"
    assert after["manual_genre_override"]["updated_by"] == "test-user"
    assert after["observations"] == before["observations"]
    assert after["observation_log"] == before["observation_log"]
    assert after["genre_counts"] == before["genre_counts"]
    assert after["confidence"] == before["confidence"]


def test_learned_genres_remain_editable_and_keep_learned_status(mapping_dir):
    entry = _read(mapping_dir)
    entry["confidence"] = "LEARNED"
    entry["manual_confidence_floor"] = "LEARNED"

    path = mapping_dir / "auto_learned_genre.json"
    path.write_text(
        json.dumps({"ARTIST_GENRE_MAP": {"Test Artist": entry}}),
        encoding="utf-8",
    )

    before = _read(mapping_dir)
    result = update_learned_genres(
        mapping_dir,
        "Test Artist",
        "Deutschrap",
        ["Hip Hop"],
        get_learn_genre_etag(mapping_dir),
        updated_by="test-user",
    )
    after = _read(mapping_dir)

    assert result["changed"] is True
    assert result["backup"]
    assert after["confidence"] == "LEARNED"
    assert after["manual_confidence_floor"] == "LEARNED"
    assert after["primary"] == "Deutschrap"
    assert after["secondary"] == ["Hip Hop"]
    assert after["observations"] == before["observations"]
    assert after["observation_log"] == before["observation_log"]
    assert after["genre_counts"] == before["genre_counts"]


def test_promote_observed_to_learned_does_not_fake_observation(mapping_dir):
    before = _read(mapping_dir)
    etag = get_learn_genre_etag(mapping_dir)

    result = promote_observed_to_learned(
        mapping_dir,
        "Test Artist",
        etag,
        updated_by="test-user",
    )

    after = _read(mapping_dir)

    assert result["changed"] is True
    assert result["backup"]
    assert after["confidence"] == "LEARNED"
    assert after["manual_confidence_floor"] == "LEARNED"
    assert after["manual_confidence"]["floor"] == "LEARNED"
    assert after["observations"] == before["observations"]
    assert after["observation_log"] == before["observation_log"]
    assert after["genre_counts"] == before["genre_counts"]


def test_stale_etag_rejects_write_without_mutation(mapping_dir):
    old_etag = get_learn_genre_etag(mapping_dir)

    update_learned_genres(
        mapping_dir,
        "Test Artist",
        "Deutschrap",
        [],
        old_etag,
    )
    after_first_write = (mapping_dir / "auto_learned_genre.json").read_bytes()

    with pytest.raises(LearnGenreConflictError):
        promote_observed_to_learned(
            mapping_dir,
            "Test Artist",
            old_etag,
        )

    assert (
        mapping_dir / "auto_learned_genre.json"
    ).read_bytes() == after_first_write


def test_invalid_duplicate_genres_are_rejected(mapping_dir):
    etag = get_learn_genre_etag(mapping_dir)

    with pytest.raises(ValueError):
        update_learned_genres(
            mapping_dir,
            "Test Artist",
            "Pop",
            ["pop"],
            etag,
        )


def test_promotion_rejects_non_observed_entry(mapping_dir):
    entry = _read(mapping_dir)
    entry["confidence"] = "LEARNED"

    path = mapping_dir / "auto_learned_genre.json"
    payload = {"ARTIST_GENRE_MAP": {"Test Artist": entry}}
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError):
        promote_observed_to_learned(
            mapping_dir,
            "Test Artist",
            get_learn_genre_etag(mapping_dir),
        )



def _write_artist_mapping(mapping_dir, entries=None):
    import yaml

    payload = {
        "ARTIST_GENRE_MAP": entries or {
            "Existing Artist": {
                "primary": "Rock",
                "secondary": ["Alternative"],
                "description": "Already mapped",
            }
        }
    }
    path = mapping_dir / "artist_genre.yaml"
    path.write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return path


def test_transfer_creates_new_artist_and_preserves_learn_genre_file(
    mapping_dir,
):
    import yaml

    target = _write_artist_mapping(mapping_dir)
    source_path = mapping_dir / "auto_learned_genre.json"
    source_before = source_path.read_bytes()
    target_before = target.read_bytes()
    source_etag = get_learn_genre_etag(mapping_dir)

    result = transfer_learn_genre_to_artist_mapping(
        mapping_dir,
        "Test Artist",
        source_etag,
    )

    document = yaml.safe_load(target.read_text(encoding="utf-8"))
    entry = document["ARTIST_GENRE_MAP"]["test artist"]

    assert result["changed"] is True
    assert entry["primary"] == "Pop"
    assert entry["secondary"] == ["Indie"]
    assert entry["description"] == "Übernommen aus Learn Genre (OBSERVED)"
    assert source_path.read_bytes() == source_before
    assert result["confidence"] == "OBSERVED"

    backup_dir = mapping_dir / "backups" / "artist-genre"
    backups = list(backup_dir.glob("*.yaml"))

    assert backups, "Vor dem Schreiben muss ein Backup existieren."
    assert backups[-1].read_bytes() == target_before, (
        "Das Backup muss den unveränderten Zustand vor dem Transfer enthalten."
    )


def test_transfer_is_case_insensitive_create_only_and_does_not_mutate(
    mapping_dir,
):
    import yaml

    target = _write_artist_mapping(
        mapping_dir,
        {
            "TEST ARTIST": {
                "primary": "Existing",
                "secondary": ["Do Not Touch"],
                "description": "Keep this",
            }
        },
    )
    source_path = mapping_dir / "auto_learned_genre.json"
    source_before = source_path.read_bytes()
    target_before = target.read_bytes()

    from services.learn_genre_actions import ArtistAlreadyExistsError

    with pytest.raises(ArtistAlreadyExistsError):
        transfer_learn_genre_to_artist_mapping(
            mapping_dir,
            "Test Artist",
            get_learn_genre_etag(mapping_dir),
        )

    assert target.read_bytes() == target_before
    assert source_path.read_bytes() == source_before
    document = yaml.safe_load(target.read_text(encoding="utf-8"))
    assert len(document["ARTIST_GENRE_MAP"]) == 1


def test_transfer_rejects_stale_etag_without_mutation(mapping_dir):
    _write_artist_mapping(mapping_dir)
    source_path = mapping_dir / "auto_learned_genre.json"
    old_etag = get_learn_genre_etag(mapping_dir)

    update_learned_genres(
        mapping_dir,
        "Test Artist",
        "Deutschrap",
        ["Hip Hop"],
        old_etag,
    )

    target = mapping_dir / "artist_genre.yaml"
    target_before = target.read_bytes()

    with pytest.raises(LearnGenreConflictError):
        transfer_learn_genre_to_artist_mapping(
            mapping_dir,
            "Test Artist",
            old_etag,
        )

    assert target.read_bytes() == target_before


def test_transfer_accepts_learned_status(mapping_dir):
    import yaml

    _write_artist_mapping(mapping_dir)
    source_path = mapping_dir / "auto_learned_genre.json"
    payload = json.loads(source_path.read_text(encoding="utf-8"))
    payload["ARTIST_GENRE_MAP"]["Test Artist"]["confidence"] = "LEARNED"
    source_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    result = transfer_learn_genre_to_artist_mapping(
        mapping_dir,
        "Test Artist",
        get_learn_genre_etag(mapping_dir),
    )

    document = yaml.safe_load(
        (mapping_dir / "artist_genre.yaml").read_text(encoding="utf-8")
    )
    assert result["confidence"] == "LEARNED"
    assert document["ARTIST_GENRE_MAP"]["test artist"]["primary"] == "Pop"
