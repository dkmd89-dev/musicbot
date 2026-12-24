# -*- coding: utf-8 -*-
"""Lösungen der Genre-Analyse: Vorschau, Schreibaufruf, Rücknahme (echte Skripte in node) und derselbe Ablauf gegen die API."""
from __future__ import annotations

import re

import pytest
import yaml

from services.access_control import AccessLevel
from tests.genre_analysis_fixtures import ALIASES, FILTERS, HIERARCHY, write_mappings, write_navidrome_db
from tests.test_control_center_genre_analysis_api import _A, _SAME_ORIGIN, env  # noqa: F401
from tests.test_control_center_genre_analysis_ui import _guidance, _row, _solution
from tests.test_control_center_genre_audit_ui import _LIST, _page
from tests.test_control_center_mapping_list_pages import _NODE, _reads, _writes, ok

needs_node = pytest.mark.skipif(_NODE is None, reason="node nicht verfuegbar")
_M = "/api/v1/admin/mappings"
_WAIT = "for (let i = 0; i < 40; i += 1) await tick();"
_SAVED = ok({"written": True, "backup_version_id": "v1", "new_etag": "e2", "message": "ok"})
_STALE = {"status": 409, "body": {"error": {"code": "MAPPING_CHANGED", "message": "x"}}}
_UNDO = {"genre": "Deutsch Pop", "target": "Deutscher Pop", "hierarchy_version": "h", "artists_version": None, "etag": "u"}
_ENTRIES = [{"genre": "Pop", "parent": None}, {"genre": "Deutsch Pop", "parent": "Pop"}]
_KEPT = [{"genre": "Pop", "parent": None}]
_RESPONSES = {
    f"GET {_A}/merge-preview": ok({"etag": "m1", "artists": [{"artist": "Li <b>", "before": ["Deutsch Pop"], "after": ["Deutscher Pop"]}]}),
    f"POST {_A}/merge": ok({"message": "ok", "undo": _UNDO}),
    f"POST {_A}/merge/undo": ok({"message": "zurück", "artists": []}),
    f"GET {_M}/genre-aliases/removal-preview": ok({"canonical": "Deutscher Pop", "etag": "a1", "requires_acknowledgement": True, "comment_warning": "Kommentare weg"}),
    f"DELETE {_M}/genre-aliases": ok({"removed": [], "backup_version_id": "v1", "new_etag": "e2", "message": "ok"}),
    f"GET {_M}/genre-filters": ok({"values": ["Live", "deutsch pop"], "etag": "f1"}),
    f"POST {_M}/genre-filters/preview": ok({"warnings": []}), f"PUT {_M}/genre-filters": _SAVED,
    f"GET {_M}/genre-hierarchy": ok({"entries": _ENTRIES, "etag": "h1"}),
    f"POST {_M}/genre-hierarchy/preview": ok({"warnings": []}), f"PUT {_M}/genre-hierarchy": _SAVED,
    **{f"POST {_M}/{name}/backups/v1/restore": ok({"message": "zurück"}) for name in ("genre-aliases", "genre-filters", "genre-hierarchy")},
}
# Lösung → (Schreibaufruf, Body, Rücknahme, Body)
_FLOWS = {
    "merge": (f"POST {_A}/merge", {"genre": "Deutsch Pop", "etag": "m1", "reason": "Grund"}, f"POST {_A}/merge/undo", _UNDO),
    "separate": (f"DELETE {_M}/genre-aliases?key=Deutsch+Pop&etag=a1&acknowledged=true", {"reason": "Grund"},
                 f"POST {_M}/genre-aliases/backups/v1/restore", {"etag": "e2"}),
    "unfilter": (f"PUT {_M}/genre-filters", {"values": ["Live"], "etag": "f1", "reason": "Grund"},
                 f"POST {_M}/genre-filters/backups/v1/restore", {"etag": "e2"}),
    "unlist": (f"PUT {_M}/genre-hierarchy", {"entries": _KEPT, "etag": "h1", "reason": "Grund"},
               f"POST {_M}/genre-hierarchy/backups/v1/restore", {"etag": "e2"}),
}


def _conflict(kind, **solution):
    target = "Deutscher Pop" if kind == "merge" else None
    return _row(genre="Deutsch Pop", status="CONFLICT", conflict_kinds=["runtime"], alias="Deutscher Pop",
                guidance=_guidance(_solution(kind, target, **solution), _solution("anders", recommended=False)))


