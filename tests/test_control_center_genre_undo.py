# -*- coding: utf-8 -*-
"""„Rückgängig“ der Genre-Analyse: Versions-ID in den Speichern-Antworten und der Knopf im Toast."""
from __future__ import annotations

import pytest

from services.access_control import AccessLevel
from tests.test_control_center_genre_analysis_api import _SAME_ORIGIN, env  # noqa: F401
from tests.test_control_center_genre_analysis_ui import _row
from tests.test_control_center_genre_audit_ui import _DECISION, _HIERARCHY, _LIST, _REMOVE, _page
from tests.test_control_center_mapping_list_pages import _NODE, _reads, _writes, ok

_M = "/api/v1/admin/mappings"
needs_node = pytest.mark.skipif(_NODE is None, reason="node nicht verfuegbar")


# ── API ──────────────────────────────────────────────────────────────────


async def _save_alias(client, target):
    etag = (await client.get(f"{_M}/genre-aliases/entry?key=neu")).json()["etag"]
    r = await client.put(f"{_M}/genre-aliases?key=neu", json={"canonical": target, "etag": etag}, headers=_SAME_ORIGIN)
    assert r.status_code == 200, r.text
    return r.json()


async def _remove_chillwave(client):
    current = (await client.get(f"{_M}/genre-hierarchy")).json()
    entries = [{"genre": e["genre"], "parent": e["parent"]} for e in current["entries"] if e["genre"] != "Chillwave"]
    r = await client.put(f"{_M}/genre-hierarchy", json={"entries": entries, "etag": current["etag"], "reason": "Test"}, headers=_SAME_ORIGIN)
    assert r.status_code == 200, r.text
    return r.json()


async def _restore(client, mapping_id, saved):
    return await client.post(
        f"{_M}/{mapping_id}/backups/{saved['backup_version_id']}/restore",
        json={"etag": saved["new_etag"]}, headers=_SAME_ORIGIN)


@pytest.mark.asyncio
@pytest.mark.parametrize("mapping_id,filename,save", [
    ("genre-aliases", "genre_aliases.yaml", lambda c: _save_alias(c, "Pop")),
    ("genre-hierarchy", "genre_hierarchy.yaml", _remove_chillwave)])
async def test_saved_change_is_undone_byte_for_byte(env, mapping_id, filename, save):  # noqa: F811
    client, path = env[0](AccessLevel.ADMIN), env[1] / filename
    before = path.read_bytes()
    saved = await save(client)
    assert path.read_bytes() != before
    r = await _restore(client, mapping_id, saved)
    assert r.status_code == 200 and r.json()["written"], r.text
    assert path.read_bytes() == before


@pytest.mark.asyncio
async def test_undo_never_overwrites_a_later_change(env):  # noqa: F811
    client, path = env[0](AccessLevel.ADMIN), env[1] / "genre_aliases.yaml"
    first = await _save_alias(client, "Pop")
    await _save_alias(client, "Indie")
    later = path.read_bytes()
    assert (await _restore(client, "genre-aliases", first)).status_code == 409
    assert path.read_bytes() == later


@pytest.mark.asyncio
async def test_unchanged_save_names_no_version(env):  # noqa: F811
    client = env[0](AccessLevel.ADMIN)
    assert (await _save_alias(client, "Pop"))["backup_version_id"]
    again = await _save_alias(client, "Pop")
    assert not again["written"] and again["backup_version_id"] is None


# ── Oberfläche ───────────────────────────────────────────────────────────

_IGNORE = 'await act("ignored", "Indie Poprock");'
_REOPEN = f"{_DECISION}/remove"
_RESTORE = f"POST {_HIERARCHY}/backups/v1/restore"
_CONFLICT = {"status": 409, "body": {"error": {"code": "MAPPING_CHANGED", "message": "x"}}}
_APPLY = 'await act("solve:remove", "Chillwave"); for (let i = 0; i < 40; i += 1) await tick();'


def _remove_page(steps="", saved=None, restore=None):
    rec = {**_row()["recommendation"], "action": "remove", "target": None}
    saved = {"message": "ok", "written": True, "backup_version_id": "v1", "new_etag": "e2", **(saved or {})}
    return _page(_APPLY + steps, rows=[_row(genre="Chillwave", status="UNUSED", recommendation=rec)], prompt="Grund", responses={
        f"GET {_HIERARCHY}": ok({"entries": [{"genre": "Chillwave", "parent": None}], "etag": "e1"}),
        f"POST {_HIERARCHY}/preview": ok({"warnings": []}), _REMOVE: ok(saved),
        _RESTORE: restore or ok({"message": "wieder da", "written": True})})


@needs_node
def test_decision_can_be_undone_once_from_the_toast():
    responses = {_DECISION: ok({"changed": True, "message": "ok"}), _REOPEN: ok({"changed": True, "message": "offen"})}
    out = _page(_IGNORE + "await toastAction(); await toastAction();", responses=responses)
    assert "Rückgängig" in out["toasts"][0]
    [_, undo] = _writes(out)
    assert undo["call"] == _REOPEN and undo["body"] == {"check": "genre_analysis_alias", "key": "indie poprock"}
    # Die Rücknahme selbst bietet kein weiteres „Rückgängig“ an, die Liste ist neu geladen.
    assert "Befund wieder offen" in out["toasts"][1] and "data-toast-action" not in out["toasts"][1]
    assert _reads(out, _LIST.removeprefix("GET ")) == 3


@needs_node
def test_no_undo_when_nothing_was_written():
    out = _page(_IGNORE, responses={_DECISION: ok({"changed": False, "message": "ok"})})
    assert "Rückgängig" not in out["toasts"][0]
    for saved in ({"written": False}, {"backup_version_id": None}):
        assert "Rückgängig" not in _remove_page(saved=saved)["toasts"][-1]
    failed = _page(_IGNORE, responses={_DECISION: {"status": 500, "body": {"error": {"message": "x"}}}})
    assert "Rückgängig" not in failed["toasts"][0]


@needs_node
def test_mapping_undo_restores_the_version_with_the_saved_etag():
    out = _remove_page("await toastAction();")
    call = _writes(out)[-1]
    assert call["call"] == _RESTORE and call["body"] == {"etag": "e2"}
    assert "Änderung zurückgenommen" in out["toasts"][-1]


@needs_node
def test_mapping_undo_reports_a_conflict_instead_of_success():
    out = _remove_page("await toastAction();", restore=_CONFLICT)
    assert "Änderungskonflikt" in out["toasts"][-1] and "nichts überschrieben" in out["toasts"][-1]
    assert not any("zurückgenommen" in t for t in out["toasts"])


@needs_node
def test_undo_stays_available_while_another_write_is_running():
    responses = {_DECISION: ok({"changed": True, "message": "ok"}), _REOPEN: ok({"changed": True, "message": "offen"})}
    # Der zweite Vorgang läuft noch, wenn „Rückgängig“ des ersten geklickt wird.
    steps = _IGNORE + """
      const button = toastEls[0].querySelector("[data-toast-action]"), send = global.fetch;
      let release; const gate = new Promise((r) => { release = r; });
      global.fetch = async (u, o) => { if (o && o.method === "POST") await gate; return send(u, o); };
      await act("ignored", "Indie Poprock");
      await button.fire("click", {});
      release(); for (let i = 0; i < 20; i += 1) await tick();
      await button.fire("click", {});"""
    calls = [c["call"] for c in _writes(_page(steps, responses=responses))]
    assert calls == [_DECISION, _DECISION, _REOPEN]
