# -*- coding: utf-8 -*-
"""services/library_repair/repair_service.py::execute_metadata_repair() —
Metadaten-Reparatur auf dem GESPEICHERTEN Report, ohne Health-Scan.

doctor_runner.run_metadata_repair() ist gemockt (eigene Tests in
tests/test_doctor_runner_metadata.py); hier wird die Orchestrierung getestet:
Report-Snapshot, Offen-Filter (Report + Registry), Lock, Journal-Fenster,
Run-Record, Aufraeumen."""

from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

import services.library_repair.repair_service as rs
from services.library_health.findings import FindingsRegistry, generate_finding_id
from services.library_repair.doctor_runner import DoctorRepairResult

MB_CODES = ["META_MB_RECORDING_MISSING", "META_MB_RELEASE_MISSING", "META_ISRC_MISSING"]
SCANNED_AT = "2026-12-19T10:00:00+00:00"


def run(coro):
    return asyncio.run(coro)


def _issue(code, n, **kw):
    base = {
        "issue_code": code, "severity": "WARNING", "scope": "file",
        "path": f"A/Album/{n:02d} - t{n}.m4a", "artist": "A", "album": "Album",
        "title": f"t{n}", "message": code, "related_files": [], "details": {},
    }
    base.update(kw)
    return base


def _report(issues, completed_at=SCANNED_AT):
    return {
        "scan": {"completed_at": completed_at}, "library": {"root": "/lib"},
        "health": {"score": 90.0}, "statistics": {}, "issues": issues,
    }


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(rs.Config, "DATA_DIR", tmp_path)
    return tmp_path


@pytest.fixture
def no_health_scan(monkeypatch):
    scan = AsyncMock(side_effect=AssertionError("Health-Scan darf nicht laufen"))
    monkeypatch.setattr(rs, "run_health_scan", scan)
    monkeypatch.setattr(rs, "build_repair_plan", scan)
    return scan


def _store(data_dir, report):
    (data_dir / "library_health_report.json").write_text(json.dumps(report), encoding="utf-8")


def _all_issues():
    return [_issue(c, i) for i, c in enumerate(MB_CODES)]


class _Runner:
    """Fake fuer run_metadata_repair(): merkt sich Aufruf + Snapshot-Inhalt und
    schreibt Journal-Eintraege wie der echte Subprozess."""

    def __init__(self, data_dir, *, statuses=None, exit_code=0, error=None, stderr=""):
        self.data_dir, self.statuses, self.exit_code = data_dir, statuses, exit_code
        self.error, self.stderr = error, stderr
        self.calls = []
        self.snapshot = None
        self.snapshot_path = None

    async def __call__(self, report_path, issue_code=None, **kw):
        self.calls.append((report_path, issue_code))
        self.snapshot_path = report_path
        self.snapshot = json.loads(open(report_path, encoding="utf-8").read())
        lock_held = (self.data_dir / rs.LOCK_FILENAME).exists()
        assert lock_held, "Repair-Lock muss waehrend des Subprozesses gehalten werden"
        jp = self.data_dir / rs.JOURNAL_FILENAME
        with open(jp, "a", encoding="utf-8") as f:
            for i, issue in enumerate(self.snapshot["issues"]):
                status = (self.statuses or ["SUCCESS"] * 99)[i]
                f.write(json.dumps({
                    "file": issue["path"], "issue_code": issue["issue_code"],
                    "status": status, "sha256_before": "a", "sha256_after": "b",
                }) + "\n")
        return DoctorRepairResult(
            exit_code=self.exit_code, stderr_tail=self.stderr, error_message=self.error,
        )


def test_all_types_use_stored_report_snapshot_without_health_scan(data_dir, monkeypatch, no_health_scan):
    _store(data_dir, _report(_all_issues()))
    runner = _Runner(data_dir)
    monkeypatch.setattr(rs, "run_metadata_repair", runner)

    result = run(rs.execute_metadata_repair(report_scanned_at=SCANNED_AT, triggered_by="t"))

    assert runner.calls[0][1] is None
    assert sorted(i["issue_code"] for i in runner.snapshot["issues"]) == sorted(MB_CODES)
    assert result.status == "SUCCESS" and result.candidates_total == 3 and result.success == 3
    assert sorted(result.changed_files) == sorted(i["path"] for i in _all_issues())
    assert "nächsten manuell gestarteten Health-Scan" in result.note
    no_health_scan.assert_not_called()


