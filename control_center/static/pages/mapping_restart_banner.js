// control_center/static/pages/mapping_restart_banner.js
// Hinweis „Neustart nötig“ über einer Mapping-Seite. Grundlage ist allein der Vergleich im Backend
// (GET …/mappings/status): gespeicherter Dateistand gegen den Stand, den der Bot beim Start geladen hat.
// Der Neustart läuft über den Endpunkt der Administration. Dessen Antwort heißt nur „angefordert“;
// erfolgt ist er erst, wenn der Bot eine neue Startzeit meldet.
// Nach jedem schreibenden ccApi-Aufruf („cc:written“) wird neu geladen; Seiten mit eigenem fetch rufen
// window.ccMappingRestart.refresh() auf. data-files am Element nennt die Dateien der Seite.
(function () {
  "use strict";

  const el = document.getElementById("mapping-restart-banner");
  if (!el) return;

  const STATUS_API = "/api/v1/admin/mappings/status";
  const POLL_MS = 5000;
  const MAX_POLLS = 24;
  const LABELS = {
    "channel-genre": "Channel-Genre", "genre-aliases": "Genre-Aliase", "genre-filters": "Genre-Filter",
    "special-channels": "Spezialkanäle", "genre-hierarchy": "Genre-Hierarchie",
    "artist-genre": "Artist-Genres", "artist-overrides": "Artist Overrides", "known-artists": "Known Artists",
    "case-preserve": "Case Preserve", "learn-genre": "Learn Genre", "artist-aliases": "Artist Aliases",
  };
  const own = (el.dataset?.files || "").split(",").filter(Boolean);

  const esc = _escapeHtml;
  const adminLink = () => `<a class="btn" href="${esc(apiUrl("/admin"))}">Zur Administration</a>`;
  let status = null;
  let waiting = false;
  let seq = 0;

  const pendingOf = (body) => (body?.statuses || []).filter((s) => s.state === "pending_restart");
  const nameOf = (s) => LABELS[s.mapping_id] || s.filename;
  const note = (text) => `<div class="text-secondary small mb-2">${ccIcon("info", "icon-sm me-1")}${esc(text)}</div>`;

  function show(tone, icon, title, text, buttons = "") {
    el.innerHTML = `<div class="alert alert-${tone} d-flex flex-column flex-md-row align-items-md-center gap-2">
      <div class="d-flex gap-2 flex-fill">${ccIcon(icon)}<div><strong>${esc(title)}</strong>
        <div class="text-body text-break">${esc(text)}</div></div></div>
      ${buttons ? `<div class="btn-list flex-shrink-0">${buttons}</div>` : ""}</div>`;
  }

  function render() {
    const pending = pendingOf(status);
    if (!pending.length) {
      // Ohne Meldung des Bots ist nicht bekannt, ob etwas aussteht: sagen statt schweigen.
      const mine = (status?.statuses || []).filter((s) => !own.length || own.includes(s.mapping_id));
      const unknown = mine.find((s) => s.state === "unknown");
      const outside = own.length ? mine.filter((s) => s.state === "changed_outside") : [];
      el.innerHTML = (unknown ? note(unknown.message) : "") + (outside.length
        ? note(`Ohne Änderung im Control Center anders als beim Bot-Start (z. B. durch Auto Learn): ${outside.map(nameOf).join(", ")}. Gilt ab dem nächsten Neustart.`)
        : "");
      return;
    }
    const names = pending.map(nameOf).join(", ");
    if (!status.bot_running) {
      show("info", "info", "Der Bot läuft nicht", `Gespeicherte Änderungen gelten ab dem nächsten Bot-Start: ${names}.`, adminLink());
      return;
    }
    show("warning", "alert", "Neustart nötig", `Gespeichert, aber vom laufenden Bot noch nicht geladen: ${names}.`,
      `<button type="button" class="btn btn-warning" data-restart-bot>${ccIcon("refresh", "me-1")}Bot neu starten …</button>`);
  }

  async function refresh() {
    if (waiting) return;
    const current = ++seq;
    try {
      const body = await ccApi("GET", STATUS_API);
      if (current !== seq || waiting) return;
      status = body;
      render();
    } catch (err) {
      if (current !== seq || waiting || err.status === 401) return;
      status = null;
      // Ohne Berechtigung meldet das bereits die Liste.
      el.innerHTML = err.status === 403 ? ""
        : note("Ob ein Neustart aussteht, ist gerade nicht abrufbar.");
    }
  }

  // Liefert den neuen Status, sobald der Bot eine andere Startzeit meldet; sonst null.
  async function waitForRestart(startedBefore) {
    for (let i = 0; i < MAX_POLLS; i += 1) {
      await new Promise((resolve) => { setTimeout(resolve, POLL_MS); });
      try {
        const body = await ccApi("GET", STATUS_API);
        if (body.bot_running && body.bot_started_at && body.bot_started_at !== startedBefore) return body;
      } catch (err) {
        if (err.status === 401) return null;
        // Einzelne Fehlversuche sind beim Warten unkritisch, die Zahl der Versuche ist begrenzt.
      }
    }
    return null;
  }

  async function restartBot() {
    if (waiting) return;
    const accepted = await ccConfirm({
      title: "Bot neu starten?",
      text: "Der Bot ist kurz nicht erreichbar; laufende Telegram-Aktionen wie Downloads können abbrechen.",
      confirmLabel: "Neu starten", danger: true,
    });
    if (!accepted || waiting) return;
    waiting = true;
    const startedBefore = status?.bot_started_at;
    show("info", "refresh", "Neustart angefordert", "Warte auf die Rückmeldung des Bots (bis zu etwa zwei Minuten) …");
    try {
      await ccApi("POST", "/api/v1/admin/system/restart");
    } catch (err) {
      waiting = false;
      render();
      if (err.status !== 401) ccToast("error", "Neustart fehlgeschlagen", err.message || "Unbekannter Fehler");
      return;
    }
    const fresh = await waitForRestart(startedBefore);
    waiting = false;
    if (!fresh) {
      show("warning", "alert", "Neustart nicht bestätigt",
        "Der Bot hat keinen neuen Start gemeldet. Bitte den Bot-Status und die Logs prüfen.",
        `<button type="button" class="btn" data-restart-check>Erneut prüfen</button>${adminLink()}`);
      return;
    }
    status = fresh;
    render();
    if (!pendingOf(fresh).length) ccToast("ok", "Bot neu gestartet", "Die gespeicherten Mappings sind geladen.");
  }

  el.addEventListener("click", (event) => {
    if (event.target.closest("[data-restart-bot]")) restartBot();
    else if (event.target.closest("[data-restart-check]")) refresh();
  });
  document.getElementById(el.dataset?.refresh || "mapping-checks-refresh")?.addEventListener("click", refresh);
  document.addEventListener?.("cc:written", refresh);

  window.ccMappingRestart = { refresh };
  refresh();
})();
