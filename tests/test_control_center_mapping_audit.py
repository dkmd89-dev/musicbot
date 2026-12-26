# -*- coding: utf-8 -*-
"""Gemeinsames Änderungsprotokoll: ein Eintrag je Schreibvorgang, Begründung beim Löschen."""
from __future__ import annotations

import json

import pytest
import pytest_asyncio
import yaml

from config import Config
from services.access_control import AccessLevel

_V1 = "/api/v1/admin"
_AM = f"{_V1}/artist-mapping"
_AL = f"{_V1}/auto-learn"
_MC = f"{_V1}/mapping-checks"
_MAP = f"{_V1}/mappings"
_AUDIT = f"{_V1}/mapping-audit"
_ARTIST = "/api/v1/library/artists"
_ORIGIN = {"Origin": "http://testserver"}
_REASON = {"reason": "Doppelt angelegt"}


def _learned(confidence: str) -> dict:
    return {"confidence": confidence, "primary": "Pop", "secondary": [], "genre_counts": {"Pop": 2},
            "observations": 2, "observation_log": [{"primary": "Pop", "secondary": [], "source": "MusicBrainz"}]}


@pytest.fixture
def mapping(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(Config, "GENRE_MAPPING_DIR", tmp_path / "mapping")
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: True))
    (tmp_path / "data").mkdir()
    root = tmp_path / "mapping"
    root.mkdir()
    files = {
        "artist_overrides.json": json.dumps({"2pac": "2Pac"}),
        "known_artists.yaml": yaml.safe_dump({"known_artists": ["Gentleman"]}),
        "case_preserve.yaml": yaml.safe_dump({"case_preserve": {"sdp": "SDP"}}),
        "artist_genre.yaml": yaml.safe_dump({"ARTIST_GENRE_MAP": {"Nina": {"primary": "Pop", "secondary": []}}}),
        "genre_filters.yaml": yaml.safe_dump({"IGNORE_SECONDARY": ["rock", "indie"]}),
        "genre_aliases.yaml": yaml.safe_dump({"GENRE_ALIASES": {"german rap": "Deutschrap"}}),
        "special_channel.yaml": yaml.safe_dump({"SPECIAL_CHANNELS": {"Podcast": ["Mordlust", "Boxengasse"]}}),
        "auto_learned_artist_aliases.json": json.dumps({"auto_learned": {"EminemMusic": "Eminem"}}),
        "auto_learned_featured_artists.json": json.dumps({"featured_artists": {"Noah": {
            "canonical": "Noah", "observations": 1, "primary_artists": ["Gustav"], "role": "featured_artist",
            "sources": ["metadata"], "status": "OBSERVED"}}}),
        "discogs_artist_ids.json": json.dumps({"version": 1, "artists": {"featured:juju": {
            "artist_name": "Juju", "status": "unresolved", "discogs_artist_id": None, "candidates": []}}}),
        "auto_learned_genre.json": json.dumps({"ARTIST_GENRE_MAP": {
            "Watching": _learned("OBSERVED"), "Closed": _learned("CONFIRMED")}}),
    }
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf-8")
    return root


@pytest_asyncio.fixture
async def client(mapping):
    import httpx

    from control_center.app import create_app
    from control_center.dependencies import get_current_access_level

    app = create_app()
    app.dependency_overrides[get_current_access_level] = lambda: AccessLevel.ADMIN
    async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver", headers=_ORIGIN) as c:
        yield c


async def _entries(client, *areas) -> list:
    response = await client.get(_AUDIT, params=[("area", area) for area in areas])
    assert response.status_code == 200, response.text
    return response.json()["entries"]


async def _ok(client, method: str, path: str, **kwargs) -> dict:
    response = await client.request(method, path, **kwargs)
    assert response.status_code == 200, f"{method} {path}: {response.text}"
    return response.json()


async def _one_more(client, area: str, action: str, subject: str, method: str, path: str, **kwargs) -> dict:
    """Führt den Schreibweg aus und verlangt genau einen neuen Protokolleintrag."""
    before = len(await _entries(client))
    await _ok(client, method, path, **kwargs)
    entries = await _entries(client)
    assert len(entries) == before + 1, entries
    newest = entries[0]
    assert (newest["area"], newest["action"], newest["subject"]) == (area, action, subject), newest
    return newest