def _solve(kind, steps="", prompt="Grund", responses=None, rows=None):
    click = f'act("solve:{kind}", "Deutsch Pop"); act("solve:{kind}", "Deutsch Pop");' + _WAIT
    return _page(click + steps, rows=rows or [_conflict(kind)], prompt=prompt, responses={**_RESPONSES, **(responses or {})})


def _changes(out):
    return [(c["call"], c["body"]) for c in _writes(out) if not c["call"].endswith("/preview")]


@needs_node
@pytest.mark.parametrize("kind", _FLOWS)
def test_solution_writes_once_and_can_be_taken_back(kind):
    call, body, undo, undo_body = _FLOWS[kind]
    assert _changes(_solve(kind)) == [(call, body)]
    out = _solve(kind, "await toastAction();" + _WAIT)
    assert _changes(out) == [(call, body), (undo, undo_body)]
    assert "Änderung zurückgenommen" in out["toasts"][-1] and "data-toast-action" not in out["toasts"][-1]


@needs_node
@pytest.mark.parametrize("kind", _FLOWS)
def test_removing_a_rule_needs_a_reason(kind):
    for prompt in (None, "", "  "):
        assert not _changes(_solve(kind, prompt=prompt))


@needs_node
@pytest.mark.parametrize("fresh", [
    {"guidance": _guidance(_solution("merge", "Anderes Ziel"))}, {"guidance": _guidance(_solution("merge", "Deutscher Pop", blocked="x"))},
    {"open": False}], ids=["anderes Ziel", "inzwischen gesperrt", "erledigt"])
def test_an_outdated_solution_writes_nothing(fresh):
    def answer(row):
        return ok({"available": True, "message": "", "rows": [row]})

    out = _solve("merge", responses={_LIST: [answer(_conflict("merge")), answer({**_conflict("merge"), **fresh})]})
    assert not _changes(out) and "Empfehlung veraltet" in out["toasts"][-1]


@needs_node
@pytest.mark.parametrize("kind,answer", [
    ("merge", {f"GET {_A}/merge-preview": _STALE}),
    ("separate", {f"GET {_M}/genre-aliases/removal-preview": {**_STALE, "status": 404}}),
    ("separate", {f"GET {_M}/genre-aliases/removal-preview": ok({"canonical": "Pop", "etag": "a1", "requires_acknowledgement": True})}),
    ("unfilter", {f"GET {_M}/genre-filters": ok({"values": ["Live"], "etag": "f1"})}),
    ("unlist", {f"GET {_M}/genre-hierarchy": ok({"entries": _KEPT, "etag": "h1"})}),
], ids=["Vorschau 409", "Alias weg", "Alias mit anderem Ziel", "schon nicht gefiltert", "schon nicht in der Hierarchie"])
def test_a_rule_changed_since_the_analysis_stops_before_the_question(kind, answer):
    out = _solve(kind, responses=answer)
    assert not _changes(out) and "Empfehlung veraltet" in out["toasts"][-1] and _reads(out, _A) == 3


@needs_node
def test_conflict_while_saving_shows_the_current_state_in_the_panel():
    out = _page(f'await act("review", "Deutsch Pop"); await act("solve:merge", "Deutsch Pop");{_WAIT}', rows=[_conflict("merge")],
                prompt="Grund", responses={**_RESPONSES, f"POST {_A}/merge": _STALE})
    assert "Änderungskonflikt" in out["toasts"][-1] and "deine Eingabe wurde nicht gespeichert" in out["panel"]
    assert "Lösung merge" in out["panel"] and "data-toast-action" not in "".join(out["toasts"])


@needs_node
def test_preview_shows_changed_rules_side_by_side_and_escapes_names():
    solution = _solution("merge", "B", notes=["Hinweis <i>"], changes=[
        {"rule": "hierarchy", "before": "unter <Pop>", "after": "nicht enthalten"}, {"rule": "filter", "before": "nicht gefiltert", "after": "nicht gefiltert"}])
    item, prepared = _row(tracks=3), {"warnings": ["Achtung"], "artists": [{"artist": f"A{n} <b>", "before": ["X"], "after": ["Y"]} for n in range(12)]}
    import json
    out = _page(f'toasts.push(window.ccGenreSolutions.previewHtml({json.dumps(item)}, {json.dumps(solution)}, {json.dumps(prepared)}));')
    html = out["toasts"][-1]
    assert "Genre-Hierarchie" in html and "unter &lt;Pop&gt;" in html and "nicht enthalten" in html
    assert "Bleibt gleich: Genre-Filter (nicht gefiltert)" in html and "3 Tracks tragen diesen Tag" in html
    assert "A0 &lt;b&gt;" in html and "und 2 weitere" in html and "Hinweis &lt;i&gt;" in html and "Achtung" in html
    assert not re.search(r"<(b|i|Pop)>", html)


