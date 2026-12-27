# tests/test_control_center_discover_page.py
# -*- coding: utf-8 -*-
"""
/discover: ein Eintrag, drei Reiter (Empfehlungen, Smart Playlists, Artist
Intelligence). Alte Adressen leiten mit ihren Parametern weiter, die Pflege
bleibt in Library und Maintenance.

Die echten Skripte aus static/pages/ laufen mit static/common.js in node.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

CC_DIR = Path(__file__).resolve().parent.parent / "control_center"
PAGES = CC_DIR / "static" / "pages"
SCRIPTS = [CC_DIR / "static" / "common.js"] + [
    PAGES / f"{name}.js"
    for name in ("statistics_widgets", "navidrome_player", "discover_player", "discover_search", "discover_selection", "discover_moods", "discover_releases", "discovery_state", "discovery", "smart_playlists", "artist_intelligence", "discover")
]
_API = "/api/v1/music-intelligence"
_PREFIX = {"X-Forwarded-Prefix": "/controlcenter"}
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node nicht verfuegbar")


@pytest_asyncio.fixture
async def client():
    from control_center.app import create_app

    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


# --- Routing und Seitengerüst ----------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("old, new", [
    ("/discovery", "/discover?tab=recommendations"),
    ("/smart-playlists", "/discover?tab=smart-playlists"),
    ("/smart-playlists?similar_to=Lugatti%20%26%209ine", "/discover?tab=smart-playlists&similar_to=Lugatti+%26+9ine"),
    ("/smart-playlists?artist=B%C3%B6hse&tab=falsch", "/discover?tab=smart-playlists&artist=B%C3%B6hse"),
])
async def test_old_routes_redirect_and_keep_parameters(client, old, new):
    res = await client.get(old)
    assert (res.status_code, res.headers["location"]) == (307, new)
    res = await client.get(old, headers=_PREFIX)
    assert res.headers["location"] == "/controlcenter" + new


@pytest.mark.asyncio
async def test_one_sidebar_entry_and_three_tabs(client):
    html = (await client.get("/discover")).text
    sidebar = html[html.index('id="sidebar"'):html.index("</aside>")]
    assert re.search(r'href="/discover"\s+class="nav-link active"', sidebar)
    assert 'href="/bpm-analyzer"' in sidebar
    assert "/discovery" not in sidebar and "/smart-playlists" not in sidebar
    for tab in ("recommendations", "smart-playlists", "artist-intelligence"):
        assert f'href="/discover?tab={tab}" data-discover-tab="{tab}"' in html
        assert f'id="discover-{tab}" hidden' in html
    ids = re.findall(r'\bid="([^"]+)"', html[html.index('id="discover-tabs"'):])
    assert len(ids) == len(set(ids)), "doppelte Element-IDs"


@pytest.mark.asyncio
async def test_all_playlist_rules_are_still_offered(client):
    """Jedes Regelfeld der API hat ein Bedienelement."""
    from control_center.schemas.music_intelligence import PlaylistRulesRequest

    html = (await client.get("/discover")).text
    js = (PAGES / "smart_playlists.js").read_text(encoding="utf-8")
    special = {"sort": "sp-sort", "favorites_only": "sp-favorites", "album": "sp-album", "similar_to": "sp-similar"}
    for field in PlaylistRulesRequest.model_fields:
        element = special.get(field) or re.search(rf'\b{field}: "(sp-[a-z-]+)"', js).group(1)
        assert f'id="{element}"' in html and f'"{element}"' in js, field


@pytest.mark.asyncio
async def test_library_links_to_the_analysis_and_keeps_its_editor(client):
    html = (await client.get("/library/Lugatti%20%26%209ine")).text
    assert 'id="artist-discover-link" href="/discover?tab=artist-intelligence"' in html
    assert 'id="md-editor"' in html and "library_artist_overview.js" in html


@needs_node
def test_library_link_carries_the_artist_from_the_path():
    """Der Server rendert die Seite für jeden Künstler gleich, der Name kommt im Browser dazu."""
    js = (PAGES / "library_artist.js").read_text(encoding="utf-8")
    parts = [re.search(rf"^function {name}\(.*?^}}", js, re.M | re.S).group(0)
             for name in ("currentArtistFromPath", "_initDiscoverLink")]
    code = """const link = {}; const window = { location: { pathname: "/cc/library/Lugatti%20%26%209ine" } };
      const document = { getElementById: () => link }; const apiUrl = (p) => "/cc" + p;""" + "\n".join(parts)
    out = subprocess.run(["node", "-e", code + "_initDiscoverLink(); console.log(link.href);"],
                         capture_output=True, text=True, timeout=30, check=True)
    assert out.stdout.strip() == "/cc/discover?tab=artist-intelligence&artist=Lugatti%20%26%209ine"


def test_discover_is_read_only_for_mappings_and_metadata():
    for name in ("discover", "discovery", "discover_search", "discover_moods", "artist_intelligence"):
        js = (PAGES / f"{name}.js").read_text(encoding="utf-8")
        assert not re.search(r'"(POST|PUT|PATCH|DELETE)"', js), name
    writes = re.findall(r'ccApi\("(?:POST|PUT|PATCH|DELETE)", ([`"][^,)]+)',
                        (PAGES / "smart_playlists.js").read_text(encoding="utf-8"))
    assert len(writes) == 5
    # Die Auswahl schreibt nie selbst, sie geht durch Vorschau und Rückfrage von Smart Playlists.
    assert "ccApi" not in (PAGES / "discover_selection.js").read_text(encoding="utf-8")
    state = (PAGES / "discovery_state.js").read_text(encoding="utf-8")
    assert sorted(re.findall(r'ccApi\("(POST|PUT|PATCH|DELETE)", ([^,)]+)', state)) == [
        ("POST", "`${_DX_API}/events`"), ("PUT", "`${_DX_API}/state`")]
    assert all("music-intelligence/playlists/" in w or w.startswith("`${_SP_API}/") for w in writes), writes


# --- Skripte im node-Harness -------------------------------------------------------

_HARNESS = r"""
const fs = require("fs");
const [paths, scenario] = process.argv.slice(1).map((a) => JSON.parse(a));
const els = {};
const mkEl = (id) => {
  const listeners = {};
  let value = "";  // wie im Browser: Feldwerte sind immer Text
  return { get value() { return value; }, set value(v) { value = String(v); },
    id, hidden: false, disabled: false, checked: false, textContent: "", innerHTML: "", dataset: {},
    className: "", style: {}, classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
    setAttribute() {}, removeAttribute() {}, querySelector: () => mkEl("inner"), querySelectorAll: () => [],
    addEventListener: (t, f) => { (listeners[t] = listeners[t] || []).push(f); }, reset() {}, appendChild() {}, remove() {}, focus() {}, click() {}, scrollIntoView() {} };
};
const windowEvents = {};
global.window = { location: { pathname: "/cc/discover", search: scenario.search || "", origin: "http://x" },
  addEventListener: (t, f) => { windowEvents[t] = f; }, scrollTo() {},
  history: { pushState: (s, t, url) => { pushed.push(url); window.location.search = url.slice(url.indexOf("?")); } } };
const pushed = [];
global.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
global.document = { querySelector: (s) => (s.includes("cc-base") ? { content: "/cc" } : null), querySelectorAll: () => [],
  getElementById: (id) => (els[id] = els[id] || mkEl(id)), createElement: () => mkEl("neu"), addEventListener() {},
  documentElement: { getAttribute: () => "dark", setAttribute() {} }, body: mkEl("body") };
