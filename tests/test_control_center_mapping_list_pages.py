# -*- coding: utf-8 -*-
"""Verhalten der Verwaltungslisten (Artist-Genres, Artist-Identität, Auto Learn,
Konsistenzprüfung): Die echten Seitenskripte laufen mit common.js und
mapping_list.js in node gegen einen kleinen Fake-DOM und eine Fake-API."""
from __future__ import annotations

import json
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
const els = {}, toasts = [], calls = [], confirms = [];
const tick = () => new Promise((r) => setTimeout(r, 0));
function mkEl(id) {
  const kids = {}, listeners = {};
  const el = {
    id, hidden: false, disabled: false, textContent: "", innerHTML: "", value: "", className: "", style: {},
    dataset: id === "mapping-checks-content" ? { checkTab: sc.tab || "consistency" } : {},
    classList: { add() {}, remove() {}, toggle() {}, contains: () => false }, setAttribute() {}, getAttribute() {}, focus() {}, remove() {},
    // Ein Teil existiert genau so lange, wie sein Attribut im gezeichneten HTML steht.
    querySelector(sel) {
      if (sel === "button") return mkEl("button");
      const attr = sel.replace(/^\[|\]$/g, "");
      return el.innerHTML.includes(attr) ? (kids[attr] = kids[attr] || mkEl(attr)) : null;
    },
    querySelectorAll: () => [],
    addEventListener(t, f) { (listeners[t] = listeners[t] || []).push(f); },
    appendChild(child) { toasts.push(child.innerHTML); },
    async fire(type, target) { for (const f of listeners[type] || []) f({ target, preventDefault() {} }); for (let i = 0; i < 12; i += 1) await tick(); },
  };
  return el;
}
global.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
global.document = {
  querySelector: () => null, querySelectorAll: () => [], getElementById: (id) => (els[id] = els[id] || mkEl(id)),
  createElement: () => mkEl("created"), addEventListener() {}, documentElement: { getAttribute: () => "dark", setAttribute() {} },
  body: { appendChild() {}, classList: { toggle() {}, remove() {}, contains: () => false } },
};
global.window = { addEventListener() {}, location: { pathname: "/", search: sc.search || "" }, confirm: (text) => { confirms.push(text); return sc.confirm !== false; } };
// Im Browser ist window.ccList zugleich ein globaler Name.
Object.defineProperty(global, "ccList", { get: () => window.ccList });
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
  const content = els[sc.content];
  const act = (action, key) => content.fire("click", target({ listAction: action, key }));
  const save = () => els["list-panel-form"].fire("submit", {});
  const set = (id, value) => { document.getElementById(id).value = value; };
  const part = (name) => content.querySelector(`[data-part="${name}"]`);
  const input = (dataset, value) => content.fire(dataset.filter ? "change" : "input", { dataset, value });
  await eval(`(async () => { ${sc.steps || ""} })()`);
  const text = (name) => { const p = part(name); return p ? p.innerHTML || p.textContent : ""; };
  // Toast-Timer nicht abwarten.
  process.stdout.write(JSON.stringify({ content: content.innerHTML, body: text("body"), count: text("count"), kpis: text("kpis"), foot: text("foot"),
    panel: (els["list-panel-body"] || {}).innerHTML || "", toasts, calls, confirms }), () => process.exit(0));
})().catch((e) => { console.error(e); process.exit(1); });
"""

_WHOAMI = {"status": 200, "body": {"user_id": 1, "access_level": "OWNER"}}
_CONFLICT = {"status": 409, "body": {"error": {"code": "LEARN_GENRE_CONFLICT", "message": "geändert"}}}
_LG = "/api/v1/admin/mapping-checks/learn-genre"
_AM = "/api/v1/admin/artist-mapping/overrides"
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
    assert "CONFIRMED" in out["kpis"] and "CONFIRMED" not in out["body"]


def test_only_observed_entries_offer_promotion():
    body = _genre({f"GET {_LG}": _learn()})["body"]
    anna, bela = body.split("<strong>Bela</strong>")
    assert 'data-list-action="promote"' in anna and 'data-list-action="promote"' not in bela
    for row in (anna, bela):
        assert 'data-list-action="transfer"' in row and 'data-list-action="edit"' in row


def test_filter_and_search_narrow_the_list_without_requests():
    out = _genre({f"GET {_LG}": _learn()}, 'await input({ filter: "status" }, "LEARNED");')
    assert "Bela" in out["body"] and "Anna" not in out["body"] and out["count"] == "· 1 von 2"
    out = _genre({f"GET {_LG}": _learn()}, 'await input({ part: "search" }, "indie");')
    assert "Anna" in out["body"] and "Bela" not in out["body"] and _reads(out, _LG) == 1


def test_direct_link_prefills_the_search():
    out = _genre({f"GET {_LG}": _learn()}, search="?q=Bela")
    assert "Bela" in out["body"] and "Anna" not in out["body"] and 'value="Bela"' in out["content"]


def test_long_lists_are_paged():
    data = {"total": 60, "filename": "artist_overrides.json", "etag": "e",
            "results": [{"name": f"name {n:02d}", "value": "X", "warnings": []} for n in range(60)]}
    out = _run(["artist_mapping_common.js", "artist_overrides.js"], "artist-mapping-content", {f"GET {_AM}": ok(data)},
               'await content.fire("click", target({ listPage: "3" }));')
    assert out["body"].count("<tr>") == 11 and "name 59" in out["body"]  # Kopfzeile + 10
    assert "51–60 von 60" in out["foot"]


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


def test_delete_confirms_names_the_entry_and_sends_etag():
    data = {"total": 1, "etag": "e8", "results": [{"raw": "x&y", "canonical": "XY", "warnings": []}]}
    out = _run(["auto_learn_aliases.js"], "auto-learn-content",
               {f"GET {_AL}/artist-aliases": ok(data), f"DELETE {_AL}/artist-aliases": ok({})}, 'await act("delete", "x&y");')
    assert "x&y" in out["confirms"][0]
    assert _writes(out)[0]["call"] == f"DELETE {_AL}/artist-aliases?name=x%26y&expected_etag=e8"


def test_confirmed_featured_artists_are_read_only():
    item = {"artist": "Fix", "canonical": "Fix", "status": "CONFIRMED", "observations": 5, "primary_artists": ["P"],
            "sources": [], "last_observed_track": "", "manual_floor": None}
    out = _run(["auto_learn_featured.js"], "auto-learn-content",
               {f"GET {_AL}/featured-artists": ok({"total": 1, "counts": {"CONFIRMED": 1}, "etag": "e", "results": [item]})},
               'await act("edit", "Fix"); await save();')
    assert 'data-list-action="delete"' not in out["body"] and "feat-name" not in out["panel"] and not _writes(out)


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


def test_findings_are_sorted_open_first_then_by_severity_with_text_labels():
    body = _checks([_finding("alt", "error", True), _finding("info", "info"), _finding("schlimm", "error")])["body"]
    assert body.index("Befund schlimm") < body.index("Befund info") < body.index("Befund alt")
    for label in ("Fehler", "Hinweis", "Offen", "Bestätigt", "genre_aliases.yaml"):
        assert label in body


def test_confirming_a_finding_sends_check_and_key():
    out = _checks([_finding("x", "warning")], 'await act("confirm", "genre_alias_target x");')
    assert _writes(out)[0]["body"] == {"check": "genre_alias_target", "key": "x"} and "Befund x" in out["confirms"][0]


def test_open_action_leads_to_the_affected_entry():
    out = _checks([_finding("x", "warning")],
                  'await act("open", "genre_alias_target x"); toasts.push(String(window.location.href));')
    assert out["toasts"] == ["/mappings?type=genre-aliases&q=x"] and not _writes(out)
