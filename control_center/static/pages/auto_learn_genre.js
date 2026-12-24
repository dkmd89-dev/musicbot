// control_center/static/pages/auto_learn_genre.js
// Auto Learn › Learn Genre: OBSERVED-/LEARNED-Genre-Einträge prüfen und bearbeiten.
// Die Bearbeitung läuft unverändert über die bestehenden Endpunkte unter
// /api/v1/admin/mapping-checks/learn-genre (Etag, Lock und Backup im Backend).
(function () {
  "use strict";

  const ENDPOINT = "/api/v1/admin/mapping-checks/learn-genre";
  const MAX_SECONDARY = 20;
  const { panel, esc, fmt, mobileLine, wide, wideHead, field, learnBadge, chipField } = ccList;

  const url = (artist, extra = "") => `${ENDPOINT}/${encodeURIComponent(artist)}${extra}`;
  const status = (item) => String(item.confidence || "").toUpperCase();
  const genres = (item) => [item.primary, ...item.secondary].filter(Boolean);

  const list = ccList.create({
    content: "auto-learn-content", refresh: "auto-learn-refresh", title: "Learn Genre", api: ENDPOINT,
    note: "Hier stehen OBSERVED- und LEARNED-Einträge. CONFIRMED gilt als abgeschlossen und wird nur gezählt.",
    items: (data) => data.results,
    key: (item) => item.artist,
    search: (item) => `${item.artist} ${genres(item).join(" ")}`,
    kpis: (data) => ["OBSERVED", "LEARNED", "CONFIRMED"].map((s) => [s, data.counts?.[s] || 0]).concat([["Gesamt", data.total]]),
    filters: [{
      id: "status", label: "Status", options: () => [["OBSERVED", "OBSERVED"], ["LEARNED", "LEARNED"]],
      test: (item, value) => status(item) === value,
    }],
    head: ["<th>Artist</th>", wideHead("Primary"), wideHead("Secondary"), wideHead("Quellen")],
    row: (item) => [
      `<td class="text-break"><strong>${esc(item.artist)}</strong>
        <div>${learnBadge(status(item))} <span class="text-secondary small">${esc(fmt(item.observations))}× beobachtet</span></div>
        ${mobileLine(esc(genres(item).join(" · ")))}</td>`,
      wide(esc(item.primary), "text-nowrap"),
      wide(ccTags(item.secondary)),
      wide(`<span class="text-secondary small">${esc((item.sources || []).join(", ") || "–")}</span>`),
    ],
    actions: (item) => [
      ...(status(item) === "OBSERVED" ? [{ id: "promote", icon: "check", label: "OBSERVED → LEARNED", tone: "success" }] : []),
      { id: "transfer", icon: "arrow-right", label: "In Artist-Genres übernehmen", tone: "primary" },
      { id: "edit", icon: "edit", label: "Bearbeiten" },
    ],
    onAction: (action, item) => ({ edit: openEditor, promote, transfer })[action](item),
    emptyTitle: "Keine Learn-Genre-Einträge",
    emptyText: "Aktuell gibt es keine Artists mit dem Status OBSERVED oder LEARNED.",
  });

  function history(item) {
    const log = item.observation_log || [];
    if (!log.length) return '<p class="text-secondary small mb-0">Keine Detailhistorie gespeichert.</p>';
    return `<details class="small"><summary>Beobachtungen (${esc(fmt(log.length))})</summary><ol class="mt-2 mb-0 ps-3">${log.map((entry) =>
      `<li>${esc([entry.primary, ...(entry.secondary || [])].filter(Boolean).join(" · ") || "Keine Detailangaben")}
        ${entry.source ? `<span class="text-secondary">(${esc(entry.source)})</span>` : ""}</li>`).join("")}</ol></details>`;
  }

  function openEditor(item, notice) {
    const secondary = chipField({
      id: "learn-secondary", label: "Secondary-Genres", items: item.secondary, max: MAX_SECONDARY,
      placeholder: "Genre hinzufügen", taken: () => [panel.value("learn-primary")],
    });
    panel.open({
      sub: `Learn Genre · ${status(item)}`, title: item.artist, notice, fields: [secondary], saveLabel: "Genres speichern",
      html: field({ id: "learn-primary", label: "Primary-Genre", value: item.primary }) + secondary.html() + history(item),
      save: () => save(item, secondary.items),
    });
  }

  function save(item, secondary) {
    const primary = panel.value("learn-primary");
    if (!primary) { ccToast("warning", "Primary-Genre fehlt", "Bitte ein primäres Genre eintragen."); return; }
    list.mutate(() => ccApi("PUT", url(item.artist), { primary, secondary, expected_etag: list.data.etag }), {
      ok: "Genres gespeichert", fail: "Speichern fehlgeschlagen",
      reopen: (text) => { const fresh = list.find(item.artist); if (fresh) openEditor(fresh, text); else panel.close(); },
    });
  }

  async function promote(item) {
    const accepted = await ccConfirm({
      title: "OBSERVED auf LEARNED setzen?",
      text: `${item.artist} wird als LEARNED markiert. Die Beobachtungshistorie bleibt unverändert. Die Änderung wirkt nach dem nächsten Bot-Neustart auf die Genre-Zuordnung.`,
      confirmLabel: "Auf LEARNED setzen", danger: false,
    });
    if (!accepted) return;
    list.mutate(() => ccApi("POST", url(item.artist, "/promote"), { expected_etag: list.data.etag }),
      { ok: "Auf LEARNED gesetzt", fail: "Hochstufen fehlgeschlagen" });
  }

  async function transfer(item) {
    const accepted = await ccConfirm({
      title: "In Artist-Genres übernehmen?",
      text: `${item.artist} wird mit ${genres(item).join(", ")} neu in artist_genre.yaml angelegt. Bestehende Einträge werden nicht verändert; Learn Genre und die Beobachtungshistorie bleiben erhalten.`,
      confirmLabel: "Übernehmen", danger: false,
    });
    if (!accepted) return;
    list.mutate(() => ccApi("POST", url(item.artist, "/transfer"), { expected_etag: list.data.etag }), {
      ok: "Artist übernommen", fail: "Übernahme fehlgeschlagen",
      known: { ARTIST_ALREADY_EXISTS: "Artist bereits vorhanden" },
    });
  }
})();
