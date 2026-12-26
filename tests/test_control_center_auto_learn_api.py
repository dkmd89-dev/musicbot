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
_REASON = {"reason": "Test"}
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
    ("GET", f"{_BASE}/discogs-artists", None),
    ("DELETE", f"{_BASE}/discogs-artists?key=featured%3Ajuju&expected_etag={_ZERO}", None),
    ("POST", f"{_BASE}/discogs-artists/secondary-genres",
     {"key": "main:ariana grande", "genres": ["Dance"], "expected_etag": "0" * 16}),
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
    (mapping / "discogs_artist_ids.json").write_text(json.dumps({"version": 1, "artists": {
        "featured:juju": {"artist_name": "Juju", "status": "unresolved", "discogs_artist_id": None,
                          "candidates": [], "reason": "no_matching_track_credit"},
        "main:ariana grande": {"artist_name": "Ariana Grande", "status": "confirmed",
                               "discogs_artist_id": 3310737, "credit_role": "main"}}}, indent=2), encoding="utf-8")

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

    stale = await _call(client, "DELETE", f"{_BASE}/featured-artists?name=Noah&expected_etag={etag}", _REASON)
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
    deleted = await _call(client, "DELETE", f"{_BASE}/artist-aliases?name=ac%2Fdc%20official&expected_etag={etag}", _REASON)
    assert deleted.status_code == 200, deleted.text


@pytest.mark.asyncio
async def test_validation_and_not_found_status_codes(client_factory, monkeypatch):
    _bypass(monkeypatch)
    client = await client_factory(AccessLevel.ADMIN)
    etag = (await client.get(f"{_BASE}/artist-aliases")).json()["etag"]
    bad = await _call(client, "POST", f"{_BASE}/artist-aliases", {"raw": "x", "canonical": "X", "expected_etag": etag})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "AUTO_LEARN_ALIAS_INVALID"
    missing = await _call(client, "DELETE", f"{_BASE}/artist-aliases?name=gibtsnicht&expected_etag={etag}", _REASON)
    assert missing.status_code == 404
    malformed = await _call(client, "DELETE", f"{_BASE}/artist-aliases?name=a&expected_etag=zz", _REASON)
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
    response = await _call(client, "DELETE", f"{_BASE}/artist-aliases?name=EminemMusic&expected_etag={etag}", _REASON)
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


@pytest.mark.asyncio
async def test_discogs_flow_lists_deletes_with_backup_and_conflicts(client_factory, monkeypatch, tmp_path):
    _bypass(monkeypatch)
    client = await client_factory(AccessLevel.ADMIN)
    listing = (await client.get(f"{_BASE}/discogs-artists")).json()
    assert listing["total"] == 2 and listing["counts"] == {"unresolved": 1, "confirmed": 1}

    ok = await _call(client, "DELETE", f"{_BASE}/discogs-artists?key=featured%3Ajuju&expected_etag={listing['etag']}", _REASON)
    assert ok.status_code == 200, ok.text
    backups = tmp_path / "data" / "mapping_backups" / "discogs-artist-ids"
    assert len(list(backups.glob("*.yaml"))) == 1
    assert [r["key"] for r in (await client.get(f"{_BASE}/discogs-artists")).json()["results"]] == ["main:ariana grande"]

    stale = await _call(client, "DELETE", f"{_BASE}/discogs-artists?key=main%3Aariana%20grande&expected_etag={listing['etag']}", _REASON)
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "AUTO_LEARN_CONFLICT"


@pytest.mark.asyncio
async def test_discogs_delete_status_codes_and_response_hides_raw_data(client_factory, monkeypatch):
    _bypass(monkeypatch)
    client = await client_factory(AccessLevel.ADMIN)
    listing = (await client.get(f"{_BASE}/discogs-artists")).json()
    assert all("evidence" not in item and "candidates" not in item for item in listing["results"])

    missing = await _call(client, "DELETE", f"{_BASE}/discogs-artists?key=main%3Anix&expected_etag={listing['etag']}", _REASON)
    assert missing.status_code == 404
    malformed = await _call(client, "DELETE", f"{_BASE}/discogs-artists?key=main%3Anix&expected_etag=zz", _REASON)
    assert malformed.status_code == 422


@pytest.mark.asyncio
async def test_discogs_backup_failure_returns_500_and_keeps_file(client_factory, monkeypatch, tmp_path):
    _bypass(monkeypatch)
    client = await client_factory(AccessLevel.ADMIN)
    path = tmp_path / "mapping" / "discogs_artist_ids.json"
    before = path.read_bytes()
    etag = (await client.get(f"{_BASE}/discogs-artists")).json()["etag"]

    from services import discogs_ids_admin

    def boom(*a, **k):
        raise OSError("kein Platz")

    monkeypatch.setattr(discogs_ids_admin.mapping_backups, "snapshot", boom)
    response = await _call(client, "DELETE", f"{_BASE}/discogs-artists?key=featured%3Ajuju&expected_etag={etag}", _REASON)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "AUTO_LEARN_WRITE_FAILED"
    assert "kein Platz" not in response.text
    assert path.read_bytes() == before


