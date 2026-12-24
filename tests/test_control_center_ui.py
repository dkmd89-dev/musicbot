# tests/test_control_center_ui.py
# -*- coding: utf-8 -*-
"""
Seiten-Routen (control_center/routers/ui.py) — Mehrseiten-Struktur seit
ui_prompt.txt Phase 1 "UI STRUCTURE REDESIGN".

Testet den echten Produktionscode-Pfad: jede Route rendert ihr reales
Template über die echte Jinja2Templates-Instanz — kein im Testfile
nachgebautes HTML. Ersetzt die vorherige Version dieser Datei, die noch
ausschließlich gegen "/" testete (Einzel-Dashboard vor dem Redesign) -
jeder damalige Test ist hier auf die neue Seite verschoben, auf der das
jeweilige Panel jetzt lebt (siehe docs/audits/
CONTROL_CENTER_ARCHITECTURE_2026-09-15.md, Abschnitt "UI Structure
Redesign Phase 1", für die vollständige Panel-zu-Seite-Zuordnung).

Alle Seiten-Routen sind bewusst unauthentifiziert (siehe Router-
Docstring) — die Tests prüfen entsprechend, dass sie ohne jede Session/
Dev-Bypass funktionieren (anders als die Endpunkte in
test_control_center_health_api.py/test_control_center_findings_api.py).
"""

from __future__ import annotations

import re

import httpx
import pytest

@pytest.fixture
def anyio_backend() -> str:
    """Beschraenkt pytest-anyio auf das asyncio-Backend (trio-Version hat in diesem Repo Kompatibilitaetsprobleme)."""
    return "asyncio"
import pytest_asyncio

from config import Config

ALL_PAGES = ["/", "/downloads", "/library", "/statistics", "/health", "/mappings", "/auto-learn/learn-genre", "/auto-learn/featured-artists", "/auto-learn/artist-aliases", "/artist-genres", "/navidrome", "/logs", "/admin"]


@pytest_asyncio.fixture
async def client():
    from control_center.app import create_app

    app = create_app()
    transport = httpx.ASGITransport(app=app)
    c = httpx.AsyncClient(transport=transport, base_url="http://testserver")
    try:
        yield c
    finally:
        await c.aclose()


async def _page_with_scripts(client, path: str) -> str:
    """CC-UI L1: Library/Artist-Detail-JS liegt nicht mehr inline im Template,
    sondern byte-identisch in static/pages/*.js (U1). Liefert die Seite plus
    den Text aller von ihr eingebundenen Seiten-Skripte - also denselben
    Inhalt, den diese Tests vorher im Inline-<script> geprüft haben."""
    html = (await client.get(path)).text
    # Cache-Busting-Query (?v=2) erlaubt - die Datei wird ohne Query geladen.
    scripts = re.findall(r'<script src="(/static/pages/[^"?]+\.js)(?:\?[^"]*)?"></script>', html)
    assert scripts, f"{path}: kein Seiten-Skript eingebunden"
    return html + "".join(["\n" + (await client.get(src)).text for src in scripts])


# ─────────────────────────────────────────────────────────────────────────
# Gemeinsames Basis-Layout (_base.html) — gilt fuer alle Seiten
# ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ALL_PAGES)
async def test_page_renders_without_any_authentication(client, path):
    """Jede Seiten-Route ist bewusst oeffentlich (nur HTML-Grundgeruest,
    keine Library-/Nutzerdaten) - kein Cookie, kein Dev-Bypass noetig."""
    response = await client.get(path)

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "MusicBot Control Center" in response.text


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ALL_PAGES)
async def test_page_contains_all_view_states(client, path):
    html = (await client.get(path)).text

    assert 'id="loading-view"' in html
    assert 'id="login-view"' in html
    assert 'id="dashboard-view"' in html
    assert 'id="error-view"' in html


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ALL_PAGES)
async def test_page_contains_full_sidebar_navigation(client, path):
    """ui_prompt.txt Abschnitt 8/11: alle 12 Ziel-Seiten muessen von
    jeder Seite aus ueber die Sidebar erreichbar sein."""
    html = (await client.get(path)).text

    for nav_path in ALL_PAGES:
        assert f'href="{nav_path}"' in html, f"{nav_path} fehlt in der Sidebar auf {path}"


# @pytest.mark.asyncio
# async def test_overview_nav_link_is_marked_active_on_overview_page(client):
#     html = (await client.get("/")).text
#
#     assert 'href="/" class="nav-link active"' in html
#
#
_NAV_LINK_ACTIVE_RE = "href=\"{path}\"\\s*\\n\\s*class=\"nav-link active\""
#
#
@pytest.mark.asyncio
async def test_health_nav_link_is_marked_active_on_health_page(client):
    """_base.html rendert href/class als eigene Attribut-Zeilen (siehe
    <a>-Markup dort) - deshalb hier tolerant gegenueber Whitespace
    zwischen beiden Attributen statt eines starren Ein-Zeilen-Substrings."""
    html = (await client.get("/health")).text

    assert re.search(_NAV_LINK_ACTIVE_RE.format(path="/health"), html)
    # Andere Seiten bleiben auf der Health-Seite nicht "active":
    assert not re.search(_NAV_LINK_ACTIVE_RE.format(path="/"), html)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ALL_PAGES)
async def test_page_loads_shared_static_assets(client, path):
    html = (await client.get(path)).text

    assert '/static/common.css' in html
    assert '/static/common.js' in html


@pytest.mark.asyncio
async def test_static_common_js_is_served(client):
    response = await client.get("/static/common.js")

    assert response.status_code == 200
    assert "function _escapeHtml" in response.text
    assert "function checkAuth" in response.text
    assert "function _loadInto" in response.text
    assert "function onTelegramAuth" in response.text


@pytest.mark.asyncio
async def test_static_common_css_is_served(client):
    response = await client.get("/static/common.css")

    assert response.status_code == 200
    assert "#sidebar" in response.text


@pytest.mark.asyncio
async def test_page_shows_telegram_widget_when_bot_username_configured(client, monkeypatch):
    monkeypatch.setattr(Config, "BOT_USERNAME", property(lambda self: "MeinTestBot"))

    html = (await client.get("/")).text

    assert 'data-telegram-login="MeinTestBot"' in html
    assert "telegram-widget.js" in html
    assert "CONTROL_CENTER_DEV_AUTH_BYPASS" not in html


@pytest.mark.asyncio
async def test_page_shows_config_hint_when_bot_username_missing(client, monkeypatch):
    monkeypatch.setattr(Config, "BOT_USERNAME", property(lambda self: ""))

    html = (await client.get("/")).text

    assert "telegram-widget.js" not in html
    assert "CONTROL_CENTER_DEV_AUTH_BYPASS" in html


# ─────────────────────────────────────────────────────────────────────────
# GET / — Overview (kompakt: KPIs, Attention, Active Jobs, Recent
# Activity, Quick Actions — ui_prompt.txt Abschnitt 9)
# ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_overview_contains_kpi_and_summary_elements(client):
    """Das Overview entspricht dem aktuellen finalen Dashboard-Layout."""

    html = (await client.get("/")).text

    # System-KPIs
    assert 'id="metric-cpu-value"' in html
    assert 'id="metric-cpu-sub"' in html
    assert 'id="metric-ram-value"' in html
    assert 'id="metric-ram-sub"' in html
    assert 'id="metric-disk-value"' in html
    assert 'id="metric-disk-sub"' in html
    assert 'id="metric-bot-value"' in html
    assert 'id="metric-bot-sub"' in html

    # Library-Statuskarte
    assert 'id="status-library-value"' in html
    assert 'id="status-library-hint"' in html
    assert 'id="status-library-health-bar"' in html
    assert 'id="status-library-health-fill"' in html
    assert 'id="status-library-health-label"' in html

    # Navidrome-Statuskarte
    assert 'id="status-navidrome-value"' in html
    assert 'id="status-navidrome-hint"' in html

    # System-Statuskarte
    assert 'id="system-platform-os"' in html
    assert 'id="system-platform-python"' in html
    assert 'id="system-uptime-value"' in html
    assert 'id="system-uptime-started"' in html
    assert 'id="system-load-value"' in html
    assert 'id="system-swap-value"' in html

    # Aufmerksamkeit + zuletzt
    assert 'id="attention-panel"' in html
    assert 'id="attention-content"' in html
    assert 'id="recent-activity-content"' in html

    # Schnellzugriff
    assert 'href="/library"' in html
    assert 'href="/downloads"' in html
    assert 'href="/health"' in html


@pytest.mark.asyncio
async def test_overview_does_not_contain_full_panel_lists(client):
    """ui_prompt.txt Abschnitt 10: komplette Findings/Repair-Pläne/
    Metadata-Listen/Download-Historie/Userverwaltung/Statistics duerfen
    nicht mehr vollstaendig auf der Startseite erscheinen."""
    html = (await client.get("/")).text

    assert 'id="findings-content"' not in html
    assert 'id="repair-plan-content"' not in html
    assert 'id="downloads-content"' not in html
    assert 'id="admin-users-content"' not in html
    assert 'id="metadata-content"' not in html


@pytest.mark.asyncio
async def test_overview_quick_actions_link_to_detail_pages(client):
    """Findings/Repairs/Jobs sind seit der Health-Konsolidierung
    (api_health.md) EIN gemeinsames Ziel (/health) statt drei getrennter
    Seiten (siehe control_center/routers/ui.py-Docstring)."""
    html = (await client.get("/")).text

    assert 'href="/health"' in html
    assert 'href="/library"' in html


# ─────────────────────────────────────────────────────────────────────────
# GET /downloads
# ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_downloads_page_has_history_panel(client):
    """Client Consolidation D.11: die bisherige Inline-Logik wandert nach
    static/pages/downloads.js (Konsistenz zu health.js/statistics.js/
    admin.js/overview.js/navidrome.js/logger.js)."""
    html = (await client.get("/downloads")).text

    assert 'id="downloads-content"' in html
    assert re.search(r'<script[^>]+src="[^"]*/static/pages/downloads\.js"', html)
    assert "function loadDownloads" not in html

    downloads_js = (await client.get("/static/pages/downloads.js")).text
    assert "function loadDownloads" in downloads_js
    assert "function renderDownloads" in downloads_js
    assert "/api/v1/downloads/history" in downloads_js


@pytest.mark.asyncio
async def test_downloads_js_renders_job_events_escaped(client):
    """D.12b: Schritt-Verlauf aus job.events, Meldungen immer escaped.
    Seit CC-UI Downloads (UI-Standard Abschnitt 9, Nutzerentscheidung
    2026-09-28) im Seitenpanel #download-events-offcanvas statt als Liste/
    <details> in der Karte - fuer laufende und beendete Jobs."""
    downloads_js = (await client.get("/static/pages/downloads.js")).text
    html = (await client.get("/downloads")).text

    assert "function _jobEventsListHtml" in downloads_js
    assert "function _renderJobEvents" in downloads_js
    assert "job.events" in downloads_js
    assert "_escapeHtml(e.message)" in downloads_js
    assert 'data-bs-target="#download-events-offcanvas"' in downloads_js and "Verlauf" in downloads_js
    assert 'id="download-events-offcanvas"' in html and 'id="download-events-content"' in html


@pytest.mark.asyncio
async def test_downloads_page_has_start_form(client):
    html = (await client.get("/downloads")).text

    assert 'id="download-start-form"' in html
    assert 'id="download-url-input"' in html
    assert 'id="download-start-btn"' in html
    assert 'id="download-status-content"' in html


@pytest.mark.asyncio
async def test_downloads_js_has_job_functions(client):
    downloads_js = (await client.get("/static/pages/downloads.js")).text

    assert "startDownload" in downloads_js
    assert "cancelDownload" in downloads_js
    assert "/api/v1/jobs/download" in downloads_js
    assert "setInterval" in downloads_js
    assert "1000" in downloads_js


