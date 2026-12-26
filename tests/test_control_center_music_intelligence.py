# tests/test_control_center_music_intelligence.py
# -*- coding: utf-8 -*-
"""/api/v1/music-intelligence und die zugehörigen Seiten (Navidrome gemockt)."""

from __future__ import annotations

from datetime import datetime

import httpx
import pytest
import pytest_asyncio

from config import Config
from services.clients.navidrome_api import NavidromeAPI
from services.music_intelligence import catalog as cat

_SAME_ORIGIN = {"Origin": "http://testserver"}
_BASE = "/api/v1/music-intelligence"

_SONGS = [
    {"id": "1", "title": "Schnell", "artist": "A", "bpm": 140, "genres": [{"name": "Deutschrap"}]},
    {"id": "2", "title": "Langsam", "artist": "B", "bpm": 80, "genres": [{"name": "Pop"}]},
]


@pytest.fixture(autouse=True)
def _setup(monkeypatch, tmp_path):
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: True))
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(Config, "PLAY_HISTORY_FILE", tmp_path / "histories")
    calls = []

    def _fake(self, endpoint, params=None):
        calls.append((endpoint, params))
        if endpoint == "search3":
            return {"subsonic-response": {"status": "ok", "searchResult3": {"song": _SONGS}}}
        return {"subsonic-response": {"status": "ok", "playlist": {"id": "p1"}}}

    monkeypatch.setattr(NavidromeAPI, "make_request", _fake)
    cat.clear_cache()
    yield calls
    cat.clear_cache()


@pytest_asyncio.fixture
async def client():
    from control_center.app import create_app

    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


@pytest.mark.asyncio
async def test_options_and_preview(client):
    options = (await client.get(f"{_BASE}/playlists/options")).json()
    assert options["total_tracks"] == 2 and not options["history_available"]
    assert {g["name"] for g in options["genres"]} == {"Deutschrap", "Pop"}

    preview = await client.post(f"{_BASE}/playlists/preview", json={"bpm_min": 100}, headers=_SAME_ORIGIN)
    assert [t["id"] for t in preview.json()["tracks"]] == ["1"]


@pytest.mark.asyncio
async def test_save_creates_playlist(client, _setup):
    res = await client.post(f"{_BASE}/playlists/save", json={"track_ids": ["2"], "name": "Mix"}, headers=_SAME_ORIGIN)
    assert res.json() == {"success": True, "playlist_id": "p1", "song_count": 1}
    assert ("createPlaylist", {"songId": ["2"], "name": "Mix"}) in _setup


@pytest.mark.asyncio
async def test_write_requires_same_origin_and_known_ids(client, _setup):
    body = {"track_ids": ["2"], "name": "Mix"}
    assert (await client.post(f"{_BASE}/playlists/save", json=body)).status_code == 403
    bad = {"track_ids": ["999"], "name": "Mix"}
    assert (await client.post(f"{_BASE}/playlists/save", json=bad, headers=_SAME_ORIGIN)).status_code == 422
    assert not [c for c in _setup if c[0] == "createPlaylist"]


@pytest.mark.asyncio
async def test_invalid_rules_are_rejected(client):
    for body in ({"limit": 500}, {"sort": "kaputt"}, {"unbekannt": 1}):
        res = await client.post(f"{_BASE}/playlists/preview", json=body, headers=_SAME_ORIGIN)
        assert res.status_code == 422, body


@pytest.mark.asyncio
async def test_navidrome_failure_is_502(client, monkeypatch):
    def _down(self, endpoint, params=None):
        raise RuntimeError("down")

    monkeypatch.setattr(NavidromeAPI, "make_request", _down)
    assert (await client.get(f"{_BASE}/playlists/options")).status_code == 502


@pytest.mark.asyncio
async def test_endpoints_require_login(client, monkeypatch):
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: False))
    assert (await client.get(f"{_BASE}/playlists/options")).status_code == 401


@pytest.mark.asyncio
async def test_smart_playlists_page(client):
    page = await client.get("/smart-playlists", follow_redirects=True)
    assert page.status_code == 200 and 'href="/discover?tab=smart-playlists"' in page.text
    assert "/static/pages/smart_playlists.js" in page.text and 'id="sp-form"' in page.text
    js = (await client.get("/static/pages/smart_playlists.js")).text
    assert f"{_BASE}/playlists/preview" in js and "ccConfirm" in js


