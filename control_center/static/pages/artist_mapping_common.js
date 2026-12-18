// control_center/static/pages/artist_mapping_common.js
// Gemeinsame Seitenlogik für Mapping Checks › artist_overrides / known_artists /
// case_preserve. Jede Unterseite übergibt nur ihre Beschriftungen (siehe
// window.initArtistMappingPage). Alle Schreibzugriffe laufen über
// /api/v1/admin/artist-mapping/<area>; Prüfungen über die bestehende
// /api/v1/admin/mapping-checks/all. Die Regeln (Duplikate, Schreibweise,
// ETag) entscheidet ausschließlich das Backend.
(function () {
  "use strict";

  const CHECKS_API = "/api/v1/admin/mapping-checks/all";

  window.initArtistMappingPage = function (cfg) {
    const API = `/api/v1/admin/artist-mapping/${cfg.area}`;
    const state = {
      loading: false, data: null, error: null, busy: null, search: "",
      drafts: Object.create(null), newName: "", newValue: "", checks: null, checking: false,
    };

    const root = document.getElementById("artist-mapping-root");
    const content = document.getElementById("artist-mapping-content");
    const refresh = document.getElementById("artist-mapping-refresh");
    if (!root || !content) return;

    const esc = (value) => _escapeHtml(value == null ? "" : String(value));
    const fmt = (value) => Number(value || 0).toLocaleString("de-DE");
    const hasValue = cfg.hasValue !== false;
    const findItem = (name) => state.data?.results?.find((entry) => entry.name === name);
    const draft = (item) => state.drafts[item.name] || { name: item.name, value: item.value ?? "" };
    const isDirty = (item) => {
      const d = draft(item);
      return d.name !== item.name || (hasValue && d.value !== (item.value ?? ""));
    };
    const url = (name) => `${API}?name=${encodeURIComponent(name)}`;

    function errorMessage(err) {
      const detail = err.data?.detail;
      return (typeof detail === "string" ? detail : detail?.message) ||
        err.data?.error?.message || err.message || "Unbekannter Fehler";
    }

    function renderChecks() {
      if (state.checking) return `<div class="text-secondary">Prüfung läuft …</div>`;
      if (!state.checks) return `<div class="text-secondary">Noch nicht geprüft. Die Prüfung verändert keine Datei.</div>`;
      const file = state.data?.filename;
      const syntax = [...(state.checks.yaml?.results || []), ...(state.checks.json?.results || [])]
        .find((entry) => entry.filename === file);
      const findings = (state.checks.consistency?.findings || []).filter((f) => cfg.relevantFinding(f, file));
      const syntaxHtml = syntax
        ? (syntax.ok
          ? `<span class="badge bg-green-lt">Syntax OK</span>`
          : `<span class="badge bg-red-lt">Syntax-Fehler</span> <span class="text-secondary">${esc(syntax.error)}${syntax.line ? ` (Zeile ${esc(syntax.line)})` : ""}</span>`)
        : `<span class="badge bg-yellow-lt">Datei nicht in der Prüfung gefunden</span>`;
      const rows = findings.length
        ? `<ul class="list-unstyled mt-2 mb-0">${findings.map((f) =>
          `<li class="mb-1"><span class="badge ${f.whitelisted ? "bg-azure-lt" : "bg-yellow-lt"} me-1">${esc(f.label)}</span>${esc(f.message)}${f.whitelisted ? " <span class='text-secondary'>(bestätigt)</span>" : ""}</li>`).join("")}</ul>`
        : `<div class="text-secondary mt-2">Keine Konsistenzbefunde zu dieser Datei.</div>`;
      return syntaxHtml + rows;
    }

    function renderData(data) {
      if (data.error) {
        return `<div class="alert alert-danger" role="alert">${ccIcon("alert", "me-2")}${esc(data.error)}</div>`;
      }
      const needle = state.search.trim().toLocaleLowerCase("de-DE");
      const results = data.results.filter((item) => !needle ||
        item.name.toLocaleLowerCase("de-DE").includes(needle) ||
        (item.value || "").toLocaleLowerCase("de-DE").includes(needle));

      const valueCreate = hasValue
        ? `<div class="col-12 col-md"><label class="form-label" for="am-new-value">${esc(cfg.valueLabel)}</label>
            <input id="am-new-value" class="form-control form-control-sm" maxlength="200" value="${esc(state.newValue)}"></div>`
        : "";
      const head = `<div class="alert alert-warning" role="note">${ccIcon("alert", "me-2")}
          ${esc(cfg.restartNote)} Änderungen werden erst nach einem Bot-Neustart aktiv. Es wird nur ${esc(data.filename)} geschrieben; vorher entsteht ein Backup.</div>
        <div class="row row-cards mb-3"><div class="col-6 col-md-3"><div class="card card-sm h-100"><div class="card-body">
          <div class="subheader">Einträge</div><div class="h2 mb-0 text-teal">${esc(fmt(data.total))}</div>
        </div></div></div></div>
        <form id="am-create-form" class="row g-2 align-items-end mb-3" autocomplete="off">
          <div class="col-12 col-md"><label class="form-label" for="am-new-name">${esc(cfg.nameLabel)}</label>
            <input id="am-new-name" class="form-control form-control-sm" maxlength="200" value="${esc(state.newName)}">
            <div class="form-hint">${esc(cfg.nameHint)}</div></div>
          ${valueCreate}
          <div class="col-12 col-md-auto"><button type="submit" class="btn btn-primary btn-sm">
            ${ccIcon("plus", "icon-sm me-1")}Eintrag anlegen</button></div>
        </form>
        <div class="mb-3"><label class="visually-hidden" for="am-search">Einträge durchsuchen</label>
          <input id="am-search" type="search" class="form-control form-control-sm w-auto" placeholder="Suchen …" value="${esc(state.search)}"></div>`;

      if (!results.length) {
        return head + `<div class="empty"><div class="empty-icon">${ccIcon("inbox")}</div>
          <p class="empty-title">Keine Einträge</p><p class="empty-subtitle text-secondary">Keine Einträge für diesen Filter.</p></div>`;
      }

      const rows = results.map((item, index) => {
        const d = draft(item);
        const warnings = item.warnings.map((w) =>
          `<span class="badge bg-yellow-lt me-1 mb-1">${esc(cfg.warnings[w] || w)}</span>`).join("");
        const valueCell = hasValue
          ? `<td><label class="visually-hidden" for="am-value-${index}">${esc(cfg.valueLabel)} für ${esc(item.name)}</label>
              <input id="am-value-${index}" class="form-control form-control-sm" maxlength="200"
                data-am-field="value" data-am-name="${esc(item.name)}" value="${esc(d.value)}"></td>`
          : "";
        return `<tr>
          <td class="text-break"><label class="visually-hidden" for="am-name-${index}">${esc(cfg.nameLabel)} ${esc(item.name)}</label>
            <input id="am-name-${index}" class="form-control form-control-sm" maxlength="200"
              data-am-field="name" data-am-name="${esc(item.name)}" value="${esc(d.name)}">
            <div class="mt-1">${warnings}</div></td>
          ${valueCell}
          <td class="text-nowrap">
            <button type="button" class="btn btn-primary btn-sm" data-am-action="save" data-am-name="${esc(item.name)}"
              ${isDirty(item) && state.busy !== item.name ? "" : "disabled"}>${ccIcon("check", "icon-sm me-1")}Speichern</button>
            <button type="button" class="btn btn-outline-danger btn-sm" data-am-action="delete" data-am-name="${esc(item.name)}"
              ${state.busy === item.name ? "disabled" : ""}>${ccIcon("trash", "icon-sm me-1")}Löschen</button>
          </td></tr>`;
      }).join("");

      return head + `<div class="table-responsive"><table class="table table-vcenter card-table">
        <thead><tr><th>${esc(cfg.nameLabel)}</th>${hasValue ? `<th>${esc(cfg.valueLabel)}</th>` : ""}<th>Aktionen</th></tr></thead>
        <tbody>${rows}</tbody></table></div>`;
    }

    function renderCheckCard() {
      return `<div class="card mt-3"><div class="card-header"><h3 class="card-title">Prüfung dieser Datei</h3>
        <div class="card-actions"><button type="button" id="am-check" class="btn btn-sm" ${state.checking ? "disabled" : ""}>
          ${ccIcon("check", "icon-sm me-1")}Neu prüfen</button></div></div>
        <div id="am-check-body" class="card-body">${renderChecks()}</div></div>`;
    }

    function render() {
      if (state.loading) return ccState.loading(content);
      if (state.error) {
        const err = state.error;
        if (err.status === 401) return;
        if (err.status === 403) return ccState.denied(content);
        const retryable = !err.status || err.status >= 500;
        return ccState.error(content, `${cfg.title} nicht erreichbar: ${err.message || "Unbekannter Fehler"}`,
          retryable ? load : undefined);
      }
      if (!state.data) return ccState.empty(content, "Keine Daten", "Über „Neu laden“ erneut versuchen.");
      content.innerHTML = renderData(state.data) + renderCheckCard();
    }

    async function load() {
      state.loading = true;
      state.error = null;
      state.busy = null;
      render();
      try {
        state.data = await ccApi("GET", API);
        state.drafts = Object.create(null);
      } catch (err) {
        state.data = null;
        state.error = err;
      }
      state.loading = false;
      render();
    }

    async function runChecks() {
      state.checking = true;
      render();
      try {
        state.checks = await ccApi("GET", CHECKS_API);
      } catch (err) {
        state.checks = null;
        ccToast("error", "Prüfung fehlgeschlagen", errorMessage(err));
      }
      state.checking = false;
      render();
    }

    async function mutate(busyKey, request, okTitle, failTitle) {
      state.busy = busyKey;
      render();
      try {
        const result = await request();
        ccToast("ok", okTitle, result?.message || "Gespeichert.");
        state.busy = null;
        await load();
        if (state.checks) runChecks();
        return true;
      } catch (err) {
        state.busy = null;
        if (err.status === 409) {
          ccToast("warning", "Änderungskonflikt", "Die Datei wurde zwischenzeitlich geändert. Die aktuellen Daten werden neu geladen.");
          await load();
          return false;
        }
        ccToast("error", failTitle, errorMessage(err));
        render();
        return false;
      }
    }

    async function removeEntry(name) {
      const item = findItem(name);
      const target = hasValue && item ? ` → „${item.value}“` : "";
      const ok = await ccConfirm({
        title: "Eintrag löschen?",
        text: `„${name}“${target} wird aus ${state.data.filename} entfernt (ein Backup wird angelegt). Die Änderung wirkt nach dem nächsten Bot-Neustart.`,
        confirmLabel: "Löschen",
        danger: true,
      });
      if (!ok) return;
      mutate(name, () => ccApi("DELETE", `${url(name)}&expected_etag=${encodeURIComponent(state.data.etag)}`),
        "Eintrag gelöscht", "Löschen fehlgeschlagen");
    }

    function saveEntry(name) {
      const item = findItem(name);
      if (!item) return;
      const d = draft(item);
      const body = { expected_etag: state.data.etag };
      if (d.name !== item.name) body.new_name = d.name;
      if (hasValue && d.value !== (item.value ?? "")) body.value = d.value;
      mutate(name, () => ccApi("PUT", url(name), body), "Eintrag gespeichert", "Speichern fehlgeschlagen");
    }

    root.addEventListener("click", (event) => {
      if (event.target.closest("#am-check")) { runChecks(); return; }
      const button = event.target.closest("[data-am-action]");
      if (!button) return;
      const name = button.dataset.amName;
      if (!findItem(name)) return;
      if (button.dataset.amAction === "delete") removeEntry(name);
      else if (button.dataset.amAction === "save") saveEntry(name);
    });

    root.addEventListener("submit", (event) => {
      if (event.target.id !== "am-create-form") return;
      event.preventDefault();
      const name = state.newName.trim();
      const value = state.newValue.trim();
      if (!name || (hasValue && !value)) {
        ccToast("warning", "Angaben fehlen", hasValue ? "Bitte Name und Zielwert eintragen." : "Bitte einen Namen eintragen.");
        return;
      }
      const body = { name, expected_etag: state.data.etag };
      if (hasValue) body.value = value;
      mutate("create", () => ccApi("POST", API, body), "Eintrag angelegt", "Anlegen fehlgeschlagen").then((done) => {
        if (done) { state.newName = ""; state.newValue = ""; render(); }
      });
    });

    root.addEventListener("input", (event) => {
      const target = event.target;
      if (target.id === "am-new-name") { state.newName = target.value; return; }
      if (target.id === "am-new-value") { state.newValue = target.value; return; }
      if (target.id === "am-search") {
        state.search = target.value;
        const caret = target.selectionStart;
        render();
        const input = document.getElementById("am-search");
        input?.focus();
        input?.setSelectionRange(caret, caret);
        return;
      }
      const field = target.closest("[data-am-field]");
      if (!field) return;
      const name = field.dataset.amName;
      const item = findItem(name);
      if (!item) return;
      state.drafts[name] = { ...draft(item), [field.dataset.amField]: field.value };
      const save = root.querySelector(`[data-am-action="save"][data-am-name="${CSS.escape(name)}"]`);
      if (save) save.disabled = !isDirty(item);
    });

    refresh?.addEventListener("click", load);
    checkAuth().then((authenticated) => {
      if (authenticated) load();
    });
  };
})();
