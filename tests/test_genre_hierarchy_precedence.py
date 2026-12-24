# -*- coding: utf-8 -*-
"""Vorrang der Genre-Hierarchie vor Teilwort-Aliasen bei externen Tags.

Reihenfolge in GenreProcessor.normalize_genre_name(): exakter Alias, eigener
Eintrag in der Hierarchie, laengster Alias als ganzes Wort, Schreibweise.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from services.genre_analysis import analyze_genres
from services.genre_resolution import GenreResolver
from services.metadata.genre_processor import GenreProcessor
from tests.genre_analysis_fixtures import ALIASES, HIERARCHY, write_mappings, write_navidrome_db
from utils.navidrome_db import read_genre_usage

PRODUCTION_MAPPINGS = Path(__file__).resolve().parents[1] / "mapping"


def _processor(mapping_dir: Path) -> GenreProcessor:
    return GenreProcessor(SimpleNamespace(GENRE_MAPPING_DIR=mapping_dir), None)


@pytest.fixture
def processor(tmp_path):
    aliases = {k: v for k, v in ALIASES.items() if k != "indie pop"}
    return _processor(write_mappings(tmp_path / "mapping", aliases=aliases))


@pytest.mark.parametrize("tag", ["indie pop", "Indie Pop", "  INDIE POP "])
def test_hierarchy_genre_is_not_replaced_by_a_partial_alias(processor, tag):
    assert processor.normalize_genre_name(tag) == "Indie Pop"


def test_external_tag_keeps_the_deeper_genre_as_primary(processor):
    assert processor.prioritize_genres(["indie pop"]) == ("Indie Pop", [])
    # Das tiefere Genre gewinnt, das flachere bleibt als Secondary erhalten.
    assert processor.prioritize_genres(["hip hop", "indie pop"]) == ("Indie Pop", ["Hip Hop"])


def test_exact_alias_still_wins_over_the_hierarchy(tmp_path):
    processor = _processor(write_mappings(tmp_path / "m", aliases={**ALIASES, "indie pop": "Indie"}))
    assert processor.normalize_genre_name("Indie Pop") == "Indie"


@pytest.mark.parametrize("tag,expected", [
    ("some hip hop music", "Hip Hop"),   # nicht in der Hierarchie: Teilwort-Treffer bleibt
    ("dark techno", "Techno"),
    ("laut mitsing", "Laut Mitsing"),
])
def test_tags_outside_the_hierarchy_behave_as_before(processor, tag, expected):
    assert processor.normalize_genre_name(tag) == expected


def test_production_mappings_rewrite_hierarchy_genres_only_by_exact_alias():
    resolver = GenreResolver(PRODUCTION_MAPPINGS)
    rewritten = [genre for genre in resolver.hierarchy
                 if genre.lower() not in resolver.aliases
                 and resolver.normalize(genre).lower() != genre.lower()]
    assert rewritten == []


def test_adopted_subgenre_is_no_conflict_and_the_proposal_does_not_warn(tmp_path):
    db = write_navidrome_db(tmp_path / "n.db", [(["Melodic Techno"], "C", "al")])
    before = write_mappings(tmp_path / "before")
    after = write_mappings(tmp_path / "after", hierarchy={**HIERARCHY, "Melodic Techno": "Techno"})

    def row(mapping_dir):
        return {r.genre: r for r in analyze_genres(mapping_dir, read_genre_usage(db))}["Melodic Techno"]

    proposal = row(before)
    assert proposal.status == "POSSIBLE_SUBGENRE"
    assert not any("umgeschrieben" in text for text in proposal.recommendation.side_effects)
    assert (row(after).status, row(after).conflict_kinds) == ("MAPPED", [])


ABBREVIATIONS = {"NDW": "Pop", "EDM": "Electronic", "UK Garage": "Electronic", "UK Drill": "Hip Hop"}


@pytest.mark.parametrize("genre", ABBREVIATIONS)
def test_external_tags_keep_the_spelling_of_the_hierarchy(tmp_path, genre):
    processor = _processor(write_mappings(tmp_path / "m", hierarchy={**HIERARCHY, **ABBREVIATIONS}))
    assert processor.normalize_genre_name(genre.lower()) == genre
    assert processor.prioritize_genres([genre.lower()]) == (genre, [])


def test_secondary_genres_keep_the_spelling_of_the_hierarchy(tmp_path):
    hierarchy = {**HIERARCHY, "EDM": "Electronic", "UK Drill": "Drill", "Drill": "Hip Hop"}
    processor = _processor(write_mappings(tmp_path / "m", hierarchy=hierarchy))
    assert processor.prioritize_genres(["edm", "uk drill"]) == ("UK Drill", ["EDM"])


def test_production_hierarchy_spelling_survives_external_tags():
    resolver = GenreResolver(PRODUCTION_MAPPINGS)
    changed = {}
    for genre in resolver.hierarchy:
        result = resolver.pipeline_primary(genre)
        if result != genre and result.lower() == genre.lower():
            changed[genre] = result
    assert changed == {}


def test_missing_hierarchy_file_keeps_the_builtin_genres(tmp_path):
    mapping_dir = write_mappings(tmp_path / "m")
    (mapping_dir / "genre_hierarchy.yaml").unlink()
    assert _processor(mapping_dir).prioritize_genres(["berliner rap"]) == ("Berliner Rap", [])
