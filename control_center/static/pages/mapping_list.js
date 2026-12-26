// control_center/static/pages/mapping_list.js
// Gemeinsamer Baustein der Verwaltungslisten (Artist-Genres, Artist-Identität,
// Auto Learn, Konsistenzprüfung): Filterknöpfe mit Anzahl, Suche, Blättern, Zeilenaktionen
// und das Bearbeiten-Panel (_list_panel.html). Die Seiten liefern nur Beschriftungen,
// Zeileninhalt und API-Aufrufe; Fachregeln entscheidet allein das Backend.
//
// Suchfeld und Filter werden einmal gezeichnet. Neu gezeichnet werden nur Filterknöpfe,
// Einträge und Fuß, damit Fokus und Eingaben beim Tippen erhalten bleiben.
(function () {
  "use strict";

  const PAGE_SIZE = 25;
  // Obergrenze für „alle Einträge“: Sehr große Listen werden geblättert, damit das Zeichnen schnell bleibt.
  const MAX_ROWS = 500;
  // Marke der Einträge, die vor der alphabetischen Liste stehen.
  const PINNED = "!";
  const esc = (value) => _escapeHtml(value == null ? "" : String(value));
  const fmt = (value) => Number(value || 0).toLocaleString("de-DE");
  const fold = (value) => String(value == null ? "" : value).toLocaleLowerCase("de-DE");
  const $ = (id) => document.getElementById(id);

  // ── Bearbeiten-Panel ───────────────────────────────────────────────────

  const panel = {
    current: null, busy: false, force: false, note: "",

    instance() {
      const Offcanvas = window.tabler && window.tabler.Offcanvas;
      return Offcanvas ? Offcanvas.getOrCreateInstance($("list-panel")) : null;
    },

    // opts: { sub, title, html, notice, saveLabel, save(), remove: { label, run() }, fields: [chipField …],
    //         closeLabel, back() } – `back` ersetzt den Schließen-Knopf unten durch „Zurück“ zur vorigen Ansicht.
    // Ohne `save` ist das Panel reine Anzeige.
    open(opts) {
      if (!this.current) this.back = ccRememberFocus();
      this.current = opts;
      this.force = false;
      $("list-panel-sub").textContent = opts.sub || "";
      $("list-panel-title").textContent = opts.title;
      $("list-panel-body").innerHTML = (opts.notice
        ? `<div class="alert alert-warning" role="alert">${ccIcon("alert", "me-2")}${esc(opts.notice)}</div>` : "") + opts.html
        + (opts.save && this.note ? `<div class="text-secondary small mt-3">${ccIcon("info", "icon-sm me-1")}${esc(this.note)}</div>` : "");
      $("list-panel-status").textContent = "";
      $("list-panel-save").hidden = !opts.save;
      $("list-panel-remove").hidden = !opts.remove;
      $("list-panel-remove-label").textContent = opts.remove?.label || "";
      $("list-panel-save-label").textContent = opts.saveLabel || "Speichern";
      $("list-panel-close").textContent = opts.closeLabel || "Schließen";
      $("list-panel-close").hidden = !!opts.back;
      $("list-panel-back").hidden = !opts.back;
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
    // Fragt nach, bevor ungespeicherte Eingaben verloren gehen.
    async mayLeave() {
      return !this.dirty() || ccConfirm({
        title: "Änderungen verwerfen?", text: "Deine Eingaben sind noch nicht gespeichert.",
        confirmLabel: "Verwerfen", danger: true,
      });
    },
    close() { if (!this.current) return; this.force = true; this.instance()?.hide(); },
    setBusy(busy) {
      this.busy = busy;
      if (!$("list-panel")) return;
      $("list-panel-save").disabled = busy;
      $("list-panel-remove").disabled = busy;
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
      if (await panel.mayLeave()) panel.close();
    });
    root.addEventListener("hidden.bs.offcanvas", () => { panel.current = null; panel.back?.(); });
    window.addEventListener("beforeunload", (event) => { if (panel.dirty()) event.preventDefault(); });
    $("list-panel-back").addEventListener("click", async () => {
      const back = panel.current?.back;
      if (back && !panel.busy && await panel.mayLeave()) back();
    });
    $("list-panel-remove").addEventListener("click", () => { if (!panel.busy) panel.current?.remove?.run(); });
    $("list-panel-form").addEventListener("submit", (event) => {
      event.preventDefault();
      if (panel.busy || !panel.current?.save) return;
      // Noch nicht hinzugefügter Text im Chip-Feld gehört zur Eingabe.
      if ((panel.current.fields || []).every((field) => field.addPending())) panel.current.save();
    });
  }

  // ── Mehrfachwerte (Secondary-Genres, Primary Artists) ──────────────────

  function chipField({ id, label, items, max, placeholder, taken, list }) {
    const field = {
      id,
      items: [...(items || [])],
      html() {
        return `<div class="mb-3"><label class="form-label" for="${id}">${esc(label)}</label>
          <div class="d-flex flex-wrap gap-1 mb-2" id="${id}-chips">${field.chips()}</div>
          <div class="input-group"><input class="form-control" id="${id}" type="text" maxlength="200" placeholder="${esc(placeholder)}"${list ? ` list="${list}"` : ""}>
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

  // Was sich ändert, in Worten: Grundlage der Bestätigung vor dem Schreiben.
  function genreChangeText(item, body, preview) {
    // Verglichen wird mit dem gespeicherten Stand, den auch die Vorschau zugrunde legt.
    const before = preview.existing || item;
    const lines = [];
    if (!item) lines.push(`Neue Zuordnung mit Primary-Genre ${body.primary}.`);
    else if (preview.primary_changed) lines.push(`Primary-Genre: ${before.primary || "fehlt"} → ${body.primary}`);
    if (item && preview.added?.length) lines.push(`Neu: ${preview.added.join(", ")}`);
    if (preview.removed?.length) lines.push(`Entfällt: ${preview.removed.join(", ")}`);
    if (item && body.description !== (before.description || "")) lines.push(body.description ? "Die Beschreibung wird geändert." : "Die Beschreibung wird entfernt.");
    if (!lines.length) lines.push("Die Genre-Angaben werden neu geordnet.");
    return [...lines, ...(preview.warnings || []).map((text) => `Achtung: ${text}`)].join("\n");
  }

  // Die sechs Fragen zu einem Befund; ab `md` in zwei Spalten.
  function guidanceHtml(finding) {
    const hint = finding.guidance;
    if (!hint) return "";
    return `<dl class="row g-2 small mb-0">${[["Was ist los?", finding.message], ["Warum relevant?", hint.why],
      ["Betroffene Quellen", hint.sources.join(", ")], ["Auswirkungen", hint.impact], ["Was tun?", hint.todo], ["Mögliche Aktion", hint.action]]
      .map(([term, text]) => `<div class="col-12 col-md-6"><dt>${term}</dt><dd class="text-break mb-0">${esc(text)}</dd></div>`).join("")}</dl>`;
  }

  // Vergleich für `sorts`: deutsch sortiert nach dem gelieferten Text.
  const byText = (get) => (a, b) => String(get(a)).localeCompare(String(get(b)), "de");

  // Hinweis über der Liste: der dringlichste offene Eintrag mit dem Weg, ihn zu klären.
  // Zahlen stehen nur an den Filterknöpfen. Der Knopf läuft über `onAction` der Liste.
  function nextStep({ tone = "warning", title, text, action, label, key }) {
    return `<div class="alert alert-${tone} d-flex flex-column flex-md-row align-items-md-center gap-2" role="status">
      <div class="me-md-auto min-w-0"><strong>Nächster Schritt: ${esc(title)}</strong><div class="text-break">${esc(text)}</div></div>
      ${action ? `<button type="button" class="btn flex-shrink-0" data-list-action="${action}" data-key="${esc(key)}">${esc(label)}</button>` : ""}</div>`;
  }

  const allClear = (text) => `<div class="alert alert-success" role="status">${ccIcon("check", "me-2")}${esc(text)}</div>`;

  // ── Liste ──────────────────────────────────────────────────────────────

  // cfg: { content, refresh, title, api, items(data), key(item), search(item), note,
  //        find(data, key) und label(item), wenn eine Zeile mehrere Einträge bündelt,
  //        pills: { options(data): [[value, label, tone, hint]], test(item, value), initial }  Filterknöpfe mit Anzahl,
  //        filters: [{ id, label, options(data), test(item, value) }]           zusätzliche Auswahlfelder,
  //        exclusive (Knopf und Auswahlfeld ersetzen einander), info(data, gefundene) Text im Fuß, unit,
  //        head: [html], row(item): [html], rowClass(item), tableClass,
  //        actions(item): [{ id, icon, label, tone, text }]  `text` zeigt die Beschriftung im Knopf,
  //        letter(item) Sprungleiste A–Z, pinned(item) „Zu klären“ vor A–Z (items liefert diese zuerst),
  //        searchHint Platzhalter der Suche, showAll (ohne Blättern bis MAX_ROWS),
  //        create: { label, run }, onAction(id, item, button), emptyText, notice(data), extra(data),
  //        empty(data, eingegrenzt) → [title, text, html]  eigene leere Liste, sonst gilt die allgemeine,
  //        chips: { options(data), test(item, value) }  zweite Filterebene, zählt innerhalb der Auswahl von `pills`,
  //        sorts: [[value, label, compare]]  Auswahl der Sortierung, die erste ist voreingestellt;
  //                die Sprungleiste A–Z gilt nur für diese erste,
  //        groups: { options: [[id, label, tone, collapsed]], of(item) }  Abschnitte in dieser Reihenfolge; `collapsed`
  //                startet eingeklappt, solange nichts eingegrenzt ist,
  //        pageSizes: [25, 50, …]  wählbare Seitengröße, slashSearch: „/“ springt in die Suche,
  //        detail(item) Zusatzzeile, die ein Knopf mit data-list-action="details" auf- und zuklappt,
  //        onDetails(key, offen) meldet den neuen Zustand vor dem Neuzeichnen }
  // `pills.options` darf einen eigenen Eintrag "" enthalten, sonst steht „Alle“ vorn.
  // Löschen gehört ins Bearbeiten-Panel (panel.open: `remove`), nicht in die Zeile.
  // Eine Zeile vollständig zeigen: gekürzter Text und eingeklappte Badges.
  function toggleRow(button) {
    const row = button.closest("tr");
    if (!row) return;
    const open = row.classList.toggle("cc-ag-open");
    row.querySelectorAll('[data-list-action="expand"]').forEach((el) => el.setAttribute("aria-expanded", String(open)));
    return open;
  }

  function create(cfg) {
    const content = $(cfg.content);
    const list = { data: null, busy: false, page: 1, query: "", pill: "", chip: "", filter: {}, load, mutate, find, render };
    // Aufgeklappte Zeilen überstehen das Neuzeichnen: `details` Zusatzzeile, `expanded` gekürzter Text.
    const details = new Set();
    const expanded = new Set();
    // Von Hand auf- oder zugeklappte Abschnitte; jede neue Eingrenzung stellt den Ausgangszustand her.
    let toggled = {};
    let rowsPerPage = cfg.pageSizes?.[0] || PAGE_SIZE;
    list.sort = cfg.sorts?.[0][0] || "";
    if (!content) return list;
    list.query = ccQueryParam("q");
    // Ein Direktlink auf einen Eintrag sucht in allen, sonst gilt der voreingestellte Filterknopf.
    if (!list.query && cfg.pills?.initial) list.pill = cfg.pills.initial;
    panel.note = cfg.note || "";
    // Vorbelegte Auswahl, z. B. aus einem Direktlink.
    (cfg.filters || []).forEach((f) => { if (f.initial) list.filter[f.id] = f.initial; });
    const part = (name) => content.querySelector(`[data-part="${name}"]`);
    // Buchstabenmarken setzen eine alphabetische Reihenfolge voraus.
    const lettered = () => !!cfg.letter && (!cfg.sorts || list.sort === cfg.sorts[0][0]);

    function find(key) {
      if (list.data && cfg.find) return cfg.find(list.data, key);
      return list.data ? cfg.items(list.data).find((item) => cfg.key(item) === key) : undefined;
    }

    const inScope = (item) => !list.pill || cfg.pills.test(item, list.pill);

    const narrowedBy = (...own) => !!(list.query.trim() || own.some(Boolean) || Object.values(list.filter).some(Boolean));

    // Treffer je Abschnitt, sortiert; leere Abschnitte entfallen. Ohne `groups` ein einziger ohne Überschrift.
    function sections(found) {
      const compare = (cfg.sorts || []).find(([value]) => value === list.sort)?.[2];
      const narrowed = narrowedBy(list.pill, list.chip);
      return (cfg.groups ? cfg.groups.options : [[""]]).map(([id, label, tone, collapsed]) => {
        const items = cfg.groups ? found.filter((item) => cfg.groups.of(item) === id) : [...found];
        if (compare) items.sort(compare);
        return { id, label, tone, items, open: toggled[id] ?? (narrowed || !collapsed) };
      }).filter((group) => group.items.length);
    }

    function visible() {
      const needle = fold(list.query.trim());
      return cfg.items(list.data).filter((item) =>
        inScope(item) && (!list.chip || cfg.chips.test(item, list.chip))
        && (cfg.filters || []).every((f) => !list.filter[f.id] || f.test(item, list.filter[f.id]))
        && (!needle || fold(cfg.search(item)).includes(needle)));
    }

    function frame() {
      const filters = (cfg.filters || []).map((f) => `<select class="form-select form-select-sm w-auto" data-filter="${f.id}" aria-label="${esc(f.label)}"></select>`).join("");
      content.innerHTML = `<div data-part="notice"></div>
        <div class="card"><h3 class="visually-hidden">${esc(cfg.title)}</h3><div class="cc-list-bar">
          <div class="input-icon cc-list-search"><span class="input-icon-addon">${ccIcon("search")}</span>
            <input type="search" class="form-control" data-part="search" placeholder="${esc(cfg.searchHint || "Suchen …")}"
              aria-label="${esc(cfg.title)} durchsuchen" value="${esc(list.query)}"></div>
          <div class="cc-list-pills" data-part="pills" role="group" aria-label="Filter"></div>
          ${cfg.chips ? '<div class="cc-list-pills cc-list-types" data-part="chips" role="group" aria-label="Typ"></div>' : ""}${filters}
          ${cfg.sorts ? `<select class="form-select form-select-sm w-auto" data-list-sort aria-label="Sortierung">${cfg.sorts.map(([value, label]) =>
            `<option value="${esc(value)}"${value === list.sort ? " selected" : ""}>Nach ${esc(label)}</option>`).join("")}</select>` : ""}
          ${cfg.create ? `<button type="button" class="btn btn-primary cc-list-create" data-list-create aria-label="${esc(cfg.create.label)}">${ccIcon("plus")}<span>${esc(cfg.create.label)}</span></button>` : ""}
          ${cfg.letter ? '<div class="cc-list-letters" data-part="letters" role="group" aria-label="Zum Buchstaben springen"></div>' : ""}
          <span class="visually-hidden" data-part="count" role="status"></span>
        </div><div data-part="body"></div><div class="card-footer py-2" data-part="foot" hidden></div></div>
        ${cfg.note ? `<div class="text-secondary small mt-2">${ccIcon("info", "icon-sm me-1")}${esc(cfg.note)}</div>` : ""}
        <div data-part="extra"></div>`;
    }

    function renderPills() {
      const items = cfg.items(list.data);
      const options = cfg.pills ? cfg.pills.options(list.data) : [];
      if (!options.some(([value]) => value === list.pill)) list.pill = "";
      const all = options.some(([value]) => value === "") ? [] : [["", "Alle", "", cfg.pills?.allHint?.(list.data)]];
      const suppressed = cfg.exclusive && Object.values(list.filter).some(Boolean);
      part("pills").innerHTML = pillButtons([...all, ...options], items, cfg.pills, "pill", suppressed ? null : list.pill);
      if (cfg.chips) {
        part("chips").innerHTML = pillButtons([["", "Alle Typen"], ...cfg.chips.options(list.data)], items.filter(inScope), cfg.chips, "chip", list.chip);
      }
    }

    function pillButtons(options, items, source, name, selected) {
      return options.map(([value, label, tone, hint]) => {
        const count = value ? items.filter((item) => source.test(item, value)).length : items.length;
        const active = value === selected;
        return `<button type="button" class="cc-list-pill${active ? " active" : ""}${tone && count ? ` text-${tone}` : ""}" data-list-${name}="${esc(value)}"${hint ? ` title="${esc(hint)}"` : ""}
          aria-pressed="${active}">${esc(label)} <strong>${fmt(count)}</strong></button>`;
      }).join("");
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
      return cfg.actions(item).map((a) => `<button type="button" class="btn btn-sm ${a.text ? `btn-outline-${a.tone || "secondary"}` : `btn-icon btn-ghost-${a.tone || "secondary"}`}"
        data-list-action="${a.id}" data-key="${esc(cfg.key(item))}" title="${esc(a.label)}" aria-label="${esc(`${(cfg.label || cfg.key)(item)}: ${a.label}`)}"
        ${list.busy ? "disabled" : ""}>${ccIcon(a.icon, a.text ? "icon-sm me-1" : "")}${a.text ? esc(a.text) : ""}</button>`).join("");
    }

    const letterOf = (item) => {
      if (cfg.pinned && cfg.pinned(item)) return PINNED;
      const first = String(cfg.letter(item)).normalize("NFD").charAt(0).toLocaleUpperCase("de-DE");
      return /[A-Z]/.test(first) ? first : "#";
    };

    const groupRow = (group) => `<tr class="cc-list-group"><td colspan="${cfg.head.length + (lettered() ? 2 : 1)}">
      <button type="button" data-list-group="${esc(group.id)}" aria-expanded="${group.open}">${ccIcon("chevron-right", "icon-sm")}
        <span class="status-dot bg-${group.tone}"></span>${esc(group.label)} <span class="text-secondary fw-normal">${fmt(group.items.length)}</span></button></td></tr>`;

    // Zeilen dieser Seite. Die Überschrift eines eingeklappten Abschnitts bleibt an ihrer Stelle stehen.
    function pageRows(groups, from, size, lastPage) {
      let offset = 0;
      return groups.map((group) => {
        const start = offset;
        const items = group.open ? group.items : [];
        offset += items.length;
        const slice = items.slice(Math.max(0, from - start), Math.max(0, from + size - start));
        const here = group.open ? slice.length > 0 : start >= from && (start < from + size || lastPage);
        return (cfg.groups && here ? groupRow(group) : "") + itemRows(slice);
      }).join("");
    }

    function itemRows(items) {
      let last = "";
      return items.map((item) => {
        const letter = lettered() ? letterOf(item) : "";
        const mark = letter !== last ? letter : "";
        last = letter;
        const key = cfg.key(item);
        const cls = [cfg.rowClass ? cfg.rowClass(item) : "", expanded.has(key) ? "cc-ag-open" : ""].filter(Boolean).join(" ");
        const columns = cfg.head.length + (lettered() ? 2 : 1);
        const detail = cfg.detail && details.has(key) ? `<tr class="cc-list-detail"><td colspan="${columns}">${cfg.detail(item)}</td></tr>` : "";
        return `<tr${cls ? ` class="${cls}"` : ""}${mark ? ` data-letter="${mark}"` : ""}>${lettered() ? `<td class="cc-list-letter">${mark === PINNED ? '<span class="text-warning"><span class="d-none d-lg-inline">!</span><span class="d-lg-none">Zu klären</span></span>' : mark}</td>` : ""}${cfg.row(item).join("")}
          <td class="text-nowrap text-end">${actionButtons(item)}</td></tr>${detail}`;
      }).join("");
    }

    function tableHtml(rows) {
      return `<div class="table-responsive"><table class="table table-vcenter card-table cc-list-table${cfg.tableClass ? ` ${cfg.tableClass}` : ""}">
        <thead><tr>${lettered() ? '<th class="cc-list-letter"><span class="visually-hidden">Buchstabe</span></th>' : ""}${cfg.head.join("")}<th class="w-1 text-end" aria-label="Aktionen"><span class="d-none d-lg-inline">Aktionen</span></th></tr></thead>
        <tbody>${rows}</tbody></table></div>`;
    }

    const pageSize = () => (cfg.showAll ? MAX_ROWS : rowsPerPage);

    function renderBody() {
      const all = cfg.items(list.data);
      const found = visible();
      const size = pageSize();
      const groups = sections(found);
      const total = groups.reduce((sum, group) => sum + (group.open ? group.items.length : 0), 0);
      const pages = Math.max(1, Math.ceil(total / size));
      list.page = Math.min(Math.max(1, list.page), pages);
      part("count").textContent = found.length === all.length ? `${fmt(all.length)} Einträge` : `${fmt(found.length)} von ${fmt(all.length)} Einträgen`;
      const foot = part("foot");
      foot.hidden = !found.length;
      if (cfg.letter) {
        part("letters").innerHTML = [...new Set(lettered() ? sections(found).flatMap((group) => group.items).map(letterOf) : [])].map((letter) =>
          `<button type="button" data-list-letter="${letter}"${letter === PINNED ? ' class="text-warning" title="Zu klären" aria-label="Zu klären"' : ""}>${letter}</button>`).join("");
      }
      if (!found.length) {
        const own = cfg.empty?.(list.data, narrowedBy(list.chip));
        if (own) { ccState.empty(part("body"), ...own); return; }
        // Der Typ hat in der gewählten Auswahl keine Treffer, sonst aber schon.
        const elsewhere = list.pill && list.chip ? all.filter((item) => cfg.chips.test(item, list.chip)).length : 0;
        ccState.empty(part("body"), all.length ? "Keine Treffer" : cfg.emptyTitle || "Keine Einträge",
          all.length ? "Kein Eintrag passt zu Suche und Filter." : cfg.emptyText || "",
          (elsewhere ? `<button type="button" class="btn btn-primary me-2" data-list-pill="">In allen anzeigen (${fmt(elsewhere)})</button>` : "")
          + (all.length ? '<button type="button" class="btn" data-list-reset>Filter zurücksetzen</button>' : ""));
        return;
      }
      const from = (list.page - 1) * size;
      const to = Math.min(from + size, total);
      part("body").innerHTML = tableHtml(pageRows(groups, from, size, list.page === pages));
      const info = cfg.info ? cfg.info(list.data, found) : "";
      const step = (to, icon, label, off) => `<button type="button" class="btn btn-sm btn-icon" data-list-page="${to}" aria-label="${label}" ${off ? "disabled" : ""}>${icon}</button>`;
      const unit = cfg.unit || "Einträge";
      const count = cfg.showAll && pages === 1
        ? `${fmt(found.length)}${found.length < all.length ? ` von ${fmt(all.length)}` : ""} ${esc(unit)}${info ? ` · ${esc(info)}` : ""}`
        : `${total ? `${fmt(from + 1)}–${fmt(to)} von ${fmt(total)}` : "Alles eingeklappt"}${total < found.length ? ` · ${fmt(found.length - total)} eingeklappt` : ""}${info ? ` · ${esc(info)}` : ""}`;
      const sizes = cfg.pageSizes ? `<select class="form-select form-select-sm w-auto ms-3" data-list-size aria-label="Einträge pro Seite">${cfg.pageSizes.map((n) =>
        `<option value="${n}"${n === rowsPerPage ? " selected" : ""}>${n} pro Seite</option>`).join("")}</select>` : "";
      foot.innerHTML = `<div class="d-flex flex-wrap gap-2 align-items-center"><span class="text-secondary small">${count}</span>${sizes}
        ${pages > 1 ? `<div class="btn-list ms-auto flex-nowrap align-items-center">${step(list.page - 1, "‹", "Vorherige Seite", list.page <= 1)}
          <span class="text-secondary small">Seite ${fmt(list.page)} / ${fmt(pages)}</span>${step(list.page + 1, "›", "Nächste Seite", list.page >= pages)}</div>` : ""}</div>`;
    }

    function render() {
      if (!list.data) return;
      if (!part("body")) frame();
      if (cfg.notice) part("notice").innerHTML = cfg.notice(list.data);
      renderFilters();
      renderPills();
      renderBody();
      if (cfg.extra) part("extra").innerHTML = cfg.extra(list.data);
    }

    // true, wenn aktuelle Daten geladen und gezeichnet sind.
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
          return false;
        }
        render();
        return true;
      } catch (err) {
        if (seq !== list.seq || err.status === 401) return;
        list.data = null;
        if (err.status === 403) { ccState.denied(content); return; }
        const retryable = !err.status || err.status >= 500;
        ccState.error(content, `${cfg.title} nicht erreichbar: ${err.message || "Unbekannter Fehler"}`, retryable ? load : undefined);
      }
      return false;
    }

    // Ein Schreibvorgang: Erfolg meldet erst die Antwort des Backends. Bei einem
    // Änderungskonflikt werden die aktuellen Daten geladen; `reopen` zeigt sie im Panel.
    // `undo(result)` liefert die Funktion hinter „Rückgängig“ oder nichts, wenn es nichts zurückzunehmen gibt.
    async function mutate(request, { ok, fail, reopen, known, undo }) {
      if (list.busy) return false;
      list.busy = true;
      panel.setBusy(true);
      if (part("body")) renderBody();
      let done = false;
      try {
        const result = await request();
        const revert = undo?.(result);
        ccToast("ok", result?.changed === false ? "Nichts zu ändern" : ok, result?.message || "Gespeichert.",
          revert ? { label: "Rückgängig", run: () => (list.busy ? false : void revert()) } : undefined);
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
          // Ohne frischen Stand bleibt das Panel mit dem Entwurf offen.
          if (await load() && panel.current && reopen) reopen("Die Daten wurden zwischenzeitlich geändert. Hier steht der aktuelle Stand; deine Eingabe wurde nicht gespeichert.");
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

    // Nach einer neuen Eingrenzung: erste Seite, Abschnitte im Ausgangszustand.
    function restart() {
      list.page = 1;
      toggled = {};
    }

    content.addEventListener("click", (event) => {
      if (event.target.closest("[data-list-create]")) { cfg.create.run(); return; }
      if (event.target.closest("[data-list-reset]")) {
        list.query = part("search").value = "";
        list.pill = "";
        list.chip = "";
        list.filter = {};
        restart();
        render();
        return;
      }
      const group = event.target.closest("[data-list-group]");
      if (group) {
        const id = group.dataset.listGroup;
        toggled[id] = !sections(visible()).find((s) => s.id === id)?.open;
        renderBody();
        content.querySelector(`[data-list-group="${id}"]`)?.focus();
        return;
      }
      const chip = event.target.closest("[data-list-chip]");
      if (chip) {
        list.chip = chip.dataset.listChip;
        restart();
        render();
        return;
      }
      const pill = event.target.closest("[data-list-pill]");
      if (pill) {
        list.pill = pill.dataset.listPill;
        if (cfg.exclusive) list.filter = {};
        restart();
        render();
        return;
      }
      const letter = event.target.closest("[data-list-letter]");
      if (letter) { jumpTo(letter.dataset.listLetter); return; }
      const page = event.target.closest("[data-list-page]");
      if (page) { list.page = Number(page.dataset.listPage); renderBody(); return; }
      runAction(event);
    });
    content.addEventListener("input", (event) => {
      if (event.target.dataset.part !== "search") return;
      list.query = event.target.value;
      restart();
      renderBody();
    });
    content.addEventListener("change", (event) => {
      if ("listSort" in event.target.dataset) {
        list.sort = event.target.value;
        list.page = 1;
        renderBody();
        return;
      }
      if ("listSize" in event.target.dataset) {
        rowsPerPage = Number(event.target.value);
        list.page = 1;
        renderBody();
        content.querySelector("[data-list-size]")?.focus();
        return;
      }
      if (!event.target.dataset.filter) return;
      list.filter[event.target.dataset.filter] = event.target.value;
      if (cfg.exclusive) list.pill = "";
      restart();
      renderPills();
      renderBody();
    });
    $("list-panel-body")?.addEventListener("click", runAction);
    if (cfg.slashSearch) {
      document.addEventListener("keydown", (event) => {
        // In Eingabefeldern bleibt „/“ ein Zeichen; offene Dialoge behalten den Fokus.
        if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey || !part("search")
          || event.target.closest?.("input, textarea, select, [contenteditable]")
          || document.querySelector(".modal.show, .offcanvas.show")) return;
        event.preventDefault();
        part("search").focus();
      });
    }

    function jumpTo(letter) {
      const page = Math.floor(sections(visible()).flatMap((group) => group.items).findIndex((item) => letterOf(item) === letter) / pageSize()) + 1;
      if (page > 0 && page !== list.page) { list.page = page; renderBody(); }
      const row = content.querySelector(`[data-letter="${letter}"]`);
      if (!row) return;
      // Die Leiste klebt oben und ist je nach Breite ein- bis dreizeilig: Die Zeile soll darunter stehen.
      row.style.scrollMarginTop = `${(content.querySelector(".cc-list-bar")?.offsetHeight || 0) + 8}px`;
      row.scrollIntoView({ block: "start" });
    }

    function toggleDetails(key) {
      if (!details.delete(key)) details.add(key);
      cfg.onDetails?.(key, details.has(key));
      renderBody();
      [...content.querySelectorAll('[data-list-action="details"]')].find((el) => el.dataset.key === key)?.focus();
    }

    function runAction(event) {
      const button = event.target.closest("[data-list-action]");
      if (!button || list.busy) return;
      if (button.dataset.listAction === "expand") {
        if (toggleRow(button)) expanded.add(button.dataset.key); else expanded.delete(button.dataset.key);
        return;
      }
      // Ohne Zusatzzeile ist "details" eine gewöhnliche Aktion der Seite.
      if (button.dataset.listAction === "details" && cfg.detail) { toggleDetails(button.dataset.key); return; }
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
    create, panel, chipField, genreChangeText, guidanceHtml, nextStep, allClear, byText, esc, fmt,
    // Zweite Zeile unter dem Namen: ersetzt auf schmalen Bildschirmen die ausgeblendeten Spalten.
    mobileLine: (html) => (html ? `<div class="d-lg-none text-secondary small text-break">${html}</div>` : ""),
    wide: (html, cls = "text-break") => `<td class="d-none d-lg-table-cell ${cls}">${html || '<span class="text-secondary">–</span>'}</td>`,
    wideHead: (label) => `<th class="d-none d-lg-table-cell">${esc(label)}</th>`,
    field: ({ id, label, value, hint, readonly, list }) => `<div class="mb-3"><label class="form-label" for="${id}">${esc(label)}</label>
      <input class="form-control" id="${id}" type="text" maxlength="200" value="${esc(value)}" ${readonly ? "readonly" : ""}${list ? ` list="${list}"` : ""}>
      ${hint ? `<div class="form-hint">${esc(hint)}</div>` : ""}</div>`,
    learnBadge(status) {
      const [color, icon] = { OBSERVED: ["yellow", "eye"], LEARNED: ["teal", "check"], CONFIRMED: ["green", "check"] }[status] || ["secondary", "info"];
      return `<span class="badge bg-${color}-lt">${ccIcon(icon, "icon-sm me-1")}${esc(status || "–")}</span>`;
    },
  };
})();
