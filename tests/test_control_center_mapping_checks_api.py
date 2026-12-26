# -*- coding: utf-8 -*-
"""API-Sicherheit und Read-only-Verhalten der Mapping Checks."""

from __future__ import annotations

import pytest
import pytest_asyncio

from config import Config
from services.access_control import AccessLevel


_BASE = "/api/v1/admin/mapping-checks"
_ORIGIN = {"Origin": "http://testserver"}
_BODY = {
    "check": "case_preserve_vs_overrides",
    "key": "nicht-vorhandener-testbefund",
}

ENDPOINTS = [
    ("GET", f"{_BASE}/yaml", None),
    ("GET", f"{_BASE}/json", None),
    ("GET", f"{_BASE}/consistency", None),
    ("GET", f"{_BASE}/all", None),
    ("GET", f"{_BASE}/learn-genre", None),
    (
        "PUT",
        f"{_BASE}/learn-genre/Artist%20Observed",
        {
            "primary": "Rap",
            "secondary": ["Hip Hop"],
            "expected_etag": "0" * 64,
        },
    ),
    (
        "POST",
        f"{_BASE}/learn-genre/Artist%20Observed/promote",
        {"expected_etag": "0" * 64},
    ),
    ("POST", f"{_BASE}/consistency/confirm", _BODY),
    ("POST", f"{_BASE}/consistency/unconfirm", _BODY),
]


@pytest_asyncio.fixture
async def client_factory(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(Config, "GENRE_MAPPING_DIR", tmp_path / "mapping")
    (tmp_path / "data").mkdir()
    (tmp_path / "mapping").mkdir()

    import httpx

    from control_center.app import create_app
    from control_center.dependencies import get_current_access_level

    clients = []

    async def make(level=None):
        app = create_app()
        if level is not None:
            app.dependency_overrides[get_current_access_level] = lambda: level

        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        )
        clients.append(client)
        return client

    yield make

    for client in clients:
        await client.aclose()


async def _call(client, method, path, body):
    return await client.request(
        method,
        path,
        json=body,
        headers=_ORIGIN,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "level",
    [AccessLevel.PUBLIC, AccessLevel.USER, AccessLevel.MODERATOR],
    ids=lambda level: level.name,
)
@pytest.mark.parametrize(
    "method,path,body",
    ENDPOINTS,
    ids=[f"{method} {path.rsplit('/', 1)[-1]}" for method, path, _ in ENDPOINTS],
)
async def test_every_endpoint_rejects_roles_below_admin(
    client_factory, monkeypatch, level, method, path, body
):
    monkeypatch.setattr(
        Config,
        "CONTROL_CENTER_DEV_AUTH_BYPASS",
        property(lambda self: True),
    )
    client = await client_factory(level)

    response = await _call(client, method, path, body)

    assert response.status_code == 403, response.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "level",
    [AccessLevel.ADMIN, AccessLevel.OWNER],
    ids=lambda level: level.name,
)
@pytest.mark.parametrize(
    "method,path,body",
    ENDPOINTS,
)
async def test_admin_and_owner_pass_authorization(
    client_factory, monkeypatch, level, method, path, body
):
    monkeypatch.setattr(
        Config,
        "CONTROL_CENTER_DEV_AUTH_BYPASS",
        property(lambda self: True),
    )
    client = await client_factory(level)

    response = await _call(client, method, path, body)

    assert response.status_code not in (401, 403), response.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method,path,body",
    ENDPOINTS,
)
async def test_every_endpoint_requires_session(
    client_factory, method, path, body
):
    client = await client_factory()

    response = await _call(client, method, path, body)

    assert response.status_code == 401, response.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "action",
    ["confirm", "unconfirm"],
)
async def test_write_actions_reject_missing_origin(
    client_factory, monkeypatch, action
):
    monkeypatch.setattr(
        Config,
        "CONTROL_CENTER_DEV_AUTH_BYPASS",
        property(lambda self: True),
    )
    client = await client_factory(AccessLevel.ADMIN)

    if action.startswith("learn-genre/"):
        if action.endswith("/promote"):
            response = await client.post(
                f"{_BASE}/{action}",
                json={"expected_etag": "0" * 64},
            )
        else:
            response = await client.put(
                f"{_BASE}/{action}",
                json={
                    "primary": "Rap",
                    "secondary": [],
                    "expected_etag": "0" * 64,
                },
            )
    else:
        response = await client.post(
            f"{_BASE}/consistency/{action}",
            json=_BODY,
        )

    assert response.status_code == 403, response.text


