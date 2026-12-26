# -*- coding: utf-8 -*-
"""Ellice-Szenarien über die echte API mit echten Dateien: manuelles Mapping
„Indie Pop“, Auto Learn „Pop“ (LEARNED), offener Konsistenzbefund."""
from __future__ import annotations

import hashlib
import json

import pytest
import pytest_asyncio
import yaml

from config import Config
from services.access_control import AccessLevel
from services.mapping_check_consistency import CHECK_LABELS
from services.mapping_check_guidance import describe_finding

_CHECKS = "/api/v1/admin/mapping-checks"
_LEARN = f"{_CHECKS}/learn-genre"
_MANUAL = "/api/v1/library/artists/Ellice/genre-mapping"
_ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    mapping = tmp_path / "mapping"
    mapping.mkdir()
    (tmp_path / "data").mkdir()
    (mapping / "artist_genre.yaml").write_text(yaml.safe_dump({"ARTIST_GENRE_MAP": {
        "ellice": {"primary": "Indie Pop", "secondary": ["R&B"], "description": "Sängerin"},
    }}, allow_unicode=True), encoding="utf-8")
    (mapping / "auto_learned_genre.json").write_text(json.dumps({"ARTIST_GENRE_MAP": {
        "Ellice": {"primary": "Pop", "secondary": [], "confidence": "LEARNED", "observations": 2,
                   "genre_counts": {"Pop": 2}, "observation_log": [{"primary": "Pop", "secondary": [], "source": "mb"}] * 2},
        "Fertig": {"primary": "Rock", "secondary": [], "confidence": "CONFIRMED", "observations": 4},
    }}), encoding="utf-8")
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(Config, "GENRE_MAPPING_DIR", mapping)
    return tmp_path


@pytest_asyncio.fixture
async def make_client(dirs):
    import httpx

    from control_center.app import create_app
    from control_center.dependencies import get_current_access_level, get_current_user_id

    clients = []

    def make(level=AccessLevel.ADMIN):
        app = create_app()
        app.dependency_overrides[get_current_access_level] = lambda: level
        app.dependency_overrides[get_current_user_id] = lambda: 42
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver", headers=_ORIGIN)
        clients.append(client)
        return client

    yield make
    for client in clients:
        await client.aclose()


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _learned(dirs):
    return json.loads((dirs / "mapping" / "auto_learned_genre.json").read_text(encoding="utf-8"))["ARTIST_GENRE_MAP"]


async def _profile(client, artist="Ellice"):
    response = await client.get(f"{_CHECKS}/artist-profile", params={"artist": artist})
    assert response.status_code == 200, response.text
    return response.json()


async def _delete(client, etag, artist="Ellice", reason="Manuell gepflegt", **kwargs):
    return await client.request("DELETE", f"{_LEARN}/{artist}", json={"expected_etag": etag, "reason": reason}, **kwargs)


@pytest.mark.asyncio
async def test_profile_compares_both_assignments_and_explains_priority(make_client):
    profile = await _profile(make_client())
    assert profile["manual"]["primary"] == "Indie Pop"
    assert (profile["learned"]["primary"], profile["learned"]["confidence"]) == ("Pop", "LEARNED")
    assert profile["effective"]["source"] == "manual"
    [finding] = profile["findings"]
    assert (finding["check"], finding["state"]) == ("auto_learned_vs_manual", "open")
    assert "manuelle" in finding["guidance"]["impact"]
    assert set(finding["guidance"]) == {"why", "sources", "impact", "todo", "action"}


@pytest.mark.asyncio
async def test_scenario_1_keeping_manual_mapping_changes_no_genre_data(make_client, dirs):
    client = make_client()
    files = [dirs / "mapping" / "artist_genre.yaml", dirs / "mapping" / "auto_learned_genre.json"]
    before = [_digest(path) for path in files]
    [finding] = (await _profile(client))["findings"]

    response = await client.post(f"{_CHECKS}/consistency/confirm",
                                 json={"check": finding["check"], "key": finding["key"]})

    assert response.json()["changed"] is True
    assert [_digest(path) for path in files] == before
    assert (await _profile(client))["findings"][0]["state"] == "manual_priority"
    rechecked = (await client.get(f"{_CHECKS}/consistency")).json()["findings"]
    assert [f["state"] for f in rechecked if f["check"] == "auto_learned_vs_manual"] == ["manual_priority"]


@pytest.mark.asyncio
async def test_scenario_2_editing_auto_learn_persists_and_detects_stale_etag(make_client, dirs):
    client = make_client()
    manual = _digest(dirs / "mapping" / "artist_genre.yaml")
    etag = (await _profile(client))["learned_etag"]
    body = {"primary": "Indie Pop", "secondary": ["Dream Pop"], "expected_etag": etag}

    assert (await client.put(f"{_LEARN}/Ellice", json=body)).status_code == 200

    profile = await _profile(client)
    assert profile["learned"]["secondary"] == ["Dream Pop"]
    assert profile["findings"] == []
    stale = await client.put(f"{_LEARN}/Ellice", json={**body, "primary": "Pop"})
    assert stale.status_code == 409
    assert _learned(dirs)["Ellice"]["primary"] == "Indie Pop"
    assert _digest(dirs / "mapping" / "artist_genre.yaml") == manual


