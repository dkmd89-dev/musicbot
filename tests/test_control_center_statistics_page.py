# tests/test_control_center_statistics_page.py
# -*- coding: utf-8 -*-
"""
CC-UI Statistics — Seite nach docs/control-center/UI_STANDARD.md:
Sprite-Icons statt Emojis, Zustände über ccState, Laden über ccApi,
Music DNA als Blickfang (Nutzerentscheidung 2026-09-28).

Entscheidungen 2026-09-28:
1. Kennzahl "Genres" zeigte die Länge von top_genres_pct - die ist auf
   top_n (Default 5) gekappt, also nie die Genre-Anzahl. Jetzt: "Top-Genre"
   (Name des meistgehörten Genres), keine API-Änderung.
2. Genres ohne Symbol (die Emoji-Zuordnung _getGenreEmoji entfällt).
3. Music DNA: seit 2026-12-24 Ring für das Top-Genre, Genre-Balken und drei
   Angaben (Heavy Rotation, Lieblingszeit, Repeat-Rate). Die Tageszeiten im
   Einzelnen stehen im Rückblick unter "Musikprofil".

Die echten Skripte aus static/pages/ laufen mit der echten static/common.js
in node.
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

ROOT = Path(__file__).resolve().parent.parent
CC_DIR = ROOT / "control_center"
COMMON_JS = CC_DIR / "static" / "common.js"
PAGES = CC_DIR / "static" / "pages"
WIDGETS_JS = PAGES / "statistics_widgets.js"
STATS_JS = PAGES / "statistics.js"
RECAP_JS = [PAGES / "statistics_recap_details.js", PAGES / "statistics_recap.js"]
STATS_HTML = CC_DIR / "templates" / "statistics.html"
_NODE = shutil.which("node")
needs_node = pytest.mark.skipif(_NODE is None, reason="node nicht verfuegbar")

_EMOJI = re.compile(r"[\U0001F300-\U0001FAFF☀-➿\U0001F1E6-\U0001F1FF]")


@pytest_asyncio.fixture
async def client():
    from control_center.app import create_app

    transport = httpx.ASGITransport(app=create_app())
    c = httpx.AsyncClient(transport=transport, base_url="http://testserver")
    try:
        yield c
    finally:
        await c.aclose()


# ---------------------------------------------------------------------------
# Template
# ---------------------------------------------------------------------------

def test_statistics_has_no_emoji_inline_svg_or_old_placeholders():
    js = "".join(p.read_text(encoding="utf-8") for p in (WIDGETS_JS, STATS_JS, *RECAP_JS))
    html = STATS_HTML.read_text(encoding="utf-8")
    assert not _EMOJI.search(js) and not _EMOJI.search(html)
    assert "_getGenreEmoji" not in js
    assert "<path" not in html, "Inline-SVG statt Sprite"
    assert "empty-note" not in js and "empty-note" not in html
    assert "Lädt…" not in js and "Lädt…" not in html
    for old in ("kpi-icon", "metrics-grid", "card-accent", "card-compact", "page-header-icon"):
        assert old not in html, old


@pytest.mark.asyncio
async def test_statistics_header_kpis_and_dna_hero(client):
    html = (await client.get("/statistics")).text
    assert '<div class="page-pretitle">Music</div>' in html
    assert '<use href="#i-chart"/></svg>Statistics</h2>' in html
    assert 'id="statistics-period"' in html
    # Kennzahlen mit sichtbarem Bezug
    assert 'id="kpi-plays-scope"' in html
    assert "Top-Genre" in html and 'id="kpi-genres-sub"' in html
    assert html.count("All-Time") >= 3
    # Music DNA ist Blickfang: Hero-Karte vor den Rankings
    assert 'class="card card-sm h-100 cc-dna-hero"' in html
    assert html.index('id="music-dna-content"') < html.index('id="monthly-artists"')
    for icon in ("dna", "microphone", "repeat", "activity", "tag", "history"):
        assert f'<use href="#i-{icon}"/>' in html, icon


# ---------------------------------------------------------------------------
# statistics.js im node-Harness
# ---------------------------------------------------------------------------

_HARNESS = r"""
const fs = require("fs");
const [jsPaths, scenarioJson] = process.argv.slice(2);
const sc = JSON.parse(scenarioJson);
const els = {};
const mkEl = (id) => {
  const listeners = {};
  return { id, hidden: false, textContent: "", innerHTML: "", className: "", style: {},
    disabled: false, value: id === "statistics-period" ? (sc.period || "month") : "", dataset: {},
    classList: { add() {}, remove() {}, contains: () => false, toggle() {} },
    setAttribute() {}, getAttribute() { return null; }, querySelector: () => null,
    addEventListener: (t, f) => { (listeners[t] = listeners[t] || []).push(f); },
    fire: (t) => (listeners[t] || []).forEach((f) => f()),
    options: [], querySelectorAll: () => [], insertAdjacentHTML() {}, appendChild() {}, remove() {} };
};
global.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
global.document = {
  querySelector: () => null, querySelectorAll: () => [],
  getElementById: (id) => (els[id] = els[id] || mkEl(id)),
  createElement: () => mkEl("created"), addEventListener() {},
  documentElement: { getAttribute: () => "dark", setAttribute() {} },
  body: { appendChild() {}, classList: { toggle() {}, remove() {}, contains: () => false } },
};
global.window = { addEventListener() {} };
global.console = { ...console, error() {} };
const calls = [];
const responses = sc.responses || {};
global.fetch = async (url) => {
  calls.push(url);
  const key = url.split("?")[0];
  const r = key.endsWith("/auth/whoami")
    ? { status: 200, body: { user_id: 1, access_level: "OWNER" } }
    : (responses[key] || { status: 200, body: { has_data: false } });
  return { status: r.status, ok: r.status >= 200 && r.status < 300,
           text: async () => JSON.stringify(r.body), json: async () => r.body };
};
const src = JSON.parse(jsPaths).map((p) => fs.readFileSync(p, "utf-8")).join("\n");
new Function(src + "\n" + (sc.append || ""))();
const tick = () => new Promise((r) => setTimeout(r, 20));
(async () => {
  await tick();
  if (sc.changePeriod) {
    const sel = document.getElementById("statistics-period");
    sel.value = sc.changePeriod; sel.fire("change"); await tick();
  }
  const g = (id) => document.getElementById(id);
  const out = { calls, probe: global.probe };
  for (const id of ["kpi-plays", "kpi-plays-scope", "kpi-songs", "kpi-repeat", "kpi-genres", "kpi-genres-sub",
                    "monthly-artists", "monthly-artists-period", "all-time-genres", "music-dna-content", "music-timeline", "music-timeline-total",
                    "stats-activity", "stats-activity-period", "recap-state", "recap-summary", "recap-profile", "recap-trends", "recap-coverage"]) {
    out[id] = String(g(id).innerHTML || g(id).textContent);
  }
  process.stdout.write(JSON.stringify(out) + "\n", () => process.exit(0));
})();
"""

_ME = "/api/v1/statistics/me"


def _run(tmp_path: Path, responses: dict, scripts=(), **extra) -> dict:
    harness = tmp_path / "harness.js"
    harness.write_text(_HARNESS, encoding="utf-8")
    proc = subprocess.run(
        [_NODE, str(harness), json.dumps([str(p) for p in (COMMON_JS, WIDGETS_JS, STATS_JS, *scripts)]), json.dumps({"responses": responses, **extra})],
        capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _ok(body):
    return {"status": 200, "body": body}


_DNA = {
    "has_data": True, "navidrome_username": "robin", "total_plays": 1200, "unique_songs": 300,
    "repeat_rate_pct": 75.0,
    "top_genres_pct": [{"label": "Deutschrap", "pct": 40.0}, {"label": "Pop", "pct": 20.0}],
    "top_artists_pct": [{"label": "<Cro>", "pct": 12.5}, {"label": "Apache 207", "pct": 8.0}],
    "time_of_day_pct": {"morgens": 10.0, "nachmittags": 20.0, "abends": 50.0, "nachts": 20.0},
}
_MONTH = {"has_data": True, "navidrome_username": "robin", "period": "monat", "total_plays": 321,
          "top_artists": [{"label": "Cro • Nina Chuba", "count": 20}],
          "top_artists_split": [{"label": "Cro", "count": 40}, {"label": "Nina Chuba", "count": 20}],
          "activity": [{"label": "1", "plays": 300, "listening_seconds": 7200, "plays_with_duration": 300},
                       {"label": "2", "plays": 21, "listening_seconds": 60, "plays_with_duration": 1},
                       {"label": "3", "plays": None, "listening_seconds": None}]}
_GENRES = {"has_data": True, "navidrome_username": "robin", "total_plays_with_genre": 900,
           "top_genres": [{"label": "Deutschrap", "count": 500}, {"label": "Pop", "count": 250}]}
_TIMELINE = {"has_data": True, "track_count": 12, "listening_seconds": 3900, "new_track_count": 2,
             "top_artist": {"label": "Cro", "count": 5}, "top_album": None,
             "top_genre": {"label": "Deutschrap", "count": 7},
             "most_replayed_track": {"label": "Easy", "count": 1},
             "recent_tracks": [{"title": "<Easy>", "artist": "Cro", "album": "Raop",
                                "played_at": "2026-12-24T18:05:00", "cover_id": "s1"}]}

_FULL = {
    _ME: _ok(_MONTH), _ME + "/genres": _ok(_GENRES),
    _ME + "/music-dna": _ok(_DNA), _ME + "/timeline": _ok(_TIMELINE),
}


@needs_node
def test_kpis_show_top_genre_instead_of_capped_list_length(tmp_path):
    """Regression Entscheidung 1: vorher stand hier len(top_genres_pct) (= 2)."""
    out = _run(tmp_path, _FULL)
    assert out["kpi-plays"] == "321"
    assert out["kpi-plays-scope"] == "Monat"
    assert out["kpi-songs"] == "300"
    assert out["kpi-repeat"] == "75 %"
    assert out["kpi-genres"] == "Deutschrap"
    assert out["kpi-genres-sub"] == "All-Time, 40 %"


@needs_node
def test_period_change_reloads_with_period_and_updates_scope(tmp_path):
    out = _run(tmp_path, _FULL, changePeriod="week")
    assert any(c == _ME + "?period=month" for c in out["calls"])
    assert any(c == _ME + "?period=week" for c in out["calls"])
    assert out["kpi-plays-scope"] == "Woche"


@needs_node
def test_music_dna_hero_highlights_time_of_day_and_lists(tmp_path):
    html = _run(tmp_path, _FULL)["music-dna-content"]
    # Ring für das Top-Genre; Genres überschneiden sich, daher kein Tortendiagramm
    assert 'aria-label="Deutschrap: 40 %"' in html
    assert "Heavy Rotation" in html and "&lt;Cro&gt;" in html and "<Cro>" not in html
    assert "Lieblingszeit" in html and "Abends" in html and "50 % der Plays" in html
    # Genre-Balken und Repeat-Rate stehen in eigenen Karten, hier nicht doppelt
    assert "Pop" not in html and "Repeat-Rate" not in html
    assert 'href="#i-sunset"' in html


@needs_node
def test_rankings_and_timeline_render(tmp_path):
    out = _run(tmp_path, _FULL)
    assert "Cro" in out["monthly-artists"] and "Nina Chuba" in out["monthly-artists"]
    assert out["monthly-artists-period"] == "Dieser Monat"
    assert "Deutschrap" in out["all-time-genres"] and "500" in out["all-time-genres"]
    assert "55,6 %" in out["all-time-genres"]  # 500 von 900 Plays mit Genre
    assert "•" not in out["monthly-artists"], "Übersicht zeigt aufgeteilte Artists"
    # Höraktivität: Balken nur für vergangene Tage mit Plays, Werte im aria-label
    chart = out["stats-activity"]
    assert chart.count("<path") == 2 and "1: 300, 2: 21" in chart and "3:" not in chart
    tl = out["music-timeline"]
    assert out["music-timeline-total"] == "Heute: 12 Plays, 1h 5m, 2 neu"
    assert 'href="#i-microphone"' in tl and 'href="#i-disc"' in tl and 'href="#i-heart"' in tl
    assert "1 Play<" in tl and "5 Plays" in tl
    assert "&lt;Easy&gt;" in tl and "18:05" in tl and 'data-st-cover="s1"' in tl


@needs_node
def test_empty_states_use_cc_state(tmp_path):
    out = _run(tmp_path, {})
    assert "Noch kein Hörprofil" in out["music-dna-content"]
    assert "Keine Wiedergaben" in out["monthly-artists"]
    assert "Keine Genre-Daten" in out["all-time-genres"]
    assert "Heute noch nichts gehört" in out["music-timeline"]
    assert 'class="empty' in out["music-dna-content"]
    assert out["kpi-genres"] == "–"


@needs_node
def test_missing_navidrome_user_is_empty_state_not_error(tmp_path):
    err = {"status": 404, "body": {"error": {"code": "NAVIDROME_USER_NOT_CONFIGURED",
                                             "message": "Für diesen Account ist kein Navidrome-Benutzer hinterlegt."}}}
    out = _run(tmp_path, {_ME: err, _ME + "/genres": err, _ME + "/music-dna": err, _ME + "/timeline": err})
    for key in ("monthly-artists", "all-time-genres", "music-dna-content", "music-timeline"):
        assert "Keine Statistik verfügbar" in out[key]
        assert "kein Navidrome-Benutzer hinterlegt" in out[key]


@needs_node
def test_server_error_shows_error_with_retry(tmp_path):
    out = _run(tmp_path, {**_FULL, _ME + "/music-dna": {"status": 500, "body": {"error": {"message": "kaputt"}}}})
    assert "text-danger" in out["music-dna-content"] and "kaputt" in out["music-dna-content"]
    assert "Erneut versuchen" in out["music-dna-content"]
    # andere Karten unberührt
    assert "Cro" in out["monthly-artists"]


# ---------------------------------------------------------------------------
# Rückblick: drei Sub-Tabs aus einer Abfrage
# ---------------------------------------------------------------------------

def _month(number, name, plays, bpm):
    return {"month": number, "name": name, "plays": plays, "listening_seconds": 3600, "plays_with_duration": plays,
            "top_artists": [{"name": "Cro", "count": plays}], "top_genres": [], "new_artists": 1, "median_bpm": bpm}


_RECAP = {
    "has_data": True, "year": 2026, "month": None, "total_plays": 100, "total_songs": 40,
    "total_artists": 14, "total_albums": 9, "listening_seconds": 7200, "plays_with_duration": 100, "median_bpm": 120,
    "previous": None, "previous_total_plays": None, "available_years": [2026],
    "first_entry": "2026-01-02T10:00:00", "missing_months": ["Februar"],
    "plays_with_genre": 50, "plays_with_bpm": 100, "new_artist_count": 14, "new_artists_reliable": False,
    "new_artists": [f"Artist {i}" for i in range(13)] + ["<b>X</b>"],
    "time_of_day": {"morgens": 10, "nachmittags": 20, "abends": 60, "nachts": 10},
    "top_artists": [{"name": f"A{i}", "count": 20 - i} for i in range(7)],
    "top_tracks": [{"title": "Song", "artist": "A0", "count": 9, "cover_id": "s1"}],
    "top_albums": [{"title": "Album", "artist": "A0", "count": 9, "cover_id": None}],
    "top_genres": [{"name": "Pop", "count": 25}],
    "bpm_distribution": [{"name": "80–99", "count": 20}, {"name": "120–139", "count": 80}],
    "months": [_month(1, "Januar", 60, 100), _month(3, "März", 40, 120)],
}


def _run_recap(tmp_path, recap, append="_recapLoad();"):
    responses = {**_FULL, _ME + "/recap": recap if "status" in recap else _ok(recap)}
    return _run(tmp_path, responses, scripts=RECAP_JS, append=append)


@needs_node
def test_recap_sub_tabs_share_one_request(tmp_path):
    out = _run_recap(tmp_path, _RECAP)
    summary, profile, trends = out["recap-summary"], out["recap-profile"], out["recap-trends"]
    assert "Top Track" in summary and 'data-st-cover="s1"' in summary and "Alle 7 anzeigen" in summary and "60 % Wiederholungen" in summary
    assert "zu Vorjahr" not in summary, "ohne Vorperiode keine Veränderung"
    for title in ("Music DNA", "Tageszeit", "Heavy Rotation", "BPM-Verteilung", "Neu entdeckt"):
        assert title in profile, title
    assert "über 100 %" in profile and "Repeat-Rate" in profile and 'id="recap-chart-tempo"' in profile
    assert "60 %" in profile and "weniger als 90 Tage" in profile and "<b>X</b>" not in profile
    assert "Entwicklung 2026" in trends and "sobald ein Vorjahr vollständig" in trends
    assert "Ohne Daten: Februar" in out["recap-coverage"]
    recap_calls = [c for c in out["calls"] if "/recap" in c]
    assert recap_calls == [_ME + "/recap?", _ME + "/recap?year=2026&month=3"]  # zweiter: Top des Monats


@needs_node
def test_recap_change_needs_a_complete_previous_period(tmp_path):
    previous = {"total_plays": 80, "listening_seconds": 3600, "plays_with_duration": 80, "total_artists": 0, "total_albums": 9}
    out = _run_recap(tmp_path, {**_RECAP, "previous": previous})
    assert "+25 % zu Vorjahr" in out["recap-summary"]
    assert "+100 % zu Vorjahr" in out["recap-summary"]
    partly = {**previous, "plays_with_duration": 10}
    out = _run_recap(tmp_path, {**_RECAP, "previous": partly})
    assert "+100 % zu Vorjahr" not in out["recap-summary"], "Hörzeit nur vollständig vergleichen"
    assert "2025: 80" in out["recap-trends"]


@needs_node
def test_plays_without_duration_are_not_shown_as_zero_hours(tmp_path):
    """Alte Verlaufseinträge haben keine Songdauer: Lücke und Hinweis statt 0 h."""
    months = [{**_month(1, "Januar", 60, 100), "listening_seconds": 0, "plays_with_duration": 0},
              {**_month(3, "März", 40, 120), "plays_with_duration": 15}]
    out = _run_recap(tmp_path, {**_RECAP, "months": months, "plays_with_duration": 15})
    assert "Dauer für 15 von 100 Plays" in out["recap-summary"]
    assert "Hörzeit liegt für 15 von 100 Plays vor, gar nicht für Januar." in out["recap-coverage"]
    assert "0 h</td>" not in out["recap-trends"] and "15 von 40 Plays" in out["recap-trends"]
    out = _run_recap(tmp_path, {**_RECAP, "listening_seconds": 0, "plays_with_duration": 0})
    assert "nicht aufgezeichnet" in out["recap-summary"]


@needs_node
def test_activity_hours_name_their_coverage(tmp_path):
    out = _run(tmp_path, _FULL, append="_statsState.metric = 'hours';")
    assert out["stats-activity-period"] == "Dieser Monat, Dauer für 301 von 321 Plays"


@needs_node
def test_missing_months_stay_a_gap(tmp_path):
    """Februar fehlt: zwei getrennte Linienstücke statt einer Verbindung."""
    out = _run_recap(tmp_path, _RECAP, append=(
        "global.probe = _stChartSvg({ type: 'line', title: 'T', unit: 'BPM',"
        " points: [{label:'Jan',value:100},{label:'Feb',value:null},{label:'Mär',value:120}] }, 400);"))
    assert out["probe"].count("<polyline") == 2 and "Feb:" not in out["probe"]


@needs_node
@pytest.mark.parametrize("status, expected, retry", [
    (500, "kaputt", True), (404, "Kein Rückblick verfügbar", False), (403, "Kein", False),
])
def test_recap_states(tmp_path, status, expected, retry):
    out = _run_recap(tmp_path, {"status": status, "body": {"error": {"message": "kaputt"}}})
    assert expected in out["recap-state"] and ("Erneut versuchen" in out["recap-state"]) is retry


@needs_node
def test_period_answers_out_of_order_do_not_overwrite(tmp_path):
    out = _run(tmp_path, _FULL, append="""
      const el = document.getElementById("race"); const answers = [];
      const orig = global.fetch;
      global.fetch = (url) => url.includes("race") ? new Promise((r) => answers.push((v) =>
        r({ status: 200, ok: true, text: async () => JSON.stringify(v), json: async () => v }))) : orig(url);
      const draw = (e, d) => { e.innerHTML = d; };
      _statsLoad("race", "/race?1", draw); _statsLoad("race", "/race?2", draw);
      setTimeout(() => { answers[1]("neu"); answers[0]("alt"); }, 1);
      setTimeout(() => { global.probe = el.innerHTML; }, 12);
    """)
    assert out["probe"] == "neu"


@pytest.mark.asyncio
async def test_jump_links_point_to_existing_cards(client):
    html = (await client.get("/statistics")).text
    targets = re.findall(r'btn-pill" href="#([\w-]+)"', html)
    assert len(targets) == 5 and all(f'id="{t}"' in html for t in targets)


@needs_node
def test_profile_jump_links_point_to_existing_cards(tmp_path):
    profile = _run_recap(tmp_path, _RECAP)["recap-profile"]
    targets = re.findall(r'btn-pill" href="#([\w-]+)"', profile)
    assert len(targets) == 5 and all(f'id="{t}"' in profile for t in targets)