const calls = [];
global.fetch = async (url, options) => {
  calls.push([(options && options.method) || "GET", url, options && options.body ? JSON.parse(options.body) : null]);
  const path = url.split("?")[0].replace("/cc", "");
  const r = path.endsWith("/whoami") ? { body: { user_id: 1, access_level: "USER" } }
    : scenario.responses[path] || { status: 404, body: { error: { message: "fehlt" } } };
  const status = r.status || 200;
  return { status, ok: status < 300, text: async () => JSON.stringify(r.body), json: async () => r.body };
};
const tick = () => new Promise((r) => setTimeout(r, 15));
const src = paths.map((p) => fs.readFileSync(p, "utf-8")).join("\n");
(async () => {
  const run = new Function("tick", src + "\nreturn (async () => { await tick();" + (scenario.then || "") + "})();");
  const probe = await run(tick);
  const html = Object.fromEntries(Object.entries(els).map(([id, e]) => [id, e.innerHTML || e.textContent || e.value]));
  const hidden = Object.fromEntries(Object.entries(els).map(([id, e]) => [id, e.hidden]));
  process.stdout.write(JSON.stringify({ calls, pushed, html, hidden, probe }), () => process.exit(0));
})();
"""


def _entry(name, **extra):
    return {"name": name, "score": 0.951, "reasons": ["Gemeinsame Genres: Rap"], "own_tracks": 4, "appearances": 5,
            "plays": 7, "genres": ["Rap", "Pop"], "genre_source": "mapping", "bpm": 120, "sample_tracks": [], **extra}


def _track(track_id, **extra):
    return {"id": track_id, "title": "<b>T</b>", "artist": "A & B", "year": 2020, "bpm": 120, "genres": ["Rap"], "plays": 0,
            "reasons": ["A & B: 42 Plays in den letzten 30 Tagen", "Noch nie abgespielt"], **extra}


def _responses(**override):
    profile = {"name": "A", "description": "Text", "genres": ["Rap"], "genre_source": "mapping", "own_tracks": 4,
               "genre_distribution": [{"name": "Rap", "count": 4}, {"name": "Pop", "count": 1}], "appearances": 5,
               "albums": 2, "plays": 1234, "median_bpm": 120, "bpm_distribution": [{"name": "80–99", "count": 1}, {"name": "120–139", "count": 3}],
               "years": [{"name": "2020", "count": 1}, {"name": "2023", "count": 3}],
               "collaborators": [{"name": "Gast", "count": 2}], "similar": [_entry("B")],
               "discogs": {"genres": [{"name": "Rock", "count": 3}], "styles": [], "release_count": 4}}
    data = {
        f"{_API}/discovery": {
            "history_available": True, "period": {"days": 30, "start": "2026-11-26", "end": "2026-12-26", "plays": 1234},
            "for_you": [_track("f0", plays=3, reasons=["A: 42 Plays in den letzten 30 Tagen", "3-mal gehört, zuletzt am 1.2.2026"])],
            "unheard": [_track(f"u{i}") for i in range(8)], "unheard_total": 477, "favorites": [_entry("A")], "artists": ["A", "B"],
            "new_artists": [_entry("<b>Gast</b>", own_tracks=0), *[_entry(f"N{i}") for i in range(6)]],
            "rediscover": [_entry("Nah", unheard_tracks=3, reasons=["Passt zu A", "3 von 4 Tracks noch nicht gehört"])],
            "long_unplayed": [
                {"kind": "artist", "name": "Alt", "artist": "Alt", "cover_id": None, "bpm": None, "plays": 40, "last_played": "2026-11-09"},
                {"kind": "track", "name": "Lied", "artist": "Alt2", "cover_id": "s1", "bpm": 99, "plays": 9, "last_played": "2026-08-01"},
            ]},
        f"{_API}/similar-artists": {"artist": "A", "similar": [_entry("B", shared_genres=3)]},
        f"{_API}/artist-profile": profile,
        f"{_API}/artist-covers": {"artists": {}},
        f"{_API}/playlists/options": {"total_tracks": 2, "history_available": True, "genres": [{"name": "Rap", "count": 2}],
                                      "artists": [{"name": "A", "count": 2}], "presets": [
                                          {"id": "workout", "label": "Workout", "description": "Schnell", "rules": {"bpm_min": 125}}]},
        f"{_API}/playlists/preview": {"matched": 9, "duplicates_removed": 1, "duration": 0, "history_available": True, "tracks": [
            {"id": f"t{i}", "title": f"T{i}", "artist": artist, "album": "X", "bpm": bpm, "genres": [], "plays": i, "duration": 1800}
            for i, (artist, bpm) in enumerate([("A • B", 100), ("A", 130), ("C", None)])]},
        "/api/v1/navidrome/playlists": {"items": [{"id": "p1", "name": "<i>Mix</i>", "song_count": 3, "duration": 7200}], "has_next": False},
    }
    return {k: {"body": v} for k, v in data.items()} | override


def _run(search="", then="", **override):
    scenario = {"search": search, "then": then, "responses": _responses(**override)}
    out = subprocess.run(["node", "-e", _HARNESS, json.dumps([str(p) for p in SCRIPTS]), json.dumps(scenario)],
                         capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr[-1500:]
    return json.loads(out.stdout)


@needs_node
@pytest.mark.parametrize("search, visible", [
    ("", "recommendations"), ("?tab=recommendations", "recommendations"), ("?tab=constructor", "recommendations"),
    ("?tab=smart-playlists", "smart-playlists"), ("?tab=artist-intelligence", "artist-intelligence"),
])
def test_tab_comes_from_the_address(search, visible):
    out = _run(search)
    shown = [t for t in ("recommendations", "smart-playlists", "artist-intelligence") if not out["hidden"][f"discover-{t}"]]
    assert shown == [visible]
    # Nur der sichtbare Reiter lädt Daten.
    loads_playlists = any("/playlists/options" in url for _, url, _ in out["calls"])
    assert loads_playlists == (visible == "smart-playlists")


@needs_node
def test_recommendations_show_evidence_but_no_invented_match_value():
    html = _run()["html"]
    assert "&lt;b&gt;Gast&lt;/b&gt;" in html["dc-new"] and "<b>Gast" not in html["dc-new"]
    assert "5 Tracks · 7 Plays" in html["dc-new"] and ">3 ungehörte Tracks<" in html["dc-rediscover"]
    assert "3 von 4 Tracks noch nicht gehört" in html["dc-rediscover"]
    assert ">3 gemeinsame Genres<" in html["dc-similar"]
    # Nur Künstler, auch wenn der Server vergessene Einzeltitel mitliefert.
    assert "40 Plays · zuletzt <span" in html["dc-long"] and "Lied" not in html["dc-long"] and 'data-st-cover' not in html["dc-long"]
    assert "tab=artist-intelligence&amp;artist=B" in html["dc-similar"]
    for key in ("dc-new", "dc-rediscover", "dc-long", "dc-similar"):
        assert "Match" not in html[key] and "95" not in html[key] and "0.951" not in html[key]


@needs_node
def test_rows_are_compact_and_details_move_to_menu_and_panel():
    probe = """return { gast: _dxMenuItems("new|artist:<b>gast</b>"), n0: _dxMenuItems("new|artist:n0"), alt: _dxPanelHtml("long|artist:alt"),
      panel: _dxPanelHtml("taste|artist:nah"), empty: _dcFacts({ genres: [], bpm: null, plays: 0 }) };"""
    out = _run(then=probe)
    row, probe = out["html"]["dc-new"], out["probe"]
    assert "Alle 7 anzeigen" in row and probe["empty"] == ""
    # Sätze, Genres und das Wort "Künstler" gehören nicht auf die Karte.
    for area in ("dc-new", "dc-rediscover", "dc-similar", "dc-long"):
        for text in ("Gemeinsame Genres", "Passt zu", "Künstler", "Pop"):
            assert text not in out["html"][area], (area, text)
    assert row.count('aria-label="Entdecken: ') == 7 and "btn-primary" not in row
    # Gäste ohne eigene Tracks: Playlist aus ihren Tracks, sonst ähnliche.
    assert "tab=smart-playlists&amp;artist=%3Cb%3EGast" in probe["gast"] and "tab=smart-playlists&amp;similar_to=N0" in probe["n0"]
    for text in ("Für später", "Bereits entdeckt", "Nicht interessiert", "Weitere Informationen"):
        assert text in probe["n0"], text
    assert "3 von 4 Tracks noch nicht gehört" in probe["panel"] and "Genres laut Artist-Mapping" in probe["panel"]
    assert "40-mal gehört, zuletzt am 9.11.2026" in probe["alt"] and "Genres" not in probe["alt"]
    # Gastauftritte zählen bei den Plays mit; sonst widerspräche das den ungehörten eigenen Tracks.
    assert "Plays, auch als Gast" in probe["panel"]


@needs_node
def test_cards_never_guess_a_missing_number():
    """Fehlt eine Zahl vom Server, wird sie weder erfunden noch aus den Sätzen gelesen."""
    flow = """const plain = (html) => html.replace(/<svg.*?<\\/svg>/g, "").replace(/<[^>]+>/g, " ").replace(/\\s+/g, " ").trim();
      const a = { name: "X", own_tracks: 4, appearances: 1, plays: 1, genres: [], bpm: null, reasons: ["Gemeinsame Genres: A, B"] };
      const t = { id: "t", title: "T", artist: "X", plays: 0, genres: [], reasons: ["3 Genres, die du gerade hörst: A"] };
      return [_dcSimilarCard(a), _dcSimilarCard({ ...a, shared_genres: 0, bpm: 90 }), _dcSimilarCard({ ...a, shared_genres: 1 }),
        _dcTasteCard(a), _dcTasteCard({ ...a, unheard_tracks: 4 }), _dcNewCard(a), _dcTrack(t), _dcTrack({ ...t, matching_genres: 2 })].map((html) => plain(html).replace(/^X X /, "X "));"""
    assert _run(then=flow)["probe"] == ["X 1 Play", "X 90 BPM · 1 Play", "X 1 gemeinsames Genre", "X 1 Play", "X 4 ungehörte Tracks",
                                        "X 1 Track · 1 Play", "T X", "T X"]


@needs_node
@pytest.mark.parametrize("unheard, own, shown", [
    (3, 7, "3 ungehörte Tracks"), (7, 7, "7 ungehörte Tracks"), (1, 1, "1 ungehörter Track"),
    # Unmöglich, leer oder unbekannt: keine Zahl, auch keine gekappte.
    (18, 16, "90 BPM"), (0, 7, "90 BPM"), (0, 0, "90 BPM"), (None, 7, "90 BPM"), ("3", 7, "90 BPM"),
])
def test_unheard_count_is_shown_only_when_it_can_be_true(unheard, own, shown):
    entry = _entry("X", unheard_tracks=unheard, own_tracks=own, bpm=90, plays=0)
    html = _run(then=f"return _dcTasteCard({json.dumps(entry)});")["probe"]
    text = re.search(r'<div class="text-secondary small"[^>]*>([^<]*)</div>', html).group(1)
    assert text == shown and " neu" not in html


@needs_node
def test_artists_without_a_photo_get_their_initial():
    flow = """return ["Robbensohn", "102 Boyz", "$oho Bani", "élan", "<b>", "!!!", ""].map((n) => _dsArtistImg(n).replace(/<[^>]+>/g, ""))
      .concat(_dsArtistImg("A"), _dsArtistTile("A", "avatar-xl"), _stArtistImg("A"));"""
    *letters, circle, tile, statistics = _run(then=flow)["probe"]
    assert letters == ["R", "1", "O", "É", "B", "?", "?"]
    assert 'data-st-real="1"' in circle and "rounded-circle" in circle and 'data-st-real="1"' in tile
    assert "data-st-real" not in statistics  # andere Seiten bleiben, wie sie sind


@needs_node
def test_same_artist_keeps_the_reasons_of_each_area_but_shares_the_status():
    flow = """_dxRegister("a", { type: "artist", id: "Nina", name: "Nina", reasons: ["Grund A"] });
      _dxRegister("b", { type: "artist", id: "Nina", name: "Nina", reasons: ["Grund B"] });
      _dxStates["artist:nina"] = { status: "later", updated_at: "2026-12-26T10:00:00" };
      return ["a", "b"].map((area) => _dxPanelHtml(`${area}|artist:nina`));"""
    first, second = _run(then=flow)["probe"]
    assert "Grund A" in first and "Grund B" not in first and "Grund B" in second
    assert "Vorgemerkt" in first and "Vorgemerkt" in second


@needs_node
def test_banner_shows_the_daily_suggestion_or_nothing():
    assert _run()["hidden"]["dc-hero"] is True
    data = _responses()[f"{_API}/discovery"]["body"]
    out = _run(**{f"{_API}/discovery": {"body": {**data, "daily": _track("d1", matching_genres=2), "states": {
        "track:d1": {"status": "later", "updated_at": "2026-12-26T10:00:00"}}}}})
    html = out["html"]["dc-hero"]
    assert out["hidden"]["dc-hero"] is False and "&lt;b&gt;T&lt;/b&gt;" in html and "<b>T" not in html
    assert 'data-dp-play="hero|track:d1"' in html and ">Abspielen</span>" in html and html.count("btn-primary") == 1
    assert "Vorgemerkt" in html and "2 gemeinsame Genres" in html and "Warum?" in html
    assert "42 Plays in den letzten 30 Tagen" not in html  # steht im Detailpanel


@needs_node
def test_banner_placeholder_disappears_when_loading_fails():
    out = _run(**{f"{_API}/discovery": {"status": 502, "body": {"error": {"message": "aus"}}}})
    assert out["hidden"]["dc-hero"] is True and out["html"]["dc-hero"] == ""


@needs_node
def test_discovered_is_a_status_in_the_panel_and_an_action_in_the_menu():
    flow = """const ref = "taste|artist:nah", seen = [];
      for (const status of [null, "discovered", "later"]) {
        if (status) _dxStates["artist:nah"] = { status, updated_at: "2026-12-26T10:00:00" };
        seen.push([_dxPanelHtml(ref), _dxPanelActions(ref), _dxMenuItems(ref)]);
      }
      return seen;"""
    none, discovered, later = _run(then=flow)["probe"]
    for panel, actions, menu in (none, discovered, later):
        assert re.findall(r'data-dx-set="([^"]*)"', actions) in (["later", "not_interested"], ["", "not_interested"])
        assert "entdeckt" not in actions and "ntdeckt" in menu
        assert actions.count("btn-primary") == 1
    assert "Bereits entdeckt" not in none[0] and "data-dx-status" not in none[0]
    # Neutral wie ein Hinweis, nicht in der Farbe einer aktiven Auswahl.
    assert '<span class="badge bg-secondary-lt cc-dx-neutral">' in discovered[0]
    assert "Bereits entdeckt</span>" in discovered[0] and "<button" not in discovered[0] and "<a " not in discovered[0]
    assert "Nicht mehr als entdeckt führen" in discovered[2]
    assert "Vorgemerkt</span>" in later[0]


@needs_node
def test_status_is_sent_shown_and_reloads_only_after_a_refusal():
    flow = """const toasts = []; ccToast = (kind, title, text, action) => toasts.push([kind, title, !!action]);
      const count = () => calls().length; const ref = "tracks|track:u0";
      _dcLoad = async () => { toasts.push("neu"); }; _dcLoadSimilar = async () => {};
      await _dxSet(ref, "later"); const badge = _dxBadgeHtml(ref); await _dxSet(ref, "not_interested"); return [toasts, badge];"""
    answers = {f"{_API}/discovery/state": {"body": {"success": True, "keys": ["track:u0", "track:u0b"],
                                                    "state": {"status": "later", "updated_at": "2026-12-26T10:00:00"}}}}
    out = _run(then=flow.replace("const count = () => calls().length; ", ""), **answers)
    toasts, badge = out["probe"]
    assert toasts == [["ok", "Vorgemerkt: <b>T</b>", True], ["ok", "Nicht interessiert: <b>T</b>", True], "neu"]
    assert "Vorgemerkt" in badge
    sent = [body for method, _, body in out["calls"] if method == "PUT"]
    assert sent == [{"content_type": "track", "content_id": "u0", "status": s} for s in ("later", "not_interested")]


@needs_node
def test_failed_status_change_is_reported_and_changes_nothing():
    flow = """const seen = []; ccToast = (kind, title) => seen.push([kind, title]);
      await _dxSet("tracks|track:u0", "later"); return [seen, _dxStatusOf("tracks|track:u0"), _dxBusy.size];"""
    answer = {"status": 500, "body": {"error": {"message": "voll"}}}
    assert _run(then=flow, **{f"{_API}/discovery/state": answer})["probe"] == [[["error", "Nicht gespeichert"]], None, 0]


@needs_node
def test_marks_are_grouped_escaped_and_name_missing_content():
    item = {"recommendation_id": "r", "content_type": "track", "content_id": "s1", "name": "<i>L</i>", "artist": "A", "status": "later",
            "updated_at": "2026-12-26T10:00:00"}
    marks = {"items": [item, {**item, "content_id": None, "name": "Weg", "status": "not_interested"}], "shown_total": 12, "state_available": True,
             "events": [{"event_type": "later", "name": "<i>L</i>", "content_type": "track", "timestamp": "2026-12-26T10:00:00"}]}
    html = _run(then=f"return _dxMarksHtml({json.dumps(marks)});")["probe"]
    assert "Vorgemerkt (1)" in html and "Nicht interessiert (1)" in html and "<i>" not in html
    assert "nicht mehr in der Library" in html and "12 Anzeigen festgehalten" in html and html.count('data-dx-set=""') == 1


@needs_node
def test_relative_dates():
    flow = """const day = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
      return [0, 1, 5, 21, 90].map((n) => _dxAgo(day(n)).replace(/<[^>]+>/g, ""));"""
    assert _run(then=flow)["probe"] == ["heute", "gestern", "vor 5 Tagen", "vor 3 Wochen", "vor 3 Monaten"]


@needs_node
def test_track_suggestions_show_cover_artist_and_reasons():
    out = _run(then='return _dxPanelHtml("tracks|track:f0");')
    html, panel = out["html"], out["probe"]
    assert 'data-st-cover="f0"' in html["dc-for-you"] and "Alle 8 anzeigen" in html["dc-unheard"]
    assert 'data-dp-play="tracks|track:f0"' in html["dc-for-you"] and 'aria-label="Abspielen: ' in html["dc-for-you"]
    # Die ausführlichen Gründe sind nicht verloren, sondern im Detailpanel.
    for text in ("42 Plays in den letzten 30 Tagen", "3-mal gehört, zuletzt am 1.2.2026"):
        assert text in panel and text not in html["dc-for-you"]
    assert "&lt;b&gt;T&lt;/b&gt;" in html["dc-unheard"] and "<b>T" not in html["dc-unheard"]
    assert "tab=artist-intelligence&amp;artist=A+%26+B" in html["dc-unheard"]
    assert html["dc-unheard-sub"] == "Passend ausgewählt aus 477 nie abgespielten Titeln"
    assert html["dc-period-note"] == "Grundlage: 1.234 Plays vom 26.11.2026 bis 26.12.2026"


@needs_node
@pytest.mark.parametrize("search, days", [("", 30), ("?tab=recommendations&days=7", 7), ("?tab=recommendations&days=90", 90),
                                          ("?tab=recommendations&days=12", 30), ("?tab=recommendations&days=x", 30)])
def test_period_comes_from_the_address(search, days):
    out = _run(search)
    requests = [url for _, url, _ in out["calls"] if "/discovery" in url]
    assert requests == [f"/cc{_API}/discovery?days={days}"]
    assert out["html"]["dc-long-sub"] == f"Früher oft gehört, seit {days} Tagen nicht"


@needs_node
def test_changing_the_period_reloads_data_but_keeps_the_chosen_artist():
    flow = """_dsGo("/cc/discover?tab=recommendations&days=7"); await tick(); _dsGo("/cc/discover?tab=recommendations&days=7"); await tick();
      _dsGo("/cc/discover?tab=artist-intelligence"); await tick();"""
    calls = [url for _, url, _ in _run(then=flow)["calls"]]
    assert [u for u in calls if "/discovery" in u] == [f"/cc{_API}/discovery?days={d}" for d in (30, 7)]
    assert len([u for u in calls if "/similar-artists" in u]) == 1


@needs_node
def test_late_answer_of_another_period_is_dropped():
    flow = """const slow = _dsDiscovery(90); _dsDiscoveryRequests[90] = new Promise((r) => setTimeout(async () => {
        const d = await slow; r({ ...d, unheard_total: 90 }); }, 30));
      _dsGo("/cc/discover?tab=recommendations&days=90"); _dsGo("/cc/discover?tab=recommendations&days=7");
      await new Promise((r) => setTimeout(r, 80)); return document.getElementById("dc-unheard-sub").textContent;"""
    assert "477" in _run(then=flow)["probe"]


@needs_node
def test_without_history_the_track_areas_explain_what_is_missing():
    empty = {"history_available": False, "period": {"days": 30, "start": None, "end": None, "plays": 0}, "for_you": [], "unheard": [],
             "unheard_total": 5, "favorites": [], "new_artists": [], "rediscover": [], "long_unplayed": [], "artists": []}
    flow = """const seen = {}; ccState.empty = (el, title, text) => { seen[el.id] = text; };
      _dsGo("/cc/discover?tab=recommendations&days=7"); await tick(); return [seen, document.getElementById("dc-period-note").textContent];"""
    seen, note = _run(then=flow, **{f"{_API}/discovery": {"body": empty}})["probe"]
    assert seen["dc-for-you"] == seen["dc-unheard"] == "Dafür braucht es deinen Hörverlauf." and note == ""


@pytest.mark.asyncio
async def test_sections_have_no_card_frames_and_explanations_are_buttons(client):
    html = (await client.get("/discover")).text
    part = html[html.index('id="discover-recommendations"'):html.index('id="dx-panel"')]
    assert not re.search(r'class="card\b', part) and part.count('class="cc-dc-section') == 8
    assert part.count("data-dc-info") == part.count('class="visually-hidden" id="dc-') == 10


_VIEWS = ("neu", "kuenstler", "stoebern", "ungehoert")
_PARTS = ("search", "hero", "tiles", "for-you", "ungehoert", "neu", "kuenstler", "stoebern")


@pytest.mark.asyncio
async def test_start_page_is_lean_and_every_section_has_a_view(client):
    html = (await client.get("/discover")).text
    part = html[html.index('id="discover-recommendations"'):html.index('id="dx-panel"')]
    tiles = part[part.index('id="dc-view-tiles"'):part.index("</nav>", part.index('id="dc-view-tiles"'))]
    assert re.findall(r'view=([a-z-]+)', tiles) == list(_VIEWS)
    starts = [part.index(f'id="dc-view-{name}"') for name in _PARTS]
    assert starts == sorted(starts)
    bodies = dict(zip(_PARTS, (part[a:b] for a, b in zip(starts, [*starts[1:], len(part)]))))
    cards = {name: re.findall(r'id="(dc-card-[a-z-]+)"', body) for name, body in bodies.items()}
    assert cards == {"search": [], "hero": [], "tiles": [], "for-you": ["dc-card-for-you"], "ungehoert": ["dc-card-unheard"],
                     "neu": ["dc-card-releases"], "kuenstler": ["dc-card-artists", "dc-card-long", "dc-card-similar"],
                     "stoebern": ["dc-card-genres", "dc-card-moods"]}


@needs_node
@pytest.mark.parametrize("view, shown", [
    ("", ["search", "hero", "tiles", "for-you"]), ("falsch", ["search", "hero", "tiles", "for-you"]),
    ("fuer-dich", ["for-you"]), ("ungehoert", ["ungehoert"]), ("neu", ["neu"]), ("kuenstler", ["kuenstler"]), ("stoebern", ["stoebern"]),
])
def test_the_view_comes_from_the_address(view, shown):
    out = _run(f"?view={view}&days=7" if view else "", **_moods(), **_releases(_release()))
    assert [name for name in _PARTS if not out["hidden"][f"dc-view-{name}"]] == shown
    start = shown[0] == "search"
    assert out["hidden"]["dc-back"] is start and out["hidden"]["dc-period"] is (start or view == "neu")
    # Neue Musik und Stimmungen werden erst beim Öffnen geholt.
    asked = [url.split("?")[0].rsplit("/", 1)[1] for _, url, _ in out["calls"]]
    assert ("new-releases" in asked) == (view == "neu") and ("moods" in asked) == (view == "stoebern")


@needs_node
def test_tiles_keep_the_period_and_a_view_loads_only_once():
    flow = """const links = () => ["dc-tile-neu", "dc-back", "dc-all"].map((id) => document.getElementById(id).href);
      const before = links(); _dsGo("/cc/discover?tab=recommendations&view=neu&days=7"); await tick();
      _dsGo("/cc/discover?tab=recommendations&days=7"); await tick(); _dsGo("/cc/discover?tab=recommendations&view=neu&days=7"); await tick();
      return [before, links(), calls.filter((c) => c[1].endsWith("/new-releases")).length];"""
    before, after, loads = _run(then=flow, **_releases(_release()))["probe"]
    assert before == ["/cc/discover?tab=recommendations&view=neu", "/cc/discover?tab=recommendations",
                      "/cc/discover?tab=recommendations&view=fuer-dich"]
    assert after == [f"{link}&days=7" if "?" in link else link for link in before] and loads == 1


@needs_node
def test_browsing_without_genres_and_audiomuse_says_why():
    flow = 'return document.getElementById("dc-browse-empty").hidden;'
    assert _run("?view=stoebern", then=flow, **_moods(available=False))["probe"] is False
    assert _run("?view=stoebern", then=flow, **_moods())["probe"] is True


def test_mobile_menu_scrolls_instead_of_wrapping():
    css = (CC_DIR / "static" / "common.css").read_text(encoding="utf-8")
    mobile = css[css.index("@media (max-width: 767.98px) {\n  #sidebar {"):css.index("#sidebar-toggle {\n    display: inline-flex")]
    assert "flex-wrap: nowrap" in mobile and "overflow-y: auto" in mobile and "visibility: hidden" in mobile


@needs_node
def test_artist_profile_shows_every_available_fact():
    out = _run("?tab=artist-intelligence&artist=A")
    html = out["html"]["ai-content"]
    assert out["hidden"]["ai-start"] is True
    for text in ("Text", "artist_genre.yaml (kanonisch)", "Eigene Tracks", "1.234", "5 Auftritte gesamt", "BPM im Mittel",
                 "Genre-Verteilung", "100 %", "25 %", "Rock (3)", "ändert das Mapping nicht", "Gast", "Ähnliche Künstler",
                 "Ähnliche Playlist", "Discovery", 'href="/cc/library/A"'):
        assert text in html, text
    assert 'id="ai-chart-bpm"' in html and 'id="ai-chart-years"' in html


@needs_node
def test_chart_points_keep_gaps_visible():
    out = _run(then='return [_aiPoints([{name:"2020",count:1},{name:"2023",count:3}], 1, String), _aiPoints([], 1, String)];')
    assert out["probe"][0] == [{"label": "2020", "value": 1}, {"label": "2021", "value": 0},
                               {"label": "2022", "value": 0}, {"label": "2023", "value": 3}]
    assert out["probe"][1] == []


@needs_node
def test_unknown_artist_is_an_empty_state_and_server_errors_offer_retry():
    missing = _run("?tab=artist-intelligence&artist=Z", **{f"{_API}/artist-profile": {"status": 404, "body": {}}},
                   then='let shown; ccState.empty = (el, title) => { shown = title; }; await _aiLoad("Z"); return shown;')
    assert missing["probe"] == "Künstler nicht gefunden"
    probe = """const seen = []; ccState.denied = () => seen.push("403"); ccState.error = (el, m, retry) => seen.push([m, !!retry]);
      const el = document.getElementById("x");
      for (const status of [401, 403, 422, 502, undefined]) _dsError(el, { status, message: "m" }, () => {});
      return seen;"""
    text = "Nicht erreichbar – m"
    assert _run(then=probe)["probe"] == ["403", [text, False], [text, True], [text, True]]


@needs_node
@pytest.mark.parametrize("search, rule, name", [
    ("?tab=smart-playlists&similar_to=A", {"similar_to": "A"}, "Ähnlich wie A"),
    ("?tab=smart-playlists&artist=A", {"artists": ["A"]}, "Mit A"),
    ("?tab=smart-playlists&artist=A&artist=Fremd&per_artist=4&name=Gruppe", {"artists": ["A"], "max_per_artist": 4}, "Gruppe"),
    ("?tab=smart-playlists&genre=Rap&max_plays=0", {"genres": ["Rap"], "max_plays": 0}, "Rap"),
    ("?tab=smart-playlists&genre=Rap&max_plays=1e9", {"genres": ["Rap"]}, "Rap"),
])
def test_deep_link_builds_the_preview(search, rule, name):
    out = _run(search)
    previews = [body for method, url, body in out["calls"] if url.endswith("/playlists/preview")]
    assert len(previews) == 1 and rule.items() <= previews[0].items()
    assert out["html"]["sp-name"] == name


@needs_node
def test_unknown_artist_in_a_deep_link_is_ignored():
    out = _run("?tab=smart-playlists&similar_to=Unbekannt")
    assert not [c for c in out["calls"] if c[1].endswith("/preview")]


@needs_node
def test_preview_numbers_match_the_listed_tracks():
    out = _run("?tab=smart-playlists&artist=A")
    html = out["html"]["sp-preview"]
    values = re.findall(r'<div class="subheader">([^<]+)</div><div class="fw-semibold">([^<]+)</div>', html)
    # "A • B" und "A" sind derselbe Haupt-Künstler; der Track ohne BPM zählt nicht mit.
    assert values == [("Tracks", "3"), ("Künstler", "2"), ("Ø BPM", "115"), ("Dauer", "1 h 30 min")]
    assert out["html"]["sp-summary"] == "3 von 9 Treffern · 1 Duplikate ausgelassen"
    assert 'data-st-cover="t0"' in html
    after = _run("?tab=smart-playlists&artist=A", then='_spState.tracks.pop(); _spRenderPreview();')["html"]["sp-preview"]
    assert ">1 h 0 min<" in after


@needs_node
def test_saved_playlists_are_listed_and_escaped():
    html = _run("?tab=smart-playlists")["html"]
    assert "&lt;i&gt;Mix&lt;/i&gt;" in html["sp-playlists"] and "<i>" not in html["sp-playlists"]
    assert "3 Tracks · 2 h 0 min" in html["sp-playlists"]
    assert 'href="/cc/navidrome#/playlist/p1"' in html["sp-playlists"] and 'data-st-cover="p1"' in html["sp-playlists"]
    assert 'value="append:p1"' in html["sp-target"] and 'value="replace:p1"' in html["sp-target"]


@needs_node
def test_delete_needs_confirmation():
    flow = """const p = _spState.playlists[0]; ccToast = () => {};
      ccConfirm = async () => false; await _spDelete(p); ccConfirm = async () => true; await _spDelete(p);"""
    calls = [c[:2] for c in _run("?tab=smart-playlists", then=flow)["calls"] if c[0] == "DELETE"]
    assert calls == [["DELETE", "/cc/api/v1/navidrome/playlists/p1"]]


@needs_node
def test_presets_hidden_filters_are_counted():
    flow = """const sets = [{}, { max_plays: 1 }, { album: "X", exclude_genres: ["Rap"], year_min: 2000 }];
      return sets.map((r) => { _spEl("sp-album").value = ""; ["max_plays", "year_min"].forEach((k) => { _spEl(_SP_NUMBERS[k]).value = ""; });
        _spApplyRules(r); return _spEl("sp-more-count").textContent; });"""
    assert _run("?tab=smart-playlists", then=flow)["probe"] == ["", "(1 aktiv)", "(3 aktiv)"]


@needs_node
def test_tab_remembers_its_last_address_and_reapplies_a_link_only_once():
    flow = """_dsGo("/cc/discover?tab=recommendations"); await tick();
      _dsGo(_dsLast["smart-playlists"]); await tick(); return window.location.search;"""
    out = _run("?tab=smart-playlists&similar_to=A", then=flow)
    assert out["probe"] == "?tab=smart-playlists&similar_to=A"
    assert out["pushed"] == ["/cc/discover?tab=recommendations", "/cc/discover?tab=smart-playlists&similar_to=A"]
    assert len([c for c in out["calls"] if c[1].endswith("/preview")]) == 1


# --- Abspielen, ähnliche Titel und Künstlergruppen ------------------------------------

# Spielt ohne Ton: hält nur fest, was der echte Player abspielen würde.
_AUDIO = """global.Audio = class { constructor() { this.paused = true; this.currentTime = 0; this._h = {}; }
    addEventListener(t, f) { this._h[t] = f; } play() { this.paused = false; this._h.play(); return Promise.resolve(); }
    pause() { this.paused = true; this._h.pause(); } removeAttribute() {} load() {} };
  NavPlayer.init();
  const refs = (list) => list.map((r) => ({ dataset: { dpPlay: r } }));
  const press = (ref, row) => _dpPlay({ dataset: { dpPlay: ref }, closest: () => (row ? { querySelectorAll: () => refs(row) } : null) });
  const state = () => [NavPlayer.queue.map((i) => i.id), NavPlayer.index, NavPlayer.playing];
