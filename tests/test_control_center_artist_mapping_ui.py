# -*- coding: utf-8 -*-
"""Seiten der Artist-Identität (statische UI-Verträge). Verhalten: test_control_center_mapping_list_pages.py."""
from __future__ import annotations

import re

import httpx
import pytest
import pytest_asyncio

PAGES = {
    "/artist-identity/artist-overrides": ("artist_identity_overrides", "artist_overrides.js", "artist_overrides.json"),
    "/artist-identity/known-artists": ("artist_identity_known", "known_artists.js", "known_artists.yaml"),
    "/artist-identity/case-preserve": ("artist_identity_case", "case_preserve.js", "case_preserve.yaml"),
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
    assert html.index("mapping_list.js") < html.index("artist_mapping_common.js")
    assert html.count('aria-current="page"') == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("path", PAGES)
async def test_old_addresses_redirect_and_keep_prefix_and_query(client, path):
    old = path.replace("/artist-identity/", "/mapping-checks/")
    response = await client.get(f"{old}?q=a%26b", headers={"X-Forwarded-Prefix": "/controlcenter"})
    assert response.status_code == 307
    assert response.headers["location"] == f"/controlcenter{path}?q=a%26b"


@pytest.mark.asyncio
async def test_area_index_redirects_to_first_tab(client):
    response = await client.get("/artist-identity")
    assert response.status_code == 307 and response.headers["location"] == "/artist-identity/artist-overrides"


@pytest.mark.asyncio
async def test_other_pages_stay_reachable_and_keep_their_scripts(client):
    for path in ("/mappings", "/artist-genres", "/health", "/auto-learn/learn-genre", "/auto-learn/featured-artists"):
        assert (await client.get(path)).status_code == 200


@pytest.mark.asyncio
async def test_common_script_uses_only_backend_apis_and_etag(client):
    js = (await client.get("/static/pages/artist_mapping_common.js")).text
    assert "/api/v1/admin/artist-mapping/${cfg.area}" in js and "/api/v1/admin/mapping-checks/all" in js
    assert "expected_etag: list.data.etag" in js and "list.mutate(" in js
    assert "ccPrompt" in js and "required: true" in js and "danger: true" in js and "Bot-Neustart" in js
    for forbidden in ("fetch(", "artist_overrides.json", "case_preserve.yaml", "known_artists.yaml", "toLowerCase"):
        assert forbidden not in js


@pytest.mark.asyncio
async def test_case_preserve_page_never_rewrites_case_client_side(client):
    js = (await client.get("/static/pages/case_preserve.js")).text
    assert 'area: "case-preserve"' in js and "toLowerCase" not in js and "toUpperCase" not in js
    overrides = (await client.get("/static/pages/artist_overrides.js")).text
    known = (await client.get("/static/pages/known_artists.js")).text
    assert 'area: "overrides"' in overrides and 'area: "known-artists"' in known and "hasValue: false" in known
