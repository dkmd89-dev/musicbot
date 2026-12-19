# -*- coding: utf-8 -*-
"""GET /api/v1/library/repair-plan/metadata und POST /api/v1/jobs/repair-metadata.

Echte Router + echter repair_service; nur der Subprozess
(doctor_runner.run_metadata_repair) ist gefaked. Alle Health-Scan-Wege
(run_library_scan, run_health_scan, build_repair_plan) loesen bei Aufruf
einen Testfehler aus."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import pytest_asyncio

import services.library_repair.repair_service as rs
from config import Config
from services.access_control import AccessLevel
from services.library_repair.doctor_runner import DoctorRepairResult

MB_CODES = ["META_MB_RECORDING_MISSING", "META_MB_RELEASE_MISSING", "META_ISRC_MISSING"]
_SAME_ORIGIN = {"Origin": "http://testserver"}


def _now_iso(hours_ago=0):
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()


def _issue(code, n, **kw):
    base = {
        "issue_code": code, "severity": "WARNING", "scope": "file",
        "path": f"A/Album/{n:02d} - t{n}.m4a", "artist": "A", "album": "Album",
        "title": f"t{n}", "message": code, "related_files": [], "details": {},
    }
    base.update(kw)
    return base


def _report(issues, completed_at):
    return {
        "scan": {"completed_at": completed_at}, "library": {"root": "/lib"},
        "health": {"score": 90.0}, "statistics": {}, "issues": issues,
    }


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: True))

    def _forbidden(*a, **k):
        raise AssertionError("Health-Scan darf im Metadaten-Ablauf nicht laufen")

    import control_center.routers.health as health_router
    import control_center.routers.repair as repair_router

    monkeypatch.setattr(repair_router, "run_library_scan", _forbidden)
    monkeypatch.setattr(health_router, "run_library_scan", _forbidden)
    monkeypatch.setattr(rs, "run_health_scan", _forbidden)
    monkeypatch.setattr(rs, "build_repair_plan", _forbidden)
    return tmp_path


def _store(tmp_path, report):
    (tmp_path / "library_health_report.json").write_text(json.dumps(report), encoding="utf-8")


@pytest_asyncio.fixture
async def client_factory():
    from control_center.app import create_app
    from control_center.dependencies import get_current_access_level

    clients = []

    def make(level=None):
        app = create_app()
        if level is not None:
            app.dependency_overrides[get_current_access_level] = lambda: level
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        clients.append(c)
        return c

    yield make
    for c in clients:
        await c.aclose()


@pytest_asyncio.fixture
async def client(client_factory):
    return client_factory()


# ── Preview ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_preview_uses_stored_report_without_scan(client, _env):
    done = _now_iso(1)
    _store(_env, _report(
        [_issue(c, i) for i, c in enumerate(MB_CODES)] + [_issue("META_ISRC_MISSING", 7)]
        + [_issue("META_TRACK_NUMBER_MISSING", 8, scope="album"), _issue("META_ARTIST_MISSING", 9)],
        done,
    ))

    r = await client.get("/api/v1/library/repair-plan/metadata")

    assert r.status_code == 200
    body = r.json()
    assert body["report_scanned_at"] == done and body["stale"] is False
    assert body["total"] == 4
    assert body["counts_by_issue_code"] == {
        "META_MB_RECORDING_MISSING": 1, "META_MB_RELEASE_MISSING": 1, "META_ISRC_MISSING": 2,
    }
    c = body["candidates"][0]
    assert {"issue_code", "severity", "artist", "title", "path"} <= set(c)
    assert {x["issue_code"] for x in body["candidates"]} <= set(MB_CODES)


@pytest.mark.asyncio
async def test_preview_fills_artist_title_from_report_files_section(client, _env):
    # Reale Report-Form: META_MB_RELEASE_MISSING-Issues tragen artist/title = null,
    # die Tags stehen im `files`-Abschnitt (Schluessel relative_path).
    issues = [
        _issue("META_MB_RELEASE_MISSING", 1, path="Zig/2022 - Alb/13 - Muss weh tun.m4a", artist=None, title=None, album=None),
        _issue("META_MB_RELEASE_MISSING", 2, path="Zig/2022 - Alb/05 - Nur Pfad.m4a", artist=None, title=None, album=None),
        _issue("META_MB_RELEASE_MISSING", 3, path="Zig/2022 - Alb/06 - Ohne Eintrag.m4a", artist=None, title=None, album=None),
    ]
    report = _report(issues, _now_iso(1))
    report["files"] = [
        {"relative_path": "Zig/2022 - Alb/13 - Muss weh tun.m4a", "filename": "13 - Muss weh tun.m4a",
         "artist": "1986zig", "title": "Muss weh tun", "artist_directory": "Zig"},
        {"relative_path": "Zig/2022 - Alb/05 - Nur Pfad.m4a", "filename": "05 - Nur Pfad.m4a",
         "artist": None, "title": None, "artist_directory": "Zig"},
    ]
    _store(_env, report)

    body = (await client.get("/api/v1/library/repair-plan/metadata")).json()
    by_path = {c["path"]: c for c in body["candidates"]}

    tagged = by_path["Zig/2022 - Alb/13 - Muss weh tun.m4a"]
    assert (tagged["artist"], tagged["title"]) == ("1986zig", "Muss weh tun")
    derived = by_path["Zig/2022 - Alb/05 - Nur Pfad.m4a"]
    assert (derived["artist"], derived["title"]) == ("Zig", "Nur Pfad")
    # Ohne files-Eintrag bleibt es ehrlich leer (UI zeigt "nicht im Report").
    missing = by_path["Zig/2022 - Alb/06 - Ohne Eintrag.m4a"]
    assert missing["artist"] is None and missing["title"] is None


@pytest.mark.asyncio
async def test_preview_missing_report_is_404_in_standard_error_format(client):
    r = await client.get("/api/v1/library/repair-plan/metadata")

    assert r.status_code == 404
    assert r.json()["error"]["code"] == "LIBRARY_REPORT_MISSING"


@pytest.mark.asyncio
async def test_preview_flags_stale_report(client, _env):
    _store(_env, _report([_issue("META_ISRC_MISSING", 1)], _now_iso(48)))

    body = (await client.get("/api/v1/library/repair-plan/metadata")).json()

    assert body["stale"] is True and body["total"] == 1


@pytest.mark.asyncio
async def test_preview_hides_resolved_and_accepted(client, _env):
    from services.library_health.findings import FindingsRegistry, generate_finding_id

    issues = [_issue("META_ISRC_MISSING", 1), _issue("META_MB_RELEASE_MISSING", 2),
              _issue("META_MB_RELEASE_MISSING", 3, finding_status="RESOLVED")]
    _store(_env, _report(issues, _now_iso()))
    reg = FindingsRegistry(rs._findings_registry_path())
    reg.merge_scan_issues(issues, scanned_at=_now_iso())
    reg.review_finding(generate_finding_id(issues[0]), "FALSE_POSITIVE", reviewed_by="t", note="x")
    reg.save()

    body = (await client.get("/api/v1/library/repair-plan/metadata")).json()

    assert [c["issue_code"] for c in body["candidates"]] == ["META_MB_RELEASE_MISSING"]
    assert body["counts_by_issue_code"]["META_ISRC_MISSING"] == 0


@pytest.mark.asyncio
async def test_preview_without_candidates(client, _env):
    _store(_env, _report([], _now_iso()))

    body = (await client.get("/api/v1/library/repair-plan/metadata")).json()

    assert body["total"] == 0 and body["candidates"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("level", [AccessLevel.USER, AccessLevel.MODERATOR])
async def test_preview_requires_admin(client_factory, _env, level):
    r = await client_factory(level).get("/api/v1/library/repair-plan/metadata")
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_preview_requires_authentication(client_factory, monkeypatch):
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: False))
    r = await client_factory().get("/api/v1/library/repair-plan/metadata")
    assert r.status_code == 401


# ── Job ─────────────────────────────────────────────────────────────────


class _Fake:
    def __init__(self, tmp, exit_code=0, error=None):
        self.tmp, self.exit_code, self.error = tmp, exit_code, error
        self.calls = []

    async def __call__(self, report_path, issue_code=None, **kw):
        self.calls.append((json.loads(open(report_path, encoding="utf-8").read()), issue_code))
        snap = self.calls[-1][0]
        with open(self.tmp / rs.JOURNAL_FILENAME, "a", encoding="utf-8") as f:
            for i in snap["issues"]:
                f.write(json.dumps({
                    "file": i["path"], "issue_code": i["issue_code"], "status": "SUCCESS",
                    "sha256_before": "a", "sha256_after": "b",
                }) + "\n")
        return DoctorRepairResult(exit_code=self.exit_code, error_message=self.error, stdout_tail="out")


async def _wait(client, job_id):
    for _ in range(100):
        body = (await client.get(f"/api/v1/jobs/{job_id}")).json()
        if body["status"] in ("SUCCEEDED", "FAILED"):
            return body
        await asyncio.sleep(0.02)
    raise AssertionError("Job endet nicht")


async def _start(client, scanned_at, issue_code=None, headers=_SAME_ORIGIN):
    payload = {"report_scanned_at": scanned_at}
    if issue_code is not None:
        payload["issue_code"] = issue_code
    return await client.post("/api/v1/jobs/repair-metadata", json=payload, headers=headers)


@pytest.mark.asyncio
async def test_job_succeeds_all_types_without_scan(client, _env, monkeypatch):
    done = _now_iso(1)
    _store(_env, _report([_issue(c, i) for i, c in enumerate(MB_CODES)], done))
    fake = _Fake(_env)
    monkeypatch.setattr(rs, "run_metadata_repair", fake)

    r = await _start(client, done)

    assert r.status_code == 200 and r.json()["kind"] == "repair_metadata"
    body = await _wait(client, r.json()["job_id"])
    assert body["status"] == "SUCCEEDED"
    res = body["result"]
    assert res["candidates_total"] == 3 and res["success"] == 3
    assert res["exit_code"] == 0 and res["health_scan_triggered"] is False
    assert len(res["changed_files"]) == 3 and res["repair_id"]
    assert "Health-Scan" in res["note"]
    assert fake.calls[0][1] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("code", MB_CODES)
async def test_job_single_type_reaches_subprocess_layer(client, _env, monkeypatch, code):
    done = _now_iso()
    _store(_env, _report([_issue(c, i) for i, c in enumerate(MB_CODES)], done))
    fake = _Fake(_env)
    monkeypatch.setattr(rs, "run_metadata_repair", fake)

    body = await _wait(client, (await _start(client, done, code)).json()["job_id"])

    assert body["status"] == "SUCCEEDED" and body["result"]["issue_code"] == code
    snap, issue_code = fake.calls[0]
    assert issue_code == code
    assert [i["issue_code"] for i in snap["issues"]] == [code]


@pytest.mark.asyncio
async def test_job_rejects_invalid_issue_code_server_side(client, _env, monkeypatch):
    fake = _Fake(_env)
    monkeypatch.setattr(rs, "run_metadata_repair", fake)

    r = await _start(client, _now_iso(), "META_TRACK_NUMBER_MISSING")

    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_ISSUE_CODE"
    assert fake.calls == []


@pytest.mark.asyncio
async def test_job_no_candidates_is_succeeded_skipped(client, _env, monkeypatch):
    done = _now_iso()
    _store(_env, _report([], done))
    fake = _Fake(_env)
    monkeypatch.setattr(rs, "run_metadata_repair", fake)

    body = await _wait(client, (await _start(client, done)).json()["job_id"])

    assert body["status"] == "SUCCEEDED" and body["result"]["status"] == "SKIPPED"
    assert fake.calls == []


@pytest.mark.asyncio
async def test_job_failed_subprocess(client, _env, monkeypatch):
    done = _now_iso()
    _store(_env, _report([_issue("META_ISRC_MISSING", 1)], done))

    async def _boom(report_path, issue_code=None, **kw):
        return DoctorRepairResult(exit_code=None, error_message="Subprozess konnte nicht gestartet werden: x")

    monkeypatch.setattr(rs, "run_metadata_repair", _boom)

    body = await _wait(client, (await _start(client, done)).json()["job_id"])

    assert body["status"] == "FAILED" and "nicht gestartet" in body["error"]
    assert body["result"]["status"] == "FAILED"


@pytest.mark.asyncio
async def test_job_fails_when_repair_lock_held(client, _env, monkeypatch):
    done = _now_iso()
    _store(_env, _report([_issue("META_ISRC_MISSING", 1)], done))
    rs.acquire_repair_lock()
    fake = _Fake(_env)
    monkeypatch.setattr(rs, "run_metadata_repair", fake)

    body = await _wait(client, (await _start(client, done)).json()["job_id"])

    assert body["status"] == "FAILED" and "bereits eine Reparatur" in body["error"]
    assert fake.calls == []


@pytest.mark.asyncio
async def test_job_fails_when_report_changed_since_preview(client, _env, monkeypatch):
    _store(_env, _report([_issue("META_ISRC_MISSING", 1)], _now_iso()))
    fake = _Fake(_env)
    monkeypatch.setattr(rs, "run_metadata_repair", fake)

    body = await _wait(client, (await _start(client, "2020-01-01T00:00:00+00:00")).json()["job_id"])

    assert body["status"] == "FAILED" and "Vorschau aktualisieren" in body["error"]
    assert fake.calls == []


@pytest.mark.asyncio
async def test_job_fails_when_report_missing(client, monkeypatch):
    fake = _Fake(None)
    monkeypatch.setattr(rs, "run_metadata_repair", fake)

    body = await _wait(client, (await _start(client, _now_iso())).json()["job_id"])

    assert body["status"] == "FAILED" and "Health-Report" in body["error"]


@pytest.mark.asyncio
async def test_job_rejected_without_origin_header(client, _env):
    r = await _start(client, _now_iso(), headers={})

    assert r.status_code == 403 and r.json()["error"]["code"] == "ORIGIN_CHECK_FAILED"


@pytest.mark.asyncio
@pytest.mark.parametrize("level", [AccessLevel.USER, AccessLevel.MODERATOR])
async def test_job_requires_admin(client_factory, level):
    r = await _start(client_factory(level), _now_iso())
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_job_rejects_empty_report_timestamp(client):
    r = await _start(client, "   ")
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_preview_never_offers_track_number_finding(client, _env):
    _store(_env, _report(
        [_issue("META_TRACK_NUMBER_MISSING", 1, details={"album_context": False}),
         _issue("META_ISRC_MISSING", 2)],
        _now_iso(1),
    ))

    body = (await client.get("/api/v1/library/repair-plan/metadata")).json()

    assert body["total"] == 1
    assert "META_TRACK_NUMBER_MISSING" not in body["counts_by_issue_code"]
    assert [c["issue_code"] for c in body["candidates"]] == ["META_ISRC_MISSING"]
