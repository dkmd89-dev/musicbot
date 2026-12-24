# -*- coding: utf-8 -*-
"""Einzelnen Genre-Alias entfernen: Vorschau der Wirkung und abgesichertes Schreiben."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from services import mapping_admin
from services.genre_alias_removal import (
    AliasDependencyError,
    preview_alias_removal,
    remove_alias,
)
from tests.genre_analysis_fixtures import write_mappings, write_navidrome_db


@pytest.fixture
def mapping_dir(tmp_path):
    return write_mappings(tmp_path / "mapping", artists={"X": {"primary": "Pop", "secondary": ["german pop"]}})


@pytest.fixture
def db(tmp_path):
    return str(write_navidrome_db(tmp_path / "n.db", [(["German Pop"], "A", "al1"), (["Deutschpop"], "B", "al2")]))


def _aliases(mapping_dir: Path) -> dict:
    return yaml.safe_load((mapping_dir / "genre_aliases.yaml").read_text(encoding="utf-8"))["GENRE_ALIASES"]


# Wohin die Schreibweise nach dem Entfernen aufloest (die vier moeglichen Faelle).
@pytest.mark.parametrize("key,outcome,after", [
    ("german pop", "other_genre", "Pop"),        # Teilwort-Alias "pop" uebernimmt
    ("deutschpop", "unresolved", "Deutschpop"),  # nichts passt mehr
    ("techno", "same", "Techno"),                # Title Case ergibt dasselbe
    ("hip hop", "same", "Hip Hop"),
])
def test_preview_shows_the_future_target(mapping_dir, db, key, outcome, after):
    impact = preview_alias_removal(mapping_dir, key, db)
    assert (impact.outcome, impact.after) == (outcome, after)


def test_preview_lists_tracks_references_and_filter_overlap(mapping_dir, db):
    impact = preview_alias_removal(mapping_dir, "German Pop", db)
    assert (impact.key, impact.canonical, impact.tracks) == ("german pop", "Deutscher Pop", 1)
    assert impact.manual_artists == ["X"] and impact.requires_acknowledgement
    assert preview_alias_removal(mapping_dir, "pop", db).filtered


def test_preview_without_database_demands_confirmation(mapping_dir):
    impact = preview_alias_removal(mapping_dir, "techno", "")
    assert impact.tracks is None and impact.requires_acknowledgement


def test_remove_deletes_only_the_selected_alias(mapping_dir, db, tmp_path):
    before = _aliases(mapping_dir)
    etag = preview_alias_removal(mapping_dir, "rap music", db).etag
    result = remove_alias(mapping_dir, "Rap Music", db, expected_etag=etag,
                          backup_dir=tmp_path / "bk", acknowledged=True)
    assert result.removed == ["rap music"] and result.new_etag != etag
    after = _aliases(mapping_dir)
    del before["rap music"]
    assert after == before and list(after) == list(before)
    assert after["hip hop"] == "Hip Hop"                       # Ziel bleibt in seiner Schreibweise
    assert len(list((tmp_path / "bk" / "genre-aliases").iterdir())) == 1


def test_sharp_s_and_double_s_are_different_aliases(mapping_dir, db):
    etag = preview_alias_removal(mapping_dir, "deutscher straßenrap", db).etag
    remove_alias(mapping_dir, "deutscher straßenrap", db, expected_etag=etag, acknowledged=True)
    assert "deutscher strassenrap" in _aliases(mapping_dir)
    assert "deutscher straßenrap" not in _aliases(mapping_dir)


def test_dependencies_block_until_acknowledged(mapping_dir, db):
    etag = preview_alias_removal(mapping_dir, "german pop", db).etag
    with pytest.raises(AliasDependencyError):
        remove_alias(mapping_dir, "german pop", db, expected_etag=etag)
    assert "german pop" in _aliases(mapping_dir)
    remove_alias(mapping_dir, "german pop", db, expected_etag=etag, acknowledged=True)
    assert "german pop" not in _aliases(mapping_dir)


def test_stale_etag_and_unknown_alias_write_nothing(mapping_dir, db):
    original = (mapping_dir / "genre_aliases.yaml").read_bytes()
    with pytest.raises(mapping_admin.MappingConflictError):
        remove_alias(mapping_dir, "techno", db, expected_etag="veraltet", acknowledged=True)
    with pytest.raises(mapping_admin.MappingEntryNotFoundError):
        preview_alias_removal(mapping_dir, "gibt es nicht", db)
    with pytest.raises(mapping_admin.MappingInvalidInputError):
        preview_alias_removal(mapping_dir, "  ", db)
    assert (mapping_dir / "genre_aliases.yaml").read_bytes() == original


def test_backup_failure_aborts_the_write(mapping_dir, db, tmp_path):
    blocked = tmp_path / "datei"
    blocked.write_text("kein Verzeichnis", encoding="utf-8")
    etag = preview_alias_removal(mapping_dir, "techno", db).etag
    original = (mapping_dir / "genre_aliases.yaml").read_bytes()
    with pytest.raises(mapping_admin.MappingBackupError):
        remove_alias(mapping_dir, "techno", db, expected_etag=etag, backup_dir=blocked, acknowledged=True)
    assert (mapping_dir / "genre_aliases.yaml").read_bytes() == original


def test_write_error_leaves_the_file_intact(mapping_dir, db, monkeypatch):
    etag = preview_alias_removal(mapping_dir, "techno", db).etag
    original = (mapping_dir / "genre_aliases.yaml").read_bytes()

    def fail(*_args, **_kwargs):
        raise OSError("Platte voll")

    monkeypatch.setattr(mapping_admin, "_atomic_write_text", fail)
    with pytest.raises(mapping_admin.MappingUnavailableError):
        remove_alias(mapping_dir, "techno", db, expected_etag=etag, acknowledged=True)
    assert (mapping_dir / "genre_aliases.yaml").read_bytes() == original


def test_auto_learn_data_is_not_touched(mapping_dir, db):
    learned = (mapping_dir / "auto_learned_genre.json").read_bytes()
    etag = preview_alias_removal(mapping_dir, "techno", db).etag
    remove_alias(mapping_dir, "techno", db, expected_etag=etag, acknowledged=True)
    assert (mapping_dir / "auto_learned_genre.json").read_bytes() == learned
