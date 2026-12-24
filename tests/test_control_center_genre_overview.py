# -*- coding: utf-8 -*-
"""Übersicht der Genre-Analyse: nächster Schritt, Kennzahlen, Aufgabe, Zeilenknöpfe, Sammelauswahl, leere Liste."""
from __future__ import annotations

import re

from tests.test_control_center_genre_analysis_list import _API, ROWS, _item, _list
from tests.test_control_center_genre_bulk_removal import _ALL, _BULK, _bulk, _posts, _unused
from tests.test_control_center_mapping_list_pages import _reads, _run, _writes, ok, pytestmark  # noqa: F401

_PICK = 'await content.fire("change", { dataset: { genrePick: "%s" }, checked: %s });'
_WAIT = "for (let i = 0; i < 40; i += 1) await tick();"


def _kpis(out):
    return dict(re.findall(r'subheader">([^<]+)</div><div class="h2 mb-0">([^<]+)<', out["notice"]))


def test_next_step_names_the_conflict_with_most_tracks_and_what_follows():
    notice = _list()["notice"]
    assert "2 Konflikte warten auf deine Entscheidung" in notice and "Beginne mit <strong>Großer Konflikt</strong> (228 Tracks)" in notice
    assert "Kurz erklärt" in notice and "bleiben 2 weitere offene Befunde" in notice
    assert 'data-list-action="review" data-key="Großer Konflikt"' in notice


def test_next_step_falls_back_to_an_assignment_but_never_to_a_removal():
    notice = _list(rows=[_item("Unbekannt <b>", "UNMAPPED", open=True, tracks=1), _unused("Weg")])["notice"]
    assert "1 Genre wartet auf eine Einordnung" in notice and "Beginne mit" not in notice
    assert "Unbekannt &lt;b&gt;" in notice and "<b>" not in notice and "bleibt 1 weiterer offener Befund" in notice
    for rows in ([_unused("Weg")], [_item("Pop", tracks=1)]):
        assert "cc-genre-next" not in _list(rows=rows)["notice"]


def test_figures_count_open_findings():
    assert _kpis(_list()) == {"Genres": "8", "Offen": "4", "Konflikte": "2", "Ungenutzt": "2"}
    decided = [_item("K", "CONFLICT", decision="ignored"), _unused("A"), _unused("B")]
    out = _list(rows=decided)
    assert _kpis(out)["Konflikte"] == "0" and "2 davon entfernbar" in out["notice"]


def test_rows_show_the_task_only_for_open_findings():
    assert "Was ist zu tun?" in _list()["body"] and "Aufgabe" in _list(rows=ROWS[:1])["body"]
    body = _list('await pill("decided");')["body"]
    assert "Kurz erklärt" in body and "Aufgabe" not in body


def test_row_buttons_match_the_finding():
    def body(**row):
        return _list(rows=[_item("X", open=True, **row)])["body"]

    rec = _unused("X")["recommendation"]
    for action, label in (("alias", "Als Alias anlegen"), ("subgenre", "Als Subgenre einordnen"), ("remove", "Entfernen")):
        html = body(status="UNMAPPED", recommendation={**rec, "action": action})
        assert f'data-list-action="solve:{action}"' in html and f"{label}</button>" in html and 'data-list-action="review"' in html
    html = body(status="CONFLICT", recommendation={**rec, "action": "manual_review"})
    assert 'data-list-action="solve:' not in html and "Lösen</button>" in html
    # Nach einer Entscheidung wird nichts mehr direkt angeboten.
    html = _list('await pill("decided");', rows=[_unused("X", open=False, decision="ignored")])["body"]
    assert 'data-list-action="solve:' not in html and 'data-list-action="review"' in html


def test_row_button_previews_once_and_writes_only_after_confirmation():
    rows, twice = [_unused("A"), _unused("B")], 'act("solve:remove", "A"); act("solve:remove", "A");' + _WAIT
    assert not _posts(_bulk(twice, rows=rows, prompt=None))
    [call] = _posts(_bulk(twice, rows=rows))
    assert call["body"] == {"genres": ["A"], "etag": "e1", "reason": "Aufräumen"}


def test_outdated_row_button_writes_nothing():
    fresh = {"available": True, "message": "", "rows": [_unused("A", open=False, decision="ignored")]}
    stale = {**fresh, "rows": [_unused("A")]}
    out = _run(["genre_solutions.js", "genre_analysis.js"], "mapping-checks-content", {_API: [ok(stale), ok(fresh)]}, 'await act("solve:remove", "A");' + _WAIT, tab="genres")
    assert "Empfehlung veraltet" in out["toasts"][-1] and not _writes(out)


def test_only_removable_rows_can_be_picked_and_only_from_two_on():
    body = _bulk("")["body"]
    assert re.findall(r'data-genre-pick="([^"]+)"', body) == ["A &lt;b&gt;", "B"] and " checked" not in body
    assert "data-genre-pick" not in _bulk("", rows=[_unused("A"), _item("U", "UNMAPPED", open=True)])["body"]


def test_picks_from_the_table_survive_filtering_and_reach_the_request():
    out = _bulk(_PICK % ("B", "true") + 'await pill("");')
    assert "1 von 2 ausgewählt" in out["notice"] and re.search(r'data-genre-pick="B" checked', out["body"])
    out = _bulk(_PICK % ("B", "true") + _BULK + "await save();" + _WAIT)
    assert _posts(out)[0]["body"]["genres"] == ["B"]
    out = _bulk(_PICK % ("B", "true") + _PICK % ("B", "false") + _BULK)
    assert "0 von 2 ausgewählt" in out["panel"]


def test_conflict_clears_the_selection_in_the_table_too():
    conflict = {"status": 409, "body": {"error": {"code": "MAPPING_CHANGED", "message": "x"}}}
    out = _bulk(_BULK + _ALL + "await save();" + _WAIT, post=conflict)
    assert "0 von 2 ausgewählt" in out["notice"] and " checked" not in out["body"]


def test_nothing_open_is_a_result_not_a_missing_hit():
    rows = [_item("Pop", tracks=3)]
    body = _list(rows=rows)["body"]
    assert "Keine offenen Befunde" in body and 'data-list-pill=""' in body and "Keine Treffer" not in body
    body = _list('await input({ part: "search" }, "zzz");', rows=rows)["body"]
    assert "Keine Treffer" in body and "Keine offenen Befunde" not in body


def test_without_navidrome_there_are_no_figures_but_a_retry():
    off = {"available": False, "message": "DB <fehlt>", "rows": []}
    out = _run(["genre_solutions.js", "genre_analysis.js"], "mapping-checks-content", {_API: ok(off)},
               'await content.fire("click", target({ genreRetry: "" }));', tab="genres")
    assert "Genre-Analyse nicht verfügbar" in out["body"] and "DB &lt;fehlt&gt;" in out["body"]
    assert out["notice"] == "" and _reads(out, _API.removeprefix("GET ")) == 2