"""


@needs_node
def test_a_row_becomes_the_queue_and_the_same_button_pauses():
    flow = _AUDIO + """const row = ["tracks|track:u0", "tracks|track:u1", "tracks|track:u1", "tracks|track:u2"], seen = [];
      press("tracks|track:u1", row); seen.push(state());
      press("tracks|track:u1", row); seen.push(state());
      press("tracks|track:f0", null); seen.push(state());
      return [seen, NavPlayer.current().title, NavPlayer._audio.src];"""
    seen, title, src = _run(then=flow)["probe"]
    assert seen == [[["u0", "u1", "u2"], 1, True], [["u0", "u1", "u2"], 1, False], [["f0"], 0, True]]
    assert title == "<b>T</b>" and src == "/cc/api/v1/navidrome/stream/f0"


@needs_node
def test_player_links_leave_discover_and_escape_titles():
    flow = _AUDIO + """NavPlayer.playList([{ id: "s", title: "<b>x</b>", artist: "A", artist_id: "ar", album: "B", album_id: "al" }], 0);
      return [document.getElementById("nav-player-bar").innerHTML, document.getElementById("nav-fullplayer-body").innerHTML];"""
    for html in _run(then=flow)["probe"]:
        assert 'href="/cc/navidrome#/artist/ar"' in html and 'href="/cc/navidrome#/album/al"' in html
        assert ' href="#/' not in html and "<b>x" not in html and 'data-np-act="similar"' in html


@needs_node
def test_track_menu_queues_and_artist_menu_does_not():
    flow = _AUDIO + """press("tracks|track:u0", null); ccToast = () => {};
      const add = (where, id) => _dpOnClick({ target: { closest: () => ({ dataset: { dpAdd: where, dpRef: `tracks|track:${id}` } }) } });
      add("end", "u1"); add("next", "u2");
      return [_dxMenuItems("tracks|track:u0"), _dxMenuItems("taste|artist:nah"), state()];"""
    track, artist, queue = _run(then=flow)["probe"]
    assert "Als Nächstes spielen" in track and "Zur Warteschlange" in track and 'href="/cc/navidrome#/song/u0"' in track
    assert "Warteschlange" not in artist and 'data-dc-similar="Nah"' in artist and "data-dc-similar" not in track
    assert queue == [["u0", "u2", "u1"], 0, True]


@needs_node
def test_panel_lists_similar_tracks_once_loaded():
    answer = {"track": _track("u0"), "tracks": [_track("s1", shared_genres=3), _track("s2", bpm=None)]}
    flow = """const el = document.getElementById("dp-similar"); el.isConnected = true;
      await _dpFillSimilar(el, "u0"); await _dpFillSimilar(el, "u0"); const html = el.innerHTML; _dpForget();
      await _dpFillSimilar(el, "u0"); return html;"""
    out = _run(then=flow, **{f"{_API}/similar-tracks": {"body": answer}})
    assert "3 gemeinsame Genres · 120 BPM" in out["probe"] and "&lt;b&gt;T" in out["probe"] and "<b>T" not in out["probe"]
    assert "null" not in out["probe"] and "undefined" not in out["probe"]
    # Zweimal gezeigt, einmal geladen; nach einer Ablehnung neu.
    assert len([c for c in out["calls"] if "/similar-tracks?track=u0" in c[1]]) == 2


_ALL = ["local", "similarity", "flow", "hybrid"]
# Panel mit einem Titel; `choose` wechselt die Auswahl wie ein Nutzer.
_PANEL = """const el = document.getElementById("dp-similar"), box = document.getElementById("dp-strategy"); el.isConnected = true;
  _dxPanelRef = "tracks|track:u0"; const hint = document.getElementById("dp-strategy-hint");
  const choose = (value) => _dpOnChange({ target: { value, matches: () => true } });
  const urls = () => calls.filter((c) => c[1].includes("/similar-tracks")).map((c) => c[1].split("?")[1]);"""


def _similar_answer(**extra):
    return {f"{_API}/similar-tracks": {"body": {"track": _track("u0"), "tracks": [_track("s1", shared_genres=3)], **extra}}}


@needs_node
def test_without_audiomuse_there_is_no_choice():
    flow = _PANEL + 'await _dpFillSimilar(el, "u0"); return [box.innerHTML, el.innerHTML, _dxPanelHtml("tracks|track:u0")];'
    box, html, panel = _run(then=flow, **_similar_answer(strategies=["local"], strategy="local"))["probe"]
    assert box == "" and 'id="dp-strategy"' in panel
    assert "3 gemeinsame Genres · 120 BPM" in html and "Klang" not in html


@needs_node
def test_choice_loads_each_strategy_once_and_names_the_source():
    answer = _similar_answer(strategies=_ALL, strategy="hybrid", tracks=[
        _track("s1", shared_genres=3, sources=["local", "audiomuse"]), _track("s2", sources=["local"]),
        _track("s3", bpm=None, sources=["audiomuse"])])
    flow = _PANEL + """await _dpFillSimilar(el, "u0"); const select = box.innerHTML;
      for (const s of ["hybrid", "flow", "hybrid", "local", "falsch"]) { choose(s); await tick(); }
      return [select, urls(), box.innerHTML === select, hint.textContent, el.innerHTML];"""
    select, urls, kept, hint, html = _run(then=flow, **answer)["probe"]
    assert re.findall(r'<option value="(\w+)"( selected)?>', select) == [("local", " selected"), *[(s, "") for s in _ALL[1:]]]
    assert 'for="dp-strategy-select"' in select and 'aria-describedby="dp-strategy-hint"' in select and kept
    assert urls == ["track=u0", "track=u0&strategy=hybrid", "track=u0&strategy=flow"]
    assert hint == "Gemeinsame Genres, ähnliches Tempo, verwandte Künstler"
    assert "Klang · 3 Genres · 120 BPM" in html and html.count("Klang") == 2


@needs_node
@pytest.mark.parametrize("reason, text, loads", [
    ("not_analyzed", "noch keinen Klangvergleich", 1), ("unavailable", "gerade nicht erreichbar", 2),
])
def test_fallback_is_explained_and_an_outage_is_tried_again(reason, text, loads):
    answer = _similar_answer(strategies=_ALL, requested="hybrid", strategy="local", fallback_reason=reason)
    flow = _PANEL + '_dpStrategy = "hybrid"; await _dpFillSimilar(el, "u0"); await _dpFillSimilar(el, "u0"); return [el.innerHTML, urls().length];'
    html, count = _run(then=flow, **answer)["probe"]
    assert text in html and "Gezeigt wird die Auswahl nach Genre und Tempo" in html and 'data-dx-item="similar-tracks|track:s1"' in html
    assert count == loads


@needs_node
def test_a_late_answer_does_not_replace_the_newer_choice():
    flow = _PANEL + """const slow = {}; const real = ccApi;
      ccApi = (method, url) => new Promise((done) => { slow[url.split("strategy=")[1] || "local"] = done; });
      const data = (id, strategy) => ({ track: {}, strategy, strategies: ["local", "flow"], tracks: [{ id, title: id, artist: "A", genres: [], reasons: [], plays: 0 }] });
      const first = _dpFillSimilar(el, "u0"); choose("flow");
      slow.flow(data("neu", "flow")); await tick(); slow.local(data("alt", "local")); await first; await tick(); return el.innerHTML;"""
    html = _run(then=flow)["probe"]
    assert "track:neu" in html and "track:alt" not in html


@needs_node
def test_first_choice_replaces_the_preset_artist_and_more_are_added():
    flow = """const seen = [[..._dcChosen]];
      for (const name of ["B", "C", "C", "D", "E", "F", "G"]) { await _dcAddArtist(name); seen.push([..._dcChosen]); }
      const full = document.getElementById("dc-artist").disabled, chips = document.getElementById("dc-chosen").innerHTML;
      await _dcChoose([]); return [seen, full, chips];"""
    out = _run(then=flow)
    seen, full, chips = out["probe"]
    five = ["B", "C", "D", "E", "F"]
    assert seen == [["A"], five[:1], five[:2], five[:2], five[:3], five[:4], five, five]
    assert full is True and chips.count("data-dc-remove") == 5 and 'aria-label="B entfernen"' in chips
    assert any(url.endswith("/similar-artists?artist=B&artist=C&artist=D") for _, url, _ in out["calls"])


@needs_node
def test_group_card_says_how_many_of_the_chosen_match():
    answer = {"artist": "B", "artists": ["B", "C", "D"], "similar": [_entry("X", matched_artists=2)]}
    out = _run(then='await _dcChoose(["B", "C", "D"]); return document.getElementById("dc-similar").innerHTML;',
               **{f"{_API}/similar-artists": {"body": answer}})
    assert "passt zu 2 von 3" in out["probe"] and out["hidden"]["dc-similar-actions"] is False
    # Ein Link mit den gewählten Künstlern und ihren gemeinsamen Treffern, sonst keine Ziele.
    actions = out["html"]["dc-similar-actions"]
    assert "artist=B&amp;artist=C&amp;artist=D&amp;artist=X&amp;per_artist=4" in actions
    assert "Playlist mit diesen 4 Künstlern" in actions and actions.count('href="/') == 1


@pytest.mark.asyncio
async def test_discover_uses_the_existing_player(client):
    html = (await client.get("/discover")).text
    for element in ("nav-player-bar", "nav-queue-body", "nav-fullplayer-body"):
        assert html.count(f'id="{element}"') == 1
    assert html.index("navidrome_player.js") < html.index("discover_player.js") < html.index("pages/discover.js")
    # Kein zweiter Player: Ton und Stream-Adresse gibt es nur in navidrome_player.js.
    for name in ("discover_player", "discovery", "discovery_state"):
        js = (PAGES / f"{name}.js").read_text(encoding="utf-8")
        assert "new Audio" not in js and "/stream/" not in js, name


# --- Suche ----------------------------------------------------------------------------

_FIND = "/api/v1/navidrome/search"
_SEARCH = """const box = _dqEl("dq-results"), find = async (text) => { _dqEl("dq-input").value = text; await _dqSearch(); };
  const asked = () => calls.filter((c) => c[1].includes("/navidrome/search")).map((c) => c[1].split("?")[1]);
