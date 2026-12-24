# -*- coding: utf-8 -*-
"""Genre-Filter: Kategorien aus den Kommentar-Überschriften lesen und beim Schreiben erhalten."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from services import mapping_admin as ma

_TEXT = """---
# Kopfkommentar

IGNORE_SECONDARY:
  # ============================================================
  # 1. LÄNDER (keine Genres)
  # ============================================================
  - usa
  - germany

  # ============================================================
  # 2. STIMMUNGEN
  # ============================================================
  # Zwischennotiz
  - chill
"""
_LAND, _MOOD = "LÄNDER (keine Genres)", "STIMMUNGEN"


def _seed(tmp_path: Path, text: str = _TEXT) -> Path:
    mdir = tmp_path / "mapping"
    mdir.mkdir()
    (mdir / "genre_filters.yaml").write_text(text, encoding="utf-8")
    return mdir


def _file(mdir: Path) -> str:
    return (mdir / "genre_filters.yaml").read_text(encoding="utf-8")


def _apply(mdir, values, categories=None):
    etag = ma.get_genre_filter_state(mdir)[1]
    return ma.apply_genre_filter_update(values, mdir, expected_etag=etag, value_categories=categories)


def test_categories_come_from_comment_headings(tmp_path):
    info = ma.get_genre_filter_categories(_seed(tmp_path))
    assert info.categories == [_LAND, _MOOD]
    assert info.value_categories == [_LAND, _LAND, _MOOD]


def test_file_without_headings_has_no_categories(tmp_path):
    mdir = _seed(tmp_path, "IGNORE_SECONDARY:\n- rock\n")
    info = ma.get_genre_filter_categories(mdir)
    assert info.categories == [] and info.value_categories == [None]


def test_save_keeps_comments_and_places_new_value_in_category(tmp_path):
    mdir = _seed(tmp_path)
    plan, result = _apply(mdir, ["usa", "germany", "chill", "france"], {"france": _LAND})

    text = _file(mdir)
    for comment in ("# Kopfkommentar", "# 1. LÄNDER (keine Genres)", "# 2. STIMMUNGEN", "# Zwischennotiz"):
        assert comment in text
    assert result.values == ["usa", "germany", "france", "chill"]
    assert yaml.safe_load(text)["IGNORE_SECONDARY"] == result.values
    assert plan.comments_preserved is True
    assert result.new_etag == ma.get_genre_filter_state(mdir)[1]


def test_remove_and_move_keep_emptied_category(tmp_path):
    mdir = _seed(tmp_path)
    plan, _ = _apply(mdir, ["usa", "chill"], {"chill": _LAND})

    assert plan.removed == ["germany"]
    assert plan.moved == [f"chill: {_MOOD} → {_LAND}"]
    info = ma.get_genre_filter_categories(mdir)
    assert info.categories == [_LAND, _MOOD]
    assert info.value_categories == [_LAND, _LAND]


def test_move_alone_is_an_update_and_changes_etag(tmp_path):
    mdir = _seed(tmp_path)
    before = ma.get_genre_filter_state(mdir)[1]
    # "germany" ist letzter Wert der ersten Kategorie: die Reihenfolge bleibt gleich.
    plan, result = _apply(mdir, ["usa", "germany", "chill"], {"germany": _MOOD})

    assert plan.change == "update" and result.written
    assert result.new_etag != before


def test_value_without_category_goes_before_first_heading(tmp_path):
    mdir = _seed(tmp_path)
    _, result = _apply(mdir, ["usa", "germany", "chill", "xyz"])

    assert result.values == ["xyz", "usa", "germany", "chill"]
    assert ma.get_genre_filter_categories(mdir).value_categories[0] is None


def test_unchanged_writes_nothing(tmp_path):
    mdir = _seed(tmp_path)
    plan, result = _apply(mdir, ["usa", "germany", "chill"])

    assert plan.change == "unchanged" and not result.written
    assert _file(mdir) == _TEXT


def test_quoted_and_special_values_survive(tmp_path):
    mdir = _seed(tmp_path)
    values = ["usa", "germany", "chill", "yes", "a: b", "# kein kommentar"]
    _apply(mdir, values, {v: _MOOD for v in values[3:]})

    assert yaml.safe_load(_file(mdir))["IGNORE_SECONDARY"] == values


@pytest.mark.parametrize("categories", [{"usa": "Gibt es nicht"}, ["usa"], {"usa": 3}])
def test_invalid_category_assignment_is_rejected(tmp_path, categories):
    mdir = _seed(tmp_path)
    with pytest.raises(ma.MappingInvalidInputError):
        ma.plan_genre_filter_update(["usa"], mdir, value_categories=categories)
    assert _file(mdir) == _TEXT


def test_hierarchy_genres_are_reported_with_parent(tmp_path):
    mdir = _seed(tmp_path)
    (mdir / "genre_hierarchy.yaml").write_text(
        "GENRE_HIERARCHY:\n  R&B: null\n  Soul: R&B\n", encoding="utf-8")
    assert ma.get_genre_filter_categories(mdir).hierarchy_genres == {"r&b": None, "soul": "R&B"}


def test_real_file_round_trips_without_losing_comments(tmp_path):
    source = (Path(__file__).parent.parent / "mapping" / "genre_filters.yaml").read_text(encoding="utf-8")
    mdir = _seed(tmp_path, source)
    values = ma.get_genre_filter_state(mdir)[0]
    info = ma.get_genre_filter_categories(mdir)
    assert len(info.categories) == 10 and None not in info.value_categories

    _apply(mdir, values + ["ganz neuer testwert"], {"ganz neuer testwert": info.categories[0]})
    comments = [line.strip() for line in source.splitlines() if line.strip().startswith("#")]
    written = [line.strip() for line in _file(mdir).splitlines() if line.strip().startswith("#")]
    assert written == comments
    assert len(ma.get_genre_filter_state(mdir)[0]) == len(values) + 1
