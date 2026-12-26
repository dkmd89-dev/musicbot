# -*- coding: utf-8 -*-
"""Verhalten der Verwaltungslisten (Artist-Genres, Artist-Identität, Auto Learn,
Konsistenzprüfung): Die echten Seitenskripte laufen mit common.js und
mapping_list.js in node gegen einen kleinen Fake-DOM und eine Fake-API."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "control_center" / "static"
_NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(_NODE is None, reason="node nicht verfuegbar")

_HARNESS = r"""
const fs = require("fs");
const [files, scenarioJson] = process.argv.slice(1);
const sc = JSON.parse(scenarioJson);
const els = {}, toastEls = [], toasts = [], calls = [], confirms = [], prompts = [], docListeners = {}, focused = [];
const tick = () => new Promise((r) => setTimeout(r, 0));
function mkEl(id) {
  const kids = {}, listeners = {};
  const el = {
    id, hidden: false, disabled: false, textContent: "", innerHTML: "", value: "", className: "", style: {},
    dataset: id === "mapping-checks-content" ? { checkTab: sc.tab || "consistency" } : id === "mapping-audit-open" ? { areas: sc.areas || "" } : id === "mapping-restart-banner" ? { files: sc.files || "" } : {},
    classList: { add() {}, remove() {}, toggle() {}, contains: () => false }, setAttribute() {}, getAttribute() {}, focus() { focused.push(id); }, remove() {},
    // Ein Teil existiert genau so lange, wie sein Attribut im gezeichneten HTML steht.
    querySelector(sel) {
      if (sel === "button") return mkEl("button");
      const attr = sel.replace(/^\[|\]$/g, "");
      return el.innerHTML.includes(attr) ? (kids[attr] = kids[attr] || mkEl(attr)) : null;
    },
    querySelectorAll: () => [],
    addEventListener(t, f) { (listeners[t] = listeners[t] || []).push(f); },
    appendChild(child) { toastEls.push(child); toasts.push(child.innerHTML); },
    async fire(type, target) { for (const f of listeners[type] || []) f({ target, preventDefault() {} }); for (let i = 0; i < 12; i += 1) await tick(); },
  };
  return el;
}
global.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
global.document = {
  querySelector: () => null, querySelectorAll: () => [], getElementById: (id) => (els[id] = els[id] || mkEl(id)),
  createElement: () => mkEl("created"), addEventListener(t, f) { (docListeners[t] = docListeners[t] || []).push(f); }, documentElement: { getAttribute: () => "dark", setAttribute() {} },
  body: { appendChild() {}, classList: { toggle() {}, remove() {}, contains: () => false } },
};
global.window = { addEventListener() {}, location: { pathname: "/", search: sc.search || "" }, confirm: (text) => { confirms.push(text); return sc.confirm !== false; },
  prompt: (text) => { prompts.push(text); return sc.prompt === undefined ? "" : sc.prompt; } };
// Im Browser sind diese Eigenschaften von window zugleich globale Namen.
for (const name of ["ccList", "ccGenreSolutions"]) Object.defineProperty(global, name, { get: () => window[name] });
global.fetch = async (url, opts) => {
  const method = (opts && opts.method) || "GET";
  calls.push({ call: method + " " + url, body: opts && opts.body ? JSON.parse(opts.body) : null });
  const queue = sc.responses[method + " " + url.split("?")[0]];
  const r = !queue ? { status: 500, body: { error: { message: "unerwartet " + method + " " + url } } }
    : Array.isArray(queue) ? (queue.length > 1 ? queue.shift() : queue[0]) : queue;
  const text = JSON.stringify(r.body);
  return { status: r.status, ok: r.status < 300, text: async () => text, json: async () => r.body };
};
// Klick auf ein Element mit data-Attributen; closest() trifft nur vorhandene Attribute.
const target = (dataset) => ({ dataset, closest(sel) {
  const name = sel.replace(/^\[data-|\]$/g, "").replace(/-([a-z])/g, (_m, c) => c.toUpperCase());
  return name in dataset ? this : null; } });