def _prepare_secondary(tmp_path):
    import yaml

    mapping = tmp_path / "mapping"
    store = json.loads((mapping / "discogs_artist_ids.json").read_text(encoding="utf-8"))
    store["artists"]["main:ariana grande"]["genre_evidence"] = {
        "source": "release_tags", "release_count": 4, "excluded_compilations": 0,
        "genres": {"Pop": 4}, "styles": {"Dance": 2, "Trap": 2}}
    (mapping / "discogs_artist_ids.json").write_text(json.dumps(store), encoding="utf-8")
    (mapping / "artist_genre.yaml").write_text(yaml.safe_dump({"ARTIST_GENRE_MAP": {
        "ariana grande": {"primary": "R&B", "secondary": ["Jazz"]}}}), encoding="utf-8")
    return mapping


@pytest.mark.asyncio
async def test_secondary_flow_writes_yaml_with_backup_and_conflicts(client_factory, monkeypatch, tmp_path):
    import yaml

    _bypass(monkeypatch)
    mapping = _prepare_secondary(tmp_path)
    client = await client_factory(AccessLevel.ADMIN)
    item = next(r for r in (await client.get(f"{_BASE}/discogs-artists")).json()["results"]
                if r["key"] == "main:ariana grande")
    assert item["manual"]["exists"] is True

    ok = await _call(client, "POST", f"{_BASE}/discogs-artists/secondary-genres",
                     {"key": "main:ariana grande", "genres": ["Dance"], "expected_etag": item["manual"]["etag"]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["added"] == ["Dance"]
    saved = yaml.safe_load((mapping / "artist_genre.yaml").read_text(encoding="utf-8"))["ARTIST_GENRE_MAP"]
    assert saved["ariana grande"]["secondary"] == ["Jazz", "Dance"]
    backups = tmp_path / "data" / "mapping_backups" / "artist-genre"
    assert len(list(backups.glob("*.yaml"))) == 1

    stale = await _call(client, "POST", f"{_BASE}/discogs-artists/secondary-genres",
                        {"key": "main:ariana grande", "genres": ["Trap"], "expected_etag": item["manual"]["etag"]})
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "AUTO_LEARN_CONFLICT"


@pytest.mark.asyncio
async def test_secondary_rejects_unknown_genre_missing_entry_and_bad_body(client_factory, monkeypatch, tmp_path):
    _bypass(monkeypatch)
    _prepare_secondary(tmp_path)
    client = await client_factory(AccessLevel.ADMIN)
    url = f"{_BASE}/discogs-artists/secondary-genres"
    etag = next(r for r in (await client.get(f"{_BASE}/discogs-artists")).json()["results"]
                if r["key"] == "main:ariana grande")["manual"]["etag"]

    bad = await _call(client, "POST", url, {"key": "main:ariana grande", "genres": ["Schlager"], "expected_etag": etag})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "AUTO_LEARN_DISCOGS_INVALID"
    missing = await _call(client, "POST", url, {"key": "main:nix", "genres": ["Dance"], "expected_etag": etag})
    assert missing.status_code == 400
    malformed = await _call(client, "POST", url, {"key": "main:ariana grande", "genres": [], "expected_etag": "zz"})
    assert malformed.status_code == 422


@pytest.mark.asyncio
async def test_secondary_backup_failure_returns_500_and_keeps_yaml(client_factory, monkeypatch, tmp_path):
    _bypass(monkeypatch)
    mapping = _prepare_secondary(tmp_path)
    before = (mapping / "artist_genre.yaml").read_bytes()
    client = await client_factory(AccessLevel.ADMIN)
    etag = next(r for r in (await client.get(f"{_BASE}/discogs-artists")).json()["results"]
                if r["key"] == "main:ariana grande")["manual"]["etag"]

    from services.library_repair import genre

    def boom(*a, **k):
        raise OSError("kein Platz")

    monkeypatch.setattr(genre, "snapshot_mapping_file", boom)
    response = await _call(client, "POST", f"{_BASE}/discogs-artists/secondary-genres",
                           {"key": "main:ariana grande", "genres": ["Dance"], "expected_etag": etag})
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "AUTO_LEARN_WRITE_FAILED"
    assert "kein Platz" not in response.text
    assert (mapping / "artist_genre.yaml").read_bytes() == before
