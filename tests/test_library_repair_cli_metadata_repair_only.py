# -*- coding: utf-8 -*-
"""scripts/library_repair.py --metadata-repair-only (Control-Center-Reiter
"Musicbrainz"): nur apply_external_metadata() fuer die drei MusicBrainz-Codes,
kein Verification-Health-Scan, nie META_TRACK_NUMBER_MISSING. Der bisherige
--level EXTERNAL_METADATA bleibt rueckwaertskompatibel; Default-`--apply`
startet keine externe Metadaten-Reparatur.

Testet das echte CLI-main(); Executoren, MB-Lookup, Verification-Scan und
Navidrome-Trigger sind Spione/Fakes (kein Datei-/Netzwerk-I/O)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

MODULE_PATH = Path(__file__).resolve().parent.parent / "scripts" / "library_repair.py"
_spec = importlib.util.spec_from_file_location("library_repair_cli_meta_only", MODULE_PATH)
lr = importlib.util.module_from_spec(_spec)
sys.modules["library_repair_cli_meta_only"] = lr
_spec.loader.exec_module(lr)

MB_CODES = ["META_MB_RECORDING_MISSING", "META_MB_RELEASE_MISSING", "META_ISRC_MISSING"]


def _issue(code, n, album_context=None):
    return {
        "issue_code": code, "severity": "INFO", "scope": "file",
        "path": f"A/{n:02d} - t{n}.m4a", "artist": "A", "album": None,
        "title": f"t{n}", "message": code, "finding_status": "OPEN",
        "details": {} if album_context is None else {"album_context": album_context},
    }


_REPORT = {
    "library": {"root": "/fake/library"},
    "health": {"score": 90.0},
    "scan": {"completed_at": "2026-12-19T10:00:00+00:00"},
    "statistics": {"issues_by_code": {}},
    "issues": [_issue(c, i) for i, c in enumerate(MB_CODES)]
    + [_issue("META_TRACK_NUMBER_MISSING", 7, album_context=False),
       _issue("META_GENRE_MISSING", 8)],
}


@pytest.fixture
def report_file(tmp_path):
    p = tmp_path / "report.json"
    p.write_text(json.dumps(_REPORT), encoding="utf-8")
    return p


@pytest.fixture
def spies(monkeypatch, tmp_path):
    import config as config_module
    import services.library_repair.executor as executor

    monkeypatch.setattr(config_module.Config, "DATA_DIR", tmp_path, raising=False)
    calls = {"mb": [], "l1": [], "verify": 0, "navidrome": 0}

    def _mb(candidates, *a, **k):
        calls["mb"].append((sorted(c.issue_code for c in candidates), k.get("only_codes")))
        return []

    def _l1(candidates, *a, **k):
        calls["l1"].append(sorted(c.issue_code for c in candidates))
        return []

    def _verify(*a, **k):
        calls["verify"] += 1
        return 0

    monkeypatch.setattr(executor, "apply_external_metadata", _mb)
    monkeypatch.setattr(executor, "apply_level1", _l1)
    monkeypatch.setattr(lr, "_verification_scan", _verify)
    monkeypatch.setattr(lr, "_build_mb_lookup", lambda *a, **k: object())
    monkeypatch.setattr(lr, "_trigger_navidrome_scan", lambda *a, **k: None)
    return calls


def _run(report_file, *extra):
    return lr.main(["--report", str(report_file), "--library", "/fake/library", *extra])


def test_all_mode_processes_only_the_three_codes_without_verification(report_file, spies):
    assert _run(report_file, "--level", "METADATA_REPAIR", "--metadata-repair-only", "--apply") == 0

    assert spies["mb"] == [(sorted(MB_CODES), None)]
    assert spies["l1"] == [[]]  # kein Tracknummer-/Tag-Fix
    assert spies["verify"] == 0


@pytest.mark.parametrize("code", MB_CODES)
def test_single_mode_processes_only_selected_code(report_file, spies, code):
    assert _run(report_file, "--metadata-repair-only", "--issue", code, "--apply") == 0

    assert spies["mb"] == [([code], frozenset({code}))]
    assert spies["verify"] == 0


@pytest.mark.parametrize("bad", ["META_TRACK_NUMBER_MISSING", "ARTWORK_MISSING", "NOPE"])
def test_invalid_or_track_number_issue_is_rejected(report_file, spies, bad):
    with pytest.raises(SystemExit) as e:
        _run(report_file, "--metadata-repair-only", "--issue", bad, "--apply")
    assert e.value.code == 2
    assert spies["mb"] == [] and spies["l1"] == []


def test_requires_report_and_apply(spies):
    with pytest.raises(SystemExit) as e:
        lr.main(["--metadata-repair-only", "--apply"])
    assert e.value.code == 2


def test_requires_apply_or_dry_run(report_file, spies):
    with pytest.raises(SystemExit) as e:
        _run(report_file, "--metadata-repair-only")
    assert e.value.code == 2


def test_level_metadata_repair_requires_flag(report_file, spies):
    with pytest.raises(SystemExit) as e:
        _run(report_file, "--level", "METADATA_REPAIR", "--apply")
    assert e.value.code == 2
    assert spies["mb"] == []


def test_other_level_with_flag_is_rejected(report_file, spies):
    with pytest.raises(SystemExit) as e:
        _run(report_file, "--level", "EXTERNAL_METADATA", "--metadata-repair-only", "--apply")
    assert e.value.code == 2


def test_legacy_external_metadata_unchanged_and_verifies(report_file, spies):
    _run(report_file, "--level", "EXTERNAL_METADATA", "--apply")

    assert spies["mb"] == [(sorted(MB_CODES), None)]
    assert spies["verify"] == 1


def test_legacy_issue_without_flag_has_no_only_codes(report_file, spies):
    _run(report_file, "--issue", "META_ISRC_MISSING", "--apply")

    assert spies["mb"] == [(["META_ISRC_MISSING"], None)]
    assert spies["verify"] == 1


def test_default_apply_runs_no_external_metadata(report_file, spies):
    _run(report_file, "--apply")

    assert spies["mb"] == []
