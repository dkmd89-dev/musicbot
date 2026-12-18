# -*- coding: utf-8 -*-
"""API /api/v1/admin/auto-learn: Rechte, Same-Origin, Konflikte, Backup-Ort."""
from __future__ import annotations

import hashlib
import json

import pytest
import pytest_asyncio

from config import Config
from services.access_control import AccessLevel

_BASE = "/api/v1/admin/auto-learn"
_ORIGIN = {"Origin": "http://testserver"}
_ZERO = "0" * 64

ENDPOINTS = [
    ("GET", f"{_BASE}/featured-artists", None),
    ("PUT", f"{_BASE}/featured-artists?name=Noah", {"canonical": "Noah", "primary_artists": [], "expected_etag": _ZERO}),
    ("POST", f"{_BASE}/featured-artists/promote?name=Noah", {"expected_etag": _ZERO}),
    ("DELETE", f"{_BASE}/featured-artists?name=Noah&expected_etag={_ZERO}", None),
    ("GET", f"{_BASE}/artist-aliases", None),
    ("POST", f"{_BASE}/artist-aliases", {"raw": "a", "canonical": "B", "expected_etag": _ZERO}),
    ("PUT", f"{_BASE}/artist-aliases?name=a", {"canonical": "B", "expected_etag": _ZERO}),
    ("DELETE", f"{_BASE}/artist-aliases?name=a&expected_etag={_ZERO}", None),
]
WRITES = [e for e in ENDPOINTS if e[0] != "GET"]


@pytest_asyncio.fixture
async def client_factory(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(Config, "GENRE_MAPPING_DIR", tmp_path / "mapping")
    (tmp_path / "data").mkdir()
    mapping = tmp_path / "mapping"
    mapping.mkdir()
    (mapping / "auto_learned_featured_artists.json").write_text(json.dumps({"featured_artists": {
        "Noah": {"canonical": "Noah", "observations": 1, "primary_artists": ["Gustav"],
                 "role": "featured_artist", "sources": ["metadata"], "status": "OBSERVED"}}}), encoding="utf-8")
    (mapping / "auto_learned_artist_aliases.json").write_text(
        json.dumps({"auto_learned": {"EminemMusic": "Eminem"}}), encoding="utf-8")
    (mapping / "artist_genre.yaml").write_text("ARTIST_GENRE_MAP: {}\n", encoding="utf-8")

    import httpx

    from control_center.app import create_app
    from control_center.dependencies import get_current_access_level

    clients = []

    async def make(level=None):
        app = create_app()
        if level is not None:
            app.dependency_overrides[get_current_access_level] = lambda: level
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        clients.append(client)
        return client

    yield make
    for client in clients:
        await client.aclose()


def _bypass(monkeypatch):
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: True))


async def _call(client, method, path, body, origin=True):
    return await client.request(method, path, json=body, headers=_ORIGIN if origin else {})


@pytest.mark.asyncio
@pytest.mark.parametrize("level", [AccessLevel.PUBLIC, AccessLevel.USER, AccessLevel.MODERATOR], ids=lambda l: l.name)
@pytest.mark.parametrize("method,path,body", ENDPOINTS)
async def test_roles_below_admin_are_rejected(client_factory, monkeypatch, level, method, path, body):
    _bypass(monkeypatch)
    client = await client_factory(level)
    assert (await _call(client, method, path, body)).status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("level", [AccessLevel.ADMIN, AccessLevel.OWNER], ids=lambda l: l.name)
@pytest.mark.parametrize("method,path,body", ENDPOINTS)
async def test_admin_and_owner_pass_authorization(client_factory, monkeypatch, level, method, path, body):
    _bypass(monkeypatch)
    client = await client_factory(level)
    assert (await _call(client, method, path, body)).status_code not in (401, 403)


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,body", ENDPOINTS)
async def test_every_endpoint_requires_session(client_factory, method, path, body):
    client = await client_factory()
    assert (await _call(client, method, path, body)).status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,body", WRITES)
async def test_writes_reject_missing_origin(client_factory, monkeypatch, method, path, body):
    _bypass(monkeypatch)
    client = await client_factory(AccessLevel.ADMIN)
    assert (await _call(client, method, path, body, origin=False)).status_code == 403


