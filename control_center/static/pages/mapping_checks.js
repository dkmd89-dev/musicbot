// control_center/static/pages/mapping_checks.js
// Read-only Oberfläche für YAML-, JSON- und Konsistenzprüfungen.
(function () {
  "use strict";

  const TABS = {
    yaml: { label: "YAML-Prüfung", endpoint: "/api/v1/admin/mapping-checks/yaml" },
    json: { label: "JSON-Prüfung", endpoint: "/api/v1/admin/mapping-checks/json" },
    consistency: { label: "Konsistenzprüfung", endpoint: "/api/v1/admin/mapping-checks/consistency" },
  };

  const state = {
    active: "yaml",
    loading: false,
    data: null,
    error: null,
    actionBusy: null,
  };

  const root = document.getElementById("mapping-checks-root");
  const content = document.getElementById("mapping-checks-content");
  const refresh = document.getElementById("mapping-checks-refresh");

  if (!root || !content) return;

  const fmt = (value) => Number(value || 0).toLocaleString("de-DE");
  const esc = (value) => _escapeHtml(value == null ? "" : String(value));

  function badge(ok, yes, no) {
    return ok
      ? `<span class="badge bg-green-lt">${ccIcon("check", "icon-sm me-1")}${yes}</span>`
      : `<span class="badge bg-red-lt">${ccIcon("alert", "icon-sm me-1")}${no}</span>`;
  }

  function metric(label, value, kind) {
    const color = kind === "danger" ? "text-danger" :
      kind === "warning" ? "text-warning" : "text-teal";
    return `<div class="col-6 col-md-4">
      <div class="card card-sm h-100"><div class="card-body">
        <div class="subheader">${esc(label)}</div>
        <div class="h2 mb-0 ${color}">${esc(fmt(value))}</div>
      </div></div>
    </div>`;
  }

  function renderTabs() {
    root.querySelectorAll("[data-check-tab]").forEach((button) => {
      const active = button.dataset.checkTab === state.active;
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", String(active));
    });
  }

  function renderSyntax(data, kind) {
    const isYaml = kind === "yaml";
    const results = Array.isArray(data.results) ? data.results : [];
    const valid = Number(data.valid || 0);
    const invalid = Number(data.invalid || 0);

    const cards = `<div class="row row-cards mb-3">
      ${metric("Dateien geprüft", data.total)}
      ${metric("Valide", valid)}
      ${metric("Fehlerhaft", invalid, invalid ? "danger" : "success")}
    </div>`;

    if (!results.length) {
      return cards + `<div class="empty">
        <div class="empty-icon">${ccIcon("inbox")}</div>
        <p class="empty-title">Keine Dateien gefunden</p>
        <p class="empty-subtitle text-secondary">Im Mapping-Verzeichnis wurden keine passenden Dateien gefunden.</p>
      </div>`;
    }

    const rows = results.map((item) => {
      const position = item.line
        ? `Zeile ${esc(item.line)}, Spalte ${esc(item.column || 1)}`
        : "–";
      const detail = item.ok
        ? (isYaml ? esc(item.summary || "Syntax gültig") : "JSON-Syntax gültig")
        : `<div class="text-danger">${esc(item.error || "Unbekannter Fehler")}</div>
           ${item.source_line ? `<pre class="small text-secondary text-wrap mb-0 mt-1">${esc(item.source_line)}</pre>` : ""}`;

      return `<tr>
        <td class="text-break"><strong>${esc(item.filename)}</strong></td>
        <td>${badge(!!item.ok, "Valide", "Fehler")}</td>
        <td class="text-secondary small">${position}</td>
        <td class="text-break">${detail}</td>
      </tr>`;
    }).join("");

    return cards + `<div class="table-responsive">
      <table class="table table-vcenter card-table">
        <thead><tr><th>Datei</th><th>Status</th><th>Position</th><th>Ergebnis</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
  }

  function renderConsistency(data) {
    const summary = data.summary || {};
    const findings = Array.isArray(data.findings) ? data.findings : [];
    const errors = Array.isArray(data.errors) ? data.errors : [];

    let html = `<div class="row row-cards mb-3">
      ${metric("Befunde", summary.total)}
      ${metric("Offen", summary.open, summary.open ? "warning" : "success")}
      ${metric("Bestätigt / Whitelist", summary.confirmed)}
      ${metric("Whitelist-Einträge", summary.whitelist_entries)}
      ${metric("Prüffehler", summary.check_errors, summary.check_errors ? "danger" : "success")}
    </div>`;

    if (errors.length) {
      html += `<div class="alert alert-danger" role="alert">
        <div class="d-flex">${ccIcon("alert", "me-2")}
          <div><strong>Prüfbereiche mit Fehlern</strong>
            ${errors.map((item) => `<div class="mt-1">${esc(item.check)}: ${esc(item.message)}</div>`).join("")}
          </div>
        </div>
      </div>`;
    }

    if (!findings.length) {
      html += `<div class="empty">
        <div class="empty-icon">${ccIcon("check")}</div>
        <p class="empty-title">Keine Konsistenzbefunde</p>
        <p class="empty-subtitle text-secondary">Die Analyse hat keine Auffälligkeiten gefunden.</p>
      </div>`;
      return html;
    }

    const rows = findings.map((item) => {
      const status = item.whitelisted
        ? '<span class="badge bg-green-lt">Bestätigt</span>'
        : '<span class="badge bg-yellow-lt">Offen</span>';

      const action = item.whitelisted ? "unconfirm" : "confirm";
      const actionId = `${action}\\0${item.check}\\0${item.key}`;
      const busy = state.actionBusy === actionId;
      const actionLabel = busy
        ? "Wird gespeichert…"
        : item.whitelisted ? "Zurücknehmen" : "Bestätigen";
      const actionClass = item.whitelisted
        ? "btn-outline-secondary"
        : "btn-outline-success";

      return `<tr>
        <td class="text-break">${esc(item.label || item.check)}</td>
        <td class="text-break"><code>${esc(item.key)}</code></td>
        <td class="text-break">${esc(item.message)}</td>
        <td class="text-break d-none d-md-table-cell">${esc(item.filename || "–")}</td>
        <td>${status}</td>
        <td>
          <button type="button"
                  class="btn btn-sm ${actionClass}"
                  data-finding-action="${action}"
                  data-finding-check="${esc(item.check)}"
                  data-finding-key="${esc(item.key)}"
                  ${busy ? "disabled" : ""}>
            ${esc(actionLabel)}
          </button>
        </td>
      </tr>`;
    }).join("");

    html += `<div class="table-responsive">
      <table class="table table-vcenter card-table">
        <thead><tr>
          <th>Prüfbereich</th><th>Eintrag</th><th>Befund</th>
          <th class="d-none d-md-table-cell">Datei</th><th>Status</th>
          <th>Aktion</th>
        </tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
    return html;
  }

  function render() {
    renderTabs();

    if (state.loading) {
      ccState.loading(content);
      return;
    }

    if (state.error) {
      const err = state.error;
      if (err.status === 401) return;
      if (err.status === 403) {
        ccState.denied(content);
        return;
      }
      const retryable = !err.status || err.status >= 500;
      ccState.error(
        content,
        `${TABS[state.active].label} nicht erreichbar: ${err.message || "Unbekannter Fehler"}`,
        retryable ? loadActive : undefined
      );
      return;
    }

    if (!state.data) {
      ccState.empty(content, "Noch keine Prüfergebnisse", "Starte die Prüfung über „Prüfung starten“.");
      return;
    }

    if (state.active === "consistency") {
      content.innerHTML = renderConsistency(state.data);
    } else {
      content.innerHTML = renderSyntax(state.data, state.active);
    }
  }

  async function loadActive() {
    state.loading = true;
    state.error = null;
    state.actionBusy = null;
    render();

    try {
      const loadedData = await ccApi("GET", TABS[state.active].endpoint);
      state.data = loadedData;
    } catch (err) {
      state.data = null;
      state.error = err;
    }

    state.loading = false;
    render();
  }

  async function handleFindingAction(button) {
    const action = button.dataset.findingAction;
    const check = button.dataset.findingCheck;
    const key = button.dataset.findingKey;

    if (!["confirm", "unconfirm"].includes(action) || !check || !key) {
      ccToast("error", "Ungültige Aktion", "Der Befund konnte nicht zugeordnet werden.");
      return;
    }

    const isConfirm = action === "confirm";
    const accepted = await ccConfirm({
      title: isConfirm ? "Befund bestätigen?" : "Bestätigung zurücknehmen?",
      text: isConfirm
        ? `Der Befund „${key}“ wird als korrekt bestätigt und in die Whitelist aufgenommen.`
        : `Die Bestätigung für „${key}“ wird aus der Whitelist entfernt.`,
      confirmLabel: isConfirm ? "Bestätigen" : "Zurücknehmen",
      danger: !isConfirm,
    });

    if (!accepted) return;

    const actionId = `${action}\\0${check}\\0${key}`;
    state.actionBusy = actionId;
    render();

    try {
      const result = await ccApi(
        "POST",
        `/api/v1/admin/mapping-checks/consistency/${action}`,
        { check, key }
      );

      ccToast(
        "ok",
        isConfirm ? "Befund bestätigt" : "Bestätigung zurückgenommen",
        result?.message || "Die Änderung wurde gespeichert."
      );

      await loadActive();
    } catch (err) {
      state.actionBusy = null;

      const detail = err.data?.detail;
      const message = typeof detail === "string"
        ? detail
        : detail?.message || err.message || "Unbekannter Fehler";

      ccToast("error", "Aktion fehlgeschlagen", message);
      render();
    }
  }

  function onClick(event) {
    const actionButton = event.target.closest("[data-finding-action]");
    if (actionButton) {
      handleFindingAction(actionButton);
      return;
    }

    const tab = event.target.closest("[data-check-tab]");
    if (tab && TABS[tab.dataset.checkTab]) {
      if (state.active === tab.dataset.checkTab) return;
      state.active = tab.dataset.checkTab;
      state.data = null;
      state.error = null;
      loadActive();
    }
  }

  root.addEventListener("click", onClick);
  refresh?.addEventListener("click", loadActive);

  checkAuth().then((authenticated) => {
    if (!authenticated) return;
    loadActive();
  });
})();
