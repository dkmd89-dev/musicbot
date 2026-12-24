# -*- coding: utf-8 -*-
"""Sammelübernahme von Alias-Hinweisen: eine Sicherung, ein Schreibvorgang, alles oder nichts."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from services import artist_genre_bulk as bulk
from services.library_repair.genre import (
    GenreDomainError,
    GenreMappingConflictError,
    list_genre_mappings,
)

_ENTRIES = {
    "a": {"primary": "Pop", "secondary": ["pop-rock", "Deutschpop", "Indie"], "description": "Text A"},
    "b": {"primary": "Hip Hop", "secondary": ["Rap", "Trap"], "description": "Text B"},
    "c": {"primary": "Pop", "secondary": ["Indie"], "description": "Text C"},
}


@pytest.fixture
def mapping(tmp_path) -> Path:
    path = tmp_path / "mapping"
    path.mkdir()
    dump = lambda name, data: (path / name).write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    dump("artist_genre.yaml", {"ARTIST_GENRE_MAP": _ENTRIES})
    dump("genre_hierarchy.yaml", {"GENRE_HIERARCHY": {"Pop": None, "Pop Rock": "Pop", "Deutscher Pop": "Pop", "Indie": None,
                                                     "Hip Hop": None, "Trap": "Hip Hop"}})
    dump("genre_aliases.yaml", {"GENRE_ALIASES": {"pop-rock": "Pop Rock", "deutschpop": "Deutscher Pop", "rap": "Hip Hop"}})
    return path


def _etags(mapping):
    return {entry.key: etag for entry, etag in list_genre_mappings(mapping)}


def _item(mapping, artist, *values, etag=None, role="secondary"):
    return {"artist": artist, "etag": etag or _etags(mapping)[artist], "replace": [{"role": role, "value": v} for v in values]}


def _file(mapping):
    return yaml.safe_load((mapping / "artist_genre.yaml").read_text(encoding="utf-8"))["ARTIST_GENRE_MAP"]


def test_preview_replaces_and_drops_names_equal_to_primary_without_writing(mapping):
    plan = bulk.plan_alias_replacements([_item(mapping, "a", "pop-rock", "Deutschpop"), _item(mapping, "b", "Rap")], mapping)

    assert [(c.artist, c.after_secondary) for c in plan.changes] == [
        ("a", ["Pop Rock", "Deutscher Pop", "Indie"]), ("b", ["Trap"])]
    assert (plan.replacements, plan.removed_duplicates) == (3, 1)
    assert _file(mapping) == _ENTRIES


def test_apply_writes_once_with_one_backup_and_keeps_descriptions(mapping, tmp_path):
    backups = tmp_path / "backups"
    plan = bulk.apply_alias_replacements(
        [_item(mapping, "a", "Deutschpop"), _item(mapping, "b", "Rap")], mapping, backup_dir=backups)

    written = _file(mapping)
    assert written["a"] == {"primary": "Pop", "secondary": ["pop-rock", "Deutscher Pop", "Indie"], "description": "Text A"}
    assert written["b"]["secondary"] == ["Trap"] and written["c"] == _ENTRIES["c"]
    assert list(written) == ["a", "b", "c"] and len(plan.changes) == 2
    assert len(list(backups.rglob("*.yaml"))) == 1


@pytest.mark.parametrize("case", ["etag", "hint"])
def test_one_stale_item_writes_nothing(mapping, tmp_path, case):
    stale = _item(mapping, "b", "Rap", etag="alt") if case == "etag" else _item(mapping, "c", "Rap")
    with pytest.raises(GenreMappingConflictError):
        bulk.apply_alias_replacements([_item(mapping, "a", "Deutschpop"), stale], mapping, backup_dir=tmp_path / "backups")

    assert _file(mapping) == _ENTRIES and not (tmp_path / "backups").exists()


def test_change_between_plan_and_write_is_a_conflict(mapping, tmp_path, monkeypatch):
    real = bulk.plan_alias_replacements

    def plan_then_change(items, mapping_dir):
        plan = real(items, mapping_dir)
        data = yaml.safe_load((mapping / "artist_genre.yaml").read_text(encoding="utf-8"))
        data["ARTIST_GENRE_MAP"]["a"]["description"] = "vom Bot geändert"
        (mapping / "artist_genre.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        return plan

    monkeypatch.setattr(bulk, "plan_alias_replacements", plan_then_change)
    with pytest.raises(GenreMappingConflictError):
        bulk.apply_alias_replacements([_item(mapping, "a", "Deutschpop")], mapping, backup_dir=tmp_path / "backups")
    assert _file(mapping)["a"]["secondary"] == _ENTRIES["a"]["secondary"]


def test_backup_failure_writes_nothing(mapping, tmp_path):
    blocked = tmp_path / "blocked"
    blocked.write_text("Datei statt Ordner", encoding="utf-8")
    with pytest.raises(GenreDomainError):
        bulk.apply_alias_replacements([_item(mapping, "a", "Deutschpop")], mapping, backup_dir=blocked)
    assert _file(mapping) == _ENTRIES


@pytest.mark.parametrize("items", [[], "x", [{"artist": "a"}], [{"artist": "a", "etag": "e", "replace": []}]])
def test_malformed_requests_are_rejected(mapping, items):
    with pytest.raises(GenreDomainError):
        bulk.plan_alias_replacements(items, mapping)


def test_same_artist_twice_is_rejected(mapping):
    with pytest.raises(GenreDomainError):
        bulk.plan_alias_replacements([_item(mapping, "a", "Deutschpop"), _item(mapping, "a", "pop-rock")], mapping)
