// control_center/static/pages/mapping_checks.js
// Mapping Checks: YAML-, JSON- und Konsistenzprüfung. Jeder Reiter ist eine eigene
// Adresse (?tab=…), der Server setzt data-check-tab. Die Mapping-Dateien werden nur
// gelesen; Bestätigungen landen über das Backend in der Whitelist.
(function () {
  "use strict";

  const API = "/api/v1/admin/mapping-checks";
  const content = document.getElementById("mapping-checks-content");
  const refresh = document.getElementById("mapping-checks-refresh");
  if (!content) return;

  if (content.dataset.checkTab === "consistency") initConsistency();
  else initSyntax(content.dataset.checkTab === "json" ? "json" : "yaml");

  // ── YAML-/JSON-Syntax ──────────────────────────────────────────────────

  function initSyntax(kind) {
    const label = `${kind.toUpperCase()}-Prüfung`;
    const esc = (value) => _escapeHtml(value == null ? "" : String(value));

    function row(item) {
      const where = item.line ? `Zeile ${esc(item.line)}, Spalte ${esc(item.column || 1)}` : "";
      const detail = item.ok
        ? `<span class="text-secondary">${esc(item.summary || "Syntax gültig")}</span>`
        : `<div class="text-danger">${esc(item.error || "Unbekannter Fehler")}</div>${where ? `<div class="text-secondary small">${where}</div>` : ""}
           ${item.source_line ? `<pre class="small text-wrap mb-0 mt-1">${esc(item.source_line)}</pre>` : ""}`;
      return `<tr><td class="text-break"><strong>${esc(item.filename)}</strong><div class="d-lg-none small">${detail}</div></td>
        <td class="text-nowrap">${ccStatusBadge(item.ok ? "ok" : "error", item.ok ? "Gültig" : "Fehler")}</td>
        <td class="d-none d-lg-table-cell text-break">${detail}</td></tr>`;
    }

    function render(data) {
      const results = [...(data.results || [])].sort((a, b) => Number(a.ok) - Number(b.ok));
      content.innerHTML = `<div class="row row-cards g-2 mb-3">
          ${ccKpi("Dateien geprüft", data.total, "", "col-4")}${ccKpi("Gültig", data.valid, "", "col-4")}${ccKpi("Fehlerhaft", data.invalid, "", "col-4")}
        </div><div class="card"><div class="card-header"><h3 class="card-title">${label}</h3></div><div id="mapping-checks-table"></div></div>`;
      const table = document.getElementById("mapping-checks-table");
      if (!results.length) {
        ccState.empty(table, "Keine Dateien gefunden", "Im Mapping-Verzeichnis gibt es keine passenden Dateien.");
        return;
      }
      table.innerHTML = `<div class="table-responsive"><table class="table table-vcenter card-table cc-list-table">
        <thead><tr><th>Datei</th><th>Status</th><th class="d-none d-lg-table-cell">Ergebnis</th></tr></thead>
        <tbody>${results.map(row).join("")}</tbody></table></div>`;
    }

    async function load() {
      ccState.loading(content);
      if (refresh) refresh.disabled = true;
      try {
        render(await ccApi("GET", `${API}/${kind}`));
      } catch (err) {
        if (err.status === 403) ccState.denied(content);
        else if (err.status !== 401) {
          ccState.error(content, `${label} nicht erreichbar: ${err.message || "Unbekannter Fehler"}`,
            !err.status || err.status >= 500 ? load : undefined);
        }
      }
      if (refresh) refresh.disabled = false;
    }

    refresh?.addEventListener("click", load);
    checkAuth().then((who) => { if (who) load(); });
  }

  // ── Konsistenzprüfung ──────────────────────────────────────────────────

  function initConsistency() {
    const { esc, mobileLine, wide, wideHead } = ccList;
    const SEVERITY = { error: ["error", "Fehler"], warning: ["warn", "Warnung"], info: ["neutral", "Hinweis"] };
    const RANK = { error: 0, warning: 1, info: 2 };
    const severity = (item) => (SEVERITY[item.severity] ? item.severity : "warning");
    const count = (data, test) => data.findings.filter(test).length;
    const position = (item) => `${item.filename || "–"}${item.line ? `, Zeile ${item.line}` : ""}`;

    const list = ccList.create({
      content: "mapping-checks-content", refresh: "mapping-checks-refresh", title: "Befunde", api: `${API}/consistency`,
      note: "Bestätigte Befunde bleiben sichtbar, zählen aber nicht als offen.",
      // Offene zuerst, darin nach Schweregrad.
      items: (data) => (data.sorted ||= [...data.findings].sort((a, b) =>
        Number(a.whitelisted) - Number(b.whitelisted) || RANK[severity(a)] - RANK[severity(b)])),
      key: (item) => `${item.check} ${item.key}`,
      search: (item) => `${item.label} ${item.key} ${item.message} ${item.filename || ""}`,
      kpis: (data) => [
        ["Offen", data.summary.open, `von ${ccList.fmt(data.summary.total)} Befunden`],
        ["Offene Fehler", count(data, (f) => !f.whitelisted && severity(f) === "error")],
        ["Offene Warnungen", count(data, (f) => !f.whitelisted && severity(f) === "warning")],
        ["Bestätigt", data.summary.confirmed, `${ccList.fmt(data.summary.whitelist_entries)} Whitelist-Einträge`],
      ],
      notice: (data) => (data.errors.length
        ? `<div class="alert alert-danger" role="alert">${ccIcon("alert", "me-2")}<strong>Nicht prüfbar:</strong>
          ${data.errors.map((e) => `<div class="mt-1 text-break">${esc(e.check)}: ${esc(e.message)}</div>`).join("")}</div>` : ""),
      filters: [
        { id: "state", label: "Status", options: () => [["open", "Offen"], ["confirmed", "Bestätigt"]],
          test: (item, value) => item.whitelisted === (value === "confirmed") },
        { id: "severity", label: "Schweregrad", options: () => Object.entries(SEVERITY).map(([id, [, label]]) => [id, label]),
          test: (item, value) => severity(item) === value },
        { id: "check", label: "Prüfbereich",
          options: (data) => [...new Map(data.findings.map((f) => [f.check, f.label]))],
          test: (item, value) => item.check === value },
      ],
      head: ["<th>Befund</th>", wideHead("Datei"), wideHead("Status")],
      row: (item) => [
        `<td class="text-break">${ccStatusBadge(...SEVERITY[severity(item)])} <span class="text-secondary small">${esc(item.label)}</span>
          <div class="mt-1">${esc(item.message)}</div>
          ${mobileLine(`${esc(position(item))} · ${item.whitelisted ? "Bestätigt" : "Offen"}`)}</td>`,
        wide(`<span class="text-secondary small">${esc(position(item))}</span>`, "text-nowrap"),
        wide(ccStatusBadge(item.whitelisted ? "ok" : "warn", item.whitelisted ? "Bestätigt" : "Offen")),
      ],
      actions: (item) => [
        ...(item.link ? [{ id: "open", icon: "arrow-right", label: "Eintrag öffnen", tone: "primary" }] : []),
        item.whitelisted
          ? { id: "unconfirm", icon: "x", label: "Bestätigung zurücknehmen" }
          : { id: "confirm", icon: "check", label: "Als korrekt bestätigen", tone: "success" },
      ],
      onAction: (action, item) => {
        if (action === "open") window.location.href = apiUrl(item.link);
        else setConfirmed(item, action);
      },
      emptyTitle: "Keine Konsistenzbefunde", emptyText: "Die Prüfung hat keine Auffälligkeiten gefunden.",
    });

    async function setConfirmed(item, action) {
      const confirm = action === "confirm";
      const accepted = await ccConfirm({
        title: confirm ? "Befund bestätigen?" : "Bestätigung zurücknehmen?",
        text: confirm
          ? `${item.message} Der Befund wird als korrekt bestätigt und in die Whitelist aufgenommen.`
          : `${item.message} Der Befund gilt danach wieder als offen.`,
        confirmLabel: confirm ? "Bestätigen" : "Zurücknehmen", danger: !confirm,
      });
      if (!accepted) return;
      list.mutate(() => ccApi("POST", `${API}/consistency/${action}`, { check: item.check, key: item.key }),
        { ok: confirm ? "Befund bestätigt" : "Bestätigung zurückgenommen", fail: "Aktion fehlgeschlagen" });
    }
  }
})();
