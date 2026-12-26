# -*- coding: utf-8 -*-
"""Music Intelligence -> BPM Analyzer: Seite, Navigation und UI-Standard.

Echte App, echte Templates und echtes JavaScript (Syntaxpruefung mit node,
falls vorhanden). Health bleibt unveraendert."""

import re
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

CC = Path(__file__).resolve().parent.parent / "control_center"
JS = CC / "static" / "pages" / "bpm_analyzer.js"
RELEASE_JS = CC / "static" / "pages" / "bpm_release.js"
DETAILS_JS = CC / "static" / "pages" / "bpm_track_details.js"
FILTERS_JS = CC / "static" / "pages" / "bpm_preview_filters.js"
HISTORY_JS = CC / "static" / "pages" / "bpm_history.js"
OVERVIEW_JS = CC / "static" / "pages" / "bpm_overview.js"
COLLECT_JS = CC / "static" / "pages" / "bpm_collect.js"
RECOMMEND_JS = CC / "static" / "pages" / "bpm_recommend.js"
AUTOPILOT_JS = CC / "static" / "pages" / "bpm_autopilot.js"
PRECISION_JS = CC / "static" / "pages" / "bpm_precision.js"
TPL = CC / "templates" / "bpm_analyzer.html"


@pytest_asyncio.fixture
async def client():
    from control_center.app import create_app

    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()), base_url="http://testserver")
    try:
        yield c
    finally:
        await c.aclose()


def sidebar(html: str) -> str:
    start = html.index('id="sidebar"')
    return html[start:html.index("</aside>", start)]


@pytest.mark.asyncio
async def test_page_renders_with_all_areas(client):
    r = await client.get("/bpm-analyzer")
    assert r.status_code == 200
    html = r.text
    for needle in ("BPM Analyzer", "bpm-tab-overview", "bpm-tab-scan", "bpm-analyze-all-btn", "bpm-stale-content", "bpm_overview.js", "bpm_collect.js", "bpm_recommend.js", "bpm_autopilot.js", "bpm_precision.js", "bpm-pick-certain", "bpm-collect-bar",
                   "bpm-count-preview", "bpm-count-audit", "bpm-segment-open", "bpm-ref-guide", "bpm-audit-pills",
                   "bpm-tab-preview", "bpm-tab-history", "bpm-apply-panel", "bpm_analyzer.js",
                   "bpm-details-panel", "bpm_release.js", "bpm_track_details.js",
                   "bpm_preview_filters.js", "bpm-preview-pills", "bpm-preview-reason", "bpm-preview-sort", "bpm-details-next", "bpm_history.js", "bpm-run-panel", "bpm-run-undo"):
        assert needle in html


@pytest.mark.asyncio
async def test_sidebar_has_music_intelligence_group_and_marks_active(client):
    html = (await client.get("/bpm-analyzer")).text
    side = sidebar(html)
    assert "Music Intelligence" in side
    assert side.index("Music Intelligence") < side.index("BPM Analyzer")
    assert re.search(r'href="/bpm-analyzer"\s*\n\s*class="nav-link active"', side)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/", "/health", "/statistics"])
async def test_other_pages_list_entry_but_do_not_mark_it_active(client, path):
    side = sidebar((await client.get(path)).text)
    assert 'href="/bpm-analyzer"' in side
    assert not re.search(r'href="/bpm-analyzer"\s*\n\s*class="nav-link active"', side)


@pytest.mark.asyncio
async def test_bpm_is_not_a_health_tab(client):
    html = (await client.get("/health")).text
    assert "health-tab-bpm" not in html and "BPM Analyzer" not in html.split('id="sidebar"')[0]
    tabs = re.findall(r'<a href="#(health-tab-[a-z]+)"', html)
    assert "health-tab-bpm" not in tabs


def test_metronome_icon_exists_in_sprite():
    assert 'id="i-metronome"' in (CC / "templates" / "_icons.html").read_text(encoding="utf-8")


def test_template_follows_ui_standard():
    html = TPL.read_text(encoding="utf-8")
    assert "style=" not in html
    assert "<script>" not in html and "onclick=" not in html
    assert 'class="nav nav-tabs card-header-tabs"' in html
    assert 'role="dialog"' in html and "offcanvas" in html


@pytest.mark.parametrize("path", [JS, RELEASE_JS, DETAILS_JS, FILTERS_JS, HISTORY_JS, OVERVIEW_JS, COLLECT_JS, RECOMMEND_JS, AUTOPILOT_JS, PRECISION_JS], ids=lambda p: p.stem)
def test_script_follows_ui_standard(path):
    js = path.read_text(encoding="utf-8")
    assert "confirm(" not in js.replace("ccConfirm(", "")
    assert "alert(" not in js.replace("ccAlert", "")
    # Diese Skripte liefern nur HTML-Bausteine als Text; eingesetzt werden sie von den aufrufenden Skripten.
    assert ("innerHTML" in js or path in (COLLECT_JS, RECOMMEND_JS, AUTOPILOT_JS))
    # bpm_autopilot.js setzt keine Daten in HTML ein, nur festen Text.
    assert "_escapeHtml" in js or path == AUTOPILOT_JS
    # fetch laeuft ausschliesslich ueber ccApi (apiUrl, Subpath-Betrieb)
    assert "fetch(" not in js
    # Inline-style nur fuer die dynamische Breite der Fortschrittsbalken
    for m in re.finditer(r'style="([^"]*)"', js):
        assert m.group(1).startswith("width:"), m.group(0)
    assert "onclick" not in js


def test_script_only_posts_to_known_endpoints_and_never_edits_files():
    js = JS.read_text(encoding="utf-8")
    posts = set(re.findall(r'"POST",\s*`([^`]+)`', js)) | set(re.findall(r'_bpmStart\("(/[a-z]+)"', js))
    assert {"${_BPM_API}/apply"} <= posts and {"/scan", "/analyze"} <= posts
    assert js.count("/apply`") == 1
    # Freigabe-Panel und Track-Details senden selbst nichts, sie rufen nur die Wege der Reiter auf
    for path in (RELEASE_JS, DETAILS_JS, FILTERS_JS):
        assert "ccApi(" not in path.read_text(encoding="utf-8")


def test_uncertain_and_overwrite_never_use_bulk_path():
    js = JS.read_text(encoding="utf-8")
    assert 'individually_confirmed: p.kind !== "bulk"' in js
    assert 'overwrite_confirmed: p.kind === "overwrite"' in js
    # die Sammelfreigabe nutzt nur bulk_eligible-Zeilen
    assert "ready: rows.filter((r) => r.bulk_eligible)" in js


@pytest.mark.skipif(shutil.which("node") is None, reason="node nicht installiert")
@pytest.mark.parametrize("path", [JS, RELEASE_JS, DETAILS_JS, FILTERS_JS, HISTORY_JS, OVERVIEW_JS, COLLECT_JS, RECOMMEND_JS, AUTOPILOT_JS, PRECISION_JS], ids=lambda p: p.stem)
def test_script_has_valid_syntax(path):
    r = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
