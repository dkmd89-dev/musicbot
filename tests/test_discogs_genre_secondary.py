"""Discogs-Genre-Evidenz -> Secondary-Genres in artist_genre.yaml bzw. Auto-Learn."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import yaml

from services.metadata.auto_learn import (
    AutoLearnManager,
    _apply_manual_genre_controls,
)
from services.metadata.discogs_genre_candidates import (
    pick_new_secondary_genres,
    select_candidates,
    tidy_genre_name,
)
from services.metadata.discogs_genre_secondary import DiscogsGenreSecondaryUpdater

IGNORE = {"pop", "rock"}


def normalize(name):
    aliases = {"rnb": "R&B", "hip-hop": "Hip Hop"}
    key = name.strip().lower()
    return aliases.get(key, name.strip().title())


def evidence(genres=None, styles=None):
    return {
        "source": "release_tags",
        "release_count": 5,
        "excluded_compilations": 0,
        "genres": genres or {},
        "styles": styles or {},
    }


# ── Kandidaten-Auswahl ────────────────────────────────────────────────────


def test_genre_needs_at_least_two_observations():
    result = select_candidates(
        evidence(genres={"Dance": 2, "Jazz": 1}), normalize, IGNORE
    )

    assert result == ["Dance"]


def test_styles_are_allowed_like_genres():
    result = select_candidates(
        evidence(genres={"Dance": 3}, styles={"Trap": 2, "Cloud Rap": 2, "Emo Rap": 1}),
        normalize,
        IGNORE,
    )

    assert result == ["Dance", "Cloud Rap", "Trap"]


def test_candidates_use_existing_genre_normalization():
    result = select_candidates(
        evidence(genres={"RnB": 4, "hip-hop": 2}), normalize, IGNORE
    )

    assert result == ["R&B", "Hip Hop"]


def test_specific_styles_are_kept_with_pipeline_filter_and_tidy_names():
    ignore = {"pop", "hip hop", "electronic", "rock"}

    result = select_candidates(
        evidence(
            genres={"Pop": 16, "Hip Hop": 8, "Electronic": 3},
            styles={"Trap": 2, "Cloud Rap": 3, "Emo  Rap": 2, "Europop": 1},
        ),
        tidy_genre_name,
        ignore,
    )

    assert result == ["Cloud Rap", "Emo Rap", "Trap"]


def test_tidy_genre_name_only_cleans_whitespace():
    assert tidy_genre_name("  Cloud   Rap ") == "Cloud Rap"
    assert tidy_genre_name("Funk / Soul") == "Funk / Soul"
    assert tidy_genre_name("Contemporary R&B") == "Contemporary R&B"


def test_discogs_umbrella_categories_are_never_candidates():
    result = select_candidates(
        evidence(
            genres={
                "Folk, World, & Country": 5,
                "funk / soul": 4,
                "Stage & Screen": 3,
                "Non-Music": 3,
                "Children's": 2,
                "Brass & Military": 2,
            },
            styles={"Folk": 2, "Trap": 2},
        ),
        tidy_genre_name,
        {"folk"},
    )

    assert result == ["Trap"]


def test_ignore_secondary_filter_is_respected():
    result = select_candidates(
        evidence(genres={"Pop": 16, "Dance": 2}), normalize, IGNORE
    )

    assert result == ["Dance"]


def test_same_genre_in_genres_and_styles_is_not_double_counted():
    result = select_candidates(
        evidence(genres={"Trap": 1}, styles={"Trap": 1}), normalize, IGNORE
    )

    assert result == []


def test_invalid_evidence_yields_no_candidates():
    for bad in (None, {}, {"genres": "Dance"}, {"genres": {"Dance": "x"}}, "x"):
        assert select_candidates(bad, normalize, IGNORE) == []


def test_new_genres_skip_primary_secondary_and_offered_history():
    result = pick_new_secondary_genres(
        ["R&B", "jazz", "Dance", "Trap"],
        primary="R&B",
        secondary=["Jazz", "Hip Hop"],
        already_offered=["trap"],
    )

    assert result == ["Dance"]


def test_at_most_three_additions_per_run_and_eight_total():
    many = ["A1", "B2", "C3", "D4", "E5"]

    assert pick_new_secondary_genres(many, "X", []) == ["A1", "B2", "C3"]
    assert pick_new_secondary_genres(many, "X", ["s1", "s2", "s3", "s4", "s5", "s6"]) == [
        "A1",
        "B2",
    ]
    assert pick_new_secondary_genres(many, "X", ["s%d" % i for i in range(8)]) == []


# ── Hilfen für Schreibziele ───────────────────────────────────────────────


def resolution(genres=None, styles=None, role="main", status="confirmed"):
    entry = {
        "artist_name": "Ariana Grande",
        "discogs_artist_id": 3310737,
        "status": status,
        "credit_role": role,
    }
    if role == "main":
        entry["genre_evidence"] = evidence(genres, styles)
    return entry


def write_manual(tmp_path, mapping):
    path = tmp_path / "artist_genre.yaml"
    path.write_text(
        yaml.safe_dump({"ARTIST_GENRE_MAP": mapping}, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return path


def read_manual(tmp_path):
    data = yaml.safe_load((tmp_path / "artist_genre.yaml").read_text(encoding="utf-8"))
    return data["ARTIST_GENRE_MAP"]


def write_auto(tmp_path, mapping):
    path = tmp_path / "auto_learned_genre.json"
    path.write_text(json.dumps({"ARTIST_GENRE_MAP": mapping}), encoding="utf-8")
    return path


def read_auto(tmp_path):
    return json.loads((tmp_path / "auto_learned_genre.json").read_text(encoding="utf-8"))[
        "ARTIST_GENRE_MAP"
    ]


def make_manager(tmp_path):
    return AutoLearnManager(
        config=SimpleNamespace(GENRE_MAPPING_DIR=tmp_path),
        artist_normalizer=Mock(),
        genre_mapper=Mock(),
    )


def make_updater(tmp_path, with_manager=True):
    return DiscogsGenreSecondaryUpdater(
        mapping_dir=tmp_path,
        normalize_genre=normalize,
        ignore_secondary=IGNORE,
        auto_learn_manager=make_manager(tmp_path) if with_manager else None,
        backup_dir=tmp_path / "backups",
        logger=Mock(),
    )


# ── artist_genre.yaml (manuell) ───────────────────────────────────────────


def test_manual_mapping_gets_new_secondary_genre(tmp_path):
    write_manual(tmp_path, {
        "ariana grande": {
            "primary": "R&B",
            "secondary": ["Jazz", "Hip Hop"],
            "description": "Pop-Sängerin",
        },
        "other": {"primary": "Rock", "secondary": []},
    })

    result = make_updater(tmp_path).apply(
        "Ariana Grande", resolution(genres={"Dance": 2, "Hip Hop": 5, "Jazz": 3})
    )

    manual = read_manual(tmp_path)
    assert result["target"] == "artist_genre.yaml"
    assert result["added"] == ["Dance"]
    assert manual["ariana grande"]["primary"] == "R&B"
    assert manual["ariana grande"]["secondary"] == ["Jazz", "Hip Hop", "Dance"]
    assert manual["ariana grande"]["description"] == "Pop-Sängerin"
    assert manual["other"] == {"primary": "Rock", "secondary": []}
    assert list(manual) == ["ariana grande", "other"]


def test_manual_entry_without_description_gets_accurate_default_text(tmp_path):
    write_manual(tmp_path, {"ariana grande": {"primary": "R&B", "secondary": []}})

    make_updater(tmp_path).apply("Ariana Grande", resolution(genres={"Dance": 2}))

    description = read_manual(tmp_path)["ariana grande"]["description"]
    assert "Discogs" in description
    assert "library_repair" not in description


def test_manual_mapping_write_creates_backup(tmp_path):
    write_manual(tmp_path, {"ariana grande": {"primary": "R&B", "secondary": []}})

    make_updater(tmp_path).apply("Ariana Grande", resolution(genres={"Dance": 2}))

    assert list((tmp_path / "backups" / "artist-genre").glob("*.yaml"))


def test_manual_mapping_without_new_genre_is_not_rewritten(tmp_path):
    path = write_manual(tmp_path, {
        "ariana grande": {"primary": "R&B", "secondary": ["Dance"]},
    })
    before = path.read_bytes()

    result = make_updater(tmp_path).apply(
        "Ariana Grande", resolution(genres={"Dance": 9, "R&B": 4})
    )

    assert result["added"] == []
    assert path.read_bytes() == before
    assert not (tmp_path / "backups").exists()


def test_manual_write_is_idempotent(tmp_path):
    write_manual(tmp_path, {"ariana grande": {"primary": "R&B", "secondary": []}})
    updater = make_updater(tmp_path)

    updater.apply("Ariana Grande", resolution(genres={"Dance": 2}))
    second = updater.apply("Ariana Grande", resolution(genres={"Dance": 2}))

    assert second["added"] == []
    assert read_manual(tmp_path)["ariana grande"]["secondary"] == ["Dance"]


def test_manual_mapping_blocks_auto_learn_target(tmp_path):
    write_manual(tmp_path, {"ariana grande": {"primary": "R&B", "secondary": []}})
    write_auto(tmp_path, {"Ariana Grande": {"primary": "Dance", "secondary": []}})

    make_updater(tmp_path).apply("Ariana Grande", resolution(genres={"Trap": 2}))

    assert read_auto(tmp_path)["Ariana Grande"]["secondary"] == []
    assert read_manual(tmp_path)["ariana grande"]["secondary"] == ["Trap"]


def test_manual_write_without_backup_dir_is_refused(tmp_path):
    path = write_manual(tmp_path, {"ariana grande": {"primary": "R&B", "secondary": []}})
    before = path.read_bytes()
    updater = DiscogsGenreSecondaryUpdater(
        mapping_dir=tmp_path,
        normalize_genre=normalize,
        ignore_secondary=IGNORE,
        auto_learn_manager=None,
        backup_dir=None,
        logger=Mock(),
    )

    result = updater.apply("Ariana Grande", resolution(genres={"Dance": 2}))

    assert result["added"] == []
    assert path.read_bytes() == before


def logged_text(updater):
    return " ".join(
        str(call.args[0]) % call.args[1:] if len(call.args) > 1 else str(call.args[0])
        for call in updater.logger.info.call_args_list
    )


def test_no_candidates_is_logged_with_discogs_counts(tmp_path):
    write_manual(tmp_path, {"apache 207": {"primary": "Hip Hop", "secondary": ["Trap"]}})
    updater = make_updater(tmp_path)
    updater.ignore_secondary = IGNORE | {"hip hop"}

    result = updater.apply(
        "Apache 207", resolution(genres={"Hip Hop": 4, "Pop": 3}, styles={})
    )

    text = logged_text(updater)
    assert result["added"] == []
    assert "[DISCOGS-GENRE]" in text and "Apache 207" in text
    assert "keine Ergänzung" in text
    assert "Hip Hop" in text and "4" in text


def test_nothing_new_is_logged_with_candidates(tmp_path):
    write_manual(tmp_path, {"ariana grande": {"primary": "R&B", "secondary": ["Dance"]}})
    updater = make_updater(tmp_path)

    updater.apply("Ariana Grande", resolution(genres={"Dance": 3}))

    text = logged_text(updater)
    assert "keine Ergänzung" in text and "Dance" in text


def test_missing_mapping_entry_is_logged(tmp_path):
    write_manual(tmp_path, {"other": {"primary": "Rock", "secondary": []}})
    updater = make_updater(tmp_path)

    updater.apply("Ariana Grande", resolution(genres={"Dance": 3}))

    assert "kein Mapping-Eintrag" in logged_text(updater)


# ── Kein Eintrag / keine Evidenz ──────────────────────────────────────────


def test_unknown_artist_gets_no_new_entry(tmp_path):
    write_manual(tmp_path, {"other": {"primary": "Rock", "secondary": []}})
    write_auto(tmp_path, {"Someone": {"primary": "Dance", "secondary": []}})

    result = make_updater(tmp_path).apply("Ariana Grande", resolution(genres={"Dance": 3}))

    assert result["target"] is None
    assert list(read_manual(tmp_path)) == ["other"]
    assert list(read_auto(tmp_path)) == ["Someone"]


def test_featured_unresolved_or_missing_evidence_changes_nothing(tmp_path):
    write_manual(tmp_path, {"ariana grande": {"primary": "R&B", "secondary": []}})
    updater = make_updater(tmp_path)

    for bad in (
        resolution(genres={"Dance": 5}, role="featured"),
        resolution(genres={"Dance": 5}, status="unresolved"),
        {"status": "confirmed", "credit_role": "main"},
        None,
        "x",
    ):
        assert updater.apply("Ariana Grande", bad)["added"] == []

    assert read_manual(tmp_path)["ariana grande"]["secondary"] == []


# ── auto_learned_genre.json ───────────────────────────────────────────────


def auto_entry(**extra):
    entry = {
        "primary": "Dance",
        "secondary": ["Hip Hop"],
        "confidence": "LEARNED",
        "observation_log": [{"primary": "Dance", "secondary": ["Hip Hop"]}],
        "genre_counts": {"Dance": 1},
    }
    entry.update(extra)
    return entry


def test_auto_learn_entry_gets_secondary_and_history(tmp_path):
    write_auto(tmp_path, {"Ariana Grande": auto_entry()})

    result = make_updater(tmp_path).apply(
        "Ariana Grande", resolution(styles={"Trap": 2})
    )

    entry = read_auto(tmp_path)["Ariana Grande"]
    assert result["target"] == "auto_learned_genre.json"
    assert result["added"] == ["Trap"]
    assert entry["secondary"] == ["Hip Hop", "Trap"]
    assert entry["discogs_secondary"] == ["Trap"]


def test_auto_learn_manual_override_secondary_receives_genre(tmp_path):
    write_auto(tmp_path, {"Ariana Grande": auto_entry(
        manual_genre_override={"primary": "R&B", "secondary": ["Hip Hop", "Jazz"]},
    )})

    make_updater(tmp_path).apply("Ariana Grande", resolution(genres={"Dance": 2}))

    entry = read_auto(tmp_path)["Ariana Grande"]
    assert entry["manual_genre_override"]["secondary"] == ["Hip Hop", "Jazz", "Dance"]
    assert entry["secondary"] == ["Hip Hop", "Jazz", "Dance"]


def test_auto_learn_primary_from_override_is_not_added_as_secondary(tmp_path):
    write_auto(tmp_path, {"Ariana Grande": auto_entry(
        manual_genre_override={"primary": "R&B", "secondary": []},
    )})

    result = make_updater(tmp_path).apply(
        "Ariana Grande", resolution(genres={"R&B": 4, "Dance": 2})
    )

    assert result["added"] == ["Dance"]


def test_auto_learn_discogs_genre_is_offered_only_once(tmp_path):
    write_auto(tmp_path, {"Ariana Grande": auto_entry(
        manual_genre_override={"primary": "R&B", "secondary": ["Hip Hop"]},
    )})
    updater = make_updater(tmp_path)
    updater.apply("Ariana Grande", resolution(genres={"Dance": 2}))

    # Nutzer entfernt das Genre bewusst wieder aus seiner Vorgabe.
    data = json.loads((tmp_path / "auto_learned_genre.json").read_text(encoding="utf-8"))
    data["ARTIST_GENRE_MAP"]["Ariana Grande"]["manual_genre_override"]["secondary"] = ["Hip Hop"]
    data["ARTIST_GENRE_MAP"]["Ariana Grande"]["secondary"] = ["Hip Hop"]
    (tmp_path / "auto_learned_genre.json").write_text(json.dumps(data), encoding="utf-8")

    second = updater.apply("Ariana Grande", resolution(genres={"Dance": 5}))

    assert second["added"] == []
    assert read_auto(tmp_path)["Ariana Grande"]["secondary"] == ["Hip Hop"]


def test_discogs_secondary_survives_next_auto_learn_observation(tmp_path):
    write_auto(tmp_path, {"Ariana Grande": auto_entry()})
    manager = make_manager(tmp_path)
    updater = make_updater(tmp_path)
    updater.auto_learn_manager = manager
    updater.apply("Ariana Grande", resolution(styles={"Trap": 2}))

    manager._write_genre_observation_sync(
        tmp_path / "auto_learned_genre.json",
        "Ariana Grande",
        "Dance",
        ["Jazz"],
        "musicbrainz_prioritized",
    )

    entry = read_auto(tmp_path)["Ariana Grande"]
    assert "Trap" in entry["secondary"]
    assert "Jazz" in entry["secondary"]
    assert entry["discogs_secondary"] == ["Trap"]


def test_override_secondary_stays_authoritative_over_history():
    entry = {
        "manual_genre_override": {"primary": "R&B", "secondary": ["Hip Hop"]},
        "discogs_secondary": ["Dance"],
    }

    primary, secondary, _ = _apply_manual_genre_controls(
        entry, "Dance", ["Jazz"], "LEARNED"
    )

    assert primary == "R&B"
    assert secondary == ["Hip Hop"]


def test_history_is_merged_without_override_and_without_duplicates():
    entry = {"discogs_secondary": ["Trap", "jazz", "Dance"]}

    primary, secondary, _ = _apply_manual_genre_controls(
        entry, "Dance", ["Jazz"], "LEARNED"
    )

    assert primary == "Dance"
    assert secondary == ["Jazz", "Trap"]


def test_entries_without_discogs_history_behave_as_before():
    primary, secondary, confidence = _apply_manual_genre_controls(
        None, "Dance", ["Jazz"], "LEARNED"
    )

    assert (primary, secondary, confidence) == ("Dance", ["Jazz"], "LEARNED")


# ── Verdrahtung im Processor ──────────────────────────────────────────────


def test_processor_cache_hit_applies_discogs_genres_for_main_artist():
    import asyncio

    from services.metadata import enhanced_metadata_processor as module

    cache_result = SimpleNamespace(artist="Peter Fox", title="Zukunft Pink")
    proc = object.__new__(module.EnhancedMetadataProcessor)
    proc.logger = Mock()
    proc.config = SimpleNamespace(DOWNLOAD_DIR=None)
    proc.artist_normalizer = SimpleNamespace(library_artists=set())
    proc.processing_stats = SimpleNamespace(total_processed=0, cache_hits=0, cache_misses=0)
    proc.cache_handler = Mock()
    proc.cache_handler.check.return_value = cache_result
    main_entry = {"status": "confirmed", "credit_role": "main"}
    proc.discogs_artist_id_resolver = SimpleNamespace(
        resolve=Mock(return_value=main_entry)
    )
    proc.discogs_genre_updater = Mock()

    original = module.cleanup_single_download_artifact
    module.cleanup_single_download_artifact = lambda *a, **k: None
    try:
        asyncio.run(
            proc.process_single_track(
                track_metadata={"id": "x", "title": "Peter Fox - Zukunft Pink"},
                filename_fixer=None,
            )
        )
    finally:
        module.cleanup_single_download_artifact = original

    proc.discogs_genre_updater.apply.assert_called_once_with("Peter Fox", main_entry)