@pytest.mark.asyncio
async def test_scenario_3_delete_removes_only_the_learned_entry(make_client, dirs):
    client = make_client()
    manual = _digest(dirs / "mapping" / "artist_genre.yaml")
    original = (dirs / "mapping" / "auto_learned_genre.json").read_bytes()
    etag = (await _profile(client))["learned_etag"]

    response = await _delete(client, etag, reason="Falsch gelernt\nsiehe Diskografie")

    assert response.status_code == 200, response.text
    assert response.json()["reason"] == "Falsch gelernt siehe Diskografie"
    assert set(_learned(dirs)) == {"Fertig"}
    assert (dirs / "mapping" / "backups" / response.json()["backup"]).read_bytes() == original
    assert _digest(dirs / "mapping" / "artist_genre.yaml") == manual
    profile = await _profile(client)
    assert profile["learned"] is None and profile["findings"] == []
    assert profile["manual"]["primary"] == "Indie Pop" and profile["effective"]["source"] == "manual"
    listed = (await client.get(_LEARN)).json()["results"]
    assert "Ellice" not in [item["artist"] for item in listed]


@pytest.mark.asyncio
async def test_scenario_4_editing_manual_mapping_reevaluates_conflict(make_client, dirs):
    client = make_client()
    learned = _digest(dirs / "mapping" / "auto_learned_genre.json")
    etag = (await _profile(client))["manual_etag"]

    response = await client.put(_MANUAL, json={"primary": "Pop", "secondary": ["R&B"], "etag": etag})

    assert response.status_code == 200, response.text
    profile = await _profile(client)
    assert profile["manual"]["primary"] == "Pop" and profile["findings"] == []
    assert _digest(dirs / "mapping" / "auto_learned_genre.json") == learned


@pytest.mark.asyncio
@pytest.mark.parametrize("kwargs,artist,status", [
    ({"reason": "   "}, "Ellice", 400),
    ({"reason": "x" * 501}, "Ellice", 400),
    ({"etag": "0" * 64}, "Ellice", 409),
    ({}, "Unbekannt", 400),
    ({"headers": {"Origin": "http://evil.example"}}, "Ellice", 403),
])
async def test_delete_rejections_leave_file_untouched(make_client, dirs, kwargs, artist, status):
    client = make_client()
    before = _digest(dirs / "mapping" / "auto_learned_genre.json")
    etag = kwargs.pop("etag", None) or (await _profile(client))["learned_etag"]

    response = await _delete(client, etag, artist=artist, **kwargs)

    assert response.status_code == status, response.text
    assert _digest(dirs / "mapping" / "auto_learned_genre.json") == before


@pytest.mark.asyncio
async def test_confirmed_entry_is_deletable_with_a_reason(make_client, dirs):
    client = make_client()
    etag = (await _profile(client))["learned_etag"]

    response = await _delete(client, etag, artist="Fertig")

    assert response.status_code == 200, response.text
    assert response.json()["artist"] == "Fertig" and response.json()["backup"]


@pytest.mark.asyncio
async def test_delete_without_backup_writes_nothing(make_client, dirs):
    client = make_client()
    before = _digest(dirs / "mapping" / "auto_learned_genre.json")
    etag = (await _profile(client))["learned_etag"]
    (dirs / "mapping" / "backups").write_text("blockiert das Backup-Verzeichnis", encoding="utf-8")

    response = await _delete(client, etag)

    assert response.status_code == 500
    assert _digest(dirs / "mapping" / "auto_learned_genre.json") == before


@pytest.mark.asyncio
async def test_delete_and_profile_require_admin(make_client):
    client = make_client(AccessLevel.MODERATOR)
    assert (await _delete(client, "0" * 64)).status_code == 403
    assert (await client.get(f"{_CHECKS}/artist-profile", params={"artist": "Ellice"})).status_code == 403


@pytest.mark.asyncio
async def test_delete_handles_artist_names_with_slash(make_client, dirs):
    path = dirs / "mapping" / "auto_learned_genre.json"
    path.write_text(json.dumps({"ARTIST_GENRE_MAP": {"AC/DC": {"primary": "Rock", "confidence": "OBSERVED"}}}),
                    encoding="utf-8")
    client = make_client()
    etag = (await _profile(client, "AC/DC"))["learned_etag"]
    assert (await _delete(client, etag, artist="AC%2FDC")).status_code == 200
    assert _learned(dirs) == {}


@pytest.mark.asyncio
async def test_overview_includes_confirmed_only_on_request(make_client):
    client = make_client()
    plain = (await client.get(_LEARN)).json()
    assert [item["artist"] for item in plain["results"]] == ["Ellice"] and "thresholds" not in plain
    full = (await client.get(_LEARN, params={"include_confirmed": "true"})).json()
    assert [item["artist"] for item in full["results"]] == ["Ellice", "Fertig"]
    assert full["thresholds"] == {"learned": 2, "confirmed": 4, "observation_log": 10}


@pytest.mark.asyncio
async def test_overview_marks_conflict_with_manual_mapping(make_client):
    client = make_client()

    async def conflicts():
        results = (await client.get(_LEARN, params={"include_confirmed": "true"})).json()["results"]
        return {item["artist"]: item["conflict"] for item in results}

    assert await conflicts() == {"Ellice": {"effective": True, "state": "open"}, "Fertig": None}
    await client.post(f"{_CHECKS}/consistency/confirm", json={"check": "auto_learned_vs_manual", "key": "Ellice"})
    assert (await conflicts())["Ellice"]["state"] == "manual_priority"


def test_every_consistency_check_has_guidance():
    assert [check for check in CHECK_LABELS if not describe_finding({"check": check})["guidance"]] == []
