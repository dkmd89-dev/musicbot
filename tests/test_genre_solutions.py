# -*- coding: utf-8 -*-
"""Anleitung der Genre-Analyse: Ursache, heutiges Verhalten und Lösungen je Befund."""
from __future__ import annotations

import pytest
import yaml

from services.genre_analysis import analyze_genres
from services.metadata.genre_processor import GenreProcessor
from tests.genre_analysis_fixtures import ALIASES, HIERARCHY, write_mappings, write_navidrome_db
from utils.navidrome_db import read_genre_usage

GERMAN = {
    "hierarchy": {**HIERARCHY, "Deutsch Pop": "Pop"},
    "aliases": {**ALIASES, "deutsch pop": "Deutscher Pop"},
    "artists": {"lilith": {"primary": "Deutsch Pop"}, **{f"a{i}": {"primary": "Deutscher Pop"} for i in range(5)}},
}
TRACKS = [(["Deutsch Pop"], "LILITH", f"al{i}") for i in range(3)] + [(["Deutscher Pop"], "Z", "al9")]


def _rows(tmp_path, tracks=TRACKS, **mappings):
    mapping_dir = write_mappings(tmp_path / "mapping", **mappings)
    db = tmp_path / "n.db"
    db.unlink(missing_ok=True)
    write_navidrome_db(db, tracks)
    return {row.genre: row for row in analyze_genres(mapping_dir, read_genre_usage(db))}


def _solutions(row):
    return {s.id: s for s in row.guidance.solutions}


def _after(solution):
    return {c.rule: c.after for c in solution.changes if c.before != c.after}


def test_runtime_conflict_names_cause_exception_and_both_ways_out(tmp_path):
    guidance = _rows(tmp_path, **GERMAN)["Deutsch Pop"].guidance
    assert "Zwei Regeln" in guidance.title and "„Deutscher Pop“" in guidance.summary and "unter „Pop“" in guidance.summary
    assert "gewinnt der Alias" in guidance.today[0]
    assert "lilith" in guidance.today[1] and "unverändert übernommen" in guidance.today[1]
    merge, separate = guidance.solutions
    assert (merge.id, separate.id) == ("merge", "separate") and merge.target == "Deutscher Pop"
    assert len(merge.steps) == 2 and "lilith" in merge.steps[0] and "Hierarchie" in merge.steps[1]
    assert _after(merge) == {"hierarchy": "nicht enthalten", "artists": "lilith → Deutscher Pop"}
    assert _after(separate) == {"alias": "kein Alias"} and "3 Tracks behalten" in merge.effect
    assert merge.destructive and separate.destructive and merge.blocked is None


@pytest.mark.parametrize("artists,expected", [(GERMAN["artists"], "merge"), ({}, "separate")])
def test_the_more_used_genre_is_recommended(tmp_path, artists, expected):
    row = _rows(tmp_path, **{**GERMAN, "artists": artists})["Deutsch Pop"]
    assert [s.id for s in row.guidance.solutions if s.recommended] == [expected]


def test_the_claim_about_manual_assignments_matches_the_runtime():
    from types import SimpleNamespace
    mapping = SimpleNamespace(primary="Deutsch Pop", secondary=["Grime"])
    result = GenreProcessor._mapping_to_result(None, mapping)
    assert (result.primary, result.secondary) == ("Deutsch Pop", ["Grime"])


@pytest.mark.parametrize("change,reason", [
    ({"hierarchy": {**GERMAN["hierarchy"], "Kinder": "Deutsch Pop"}}, "Untergenres: Kinder"),
    ({"aliases": {**GERMAN["aliases"], "dt pop": "Deutsch Pop"}}, "dt pop"),
    ({"hierarchy": {k: v for k, v in GERMAN["hierarchy"].items() if k != "Deutscher Pop"}}, "nicht in der Hierarchie"),
], ids=["Untergenre", "anderer Alias", "Ziel fehlt"])
def test_merge_is_blocked_when_other_rules_would_break(tmp_path, change, reason):
    merge = _solutions(_rows(tmp_path, **{**GERMAN, **change})["Deutsch Pop"])["merge"]
    assert reason in merge.blocked and not merge.recommended


