# -*- coding: utf-8 -*-
"""API /api/v1/admin/artist-mapping: Rechte, Same-Origin, Konflikte, Backup-Ort, Schreibweisen."""
from __future__ import annotations

import hashlib
import json

import pytest
import pytest_asyncio
import yaml

from config import Config
from services.access_control import AccessLevel

_BASE = "/api/v1/admin/artist-mapping"
_ORIGIN = {"Origin": "http://testserver"}
_REASON = {"reason": "Test"}
_ZERO = "0" * 64

ENDPOINTS = [
    ("GET", f"{_BASE}/overrides", None),
    ("POST", f"{_BASE}/overrides", {"name": "a", "value": "A", "expected_etag": _ZERO}),
    ("PUT", f"{_BASE}/overrides?name=a", {"value": "A", "expected_etag": _ZERO}),
    ("DELETE", f"{_BASE}/overrides?name=a&expected_etag={_ZERO}", None),
    ("GET", f"{_BASE}/known-artists", None),
    ("POST", f"{_BASE}/known-artists", {"name": "A", "expected_etag": _ZERO}),
    ("PUT", f"{_BASE}/known-artists?name=A", {"new_name": "B", "expected_etag": _ZERO}),
    ("DELETE", f"{_BASE}/known-artists?name=A&expected_etag={_ZERO}", None),
    ("GET", f"{_BASE}/case-preserve", None),
    ("POST", f"{_BASE}/case-preserve", {"name": "a", "value": "A", "expected_etag": _ZERO}),
    ("PUT", f"{_BASE}/case-preserve?name=a", {"value": "A", "expected_etag": _ZERO}),
    ("DELETE", f"{_BASE}/case-preserve?name=a&expected_etag={_ZERO}", None),
]
WRITES = [e for e in ENDPOINTS if e[0] != "GET"]
FORMAT = dict(allow_unicode=True, default_flow_style=False, sort_keys=True)


