# -*- coding: utf-8 -*-
"""Ungenutzte Genres entfernen: Prüfungen des Endpunkts und die gesammelte Ansicht."""
from __future__ import annotations

import pytest
import yaml

from services.access_control import AccessLevel
from tests.test_control_center_genre_analysis_api import _A, _SAME_ORIGIN, env  # noqa: F401
from tests.test_control_center_genre_analysis_ui import _row
from tests.test_control_center_genre_audit_ui import _HIERARCHY, _page
from tests.test_control_center_mapping_list_pages import _NODE, _writes, ok

_URL = f"{_A}/remove-genres"
_TWO = ["Chillwave", "Synthpop"]
needs_node = pytest.mark.skipif(_NODE is None, reason="node nicht verfuegbar")


# ── API ──────────────────────────────────────────────────────────────────


async def _etag(client):
    return (await client.get(_HIERARCHY)).json()["etag"]


async def _remove(client, genres, reason="Nie genutzt", etag=None, origin=None):
    body = {"genres": genres, "reason": reason, "etag": etag or await _etag(client)}
    return await client.post(_URL, json=body, headers=origin or _SAME_ORIGIN)


def _file(env):  # noqa: F811
    return env[1] / "genre_hierarchy.yaml"


def _versions(env):  # noqa: F811
    folder = env[2] / "data" / "mapping_backups" / "genre-hierarchy"
    return [p for p in folder.iterdir() if p.is_file()] if folder.exists() else []


@pytest.mark.asyncio
async def test_removes_several_genres_in_one_write_and_one_log_entry(env):  # noqa: F811
    client, before = env[0](AccessLevel.ADMIN), _file(env).read_bytes()
    r = await _remove(client, [*_TWO, "Chillwave"], reason="  Nie genutzt ")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["removed"] == _TWO and data["written"] and data["new_etag"] == await _etag(client)
    old = yaml.safe_load(before)["GENRE_HIERARCHY"]
    new = yaml.safe_load(_file(env).read_text(encoding="utf-8"))["GENRE_HIERARCHY"]
    assert new == {g: p for g, p in old.items() if g not in _TWO}
    [entry] = (await client.get(f"{_A}/audit")).json()["entries"]
    assert (entry["area"], entry["action"], entry["reason"]) == ("genre-hierarchy", "removed", "Nie genutzt")
    assert all(name in entry["detail"] for name in _TWO)
    # Die eine Version davor stellt alle Genres wieder her.
    r = await client.post(f"{_HIERARCHY}/backups/{data['backup_version_id']}/restore",
                          json={"etag": data["new_etag"]}, headers=_SAME_ORIGIN)
    assert r.status_code == 200 and _file(env).read_bytes() == before


@pytest.mark.asyncio
async def test_a_single_removal_names_the_genre_in_the_log(env):  # noqa: F811
    client = env[0](AccessLevel.ADMIN)
    assert (await _remove(client, ["Chillwave"])).status_code == 200
    [entry] = (await client.get(f"{_A}/audit")).json()["entries"]
    assert entry["genre"] == "Chillwave"


