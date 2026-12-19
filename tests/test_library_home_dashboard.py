# -*- coding: utf-8 -*-
"""Library-Startseite (library.js) — echtes JS-Verhalten.

Das echte `library.js` laeuft zusammen mit dem echten `common.js` unter Node
(DOM/fetch minimal gestubbt, identisches Muster wie
tests/test_health_page_layout_a.py). Abgedeckt, im Stand von Library L2
("Metadaten-Werkstatt"):

  - Artists-Tabelle: progressive Anzeige (`_ARTISTS_PAGE_SIZE`, "Weitere
    laden"), Health-Spalte als Fortschrittsbalken in Statusfarbe, eindeutige
    hrefs/Tooltips bei aehnlichen Artist-Namen.
  - KPI-Kacheln (`loadLibraryKpis`): Artists/Tracks/Alben, Health-Score,
    letzter Scan; Kacheln verborgen ohne gecachten Report.
  - Health-Trend und Sparkline (`loadLibraryHealthTrend`).
  - Filter-Chips (`_renderArtistFilterChips`): Anzahl je Thema.

Entfallen mit L2 (bewusst entfernte Funktionen, keine Tests mehr):
`_renderLibraryHealthSnapshot`, `_renderLibraryAttention`,
`loadLibraryHealthSparkline`. Die Attention-Karte wurde durch die
Filter-Chips abgeloest; deren Tests ersetzen sie.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

CC = Path(__file__).resolve().parent.parent / "control_center"
COMMON_JS = CC / "static" / "common.js"
# CC-UI L1: Inline-Skript byte-identisch nach static/pages/ verschoben (U1).
LIBRARY_JS = CC / "static" / "pages" / "library.js"
_NODE = shutil.which("node")

needs_node = pytest.mark.skipif(_NODE is None, reason="node nicht verfuegbar")



_HARNESS = r"""
const fs = require("fs");
const els = {};
const fetchCalls = [];
function mkEl(id) {
  const el = {
    id, innerHTML: "", className: "", textContent: "", value: "", hidden: false,
    disabled: false, dataset: {}, children: [], listeners: {},
    addEventListener(type, fn) { this.listeners[type] = fn; },
    classList: { toggle() {}, contains: () => false, add() {}, remove() {} },
    // Minimaler Stub: library.html's _renderArtistsOverviewList() ruft
    // el.querySelector("table") -> ?.querySelector("tbody") auf, um
    // Klick-/Tastatur-Listener an die Zeilen zu haengen. Fuer diese Tests
    // (Fokus: Pagination-/Health-/Attention-Logik) genuegt ein generisches
    // Kettenglied, das nicht abstuerzt - die reale Zeilen-Klick-Navigation
    // ist unveraendert und nicht Teil dieser Aenderung.
    querySelector: () => mkEl("_sub"), querySelectorAll: () => [], setAttribute() {},
  };
  return el;
}
global.document = {
  getElementById: (id) => (els[id] = els[id] || mkEl(id)),
  querySelector: () => null,
  querySelectorAll: () => [],
  addEventListener() {},
};
global.window = { addEventListener() {}, alert() {}, confirm: () => true, prompt: () => "" };

const scenario = JSON.parse(process.argv[3]);
global.fetch = async (url) => {
  if (url.indexOf("/auth/whoami") === -1) fetchCalls.push(url);
  const key = Object.keys(scenario.routes || {}).find((k) => url.indexOf(k) !== -1);
  // ccApi (common.js) liest die Antwort per res.text() und parst selbst.
  if (!key) return { status: 404, ok: false, text: async () => "{}", json: async () => ({}) };
  return {
    status: 200, ok: true,
    text: async () => JSON.stringify(scenario.routes[key]),
    json: async () => scenario.routes[key],
  };
};

const src = fs.readFileSync(process.argv[2], "utf-8");
const api = new Function(src + "\nreturn { renderArtistsOverview, loadLibraryHealthTrend, " +
  "_renderLibraryHealthTrend, loadLibraryKpis };")();