@pytest.mark.asyncio
async def test_featured_flow_uses_data_dir_backup_and_conflict_409(client_factory, monkeypatch, tmp_path):
    _bypass(monkeypatch)
    client = await client_factory(AccessLevel.ADMIN)
    listing = (await client.get(f"{_BASE}/featured-artists")).json()
    etag = listing["etag"]

    ok = await _call(client, "POST", f"{_BASE}/featured-artists/promote?name=Noah", {"expected_etag": etag})
    assert ok.status_code == 200, ok.text
    backups = tmp_path / "data" / "mapping_backups" / "auto-learned-featured-artists"
    assert len(list(backups.glob("*.yaml"))) == 1

    stale = await _call(client, "DELETE", f"{_BASE}/featured-artists?name=Noah&expected_etag={etag}", None)
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "AUTO_LEARN_CONFLICT"
    assert (await client.get(f"{_BASE}/featured-artists")).json()["results"][0]["status"] == "LEARNED"


@pytest.mark.asyncio
async def test_names_with_slash_work_via_query_parameter(client_factory, monkeypatch, tmp_path):
    _bypass(monkeypatch)
    client = await client_factory(AccessLevel.ADMIN)
    etag = (await client.get(f"{_BASE}/artist-aliases")).json()["etag"]
    created = await _call(client, "POST", f"{_BASE}/artist-aliases",
                          {"raw": "ac/dc official", "canonical": "AC/DC", "expected_etag": etag})
    assert created.status_code == 200, created.text
    etag = created.json()["etag"]
    deleted = await _call(client, "DELETE", f"{_BASE}/artist-aliases?name=ac%2Fdc%20official&expected_etag={etag}", None)
    assert deleted.status_code == 200, deleted.text


@pytest.mark.asyncio
async def test_validation_and_not_found_status_codes(client_factory, monkeypatch):
    _bypass(monkeypatch)
    client = await client_factory(AccessLevel.ADMIN)
    etag = (await client.get(f"{_BASE}/artist-aliases")).json()["etag"]
    bad = await _call(client, "POST", f"{_BASE}/artist-aliases", {"raw": "x", "canonical": "X", "expected_etag": etag})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "AUTO_LEARN_ALIAS_INVALID"
    missing = await _call(client, "DELETE", f"{_BASE}/artist-aliases?name=gibtsnicht&expected_etag={etag}", None)
    assert missing.status_code == 404
    malformed = await _call(client, "DELETE", f"{_BASE}/artist-aliases?name=a&expected_etag=zz", None)
    assert malformed.status_code == 422


@pytest.mark.asyncio
async def test_backup_failure_returns_500_and_keeps_file(client_factory, monkeypatch, tmp_path):
    _bypass(monkeypatch)
    client = await client_factory(AccessLevel.ADMIN)
    path = tmp_path / "mapping" / "auto_learned_artist_aliases.json"
    before = path.read_bytes()
    etag = (await client.get(f"{_BASE}/artist-aliases")).json()["etag"]

    from services import auto_learn_admin

    def boom(*a, **k):
        raise OSError("kein Platz")

    monkeypatch.setattr(auto_learn_admin.mapping_backups, "snapshot", boom)
    response = await _call(client, "DELETE", f"{_BASE}/artist-aliases?name=EminemMusic&expected_etag={etag}", None)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "AUTO_LEARN_WRITE_FAILED"
    assert "kein Platz" not in response.text
    assert path.read_bytes() == before


@pytest.mark.asyncio
async def test_canonical_files_are_never_touched(client_factory, monkeypatch, tmp_path):
    _bypass(monkeypatch)
    client = await client_factory(AccessLevel.ADMIN)
    protected = tmp_path / "mapping" / "artist_genre.yaml"
    digest = hashlib.sha256(protected.read_bytes()).hexdigest()
    etag = (await client.get(f"{_BASE}/artist-aliases")).json()["etag"]
    await _call(client, "POST", f"{_BASE}/artist-aliases", {"raw": "neu", "canonical": "Ziel", "expected_etag": etag})
    etag = (await client.get(f"{_BASE}/featured-artists")).json()["etag"]
    await _call(client, "POST", f"{_BASE}/featured-artists/promote?name=Noah", {"expected_etag": etag})
    assert hashlib.sha256(protected.read_bytes()).hexdigest() == digest
