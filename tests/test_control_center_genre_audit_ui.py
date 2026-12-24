# -*- coding: utf-8 -*-
"""Protokoll-Panel und Begründungen der Genre-Analyse (echte Skripte in node)."""
from __future__ import annotations

from tests.test_control_center_genre_analysis_ui import _row
from tests.test_control_center_mapping_list_pages import _run, _writes, ok, pytestmark  # noqa: F401

_LIST = "GET /api/v1/admin/genre-analysis"
_AUDIT = f"{_LIST}/audit"
_DECISION = "POST /api/v1/admin/genre-analysis/decision"
_REMOVE = "POST /api/v1/admin/genre-analysis/remove-genres"
_HIERARCHY = "/api/v1/admin/mappings/genre-hierarchy"
_OPEN = 'await els["genre-audit-open"].fire("click", {});'


def _entry(**overrides):
    return {"id": "1", "ts": "2026-12-24T10:00:00+00:00", "user_id": 7, "role": "ADMIN", "area": "genre-analysis",
            "action": "ignored", "genre": "<b>rock", "detail": "Befund: x", "reason": "<i>weil", "reverted": False, **overrides}


def _page(steps, audit=None, rows=None, **extra):
    responses = {_LIST: ok({"available": True, "message": "", "rows": rows or [_row()]}),
                 _AUDIT: audit or ok({"entries": [], "total": 0}), **extra.pop("responses", {})}
    return _run(["genre_solutions.js", "genre_analysis.js", "genre_analysis_audit.js"], "mapping-checks-content", responses, steps, tab="genres", **extra)


def test_log_shows_entries_escaped_with_user_and_revert_mark():
    panel = _page(_OPEN, ok({"entries": [_entry(reverted=True)], "total": 1}))["panel"]
    assert "&lt;b&gt;rock" in panel and "&lt;i&gt;weil" in panel and "<b>rock" not in panel
    assert "Nutzer 7 (ADMIN)" in panel and "Zurückgenommen" in panel and "data-audit-more" not in panel


def test_empty_denied_and_failed_log_have_their_own_state():
    assert "Noch keine Einträge" in _page(_OPEN)["panel"]
    assert "Keine Berechtigung" in _page(_OPEN, {"status": 403, "body": {"error": {"message": "x"}}})["panel"]
    assert "Protokoll nicht erreichbar" in _page(_OPEN, {"status": 500, "body": {"error": {"message": "x"}}})["panel"]


def test_older_entries_are_loaded_on_request():
    out = _page(_OPEN + 'await els["list-panel-body"].fire("click", target({ auditMore: "" }));',
                ok({"entries": [_entry()], "total": 80}))
    assert "data-audit-more" in out["panel"]
    assert [c["call"].split("?")[1] for c in out["calls"] if "/audit" in c["call"]] == ["limit=50", "limit=100"]


def test_decision_sends_the_optional_note_and_cancel_sends_nothing():
    responses = {_DECISION: ok({"changed": True, "message": "ok"})}
    [call] = _writes(_page('await act("ignored", "Indie Poprock");', prompt="Eigener Stil", responses=responses))
    assert call["body"]["note"] == "Eigener Stil" and call["body"]["reason"] == "ignored"
    [call] = _writes(_page('await act("ignored", "Indie Poprock");', prompt="", responses=responses))
    assert call["body"]["note"] == ""
    assert not _writes(_page('await act("ignored", "Indie Poprock");', prompt=None, responses=responses))


def test_removing_a_genre_requires_a_reason():
    rec = {**_row()["recommendation"], "action": "remove", "target": None}
    rows = [_row(genre="Chillwave", status="UNUSED", recommendation=rec)]
    responses = {f"GET {_HIERARCHY}": ok({"entries": [{"genre": "Chillwave", "parent": None}], "etag": "e"}),
                 f"POST {_HIERARCHY}/preview": ok({"warnings": []}), _REMOVE: ok({"message": "ok"})}
    steps = 'await act("solve:remove", "Chillwave"); for (let i = 0; i < 40; i += 1) await tick();'

    def sent(prompt):
        return [c for c in _writes(_page(steps, rows=rows, prompt=prompt, responses=responses)) if c["call"] == _REMOVE]

    assert sent("") == []
    [call] = sent("Nie genutzt")
    assert call["body"] == {"genres": ["Chillwave"], "etag": "e", "reason": "Nie genutzt"}
