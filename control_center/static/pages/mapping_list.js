// control_center/static/pages/mapping_list.js
// Gemeinsamer Baustein der Verwaltungslisten (Artist-Genres, Artist-Identität,
// Auto Learn, Konsistenzprüfung): Kennzahlen, Filter, Suche, Blättern, Zeilenaktionen
// und das Bearbeiten-Panel (_list_panel.html). Die Seiten liefern nur Beschriftungen,
// Zeileninhalt und API-Aufrufe; Fachregeln entscheidet allein das Backend.
//
// Suchfeld und Filter werden einmal gezeichnet. Neu gezeichnet werden nur Kennzahlen,
// Tabelle und Fuß, damit Fokus und Eingaben beim Tippen erhalten bleiben.
(function () {
  "use strict";

  const PAGE_SIZE = 25;
  const esc = (value) => _escapeHtml(value == null ? "" : String(value));
  const fmt = (value) => Number(value || 0).toLocaleString("de-DE");
  const fold = (value) => String(value == null ? "" : value).toLocaleLowerCase("de-DE");
  const $ = (id) => document.getElementById(id);

  // ── Bearbeiten-Panel ───────────────────────────────────────────────────

  const panel = {
    current: null, busy: false, force: false,

    instance() {
      const Offcanvas = window.tabler && window.tabler.Offcanvas;
      return Offcanvas ? Offcanvas.getOrCreateInstance($("list-panel")) : null;
    },

    // opts: { sub, title, html, notice, saveLabel, save(), fields: [chipField …] }
    // Ohne `save` ist das Panel reine Anzeige.
    open(opts) {
      this.current = opts;
      this.force = false;
      $("list-panel-sub").textContent = opts.sub || "";
      $("list-panel-title").textContent = opts.title;
      $("list-panel-body").innerHTML = (opts.notice
        ? `<div class="alert alert-warning" role="alert">${ccIcon("alert", "me-2")}${esc(opts.notice)}</div>` : "") + opts.html;
      $("list-panel-status").textContent = "";
      $("list-panel-save").hidden = !opts.save;
      $("list-panel-save-label").textContent = opts.saveLabel || "Speichern";
      this.setBusy(false);
      opts.initial = this.snapshot();
      this.instance()?.show();
    },

    // Alle Eingaben als Text: Vergleich mit dem Stand beim Öffnen zeigt ungespeicherte Änderungen.
    snapshot() {
      const values = [...$("list-panel-body").querySelectorAll("input, textarea, select")].map((input) => input.value);
      return JSON.stringify([values, (this.current?.fields || []).map((field) => field.items)]);
    },
    dirty() { return !!this.current?.save && this.snapshot() !== this.current.initial; },
    value(id) { return ($(id)?.value || "").trim(); },
    close() { if (!this.current) return; this.force = true; this.instance()?.hide(); },
    setBusy(busy) {
      this.busy = busy;
      if (!$("list-panel")) return;
      $("list-panel-save").disabled = busy;
      $("list-panel-body").querySelectorAll("[data-list-action]").forEach((button) => { button.disabled = busy; });
      $("list-panel-status").textContent = busy ? "Wird gespeichert …" : "";
    },
  };

  function bindPanel() {
    const root = $("list-panel");
    if (!root) return;
    root.addEventListener("hide.bs.offcanvas", async (event) => {
      if (panel.force || !panel.dirty()) return;
      event.preventDefault();
      const discard = await ccConfirm({
        title: "Änderungen verwerfen?", text: "Deine Eingaben sind noch nicht gespeichert.",
        confirmLabel: "Verwerfen", danger: true,
      });
      if (discard) panel.close();
    });
    root.addEventListener("hidden.bs.offcanvas", () => { panel.current = null; });
    window.addEventListener("beforeunload", (event) => { if (panel.dirty()) event.preventDefault(); });
    $("list-panel-form").addEventListener("submit", (event) => {
      event.preventDefault();
      if (panel.busy || !panel.current?.save) return;
      // Noch nicht hinzugefügter Text im Chip-Feld gehört zur Eingabe.
      if ((panel.current.fields || []).every((field) => field.addPending())) panel.current.save();
    });
  }

  // ── Mehrfachwerte (Secondary-Genres, Primary Artists) ──────────────────

  function chipField({ id, label, items, max, placeholder, taken }) {
    const field = {
      id,
      items: [...(items || [])],
      html() {
        return `<div class="mb-3"><label class="form-label" for="${id}">${esc(label)}</label>
          <div class="d-flex flex-wrap gap-1 mb-2" id="${id}-chips">${field.chips()}</div>
          <div class="input-group"><input class="form-control" id="${id}" type="text" maxlength="200" placeholder="${esc(placeholder)}">
            <button type="button" class="btn" data-chip-add="${id}">${ccIcon("plus", "me-1")}Hinzufügen</button></div></div>`;
      },
      chips() {
        return field.items.map((name, index) => `<span class="badge bg-secondary-lt cc-mapping-chip">${esc(name)}<button type="button"
          class="btn-close ms-1" data-chip-remove="${id}" data-index="${index}" aria-label="${esc(name)} entfernen"></button></span>`).join("")
          || '<span class="text-secondary small">Keine Einträge</span>';
      },
      redraw() { $(`${id}-chips`).innerHTML = field.chips(); },
      // true: nichts offen oder übernommen; false: Eingabe ist ungültig.
      addPending() {
        const input = $(id);
        const name = (input?.value || "").trim();
        if (!name) return true;
        if ([...field.items, ...(taken ? taken() : [])].some((value) => fold(value) === fold(name))) {
          ccToast("warning", "Bereits vorhanden", `„${name}“ ist schon eingetragen.`);
          return false;
        }
        if (field.items.length >= max) {
          ccToast("warning", "Limit erreicht", `Maximal ${max} Einträge sind erlaubt.`);
          return false;
        }
        field.items.push(name);
        input.value = "";
        field.redraw();
        return true;
      },
    };
    return field;
  }

  function bindChips() {
    const body = $("list-panel-body");
    if (!body) return;
    const byId = (id) => (panel.current?.fields || []).find((field) => field.id === id);
    body.addEventListener("click", (event) => {
      const add = event.target.closest("[data-chip-add]");
      if (add) { byId(add.dataset.chipAdd)?.addPending(); $(add.dataset.chipAdd)?.focus(); return; }
      const remove = event.target.closest("[data-chip-remove]");
      if (!remove) return;
      const field = byId(remove.dataset.chipRemove);
      field?.items.splice(Number(remove.dataset.index), 1);
      field?.redraw();
    });
    body.addEventListener("keydown", (event) => {
      const add = event.key === "Enter" && event.target.id && body.querySelector(`[data-chip-add="${event.target.id}"]`);
      if (!add) return;
      event.preventDefault();
      byId(event.target.id)?.addPending();
    });
  }

  // ── Liste ──────────────────────────────────────────────────────────────

  // cfg: { content, refresh, title, unit, api, items(data), key(item), kpis(data),
  //        note, filters: [{ id, label, options(data), test(item, value) }], search(item),
  //        head: [html], row(item): [html], actions(item): [{ id, icon, label, tone }],
  //        create: { label, run }, onAction(id, item, button), emptyText, extra(data) }
  function create(cfg) {
    const content = $(cfg.content);
    const list = { data: null, busy: false, page: 1, query: "", filter: {}, load, mutate, find, render };
    if (!content) return list;
    list.query = ccQueryParam("q");
    const part = (name) => content.querySelector(`[data-part="${name}"]`);

    function find(key) { return list.data ? cfg.items(list.data).find((item) => cfg.key(item) === key) : undefined; }

    function visible() {
      const needle = fold(list.query.trim());
      return cfg.items(list.data).filter((item) =>
        (cfg.filters || []).every((f) => !list.filter[f.id] || f.test(item, list.filter[f.id]))
        && (!needle || fold(cfg.search(item)).includes(needle)));
    }

    function frame() {
      const filters = (cfg.filters || []).map((f) => `<select class="form-select form-select-sm w-auto" data-filter="${f.id}" aria-label="${esc(f.label)}"></select>`).join("");
      content.innerHTML = `<div class="row row-cards g-2 mb-3" data-part="kpis"></div>
        ${cfg.note ? `<div class="text-secondary small mb-3">${ccIcon("info", "icon-sm me-1")}${esc(cfg.note)}</div>` : ""}
        <div data-part="notice"></div>
        <div class="card"><div class="card-header">
          <h3 class="card-title me-auto">${esc(cfg.title)} <span class="text-secondary fw-normal" data-part="count"></span></h3>
          ${filters}
          <div class="input-icon cc-list-search"><span class="input-icon-addon">${ccIcon("search")}</span>
            <input type="search" class="form-control form-control-sm" data-part="search" placeholder="Suchen …"
              aria-label="${esc(cfg.title)} durchsuchen" value="${esc(list.query)}"></div>
          ${cfg.create ? `<button type="button" class="btn btn-sm btn-primary" data-list-create>${ccIcon("plus", "me-1")}${esc(cfg.create.label)}</button>` : ""}
        </div><div data-part="body"></div><div class="card-footer py-2" data-part="foot" hidden></div></div>
        <div data-part="extra"></div>`;
    }

    // Auswahl je Filter mit aktueller Anzahl; eine nicht mehr vorhandene Auswahl fällt auf „Alle“ zurück.
    function renderFilters() {
      (cfg.filters || []).forEach((f) => {
        const select = content.querySelector(`[data-filter="${f.id}"]`);
        const options = f.options(list.data);
        if (!options.some(([value]) => value === list.filter[f.id])) list.filter[f.id] = "";
        select.innerHTML = [["", `${f.label}: Alle`], ...options].map(([value, label]) => {
          const count = value ? ` (${fmt(cfg.items(list.data).filter((item) => f.test(item, value)).length)})` : "";
          return `<option value="${esc(value)}"${value === (list.filter[f.id] || "") ? " selected" : ""}>${esc(label)}${count}</option>`;
        }).join("");
      });
    }

    function actionButtons(item) {
      return cfg.actions(item).map((a) => `<button type="button" class="btn btn-sm btn-icon btn-ghost-${a.tone || "secondary"}"
        data-list-action="${a.id}" data-key="${esc(cfg.key(item))}" title="${esc(a.label)}" aria-label="${esc(`${cfg.key(item)}: ${a.label}`)}"
        ${list.busy ? "disabled" : ""}>${ccIcon(a.icon)}</button>`).join("");
    }

    function renderBody() {
      const all = cfg.items(list.data);
      const found = visible();
      const pages = Math.max(1, Math.ceil(found.length / PAGE_SIZE));
      list.page = Math.min(Math.max(1, list.page), pages);
      part("count").textContent = found.length === all.length ? `· ${fmt(all.length)}` : `· ${fmt(found.length)} von ${fmt(all.length)}`;
      const foot = part("foot");
      foot.hidden = !found.length;
      if (!found.length) {
        ccState.empty(part("body"), all.length ? "Keine Treffer" : cfg.emptyTitle || "Keine Einträge",
          all.length ? "Kein Eintrag passt zu Suche und Filter." : cfg.emptyText || "");
        return;
      }
      const from = (list.page - 1) * PAGE_SIZE;
      const slice = found.slice(from, from + PAGE_SIZE);
      part("body").innerHTML = `<div class="table-responsive"><table class="table table-vcenter card-table cc-list-table">
        <thead><tr>${cfg.head.join("")}<th class="w-1"><span class="visually-hidden">Aktionen</span></th></tr></thead>
        <tbody>${slice.map((item) => `<tr>${cfg.row(item).join("")}<td class="text-nowrap text-end">${actionButtons(item)}</td></tr>`).join("")}</tbody>
        </table></div>`;
      const step = (to, icon, label, off) => `<button type="button" class="btn btn-sm btn-icon" data-list-page="${to}" aria-label="${label}" ${off ? "disabled" : ""}>${icon}</button>`;
      foot.innerHTML = `<div class="d-flex align-items-center"><span class="text-secondary small">${fmt(from + 1)}–${fmt(from + slice.length)} von ${fmt(found.length)}</span>
        ${pages > 1 ? `<div class="btn-list ms-auto flex-nowrap align-items-center">${step(list.page - 1, "‹", "Vorherige Seite", list.page <= 1)}
          <span class="text-secondary small">Seite ${fmt(list.page)} / ${fmt(pages)}</span>${step(list.page + 1, "›", "Nächste Seite", list.page >= pages)}</div>` : ""}</div>`;
    }

    function render() {
      if (!list.data) return;
      if (!part("body")) frame();
      part("kpis").innerHTML = cfg.kpis(list.data).map(([label, value, sub]) => ccKpi(label, typeof value === "number" ? fmt(value) : value, sub)).join("");
      if (cfg.notice) part("notice").innerHTML = cfg.notice(list.data);
      renderFilters();
      renderBody();
      if (cfg.extra) part("extra").innerHTML = cfg.extra(list.data);
    }

    async function load() {
      if (!list.data) ccState.loading(content);
      const seq = (list.seq = (list.seq || 0) + 1);
      try {
        const data = await ccApi("GET", cfg.api);
        if (seq !== list.seq) return;
        // Daten und ETag bilden eine Einheit und werden nur zusammen ersetzt.
        list.data = data;
        if (data.error) {
          list.data = null;
          ccState.error(content, data.error, load);
          return;
        }
        render();
      } catch (err) {
        if (seq !== list.seq || err.status === 401) return;
        list.data = null;
        if (err.status === 403) { ccState.denied(content); return; }
        const retryable = !err.status || err.status >= 500;
        ccState.error(content, `${cfg.title} nicht erreichbar: ${err.message || "Unbekannter Fehler"}`, retryable ? load : undefined);
      }
    }

    // Ein Schreibvorgang: Erfolg meldet erst die Antwort des Backends. Bei einem
    // Änderungskonflikt werden die aktuellen Daten geladen; `reopen` zeigt sie im Panel.
    async function mutate(request, { ok, fail, reopen, known }) {
      if (list.busy) return false;
      list.busy = true;
      panel.setBusy(true);
      if (part("body")) renderBody();
      let done = false;
      try {
        const result = await request();
        ccToast("ok", result?.changed === false ? "Nichts zu ändern" : ok, result?.message || "Gespeichert.");
        panel.close();
        done = true;
      } catch (err) {
        list.busy = false;
        panel.setBusy(false);
        const code = err.body?.error?.code;
        if (err.status === 401) return false;
        if (known && known[code]) {
          ccToast("warning", known[code], err.message);
        } else if (err.status === 409) {
          ccToast("warning", "Änderungskonflikt", "Die Daten wurden zwischenzeitlich geändert. Es wurde nichts überschrieben; der aktuelle Stand ist geladen.");
          await load();
          if (panel.current && reopen) reopen("Die Daten wurden zwischenzeitlich geändert. Hier steht der aktuelle Stand; deine Eingabe wurde nicht gespeichert.");
          return false;
        } else {
          ccToast("error", fail, err.message || "Unbekannter Fehler");
        }
        if (part("body")) renderBody();
        return false;
      }
      list.busy = false;
      await load();
      return done;
    }

    content.addEventListener("click", (event) => {
      if (event.target.closest("[data-list-create]")) { cfg.create.run(); return; }
      const page = event.target.closest("[data-list-page]");
      if (page) { list.page = Number(page.dataset.listPage); renderBody(); return; }
      runAction(event);
    });
    content.addEventListener("input", (event) => {
      if (event.target.dataset.part !== "search") return;
      list.query = event.target.value;
      list.page = 1;
      renderBody();
    });
    content.addEventListener("change", (event) => {
      if (!event.target.dataset.filter) return;
      list.filter[event.target.dataset.filter] = event.target.value;
      list.page = 1;
      renderBody();
    });
    $("list-panel-body")?.addEventListener("click", runAction);

    function runAction(event) {
      const button = event.target.closest("[data-list-action]");
      if (!button || list.busy) return;
      const item = find(button.dataset.key);
      if (item) cfg.onAction(button.dataset.listAction, item, button);
    }

    $(cfg.refresh)?.addEventListener("click", () => {
      if (part("body")) ccState.loading(part("body"));
      load();
    });
    checkAuth().then((who) => { if (who) load(); });
    return list;
  }

  bindPanel();
  bindChips();

  window.ccList = {
    create, panel, chipField, esc, fmt,
    // Zweite Zeile unter dem Namen: ersetzt auf schmalen Bildschirmen die ausgeblendeten Spalten.
    mobileLine: (html) => (html ? `<div class="d-lg-none text-secondary small text-break">${html}</div>` : ""),
    wide: (html, cls = "text-break") => `<td class="d-none d-lg-table-cell ${cls}">${html || '<span class="text-secondary">–</span>'}</td>`,
    wideHead: (label) => `<th class="d-none d-lg-table-cell">${esc(label)}</th>`,
    field: ({ id, label, value, hint, readonly }) => `<div class="mb-3"><label class="form-label" for="${id}">${esc(label)}</label>
      <input class="form-control" id="${id}" type="text" maxlength="200" value="${esc(value)}" ${readonly ? "readonly" : ""}>
      ${hint ? `<div class="form-hint">${esc(hint)}</div>` : ""}</div>`,
    learnBadge(status) {
      const [color, icon] = { OBSERVED: ["yellow", "eye"], LEARNED: ["teal", "check"], CONFIRMED: ["green", "check"] }[status] || ["secondary", "info"];
      return `<span class="badge bg-${color}-lt">${ccIcon(icon, "icon-sm me-1")}${esc(status || "–")}</span>`;
    },
  };
})();
