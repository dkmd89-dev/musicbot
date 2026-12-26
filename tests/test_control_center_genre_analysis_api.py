# -*- coding: utf-8 -*-
"""API der Genre-Analyse und der Alias-Entfernung: Rollen, Herkunftsprüfung, Fehlerbilder."""
from __future__ import annotations

import json

import pytest
import pytest_asyncio
import yaml

from config import Config
from services.access_control import AccessLevel
from tests.genre_analysis_fixtures import write_mappings, write_navidrome_db

_SAME_ORIGIN = {"Origin": "http://testserver"}
_A = "/api/v1/admin/genre-analysis"
_AL = "/api/v1/admin/mappings/genre-aliases"
_FINDING = {"check": "genre_analysis_unmapped", "key": "alternative"}
ENDPOINTS = [
    ("GET", _A, None),
    ("POST", f"{_A}/decision", {**_FINDING, "reason": "ignored"}),
    ("POST", f"{_A}/decision/remove", _FINDING),
    ("GET", f"{_AL}/removal-preview?key=techno", None),
    ("DELETE", f"{_AL}?key=techno&etag=e", None),
]


@pytest_asyncio.fixture
async def env(tmp_path, monkeypatch):
    mapping_dir = write_mappings(tmp_path / "mapping")
    db = write_navidrome_db(tmp_path / "navidrome.db", [(["Alternative"], "A", "al1"), (["Pop"], "B", "al2")])
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(Config, "GENRE_MAPPING_DIR", mapping_dir)
    monkeypatch.setenv("NAVIDROME_DB_PATH", str(db))
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: True))

    import httpx

    from control_center.app import create_app
    from control_center.dependencies import get_current_access_level

    clients = []

    def make(level=None):
        app = create_app()
        if level is not None:
            app.dependency_overrides[get_current_access_level] = lambda: level
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        clients.append(client)
        return client

    yield make, mapping_dir, tmp_path
    for client in clients:
        await client.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("level", [AccessLevel.PUBLIC, AccessLevel.USER, AccessLevel.MODERATOR], ids=lambda l: l.name)
@pytest.mark.parametrize("method,path,body", ENDPOINTS)
async def test_every_endpoint_requires_admin(env, level, method, path, body):
    r = await env[0](level).request(method, path, json=body, headers=_SAME_ORIGIN)
    assert r.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,body", [e for e in ENDPOINTS if e[0] != "GET"])
async def test_writing_requires_same_origin(env, method, path, body):
    r = await env[0](AccessLevel.ADMIN).request(method, path, json=body, headers={"Origin": "http://fremd.example"})
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_rows_name_their_conflict_causes(env):
    rows = {r["genre"]: r for r in (await env[0](AccessLevel.ADMIN).get(_A)).json()["rows"]}
    assert rows["Indie Pop"]["status"] == "CONFLICT" and rows["Indie Pop"]["conflict_kinds"] == ["runtime"]
    assert rows["Alternative"]["conflict_kinds"] == []


@pytest.mark.asyncio
async def test_analysis_lists_rows(env):
    data = (await env[0](AccessLevel.ADMIN).get(_A)).json()
    rows = {r["genre"]: r for r in data["rows"]}
    assert data["available"] and rows["Alternative"]["open"] and rows["Pop"]["status"] == "MAPPED"
    assert rows["Alternative"]["top_artists"] == [{"name": "A", "tracks": 1}]


@pytest.mark.asyncio
async def test_analysis_without_database_is_disabled(env, monkeypatch):
    monkeypatch.setenv("NAVIDROME_DB_PATH", "")
    r = await env[0](AccessLevel.ADMIN).get(_A)
    assert r.status_code == 200 and r.json()["available"] is False and r.json()["rows"] == []


