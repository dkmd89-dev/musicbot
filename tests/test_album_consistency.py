# -*- coding: utf-8 -*-
"""Album-Konsistenz (Control Center): Vorschau- und Job-Endpunkte fuer
ALBUM_COVER_INCONSISTENT und ALBUM_RELEASE_ID_INCONSISTENT.

Echte Router + echter album_consistency-Service; nur der Subprozess
(run_album_consistency_repair), die Tag-/Cover-Leser sind gefaked. Alle
Health-Scan-Wege loesen bei Aufruf einen Testfehler aus."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
import pytest_asyncio

import services.library_repair.album_consistency as ac
import services.library_repair.repair_service as rs
from config import Config
from services.access_control import AccessLevel
from services.library_health.findings import FindingsRegistry, generate_finding_id
from services.library_repair.doctor_runner import DoctorRepairResult

COVER = "ALBUM_COVER_INCONSISTENT"
REL = "ALBUM_RELEASE_ID_INCONSISTENT"
RID_A = "11111111-1111-4111-8111-111111111111"
RID_B = "22222222-2222-4222-8222-222222222222"
RID_FOREIGN = "99999999-9999-4999-8999-999999999999"
ALB = "A/2020 - Alb"
TRACKS = [f"{ALB}/0{i} - t{i}.m4a" for i in (1, 2, 3)]
OTHER = [f"B/2021 - Other/0{i} - o{i}.m4a" for i in (1, 2)]
_SAME_ORIGIN = {"Origin": "http://testserver"}


def _now_iso(hours_ago=0):
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()


def _issue(code, artist="A", album="2020 - Alb", rels=None, **kw):
    base = {
        "issue_code": code, "severity": "INFO", "scope": "album", "path": None,
        "artist": artist, "album": album, "title": None, "message": code,
        "related_files": list(rels if rels is not None else TRACKS),
        "details": {"dimensions": ["300x300", "1400x1400"]} if code == COVER else {"values": [RID_A, RID_B]},
    }
    base.update(kw)
    return base


def _files(ids):
    return [
        {"relative_path": rel, "filename": rel.rsplit("/", 1)[-1], "title": f"t{i}",
         "track_number": i, "mb_release_id": rid}
        for i, (rel, rid) in enumerate(ids.items(), start=1)
    ]


IDS = {TRACKS[0]: RID_A, TRACKS[1]: RID_A, TRACKS[2]: RID_B}
OTHER_IDS = {OTHER[0]: RID_A, OTHER[1]: RID_B}


def _report(issues, completed_at, files=None):
    return {
        "scan": {"completed_at": completed_at}, "library": {"root": "/lib"},
        "health": {"score": 90.0}, "statistics": {}, "issues": issues,
        "files": files if files is not None else _files(IDS) + _files(OTHER_IDS),
    }


COVERS = {
    TRACKS[0]: {"present": True, "decodable": True, "w": 1400, "h": 1400, "sha256": "big"},
    TRACKS[1]: {"present": True, "decodable": True, "w": 300, "h": 300, "sha256": "small"},
    TRACKS[2]: {"present": False, "decodable": False, "w": None, "h": None, "sha256": None},
}


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    lib = tmp_path / "lib"
    for rel in TRACKS + OTHER:
        p = lib / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path / "data")
    (tmp_path / "data").mkdir()
    monkeypatch.setattr(Config, "LIBRARY_DIR", lib)
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: True))

    live = dict(IDS) | dict(OTHER_IDS)
    covers = dict(COVERS)
    import services.library_health.tag_reader as tr

    monkeypatch.setattr(
        tr, "read_tags",
        lambda p: SimpleNamespace(mb_release_id=live.get(str(p.relative_to(lib)))),
    )
    monkeypatch.setattr(
        ac, "_default_artwork_reader",
        lambda p: dict(covers[str(p.relative_to(lib))]),
    )

    def _forbidden(*a, **k):
        raise AssertionError("Health-Scan darf im Album-Konsistenz-Ablauf nicht laufen")

    import control_center.routers.health as health_router
    import control_center.routers.repair as repair_router

    monkeypatch.setattr(repair_router, "run_library_scan", _forbidden)
    monkeypatch.setattr(health_router, "run_library_scan", _forbidden)
    monkeypatch.setattr(rs, "run_health_scan", _forbidden)
    monkeypatch.setattr(rs, "build_repair_plan", _forbidden)
    return SimpleNamespace(data=tmp_path / "data", live=live, covers=covers, lib=lib)


def _store(env, report):
    (env.data / "library_health_report.json").write_text(json.dumps(report), encoding="utf-8")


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


class _Fake:
    """Ersatz fuer den Subprozess: merkt sich Snapshot/Argumente, schreibt
    pro Track einen Journal-Eintrag."""

    def __init__(self, env, exit_code=0, error=None):
        self.env, self.exit_code, self.error, self.calls = env, exit_code, error, []

    async def __call__(self, report_path, issue_code, release_id=None, **kw):
        snap = json.loads(open(report_path, encoding="utf-8").read())
        self.calls.append((snap, issue_code, release_id))
        with open(self.env.data / rs.JOURNAL_FILENAME, "a", encoding="utf-8") as f:
            for rel in snap["issues"][0]["related_files"]:
                f.write(json.dumps({
                    "file": rel, "issue_code": issue_code, "status": "SUCCESS",
                    "before": {"mb_release_id": "x"}, "after": {"mb_release_id": release_id},
                    "sha256_before": "a", "sha256_after": "b",
                }) + "\n")
        return DoctorRepairResult(exit_code=self.exit_code, error_message=self.error, stdout_tail="out")


@pytest.fixture
def fake(_env, monkeypatch):
    f = _Fake(_env)
    monkeypatch.setattr(ac, "run_album_consistency_repair", f)
    return f


async def _wait(client, job_id):
    for _ in range(100):
        body = (await client.get(f"/api/v1/jobs/{job_id}")).json()
        if body["status"] in ("SUCCEEDED", "FAILED"):
            return body
        await asyncio.sleep(0.02)
    raise AssertionError("Job endet nicht")


def _album_id(issue):
    return generate_finding_id(issue)


async def _start_release(client, done, album_id, rid, confirmed=True, headers=_SAME_ORIGIN):
    return await client.post("/api/v1/jobs/repair-album-release-id", headers=headers, json={
        "report_scanned_at": done, "album_id": album_id, "release_id": rid, "confirmed": confirmed,
    })


async def _start_cover(client, done, album_id, sha, confirmed=True, headers=_SAME_ORIGIN):
    return await client.post("/api/v1/jobs/repair-album-cover", headers=headers, json={
        "report_scanned_at": done, "album_id": album_id, "target_sha256": sha, "confirmed": confirmed,
    })


def _two_albums_report(done):
    return _report([
        _issue(COVER), _issue(REL),
        _issue(COVER, artist="B", album="2021 - Other", rels=OTHER),
        _issue(REL, artist="B", album="2021 - Other", rels=OTHER),
        {"issue_code": "ARTWORK_MISSING", "severity": "WARNING", "scope": "file",
         "path": TRACKS[0], "artist": "A", "album": "2020 - Alb", "title": "t1",
         "message": "x", "related_files": [], "details": {}},
    ], done)


# ── Vorschau Release-ID ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_release_preview_groups_tracks_by_id_without_preselection(client, _env):
    done = _now_iso(1)
    _store(_env, _two_albums_report(done))

    r = await client.get("/api/v1/library/repair-plan/album-release-id")

    assert r.status_code == 200
    body = r.json()
    assert body["report_scanned_at"] == done and body["stale"] is False and body["total"] == 2
    a = next(x for x in body["albums"] if x["artist"] == "A")
    assert a["album_id"] == _album_id(_issue(REL))
    assert {g["release_id"]: g["count"] for g in a["groups"]} == {RID_A: 2, RID_B: 1}
    assert [t["release_id"] for t in a["tracks"]] == [RID_A, RID_A, RID_B]
    assert a["tracks_without_id"] == 0
    # keine automatische Auswahl: weder ein Default noch eine Empfehlung
    assert not ({"selected", "recommended", "default", "canonical"} & set(a))
    assert not any({"selected", "recommended", "default"} & set(g) for g in a["groups"])


@pytest.mark.asyncio
async def test_release_preview_marks_tracks_without_id(client, _env):
    done = _now_iso(1)
    ids = dict(IDS) | {TRACKS[2]: None}
    _store(_env, _report([_issue(REL)], done, files=_files(ids)))

    a = (await client.get("/api/v1/library/repair-plan/album-release-id")).json()["albums"][0]

    assert a["tracks_without_id"] == 1 and [g["release_id"] for g in a["groups"]] == [RID_A]


@pytest.mark.asyncio
async def test_release_preview_lists_only_this_code_and_open_findings(client, _env):
    done = _now_iso(1)
    issues = [_issue(REL), _issue(COVER), _issue(REL, artist="B", album="2021 - Other", rels=OTHER)]
    _store(_env, _report(issues, done))
    reg = FindingsRegistry(rs._findings_registry_path())
    reg.merge_scan_issues(issues, scanned_at=done)
    reg.review_finding(generate_finding_id(issues[2]), "FALSE_POSITIVE", reviewed_by="t", note="x")
    reg.save()

    body = (await client.get("/api/v1/library/repair-plan/album-release-id")).json()

    assert [a["artist"] for a in body["albums"]] == ["A"]


# ── Vorschau Cover ──────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_cover_preview_shows_differences_and_target(client, _env):
    done = _now_iso(1)
    _store(_env, _report([_issue(COVER), _issue(REL)], done))

    body = (await client.get("/api/v1/library/repair-plan/album-cover")).json()

    assert body["total"] == 1
    a = body["albums"][0]
    assert a["dimensions"] == ["300x300", "1400x1400"]
    assert a["target"] == {"path": TRACKS[0], "width": 1400, "height": 1400, "sha256": "big"}
    assert [(t["cover"], t["action"]) for t in a["tracks"]] == [
        ("1400x1400", "KEEP"), ("300x300", "UNIFY"), ("fehlt", "UNIFY"),
    ]
    assert a["tracks_to_change"] == 2 and a["can_execute"] is True


@pytest.mark.asyncio
async def test_cover_preview_without_usable_cover_cannot_execute(client, _env):
    done = _now_iso(1)
    for k in _env.covers:
        _env.covers[k] = {"present": False, "decodable": False, "w": None, "h": None, "sha256": None}
    _store(_env, _report([_issue(COVER)], done))

    a = (await client.get("/api/v1/library/repair-plan/album-cover")).json()["albums"][0]

    assert a["target"] is None and a["can_execute"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["album-cover", "album-release-id"])
async def test_preview_missing_report_is_404_and_stale_is_flagged(client, _env, path):
    url = f"/api/v1/library/repair-plan/{path}"
    r = await client.get(url)
    assert r.status_code == 404 and r.json()["error"]["code"] == "LIBRARY_REPORT_MISSING"

    _store(_env, _report([], _now_iso(48)))
    assert (await client.get(url)).json()["stale"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["album-cover", "album-release-id"])
@pytest.mark.parametrize("level", [AccessLevel.USER, AccessLevel.MODERATOR])
async def test_preview_requires_admin(client_factory, path, level):
    assert (await client_factory(level).get(f"/api/v1/library/repair-plan/{path}")).status_code == 403


# ── Job Release-ID ──────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_release_job_runs_only_the_selected_album_without_scan(client, _env, fake):
    done = _now_iso(1)
    _store(_env, _two_albums_report(done))

    r = await _start_release(client, done, _album_id(_issue(REL)), RID_B)

    assert r.status_code == 200 and r.json()["kind"] == "repair_album_release_id"
    body = await _wait(client, r.json()["job_id"])
    assert body["status"] == "SUCCEEDED"
    snap, code, rid = fake.calls[0]
    assert code == REL and rid == RID_B
    assert [i["related_files"] for i in snap["issues"]] == [TRACKS]  # kein anderes Album, kein ARTWORK
    assert {f["relative_path"] for f in snap["files"]} == set(TRACKS)
    res = body["result"]
    assert res["success"] == 3 and res["health_scan_triggered"] is False
    assert res["release_id"] == RID_B and res["artist"] == "A" and res["album"] == "2020 - Alb"
    assert {t["file"] for t in res["tracks"]} == set(TRACKS)
    assert rs.load_repair_history()[0]["level"] == "ALBUM_CONSISTENCY"
    assert rs.load_repair_history()[0]["issue_codes"] == [REL]


@pytest.mark.asyncio
@pytest.mark.parametrize("rid", [RID_FOREIGN, RID_B.upper() + "x"])
async def test_release_job_rejects_foreign_or_invalid_id(client, _env, fake, rid):
    done = _now_iso(1)
    _store(_env, _two_albums_report(done))

    r = await _start_release(client, done, _album_id(_issue(REL)), rid)

    if r.status_code == 200:
        body = await _wait(client, r.json()["job_id"])
        assert body["status"] == "FAILED" and "Album gefundenen IDs" in body["error"]
    else:
        assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_RELEASE_ID"
    assert fake.calls == []


@pytest.mark.asyncio
async def test_release_job_rejects_id_from_another_album(client, _env, fake):
    done = _now_iso(1)
    only_b = {OTHER[0]: RID_FOREIGN, OTHER[1]: RID_B}
    _store(_env, _report([_issue(REL), _issue(REL, artist="B", album="2021 - Other", rels=OTHER)], done,
                         files=_files(IDS) + _files(only_b)))

    body = await _wait(client, (await _start_release(client, done, _album_id(_issue(REL)), RID_FOREIGN)).json()["job_id"])

    assert body["status"] == "FAILED" and fake.calls == []


@pytest.mark.asyncio
async def test_release_job_rejects_manipulated_album_id(client, _env, fake):
    done = _now_iso(1)
    _store(_env, _report([_issue(REL)], done))

    body = await _wait(client, (await _start_release(client, done, "0" * 64, RID_A)).json()["job_id"])

    assert body["status"] == "FAILED" and "kein offenes Finding" in body["error"]
    assert fake.calls == []


@pytest.mark.asyncio
async def test_release_job_requires_explicit_confirmation(client, _env, fake):
    done = _now_iso(1)
    _store(_env, _report([_issue(REL)], done))

    r = await _start_release(client, done, _album_id(_issue(REL)), RID_A, confirmed=False)

    assert r.status_code == 422 and r.json()["error"]["code"] == "CONFIRMATION_REQUIRED"
    assert fake.calls == [] and (await client.get("/api/v1/jobs")).json()["jobs"] == []


@pytest.mark.asyncio
async def test_release_job_fails_when_report_changed_since_preview(client, _env, fake):
    _store(_env, _report([_issue(REL)], _now_iso()))

    r = await _start_release(client, "2020-01-01T00:00:00+00:00", _album_id(_issue(REL)), RID_A)
    body = await _wait(client, r.json()["job_id"])

    assert body["status"] == "FAILED" and "Vorschau aktualisieren" in body["error"]
    assert fake.calls == []


@pytest.mark.asyncio
async def test_release_job_fails_when_a_file_changed_since_preview(client, _env, fake):
    done = _now_iso(1)
    _store(_env, _report([_issue(REL)], done))
    _env.live[TRACKS[2]] = RID_FOREIGN  # Datei nach der Vorschau veraendert

    body = await _wait(client, (await _start_release(client, done, _album_id(_issue(REL)), RID_A)).json()["job_id"])

    assert body["status"] == "FAILED" and "verändert" in body["error"]
    assert fake.calls == []


@pytest.mark.asyncio
async def test_release_job_not_offered_for_resolved_finding(client, _env, fake):
    done = _now_iso(1)
    issues = [_issue(REL)]
    _store(_env, _report(issues, done))
    reg = FindingsRegistry(rs._findings_registry_path())
    reg.merge_scan_issues(issues, scanned_at=done)
    reg.review_finding(generate_finding_id(issues[0]), "FALSE_POSITIVE", reviewed_by="t", note="x")
    reg.save()

    body = await _wait(client, (await _start_release(client, done, _album_id(issues[0]), RID_A)).json()["job_id"])

    assert body["status"] == "FAILED" and fake.calls == []


@pytest.mark.asyncio
async def test_release_job_fails_when_repair_lock_held(client, _env, fake):
    done = _now_iso(1)
    _store(_env, _report([_issue(REL)], done))
    rs.acquire_repair_lock()

    body = await _wait(client, (await _start_release(client, done, _album_id(_issue(REL)), RID_A)).json()["job_id"])

    assert body["status"] == "FAILED" and "bereits eine Reparatur" in body["error"]
    assert fake.calls == []


@pytest.mark.asyncio
async def test_job_releases_repair_lock_afterwards(client, _env, fake):
    done = _now_iso(1)
    _store(_env, _report([_issue(REL)], done))

    await _wait(client, (await _start_release(client, done, _album_id(_issue(REL)), RID_A)).json()["job_id"])

    assert rs.is_repair_running() is False


@pytest.mark.asyncio
async def test_release_job_failed_subprocess_is_reported(client, _env, monkeypatch):
    done = _now_iso(1)
    _store(_env, _report([_issue(REL)], done))

    async def _boom(*a, **k):
        return DoctorRepairResult(exit_code=None, error_message="Start fehlgeschlagen")

    monkeypatch.setattr(ac, "run_album_consistency_repair", _boom)

    body = await _wait(client, (await _start_release(client, done, _album_id(_issue(REL)), RID_A)).json()["job_id"])

    assert body["status"] == "FAILED" and body["error"] == "Start fehlgeschlagen"
    assert body["result"]["health_scan_triggered"] is False


# ── Job Cover ───────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_cover_job_runs_only_album_cover_for_selected_album(client, _env, fake):
    done = _now_iso(1)
    _store(_env, _two_albums_report(done))

    r = await _start_cover(client, done, _album_id(_issue(COVER)), "big")

    assert r.status_code == 200 and r.json()["kind"] == "repair_album_cover"
    body = await _wait(client, r.json()["job_id"])
    assert body["status"] == "SUCCEEDED"
    snap, code, rid = fake.calls[0]
    assert code == COVER and rid is None
    assert [(i["issue_code"], i["related_files"]) for i in snap["issues"]] == [(COVER, TRACKS)]
    assert body["result"]["health_scan_triggered"] is False
    assert rs.load_repair_history()[0]["issue_codes"] == [COVER]


@pytest.mark.asyncio
async def test_cover_job_rejects_target_that_differs_from_preview(client, _env, fake):
    done = _now_iso(1)
    _store(_env, _report([_issue(COVER)], done))

    body = await _wait(client, (await _start_cover(client, done, _album_id(_issue(COVER)), "stale-sha")).json()["job_id"])

    assert body["status"] == "FAILED" and "Vorschau aktualisieren" in body["error"]
    assert fake.calls == []


@pytest.mark.asyncio
async def test_cover_job_rejects_changed_cover_after_preview(client, _env, fake):
    done = _now_iso(1)
    _store(_env, _report([_issue(COVER)], done))
    _env.covers[TRACKS[1]] = {"present": True, "decodable": True, "w": 2000, "h": 2000, "sha256": "new"}

    body = await _wait(client, (await _start_cover(client, done, _album_id(_issue(COVER)), "big")).json()["job_id"])

    assert body["status"] == "FAILED" and fake.calls == []


@pytest.mark.asyncio
async def test_cover_job_requires_confirmation_and_valid_album(client, _env, fake):
    done = _now_iso(1)
    _store(_env, _report([_issue(COVER)], done))

    r = await _start_cover(client, done, _album_id(_issue(COVER)), "big", confirmed=False)
    assert r.status_code == 422 and r.json()["error"]["code"] == "CONFIRMATION_REQUIRED"

    body = await _wait(client, (await _start_cover(client, done, "f" * 64, "big")).json()["job_id"])
    assert body["status"] == "FAILED" and fake.calls == []


@pytest.mark.asyncio
async def test_cover_job_does_not_accept_release_issue_album(client, _env, fake):
    done = _now_iso(1)
    _store(_env, _report([_issue(REL)], done))  # nur Release-Finding vorhanden

    body = await _wait(client, (await _start_cover(client, done, _album_id(_issue(REL)), "big")).json()["job_id"])

    assert body["status"] == "FAILED" and fake.calls == []


# ── Zugriff ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["repair-album-cover", "repair-album-release-id"])
async def test_jobs_reject_missing_origin_and_non_admin(client, client_factory, path):
    body = {"report_scanned_at": "x", "album_id": "y", "target_sha256": "z", "release_id": RID_A, "confirmed": True}
    r = await client.post(f"/api/v1/jobs/{path}", json=body)
    assert r.status_code == 403 and r.json()["error"]["code"] == "ORIGIN_CHECK_FAILED"
    r = await client_factory(AccessLevel.MODERATOR).post(f"/api/v1/jobs/{path}", json=body, headers=_SAME_ORIGIN)
    assert r.status_code == 403
