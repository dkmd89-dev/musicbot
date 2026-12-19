# -*- coding: utf-8 -*-
"""scripts/library_repair.py --level COVER --cover-artwork-only (Control-
Center-Cover-Reiter): nur apply_cover_repairs() fuer die vier ARTWORK_*-Codes,
kein Album-Cover-Unify, kein Verification-Health-Scan. Rueckwaertskompatibel
zu bisherigem --level COVER / --issue ARTWORK_*; Default-`--apply` fuehrt
weiterhin keine Cover-Reparatur aus.

Testet das echte CLI-main(); Executoren, Cover-Fetcher, Verification-Scan und
Navidrome-Trigger sind Spione/Fakes (kein Datei-/Netzwerk-I/O)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

MODULE_PATH = Path(__file__).resolve().parent.parent / "scripts" / "library_repair.py"
_spec = importlib.util.spec_from_file_location("library_repair_cli_cover_only", MODULE_PATH)
lr = importlib.util.module_from_spec(_spec)
sys.modules["library_repair_cli_cover_only"] = lr
_spec.loader.exec_module(lr)

ARTWORK_CODES = [
    "ARTWORK_MISSING", "ARTWORK_INVALID", "ARTWORK_LOW_RESOLUTION", "ARTWORK_NON_SQUARE",
]


def _issue(code, n, scope="file"):
    return {
        "issue_code": code, "severity": "WARNING", "scope": scope,
        "path": f"A/Album/{n:02d} - t{n}.m4a", "artist": "A", "album": "Album",
        "title": f"t{n}", "message": code,
    }


_REPORT = {
    "library": {"root": "/fake/library"},
    "health": {"score": 90.0},
    "scan": {"completed_at": "2026-12-19T10:00:00+00:00"},
    "statistics": {"issues_by_code": {}},
    "issues": [_issue(c, i) for i, c in enumerate(ARTWORK_CODES)]
    + [_issue("ALBUM_COVER_INCONSISTENT", 9, scope="album")],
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
    calls = {"cover": [], "album": 0, "verify": 0}

    def _cover(candidates, *a, **k):
        calls["cover"].append(sorted(c.issue_code for c in candidates))
        return []

    def _album(*a, **k):
        calls["album"] += 1
        return []

    def _verify(*a, **k):
        calls["verify"] += 1
        return 0

    monkeypatch.setattr(executor, "apply_cover_repairs", _cover)
    monkeypatch.setattr(executor, "apply_album_cover_unify", _album)
    monkeypatch.setattr(lr, "_verification_scan", _verify)
    monkeypatch.setattr(lr, "_build_cover_fetcher", lambda *a, **k: object())
    monkeypatch.setattr(lr, "_trigger_navidrome_scan", lambda *a, **k: None)
    return calls


def _run(report_file, *extra):
    return lr.main(["--report", str(report_file), "--library", "/fake/library", *extra])


def test_cover_artwork_only_runs_all_four_types_without_album_unify_or_scan(report_file, spies):
    assert _run(report_file, "--level", "COVER", "--cover-artwork-only", "--apply") == 0

    assert spies["cover"] == [sorted(ARTWORK_CODES)]
    assert spies["album"] == 0
    assert spies["verify"] == 0


@pytest.mark.parametrize("code", ARTWORK_CODES)
def test_cover_artwork_only_with_issue_processes_only_that_type(report_file, spies, code):
    assert _run(
        report_file, "--level", "COVER", "--cover-artwork-only", "--issue", code, "--apply",
    ) == 0

    assert spies["cover"] == [[code]]
    assert spies["album"] == 0
    assert spies["verify"] == 0


def test_cover_artwork_only_requires_level_cover(report_file, spies):
    with pytest.raises(SystemExit) as e:
        _run(report_file, "--cover-artwork-only", "--apply")
    assert e.value.code == 2
    with pytest.raises(SystemExit) as e:
        _run(report_file, "--level", "SAFE_AUTOMATIC", "--cover-artwork-only", "--apply")
    assert e.value.code == 2
    assert spies["cover"] == []


def test_cover_artwork_only_rejects_non_artwork_issue(report_file, spies):
    with pytest.raises(SystemExit) as e:
        _run(
            report_file, "--level", "COVER", "--cover-artwork-only",
            "--issue", "ALBUM_COVER_INCONSISTENT", "--apply",
        )
    assert e.value.code == 2
    assert spies["album"] == 0


def test_legacy_level_cover_still_runs_album_unify_and_verification(report_file, spies):
    _run(report_file, "--level", "COVER", "--apply")

    assert spies["cover"] == [sorted(ARTWORK_CODES)]
    assert spies["album"] == 1
    assert spies["verify"] == 1


def test_legacy_issue_artwork_still_verifies_and_skips_album_unify(report_file, spies):
    _run(report_file, "--issue", "ARTWORK_MISSING", "--apply")

    assert spies["cover"] == [["ARTWORK_MISSING"]]
    assert spies["album"] == 0
    assert spies["verify"] == 1


def test_default_apply_runs_no_cover_repair(report_file, spies):
    _run(report_file, "--apply")

    assert spies["cover"] == []
    assert spies["album"] == 0
