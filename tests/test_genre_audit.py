# -*- coding: utf-8 -*-
"""Protokoll der Genre-Änderungen: Speicher, API und alle Schreibwege, die es füllen."""
from __future__ import annotations

import json
import stat

import pytest

from config import Config
from services import genre_audit as ga
from services.access_control import AccessLevel
from tests.test_control_center_genre_analysis_api import _A, _AL, _FINDING, _SAME_ORIGIN, env  # noqa: F401

_M = "/api/v1/admin/mappings"
_WHO = {"user_id": 7, "role": "ADMIN", "area": ga.AREA_ANALYSIS}


@pytest.fixture
def path(tmp_path):
    return ga.audit_path(tmp_path / "data")


# ── Speicher ─────────────────────────────────────────────────────────────


def test_entries_are_appended_and_read_newest_first(path):
    for genre in ("a", "b", "c"):
        assert ga.record(path, action="ignored", genre=genre, **_WHO)
    entries, total = ga.read_entries(path, 2)
    assert [e["genre"] for e in entries] == ["c", "b"] and total == 3
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_missing_log_is_empty(path):
    assert ga.read_entries(path, 10) == ([], 0)


def test_line_breaks_in_the_reason_cannot_forge_entries(path):
    ga.record(path, action="ignored", genre="a", reason='x\n{"ts": "1", "action": "removed"}', **_WHO)
    assert ga.read_entries(path, 10)[1] == 1


def test_truncated_or_foreign_lines_do_not_hide_later_entries(path):
    path.parent.mkdir(parents=True)
    path.write_text('[1]\n{"ts": "x", "acti', encoding="utf-8")
    ga.record(path, action="ignored", genre="neu", **_WHO)
    assert [e["genre"] for e in ga.read_entries(path, 10)[0]] == ["neu"]


def test_only_the_latest_decision_before_reopening_is_marked_reverted(path):
    for action in ("ignored", "deferred", "reopened", "rejected"):
        ga.record(path, action=action, genre="x", ref="check:x", **_WHO)
    ga.record(path, action="ignored", genre="y", ref="check:y", **_WHO)
    marks = [(e["action"], e["reverted"]) for e in ga.read_entries(path, 10)[0]]
    assert marks == [("ignored", False), ("rejected", False), ("reopened", False), ("deferred", True), ("ignored", False)]


def test_unwritable_log_is_reported_but_never_raises(tmp_path, caplog):
    (tmp_path / "datei").write_text("", encoding="utf-8")
    assert not ga.record(tmp_path / "datei" / "log.jsonl", action="ignored", genre="g", reason="geheim", **_WHO)
    assert "nicht schreibbar" in caplog.text and "geheim" not in caplog.text


def test_long_change_lists_are_shortened_with_their_count():
    text = ga.describe_changes([f"g{i}" for i in range(25)], ["weg"])
    assert "(+5 weitere)" in text and text.endswith("Entfernt: weg")


# ── API ──────────────────────────────────────────────────────────────────


async def _log(client):
    r = await client.get(f"{_A}/audit")
    assert r.status_code == 200, r.text
    return r.json()["entries"]


@pytest.mark.asyncio
@pytest.mark.parametrize("level", [AccessLevel.PUBLIC, AccessLevel.USER, AccessLevel.MODERATOR], ids=lambda l: l.name)
async def test_log_requires_admin(env, level):  # noqa: F811
    assert (await env[0](level).get(f"{_A}/audit")).status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", ["0", "501", "x"])
async def test_limit_is_bounded(env, limit):  # noqa: F811
    assert (await env[0](AccessLevel.ADMIN).get(f"{_A}/audit?limit={limit}")).status_code == 422


@pytest.mark.asyncio
async def test_decision_and_reopening_are_logged_with_user_role_and_reason(env):  # noqa: F811
    client = env[0](AccessLevel.ADMIN)
    body = {**_FINDING, "reason": "ignored", "note": "  Eigener Stil  "}
    for _ in range(2):  # Die Wiederholung ändert nichts und gehört nicht ins Protokoll.
        assert (await client.post(f"{_A}/decision", json=body, headers=_SAME_ORIGIN)).status_code == 200
    [entry] = await _log(client)
    assert (entry["action"], entry["genre"], entry["reason"], entry["role"]) == ("ignored", "alternative", "Eigener Stil", "ADMIN")
    assert entry["user_id"] is not None and entry["ts"] and entry["detail"] == "Befund: ohne Zuordnung"
    await client.post(f"{_A}/decision/remove", json=_FINDING, headers=_SAME_ORIGIN)
    assert [(e["action"], e["reverted"]) for e in await _log(client)] == [("reopened", False), ("ignored", True)]


@pytest.mark.asyncio
async def test_rejected_requests_are_not_logged(env):  # noqa: F811
    client = env[0](AccessLevel.ADMIN)
    await client.post(f"{_A}/decision", json={**_FINDING, "reason": "egal"}, headers=_SAME_ORIGIN)
    await client.post(f"{_A}/decision", json={**_FINDING, "reason": "ignored"}, headers={"Origin": "http://fremd.example"})
    await client.put(f"{_M}/genre-aliases?key=neu", json={"canonical": "Pop", "etag": "alt"}, headers=_SAME_ORIGIN)
    assert await _log(client) == []


