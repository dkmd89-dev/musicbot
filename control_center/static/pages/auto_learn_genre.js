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

  // „Auto-learned via Last.fm (rule)“ → „Last.fm“
  const shortSource = (text) => /^Auto-learned via (.+?) \(/.exec(text)?.[1] || text;

  const findings = window.ccDecisionDialog?.watch({ checks: /^(auto_learned_|learned_genre_)/, list: () => list });

  const list = ccList.create({
    content: "auto-learn-content", refresh: "auto-learn-refresh", title: "Learn Genre", api: ENDPOINT,
    note: "Hier stehen OBSERVED- und LEARNED-Einträge. CONFIRMED gilt als abgeschlossen und wird nur gezählt.",
    items: (data) => data.results,
    key: (item) => item.artist,
    search: (item) => `${item.artist} ${genres(item).join(" ")}`,
    pills: {
      initial: "OBSERVED",
      options: () => [["OBSERVED", "Zu prüfen", "yellow"], ["LEARNED", "Gelernt"]],
      test: (item, value) => status(item) === value,
    },
    groups: {
      options: [["OBSERVED", "Zu prüfen", "yellow"], ["LEARNED", "Gelernt", "teal"]],
      of: (item) => (status(item) === "OBSERVED" ? "OBSERVED" : "LEARNED"),
    },
    sorts: [["artist", "Artist", ccList.byText((item) => item.artist)], ["observations", "Beobachtungen", (a, b) => b.observations - a.observations]],
    pageSizes: [25, 50, 100],
    slashSearch: true,
    searchHint: "Artists durchsuchen (/)",
    notice: nextStep,
    empty: (data, narrowed) => (!narrowed && data.results.length && list.pill === "OBSERVED"
      ? ["Nichts zu prüfen", "Kein Eintrag steht auf OBSERVED.", '<button type="button" class="btn" data-list-pill="">Alle anzeigen</button>'] : null),
    info: (data) => `${fmt(data.counts?.CONFIRMED)} CONFIRMED abgeschlossen`,
    rowClass: (item) => (status(item) === "OBSERVED" ? "cc-list-todo" : ""),
    head: ["<th>Artist</th>", wideHead("Status"), wideHead("Genres"), wideHead("Beobachtet"), wideHead("Quelle")],
    row: (item) => [
      `<td class="text-break"><strong>${esc(item.artist)}</strong>
        ${mobileLine(`${learnBadge(status(item))}<div>${esc(genres(item).join(" · "))}</div>`)}</td>`,
      wide(learnBadge(status(item)), "text-nowrap"),
      wide(`<strong>${esc(item.primary)}</strong> <span class="text-secondary">${esc(item.secondary.map((g) => `· ${g}`).join(" "))}</span>`),
      wide(`${esc(fmt(item.observations))}×`, "text-nowrap"),
      wide(`<span class="text-secondary small">${esc((item.sources || []).map(shortSource).join(", ") || "–")}</span>`),
    ],
    actions: (item) => [
      ...(findings?.actions([item.artist]) || []),
      ...(status(item) === "OBSERVED" ? [{ id: "promote", icon: "check", label: "OBSERVED → LEARNED", tone: "primary", text: "Als gelernt" }] : []),
      { id: "transfer", icon: "arrow-right", label: "In Artist-Genres übernehmen", tone: "primary" },
      { id: "artist", icon: "users", label: "Artist-Details" },
      { id: "edit", icon: "edit", label: "Bearbeiten" },
    ],
    onAction: (action, item) => ({ edit: openEditor, promote, transfer, artist: openArtist, decide: () => findings.open([item.artist]) })[action](item),
    emptyTitle: "Keine Learn-Genre-Einträge",
    emptyText: "Aktuell gibt es keine Artists mit dem Status OBSERVED oder LEARNED.",
  });

  // Der am häufigsten beobachtete offene Eintrag steht am nächsten an der Verwendung.
  function nextStep(data) {
    const item = data.results.filter((entry) => status(entry) === "OBSERVED").sort((a, b) => b.observations - a.observations)[0];
    if (!item) return data.results.length ? ccList.allClear("Nichts zu prüfen.") : "";
    return ccList.nextStep({
      title: item.artist, text: `Beobachtet, aber noch nicht verwendet: ${genres(item).join(" · ")}`,
      action: "edit", label: "Eintrag prüfen", key: item.artist,
    });
  }

  const openArtist = (item) => window.ccArtistDetail?.open(item.artist, { onChange: list.load });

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
      html: field({ id: "learn-primary", label: "Primary-Genre", value: item.primary }) + secondary.html() + history(item) + "<div data-usage></div>",
      save: () => save(item, secondary.items),
      remove: { label: "Löschen", run: () => window.ccArtistDetail?.remove(item.artist, list) },
    });
    window.ccArtistDetail?.showUsage(item.artist);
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