"""


def _found(*songs):
    return {_FIND: {"body": {"artists": [], "albums": [], "songs": list(songs)}}}


def _song(song_id, **extra):
    return {"id": song_id, "title": "<b>T</b>", "artist": "Paula & Co", "album": "X", "duration": 100, "starred": False, **extra}


@needs_node
def test_search_lists_titles_that_open_similar_ones():
    flow = _SEARCH + """const hidden = _dqEl("dq-results").hidden; await find(" Paula & Co "); await find("Paula & Co");
      window.tabler = { Offcanvas: { getInstance: () => null } };
      const opened = []; _dxOpen = (ref) => opened.push([ref, _dxItems.get(ref).name]);
      await _dpOpenCurrent({ id: "p0" }, null);
      return [asked(), box.innerHTML, _dqEl("dq-results").hidden, opened, _dqEl("dq-status").textContent];"""
    out = _run(then=flow, **_found(*[_song(f"p{i}") for i in range(8)], _song("ohne", artist=None, album=None)), **_similar_answer())
    asked, html, hidden, opened, status = out["probe"]
    assert asked == ["q=Paula%20%26%20Co&type=songs&limit=100"], "derselbe Text wird nicht doppelt gesucht"
    assert html.count("data-dq-open=") == html.count("data-dp-play=") == 9 and "Alle 9 anzeigen" in html
    assert "<b>T" not in html and "Paula &amp; Co · X" in html and "Unbekannter Künstler" in html
    assert "data-dx-item" not in html, "Treffer zählen nicht als gezeigte Empfehlung"
    assert hidden is False and status == "9 Titel gefunden"
    assert opened == [["player|track:u0", "<b>T</b>"]]


@needs_node
def test_search_short_empty_and_failed():
    flow = _SEARCH + """await find("P"); const short = [asked().length, _dqEl("dq-results").hidden];
      await find("nichts"); const none = box.innerHTML; await find("  "); return [short, none, box.innerHTML, _dqEl("dq-results").hidden];"""
    short, none, cleared, hidden = _run(then=flow, **_found())["probe"]
    assert short == [0, True] and "Kein Titel in deiner Library" in none
    assert (cleared, hidden) == ("", True)
    failed = _run(then=_SEARCH + 'await find("abc"); const n = asked().length; await _dqSearch(); return [n, asked().length, box.innerHTML];',
                  **{_FIND: {"status": 502, "body": {"error": {"message": "weg"}}}})["probe"]
    assert failed[:2] == [1, 2] and "Kein Titel" not in failed[2]


@needs_node
def test_late_search_answer_is_dropped():
    flow = _SEARCH + """const open = {}; ccApi = (method, url) => new Promise((done) => { open[url.match(/q=(\\w+)/)[1]] = done; });
      const song = (id) => ({ songs: [{ id, title: id, artist: "A" }] });
      const first = find("alt"), second = find("neu"); open.neu(song("neu1")); await second; open.alt(song("alt1")); await first;
      return box.innerHTML;"""
    html = _run(then=flow)["probe"]
    assert 'data-dq-open="neu1"' in html and "alt1" not in html


@pytest.mark.asyncio
async def test_static_files_are_checked_for_updates(client):
    for path in ("/static/pages/discover_search.js", "/static/common.css"):
        res = await client.get(path)
        assert res.status_code == 200 and res.headers["cache-control"] == "no-cache"
        again = await client.get(path, headers={"If-None-Match": res.headers["etag"]})
        assert (again.status_code, again.content, again.headers["cache-control"]) == (304, b"", "no-cache")


# --- Nach Stimmung ----------------------------------------------------------------------

_MOODS = f"{_API}/moods"
_SOUND = f"{_API}/sound-search"
_MOOD = """const box = _dmEl("dm-results"), asked = () => calls.filter((c) => c[1].includes("/sound-search")).map((c) => c[1].split("?")[1]);
"""


def _moods(available=True, status="ok", tracks=(), label="Ruhig", searched="slow song", unknown=()):
    return {_MOODS: {"body": {"available": available, "moods": [{"key": "calm", "label": "<i>Ruhig"}, {"key": "sad", "label": "Traurig"}],
                              "groups": [{"label": "Stimmung", "terms": [{"key": "sad", "label": "Traurig"}, {"key": "happy", "label": "Fröhlich"}]},
                                         {"label": "Stil", "terms": [{"key": "techno", "label": "<b>Techno"}]}]}},
            _SOUND: {"body": {"status": status, "label": label, "searched": searched, "unknown": list(unknown), "tracks": list(tracks)}}}


@needs_node
def test_moods_are_hidden_without_audiomuse():
    flow = _MOOD + 'return [_dmEl("dc-card-moods").hidden, _dmEl("dm-moods").innerHTML, asked()];'
    page = (CC_DIR / "templates" / "_discover_recommendations.html").read_text(encoding="utf-8")
    assert re.search(r'id="dc-card-moods"[^>]* hidden>', page)
    off = _run("?view=stoebern", then=flow, **_moods(available=False))["probe"]
    assert off[1:] == ["", []]
    shown = _run("?view=stoebern", then=flow, **_moods())["probe"]
    assert shown[0] is False and shown[2] == [], "ohne Wahl wird nicht gesucht"
    assert shown[1].count("data-dm-mood=") == 2 and "&lt;i&gt;Ruhig" in shown[1]


@needs_node
def test_mood_with_own_tempo_lists_playable_titles_and_names_the_playlist():
    flow = _MOOD + """_dmEl("dm-bpm-min").value = 70; _dmEl("dm-bpm-max").value = 100; _dmEl("dm-text").value = "alt";
      await _dmChoose({ mood: "calm" });
      const take = _dmEl("dm-take");
      return [asked(), box.innerHTML, take.hidden, take.dataset.dlName, _dmEl("dm-text").value, _dmEl("dm-status").textContent];"""
    out = _run(then=flow, **_moods(tracks=[_track(f"m{i}", bpm=80, reasons=["Klingt nach „Ruhig“, Platz 1 von 300"]) for i in range(10)]))
    asked, html, hidden, name, text, status = out["probe"]
    assert asked == ["mood=calm&bpm_min=70&bpm_max=100"]
    assert html.count("data-dp-play=") == 10 and "Alle 10 anzeigen" in html and "80 BPM" in html
    assert "<b>T" not in html and 'data-dx-item="moods|track:m0"' in html
    assert (hidden, name, text, status) == (False, "Ruhig, 70 bis 100 BPM", "", "10 Titel zu Ruhig")


@needs_node
def test_own_words_are_searched_and_short_input_is_ignored():
    flow = _MOOD + """const send = (text) => { _dmEl("dm-text").value = text; _dmSubmit({ preventDefault() {} }); return tick(); };
      await send(" x "); await send("sad & slow"); return [asked(), _dmEl("dm-take").dataset.dlName];"""
    asked, name = _run(then=flow, **_moods(label="sad & slow", tracks=[_track("m1")]))["probe"]
    assert asked == ["q=sad+%26+slow"] and name == "Sad & slow"


@needs_node
@pytest.mark.parametrize("answer, text", [
    ({"status": "unavailable"}, "gerade nicht erreichbar"), ({"status": "search_off"}, "DCLAP"), ({"status": "not_understood", "searched": ""}, "kein Begriff bekannt"),
    ({"status": "not_configured"}, "nicht eingerichtet"), ({}, "Kein passender Titel mit bis 60 BPM"),
])
def test_without_titles_the_reason_is_named_and_nothing_can_be_saved(answer, text):
    flow = _MOOD + '_dmEl("dm-bpm-max").value = 60; await _dmChoose({ mood: "sad" }); return [box.innerHTML, _dmEl("dm-take").hidden];'
    html, hidden = _run(then=flow, **_moods(**answer))["probe"]
    assert text in html and "data-dp-play" not in html and hidden is True


@needs_node
def test_terms_combine_with_one_per_group():
    flow = _MOOD + """const tap = (key, group) => _dmToggleTerm(key, group), mood = ["sad", "happy"];
      await tap("sad", mood); await tap("techno", ["techno"]); await tap("happy", mood); await tap("happy", mood); await tap("techno", ["techno"]);
      const empty = [box.innerHTML, _dmEl("dm-take").hidden, _dmEl("dm-searched").hidden];
      await _dmChoose({ mood: "calm" }); await tap("sad", mood);
      return [asked(), empty, _dmEl("dm-terms").innerHTML];"""
    asked, empty, terms = _run("?view=stoebern", then=flow, **_moods(tracks=[_track("m1")]))["probe"]
    assert asked == ["term=sad", "term=sad&term=techno", "term=techno&term=happy", "term=techno", "mood=calm", "term=sad"]
    assert empty == ["", True, True], "ohne Begriff bleibt keine alte Liste stehen"
    assert terms.count("data-dm-term=") == 3 and "&lt;b&gt;Techno" in terms and 'data-dm-group="sad happy"' in terms


@needs_node
def test_page_shows_what_was_searched_and_left_out():
    flow = _MOOD + """const line = _dmEl("dm-searched"); await _dmChoose({ q: "trauriger Dudelsack" }); const own = [line.textContent, line.hidden];
      return own;"""
    line, hidden = _run(then=flow, **_moods(searched="sad melancholic song", unknown=["Dudelsack"], tracks=[_track("m1")]))["probe"]
    assert line == "Gesucht: sad melancholic song · Nicht verstanden und weggelassen: Dudelsack" and hidden is False
    quick = _run(then=_MOOD + 'await _dmChoose({ mood: "sad" }); return _dmEl("dm-searched").hidden;', **_moods(tracks=[_track("m1")]))["probe"]
    assert quick is True


@needs_node
def test_late_mood_answer_is_dropped():
    flow = """const open = {}; ccApi = (method, url) => new Promise((done) => { open[url.match(/mood=(\\w+)/)[1]] = done; });
      const answer = (id) => ({ status: "ok", label: id, searched: id, unknown: [], tracks: [{ id, title: id, artist: "A", genres: [], reasons: [] }] });
      const first = _dmChoose({ mood: "calm" }), second = _dmChoose({ mood: "sad" });
      open.sad(answer("neu1")); await second; open.calm(answer("alt1")); await first; return _dmEl("dm-results").innerHTML;"""
    html = _run(then=flow, **_moods())["probe"]
    assert "track:neu1" in html and "alt1" not in html


# --- Empfehlungen als Playlist ---------------------------------------------------------

_PLAN = f"{_API}/playlists/plan"
_SAVE = f"{_API}/playlists/save"
_PICK = """ccToast = (...a) => toasts.push(a.slice(0, 3)); const toasts = [], asked = [];
  ccConfirm = async (q) => { asked.push(q); return answer; }; let answer = true;
  const track = (id) => _dxItems.get(`tracks|track:${id}`);
