# -*- coding: utf-8 -*-
"""Abschnitte, Filterebenen, Sortierung und Blättern der Genre-Analyse (echte Skripte in node)."""
from __future__ import annotations

import re

from tests.test_control_center_genre_analysis_ui import _row
from tests.test_control_center_mapping_list_pages import _run, ok, pytestmark  # noqa: F401

_API = "GET /api/v1/admin/genre-analysis"


def _item(genre, status="MAPPED", *, open=False, tracks=0, **extra):
    return _row(genre=genre, key=genre.lower(), status=status, open=open, tracks=tracks, **extra)


ROWS = [
    _item("Kleiner Konflikt", "CONFLICT", open=True, tracks=3),
    _item("Großer Konflikt", "CONFLICT", open=True, tracks=228),
    _item("Unbekannt", "UNMAPPED", open=True, tracks=5),
    _item("Überflüssig", "UNUSED", open=True),
    _item("Bleibt", "UNUSED"),
    _item("Alt", flags=["STALE_TAG"], tracks=9),
    _item("Pop", tracks=500),
    _item("Vermerkt", "UNMAPPED", tracks=2, decision="ignored"),
]


def _list(steps="", rows=ROWS, **extra):
    body = {"available": True, "message": "", "rows": rows}
    return _run(["genre_solutions.js", "genre_analysis.js"], "mapping-checks-content", {_API: ok(body)}, steps, tab="genres", **extra)


def _names(out):
    return re.findall(r"<strong>([^<]+)</strong>", out["body"])


def _groups(out):
    return re.findall(r'data-list-group="(\w+)" aria-expanded="(\w+)"', out["body"])


def _counts(out):
    return dict(re.findall(r'data-list-pill="(\w*)"[^>]*>[^<]+<strong>(\d+)', out["pills"]))


def test_open_findings_are_grouped_and_sorted_by_tracks():
    out = _list()
    assert _groups(out) == [("conflict", "true"), ("decision", "true")]
    # „Entfernen“ ist offen und darf nicht unter „Info“ verschwinden.
    assert _names(out) == ["Großer Konflikt", "Kleiner Konflikt", "Unbekannt", "Überflüssig"]
    assert _counts(out) == {"open": "4", "": "8", "decided": "1"}


def test_info_starts_collapsed_and_can_be_toggled():
    out = _list('await pill("");')
    assert _groups(out)[-1] == ("info", "false") and "Pop" not in _names(out)
    assert "4 eingeklappt" in out["foot"]
    out = _list('await pill(""); await content.fire("click", target({ listGroup: "info" }));')
    assert _groups(out)[-1] == ("info", "true")
    assert _names(out)[-4:] == ["Pop", "Alt", "Vermerkt", "Bleibt"]


def test_collapsing_everything_keeps_the_headings():
    out = _list('for (const id of ["conflict", "decision"]) await content.fire("click", target({ listGroup: id }));')
    assert _groups(out) == [("conflict", "false"), ("decision", "false")] and _names(out) == []
    assert "Alles eingeklappt" in out["foot"]


def test_narrowing_opens_info_so_hits_are_never_hidden():
    assert _names(_list('await pill("decided");')) == ["Vermerkt"]
    assert _names(_list('await pill(""); await input({ part: "search" }, "bleib");')) == ["Bleibt"]
    assert _names(_list('await pill(""); await content.fire("click", target({ listChip: "stale" }));')) == ["Alt"]


def test_type_chips_count_within_the_scope_and_offer_all():
    # Alte Tags sind nie offen: Der leere Zustand führt zu den Treffern in „Alle“.
    out = _list('await content.fire("click", target({ listChip: "stale" }));')
    assert "In allen anzeigen (1)" in out["body"]
    out = _list('await content.fire("click", target({ listChip: "conflict" }));')
    assert _groups(out) == [("conflict", "true")]


def test_sort_by_name():
    out = _list('await content.fire("change", { dataset: { listSort: "" }, value: "name" });')
    assert _names(out) == ["Großer Konflikt", "Kleiner Konflikt", "Überflüssig", "Unbekannt"]


def test_paging_and_page_size_respect_sections():
    rows = [_item(f"K{i:02}", "CONFLICT", open=True, tracks=100 - i) for i in range(24)]
    rows += [_item(f"U{i:02}", "UNMAPPED", open=True, tracks=100 - i) for i in range(6)]
    out = _list(rows=rows)
    assert _names(out)[-2:] == ["K23", "U00"] and "1–25 von 30" in out["foot"]
    out = _list('await content.fire("click", target({ listPage: "2" }));', rows=rows)
    assert _groups(out) == [("decision", "true")] and len(_names(out)) == 5 and "26–30 von 30" in out["foot"]
    out = _list('await content.fire("change", { dataset: { listSize: "" }, value: "50" });', rows=rows)
    assert len(_names(out)) == 30 and "Seite 1" not in out["foot"]


def test_collapsed_heading_appears_exactly_once_at_a_page_boundary():
    rows = [_item(f"K{i:02}", "CONFLICT", open=True) for i in range(50)] + [_item("Pop", tracks=1)]
    for page, expected in ((1, 0), (2, 1)):
        out = _list(f'await pill(""); await content.fire("click", target({{ listPage: "{page}" }}));', rows=rows)
        assert sum(name == "info" for name, _ in _groups(out)) == expected


def test_slash_focuses_the_search_but_not_while_typing():
    key = 'docListeners.keydown.forEach((f) => f({ key: "/", preventDefault() {}, target: { closest: () => %s } }));'
    assert "data-part=\"search\"" in _list(key % "null")["focused"]
    assert "data-part=\"search\"" not in _list(key % "true")["focused"]


def test_without_admin_role_only_the_denied_state_is_shown():
    out = _run(["genre_solutions.js", "genre_analysis.js"], "mapping-checks-content",
               {_API: {"status": 403, "body": {"error": {"code": "FORBIDDEN", "message": "x"}}}}, tab="genres")
    assert "Keine Berechtigung" in out["content"] and "data-list-action" not in out["content"]