@pytest.mark.asyncio
async def test_downloads_js_escapes_dynamic_values(client):
    """AR #10 — jeder dynamische Wert (Job-Message/-Error, Verlaufs-Titel/
    Artist/URL) muss vor dem Einfuegen ins DOM durch _escapeHtml() laufen."""
    downloads_js = (await client.get("/static/pages/downloads.js")).text

    assert downloads_js.count("_escapeHtml(") >= 3


@pytest.mark.asyncio
async def test_downloads_js_has_metadata_checklist(client):
    """AR #4 — die Verlaufstabelle zeigt zusaetzlich die bereits vom
    Backend gelieferte Metadaten-Checkliste an."""
    downloads_js = (await client.get("/static/pages/downloads.js")).text

    for field in ("genre_ok", "lyrics_ok", "cover_ok", "mb_ok", "loudness_ok"):
        assert field in downloads_js


@pytest.mark.asyncio
async def test_downloads_js_has_retry_wiring(client):
    """AR #11 — "Erneut versuchen" pro Verlaufszeile, Telegram-Paritaet
    zu handlers/menu/actions/download.py::handle_download_retry()."""
    downloads_js = (await client.get("/static/pages/downloads.js")).text

    assert "download-retry-btn" in downloads_js
    assert "dataset.url" in downloads_js


@pytest.mark.asyncio
async def test_downloads_js_does_not_duplicate_url_validation(client):
    """Architekturregel: keine Fachlogik in downloads.js — die
    SSRF-Domain-Allowlist bleibt serverseitig alleinige Quelle der
    Wahrheit (download_pipeline_core.is_supported_download_url)."""
    downloads_js = (await client.get("/static/pages/downloads.js")).text

    assert "is_supported_download_url" not in downloads_js


@pytest.mark.asyncio
async def test_downloads_page_stays_public_like_other_pages(client):
    """Regressionstest: das neue Start-Formular darf die bestehende
    Architekturentscheidung (control_center/routers/ui.py: alle Seiten-
    Routen bewusst unauthentifiziert, siehe test_page_renders_without_
    any_authentication) nicht aendern - Auth wird ausschliesslich
    clientseitig ueber checkAuth()/die Job-APIs durchgesetzt, nicht auf
    Ebene der Seiten-Route."""
    response = await client.get("/downloads")

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_downloads_js_progress_bar_uses_job_progress_field(client):
    downloads_js = (await client.get("/static/pages/downloads.js")).text

    assert "job.progress" in downloads_js


@pytest.mark.asyncio
async def test_downloads_js_cancel_button_only_for_active_states(client):
    downloads_js = (await client.get("/static/pages/downloads.js")).text

    assert "PENDING" in downloads_js
    assert "RUNNING" in downloads_js
    assert "download-cancel-btn" in downloads_js


# ─────────────────────────────────────────────────────────────────────────
# GET /library — Tracks/Artists/Albums/Mapping (Master-Prompt Abschnitt 7)
# ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_library_page_has_metadata_browser_panel(client):
    html = (await client.get("/library")).text

    # Library L2: das Werkzeug heisst "Library-Metadaten-Scan" (einklappbar)
    assert "Library-Metadaten-Scan" in html
    assert 'id="metadata-tracks-btn"' in html
    assert 'id="metadata-artists-btn"' in html
    assert 'id="metadata-albums-btn"' in html
    assert 'id="metadata-content"' in html


@pytest.mark.asyncio
async def test_library_page_ui_wiring_present(client):
    html = await _page_with_scripts(client, "/library")

    assert "loadMetadataList" in html
    assert "renderTracks" in html
    assert "renderMetadataArtists" in html
    assert "renderMetadataAlbums" in html
    assert "/api/v1/library/${mode}" in html


@pytest.mark.asyncio
async def test_library_page_has_mapping_summary_wiring(client):
    html = await _page_with_scripts(client, "/library")

    assert 'id="metadata-mapping-btn"' in html
    assert "loadMappingSummary" in html
    assert "renderMappingSummary" in html
    assert "/api/v1/library/mapping-summary" in html


@pytest.mark.asyncio
async def test_library_page_has_no_repeated_rescan_pagination(client):
    """Bewusste Entscheidung: keine Weiter/Zurück-Buttons, da jede
    Anfrage einen vollen Library-Scan ausloest - stattdessen
    Trunkierungshinweis wie beim Accepted-Findings-Panel (Text seit L2:
    "Zeige N von M - weitere nicht geladen")."""
    html = await _page_with_scripts(client, "/library")

    assert "weitere nicht geladen" in html
    assert "Weiter &raquo;" not in html and "Zurück</button>" not in html


@pytest.mark.asyncio
async def test_library_page_has_missing_metadata_filter(client):
    html = await _page_with_scripts(client, "/library")

    assert 'id="metadata-missing-filter"' in html
    assert "META_GENRE_MISSING" in html
    assert "ARTWORK_MISSING" in html
    assert "LYRICS_MISSING" in html
    assert "issue_code=" in html


# ─────────────────────────────────────────────────────────────────────────
# GET /library — Artist-Centric UX (CC-AC-1, library_artist_centric_UX.txt)
# Bewusst getrennt von den obigen Metadata-Browser-Tests: alte Sektion
# bleibt vollstaendig erhalten (Auftrag §39), die neue Artist-Sektion
# kommt zusaetzlich hinzu.
# ─────────────────────────────────────────────────────────────────────────


# @pytest.mark.asyncio
# async def test_library_page_has_artists_overview_panel(client):
#     html = (await client.get("/library")).text
#
#     assert "🎤 Artists" in html
#     assert 'id="artist-search"' in html
#     assert 'id="artists-overview-content"' in html
#
#
@pytest.mark.asyncio
async def test_library_page_artists_overview_ui_wiring_present(client):
    html = await _page_with_scripts(client, "/library")

    assert "loadArtistsOverview" in html
    assert "renderArtistsOverview" in html
    assert "/api/v1/library/artists-overview" in html
    # Klickbarer Artist-Link führt in die neue Detailseite, nicht in
    # eine JS-only-Umschaltung (F5-tauglich, Auftrag §10/§29):
    assert "/library/${encodeURIComponent(a.artist)}" in html


@pytest.mark.asyncio
async def test_library_page_keeps_legacy_metadata_browser_unchanged(client):
    """Auftrag §39: alte, Klick-gesteuerte Tracks/Artists/Albums/Mapping-
    Sektion bleibt vollstaendig erreichbar, unveraendert."""
    html = await _page_with_scripts(client, "/library")

    assert "Library-Metadaten-Scan" in html
    assert 'id="metadata-tracks-btn"' in html
    assert 'id="metadata-artists-btn"' in html
    assert 'id="metadata-albums-btn"' in html
    assert 'id="metadata-mapping-btn"' in html
    assert "weitere nicht geladen" in html


# ─────────────────────────────────────────────────────────────────────────
# GET /library — UI Consolidation (CC-AC-7): KPI-Zeile, Sortierung,
# Library-Metadata als eingeklapptes Accordion.
# ─────────────────────────────────────────────────────────────────────────


# @pytest.mark.asyncio
# async def test_library_page_has_kpi_tiles(client):
#     """KPI-Zeile nutzt den bestehenden Cache-Read-Endpunkt
#     GET /api/v1/library/health/cached (Auftrag §5) - keine neue API,
#     keine Client-Aggregation."""
#     html = (await client.get("/library")).text
#
#     assert 'id="library-kpi-tiles"' in html
#     assert 'class="tiles" id="library-kpi-tiles"' in html
#     assert "loadLibraryKpis" in html
#     assert "/api/v1/library/health/cached" in html
#
#
@pytest.mark.asyncio
async def test_library_page_has_artist_sort_control(client):
    html = await _page_with_scripts(client, "/library")

    assert 'id="artist-sort"' in html
    assert "_ARTIST_SORT_COMPARATORS" in html


@pytest.mark.asyncio
async def test_library_page_metadata_panel_is_collapsed_details(client):
    """Auftrag §10 (Option 3): Library-Metadata bleibt erreichbar, wird
    aber in ein initial eingeklapptes <details>-Element verschoben, damit
    es die Artist-Navigation nicht mehr dominiert."""
    html = (await client.get("/library")).text

    assert '<details id="library-metadata-details">' in html
    assert '<details id="library-metadata-details" open>' not in html


# ─────────────────────────────────────────────────────────────────────────
# GET /library/{artist} — Artist Detail (CC-AC-1)
# ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_artist_detail_page_renders_without_authentication(client):
    response = await client.get("/library/Bausa")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "MusicBot Control Center" in response.text


@pytest.mark.asyncio
async def test_artist_detail_page_contains_all_view_states(client):
    html = (await client.get("/library/Bausa")).text

    assert 'id="loading-view"' in html
    assert 'id="login-view"' in html
    assert 'id="dashboard-view"' in html
    assert 'id="error-view"' in html


@pytest.mark.asyncio
async def test_artist_detail_page_loads_shared_static_assets(client):
    html = (await client.get("/library/Bausa")).text

    assert "/static/common.css" in html
    assert "/static/common.js" in html


# @pytest.mark.asyncio
# async def test_artist_detail_page_keeps_library_nav_active(client):
#     """page_id="library" haelt den Sidebar-Eintrag auf der Artist-
#     Detailseite aktiv (Auftrag: Artist ist eine Unterseite von Library,
#     kein eigener Sidebar-Eintrag)."""
#     html = (await client.get("/library/Bausa")).text
#
#     assert 'href="/library" class="nav-link active"' in html
#
#
# @pytest.mark.asyncio
# async def test_artist_detail_page_has_breadcrumb_and_back_link(client):
#     html = (await client.get("/library/Bausa")).text
#
#     assert 'class="breadcrumb"' in html
#     assert 'href="/library">📚 Library' in html
#     assert "Zurück zu Artists" in html
#
#
@pytest.mark.asyncio
async def test_artist_detail_page_ui_wiring_present(client):
    html = await _page_with_scripts(client, "/library/Bausa")

    assert "loadArtistDetail" in html
    assert "renderArtistDetail" in html
    assert "currentArtistFromPath" in html
    assert "/api/v1/library/artists-overview/${encodeURIComponent(artist)}" in html
    assert 'id="artist-content"' in html


@pytest.mark.asyncio
async def test_artist_detail_page_resolves_artist_client_side_not_server_side(client):
    """Auftrag: unbekannter Artist bleibt ein sauberer API-404, kein
    Server-Renderfehler - die Seite selbst rendert fuer JEDEN
    Pfad-Wert identisch (kein serverseitiges Nachschlagen in ui.py)."""
    html_known = (await client.get("/library/Bausa")).text
    html_unknown = (await client.get("/library/Does-Not-Exist-XYZ")).text

    assert html_known == html_unknown


# ─────────────────────────────────────────────────────────────────────────
# GET /library/{artist} — Manual Metadata Editing v1 (CC-AC-2)
# ─────────────────────────────────────────────────────────────────────────
#
# Reine Verdrahtung der bereits produktiven Endpunkte aus
# admin_maintenance.py (Artist/Titel) und metadata_actions.py (Genre) -
# jene Endpunkte haben eigene Test-Suiten
# (test_control_center_admin_maintenance_api.py,
# test_control_center_metadata_actions_api.py), hier wird nur geprueft,
# dass das Artist-Detail-Template sie tatsaechlich verdrahtet und die
# Buttons standardmaessig hinter der Admin-Sichtbarkeitsschranke stehen
# (Auftrag CC-AC-2-Scope).


@pytest.mark.asyncio
async def test_artist_detail_page_has_metadata_edit_panel_hidden_by_default(client):
    # CC-UI L4 (bewusst angepasst, Nutzerfreigabe 2026-09-28): Metadaten-Editor als
    # Seitenpanel, Karte "Library-Wartung" entfällt, L3 nur noch auf der Health-Seite.
    html = (await client.get("/library/Bausa")).text

    # Der Öffnen-Button wird nur für Admins gerendert (library_artist_overview.js)
    assert 'id="artist-edit-open-btn"' not in html
    assert 'id="md-editor"' in html
    assert 'id="artist-metadata-edit-panel"' not in html


