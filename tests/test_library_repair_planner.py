# tests/test_library_repair_planner.py
# -*- coding: utf-8 -*-
"""Repair Planner — Issue → Repair Action Klassifikation (Prompt Abschnitt 20)."""

import pytest

from services.library_health.issues import ALL_CODES
from services.library_repair.planner import (
    REGISTRY,
    ArtistCandidateSummary,
    filter_plan,
    group_candidates_by_artist,
    plan_repairs,
    registry_covers_all_health_codes,
)
from services.library_repair.models import RepairLevel


def _report(*issues, root="/lib", score=95.0):
    return {
        "library": {"root": root},
        "health": {"score": score},
        "issues": list(issues),
    }


def _issue(code, **over):
    base = {"issue_code": code, "severity": "INFO", "scope": "file",
            "path": "A/Singles/2020 - x.m4a", "artist": "A", "album": None,
            "title": "x", "message": "m", "related_files": []}
    base.update(over)
    return base


# ── Registry-Vollstaendigkeit ───────────────────────────────────────────

def test_every_health_code_has_a_repair_mapping():
    ok, missing = registry_covers_all_health_codes()
    assert ok, f"Kein Repair-Mapping fuer: {sorted(missing)}"


def test_registry_has_no_stale_codes():
    stale = set(REGISTRY) - set(ALL_CODES)
    assert not stale, f"Repair-Mapping fuer nicht existierenden Health-Code: {sorted(stale)}"


# ── Issue → Action ──────────────────────────────────────────────────────

def test_genre_delimiter_is_safe_automatic():
    plan = plan_repairs(_report(_issue("GENRE_DELIMITER_INCONSISTENT")))
    c = plan.candidates[0]
    assert c.level is RepairLevel.SAFE_AUTOMATIC
    assert c.requires_approval is False
    assert c.is_destructive is False


def test_missing_recording_id_is_external():
    plan = plan_repairs(_report(_issue("META_MB_RECORDING_MISSING")))
    c = plan.candidates[0]
    assert c.level is RepairLevel.EXTERNAL_METADATA
    assert c.requires_external is True
    assert c.requires_approval is True


def test_exact_duplicate_is_destructive_and_needs_approval():
    plan = plan_repairs(_report(_issue("DUPLICATE_EXACT", scope="library", path=None)))
    c = plan.candidates[0]
    assert c.level is RepairLevel.DUPLICATE
    assert c.is_destructive is True
    assert c.requires_approval is True


def test_suspected_duplicate_is_manual_review():
    plan = plan_repairs(_report(_issue("DUPLICATE_SUSPECTED", scope="library", path=None)))
    assert plan.candidates[0].level is RepairLevel.MANUAL_REVIEW


def test_album_genre_inconsistent_is_not_repairable():
    plan = plan_repairs(_report(_issue("ALBUM_GENRE_INCONSISTENT", scope="album")))
    c = plan.candidates[0]
    assert c.level is RepairLevel.NOT_REPAIRABLE
    assert c not in plan.actionable()


def test_unknown_issue_code_yields_no_candidate():
    plan = plan_repairs(_report(_issue("TOTALLY_MADE_UP_CODE")))
    assert plan.candidates == []
    assert "TOTALLY_MADE_UP_CODE" in plan.unmapped_issue_codes


def test_structure_and_audio_route_to_manual_review():
    for code in ("STRUCTURE_INVALID_PATH", "AUDIO_CORRUPT", "ALBUM_TRACK_GAP",
                 "ARTIST_NAME_VARIANTS"):
        plan = plan_repairs(_report(_issue(code)))
        assert plan.candidates[0].level is RepairLevel.MANUAL_REVIEW, code


# ── Production-Audit 2026-09-08: vormals tote EXTERNAL_METADATA-Codes ──

# ── CC-LIB-FINAL: Metadata-Reprocessing (L2) ist entfernt ──────────────

# Sieben der zehn Codes, die bis CC-LIB-FINAL auf L2 METADATA_REPROCESSING
# zeigten, sind MANUAL_REVIEW (behebbar ueber die Edit-UI). Die restlichen
# drei (LYRICS_MISSING/EMPTY/INVALID) sind NOT_REPAIRABLE, siehe
# test_lyrics_codes_are_not_repairable_without_editor unten.
_FORMER_L2_CODES = (
    "META_ARTIST_MISSING", "META_TITLE_MISSING", "META_TITLE_NOT_CLEAN",
    "META_ALBUM_MISSING", "META_GENRE_MISSING", "GENRE_EMPTY", "GENRE_INVALID",
)


def test_reprocessing_level_and_action_no_longer_exist():
    """Regression: weder RepairLevel noch RepairAction duerfen die
    entfernte Neuverarbeitung noch kennen — sonst koennte ein Planner-
    Eintrag wieder eine automatische Neuableitung ankuendigen, die manuelle
    Tag-Edits ueberschreibt."""
    from services.library_repair.models import RepairAction

    assert not hasattr(RepairLevel, "METADATA_REPROCESSING")
    assert not hasattr(RepairAction, "METADATA_REPROCESS")
    assert "METADATA_REPROCESSING" not in {lvl.value for lvl in RepairLevel}