@pytest.mark.asyncio
async def test_get_checks_do_not_modify_mapping_or_whitelist(
    client_factory, monkeypatch, tmp_path
):
    monkeypatch.setattr(
        Config,
        "CONTROL_CENTER_DEV_AUTH_BYPASS",
        property(lambda self: True),
    )
    client = await client_factory(AccessLevel.ADMIN)

    mapping_dir = tmp_path / "mapping"
    data_dir = tmp_path / "data"

    before = {
        str(path.relative_to(tmp_path)): path.read_bytes()
        for path in tmp_path.rglob("*")
        if path.is_file() and not path.name.endswith(".lock")
    }

    for endpoint in ("yaml", "json", "consistency", "all", "learn-genre"):
        response = await client.get(f"{_BASE}/{endpoint}")
        assert response.status_code == 200, response.text

    after = {
        str(path.relative_to(tmp_path)): path.read_bytes()
        for path in tmp_path.rglob("*")
        if path.is_file() and not path.name.endswith(".lock")
    }

    assert after == before
    assert not (data_dir / "consistency_whitelist.json").exists()

def _prepare_api_test_finding(tmp_path, *, confirmed=False):
    import json

    mapping_dir = tmp_path / "mapping"
    data_dir = tmp_path / "data"
    mapping_dir.mkdir(exist_ok=True)
    data_dir.mkdir(exist_ok=True)

    (mapping_dir / "case_preserve.yaml").write_text(
        "case_preserve:\n"
        "  test_artist: TEST_ARTIST\n",
        encoding="utf-8",
    )

    (mapping_dir / "artist_overrides.json").write_text(
        json.dumps({"test_artist": "OTHER_ARTIST"}, indent=2),
        encoding="utf-8",
    )

    whitelist = data_dir / "consistency_whitelist.json"
    entries = []
    if confirmed:
        entries.append({
            "check": "case_preserve_vs_overrides",
            "key": "test_artist",
            "at": "2026-12-18T00:00:00",
        })

    whitelist.write_text(
        json.dumps({"confirmed": entries}, indent=2),
        encoding="utf-8",
    )

    return whitelist