async def _assert_nothing_written(env, client, before):  # noqa: F811
    assert _file(env).read_bytes() == before and not _versions(env)
    assert (await client.get(f"{_A}/audit")).json()["total"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("genres,reason,status,code", [
    (_TWO, "   ", 422, "MAPPING_INVALID_INPUT"),
    (["Chillwave", "Pop"], "x", 409, "MAPPING_CHANGED"),        # verwendet
    (["Chillwave", "Electronic"], "x", 409, "MAPPING_CHANGED"),  # Wurzel mit Untergenres
    (["Chillwave", "Techno"], "x", 409, "MAPPING_CHANGED"),      # Ziel eines Alias
    (["Chillwave", "Gibt es nicht"], "x", 409, "MAPPING_CHANGED"),
], ids=["ohne Begründung", "verwendet", "Wurzel", "Alias-Ziel", "unbekannt"])
async def test_one_invalid_genre_or_a_missing_reason_stops_everything(env, genres, reason, status, code):  # noqa: F811
    client, before = env[0](AccessLevel.ADMIN), _file(env).read_bytes()
    r = await _remove(client, genres, reason=reason)
    assert r.status_code == status and r.json()["error"]["code"] == code, r.text
    await _assert_nothing_written(env, client, before)


@pytest.mark.asyncio
async def test_a_genre_with_a_decision_is_not_removed(env):  # noqa: F811
    client, before = env[0](AccessLevel.ADMIN), _file(env).read_bytes()
    await client.post(f"{_A}/decision", headers=_SAME_ORIGIN,
                      json={"check": "genre_analysis_unused", "key": "chillwave", "reason": "rejected"})
    r = await _remove(client, _TWO)
    assert r.status_code == 409 and "Chillwave" in r.json()["error"]["message"]
    assert "Synthpop" not in r.json()["error"]["message"] and _file(env).read_bytes() == before


@pytest.mark.asyncio
async def test_outdated_hierarchy_is_a_conflict(env):  # noqa: F811
    client = env[0](AccessLevel.ADMIN)
    etag = await _etag(client)
    assert (await _remove(client, ["Synthpop"], etag=etag)).status_code == 200
    later = _file(env).read_bytes()
    assert (await _remove(client, ["Chillwave"], etag=etag)).status_code == 409
    assert _file(env).read_bytes() == later


@pytest.mark.asyncio
async def test_without_navidrome_nothing_counts_as_unused(env, monkeypatch):  # noqa: F811
    client, before = env[0](AccessLevel.ADMIN), _file(env).read_bytes()
    monkeypatch.setenv("NAVIDROME_DB_PATH", "")
    assert (await _remove(client, ["Chillwave"])).status_code == 503
    await _assert_nothing_written(env, client, before)


@pytest.mark.asyncio
@pytest.mark.parametrize("genres", [[], [""], ["x" * 201], ["x"] * 501], ids=["leer", "leerer Name", "zu lang", "zu viele"])
async def test_malformed_lists_are_rejected(env, genres):  # noqa: F811
    assert (await _remove(env[0](AccessLevel.ADMIN), genres)).status_code == 422


@pytest.mark.asyncio
async def test_needs_admin_and_same_origin(env):  # noqa: F811
    before = _file(env).read_bytes()
    for level in (AccessLevel.PUBLIC, AccessLevel.USER, AccessLevel.MODERATOR):
        assert (await _remove(env[0](level), ["Chillwave"], etag="e")).status_code == 403
    r = await _remove(env[0](AccessLevel.ADMIN), ["Chillwave"], origin={"Origin": "http://fremd.example"})
    assert r.status_code == 403 and _file(env).read_bytes() == before


# ── Oberfläche ───────────────────────────────────────────────────────────

_REMOVE = {**_row()["recommendation"], "action": "remove", "target": None}
_WAIT = "for (let i = 0; i < 40; i += 1) await tick();"
_BULK = 'await content.fire("click", target({ genreBulk: "" }));'
_CHANGE = 'await els["list-panel-body"].fire("change", {{ dataset: {}, checked: true }});'
_ALL = _CHANGE.format('{ genrePickAll: "" }')


def _pick(genre):
    return _CHANGE.format('{ genrePick: "%s" }' % genre)


def _unused(genre, **extra):
    return _row(genre=genre, key=genre.lower(), status="UNUSED", tracks=0, recommendation=_REMOVE, **extra)


def _bulk(steps, rows=None, prompt="Aufräumen", post=None):
    rows = rows or [_unused("A <b>"), _unused("B"), _unused("C", open=False, decision="ignored"), _row()]
    return _page(steps, rows=rows, prompt=prompt, responses={
        f"GET {_HIERARCHY}": ok({"entries": [{"genre": g, "parent": None} for g in ("A <b>", "B", "C", "D")], "etag": "e1"}),
        f"POST {_HIERARCHY}/preview": ok({"warnings": []}),
        f"POST {_URL}": post or ok({"written": True, "removed": [], "backup_version_id": "v1", "new_etag": "e2", "message": "weg"})})


def _posts(out):
    return [c for c in _writes(out) if c["call"] == f"POST {_URL}"]


@needs_node
def test_bar_counts_open_removals_and_hides_for_a_single_one():
    assert "<strong>2 ungenutzte Genres</strong>" in _bulk("")["notice"]
    assert "data-genre-bulk" not in _bulk("", rows=[_unused("A"), _row()])["notice"]


@needs_node
def test_nothing_is_preselected_and_an_empty_selection_sends_nothing():
    out = _bulk(_BULK + "await save();" + _WAIT)
    assert "A &lt;b&gt;" in out["panel"] and "A <b>" not in out["panel"] and " checked" not in out["panel"]
    assert "0 von 2 ausgewählt" in out["panel"] and 'data-genre-pick="C"' not in out["panel"]
    assert not _writes(out) and "Nichts ausgewählt" in out["toasts"][-1]


@needs_node
def test_selection_is_sent_once_with_etag_and_reason():
    out = _bulk(_BULK + _ALL + "await save();" + _WAIT)
    [call] = _posts(out)
    assert call["body"] == {"genres": ["A <b>", "B"], "etag": "e1", "reason": "Aufräumen"}
    assert "Rückgängig" in out["toasts"][-1]
    [call] = _posts(_bulk(_BULK + _pick("B") + "await save();" + _WAIT))
    assert call["body"]["genres"] == ["B"]


@needs_node
def test_without_reason_nothing_is_sent():
    for prompt in ("", None):
        assert not _posts(_bulk(_BULK + _ALL + "await save();" + _WAIT, prompt=prompt))


@needs_node
def test_conflict_reopens_the_selection_with_a_notice():
    conflict = {"status": 409, "body": {"error": {"code": "MAPPING_CHANGED", "message": "x"}}}
    out = _bulk(_BULK + _ALL + "await save();" + _WAIT, post=conflict)
    assert "Änderungskonflikt" in out["toasts"][-1] and "zwischenzeitlich geändert" in out["panel"]
    assert "0 von 2 ausgewählt" in out["panel"]