def test_former_l2_codes_are_manual_review_and_not_actionable():
    for code in _FORMER_L2_CODES:
        plan = plan_repairs(_report(_issue(code)))
        c = plan.candidates[0]
        assert c.level is RepairLevel.MANUAL_REVIEW, code
        assert c.expected_change, f"{code}: MANUAL_REVIEW braucht einen dokumentierten Grund"
        assert c not in plan.actionable(), code


def test_lyrics_codes_are_repairable_via_the_lyrics_level():
    """Seit dem Lyrics-Executor (docs/library/LIBRARY_REPAIR.md §6e) sind die drei
    Lyrics-Codes ausfuehrbar (Level LYRICS, Aktion LYRICS_FETCH). Sie
    laufen nie im Default-/SAFE_AUTOMATIC-Lauf, sondern nur auf
    ausdrueckliche Anforderung (--level LYRICS bzw. --issue LYRICS_*)."""
    for code in ("LYRICS_MISSING", "LYRICS_EMPTY", "LYRICS_INVALID"):
        plan = plan_repairs(_report(_issue(code)))
        c = plan.candidates[0]
        assert c.level is RepairLevel.LYRICS, code
        assert c.action.value == "LYRICS_FETCH", code
        assert c in plan.actionable(), code


def test_no_registry_entry_references_the_removed_reprocessor():
    misleading = [s.issue_code for s in REGISTRY.values()
                  if "reprocess" in s.reuses_component.lower()]
    assert misleading == []


def test_year_missing_and_album_release_id_inconsistent_are_manual_review():
    """Production-Audit 2026-09-08: beide standen vorher auf
    EXTERNAL_METADATA, obwohl kein Executor sie je behandelt hat (kein
    Jahr-Fetch im Code; Release-ID-Vereinheitlichung wuerde bereits
    vorhandene Werte ueberschreiben muessen)."""
    for code in ("META_YEAR_MISSING", "ALBUM_RELEASE_ID_INCONSISTENT"):
        plan = plan_repairs(_report(_issue(code)))
        assert plan.candidates[0].level is RepairLevel.MANUAL_REVIEW, code
        assert plan.candidates[0] not in plan.actionable()


def test_filename_title_mismatch_signal_warns_about_skip_rate():
    """Production-Audit 2026-09-08: SAFE_AUTOMATIC/requires_approval=False
    fuer FILENAME_TITLE_MISMATCH bleibt korrekt (kein Audio-/Library-Risiko),
    aber die Plan-Vorschau muss transparent machen, dass die tatsaechliche
    Rename-Logik nur additive Abweichungen sicher aufloest (real >85%
    Skip-Rate) - sonst wirkt jedes SKIPPED wie ein Fehler statt wie
    erwartetes, konservatives Verhalten."""
    plan = plan_repairs(_report(_issue("FILENAME_TITLE_MISMATCH")))
    c = plan.candidates[0]
    assert c.level is RepairLevel.SAFE_AUTOMATIC
    assert c.requires_approval is False
    assert "SKIPPED" in c.expected_change


def test_genre_missing_and_genre_empty_are_manual_review():
    """Production-Audit 2026-09-08: von EXTERNAL_METADATA nach
    METADATA_REPROCESSING verschoben; seit CC-LIB-FINAL (L2 entfernt)
    MANUAL_REVIEW — Behebung ueber Genre-Mapping / 'Genre setzen'."""
    for code in ("META_GENRE_MISSING", "GENRE_EMPTY"):
        plan = plan_repairs(_report(_issue(code)))
        c = plan.candidates[0]
        assert c.level is RepairLevel.MANUAL_REVIEW, code
        assert c not in plan.actionable()


# ── Plan-Aggregation ────────────────────────────────────────────────────

def test_plan_counts_and_determinism():
    r = _report(
        _issue("GENRE_DELIMITER_INCONSISTENT"),
        _issue("META_ISRC_MISSING"),
        _issue("DUPLICATE_SUSPECTED", scope="library", path=None),
        _issue("LOUDNESS_OFF_TARGET", path="A/Singles/2020 - y.m4a"),
    )
    a = plan_repairs(r).to_dict()
    b = plan_repairs(r).to_dict()
    assert a == b
    counts = a["counts_by_level"]
    assert counts.get("SAFE_AUTOMATIC") == 1
    assert counts.get("EXTERNAL_METADATA") == 1
    assert counts.get("LOUDNESS") == 1
    assert counts.get("MANUAL_REVIEW") == 1
    assert a["manual_review_total"] == 1
    assert a["actionable_total"] == 3


# ── Filter ──────────────────────────────────────────────────────────────

def test_filter_by_issue_and_severity_and_level():
    r = _report(
        _issue("META_ISRC_MISSING", severity="INFO"),
        _issue("META_ARTIST_MISSING", severity="ERROR", path="B/Singles/2020 - z.m4a", artist="B"),
        _issue("GENRE_DELIMITER_INCONSISTENT", severity="INFO"),
    )
    plan = plan_repairs(r)
    assert len(filter_plan(plan, issue_code="META_ISRC_MISSING").candidates) == 1
    assert len(filter_plan(plan, severity="ERROR").candidates) == 1
    assert len(filter_plan(plan, level="SAFE_AUTOMATIC").candidates) == 1
    assert len(filter_plan(plan, artist="B").candidates) == 1


