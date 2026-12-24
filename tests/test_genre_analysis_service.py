# -*- coding: utf-8 -*-
"""Genre-Analyse: Navidrome-Tags gegen die Mapping-Dateien, ausschliesslich lesend."""
from __future__ import annotations

import hashlib
import json

import pytest

from services.genre_analysis import analyze_genres, get_report
from tests.genre_analysis_fixtures import ALIASES, HIERARCHY, write_mappings, write_navidrome_db
from utils.navidrome_db import NavidromeDbUnavailable, read_genre_usage

TRACKS = [
    (["Indie Pop", "Pop"], "A", "al1"),
    (["Deutschpop"], "B", "al2"),
    (["Melodic Techno"], "C", "al3"),
    (["Hip-Hop"], "D", "al4"),
    (["Indie Poprock"], "E", "al5"),
    (["Alternative"], "F", "al6"),
    (["Entfernt"], "G", "al7", 1),
]


@pytest.fixture
def paths(tmp_path):
    return write_mappings(tmp_path / "mapping"), write_navidrome_db(tmp_path / "navidrome.db", TRACKS)


def _rows(mapping_dir, db_path, **kwargs):
    return {row.genre: row for row in analyze_genres(mapping_dir, read_genre_usage(db_path), **kwargs)}


def test_usage_counts_tracks_albums_artists_and_skips_missing_files(paths):
    usage = {u.name: u for u in read_genre_usage(paths[1])}
    assert (usage["Pop"].tracks, usage["Pop"].albums, usage["Pop"].artists) == (1, 1, 1)
    assert usage["Indie Pop"].primary_tracks == 1 and usage["Pop"].primary_tracks == 0
    assert usage["Pop"].sample_tracks == ("A – Titel 0",)
    assert "Entfernt" not in usage


def test_database_is_opened_read_only(paths):
    before = hashlib.sha256(paths[1].read_bytes()).hexdigest()
    read_genre_usage(paths[1])
    assert hashlib.sha256(paths[1].read_bytes()).hexdigest() == before


@pytest.mark.parametrize("name", ["", "fehlt.db", "kaputt.db"])
def test_unreadable_database_is_reported_as_unavailable(tmp_path, name):
    (tmp_path / "kaputt.db").write_text("keine Datenbank", encoding="utf-8")
    with pytest.raises(NavidromeDbUnavailable):
        read_genre_usage(tmp_path / name if name else "")


def test_status_and_recommendation_per_genre(paths):
    rows = _rows(*paths)
    assert (rows["Pop"].status, rows["Pop"].recommendation.action) == ("MAPPED", "none")
    stale = rows["Deutschpop"]
    assert (stale.status, stale.flags, stale.recommendation.action) == ("MAPPED", ["STALE_TAG"], "tags_stale")
    assert stale.recommendation.confidence == 1.0
    sub = rows["Melodic Techno"]
    assert (sub.status, sub.recommendation.action, sub.recommendation.target) == ("POSSIBLE_SUBGENRE", "subgenre", "Techno")
    dup = rows["Hip-Hop"]
    assert (dup.status, dup.recommendation.action, dup.recommendation.target) == ("POSSIBLE_DUPLICATE", "alias", "Hip Hop")
    alias = rows["Indie Poprock"]
    assert (alias.status, alias.recommendation.target, alias.recommendation.confidence) == ("POSSIBLE_ALIAS", "Pop Rock", 0.5)
    unknown = rows["Alternative"]
    assert (unknown.status, unknown.recommendation.action, unknown.recommendation.confidence) == ("UNMAPPED", "manual_review", 0.0)


def test_runtime_rewrite_of_a_deeper_genre_is_a_conflict_without_alias_proposal(paths):
    row = _rows(*paths)["Indie Pop"]
    assert row.status == "CONFLICT"
    assert row.recommendation.action == "manual_review"
    assert any("Indie" in reason for reason in row.recommendation.reasons)