@pytest_asyncio.fixture
async def client_factory(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(Config, "GENRE_MAPPING_DIR", tmp_path / "mapping")
    (tmp_path / "data").mkdir()
    mapping = tmp_path / "mapping"
    mapping.mkdir()
    (mapping / "artist_overrides.json").write_text(
        json.dumps({"2pac": "2Pac", "makko": "makko"}, indent=2, ensure_ascii=False), encoding="utf-8")
    (mapping / "known_artists.yaml").write_text(yaml.dump({"known_artists": ["Gentleman", "Beyoncé"]}, **FORMAT), encoding="utf-8")
    (mapping / "case_preserve.yaml").write_text(yaml.dump({"case_preserve": {"ac/dc": "AC/DC", "sdp": "SDP"}}, **FORMAT), encoding="utf-8")
    (mapping / "artist_genre.yaml").write_text("ARTIST_GENRE_MAP: {}\n", encoding="utf-8")
    (mapping / "auto_learned_artist_aliases.json").write_text(json.dumps({"auto_learned": {}}), encoding="utf-8")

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


async def _admin(client_factory, monkeypatch):
    _bypass(monkeypatch)
    return await client_factory(AccessLevel.ADMIN)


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
async def test_listing_shows_all_entries_for_all_areas(client_factory, monkeypatch):
    client = await _admin(client_factory, monkeypatch)
    ov = (await client.get(f"{_BASE}/overrides")).json()
    assert ov["total"] == 2 and ov["filename"] == "artist_overrides.json" and len(ov["etag"]) == 64
    ka = (await client.get(f"{_BASE}/known-artists")).json()
    assert [e["name"] for e in ka["results"]] == ["Beyoncé", "Gentleman"] and ka["has_value"] is False
    cp = (await client.get(f"{_BASE}/case-preserve")).json()
    assert {e["name"]: e["value"] for e in cp["results"]} == {"ac/dc": "AC/DC", "sdp": "SDP"}


@pytest.mark.asyncio
async def test_unknown_area_is_404_and_cannot_reach_other_files(client_factory, monkeypatch):
    client = await _admin(client_factory, monkeypatch)
    for area in ("artist_genre", "auto-learned-genre", "..%2Fconfig"):
        assert (await client.get(f"{_BASE}/{area}")).status_code == 404


@pytest.mark.asyncio
async def test_full_crud_flow_with_backup_in_data_dir(client_factory, monkeypatch, tmp_path):
    client = await _admin(client_factory, monkeypatch)
    etag = (await client.get(f"{_BASE}/overrides")).json()["etag"]
    created = await _call(client, "POST", f"{_BASE}/overrides", {"name": "Kygo", "value": "Kygo", "expected_etag": etag})
    assert created.status_code == 200, created.text
    updated = await _call(client, "PUT", f"{_BASE}/overrides?name=Kygo", {"value": "KYGO", "expected_etag": created.json()["etag"]})
    assert updated.status_code == 200 and updated.json()["changed"] is True
    deleted = await _call(client, "DELETE", f"{_BASE}/overrides?name=Kygo&expected_etag={updated.json()['etag']}", _REASON)
    assert deleted.status_code == 200 and deleted.json()["name"] == "Kygo"
    assert [e["name"] for e in (await client.get(f"{_BASE}/overrides")).json()["results"]] == ["2pac", "makko"]
    backups = tmp_path / "data" / "mapping_backups" / "artist-overrides"
    assert len(list(backups.glob("*.yaml"))) == 3


@pytest.mark.asyncio
async def test_stale_etag_is_409(client_factory, monkeypatch):
    client = await _admin(client_factory, monkeypatch)
    etag = (await client.get(f"{_BASE}/known-artists")).json()["etag"]
    assert (await _call(client, "POST", f"{_BASE}/known-artists", {"name": "Neu", "expected_etag": etag})).status_code == 200
    stale = await _call(client, "DELETE", f"{_BASE}/known-artists?name=Gentleman&expected_etag={etag}", _REASON)
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "ARTIST_MAPPING_CONFLICT"
    assert "Gentleman" in [e["name"] for e in (await client.get(f"{_BASE}/known-artists")).json()["results"]]


@pytest.mark.asyncio
async def test_names_with_slash_work_via_query_parameter(client_factory, monkeypatch):
    client = await _admin(client_factory, monkeypatch)
    etag = (await client.get(f"{_BASE}/case-preserve")).json()["etag"]
    deleted = await _call(client, "DELETE", f"{_BASE}/case-preserve?name=ac%2Fdc&expected_etag={etag}", _REASON)
    assert deleted.status_code == 200 and deleted.json()["name"] == "ac/dc"


@pytest.mark.asyncio
async def test_validation_duplicates_and_not_found_status_codes(client_factory, monkeypatch):
    client = await _admin(client_factory, monkeypatch)
    etag = (await client.get(f"{_BASE}/case-preserve")).json()["etag"]
    upper = await _call(client, "POST", f"{_BASE}/case-preserve", {"name": "RAF", "value": "RAF", "expected_etag": etag})
    assert upper.status_code == 400 and upper.json()["error"]["code"] == "ARTIST_MAPPING_INVALID"
    dup = await _call(client, "POST", f"{_BASE}/case-preserve", {"name": "SDP", "value": "SDP", "expected_etag": etag})
    assert dup.status_code == 400 and dup.json()["error"]["code"] == "ARTIST_MAPPING_INVALID"
    missing = await _call(client, "DELETE", f"{_BASE}/case-preserve?name=gibtsnicht&expected_etag={etag}", _REASON)
    assert missing.status_code == 404
    assert (await _call(client, "DELETE", f"{_BASE}/case-preserve?name=a&expected_etag=zz", _REASON)).status_code == 422


@pytest.mark.asyncio
async def test_case_preserve_original_spelling_survives_api_roundtrip(client_factory, monkeypatch, tmp_path):
    client = await _admin(client_factory, monkeypatch)
    etag = (await client.get(f"{_BASE}/case-preserve")).json()["etag"]
    created = await _call(client, "POST", f"{_BASE}/case-preserve", {"name": "the cratez", "value": "THE Cratez", "expected_etag": etag})
    assert created.status_code == 200
    data = yaml.safe_load((tmp_path / "mapping" / "case_preserve.yaml").read_text(encoding="utf-8"))["case_preserve"]
    assert data == {"ac/dc": "AC/DC", "sdp": "SDP", "the cratez": "THE Cratez"}


@pytest.mark.asyncio
async def test_invalid_file_is_reported_in_listing_and_blocks_writes(client_factory, monkeypatch, tmp_path):
    client = await _admin(client_factory, monkeypatch)
    (tmp_path / "mapping" / "known_artists.yaml").write_text("known_artists: [a\n", encoding="utf-8")
    listing = await client.get(f"{_BASE}/known-artists")
    assert listing.status_code == 200 and listing.json()["error"] and listing.json()["results"] == []
    response = await _call(client, "POST", f"{_BASE}/known-artists", {"name": "X", "expected_etag": _ZERO})
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_backup_failure_returns_500_and_keeps_file(client_factory, monkeypatch, tmp_path):
    client = await _admin(client_factory, monkeypatch)
    path = tmp_path / "mapping" / "artist_overrides.json"
    before = path.read_bytes()
    etag = (await client.get(f"{_BASE}/overrides")).json()["etag"]

    from services import artist_mapping_admin

    def boom(*a, **k):
        raise OSError("kein Platz")

    monkeypatch.setattr(artist_mapping_admin.mapping_backups, "snapshot", boom)
    response = await _call(client, "DELETE", f"{_BASE}/overrides?name=2pac&expected_etag={etag}", _REASON)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "ARTIST_MAPPING_WRITE_FAILED" and "kein Platz" not in response.text
    assert path.read_bytes() == before


@pytest.mark.asyncio
async def test_other_mapping_files_are_never_touched(client_factory, monkeypatch, tmp_path):
    client = await _admin(client_factory, monkeypatch)
    protected = ["artist_genre.yaml", "auto_learned_artist_aliases.json"]
    digests = {n: hashlib.sha256((tmp_path / "mapping" / n).read_bytes()).hexdigest() for n in protected}
    for area, body in (("overrides", {"name": "z", "value": "Z"}), ("known-artists", {"name": "Z"}), ("case-preserve", {"name": "z", "value": "Z"})):
        etag = (await client.get(f"{_BASE}/{area}")).json()["etag"]
        assert (await _call(client, "POST", f"{_BASE}/{area}", {**body, "expected_etag": etag})).status_code == 200
    assert {n: hashlib.sha256((tmp_path / "mapping" / n).read_bytes()).hexdigest() for n in protected} == digests
