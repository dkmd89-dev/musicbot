# -*- coding: utf-8 -*-
"""Artist-Detail (Tabs, Hero, Album-Karten, Track-Tabelle) — echtes JS-Verhalten.

Das reine String-Matching in test_control_center_ui.py prüft, dass die
richtigen IDs/Funktionsnamen im HTML vorkommen, aber NICHT, dass die
Album-Filter und Aktionen zur Laufzeit funktionieren (genau die Lücke, vor
der der Health-Dashboard-Vorfall e066b58 warnt: ein scheinbar korrektes
JS kann wegen eines falschen Render-/Event-Vertrags funktional kaputt
sein). Führt deshalb die echten Skripte `library_artist.js` und
`library_artist_overview.js` zusammen mit dem echten `common.js` unter Node
aus (DOM minimal gestubbt, identisches Muster wie
tests/test_health_page_layout_a.py) und prüft:

  - `renderArtistDetail()`: Hero (Untertitel, Health-Ring, offene Themen),
    Album-Karten (echte Alben aus body.albums + "Ohne Album"-Sammelgruppe für
    Singles), Reiter-Bereiche, sortierte Track-Tabelle.
  - Album-Filter per Klick (data-av-album-filter, Event-Delegation auf
    #artist-content - reines Re-Rendering aus dem geladenen Cache), Track-
    Suche, Admin-abhängige Bearbeiten-Aktionen.
  - Titel-Quick-Edit pro Track (befüllt title-edit-track-select/
    title-edit-new-title exakt wie der Track-Drawer-Pfad) und "Album
    bearbeiten" auf der Album-Karte (verifiziert das reale <select>-
    Options-Verhalten nach einer innerHTML-Zuweisung).

Ersetzt die Tests des früheren Master-Detail-Layouts (Album-Liste links,
Album-Detail rechts), das mit dem Tab-Redesign entfallen ist.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

CC = Path(__file__).resolve().parent.parent / "control_center"
COMMON_JS = CC / "static" / "common.js"
# CC-UI L1: Inline-Skript byte-identisch nach static/pages/ verschoben (U1).
ARTIST_JS = CC / "static" / "pages" / "library_artist.js"
# Seitenreihenfolge wie im Template: library_artist.js, dann das Overview-Skript.
ARTIST_OVERVIEW_JS = CC / "static" / "pages" / "library_artist_overview.js"
_NODE = shutil.which("node")

needs_node = pytest.mark.skipif(_NODE is None, reason="node nicht verfuegbar")



_HARNESS = r"""
const fs = require("fs");
const els = {};
const fetchCalls = [];

function mkEl(id) {
  const el = {
    id, className: "", textContent: "", value: "", hidden: false,
    disabled: false, dataset: {}, children: [], listeners: {}, options: [],
    _innerHTML: "",
    addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); },
    classList: { toggle() {}, contains: () => false, add() {}, remove() {} },
    // Minimaler <option value="...">-Parser: genuegt, damit
    // [...select.options].some(...) (siehe _quickEditAlbumField() in
    // library_artist_detail.html) nach einer innerHTML-Zuweisung
    // (_populateAlbumSelect()/_populateTrackSelect()) realistisch reagiert
    // - ohne eine vollstaendige DOM-Implementierung zu brauchen.
    querySelector: () => mkEl("_sub"), querySelectorAll: () => [], setAttribute() {},
    scrollIntoView() {}, focus() {},
  };
  Object.defineProperty(el, "innerHTML", {
    get() { return this._innerHTML; },
    set(html) {
      this._innerHTML = html;
      const re = /<option value="([^"]*)"/g;
      const opts = [];
      let m;
      while ((m = re.exec(html))) opts.push({ value: m[1].replace(/&amp;/g, "&").replace(/&quot;/g, '"') });
      this.options = opts;
    },
  });
  return el;
}
global.document = {
  getElementById: (id) => (els[id] = els[id] || mkEl(id)),
  querySelector: () => null,
  querySelectorAll: () => [],
  addEventListener() {},
};
global.window = { addEventListener() {}, alert() {}, confirm: () => true, prompt: () => "", location: { pathname: "/library/Bausa" } };