@pytest.mark.asyncio
async def test_artist_detail_page_metadata_edit_gated_by_access_level(client):
    # CC-UI L4 (bewusst angepasst, Nutzerfreigabe 2026-09-28): Metadaten-Editor als
    # Seitenpanel, Karte "Library-Wartung" entfällt, L3 nur noch auf der Health-Seite.
    html = await _page_with_scripts(client, "/library/Bausa")

    assert 'who.access_level === "ADMIN" || who.access_level === "OWNER"' in html
    assert 'data-av-open-editor="artist"' in html and "_trackDrawerIsAdmin ? `" in html or "const admin = _trackDrawerIsAdmin;" in html
    assert "if (!_trackDrawerIsAdmin) return;" in html  # openMetadataEditor()


@pytest.mark.asyncio
async def test_artist_detail_page_metadata_panel_is_collapsed_details(client):
    """CC-AC-7 fortgeschrieben: der Editor ist beim Laden geschlossen (Offcanvas
    ohne .show) statt eines dauerhaft sichtbaren Formularblocks."""
    # CC-UI L4 (bewusst angepasst, Nutzerfreigabe 2026-09-28): Metadaten-Editor als
    # Seitenpanel, Karte "Library-Wartung" entfällt, L3 nur noch auf der Health-Seite.
    html = (await client.get("/library/Bausa")).text

    assert '<div class="offcanvas offcanvas-end cc-md-editor" tabindex="-1" id="md-editor"' in html


@pytest.mark.asyncio
async def test_artist_detail_page_has_manual_metadata_editing_buttons(client):
    html = (await client.get("/library/Bausa")).text

    assert 'id="artist-edit-preview-btn"' in html
    assert 'id="artist-edit-execute-btn"' in html
    assert 'id="title-edit-preview-btn"' in html
    assert 'id="title-edit-execute-btn"' in html
    assert 'id="genre-manage-preview-btn"' in html
    assert 'id="genre-manage-execute-btn"' in html


@pytest.mark.asyncio
async def test_artist_detail_page_wires_existing_artist_rename_endpoints(client):
    """Auftrag §13/§14: Artist bearbeiten ruft ausschliesslich den
    bestehenden admin_maintenance-Endpunkt auf, keine neue Ausfuehrung."""
    html = await _page_with_scripts(client, "/library/Bausa")

    assert "/api/v1/admin/maintenance/artist-rename/preview?" in html
    assert '"/api/v1/admin/maintenance/artist-rename/execute"' in html


@pytest.mark.asyncio
async def test_artist_detail_page_wires_existing_title_edit_endpoints(client):
    html = await _page_with_scripts(client, "/library/Bausa")

    assert "/api/v1/admin/maintenance/title-edit/preview?" in html
    assert '"/api/v1/admin/maintenance/title-edit/execute"' in html


@pytest.mark.asyncio
async def test_artist_detail_page_wires_existing_genre_endpoints(client):
    html = await _page_with_scripts(client, "/library/Bausa")

    assert "/api/v1/library/artists/${encodeURIComponent(artist)}/genre-preview" in html
    assert "/api/v1/library/artists/${encodeURIComponent(artist)}/set-genre" in html


@pytest.mark.asyncio
async def test_artist_detail_page_metadata_edit_uses_artist_context_not_free_text(client):
    """Auftrag §12: der Artist-Kontext (aus dem Pfad) wird implizit
    mitgegeben - alle sechs Aktionen (Preview+Execute je Artist/Titel/
    Genre) lesen ihn ueber currentArtistFromPath(), kein eigenes
    Freitext-Artist-Feld wie im generischen admin.html-Formular."""
    html = await _page_with_scripts(client, "/library/Bausa")

    assert html.count("currentArtistFromPath()") >= 6


@pytest.mark.asyncio
async def test_artist_detail_page_artist_rename_does_not_navigate_away(client):
    """Regression: apply_artist_rename() (services/library_repair/
    executor.py) ist tag-wert-getrieben, benennt NIE das Artist-Verzeichnis
    um - ein fruehrer Implementierungsstand navigierte nach Erfolg auf
    /library/{new_artist}, was garantiert auf einen 404 lief (der neue
    Verzeichnisname existiert nie) und dabei die Erfolgs-/Fehler-Zahlen
    zerstoerte. Fix: keine Navigation, stattdessen dieselbe Vorschau neu
    laden (siehe naechster Test)."""
    html = (await client.get("/library/Bausa")).text

    assert "window.location.href" not in html


@pytest.mark.asyncio
async def test_artist_detail_page_reloads_own_preview_after_each_action(client):
    """Nach Erfolg laedt jede der drei Aktionen ihre EIGENE Vorschau neu
    (statt zu navigieren oder den laut CC-AC-1 nur zwischengespeicherten,
    nicht live aktualisierten Artist-Report erneut zu laden)."""
    html = await _page_with_scripts(client, "/library/Bausa")

    assert html.count("loadArtistEditPreview()") >= 2
    assert html.count("loadTitleEditPreview()") >= 2
    assert html.count("loadGenreManagePreview()") >= 2


@pytest.mark.asyncio
async def test_artist_detail_page_surfaces_skip_reasons_in_preview(client):
    """Regression: SKIPPED/FAILED-Gruende (z. B. "Artist-Tag entspricht
    nicht dem gewaehlten Ausgangswert") wurden zuvor im No-Op-Fall
    verschluckt statt angezeigt."""
    html = await _page_with_scripts(client, "/library/Bausa")

    assert "body.outcomes.map((o) => o.reason)" in html


@pytest.mark.asyncio
async def test_artist_detail_page_disables_execute_after_input_changes(client):
    """Preview<->Execute-Kopplung: eine Feldaenderung NACH einer geladenen
    Vorschau deaktiviert den Ausfuehren-Button wieder, damit nie ein
    anderer Wert geschrieben wird als der zuletzt angezeigte Diff."""
    html = await _page_with_scripts(client, "/library/Bausa")

    assert 'getElementById("artist-edit-new-artist").addEventListener("input"' in html
    # Track-Block (D.12b.2-Folge): drei einzelne Listener statt eines
    # forEach-Loops - Tracknummer bekommt ein eigenes Preview-System.
    assert 'getElementById("title-edit-new-title").addEventListener("input"' in html
    assert 'getElementById("track-number-edit-new-number").addEventListener("input"' in html
    assert 'getElementById("title-edit-track-select").addEventListener("input"' in html


@pytest.mark.asyncio
async def test_artist_detail_page_title_edit_uses_track_picker_not_free_text_path(client):
    # CC-UI L4 (bewusst angepasst, Nutzerfreigabe 2026-09-28): Metadaten-Editor als
    # Seitenpanel, Karte "Library-Wartung" entfällt, L3 nur noch auf der Health-Seite.
    # Titel direkt in der Trackliste statt Dropdown; der Pfad bleibt verborgen.
    html = await _page_with_scripts(client, "/library/Bausa")

    assert '<input type="hidden" id="title-edit-track-select">' in html
    assert 'id="title-edit-list"' in html
    assert 'id="title-edit-rel-path"' not in html
    assert "function _artistTrackOptionGroups(body)" in html
    assert "function _populateTrackPickers(body)" in html
    assert "_populateTrackPickers(body)" in html
    assert "_titleEditTrackLabel(relPath)" in html


@pytest.mark.asyncio
async def test_artist_detail_page_execute_errors_do_not_claim_network_failure(client):
    """Schreibvorgaenge sind synchron hinter einem Reverse Proxy ohne
    explizites proxy_read_timeout (docs/infrastructure/REVERSE_PROXY.md) - ein
    abgebrochener Request kann serverseitig fertig geschrieben worden sein.
    Ihr Fehlertext behauptet deshalb keinen Netzwerkfehler, sondern ein
    unbekanntes Ergebnis."""
    # CC-UI L4 (bewusst angepasst, Nutzerfreigabe 2026-09-28): Metadaten-Editor als
    # Seitenpanel, Karte "Library-Wartung" entfällt, L3 nur noch auf der Health-Seite.
    # Der L3-Job-Start (einzige "Netzwerkfehler"-Stelle) ist mit L3 entfallen.
    html = await _page_with_scripts(client, "/library/Bausa")

    assert html.count("Ergebnis unbekannt") >= 7
    assert "Netzwerkfehler" not in html


@pytest.mark.asyncio
async def test_artist_detail_page_confirms_before_write_actions(client):
    """Auftrag §25: Preview -> Confirmation -> Execute, window.confirm()
    identisch zu admin_maintenance heute (admin.html)."""
    html = await _page_with_scripts(client, "/library/Bausa")

    # CC-UI L3b (bewusst angepasst): Bestätigungs-Modal über _artistConfirm()
    # statt window.confirm() - Texte unverändert, ohne Tabler weiterhin confirm().
    assert html.count("await _artistConfirm(") >= 3
    assert "window.confirm(message)" in html  # Rückfall ohne Tabler-Modal


# ─────────────────────────────────────────────────────────────────────────
# Album/Albuminterpret bearbeiten (CC-AC-3, library_artist_centric_UX.txt)
# ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_artist_detail_page_has_album_edit_buttons(client):
    # CC-UI L4 (bewusst angepasst, Nutzerfreigabe 2026-09-28): Metadaten-Editor als
    # Seitenpanel, Karte "Library-Wartung" entfällt, L3 nur noch auf der Health-Seite.
    # Album-Reiter: zwei Vorschauen, EIN Übernehmen für Albumname + Albuminterpret.
    html = (await client.get("/library/Bausa")).text

    assert 'id="album-edit-preview-btn"' in html
    assert 'id="album-edit-execute-btn"' in html
    assert 'id="albumartist-edit-preview-btn"' in html
    assert 'id="albumartist-edit-execute-btn"' not in html


@pytest.mark.asyncio
async def test_artist_detail_page_wires_existing_album_edit_endpoints(client):
    """Auftrag §13/§15 (CC-AC-3): Album bearbeiten ruft ausschliesslich
    den bestehenden Endpunkt auf, keine neue Ausfuehrungslogik."""
    html = await _page_with_scripts(client, "/library/Bausa")

    assert "/api/v1/admin/maintenance/album-edit/preview?" in html
    assert '"/api/v1/admin/maintenance/album-edit/execute"' in html


@pytest.mark.asyncio
async def test_artist_detail_page_wires_existing_albumartist_edit_endpoints(client):
    html = await _page_with_scripts(client, "/library/Bausa")

    assert "/api/v1/admin/maintenance/albumartist-edit/preview?" in html
    assert '"/api/v1/admin/maintenance/albumartist-edit/execute"' in html


# @pytest.mark.asyncio
# async def test_artist_detail_page_has_album_pickers_not_free_text_path(client):
#     """Auftrag §63-67 (CC-AC-3): Album-Auswahl per Picker (<select>),
#     kein Freitext-Pfadfeld wie bei "Titel bearbeiten"."""
#     html = await _page_with_scripts(client, "/library/Bausa")
#
#     assert '<select id="album-edit-album-select">' in html
#     assert '<select id="albumartist-edit-album-select">' in html
#
#
@pytest.mark.asyncio
async def test_artist_detail_page_album_picker_reuses_artists_overview_data(client):
    """Auftrag §7/§63-67: KEINE neue Datenquelle — der Album-Picker wird
    aus derselben artists-overview/{artist}-Antwort befuellt, die auch
    fuer die Alben-/Track-Anzeige laedt (kein zusaetzlicher Fetch)."""
    html = await _page_with_scripts(client, "/library/Bausa")

    assert "function _artistAlbumOptions(artist, body)" in html
    assert "_populateAlbumPickers(body)" in html


@pytest.mark.asyncio
async def test_artist_detail_page_album_picker_includes_singles(client):
    """Regression Auftrag §16: Artists mit ausschliesslich Singles
    (album_directory fehlt) duerfen im Picker nicht leer bleiben —
    Singles werden individuell aus body.tracks abgeleitet, nicht als
    ein gemeinsamer Bulk-Kontext."""
    html = await _page_with_scripts(client, "/library/Bausa")

    assert "t.album_directory" in html
    assert 't.extension !== ".m4a"' in html