"""
# Empfehlungen sind geladen, geöffnet ist Smart Playlists.
_BUILDER = _PICK + '_dsGo("/cc/discover?tab=smart-playlists"); await tick();\n'


def _plan(**extra):
    return {_PLAN: {"body": {"name": "Mix", "song_count": 3, "changed": "c1", "readonly": False,
                             "new_tracks": 1, "already_in": ["A – <b>u0</b>"], **extra}},
            _SAVE: {"body": {"success": True, "playlist_id": "p1", "song_count": 1}}}


def _saves(out):
    return [body for method, url, body in out["calls"] if url.endswith("/playlists/save")]


@needs_node
def test_row_goes_to_the_preview_with_folded_titles_and_without_saving():
    flow = _PICK + """const row = document.getElementById("dc-unheard");
      row.querySelectorAll = () => ["u0", "u1", "u1", "u2"].map((id) => ({ dataset: { dpPlay: `tracks|track:${id}` } }));
      _dlTakeRow({ dataset: { dlRow: "dc-unheard", dlName: "Noch nicht gehört" } }); await tick();
      return [_spState.tracks.map((t) => t.id), window.location.search, asked.length];"""
    out = _run(then=flow)
    assert out["probe"] == [["u0", "u1", "u2"], "?tab=smart-playlists", 0]
    assert out["html"]["sp-name"] == "Noch nicht gehört" and out["html"]["sp-summary"] == "Deine Auswahl aus Discover"
    assert out["hidden"]["sp-save"] is False and out["html"]["dl-count"] == "3"
    assert "<b>T" not in out["html"]["sp-preview"] and not _saves(out)


@needs_node
@pytest.mark.parametrize("applied, sent", [
    ("flow", ["u0", "s3", "s1", "s2"]),      # der Verlauf beginnt beim Ausgangstitel
    ("hybrid", ["s3", "s1", "s2"]),
    ("local", ["s3", "s1", "s2"]),           # Klangverlauf gewählt, AudioMuse ausgefallen
])
def test_similar_titles_are_saved_in_their_order(applied, sent):
    answer = _similar_answer(strategies=_ALL, requested="flow", strategy=applied, tracks=[_track(i) for i in ("s3", "s1", "s2")],
                             fallback_reason="unavailable" if applied == "local" else None)
    flow = _BUILDER + _PANEL + """el.querySelectorAll = () => [...el.innerHTML.matchAll(/data-dp-play="([^"]+)"/g)].map((m) => ({ dataset: { dpPlay: m[1] } }));
      _dpStrategy = "flow"; await _dpFillSimilar(el, "u0");
      _dlTakeRow({ dataset: { dlRow: "dp-similar", dlName: "Ähnlich wie T" } }); await tick(); await _spSave();"""
    saved, = _saves(_run(then=flow, **answer, **_plan()))
    assert saved["track_ids"] == sent and saved["mode"] == "create"


@needs_node
def test_row_stops_at_the_limit_and_keeps_the_leading_title():
    flow = _PICK + """const row = document.getElementById("dp-similar"); row.dataset.dlLead = "tracks|track:u0";
      const refs = Array.from({ length: 205 }, (_, i) => _dcRegisterTrack("viele", { id: `x${i}`, title: "T", artist: "A", genres: [], reasons: [] }));
      row.querySelectorAll = () => refs.map((ref) => ({ dataset: { dpPlay: ref } }));
      _dlTakeRow({ dataset: { dlRow: "dp-similar", dlName: "x" } }); const ids = _spState.tracks.map((t) => t.id);
      return [ids.length, ids[0], ids[199]];"""
    assert _run(then=flow)["probe"] == [200, "u0", "x198"]


@needs_node
def test_single_titles_are_collected_and_removed_again():
    flow = _PICK + """const n = () => [_spState.tracks.map((t) => t.id), document.getElementById("dl-open").hidden];
      const seen = []; _dlSync(); seen.push(n());
      for (const id of ["u0", "f0", "u0"]) { _dlToggle(track(id)); seen.push(n()); }
      return [seen, _dxMenuItems("tracks|track:f0").includes("Aus Playlist-Auswahl entfernen"),
        _dxMenuItems("tracks|track:u0").includes("Für Playlist auswählen")];"""
    seen, chosen, free = _run(then=flow)["probe"]
    assert seen == [[[], True], [["u0"], False], [["u0", "f0"], False], [["f0"], False]]
    assert chosen and free


@needs_node
def test_collected_titles_are_not_replaced_without_asking():
    flow = _PICK + """_dlToggle(track("u0")); answer = false;
      _dsGo("/cc/discover?tab=smart-playlists&genre=Rap"); await tick(); await tick();
      const kept = _spState.tracks.length; answer = true;
      _spState.link = ""; await _spApplyDeepLink(new URLSearchParams("genre=Rap")); await tick();
      return [kept, asked.length, asked[0].title, _spState.tracks.length, _dlSelected().length];"""
    assert _run(then=flow)["probe"] == [1, 2, "Auswahl verwerfen?", 3, 0]


@needs_node
@pytest.mark.parametrize("target, title, danger, words, sent", [
    ("", "Neue Playlist anlegen?", None, "„Neu“ mit 2 Songs", {"mode": "create", "name": "Neu", "playlist_id": "", "expected_changed": ""}),
    ("append:p1", "Playlist ergänzen?", None, "1 Songs kommen ans Ende von „Mix“. Die vorhandenen 3 bleiben",
     {"mode": "append", "name": "", "playlist_id": "p1", "expected_changed": "c1", "allow_duplicates": False}),
    ("replace:p1", "Playlist ersetzen?", True, "Alle 3 Songs in „Mix“ werden durch 2 andere ersetzt",
     {"mode": "replace", "name": "", "playlist_id": "p1", "expected_changed": "c1"}),
])
def test_each_way_of_saving_says_what_it_does(target, title, danger, words, sent):
    flow = _BUILDER + f"""_dlAdd([track("u0"), track("u1")]); _spEl("sp-name").value = "Neu"; _spEl("sp-target").value = "{target}";
      answer = false; await _spSave(); const before = calls(); answer = true; await _spSave(); return [asked, before, toasts];"""
    flow = flow.replace("calls()", "_spState.tracks.length")
    out = _run(then=flow, **_plan())
    asked, kept, _ = out["probe"]
    assert asked[0]["title"] == title and words in asked[0]["text"] and asked[0].get("danger") == danger and kept == 2
    # Nur die bestätigte Rückfrage schreibt.
    saved = _saves(out)
    assert len(saved) == 1 and saved[0]["track_ids"] == ["u0", "u1"] and sent.items() <= saved[0].items()


@needs_node
def test_plan_names_duplicates_before_saving_and_stops_when_nothing_is_new():
    flow = _BUILDER + """_dlAdd([track("u0")]); _spEl("sp-target").value = "append:p1"; await _spShowPlan();
      const plan = _spEl("sp-plan").innerHTML; await _spSave(); return [plan, asked.length, toasts.at(-1)[1]];"""
    out = _run(then=flow, **_plan(new_tracks=0))
    plan, asked, toast = out["probe"]
    assert "0 neu für „Mix“ (3 Titel), 1 schon enthalten: A – &lt;b&gt;u0" in plan and 'id="sp-duplicates"' in plan
    assert (asked, toast) == (0, "Nichts zu ergänzen") and not _saves(out)


@needs_node
def test_new_content_never_inherits_the_last_target():
    flow = _BUILDER + """const seen = [], use = async (run) => { _spEl("sp-target").value = "replace:p1"; await run(); await tick();
        seen.push(_spEl("sp-target").value); };
      const row = document.getElementById("dc-unheard"); row.querySelectorAll = () => [{ dataset: { dpPlay: "tracks|track:u1" } }];
      await use(() => _dlTakeRow({ dataset: { dlRow: "dc-unheard", dlName: "x" } }));
      await use(() => _spApplyDeepLink(new URLSearchParams("genre=Rap")));
      await use(() => _dlToggle(track("u0")));
      return seen;"""
    assert _run(then=flow, **_plan())["probe"] == ["", "", ""]


@needs_node
def test_changed_playlist_is_reported_and_the_selection_kept():
    refused = {_SAVE: {"status": 409, "body": {"error": {"code": "PLAYLIST_CHANGED", "message": "geändert"}}}}
    flow = _BUILDER + """_dlAdd([track("u0")]); _spEl("sp-target").value = "replace:p1"; await _spSave();
      return [toasts.at(-1), _spState.tracks.length];"""
    toast, kept = _run(then=flow, **{**_plan(), **refused})["probe"]
    assert toast[0] == "error" and "inzwischen geändert" in toast[1] and kept == 1


@needs_node
def test_generated_playlists_are_listed_but_no_target():
    items = [{"id": "auto", "name": "Auto", "song_count": 3, "readonly": True}, {"id": "own", "name": "Eigen", "song_count": 1}]
    html = _run("?tab=smart-playlists", **{"/api/v1/navidrome/playlists": {"body": {"items": items, "has_next": False}}})["html"]
    assert "automatisch erzeugt" in html["sp-playlists"] and "Auto" in html["sp-playlists"]
    assert ":own" in html["sp-target"] and ":auto" not in html["sp-target"]


@needs_node
def test_genre_tiles_lead_to_unheard_titles_or_disappear():
    data = _responses()[f"{_API}/discovery"]["body"]
    genres = [{"name": "R&B <i>", "count": 1}, {"name": "Rap", "count": 12}]
    out = _run(**{f"{_API}/discovery": {"body": {**data, "genres": genres}}})
    html = out["html"]["dc-genres"]
    assert "genre=R%26B+%3Ci%3E&amp;max_plays=0" in html and "<i>" not in html
    assert "1 ungehörter Titel<" in html and "12 ungehörte Titel<" in html and out["hidden"]["dc-card-genres"] is False
    assert _run()["hidden"]["dc-card-genres"] is True


# --- Neue Musik ------------------------------------------------------------------------

_NEW = f"{_API}/new-releases"


def _release(release_id="r1", **extra):
    return {"id": release_id, "title": "<b>Neu</b>", "kind": "single", "note": "", "date": "2026-01-05", "credit": "A & B",
            "artist": "A", "plays": 3, "groups": [], "reasons": ["A: 3 Plays"], **extra}


def _releases(*items, **extra):
    data = {"releases": list(items), "in_library": 2, "checked_at": "2026-12-27T10:00:00", "stale": False, "complete": True,
            "artists_total": 139, "artists_known": 93, **extra}
    return {_NEW: {"body": data}, f"{_NEW}/refresh": {"body": data}}


def _checks(out):
    return [c for c in out["calls"] if c[1].endswith("/new-releases/refresh")]


@needs_node
def test_releases_show_origin_and_only_lead_to_a_search():
    out = _run("?view=neu", **_releases(_release(), _release("r2", title="Bald", kind="album", note="Live", date="2999-01-05")))
    html = out["html"]["dc-releases"]
    assert "<b>Neu" not in html and "A &amp; B" in html and "· Single ·" in html and "ab 5.1.2999" in html
    assert 'href="https://music.youtube.com/search?q=A%20%26%20B%20%3Cb%3ENeu%3C%2Fb%3E" target="_blank" rel="noopener noreferrer"' in html
    assert out["html"]["dr-note"].endswith("93 von 139 Künstlern haben eine MusicBrainz-Kennung · 2 schon in deiner Library")
    # Aktueller Stand: keine Anfrage nach außen, und nirgends ein Download.
    assert not _checks(out) and not [c for c in out["calls"] if "download" in c[1]]


@needs_node
def test_old_data_is_checked_once_and_a_silent_server_is_named():
    out = _run("?view=neu", **_releases(_release(), stale=True, complete=False))
    assert len(_checks(out)) == 1 and out["html"]["dr-note"].startswith("MusicBrainz antwortet gerade nicht · Stand ")
    assert "data-dx-item" in out["html"]["dc-releases"] and out["html"]["dr-refresh-label"] == "Jetzt prüfen"


@needs_node
def test_filters_apply_to_kind_and_artists():
    items = [_release("s", groups=["often"]), _release("e", kind="ep"), _release("a", kind="album", groups=["often", "favorite"])]
    flow = """const seen = [], pick = (kind, group) => { _drEl("dr-kind").value = kind; _drEl("dr-group").value = group;
        seen.push(_drFiltered().map((r) => r.id).join("")); };
      pick("", ""); pick("long", ""); pick("single", ""); pick("long", "often"); pick("single", "favorite"); _drRender();
      return seen;"""
    out = _run("?view=neu", then=flow, **_releases(*items))
    assert out["probe"] == ["sea", "ea", "s", "a", ""] and "Nichts für diese Auswahl" in out["html"]["dc-releases"]


@needs_node
def test_empty_states_say_why():
    assert "Noch nicht geprüft" in _run("?view=neu", **_releases(checked_at=None))["html"]["dc-releases"]
    assert "Nichts Neues" in _run("?view=neu", **_releases())["html"]["dc-releases"]


@needs_node
def test_release_menu_and_panel_have_no_track_actions():
    flow = 'return [_dxMenuItems("releases|release:r1"), _dxPanelHtml("releases|release:r1"), _dxPanelActions("releases|release:r1")];'
    menu, panel, actions = _run("?view=neu", then=flow, **_releases(_release()))["probe"]
    assert 'data-dx-set="later"' in menu and "Warteschlange" not in menu and "Navidrome" not in menu and "<b>Neu" not in menu + panel
    assert "Erschienen am" in panel and "5.1.2026" in panel and 'href="/cc/downloads"' in panel and "release-group/r1" in panel
    assert "music.youtube.com" in actions and 'data-dx-set="not_interested"' in actions


@needs_node
def test_status_reaches_releases_that_were_shown_first():
    data = _responses()[f"{_API}/discovery"]["body"]
    states = {"release:r1": {"status": "later", "updated_at": "2026-12-26T10:00:00"}}
    flow = """const badge = { dataset: { dxBadge: "releases|release:r1" }, innerHTML: "alt" };
      const all = document.querySelectorAll;
      document.querySelectorAll = (q) => (q === "[data-dx-badge]" ? [badge] : all(q));
      _dxStates = {}; delete _dsDiscoveryRequests[_dcDays]; await _dcLoad(true); return badge.innerHTML;"""
    out = _run("?view=neu", then=flow, **{**_releases(_release()), f"{_API}/discovery": {"body": {**data, "states": states}}})
    assert "Vorgemerkt" in out["probe"]


# --- Playlist-Schutz: nichts geht still verloren ---------------------------------------

# Öffnet Smart Playlists mit einer Vorschau aus Regeln (t0, t1, t2). Die Handler von
# Vorschau, Vorlagen und "Zurücksetzen" werden abgefangen, um sie wie Klicks auszulösen.
_RULES = _PICK + """const on = {};
  for (const id of ["sp-preview", "sp-presets", "sp-reset"])
    document.getElementById(id).addEventListener = (type, run) => { on[`${id}:${type}`] = run; };
  const hit = (data) => ({ target: { closest: () => ({ dataset: data }) } });
  const remove = (i) => on["sp-preview:click"](hit({ spRemove: String(i) }));
  const preset = async () => { await on["sp-presets:click"](hit({ spPreset: "workout" })); await tick(); };
  const state = () => [_spState.tracks.map((t) => t.id), _spState.meta ? "regeln" : "auswahl"];
  _dsGo("/cc/discover?tab=smart-playlists&genre=Rap"); await tick(); await tick();
