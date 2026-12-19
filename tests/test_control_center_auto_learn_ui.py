# -*- coding: utf-8 -*-
"""Navigation und Seiten von Maintenance › Auto Learn (statische UI-Verträge)."""
from __future__ import annotations

import re

import httpx
import pytest
import pytest_asyncio

PAGES = {
    "/auto-learn/learn-genre": ("auto_learn_genre", "auto_learn_genre.js"),
    "/auto-learn/featured-artists": ("auto_learn_featured", "auto_learn_featured.js"),
    "/auto-learn/artist-aliases": ("auto_learn_aliases", "auto_learn_aliases.js"),
    "/auto-learn/discogs-artists": ("auto_learn_discogs", "auto_learn_discogs.js"),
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
async def test_each_subpage_renders_its_own_script_and_tabs(client, path, spec):
    page_id, script = spec
    html = (await client.get(path)).text
    assert re.search(rf'<script src="[^"]*/static/pages/{re.escape(script)}"></script>', html)
    others = [s for _p, (_i, s) in PAGES.items() if s != script]
    assert not any(o in html for o in others)
    for _p, (_i, s) in PAGES.items():
        assert f"/auto-learn/{_p.rsplit('/', 1)[-1]}" in html
    assert html.count('aria-current="page"') == 1


@pytest.mark.asyncio
async def test_auto_learn_index_redirects_to_learn_genre(client):
    response = await client.get("/auto-learn")
    assert response.status_code == 307
    assert response.headers["location"].endswith("/auto-learn/learn-genre")


@pytest.mark.asyncio
async def test_maintenance_sidebar_has_required_structure_without_duplicates(client):
    sidebar = _sidebar((await client.get("/auto-learn/featured-artists")).text)
    order = ['href="/health"', 'href="/mappings"', 'href="/mapping-checks"', 'href="/auto-learn"',
             'href="/auto-learn/learn-genre"', 'href="/auto-learn/featured-artists"',
             'href="/auto-learn/artist-aliases"', 'href="/auto-learn/discogs-artists"', 'href="/artist-genres"']
    positions = [sidebar.index(o) for o in order]
    assert positions == sorted(positions)
    for href in order:
        assert sidebar.count(href) == 1, href
    # Aktive Unterseite und Elterneintrag sind markiert.
    assert re.search(r'href="/auto-learn/featured-artists"\s*\n\s*class="nav-link ps-5 active"', sidebar)
    assert re.search(r'href="/auto-learn"\s*\n\s*class="nav-link active"', sidebar)


@pytest.mark.asyncio
async def test_subitems_are_reachable_from_every_page(client):
    for path in ("/health", "/mappings", "/artist-genres", "/"):
        sidebar = _sidebar((await client.get(path)).text)
        for href in ("/auto-learn/learn-genre", "/auto-learn/featured-artists", "/auto-learn/artist-aliases",
                     "/auto-learn/discogs-artists"):
            assert f'href="{href}"' in sidebar, (path, href)
        assert not re.search(r'href="/auto-learn[^"]*"\s*\n\s*class="nav-link[^"]*active', sidebar)


@pytest.mark.asyncio
async def test_existing_pages_stay_reachable(client):
    for path in ("/mappings", "/mapping-checks", "/artist-genres", "/health"):
        assert (await client.get(path)).status_code == 200


@pytest.mark.asyncio
async def test_featured_page_script_uses_only_the_auto_learn_api_and_etag(client):
    js = (await client.get("/static/pages/auto_learn_featured.js")).text
    assert 'const API = "/api/v1/admin/auto-learn/featured-artists";' in js
    assert "expected_etag: state.data.etag" in js and "err.status === 409" in js
    assert "OBSERVED → LEARNED" in js and "Verwerfen" in js
    assert "mapping/" not in js and "fetch(" not in js


@pytest.mark.asyncio
async def test_aliases_page_script_warns_about_restart_and_conflicts(client):
    js = (await client.get("/static/pages/auto_learn_aliases.js")).text
    assert 'const API = "/api/v1/admin/auto-learn/artist-aliases";' in js
    assert "Bot-Neustart" in js
    assert "raw_in_overrides" in js and "raw_in_known_artists" in js
    assert "expected_etag: state.data.etag" in js and "fetch(" not in js


@pytest.mark.asyncio
async def test_mapping_checks_and_artist_genres_pages_keep_their_scripts(client):
    checks = (await client.get("/mapping-checks")).text
    assert re.search(r'/static/pages/mapping_checks\.js"></script>', checks)
    genres = (await client.get("/artist-genres")).text
    assert re.search(r'/static/pages/artist_genres\.js"></script>', genres)


@pytest.mark.asyncio
async def test_discogs_page_script_uses_only_the_auto_learn_api_and_etag(client):
    js = (await client.get("/static/pages/auto_learn_discogs.js")).text
    assert 'const API = "/api/v1/admin/auto-learn/discogs-artists";' in js
    assert "expected_etag" in js and "err.status === 409" in js
    assert "Verwerfen" in js and "discogs_url" in js
    assert "noopener" in js and "mapping/" not in js and "fetch(" not in js


@pytest.mark.asyncio
async def test_discogs_page_offers_manual_secondary_genres_via_api_with_etag(client):
    js = (await client.get("/static/pages/auto_learn_discogs.js")).text
    assert "/secondary-genres" in js and "expected_etag: item.manual.etag" in js
    assert "artist_genre.yaml" in js and "Bot übernimmt" in js
    assert "item.manual?.exists" in js and "row.umbrella" in js and "row.in_mapping" in js
    assert "ccConfirm" in js and "err.status === 409" in js and "fetch(" not in js
