// control_center/static/pages/mappings_filters.js
// Genre-Filter als Regel-Manager: Kategorien, Suche, Prüfstatus und vorgemerkte
// Änderungen. Geschrieben wird erst über "Prüfen und speichern" im Editor
// (Vorschau, ETag, Bestätigung); das Backend bewertet und speichert.
(function () {
  "use strict";

  const PAGE_SIZE = 25;
  const STATUS = { ok: ["ok", "Gültig"], root: ["neutral", "Root-Genre"], child: ["warning", "Untergenre"] };
  // Vorgemerkte Änderungen getrennt vom geladenen Stand: nach einem Neuladen
  // gelten sie für den neuen Stand weiter. Kategorie "" = ohne Kategorie.
  const ops = { removed: new Set(), added: new Map(), moved: new Map() };
  const view = { category: null, status: "", page: 1, adding: false, value: "", addCategory: null, selected: new Set(), query: "", sort: "file" };
  let data = null;
  let warnings = "";

  const esc = (v) => _escapeHtml(String(v));
  // Überschriften tragen in Klammern eine Erläuterung, die hier nur als Titel dient.
  const label = (name) => (name ? name.replace(/\s*\(.*\)\s*$/, "") : "Ohne Kategorie");
  const categories = () => (data && data.categories) || [];
  const baseCategories = () => new Map(data.values.map((v, i) => [v, (data.value_categories || [])[i] || ""]));
  const changeCount = () => ops.removed.size + ops.added.size + ops.moved.size;

  // Was der geladene Stand schon enthält (etwa nach dem Speichern), ist erledigt.
  function prune() {
    const base = baseCategories();
    const known = (name) => (name && !categories().includes(name) ? "" : name);
    ops.removed.forEach((v) => { if (!base.has(v)) ops.removed.delete(v); });
    ops.added.forEach((c, v) => { if (base.has(v)) ops.added.delete(v); else ops.added.set(v, known(c)); });
    ops.moved.forEach((c, v) => { if (!base.has(v) || base.get(v) === known(c)) ops.moved.delete(v); });
  }

  function items() {
    const base = baseCategories();
    return [...ops.added].map(([v, category]) => ({ v, category, added: true })).concat(
      data.values.filter((v) => !ops.removed.has(v))
        .map((v) => ({ v, category: ops.moved.has(v) ? ops.moved.get(v) : base.get(v) })));
  }

  function statusOf(value) {
    const genres = data.hierarchy_genres || {};
    const key = value.toLowerCase();
    if (!Object.prototype.hasOwnProperty.call(genres, key)) return "ok";
    return genres[key] === null ? "root" : "child";
  }

  function visible(all) {
    const q = view.query.trim().toLowerCase();
    const found = all.filter((i) => (view.category === null || i.category === view.category)
      && (!view.status || statusOf(i.v) === view.status) && i.v.toLowerCase().includes(q));
    // Nur die Anzeige: der Entwurf zum Speichern behält die Reihenfolge der Datei.
    return view.sort === "name" ? found.sort((a, b) => a.v.localeCompare(b.v, "de")) : found;
  }

  // Hinweis zum neuen Wert. Verbindlich prüft das Backend in der Vorschau.
  function addCheck() {
    const value = view.value.trim().toLowerCase();
    if (!value) return { kind: "", text: "Wird kleingeschrieben gespeichert." };
    const existing = items().find((i) => i.v.toLowerCase() === value);
    if (existing) return { kind: "error", text: `„${value}“ steht schon in „${label(existing.category)}“.` };
    if (statusOf(value) !== "ok") return { kind: "warn", text: `„${value}“ ist ein Genre der Hierarchie und würde aus den Secondary-Genres entfernt.` };
    return { kind: "ok", text: "Neuer Filterwert, kein Genre der Hierarchie." };
  }
  const HINT_TONE = { error: "text-red", warn: "text-yellow", ok: "text-green", "": "text-secondary" };

  // ── Darstellung ────────────────────────────────────────────────────────

  function categoryEntries(all) {
    const names = categories();
    if (!names.length) return [];
    const entries = [[null, "Alle Kategorien"], ...names.map((n) => [n, label(n)])];
    if (all.some((i) => !i.category)) entries.push(["", label("")]);
    return entries.map(([name, text]) => {
      const own = all.filter((i) => name === null || i.category === name);
      return { name, text, count: own.length, todo: name === null ? 0 : own.filter((i) => statusOf(i.v) === "child").length };
    });
  }

  function options(selected) {
    return categories().concat("").map((n) => `<option value="${esc(n)}"${n === selected ? " selected" : ""}>${esc(label(n))}</option>`).join("");
  }

  function navHtml(entries) {
    return `<nav class="cc-rm-cats list-group list-group-flush" aria-label="Kategorien">${entries.map((e, n) => `
      <button type="button" id="flt-cat-${n}" class="list-group-item list-group-item-action${view.category === e.name ? " active" : ""}"
        data-action="flt-cat" data-index="${n}" aria-pressed="${view.category === e.name}" title="${esc(e.name === null ? e.text : e.name || e.text)}">
        <span class="me-auto">${esc(e.text)}</span>${e.todo ? `<span class="badge bg-yellow-lt">${ccIcon("alert", "icon-sm me-1")}${e.todo}</span>` : ""}
        <span class="text-secondary small">${e.count}</span></button>`).join("")}</nav>`;
  }

  function barHtml(all, entries) {
    const count = (s) => all.filter((i) => statusOf(i.v) === s).length;
    const pills = [["", "Alle", all.length], ["ok", "Gültig", count("ok")], ["root", "Root-Genre", count("root")], ["child", "Zu prüfen", count("child")]];
    const select = entries.length ? `<select class="form-select form-select-sm cc-rm-catselect" id="flt-cat-select" data-field="flt-cat-select" aria-label="Kategorie">${entries.map((e, n) =>
      `<option value="${n}"${view.category === e.name ? " selected" : ""}>${esc(e.text)} (${e.count})</option>`).join("")}</select>` : "";
    return `<div class="cc-rm-bar">${select}<div class="cc-rm-pills">${pills.map(([v, text, n]) =>
      `<button type="button" id="flt-pill-${v || "all"}" class="cc-list-pill${view.status === v ? " active" : ""}${v === "child" && n ? " text-yellow" : ""}" data-action="flt-status" data-status="${v}" aria-pressed="${view.status === v}">${text} <strong>${n}</strong></button>`).join("")}</div></div>`;
  }

  function addHtml() {
    if (!view.adding) return "";
    const hint = addCheck();
    const selected = view.addCategory ?? view.category ?? categories()[0] ?? "";
    const select = categories().length ? `<div class="col-8 col-md-4"><select class="form-select" id="flt-add-cat" data-field="flt-add-cat" aria-label="Kategorie">${options(selected)}</select></div>` : "";
    return `<div class="cc-rm-add"><div class="row g-2">
        <div class="col-12 col-md"><input class="form-control${hint.kind === "error" ? " is-invalid" : ""}" id="flt-add-value" data-field="flt-add-value" value="${esc(view.value)}"
          placeholder="Neuer Filterwert" aria-label="Neuer Filterwert" aria-describedby="flt-add-hint"></div>${select}
        <div class="col-4 col-md-auto"><button type="button" class="btn btn-primary w-100" data-action="flt-add">Vormerken</button></div></div>
      <div id="flt-add-hint" class="small mt-1 ${HINT_TONE[hint.kind]}" role="status">${esc(hint.text)}</div></div>`;
  }

  function rowHtml(item, n) {
    const status = statusOf(item.v);
    const parent = status === "child" ? `<div class="text-secondary small">Untergenre von ${esc(data.hierarchy_genres[item.v.toLowerCase()])}</div>` : "";
    const category = categories().length ? esc(label(item.category)) : "";
    return `<tr class="${status === "child" ? "cc-list-todo" : ""}">
      <td><input type="checkbox" class="form-check-input m-0" id="flt-sel-${n}" data-field="flt-sel" data-value="${esc(item.v)}"${view.selected.has(item.v) ? " checked" : ""} aria-label="${esc(item.v)} auswählen"></td>
      <td class="text-break"><strong>${esc(item.v)}</strong>${item.added ? ' <span class="badge bg-green-lt">neu</span>' : ""}<div class="d-md-none text-secondary small">${category}</div></td>
      <td class="d-none d-md-table-cell text-secondary">${category}</td>
      <td>${ccStatusBadge(...STATUS[status])}${parent}</td>
      <td><button type="button" class="btn btn-sm btn-icon btn-ghost-danger" data-action="flt-remove" data-value="${esc(item.v)}" title="Entfernen vormerken" aria-label="${esc(item.v)} entfernen">${ccIcon("trash")}</button></td></tr>`;
  }

  function draftBarHtml() {
    const n = changeCount();
    if (!n && !view.selected.size) return "";
    const move = categories().length ? `<select class="form-select form-select-sm w-auto" id="flt-move" data-field="flt-move" aria-label="In Kategorie verschieben">
        <option value="-">Verschieben nach …</option>${options(null)}</select>` : "";
    const selection = view.selected.size ? `<span class="small">${view.selected.size} ausgewählt</span>${move}
        <button type="button" class="btn btn-sm btn-ghost-danger" data-action="flt-remove-selected">${ccIcon("trash", "me-1")}Entfernen</button>` : "";
    const pending = n ? `<span class="badge bg-yellow-lt ms-auto">${n} Änderung${n === 1 ? "" : "en"} vorgemerkt</span>
        <button type="button" class="btn btn-sm" data-action="flt-undo">Verwerfen</button>
        <button type="button" class="btn btn-sm btn-primary" data-action="edit-list" data-type="genre-filters">Prüfen und speichern</button>` : "";
    return `<div class="cc-rm-draft">${selection}${pending}</div>`;
  }

  function draw() {
    const body = document.getElementById("mappings-pane-body");
    if (!body || !data) return;
    const focused = document.activeElement && document.activeElement.id;
    const all = items();
    const entries = categoryEntries(all);
    const found = visible(all);
    const pages = Math.max(1, Math.ceil(found.length / PAGE_SIZE));
    view.page = Math.min(view.page, pages);
    const from = (view.page - 1) * PAGE_SIZE;
    const slice = found.slice(from, from + PAGE_SIZE);
    const pageButton = (step, symbol, text, off) => `<button type="button" id="flt-page-${step > 0 ? "next" : "prev"}" class="btn btn-sm btn-icon" data-action="flt-page" data-step="${step}" aria-label="${text}"${off ? " disabled" : ""}>${symbol}</button>`;
    body.innerHTML = `${warnings ? `<div class="card-body pb-0">${warnings}</div>` : ""}
      <div class="cc-rm${entries.length ? "" : " cc-rm-flat"}">${entries.length ? navHtml(entries) : ""}
      <div class="cc-rm-main">${barHtml(all, entries)}${addHtml()}
        <div class="table-responsive"><table class="table table-vcenter card-table"><thead><tr>
          <th class="w-1"><input type="checkbox" class="form-check-input m-0" id="flt-all" data-field="flt-all" aria-label="Alle auf dieser Seite auswählen"${slice.length && slice.every((i) => view.selected.has(i.v)) ? " checked" : ""}></th>
          <th>Filterwert</th><th class="d-none d-md-table-cell">Kategorie</th><th>Prüfung</th><th class="w-1"></th></tr></thead>
          <tbody>${slice.map(rowHtml).join("") || '<tr><td colspan="5" class="text-secondary">Kein Filter passt zur Auswahl.</td></tr>'}</tbody></table></div>
        <div class="cc-rm-foot"><span class="text-secondary small">${found.length ? from + 1 : 0}–${from + slice.length} von ${found.length}</span>
          <div class="btn-list ms-auto flex-nowrap align-items-center">${pageButton(-1, "‹", "Vorherige Seite", view.page <= 1)}
            <span class="text-secondary small">Seite ${view.page} / ${pages}</span>${pageButton(1, "›", "Nächste Seite", view.page >= pages)}</div></div>
        ${draftBarHtml()}
      </div></div>`;
    if (focused && focused.startsWith("flt-")) document.getElementById(focused)?.focus?.();
  }

  // ── Änderungen vormerken ───────────────────────────────────────────────

  function add() {
    const value = view.value.trim().toLowerCase();
    if (!value || addCheck().kind === "error") { draw(); document.getElementById("flt-add-value")?.focus?.(); return; }
    const category = view.addCategory ?? view.category ?? categories()[0] ?? "";
    // Ein zum Entfernen vorgemerkter Wert bleibt einfach erhalten.
    if (ops.removed.delete(value)) move([value], category);
    else ops.added.set(value, category);
    Object.assign(view, { value: "", page: 1, status: "", category: categories().length ? category : null });
    view.selected.clear();
    draw();
    document.getElementById("flt-add-value")?.focus?.();
  }

  function move(values, category) {
    const base = baseCategories();
    values.forEach((v) => {
      if (ops.added.has(v)) ops.added.set(v, category);
      else if (base.get(v) === category) ops.moved.delete(v);
      else ops.moved.set(v, category);
    });
  }

  function remove(values) {
    values.forEach((v) => {
      if (!ops.added.delete(v)) { ops.removed.add(v); ops.moved.delete(v); }
      view.selected.delete(v);
    });
  }

  async function undo() {
    const discard = await ccConfirm({ title: "Änderungen verwerfen?", text: "Alle vorgemerkten Änderungen gehen verloren.", confirmLabel: "Verwerfen", danger: true });
    if (!discard) return;
    ops.removed.clear(); ops.added.clear(); ops.moved.clear(); view.selected.clear();
    draw();
  }

  const CLICKS = {
    "flt-cat": (el) => { const entry = categoryEntries(items())[Number(el.dataset.index)]; if (entry) Object.assign(view, { category: entry.name, page: 1 }); },
    "flt-status": (el) => Object.assign(view, { status: el.dataset.status, page: 1 }),
    "flt-page": (el) => { view.page += Number(el.dataset.step); },
    "flt-new": () => Object.assign(view, { adding: !view.adding, value: "", addCategory: null }),
    "flt-remove": (el) => remove([el.dataset.value]),
    "flt-remove-selected": () => remove([...view.selected]),
  };

  function onClick(event) {
    const el = event.target && event.target.closest ? event.target.closest("[data-action]") : null;
    if (!el || !data) return;
    const action = el.dataset.action;
    if (action === "flt-add") add();
    else if (action === "flt-undo") undo();
    else if (CLICKS[action]) {
      CLICKS[action](el);
      draw();
      if (action === "flt-new" && view.adding) document.getElementById("flt-add-value")?.focus?.();
    }
  }

  function onChange(event) {
    const el = event.target;
    const field = el && el.dataset && el.dataset.field;
    if (!field || !data) return;
    if (field === "flt-add-cat") { view.addCategory = el.value; return; }
    if (field === "flt-cat-select") CLICKS["flt-cat"]({ dataset: { index: el.value } });
    else if (field === "flt-sel") { if (el.checked) view.selected.add(el.dataset.value); else view.selected.delete(el.dataset.value); }
    else if (field === "flt-all") {
      visible(items()).slice((view.page - 1) * PAGE_SIZE, view.page * PAGE_SIZE)
        .forEach((i) => { if (el.checked) view.selected.add(i.v); else view.selected.delete(i.v); });
    } else if (field === "flt-move" && el.value !== "-") { move([...view.selected], el.value); view.selected.clear(); }
    else return;
    draw();
  }

  // Beim Tippen nur den Hinweis ersetzen: ein Neuzeichnen würde den Cursor verschieben.
  function onInput(event) {
    const el = event.target;
    if (!el || !el.dataset || el.dataset.field !== "flt-add-value" || !data) return;
    view.value = String(el.value || "");
    const hint = addCheck();
    const box = document.getElementById("flt-add-hint");
    if (box) { box.textContent = hint.text; box.className = `small mt-1 ${HINT_TONE[hint.kind]}`; }
    el.classList?.toggle("is-invalid", hint.kind === "error");
  }

  function onKeydown(event) {
    const el = event.target;
    if (event.key !== "Enter" || !el || !el.dataset || el.dataset.field !== "flt-add-value" || !data) return;
    event.preventDefault?.();
    view.value = String(el.value || "");
    add();
  }

  window.ccMappingsFilters = {
    // Aufruf aus mappings.js, sobald der Typ sichtbar ist oder sich Suche/Bestand ändern.
    render(response, query, warningsBlock, sort) {
      data = response;
      warnings = warningsBlock || "";
      if (query !== view.query) { view.query = query; view.page = 1; }
      if (sort && sort !== view.sort) { view.sort = sort; view.page = 1; }
      prune();
      const present = new Set(items().map((i) => i.v));
      view.selected.forEach((v) => { if (!present.has(v)) view.selected.delete(v); });
      if (view.category && !categories().includes(view.category)) view.category = null;
      draw();
    },
    // Entwurf für Vorschau und Speichern: Bestand samt vorgemerkter Änderungen.
    draft() {
      const values = data.values.filter((v) => !ops.removed.has(v)).concat([...ops.added.keys()]);
      const assigned = [...ops.moved, ...ops.added].map(([v, category]) => [v, category || null]);
      return { values, value_categories: Object.fromEntries(assigned), etag: data.etag };
    },
  };

  const root = document.getElementById("mappings-root");
  if (root) {
    root.addEventListener("click", onClick);
    root.addEventListener("change", onChange);
    root.addEventListener("input", onInput);
    root.addEventListener("keydown", onKeydown);
  }
  window.addEventListener("beforeunload", (event) => { if (changeCount()) event.preventDefault(); });
})();
