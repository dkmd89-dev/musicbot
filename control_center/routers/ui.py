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
    return _render(request, "library_artist_detail.html", "library")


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


_CHECK_TABS = ("yaml", "json", "consistency", "genres")


@router.get("/mapping-checks", response_class=HTMLResponse)
def mapping_checks_page(request: Request, tab: str = "yaml") -> HTMLResponse:
    """Read-only Oberfläche für YAML-, JSON- und Mapping-Konsistenzprüfungen."""
    return _render(
        request, "mapping_checks.html", "mapping_checks",
        check_tab=tab if tab in _CHECK_TABS else _CHECK_TABS[0],
    )


def _redirect(request: Request, path: str) -> RedirectResponse:
    """Interne Weiterleitung, subpath-fähig; Parameter bleiben erhalten."""
    query = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(url=f"{request.scope.get('root_path', '')}{path}{query}", status_code=307)


# Reiter der Artist-Identität: Pfad -> (page_id, Name, Datei, Skript, Beschreibung)
_ARTIST_IDENTITY = {
    "artist-overrides": (
        "artist_identity_overrides", "Artist Overrides", "mapping/artist_overrides.json", "artist_overrides.js",
        "Führt abweichende Rohnamen zu einem Artist zusammen, mit höchster Priorität.",
    ),
    "known-artists": (
        "artist_identity_known", "Known Artists", "mapping/known_artists.yaml", "known_artists.js",
        "Bestätigte Artist-Namen in ihrer Originalschreibweise.",
    ),
    "case-preserve": (
        "artist_identity_case", "Case Preserve", "mapping/case_preserve.yaml", "case_preserve.js",
        "Legt die Groß- und Kleinschreibung fest, wenn kein Override greift.",
    ),
}


def _artist_identity(request: Request, tab: str) -> HTMLResponse:
    page_id, label, filename, script, text = _ARTIST_IDENTITY[tab]
    return _render(
        request, "artist_identity.html", page_id,
        page_label=label, page_file=filename, page_script=script, page_text=text,
    )


@router.get("/artist-identity")
def artist_identity_index(request: Request) -> RedirectResponse:
    return _redirect(request, "/artist-identity/artist-overrides")


@router.get("/artist-identity/artist-overrides", response_class=HTMLResponse)
def artist_overrides_page(request: Request) -> HTMLResponse:
    return _artist_identity(request, "artist-overrides")


@router.get("/artist-identity/known-artists", response_class=HTMLResponse)
def known_artists_page(request: Request) -> HTMLResponse:
    return _artist_identity(request, "known-artists")


@router.get("/artist-identity/case-preserve", response_class=HTMLResponse)
def case_preserve_page(request: Request) -> HTMLResponse:
    return _artist_identity(request, "case-preserve")


# Frühere Adressen (Unterseiten von Mapping Checks) bleiben als Weiterleitung gültig.
@router.get("/mapping-checks/artist-overrides")
def old_artist_overrides_page(request: Request) -> RedirectResponse:
    return _redirect(request, "/artist-identity/artist-overrides")


@router.get("/mapping-checks/known-artists")
def old_known_artists_page(request: Request) -> RedirectResponse:
    return _redirect(request, "/artist-identity/known-artists")


@router.get("/mapping-checks/case-preserve")
def old_case_preserve_page(request: Request) -> RedirectResponse:
    return _redirect(request, "/artist-identity/case-preserve")


@router.get("/auto-learn")
def auto_learn_index(request: Request) -> RedirectResponse:
    """Einstieg in Auto Learn: Learn Genre ist die Startseite (subpath-fähig)."""
    return _redirect(request, "/auto-learn/learn-genre")


def _auto_learn(request: Request, page_id: str, label: str, script: str, text: str) -> HTMLResponse:
    return _render(request, "auto_learn.html", page_id, page_label=label, page_script=script, page_text=text)


@router.get("/auto-learn/overview", response_class=HTMLResponse)
def auto_learn_overview_page(request: Request) -> HTMLResponse:
    return _auto_learn(request, "auto_learn_overview", "Übersicht", "auto_learn_overview.js",
                       "Alle gelernten Genres mit Lernstufe. Bearbeiten und Löschen in den Artist-Details.")


@router.get("/auto-learn/learn-genre", response_class=HTMLResponse)
def auto_learn_genre_page(request: Request) -> HTMLResponse:
    return _auto_learn(request, "auto_learn_genre", "Learn Genre", "auto_learn_genre.js",
                       "Automatisch beobachtete Genres je Artist prüfen, korrigieren und übernehmen.")


@router.get("/auto-learn/featured-artists", response_class=HTMLResponse)
def auto_learn_featured_page(request: Request) -> HTMLResponse:
    return _auto_learn(request, "auto_learn_featured", "Featured Artists", "auto_learn_featured.js",
                       "Beobachtete Gast-Artists. Sie haben keine Wirkung auf Artist- oder Genre-Zuordnung.")


@router.get("/auto-learn/artist-aliases", response_class=HTMLResponse)
def auto_learn_aliases_page(request: Request) -> HTMLResponse:
    return _auto_learn(request, "auto_learn_aliases", "Artist Aliases", "auto_learn_aliases.js",
                       "Erlernte Schreibvarianten und ihr kanonischer Artist.")


@router.get("/auto-learn/discogs-artists", response_class=HTMLResponse)
def auto_learn_discogs_page(request: Request) -> HTMLResponse:
    return _auto_learn(request, "auto_learn_discogs", "Discogs Artist", "auto_learn_discogs.js",
                       "Zuordnung von Artists zu Discogs-IDs mit den dort gefundenen Genres.")


@router.get("/artist-genres", response_class=HTMLResponse)
def artist_genres_page(request: Request) -> HTMLResponse:
    """Manuelle Artist-Genre-Zuordnungen (Reiter der Genre-Verwaltung)."""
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
