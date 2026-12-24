// control_center/static/pages/genre_analysis_audit.js
// Protokoll der Genre-Änderungen im Seitenpanel. Nur Anzeige; geschrieben wird es im Backend.
(function () {
  "use strict";

  const open = document.getElementById("genre-audit-open");
  if (!open) return;

  const API = "/api/v1/admin/genre-analysis/audit";
  const PAGE = 50;
  const MAX = 500;
  const { esc, fmt, panel } = ccList;

  const AREAS = {
    "genre-analysis": "Genre-Analyse", "genre-aliases": "Genre-Aliase",
    "genre-hierarchy": "Genre-Hierarchie", "genre-filters": "Genre-Filter",
  };
  const ACTIONS = {
    rejected: ["ok", "Eigenständig behalten"], ignored: ["neutral", "Ignoriert"], deferred: ["neutral", "Zurückgestellt"],
    reopened: ["warn", "Wieder geöffnet"], saved: ["ok", "Gespeichert"], removed: ["warn", "Entfernt"],
    restored: ["warn", "Version wiederhergestellt"],
  };

  let limit = PAGE;
  let seq = 0;

  const when = (ts) => {
    const date = new Date(ts);
    return Number.isNaN(date.getTime()) ? ts : date.toLocaleString("de-DE", { dateStyle: "medium", timeStyle: "short" });
  };

  function entryHtml(entry) {
    const [tone, label] = ACTIONS[entry.action] || ["neutral", entry.action];
    return `<div class="list-group-item px-0">
      <div class="d-flex flex-wrap gap-1 align-items-center">${ccStatusBadge(tone, label)}${entry.reverted ? ccStatusBadge("neutral", "Zurückgenommen") : ""}
        <span class="text-secondary small ms-auto">${esc(when(entry.ts))}</span></div>
      ${entry.genre ? `<div class="fw-bold text-break mt-1">${esc(entry.genre)}</div>` : ""}
      ${entry.detail ? `<div class="text-break">${esc(entry.detail)}</div>` : ""}
      ${entry.reason ? `<div class="text-break fst-italic">Begründung: ${esc(entry.reason)}</div>` : ""}
      <div class="text-secondary small">${esc(AREAS[entry.area] || entry.area)} · Nutzer ${esc(entry.user_id)} (${esc(entry.role)})</div></div>`;
  }

  async function load() {
    const body = document.getElementById("list-panel-body");
    const current = ++seq;
    const stale = () => current !== seq || panel.current?.audit !== true;
    if (limit === PAGE) ccState.loading(body);
    try {
      const data = await ccApi("GET", `${API}?limit=${limit}`);
      if (stale()) return;
      if (!data.entries.length) {
        ccState.empty(body, "Noch keine Einträge", "Ab jetzt erscheinen hier Entscheidungen und Änderungen an Aliasen, Hierarchie und Filtern.");
        return;
      }
      const more = data.total > data.entries.length && limit < MAX;
      body.innerHTML = `<div class="text-secondary small mb-2">${fmt(data.entries.length)} von ${fmt(data.total)} Einträgen, neueste zuerst</div>
        <div class="list-group list-group-flush">${data.entries.map(entryHtml).join("")}</div>
        ${more ? '<button type="button" class="btn w-100 mt-3" data-audit-more>Ältere laden</button>' : ""}`;
    } catch (err) {
      if (stale() || err.status === 401) return;
      if (err.status === 403) ccState.denied(body);
      else ccState.error(body, `Protokoll nicht erreichbar: ${err.message || "Unbekannter Fehler"}`, load);
    }
  }

  open.addEventListener("click", () => {
    limit = PAGE;
    panel.open({ sub: "Genre-Analyse", title: "Protokoll", html: "", audit: true });
    load();
  });
  document.getElementById("list-panel-body")?.addEventListener("click", (event) => {
    if (!event.target.closest("[data-audit-more]")) return;
    limit = Math.min(MAX, limit * 2);
    load();
  });
})();