@pytest.mark.asyncio
async def test_discovery_and_similar_artists(client):
    data = (await client.get(f"{_BASE}/discovery")).json()
    assert data["artists"] == ["A", "B"] and not data["history_available"]
    assert (await client.get(f"{_BASE}/similar-artists?artist=A")).json()["artist"] == "A"
    assert (await client.get(f"{_BASE}/similar-artists?artist=Z")).status_code == 404


@pytest.mark.asyncio
async def test_new_fields_are_additive(client, monkeypatch, tmp_path):
    """`long_unplayed` und `genre_distribution` kommen hinzu, alle bisherigen Felder bleiben."""
    monkeypatch.setattr(Config, "GENRE_MAPPING_DIR", tmp_path)
    history = [(datetime(2026, 1, 1), {"artist": "A", "title": "Schnell"})] * 6 \
        + [(datetime(2026, 6, 1), {"artist": "B", "title": "Langsam"})]
    monkeypatch.setattr(cat, "load_user_history", lambda username: history)
    data = (await client.get(f"{_BASE}/discovery")).json()
    assert {"history_available", "favorites", "new_artists", "rediscover", "artists"} <= set(data)
    assert data["long_unplayed"] == [{"kind": "track", "name": "Schnell", "artist": "A", "cover_id": "1",
                                      "bpm": 140, "plays": 6, "last_played": "2026-01-01"}]
    profile = (await client.get(f"{_BASE}/artist-profile?artist=A")).json()
    assert profile["genre_distribution"] == [{"name": "Deutschrap", "count": 1}]


@pytest.mark.asyncio
async def test_period_changes_the_data_and_is_validated(client, monkeypatch):
    songs = [{"id": f"{a}{i}", "title": f"{a}{i}", "artist": a, "genres": [{"name": g}]}
             for a, g in (("A", "Rap"), ("B", "Pop")) for i in range(2)]
    monkeypatch.setattr(cat, "fetch_tracks", lambda api: [cat._to_track(s) for s in songs])
    history = [(datetime(2026, 5, 10), {"artist": "B", "title": "B0"})] * 3 + [(datetime(2026, 6, 1), {"artist": "A", "title": "A0"})]
    monkeypatch.setattr(cat, "load_user_history", lambda username: history)
    cat.clear_cache()
    week, month = [(await client.get(f"{_BASE}/discovery?days={d}")).json() for d in (7, 30)]
    assert week["period"] == {"days": 7, "start": "2026-05-25", "end": "2026-06-01", "plays": 1}
    assert month["period"]["plays"] == 4
    assert [t["title"] for t in week["for_you"]] == ["A1"]
    assert {t["title"] for t in month["for_you"]} == {"A1", "B1"}
    assert week["for_you"][0]["reasons"] == ["A: 1 Play in den letzten 7 Tagen", "1 Genre, das du gerade hörst: Rap",
                                             "Noch nie abgespielt"]
    assert week["unheard_total"] == 2
    for bad in ("12", "0", "-7", "x"):
        assert (await client.get(f"{_BASE}/discovery?days={bad}")).status_code == 422, bad


@pytest.mark.asyncio
async def test_hearts_count_only_for_the_configured_account(client, monkeypatch):
    songs = [{"id": "1", "title": "Eins", "artist": "A"}, {"id": "2", "title": "Zwei", "artist": "A", "starred": "2026-01-01T00:00:00Z"}]
    monkeypatch.setattr(cat, "fetch_tracks", lambda api: [cat._to_track(s) for s in songs])
    monkeypatch.setattr(cat, "load_user_history", lambda username: [(datetime(2026, 6, 1), {"artist": "A", "title": "Eins"})])
    for own in (True, False):
        cat.clear_cache()
        monkeypatch.setattr(cat, "is_configured_account", lambda username: own)
        reasons = (await client.get(f"{_BASE}/discovery")).json()["for_you"][0]["reasons"]
        assert ("Von dir mit Herz markiert" in reasons) is own


@pytest.mark.asyncio
async def test_artist_covers_maps_names_to_ids(client, monkeypatch):
    songs = [{"id": "1", "title": "T", "artist": "Aa", "artists": [{"id": "ar1", "name": "Aa"}, {"name": "Ohne"}]}]
    monkeypatch.setattr(cat, "fetch_tracks", lambda api: [cat._to_track(s) for s in songs])
    cat.clear_cache()
    assert (await client.get(f"{_BASE}/artist-covers")).json() == {"artists": {"aa": "ar1"}}


