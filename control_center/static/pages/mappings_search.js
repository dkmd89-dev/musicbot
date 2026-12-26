// control_center/static/pages/mappings_search.js
// Genre-Mappings: Suche über alle Mapping-Typen mit „Verwendet in“. Nur lesend.
// Die fünf Typen kommen aus dem Bestand von mappings.js, Artist-Zuordnungen und
// Track-Zahlen aus den vorhandenen Endpunkten. Namen werden nur ohne Rücksicht
// auf Groß-/Kleinschreibung verglichen; was ein Tag zur Laufzeit wird,
// entscheidet allein das Backend.
(function () {
  "use strict";

  const MAX_NAMES = 50;
  const MIN_LENGTH = 2;
  const TYPES = ["channel-genre", "genre-aliases", "genre-filters", "special-channels", "genre-hierarchy"];
  // Quellen außerhalb dieser Seite; geladen beim ersten Suchen und nach „Neu laden“.
  const EXTRA = {
    artists: { label: "Artist-Genres", url: "/api/v1/library/artists/genre-mappings" },
    learned: { label: "Auto Learn", url: "/api/v1/admin/mapping-checks/learn-genre?include_confirmed=true" },
    usage: { label: "Track-Zahlen aus Navidrome", url: "/api/v1/admin/genre-analysis" },
  };

  const input = document.getElementById("mappings-search-all");
  const result = document.getElementById("mappings-search-result");
  if (!input || !result) return;

  const esc = (value) => _escapeHtml(value == null ? "" : String(value));
  const fmt = (n) => Number(n).toLocaleString("de-DE");
  const extra = {};
  const toggled = new Map();
  let query = "";
  // Ziel und Namen der „Verwendung“ im Bearbeiten-Panel.
  let usagePanel = null;

  function loadExtra(force) {
    Object.entries(EXTRA).forEach(([id, source]) => {
      if (extra[id] && !force && !extra[id].error) return;
      const entry = (extra[id] = { loading: true });
      ccApi("GET", source.url).then((body) => {
        // Antworten mit `error` sind keine leere Liste: die Quelle gilt als nicht durchsucht.
        if (!body || body.error || (id === "usage" && !body.available)) entry.error = true;
        else entry.body = body;
      }, () => { entry.error = true; }).then(() => { entry.loading = false; render(); });
    });
  }

  // Name → Fundstellen über alle geladenen Quellen.
  function collect() {
    const names = new Map();
    const add = (name, group, text, open) => {
      if (name === null || name === undefined || name === "") return;
      const key = String(name).toLowerCase();
      if (!names.has(key)) names.set(key, { key, name: String(name), places: [] });
      names.get(key).places.push({ group, text, open, written: String(name) });
    };
    const body = (id) => window.ccMappingsPage.bodyOf(id) || {};
    const type = (id, q) => ({ type: id, q });

    // Die Hierarchie zuerst: ihre Schreibweise wird zum angezeigten Namen.
    (body("genre-hierarchy").entries || []).forEach((e) => {
      const open = type("genre-hierarchy", e.genre);
      const root = e.parent === null || e.parent === undefined;
      add(e.genre, "Genre-Hierarchie", root ? "Wurzel" : `Unter ${e.parent}`, open);
      if (!root) add(e.parent, "Genre-Hierarchie", `Oberbegriff von ${e.genre}`, open);
    });

    (body("channel-genre").entries || []).forEach((e) => {
      const open = type("channel-genre", e.key);
      add(e.key, "Channel-Genre", `Kanal mit Genre ${e.primary}`, open);
      add(e.primary, "Channel-Genre", `Primär bei Kanal ${e.key}`, open);
      (e.secondary || []).forEach((g) => add(g, "Channel-Genre", `Sekundär bei Kanal ${e.key}`, open));
    });
    (body("genre-aliases").entries || []).forEach((e) => {
      add(e.key, "Genre-Aliase", `Alias für ${e.canonical}`, type("genre-aliases", e.key));
      add(e.canonical, "Genre-Aliase", `Zielgenre von ${e.key}`, type("genre-aliases", e.key));
    });
    (body("genre-filters").values || []).forEach((v) => add(v, "Genre-Filter", "Steht im Filter", type("genre-filters", v)));
    (body("special-channels").categories || []).forEach((c) =>
      (c.channels || []).forEach((ch) => add(ch, "Spezialkanäle", `Kanal in Kategorie ${c.name}`, type("special-channels", ch))));
    const artist = (list, group, page) => (list || []).forEach((a) => {
      const label = a.display_name || a.artist || a.key;
      const open = { page: `${page}?q=${encodeURIComponent(a.key || a.artist)}` };
      add(a.primary, group, `Primär bei ${label}`, open);
      (a.secondary || []).forEach((g) => add(g, group, `Sekundär bei ${label}`, open));
    });
    artist(extra.artists?.body?.entries, "Artist-Genres", "/artist-genres");
    artist(extra.learned?.body?.results, "Auto Learn", "/auto-learn/learn-genre");
    return names;
  }

  function matches() {
    const needle = query.toLowerCase();
    const rank = (n) => (n.key === needle ? 0 : n.key.startsWith(needle) ? 1 : 2);
    return [...collect().values()].filter((n) => n.key.includes(needle))
      .sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name, "de"));
  }

  function sourceState() {
    const waiting = TYPES.filter((id) => window.ccMappingsPage.stateOf(id) === "loading").length
      + Object.values(extra).filter((e) => e.loading).length;
    const failed = [
      ...TYPES.filter((id) => window.ccMappingsPage.stateOf(id) === "error").map((id) => window.ccMappingsPage.typeInfo(id).title),
      ...Object.entries(extra).filter(([, e]) => e.error).map(([id]) => EXTRA[id].label),
    ];
    return { waiting, failed };
  }

  function placeHtml(place, name) {
    const spelled = place.written === name ? "" : ` <span class="text-secondary small">als „${esc(place.written)}“</span>`;
    const open = place.open.page
      ? `<a class="btn btn-sm btn-ghost-primary" href="${esc(apiUrl(place.open.page))}">Öffnen</a>`
      : `<button type="button" class="btn btn-sm btn-ghost-primary" data-search-open="${esc(place.open.type)}" data-q="${esc(place.open.q)}">Öffnen</button>`;
    return `<li class="d-flex align-items-center gap-2 py-1"><span class="me-auto text-break">${esc(place.text)}${spelled}</span>${open}</li>`;
  }

  // Fundstellen eines Namens nach Quelle samt Kurzfassung („Genre-Aliase 2 · 5 Tracks“).
  function summarize(entry) {
    const groups = new Map();
    entry.places.forEach((p) => groups.set(p.group, [...(groups.get(p.group) || []), p]));
    const usage = (extra.usage?.body?.rows || []).find((r) => r.genre.toLowerCase() === entry.key);
    const tracks = usage && usage.tracks ? ` · ${fmt(usage.tracks)} ${usage.tracks === 1 ? "Track" : "Tracks"}` : "";
    const summary = [...groups].map(([group, places]) => `${group} ${fmt(places.length)}`).join(" · ");
    return { groups, summary, tracks };
  }

  // Im Panel nur lesend, ohne Sprungziele: ein Wechsel würde den Entwurf verlassen.
  function renderUsage() {
    if (!usagePanel || usagePanel.el.isConnected === false) return;
    const all = collect();
    const { waiting, failed } = sourceState();
    const rows = usagePanel.names.map((name) => {
      const entry = all.get(name.toLowerCase());
      if (!entry) return `<div class="small text-break mb-1"><strong>${esc(name)}</strong> <span class="text-secondary">· keine Fundstelle</span></div>`;
      const { groups, summary, tracks } = summarize(entry);
      return `<details class="small mb-1"><summary class="text-break"><strong>${esc(name)}</strong> <span class="text-secondary">· ${esc(summary)}${tracks}</span></summary>
        <ul class="mb-1">${[...groups].map(([group, places]) => places.map((p) => `<li class="text-break">${esc(group)}: ${esc(p.text)}</li>`).join("")).join("")}</ul></details>`;
    });
    usagePanel.el.innerHTML = `<h4 class="text-uppercase text-secondary fs-5 mb-2">Verwendung</h4>${rows.join("")}`
      + (waiting ? '<div class="text-secondary small" role="status">Weitere Quellen werden geladen …</div>' : "")
      + (failed.length ? `<div class="text-warning small">${ccIcon("alert", "icon-sm me-1")}Nicht durchsucht: ${esc(failed.join(", "))}</div>` : "");
  }

  function nameHtml(entry, open) {
    const { groups, summary, tracks } = summarize(entry);
    const detail = open ? `<div class="mt-2">${[...groups].map(([group, places]) =>
      `<div class="subheader mt-2">${esc(group)}</div><ul class="list-unstyled mb-0">${places.map((p) => placeHtml(p, entry.name)).join("")}</ul>`).join("")}</div>` : "";
    return `<div class="list-group-item">
      <button type="button" class="list-group-item-action d-flex align-items-start gap-2 w-100 p-0 border-0 bg-transparent text-reset text-start" data-search-toggle="${esc(entry.key)}" aria-expanded="${open}">
        ${ccIcon(open ? "chevron-down" : "chevron-right", "icon-sm mt-1 flex-shrink-0")}<span class="min-w-0"><strong class="text-break">${esc(entry.name)}</strong>
        <span class="d-block text-secondary small">Verwendet in: ${esc(summary)}${tracks}</span></span></button>${detail}</div>`;
  }

  function render() {
    renderUsage();
    const active = query.length >= MIN_LENGTH;
    result.hidden = !active;
    ["mappings-tiles", "mappings-pane"].forEach((id) => { const el = document.getElementById(id); if (el) el.hidden = active; });
    if (!active) { result.innerHTML = ""; return; }
    const { waiting, failed } = sourceState();
    const found = matches();
    const notice = (failed.length
      ? `<div class="alert alert-warning" role="alert">${ccIcon("alert", "me-2")}Nicht durchsucht: ${esc(failed.join(", "))}. Die Liste ist unvollständig.
          <button type="button" class="btn btn-sm ms-2" data-search-retry>Erneut laden</button></div>` : "")
      + (waiting ? '<div class="text-secondary small mb-2" role="status">Weitere Quellen werden geladen …</div>' : "");
    if (!found.length) {
      ccState.empty(result, waiting ? "Suche läuft" : "Keine Treffer",
        waiting ? "Noch sind nicht alle Quellen geladen." : "Kein Genre oder Kanal passt zur Suche.");
      result.innerHTML = notice + result.innerHTML;
      return;
    }
    const shown = found.slice(0, MAX_NAMES);
    result.innerHTML = `${notice}<div class="card"><div class="card-header"><h3 class="card-title">Treffer
        <span class="text-secondary fw-normal">· ${fmt(found.length)} Namen</span></h3></div>
      <div class="list-group list-group-flush">${shown.map((n) =>
        nameHtml(n, toggled.get(n.key) ?? (found.length === 1 || n.key === query.toLowerCase()))).join("")}</div>
      ${found.length > shown.length ? `<div class="card-footer text-secondary small">${fmt(shown.length)} von ${fmt(found.length)} angezeigt – Suche verfeinern.</div>` : ""}</div>`;
  }

  function setQuery(value) {
    query = value.trim();
    toggled.clear();
    if (query.length >= MIN_LENGTH) loadExtra(false);
    render();
  }

  input.addEventListener("input", () => setQuery(input.value || ""));
  result.addEventListener("click", (event) => {
    const closest = (name) => event.target?.closest?.(`[${name}]`);
    const toggle = closest("data-search-toggle");
    const open = closest("data-search-open");
    if (toggle) {
      const key = toggle.dataset.searchToggle;
      toggled.set(key, toggle.getAttribute("aria-expanded") !== "true");
      render();
    } else if (open) {
      input.value = "";
      setQuery("");
      window.ccMappingsPage.show(open.dataset.searchOpen, open.dataset.q);
    } else if (closest("data-search-retry")) {
      TYPES.filter((id) => window.ccMappingsPage.stateOf(id) === "error").forEach((id) => window.ccMappingsPage.reloadType(id));
      loadExtra(false);
      render();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "/" || /^(INPUT|TEXTAREA|SELECT)$/.test(event.target?.tagName || "")) return;
    event.preventDefault();
    input.focus();
  });
  document.getElementById("mappings-reload-btn")?.addEventListener("click", () => {
    if (query.length >= MIN_LENGTH) loadExtra(true);
    else Object.keys(extra).forEach((id) => delete extra[id]);
  });

  window.ccMappingsSearch = {
    refresh() { if (query.length >= MIN_LENGTH) render(); else renderUsage(); },
    // Aus dem Genre-Baum: die Suche mit diesem Namen öffnen.
    show(name) {
      input.value = name;
      setQuery(name);
      input.focus();
    },
    // Aus dem Bearbeiten-Panel: wo die genannten Namen vorkommen.
    usage(el, names) {
      usagePanel = el ? { el, names: [...new Set(names.filter(Boolean))] } : null;
      if (!usagePanel) return;
      loadExtra(false);
      renderUsage();
    },
  };
})();
