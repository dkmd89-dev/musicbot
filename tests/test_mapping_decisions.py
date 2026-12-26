# -*- coding: utf-8 -*-
"""Entscheidungsdialoge: Empfehlung je Befundtyp, Fallback-Kennzeichnung und Begründungspflicht
(echte Prüfungen auf echten Dateien), dazu die Ausführung samt Dateitrennung."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from services import decision_contract as dc
from services.mapping_check_consistency import CHECK_LABELS, analyze
from services.mapping_decisions import _FIXES, ARTIST_REFERENCE, LEARNED_ORPHAN, DecisionBuilder, execute_decision
from services.mapping_check_guidance import MANUAL_PRIORITY_CHECKS

HIERARCHY = "GENRE_HIERARCHY:\n  Pop: null\n  Indie Pop: Pop\n  Hip Hop: null\n"
MANUAL = {
    "ellice": {"primary": "Indie Pop", "secondary": ["Contemporary", "Pop"], "description": "Sängerin"},
    "dopp": {"primary": "Pop", "secondary": ["Indie Pop", "indie pop"]},
}
LEARNED = {
    "Ellice": {"primary": "Pop", "secondary": [], "confidence": "LEARNED", "observations": 2},
    "Waise": {"primary": "Garage", "secondary": [], "confidence": "OBSERVED", "observations": 1},
    "Leer": {"primary": "", "secondary": [], "confidence": "CONFIRMED", "observations": 4},
    "Kaputt": {"primary": "Pop", "confidence": "SELTSAM"},
}


@pytest.fixture
def env(tmp_path):
    mapping = tmp_path / "mapping"
    mapping.mkdir()
    (mapping / "genre_hierarchy.yaml").write_text(HIERARCHY, encoding="utf-8")
    (mapping / "genre_aliases.yaml").write_text("GENRE_ALIASES:\n  rapmusik: Hip Hop\n", encoding="utf-8")
    (mapping / "channel_genre.yaml").write_text("CHANNEL_GENRE_MAP:\n  kanal: {primary: Quatsch, secondary: []}\n", encoding="utf-8")
    (mapping / "artist_genre.yaml").write_text(yaml.safe_dump({"ARTIST_GENRE_MAP": MANUAL}, allow_unicode=True), encoding="utf-8")
    (mapping / "auto_learned_genre.json").write_text(json.dumps({"ARTIST_GENRE_MAP": LEARNED}), encoding="utf-8")
    (mapping / "case_preserve.yaml").write_text("case_preserve:\n  sido: SIDO\n", encoding="utf-8")
    (mapping / "artist_overrides.json").write_text(json.dumps({"sido": "Sido"}), encoding="utf-8")
    return tmp_path


def _findings(env, check):
    result = analyze(env / "mapping", env / "whitelist.json", checks=[check])
    assert not result.errors, result.errors
    return {f.key: f.to_dict() for f in result.findings}


def _decision(env, check, key):
    return DecisionBuilder(env / "mapping").consistency(_findings(env, check)[key])


def _execute(env, check, key, option, reason="", etag="aktuell"):
    if etag == "aktuell":
        etag = _decision(env, check, key).etag
    return execute_decision(
        env / "mapping", env / "whitelist.json", check=check, key=key, option_id=option, etag=etag, reason=reason,
        backup_dir=env / "backups")


def _files(env):
    return {p.name: p.read_bytes() for p in (env / "mapping").iterdir() if p.is_file() and p.suffix != ".lock"}


def _changed(env, before):
    after = _files(env)
    return {name for name in {*before, *after} if before.get(name) != after.get(name)}


# ── Empfehlungen ─────────────────────────────────────────────────────────


def test_every_check_has_a_decision():
    special = {*MANUAL_PRIORITY_CHECKS, LEARNED_ORPHAN, ARTIST_REFERENCE}
    assert set(CHECK_LABELS) == special | set(_FIXES)


@pytest.mark.parametrize("check,key,option,confidence", [
    ("auto_learned_vs_manual", "Ellice", "keep", dc.RULE),
    (ARTIST_REFERENCE, "ellice:unbekannt:Contemporary", "edit_manual", dc.RULE),
    (ARTIST_REFERENCE, "dopp:doppelt:indie pop", "remove_reference", dc.RULE),
    (LEARNED_ORPHAN, "Waise", "delete_auto", dc.RULE),
    (LEARNED_ORPHAN, "Leer", "delete_auto", dc.RULE),
    (LEARNED_ORPHAN, "Kaputt", "defer", dc.NONE),
    ("channel_genre_unknown", "kanal:Quatsch", "edit", dc.RULE),
])
def test_recommendation_per_finding_type_is_deterministic(env, check, key, option, confidence):
    first, second = _decision(env, check, key), _decision(env, check, key)
    assert first == second
    assert (first.recommended_option_id, first.confidence, first.is_fallback) == (option, confidence, False)
    assert first.option(option).badge == "★ Empfohlen" and first.reason and first.rule_trace and len(first.etag) == 64


def test_ambiguous_identity_is_never_merged(env):
    [finding] = _findings(env, "case_preserve_vs_overrides").values()
    decision = DecisionBuilder(env / "mapping").consistency(finding)
    assert decision.confidence == dc.NONE and "zusammengeführt wird nichts" in decision.reason
    assert decision.option("edit").run["via"] == "link"


def test_reason_policy(env):
    drift = _decision(env, "auto_learned_vs_manual", "Ellice")
    assert {o.id: o.requires_reason for o in drift.options} == {
        "keep": False, "edit_manual": False, "edit_auto": False, "delete_auto": True}
    # Gegen eine Regel „als gewollt“ schließen verlangt eine Begründung, Zurückstellen nicht.
    channel = _decision(env, "channel_genre_unknown", "kanal:Quatsch")
    assert {o.id: o.requires_reason for o in channel.options} == {"edit": False, "defer": False, "keep": True}


def test_fallback_is_marked_and_a_blocked_recommendation_is_refused():
    option = dc.Option("defer", "Zurückstellen", dc.NOOP, "", dc.Diff("", ""), {"via": "execute"})
    common = dict(finding_type="x", severity="info", subject="s", sources=[], etag="", reason="r", rule_trace=[], recommended="defer")
    assert dc.build_decision(**common, confidence=dc.FALLBACK, options=[option]).is_fallback
    with pytest.raises(ValueError):
        dc.build_decision(**common, confidence=dc.RULE, options=[dc.replace(option, blocked="Grund")])


@pytest.mark.parametrize("ways,recommended,confidence", [
    (["yaml", "versions"], "yaml", dc.RULE), (["versions"], "versions", dc.RULE), ([], "server_fix", dc.NONE)])
def test_syntax_errors_recommend_the_available_way(env, ways, recommended, confidence):
    decision = DecisionBuilder(env / "mapping").syntax({"filename": "x.yaml", "error": "kaputt", "line": 3}, ways)
    assert (decision.recommended_option_id, decision.confidence) == (recommended, confidence)
    assert "Zeile 3: kaputt" in decision.option(recommended).diff.before


# ── Ausführung ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("check,key,option,reason,stored", [
    ("auto_learned_vs_manual", "Ellice", "keep", "", None),
    ("channel_genre_unknown", "kanal:Quatsch", "defer", "", "deferred"),
    ("channel_genre_unknown", "kanal:Quatsch", "keep", "so gewollt", None),
])
def test_noop_options_change_no_mapping_file(env, check, key, option, reason, stored):
    before = _files(env)
    assert _execute(env, check, key, option, reason)["changed"]
    assert _changed(env, before) == set()
    [entry] = json.loads((env / "whitelist.json").read_text(encoding="utf-8"))["confirmed"]
    assert (entry["check"], entry["key"], entry.get("reason")) == (check, key, stored)
    assert _findings(env, check)[key]["whitelisted"]


def test_deleting_the_learned_entry_touches_only_its_file(env):
    before = _files(env)
    result = _execute(env, "auto_learned_vs_manual", "Ellice", "delete_auto", "falsch gelernt")
    assert _changed(env, before) == {"auto_learned_genre.json"} and result["restart_required"]
    assert (env / "mapping" / "backups" / result["backup"]).read_bytes() == before["auto_learned_genre.json"]
    remaining = json.loads((env / "mapping" / "auto_learned_genre.json").read_text(encoding="utf-8"))["ARTIST_GENRE_MAP"]
    assert set(remaining) == set(LEARNED) - {"Ellice"}


@pytest.mark.parametrize("key,secondary", [
    ("ellice:unbekannt:Contemporary", ["Pop"]), ("dopp:doppelt:indie pop", ["Indie Pop"])])
def test_removing_a_reference_changes_only_that_genre(env, key, secondary):
    before = _files(env)
    _execute(env, ARTIST_REFERENCE, key, "remove_reference", "Tag ohne Bedeutung")
    assert _changed(env, before) == {"artist_genre.yaml"} and list((env / "backups").iterdir())
    artist = key.split(":")[0]
    saved = yaml.safe_load((env / "mapping" / "artist_genre.yaml").read_text(encoding="utf-8"))["ARTIST_GENRE_MAP"]
    assert saved == {**MANUAL, artist: {**saved[artist]}} and saved[artist]["secondary"] == secondary
    assert saved[artist]["primary"] == MANUAL[artist]["primary"] and key not in _findings(env, ARTIST_REFERENCE)


@pytest.mark.parametrize("option,reason,etag,error", [
    ("delete_auto", "   ", "aktuell", dc.DecisionReasonError),
    ("delete_auto", "x" * 501, "aktuell", dc.DecisionReasonError),
    ("delete_auto", "Grund", "0" * 64, dc.DecisionConflictError),
    ("keep", "", "0" * 64, dc.DecisionConflictError),
    ("edit_manual", "Grund", "aktuell", dc.DecisionError),
    ("erfunden", "Grund", "aktuell", dc.DecisionError),
])
def test_rejected_decisions_write_nothing(env, option, reason, etag, error):
    before = _files(env)
    with pytest.raises(error):
        _execute(env, "auto_learned_vs_manual", "Ellice", option, reason, etag)
    assert _changed(env, before) == set() and not (env / "whitelist.json").exists()


def test_a_change_since_display_blocks_the_decision(env):
    etag = _decision(env, "auto_learned_vs_manual", "Ellice").etag
    path = env / "mapping" / "artist_genre.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("Sängerin", "Songwriterin"), encoding="utf-8")
    before = _files(env)
    with pytest.raises(dc.DecisionConflictError):
        _execute(env, "auto_learned_vs_manual", "Ellice", "delete_auto", "Grund", etag)
    assert _changed(env, before) == set()


def test_a_vanished_finding_cannot_be_decided(env):
    with pytest.raises(dc.DecisionConflictError):
        _execute(env, "auto_learned_vs_manual", "Niemand", "keep", etag=None)


# ── Ungültige Genre-Verweise: Ersatz und Genre-Filter ─────────────────────


def _reference_env(env, primary, secondary, filters=("contemporary",)):
    mapping = env / "mapping"
    (mapping / "genre_hierarchy.yaml").write_text(
        "GENRE_HIERARCHY:\n  Pop: null\n  Indie Pop: Pop\n  Hip Hop: null\n  Electronic: null\n  UK Garage: Electronic\n"
        "  Contemporary R&B: Pop\n  Contemporary Hip Hop: Hip Hop\n", encoding="utf-8")
    (mapping / "genre_filters.yaml").write_text(yaml.safe_dump({"IGNORE_SECONDARY": list(filters)}), encoding="utf-8")
    entries = {"x": {"primary": primary, "secondary": secondary, "description": "Text"}, "y": {"primary": "Pop", "secondary": ["Garage"]}}
    (mapping / "artist_genre.yaml").write_text(yaml.safe_dump({"ARTIST_GENRE_MAP": entries}, allow_unicode=True), encoding="utf-8")
    return entries


@pytest.mark.parametrize("primary,secondary,name,option,confidence", [
    ("Pop", ["Garage"], "Garage", "replace:UK Garage", dc.HEURISTIC),  # einziges Genre mit diesem Wort
    ("Garage", ["Pop"], "Garage", "replace:UK Garage", dc.HEURISTIC),  # ebenso als Primary
    ("Pop", ["Hip-Hop"], "Hip-Hop", "replace:Hip Hop", dc.RULE),  # nur andere Schreibweise
    ("Hip Hop", ["Hip-Hop"], "Hip-Hop", "remove_reference", dc.RULE),  # Variante steht schon da
    ("Pop", ["Contemporary"], "Contemporary", "remove_reference", dc.RULE),  # Genre-Filter
    ("Contemporary", ["Pop"], "Contemporary", "edit_manual", dc.RULE),  # Filter gilt nicht für Primary
    ("Pop", ["Dark Indie Pop"], "Dark Indie Pop", "edit_manual", dc.RULE),  # Oberbegriff nur als Alternative
    ("Pop", ["Quatsch"], "Quatsch", "edit_manual", dc.RULE),
])
def test_reference_recommendation(env, primary, secondary, name, option, confidence):
    _reference_env(env, primary, secondary)
    decision = _decision(env, ARTIST_REFERENCE, f"x:unbekannt:{name}")
    assert (decision.recommended_option_id, decision.confidence) == (option, confidence)
    assert decision.options[0].id == option and decision.option("keep").requires_reason
    assert "genre_filters.yaml" in decision.sources and any(step.startswith("Genre-Filter: ") for step in decision.rule_trace)


def test_a_filtered_genre_still_offers_the_similar_names(env):
    _reference_env(env, "Pop", ["Contemporary"])
    decision = _decision(env, ARTIST_REFERENCE, "x:unbekannt:Contemporary")
    assert [o.id for o in decision.options][:3] == ["remove_reference", "replace:Contemporary Hip Hop", "replace:Contemporary R&B"]
    assert "Genre-Filter" in decision.reason and decision.option("remove_reference").requires_reason
    # Ohne Filtertreffer und mit mehreren Kandidaten wird keiner davon empfohlen.
    _reference_env(env, "Pop", ["Contemporary"], filters=())
    decision = _decision(env, ARTIST_REFERENCE, "x:unbekannt:Contemporary")
    assert decision.recommended_option_id == "edit_manual" and "nicht belegt" in decision.reason


@pytest.mark.parametrize("primary,secondary,expected", [
    ("Pop", ["Hip Hop", "Garage", "Indie Pop"], ("Pop", ["Hip Hop", "UK Garage", "Indie Pop"])),
    ("Garage", ["Pop"], ("UK Garage", ["Pop"]))])
def test_replacing_a_reference_changes_only_that_genre(env, primary, secondary, expected):
    entries = _reference_env(env, primary, secondary)
    before = _files(env)
    result = _execute(env, ARTIST_REFERENCE, "x:unbekannt:Garage", "replace:UK Garage")
    assert _changed(env, before) == {"artist_genre.yaml"} and list((env / "backups").iterdir()) and result["restart_required"]
    saved = yaml.safe_load((env / "mapping" / "artist_genre.yaml").read_text(encoding="utf-8"))["ARTIST_GENRE_MAP"]
    assert saved == {**entries, "x": {"primary": expected[0], "secondary": expected[1], "description": "Text"}}
    assert set(_findings(env, ARTIST_REFERENCE)) == {"y:unbekannt:Garage"}


def test_only_offered_genres_can_be_written(env):
    _reference_env(env, "Pop", ["Garage"])
    before = _files(env)
    with pytest.raises(dc.DecisionError):
        _execute(env, ARTIST_REFERENCE, "x:unbekannt:Garage", "replace:Hip Hop")
    assert _changed(env, before) == set()


def test_a_changed_filter_blocks_the_shown_decision(env):
    _reference_env(env, "Pop", ["Garage"])
    etag = _decision(env, ARTIST_REFERENCE, "x:unbekannt:Garage").etag
    (env / "mapping" / "genre_filters.yaml").write_text("IGNORE_SECONDARY: [garage]\n", encoding="utf-8")
    before = _files(env)
    with pytest.raises(dc.DecisionConflictError):
        _execute(env, ARTIST_REFERENCE, "x:unbekannt:Garage", "replace:UK Garage", etag=etag)
    assert _changed(env, before) == set()


def test_a_broken_filter_file_does_not_block_the_decision(env):
    _reference_env(env, "Pop", ["Garage"])
    (env / "mapping" / "genre_filters.yaml").write_text("IGNORE_SECONDARY: [\n", encoding="utf-8")
    decision = _decision(env, ARTIST_REFERENCE, "x:unbekannt:Garage")
    assert "Genre-Filter: nicht lesbar" in decision.rule_trace and decision.recommended_option_id == "replace:UK Garage"


def test_flat_entries_have_a_decision(env):
    _reference_env(env, "Pop", [])
    (env / "mapping" / "artist_genre.yaml").write_text("ARTIST_GENRE_MAP:\n  x: Garage\n", encoding="utf-8")
    assert _decision(env, ARTIST_REFERENCE, "x:unbekannt:Garage").recommended_option_id == "replace:UK Garage"


def test_channel_and_alias_findings_name_possible_genres(env):
    _reference_env(env, "Pop", [])
    (env / "mapping" / "channel_genre.yaml").write_text("CHANNEL_GENRE_MAP:\n  k: {primary: rapmusik}\n", encoding="utf-8")
    (env / "mapping" / "genre_aliases.yaml").write_text("GENRE_ALIASES:\n  rapmusik: Hip Hop\n  2step: Garage\n", encoding="utf-8")
    assert _decision(env, "channel_genre_unknown", "k:rapmusik").option("edit").diff.after == "Vorschlag: Hip Hop"
    assert _decision(env, "genre_alias_target", "2step").option("edit").diff.after == "Vorschlag: UK Garage"


# ── Neue Prüfregeln ──────────────────────────────────────────────────────


def test_new_checks_ignore_valid_entries(env):
    # Alias mit gültigem Ziel und andere Schreibung eines Genres sind bekannte Verweise.
    path = env / "mapping" / "artist_genre.yaml"
    path.write_text("ARTIST_GENRE_MAP:\n  a: {primary: pop, secondary: [Rapmusik]}\n", encoding="utf-8")
    (env / "mapping" / "auto_learned_genre.json").write_text(
        json.dumps({"ARTIST_GENRE_MAP": {"A": {"primary": "rapmusik", "confidence": "LEARNED"}}}), encoding="utf-8")
    for check in (ARTIST_REFERENCE, LEARNED_ORPHAN, "artist_genre_duplicate"):
        assert _findings(env, check) == {}


def test_same_artist_in_two_spellings_is_reported_once(env):
    path = env / "mapping" / "artist_genre.yaml"
    path.write_text("ARTIST_GENRE_MAP:\n  Nina: {primary: Pop}\n  nina: {primary: Hip Hop}\n", encoding="utf-8")
    [finding] = _findings(env, "artist_genre_duplicate").values()
    assert "'Nina', 'nina'" in finding["message"] and finding["severity"] == "error"


def test_missing_primary_offers_no_removal(env):
    path = env / "mapping" / "artist_genre.yaml"
    path.write_text("ARTIST_GENRE_MAP:\n  leer: {secondary: [Pop]}\n", encoding="utf-8")
    decision = _decision(env, ARTIST_REFERENCE, "leer:primary:")
    assert decision.recommended_option_id == "edit_manual" and decision.option("remove_reference") is None
