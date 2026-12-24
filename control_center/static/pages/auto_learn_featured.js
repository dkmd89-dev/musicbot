// control_center/static/pages/auto_learn_featured.js
// Auto Learn › Featured Artists: auto_learned_featured_artists.json verwalten.
// Alle Schreibzugriffe laufen über /api/v1/admin/auto-learn/featured-artists
// (Etag, Lock und Backup im Backend); die Seite schreibt nie direkt in Dateien.
(function () {
  "use strict";

  const API = "/api/v1/admin/auto-learn/featured-artists";
  const MAX_PRIMARY = 10;
  const STATUSES = ["OBSERVED", "LEARNED", "CONFIRMED"];
  const { panel, esc, fmt, mobileLine, wide, wideHead, field, learnBadge, chipField } = ccList;

  const url = (artist, extra = "") => `${API}${extra}?name=${encodeURIComponent(artist)}`;
  const editable = (item) => ["OBSERVED", "LEARNED"].includes(item.status);
  const badge = (item) => learnBadge(item.status) + (item.manual_floor ? ' <span class="text-secondary small">manuell</span>' : "");

  const list = ccList.create({
    content: "auto-learn-content", refresh: "auto-learn-refresh", title: "Featured Artists", api: API,
    note: "Verworfene Namen beginnen bei erneutem Auftreten wieder bei OBSERVED. CONFIRMED-Einträge sind nur lesbar.",
    items: (data) => data.results,
    key: (item) => item.artist,
    search: (item) => `${item.artist} ${item.canonical} ${item.primary_artists.join(" ")}`,
    kpis: (data) => [["Einträge", data.total], ...STATUSES.map((s) => [s, data.counts?.[s] || 0])],
    filters: [{
      id: "status", label: "Status", options: () => STATUSES.map((s) => [s, s]),
      test: (item, value) => item.status === value,
    }],
    head: ["<th>Artist</th>", wideHead("Primary Artists"), wideHead("Letzter Track")],
    row: (item) => [
      `<td class="text-break"><strong>${esc(item.artist)}</strong>${item.canonical !== item.artist ? ` <span class="text-secondary">→ ${esc(item.canonical)}</span>` : ""}
        <div>${badge(item)} <span class="text-secondary small">${esc(fmt(item.observations))}× beobachtet</span></div>
        ${mobileLine(esc(item.primary_artists.join(", ")))}</td>`,
      wide(esc(item.primary_artists.join(", "))),
      wide(item.last_observed_track ? `<span class="text-secondary small">${esc(item.last_observed_track)}</span>` : ""),
    ],
    actions: (item) => (editable(item) ? [
      ...(item.status === "OBSERVED" ? [{ id: "promote", icon: "check", label: "OBSERVED → LEARNED", tone: "success" }] : []),
      { id: "edit", icon: "edit", label: "Bearbeiten" },
      { id: "delete", icon: "trash", label: "Verwerfen", tone: "danger" },
    ] : [{ id: "edit", icon: "eye", label: "Details" }]),
    onAction: (action, item) => ({ edit: openEditor, promote, delete: discard })[action](item),
    emptyText: "Es wurden noch keine Gast-Artists beobachtet.",
  });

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
        html: `<p>Primary Artists: ${esc(item.primary_artists.join(", ") || "–")}</p>${details(item)}`,
      });
      return;
    }
    const primary = chipField({
      id: "feat-primary", label: "Primary Artists", items: item.primary_artists, max: MAX_PRIMARY, placeholder: "Primary Artist hinzufügen",
    });
    panel.open({
      sub: "Featured Artists", title: item.artist, notice, fields: [primary],
      html: field({ id: "feat-name", label: "Artist", value: item.canonical || item.artist }) + primary.html() + details(item),
      save: () => {
        const canonical = panel.value("feat-name");
        if (!canonical) { ccToast("warning", "Name fehlt", "Bitte einen Artist-Namen eintragen."); return; }
        list.mutate(() => ccApi("PUT", url(item.artist), {
          canonical, primary_artists: primary.items, expected_etag: list.data.etag,
        }), {
          ok: "Gespeichert", fail: "Speichern fehlgeschlagen",
          reopen: (text) => { const fresh = list.find(item.artist); if (fresh) openEditor(fresh, text); else panel.close(); },
        });
      },
    });
  }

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
    const accepted = await ccConfirm({
      title: "Featured Artist verwerfen?",
      text: `Der Eintrag „${item.artist}“ wird aus auto_learned_featured_artists.json entfernt (ein Backup wird angelegt).`,
      confirmLabel: "Verwerfen", danger: true,
    });
    if (!accepted) return;
    list.mutate(() => ccApi("DELETE", `${url(item.artist)}&expected_etag=${encodeURIComponent(list.data.etag)}`),
      { ok: "Verworfen", fail: "Verwerfen fehlgeschlagen" });
  }
})();