@pytest.mark.asyncio
async def test_artist_detail_page_album_edit_confirms_before_write(client):
    """Auftrag §25 (Preview->Confirm->Execute): die zwei neuen Aktionen
    muessen jeweils ihre EIGENE window.confirm()-Bestaetigung vor dem
    Execute-Request ausloesen, nicht nur irgendeine der bereits
    bestehenden drei (test_..._confirms_before_write_actions oben zaehlt
    nur pauschal >= 3, ohne die neuen Aktionen einzeln zu pruefen)."""
    html = await _page_with_scripts(client, "/library/Bausa")

    # CC-UI L3b (bewusst angepasst): _artistConfirm() statt window.confirm()
    assert html.count("await _artistConfirm(") >= 5
    album_edit_fn = html.split("async function executeAlbumEdit(opts = {})")[1]  # CC-UI L4: skipConfirm für das gemeinsame Übernehmen.split("async function ")[0]
    assert "_artistConfirm(" in album_edit_fn
    albumartist_edit_fn = html.split("async function executeAlbumArtistEdit(opts = {})")[1].split("async function ")[0]
    assert "_artistConfirm(" in albumartist_edit_fn
    # CC-UI L4: gemeinsames Übernehmen fragt EINMAL und ruft beide ohne eigene Bestätigung
    album_tab_fn = html.split("async function executeAlbumTab()")[1].split("async function ")[0]
    assert "await _artistConfirm(" in album_tab_fn
    assert "executeAlbumEdit({ skipConfirm: true })" in album_tab_fn
    assert "executeAlbumArtistEdit({ skipConfirm: true })" in album_tab_fn


@pytest.mark.asyncio
async def test_artist_detail_page_reloads_album_preview_after_execute(client):
    html = await _page_with_scripts(client, "/library/Bausa")

    assert html.count("loadAlbumEditPreview()") >= 2
    assert html.count("loadAlbumArtistEditPreview()") >= 2


@pytest.mark.asyncio
async def test_artist_detail_page_album_edit_disables_execute_after_input_changes(client):
    # CC-UI L4 (bewusst angepasst, Nutzerfreigabe 2026-09-28): Metadaten-Editor als
    # Seitenpanel, Karte "Library-Wartung" entfällt, L3 nur noch auf der Health-Seite.
    # Eingaben setzen den Zähler zurück (Button aus) und starten die Vorschau neu.
    html = await _page_with_scripts(client, "/library/Bausa")

    assert 'addEventListener("input", () => _autoAlbumPreview("album"))' in html
    assert '["albumartist-edit-album-select", "albumartist-edit-new-albumartist"].forEach' in html
    auto_fn = html.split("function _autoAlbumPreview(field) {", 1)[1].split("\n  }", 1)[0]
    assert "_albumState.counts[field] = 0;" in auto_fn and "_updateAlbumExecuteBtn();" in auto_fn


@pytest.mark.asyncio
async def test_artist_detail_page_has_maintenance_panel_hidden_by_default(client):
    # CC-UI L4 (bewusst angepasst, Nutzerfreigabe 2026-09-28): Metadaten-Editor als
    # Seitenpanel, Karte "Library-Wartung" entfällt, L3 nur noch auf der Health-Seite.
    html = (await client.get("/library/Bausa")).text

    assert 'id="artist-maintenance-panel"' not in html


@pytest.mark.asyncio
async def test_artist_detail_page_maintenance_gated_by_access_level(client):
    # CC-UI L4 (bewusst angepasst, Nutzerfreigabe 2026-09-28): Metadaten-Editor als
    # Seitenpanel, Karte "Library-Wartung" entfällt, L3 nur noch auf der Health-Seite.
    # Die Werkzeuge liegen im Editor und sind damit hinter derselben Admin-Schranke.
    html = (await client.get("/library/Bausa")).text

    editor = html.split('id="md-editor"', 1)[1]
    for tool in ("artist-casing-preview-btn", "legacy-genre-cleanup-preview-btn",
                 "genre-revalidation-preview-btn", "duplicate-check-btn"):
        assert f'id="{tool}"' in editor, tool


@pytest.mark.asyncio
async def test_artist_detail_page_maintenance_panel_is_collapsed_details(client):
    # CC-UI L4 (bewusst angepasst, Nutzerfreigabe 2026-09-28): Metadaten-Editor als
    # Seitenpanel, Karte "Library-Wartung" entfällt, L3 nur noch auf der Health-Seite.
    # Werkzeuge im fachlich passenden Reiter (Casing -> Artist, Legacy-Genre +
    # Last.fm -> Genre, Duplikat-Check -> Duplikate).
    html = (await client.get("/library/Bausa")).text

    def pane(name):
        return html.split(f'data-md-pane="{name}"', 1)[1].split("</section>", 1)[0]

    assert 'id="artist-casing-preview-btn"' in pane("artist")
    assert 'id="legacy-genre-cleanup-preview-btn"' in pane("genre")
    assert 'id="genre-revalidation-preview-btn"' in pane("genre")
    assert 'id="duplicate-check-btn"' in pane("dupes")


@pytest.mark.asyncio
async def test_artist_detail_page_has_maintenance_buttons(client):
    html = (await client.get("/library/Bausa")).text

    assert 'id="artist-casing-preview-btn"' in html
    assert 'id="artist-casing-execute-btn"' in html
    assert 'id="legacy-genre-cleanup-preview-btn"' in html
    assert 'id="legacy-genre-cleanup-execute-btn"' in html
    # CC-UI L4 (bewusst angepasst, Nutzerfreigabe 2026-09-28): Metadaten-Editor als
    # Seitenpanel, Karte "Library-Wartung" entfällt, L3 nur noch auf der Health-Seite.
    assert 'id="repair-l3-btn"' not in html
    assert 'id="repair-l2-btn"' not in html  # CC-LIB-FINAL Phase B: entfernt


@pytest.mark.asyncio
async def test_artist_detail_page_wires_existing_artist_casing_endpoints(client):
    """Auftrag CC-AC-4 §17: ruft ausschliesslich den bestehenden
    admin_maintenance-Endpunkt auf, keine neue Ausfuehrungslogik."""
    html = await _page_with_scripts(client, "/library/Bausa")

    assert "/api/v1/admin/maintenance/artist-casing/preview?" in html
    assert "/api/v1/admin/maintenance/artist-casing/execute?" in html


@pytest.mark.asyncio
async def test_artist_detail_page_wires_existing_legacy_genre_cleanup_endpoints(client):
    html = await _page_with_scripts(client, "/library/Bausa")

    assert "/api/v1/admin/maintenance/legacy-genre-cleanup/preview?" in html
    assert "/api/v1/admin/maintenance/legacy-genre-cleanup/execute?" in html


@pytest.mark.asyncio
async def test_artist_detail_page_wires_existing_repair_level_job_endpoints(client):
    # CC-UI L4 (bewusst angepasst, Nutzerfreigabe 2026-09-28): Metadaten-Editor als
    # Seitenpanel, Karte "Library-Wartung" entfällt, L3 nur noch auf der Health-Seite.
    html = await _page_with_scripts(client, "/library/Bausa")
    health_js = (await client.get("/static/pages/health.js")).text

    assert '"/api/v1/jobs/repair-level3"' not in html
    assert '"/api/v1/jobs/repair-level3"' in health_js  # dieselbe Funktion bleibt auf Health


@pytest.mark.asyncio
async def test_artist_detail_page_maintenance_uses_artist_context_not_free_text(client):
    # CC-UI L4 (bewusst angepasst, Nutzerfreigabe 2026-09-28): Metadaten-Editor als
    # Seitenpanel, Karte "Library-Wartung" entfällt, L3 nur noch auf der Health-Seite.
    # Werkzeuge ohne Freitextfeld für den Artist; Artist kommt aus der URL.
    html = await _page_with_scripts(client, "/library/Bausa")

    dupes = html.split('data-md-pane="dupes"', 1)[1].split("</section>", 1)[0]
    assert "<input" not in dupes
    assert html.count("currentArtistFromPath()") >= 17


@pytest.mark.asyncio
async def test_artist_detail_page_genre_revalidation_is_wired_to_the_job_endpoints(client):
    """Historie: CC-AC-4 hatte nur einen Hinweis "nur in Telegram" (kein Endpunkt).
    Seit /api/v1/jobs/genre-revalidation-preview|apply gibt es echte Buttons — beide
    muessen verdrahtet sein (kein toter Button), der alte Hinweis ist entfernt.
    Wie bei L2/L3 gibt es kein Abbrechen (ein einzelner atomarer Lauf)."""
    html = await _page_with_scripts(client, "/library/Bausa")

    assert "Genre revalidieren" in html
    assert 'id="genre-revalidation-preview-btn"' in html
    assert 'id="genre-revalidation-apply-btn"' in html
    assert re.search(r'id="genre-revalidation-apply-btn"[^>]*disabled', html)   # erst nach zulaessiger Vorschau
    assert "startGenreRevalidation(" in html
    assert "/api/v1/jobs/genre-revalidation-${mode}" in html
    assert "nur in Telegram" not in html
    assert "cancelGenreRevalidation" not in html


@pytest.mark.asyncio
async def test_artist_detail_page_repair_jobs_have_no_cancel_button(client):
    """Kooperatives Abbrechen ist fuer repair_level3
    wirkungslos (control_center/routers/jobs.py) - identische
    Einschraenkung wie test_health_js_level23_has_no_cancel_function."""
    html = (await client.get("/library/Bausa")).text

    assert "cancelArtistRepairJob" not in html
    assert 'id="repair-l2-cancel-btn"' not in html
    assert 'id="repair-l3-cancel-btn"' not in html


@pytest.mark.asyncio
async def test_artist_detail_page_repair_job_confirm_mentions_duration_and_musicbrainz(client):
    # CC-UI L4 (bewusst angepasst, Nutzerfreigabe 2026-09-28): Metadaten-Editor als
    # Seitenpanel, Karte "Library-Wartung" entfällt, L3 nur noch auf der Health-Seite.
    health_js = (await client.get("/static/pages/health.js")).text

    assert "MusicBrainz" in health_js


@pytest.mark.asyncio
async def test_artist_detail_page_repair_job_polls_every_second(client):
    # CC-UI L4 (bewusst angepasst, Nutzerfreigabe 2026-09-28): Metadaten-Editor als
    # Seitenpanel, Karte "Library-Wartung" entfällt, L3 nur noch auf der Health-Seite.
    html = await _page_with_scripts(client, "/library/Bausa")
    health_js = (await client.get("/static/pages/health.js")).text

    assert "_pollArtistRepairJob" not in html
    assert "setInterval(() => _pollLevel23Job(_level23JobId), 1000)" in health_js


@pytest.mark.asyncio
async def test_artist_detail_tracks_are_interactive(client):
    """Auftrag §4: Track-Zeilen sind native <button>, keine <div
    onclick>-Pseudo-Buttons - Enter/Space funktionieren ohne eigene
    Tastatur-Nachbildung."""
    html = await _page_with_scripts(client, "/library/Bausa")

    # Titel = Link, Details-Auge = natives <button>; beide öffnen den Drawer
    assert 'data-track-path="${_escapeHtml(t.relative_path)}" title="Details"' in html
    assert "data-track-path=" in html
    assert "openTrackDrawer(track)" in html


