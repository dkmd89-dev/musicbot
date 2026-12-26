# -*- coding: utf-8 -*-
"""Entscheidungsdialog der Genre-Analyse: Empfehlung und Fallback aus der echten Analyse."""
from __future__ import annotations

import pytest

from services.decision_contract import DecisionConflictError, DecisionReasonError
from services.genre_analysis import get_report, record_decision
from tests.genre_analysis_fixtures import ALIASES, HIERARCHY, write_mappings, write_navidrome_db

_CONTEMPORARY = {**HIERARCHY, "Contemporary R&B": "Pop"}


def _setup(tmp_path, tracks, **overrides):
    return write_mappings(tmp_path / "mapping", **overrides), write_navidrome_db(tmp_path / "navidrome.db", tracks)


def _dialogs(mapping, db):
    return {row.genre: row.decision_dialog for row in get_report(mapping, str(db)).rows}


def test_no_rule_and_little_data_is_a_marked_fallback(tmp_path):
    dialog = _dialogs(*_setup(tmp_path, [(["Garage"], "CARY", "a")] * 3))["Garage"]
    assert (dialog.recommended_option_id, dialog.confidence, dialog.is_fallback) == ("defer", "fallback", True)
    assert "3 Track(s) bei 1 Artist(s)" in dialog.reason and "Hierarchie: kein Eintrag" in dialog.rule_trace
    assert {o.id: (o.kind, o.requires_reason) for o in dialog.options} == {
        "defer": ("noop", False), "keep": ("noop", False), "ignore": ("ignore", True)}


def test_similar_names_are_offered_but_not_recommended(tmp_path):
    mapping, db = _setup(tmp_path, [(["Contemporary"], "Ellice", "a")], hierarchy=_CONTEMPORARY,
                         artists={"ellice": {"primary": "Pop", "secondary": ["Contemporary"]}})
    dialog = _dialogs(mapping, db)["Contemporary"]
    option = dialog.option("alias:Contemporary R&B")
    assert dialog.recommended_option_id == "defer" and dialog.is_fallback and "nicht belegt" in dialog.reason
    assert option.kind == "mutate_genre" and option.run["target"] == "Contemporary R&B"
    # Direkte Artist-Zuordnungen wendet der Bot wörtlich an; das darf die Wirkung nicht verschweigen.
    assert "ellice" in option.effect


def test_a_filtered_tag_is_ignored_unless_something_assigns_it(tmp_path):
    tracks = [(["Contemporary"], "Ellice", "a")]
    dialog = _dialogs(*_setup(tmp_path / "frei", tracks, filters=["contemporary"]))["Contemporary"]
    assert (dialog.recommended_option_id, dialog.confidence) == ("ignore", "rule") and "Genre-Filter" in dialog.reason
    assert dialog.option("ignore").requires_reason
    dialog = _dialogs(*_setup(tmp_path / "zugeordnet", tracks, filters=["contemporary"],
                              artists={"ellice": {"primary": "Pop", "secondary": ["Contemporary"]}}))["Contemporary"]
    assert (dialog.recommended_option_id, dialog.confidence) == ("defer", "heuristic") and "ellice" in dialog.reason


def test_a_rule_hit_recommends_the_alias(tmp_path):
    dialog = _dialogs(*_setup(tmp_path, [(["Indie Poprock"], "A", "a")], aliases={**ALIASES, "poprock": "Pop"}))["Indie Poprock"]
    assert dialog.recommended_option_id == "alias" and not dialog.is_fallback and dialog.confidence in ("rule", "heuristic")
    assert dialog.option("alias").label == "Als Alias zuordnen" and dialog.option("alias").diff.after.startswith("Indie Poprock → ")


def test_unused_genres_are_deferred_and_removal_needs_a_reason(tmp_path):
    dialogs = _dialogs(*_setup(tmp_path, [(["Pop"], "A", "a")]))
    removable = [d for d in dialogs.values() if d and d.option("remove")]
    assert removable
    for dialog in removable:
        remove = dialog.option("remove")
        assert dialog.recommended_option_id == "defer" and dialog.is_fallback
        assert remove.destructive and remove.requires_reason and remove.label == "Aus der Hierarchie löschen"


def test_every_open_row_and_only_those_have_a_dialog(tmp_path):
    mapping, db = _setup(tmp_path, [(["Garage"], "A", "a"), (["Pop"], "B", "b")])
    rows = get_report(mapping, str(db)).rows
    assert any(row.open for row in rows) and all((row.decision_dialog is not None) == row.open for row in rows)


@pytest.mark.parametrize("reason,note,etag,error", [
    ("ignored", "", None, DecisionReasonError), ("deferred", "", "0" * 64, DecisionConflictError)])
def test_the_service_enforces_reason_and_etag(tmp_path, reason, note, etag, error):
    mapping, db = _setup(tmp_path, [(["Garage"], "A", "a")])
    whitelist = tmp_path / "whitelist.json"
    with pytest.raises(error):
        record_decision(mapping, str(db), whitelist_path=whitelist, check="genre_analysis_unmapped", key="garage", reason=reason, note=note, etag=etag)
    assert not whitelist.exists()
