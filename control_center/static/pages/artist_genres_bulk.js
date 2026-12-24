// control_center/static/pages/artist_genres_bulk.js
// Artist-Genres: alle Alias-Hinweise gesammelt prüfen und übernehmen. Was eine
// Auswahl ergibt, berechnet die Vorschau des Backends; gespeichert wird in einem
// einzigen Schreibvorgang (alles oder nichts).
(function () {
  "use strict";

  const API = "/api/v1/library/artists/genre-mappings/alias-replacements";
  const esc = (v) => _escapeHtml(String(v));
  // Reine Schreibweise: gleich ohne Leerzeichen, Bindestriche und Groß-/Kleinschreibung.
  const flat = (v) => v.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
  const isSpelling = (hint) => flat(hint.value) === flat(hint.replacement);

  let list = null;
  let artists = [];     // { entry, hints } je Artist mit ersetzbaren Hinweisen
  let rules = [];       // { key, value, to, spelling, uses: [{ artist, hint, id }] }
  let selected = new Set();
  let preview = new Map(); // Artist-Key -> Änderung aus der Vorschau
  let summary = null;      // Vorschau zur aktuellen Auswahl, sonst null
  let seq = 0;
  const view = { mode: "rule", query: "", kind: "", open: new Set() };

  const el = (id) => document.getElementById(id);
  const hintId = (artist, hint) => `${artist.entry.key}|${hint.role}|${hint.value}`;
  const uses = () => rules.flatMap((r) => r.uses);
  const nameOf = (artist) => artist.entry.display_name || artist.entry.key;

  function collect(data) {
    const withHints = (data?.entries || [])
      .map((entry) => ({ entry, hints: (entry.issues || []).filter((i) => i.replacement) }))
      .filter((a) => a.hints.length);
    return { withHints, count: withHints.reduce((n, a) => n + a.hints.length, 0) };
  }

  function load() {
    artists = collect(list.data).withHints;
    const byKey = new Map();
    artists.forEach((artist) => artist.hints.forEach((hint) => {
      const key = JSON.stringify([hint.value, hint.replacement]);
      if (!byKey.has(key)) byKey.set(key, { key, value: hint.value, to: hint.replacement, spelling: isSpelling(hint), uses: [] });
      byKey.get(key).uses.push({ artist, hint, id: hintId(artist, hint) });
    }));
    rules = [...byKey.values()].sort((a, b) => b.uses.length - a.uses.length || a.value.localeCompare(b.value, "de"));
  }

  function payload() {
    const items = artists.map((artist) => ({
      artist: artist.entry.key, etag: artist.entry.etag,
      replace: artist.hints.filter((h) => selected.has(hintId(artist, h))).map(({ role, value }) => ({ role, value })),
    })).filter((item) => item.replace.length);
    return { items };
  }

  // ── Darstellung ────────────────────────────────────────────────────────

  function namesHtml(artist) {
    const before = [artist.entry.primary, ...artist.entry.secondary];
    const change = preview.get(artist.entry.key);
    const after = change ? [change.after.primary, ...change.after.secondary] : before;
    const chip = (name, tone) => `<span class="badge ${tone}">${esc(name)}</span>`;
    return `<span class="d-flex flex-wrap gap-1 align-items-center">${after.map((n, i) => chip(n, !before.includes(n) ? "bg-green-lt" : i ? "bg-secondary-lt" : "bg-teal-lt")).join("")}
      ${before.filter((n) => !after.includes(n)).map((n) => chip(n, "bg-red-lt text-decoration-line-through")).join("")}</span>`;
  }

  function checkbox(id, ids, label) {
    const n = ids.filter((i) => selected.has(i)).length;
    return `<input type="checkbox" class="form-check-input m-0 flex-shrink-0" id="${id}" data-ids="${esc(JSON.stringify(ids))}"
      data-mixed="${n > 0 && n < ids.length}"${n === ids.length ? " checked" : ""} aria-label="${esc(label)}">`;
  }

  function ruleHtml(rule, n) {
    const open = view.open.has(rule.key);
    const present = rule.uses.filter(({ artist }) => [artist.entry.primary, ...artist.entry.secondary]
      .some((name) => name.toLowerCase() === rule.to.toLowerCase())).length;
    const members = open ? `<div class="cc-bulk-sub">${rule.uses.map((u, i) => `<label class="d-flex gap-2 py-1 border-top">${checkbox(`ag-bulk-u${n}-${i}`, [u.id], nameOf(u.artist))}
      <span class="cc-bulk-grow"><span class="d-block">${esc(nameOf(u.artist))}</span>${namesHtml(u.artist)}</span></label>`).join("")}</div>` : "";
    return `<div class="list-group-item p-2"><div class="d-flex align-items-center gap-2">
        ${checkbox(`ag-bulk-r${n}`, rule.uses.map((u) => u.id), `${rule.value} durch ${rule.to} ersetzen`)}
        <button type="button" class="cc-bulk-rule" id="ag-bulk-o${n}" data-bulk="open" data-index="${n}" aria-expanded="${open}">
          <span><span class="text-secondary">${esc(rule.value)}</span> → <strong>${esc(rule.to)}</strong></span>
          <span class="badge ${rule.spelling ? "bg-green-lt" : "bg-yellow-lt"}">${rule.spelling ? "Schreibweise" : "Anderer Name"}</span>
          <span class="text-secondary small ms-auto">${rule.uses.length} Artist${rule.uses.length === 1 ? "" : "s"}</span>${ccIcon("chevron-down", "icon-sm")}</button></div>
      ${present ? `<div class="small text-secondary cc-bulk-sub">Bei ${present} schon vorhanden: dort entfällt nur „${esc(rule.value)}“.</div>` : ""}${members}</div>`;
  }

  function artistHtml(artist, n) {
    return `<label class="list-group-item p-2 d-flex gap-2">${checkbox(`ag-bulk-a${n}`, artist.hints.map((h) => hintId(artist, h)), nameOf(artist))}
      <span class="cc-bulk-grow"><strong class="d-block">${esc(nameOf(artist))}</strong>
        <span class="d-block small text-secondary mb-1">${artist.hints.map((h) => `${esc(h.value)} → ${esc(h.replacement)}`).join(" · ")}</span>${namesHtml(artist)}</span></label>`;
  }

  function matches(text) { return text.toLowerCase().includes(view.query.trim().toLowerCase()); }

  function render() {
    const box = el("ag-bulk-list");
    if (!box) return;
    const focused = document.activeElement && document.activeElement.id;
    const rows = view.mode === "rule"
      ? rules.map((r, n) => ({ r, n })).filter(({ r }) => (!view.kind || (view.kind === "spelling") === r.spelling)
          && matches(`${r.value} ${r.to} ${r.uses.map((u) => nameOf(u.artist)).join(" ")}`)).map(({ r, n }) => ruleHtml(r, n))
      : artists.map((a, n) => ({ a, n })).filter(({ a }) => matches(`${nameOf(a)} ${a.hints.map((h) => `${h.value} ${h.replacement}`).join(" ")}`))
          .map(({ a, n }) => artistHtml(a, n));
    box.innerHTML = rows.join("") || '<div class="list-group-item text-secondary">Kein Treffer.</div>';
    box.querySelectorAll?.('[data-mixed="true"]').forEach((input) => { input.indeterminate = true; });

    const spelled = rules.filter((r) => r.spelling).length;
    el("ag-bulk-modes").innerHTML = [["rule", `Nach Regel (${rules.length})`], ["artist", `Nach Artist (${artists.length})`]].map(([mode, text]) =>
      `<button type="button" id="ag-bulk-mode-${mode}" class="btn btn-sm${view.mode === mode ? " active" : ""}" data-bulk="mode" data-mode="${mode}" aria-pressed="${view.mode === mode}">${text}</button>`).join("");
    const kind = el("ag-bulk-kind");
    kind.hidden = view.mode !== "rule";
    kind.innerHTML = [["", "Alle Arten"], ["spelling", `Schreibweise (${spelled})`], ["other", `Anderer Name (${rules.length - spelled})`]]
      .map(([value, text]) => `<option value="${value}"${view.kind === value ? " selected" : ""}>${text}</option>`).join("");
    const changed = payload().items.length;
    el("ag-bulk-count").textContent = `${selected.size} von ${uses().length} Ersetzungen · ${changed} Artist${changed === 1 ? "" : "s"}`;
    el("ag-bulk-save").disabled = !summary;
    if (focused && focused.startsWith("ag-bulk-")) el(focused)?.focus?.();
  }

  // Jede Änderung der Auswahl holt das Ergebnis neu; nur die jüngste Antwort zählt.
  async function refresh() {
    const current = ++seq;
    summary = null;
    el("ag-bulk-message").innerHTML = "";
    const body = payload();
    if (!body.items.length) { preview = new Map(); render(); return; }
    render();
    try {
      const result = await ccApi("POST", `${API}/preview`, body);
      if (current !== seq) return;
      summary = result;
      preview = new Map(result.changes.map((change) => [change.artist, change]));
    } catch (err) {
      if (current !== seq || err.status === 401) return;
      if (err.status === 409) { await reload(err.message); return; }
      preview = new Map();
      el("ag-bulk-message").innerHTML = `<div class="alert alert-danger m-2" role="alert">${ccIcon("alert", "me-2")}${esc(err.message)}</div>`;
    }
    render();
  }

  // Der Stand hat sich geändert: neu laden, die noch gültige Auswahl behalten.
  async function reload(message) {
    ccToast("warning", "Stand wurde geändert", `${message} Es wurde nichts gespeichert.`);
    if (!(await list.load())) return;
    load();
    const still = new Set(uses().map((u) => u.id));
    selected = new Set([...selected].filter((id) => still.has(id)));
    await refresh();
  }

  async function save() {
    if (!summary || !el("ag-bulk-save") || el("ag-bulk-save").disabled) return;
    const body = payload();
    const duplicates = summary.removed_duplicates;
    const ok = await ccConfirm({
      title: `${summary.changed_artists} Artist${summary.changed_artists === 1 ? "" : "s"} ändern?`, confirmLabel: "Alle speichern",
      text: `${summary.replacements} Ersetzungen${duplicates ? `, davon entfallen ${duplicates} Einträge als Doppelte` : ""}.\n`
        + "Eine Sicherung der bisherigen Datei, ein Schreibvorgang: alles oder nichts.\nBeschreibungen bleiben unverändert.",
    });
    if (!ok) return;
    el("ag-bulk-save").disabled = true;
    try {
      const result = await ccApi("POST", API, body);
      ccToast("ok", "Alias-Hinweise übernommen", result.message);
      el("ag-bulk-close")?.click?.();
      await list.load();
    } catch (err) {
      if (err.status === 401) return;
      if (err.status === 409) { await reload(err.message); return; }
      ccToast("error", "Speichern fehlgeschlagen", err.message);
      el("ag-bulk-save").disabled = false;
    }
  }

  // Beim Öffnen gilt der geladene Stand; vorausgewählt sind nur reine Schreibweisen.
  function open() {
    load();
    Object.assign(view, { mode: "rule", query: "", kind: "" });
    view.open.clear();
    selected = new Set(uses().filter((u) => isSpelling(u.hint)).map((u) => u.id));
    preview = new Map();
    const search = el("ag-bulk-search");
    if (search) search.value = "";
    refresh();
  }

  function onClick(event) {
    const button = event.target?.closest?.("[data-bulk]");
    if (!button) return;
    const action = button.dataset.bulk;
    if (action === "save") { save(); return; }
    if (action === "pick") {
      selected = new Set(uses().filter((u) => button.dataset.pick === "all" || (button.dataset.pick === "spelling" && isSpelling(u.hint))).map((u) => u.id));
      refresh();
      return;
    }
    if (action === "mode") view.mode = button.dataset.mode;
    else if (action === "open") {
      const rule = rules[Number(button.dataset.index)];
      if (rule && !view.open.delete(rule.key)) view.open.add(rule.key);
    }
    render();
  }

  function onChange(event) {
    const input = event.target;
    if (input?.id === "ag-bulk-kind") { view.kind = input.value; render(); return; }
    if (!input?.dataset?.ids) return;
    JSON.parse(input.dataset.ids).forEach((id) => { if (input.checked) selected.add(id); else selected.delete(id); });
    refresh();
  }

  window.ccAliasBulk = {
    // Einstiegsleiste über der Liste; leer, wenn es nichts zu übernehmen gibt.
    notice(data) {
      const { withHints, count } = collect(data);
      if (!count) return "";
      return `<div class="alert alert-info d-flex flex-wrap align-items-center gap-2">${ccIcon("info")}
        <span><strong>${count} Alias-Hinweis${count === 1 ? "" : "e"}</strong> bei ${withHints.length} Artist${withHints.length === 1 ? "" : "s"}</span>
        <button type="button" class="btn btn-sm btn-primary ms-auto" data-bs-toggle="offcanvas" data-bs-target="#ag-bulk" data-bulk-open>Gesammelt prüfen</button></div>`;
    },
    init(created) {
      list = created;
      el("artist-genres-content")?.addEventListener("click", (event) => { if (event.target?.closest?.("[data-bulk-open]")) open(); });
      const panel = el("ag-bulk");
      if (!panel) return;
      panel.addEventListener("click", onClick);
      panel.addEventListener("change", onChange);
      panel.addEventListener("input", (event) => {
        if (event.target?.id === "ag-bulk-search") { view.query = String(event.target.value || ""); render(); }
      });
    },
  };
})();
