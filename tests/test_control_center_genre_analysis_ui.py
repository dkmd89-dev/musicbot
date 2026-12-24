# -*- coding: utf-8 -*-
"""Seitenpanel und Filterknöpfe der Genre-Analyse: echte genre_analysis.js in node."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

PAGES = Path(__file__).resolve().parent.parent / "control_center" / "static" / "pages"
_NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(_NODE is None, reason="node nicht verfuegbar")

_HARNESS = r"""
const fs = require("fs");
const data = JSON.parse(process.argv[3]);
global.window = global;
let cfg, panel;
const same = (v) => String(v);
global.document = { getElementById: () => ({ dataset: { checkTab: "genres" }, addEventListener() {} }) };
global.ccList = { create: (c) => { cfg = c; return {}; }, esc: same, fmt: same, mobileLine: same, wide: same, wideHead: same,
                  panel: { open: (o) => { panel = o; } } };
global.ccQueryParam = () => "";
global.apiUrl = (p) => "/cc" + p;
global.ccIcon = () => "";
global.ccStatusBadge = (k, l) => l;
for (const name of ["genre_solutions", "genre_analysis"]) new Function(fs.readFileSync(`${process.argv[2]}/${name}.js`, "utf-8"))();
cfg.onAction("review", data.rows[0]);
console.log(JSON.stringify({ html: panel.html, row: cfg.row(data.rows[0]).join(""), pills: cfg.pills.options(data), chips: cfg.chips.options(data) }));
"""


def _solution(kind, target=None, **overrides):
    return {"id": kind, "title": f"Lösung {kind}", "steps": ["Schritt"], "effect": "Folge", "basis": "", "target": target,
            "recommended": True, "destructive": kind not in ("alias", "subgenre"), "notes": [], "blocked": None, "changes": [],
            "genres": [], **overrides}


def _guidance(*solutions):
    return {"title": "Titel", "summary": "Kurz erklärt", "todo": "Aufgabe", "today": [], "solutions": list(solutions)}


def _row(**overrides):
    row = {
        "genre": "Indie Poprock", "status": "POSSIBLE_ALIAS", "flags": [], "tracks": 1, "albums": 1, "artists": 1,
        "primary_tracks": 1, "top_artists": [], "sample_tracks": [], "alias": None, "in_hierarchy": False,
        "parent": None, "depth": None, "filtered": False, "manual_artists": [], "learned_artists": [], "channels": [],
        "normalized": "Pop Rock", "normalized_exact": "Indie Poprock", "topics": ["alias", "hierarchy"],
        "check": "genre_analysis_alias", "key": "indie poprock", "decision": None, "open": True,
        "recommendation": {"action": "alias", "target": "Pop Rock", "confidence": 0.5, "confidence_reason": "x",
                           "reasons": [], "sources": [], "side_effects": []},
    }
    row.update(overrides)
    rec = row["recommendation"]
    # Wie im Backend: genau ein Vorschlag, solange der Befund offen ist.
    direct = row["open"] and row["status"] != "CONFLICT" and rec["action"] in ("alias", "subgenre", "remove")
    row.setdefault("guidance", _guidance(*([_solution(rec["action"], rec["target"])] if direct else [])))
    return row


def _render(tmp_path, *rows) -> dict:
    script = tmp_path / "harness.js"
    script.write_text(_HARNESS, encoding="utf-8")
    out = subprocess.run([_NODE, str(script), str(PAGES), json.dumps({"rows": list(rows)})],
                         capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout)


def test_links_carry_the_filter_and_focus(tmp_path):
    html = _render(tmp_path, _row())["html"]
    assert 'href="/cc/mappings?type=genre-aliases&q=Indie%20Poprock"' in html
    # Noch nicht in der Hierarchie: Fokus auf das vorgeschlagene Elterngenre.
    assert 'href="/cc/mappings?type=genre-hierarchy&focus=Pop%20Rock"' in html
    html = _render(tmp_path, _row(genre="Indie Pop", in_hierarchy=True))["html"]
    assert "type=genre-hierarchy&focus=Indie%20Pop" in html


def test_reject_is_labelled_as_keeping_the_genre(tmp_path):
    html = _render(tmp_path, _row())["html"]
    assert ('data-list-action="rejected" data-key="Indie Poprock" '
            'title="Empfehlung ablehnen – Genre bleibt eigenständig bestehen">Eigenständig behalten<') in html
    assert ">Ablehnen<" not in html
    # Entscheidungen und Navigation stehen in getrennten Gruppen.
    assert html.count("cc-genre-actions") == 2


def test_hints_explain_what_is_counted(tmp_path):
    out = _render(tmp_path, _row(), _row(genre="A", tracks=0, status="UNUSED"), _row(genre="B", tracks=0, status="CONFLICT"))
    hints = {p[0]: p[3] for p in [*out["pills"], *out["chips"]] if len(p) > 3}
    assert hints[""].startswith("1 in Navidrome verwendete Genre-Tags")
    assert "2 Hierarchie-Genres ohne Track (1 „Ungenutzt“, 1 „Konflikt“)" in hints[""]
    assert {"open", "stale", "unused"} <= set(hints)


def _conflict(**overrides):
    rec = {"action": "manual_review", "target": None, "confidence": 0, "confidence_reason": "x",
           "reasons": ["Ursache <1>"], "sources": [], "side_effects": []}
    return _row(**{"status": "CONFLICT", "conflict_kinds": ["runtime"], "recommendation": rec, **overrides})


def test_conflict_badges_name_the_cause(tmp_path):
    out = _render(tmp_path, _conflict(conflict_kinds=["runtime", "filter"], tracks=0))
    for html in (out["row"], out["html"]):
        assert "Laufzeit-Konflikt Filter-Konflikt Ungenutzt" in html
    assert "Ungenutzt" not in _render(tmp_path, _conflict())["row"]
    # Eine unbekannte oder fehlende Ursache bleibt als Konflikt erkennbar.
    assert "Konflikt" in _render(tmp_path, _conflict(conflict_kinds=["neu"]))["row"]
    assert "Konflikt" in _render(tmp_path, _conflict(conflict_kinds=[]))["row"]


def test_unused_status_is_shown_once(tmp_path):
    html = _render(tmp_path, _row(status="UNUSED", tracks=0, albums=0, artists=0))["html"]
    assert html.count("Ungenutzt") == 1


def test_panel_explains_the_finding_before_the_figures(tmp_path):
    guidance = {**_guidance(_solution("merge", "B"), _solution("separate", recommended=False)), "today": ["Heute <so>"]}
    html = _render(tmp_path, _conflict(tracks=228, artists=7, albums=2, guidance=guidance))["html"]
    order = ["Laufzeit-Konflikt", "228 Tracks · 2 Alben · 7 Artists", "Titel", "Kurz erklärt", "Heute <so>", "Mögliche Lösungen",
             "Lösung merge", "Lösung separate", "Nichts ändern", "Verwendung in Navidrome", "Technische Details", "Ursache <1>"]
    assert [html.index(text) for text in order] == sorted(html.index(text) for text in order)
    unused = _render(tmp_path, _conflict(tracks=0, albums=0, artists=0))["html"]
    assert "Nicht verwendet" in unused and "Verwendung in Navidrome" not in unused


def test_cards_offer_a_button_only_when_the_solution_is_possible(tmp_path):
    guidance = _guidance(_solution("merge", "B", recommended=False, blocked="Untergenres hängen daran"), _solution("separate"))
    html = _render(tmp_path, _conflict(guidance=guidance))["html"]
    assert 'data-list-action="solve:merge"' not in html and "Derzeit nicht möglich: Untergenres hängen daran" in html
    assert 'data-list-action="solve:separate"' in html and html.count("Empfohlen") == 1


def test_a_conflict_can_be_left_as_it_is(tmp_path):
    # „Eigenständig behalten“ wäre neben „Als eigenes Genre behalten“ nicht zu unterscheiden.
    html = _render(tmp_path, _conflict())["html"]
    assert ">So lassen<" in html and ">Eigenständig behalten<" not in html
    assert "So lassen" in _render(tmp_path, _conflict(decision="rejected", open=False))["row"]


def test_unknown_genre_without_a_proposal_leads_to_the_rules(tmp_path):
    rec = {**_row()["recommendation"], "action": "manual_review", "target": None}
    html = _render(tmp_path, _row(status="UNMAPPED", recommendation=rec))["html"]
    assert "Selbst eine Regel anlegen" in html and "solve:" not in html and "/cc/mappings?type=genre-aliases" in html


def test_the_reason_for_a_proposal_is_not_folded_away(tmp_path):
    rec = {**_row()["recommendation"], "reasons": ["Weil so"], "side_effects": ["Neustart"]}
    html = _render(tmp_path, _row(recommendation=rec))["html"]
    assert html.count("Weil so") == 1 and html.index("Weil so") < html.index("<details") < html.index("Neustart")