@pytest.mark.asyncio
async def test_artist_detail_has_track_detail_context(client):
    html = (await client.get("/library/Bausa")).text

    # CC-UI L3a (bewusst angepasst): Tabler-Offcanvas statt eigenem Overlay
    # Track-Drawer-Marker: Sammelcommit 9e646f7 hat die zusätzliche
    # CSS-Klasse `cc-md-editor-offcanvas` hinzugefügt (Styling für den
    # Metadata-Editor im selben Offcanvas). Test prüft jetzt auf den
    # stabilen Anker `id="track-drawer"` + Offcanvas-Klasse, statt auf
    # die vollständige Klassenkombination in exakter Reihenfolge.
    assert 'id="track-drawer"' in html
    assert 'class="offcanvas offcanvas-end' in html
    assert 'id="track-drawer-overlay"' not in html
    assert 'id="track-drawer-title"' in html
    assert 'id="track-drawer-info"' in html
    assert 'id="track-drawer-health"' in html
    assert 'id="track-drawer-actions"' in html


@pytest.mark.asyncio
async def test_track_detail_context_displays_available_metadata(client):
    """Auftrag §8: nur tatsaechlich vorhandene, bereits unterstuetzte
    TrackSchema-Felder - keine neuen Backend-Felder fuer die UI."""
    html = await _page_with_scripts(client, "/library/Bausa")

    info_fn = html.split("function _trackDrawerFieldsHtml(t) {", 1)[1].split("\n  }", 1)[0]
    for field in (
        "t.title", "t.artist", "t.album", "t.album_artist", "t.genre",
        "t.year", "t.track_number", "t.disc_number",
        "t.mb_recording_id", "t.mb_release_id", "t.isrc",
    ):
        assert field in info_fn


@pytest.mark.asyncio
async def test_track_detail_context_shows_health_from_existing_issue_codes(client):
    """Auftrag §7: Health kommt ausschliesslich aus dem vorhandenen
    TrackSchema.issue_codes-Feld - keine erfundene "Metadata
    vollstaendig"-Behauptung, neutrale Formulierung ohne offene Probleme."""
    html = await _page_with_scripts(client, "/library/Bausa")

    assert "t.issue_codes.length" in html
    # CC-LIB-FINAL Library-Home: das Label-Dict lebt jetzt zentral als
    # _ISSUE_LABELS in common.js (zweiter Konsument: library.html's
    # Aufmerksamkeit-Karte) - hier nur noch die Verwendungsstelle.
    assert "_ISSUE_LABELS[code]" in html
    assert "Keine bekannten Probleme laut letztem Health-Scan" in html
    assert "Metadata vollständig" not in html


@pytest.mark.asyncio
async def test_track_detail_context_exposes_existing_actions(client):
    """Auftrag §9/§11: buendelt die bestehenden Manual-Metadata-Editing-
    Aktionen (CC-AC-2/3) im Track-Kontext - keine neue Ausfuehrungslogik."""
    html = await _page_with_scripts(client, "/library/Bausa")

    assert 'data-track-action="${action}"' in html
    assert "title: _trackDrawerEditTitle," in html
    assert "artist: _trackDrawerEditArtist," in html
    assert '"album-edit-album-select", "album-edit-new-album"' in html
    assert '"albumartist-edit-album-select", "albumartist-edit-new-albumartist"' in html
    assert "genre: _trackDrawerEditGenre," in html
    assert "duplicates: _trackDrawerOpenDuplicates," in html  # CC-UI L4: statt Library-Wartung


@pytest.mark.asyncio
async def test_track_action_preserves_preview_execute_flow(client):
    """Auftrag §10: die Drawer-Aktionen fuehren selbst nichts aus - sie
    befuellen die bestehenden Formularfelder und rufen ausschliesslich
    die bereits vorhandenen, andernorts getesteten load*Preview()-
    Funktionen auf. Keine neue fetch()/POST-Ausfuehrung im Drawer-Block."""
    html = await _page_with_scripts(client, "/library/Bausa")

    drawer_block = html.split("let _trackDrawerIsAdmin = false;", 1)[1].split("function initPage()", 1)[0]
    assert "loadTitleEditPreview();" in drawer_block
    assert "loadGenreManagePreview();" in drawer_block
    assert "fetch(" not in drawer_block
    assert "method: \"POST\"" not in drawer_block


@pytest.mark.asyncio
async def test_track_detail_context_has_accessible_dialog_semantics(client):
    """Auftrag §16: role=dialog/aria-modal nativ im Markup, Escape
    schliesst, Tab-Fokus bleibt im Dialog, Fokus kehrt zur ausloesenden
    Track-Zeile zurueck."""
    html = await _page_with_scripts(client, "/library/Bausa")

    assert 'role="dialog"' in html
    assert 'aria-modal="true"' in html
    assert 'aria-labelledby="track-drawer-title"' in html
    # CC-UI L3a (bewusst angepasst): Escape und Tab-Fokus-Falle übernimmt das
    # Tabler-Offcanvas statt eigener Tastatur-Logik.
    assert "window.tabler.Offcanvas" in html
    assert "closeTrackDrawer()" in html
    assert '"hidden.bs.offcanvas", _trackDrawerAfterClose' in html
    assert "_trackDrawerTriggerEl.focus()" in html


@pytest.mark.asyncio
async def test_track_drawer_actions_gated_by_admin_access(client):
    """Identische UX-Schranke wie die bestehenden Metadata-/Wartungs-
    Panels (Auftrag CC-AC-2-Scope) - kein separater Admin-Check-Pfad."""
    html = await _page_with_scripts(client, "/library/Bausa")

    assert "_trackDrawerIsAdmin = isAdmin;" in html
    assert "Aktionen benötigen Admin-Berechtigung" in html


@pytest.mark.asyncio
async def test_track_drawer_album_actions_require_m4a_scope(client):
    """Auftrag §11: Album-/Albuminterpret-Aktionen nur anbieten, wenn
    album_targets() (services/library_repair/maintenance_service.py)
    ueberhaupt einen Treffer liefern koennte - identische .m4a-
    Einschraenkung wie der bestehende Album-Picker (_artistAlbumOptions())."""
    html = await _page_with_scripts(client, "/library/Bausa")

    assert 'extension === ".m4a"' in html


# ─────────────────────────────────────────────────────────────────────────
# GET /metadata — Genre setzen (erste schreibende Metadata-Fähigkeit)
# ─────────────────────────────────────────────────────────────────────────


# @pytest.mark.asyncio
# async def test_metadata_page_has_genre_set_hint_block(client):
#     """CC-AC-Cleanup: das Formular wurde durch einen Hinweis-Block mit
#     Deep-Link auf /library ersetzt (kanonisch jetzt im Artist-Kontext,
#     library_artist_detail.html::genre-manage-*). Der Endpunkt selbst
#     (/set-genre) bleibt unveraendert aktiv, nur hier nicht mehr verdrahtet."""
#     html = (await client.get("/metadata")).text
#
#     assert "Genre setzen" in html
#     assert "Genre-Verwaltung" in html
#     assert 'id="genre-set-artist-input"' not in html
#     assert 'id="genre-preview-btn"' not in html
#     assert 'id="genre-set-execute-btn"' not in html
#     assert '<a href="/library">→ Zu /library (Artist wählen)</a>' in html
#
#
# # ─────────────────────────────────────────────────────────────────────────
# # GET /statistics
# # ─────────────────────────────────────────────────────────────────────────
#
#
@pytest.mark.asyncio
async def test_statistics_page_has_all_panels(client):
    html = (await client.get("/statistics")).text
    js = (await client.get("/static/pages/statistics.js")).text

    assert 'id="kpi-header"' in html
    assert 'id="monthly-artists"' in html
    assert 'id="all-time-genres"' in html
    assert 'id="music-dna-content"' in html
    assert 'id="music-timeline"' in html

    assert "/api/v1/statistics/me?period=" in js
    assert "/api/v1/statistics/me/genres" in js
    assert "/api/v1/statistics/me/music-dna" in js
    assert "/api/v1/statistics/me/timeline" in js

    assert "renderMonthlyArtists" in js
    assert "renderAllTimeGenres" in js
    assert "renderMusicDna" in js
    assert "renderMusicTimeline" in js
    # CC-UI Statistics (bewusst angepasst): Laden über ccApi + ccState statt
    # _loadInto (Standard §12), Verhalten in tests/test_control_center_statistics_page.py.
    assert 'ccApi("GET"' in js


# ─────────────────────────────────────────────────────────────────────────
# GET /health
# ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_health_page_has_library_and_navidrome_checks(client):
    """ui_prompt.txt Abschnitt 21: nur tatsaechlich vorhandene Checks,
    keine vorgetaeuschten Health-Werte."""
    html = (await client.get("/health")).text

    assert 'id="health-tiles"' in html
    assert 'id="navidrome-status"' in html

    health_js = (await client.get("/static/pages/health.js")).text
    assert "/api/v1/library/health" in health_js
    assert "/api/v1/navidrome/status" in health_js


# ─────────────────────────────────────────────────────────────────────────
# GET /navidrome
# ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_navidrome_page_has_status_panel(client):
    html = (await client.get("/navidrome")).text

    assert 'id="navidrome-status"' in html
    assert "/api/v1/navidrome/status" in html


# ─────────────────────────────────────────────────────────────────────────
# GET /logs — Platzhalter, kein Backend vorhanden (Master-Prompt Regel 38)
# ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_logs_page_has_filter_and_content_panels(client):
    html = (await client.get("/logs")).text

    assert 'id="logs-source-select"' in html
    assert 'id="logs-level-select"' in html
    assert 'id="logs-component-input"' in html
    assert 'id="logs-search-input"' in html
    assert 'id="logs-job-input"' in html  # D.12b.2
    assert 'id="logs-filter-btn"' in html
    assert 'id="logs-content"' in html
    assert "/static/pages/logs.js" in html
    # CC-UI Logs/Logger: Logik aus dem Inline-Script nach logs.js ausgelagert.
    js = (await client.get("/static/pages/logs.js")).text
    assert "/api/v1/logs" in js
    assert "loadLogs" in js
    assert "renderLogs" in js


@pytest.mark.asyncio
async def test_logs_page_has_no_time_range_job_or_user_filter(client):
    """Master-Prompt Regel 38: kein Zeitraum-/Job-/User-Filter, da die
    zugrundeliegenden Logzeilen weder ein Datum noch eine strukturierte
    Job-/User-Korrelation enthalten (siehe services/logs/reader.py) -
    ein solcher Filter wuerde eine nicht vorhandene Genauigkeit
    vortaeuschen."""
    html = (await client.get("/logs")).text

    assert 'id="logs-job-select"' not in html
    assert 'id="logs-user-select"' not in html
    assert 'id="logs-date-range"' not in html


# ─────────────────────────────────────────────────────────────────────────
# GET /admin
# ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_admin_page_has_duplicate_cache_card(client):
    """Web-Paritäts-Backlog 4b: Duplikat-Cache-Karte (Statistik + Leeren
    mit Bestätigung), reiner Client um /api/v1/admin/duplicates/*."""
    html = (await client.get("/admin")).text
    js = (await client.get("/static/pages/admin.js")).text

    assert 'id="admin-duplicates-stats"' in html
    assert 'id="admin-duplicates-clear-btn"' in html
    assert "/api/v1/admin/duplicates/stats" in js
    assert "/api/v1/admin/duplicates/clear" in js
    # Seit CC-UI Administration (UI-Standard Abschnitt 8): Bestätigung über
    # ccConfirm() statt window.confirm(), Body über ccApi() - der gesendete
    # Body {"confirm": true} und die Nachfrage sind verhaltensgleich in
    # tests/test_control_center_admin_page.py abgesichert.
    assert '"/api/v1/admin/duplicates/clear", { confirm: true }' in js
    assert "ccConfirm(" in js and "window.confirm(" not in js
    assert "loadDuplicateCacheStats();" in js


@pytest.mark.asyncio
async def test_admin_page_has_runtime_snapshot_card(client):
    """E1: read-only Fehlerstatistik + Duplikat-Sitzungszähler aus dem
    Bot-Snapshot, Datenstand sichtbar, kein Reset im Web, Werte escaped."""
    html = (await client.get("/admin")).text
    js = (await client.get("/static/pages/admin.js")).text

    assert 'id="admin-errors-content"' in html
    assert 'id="admin-runtime-freshness"' in html
    assert 'id="admin-duplicates-session"' in html
    assert "/api/v1/admin/runtime-snapshot" in js
    assert "loadRuntimeSnapshot();" in js
    assert "_escapeHtml(e.message" in js
    assert "runtime-snapshot/reset" not in js