def test_filter_by_artist_matches_path_prefix():
    r = _report(_issue("LOUDNESS_TAG_MISSING", path="01099/2023 - Blaue Stunden/01 - a.m4a",
                       artist=None))
    plan = filter_plan(plan_repairs(r), artist="01099")
    assert len(plan.candidates) == 1


# ── Artist-Gruppierung (ARCH-033) ────────────────────────────────────────


def test_group_candidates_by_artist_counts_l3_candidates():
    r = _report(
        _issue("META_MB_RECORDING_MISSING", artist="Bausa", path="Bausa/Singles/a.m4a"),
        _issue("META_MB_RELEASE_MISSING", artist="Bausa", path="Bausa/Singles/a.m4a"),
        _issue("META_ISRC_MISSING", artist="Bausa", path="Bausa/Singles/b.m4a"),
    )
    groups = group_candidates_by_artist(plan_repairs(r))
    assert groups["Bausa"] == ArtistCandidateSummary(artist="Bausa", l3_count=3)
    assert groups["Bausa"].total == 3
    assert not hasattr(groups["Bausa"], "l2_count")


def test_group_candidates_by_artist_ignores_former_l2_codes():
    """Ehemalige L2-Codes (MANUAL_REVIEW bzw. bei Lyrics NOT_REPAIRABLE)
    tauchen in der Pro-Artist-Reparatur-Auswahl nicht mehr auf (die zaehlt
    nur EXTERNAL_METADATA/L3)."""
    r = _report(
        _issue("META_TITLE_NOT_CLEAN", artist="Bausa", path="Bausa/Singles/a.m4a"),
        _issue("LYRICS_MISSING", artist="Bausa", path="Bausa/Singles/a.m4a"),
    )
    assert group_candidates_by_artist(plan_repairs(r)) == {}


def test_group_candidates_by_artist_ignores_other_levels():
    r = _report(
        _issue("GENRE_DELIMITER_INCONSISTENT", artist="Bausa"),  # SAFE_AUTOMATIC
        _issue("LOUDNESS_OFF_TARGET", artist="Bausa"),  # LOUDNESS
    )
    groups = group_candidates_by_artist(plan_repairs(r))
    assert groups == {}


def test_group_candidates_by_artist_sorted_by_total_descending_then_alpha():
    r = _report(
        _issue("META_ISRC_MISSING", artist="Zeeba", path="Zeeba/Singles/a.m4a"),
        _issue("META_ISRC_MISSING", artist="Aymen", path="Aymen/Singles/a.m4a"),
        _issue("META_ISRC_MISSING", artist="Aymen", path="Aymen/Singles/b.m4a"),
        _issue("META_ISRC_MISSING", artist="Bausa", path="Bausa/Singles/a.m4a"),
        _issue("META_ISRC_MISSING", artist="Bausa", path="Bausa/Singles/b.m4a"),
    )
    groups = group_candidates_by_artist(plan_repairs(r))
    # Aymen und Bausa haben beide 2 Kandidaten (Gleichstand -> alphabetisch),
    # Zeeba hat nur 1 (ans Ende).
    assert list(groups.keys()) == ["Aymen", "Bausa", "Zeeba"]


def test_group_candidates_by_artist_deterministic():
    r = _report(
        _issue("META_ISRC_MISSING", artist="Bausa", path="Bausa/Singles/a.m4a"),
        _issue("META_MB_RECORDING_MISSING", artist="Filow", path="Filow/Singles/a.m4a"),
    )
    plan = plan_repairs(r)
    a = list(group_candidates_by_artist(plan).keys())
    b = list(group_candidates_by_artist(plan).keys())
    assert a == b


def test_group_candidates_by_artist_empty_plan_returns_empty_dict():
    assert group_candidates_by_artist(plan_repairs(_report())) == {}


def test_group_candidates_by_artist_falls_back_to_path_prefix_when_artist_field_missing():
    r = _report(
        _issue("META_ISRC_MISSING", artist=None, path="01099/2023 - Blaue Stunden/01 - a.m4a"),
    )
    groups = group_candidates_by_artist(plan_repairs(r))
    assert "01099" in groups
    assert groups["01099"].l3_count == 1


def test_track_number_missing_is_safe_automatic_and_carries_context():
    plan = plan_repairs(
        _report(
            _issue(
                "META_TRACK_NUMBER_MISSING",
                details={"album_context": False},
                finding_status="OPEN",
            )
        )
    )
    c = plan.candidates[0]
    assert c.level is RepairLevel.SAFE_AUTOMATIC
    assert c.action.value == "TRACK_NUMBER_FIX"
    assert c.album_context is False
    assert c.finding_status == "OPEN"
    assert "album_context" not in c.to_dict()  # Plan-JSON unveraendert