@pytest.mark.asyncio
async def test_api_confirm_persists_finding_and_creates_backup(
    client_factory, monkeypatch, tmp_path
):
    import json

    monkeypatch.setattr(
        Config,
        "CONTROL_CENTER_DEV_AUTH_BYPASS",
        property(lambda self: True),
    )
    client = await client_factory(AccessLevel.ADMIN)

    whitelist = _prepare_api_test_finding(tmp_path)
    mapping_dir = tmp_path / "mapping"
    mapping_before = {
        path.name: path.read_bytes()
        for path in mapping_dir.iterdir()
        if path.is_file()
    }

    response = await _call(
        client,
        "POST",
        f"{_BASE}/consistency/confirm",
        {
            "check": "case_preserve_vs_overrides",
            "key": "test_artist",
        },
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["changed"] is True
    assert result["backup"]

    backup = tmp_path / "data" / "backups" / result["backup"]
    assert backup.is_file()

    saved = json.loads(whitelist.read_text(encoding="utf-8"))
    assert any(
        item.get("check") == "case_preserve_vs_overrides"
        and item.get("key") == "test_artist"
        for item in saved["confirmed"]
    )

    mapping_after = {
        path.name: path.read_bytes()
        for path in mapping_dir.iterdir()
        if path.is_file()
    }
    assert mapping_after == mapping_before


@pytest.mark.asyncio
async def test_api_unconfirm_removes_finding_and_creates_backup(
    client_factory, monkeypatch, tmp_path
):
    import json

    monkeypatch.setattr(
        Config,
        "CONTROL_CENTER_DEV_AUTH_BYPASS",
        property(lambda self: True),
    )
    client = await client_factory(AccessLevel.ADMIN)

    whitelist = _prepare_api_test_finding(tmp_path, confirmed=True)
    mapping_dir = tmp_path / "mapping"
    mapping_before = {
        path.name: path.read_bytes()
        for path in mapping_dir.iterdir()
        if path.is_file()
    }

    response = await _call(
        client,
        "POST",
        f"{_BASE}/consistency/unconfirm",
        {
            "check": "case_preserve_vs_overrides",
            "key": "test_artist",
        },
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["changed"] is True
    assert result["backup"]

    backup = tmp_path / "data" / "backups" / result["backup"]
    assert backup.is_file()

    saved = json.loads(whitelist.read_text(encoding="utf-8"))
    assert saved["confirmed"] == []

    mapping_after = {
        path.name: path.read_bytes()
        for path in mapping_dir.iterdir()
        if path.is_file()
    }
    assert mapping_after == mapping_before


@pytest.mark.asyncio
async def test_learn_genre_returns_only_observed_entries_and_is_read_only(
    client_factory, monkeypatch, tmp_path
):
    import json

    monkeypatch.setattr(
        Config,
        "CONTROL_CENTER_DEV_AUTH_BYPASS",
        property(lambda self: True),
    )
    client = await client_factory(AccessLevel.ADMIN)

    mapping_file = tmp_path / "mapping" / "auto_learned_genre.json"
    payload = {
        "ARTIST_GENRE_MAP": {
            "Artist Observed": {
                "confidence": "OBSERVED",
                "primary": "Hip Hop",
                "secondary": ["Rap", "Trap"],
                "genre_counts": {"Hip Hop": 2},
                "description": "Auto-learned via MusicBrainz",
                "observations": 2,
                "observation_log": [
                    {
                        "primary": "Hip Hop",
                        "secondary": ["Rap"],
                        "source": "MusicBrainz",
                    },
                    {
                        "primary": "Hip Hop",
                        "secondary": ["Trap"],
                        "source": "MusicBrainz",
                    },
                ],
            },
            "Artist Learned": {
                "confidence": "LEARNED",
                "primary": "Pop",
                "secondary": [],
                "genre_counts": {"Pop": 3},
                "description": "Auto-learned via rule",
                "observations": 3,
                "observation_log": [],
            },
            "Artist Confirmed": {
                "confidence": "CONFIRMED",
                "primary": "Rock",
                "secondary": [],
                "genre_counts": {"Rock": 4},
                "description": "Manually confirmed",
                "observations": 4,
                "observation_log": [],
            },
        }
    }
    original = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    mapping_file.write_bytes(original)

    response = await client.get(f"{_BASE}/learn-genre")

    assert response.status_code == 200, response.text
    data = response.json()

    assert len(data["etag"]) == 64
    assert data["kind"] == "learn_genre"
    assert data["observed"] == 1
    assert len(data["results"]) == 2
    assert data["counts"] == {"OBSERVED": 1, "LEARNED": 1, "CONFIRMED": 1}

    results_by_artist = {
        result["artist"]: result for result in data["results"]
    }

    item = results_by_artist["Artist Observed"]
    assert item["confidence"] == "OBSERVED"
    assert item["primary"] == "Hip Hop"
    assert item["secondary"] == ["Rap", "Trap"]
    assert item["sources"] == ["MusicBrainz"]
    assert item["observations"] == 2
    assert len(item["observation_log"]) == 2
    assert item["observation_log"][1]["secondary"] == ["Trap"]

    learned = results_by_artist["Artist Learned"]
    assert learned["confidence"] == "LEARNED"
    assert learned["primary"] == "Pop"

    # CONFIRMED bleibt außerhalb dieser Ansicht.
    assert "Artist Confirmed" not in results_by_artist

    # Der GET-Endpunkt darf die Quelldatei nicht verändern.
    assert mapping_file.read_bytes() == original


def _prepare_learn_genre_api_test(tmp_path):
    import json

    mapping_dir = tmp_path / "mapping"
    mapping_dir.mkdir(exist_ok=True)

    mapping_file = mapping_dir / "auto_learned_genre.json"
    payload = {
        "ARTIST_GENRE_MAP": {
            "Artist Observed": {
                "confidence": "OBSERVED",
                "primary": "Hip Hop",
                "secondary": ["Rap"],
                "genre_counts": {"Hip Hop": 2, "Rap": 1},
                "description": "Auto-learned via MusicBrainz",
                "observations": 2,
                "observation_log": [
                    {
                        "primary": "Hip Hop",
                        "secondary": ["Rap"],
                        "source": "MusicBrainz",
                    },
                    {
                        "primary": "Hip Hop",
                        "secondary": [],
                        "source": "MusicBrainz",
                    },
                ],
            }
        }
    }
    mapping_file.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    manual_file = mapping_dir / "artist_genre.yaml"
    manual_original = (
        "ARTIST_GENRE_MAP:\n"
        "  Manual Artist:\n"
        "    primary: Deutschrap\n"
        "    secondary: [Hip Hop]\n"
    )
    manual_file.write_text(manual_original, encoding="utf-8")

    return mapping_file, manual_file, manual_original


@pytest.mark.asyncio
async def test_api_update_learn_genre_saves_override_and_backup(
    client_factory, monkeypatch, tmp_path
):
    import json

    monkeypatch.setattr(
        Config,
        "CONTROL_CENTER_DEV_AUTH_BYPASS",
        property(lambda self: True),
    )
    client = await client_factory(AccessLevel.ADMIN)

    mapping_file, manual_file, manual_original = (
        _prepare_learn_genre_api_test(tmp_path)
    )

    get_response = await client.get(f"{_BASE}/learn-genre")
    assert get_response.status_code == 200, get_response.text
    etag = get_response.json()["etag"]

    response = await _call(
        client,
        "PUT",
        f"{_BASE}/learn-genre/Artist%20Observed",
        {
            "primary": "Deutschrap",
            "secondary": ["Hip Hop", "Rap"],
            "expected_etag": etag,
        },
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["changed"] is True
    assert result["artist"] == "Artist Observed"
    assert result["backup"]
    assert len(result["etag"]) == 64

    backup = tmp_path / "mapping" / "backups" / result["backup"]
    assert backup.is_file()

    saved = json.loads(mapping_file.read_text(encoding="utf-8"))
    entry = saved["ARTIST_GENRE_MAP"]["Artist Observed"]

    assert entry["primary"] == "Deutschrap"
    assert entry["secondary"] == ["Hip Hop", "Rap"]
    assert entry["confidence"] == "OBSERVED"
    assert entry["observations"] == 2
    assert len(entry["observation_log"]) == 2
    assert entry["genre_counts"] == {"Hip Hop": 2, "Rap": 1}
    assert entry["manual_genre_override"]["primary"] == "Deutschrap"
    assert entry["manual_genre_override"]["updated_by"]

    # Die manuelle Mapping-Datei darf nicht verändert werden.
    assert manual_file.read_text(encoding="utf-8") == manual_original


@pytest.mark.asyncio
async def test_api_promote_observed_to_learned_without_fake_observations(
    client_factory, monkeypatch, tmp_path
):
    import json

    monkeypatch.setattr(
        Config,
        "CONTROL_CENTER_DEV_AUTH_BYPASS",
        property(lambda self: True),
    )
    client = await client_factory(AccessLevel.ADMIN)

    mapping_file, manual_file, manual_original = (
        _prepare_learn_genre_api_test(tmp_path)
    )

    get_response = await client.get(f"{_BASE}/learn-genre")
    assert get_response.status_code == 200, get_response.text
    etag = get_response.json()["etag"]

    response = await _call(
        client,
        "POST",
        f"{_BASE}/learn-genre/Artist%20Observed/promote",
        {"expected_etag": etag},
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["changed"] is True
    assert result["backup"]
    assert len(result["etag"]) == 64

    backup = tmp_path / "mapping" / "backups" / result["backup"]
    assert backup.is_file()

    saved = json.loads(mapping_file.read_text(encoding="utf-8"))
    entry = saved["ARTIST_GENRE_MAP"]["Artist Observed"]

    assert entry["confidence"] == "LEARNED"
    assert entry["manual_confidence_floor"] == "LEARNED"
    assert entry["manual_confidence"]["floor"] == "LEARNED"
    assert entry["observations"] == 2
    assert len(entry["observation_log"]) == 2
    assert entry["genre_counts"] == {"Hip Hop": 2, "Rap": 1}

    assert manual_file.read_text(encoding="utf-8") == manual_original


@pytest.mark.asyncio
async def test_api_learn_genre_rejects_stale_etag_without_overwriting(
    client_factory, monkeypatch, tmp_path
):
    import json

    monkeypatch.setattr(
        Config,
        "CONTROL_CENTER_DEV_AUTH_BYPASS",
        property(lambda self: True),
    )
    client = await client_factory(AccessLevel.ADMIN)

    mapping_file, manual_file, manual_original = (
        _prepare_learn_genre_api_test(tmp_path)
    )

    get_response = await client.get(f"{_BASE}/learn-genre")
    assert get_response.status_code == 200, get_response.text
    stale_etag = get_response.json()["etag"]

    # Simuliert eine parallele Änderung durch einen anderen Prozess.
    payload = json.loads(mapping_file.read_text(encoding="utf-8"))
    payload["external_change"] = "parallel"
    mapping_file.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    externally_changed = mapping_file.read_bytes()

    response = await _call(
        client,
        "PUT",
        f"{_BASE}/learn-genre/Artist%20Observed",
        {
            "primary": "Deutschrap",
            "secondary": [],
            "expected_etag": stale_etag,
        },
    )

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "LEARN_GENRE_CONFLICT"
    assert mapping_file.read_bytes() == externally_changed
    assert manual_file.read_text(encoding="utf-8") == manual_original

    # Ein Konflikt darf kein Backup und keine partielle Änderung erzeugen.
    backup_dir = tmp_path / "mapping" / "backups"
    assert not backup_dir.exists()


@pytest.mark.asyncio
async def test_consistency_findings_carry_severity_and_link_to_the_entry(client_factory, monkeypatch, tmp_path):
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: True))
    client = await client_factory(AccessLevel.ADMIN)
    mapping = tmp_path / "mapping"
    (mapping / "genre_hierarchy.yaml").write_text("GENRE_HIERARCHY:\n  Pop: null\n", encoding="utf-8")
    (mapping / "genre_aliases.yaml").write_text("GENRE_ALIASES:\n  r & b: Soul\n", encoding="utf-8")
    (mapping / "case_preserve.yaml").write_text("case_preserve:\n  duo: A & B\n", encoding="utf-8")

    single = (await client.get(f"{_BASE}/consistency")).json()
    combined = (await client.get(f"{_BASE}/all")).json()["consistency"]
    assert single["findings"] == combined["findings"]
    assert {f["check"]: (f["severity"], f["link"]) for f in single["findings"]} == {
        "genre_alias_target": ("warning", "/mappings?type=genre-aliases&q=r+%26+b"),
        "case_preserve_solo_group_mapping": ("warning", "/artist-identity/case-preserve?q=duo"),
    }


@pytest.mark.asyncio
async def test_broken_files_name_the_ways_to_repair_them(client_factory):
    mapping = Config.GENRE_MAPPING_DIR
    broken = "a: [\n"
    for name in ("genre_aliases.yaml", "genre_hierarchy.yaml", "artist_genre.yaml"):
        (mapping / name).write_text(broken, encoding="utf-8")
    (mapping / "genre_filters.yaml").write_text("IGNORE_SECONDARY: []\n", encoding="utf-8")
    (mapping / "artist_overrides.json").write_text("{", encoding="utf-8")
    client = await client_factory(AccessLevel.ADMIN)

    yaml_items = {i["filename"]: i for i in (await client.get(f"{_BASE}/yaml")).json()["results"]}
    line = yaml_items["genre_aliases.yaml"]["line"]
    assert yaml_items["genre_aliases.yaml"]["repair"] == [
        {"kind": "yaml", "link": f"/mappings?type=genre-aliases&open=yaml&line={line}"},
        {"kind": "versions", "link": "/mappings?type=genre-aliases&open=versions"},
    ]
    assert [w["kind"] for w in yaml_items["genre_hierarchy.yaml"]["repair"]] == ["versions"]
    assert yaml_items["artist_genre.yaml"]["repair"] == []
    assert "repair" not in yaml_items["genre_filters.yaml"]

    json_items = (await client.get(f"{_BASE}/json")).json()["results"]
    assert [i["repair"] for i in json_items] == [[]]
    everything = (await client.get(f"{_BASE}/all")).json()
    assert all("repair" in i for i in everything["yaml"]["results"] if not i["ok"])