@pytest.mark.asyncio
async def test_alias_changes_from_every_path_are_logged(env):  # noqa: F811
    client = env[0](AccessLevel.ADMIN)

    async def etag(key):
        return (await client.get(f"{_M}/genre-aliases/entry?key={key}")).json()["etag"]

    for target, reason in (("Pop", "Tippfehler"), ("Indie", None)):
        body = {"canonical": target, "etag": await etag("neu"), **({"reason": reason} if reason else {})}
        r = await client.put(f"{_M}/genre-aliases?key=neu", json=body, headers=_SAME_ORIGIN)
        assert r.status_code == 200, r.text
    changed, created = await _log(client)
    assert (created["action"], created["genre"], created["detail"], created["reason"]) == (
        "saved", "neu", "Alias-Ziel: neu → „Pop“", "Tippfehler")
    assert changed["detail"] == "Alias-Ziel: „Pop“ → „Indie“"

    r = await client.request("DELETE", f"{_AL}?key=neu&etag={await etag('neu')}&acknowledged=true",
                             json={"reason": "Test"}, headers=_SAME_ORIGIN)
    assert r.status_code == 200, r.text
    raw = (await client.get(f"{_M}/genre-aliases/yaml")).json()
    r = await client.put(f"{_M}/genre-aliases/yaml", headers=_SAME_ORIGIN,
                         json={"text": raw["text"].rstrip("\n") + "\n  yamlweg: Pop\n", "etag": raw["etag"]})
    assert r.status_code == 200, r.text
    version = (await client.get(f"{_M}/genre-aliases/backups")).json()["versions"][0]["version_id"]
    url = f"{_M}/genre-aliases/backups/{version}"
    preview = (await client.post(f"{url}/preview", headers=_SAME_ORIGIN)).json()
    r = await client.post(f"{url}/restore", json={"etag": preview["etag"]}, headers=_SAME_ORIGIN)
    assert r.status_code == 200, r.text
    restored, yaml_saved, removed = (await _log(client))[:3]
    assert (removed["action"], removed["genre"]) == ("removed", "neu")
    assert yaml_saved["detail"] == "Neu: yamlweg: Pop"
    assert (restored["action"], restored["detail"]) == ("restored", "Entfernt: yamlweg: Pop")


@pytest.mark.asyncio
async def test_hierarchy_removal_is_logged_as_removal_and_reason_never_reaches_the_file(env):  # noqa: F811
    client, mapping_dir = env[0](AccessLevel.ADMIN), env[1]
    current = (await client.get(f"{_M}/genre-hierarchy")).json()
    entries = [{"genre": e["genre"], "parent": e["parent"]} for e in current["entries"] if e["genre"] != "Chillwave"]
    r = await client.put(f"{_M}/genre-hierarchy", headers=_SAME_ORIGIN,
                         json={"entries": entries, "etag": current["etag"], "reason": "Begründung X"})
    assert r.status_code == 200, r.text
    [entry] = await _log(client)
    assert (entry["area"], entry["action"], entry["genre"], entry["reason"]) == (
        "genre-hierarchy", "removed", "Chillwave", "Begründung X")
    assert "Begründung X" not in (mapping_dir / "genre_hierarchy.yaml").read_text(encoding="utf-8")


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", [5, "x" * 1001])
async def test_invalid_reason_is_rejected_before_writing(env, reason):  # noqa: F811
    client, mapping_dir = env[0](AccessLevel.ADMIN), env[1]
    before = (mapping_dir / "genre_aliases.yaml").read_bytes()
    current = (await client.get(f"{_M}/genre-aliases/entry?key=neu")).json()["etag"]
    r = await client.put(f"{_M}/genre-aliases?key=neu", headers=_SAME_ORIGIN,
                         json={"canonical": "Pop", "etag": current, "reason": reason})
    assert r.status_code == 422 and (mapping_dir / "genre_aliases.yaml").read_bytes() == before


@pytest.mark.asyncio
async def test_other_mappings_stay_out_of_the_log(env):  # noqa: F811
    client = env[0](AccessLevel.ADMIN)
    current = (await client.get(f"{_M}/channel-genre/entry?key=Kanal")).json()["etag"]
    r = await client.put(f"{_M}/channel-genre?key=Kanal", headers=_SAME_ORIGIN,
                         json={"primary": "Pop", "secondary": [], "etag": current})
    assert r.status_code == 200, r.text
    assert await _log(client) == []


@pytest.mark.asyncio
async def test_failing_log_does_not_undo_a_saved_decision(env):  # noqa: F811
    client = env[0](AccessLevel.ADMIN)
    ga.audit_path(Config.DATA_DIR).mkdir(parents=True)
    r = await client.post(f"{_A}/decision", json={**_FINDING, "reason": "ignored", "note": "Fehl-Tag"}, headers=_SAME_ORIGIN)
    assert r.status_code == 200 and r.json()["changed"]
    assert json.loads((Config.DATA_DIR / "consistency_whitelist.json").read_text(encoding="utf-8"))["confirmed"]
