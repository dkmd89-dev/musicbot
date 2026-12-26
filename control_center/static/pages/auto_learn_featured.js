// control_center/static/pages/auto_learn_featured.js
// Auto Learn › Featured Artists: auto_learned_featured_artists.json verwalten.
// Alle Schreibzugriffe laufen über /api/v1/admin/auto-learn/featured-artists
// (Etag, Lock und Backup im Backend); die Seite schreibt nie direkt in Dateien.
(function () {
  "use strict";

  const API = "/api/v1/admin/auto-learn/featured-artists";
  const MAX_PRIMARY = 10;
  const { panel, esc, fmt, mobileLine, wide, wideHead, field, learnBadge, chipField } = ccList;

  const url = (artist, extra = "") => `${API}${extra}?name=${encodeURIComponent(artist)}`;
  const editable = (item) => ["OBSERVED", "LEARNED"].includes(item.status);
  const badge = (item) => learnBadge(item.status) + (item.manual_floor ? ' <span class="text-secondary small">manuell</span>' : "");

  const findings = window.ccDecisionDialog?.watch({ checks: /^featured_artists_/, list: () => list });

  const list = ccList.create({
    content: "auto-learn-content", refresh: "auto-learn-refresh", title: "Featured Artists", api: API,
    note: "Verworfene Namen beginnen bei erneutem Auftreten wieder bei OBSERVED. CONFIRMED-Einträge sind nur lesbar.",
    items: (data) => data.results,
    key: (item) => item.artist,
    search: (item) => `${item.artist} ${item.canonical} ${item.primary_artists.join(" ")}`,
    pills: {
      initial: "OBSERVED",
      options: () => [["OBSERVED", "Zu prüfen", "yellow"], ["LEARNED", "Gelernt"], ["CONFIRMED", "Abgeschlossen"]],
      test: (item, value) => item.status === value,
    },
    groups: {
      options: [["OBSERVED", "Zu prüfen", "yellow"], ["LEARNED", "Gelernt", "teal"], ["CONFIRMED", "Abgeschlossen", "green", true]],
      of: (item) => (["OBSERVED", "LEARNED"].includes(item.status) ? item.status : "CONFIRMED"),
    },
    sorts: [["artist", "Artist", ccList.byText((item) => item.artist)], ["observations", "Beobachtungen", (a, b) => b.observations - a.observations]],
    pageSizes: [25, 50, 100],
    slashSearch: true,
    searchHint: "Artists durchsuchen (/)",
    notice: nextStep,
    empty: (data, narrowed) => (!narrowed && data.results.length && list.pill === "OBSERVED"
      ? ["Nichts zu prüfen", "Kein Eintrag steht auf OBSERVED.", '<button type="button" class="btn" data-list-pill="">Alle anzeigen</button>'] : null),
    rowClass: (item) => (item.status === "OBSERVED" ? "cc-list-todo" : ""),
    head: ["<th>Artist</th>", wideHead("Status"), wideHead("Primary Artists"), wideHead("Beobachtet"), wideHead("Letzter Track")],
    row: (item) => [
      `<td class="text-break"><strong>${esc(item.artist)}</strong>${item.canonical !== item.artist ? ` <span class="text-secondary">→ ${esc(item.canonical)}</span>` : ""}
        ${mobileLine(`${badge(item)}<div>${esc(item.primary_artists.join(", "))}</div>`)}</td>`,
      wide(badge(item), "text-nowrap"),
      wide(esc(item.primary_artists.join(", "))),
      wide(`${esc(fmt(item.observations))}×`, "text-nowrap"),
      wide(item.last_observed_track ? `<span class="text-secondary small">${esc(item.last_observed_track)}</span>` : ""),
    ],
    actions: (item) => [...(findings?.actions([item.artist]) || []), ...(editable(item) ? [
      ...(item.status === "OBSERVED" ? [{ id: "promote", icon: "check", label: "OBSERVED → LEARNED", tone: "primary", text: "Als gelernt" }] : []),
      { id: "edit", icon: "edit", label: "Bearbeiten" },
    ] : [{ id: "edit", icon: "eye", label: "Details" }])],
    onAction: (action, item) => ({ edit: openEditor, promote, decide: () => findings.open([item.artist]) })[action](item),
    emptyText: "Es wurden noch keine Gast-Artists beobachtet.",
  });

  function nextStep(data) {
    const item = data.results.filter((entry) => entry.status === "OBSERVED").sort((a, b) => b.observations - a.observations)[0];
    if (!item) return data.results.length ? ccList.allClear("Nichts zu prüfen.") : "";
    return ccList.nextStep({
      title: item.artist, text: `Beobachtet mit ${item.primary_artists.join(", ") || "unbekanntem Primary Artist"}.`,
      action: "edit", label: "Eintrag prüfen", key: item.artist,
    });
  }

  function details(item) {
    return `<dl class="row mb-0 small"><dt class="col-4">Status</dt><dd class="col-8">${badge(item)}</dd>
      <dt class="col-4">Beobachtungen</dt><dd class="col-8">${esc(fmt(item.observations))}</dd>
      <dt class="col-4">Quellen</dt><dd class="col-8">${esc(item.sources.join(", ") || "–")}</dd>
      <dt class="col-4">Letzter Track</dt><dd class="col-8 text-break">${esc(item.last_observed_track || "–")}</dd></dl>`;
  }

  function openEditor(item, notice) {
    if (!editable(item)) {
      panel.open({
        sub: "Featured Artists", title: item.artist,
        html: `<p>Primary Artists: ${esc(item.primary_artists.join(", ") || "–")}</p>${details(item)}<div data-usage></div>`,
      });
      window.ccArtistDetail?.showUsage(item.canonical || item.artist);
      return;
    }
    const primary = chipField({
      id: "feat-primary", label: "Primary Artists", items: item.primary_artists, max: MAX_PRIMARY, placeholder: "Primary Artist hinzufügen",
    });
    panel.open({
      sub: "Featured Artists", title: item.artist, notice, fields: [primary],
      html: field({ id: "feat-name", label: "Artist", value: item.canonical || item.artist }) + primary.html() + details(item) + "<div data-usage></div>",
      remove: { label: "Verwerfen", run: () => discard(item) },
      save: () => {
        const canonical = panel.value("feat-name");
        if (!canonical) { ccToast("warning", "Name fehlt", "Bitte einen Artist-Namen eintragen."); return; }
        list.mutate(() => ccApi("PUT", url(item.artist), {
          canonical, primary_artists: primary.items, expected_etag: list.data.etag,
        }), {
          ok: "Gespeichert", fail: "Speichern fehlgeschlagen",
          reopen: reopen(item.artist),
        });
      },
    });
    window.ccArtistDetail?.showUsage(item.canonical || item.artist);
  }

  // Nach einem Änderungskonflikt: aktuellen Stand im Panel zeigen.
  const reopen = (key) => (text) => { const fresh = list.find(key); if (fresh) openEditor(fresh, text); else panel.close(); };

  async function promote(item) {
    const accepted = await ccConfirm({
      title: "OBSERVED auf LEARNED setzen?",
      text: `${item.artist} wird als LEARNED markiert. Die Beobachtungszahl bleibt unverändert; die Pipeline stuft den Status nicht mehr zurück.`,
      confirmLabel: "Auf LEARNED setzen", danger: false,
    });
    if (!accepted) return;
    list.mutate(() => ccApi("POST", url(item.artist, "/promote"), { expected_etag: list.data.etag }),
      { ok: "Auf LEARNED gesetzt", fail: "Hochstufen fehlgeschlagen" });
  }

  async function discard(item) {
    const reason = await ccPrompt({
      title: "Featured Artist verwerfen?", label: "Begründung", required: true,
      text: `Der Eintrag „${item.artist}“ wird aus auto_learned_featured_artists.json entfernt (ein Backup wird angelegt).`,
      confirmLabel: "Verwerfen", danger: true,
    });
    if (reason === null) return;
    list.mutate(() => ccApi("DELETE", `${url(item.artist)}&expected_etag=${encodeURIComponent(list.data.etag)}`, { reason }),
      { ok: "Verworfen", fail: "Verwerfen fehlgeschlagen", reopen: reopen(item.artist) });
  }
})();
