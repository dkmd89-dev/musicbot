# -*- coding: utf-8 -*-
"""Navigation und Seiten von Maintenance › Mapping Checks › Verwaltung (statische UI-Verträge)."""
from __future__ import annotations

import re

import httpx
import pytest
import pytest_asyncio

PAGES = {
    "/mapping-checks/artist-overrides": ("mapping_checks_overrides", "artist_overrides.js", "artist_overrides.json"),
    "/mapping-checks/known-artists": ("mapping_checks_known", "known_artists.js", "known_artists.yaml"),
    "/mapping-checks/case-preserve": ("mapping_checks_case", "case_preserve.js", "case_preserve.yaml"),
}


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest_asyncio.fixture
async def client():
    from control_center.app import create_app

    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()), base_url="http://testserver")
    try:
        yield c
    finally:
        await c.aclose()


def _sidebar(html: str) -> str:
    start = html.index('id="sidebar"')
    return html[start:html.index("</aside>", start)]


@pytest.mark.asyncio
@pytest.mark.parametrize("path,spec", PAGES.items())
async def test_each_subpage_loads_common_and_own_script_only(client, path, spec):
    _pid, script, filename = spec
    html = (await client.get(path)).text
    assert re.search(r'<script src="[^"]*/static/pages/artist_mapping_common\.js"></script>', html)
    assert re.search(rf'<script src="[^"]*/static/pages/{re.escape(script)}"></script>', html)
    for _p, (_i, other, _f) in PAGES.items():
        if other != script:
            assert other not in html
    assert "mapping_checks.js" not in html and filename in html
    assert html.count('aria-current="page"') == 1


@pytest.mark.asyncio
async def test_sidebar_has_required_structure_without_duplicates(client):
    sidebar = _sidebar((await client.get("/mapping-checks/known-artists")).text)
    order = ['href="/health"', 'href="/mappings"', 'href="/mapping-checks"',
             'href="/mapping-checks/artist-overrides"', 'href="/mapping-checks/known-artists"',
             'href="/mapping-checks/case-preserve"', 'href="/auto-learn"',
             'href="/auto-learn/learn-genre"', 'href="/auto-learn/featured-artists"',
             'href="/auto-learn/artist-aliases"', 'href="/artist-genres"']
    positions = [sidebar.index(o) for o in order]
    assert positions == sorted(positions)
    for href in order:
        assert sidebar.count(href) == 1, href
    assert re.search(r'href="/mapping-checks/known-artists"\s*\n\s*class="nav-link ps-5 active"', sidebar)
    assert re.search(r'href="/mapping-checks"\s*\n\s*class="nav-link active"', sidebar)


@pytest.mark.asyncio
async def test_checks_page_keeps_its_script_and_tabs_and_subitems_are_reachable_everywhere(client):
    checks = (await client.get("/mapping-checks")).text
    assert re.search(r'/static/pages/mapping_checks\.js"></script>', checks)
    assert "artist_mapping_common.js" not in checks
    assert 'data-check-tab="yaml"' in checks and 'data-check-tab="consistency"' in checks
    for path in ("/health", "/mappings", "/artist-genres", "/", "/auto-learn/artist-aliases", "/mapping-checks"):
        sidebar = _sidebar((await client.get(path)).text)
        for href in PAGES:
            assert f'href="{href}"' in sidebar, (path, href)
        if path != "/mapping-checks":
            assert not re.search(r'href="/mapping-checks[^"]*"\s*\n\s*class="nav-link[^"]*active', sidebar)


@pytest.mark.asyncio
async def test_other_pages_stay_reachable_and_keep_their_scripts(client):
    for path in ("/mappings", "/artist-genres", "/health", "/auto-learn/learn-genre", "/auto-learn/featured-artists"):
        assert (await client.get(path)).status_code == 200


@pytest.mark.asyncio
async def test_common_script_uses_only_backend_apis_and_etag(client):
    js = (await client.get("/static/pages/artist_mapping_common.js")).text
    assert "/api/v1/admin/artist-mapping/${cfg.area}" in js and "/api/v1/admin/mapping-checks/all" in js
    assert "expected_etag: state.data.etag" in js and "err.status === 409" in js
    assert "ccConfirm" in js and "danger: true" in js and "Bot-Neustart" in js
    assert "fetch(" not in js and "artist_overrides.json" not in js and "case_preserve.yaml" not in js and "known_artists.yaml" not in js and "toLowerCase" not in js and "toLocaleLowerCase(\"de-DE\")" in js


@pytest.mark.asyncio
async def test_case_preserve_page_never_rewrites_case_client_side(client):
    js = (await client.get("/static/pages/case_preserve.js")).text
    assert 'area: "case-preserve"' in js and "toLowerCase" not in js and "toUpperCase" not in js
    overrides = (await client.get("/static/pages/artist_overrides.js")).text
    known = (await client.get("/static/pages/known_artists.js")).text
    assert 'area: "overrides"' in overrides and 'area: "known-artists"' in known and "hasValue: false" in known