@pytest.mark.parametrize("code", MB_CODES)
def test_single_type_keeps_issue_code_and_snapshot_has_only_that_type(data_dir, monkeypatch, no_health_scan, code):
    _store(data_dir, _report(_all_issues()))
    runner = _Runner(data_dir)
    monkeypatch.setattr(rs, "run_metadata_repair", runner)

    result = run(rs.execute_metadata_repair(
        report_scanned_at=SCANNED_AT, issue_code=code, triggered_by="t",
    ))

    assert runner.calls[0][1] == code
    assert [i["issue_code"] for i in runner.snapshot["issues"]] == [code]
    assert result.candidates_total == 1 and result.issue_code == code


def test_invalid_issue_code_rejected_before_lock_or_subprocess(data_dir, monkeypatch):
    runner = _Runner(data_dir)
    monkeypatch.setattr(rs, "run_metadata_repair", runner)

    for bad in ("META_TRACK_NUMBER_MISSING", "GENRE_INVALID", "mbcode_missing"):
        with pytest.raises(rs.InvalidMetadataIssueCodeError):
            run(rs.execute_metadata_repair(report_scanned_at=SCANNED_AT, issue_code=bad, triggered_by="t"))
    assert runner.calls == []
    assert not (data_dir / rs.LOCK_FILENAME).exists()


def test_only_open_mbcode_candidates_are_used(data_dir, monkeypatch):
    issues = _all_issues() + [
        _issue("META_ISRC_MISSING", 10, finding_status="RESOLVED"),
        _issue("META_MB_RELEASE_MISSING", 11, finding_status="FALSE_POSITIVE"),
        _issue("META_ISRC_MISSING", 12, finding_status="OPEN"),
        _issue("META_TRACK_NUMBER_MISSING", 13, scope="album"),
        _issue("META_ARTIST_MISSING", 14),
    ]
    _store(data_dir, _report(issues))
    runner = _Runner(data_dir)
    monkeypatch.setattr(rs, "run_metadata_repair", runner)

    result = run(rs.execute_metadata_repair(report_scanned_at=SCANNED_AT, triggered_by="t"))

    paths = sorted(i["path"] for i in runner.snapshot["issues"])
    assert paths == sorted([i["path"] for i in _all_issues()] + [issues[5]["path"]])
    assert result.candidates_total == 4


def test_finding_accepted_after_scan_is_excluded_via_registry(data_dir, monkeypatch):
    issues = _all_issues()
    _store(data_dir, _report(issues))
    registry = FindingsRegistry(rs._findings_registry_path())
    registry.merge_scan_issues(issues, scanned_at="2026-12-19T10:00:00Z")
    fid = generate_finding_id(issues[0])
    registry.review_finding(fid, "FALSE_POSITIVE", reviewed_by="t", note="ok")
    registry.save()
    runner = _Runner(data_dir)
    monkeypatch.setattr(rs, "run_metadata_repair", runner)

    run(rs.execute_metadata_repair(report_scanned_at=SCANNED_AT, triggered_by="t"))

    assert issues[0]["path"] not in [i["path"] for i in runner.snapshot["issues"]]
    assert len(runner.snapshot["issues"]) == 2


def test_registry_is_only_read_never_resolved(data_dir, monkeypatch):
    issues = _all_issues()
    _store(data_dir, _report(issues))
    registry = FindingsRegistry(rs._findings_registry_path())
    registry.merge_scan_issues(issues, scanned_at="2026-12-19T10:00:00Z")
    registry.save()
    before = rs._findings_registry_path().read_bytes()
    monkeypatch.setattr(rs, "run_metadata_repair", _Runner(data_dir))

    run(rs.execute_metadata_repair(report_scanned_at=SCANNED_AT, triggered_by="t"))

    assert rs._findings_registry_path().read_bytes() == before


def test_missing_report_is_controlled_error_and_releases_lock(data_dir, monkeypatch, no_health_scan):
    runner = _Runner(data_dir)
    monkeypatch.setattr(rs, "run_metadata_repair", runner)

    with pytest.raises(rs.CoverReportMissingError):
        run(rs.execute_metadata_repair(report_scanned_at=SCANNED_AT, triggered_by="t"))

    assert runner.calls == []
    assert not (data_dir / rs.LOCK_FILENAME).exists()


def test_changed_report_timestamp_prevents_execution(data_dir, monkeypatch):
    _store(data_dir, _report(_all_issues(), completed_at="2026-12-20T00:00:00+00:00"))
    runner = _Runner(data_dir)
    monkeypatch.setattr(rs, "run_metadata_repair", runner)

    with pytest.raises(rs.CoverReportChangedError):
        run(rs.execute_metadata_repair(report_scanned_at=SCANNED_AT, triggered_by="t"))

    assert runner.calls == []
    assert not (data_dir / rs.LOCK_FILENAME).exists()