const scenario = JSON.parse(process.argv[3]);
global.fetch = async (url) => {
  if (url.indexOf("/auth/whoami") === -1) fetchCalls.push(url);
  const key = Object.keys(scenario.routes || {}).find((k) => url.indexOf(k) !== -1);
  if (!key) return { status: 404, ok: false, json: async () => ({}) };
  return { status: 200, ok: true, json: async () => scenario.routes[key] };
};

const src = fs.readFileSync(process.argv[2], "utf-8");
const api = new Function(src + "\nreturn { renderArtistDetail, renderMetadataEditPreview, " +
  "setAdmin: (v) => { _trackDrawerIsAdmin = v; } };")();

(async () => {
  for (const op of scenario.ops || []) {
    if (op.op === "call") {
      const args = (op.args || []).map((a) => (typeof a === "string" && a[0] === "@" ? document.getElementById(a.slice(1)) : a));
      await api[op.fn].apply(null, args);
    } else if (op.op === "admin") {
      api.setAdmin(op.value);
    } else if (op.op === "fire") {
      const closest = op.closest || {};
      // Mehrere Skripte duerfen auf demselben Element denselben Event abonnieren
      // (library_artist.js und library_artist_overview.js auf #artist-content).
      for (const fn of document.getElementById(op.id).listeners[op.type] || []) {
        fn({
          preventDefault() {},
          target: { closest: (sel) => closest[sel] || null, dataset: op.dataset || {}, value: op.value },
        });
      }
      await new Promise((r) => setImmediate(r));
    }
  }
  const out = { fetchCalls, els: {} };
  Object.keys(els).forEach((id) => {
    out.els[id] = { html: els[id].innerHTML, text: String(els[id].textContent), value: els[id].value, disabled: els[id].disabled, hidden: els[id].hidden };
  });
  process.stdout.write(JSON.stringify(out) + "\n", () => process.exit(0));
})().catch((e) => {
  process.stdout.write(JSON.stringify({ crash: String(e && e.stack || e) }) + "\n", () => process.exit(1));
});
"""


def _run(tmp_path: Path, scenario: dict) -> dict:
    script = tmp_path / "harness.js"
    script.write_text(_HARNESS, encoding="utf-8")
    combined = tmp_path / "common_plus_artist.js"
    combined.write_text(
        COMMON_JS.read_text(encoding="utf-8") + "\n" + ARTIST_JS.read_text(encoding="utf-8") + "\n"
        + ARTIST_OVERVIEW_JS.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    result = subprocess.run(
        [_NODE, str(script), str(combined), json.dumps(scenario)],
        capture_output=True, text=True, timeout=30, check=True,
    )
    out = json.loads(result.stdout.strip().splitlines()[-1])
    assert "crash" not in out, out.get("crash")
    return out


def _track(rel_path, *, album_directory, title=None, track_number=None, issue_codes=None):
    return {
        "relative_path": rel_path, "filename": rel_path.rsplit("/", 1)[-1],
        "artist": "Bausa", "title": title, "album": album_directory,
        "album_directory": album_directory, "album_artist": "Bausa", "genre": "Deutschrap",
        "year": 2020, "track_number": track_number, "disc_number": None,
        "mb_recording_id": None, "mb_release_id": None, "isrc": None,
        "extension": ".m4a", "issue_codes": issue_codes or [],
    }


def _body(**over):
    base = {
        "artist": "Bausa", "file_count": 3, "album_count": 1, "health_score": 92,
        "issue_codes": [], "generated_at": "2026-09-27T05:47:00", "stale": False,
        "albums": [{"artist": "Bausa", "album": "2020 - Powers", "file_count": 2,
                     "health_score": 96, "issue_codes": []}],
        "tracks": [
            _track("Bausa/2020 - Powers/01 - Powers.m4a", album_directory="2020 - Powers",
                   title="Powers", track_number=1, issue_codes=["META_TITLE_NOT_CLEAN"]),
            _track("Bausa/2020 - Powers/02 - Was Du Liebe nennst.m4a", album_directory="2020 - Powers",
                   title="Was Du Liebe nennst", track_number=2),
            _track("Bausa/Auf gute Freunde.m4a", album_directory=None, title="Auf gute Freunde"),
        ],
    }
    base.update(over)
    return base


# ─────────────────────────────────────────────────────────────────────────
# renderArtistDetail(): KPI-Kacheln, Album-Liste, Default-Auswahl
# ─────────────────────────────────────────────────────────────────────────


@needs_node
def test_render_hero_shows_counts_health_and_open_topics(tmp_path: Path) -> None:
    """Das Artist-Detail zeigt die Kennzahlen im Hero (Untertitel, Health-Ring,
    offene Themen) statt in KPI-Kacheln. Offene Themen = Vereinigung der
    Track-Codes, solange der aggregierte Report-Wert leer ist."""
    out = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderArtistDetail", "args": ["@artist-content", _body()]},
    ]})
    els = out["els"]
    assert els["artist-title"]["text"] == "Bausa"
    assert els["artist-subtitle"]["html"] == "3 Tracks · 1 Alben · 1 offenes Thema"
    assert "Health" in els["artist-health-card"]["html"] and "92" in els["artist-health-card"]["html"]
    assert "1 offenes Thema" in els["artist-topics-card"]["html"]
    assert els["artist-hero"]["hidden"] is False and els["artist-tabs"]["hidden"] is False


@needs_node
def test_render_hero_marks_stale_report_and_all_clear(tmp_path: Path) -> None:
    clean = _body(stale=True, tracks=[_track("Bausa/2020 - Powers/01 - Powers.m4a",
                                             album_directory="2020 - Powers", title="Powers", track_number=1)])
    out = _run(tmp_path, {"ops": [{"op": "call", "fn": "renderArtistDetail", "args": ["@artist-content", clean]}]})
    assert "nicht mehr aktuell" in out["els"]["artist-subtitle"]["html"]
    assert "keine offenen Themen" in out["els"]["artist-subtitle"]["html"]
    assert "Alles in Ordnung" in out["els"]["artist-topics-card"]["html"]


@needs_node
def test_render_lists_real_album_and_singles_group_as_cards(tmp_path: Path) -> None:
    """Alben (aus body.albums) plus "Ohne Album"-Sammelgruppe fuer Singles als
    Karten; jede Karte filtert per data-av-album-filter die Track-Tabelle."""
    out = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderArtistDetail", "args": ["@artist-content", _body()]},
    ]})
    html = out["els"]["artist-content"]["html"]
    # 2 Karten (Album + Singles), je einmal in der Übersicht und im Reiter "Alben"
    assert html.count('data-av-album-filter="') == 4
    assert 'data-av-album-filter="2020 - Powers"' in html and 'data-av-album-filter="__singles__"' in html
    assert "Ohne Album" in html and "Singles" in html
    assert "vollständig" in html  # Album ohne offene Themen
    # Fuenf Bereiche (Tabs): nur "Übersicht" ist anfangs nicht versteckt
    for pane in ("overview", "albums", "tracks", "genre", "dupes"):
        assert f'data-av-pane="{pane}"' in html
    assert '<section data-av-pane="albums" hidden>' in html


@needs_node
def test_album_card_shows_open_topics_and_edit_button_only_for_admins(tmp_path: Path) -> None:
    body = _body(albums=[{"artist": "Bausa", "album": "2020 - Powers", "file_count": 2,
                          "health_score": 70, "issue_codes": ["META_GENRE_MISSING"]}])
    anon = _run(tmp_path, {"ops": [{"op": "call", "fn": "renderArtistDetail", "args": ["@artist-content", body]}]})
    assert "1 Thema" in anon["els"]["artist-content"]["html"]
    assert "data-av-edit-album=" not in anon["els"]["artist-content"]["html"]
    admin = _run(tmp_path, {"ops": [
        {"op": "admin", "value": True},
        {"op": "call", "fn": "renderArtistDetail", "args": ["@artist-content", body]},
    ]})
    html = admin["els"]["artist-content"]["html"]
    assert 'data-av-edit-album="2020 - Powers"' in html
    # Die Singles-Gruppe hat keine Album-Bearbeitung (kein echtes Album)
    assert 'data-av-edit-album="__singles__"' not in html


@needs_node
def test_track_table_sorts_albums_first_singles_last_with_footer_count(tmp_path: Path) -> None:
    out = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderArtistDetail", "args": ["@artist-content", _body()]},
    ]})
    table = out["els"]["av-table-tracks"]["html"]
    assert table.index("Powers") < table.index("Was Du Liebe nennst") < table.index("Auf gute Freunde")
    assert "3 Tracks insgesamt" in table
    assert 'data-track-path="Bausa/2020 - Powers/01 - Powers.m4a"' in table


# ─────────────────────────────────────────────────────────────────────────
# Album-Filter per Klick (echte Event-Delegation auf #artist-content)
# ─────────────────────────────────────────────────────────────────────────


@needs_node
def test_clicking_singles_card_filters_tracks_to_singles_only(tmp_path: Path) -> None:
    out = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderArtistDetail", "args": ["@artist-content", _body()]},
        {"op": "fire", "id": "artist-content", "type": "click",
         "closest": {"[data-av-album-filter]": {"dataset": {"avAlbumFilter": "__singles__"}}}},
    ]})
    table = out["els"]["av-table-tracks"]["html"]
    assert "Auf gute Freunde" in table
    assert "Powers" not in table
    assert "1 Track von 3" in table


@needs_node
def test_clicking_another_album_card_switches_track_table(tmp_path: Path) -> None:
    body = _body(
        album_count=2,
        albums=[
            {"artist": "Bausa", "album": "2020 - Powers", "file_count": 2, "health_score": 96, "issue_codes": []},
            {"artist": "Bausa", "album": "2018 - Chants", "file_count": 1, "health_score": 100, "issue_codes": []},
        ],
        tracks=[
            _track("Bausa/2020 - Powers/01 - Powers.m4a", album_directory="2020 - Powers", title="Powers", track_number=1),
            _track("Bausa/2018 - Chants/01 - Endlich.m4a", album_directory="2018 - Chants", title="Endlich", track_number=1),
        ],
    )
    out = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderArtistDetail", "args": ["@artist-content", body]},
        {"op": "fire", "id": "artist-content", "type": "click",
         "closest": {"[data-av-album-filter]": {"dataset": {"avAlbumFilter": "2018 - Chants"}}}},
    ]})
    table = out["els"]["av-table-tracks"]["html"]
    assert "Endlich" in table and "Powers" not in table


@needs_node
def test_track_search_filters_by_title_and_resets_to_first_page(tmp_path: Path) -> None:
    out = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderArtistDetail", "args": ["@artist-content", _body()]},
        {"op": "fire", "id": "artist-content", "type": "input",
         "dataset": {"avSearch": "tracks"}, "value": "liebe"},
    ]})
    table = out["els"]["av-table-tracks"]["html"]
    assert "Was Du Liebe nennst" in table and "Auf gute Freunde" not in table
    # Die Suche in einer Tabelle laesst die andere (Übersicht) unveraendert
    assert "Auf gute Freunde" in out["els"]["av-table-overview"]["html"]


@needs_node
def test_track_search_without_hits_shows_empty_hint(tmp_path: Path) -> None:
    out = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderArtistDetail", "args": ["@artist-content", _body()]},
        {"op": "fire", "id": "artist-content", "type": "input",
         "dataset": {"avSearch": "tracks"}, "value": "zzz-nichts"},
    ]})
    assert "Keine passenden Tracks." in out["els"]["av-table-tracks"]["html"]


# ─────────────────────────────────────────────────────────────────────────
# Titel-Quick-Edit (Menue in der Track-Zeile, nur fuer Admins)
# ─────────────────────────────────────────────────────────────────────────


@needs_node
def test_quick_edit_title_is_offered_in_track_rows_only_for_admins(tmp_path: Path) -> None:
    anon = _run(tmp_path, {"ops": [{"op": "call", "fn": "renderArtistDetail", "args": ["@artist-content", _body()]}]})
    assert "data-quick-edit-title=" not in anon["els"]["av-table-tracks"]["html"]
    admin = _run(tmp_path, {"ops": [
        {"op": "admin", "value": True},
        {"op": "call", "fn": "renderArtistDetail", "args": ["@artist-content", _body()]},
    ]})
    assert 'data-quick-edit-title="Bausa/2020 - Powers/01 - Powers.m4a"' in admin["els"]["av-table-tracks"]["html"]


@needs_node
def test_quick_edit_title_button_prefills_title_form(tmp_path: Path) -> None:
    out = _run(tmp_path, {
        "routes": {"title-edit/preview": {"target_count": 0, "changed_count": 0, "outcomes": []}},
        "ops": [
            {"op": "call", "fn": "renderArtistDetail", "args": ["@artist-content", _body()]},
            {"op": "fire", "id": "artist-content", "type": "click",
             "closest": {"[data-quick-edit-title]": {"dataset": {"quickEditTitle": "Bausa/2020 - Powers/01 - Powers.m4a"}}}},
        ],
    })
    assert out["els"]["title-edit-track-select"]["value"] == "Bausa/2020 - Powers/01 - Powers.m4a"
    assert out["els"]["title-edit-new-title"]["value"] == "Powers"
    assert out["els"]["title-edit-execute-btn"]["disabled"] is True
    assert any("title-edit/preview" in u for u in out["fetchCalls"])


# ─────────────────────────────────────────────────────────────────────────
# "Album bearbeiten" auf der Album-Karte
# ─────────────────────────────────────────────────────────────────────────


@needs_node
def test_album_edit_button_preselects_the_viewed_album(tmp_path: Path) -> None:
    """Verifiziert das reale <select>-Verhalten nach _populateAlbumPickers()
    (innerHTML mit <option>-Tags) UND _quickEditAlbumField() zusammen -
    nicht nur, dass irgendeine Funktion aufgerufen wurde."""
    out = _run(tmp_path, {"ops": [
        {"op": "admin", "value": True},
        {"op": "call", "fn": "renderArtistDetail", "args": ["@artist-content", _body()]},
        {"op": "fire", "id": "artist-content", "type": "click",
         "closest": {"[data-av-edit-album]": {"dataset": {"avEditAlbum": "2020 - Powers"}}}},
    ]})
    assert out["els"]["album-edit-album-select"]["value"] == "2020 - Powers"


# ─────────────────────────────────────────────────────────────────────────
# renderMetadataEditPreview(): keine widersprüchlichen Statusmeldungen
# (Freigabe fix.txt 2026-09-27) - eine Zeile pro Panel darf nur EINEN
# eindeutigen Zustand aussagen: "wird geändert" ODER "wird übersprungen,
# weil <Grund>", nie "keine Änderung nötig" zusammen mit einem Grund, der
# gerade KEINEN No-Op belegt (z. B. Artist-Rename ist tag-wert-getrieben,
# executor.py::apply_artist_rename() - "Artist-Tag entspricht nicht dem
# gewaehlten Ausgangswert" bedeutet Wert-Mismatch, nicht Wert-Gleichheit).
# ─────────────────────────────────────────────────────────────────────────


def _skip_outcome(file, reason, *, status="SKIPPED"):
    return {"file": file, "status": status, "before": {}, "after": {}, "reason": reason}


@needs_node
def test_artist_rename_mismatch_shows_skip_not_noop(tmp_path: Path) -> None:
    """Konkreter Fall aus dem Screenshot: Artist-Tag "Apache", Zielwert
    "Apache 207" - passt der tatsaechliche ©ART-Tag nicht zum gewaehlten
    Ausgangswert, wird die Datei uebersprungen. Die Kopfzeile darf dafuer
    NICHT "keine Änderung nötig" sagen (das behauptet Wert-Gleichheit,
    das Gegenteil des tatsaechlichen Grundes)."""
    body = {
        "target_count": 1, "changed_count": 0,
        "outcomes": [_skip_outcome(
            "Apache/Song.m4a", "Artist-Tag entspricht nicht dem gewaehlten Ausgangswert",
        )],
    }
    out = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderMetadataEditPreview",
         "args": ["@artist-edit-content", body, "artist-edit-execute-btn"]},
    ]})
    html = out["els"]["artist-edit-content"]["html"]
    assert "keine Änderung nötig" not in html
    assert "wird übersprungen" in html
    assert "Artist-Tag entspricht nicht dem gewaehlten Ausgangswert" in html
    assert out["els"]["artist-edit-execute-btn"]["disabled"] is True


@needs_node
def test_title_edit_genuine_noop_keeps_keine_aenderung_noetig(tmp_path: Path) -> None:
    """Titel-Tag "Nur mich -", Zielwert "Nur mich": stimmt der tatsaechlich
    gelesene ©nam-Tag exakt mit dem Zielwert ueberein (executor.py::
    apply_title_edit()s einzige Skip-Begruendung "bereits korrekt"), bleibt
    "keine Änderung nötig" - hier IST das die zutreffende, eindeutige
    Aussage (kein Widerspruch, da nur dieser eine Grund vorliegt)."""
    body = {
        "target_count": 1, "changed_count": 0,
        "outcomes": [_skip_outcome("Nur mich -.m4a", "bereits korrekt")],
    }
    out = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderMetadataEditPreview",
         "args": ["@title-edit-content", body, "title-edit-execute-btn"]},
    ]})
    html = out["els"]["title-edit-content"]["html"]
    assert "keine Änderung nötig" in html
    assert "wird übersprungen" not in html
    assert "bereits korrekt" in html
    assert out["els"]["title-edit-execute-btn"]["disabled"] is True


@needs_node
def test_title_edit_real_change_still_shows_wird_geaendert(tmp_path: Path) -> None:
    """Regressionsschutz: der eigentliche Aenderungsfall (DRY_RUN, echter
    Diff) darf durch die Skip-Text-Unterscheidung oben nicht beeinflusst
    werden - "Nur mich -" -> "Nur mich" muss weiterhin normal als
    aktivierbare Aenderung angezeigt werden, wenn der Tag tatsaechlich
    abweicht."""
    body = {
        "target_count": 1, "changed_count": 1,
        "outcomes": [{
            "file": "Nur mich -.m4a", "status": "DRY_RUN",
            "before": {"title": "Nur mich -"}, "after": {"title": "Nur mich"},
            "reason": None,
        }],
    }
    out = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderMetadataEditPreview",
         "args": ["@title-edit-content", body, "title-edit-execute-btn"]},
    ]})
    html = out["els"]["title-edit-content"]["html"]
    assert "werden geändert" in html
    assert "Nur mich -" in html and "Nur mich" in html
    assert out["els"]["title-edit-execute-btn"]["disabled"] is False


@needs_node
def test_safety_skip_also_shown_as_wird_uebersprungen(tmp_path: Path) -> None:
    """Ein Safety-Skip (z. B. Symlink) ist ebenfalls kein No-Op - auch
    hier darf die Kopfzeile nicht "keine Änderung nötig" behaupten."""
    body = {
        "target_count": 1, "changed_count": 0,
        "outcomes": [_skip_outcome("Album/Song.m4a", "Safety: Symlink")],
    }
    out = _run(tmp_path, {"ops": [
        {"op": "call", "fn": "renderMetadataEditPreview",
         "args": ["@album-edit-content", body, "album-edit-execute-btn"]},
    ]})
    html = out["els"]["album-edit-content"]["html"]
    assert "keine Änderung nötig" not in html
    assert "wird übersprungen" in html
    assert "Safety: Symlink" in html