@pytest.mark.asyncio
async def test_header_has_logout_button(client):
    """Abmelden: Button in der Kopfzeile (erst nach erfolgreichem whoami
    sichtbar), ruft POST /api/v1/auth/logout und zeigt die Login-Ansicht."""
    html = (await client.get("/")).text
    js = (await client.get("/static/common.js")).text

    assert 'id="logout-btn"' in html
    assert "/api/v1/auth/logout" in js
    assert 'showOnly("login-view");' in js.split("async function onLogout", 1)[1].split("document.addEventListener", 1)[0]


@pytest.mark.asyncio
async def test_login_view_has_navidrome_login_form(client):
    """Backlog 9: Login mit Navidrome-Benutzer neben dem Telegram-Widget.
    Passwort nur im POST-Body, Feld wird sofort geleert, kein Storage."""
    html = (await client.get("/")).text
    js = (await client.get("/static/common.js")).text

    assert 'id="navidrome-login-form"' in html
    assert 'type="password"' in html and 'autocomplete="current-password"' in html
    assert "/api/v1/auth/navidrome-login" in js
    assert 'pwEl.value = "";' in js
    assert "localStorage" not in js.split("async function onNavidromeLogin", 1)[1].split("document.addEventListener", 1)[0]


@pytest.mark.asyncio
async def test_admin_page_has_web_user_form(client):
    """Backlog 9: Web-Benutzer ohne Telegram anlegen (Rolle höchstens admin)."""
    html = (await client.get("/admin")).text
    js = (await client.get("/static/pages/admin.js")).text

    assert 'id="admin-web-user-form"' in html
    assert '<option value="owner">' not in html.split('id="admin-web-user-form"', 1)[1].split("</form>", 1)[0]
    assert "/api/v1/admin/web-users" in js
    assert "u.telegram_id < 0" in js


@pytest.mark.asyncio
async def test_admin_page_has_users_panel(client):
    html = (await client.get("/admin")).text
    js = (await client.get("/static/pages/admin.js")).text

    assert 'id="admin-users-content"' in html
    assert "loadAdminUsers" in js


@pytest.mark.asyncio
async def test_admin_page_has_cross_user_statistics_wiring(client):
    """Cross-User-Admin-Ansicht: anklickbarer navidrome_user pro Zeile
    zeigt dessen Statistik (GET /api/v1/statistics/{navidrome_username})."""
    html = (await client.get("/admin")).text
    js = (await client.get("/static/pages/admin.js")).text

    assert 'id="admin-user-stats-content"' in html
    assert "view-stats-btn" in js
    assert "loadUserStatsForAdmin" in js
    assert "data-navidrome-user" in js


# @pytest.mark.asyncio
# async def test_admin_page_has_library_maintenance_hint_block(client):
#     """CC-AC-Cleanup: die vier vormals dupliziert vorhandenen
#     Library-Maintenance-Formulare (Artist Casing, Legacy Genre Cleanup,
#     Artist umbenennen, Titel bearbeiten) wurden durch einen Hinweis-Block
#     mit Deep-Link auf /library ersetzt (kanonisch jetzt im Artist-Kontext,
#     library_artist_detail.html). Die Endpunkte selbst
#     (admin/maintenance/*) bleiben unveraendert aktiv, nur hier nicht mehr
#     verdrahtet."""
#     html = (await client.get("/admin")).text
#
#     assert "Library-Maintenance" in html
#     assert 'id="mnt-artist-casing-artist"' not in html
#     assert 'id="mnt-legacy-genre-cleanup-artist"' not in html
#     assert 'id="mnt-artist-rename-artist"' not in html
#     assert 'id="mnt-title-edit-artist"' not in html
#     assert "MAINTENANCE_ACTIONS" not in html
#     assert '<a href="/library">→ Zu /library (Artist wählen)</a>' in html
#
#
# # ─────────────────────────────────────────────────────────────────────────
# # GET /library — Library Dashboard UX (CC-AC-8): Health-KPI, Health-/
# # Attention-Panel, severity-getrennte Attention-Daten, Health-asc-
# # Sortierung.
# # ─────────────────────────────────────────────────────────────────────────
#
#
@pytest.mark.asyncio
async def test_library_page_has_maintenance_quick_access_tile(client):
    """Der Schnellzugriff auf die Library-Werkzeuge ist seit Library L2 der
    Header-Button "Werkzeuge" (natives Anchor-Link-Verhalten auf
    <details id="library-metadata-details">, kein JS). Die vierte KPI-Kachel
    zeigt dafuer die Health-Zahl samt Trend."""
    html = (await client.get("/library")).text

    assert 'id="library-kpi-health"' in html and 'id="library-kpi-health-trend"' in html
    assert 'href="#library-metadata-details"' in html and 'id="library-metadata-details"' in html
    button = html[html.index('href="#library-metadata-details"'):][:300]
    assert '<use href="#i-tool"/>' in button and "Werkzeuge" in button


# @pytest.mark.asyncio
# async def test_library_page_has_health_and_attention_panels(client):
#     """CC-AC-8 Schritt 2: zwei neue Panels unter der KPI-Zeile, in einem
#     2-Spalten-Grid (Desktop) / untereinander (Mobile)."""
#     html = (await client.get("/library")).text
#
#     assert "library-dashboard-grid" in html
#     assert 'id="library-health-panel"' in html
#     assert 'id="library-attention-panel"' in html
#
#
@pytest.mark.asyncio
async def test_library_page_attention_replaced_by_filter_chips(client):
    """Library L2: die Attention-Karte und der Health-Snapshot sind entfallen;
    offene Themen erscheinen als Filter-Chips mit Anzahl. Die gemeinsame
    Severity-Klassifikation bleibt zentral in common.js bestehen."""
    html = await _page_with_scripts(client, "/library")
    common_js = (await client.get("/static/common.js")).text

    assert "_renderLibraryAttention" not in html
    assert "_renderLibraryHealthSnapshot" not in html
    assert "_renderArtistFilterChips" in html
    assert 'id="artist-filter-chips"' in html
    assert "_issueSeverityTier" in common_js
    assert "_ISSUE_WARNING_CODES" in common_js
    assert "_ISSUE_ERROR_CODES" in common_js


@pytest.mark.asyncio
async def test_library_page_has_health_asc_sort_option(client):
    """CC-AC-8 Schritt 4: Sortier-Option 'Health (niedrig -> hoch)' plus
    Comparator. Bestehende health-Option bleibt (hoch -> niedrig)."""
    html = await _page_with_scripts(client, "/library")

    assert 'value="health"' in html
    assert 'value="health_asc"' in html
    assert "health_asc:" in html  # Comparator-Eintrag


# =====================================================================
# CC-LOGGER-L6 — Logger-Verwaltungs-Seite
# =====================================================================
#
# Reine UI-Rendering-Tests: das Template und die Sidebar-Navigation
# werden auf die erwarteten Marker geprüft. Die eigentliche Panel-Logik
# lebt in logger.js und wird hier NICHT ausgeführt (kein Browser-
# Runtime-Test verfügbar — identisches Vorgehen wie in allen anderen
# UI-Tests dieser Suite).


@pytest.mark.anyio
async def test_logger_page_renders(client) -> None:
    r = await client.get("/logger")
    assert r.status_code == 200
    html = r.text
    assert "Logger" in html
    assert "MusicBot Control Center" in html


@pytest.mark.anyio
async def test_logger_page_has_all_panel_markers(client) -> None:
    r = await client.get("/logger")
    html = r.text
    # Runtime-Uebersicht + Startup-Karte
    assert "logger-runtime-kpi" in html
    assert "logger-runtime-content" in html
    assert "logger-runtime-refresh-btn" in html
    assert "logger-startup-content" in html
    # Modulliste + Modul-Detailkarte
    assert "logger-config-content" in html
    assert "logger-module-filter" in html
    assert "logger-module-detail" in html
    # Aktionen: speichern / zuruecksetzen / anwenden
    assert "logger-save-btn" in html
    assert "logger-reset-btn" in html
    assert "logger-apply-btn" in html
    assert "logger-apply-status" in html


@pytest.mark.anyio
async def test_logger_page_has_runtime_card_with_snapshot_semantics(client) -> None:
    html = (await client.get("/logger")).text
    assert "Runtime-Status" in html
    assert "Zustand nach dem letzten erfolgreichen Bot-Start — kein Live-Zustand." in html
    assert "Letzter erfolgreicher Bot-Start" in html


@pytest.mark.anyio
async def test_logger_page_has_three_module_actions(client) -> None:
    html = (await client.get("/logger")).text
    assert "Änderungen speichern" in html
    assert "Zurücksetzen" in html
    assert "Konfiguration anwenden" in html


@pytest.mark.anyio
async def test_logger_page_has_no_level_dropdown(client) -> None:
    """Level wird als Radio-Liste (in logger.js gerendert) bearbeitet —
    weder Template noch Skript duerfen ein <select> anbieten."""
    html = (await client.get("/logger")).text
    js = (await client.get("/static/pages/logger.js")).text
    assert "<select" not in html
    assert "<select" not in js
    assert 'type="radio"' in js
    assert "logger-level-radio" in js


@pytest.mark.anyio
async def test_logger_page_references_js_file(client) -> None:
    r = await client.get("/logger")
    assert "/static/pages/logger.js" in r.text


@pytest.mark.anyio
async def test_logger_reachable_via_logs_subnav(client) -> None:
    # CC-UI Logs/Logger (bewusst angepasst): kein eigener Sidebar-Eintrag
    # „Logger" mehr - /logger ist über den Reiter „Logger-Einstellungen"
    # im gemeinsamen Logs-Kopf erreichbar, der Sidebar-Eintrag „Logs" gilt
    # für beide Seiten.
    for path in ("/", "/admin", "/navidrome"):
        r = await client.get(path)
        assert r.status_code == 200, f"{path} lieferte {r.status_code}"
        assert "Logger</span>" not in r.text, f"{path}: alter Logger-Sidebar-Eintrag"
    for path in ("/logs", "/logger"):
        html = (await client.get(path)).text
        subnav = html[html.index('id="logs-subnav"'):]
        subnav = subnav[:subnav.index("</ul>")]
        assert 'href="/logger"' in subnav and 'href="/logs"' in subnav
        assert "Logger-Einstellungen" in subnav


@pytest.mark.anyio
async def test_logger_sidebar_entry_active_only_on_logger_page(client) -> None:
    r = await client.get("/logger")
    # Der Eintrag muss die active-Klasse tragen.
    html = r.text
    # Suche den /logger-Link und prüfe auf active im selben nav-link.
    idx = html.find('href="/logger"')
    assert idx != -1, "/logger-Link nicht gefunden"
    # Prüfe die nächste Zeile (class-Attribut folgt unmittelbar)
    snippet = html[idx:idx + 200]
    assert "nav-link active" in snippet, f"active-Klasse fehlt: {snippet!r}"

    # Auf einer anderen Seite: /logger nicht active
    r2 = await client.get("/logs")
    html2 = r2.text
    idx2 = html2.find('href="/logger"')
    assert idx2 != -1
    snippet2 = html2[idx2:idx2 + 200]
    assert "nav-link active" not in snippet2, "Logger-Link ist faelschlich active auf /logs"


@pytest.mark.anyio
async def test_logger_page_warns_about_restart(client) -> None:
    """Die Seite muss klar sagen, dass Apply ein Bot-Restart ist."""
    r = await client.get("/logger")
    html = r.text
    assert "startet den Bot neu" in html
    # Kein Live-Control-Versprechen:
    assert "Logger live" not in html


# =====================================================================
# CC-LOGGER-L6.1 — File Handler Control
# =====================================================================
#
# Statische Marker-Tests (kein Browser-Runtime-Test verfuegbar, identisch
# zum L6-Vorgehen): Template-Status-Container + logger.js nutzt den
# bestehenden PATCH-Endpoint ausschliesslich fuer `file_handler`.