def test_conflict_kinds_name_every_cause_and_only_for_conflicts(tmp_path, paths):
    rows = _rows(*paths)
    assert rows["Indie Pop"].conflict_kinds == ["runtime"]
    assert all(bool(row.conflict_kinds) == (row.status == "CONFLICT") for row in rows.values())
    # Ein Untergenre im Filter ist ein eigener Widerspruch; beide können zugleich bestehen.
    mapping_dir = write_mappings(tmp_path / "filter", filters=["techno", "indie pop"])
    rows = {row.genre: row for row in analyze_genres(mapping_dir, [])}
    assert rows["Techno"].conflict_kinds == ["filter"]
    assert rows["Indie Pop"].conflict_kinds == ["runtime", "filter"]
    assert len(rows["Indie Pop"].recommendation.reasons) == 2


def test_unused_leaf_may_be_removed_but_referenced_or_root_genres_are_kept(tmp_path):
    mapping_dir = write_mappings(tmp_path / "mapping")
    rows = {row.genre: row for row in analyze_genres(mapping_dir, [])}
    assert (rows["Chillwave"].status, rows["Chillwave"].recommendation.action) == ("UNUSED", "remove")
    assert rows["Techno"].recommendation.action == "keep"      # Alias-Ziel
    assert rows["Orchester"].recommendation.action == "keep"   # Wurzel
    assert rows["Pop"].recommendation.action == "keep"         # hat Untergenres


def test_every_row_carries_reason_sources_and_bounded_confidence(paths):
    for row in _rows(*paths).values():
        rec = row.recommendation
        assert 0.0 <= rec.confidence <= 1.0
        assert rec.reasons and rec.sources and rec.confidence_reason


def test_contradicting_sources_lower_the_confidence(tmp_path):
    mapping_dir = write_mappings(tmp_path / "mapping", artists={"X": {"primary": "Hip-Hop"}})
    db = write_navidrome_db(tmp_path / "n.db", TRACKS)
    assert _rows(mapping_dir, db)["Hip-Hop"].recommendation.confidence == pytest.approx(0.65)


def test_manual_and_learned_references_stay_separate(tmp_path):
    mapping_dir = write_mappings(
        tmp_path / "mapping", artists={"M": {"primary": "Pop"}},
        learned={"L": {"primary": "Pop", "confidence": "LEARNED"}})
    row = {r.genre: r for r in analyze_genres(mapping_dir, [])}["Pop"]
    assert (row.manual_artists, row.learned_artists) == (["M"], ["L"])


def test_confirmed_exceptions_are_not_reported_again(tmp_path, paths):
    consistency = tmp_path / "consistency_whitelist.json"
    consistency.write_text(json.dumps({"confirmed": [
        {"check": "genre_analysis_unmapped", "key": "alternative", "reason": "ignored"}]}), encoding="utf-8")
    cli = tmp_path / "cli.json"
    cli.write_text(json.dumps({"confirmed": [
        {"check": "routing_hierarchy_conflict", "key": "alias:indie pop"}]}), encoding="utf-8")
    rows = _rows(*paths, whitelist_path=consistency, cli_whitelist_path=cli)
    assert rows["Alternative"].decision == "ignored" and not rows["Alternative"].open
    assert rows["Indie Pop"].decision == "confirmed" and not rows["Indie Pop"].open
    assert rows["Melodic Techno"].open


def test_report_without_database_is_disabled_instead_of_failing(tmp_path):
    mapping_dir = write_mappings(tmp_path / "mapping")
    report = get_report(mapping_dir, "")
    assert not report.available and report.rows == () and "NAVIDROME_DB_PATH" in report.message


def test_report_is_recomputed_when_a_mapping_changes(paths):
    mapping_dir, db = paths
    first = get_report(mapping_dir, str(db))
    assert get_report(mapping_dir, str(db)) is first
    write_mappings(mapping_dir, aliases={**ALIASES, "alternative": "Indie"}, hierarchy=HIERARCHY)
    changed = {r.genre: r for r in get_report(mapping_dir, str(db)).rows}
    assert changed["Alternative"].status == "MAPPED"


def test_analysis_changes_no_mapping_file(paths):
    snapshot = {p.name: p.read_bytes() for p in paths[0].iterdir()}
    _rows(*paths)
    assert {p.name: p.read_bytes() for p in paths[0].iterdir()} == snapshot