@pytest.mark.asyncio
async def test_discovery_page(client):
    page = await client.get("/discovery", follow_redirects=True)
    assert page.status_code == 200 and 'href="/discover?tab=recommendations"' in page.text
    assert "/static/pages/discovery.js" in page.text and 'id="dc-new"' in page.text
    assert f"{_BASE}/discovery" in (await client.get("/static/pages/discover.js")).text
    assert f"{_BASE}/similar-artists" in (await client.get("/static/pages/discovery.js")).text


@pytest.mark.asyncio
async def test_artist_profile_and_library_summary(client, monkeypatch, tmp_path):
    monkeypatch.setattr(Config, "GENRE_MAPPING_DIR", tmp_path)
    assert (await client.get(f"{_BASE}/artist-profile?artist=A")).json()["own_tracks"] == 1
    assert (await client.get(f"{_BASE}/artist-profile?artist=Z")).status_code == 404
    assert (await client.get(f"{_BASE}/library-summary")).json()["tracks"] == 2


@pytest.mark.asyncio
async def test_artist_intelligence_card_is_not_inside_the_editor(client):
    """Die Karte muss im Seiteninhalt liegen, nicht im Offcanvas des Editors."""
    html = (await client.get("/library/A")).text
    assert html.index('id="artist-content"') < html.index('id="artist-intelligence"') < html.index('id="md-editor"')


@pytest.mark.asyncio
async def test_pages_follow_ui_standard(client):
    """Keine select-multiple-Felder, Schlagworte nicht als Badges."""
    html = (await client.get("/discover")).text
    assert " multiple" not in html and 'id="sp-presets"' in html and 'data-bs-target="#sp-more"' in html
    for name in ("smart_playlists", "discovery", "statistics_recap", "discover", "artist_intelligence", "overview_library"):
        js = (await client.get(f"/static/pages/{name}.js")).text
        assert 'class="badge' not in js and "confirm(" not in js.replace("ccConfirm(", ""), name


@pytest.mark.asyncio
async def test_discovery_states_follow_ui_standard(client):
    """Jeder Datenbereich hat Laden/Leer/Fehler/403, Retry nur bei 5xx/Netzwerk."""
    js = (await client.get("/static/pages/discovery.js")).text
    assert '"dc-new", "dc-rediscover", "dc-long"' in js
    assert "btn-primary" in js
    # Die Fehleranzeige liegt im Rahmen; alle drei Bereiche nutzen sie.
    shared = (await client.get("/static/pages/discover.js")).text
    assert "ccState.denied(" in shared and "card-status-start bg-danger" in shared
    assert "err.status >= 500" in shared
    for name in ("discovery", "smart_playlists", "artist_intelligence"):
        assert "_dsError(" in (await client.get(f"/static/pages/{name}.js")).text, name


@pytest.mark.asyncio
async def test_recap_is_a_sub_tab_of_statistics(client):
    """Rückblick liegt in einem eigenen Reiter und lädt erst beim Öffnen."""
    html = (await client.get("/statistics")).text
    assert 'id="stats-tabs"' in html and 'href="#stats-tab-recap"' in html
    overview, recap = html.index('id="stats-tab-overview"'), html.index('id="stats-tab-recap"')
    assert overview < html.index('id="kpi-header"') < recap < html.index('id="recap-tabs"')
    js = (await client.get("/static/pages/statistics_recap.js")).text
    assert '"shown.bs.tab", _recapLoad, { once: true }' in js and "ccState.denied(" in js
    # Bestenliste mit Reitern; eine überholte Antwort darf die Anzeige nicht überschreiben.
    assert "card-header-tabs" in js and "if (request !== _recapState.request) return;" in js
    for pane in ("recap-summary", "recap-profile", "recap-trends"):
        assert f'href="#{pane}"' in html and f'id="{pane}"' in html
    # Tageszeiten sind nicht nach Größe sortiert: Balken am größten Wert skalieren.
    widgets = (await client.get("/static/pages/statistics_widgets.js")).text
    details = (await client.get("/static/pages/statistics_recap_details.js")).text
    assert "Math.max(0, ...items.map((i) => i.count))" in widgets
    assert 'type: "bars", title: "Plays je Tempobereich in BPM"' in details