@pytest.mark.anyio
async def test_logger_page_has_file_handler_control_markers(client) -> None:
    html = (await client.get("/logger")).text
    assert "logger-config-status" in html
    assert "logger-config-content" in html
    # Klarer Hinweis: Speichern veraendert den laufenden Bot nicht.
    assert "der laufende Bot wird" in html


@pytest.mark.anyio
async def test_logger_js_file_toggle_uses_existing_patch_endpoint(client) -> None:
    js = (await client.get("/static/pages/logger.js")).text
    assert "logger-file-toggle" in js
    assert 'method: "PATCH"' in js
    assert '"/api/v1/admin/logger/config"' in js
    # Entwurf -> ein PATCH mit genau den geaenderten Feldern
    # (`level`/`file_handler`), kein serverseitiges Umschalten, kein `enabled`.
    assert '"file_handler"' in js
    assert "patch[name] = fields;" in js
    assert "enabled:" not in js.split("_loggerSaveModule")[1].split("_loggerResetModule")[0]
    # Keine neue API-Flaeche: logger.js spricht nur die bestehenden
    # L4/L5-Endpunkte an.
    import re

    endpoints = set(re.findall(r'"(/api/v1/admin/logger/[^"]*)"', js))
    assert endpoints == {
        "/api/v1/admin/logger/runtime-status",
        "/api/v1/admin/logger/config",
        "/api/v1/admin/logger/apply",
    }


# =====================================================================
# CC-LOGGER-L6.2 — Level Control
# =====================================================================


def _js_logger_levels(js: str) -> list:
    import json
    import re

    m = re.search(r"const LOGGER_LEVELS = (\[[^\]]*\]);", js)
    assert m, "LOGGER_LEVELS-Konstante fehlt in logger.js"
    return json.loads(m.group(1))


@pytest.mark.anyio
async def test_logger_js_levels_match_backend_whitelist(client) -> None:
    """UI bietet exakt die Backend-Level an — keine erfundenen Werte —
    in aufsteigender Schwere wie Telegrams log_levels."""
    import logging

    from services.logger_admin import ALLOWED_LOG_LEVELS

    js = (await client.get("/static/pages/logger.js")).text
    levels = _js_logger_levels(js)
    assert set(levels) == set(ALLOWED_LOG_LEVELS)
    assert len(levels) == len(ALLOWED_LOG_LEVELS)
    assert levels == sorted(ALLOWED_LOG_LEVELS, key=logging.getLevelName)
    assert levels == ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


@pytest.mark.anyio
async def test_logger_js_level_radio_and_file_switch_are_the_only_patched_fields(client) -> None:
    js = (await client.get("/static/pages/logger.js")).text
    assert "logger-level-radio" in js
    assert "logger-file-toggle" in js
    assert '"level"' in js and '"file_handler"' in js


# LEARN-GENRE-UI-REGRESSION
# ---------------------------------------------------------------------
# Statische Frontend-Vertragstests für die Learn-Genre-Bedienlogik.
# Die API- und Service-Verhaltenstests liegen separat in ihren Testdateien.


@pytest.mark.asyncio
async def test_learn_genre_lives_on_auto_learn_page_not_in_mapping_checks(client):
    # Mapping Checks bleibt reiner Prüfbereich: der Learn-Genre-Tab ist umgezogen.
    checks = (await client.get("/mapping-checks")).text
    assert 'data-check-tab="yaml"' in checks
    assert 'data-check-tab="json"' in checks
    assert 'data-check-tab="consistency"' in checks
    assert 'data-check-tab="learn-genre"' not in checks

    response = await client.get("/auto-learn/learn-genre")
    assert response.status_code == 200
    html = response.text
    assert 'id="auto-learn-root"' in html
    assert 'id="auto-learn-content"' in html
    assert 'id="auto-learn-refresh"' in html
    assert re.search(r'<script src="[^"]*/static/pages/auto_learn_genre\.js"></script>', html)

    script = await client.get("/static/pages/auto_learn_genre.js")
    assert script.status_code == 200
    assert "function renderLearnGenre(data)" in script.text

    old_script = (await client.get("/static/pages/mapping_checks.js")).text
    assert "renderLearnGenre" not in old_script
    assert "learn-genre" not in old_script


@pytest.mark.asyncio
async def test_auto_learn_genre_renders_observed_and_learned_as_editable(client):
    script = await client.get("/static/pages/auto_learn_genre.js")
    assert script.status_code == 200
    js = script.text

    # Bestehende Endpunkte werden unverändert weiterverwendet.
    assert 'const ENDPOINT = "/api/v1/admin/mapping-checks/learn-genre";' in js
    assert 'data-learn-primary="${esc(item.artist)}"' in js
    assert 'data-learn-new-secondary="${esc(item.artist)}"' in js
    assert 'data-learn-action="add-genre"' in js
    assert 'data-learn-action="remove-genre"' in js
    assert 'data-learn-action="save"' in js

    assert 'const confidence = String(item.confidence || "").toUpperCase();' in js
    assert 'const isObserved = confidence === "OBSERVED";' in js
    assert 'bg-yellow-lt' in js and 'OBSERVED</span>' in js
    assert 'bg-teal-lt' in js and 'LEARNED</span>' in js

    # Der Hochstufungsbutton liegt im bedingten OBSERVED-Zweig
    # des Row-Templates; der LEARNED-Zweig liefert einen leeren String.
    promote_condition = js.index("${isObserved ?")
    promote_button = js.index('data-learn-action="promote"', promote_condition)
    promote_fallback = js.index(': ""}', promote_button)

    assert promote_condition < promote_button < promote_fallback

    # LEARNED-Einträge besitzen weiterhin denselben Speichern-Button.
    assert "Genres speichern" in js


@pytest.mark.asyncio
async def test_auto_learn_genre_protects_drafts_and_etag(client):
    script = await client.get("/static/pages/auto_learn_genre.js")
    assert script.status_code == 200
    js = script.text

    # Speichern und Hochstufen müssen den vom GET gelieferten ETag mitsenden.
    assert "expected_etag: etag" in js
    assert "const etag = state.data?.etag;" in js
    assert "if (!etag)" in js

    # Ungespeicherte Änderungen blockieren das Hochstufen.
    promote_start = js.index("async function handleLearnPromote")
    promote_end = js.find("\n  function ", promote_start + 1)
    promote_handler = js[promote_start:promote_end]
    assert "isLearnDraftDirty(item)" in promote_handler
    assert "Ungespeicherte Änderungen" in promote_handler
    assert "Bitte speichere zuerst" in promote_handler

    # LEARNED darf serverseitig nicht erneut hochgestuft werden.
    assert '!== "OBSERVED"' in promote_handler
    assert "Nur OBSERVED-Einträge können auf LEARNED gesetzt werden." in promote_handler

    # Bei einem ETag-Konflikt werden aktuelle Daten neu geladen.
    assert "err.status === 409" in js
    assert "Änderungskonflikt" in js


@pytest.mark.asyncio
async def test_auto_learn_genre_clears_drafts_only_after_successful_load(client):
    script = await client.get("/static/pages/auto_learn_genre.js")
    assert script.status_code == 200
    js = script.text

    start = js.index("async function loadActive()")
    end = js.index("function handleLearnInput", start)
    load_handler = js[start:end]

    fetch_position = load_handler.index('state.data = await ccApi("GET", ENDPOINT);')
    clear_position = load_handler.index("state.learnDrafts = Object.create(null);")

    assert fetch_position < clear_position

    # Der Fehlerpfad darf nicht durch einen vorgezogenen Draft-Reset
    # alte Eingaben mit einem neuen bzw. fehlenden ETag kombinieren.
    catch_position = load_handler.index("} catch (err) {")
    assert clear_position < catch_position


# ─────────────────────────────────────────────────────────────────────────
# Health: Cover-Reiter (gespeicherter Report, kein Health-Scan)
# ─────────────────────────────────────────────────────────────────────────


def _cover_js_block(js: str) -> str:
    start = js.index("// ── Cover-Reparatur (gespeicherter Report")
    end = js.index("// ── Musicbrainz-Reparatur (gespeicherter Report")
    return js[start:end]


@pytest.mark.asyncio
async def test_health_has_cover_tab_between_repair_and_musicbrainz(client):
    html = (await client.get("/health")).text
    tabs = re.findall(r'<a href="#(health-tab-[a-z]+)"[^>]*class="nav-link', html)
    assert tabs == [
        "health-tab-findings", "health-tab-repair", "health-tab-cover",
        "health-tab-musicbrainz", "health-tab-album", "health-tab-history",
    ]
    assert 'id="health-tab-cover"' in html
    assert 'id="cover-reload-btn"' in html and 'id="cover-start-all-btn"' in html
    assert 'id="cover-content"' in html and 'id="cover-job-content"' in html


@pytest.mark.asyncio
async def test_cover_tab_adds_no_page_or_sidebar_entry(client):
    html = (await client.get("/health")).text
    assert 'href="/cover"' not in html
    assert (await client.get("/cover")).status_code == 404


@pytest.mark.asyncio
async def test_cover_tab_reload_uses_stored_report_endpoint_only(client):
    js = _cover_js_block((await client.get("/static/pages/health.js")).text)
    assert '"/api/v1/library/repair-plan/cover"' in js
    # Weder die Scan-Endpunkte noch ein Health-Scan-Start im Cover-Block.
    assert "/api/v1/library/repair-plan\"" not in js
    assert "by-artist" not in js
    assert "health-scan" not in js
    assert "startHealthScanJob" not in js and "loadRepairPlan" not in js
    # Nach dem Lauf nur History/Statistik/Jobs, kein Neu-Scan.
    assert "loadRepairHistory();" in js and "loadRepairStatistics();" in js and "loadJobs();" in js


@pytest.mark.asyncio
async def test_cover_tab_start_has_confirm_dialog_with_required_notes(client):
    js = _cover_js_block((await client.get("/static/pages/health.js")).text)
    assert "await ccConfirm({" in js
    assert js.index("await ccConfirm({") < js.index('"/api/v1/jobs/repair-cover"')
    for note in (
        "externe Cover-Suchen", "eingebettet oder ersetzt", "Backup- und Rollback",
        "kein neuer Health-Scan", "späteren manuellen Scan", "veraltet",
    ):
        assert note in js, note
    assert "report_scanned_at" in js and "issue_code" in js


@pytest.mark.asyncio
async def test_cover_tab_has_no_cancel_button_or_cancel_call(client):
    html = (await client.get("/health")).text
    cover_html = html[html.index('id="health-tab-cover"'):html.index('id="health-tab-musicbrainz"')]
    assert "Abbrechen" not in cover_html and "cancel" not in cover_html.lower()
    js = _cover_js_block((await client.get("/static/pages/health.js")).text)
    assert "/cancel" not in js and "cancel" not in js.lower()


@pytest.mark.asyncio
async def test_cover_tab_escapes_dynamic_content_and_avoids_inline_code(client):
    html = (await client.get("/health")).text
    cover_html = html[html.index('id="health-tab-cover"'):html.index('id="health-tab-musicbrainz"')]
    assert "style=" not in cover_html and "onclick=" not in cover_html
    js = _cover_js_block((await client.get("/static/pages/health.js")).text)
    for field in ("c.artist", "c.title", "c.path", "c.issue_code", "r.repair_id", "r.error_message", "r.note"):
        assert f"_escapeHtml({field}" in js or f"_escapeHtml(String({field}" in js, field
    # Kein ungeschütztes Einsetzen der Kandidatenfelder in Template-Strings.
    assert "${c.artist}" not in js and "${c.title}" not in js and "${c.path}" not in js
    assert "onclick" not in js


@pytest.mark.asyncio
async def test_cover_tab_shows_placeholder_text_instead_of_dash_for_missing_artist_title(client):
    js = _cover_js_block((await client.get("/static/pages/health.js")).text)
    assert "nicht im Report" in js
    assert 'c.artist || "–"' not in js and 'c.title || "–"' not in js


