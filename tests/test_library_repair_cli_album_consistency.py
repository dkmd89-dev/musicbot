# -*- coding: utf-8 -*-
"""scripts/library_repair.py --album-consistency-only (Control-Center-Reiter
"Album-Konsistenz"): genau ein Album-Code, kein ARTWORK_*, kein Verification-
Scan; Release-ID nur mit --release-id. Executoren sind Spione (kein I/O)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

MODULE_PATH = Path(__file__).resolve().parent.parent / "scripts" / "library_repair.py"
_spec = importlib.util.spec_from_file_location("library_repair_cli_album", MODULE_PATH)
lr = importlib.util.module_from_spec(_spec)
sys.modules["library_repair_cli_album"] = lr
_spec.loader.exec_module(lr)

COVER = "ALBUM_COVER_INCONSISTENT"
REL = "ALBUM_RELEASE_ID_INCONSISTENT"
RID_A = "11111111-1111-4111-8111-111111111111"
RID_B = "22222222-2222-4222-8222-222222222222"
FILES = [f"A/2020 - Alb/0{i} - t{i}.m4a" for i in (1, 2, 3)]


def _album_issue(code):
    return {
        "issue_code": code, "severity": "INFO", "scope": "album", "path": None,
        "artist": "A", "album": "2020 - Alb", "title": None, "message": code,
        "finding_status": "OPEN", "related_files": FILES, "details": {},
    }


def _artwork_issue():
    return {
        "issue_code": "ARTWORK_MISSING", "severity": "WARNING", "scope": "file",
        "path": FILES[0], "artist": "A", "album": "2020 - Alb", "title": "t1",
        "message": "x", "finding_status": "OPEN", "related_files": [], "details": {},
    }


_REPORT = {
    "library": {"root": "/fake/library"},
    "health": {"score": 90.0},
    "scan": {"completed_at": "2026-12-19T10:00:00+00:00"},
    "statistics": {"issues_by_code": {}},
    "issues": [_album_issue(COVER), _album_issue(REL), _artwork_issue()],
    "files": [
        {"relative_path": FILES[0], "mb_release_id": RID_A},
        {"relative_path": FILES[1], "mb_release_id": RID_A},
        {"relative_path": FILES[2], "mb_release_id": RID_B},
    ],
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
    calls = {"cover": [], "unify": [], "release": [], "artwork": 0, "verify": 0}

    def _unify(cands, *a, **k):
        calls["unify"].append(sorted(c.issue_code for c in cands))
        return []

    def _release(cands, library_root, journal, release_id, expected, **k):
        calls["release"].append((sorted(c.issue_code for c in cands), release_id, dict(expected)))
        return []

    def _artwork(*a, **k):
        calls["artwork"] += 1
        return []

    def _verify(*a, **k):
        calls["verify"] += 1
        return 0

    monkeypatch.setattr(executor, "apply_album_cover_unify", _unify)
    monkeypatch.setattr(executor, "apply_release_id_unify", _release)
    monkeypatch.setattr(executor, "apply_cover_repairs", _artwork)
    monkeypatch.setattr(lr, "_verification_scan", _verify)
    monkeypatch.setattr(lr, "_build_cover_fetcher", lambda *a, **k: object())
    monkeypatch.setattr(lr, "_trigger_navidrome_scan", lambda *a, **k: None)
    return calls


def _run(report_file, *extra):
    return lr.main(["--report", str(report_file), "--library", "/fake/library", *extra])


def test_cover_mode_runs_only_album_unify_without_verification(report_file, spies):
    assert _run(report_file, "--album-consistency-only", "--issue", COVER, "--apply") == 0

    assert spies["unify"] == [[COVER]]
    assert spies["release"] == [] and spies["artwork"] == 0
    assert spies["verify"] == 0


def test_release_mode_passes_release_id_and_report_ids(report_file, spies):
    assert _run(
        report_file, "--album-consistency-only", "--issue", REL,
        "--release-id", RID_A, "--apply",
    ) == 0

    assert spies["release"] == [(
        [REL], RID_A, {FILES[0]: RID_A, FILES[1]: RID_A, FILES[2]: RID_B},
    )]
    assert spies["unify"] == [] and spies["artwork"] == 0
    assert spies["verify"] == 0


def test_release_issue_is_never_executed_without_the_flag(report_file, spies):
    _run(report_file, "--issue", REL, "--apply")

    assert spies["release"] == []


@pytest.mark.parametrize(
    "extra",
    [
        ["--issue", "ARTWORK_MISSING"],
        ["--issue", "META_ISRC_MISSING"],
        [],  # --issue fehlt
        ["--issue", REL],  # --release-id fehlt
        ["--issue", COVER, "--release-id", RID_A],  # ID bei Cover verboten
        ["--issue", REL, "--release-id", "kein-mbid"],
        ["--issue", COVER, "--level", "COVER"],
        ["--issue", COVER, "--cover-artwork-only"],
        ["--issue", COVER, "--metadata-repair-only"],
    ],
)
def test_invalid_combinations_are_rejected(report_file, spies, extra):
    with pytest.raises(SystemExit) as e:
        _run(report_file, "--album-consistency-only", *extra, "--apply")
    assert e.value.code == 2
    assert spies["unify"] == [] and spies["release"] == [] and spies["artwork"] == 0


def test_release_id_without_mode_flag_is_rejected(report_file, spies):
    with pytest.raises(SystemExit) as e:
        _run(report_file, "--issue", REL, "--release-id", RID_A, "--apply")
    assert e.value.code == 2


def test_requires_report_and_apply(spies):
    with pytest.raises(SystemExit) as e:
        lr.main(["--album-consistency-only", "--issue", COVER, "--apply"])
    assert e.value.code == 2


def test_requires_apply_or_dry_run(report_file, spies):
    with pytest.raises(SystemExit) as e:
        _run(report_file, "--album-consistency-only", "--issue", COVER)
    assert e.value.code == 2


def test_legacy_cover_issue_without_flag_still_verifies(report_file, spies):
    _run(report_file, "--issue", COVER, "--apply")

    assert spies["unify"] == [[COVER]]
    assert spies["verify"] == 1