@pytest.mark.asyncio
async def test_decision_is_stored_with_reason_and_can_be_revoked(env):
    client = env[0](AccessLevel.ADMIN)
    r = await client.post(f"{_A}/decision", json={**_FINDING, "reason": "deferred"}, headers=_SAME_ORIGIN)
    assert r.status_code == 200 and r.json()["changed"]
    stored = json.loads((env[2] / "data" / "consistency_whitelist.json").read_text(encoding="utf-8"))
    assert stored["confirmed"][0]["reason"] == "deferred"
    rows = {r["genre"]: r for r in (await client.get(_A)).json()["rows"]}
    assert rows["Alternative"]["decision"] == "deferred" and not rows["Alternative"]["open"]
    # Die Konsistenzprüfung zählt Genre-Entscheidungen nicht als eigene Bestätigungen.
    checks = (await client.get("/api/v1/admin/mapping-checks/consistency")).json()
    assert checks.get("whitelist_count", 0) == 0
    await client.post(f"{_A}/decision/remove", json=_FINDING, headers=_SAME_ORIGIN)
    rows = {r["genre"]: r for r in (await client.get(_A)).json()["rows"]}
    assert rows["Alternative"]["open"]


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [
    {"check": "genre_analysis_unmapped", "key": "nicht da", "reason": "ignored"},
    {"check": "genre_analysis_unmapped", "key": "alternative", "reason": "egal"},
    {"check": "genre_alias_target", "key": "alternative", "reason": "ignored"},
])
async def test_invalid_decisions_are_rejected(env, body):
    r = await env[0](AccessLevel.ADMIN).post(f"{_A}/decision", json=body, headers=_SAME_ORIGIN)
    assert r.status_code == 400 and r.json()["error"]["code"] == "GENRE_DECISION_INVALID"


@pytest.mark.asyncio
async def test_alias_removal_flow(env):
    client, mapping_dir = env[0](AccessLevel.ADMIN), env[1]
    preview = (await client.get(f"{_AL}/removal-preview?key=rap%20music")).json()
    assert (preview["outcome"], preview["requires_acknowledgement"]) == ("unresolved", True)
    url = f"{_AL}?key=rap%20music&etag={preview['etag']}"

    async def remove(target):
        return await client.request("DELETE", target, json={"reason": "Test"}, headers=_SAME_ORIGIN)

    r = await remove(url)
    assert r.status_code == 409 and r.json()["error"]["code"] == "MAPPING_ACKNOWLEDGEMENT_REQUIRED"

    r = await remove(f"{url}&acknowledged=true")
    assert r.status_code == 200 and r.json()["removed"] == ["rap music"]
    aliases = yaml.safe_load((mapping_dir / "genre_aliases.yaml").read_text(encoding="utf-8"))["GENRE_ALIASES"]
    assert "rap music" not in aliases and aliases["hip hop"] == "Hip Hop"
    assert list((env[2] / "data" / "mapping_backups" / "genre-aliases").iterdir())

    # Derselbe Etag ist danach veraltet, der Alias nicht mehr vorhanden.
    stale = await remove(f"{_AL}?key=techno&etag={preview['etag']}&acknowledged=true")
    assert stale.json()["error"]["code"] == "MAPPING_CHANGED"
    r = await client.get(f"{_AL}/removal-preview?key=rap%20music")
    assert r.status_code == 404 and r.json()["error"]["code"] == "MAPPING_ENTRY_NOT_FOUND"


@pytest.mark.asyncio
async def test_analysis_tab_loads_its_script_and_panel(env):
    client = env[0](AccessLevel.ADMIN)
    html = (await client.get("/mapping-checks?tab=genres&topic=alias")).text
    assert 'data-check-tab="genres"' in html and 'id="list-panel"' in html
    assert "/static/pages/genre_analysis.js" in html and "/static/pages/mapping_list.js" in html
    assert "/static/pages/genre_analysis.js" not in (await client.get("/mapping-checks")).text
    assert "/static/pages/mappings_alias_delete.js" in (await client.get("/mappings")).text