"""


@needs_node
def test_rules_preview_is_not_replaced_by_a_collected_title_without_asking():
    flow = _RULES + """answer = false; await _dlToggle(track("u0")); const declined = [state(), asked.length, toasts.length];
      answer = true; await _dlToggle(track("u0")); return [declined, state(), asked.length];"""
    declined, after, asked = _run(then=flow)["probe"]
    assert declined == [[["t0", "t1", "t2"], "regeln"], 1, 0]
    assert after == [["u0"], "auswahl"] and asked == 2


@needs_node
def test_rules_preview_is_not_replaced_by_a_row_without_asking():
    flow = _RULES + """const row = document.getElementById("dc-unheard");
      row.querySelectorAll = () => [{ dataset: { dpPlay: "tracks|track:u1" } }];
      const take = async () => { await _dlTakeRow({ dataset: { dlRow: "dc-unheard", dlName: "Neu" } }); await tick(); };
      _dsGo("/cc/discover?tab=recommendations"); await tick();
      answer = false; await take(); const declined = [state(), window.location.search, asked.length];
      answer = true; await take(); return [declined, state(), window.location.search];"""
    declined, after, address = _run(then=flow)["probe"]
    assert declined == [[["t0", "t1", "t2"], "regeln"], "?tab=recommendations", 1]
    assert after == [["u1"], "auswahl"] and address == "?tab=smart-playlists"


@needs_node
def test_removed_titles_are_not_lost_by_a_new_template_without_asking():
    flow = _RULES + """remove(0); answer = false; await preset(); const declined = [state(), asked.length];
      _spState.link = ""; await _spApplyDeepLink(new URLSearchParams("genre=Rap")); await tick();
      const linked = [state(), asked.length];
      answer = true; await preset(); return [declined, linked, state(), asked.length];"""
    declined, linked, after, asked = _run(then=flow)["probe"]
    assert declined == [[["t1", "t2"], "regeln"], 1]
    assert linked == [[["t1", "t2"], "regeln"], 2]
    assert after == [["t0", "t1", "t2"], "regeln"] and asked == 3


@needs_node
def test_an_untouched_or_saved_preview_needs_no_question():
    flow = _RULES + """await preset(); const untouched = asked.length;
      remove(0); _spEl("sp-name").value = "Neu"; await _spSave(); asked.length = 0;
      await preset(); return [untouched, asked.length, state()];"""
    assert _run(then=flow, **_plan())["probe"] == [0, 0, [["t0", "t1", "t2"], "regeln"]]


# Vorschau-Antworten bleiben liegen, bis der Test sie in beliebiger Reihenfolge freigibt.
_SLOW = _BUILDER + """const real = global.fetch, waiting = [];
  global.fetch = async (url, options) => {
    if (!url.endsWith("/playlists/preview")) return real(url, options);
    return new Promise((done) => waiting.push((id, status = 200) => {
      const body = status === 200 ? { matched: 1, duplicates_removed: 0, duration: 0, history_available: true,
        tracks: [{ id, title: id, artist: "A", album: "X", bpm: null, genres: [], plays: 0, duration: 1 }] }
        : { error: { message: "kaputt" } };
      done({ status, ok: status < 300, text: async () => JSON.stringify(body), json: async () => body });
    }));
  };
  const release = async (n, ...args) => { waiting[n](...args); await tick(); };
  const ids = () => _spState.tracks.map((t) => t.id);
