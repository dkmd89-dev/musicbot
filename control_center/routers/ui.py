# control_center/routers/ui.py
# -*- coding: utf-8 -*-
"""
Seiten-Routen (Jinja2, serverseitig gerendert) — ui_prompt.txt Phase 1
"UI STRUCTURE REDESIGN".

Ersetzt das vorherige Einzel-Dashboard (control_center/templates/
dashboard.html, ~1100 Zeilen, alle Panels auf einer Seite) durch eine
Mehrseiten-Struktur mit gemeinsamer Sidebar/Header-Navigation
(control_center/templates/_base.html) — reine Reorganisation
bestehender Funktionalität (jedes Panel/jede JS-Funktion unverändert auf
seine neue Seite verschoben), keine neue Business-Logik, kein neues
Frontend-Framework (weiterhin Jinja2 + Vanilla JS + CSS, Master-Prompt
Abschnitt 7).

Jede Route hier ist bewusst UNAUTHENTIFIZIERT (reines HTML-Grundgerüst
ohne Library-/Nutzerdaten — GET ohne Seiteneffekte, identisches Prinzip
wie die bisherige "/"-Route). Die eigentlichen Daten holt jede Seite
client-seitig über die bereits geschützten API-Endpunkte (GET
/api/v1/auth/whoami zuerst — ein 401 dort schaltet clientseitig auf die
Login-Ansicht um, siehe static/common.js::checkAuth()).

"/logs" ist die einzige Seite ohne direktes Vorbild im vorherigen
Einzel-Dashboard und zeigt ehrlich "Noch nicht implementiert" statt eine
nicht vorhandene Funktion vorzutäuschen (Master-Prompt Regel 38).

"/findings", "/repairs" und "/jobs" existierten als eigene Seiten (siehe
docs/audits/CONTROL_CENTER_ARCHITECTURE_2026-09-15.md), wurden aber im
Zuge von api_health.md ("Sidebar enthält genau einen 🩺 Health
Menüpunkt") vollständig in "/health" konsolidiert (control_center/
templates/health.html + static/pages/health.js) — ihre APIs
(routers/findings.py, routers/repair.py, routers/jobs.py) blieben dabei
unveraendert, nur die drei Seiten-Routen und -Templates entfielen.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from config import Config

router = APIRouter(tags=["ui"])

_TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
_templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))


def _render(request: Request, template_name: str, page_id: str, **extra) -> HTMLResponse:
    config = Config()
    return _templates.TemplateResponse(
        template_name,
        {
            **extra,
            "request": request,
            "bot_username": config.BOT_USERNAME or None,
            "page_id": page_id,
            # Subpath-Betrieb hinter nginx (siehe control_center/root_path.py):
            # "" im Direktbetrieb, sonst z. B. "/controlcenter".
            "base_path": request.scope.get("root_path", ""),
        },
    )


@router.get("/", response_class=HTMLResponse)
def overview(request: Request) -> HTMLResponse:
    return _render(request, "overview.html", "overview")


@router.get("/downloads", response_class=HTMLResponse)
def downloads_page(request: Request) -> HTMLResponse:
    return _render(request, "downloads.html", "downloads")


@router.get("/library", response_class=HTMLResponse)
def library_page(request: Request) -> HTMLResponse:
    return _render(request, "library.html", "library")


@router.get("/library/{artist}", response_class=HTMLResponse)
def library_artist_detail_page(request: Request, artist: str) -> HTMLResponse:
    """Artist-Detail (Library Artist-Centric UX, CC-AC-1) — `artist` wird
    hier bewusst NICHT serverseitig aufgeloest/validiert (dieselbe
    Trennung wie alle anderen Seiten-Routen: unauthentifiziertes HTML-
    Grundgerüst, die eigentlichen Daten inkl. 404-Behandlung holt die
    Seite client-seitig über GET /api/v1/library/artists-overview/{artist}
    — „unbekannter Artist" bleibt dadurch ein sauberer API-Fehler statt
    eines Server-Renderfehlers). `page_id="library"` hält den
    Sidebar-Eintrag „📚 Library" aktiv markiert, identisches Prinzip wie
    Unterseiten in anderen Bereichen dieses Control Centers."""
    return _render(request, "library_artist_detail.html", "library", artist=artist)


@router.get("/metadata")
def metadata_page(request: Request) -> RedirectResponse:
    """CC-UI L1 (U16, Nutzerentscheidung 2026-09-28): die frühere Stub-Seite
    verwies nur noch auf den Artist-Kontext und war nirgends verlinkt. Alte
    Lesezeichen landen per Weiterleitung auf /library (subpath-fähig)."""
    return RedirectResponse(url=request.scope.get("root_path", "") + "/library", status_code=307)


@router.get("/statistics", response_class=HTMLResponse)
def statistics_page(request: Request) -> HTMLResponse:
    return _render(request, "statistics.html", "statistics")


@router.get("/health", response_class=HTMLResponse)
def health_page(request: Request) -> HTMLResponse:
    return _render(request, "health.html", "health")


@router.get("/bpm-analyzer", response_class=HTMLResponse)
def bpm_analyzer_page(request: Request) -> HTMLResponse:
    """Music Intelligence -> BPM Analyzer. Reine Seitenhuelle; Daten und Jobs
    kommen aus /api/v1/music-intelligence/bpm (routers/bpm.py)."""
    return _render(request, "bpm_analyzer.html", "bpm_analyzer")


@router.get("/discover", response_class=HTMLResponse)
def discover_page(request: Request) -> HTMLResponse:
    """Empfehlungen, Smart Playlists und Artist Intelligence. Der Reiter steht
    in ?tab= und wird client-seitig ausgewertet (static/pages/discover.js)."""
    return _render(request, "discover.html", "discover")


def _redirect_to_discover(request: Request, tab: str) -> RedirectResponse:
    """Alte Adressen führen zum passenden Reiter; übrige Parameter
    (z. B. ?similar_to=) bleiben erhalten."""
    params = [("tab", tab), *((k, v) for k, v in request.query_params.multi_items() if k != "tab")]
    return RedirectResponse(
        url=f"{request.scope.get('root_path', '')}/discover?{urlencode(params)}", status_code=307,
    )


@router.get("/smart-playlists")
def smart_playlists_page(request: Request) -> RedirectResponse:
    return _redirect_to_discover(request, "smart-playlists")


@router.get("/discovery")
def discovery_page(request: Request) -> RedirectResponse:
    return _redirect_to_discover(request, "recommendations")


@router.get("/mappings", response_class=HTMLResponse)
def mappings_page(request: Request) -> HTMLResponse:
    """Mapping-Administration (Phase 5) — UI auf den bestehenden Endpunkten
    unter /api/v1/admin/mappings, keine eigene Fachlogik."""
    return _render(request, "mappings.html", "mappings")


@router.get("/mapping-checks", response_class=HTMLResponse)
def mapping_checks_page(request: Request) -> HTMLResponse:
    """Read-only Oberfläche für YAML-, JSON- und Mapping-Konsistenzprüfungen."""
    return _render(request, "mapping_checks.html", "mapping_checks")


def _mapping_check_admin(request: Request, page_id: str, label: str, filename: str, script: str) -> HTMLResponse:
    return _render(
        request, "mapping_check_admin.html", page_id,
        page_label=label, page_file=filename, page_script=script,
    )


@router.get("/mapping-checks/artist-overrides", response_class=HTMLResponse)
def mapping_checks_overrides_page(request: Request) -> HTMLResponse:
    """Manuelle Verwaltung von artist_overrides.json (unter Mapping Checks)."""
    return _mapping_check_admin(
        request, "mapping_checks_overrides", "artist_overrides", "mapping/artist_overrides.json", "artist_overrides.js")


@router.get("/mapping-checks/known-artists", response_class=HTMLResponse)
def mapping_checks_known_page(request: Request) -> HTMLResponse:
    """Manuelle Verwaltung von known_artists.yaml (unter Mapping Checks)."""
    return _mapping_check_admin(
        request, "mapping_checks_known", "known_artists", "mapping/known_artists.yaml", "known_artists.js")


@router.get("/mapping-checks/case-preserve", response_class=HTMLResponse)
def mapping_checks_case_page(request: Request) -> HTMLResponse:
    """Manuelle Verwaltung von case_preserve.yaml (unter Mapping Checks)."""
    return _mapping_check_admin(
        request, "mapping_checks_case", "case_preserve", "mapping/case_preserve.yaml", "case_preserve.js")


@router.get("/auto-learn")
def auto_learn_index(request: Request) -> RedirectResponse:
    """Einstieg in Auto Learn: Learn Genre ist die Startseite (subpath-fähig)."""
    return RedirectResponse(
        url=request.scope.get("root_path", "") + "/auto-learn/learn-genre", status_code=307
    )


@router.get("/auto-learn/learn-genre", response_class=HTMLResponse)
def auto_learn_genre_page(request: Request) -> HTMLResponse:
    return _render(request, "auto_learn.html", "auto_learn_genre")


@router.get("/auto-learn/featured-artists", response_class=HTMLResponse)
def auto_learn_featured_page(request: Request) -> HTMLResponse:
    return _render(request, "auto_learn.html", "auto_learn_featured")


@router.get("/auto-learn/artist-aliases", response_class=HTMLResponse)
def auto_learn_aliases_page(request: Request) -> HTMLResponse:
    return _render(request, "auto_learn.html", "auto_learn_aliases")


@router.get("/auto-learn/discogs-artists", response_class=HTMLResponse)
def auto_learn_discogs_page(request: Request) -> HTMLResponse:
    return _render(request, "auto_learn.html", "auto_learn_discogs")


@router.get("/artist-genres", response_class=HTMLResponse)
def artist_genres_page(request: Request) -> HTMLResponse:
    """Eigenständige Verwaltung der manuellen Artist-Genre-Zuordnungen."""
    return _render(request, "artist_genres.html", "artist_genres")


@router.get("/navidrome", response_class=HTMLResponse)
def navidrome_page(request: Request) -> HTMLResponse:
    return _render(request, "navidrome.html", "navidrome")


@router.get("/logs", response_class=HTMLResponse)
def logs_page(request: Request) -> HTMLResponse:
    return _render(request, "logs.html", "logs")


@router.get("/logger", response_class=HTMLResponse)
def logger_page(request: Request) -> HTMLResponse:
    """Logger-Verwaltung (CC-LOGGER-L6) — Runtime-Status, persistierte
    Konfiguration, Desired-vs-Actual-Vergleich und kontrollierter
    Bot-Neustart. Reine UI auf bestehenden L4/L5-Endpunkten, keine neuen
    APIs, keine Backend-Änderung."""
    return _render(request, "logger.html", "logger")


@router.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request) -> HTMLResponse:
    return _render(request, "admin.html", "admin")