# ─────────────────────────────────────────────────────────────────────────
# Health: Musicbrainz-Reiter (gespeicherter Report, kein Health-Scan)
# ─────────────────────────────────────────────────────────────────────────

_MB_CODES = ("META_MB_RECORDING_MISSING", "META_MB_RELEASE_MISSING", "META_ISRC_MISSING")


def _mb_js_block(js: str) -> str:
    start = js.index("// ── Musicbrainz-Reparatur (gespeicherter Report")
    end = js.index("// ── Repair-History / Repair-Statistik / Jobs")
    return js[start:end]


def _mb_html_block(html: str) -> str:
    return html[html.index('id="health-tab-musicbrainz"'):html.index('id="health-tab-album"')]


@pytest.mark.asyncio
async def test_health_has_musicbrainz_tab_on_cover_level(client):
    html = (await client.get("/health")).text
    assert 'id="health-tab-musicbrainz-link"' in html
    assert 'id="health-tab-musicbrainz"' in html
    assert ">Musicbrainz</a>" in html
    for element_id in (
        "musicbrainz-reload-btn", "musicbrainz-start-all-btn",
        "musicbrainz-content", "musicbrainz-job-content",
    ):
        assert f'id="{element_id}"' in html, element_id
    assert "Alle Metadaten-Probleme reparieren" in html


@pytest.mark.asyncio
async def test_musicbrainz_tab_adds_no_page_or_sidebar_entry(client):
    html = (await client.get("/health")).text
    assert 'href="/musicbrainz"' not in html
    assert (await client.get("/musicbrainz")).status_code == 404


@pytest.mark.asyncio
async def test_cover_tab_stays_intact_next_to_musicbrainz_tab(client):
    html = (await client.get("/health")).text
    for element_id in ("cover-reload-btn", "cover-start-all-btn", "cover-content", "cover-job-content"):
        assert f'id="{element_id}"' in html, element_id
    js = (await client.get("/static/pages/health.js")).text
    cover = _cover_js_block(js)
    assert '"/api/v1/library/repair-plan/cover"' in cover
    assert '"/api/v1/jobs/repair-cover"' in cover
    assert "metadata" not in cover and "musicbrainz" not in cover.lower()


@pytest.mark.asyncio
async def test_musicbrainz_tab_reload_uses_stored_report_endpoint_only(client):
    js = _mb_js_block((await client.get("/static/pages/health.js")).text)
    assert '"/api/v1/library/repair-plan/metadata"' in js
    assert "/api/v1/library/repair-plan\"" not in js
    assert "by-artist" not in js and "health-scan" not in js
    assert "startHealthScanJob" not in js and "loadRepairPlan" not in js
    # Report neu laden = nur Vorschau-Endpunkt, kein Job.
    assert 'getElementById("musicbrainz-reload-btn").addEventListener("click", loadMbPreview)' in js
    # Nach dem Lauf nur History/Statistik/Jobs, kein Neu-Scan.
    assert "loadRepairHistory();" in js and "loadRepairStatistics();" in js and "loadJobs();" in js


@pytest.mark.asyncio
async def test_musicbrainz_tab_has_one_overall_and_three_single_actions(client):
    js = _mb_js_block((await client.get("/static/pages/health.js")).text)
    for code in _MB_CODES:
        assert js.count(f'{code}: "') == 1, code
    assert "_MB_CODES.map(" in js and 'class="btn btn-sm btn-outline-warning musicbrainz-start-btn"' in js
    assert "startMbJob(null, _mbPreview.total)" in js
    assert "startMbJob(btn.dataset.code, btn.dataset.count)" in js
    assert '"/api/v1/jobs/repair-metadata"' in js


@pytest.mark.asyncio
async def test_musicbrainz_tab_never_offers_track_number_repair(client):
    html = (await client.get("/health")).text
    js = _mb_js_block((await client.get("/static/pages/health.js")).text)
    assert "META_TRACK_NUMBER_MISSING" not in js
    assert "META_TRACK_NUMBER_MISSING" not in _mb_html_block(html)
    # Unbekannte Codes werden vor dem Dialog verworfen.
    assert "!_MB_CODES.includes(code)" in js


@pytest.mark.asyncio
async def test_musicbrainz_tab_start_has_confirm_dialog_with_required_notes(client):
    js = _mb_js_block((await client.get("/static/pages/health.js")).text)
    assert "await ccConfirm({" in js
    assert js.index("await ccConfirm({") < js.index('"/api/v1/jobs/repair-metadata"')
    for note in (
        "extern ausgeführt", "nur fehlende IDs", "nicht überschrieben", "nicht eindeutig zuordenbare",
        "Backup- und Rollback", "Audio-Daten bleiben unverändert", "kein neuer Health-Scan",
        "späteren manuellen Scan", "veraltet",
    ):
        assert note.lower() in js.lower(), note
    assert "report_scanned_at" in js and "issue_code" in js


@pytest.mark.asyncio
async def test_musicbrainz_tab_has_no_cancel_button_or_cancel_call(client):
    html = (await client.get("/health")).text
    mb_html = _mb_html_block(html)
    assert "Abbrechen" not in mb_html and "cancel" not in mb_html.lower()
    js = _mb_js_block((await client.get("/static/pages/health.js")).text)
    assert "/cancel" not in js and "cancel" not in js.lower()


@pytest.mark.asyncio
async def test_musicbrainz_tab_escapes_dynamic_content_and_avoids_inline_code(client):
    html = (await client.get("/health")).text
    mb_html = _mb_html_block(html)
    assert "style=" not in mb_html and "onclick=" not in mb_html
    js = _mb_js_block((await client.get("/static/pages/health.js")).text)
    for field in ("c.artist", "c.title", "c.path", "c.issue_code", "r.repair_id", "r.error_message", "r.note", "album"):
        assert f"_escapeHtml({field}" in js or f"_escapeHtml(String({field}" in js, field
    for raw in ("${c.artist}", "${c.title}", "${c.path}", "${c.album}", "${album}"):
        assert raw not in js, raw
    assert "onclick" not in js and "style=" not in js


@pytest.mark.asyncio
async def test_musicbrainz_tab_shows_placeholder_and_empty_state_hint(client):
    js = _mb_js_block((await client.get("/static/pages/health.js")).text)
    assert "nicht im Report" in js
    assert "Health Scan" in js and "err.status === 404" in js
    assert "Veraltet" in js and "Letzter Health-Scan" in js
    for col in ("Artist", "Titel", "Album", "Dateipfad", "Issue-Code", "Severity"):
        assert f"<th" in js and col in js, col


# ── Health-Reiter „Album-Konsistenz“ ─────────────────────────────────────


def _album_html_block(html: str) -> str:
    return html[html.index('id="health-tab-album"'):html.index('id="health-tab-history"')]


async def _album_js(client) -> str:
    return (await client.get("/static/pages/health_album.js")).text


@pytest.mark.asyncio
async def test_health_has_album_consistency_tab_between_musicbrainz_and_history(client):
    html = (await client.get("/health")).text
    assert 'id="health-tab-album-link"' in html and ">Album-Konsistenz</a>" in html
    block = _album_html_block(html)
    for el_id in (
        "album-reload-btn", "album-cover-content", "album-cover-job-content",
        "album-release-content", "album-release-job-content",
    ):
        assert f'id="{el_id}"' in block, el_id
    assert "Album-Cover vereinheitlichen" in block and "Release-ID vereinheitlichen" in block
    assert "/static/pages/health_album.js" in html
    assert html.index("health.js") < html.index("health_album.js")


@pytest.mark.asyncio
async def test_album_tab_leaves_cover_and_musicbrainz_tabs_untouched(client):
    html = (await client.get("/health")).text
    cover = html[html.index('id="health-tab-cover"'):html.index('id="health-tab-musicbrainz"')]
    assert "album" not in cover.lower() and "Album-Konsistenz" not in cover
    mb = _mb_html_block(html)
    assert "album-" not in mb


@pytest.mark.asyncio
async def test_album_tab_uses_only_the_four_new_endpoints_and_no_scan(client):
    js = await _album_js(client)
    assert 'ccApi("GET", path)' in js
    for url in (
        "/api/v1/library/repair-plan/album-cover", "/api/v1/library/repair-plan/album-release-id",
        "/api/v1/jobs/repair-album-cover", "/api/v1/jobs/repair-album-release-id",
    ):
        assert url in js, url
    for forbidden in ("health-scan", "/repair-plan\"", "repair-safe-automatic", "repair-cover", "repair-metadata", "ARTWORK_MISSING", "ARTWORK_INVALID"):
        assert forbidden not in js, forbidden
    assert re.search(r"fetch\(\s*[\"'`]/", js) is None


@pytest.mark.asyncio
async def test_album_tab_loads_lazily_on_first_open(client):
    js = await _album_js(client)
    assert 'getElementById("health-tab-album-link").addEventListener("shown.bs.tab"' in js
    assert js.count("loadAlbumPreviews()") >= 1
    # kein automatischer Aufruf beim Laden der Seite
    health = (await client.get("/static/pages/health.js")).text
    assert "loadAlbumPreviews" not in health


@pytest.mark.asyncio
async def test_album_tab_requires_confirmation_and_sends_confirmed_flag(client):
    js = await _album_js(client)
    assert js.index("await ccConfirm(") < js.index('await ccApi("POST", path, body)')
    assert js.count("confirmed: true") == 2
    for note in ("ARTWORK_*", "Backup und Rollback", "kein neuer Health-Scan", "keine anderen Alben", "veraltet"):
        assert note in js, note


@pytest.mark.asyncio
async def test_album_tab_has_no_release_id_preselection_or_free_input(client):
    js = await _album_js(client)
    html = _album_html_block((await client.get("/health")).text)
    assert 'type="radio"' in js and "checked" in js
    assert "choice: null" in js and "choice = null" in js
    assert 'type="text"' not in js and 'type="text"' not in html
    assert "<input" not in html
    # Auswahl nur aus den vom Server gelieferten Gruppen, Start nur mit bekannter ID
    assert "a.groups.some((g) => g.release_id === choice)" in js


@pytest.mark.asyncio
async def test_album_tab_prevents_double_start_and_has_no_cancel(client):
    js = await _album_js(client)
    assert "if (_alb.busy) return;" in js and "btn.disabled = _alb.busy" in js
    assert "cancel" not in js.lower()
    assert "Abbrechen" not in _album_html_block((await client.get("/health")).text)


@pytest.mark.asyncio
async def test_album_tab_escapes_dynamic_content_and_avoids_inline_code(client):
    js = await _album_js(client)
    html = _album_html_block((await client.get("/health")).text)
    assert "style=" not in html and "onclick=" not in html
    assert "onclick" not in js and "style=" not in js
    # ccConfirm setzt Titel/Text per textContent; nur HTML-Template-Strings werden geprueft
    html_part = js[js.index("function _albCoverDetailHtml"):js.index("// ── Bestätigung")]
    html_part += js[js.index("function _albTrackResultsHtml"):js.index("async function _albPoll")]
    for raw in ("${a.artist}", "${a.album}", "${t.title}", "${t.path}", "${t.release_id}", "${g.release_id}", "${r.note}", "${t.error}"):
        assert raw not in html_part, raw
    for field in ("a.artist", "a.album", "t.title", "g.release_id", "t.release_id", "r.repair_id", "r.note", "t.error"):
        assert f"_escapeHtml({field}" in js, field


@pytest.mark.asyncio
async def test_album_tab_has_states_search_paging_and_per_track_results(client):
    js = await _album_js(client)
    for needle in (
        "ccState.loading", "ccState.empty", "ccState.error", "ccState.denied", "err.status === 404",
        "Keine betroffenen Alben", "Noch kein Health-Report vorhanden", "Veraltet",
        "_ALB_PAGE_SIZE", "album-search", "_albTrackResultsHtml", "r.tracks",
    ):
        assert needle in js, needle