"""


@needs_node
def test_a_late_preview_does_not_overwrite_a_newer_selection():
    flow = _SLOW + """_spPreview(); await tick(); await _dlToggle(track("u0")); await release(0, "alt");
      return [ids(), _spState.meta, _spEl("sp-summary").textContent, _spEl("sp-save").hidden];"""
    assert _run(then=flow)["probe"] == [["u0"], None, "Deine Auswahl aus Discover", False]


@needs_node
def test_only_the_newest_preview_counts():
    flow = _SLOW + """_spPreview(); await tick(); _spPreview(); await tick();
      await release(1, "neu"); await release(0, "alt"); return ids();"""
    assert _run(then=flow)["probe"] == ["neu"]


@needs_node
def test_a_late_preview_error_leaves_the_selection_visible():
    flow = _SLOW + """_spPreview(); await tick(); await _dlToggle(track("u0")); await release(0, "", 500);
      return [ids(), _spEl("sp-preview").innerHTML];"""
    kept, html = _run(then=flow)["probe"]
    assert kept == ["u0"] and "kaputt" not in html and 'data-st-cover="u0"' in html


@needs_node
def test_reset_discards_a_pending_preview():
    flow = _PICK + """const on = {}; document.getElementById("sp-reset").addEventListener = (t, run) => { on[t] = run; };
      """ + _SLOW.removeprefix(_PICK) + """_spPreview(); await tick(); await on.click(); await release(0, "alt");
      return [ids(), _spEl("sp-save").hidden];"""
    assert _run(then=flow)["probe"] == [[], True]


# --- Drei Bereiche und Sammlung --------------------------------------------------------

@pytest.mark.asyncio
async def test_main_areas_and_the_way_to_artist_profiles(client):
    html = (await client.get("/discover", headers=_PREFIX)).text
    tabs = html[html.index('id="discover-tabs"'):html.index("</ul>", html.index('id="discover-tabs"'))]
    assert re.findall(r'data-discover-tab="([^"]+)"', tabs) == ["recommendations", "smart-playlists", "collection"]
    assert re.findall(r"</svg>([^<]+)</a>", tabs) == ["Entdecken", "Playlists", "Sammlung"]
    assert 'href="/controlcenter/discover?tab=artist-intelligence" data-discover-tab="artist-intelligence"' in html
    for status in ("later", "discovered", "in_playlist", "not_interested", "history"):
        assert f'href="/controlcenter/discover?tab=collection&amp;status={status}"' in html
    assert 'id="dx-marks' not in html  # die Sammlung ersetzt das Seitenpanel


def _marked(content_type, content_id, name, status):
    return {"recommendation_id": name, "content_type": content_type, "content_id": content_id, "name": name,
            "artist": "A", "status": status, "updated_at": "2026-12-26T10:00:00"}


def _collection(**extra):
    items = [_marked("track", "s1", "Lied", "later"), _marked("artist", "Nina", "Nina", "later"),
             _marked("release", "r1", "Album", "discovered"), _marked("track", "s2", "Drin", "in_playlist"),
             _marked("artist", None, "Weg", "not_interested")]
    body = {"items": items, "shown_total": 12, "state_available": True,
            "events": [{"event_type": "later", "name": "Lied", "content_type": "track", "timestamp": "2026-12-26T10:00:00"}], **extra}
    return {f"{_API}/discovery/state": {"body": body}}


@needs_node
@pytest.mark.parametrize("search, names, count", [
    ("", ["Lied", "Nina"], 2), ("&status=constructor", ["Lied", "Nina"], 2), ("&status=discovered", ["Album"], 1),
    ("&status=in_playlist", ["Drin"], 1), ("&status=not_interested", ["Weg"], 1),
])
def test_collection_filter_comes_from_the_address(search, names, count):
    out = _run("?tab=collection" + search, **_collection())
    html = out["html"]["dx-collection-body"]
    assert re.findall(r'fw-semibold text-truncate">([^<]+)<', html) == names and f"({count})" in html
    assert "Anzeigen festgehalten" not in html
    assert out["hidden"]["discover-collection"] is False and out["hidden"]["discover-recommendations"] is True
    # Nur der sichtbare Bereich lädt Daten.
    assert not [url for _, url, _ in out["calls"] if url.endswith("/discovery?days=30")]
    assert out["html"]["dx-count-later"] == "2" and out["html"]["dx-count-discovered"] == "1"


@needs_node
def test_collection_history_shows_the_events():
    html = _run("?tab=collection&status=history", **_collection())["html"]["dx-collection-body"]
    assert "Vorgemerkt: Lied" in html and "12 Anzeigen festgehalten" in html and "data-dx-set" not in html


@needs_node
@pytest.mark.parametrize("status", ["later", "discovered", "history"])
def test_collection_warns_about_a_damaged_file(status):
    html = _run(f"?tab=collection&status={status}", **_collection(state_available=False, items=[], events=[]))["html"]
    assert "nicht vollständig lesbar" in html["dx-collection-body"]


@needs_node
def test_reset_in_the_collection_can_be_undone_without_loaded_recommendations():
    flow = """let undo; ccToast = (kind, title, text, action) => { undo = action; };
      await _dxSet("marks|track:s1", null); await tick(); undo.run(); await tick(); await tick(); return 1;"""
    answers = _collection()
    body = answers[f"{_API}/discovery/state"]["body"]
    answers[f"{_API}/discovery/state"] = {"body": {**body, "success": True, "keys": ["track:s1"], "state": None}}
    out = _run("?tab=collection", then=flow, **answers)
    assert [sent["status"] for method, _, sent in out["calls"] if method == "PUT"] == [None, "later"]
    assert not [url for _, url, _ in out["calls"] if "days=" in url]


@needs_node
def test_a_late_collection_answer_does_not_replace_a_newer_one():
    flow = """const real = global.fetch, waiting = [];
      global.fetch = async (url, options) => new Promise((done) => waiting.push((shown) => {
        const body = { items: [], events: [], state_available: true, shown_total: shown };
        done({ status: 200, ok: true, text: async () => JSON.stringify(body), json: async () => body });
      }));
      _dsGo("/cc/discover?tab=collection&status=history"); _dsGo("/cc/discover?tab=collection&status=history&x=1"); await tick();
      waiting[1](2); await tick(); waiting[0](1); await tick(); return _dxEl("dx-collection-body").innerHTML;"""
    assert "2 Anzeigen festgehalten" in _run(then=flow)["probe"]


@needs_node
def test_only_one_of_quick_moods_and_combined_terms_is_shown():
    flow = _MOOD + """await _dmChoose({ mood: "sad" });
      const look = () => [_dmEl("dm-moods").hidden, _dmEl("dm-terms").hidden, _dmAsk && Object.keys(_dmAsk)[0]];
      _dmMode("combine"); const combined = look();
      await _dmChoose({ terms: ["sad"] }); _dmMode("quick");
      return [combined, look()];"""
    combined, quick = _run("?view=stoebern", then=flow, **_moods(tracks=[_track("m1")]))["probe"]
    assert combined == [True, False, None]
    assert quick == [False, True, None]
