# tests/test_control_center_mappings_search.py
# -*- coding: utf-8 -*-
"""
Suche über alle Mapping-Typen mit „Verwendet in“: die echte mappings_search.js
läuft mit common.js, mappings.js und mappings_filters.js in node (Fake-DOM und
Fake-API aus tests/test_control_center_mappings_page.py).
"""

from __future__ import annotations

import json
import re
import subprocess

from tests.test_control_center_mappings_page import (
    _HARNESS, _NODE, CC_DIR, COMMON_JS, FILTERS_JS, MAPPINGS_JS, _calls, _lists, needs_node,
)

SEARCH_JS = CC_DIR / "static" / "pages" / "mappings_search.js"
_ARTISTS = "GET /api/v1/library/artists/genre-mappings"
_LEARNED = "GET /api/v1/admin/mapping-checks/learn-genre"
_USAGE = "GET /api/v1/admin/genre-analysis"


def _ok(body):
    return {"status": 200, "body": body}


_SOURCES = {
    _ARTISTS: _ok({"entries": [{"key": "ufo361", "display_name": "Ufo361", "primary": "Hip Hop", "secondary": ["drill"]}],
                   "unmapped": []}),
    _LEARNED: _ok({"results": [{"artist": "Pop Smoke", "primary": "Drill", "secondary": []}]}),
    _USAGE: _ok({"available": True, "rows": [{"genre": "Drill", "tracks": 42}]}),
}


def _run(tmp_path, steps, responses=None):
    harness = _HARNESS.replace(
        'const src = [commonPath, jsPath, filtersPath]',
        'const src = [commonPath, jsPath, filtersPath, sc.searchJs]')
    harness = harness.replace('for (const op of sc.ops || []) {', '''const box = document.getElementById("mappings-search-all");
  const found = document.getElementById("mappings-search-result");
  const fire = async (el, type, target) => { for (const f of el._listeners[type] || []) await f({ target }); await tick(); await tick(); };
  const search = async (text) => { box.value = text; await fire(box, "input", box); };
  const press = async (name, dataset) => {
    const target = { dataset, getAttribute: () => "false", closest: (sel) => (sel === `[${name}]` ? target : null) };
    await fire(found, "click", target);
  };
  await eval(`(async () => { ${sc.steps} })()`);
  for (const op of []) {''')
    script = tmp_path / "search_harness.js"
    script.write_text(harness, encoding="utf-8")
    scenario = {"responses": _lists(**{**_SOURCES, **(responses or {})}), "steps": steps, "searchJs": str(SEARCH_JS)}
    out = subprocess.run([_NODE, str(script), str(COMMON_JS), str(MAPPINGS_JS), str(FILTERS_JS), json.dumps(scenario)],
                         capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def _result(out):
    return out["els"]["mappings-search-result"]["html"]


@needs_node
def test_a_genre_is_listed_with_every_place_that_uses_it(tmp_path):
    out = _run(tmp_path, 'await search("drill");')
    html = _result(out)
    drill = html[:html.index('data-search-toggle="uk drill"')]
    for place in ("Unter Hip Hop", "Oberbegriff von UK Drill", "Sekundär bei Ufo361", "Primär bei Pop Smoke",
                  "42 Tracks"):
        assert place in drill
    assert "/artist-genres?q=ufo361" in drill and "/auto-learn/learn-genre?q=Pop%20Smoke" in drill
    assert out["els"]["mappings-pane"]["hidden"] and out["els"]["mappings-tiles"]["hidden"]


@needs_node
def test_channels_aliases_and_spellings_are_found(tmp_path):
    channel = _result(_run(tmp_path, 'await search("trap nation");'))
    assert "Kanal mit Genre Hip Hop" in channel
    assert "Sekundär bei Kanal trap nation" in _result(_run(tmp_path, 'await search("trap");'))
    assert "Alias für Genre 007" in _result(_run(tmp_path, 'await search("alias 007");'))


@needs_node
def test_clearing_the_search_restores_the_page(tmp_path):
    out = _run(tmp_path, 'await search("drill"); await search("");')
    assert out["els"]["mappings-search-result"]["hidden"] and not out["els"]["mappings-pane"]["hidden"]


@needs_node
def test_open_switches_to_the_mapping_type_and_filters_it(tmp_path):
    out = _run(tmp_path, 'await search("cercle"); await press("data-search-open", { searchOpen: "genre-aliases", q: "alias 007" });')
    assert out["els"]["mappings-search-result"]["hidden"]
    head, body = out["els"]["mappings-pane-head"]["html"], out["els"]["mappings-pane-body"]["html"]
    assert "Genre-Aliase" in head and 'value="alias 007"' in head
    assert "Genre 007" in body and "Genre 008" not in body


@needs_node
def test_unreachable_sources_are_named_instead_of_looking_complete(tmp_path):
    out = _run(tmp_path, 'await search("drill");', {
        _ARTISTS: {"status": 500, "body": {}}, _USAGE: _ok({"available": False, "rows": []})})
    html = _result(out)
    assert "Nicht durchsucht: Artist-Genres, Track-Zahlen aus Navidrome" in html and "unvollständig" in html


@needs_node
def test_search_only_reads(tmp_path):
    out = _run(tmp_path, 'await search("drill");')
    assert all(call.startswith("GET ") for call in _calls(out))
    assert not re.search(r'ccApi\(\s*"(PUT|POST|DELETE|PATCH)"', SEARCH_JS.read_text(encoding="utf-8"))


@needs_node
def test_usage_for_the_editor_panel_lists_places_without_links(tmp_path):
    out = _run(tmp_path, '''const panel = document.getElementById("usage-panel");
      window.ccMappingsSearch.usage(panel, ["drill", "gibt es nicht", "drill"]); await tick(); await tick();''')
    html = out["els"]["usage-panel"]["html"]
    assert html.count("<details") == 1 and "Unter Hip Hop" in html and "42 Tracks" in html
    assert "<strong>gibt es nicht</strong>" in html and "keine Fundstelle" in html
    # Kein Sprung aus dem Panel: ein Wechsel würde den Entwurf verlassen.
    assert "<a " not in html and "data-search-open" not in html
    assert all(call.startswith("GET ") for call in _calls(out))


@needs_node
def test_usage_from_the_genre_tree_opens_the_search(tmp_path):
    out = _run(tmp_path, 'box.focus = () => {}; window.ccMappingsSearch.show("UK Drill"); await tick(); await tick();')
    assert not out["els"]["mappings-search-result"]["hidden"]
    assert 'data-search-toggle="uk drill"' in _result(out)