# ── Derselbe Ablauf gegen die echte API ──────────────────────────────────


@pytest.fixture
def conflicts(env):  # noqa: F811
    """Ein Laufzeit- und ein Filter-Konflikt."""
    write_mappings(env[1], hierarchy={**HIERARCHY, "Deutsch Pop": "Pop", "Shoegaze": "Pop"},
                   aliases={**ALIASES, "deutsch pop": "Deutscher Pop"}, filters=[*FILTERS, "shoegaze"])
    (env[2] / "navidrome.db").unlink()
    write_navidrome_db(env[2] / "navidrome.db", [(["Deutsch Pop"], "A", "al1"), (["Shoegaze"], "B", "al2")])
    return env[0](AccessLevel.ADMIN), env[1]


async def _row_of(client, genre):
    return next(r for r in (await client.get(_A)).json()["rows"] if r["genre"] == genre)


async def _send(client, kind):
    """Die Aufrufe aus genre_solutions.js."""
    if kind == "separate":
        impact = (await client.get(f"{_M}/genre-aliases/removal-preview", params={"key": "Deutsch Pop"})).json()
        assert impact["canonical"] == "Deutscher Pop"
        return await client.request("DELETE", f"{_M}/genre-aliases", json={"reason": "Grund"}, headers=_SAME_ORIGIN, params={
            "key": "Deutsch Pop", "etag": impact["etag"], "acknowledged": str(impact["requires_acknowledgement"]).lower()})
    name, field = {"unfilter": ("genre-filters", "values"), "unlist": ("genre-hierarchy", "entries")}[kind]
    current = (await client.get(f"{_M}/{name}")).json()
    if kind == "unfilter":
        rest = [v for v in current["values"] if v.lower() != "shoegaze"]
    else:
        rest = [{"genre": e["genre"], "parent": e["parent"]} for e in current["entries"] if e["genre"] != "Shoegaze"]
    assert len(rest) == len(current[field]) - 1
    return await client.put(f"{_M}/{name}", json={field: rest, "etag": current["etag"], "reason": "Grund"}, headers=_SAME_ORIGIN)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,genre,filename,mapping_id", [
    ("separate", "Deutsch Pop", "genre_aliases.yaml", "genre-aliases"),
    ("unfilter", "Shoegaze", "genre_filters.yaml", "genre-filters"),
    ("unlist", "Shoegaze", "genre_hierarchy.yaml", "genre-hierarchy")])
async def test_solution_clears_the_conflict_is_logged_and_undone(conflicts, kind, genre, filename, mapping_id):
    client, mapping_dir = conflicts
    before = {p.name: p.read_bytes() for p in mapping_dir.glob("*.yaml")}
    row = await _row_of(client, genre)
    assert row["status"] == "CONFLICT" and kind in [s["id"] for s in row["guidance"]["solutions"]]
    r = await _send(client, kind)
    assert r.status_code == 200, r.text
    saved = r.json()
    after = {p.name: p.read_bytes() for p in mapping_dir.glob("*.yaml")}
    assert [n for n in before if before[n] != after[n]] == [filename]
    assert (await _row_of(client, genre))["status"] != "CONFLICT"
    [entry] = (await client.get(f"{_A}/audit")).json()["entries"]
    assert (entry["area"], entry["reason"]) == (mapping_id, "Grund")
    r = await client.post(f"{_M}/{mapping_id}/backups/{saved['backup_version_id']}/restore", json={"etag": saved["new_etag"]}, headers=_SAME_ORIGIN)
    assert r.status_code == 200, r.text
    assert yaml.safe_load((mapping_dir / filename).read_text()) == yaml.safe_load(before[filename])
    assert (await _row_of(client, genre))["status"] == "CONFLICT"
