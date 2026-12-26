// control_center/static/pages/artist_genres.js
// Genre-Verwaltung › Artist-Genres: mapping/artist_genre.yaml verwalten.
// Verwendet ausschließlich die bestehenden Genre-Mapping-Endpunkte. Jeder Eintrag
// hat einen eigenen ETag (kein Datei-ETag wie in den übrigen Listen). Status, Hinweise
// und Herkunft berechnet das Backend; bekannte Artists ohne Eintrag kommen getrennt
// (`unmapped`) und zeigen nie gelernte Genres als Zuordnung.
(function () {
  "use strict";

  const API = "/api/v1/library/artists/genre-mappings";
  const { panel, esc, fmt, field, chipField } = ccList;
  const MAX_TAGS = 2;
  // Kürzere Texte passen in zwei Zeilen und brauchen kein Aufklappen.
  const SHORT_TEXT = 80;
  const url = (artist, extra = "") => `/api/v1/library/artists/${encodeURIComponent(artist)}/genre-mapping${extra}`;

  const STATUS = { ok: ["ok", "OK"], info: ["neutral", "Hinweis"], warning: ["warn", "Warnung"], error: ["error", "Fehler"] };
  const SOURCES = {
    manual: ["Manuelle Zuordnung", ""],
    "known-artists": ["Known Artists", "/artist-identity/known-artists"],
    overrides: ["Artist Overrides", "/artist-identity/artist-overrides"],
    "case-preserve": ["Case Preserve", "/artist-identity/case-preserve"],
    "auto-learn": ["Auto Learn", "/auto-learn/learn-genre"],
    "auto-learn-alias": ["Auto Learn (Alias)", "/auto-learn/artist-aliases"],
  };

  const issues = (item) => item.issues || [];
  const hasConflict = (item) => issues(item).some((issue) => issue.conflict);
  const statusBadge = (item) => (hasConflict(item)
    ? ccStatusBadge("error", "Konflikt")
    : ccStatusBadge(...(STATUS[item.status] || STATUS.info)));
  // Sortierungen: Nach Artist stehen Konflikte als „Zu klären“ vor A–Z.
  const byKey = (a, b) => a.key.localeCompare(b.key, "de");
  const byArtist = (a, b) => hasConflict(b) - hasConflict(a) || byKey(a, b);
  const byPrimary = (a, b) => !a.primary - !b.primary || (a.primary || "").localeCompare(b.primary || "", "de") || byKey(a, b);
  const rank = (item) => (hasConflict(item) ? 0 : { error: 1, warning: 2, info: 3, ok: 4 }[item.status] ?? 3);
  const byStatus = (a, b) => rank(a) - rank(b) || byKey(a, b);
  const applicable = (issue) => !!issue.replacement;
  const applyButton = (item, index, text) => `<button type="button" class="btn btn-sm py-0" data-list-action="apply" data-key="${esc(item.key)}"
    data-index="${index}">${ccIcon("check", "icon-sm me-1")}${text}</button>`;
  const issueHtml = (item) => (issue, index) => {
    const tone = issue.conflict ? "text-red" : { error: "text-red", warning: "text-yellow", info: "text-secondary" }[issue.severity] || "";
    const apply = applicable(issue) ? applyButton(item, index, "Übernehmen") : "";
    return `<div class="small d-flex flex-wrap align-items-center gap-2 mb-1 ${tone}"><span>${ccIcon(issue.severity === "info" ? "info" : "alert", "icon-sm me-1")}${esc(issue.message)}</span>${apply}</div>`;
  };
  // Alle Hinweise eines Artists, bei mehreren ersetzbaren mit einem gemeinsamen Knopf.
  const issuesHtml = (item) => {
    const count = issues(item).filter(applicable).length;
    return issues(item).map(issueHtml(item)).join("") + (count > 1 ? applyButton(item, "all", `Alle ${fmt(count)} übernehmen`) : "");
  };
  // Mit Hinweisen ist der Status ein Knopf: Die Texte klappen unter der Zeile auf.
  const statusCell = (item) => (issues(item).length
    ? `<button type="button" class="cc-ag-status-button" data-list-action="details" data-key="${esc(item.key)}" aria-expanded="${open.has(item.key)}"
        aria-label="${esc(item.display_name || item.key)}: Hinweise zum Status">${statusBadge(item)}${ccIcon("chevron-down", "icon-sm")}</button>`
    : statusBadge(item));
  // Spiegel des Aufklapp-Zustands der Liste, nur für aria-expanded.
  const open = new Set();
  // Jede Bezeichnung nur einmal zeigen; gespeichert wird unverändert.
  const tags = (item) => [...new Set(item.secondary)].filter((name) => name !== item.primary);

  function rows(data) {
    if (!data.rows) {
      const manual = data.entries.map((item) => ({ ...item, manual: true }));
      const open = (data.unmapped || []).map((item) => ({ ...item, manual: false, primary: "", secondary: [], description: "" }));
      data.rows = [...manual, ...open];
    }
    return data.rows;
  }

  const muted = (text) => `<span class="text-secondary fst-italic">${text}</span>`;

  function descriptionHtml(item) {
    if (!item.manual) return muted("Keine manuelle Zuordnung");
    if (item.description_missing || !item.description) return muted("Keine Beschreibung");
    if (item.description.length <= SHORT_TEXT) return esc(item.description);
    return `<button type="button" class="cc-ag-more" data-list-action="expand" data-key="${esc(item.key)}" aria-expanded="false"
      title="Ganze Beschreibung ein- oder ausblenden"><span class="cc-ag-clamp">${esc(item.description)}</span>${ccIcon("chevron-down", "icon-sm")}</button>`;
  }

  function tagsHtml(item) {
    const all = tags(item);
    const more = all.length - MAX_TAGS;
    return all.map((name, index) => `<span class="badge bg-secondary-lt${index >= MAX_TAGS ? " cc-ag-extra" : ""}">${esc(name)}</span>`).join("")
      + (more > 0 ? `<button type="button" class="badge bg-teal-lt border-0 cc-ag-count" data-list-action="expand" data-key="${esc(item.key)}"
        aria-expanded="false" title="${esc(all.slice(MAX_TAGS).join(", "))}" aria-label="${fmt(more)} weitere Genres anzeigen">+${fmt(more)}</button>` : "")
      || muted("–");
  }

  const findings = window.ccDecisionDialog?.watch({ checks: /^(auto_learned_|artist_genre_)/, list: () => list });

  const list = ccList.create({
    content: "artist-genres-content", refresh: "artist-genres-refresh", title: "Artist-Genres", api: API, showAll: true,
    note: "Änderungen wirken nach einem Bot-Neustart auf neue Downloads. Bereits getaggte Dateien bleiben unverändert.",
    items: rows,
    key: (item) => item.key,
    search: (item) => [item.key, item.display_name, item.primary, ...item.secondary, item.description, ...(item.spellings || [])].join(" "),
    unit: "Artists", searchHint: "Artist, Genre, Text …",
    letter: (item) => item.key,
    pinned: hasConflict,
    sorts: [["artist", "Artist", byArtist], ["primary", "Primary-Genre", byPrimary], ["status", "Status", byStatus]],
    slashSearch: true,
    pills: {
      initial: "manual",
      options: () => [
        ["manual", "Manuelle Zuordnung", "", "Artists mit Eintrag in artist_genre.yaml"],
        ["ok", "OK", "", "Zuordnung ohne Auffälligkeit"],
        ["warning", "Warnungen", "yellow", "Bitte prüfen: Genre unbekannt oder doppelt, offener Widerspruch, Primary fehlt oder Artist doppelt eingetragen"],
        ["conflict", "Konflikte", "red", "Quellen widersprechen sich oder der Artist ist doppelt eingetragen"],
        ["info", "Hinweise", "", "Kein Fehler: Genre ist nur ein Alias, Beschreibung fehlt oder keine manuelle Zuordnung vorhanden"],
        ["description", "Beschreibung fehlt", "", "Manuelle Zuordnung ohne Beschreibung"],
        ["primary", "Primary fehlt", "", "Kein Primary-Genre, einschließlich bekannter Artists ohne manuelle Zuordnung"],
      ],
      test: (item, value) => ({
        manual: item.manual, conflict: hasConflict(item), primary: !item.primary,
        description: item.manual && (item.description_missing || !item.description),
        warning: item.status === "warning" || item.status === "error",
      }[value] ?? item.status === value),
    },
    filters: [{
      id: "primary", label: "Primary", test: (item, value) => item.primary === value,
      options: (data) => [...new Set(data.entries.map((e) => e.primary).filter(Boolean))].sort((a, b) => a.localeCompare(b, "de")).map((p) => [p, p]),
    }],
    notice: (data) => (data.source_errors?.length ? `<div class="alert alert-warning" role="alert">${ccIcon("alert", "me-2")}Nicht auswertbar:
      ${esc(data.source_errors.join(", "))}. Status und Herkunft sind deshalb unvollständig.</div>` : "")
      + (window.ccAliasBulk?.notice(data) || ""),
    tableClass: "cc-ag-table",
    head: ["Artist", "Primary-Genre", "Secondary-Genres", "Beschreibung", "Status"].map((label) => `<th>${label}</th>`),
    rowClass: (item) => (hasConflict(item) ? "cc-list-todo cc-list-conflict" : ["warning", "error"].includes(item.status) ? "cc-list-todo" : ""),
    detail: issuesHtml,
    onDetails: (key, shown) => { if (shown) open.add(key); else open.delete(key); },
    row: (item) => [
      `<td class="cc-ag-name"><button type="button" class="cc-ag-open-button" data-list-action="edit" data-key="${esc(item.key)}">${esc(item.display_name || item.key)}</button></td>`,
      `<td class="cc-ag-primary">${item.primary ? `<strong class="text-teal">${esc(item.primary)}</strong>` : muted("fehlt")}</td>`,
      `<td class="cc-ag-secondary"><div class="d-flex flex-wrap gap-1">${tagsHtml(item)}</div></td>`,
      `<td class="cc-ag-description small">${descriptionHtml(item)}</td>`,
      `<td class="cc-ag-status">${statusCell(item)}</td>`,
    ],
    actions: (item) => [
      ...(findings?.actions([item.key]) || []),
      { id: "artist", icon: "users", label: "Artist-Details" },
      item.manual ? { id: "edit", icon: "edit", label: "Bearbeiten" } : { id: "edit", icon: "plus", label: "Zuordnung anlegen" },
    ],
    create: { label: "Artist hinzufügen", run: () => openEditor(null) },
    // `openEditor` nimmt als zweiten Wert einen Hinweistext, deshalb ohne den Knopf.
    onAction: (action, item, button) => ({ edit: (entry) => openEditor(entry), artist: openArtist, recheck, apply, decide: (entry) => findings.open([entry.key]) })[action](item, button),
    emptyText: "Du kannst einen neuen Artist hinzufügen.",
  });

  window.ccAliasBulk?.init(list);

  const openArtist = (item) => window.ccArtistDetail?.open(item.key, { onChange: list.load });

  // ── Seitenpanel ────────────────────────────────────────────────────────

  function statusHtml(item) {
    return `<div class="mb-3"><div class="d-flex align-items-center gap-2 mb-1">${statusBadge(item)}
        <button type="button" class="btn btn-sm ms-auto" data-list-action="recheck" data-key="${esc(item.key)}">${ccIcon("scan", "icon-sm me-1")}Konsistenz prüfen</button></div>
      ${issuesHtml(item)}</div>`;
  }

  function sourcesHtml(item) {
    const entry = (source) => {
      const id = source.filename === "auto_learned_artist_aliases.json" ? "auto-learn-alias" : source.source;
      const [label, page] = SOURCES[id] || [source.source, ""];
      return `<div class="list-group-item px-0 py-2"><div class="d-flex align-items-center gap-2"><strong>${esc(label)}</strong>
          ${page ? `<a class="ms-auto small" href="${esc(apiUrl(`${page}?q=${encodeURIComponent(source.name)}`))}">Eintrag öffnen</a>` : ""}</div>
        <div class="small text-break">${esc(source.name)} <span class="text-secondary">${esc(source.detail)}</span></div>
        <div class="text-secondary small">${esc(source.filename)}</div></div>`;
    };
    const spellings = item.spellings || [];
    return `<div class="list-group list-group-flush">${(item.sources || []).map(entry).join("") || muted("Keine Quelle")}</div>
      <h4 class="mt-3">Erkannte Schreibweisen</h4>
      <div class="cc-list-chips">${spellings.map((name) => `<span class="badge bg-secondary-lt">${esc(name)}</span>`).join("") || muted("Keine")}</div>`;
  }

  // Meldung direkt unter einem Pflichtfeld; leer bleibt sie unsichtbar.
  const errorSlot = (id) => `<div class="cc-field-error" id="${id}-error" role="alert"></div>`;

  function requireField(id, label) {
    const missing = !panel.value(id);
    const input = document.getElementById(id);
    input?.classList.toggle("is-invalid", missing);
    input?.setAttribute("aria-invalid", String(missing));
    input?.setAttribute("aria-describedby", `${id}-error`);
    document.getElementById(`${id}-error`).textContent = missing ? `${label} ist erforderlich.` : "";
    return !missing;
  }

  function openEditor(item, notice) {
    const existing = item?.manual;
    const options = `<datalist id="ag-genres">${(list.data.known_genres || []).map((name) => `<option value="${esc(name)}"></option>`).join("")}</datalist>`;
    const secondary = chipField({
      id: "ag-secondary", label: "Secondary-Genres", items: item?.secondary, max: 20, list: "ag-genres",
      placeholder: "Genre hinzufügen", taken: () => [panel.value("ag-primary")],
    });
    const form = `${item ? statusHtml(item) : ""}<h4>Artist-Informationen</h4>`
      + field({ id: "ag-name", label: "Artist", value: item?.key, readonly: !!item }) + errorSlot("ag-name")
      + `<div class="mb-3"><label class="form-label" for="ag-description">Beschreibung</label>
          <textarea class="form-control" id="ag-description" rows="6" maxlength="1000">${esc(item?.description || "")}</textarea></div>
        <h4>Genre-Zuordnungen</h4>`
      + field({ id: "ag-primary", label: "Primary-Genre", value: item?.primary, list: "ag-genres" }) + errorSlot("ag-primary") + secondary.html() + options;
    const tab = (id, label, active) => `<li class="nav-item" role="presentation"><button type="button" class="nav-link${active ? " active" : ""}" role="tab"
      data-bs-toggle="tab" data-bs-target="#${id}" aria-controls="${id}" aria-selected="${!!active}">${label}</button></li>`;
    panel.open({
      sub: "Artist-Genres", title: item ? item.display_name || item.key : "Artist hinzufügen", notice, fields: [secondary],
      html: item ? `<ul class="nav nav-tabs cc-area-tabs mb-3" role="tablist">${tab("ag-tab-details", "Details", true)}${tab("ag-tab-sources", `Verwendung (${fmt((item.sources || []).length)})`)}</ul>
        <div class="tab-content"><div class="tab-pane active show" id="ag-tab-details" role="tabpanel">${form}</div>
          <div class="tab-pane" id="ag-tab-sources" role="tabpanel">${sourcesHtml(item)}</div></div>` : form,
      save: () => save(existing ? item : null, secondary.items),
      // Einen Eintrag ohne Primary-Genre löscht das Backend nicht; er lässt sich nur vervollständigen.
      remove: existing && item.primary ? { label: "Löschen", run: () => remove(item) } : undefined,
    });
  }

  // Status neu berechnen lassen und den aktuellen Stand im Panel zeigen.
  async function recheck(item) {
    if (panel.dirty()) { ccToast("warning", "Ungespeicherte Änderungen", "Die Prüfung gilt für den gespeicherten Stand. Bitte zuerst speichern."); return; }
    if (!(await list.load())) {
      ccToast("error", "Prüfung fehlgeschlagen", "Der aktuelle Stand konnte nicht geladen werden.");
      return;
    }
    const fresh = list.find(item.key);
    if (!fresh) { panel.close(); return; }
    openEditor(fresh);
    ccToast("ok", "Konsistenz geprüft", issues(fresh).length ? `${fmt(issues(fresh).length)} Hinweis(e) gefunden.` : "Keine Auffälligkeiten.");
  }

  // Genre-Namen nach dem Übernehmen: ersetzt, ohne Doppelte und ohne das Primary-Genre.
  function replaced(item, chosen) {
    const swap = (name, role) => chosen.find((i) => i.role === role && i.value === name)?.replacement ?? name;
    const primary = swap(item.primary, "primary");
    const seen = new Set([primary.toLowerCase()]);
    const secondary = item.secondary.map((name) => swap(name, "secondary"))
      .filter((name) => !seen.has(name.toLowerCase()) && seen.add(name.toLowerCase()));
    return { primary, secondary, description: item.description || "" };
  }

  // Hinweis direkt übernehmen: dieselbe Vorschau, Bestätigung und ETag-Prüfung wie beim Speichern.
  async function apply(item, button) {
    if (panel.current && panel.dirty()) { ccToast("warning", "Ungespeicherte Änderungen", "Bitte zuerst speichern."); return; }
    const index = button.dataset.index;
    const chosen = (index === "all" ? issues(item) : [issues(item)[Number(index)]]).filter((i) => i && applicable(i));
    if (chosen.length) await confirmAndWrite(item, item.key, replaced(item, chosen), item.etag);
  }

  async function save(item, secondary) {
    const name = panel.value("ag-name");
    const primary = panel.value("ag-primary");
    // Beide prüfen, damit beide Meldungen gleichzeitig erscheinen.
    const complete = [requireField("ag-name", "Artist"), requireField("ag-primary", "Primary-Genre")].every(Boolean);
    if (!complete) return;
    const body = { primary, secondary: [...secondary], description: panel.value("ag-description") };
    await confirmAndWrite(item, name, body, item?.etag);
  }

  async function confirmAndWrite(item, name, body, openedEtag) {
    panel.setBusy(true);
    let etag = openedEtag;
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
      if (item && preview.change === "unchanged") {
        ccToast("ok", "Nichts zu ändern", "Der Eintrag ist bereits so gespeichert.");
        return;
      }
      if (!(await ccConfirm({
        title: `${name}: Änderung speichern?`, text: ccList.genreChangeText(item, body, preview),
        confirmLabel: preview.warnings?.length ? "Trotzdem speichern" : "Speichern",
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
    const reason = await ccPrompt({
      title: "Artist wirklich löschen?", label: "Begründung", required: true,
      text: `Die manuelle Genre-Zuordnung für „${item.key}“ wird aus artist_genre.yaml entfernt. Bereits getaggte Dateien bleiben unverändert.`,
      confirmLabel: "Artist löschen", danger: true,
    });
    if (reason === null) return;
    // Der ETag aus der Liste schützt vor dem Löschen eines inzwischen geänderten Eintrags.
    list.mutate(() => ccApi("DELETE", url(item.key), { etag: item.etag, reason }),
      { ok: "Artist gelöscht", fail: "Löschen fehlgeschlagen", reopen: reopen(item.key) });
  }
})();
