// control_center/static/pages/mapping_audit.js
// Gemeinsames Änderungsprotokoll der Mapping-Seiten im Seitenpanel. Nur Anzeige; geschrieben
// wird es im Backend. Der Knopf nennt in data-areas die Bereiche der Seite (leer = alle).
(function () {
  "use strict";

  const open = document.getElementById("mapping-audit-open");
  if (!open) return;

  const API = "/api/v1/admin/mapping-audit";
  const PAGE = 50;
  const MAX = 500;
  const areas = (open.dataset?.areas || "").split(",").filter(Boolean);
  const body = document.getElementById("mapping-audit-body");

  const AREAS = {
    "genre-analysis": "Genre-Analyse", "genre-aliases": "Genre-Aliase", "genre-hierarchy": "Genre-Hierarchie",
    "genre-filters": "Genre-Filter", "channel-genre": "Channel-Genre", "special-channels": "Spezialkanäle",
    "artist-genre": "Artist-Genres", "artist-overrides": "Artist Overrides", "known-artists": "Known Artists",
    "case-preserve": "Case Preserve", "learn-genre": "Learn Genre", "featured-artists": "Featured Artists",
    "artist-aliases": "Artist Aliases", "discogs-artists": "Discogs Artist", "mapping-checks": "Konsistenzprüfung",
  };
  const ACTIONS = {
    rejected: ["ok", "Eigenständig behalten"], ignored: ["neutral", "Ignoriert"], deferred: ["neutral", "Zurückgestellt"],
    reopened: ["warn", "Wieder geöffnet"], saved: ["ok", "Gespeichert"], removed: ["warn", "Entfernt"],
    restored: ["warn", "Version wiederhergestellt"], merged: ["warn", "Zusammengeführt"],
    promoted: ["ok", "Hochgestuft"], confirmed: ["ok", "Bestätigt"], unconfirmed: ["warn", "Bestätigung zurückgenommen"],
  };

  let limit = PAGE;
  let seq = 0;

  const esc = (value) => _escapeHtml(String(value ?? ""));
  const fmt = (value) => Number(value || 0).toLocaleString("de-DE");
  const when = (ts) => {
    const date = new Date(ts);
    return Number.isNaN(date.getTime()) ? ts : date.toLocaleString("de-DE", { dateStyle: "medium", timeStyle: "short" });
  };

  function entryHtml(entry) {
    const [tone, label] = ACTIONS[entry.action] || ["neutral", entry.action];
    return `<div class="list-group-item px-0">
      <div class="d-flex flex-wrap gap-1 align-items-center">${ccStatusBadge(tone, label)}${entry.reverted ? ccStatusBadge("neutral", "Zurückgenommen") : ""}
        <span class="text-secondary small ms-auto">${esc(when(entry.ts))}</span></div>
      ${entry.subject ? `<div class="fw-bold text-break mt-1">${esc(entry.subject)}</div>` : ""}
      ${entry.detail ? `<div class="text-break">${esc(entry.detail)}</div>` : ""}
      ${entry.reason ? `<div class="text-break fst-italic">Begründung: ${esc(entry.reason)}</div>` : ""}
      <div class="text-secondary small">${esc(AREAS[entry.area] || entry.area)} · Nutzer ${esc(entry.user_id)} (${esc(entry.role)})</div></div>`;
  }

  async function load() {
    const current = ++seq;
    if (limit === PAGE) ccState.loading(body);
    const query = [...areas.map((area) => `area=${encodeURIComponent(area)}`), `limit=${limit}`].join("&");
    try {
      const data = await ccApi("GET", `${API}?${query}`);
      if (current !== seq) return;
      if (!data.entries.length) {
        ccState.empty(body, "Noch keine Einträge", "Ab jetzt erscheinen hier die Änderungen dieser Mappings.");
        return;
      }
      const more = data.total > data.entries.length && limit < MAX;
      body.innerHTML = `<div class="text-secondary small mb-2">${fmt(data.entries.length)} von ${fmt(data.total)} Einträgen, neueste zuerst</div>
        <div class="list-group list-group-flush">${data.entries.map(entryHtml).join("")}</div>
        ${more ? '<button type="button" class="btn w-100 mt-3" data-audit-more>Ältere laden</button>' : ""}`;
    } catch (err) {
      if (current !== seq || err.status === 401) return;
      if (err.status === 403) ccState.denied(body);
      else ccState.error(body, `Protokoll nicht erreichbar: ${err.message || "Unbekannter Fehler"}`, load);
    }
  }

  open.addEventListener("click", () => {
    limit = PAGE;
    document.getElementById("mapping-audit-sub").textContent = open.dataset?.label || "";
    window.tabler?.Offcanvas?.getOrCreateInstance(document.getElementById("mapping-audit")).show();
    load();
  });
  body.addEventListener("click", (event) => {
    if (!event.target.closest("[data-audit-more]")) return;
    limit = Math.min(MAX, limit * 2);
    load();
  });
})();