(async () => {
  for (const op of scenario.ops || []) {
    if (op.op === "call") {
      const args = (op.args || []).map((a) => (typeof a === "string" && a[0] === "@" ? document.getElementById(a.slice(1)) : a));
      await api[op.fn].apply(null, args);
      await new Promise((r) => setImmediate(r));  // ungewartete Folge-Loads (z. B. Trend aus loadLibraryKpis)
      await new Promise((r) => setImmediate(r));
    } else if (op.op === "set") {
      document.getElementById(op.id)[op.prop] = op.value;
    } else if (op.op === "fire") {
      document.getElementById(op.id).listeners[op.type]({ target: { closest: () => null } });
      await new Promise((r) => setImmediate(r));
    }
  }
  const out = { fetchCalls, els: {} };
  Object.keys(els).forEach((id) => {
    out.els[id] = { html: els[id].innerHTML, text: els[id].textContent, hidden: els[id].hidden };
  });
  process.stdout.write(JSON.stringify(out) + "\n", () => process.exit(0));
})().catch((e) => {
  process.stdout.write(JSON.stringify({ crash: String(e && e.stack || e) }) + "\n", () => process.exit(1));
});
"""


def _run(tmp_path: Path, scenario: dict) -> dict:
    script = tmp_path / "harness.js"
    script.write_text(_HARNESS, encoding="utf-8")
    combined = tmp_path / "common_plus_library.js"
    combined.write_text(
        COMMON_JS.read_text(encoding="utf-8") + "\n" + LIBRARY_JS.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    result = subprocess.run(
        [_NODE, str(script), str(combined), json.dumps(scenario)],
        capture_output=True, text=True, timeout=30, check=True,
    )
    out = json.loads(result.stdout.strip().splitlines()[-1])
    assert "crash" not in out, out.get("crash")
    return out


def _artists(n: int, *, health_score=100) -> list:
    return [
        {"artist": f"Artist{i:02d}", "file_count": i + 1, "album_count": 1, "health_score": health_score}
        for i in range(n)
    ]


# ─────────────────────────────────────────────────────────────────────────
# Artists-Tabelle: progressive Anzeige ("Weitere laden")
# ─────────────────────────────────────────────────────────────────────────


@needs_node
def test_artists_overview_paginates_and_load_more_reveals_rest(tmp_path: Path) -> None:
    out = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderArtistsOverview", "args": ["@artists-overview-content",
                                                                {"artists": _artists(20), "stale": False}]},
    ]})
    html = out["els"]["artists-overview-content"]["html"]
    assert html.count('class="artist-row"') == 15  # _ARTISTS_PAGE_SIZE
    assert "15 von 20 Artists" in html
    assert 'id="artists-load-more-btn"' in html

    out2 = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderArtistsOverview", "args": ["@artists-overview-content",
                                                                {"artists": _artists(20), "stale": False}]},
        {"op": "fire", "id": "artists-load-more-btn", "type": "click"},
    ]})
    html2 = out2["els"]["artists-overview-content"]["html"]
    assert html2.count('class="artist-row"') == 20
    assert 'id="artists-load-more-btn"' not in html2  # alle geladen -> kein Button mehr


@needs_node
def test_artists_overview_under_page_size_shows_no_load_more_button(tmp_path: Path) -> None:
    out = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderArtistsOverview", "args": ["@artists-overview-content",
                                                                {"artists": _artists(5), "stale": False}]},
    ]})
    html = out["els"]["artists-overview-content"]["html"]
    assert html.count('class="artist-row"') == 5
    assert 'id="artists-load-more-btn"' not in html


@needs_node
def test_artists_overview_health_column_uses_progress_bar_with_status_color(tmp_path: Path) -> None:
    """Library L2 (Metadaten-Werkstatt): die Health-Spalte zeigt einen
    Fortschrittsbalken mit Score-Zahl; Farbe ueber _healthColorForScore
    (>= 70 gruen, >= 50 gelb, sonst rot). Abgeloest: Punkt (.dot-ok/-warn/-error)."""
    out = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderArtistsOverview", "args": ["@artists-overview-content",
                                                                {"artists": [
                                                                    {"artist": "Good", "file_count": 1, "album_count": 0, "health_score": 100},
                                                                    {"artist": "Mid", "file_count": 1, "album_count": 0, "health_score": 60},
                                                                    {"artist": "Bad", "file_count": 1, "album_count": 0, "health_score": 40},
                                                                ], "stale": False}]},
    ]})
    html = out["els"]["artists-overview-content"]["html"]
    assert 'class="progress-bar bg-green" style="width: 100%"' in html
    assert 'class="progress-bar bg-yellow" style="width: 60%"' in html
    assert 'class="progress-bar bg-red" style="width: 40%"' in html
    assert "dot-ok" not in html and "bg-green-lt" not in html  # alte Punkt-/Pillen-Klassen sind weg


# ─────────────────────────────────────────────────────────────────────────
# KPI-Kacheln: Letzter Scan, Health-Score, Trend, Sparkline
# (Library L2: ersetzt Health-Karte/Snapshot und die Attention-Karte)
# ─────────────────────────────────────────────────────────────────────────


@needs_node
def test_kpi_tiles_show_counts_health_score_and_last_scan(tmp_path: Path) -> None:
    out = _run(tmp_path, {
        "routes": {
            "health/cached": {
                "library": {"files": 501, "artists": 42, "albums": 59},
                "health": {"score": 99.9, "status": "EXCELLENT"},
                "scan": {"completed_at": "2020-09-27T05:47:00"},
            },
            "score-history": {"entries": []},
        },
        "ops": [{"op": "call", "fn": "loadLibraryKpis"}],
    })
    els = out["els"]
    # Der Stub gibt textContent unveraendert zurueck (die Seite setzt Zahlen).
    assert str(els["library-kpi-artists"]["text"]) == "42"
    assert str(els["library-kpi-tracks"]["text"]) == "501"
    assert str(els["library-kpi-albums"]["text"]) == "59"
    assert str(els["library-kpi-health"]["text"]) == "99.9"
    assert els["library-kpi-tiles"]["hidden"] is False
    # Aelterer Scan: absolutes Datum + Uhrzeit (Heute/Gestern nur bei frischem Scan)
    assert els["library-last-scan-inline"]["text"] == "27.09.2020 05:47"


@needs_node
def test_kpi_tiles_without_scan_show_dash_for_last_scan(tmp_path: Path) -> None:
    out = _run(tmp_path, {
        "routes": {
            "health/cached": {
                "library": {"files": 1, "artists": 1, "albums": 1},
                "health": {},
                "scan": {},
            },
            "score-history": {"entries": []},
        },
        "ops": [{"op": "call", "fn": "loadLibraryKpis"}],
    })
    assert out["els"]["library-last-scan-inline"]["text"] == "–"
    assert out["els"]["library-kpi-health"]["text"] == "–"


@needs_node
def test_kpi_tiles_hidden_when_no_cached_report(tmp_path: Path) -> None:
    out = _run(tmp_path, {"routes": {}, "ops": [{"op": "call", "fn": "loadLibraryKpis"}]})
    assert out["els"]["library-kpi-tiles"]["hidden"] is True


@needs_node
def test_health_trend_shows_positive_delta_between_first_and_last_scored_entry(tmp_path: Path) -> None:
    out = _run(tmp_path, {
        "routes": {"score-history": {"entries": [
            {"score": 91.2, "status": "GOOD", "timestamp": "2026-09-20T10:00:00"},
            {"score": 91.5, "status": "GOOD", "timestamp": "2026-09-27T05:47:00"},
        ]}},
        "ops": [{"op": "call", "fn": "loadLibraryHealthTrend"}],
    })
    html = out["els"]["library-kpi-health-trend"]["html"]
    assert "text-success" in html and "+0.3" in html


@needs_node
def test_health_trend_shows_negative_delta(tmp_path: Path) -> None:
    out = _run(tmp_path, {
        "routes": {"score-history": {"entries": [
            {"score": 95.0, "status": "EXCELLENT", "timestamp": "2026-09-20T10:00:00"},
            {"score": 92.0, "status": "GOOD", "timestamp": "2026-09-27T05:47:00"},
        ]}},
        "ops": [{"op": "call", "fn": "loadLibraryHealthTrend"}],
    })
    html = out["els"]["library-kpi-health-trend"]["html"]
    assert "text-danger" in html and "-3" in html


@needs_node
def test_health_trend_unchanged_shows_plusminus_zero(tmp_path: Path) -> None:
    out = _run(tmp_path, {
        "routes": {"score-history": {"entries": [
            {"score": 90.0, "status": "GOOD", "timestamp": "2026-09-20T10:00:00"},
            {"score": 90.0, "status": "GOOD", "timestamp": "2026-09-27T05:47:00"},
        ]}},
        "ops": [{"op": "call", "fn": "loadLibraryHealthTrend"}],
    })
    html = out["els"]["library-kpi-health-trend"]["html"]
    assert "text-secondary" in html and "±0" in html


@needs_node
def test_health_trend_hidden_with_fewer_than_two_scored_entries(tmp_path: Path) -> None:
    out = _run(tmp_path, {
        "routes": {"score-history": {"entries": [
            {"score": 90.0, "status": "GOOD", "timestamp": "2026-09-27T05:47:00"},
        ]}},
        "ops": [{"op": "call", "fn": "loadLibraryHealthTrend"}],
    })
    assert out["els"]["library-kpi-health-trend"]["text"] == ""


@needs_node
def test_health_sparkline_renders_into_own_placeholder(tmp_path: Path) -> None:
    out = _run(tmp_path, {
        "routes": {"score-history": {"entries": [
            {"score": 90.0, "status": "GOOD", "timestamp": "2026-09-20T10:00:00"},
            {"score": 93.0, "status": "GOOD", "timestamp": "2026-09-27T05:47:00"},
        ]}},
        "ops": [{"op": "call", "fn": "loadLibraryHealthTrend"}],
    })
    assert "<svg" in out["els"]["library-health-sparkline"]["html"]


@needs_node
def test_health_sparkline_empty_history_renders_nothing(tmp_path: Path) -> None:
    out = _run(tmp_path, {
        "routes": {"score-history": {"entries": []}},
        "ops": [{"op": "call", "fn": "loadLibraryHealthTrend"}],
    })
    assert out["els"].get("library-health-sparkline", {"html": ""})["html"] == ""


# ─────────────────────────────────────────────────────────────────────────
# Filter-Chips (Library L2): loesen die Attention-Karte ab - Anzahl je Thema
# ─────────────────────────────────────────────────────────────────────────


def _chip_run(tmp_path: Path, artists: list) -> str:
    out = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderArtistsOverview", "args": ["@artists-overview-content",
                                                                {"artists": artists, "stale": False}]},
    ]})
    return out["els"]["artist-filter-chips"]["html"]


@needs_node
def test_filter_chips_show_counts_for_all_and_open_topics(tmp_path: Path) -> None:
    html = _chip_run(tmp_path, [
        {"artist": "A", "file_count": 1, "album_count": 1, "health_score": 90, "issue_codes": ["LYRICS_MISSING"]},
        {"artist": "B", "file_count": 1, "album_count": 1, "health_score": 90, "issue_codes": []},
        {"artist": "C", "file_count": 1, "album_count": 1, "health_score": 90},
    ])
    assert 'data-issue="">Alle <span class="badge bg-white-lt ms-1">3</span>' in html
    assert 'data-issue="__any">Offene Themen <span class="badge bg-white-lt ms-1">1</span>' in html


@needs_node
def test_filter_chips_category_groups_always_visible_even_with_zero_hits(tmp_path: Path) -> None:
    """Die vier festen Kategorien (Genre, Cover, Lyrics, MusicBrainz) bleiben
    sichtbar, auch wenn kein Artist betroffen ist (dann ohne Zaehl-Badge)."""
    html = _chip_run(tmp_path, [
        {"artist": "A", "file_count": 1, "album_count": 1, "health_score": 100, "issue_codes": []},
    ])
    for group in ("genre", "cover", "lyrics", "musicbrainz"):
        assert f'data-issue="{group}"' in html
    assert 'data-issue="genre">Genre</button>' in html


@needs_node
def test_filter_chips_musicbrainz_group_counts_artist_once_for_both_codes(tmp_path: Path) -> None:
    html = _chip_run(tmp_path, [
        {"artist": "A", "file_count": 1, "album_count": 1, "health_score": 80,
         "issue_codes": ["META_MB_RECORDING_MISSING", "META_MB_RELEASE_MISSING"]},
    ])
    assert 'data-issue="musicbrainz">MusicBrainz <span class="badge bg-white-lt ms-1">1</span>' in html


@needs_node
def test_filter_chips_ungrouped_codes_sorted_by_count_then_label(tmp_path: Path) -> None:
    """Nicht gebuendelte Codes folgen nach den Gruppen, haeufigster zuerst,
    mit Klartext-Label aus _ISSUE_LABELS (common.js)."""
    html = _chip_run(tmp_path, [
        {"artist": "A", "file_count": 1, "album_count": 1, "health_score": 70, "issue_codes": ["AUDIO_LOW_BITRATE", "AUDIO_CORRUPT"]},
        {"artist": "B", "file_count": 1, "album_count": 1, "health_score": 70, "issue_codes": ["AUDIO_LOW_BITRATE"]},
    ])
    low = html.find("Bitrate niedrig")
    corrupt = html.find("Audio-Datei beschädigt")
    assert low != -1 and corrupt != -1
    assert low < corrupt  # AUDIO_LOW_BITRATE (2 Artists) vor AUDIO_CORRUPT (1 Artist)
    assert 'data-issue="AUDIO_LOW_BITRATE">Bitrate niedrig <span class="badge bg-white-lt ms-1">2</span>' in html


@needs_node
def test_similarly_named_artist_rows_get_distinct_hrefs_and_tooltips(tmp_path: Path) -> None:
    """Freigabe fix.txt 2026-09-27: bei aehnlichen/nahezu gleichen Artist-
    Namen (hier: ein Name mit unsichtbarem Trailing-Space, der beim
    HTML-Rendering visuell verschwindet) muss jede Zeile trotzdem
    eindeutig einem Verzeichnis zuzuordnen sein. `a.artist` ist bereits
    der stabile, verzeichnisbasierte Schluessel (services/library_health/
    scoring.py, artist_directory) - jede Zeile bekommt deshalb zusaetzlich
    ein `title`-Attribut mit dem exakten Wert (Tooltip deckt Whitespace-
    /Aehnlichkeits-Unterschiede auf, die der sichtbare Zeilentext allein
    nicht zeigt)."""
    out = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderArtistsOverview", "args": ["@artists-overview-content",
                                                                {"artists": [
                                                                    {"artist": "Apache", "file_count": 3, "album_count": 1, "health_score": 90},
                                                                    {"artist": "Apache ", "file_count": 2, "album_count": 1, "health_score": 90},
                                                                ], "stale": False}]},
    ]})
    html = out["els"]["artists-overview-content"]["html"]
    assert html.count('class="artist-row"') == 2
    assert 'title="Apache"' in html
    assert 'title="Apache "' in html
    assert "/library/Apache" in html
    assert "/library/Apache%20" in html  # encodeURIComponent(a.artist) - Trailing-Space bleibt im href erhalten
