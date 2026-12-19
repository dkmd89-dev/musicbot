# -*- coding: utf-8 -*-
"""Health › Reiter „Album-Konsistenz“: die echte static/pages/health_album.js
läuft zusammen mit common.js und health.js in node (Stubs wie in
test_control_center_health_page.py). Geprüft werden Rendering, Auswahl,
Bestätigung und der exakte POST-Body — ohne Netzwerk und ohne Browser."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_control_center_health_page as hp  # noqa: E402

ALBUM_JS = hp.CC_DIR / "static" / "pages" / "health_album.js"
RID_A = "11111111-1111-4111-8111-111111111111"
RID_B = "22222222-2222-4222-8222-222222222222"
GET_COVER = "GET /api/v1/library/repair-plan/album-cover"
GET_REL = "GET /api/v1/library/repair-plan/album-release-id"
POST_COVER = "POST /api/v1/jobs/repair-album-cover"
POST_REL = "POST /api/v1/jobs/repair-album-release-id"

_HARNESS = (
    hp._HARNESS
    .replace("const [commonPath, jsPath, scenarioJson]", "const [commonPath, jsPath, albumPath, scenarioJson]")
    .replace('fs.readFileSync(jsPath, "utf-8")', 'fs.readFileSync(jsPath, "utf-8") + "\\n" + fs.readFileSync(albumPath, "utf-8")')
    .replace(
        "return { acceptFinding, resolveFinding, unacceptFinding, startRepairJob, cancelRepairJob, startLevel23Job, startHealthScanJob, _renderRepairJobStatus, _renderLevel23JobStatus };",
        "return { loadAlbumPreviews, _albStartJob, setState: (kind, id, choice) => { _alb[kind].selected = id; if (choice !== undefined) _alb.release.choice = choice; }, busy: (v) => { _alb.busy = v; }, render: (k) => _albRender(k) };",
    )
)


def _run(tmp_path, ops, confirm=None, responses=None):
    scenario = {"ops": ops, "confirm": confirm or [], "prompt": [], "responses": responses or {}}
    script = tmp_path / "album_harness.js"
    script.write_text(_HARNESS, encoding="utf-8")
    r = subprocess.run(
        [hp._NODE, str(script), str(hp.COMMON_JS), str(hp.HEALTH_JS), str(ALBUM_JS), json.dumps(scenario)],
        capture_output=True, text=True, timeout=30, check=True,
    )
    return json.loads(r.stdout.strip().splitlines()[-1])


def _track(n, rid, **kw):
    return {"path": f"A/Alb/0{n} - t{n}.m4a", "title": f"t{n}", "track_number": n, "release_id": rid, **kw}


COVER_PREVIEW = {
    "report_scanned_at": "2026-12-19T10:00:00+00:00", "stale": False, "total": 1,
    "albums": [{
        "album_id": "cov1", "artist": "<b>A</b>", "album": "Alb", "dimensions": ["300x300", "1400x1400"],
        "tracks": [
            {"path": "A/Alb/01 - t1.m4a", "title": "t1", "track_number": 1, "cover": "1400x1400", "action": "KEEP", "reason": "Zielcover"},
            {"path": "A/Alb/02 - t2.m4a", "title": "t2", "track_number": 2, "cover": "300x300", "action": "UNIFY", "reason": "x"},
        ],
        "target": {"path": "A/Alb/01 - t1.m4a", "width": 1400, "height": 1400, "sha256": "big"},
        "tracks_to_change": 1, "can_execute": True,
    }],
}
REL_PREVIEW = {
    "report_scanned_at": "2026-12-19T10:00:00+00:00", "stale": False, "total": 1,
    "albums": [{
        "album_id": "rel1", "artist": "A", "album": "Alb",
        "tracks": [_track(1, RID_A), _track(2, RID_A), _track(3, RID_B), _track(4, None)],
        "groups": [
            {"release_id": RID_A, "count": 2, "tracks": ["a", "b"]},
            {"release_id": RID_B, "count": 1, "tracks": ["c"]},
        ],
        "tracks_without_id": 1,
    }],
}
RESP = {GET_COVER: {"status": 200, "body": COVER_PREVIEW}, GET_REL: {"status": 200, "body": REL_PREVIEW}}
JOB = {"status": 200, "body": {"job_id": "j1", "kind": "x", "status": "PENDING", "progress": 0, "message": "", "result": None}}


def _posts(out):
    return [c for c in out["calls"] if c["call"].startswith("POST")]


@hp.needs_node
def test_previews_render_albums_escaped_and_without_preselection(tmp_path):
    out = _run(tmp_path, [{"fn": "loadAlbumPreviews"}], responses=RESP)

    cover = out["els"]["album-cover-content"]["html"]
    assert "Betroffene Alben" in cover and "&lt;b&gt;A&lt;/b&gt;" in cover and "<b>A</b>" not in cover
    assert "Wähle ein Album" in cover
    assert [c["call"] for c in out["calls"]] == [GET_COVER, GET_REL]
    assert _posts(out) == []


@hp.needs_node
def test_release_detail_offers_only_server_ids_and_nothing_is_checked(tmp_path):
    out = _run(tmp_path, [
        {"fn": "loadAlbumPreviews"}, {"fn": "setState", "args": ["release", "rel1"]},
        {"fn": "render", "args": ["release"]},
    ], responses=RESP)

    html = out["els"]["album-release-content"]["html"]
    assert html.count('type="radio"') == 2
    assert f'value="{RID_A}"' in html and f'value="{RID_B}"' in html
    assert "checked" not in html and 'type="text"' not in html
    assert "Es gibt keine Vorauswahl" in html
    assert "1 Track(s) haben keine Release-ID" in html


@hp.needs_node
def test_release_start_posts_exact_body_after_confirmation(tmp_path):
    out = _run(tmp_path, [
        {"fn": "loadAlbumPreviews"}, {"fn": "setState", "args": ["release", "rel1", RID_B]},
        {"fn": "_albStartJob", "args": ["release"]},
    ], responses={**RESP, POST_REL: JOB})

    post = _posts(out)[0]
    assert post["call"] == POST_REL
    assert json.loads(post["body"]) == {
        "report_scanned_at": REL_PREVIEW["report_scanned_at"], "album_id": "rel1",
        "release_id": RID_B, "confirmed": True,
    }
    assert len(out["confirms"]) == 1
    text = out["confirms"][0]
    assert RID_B in text and "3 Track(s) werden geändert" in text  # zwei A-Tracks + der ohne ID
    assert "kein neuer Health-Scan" in text


@hp.needs_node
def test_release_start_without_choice_or_with_unknown_id_posts_nothing(tmp_path):
    out = _run(tmp_path, [
        {"fn": "loadAlbumPreviews"}, {"fn": "setState", "args": ["release", "rel1"]},
        {"fn": "_albStartJob", "args": ["release"]},
        {"fn": "setState", "args": ["release", "rel1", "99999999-9999-4999-8999-999999999999"]},
        {"fn": "_albStartJob", "args": ["release"]},
    ], responses=RESP)

    assert _posts(out) == [] and out["confirms"] == []


@hp.needs_node
def test_declined_confirmation_posts_nothing(tmp_path):
    out = _run(tmp_path, [
        {"fn": "loadAlbumPreviews"}, {"fn": "setState", "args": ["release", "rel1", RID_A]},
        {"fn": "_albStartJob", "args": ["release"]},
    ], confirm=[False], responses={**RESP, POST_REL: JOB})

    assert len(out["confirms"]) == 1 and _posts(out) == []


@hp.needs_node
def test_start_is_blocked_while_another_repair_runs(tmp_path):
    out = _run(tmp_path, [
        {"fn": "loadAlbumPreviews"}, {"fn": "setState", "args": ["release", "rel1", RID_A]},
        {"fn": "busy", "args": [True]}, {"fn": "_albStartJob", "args": ["release"]},
    ], responses={**RESP, POST_REL: JOB})

    assert _posts(out) == [] and out["confirms"] == []


@hp.needs_node
def test_cover_start_posts_target_sha_and_confirmed(tmp_path):
    out = _run(tmp_path, [
        {"fn": "loadAlbumPreviews"}, {"fn": "setState", "args": ["cover", "cov1"]},
        {"fn": "_albStartJob", "args": ["cover"]},
    ], responses={**RESP, POST_COVER: JOB})

    post = _posts(out)[0]
    assert post["call"] == POST_COVER
    assert json.loads(post["body"]) == {
        "report_scanned_at": COVER_PREVIEW["report_scanned_at"], "album_id": "cov1",
        "target_sha256": "big", "confirmed": True,
    }
    assert "1400x1400" in out["confirms"][0] and "keine ARTWORK_*-Reparatur" in out["confirms"][0]


@hp.needs_node
def test_cover_start_is_blocked_when_not_executable(tmp_path):
    prev = json.loads(json.dumps(COVER_PREVIEW))
    prev["albums"][0].update(can_execute=False, target=None)
    out = _run(tmp_path, [
        {"fn": "loadAlbumPreviews"}, {"fn": "setState", "args": ["cover", "cov1"]},
        {"fn": "_albStartJob", "args": ["cover"]},
    ], responses={**RESP, GET_COVER: {"status": 200, "body": prev}, POST_COVER: JOB})

    assert _posts(out) == []


@hp.needs_node
def test_missing_report_shows_hint_and_no_post(tmp_path):
    out = _run(tmp_path, [{"fn": "loadAlbumPreviews"}], responses={
        GET_COVER: {"status": 404, "body": {"error": {"code": "LIBRARY_REPORT_MISSING", "message": "x"}}},
        GET_REL: {"status": 404, "body": {"error": {"code": "LIBRARY_REPORT_MISSING", "message": "x"}}},
    })

    assert "Noch kein Health-Report vorhanden" in out["els"]["album-release-content"]["html"]
    assert _posts(out) == []


@hp.needs_node
def test_empty_state_when_no_albums_affected(tmp_path):
    empty = {"report_scanned_at": "x", "stale": True, "total": 0, "albums": []}
    out = _run(tmp_path, [{"fn": "loadAlbumPreviews"}], responses={
        GET_COVER: {"status": 200, "body": empty}, GET_REL: {"status": 200, "body": empty},
    })

    html = out["els"]["album-cover-content"]["html"]
    assert "Keine betroffenen Alben" in html and "Veraltet" in html
