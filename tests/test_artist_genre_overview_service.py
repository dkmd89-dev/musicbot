# -*- coding: utf-8 -*-
"""Artist-Genre-Übersicht: Status, Herkunft und bekannte Artists ohne Zuordnung (nur lesend)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from services.artist_genre_overview import get_overview, unknown_genre_notes
from services.library_repair.genre import GenreMappingUnavailableError

ENTRIES = {
    "gut": {"primary": "Rock", "secondary": ["Pop"], "description": "Größe & „Übermut“"},
    "ohne text": {"primary": "Pop", "secondary": [], "description": ""},
    "platzhalter": {"primary": "Pop", "secondary": [], "description": "Manuell gesetzt via Control Center"},
    "ohne primary": {"secondary": ["Pop"], "description": "Text"},
    "alias": {"primary": "Pop", "secondary": ["Deutschpop"], "description": "Text"},
    "fremd": {"primary": "Unfug", "secondary": [], "description": "Text"},
    "doppelt": {"primary": "Pop", "secondary": ["Rock", "pop"], "description": "Text"},
    "drift": {"primary": "Pop", "secondary": [], "description": "Text"},
    "fiji": {"primary": "Pop", "secondary": [], "description": "Text"},
}


def _write(mapping: Path, entries=None) -> None:
    def dump(name, data):
        text = json.dumps(data, ensure_ascii=False) if name.endswith(".json") else yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
        (mapping / name).write_text(text, encoding="utf-8")

    dump("artist_genre.yaml", {"ARTIST_GENRE_MAP": ENTRIES if entries is None else entries})
    dump("genre_hierarchy.yaml", {"GENRE_HIERARCHY": {"Pop": None, "Rock": None, "Deutscher Pop": "Pop"}})
    dump("genre_aliases.yaml", {"GENRE_ALIASES": {"deutschpop": "Deutscher Pop"}})
    dump("known_artists.yaml", {"known_artists": ["GUT", "Beyoncé"]})
    dump("case_preserve.yaml", {"case_preserve": {"fiji": "FIJI"}})
    dump("artist_overrides.json", {"g.u.t.": "GUT", "fiji": "Toobroke"})
    dump("auto_learned_artist_aliases.json", {"auto_learned": {"Gut Band": "GUT"}})
    dump("auto_learned_genre.json", {"ARTIST_GENRE_MAP": {
        "Drift": {"confidence": "LEARNED", "primary": "Rock", "secondary": []},
        "Nur Gelernt": {"confidence": "LEARNED", "primary": "Techno", "secondary": ["House"]}}})


@pytest.fixture
def mapping(tmp_path) -> Path:
    path = tmp_path / "mapping"
    path.mkdir()
    _write(path)
    return path


def _rows(mapping, whitelist=None):
    return {row.key: row for row in get_overview(mapping, whitelist).rows}


def _codes(row):
    return [issue.code for issue in row.issues]


@pytest.mark.parametrize("key,status,codes", [
    ("gut", "ok", []),
    ("ohne text", "info", ["description_missing"]),
    ("platzhalter", "info", ["description_missing"]),
    ("ohne primary", "error", ["primary_missing"]),
    ("alias", "info", ["genre_alias"]),
    ("fremd", "warning", ["genre_unknown"]),
    ("doppelt", "warning", ["genre_duplicate"]),
    ("drift", "warning", ["auto_learned_vs_manual"]),
    ("fiji", "warning", ["case_preserve_vs_overrides"]),
])
def test_status_and_issues(mapping, key, status, codes):
    row = _rows(mapping)[key]
    assert (row.status, _codes(row)) == (status, codes)


def test_only_contradictions_count_as_conflict(mapping):
    conflicts = {key for key, row in _rows(mapping).items() if any(issue.conflict for issue in row.issues)}
    assert conflicts == {"drift", "fiji"}


def test_confirmed_findings_do_not_count(mapping, tmp_path):
    whitelist = tmp_path / "whitelist.json"
    whitelist.write_text(json.dumps({"confirmed": [{"check": "auto_learned_vs_manual", "key": "Drift"}]}), encoding="utf-8")
    assert _rows(mapping, whitelist)["drift"].status == "ok"


def test_same_artist_twice_is_an_error(mapping):
    _write(mapping, {"Juju": ENTRIES["gut"], "juju": ENTRIES["gut"]})
    assert {row.status for row in _rows(mapping).values()} == {"error"}


def test_sources_spellings_and_display_name(mapping):
    row = _rows(mapping)["gut"]
    assert row.display_name == "GUT" and row.spellings == ["gut", "GUT", "g.u.t.", "Gut Band"]
    assert [(s.source, s.name) for s in row.sources] == [
        ("manual", "gut"), ("known-artists", "GUT"), ("overrides", "g.u.t."), ("auto-learn", "Gut Band")]


def test_known_artists_without_mapping_are_separate_and_keep_learned_values_as_source(mapping):
    overview = get_overview(mapping)
    assert [row.key for row in overview.unmapped] == ["Nur Gelernt", "Beyoncé"]
    learned = overview.unmapped[0]
    assert learned.entry is None and learned.sources[0].detail == "LEARNED: Techno · House"
    assert "Techno" not in overview.known_genres


def test_unreadable_side_source_is_reported_and_list_stays_usable(mapping):
    (mapping / "artist_overrides.json").write_text("{kaputt", encoding="utf-8")
    overview = get_overview(mapping)
    assert len(overview.rows) == len(ENTRIES) and "artist_overrides.json" in overview.source_errors


def test_unreadable_main_file_is_an_error(mapping):
    (mapping / "artist_genre.yaml").write_text("a: [", encoding="utf-8")
    with pytest.raises(GenreMappingUnavailableError):
        get_overview(mapping)


def test_every_file_change_is_visible_and_nothing_is_written(mapping):
    before = {p.name: p.read_bytes() for p in mapping.iterdir()}
    first = get_overview(mapping)
    assert get_overview(mapping) is first
    assert {p.name: p.read_bytes() for p in mapping.iterdir()} == before
    _write(mapping, {"neu": ENTRIES["gut"]})
    assert [row.key for row in get_overview(mapping).rows] == ["neu"]
    (mapping / "genre_hierarchy.yaml").write_text("GENRE_HIERARCHY:\n  Pop:\n", encoding="utf-8")
    assert _codes(get_overview(mapping).rows[0]) == ["genre_unknown"]


def test_unknown_genre_notes_ignore_known_names_and_aliases(mapping):
    notes = unknown_genre_notes(["Pop", "Deutschpop", "Unfug"], mapping)
    assert len(notes) == 1 and "Unfug" in notes[0]


def test_alias_issue_carries_the_replacement(mapping):
    _write(mapping, {"a": {"primary": "deutschpop", "secondary": ["rock", "Unfug"], "description": "Text"}})
    issues = _rows(mapping)["a"].issues
    assert [(i.code, i.role, i.value, i.replacement) for i in issues] == [
        ("genre_alias", "primary", "deutschpop", "Deutscher Pop"),
        ("genre_alias", "secondary", "rock", "Rock"),
        ("genre_unknown", None, None, None),
    ]