async def _etag(client, path: str) -> str:
    return (await _ok(client, "GET", path))["etag"]


@pytest.mark.asyncio
@pytest.mark.parametrize("area,name,value", [
    ("overrides", "neu", "Neu"), ("known-artists", "Neu", None), ("case-preserve", "neu", "NEU")])
async def test_artist_identity_writes(client, area, name, value):
    url, logged = f"{_AM}/{area}", "artist-overrides" if area == "overrides" else area
    body = {"name": name, "expected_etag": await _etag(client, url), **({"value": value} if value else {})}
    await _one_more(client, logged, "saved", name, "POST", url, json=body)

    change = {"value": "Anders"} if value else {"new_name": "Anders"}
    renamed = name if value else "Anders"
    await _one_more(client, logged, "saved", renamed, "PUT", f"{url}?name={name}",
                    json={**change, "expected_etag": await _etag(client, url)})

    gone = f"{url}?name={renamed}&expected_etag={await _etag(client, url)}"
    for body in (None, {}, {"reason": "   "}):
        assert (await client.request("DELETE", gone, json=body)).status_code == 422, logged
    entry = await _one_more(client, logged, "removed", renamed, "DELETE", gone, json=_REASON)
    assert entry["reason"] == "Doppelt angelegt" and entry["role"] == "ADMIN"
    # Alle drei Einträge erscheinen unter dem Filter des "Protokoll"-Knopfs der Seite.
    assert len(await _entries(client, "artist-overrides", "known-artists", "case-preserve")) == 3


@pytest.mark.asyncio
async def test_featured_artist_writes(client):
    url = f"{_AL}/featured-artists"
    await _one_more(client, "featured-artists", "saved", "Noah", "PUT", f"{url}?name=Noah",
                    json={"canonical": "Noah", "primary_artists": ["Gustav", "Lea"], "expected_etag": await _etag(client, url)})
    await _one_more(client, "featured-artists", "promoted", "Noah", "POST", f"{url}/promote?name=Noah",
                    json={"expected_etag": await _etag(client, url)})
    gone = f"{url}?name=Noah&expected_etag={await _etag(client, url)}"
    assert (await client.request("DELETE", gone)).status_code == 422
    await _one_more(client, "featured-artists", "removed", "Noah", "DELETE", gone, json=_REASON)


@pytest.mark.asyncio
async def test_alias_and_discogs_writes(client):
    url = f"{_AL}/artist-aliases"
    await _one_more(client, "artist-aliases", "saved", "lea_music", "POST", url,
                    json={"raw": "lea_music", "canonical": "Lea", "expected_etag": await _etag(client, url)})
    await _one_more(client, "artist-aliases", "saved", "lea_music", "PUT", f"{url}?name=lea_music",
                    json={"canonical": "LEA", "expected_etag": await _etag(client, url)})
    gone = f"{url}?name=lea_music&expected_etag={await _etag(client, url)}"
    assert (await client.request("DELETE", gone)).status_code == 422
    await _one_more(client, "artist-aliases", "removed", "lea_music", "DELETE", gone, json=_REASON)

    url = f"{_AL}/discogs-artists"
    gone = f"{url}?key=featured%3Ajuju&expected_etag={await _etag(client, url)}"
    assert (await client.request("DELETE", gone)).status_code == 422
    await _one_more(client, "discogs-artists", "removed", "featured:juju", "DELETE", gone, json=_REASON)


@pytest.mark.asyncio
async def test_learn_genre_writes_and_confirmed_can_be_deleted(client, mapping):
    url = f"{_MC}/learn-genre"

    async def etag() -> str:
        return (await _ok(client, "GET", f"{_MC}/artist-profile?artist=Watching"))["learned_etag"]

    await _one_more(client, "learn-genre", "promoted", "Watching", "POST", f"{url}/Watching/promote",
                    json={"expected_etag": await etag()})
    await _one_more(client, "learn-genre", "saved", "Watching", "PUT", f"{url}/Watching",
                    json={"primary": "Rap", "secondary": [], "expected_etag": await etag()})
    await _one_more(client, "artist-genre", "saved", "watching", "POST", f"{url}/Watching/transfer",
                    json={"expected_etag": await etag()})

    profile = await _ok(client, "GET", f"{_MC}/artist-profile?artist=Closed")
    assert profile["learned"]["deletable"] is True and profile["learned"]["editable"] is False
    refused = await client.put(f"{url}/Closed", json={"primary": "Rap", "secondary": [], "expected_etag": await etag()})
    assert refused.status_code == 400
    await _one_more(client, "learn-genre", "removed", "Closed", "DELETE", f"{url}/Closed",
                    json={**_REASON, "expected_etag": await etag()})
    stored = json.loads((mapping / "auto_learned_genre.json").read_text(encoding="utf-8"))["ARTIST_GENRE_MAP"]
    assert "Closed" not in stored and "Watching" in stored