(async () => {
  new Function(files.split(",").map((f) => fs.readFileSync(f, "utf-8")).join("\n"))();
  for (let i = 0; i < 12; i += 1) await tick();
  const content = document.getElementById(sc.content);
  const act = (action, key) => content.fire("click", target({ listAction: action, key }));
  const pill = (value) => content.fire("click", target({ listPill: value }));
  const remove = () => els["list-panel-remove"].fire("click", {});
  const save = () => els["list-panel-form"].fire("submit", {});
  // Knopf im jüngsten Toast, der einen hat (z. B. „Rückgängig“).
  const toastAction = async () => { const el = toastEls.filter((t) => t.innerHTML.includes("data-toast-action")).pop(); await el.querySelector("[data-toast-action]").fire("click", {}); };
  const set = (id, value) => { document.getElementById(id).value = value; };
  const part = (name) => content.querySelector(`[data-part="${name}"]`);
  const input = (dataset, value) => content.fire(dataset.filter ? "change" : "input", { dataset, value });
  await eval(`(async () => { ${sc.steps || ""} })()`);
  const text = (name) => { const p = part(name); return p ? p.innerHTML || p.textContent : ""; };
  // Toast-Timer nicht abwarten.
  process.stdout.write(JSON.stringify({ content: content.innerHTML, body: text("body"), count: text("count"), pills: text("pills"), notice: text("notice"), foot: text("foot"),
    table: (els["mapping-checks-table"] || {}).innerHTML || "",
    panel: (els["list-panel-body"] || {}).innerHTML || "", toasts, calls, confirms, prompts, focused }), () => process.exit(0));
})().catch((e) => { console.error(e); process.exit(1); });
"""

_WHOAMI = {"status": 200, "body": {"user_id": 1, "access_level": "OWNER"}}
_CONFLICT = {"status": 409, "body": {"error": {"code": "LEARN_GENRE_CONFLICT", "message": "geändert"}}}
_LG = "/api/v1/admin/mapping-checks/learn-genre"
_AM = "/api/v1/admin/artist-mapping/overrides"
_CP = "/api/v1/admin/artist-mapping/case-preserve"
_AL = "/api/v1/admin/auto-learn"
_AG = "/api/v1/library/artists"


def ok(body):
    return {"status": 200, "body": body}


def _learn(primary="Pop", etag="e1", **extra):
    return ok({"total": 3, "counts": {"OBSERVED": 1, "LEARNED": 1, "CONFIRMED": 1}, "etag": etag, "results": [
        {"artist": "Anna <b>", "confidence": "OBSERVED", "primary": primary, "secondary": ["Indie"], "sources": [],
         "observations": 1, "observation_log": []},
        {"artist": "Bela", "confidence": "LEARNED", "primary": "Rock", "secondary": [], "sources": [], "observations": 3,
         "observation_log": []}], **extra})


def _run(scripts, content, responses, steps="", **extra):
    files = [STATIC / "common.js", STATIC / "pages" / "mapping_list.js", *(STATIC / "pages" / s for s in scripts)]
    scenario = {"content": content, "steps": steps, "responses": {"GET /api/v1/auth/whoami": _WHOAMI, **responses}, **extra}
    r = subprocess.run([_NODE, "-e", _HARNESS, ",".join(map(str, files)), json.dumps(scenario)],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def _genre(responses, steps="", **extra):
    return _run(["auto_learn_genre.js"], "auto-learn-content", responses, steps, **extra)


def _writes(out):
    return [c for c in out["calls"] if not c["call"].startswith("GET")]


def _reads(out, path):
    return sum(c["call"] == f"GET {path}" for c in out["calls"])


# ── Darstellung ──────────────────────────────────────────────────────────


def test_list_shows_status_counts_and_escapes_names():
    out = _genre({f"GET {_LG}": _learn()})
    assert "Anna &lt;b&gt;" in out["body"] and "Anna <b>" not in out["body"]
    assert "OBSERVED" in out["body"] and "LEARNED" in out["body"]
    # CONFIRMED wird gezählt, steht aber nicht in der Liste.
    assert "1 CONFIRMED abgeschlossen" in out["foot"] and "CONFIRMED" not in out["body"]


def test_entries_to_review_come_first_and_are_marked():
    data = _learn()
    data["body"]["results"].reverse()
    body = _genre({f"GET {_LG}": data}, 'await pill("");')["body"]
    assert body.index("Anna") < body.index("Bela") and body.count("cc-list-todo") == 1
    assert "Als gelernt" in body and "Bestätigen" not in body


def test_only_observed_entries_offer_promotion():
    body = _genre({f"GET {_LG}": _learn()}, 'await pill("");')["body"]
    anna, bela = body.split("<strong>Bela</strong>")
    assert 'data-list-action="promote"' in anna and 'data-list-action="promote"' not in bela
    for row in (anna, bela):
        assert 'data-list-action="transfer"' in row and 'data-list-action="edit"' in row


def test_filter_and_search_narrow_the_list_without_requests():
    out = _genre({f"GET {_LG}": _learn()}, 'await pill("LEARNED");')
    assert "Bela" in out["body"] and "Anna" not in out["body"] and out["count"] == "1 von 2 Einträgen"
    # Die Anzahl am Knopf bleibt die des Gesamtbestands.
    assert "Alle <strong>2</strong>" in out["pills"] and "Zu prüfen <strong>1</strong>" in out["pills"]
    out = _genre({f"GET {_LG}": _learn()}, 'await input({ part: "search" }, "indie");')
    assert "Anna" in out["body"] and "Bela" not in out["body"] and _reads(out, _LG) == 1


def test_direct_link_prefills_the_search():
    out = _genre({f"GET {_LG}": _learn()}, search="?q=Bela")
    assert "Bela" in out["body"] and "Anna" not in out["body"] and 'value="Bela"' in out["content"]


def _entry(name, value, *warnings, same=False):
    return {"name": name, "value": value, "warnings": list(warnings), "peer": None, "same_name": same}


def _names(count):
    return ok({"total": count, "filename": "x", "etag": "e", "results": [_entry(f"name {n:02d}", "X") for n in range(count)]})


def _overrides(entries, steps="", **responses):
    return _run(["artist_mapping_common.js", "artist_overrides.js"], "artist-mapping-content",
                {f"GET {_AM}": ok({"total": len(entries), "filename": "x", "etag": "e", "results": entries}), **responses}, steps)


def test_long_lists_are_paged():
    rows = [{"raw": f"name {n:02d}", "canonical": "X", "warnings": []} for n in range(60)]
    out = _run(["auto_learn_aliases.js"], "auto-learn-content",
               {f"GET {_AL}/artist-aliases": ok({"total": 60, "etag": "e", "results": rows})},
               'await content.fire("click", target({ listPage: "3" }));')
    assert out["body"].count("<tr>") == 11 and "name 59" in out["body"]  # Kopfzeile + 10
    assert "51–60 von 60" in out["foot"]


# ── Auto Learn als Prüfliste ─────────────────────────────────────────────

_PROFILE = "/api/v1/admin/mapping-checks/artist-profile"
_LEARNED_SOURCE = {"filename": "auto_learned_genre.json", "name": "Anna", "detail": "OBSERVED: Pop"}


def _featured(name, status, observations=1):
    return {"artist": name, "canonical": name, "status": status, "observations": observations, "primary_artists": ["P"],
            "sources": [], "last_observed_track": "", "manual_floor": None}


def _featured_page(items, steps=""):
    return _run(["auto_learn_featured.js"], "auto-learn-content",
                {f"GET {_AL}/featured-artists": ok({"total": len(items), "etag": "e", "results": items})}, steps)


def test_learn_genre_opens_on_entries_to_review_and_names_the_next_step():
    out = _genre({f"GET {_LG}": _learn()})
    assert "Anna" in out["body"] and "Bela" not in out["body"]
    assert "Nächster Schritt: Anna &lt;b&gt;" in out["notice"] and 'data-list-action="edit"' in out["notice"]


def test_nothing_to_review_offers_the_full_list():
    out = _featured_page([_featured("Alt", "LEARNED")])
    assert "Nichts zu prüfen" in out["notice"] and "Alle anzeigen" in out["body"]


def test_completed_entries_are_collapsed_until_narrowed():
    items = [_featured("Neu", "OBSERVED"), _featured("Alt", "LEARNED"), _featured("Fix", "CONFIRMED")]
    body = _featured_page(items, 'await pill("");')["body"]
    assert body.index("Zu prüfen") < body.index("Gelernt") < body.index("Abgeschlossen")
    assert "<strong>Fix</strong>" not in body
    assert "<strong>Fix</strong>" in _featured_page(items, 'await pill("CONFIRMED");')["body"]


def test_overview_puts_open_conflicts_first():
    data = _learn()
    data["body"]["results"][1]["conflict"] = {"effective": True, "state": "open"}
    out = _run(["auto_learn_overview.js"], "auto-learn-content", {f"GET {_LG}": data})
    assert out["body"].index("Konflikt offen – zuerst klären") < out["body"].index("<strong>Bela</strong>") < out["body"].index("Anna")
    assert "Nächster Schritt: Bela" in out["notice"]


def test_editor_panel_shows_where_the_artist_is_used():
    profile = ok({"source_errors": [], "sources": [_LEARNED_SOURCE], "effective": {"source": "none", "primary": "", "secondary": []}})
    out = _run(["artist_detail.js", "auto_learn_aliases.js"], "auto-learn-content", {
        f"GET {_AL}/artist-aliases": ok({"total": 1, "etag": "e", "results": [{"raw": "an na", "canonical": "Anna", "warnings": []}]}),
        f"GET {_PROFILE}": profile,
    }, 'await act("edit", "an na"); toasts.push(els["list-panel-body"].querySelector("[data-usage]").innerHTML);')
    assert "Verwendung" in out["toasts"][-1] and "auto-learn/learn-genre?q=Anna" in out["toasts"][-1]
    assert any(c["call"] == f"GET {_PROFILE}?artist=Anna" for c in out["calls"]) and not _writes(out)


def test_discogs_row_button_opens_the_panel():
    item = {"key": "main:anna", "artist": "Anna", "role": "main", "status": "unresolved", "reason": "api_error"}
    out = _run(["auto_learn_discogs.js"], "auto-learn-content",
               {f"GET {_AL}/discogs-artists": ok({"total": 1, "etag": "e", "results": [item]})},
               'await act("details", "main:anna");')
    assert "Genre-Evidenz" in out["panel"]


def test_artist_overrides_and_artist_genres_show_all_entries_without_paging():
    overrides = _run(["artist_mapping_common.js", "artist_overrides.js"], "artist-mapping-content", {f"GET {_AM}": _names(60)})
    genres = _genres(entries=[_artist(f"a{n:03d}") for n in range(120)])
    for out, count, foot in ((overrides, 60, "1 Artists · 60 Schreibungen"), (genres, 120, "120 Artists")):
        assert len(set(re.findall(r'data-list-action="edit" data-key="([^"]+)"', out["body"]))) == count
        assert "data-list-page" not in out["foot"] and foot in out["foot"]


_GROUPED = [_entry("fritz a", "Fritz"), _entry("fritz b", "Fritz"), _entry("juju", "Juju", "identity", same=True),
            _entry("x & <y>", "Solo"), _entry("fiji", "Toobroke", "case_preserve_differs")]


def test_overrides_show_one_row_per_artist_with_conflicts_pinned():
    out = _overrides(_GROUPED)
    body = out["body"]
    assert body.count(">Fritz</button>") == 1 and "x &amp; &lt;y&gt;" in body and "<y>" not in body
    order = [body.index(f">{name}</button>") for name in ("Toobroke", "Fritz", "Juju", "Solo")]
    assert order == sorted(order) and "4 Artists · 5 Schreibungen" in out["foot"]
    assert re.findall(r'data-letter="(.)"', body) == ["!", "F", "J", "S"] and body.count("Anderer Name</span>") == 3
    # Nur der Widerspruch ist markiert und direkt angleichbar.
    assert body.count("cc-list-todo") == 1 and body.count("Konflikt</span>") == 1 and body.count('data-list-action="peer"') == 1


def test_override_pills_count_artists_and_cover_every_status():
    out = _overrides(_GROUPED, 'await pill("same");')
    assert "Juju" in out["body"] and "Fritz" not in out["body"]
    for label in ("Alle <strong>4", "Anderer Name <strong>3", "Nur Schreibweise <strong>1", "OK <strong>3", "Konflikte <strong>1"):
        assert label in out["pills"]


def test_many_spellings_are_collapsed_and_all_editable_in_the_panel():
    out = _overrides([_entry(f"fritz {n}", "Fritz") for n in range(5)], 'await act("open", "fritz 0");')
    assert out["body"].count("cc-ag-extra") == 2 and ">+2</button>" in out["body"]
    assert out["panel"].count('data-list-action="edit"') == 5 and 'data-list-action="add"' in out["panel"]


def test_single_spelling_opens_the_editor_directly():
    out = _overrides(_GROUPED, 'await act("open", "juju");')
    assert 'id="am-value"' in out["panel"] and 'value="Juju"' in out["panel"]


def test_empty_filter_result_can_be_reset():
    entries = [_entry("juju", "Juju", same=True)]
    out = _overrides(entries, 'await pill("conflict");')
    assert "Keine Treffer" in out["body"] and "data-list-reset" in out["body"]
    out = _overrides(entries, 'await pill("conflict"); await content.fire("click", target({ listReset: "" }));')
    assert ">Juju</button>" in out["body"] and "1 Artists" in out["foot"]


def test_search_finds_an_artist_by_any_spelling():
    out = _run(["artist_mapping_common.js", "artist_overrides.js"], "artist-mapping-content",
               {f"GET {_AM}": ok({"total": 5, "filename": "x", "etag": "e", "results": _GROUPED})}, search="?q=fritz%20b")
    assert ">Fritz</button>" in out["body"] and "Juju" not in out["body"]


def test_known_artists_mark_overrides_as_hint_not_as_warning():
    known = f"{_AM.rsplit('/', 1)[0]}/known-artists"
    entries = [_entry("Berq", None, "also_override_key", same=True), _entry("Cato", None, same=True)]
    out = _run(["artist_mapping_common.js", "known_artists.js"], "artist-mapping-content",
               {f"GET {known}": ok({"total": 2, "filename": "x", "etag": "e", "results": entries})})
    assert "Override hat Vorrang" in out["body"] and "Hinweis</span>" in out["body"] and "cc-list-todo" not in out["body"]
    assert "Auch Override <strong>1" in out["pills"] and "Hinweis: Name ist auch" in out["pills"] and "Konflikte" not in out["pills"] and 'data-list-action="add"' not in out["body"]


def test_case_preserve_warns_about_solo_names_mapped_to_groups():
    entries = [_entry("miksu", "Miksu & Macloud", "solo_group"), _entry("miksu & macloud", "Miksu & Macloud", same=True)]
    out = _run(["artist_mapping_common.js", "case_preserve.js"], "artist-mapping-content",
               {f"GET {_CP}": ok({"total": 2, "filename": "x", "etag": "e", "results": entries})})
    assert "miksu: Solo-Name wird auf einen Gruppennamen abgebildet" in out["body"] and "Warnung</span>" in out["body"]
    assert "Solo → Gruppe <strong>1" in out["pills"] and "Anderer Name <strong>1" in out["pills"]


def test_plus_adds_a_spelling_with_the_artist_prefilled():
    out = _overrides(_GROUPED, 'await act("add", "fritz a"); set("am-name", "fritz c"); set("am-value", "Fritz"); await save();',
                     **{f"POST {_AM}": ok({})})
    assert 'value="Fritz"' in out["panel"]
    assert _writes(out)[0]["body"] == {"name": "fritz c", "value": "Fritz", "expected_etag": "e"}


def _artist(key, primary="Pop", secondary=(), description="Text", status="ok", issues=(), **extra):
    return {"key": key, "display_name": key, "primary": primary, "secondary": list(secondary), "description": description,
            "description_missing": not description, "status": status, "issues": list(issues), "sources": [], "spellings": [],
            "etag": f"etag-{key}", **extra}


def _issue(code, severity="warning", message="Hinweistext", conflict=False):
    return {"code": code, "severity": severity, "message": message, "conflict": conflict}


def _genres(steps="", entries=None, unmapped=(), responses=None, **extra):
    if entries is None:
        entries = [_artist("anna", "Pop", ["Indie"]), _artist("äpfel", "Rock"), _artist("bela", "Pop", ["Rock"]), _artist("102", "Jazz", ["Pop"])]
    data = {"entries": entries, "total": len(entries), "known_genres": ["Pop", "Rock"], "unmapped": list(unmapped), "source_errors": []}
    return _run(["artist_genres.js"], "artist-genres-content",
                {f"GET {_AG}/genre-mappings": ok({**data, **extra}), **(responses or {})}, steps)


def test_artist_genres_offer_letters_and_a_genre_select():
    out = _genres()
    assert [out["body"].count(f'data-letter="{letter}"') for letter in "#AB"] == [1, 1, 1]  # Ä zählt zu A
    out = _genres('await input({ filter: "primary" }, "Rock");')
    assert "äpfel" in out["body"] and "bela" not in out["body"]


# ── Artist-Listen als Verwaltungsliste ───────────────────────────────────


def _sort(value):
    return f'await content.fire("change", {{ dataset: {{ listSort: "" }}, value: "{value}" }});'


def _names_in_order(body):
    return re.findall(r'class="cc-ag-open-button"[^>]*>([^<]+)</button>', body)


def test_artist_genre_conflicts_stand_before_the_alphabet():
    entries = [_artist("anna"), _artist("zora", status="warning", issues=[_issue("x", conflict=True)])]
    body = _genres(entries=entries)["body"]
    assert _names_in_order(body) == ["zora", "anna"] and re.findall(r'data-letter="(.)"', body) == ["!", "A"]


@pytest.mark.parametrize("sort,names", [("primary", ["bela", "102", "anna", "äpfel"]), ("status", ["äpfel", "bela", "102", "anna"])])
def test_artist_genre_other_sort_orders_drop_the_letter_bar(sort, names):
    entries = [_artist("anna", "Rock"), _artist("äpfel", "Soul", status="error"), _artist("bela", "Jazz", status="warning"),
               _artist("102", "Pop")]
    body = _genres(_sort(sort), entries=entries)["body"]
    assert _names_in_order(body) == names and "data-letter" not in body and "cc-list-letter" not in body


def test_overrides_can_be_sorted_by_number_of_spellings():
    body = _overrides(_GROUPED, _sort("spellings"))["body"]
    assert _names_in_order(body) == ["Fritz", "Juju", "Solo", "Toobroke"] and "data-letter" not in body


@pytest.mark.parametrize("key,artist", [("juju", "Juju"), ("fritz a", "Fritz")])
def test_identity_panels_show_where_the_artist_is_used(key, artist):
    profile = ok({"source_errors": [], "sources": [_LEARNED_SOURCE], "effective": {"source": "none", "primary": "", "secondary": []}})
    out = _run(["artist_detail.js", "artist_mapping_common.js", "artist_overrides.js"], "artist-mapping-content",
               {f"GET {_AM}": ok({"total": 5, "filename": "x", "etag": "e", "results": _GROUPED}), f"GET {_PROFILE}": profile},
               f'await act("open", "{key}"); toasts.push(els["list-panel-body"].querySelector("[data-usage]").innerHTML);')
    assert "Verwendung" in out["toasts"][-1] and any(c["call"] == f"GET {_PROFILE}?artist={artist}" for c in out["calls"])
    assert not _writes(out)


def test_artist_genre_editor_opens_without_a_stray_warning():
    panel = _genres('await act("edit", "anna");')["panel"]
    assert 'id="ag-primary"' in panel and "alert-warning" not in panel


def test_description_and_genres_are_visible_in_the_overview():
    long_text = "Größe & „Übermut“ <b>" + " mit vielen Worten" * 20
    out = _genres(entries=[_artist("lang", "Rock", ["A", "B", "A", "Rock", "C"], long_text), _artist("kurz", description="Kurz.")])
    # Vollständiger Text steht in der Zeile; nur die Anzeige ist gekürzt und aufklappbar.
    assert "Größe &amp; „Übermut“ &lt;b&gt;" in out["body"] and long_text[-40:] in out["body"] and "<b>" not in out["body"]
    assert out["body"].count("cc-ag-more") == 1 and 'data-list-action="expand"' in out["body"]
    # Jedes Genre einmal, das Primary nicht zusätzlich als Secondary; ab dem dritten eingeklappt.
    for name in "ABC":
        assert out["body"].count(f">{name}</span>") == 1
    assert ">Rock</span>" not in out["body"] and ">+1</button>" in out["body"]


def test_missing_description_is_marked_and_placeholders_are_not_shown():
    out = _genres(entries=[_artist("leer", description=""),
                           _artist("platzhalter", description="Manuell gesetzt via Control Center", description_missing=True)])
    assert out["body"].count("Keine Beschreibung") == 2 and "Manuell gesetzt" not in out["body"]


_STATES = [
    _artist("gut"), _artist("warn", status="warning", issues=[_issue("genre_unknown")]),
    _artist("ohne", "", status="error", issues=[_issue("primary_missing", "error")]),
    _artist("streit", status="warning", issues=[_issue("auto_learned_vs_manual", conflict=True)]),
    _artist("stumm", description="", status="info", issues=[_issue("description_missing", "info")]),
]
_UNMAPPED = [{"key": "Neu", "display_name": "Neu", "status": "info", "issues": [_issue("no_manual_mapping", "info")],
              "sources": [{"source": "auto-learn", "filename": "auto_learned_genre.json", "name": "Neu", "detail": "LEARNED: Techno"}], "spellings": ["Neu"]}]


@pytest.mark.parametrize("pill,names", [
    ("", "gut warn ohne streit stumm Neu"), ("manual", "gut warn ohne streit stumm"), ("ok", "gut"), ("warning", "warn ohne streit"),
    ("conflict", "streit"), ("info", "stumm Neu"), ("description", "stumm"), ("primary", "ohne Neu"),
])
def test_artist_genre_status_filters(pill, names):
    out = _genres(f'await pill("{pill}");', _STATES, _UNMAPPED)
    shown = {name for name in ("gut", "warn", "ohne", "streit", "stumm", "Neu") if f'data-key="{name}"' in out["body"]}
    assert shown == set(names.split()) and f"<strong>{len(shown)}</strong>" in out["pills"]


def test_filter_pills_explain_themselves_and_actions_have_a_heading():
    out = _genres()
    assert "Kein Fehler: Genre ist nur ein Alias" in out["pills"] and out["pills"].count("title=") == 7
    assert ">Aktionen</span></th>" in out["body"]


def test_artists_without_mapping_are_hidden_at_first_and_never_show_learned_genres():
    assert 'data-key="Neu"' not in _genres(entries=_STATES, unmapped=_UNMAPPED)["body"]
    out = _genres('await pill(""); await act("edit", "Neu");', _STATES, _UNMAPPED)
    row = out["body"].split('data-key="Neu"')[1]
    assert "Techno" not in out["body"] and "fehlt" in row and "Zuordnung anlegen" in out["body"]
    # Der gelernte Wert steht nur als Herkunft im Panel, nicht im Formularfeld.
    assert "LEARNED: Techno" in out["panel"] and 'value="Techno"' not in out["panel"]


def test_direct_link_searches_all_artists():
    data = {"entries": _STATES, "total": 5, "known_genres": [], "unmapped": _UNMAPPED, "source_errors": []}
    out = _run(["artist_genres.js"], "artist-genres-content", {f"GET {_AG}/genre-mappings": ok(data)}, search="?q=neu")
    assert 'data-key="Neu"' in out["body"]


def test_panel_shows_status_sources_and_spellings():
    sources = [{"source": "manual", "filename": "artist_genre.yaml", "name": "bolo", "detail": ""},
               {"source": "overrides", "filename": "artist_overrides.json", "name": "bolo boys", "detail": "→ Boloboys"}]
    entry = _artist("bolo", status="warning", issues=[_issue("x", message="Abweichung", conflict=True)], sources=sources, spellings=["Boloboys", "bolo boys"])
    out = _genres('await act("edit", "bolo");', [entry])
    for text in ("Konflikt", "Abweichung", "Manuelle Zuordnung", "Artist Overrides", "bolo boys", "/artist-identity/artist-overrides?q=bolo%20boys"):
        assert text in out["panel"]


def test_unreadable_sources_are_reported():
    assert "Nicht auswertbar" in _genres(source_errors=["case_preserve.yaml"])["notice"]


def test_recheck_reloads_and_refuses_with_unsaved_changes():
    out = _genres('await act("edit", "anna"); await act("recheck", "anna");')
    assert _reads(out, f"{_AG}/genre-mappings") == 2 and "Konsistenz geprüft" in out["toasts"][0]


def _edit(description, preview, confirm=True):
    path = f"{_AG}/anna/genre-mapping"
    return _run(["artist_genres.js"], "artist-genres-content", {
        f"GET {_AG}/genre-mappings": ok({"entries": [_artist("anna", "Pop", ["Indie"], "Alt")], "known_genres": []}),
        f"POST {path}/preview": ok({"warnings": [], "etag": "x", **preview}), f"PUT {path}": ok({"written": True}),
    }, f'await act("edit", "anna"); set("ag-name", "anna"); set("ag-primary", "Pop"); set("ag-description", {json.dumps(description)}); await save();',
        confirm=confirm)


def test_description_is_saved_only_after_confirming_the_summary():
    out = _edit("Größe & „Neu“", {"change": "update"})
    assert "Die Beschreibung wird geändert." in out["confirms"][0]
    assert _writes(out)[-1]["body"] == {"primary": "Pop", "secondary": ["Indie"], "description": "Größe & „Neu“", "etag": "etag-anna"}


def test_declined_confirmation_and_unchanged_entries_write_nothing():
    for out in (_edit("Neu", {"change": "update"}, confirm=False), _edit("Alt", {"change": "unchanged"})):
        assert not [c for c in out["calls"] if c["call"].startswith("PUT")]


def test_summary_names_genre_changes_and_warnings():
    text = _edit("Alt", {"change": "update", "primary_changed": True, "added": ["Techno"], "removed": ["Indie"], "warnings": ["Genre unbekannt"]})["confirms"][0]
    for part in ("Primary-Genre: Pop → Pop", "Neu: Techno", "Entfällt: Indie", "Achtung: Genre unbekannt"):
        assert part in text


def test_very_large_lists_are_paged_and_letters_jump_across_pages():
    entries = [{"key": f"{'a' if n < 600 else 'b'}{n:04d}", "primary": "Pop", "secondary": [], "status": "ok"} for n in range(700)]
    out = _genres(entries=entries)
    assert out["body"].count('data-list-action="edit"') == 2 * 500 and "1–500 von 700" in out["foot"]
    out = _genres('await content.fire("click", target({ listLetter: "B" }));', entries)
    assert "b0600" in out["body"] and "501–700 von 700" in out["foot"]


@pytest.mark.parametrize("script", sorted(p.name for p in (STATIC / "pages").glob("*.js")
                                          if "ccList.create" in p.read_text(encoding="utf-8")))
def test_rows_never_offer_deleting(script):
    # Löschen steht nur im Bearbeiten-Panel und fragt dort nach.
    assert 'id: "delete"' not in (STATIC / "pages" / script).read_text(encoding="utf-8")


@pytest.mark.parametrize("status,needle,absent", [
    (403, "Keine Berechtigung", "Erneut versuchen"), (500, "Erneut versuchen", "Keine Berechtigung"),
])
@pytest.mark.parametrize("scripts,content,path", [
    (["auto_learn_genre.js"], "auto-learn-content", _LG),
    (["artist_genres.js"], "artist-genres-content", f"{_AG}/genre-mappings"),
    (["mapping_checks.js"], "mapping-checks-content", "/api/v1/admin/mapping-checks/consistency"),
])
def test_denied_and_failed_loads_are_distinguished(scripts, content, path, status, needle, absent):
    out = _run(scripts, content, {f"GET {path}": {"status": status, "body": {"error": {"message": "weg"}}}})
    assert needle in out["content"] and absent not in out["content"]


# ── Schreiben ────────────────────────────────────────────────────────────


def test_save_sends_loaded_etag_and_pending_chip_and_reloads():
    out = _genre({f"GET {_LG}": _learn(), f"PUT {_LG}/Bela": ok({"message": "ok"})},
                 'await act("edit", "Bela"); set("learn-primary", "Metal"); set("learn-secondary", "Doom"); await save();')
    assert _writes(out) == [{"call": f"PUT {_LG}/Bela",
                             "body": {"primary": "Metal", "secondary": ["Doom"], "expected_etag": "e1"}}]
    assert "Genres gespeichert" in out["toasts"][0] and _reads(out, _LG) == 2


def test_conflict_warns_reloads_and_shows_current_state_instead_of_the_draft():
    out = _genre({f"GET {_LG}": [_learn(), _learn("Soul", "e2")], f"PUT {_LG}/Anna%20%3Cb%3E": _CONFLICT},
                 'await act("edit", "Anna <b>"); set("learn-primary", "Metal"); await save();')
    assert len(out["toasts"]) == 1 and "Änderungskonflikt" in out["toasts"][0]
    assert "text-warning" in out["toasts"][0] and "#i-check" not in out["toasts"][0]
    assert 'value="Soul"' in out["panel"] and "zwischenzeitlich geändert" in out["panel"]
    assert len(_writes(out)) == 1  # kein automatischer zweiter Versuch


def test_transfer_of_existing_artist_is_not_reported_as_conflict():
    exists = {"status": 409, "body": {"error": {"code": "ARTIST_ALREADY_EXISTS", "message": "Bela existiert bereits."}}}
    out = _genre({f"GET {_LG}": _learn(), f"POST {_LG}/Bela/transfer": exists}, 'await act("transfer", "Bela");')
    assert "Artist bereits vorhanden" in out["toasts"][0] and "Bela existiert bereits." in out["toasts"][0]
    assert "Änderungskonflikt" not in out["toasts"][0] and _reads(out, _LG) == 1


def test_failed_save_never_reports_success():
    out = _genre({f"GET {_LG}": _learn(), f"PUT {_LG}/Bela": {"status": 500, "body": {"error": {"message": "Platte voll"}}}},
                 'await act("edit", "Bela"); set("learn-primary", "Metal"); await save();')
    assert len(out["toasts"]) == 1 and "text-danger" in out["toasts"][0] and "Platte voll" in out["toasts"][0]


def test_empty_primary_is_not_sent():
    out = _genre({f"GET {_LG}": _learn()}, 'await act("edit", "Bela"); set("learn-primary", "  "); await save();')
    assert not _writes(out) and "Primary-Genre fehlt" in out["toasts"][0]


@pytest.mark.parametrize("action", ["promote", "transfer"])
def test_declined_confirmation_sends_nothing(action):
    out = _genre({f"GET {_LG}": _learn()}, f'await act("{action}", "Anna <b>");', confirm=False)
    assert len(out["confirms"]) == 1 and not _writes(out)


def test_override_edit_sends_only_changed_fields():
    data = {"total": 1, "filename": "artist_overrides.json", "etag": "e7", "results": [{"name": "a", "value": "A", "warnings": []}]}
    out = _run(["artist_mapping_common.js", "artist_overrides.js"], "artist-mapping-content",
               {f"GET {_AM}": ok(data), f"PUT {_AM}": ok({"changed": True})},
               'await act("edit", "a"); set("am-name", "a"); set("am-value", "Aha"); await save();')
    assert _writes(out) == [{"call": f"PUT {_AM}?name=a", "body": {"expected_etag": "e7", "value": "Aha"}}]



def _peer(put, steps, peer_entries=({"name": "fiji", "value": "FIJI", "warnings": ["overrides_differs"]},)):
    own = {"total": 2, "filename": "artist_overrides.json", "etag": "own", "results": [
        {"name": "Fiji", "value": "Toobrokeforfiji", "warnings": ["case_preserve_differs"], "peer": "fiji"}, {"name": "x", "value": "X", "warnings": []}]}
    return _run(["artist_mapping_common.js", "artist_overrides.js"], "artist-mapping-content",
                {f"GET {_AM}": ok(own), f"GET {_CP}": ok({"etag": "peer", "results": list(peer_entries)}), f"PUT {_CP}": put}, steps)


def test_spelling_conflict_is_editable_in_the_overrides_tab():
    out = _peer(ok({"changed": True}), 'await act("peer", "Fiji"); set("am-peer", "Toobrokeforfiji"); await save();')
    # Nur der betroffene Eintrag bietet die Aktion an.
    assert out["body"].count('data-list-action="peer"') == 1
    assert 'value="FIJI"' in out["panel"] and 'value="Toobrokeforfiji"' in out["panel"]
    # Geschrieben wird nur case_preserve.yaml, mit deren Schlüssel und ETag.
    assert _writes(out) == [{"call": f"PUT {_CP}?name=fiji", "body": {"value": "Toobrokeforfiji", "expected_etag": "peer"}}]
    assert "Schreibweise gespeichert" in out["toasts"][0] and _reads(out, _AM) == 2


def test_spelling_conflict_unchanged_value_is_not_written():
    out = _peer(ok({}), 'await act("peer", "Fiji"); set("am-peer", "FIJI"); await save();')
    assert not _writes(out) and not out["toasts"]


def test_spelling_conflict_on_changed_file_warns_and_reloads_that_file():
    out = _peer(_CONFLICT, 'await act("peer", "Fiji"); set("am-peer", "Neu"); await save();')
    assert "Änderungskonflikt" in out["toasts"][0] and len(_writes(out)) == 1
    assert _reads(out, _CP) == 2 and "zwischenzeitlich geändert" in out["panel"]


def test_spelling_conflict_with_vanished_entry_opens_no_editor():
    out = _peer(ok({}), 'await act("peer", "Fiji");', peer_entries=())
    assert "nicht mehr vorhanden" in out["toasts"][0] and "am-peer" not in out["panel"]


def test_delete_asks_for_a_reason_names_the_entry_and_sends_etag():
    data = {"total": 1, "etag": "e8", "results": [{"raw": "x&y", "canonical": "XY", "warnings": []}]}
    responses = {f"GET {_AL}/artist-aliases": ok(data), f"DELETE {_AL}/artist-aliases": ok({})}
    steps = 'await act("edit", "x&y"); await remove();'
    out = _run(["auto_learn_aliases.js"], "auto-learn-content", responses, steps, prompt="Falsch gelernt")
    assert "x&y" in out["prompts"][0]
    [call] = _writes(out)
    assert call == {"call": f"DELETE {_AL}/artist-aliases?name=x%26y&expected_etag=e8", "body": {"reason": "Falsch gelernt"}}
    assert not _writes(_run(["auto_learn_aliases.js"], "auto-learn-content", responses, steps, prompt=None))


def test_confirmed_featured_artists_are_read_only():
    item = {"artist": "Fix", "canonical": "Fix", "status": "CONFIRMED", "observations": 5, "primary_artists": ["P"],
            "sources": [], "last_observed_track": "", "manual_floor": None}
    out = _run(["auto_learn_featured.js"], "auto-learn-content",
               {f"GET {_AL}/featured-artists": ok({"total": 1, "counts": {"CONFIRMED": 1}, "etag": "e", "results": [item]})},
               'await act("edit", "Fix"); await save(); await remove();')
    assert 'data-list-action="promote"' not in out["body"] and "feat-name" not in out["panel"] and not _writes(out)


def test_artist_genre_save_uses_etag_from_opening_not_from_preview():
    # Sonst würde eine Änderung während der Bearbeitung still überschrieben.
    path = f"{_AG}/nina/genre-mapping"
    entry = {"key": "nina", "primary": "Pop", "secondary": [], "description": "", "etag": "beim-oeffnen"}
    out = _run(["artist_genres.js"], "artist-genres-content", {
        f"GET {_AG}/genre-mappings": ok({"entries": [entry]}),
        f"POST {path}/preview": ok({"warnings": [], "etag": "inzwischen-neu"}), f"PUT {path}": ok({"written": True}),
    }, 'await act("edit", "nina"); set("ag-name", "nina"); set("ag-primary", "Rock"); await save();')
    assert _writes(out)[-1]["body"]["etag"] == "beim-oeffnen"


# ── Konsistenzprüfung ────────────────────────────────────────────────────


def _finding(key, severity, whitelisted=False, **extra):
    return {"check": "genre_alias_target", "label": "Genre-Aliase — Ziel", "key": key, "message": f"Befund {key}",
            "filename": "genre_aliases.yaml", "line": None, "whitelisted": whitelisted, "severity": severity,
            "link": f"/mappings?type=genre-aliases&q={key}", **extra}


def _checks(findings, steps="", errors=()):
    path = "/api/v1/admin/mapping-checks/consistency"
    confirmed = sum(f["whitelisted"] for f in findings)
    return _run(["mapping_checks.js"], "mapping-checks-content", {
        f"GET {path}": ok({"findings": findings, "errors": list(errors), "summary": {
            "total": len(findings), "open": len(findings) - confirmed, "confirmed": confirmed,
            "whitelist_entries": confirmed, "check_errors": len(errors)}}),
        f"POST {path}/confirm": ok({"message": "ok"})}, steps)


def _rows(body):
    return body[body.index("<tbody>"):] if "<tbody>" in body else ""


_MIXED = [_finding("alt", "error", True), _finding("info", "info"), _finding("schlimm", "error")]


def test_findings_start_with_open_ones_grouped_by_severity():
    body = _checks(_MIXED)["body"]
    assert "Befund alt" not in _rows(body)
    assert body.index("Fehler – zuerst klären") < body.index("Befund schlimm", body.index("<tbody>")) < body.index("Befund info")
    assert "genre_aliases.yaml" in body


def test_confirmed_findings_stay_reachable():
    body = _checks(_MIXED, 'await pill("confirmed");')["body"]
    assert "Befund alt" in _rows(body) and "Befund info" not in _rows(body)


def test_next_step_names_the_most_urgent_open_finding():
    step = _checks(_MIXED)["notice"]
    assert "Nächster Schritt" in step and "Befund schlimm" in step
    assert "Befund info" not in step and "Befund alt" not in step


def test_nothing_open_is_reported_instead_of_a_next_step():
    out = _checks([_finding("alt", "error", True)])
    assert "Keine offenen Befunde" in out["notice"] and "Nächster Schritt" not in out["notice"]


def test_confirming_a_finding_sends_check_and_key():
    out = _checks([_finding("x", "warning")], 'await act("confirm", "genre_alias_target x");')
    assert _writes(out)[0]["body"] == {"check": "genre_alias_target", "key": "x"} and "Befund x" in out["confirms"][0]


def test_open_action_leads_to_the_affected_entry():
    out = _checks([_finding("x", "warning")],
                  'await act("open", "genre_alias_target x"); toasts.push(String(window.location.href));')
    assert out["toasts"] == ["/mappings?type=genre-aliases&q=x"] and not _writes(out)


def test_artist_genre_warnings_open_below_the_row():
    entry = _artist("warn", status="warning", issues=[_issue("genre_unknown", message="Genre ist unbekannt")])
    closed = _genres(entries=[entry])["body"]
    assert "cc-list-detail" not in closed and 'data-list-action="details"' in closed and 'aria-expanded="false"' in closed
    opened = _genres('await act("details", "warn");', [entry])["body"]
    detail = opened.split("cc-list-detail")[1]
    assert "Genre ist unbekannt" in detail and 'aria-expanded="true"' in opened
    assert "cc-list-detail" not in _genres('await act("details", "warn"); await act("details", "warn");', [entry])["body"]


def test_artist_genre_conflicts_are_red():
    entry = _artist("streit", status="warning", issues=[_issue("auto_learned_vs_manual", conflict=True)])
    body = _genres(entries=[entry])["body"]
    assert "cc-list-conflict" in body and "badge bg-red-lt" in body and "Konflikt</span>" in body


def test_failed_recheck_keeps_the_panel_open():
    data = {"entries": [_artist("anna")], "known_genres": []}
    out = _run(["artist_genres.js"], "artist-genres-content",
               {f"GET {_AG}/genre-mappings": [ok(data), {"status": 500, "body": {"error": {"message": "weg"}}}]},
               'ccList.panel.close = () => confirms.push("CLOSED"); await act("edit", "anna"); await act("recheck", "anna");')
    assert "CLOSED" not in out["confirms"]
    assert any("Prüfung fehlgeschlagen" in toast for toast in out["toasts"])


def test_missing_required_fields_are_marked_at_the_field():
    out = _genres('await act("edit", "anna"); set("ag-name", "anna"); set("ag-primary", ""); await save();'
                  ' confirms.push(document.getElementById("ag-primary-error").textContent);')
    assert "Primary-Genre ist erforderlich." in out["confirms"]
    assert not _writes(out)


def _alias_issue(value, replacement, role="secondary"):
    return {**_issue("genre_alias", severity="info", message=f"{value} heißt {replacement}"),
            "role": role, "value": value, "replacement": replacement}


def _apply(index, key="clueso"):
    return f'await content.fire("click", target({{ listAction: "apply", key: "{key}", index: "{index}" }}));'


def _alias_case(steps):
    entry = _artist("clueso", "Pop", ["Deutschpop", "Rock", "Popmusik"], description="Text", etag="beim-laden",
                    issues=[_alias_issue("Deutschpop", "Deutscher Pop"), _alias_issue("Popmusik", "Pop"),
                            _issue("genre_unknown")])
    path = f"{_AG}/clueso/genre-mapping"
    return _genres(steps, [entry], responses={
        f"POST {path}/preview": ok({"warnings": [], "added": ["Deutscher Pop"], "removed": ["Deutschpop"], "etag": "neu",
                                    "existing": {"primary": "Pop", "description": "Text"}}),
        f"PUT {path}": ok({"written": True})})


def test_alias_hints_offer_to_apply_them():
    body = _alias_case('await act("details", "clueso");')["body"]
    assert body.count('data-list-action="apply"') == 3   # je Alias-Hinweis einer, dazu "Alle"
    assert "Alle 2 übernehmen" in body


def test_applying_one_hint_confirms_and_writes_only_that_replacement():
    out = _alias_case('await act("details", "clueso");' + _apply(0))
    put = _writes(out)[-1]
    assert put["body"] == {"primary": "Pop", "secondary": ["Deutscher Pop", "Rock", "Popmusik"],
                           "description": "Text", "etag": "beim-laden"}
    assert "Neu: Deutscher Pop" in out["confirms"][0] and "Entfällt: Deutschpop" in out["confirms"][0]


def test_applying_all_hints_drops_names_equal_to_primary():
    put = _writes(_alias_case(_apply("all")))[-1]
    assert put["body"]["secondary"] == ["Deutscher Pop", "Rock"]


def test_declining_the_confirmation_writes_nothing():
    out = _alias_case('window.confirm = () => false;' + _apply(0))
    assert [c["call"].split()[0] for c in _writes(out)] == ["POST"]


# ── Alias-Hinweise gesammelt ─────────────────────────────────────────────

_BULK = f"{_AG}/genre-mappings/alias-replacements"


def _bulk_case(steps, save=None, entries=None):
    entries = entries if entries is not None else [
        _artist("anna", "Pop", ["Pop-Rock"], etag="ea", issues=[_alias_issue("Pop-Rock", "Pop Rock")]),
        _artist("bela", "Pop", ["Deutschpop <b>"], etag="eb", issues=[_alias_issue("Deutschpop <b>", "Deutscher Pop")])]
    change = {"artist": "anna", "before": {"primary": "Pop", "secondary": ["Pop-Rock"]},
              "after": {"primary": "Pop", "secondary": ["Pop Rock"]}}
    result = {"changes": [change], "changed_artists": 1, "replacements": 1, "removed_duplicates": 0, "message": "1 Artists gespeichert."}
    data = {"entries": entries, "known_genres": [], "unmapped": [], "source_errors": []}
    return _run(["artist_genres_bulk.js", "artist_genres.js"], "artist-genres-content", {
        f"GET {_AG}/genre-mappings": ok(data), f"POST {_BULK}/preview": ok(result), f"POST {_BULK}": save or ok(result)},
        'const bulk = async (type, dataset, extra = {}) => { const t = { ...target(dataset), ...extra };'
        ' await document.getElementById("ag-bulk").fire(type, t); };'
        'const openBulk = () => content.fire("click", target({ bulkOpen: "" }));'
        'const shown = () => confirms.push("LIST " + els["ag-bulk-list"].innerHTML, "COUNT " + els["ag-bulk-count"].textContent,'
        ' "SAVE " + els["ag-bulk-save"].disabled);' + steps)


def _shown(out, kind):
    return [c[len(kind) + 1:] for c in out["confirms"] if c.startswith(kind + " ")][-1]


def test_entry_bar_appears_only_with_alias_hints():
    assert "2 Alias-Hinweise" in _bulk_case("")["notice"]
    assert "data-bulk-open" not in _bulk_case("", entries=[_artist("anna")])["notice"]


def test_opening_preselects_spelling_rules_and_only_previews():
    out = _bulk_case("await openBulk(); shown();")

    assert _writes(out) == [{"call": f"POST {_BULK}/preview", "body": {"items": [
        {"artist": "anna", "etag": "ea", "replace": [{"role": "secondary", "value": "Pop-Rock"}]}]}}]
    body = _shown(out, "LIST")
    assert "Schreibweise" in body and "Anderer Name" in body
    assert "Deutschpop &lt;b&gt;" in body and "Deutschpop <b>" not in body
    assert _shown(out, "COUNT") == "1 von 2 Ersetzungen · 1 Artist" and _shown(out, "SAVE") == "false"


def test_picking_none_disables_saving_and_all_sends_every_artist():
    out = _bulk_case('await openBulk(); await bulk("click", { bulk: "pick", pick: "none" }); shown();')
    assert _shown(out, "SAVE") == "true" and len(_writes(out)) == 1

    out = _bulk_case('await openBulk(); await bulk("click", { bulk: "pick", pick: "all" });')
    assert [i["artist"] for i in _writes(out)[-1]["body"]["items"]] == ["anna", "bela"]


def test_artist_view_shows_the_preview_result():
    body = _shown(_bulk_case('await openBulk(); await bulk("click", { bulk: "mode", mode: "artist" }); shown();'), "LIST")
    assert "bg-green-lt\">Pop Rock<" in body and "text-decoration-line-through\">Pop-Rock<" in body


def test_saving_confirms_and_writes_once():
    out = _bulk_case('await openBulk(); await bulk("click", { bulk: "save" });')

    assert [c["call"] for c in _writes(out)] == [f"POST {_BULK}/preview", f"POST {_BULK}"]
    assert any("alles oder nichts" in c for c in out["confirms"])
    assert any("Alias-Hinweise übernommen" in t for t in out["toasts"])


def test_declined_bulk_confirmation_writes_nothing():
    out = _bulk_case('window.confirm = () => false; await openBulk(); await bulk("click", { bulk: "save" });')
    assert [c["call"] for c in _writes(out)] == [f"POST {_BULK}/preview"]


def test_conflict_reloads_and_reports_without_success():
    conflict = {"status": 409, "body": {"error": {"code": "GENRE_MAPPING_CHANGED", "message": "Bitte neu laden."}}}
    out = _bulk_case('await openBulk(); await bulk("click", { bulk: "save" });', save=conflict)

    assert any("Stand wurde geändert" in t for t in out["toasts"])
    assert not any("übernommen" in t for t in out["toasts"])
    assert _reads(out, f"{_AG}/genre-mappings") == 2


# ── Artist-Details ───────────────────────────────────────────────────────

_PROFILE = "/api/v1/admin/mapping-checks/artist-profile"
_CONSISTENCY = "/api/v1/admin/mapping-checks/consistency"


def _drift_finding(whitelisted=False):
    return {"check": "auto_learned_vs_manual", "label": "Genre-Drift", "key": "Ellice", "subject": "Ellice",
            "message": "auto <Pop>", "filename": "auto_learned_genre.json", "severity": "warning", "link": None,
            "whitelisted": whitelisted, "state": "manual_priority" if whitelisted else "open",
            "guidance": {"why": "Warum-Text", "sources": ["artist_genre.yaml"], "impact": "i", "todo": "t", "action": "a"}}


def _profile(confidence="LEARNED"):
    return ok({
        "artist": "Ellice", "display_name": "Ellice", "known": True, "manual_etag": "m1", "learned_etag": "e1",
        "manual": {"key": "ellice", "primary": "Indie Pop", "secondary": [], "description": ""},
        "learned": {"artist": "Ellice", "confidence": confidence, "primary": "Pop", "secondary": [], "observations": 2,
                    "observation_log": [], "sources": [], "editable": confidence != "CONFIRMED", "deletable": True},
        "effective": {"source": "manual", "primary": "Indie Pop", "secondary": []},
        "spellings": [], "sources": [], "issues": [], "findings": [_drift_finding()], "known_genres": [], "source_errors": []})


def _detail(responses, steps="", **extra):
    return _run(["artist_detail.js"], "auto-learn-content", {f"GET {_PROFILE}": _profile(), **responses}, steps,
                search="?artist=Ellice", **extra)


def _click(action, **data):
    dataset = json.dumps({"artistAction": action, **data})
    return f'await els["list-panel-body"].fire("click", target({dataset}));'


def test_detail_compares_assignments_and_offers_only_delete_when_confirmed():
    panel = _detail({})["panel"]
    assert "Indie Pop" in panel and "auto_learned_genre" not in panel.split("Auto Learn")[0]
    assert "delete-learned" in panel and "Manuelles Mapping behalten" in panel and "Warum-Text" in panel
    assert "auto &lt;Pop&gt;" in panel and "<Pop>" not in panel
    confirmed = _detail({f"GET {_PROFILE}": _profile("CONFIRMED")})["panel"]
    assert "delete-learned" in confirmed and "edit-learned" not in confirmed


def test_detail_shows_both_assignments_side_by_side_without_repeating_actions():
    panel = _detail({})["panel"]
    assert "Manuell und Auto Learn" in panel and "Wirkt" in panel and "Übersteuert" in panel
    for action in ("edit-manual", "edit-learned", "delete-learned", "confirm"):
        assert panel.count(f'data-artist-action="{action}"') == 1


def test_detail_delete_sends_etag_and_reason():
    out = _detail({f"DELETE {_LG}/Ellice": ok({"changed": True, "message": "gelöscht"})},
                  _click("delete-learned"), prompt="Falsch gelernt")
    assert _writes(out) == [{"call": f"DELETE {_LG}/Ellice", "body": {"expected_etag": "e1", "reason": "Falsch gelernt"}}]


@pytest.mark.parametrize("reason", [None, "   "])
def test_detail_delete_without_reason_writes_nothing(reason):
    assert _writes(_detail({}, _click("delete-learned"), prompt=reason)) == []


def test_keeping_manual_mapping_only_writes_the_whitelist():
    out = _detail({f"POST {_CONSISTENCY}/confirm": ok({"changed": True})}, _click("confirm", index="0"))
    assert _writes(out) == [{"call": f"POST {_CONSISTENCY}/confirm",
                             "body": {"check": "auto_learned_vs_manual", "key": "Ellice"}}]
    assert "kein Genre-Datensatz wird geändert oder gelöscht" in out["confirms"][0]


def test_consistency_list_marks_manual_priority_and_links_artist_details():
    findings = ok({"findings": [_drift_finding(True)], "errors": [],
                   "summary": {"total": 1, "open": 0, "confirmed": 1, "whitelist_entries": 1, "check_errors": 0}})
    out = _run(["mapping_checks.js"], "mapping-checks-content", {f"GET {_CONSISTENCY}": findings},
               'await pill("confirmed"); await act("details", "auto_learned_vs_manual Ellice");')
    assert "Durch manuelle Priorität übersteuert" in out["body"]
    assert 'data-list-action="artist"' in out["body"] and "Warum-Text" in out["body"]


def test_mapping_log_asks_for_its_areas_and_shows_entries_escaped():
    entry = {"id": "1", "ts": "2026-12-26T10:00:00+00:00", "user_id": 7, "role": "ADMIN", "area": "known-artists",
             "action": "removed", "subject": "<b>x", "detail": "", "reason": "<i>weil", "reverted": False}
    url = "GET /api/v1/admin/mapping-audit"
    out = _run(["mapping_audit.js"], "auto-learn-content", {url: ok({"entries": [entry], "total": 1})},
               'await els["mapping-audit-open"].fire("click", {}); confirms.push(els["mapping-audit-body"].innerHTML);',
               areas="known-artists,case-preserve")
    [panel] = out["confirms"]
    assert "&lt;b&gt;x" in panel and "&lt;i&gt;weil" in panel and "<b>x" not in panel
    assert "Known Artists · Nutzer 7 (ADMIN)" in panel and "Entfernt" in panel
    calls = [c["call"] for c in out["calls"] if "mapping-audit" in c["call"]]
    assert calls == [f"{url}?area=known-artists&area=case-preserve&limit=50"]


# ── YAML-Prüfung: Wege zur Korrektur ─────────────────────────────────────


def test_broken_files_offer_the_repair_ways_or_say_there_is_none():
    base = {"ok": False, "error": "kaputt", "line": 3, "column": 1, "source_line": "<x>"}
    out = _run(["mapping_checks.js"], "mapping-checks-content", {
        "GET /api/v1/admin/mapping-checks/yaml": ok({"kind": "yaml", "total": 3, "valid": 1, "invalid": 2, "results": [
            {**base, "filename": "genre_aliases.yaml", "repair": [
                {"kind": "yaml", "link": "/mappings?type=genre-aliases&open=yaml&line=3"},
                {"kind": "versions", "link": "/mappings?type=genre-aliases&open=versions"}]},
            {**base, "filename": "artist_genre.yaml", "repair": []},
            {"filename": "genre_filters.yaml", "ok": True, "summary": "1 Eintrag"}]})}, tab="yaml")
    html = out["table"]

    assert 'href="/mappings?type=genre-aliases&amp;open=yaml&amp;line=3"' in html
    assert "Im Editor korrigieren" in html and "Version wiederherstellen" in html
    # Jede Zeile steht zweimal im HTML (mobil und breit).
    assert html.count("auf dem Server korrigieren") == 2 and html.count("Im Editor korrigieren") == 2
