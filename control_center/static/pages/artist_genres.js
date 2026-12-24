// control_center/static/pages/artist_genres.js
// Genre-Verwaltung › Artist-Genres: mapping/artist_genre.yaml verwalten.
// Verwendet ausschließlich die bestehenden Genre-Mapping-Endpunkte. Jeder Eintrag
// hat einen eigenen ETag (kein Datei-ETag wie in den übrigen Listen).
(function () {
  "use strict";

  const API = "/api/v1/library/artists/genre-mappings";
  const { panel, esc, mobileLine, wide, wideHead, field, chipField } = ccList;
  const url = (artist, extra = "") => `/api/v1/library/artists/${encodeURIComponent(artist)}/genre-mapping${extra}`;
  const primaries = (data) => [...new Set(data.entries.map((e) => e.primary))].sort((a, b) => a.localeCompare(b, "de"));

  const list = ccList.create({
    content: "artist-genres-content", refresh: "artist-genres-refresh", title: "Artist-Genres", api: API, showAll: true,
    note: "Änderungen wirken nach einem Bot-Neustart auf neue Downloads. Bereits getaggte Dateien bleiben unverändert.",
    items: (data) => (data.sorted ||= [...data.entries].sort((a, b) => a.key.localeCompare(b.key, "de"))),
    key: (item) => item.key,
    search: (item) => [item.key, item.primary, ...item.secondary, item.description || ""].join(" "),
    unit: "Artists",
    letter: (item) => item.key,
    // Die häufigsten Genres als Knöpfe, alle übrigen im Auswahlfeld.
    exclusive: true,
    pills: {
      options: (data) => [
        ...primaries(data).map((p) => [p, data.entries.filter((e) => e.primary === p).length]).sort((a, b) => b[1] - a[1])
          .slice(0, 4).map(([p]) => [`p:${p}`, p]),
        ...(data.entries.some((e) => !e.secondary.length) ? [["none", "Ohne Secondary", "yellow"]] : []),
      ],
      test: (item, value) => (value === "none" ? !item.secondary.length : value === `p:${item.primary}`),
    },
    filters: [{
      id: "primary", label: "Genre", options: (data) => primaries(data).map((p) => [p, p]),
      test: (item, value) => item.primary === value,
    }],
    head: ["<th>Artist</th>", wideHead("Primary"), wideHead("Secondary")],
    row: (item) => [
      `<td class="text-break"><strong${item.description ? ` title="${esc(item.description)}"` : ""}>${esc(item.key)}</strong>
        ${mobileLine(esc([item.primary, ...item.secondary].join(" · ")))}</td>`,
      wide(`<span class="text-teal">${esc(item.primary)}</span>`, "text-nowrap"),
      wide(`<span class="text-secondary">${esc(item.secondary.join(" · "))}</span>`),
    ],
    actions: () => [{ id: "edit", icon: "edit", label: "Bearbeiten" }],
    create: { label: "Artist hinzufügen", run: () => openEditor(null) },
    onAction: (_action, item) => openEditor(item),
    emptyText: "Du kannst einen neuen Artist hinzufügen.",
  });

  function openEditor(item, notice) {
    const secondary = chipField({
      id: "ag-secondary", label: "Secondary-Genres", items: item?.secondary, max: 20,
      placeholder: "Genre hinzufügen", taken: () => [panel.value("ag-primary")],
    });
    panel.open({
      sub: "Artist-Genres", title: item ? item.key : "Artist hinzufügen", notice, fields: [secondary],
      html: field({ id: "ag-name", label: "Artist", value: item?.key, readonly: !!item })
        + field({ id: "ag-primary", label: "Primary-Genre", value: item?.primary }) + secondary.html()
        + `<div><label class="form-label" for="ag-description">Beschreibung</label>
          <textarea class="form-control" id="ag-description" rows="3" maxlength="1000">${esc(item?.description || "")}</textarea></div>`,
      save: () => save(item, secondary.items),
      remove: item && { label: "Löschen", run: () => remove(item) },
    });
  }

  async function save(item, secondary) {
    const name = panel.value("ag-name");
    const primary = panel.value("ag-primary");
    if (!name || !primary) {
      ccToast("warning", "Angaben fehlen", "Artist und Primary-Genre sind erforderlich.");
      return;
    }
    const body = { primary, secondary, description: panel.value("ag-description") };
    panel.setBusy(true);
    let etag = item?.etag;
    try {
      if (!item) {
        const current = await ccApi("GET", url(name));
        if (current.exists) {
          ccToast("warning", "Artist existiert bereits", "Bitte den vorhandenen Eintrag bearbeiten.");
          return;
        }
        etag = current.etag;
      }
      const preview = await ccApi("POST", url(name, "/preview"), body);
      if (preview.warnings?.length && !(await ccConfirm({
        title: "Hinweise zur Genre-Zuordnung", text: preview.warnings.join(" "), confirmLabel: "Trotzdem speichern",
      }))) return;
    } catch (err) {
      if (err.status !== 401) ccToast("error", "Speichern fehlgeschlagen", err.message);
      return;
    } finally {
      panel.setBusy(false);
    }
    // Der ETag stammt vom Öffnen, nicht aus der Vorschau: Sonst überschriebe das
    // Speichern eine Änderung, die während der Bearbeitung dazugekommen ist.
    list.mutate(() => ccApi("PUT", url(name), { ...body, etag }),
      { ok: "Artist-Genre gespeichert", fail: "Speichern fehlgeschlagen", reopen: reopen(name) });
  }

  // Nach einem Änderungskonflikt: aktuellen Stand im Panel zeigen.
  const reopen = (key) => (text) => { const fresh = list.find(key); if (fresh) openEditor(fresh, text); else panel.close(); };

  async function remove(item) {
    const accepted = await ccConfirm({
      title: "Artist wirklich löschen?",
      text: `Die manuelle Genre-Zuordnung für „${item.key}“ wird aus artist_genre.yaml entfernt. Bereits getaggte Dateien bleiben unverändert.`,
      confirmLabel: "Artist löschen", danger: true,
    });
    if (!accepted) return;
    // Der ETag aus der Liste schützt vor dem Löschen eines inzwischen geänderten Eintrags.
    list.mutate(() => ccApi("DELETE", url(item.key), { etag: item.etag }),
      { ok: "Artist gelöscht", fail: "Löschen fehlgeschlagen", reopen: reopen(item.key) });
  }
})();