def test_no_candidates_is_skipped_without_subprocess(data_dir, monkeypatch):
    _store(data_dir, _report([_issue("META_ARTIST_MISSING", 1)]))
    runner = _Runner(data_dir)
    monkeypatch.setattr(rs, "run_metadata_repair", runner)

    result = run(rs.execute_metadata_repair(report_scanned_at=SCANNED_AT, triggered_by="t"))

    assert result.status == "SKIPPED" and result.candidates_total == 0
    assert runner.calls == []


def test_lock_already_held_raises_and_keeps_foreign_lock(data_dir, monkeypatch):
    _store(data_dir, _report(_all_issues()))
    rs.acquire_repair_lock()
    runner = _Runner(data_dir)
    monkeypatch.setattr(rs, "run_metadata_repair", runner)

    with pytest.raises(rs.RepairAlreadyRunningError):
        run(rs.execute_metadata_repair(report_scanned_at=SCANNED_AT, triggered_by="t"))

    assert runner.calls == []
    assert (data_dir / rs.LOCK_FILENAME).exists()  # fremder Lock bleibt unangetastet


def test_journal_window_and_run_record(data_dir, monkeypatch):
    _store(data_dir, _report(_all_issues()))
    (data_dir / rs.JOURNAL_FILENAME).write_text(
        json.dumps({"file": "old.m4a", "status": "SUCCESS"}) + "\n", encoding="utf-8",
    )
    monkeypatch.setattr(rs, "run_metadata_repair", _Runner(
        data_dir, statuses=["SUCCESS", "FAILED", "UNRESOLVED"],
    ))

    result = run(rs.execute_metadata_repair(report_scanned_at=SCANNED_AT, triggered_by="control_center:1"))

    assert (result.success, result.skipped, result.failed, result.unresolved) == (1, 0, 1, 1)
    assert "old.m4a" not in result.affected_files
    history = rs.load_repair_history()
    assert history[0]["level"] == "METADATA" and history[0]["repair_id"] == result.repair_id
    assert history[0]["triggered_by"] == "control_center:1"
    assert history[0]["resolved_finding_ids"] == []


def test_snapshot_file_removed_on_success_and_on_error(data_dir, monkeypatch):
    _store(data_dir, _report(_all_issues()))
    ok = _Runner(data_dir)
    monkeypatch.setattr(rs, "run_metadata_repair", ok)
    run(rs.execute_metadata_repair(report_scanned_at=SCANNED_AT, triggered_by="t"))
    assert not ok.snapshot_path.exists()

    class _Boom(_Runner):
        async def __call__(self, report_path, issue_code=None, **kw):
            self.snapshot_path = report_path
            raise RuntimeError("boom")

    boom = _Boom(data_dir)
    monkeypatch.setattr(rs, "run_metadata_repair", boom)
    with pytest.raises(RuntimeError):
        run(rs.execute_metadata_repair(report_scanned_at=SCANNED_AT, triggered_by="t"))
    assert not boom.snapshot_path.exists()
    assert not (data_dir / rs.LOCK_FILENAME).exists()
    assert list(data_dir.glob("metadata_repair_report_*.json")) == []


def test_subprocess_crash_without_journal_is_failed(data_dir, monkeypatch):
    _store(data_dir, _report(_all_issues()))

    class _Crash(_Runner):
        async def __call__(self, report_path, issue_code=None, **kw):
            return DoctorRepairResult(exit_code=3, stderr_tail="kaputt")

    monkeypatch.setattr(rs, "run_metadata_repair", _Crash(data_dir))

    result = run(rs.execute_metadata_repair(report_scanned_at=SCANNED_AT, triggered_by="t"))

    assert result.status == "FAILED" and "kaputt" in result.error_message
    assert result.exit_code == 3


def test_timeout_is_failed(data_dir, monkeypatch):
    _store(data_dir, _report(_all_issues()))

    async def _timeout(report_path, issue_code=None, **kw):
        return DoctorRepairResult(exit_code=None, timed_out=True, error_message="Timeout nach 1s")

    monkeypatch.setattr(rs, "run_metadata_repair", _timeout)

    result = run(rs.execute_metadata_repair(report_scanned_at=SCANNED_AT, triggered_by="t"))

    assert result.status == "FAILED" and "Timeout" in result.error_message
