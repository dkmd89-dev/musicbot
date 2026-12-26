# -*- coding: utf-8 -*-
"""Neustart-Banner der Genre-Analyse: Zustand nur aus dem Backend, Erfolg erst nach Rückmeldung des Bots."""
from __future__ import annotations

import httpx
import pytest

from config import Config
from control_center.app import create_app
from tests.test_control_center_genre_analysis_ui import _row
from tests.test_control_center_mapping_list_pages import _run, ok, pytestmark  # noqa: F401

_LIST = "GET /api/v1/admin/genre-analysis"
_STATUS = "GET /api/v1/admin/mappings/status"
_RESTART = "POST /api/v1/admin/system/restart"
_ALIASES = "/api/v1/admin/mappings/genre-aliases"
_REQUESTED = ok({"message": "Neustart wird in Kürze ausgeführt."})
# Wartezeiten überspringen und den Ablauf bis zum Ende durchlaufen lassen.
_CLICK = """
global.setTimeout = (f) => setImmediate(f);
const banner = els["mapping-restart-banner"];
const press = async (name) => { banner.fire("click", target({ [name]: "" })); for (let i = 0; i < 400; i += 1) await tick(); };
await press("restartBot");
"""


def _status(state="pending_restart", *, running=True, started="alt"):
    names = {"genre-aliases": state, "genre-hierarchy": "applied" if state == "pending_restart" else state}
    return ok({"snapshot_status": "available", "bot_running": running, "bot_started_at": started, "statuses": [
        {"mapping_id": k, "filename": f"{k}.yaml", "state": v, "message": f"Meldung <{v}>"} for k, v in names.items()]})


def _banner(status, steps="", restart=_REQUESTED, **extra):
    responses = {_LIST: ok({"available": True, "message": "", "rows": [_row()]}), _STATUS: status, _RESTART: restart,
                 **extra.pop("responses", {})}
    out = _run(["mapping_restart_banner.js", "genre_solutions.js", "genre_analysis.js"], "mapping-checks-content", responses,
               steps + '\npart("notice").innerHTML = els["mapping-restart-banner"].innerHTML;', tab="genres", **extra)
    return out["notice"], out


def _posts(out):
    return [c["call"] for c in out["calls"] if c["call"] == _RESTART]


def test_pending_mappings_are_named_and_offer_a_restart():
    html, _ = _banner(_status())
    assert "Neustart nötig" in html and "Genre-Aliase." in html and "data-restart-bot" in html
    assert "Genre-Hierarchie" not in html


def test_nothing_is_shown_when_everything_is_applied():
    assert _banner(_status("applied"))[0] == ""


def test_unknown_state_is_said_without_offering_a_restart():
    html, _ = _banner(_status("unknown"))
    assert "Meldung &lt;unknown&gt;" in html and "data-restart-bot" not in html


def test_stopped_bot_gets_no_restart_button():
    html, _ = _banner(_status(running=False))
    assert "Der Bot läuft nicht" in html and "data-restart-bot" not in html


def test_status_error_does_not_disturb_the_list():
    html, out = _banner({"status": 500, "body": {"error": {"message": "x"}}})
    assert "nicht abrufbar" in html and "Indie Poprock" in out["body"]


def test_restart_needs_confirmation():
    html, out = _banner(_status(), _CLICK, confirm=False)
    assert out["confirms"] and not _posts(out) and "Neustart nötig" in html


def test_success_is_reported_only_after_the_bot_reports_a_new_start():
    html, out = _banner([_status(), _status(), _status("applied", started="neu")], _CLICK)
    assert len(_posts(out)) == 1 and html == ""
    assert "Bot neu gestartet" in str(out["toasts"])
    assert sum(c["call"] == _STATUS for c in out["calls"]) == 3


def test_missing_confirmation_is_not_a_success():
    html, out = _banner(_status(), _CLICK)
    assert "Neustart nicht bestätigt" in html and "data-restart-check" in html
    assert "Bot neu gestartet" not in str(out["toasts"])


def test_changes_saved_during_the_restart_stay_pending():
    html, out = _banner([_status(), _status(started="neu")], _CLICK)
    assert "Neustart nötig" in html and "Bot neu gestartet" not in str(out["toasts"])


def test_rejected_restart_keeps_the_banner():
    html, out = _banner(_status(), _CLICK, restart={"status": 403, "body": {"error": {"message": "nein"}}})
    assert "Neustart nötig" in html and "Neustart fehlgeschlagen" in str(out["toasts"])


def test_applying_a_recommendation_updates_the_banner():
    steps = 'await act("solve:alias", "Indie Poprock"); for (let i = 0; i < 40; i += 1) await tick();'
    html, _ = _banner([_status("applied"), _status()], steps, responses={
        f"POST {_ALIASES}/preview": ok({"warnings": [], "comment_warning": "", "etag": "e"}),
        f"PUT {_ALIASES}": ok({"message": "ok"})})
    assert "Neustart nötig" in html


@pytest.mark.asyncio
async def test_genre_analysis_page_loads_the_banner_before_its_script(monkeypatch):
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: True))
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        page = (await client.get("/mapping-checks?tab=genres")).text
        assert 'id="mapping-restart-banner"' in page
        # Der Banner stellt refresh() bereit, bevor die Seite ihn aufrufen kann.
        assert page.index("mapping_restart_banner.js") < page.index("genre_analysis.js")
        assert "mapping-restart-banner" not in (await client.get("/mapping-checks?tab=consistency")).text


def _outside(files):
    status = ok({"bot_running": True, "bot_started_at": "alt", "statuses": [
        {"mapping_id": "known-artists", "filename": "known_artists.yaml", "state": "changed_outside", "message": "m"}]})
    return _banner(status, files=files)[0]


def test_bot_learned_changes_are_only_noted_on_the_page_that_owns_the_file():
    html = _outside("known-artists,case-preserve")
    assert "Known Artists" in html and "Auto Learn" in html and "data-restart-bot" not in html
    assert _outside("artist-genre") == ""
    assert _outside("") == ""   # Genre-Analyse (ohne Dateiliste) bleibt unverändert


def test_only_writing_requests_announce_a_change():
    steps = """
    const seen = [];
    global.document.dispatchEvent = (event) => { seen.push(event.type); };
    """ + _CLICK + """
    els["mapping-restart-banner"].innerHTML = seen.join(",");
    """
    html, out = _banner([_status(), _status("applied", started="neu")], steps)
    assert len([c for c in out["calls"] if c["call"] == _STATUS]) >= 2   # Lesen meldet nichts
    assert html == "cc:written"


def test_banner_reloads_when_a_change_is_announced():
    steps = """
    for (const listener of docListeners["cc:written"]) listener({});
    for (let i = 0; i < 20; i += 1) await tick();
    """
    html, out = _banner([_status("applied"), _status()], steps)
    assert "Neustart nötig" in html


@pytest.mark.asyncio
async def test_writing_pages_carry_the_banner(monkeypatch):
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", True)
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        for url, files in (
            ("/artist-genres", "artist-genre"),
            ("/artist-identity/known-artists", "artist-overrides,known-artists,case-preserve"),
            ("/auto-learn/learn-genre", "learn-genre,artist-aliases"),
            ("/library/Beispiel", "artist-genre"),
        ):
            page = (await client.get(url)).text
            assert f'id="mapping-restart-banner" data-files="{files}"' in page, url
            assert "mapping_restart_banner.js" in page, url
