
import json

import pytest

from services.learn_genre_actions import (
    LearnGenreConflictError,
    get_learn_genre_etag,
    promote_observed_to_learned,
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
