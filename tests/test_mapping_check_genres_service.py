# -*- coding: utf-8 -*-
"""Konsistenzregeln der Genre-Mappings: je Regel ein Fehlerfall und ein gültiger Fall."""
from __future__ import annotations

import pytest

from services.mapping_check_actions import add_confirmation
from services.mapping_check_consistency import CHECK_LABELS, analyze

VALID = {
    "genre_hierarchy.yaml": "GENRE_HIERARCHY:\n  Pop: null\n  Hip Hop: null\n  Deutschrap: Hip Hop\n  Disco: Pop\n",
    "genre_aliases.yaml": "GENRE_ALIASES:\n  hiphop: Hip Hop\n  hip-hop: Hip Hop\n  Hip-Hop: Hip Hop\n  pop: Pop\n",
    "genre_filters.yaml": "IGNORE_SECONDARY:\n  - pop\n  - seen live\n",
    "channel_genre.yaml": "CHANNEL_GENRE_MAP:\n  kanal:\n    primary: Pop\n    secondary: [Disco]\n",
    "special_channel.yaml": "SPECIAL_CHANNELS:\n  Podcast: [A]\n  Playlist: [B]\n",
}


@pytest.fixture
def run(tmp_path):
    mapping = tmp_path / "mapping"
    mapping.mkdir()

    def _run(whitelist=None, **files):
        for name, text in {**VALID, **{f"{k}.yaml": v for k, v in files.items()}}.items():
            if text is None:
                (mapping / name).unlink(missing_ok=True)
            else:
                (mapping / name).write_text(text, encoding="utf-8")
        before = {p.name: p.read_bytes() for p in mapping.iterdir()}
        result = analyze(mapping, whitelist)
        assert {p.name: p.read_bytes() for p in mapping.iterdir()} == before  # nur lesend
        return result

    _run.dir = mapping
    return _run


def _only(result):
    assert not result.errors, result.errors
    assert len(result.findings) == 1, [f.message for f in result.findings]
    return result.findings[0]


def test_valid_mappings_have_no_findings(run):
    # Bewusst erlaubt: Wurzel-Genre im Filter, Alias auf sich selbst, gleiche Aliase mit gleichem Ziel.
    result = run()
    assert result.findings == () and result.errors == ()


def test_missing_files_are_no_findings(run):
    result = run(**{name[:-5]: None for name in VALID})
    assert result.findings == () and result.errors == ()


H = "GENRE_HIERARCHY:\n  Pop: null\n  Hip Hop: null\n  Deutschrap: Hip Hop\n  Disco: Pop\n"
A = "GENRE_ALIASES:\n"


@pytest.mark.parametrize("files,check,key,severity,text", [
    ({"genre_hierarchy": H + "  Techno: Electronic\n"}, "genre_hierarchy_structure", "Techno", "error", "'Electronic' existiert nicht"),
    ({"genre_hierarchy": H + "  Trap: hip hop\n"}, "genre_hierarchy_structure", "Trap", "error", "Meinten Sie 'Hip Hop'"),
    ({"genre_hierarchy": H + "  Trap: Trap\n"}, "genre_hierarchy_structure", "Trap", "error", "eigener Eltern-Eintrag"),
    ({"genre_hierarchy": H + "  X1: X2\n  X2: X1\n"}, "genre_hierarchy_structure", "X1", "error", "Zyklus"),
    ({"genre_hierarchy": H + "  DISCO: Pop\n"}, "genre_hierarchy_structure", "DISCO", "warning", "nur in der Schreibweise"),
    ({"genre_aliases": A + "  dnb: Drum & Bass\n"}, "genre_alias_target", "dnb", "warning", "fehlt in der Genre-Hierarchie"),
    ({"genre_aliases": A + "  rap: hip hop\n"}, "genre_alias_target", "rap", "warning", "dort steht 'Hip Hop'"),
    ({"genre_aliases": A + "  a: b\n  b: Pop\n"}, "genre_alias_target", "a", "warning", "Kette"),
    ({"genre_aliases": A + "  hh: Hip Hop\n  HH: Pop\n"}, "genre_alias_target", "HH", "warning", "verschiedene Ziele"),
    ({"genre_aliases": A + "  disco: Pop\n"}, "genre_alias_shadows_genre", "disco", "warning", "beim Normalisieren ersetzt"),
    ({"channel_genre": "CHANNEL_GENRE_MAP:\n  k: {primary: Polka, secondary: []}\n"},
     "channel_genre_unknown", "k:Polka", "warning", "weder in der Hierarchie noch als Alias"),
    ({"channel_genre": "CHANNEL_GENRE_MAP:\n  k: {primary: Pop, secondary: [hiphop]}\n"},
     "channel_genre_unknown", "k:hiphop", "info", "nur ein Alias für 'Hip Hop'"),
    ({"genre_filters": "IGNORE_SECONDARY: [disco]\n"}, "genre_filter_child_genre", "disco", "info", "Untergenre"),
    ({"special_channel": "SPECIAL_CHANNELS:\n  Podcast: [A]\n  Playlist: [a]\n"},
     "special_channels_conflict", "Playlist:a", "warning", "'Podcast' gewinnt"),
    ({"special_channel": "SPECIAL_CHANNELS:\n  Podcast: [A, a]\n"}, "special_channels_conflict", "Podcast:a:doppelt", "info", "mehrfach"),
    ({"special_channel": "SPECIAL_CHANNELS:\n  Podcast: []\n"}, "special_channels_conflict", "Podcast:(leer)", "info", "keine Kanäle"),
    ({"genre_aliases": A + "  hh: Pop\n  hh: Hip Hop\n"}, "mapping_duplicate_keys", "genre_aliases.yaml:hh", "error", "Zeile 2 und 3"),
], ids=lambda v: v if isinstance(v, str) and len(v) < 40 else "")
def test_rule_reports_exactly_the_broken_entry(run, files, check, key, severity, text):
    finding = _only(run(**files))
    assert (finding.check, finding.key, finding.severity) == (check, key, severity)
    assert text in finding.message and finding.label == CHECK_LABELS[check]
    assert finding.filename == f"{next(iter(files))}.yaml" and finding.subject


def test_alias_cycle_is_named_as_cycle(run):
    findings = run(genre_aliases=A + "  a: b\n  b: a\n").findings
    assert [f.key for f in findings] == ["a", "b"] and all("Zyklus" in f.message for f in findings)


def test_broken_file_reports_check_error_without_stopping_other_rules(run):
    result = run(genre_aliases="GENRE_ALIASES: [1]\n", genre_filters="IGNORE_SECONDARY: [disco]\n")
    assert {e.check for e in result.errors} == {"genre_alias_target", "genre_alias_shadows_genre", "channel_genre_unknown"}
    assert [f.check for f in result.findings] == ["genre_filter_child_genre"]


def test_new_rules_can_be_confirmed_in_the_existing_whitelist(run, tmp_path):
    whitelist = tmp_path / "consistency_whitelist.json"
    whitelist.write_text('{"confirmed": [{"check": "case_preserve_vs_overrides", "key": "alt"}]}', encoding="utf-8")
    files = {"genre_filters": "IGNORE_SECONDARY: [disco]\n"}
    assert not _only(run(whitelist, **files)).whitelisted
    add_confirmation(run.dir, whitelist, "genre_filter_child_genre", "disco")
    result = run(whitelist, **files)
    assert _only(result).whitelisted and result.whitelist_count == 2 and result.open_count == 0