@pytest.mark.asyncio
async def test_confirmations_log_only_real_changes(client):
    body = {"check": "case_preserve_vs_overrides", "key": "sdp"}
    response = await client.post(f"{_MC}/consistency/unconfirm", json=body)
    assert response.status_code == 200 and response.json()["changed"] is False
    assert await _entries(client) == []


@pytest.mark.asyncio
async def test_artist_genre_writes(client):
    url = f"{_ARTIST}/Nina/genre-mapping"
    etag = await _etag(client, url)
    await _one_more(client, "artist-genre", "saved", "Nina", "PUT", url,
                    json={"primary": "Rock", "secondary": [], "etag": etag})
    etag = await _etag(client, url)
    assert (await client.request("DELETE", url, json={"etag": etag})).status_code == 422
    await _one_more(client, "artist-genre", "removed", "Nina", "DELETE", url, json={**_REASON, "etag": etag})


@pytest.mark.asyncio
@pytest.mark.parametrize("mapping_id,filename,kept,reduced", [
    ("genre-filters", "genre_filters.yaml", {"values": ["rock", "indie", "emo"]}, {"values": ["rock", "emo"]}),
    ("special-channels", "special_channel.yaml",
     {"categories": [{"name": "Podcast", "channels": ["Mordlust", "Boxengasse", "Neu"]}]},
     {"categories": [{"name": "Podcast", "channels": ["Mordlust", "Neu"]}]}),
])
async def test_removing_entries_through_an_editor_needs_a_reason(client, mapping, mapping_id, filename, kept, reduced):
    url = f"{_MAP}/{mapping_id}"
    await _one_more(client, mapping_id, "saved", "", "PUT", url, json={**kept, "etag": await _etag(client, url)})

    etag, before = await _etag(client, url), (mapping / filename).read_bytes()
    refused = await client.put(url, json={**reduced, "etag": etag})
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "MAPPING_REASON_REQUIRED", refused.text
    assert (mapping / filename).read_bytes() == before

    stale = await client.put(url, json={**reduced, "etag": "0" * 16})
    assert stale.status_code == 409, stale.text

    entry = await _one_more(client, mapping_id, "removed", "", "PUT", url, json={**reduced, **_REASON, "etag": etag})
    assert entry["reason"] == "Doppelt angelegt"


@pytest.mark.asyncio
async def test_genre_analysis_log_keeps_its_own_areas(client):
    url = f"{_AM}/known-artists"
    await _ok(client, "POST", url, json={"name": "Neu", "expected_etag": await _etag(client, url)})
    filters = f"{_MAP}/genre-filters"
    await _ok(client, "PUT", filters, json={"values": ["rock", "indie", "emo"], "etag": await _etag(client, filters)})

    analysis = await _ok(client, "GET", f"{_V1}/genre-analysis/audit")
    assert [e["area"] for e in analysis["entries"]] == ["genre-filters"] and analysis["total"] == 1
    assert [e["area"] for e in await _entries(client)] == ["genre-filters", "known-artists"]
    assert [e["area"] for e in await _entries(client, "known-artists")] == ["known-artists"]


@pytest.mark.asyncio
@pytest.mark.parametrize("level", [AccessLevel.PUBLIC, AccessLevel.USER, AccessLevel.MODERATOR], ids=lambda l: l.name)
async def test_log_is_admin_only(mapping, level):
    import httpx

    from control_center.app import create_app
    from control_center.dependencies import get_current_access_level

    app = create_app()
    app.dependency_overrides[get_current_access_level] = lambda: level
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as c:
        assert (await c.get(_AUDIT)).status_code == 403
