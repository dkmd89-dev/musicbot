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
    content: "artist-genres-content", refresh: "artist-genres-refresh", title: "Artist-Genres", api: API,
    note: "Änderungen wirken nach einem Bot-Neustart auf neue Downloads. Bereits getaggte Dateien bleiben unverändert.",
    items: (data) => (data.sorted ||= [...data.entries].sort((a, b) => a.key.localeCompare(b.key, "de"))),
    key: (item) => item.key,
    search: (item) => [item.key, item.primary, ...item.secondary, item.description || ""].join(" "),
    kpis: (data) => [
      ["Artists", data.entries.length],
      ["Primary-Genres", primaries(data).length],
      ["Ohne Secondary", data.entries.filter((e) => !e.secondary.length).length],
      ["Ohne Beschreibung", data.entries.filter((e) => !e.description).length],
    ],
    filters: [{
      id: "primary", label: "Primary", options: (data) => primaries(data).map((p) => [p, p]),
      test: (item, value) => item.primary === value,
    }],
    head: ["<th>Artist</th>", wideHead("Primary"), wideHead("Secondary")],
    row: (item) => [
      `<td class="text-break"><strong>${esc(item.key)}</strong>
        ${mobileLine(esc([item.primary, ...item.secondary].join(" · ")))}
        ${item.description ? `<div class="text-secondary small d-none d-lg-block cc-list-clamp" title="${esc(item.description)}">${esc(item.description)}</div>` : ""}</td>`,
      wide(esc(item.primary), "text-nowrap"),
      wide(ccTags(item.secondary)),
    ],
    actions: () => [
      { id: "edit", icon: "edit", label: "Bearbeiten" },
      { id: "delete", icon: "trash", label: "Löschen", tone: "danger" },
    ],
    create: { label: "Artist hinzufügen", run: () => openEditor(null) },
    onAction: (action, item) => (action === "edit" ? openEditor(item) : remove(item)),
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
    list.mutate(() => ccApi("PUT", url(name), { ...body, etag }), {
      ok: "Artist-Genre gespeichert", fail: "Speichern fehlgeschlagen",
      reopen: (text) => { const fresh = list.find(name); if (fresh) openEditor(fresh, text); else panel.close(); },
    });
  }

  async function remove(item) {
    const accepted = await ccConfirm({
      title: "Artist wirklich löschen?",
      text: `Die manuelle Genre-Zuordnung für „${item.key}“ wird aus artist_genre.yaml entfernt. Bereits getaggte Dateien bleiben unverändert.`,
      confirmLabel: "Artist löschen", danger: true,
    });
    if (!accepted) return;
    // Der ETag aus der Liste schützt vor dem Löschen eines inzwischen geänderten Eintrags.
    list.mutate(() => ccApi("DELETE", url(item.key), { etag: item.etag }),
      { ok: "Artist gelöscht", fail: "Löschen fehlgeschlagen" });
  }
})();
