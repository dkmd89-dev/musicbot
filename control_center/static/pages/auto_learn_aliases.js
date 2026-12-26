// control_center/static/pages/auto_learn_aliases.js
// Auto Learn › Artist Aliases: auto_learned_artist_aliases.json verwalten.
// Alle Schreibzugriffe laufen über /api/v1/admin/auto-learn/artist-aliases.
// Manuelle Zuordnungen (artist_overrides, known_artists) werden nie verändert;
// das Backend lehnt kollidierende Aliase ab und markiert Auffälligkeiten.
(function () {
  "use strict";

  const API = "/api/v1/admin/auto-learn/artist-aliases";
  const { panel, esc, mobileLine, wide, wideHead, field } = ccList;

  const WARNINGS = {
    self_alias: "Alias zeigt auf sich selbst (wird zur Laufzeit ignoriert)",
    raw_in_overrides: "Name steht auch in artist_overrides.json (manuell hat Vorrang)",
    raw_in_known_artists: "Name steht auch in known_artists.yaml (manuell hat Vorrang)",
    canonical_is_alias: "Ziel ist selbst ein Alias (Kette)",
    raw_is_target: "Name ist Ziel eines anderen Alias (Kette)",
  };

  const url = (raw) => `${API}?name=${encodeURIComponent(raw)}`;

  const list = ccList.create({
    content: "auto-learn-content", refresh: "auto-learn-refresh", title: "Artist Aliases", api: API,
    note: "Aliase wirken auf die Artist-Erkennung. Änderungen werden erst nach einem Bot-Neustart aktiv.",
    items: (data) => data.results,
    key: (item) => item.raw,
    search: (item) => `${item.raw} ${item.canonical}`,
    pills: {
      options: (data) => (data.results.some((item) => item.warnings.length) ? [["warning", "Mit Hinweis", "yellow"]] : []),
      test: (item) => item.warnings.length > 0,
    },
    groups: {
      options: [["warning", "Mit Hinweis – bitte prüfen", "yellow"], ["ok", "Ohne Hinweis", "secondary"]],
      of: (item) => (item.warnings.length ? "warning" : "ok"),
    },
    sorts: [["raw", "Alias", ccList.byText((item) => item.raw)], ["canonical", "Ziel", ccList.byText((item) => item.canonical)]],
    pageSizes: [25, 50, 100],
    slashSearch: true,
    searchHint: "Aliase durchsuchen (/)",
    notice: nextStep,
    head: ["<th>Alias</th>", wideHead("Kanonischer Artist")],
    row: (item) => [
      `<td class="text-break"><strong>${esc(item.raw)}</strong>${mobileLine(`→ ${esc(item.canonical)}`)}
        ${item.warnings.map((w) => `<div class="text-warning small">${ccIcon("alert", "icon-sm me-1")}${esc(WARNINGS[w] || w)}</div>`).join("")}</td>`,
      wide(esc(item.canonical)),
    ],
    actions: () => [{ id: "edit", icon: "edit", label: "Bearbeiten" }],
    create: { label: "Neuer Alias", run: () => openEditor(null) },
    onAction: (_action, item) => openEditor(item),
    emptyText: "Es wurden noch keine Aliase erlernt oder angelegt.",
  });

  function nextStep(data) {
    const item = data.results.find((entry) => entry.warnings.length);
    if (!item) return "";
    return ccList.nextStep({
      title: `${item.raw} → ${item.canonical}`, text: WARNINGS[item.warnings[0]] || item.warnings[0],
      action: "edit", label: "Alias prüfen", key: item.raw,
    });
  }

  function openEditor(item, notice) {
    panel.open({
      sub: "Artist Aliases", title: item ? item.raw : "Neuer Alias", notice,
      html: field({ id: "alias-raw", label: "Alias (Rohname)", value: item?.raw, readonly: !!item })
        + field({ id: "alias-canonical", label: "Kanonischer Artist", value: item?.canonical }) + (item ? "<div data-usage></div>" : ""),
      save: () => save(item),
      remove: item && { label: "Löschen", run: () => removeAlias(item) },
    });
    if (item) window.ccArtistDetail?.showUsage(item.canonical);
  }

  function save(item) {
    const raw = panel.value("alias-raw");
    const canonical = panel.value("alias-canonical");
    if (!raw || !canonical) {
      ccToast("warning", "Angaben fehlen", "Bitte Alias und kanonischen Artist eintragen.");
      return;
    }
    list.mutate(() => (item
      ? ccApi("PUT", url(item.raw), { canonical, expected_etag: list.data.etag })
      : ccApi("POST", API, { raw, canonical, expected_etag: list.data.etag })), {
      ok: item ? "Alias gespeichert" : "Alias angelegt", fail: "Speichern fehlgeschlagen",
      reopen: reopen(item),
    });
  }

  // Nach einem Änderungskonflikt: aktuellen Stand im Panel zeigen.
  const reopen = (item) => (notice) => {
    const fresh = item && list.find(item.raw);
    if (fresh || !item) openEditor(fresh, notice); else panel.close();
  };

  async function removeAlias(item) {
    const reason = await ccPrompt({
      title: "Alias löschen?", label: "Begründung", required: true,
      text: `Der Alias „${item.raw}“ wird aus auto_learned_artist_aliases.json entfernt (ein Backup wird angelegt). Die Änderung wirkt nach dem nächsten Bot-Neustart.`,
      confirmLabel: "Löschen", danger: true,
    });
    if (reason === null) return;
    list.mutate(() => ccApi("DELETE", `${url(item.raw)}&expected_etag=${encodeURIComponent(list.data.etag)}`, { reason }),
      { ok: "Alias gelöscht", fail: "Löschen fehlgeschlagen", reopen: reopen(item) });
  }
})();