def test_learned_and_channel_assignments_are_named_as_untouched(tmp_path):
    row = _rows(tmp_path, **GERMAN, learned={"L": {"primary": "Deutsch Pop", "confidence": "LEARNED"}},
                channels={"kanal": {"primary": "Deutsch Pop"}})["Deutsch Pop"]
    assert [("L" in n, "kanal" in n) for n in _solutions(row)["merge"].notes] == [(True, False), (False, True)]


def test_filter_conflict_offers_use_or_filter_out(tmp_path):
    rows = _rows(tmp_path, [(["Chillwave"], "A", "al1")], filters=["chillwave", "synthpop", "indie pop"])
    used, unused = _solutions(rows["Chillwave"]), _solutions(rows["Synthpop"])
    assert list(used) == ["unfilter", "unlist"] and used["unfilter"].recommended and not used["unlist"].recommended
    assert "Ohne Zuordnung" in used["unlist"].notes[0]
    assert not any(s.recommended for s in unused.values()) and not unused["unlist"].notes
    # Beide Ursachen: Zuerst wird der Alias geklärt, der Filter bleibt als eigener Punkt.
    both = _solutions(rows["Indie Pop"])
    assert list(both) == ["merge", "separate"] and "Filter-Konflikt" in both["separate"].notes[0]


def test_proposals_carry_the_same_target_as_the_recommendation(tmp_path):
    rows = _rows(tmp_path, [(["Hip-Hop"], "A", "1"), (["Melodic Techno"], "B", "2"), (["Indie Poprock"], "C", "3"), (["Alternative"], "D", "4")])
    for genre, wanted in (("Hip-Hop", "alias"), ("Indie Poprock", "alias"), ("Melodic Techno", "subgenre"), ("Chillwave", "remove")):
        [solution] = rows[genre].guidance.solutions
        assert solution.id == wanted == rows[genre].recommendation.action
        assert solution.target == rows[genre].recommendation.target and solution.destructive == (wanted == "remove")
    assert "schon jetzt" in rows["Indie Poprock"].guidance.today[0]
    assert rows["Alternative"].guidance.solutions == [] and "keine Regel" in rows["Alternative"].guidance.title


def test_settled_rows_have_no_solutions_but_name_exceptions(tmp_path):
    rows = _rows(tmp_path, [(["Deutschpop"], "A", "1"), (["Pop"], "B", "2")], artists={"kk": {"primary": "Pop", "secondary": ["Deutschpop"]}})
    for name in ("Deutschpop", "Pop", "Orchester"):
        assert rows[name].guidance.title == "Nichts zu tun" and not rows[name].guidance.solutions
    assert "kk" in rows["Deutschpop"].guidance.today[1]


# Jede angebotene Regeländerung, wörtlich ausgeführt, muss den Befund wirklich lösen.
@pytest.mark.parametrize("genre,solution", [("Deutsch Pop", "merge"), ("Deutsch Pop", "separate"), ("Chillwave", "unfilter")])
def test_applying_a_solution_closes_the_finding(tmp_path, genre, solution):
    tracks = [*TRACKS, (["Chillwave"], "A", "c")]
    before = _rows(tmp_path, tracks, **GERMAN, filters=["chillwave"])
    assert before[genre].open
    changed = yaml.safe_load(yaml.safe_dump({**GERMAN, "filters": ["chillwave"]}))
    if solution == "merge":
        del changed["hierarchy"]["Deutsch Pop"]
        changed["artists"]["lilith"]["primary"] = "Deutscher Pop"
    elif solution == "separate":
        del changed["aliases"]["deutsch pop"]
    else:
        changed["filters"] = ["rock"]
    after = _rows(tmp_path, tracks, **changed)[genre]
    assert not after.open
    assert after.normalized == ("Deutscher Pop" if solution == "merge" else genre)


def test_every_open_finding_names_its_task(tmp_path):
    rows = _rows(tmp_path, **GERMAN)
    assert rows["Deutsch Pop"].guidance.todo == "Entscheiden: „Deutscher Pop“ oder „Deutsch Pop“?"
    assert all((row.guidance.todo == "Nichts zu tun") is not row.open for row in rows.values())
