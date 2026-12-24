# -*- coding: utf-8 -*-
"""Seitenpanel und Filterknöpfe der Genre-Analyse: echte genre_analysis.js in node."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parent.parent / "control_center" / "static" / "pages" / "genre_analysis.js"
_NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(_NODE is None, reason="node nicht verfuegbar")

_HARNESS = r"""
const fs = require("fs");
const data = JSON.parse(process.argv[3]);
let cfg, panel;
const same = (v) => String(v);
global.document = { getElementById: () => ({ dataset: { checkTab: "genres" }, addEventListener() {} }) };
global.ccList = { create: (c) => { cfg = c; return {}; }, esc: same, fmt: same, mobileLine: same, wide: same, wideHead: same,
                  panel: { open: (o) => { panel = o; } } };
global.ccQueryParam = () => "";
global.apiUrl = (p) => "/cc" + p;
global.ccIcon = () => "";
global.ccStatusBadge = (k, l) => l;
new Function(fs.readFileSync(process.argv[2], "utf-8"))();
cfg.onAction("review", data.rows[0]);
console.log(JSON.stringify({ html: panel.html, row: cfg.row(data.rows[0]).join(""), pills: cfg.pills.options(data), chips: cfg.chips.options(data) }));
"""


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
    return {**row, **overrides}


def _render(tmp_path, *rows) -> dict:
    script = tmp_path / "harness.js"
    script.write_text(_HARNESS, encoding="utf-8")
    out = subprocess.run([_NODE, str(script), str(JS), json.dumps({"rows": list(rows)})],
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


def test_summary_leads_with_usage_and_cause_without_repeating_them(tmp_path):
    html = _render(tmp_path, _conflict(tracks=228, albums=12, artists=7))["html"]
    head = html.split("<h4", 1)[0]
    for text in ("Laufzeit-Konflikt", ">228<", ">12<", ">7<", "Ursache <1>"):
        assert text in head and html.count(text) == 1
    unused = _render(tmp_path, _conflict(tracks=0, albums=0, artists=0))["html"]
    assert "Verwendung in Navidrome" not in unused
