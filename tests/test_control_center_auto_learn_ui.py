# -*- coding: utf-8 -*-
"""Navigation der vier Verwaltungsbereiche und Seiten von Auto Learn (statische UI-Verträge)."""
from __future__ import annotations

import re
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

PAGES = {
    "/auto-learn/overview": ("auto_learn_overview", "auto_learn_overview.js"),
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


AREAS = {
    "/mappings": ["/mappings", "/artist-genres"],
    "/artist-identity": ["/artist-identity/artist-overrides", "/artist-identity/known-artists",
                         "/artist-identity/case-preserve"],
    "/auto-learn": list(PAGES),
    "/mapping-checks": ["/mapping-checks?tab=yaml", "/mapping-checks?tab=json", "/mapping-checks?tab=consistency", "/mapping-checks?tab=genres"],
}
AREA_PAGES = [(area, page) for area, pages in AREAS.items() for page in pages]


@pytest.mark.asyncio
async def test_maintenance_sidebar_has_four_areas_without_subitems(client):
    sidebar = _sidebar((await client.get("/health")).text)
    group = sidebar[sidebar.index("Maintenance"):sidebar.index("System")]
    assert re.findall(r'href="(/[^"]*)"', group) == ["/health", *AREAS]
    assert re.findall(r'nav-link-title">([^<]+)<', group) == [
        "Health", "Genre-Verwaltung", "Artist-Identität", "Auto Learn", "Mapping Checks"]
    assert "ps-5" not in sidebar


@pytest.mark.asyncio
@pytest.mark.parametrize("area,page", AREA_PAGES)
async def test_every_area_page_has_header_tabs_and_marks_area_and_tab(client, area, page):
    html = (await client.get(page)).text
    # Genau der Bereich ist in der Sidebar aktiv ...
    active = re.findall(r'href="([^"]+)"\s*\n\s*class="nav-link active"', _sidebar(html))
    assert active == [area]
    # ... und genau ein Reiter; alle Reiter des Bereichs sind echte Links in fester Reihenfolge.
    subnav = html[html.index('id="area-subnav"'):]
    subnav = subnav[:subnav.index("</ul>")]
    assert re.findall(r'href="(/[^"]*)"', subnav) == AREAS[area]
    assert re.findall(r'href="([^"]+)" class="nav-link active" aria-current="page"', subnav) == [page]
    # Reihenfolge: Überschrift, Reiter, Inhalt.
    assert html.index('class="page-title"') < html.index('id="area-subnav"') < html.index('class="cc-stats"')


@pytest.mark.asyncio
async def test_mapping_checks_default_and_unknown_tab_fall_back_to_yaml(client):
    for path in ("/mapping-checks", "/mapping-checks?tab=%3Cscript%3E"):
        html = (await client.get(path)).text
        assert 'data-check-tab="yaml"' in html and "%3Cscript" not in html


@pytest.mark.asyncio
async def test_existing_pages_stay_reachable(client):
    for path in ("/mappings", "/mapping-checks", "/artist-genres", "/health"):
        assert (await client.get(path)).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("script,api,extra", [
    ("auto_learn_genre.js", "/api/v1/admin/mapping-checks/learn-genre", ["Bot-Neustart"]),
    ("auto_learn_featured.js", "/api/v1/admin/auto-learn/featured-artists", ["OBSERVED → LEARNED", "Verwerfen"]),
    ("auto_learn_aliases.js", "/api/v1/admin/auto-learn/artist-aliases",
     ["Bot-Neustart", "raw_in_overrides", "raw_in_known_artists"]),
    ("auto_learn_discogs.js", "/api/v1/admin/auto-learn/discogs-artists",
     ["Verwerfen", "discogs_url", "noopener", "/secondary-genres", "expected_etag: item.manual.etag", "artist_genre.yaml",
      "Bot übernimmt", "item.manual?.exists", "row.umbrella", "row.in_mapping"]),
])
async def test_page_scripts_use_only_their_api_with_confirmation_and_etag(client, script, api, extra):
    js = (await client.get(f"/static/pages/{script}")).text
    assert f'= "{api}";' in js
    assert "expected_etag" in js and "list.mutate(" in js
    if script == "auto_learn_genre.js":  # Löschen samt Begründung liegt in artist_detail.js
        assert "ccConfirm" in js
    else:
        assert "ccPrompt" in js and "required: true" in js and "{ reason }" in js
    assert "mapping/" not in js and "fetch(" not in js
    for text in extra:
        assert text in js, text


@pytest.mark.asyncio
async def test_mapping_checks_and_artist_genres_pages_keep_their_scripts(client):
    checks = (await client.get("/mapping-checks")).text
    assert re.search(r'/static/pages/mapping_checks\.js"></script>', checks)
    genres = (await client.get("/artist-genres")).text
    assert re.search(r'/static/pages/artist_genres\.js"></script>', genres)


def test_every_icon_used_by_the_pages_exists_in_the_sprite():
    root = Path(__file__).resolve().parent.parent / "control_center"
    sprite = set(re.findall(r'id="i-([a-z0-9-]+)"', (root / "templates" / "_icons.html").read_text(encoding="utf-8")))
    scripts = ["mapping_list", "artist_genres", "artist_mapping_common", "mapping_checks", *(
        s[:-3] for _i, s in PAGES.values())]
    for name in scripts:
        js = (root / "static" / "pages" / f"{name}.js").read_text(encoding="utf-8")
        used = set(re.findall(r'(?:ccIcon\(|icon: )"([a-z0-9-]+)"', js))
        assert used <= sprite, (name, used - sprite)
