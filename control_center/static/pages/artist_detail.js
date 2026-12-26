// control_center/static/pages/artist_detail.js
// Zentrale Artist-Detailansicht im gemeinsamen Seitenpanel (mapping_list.js).
// Gelesen wird ein Gesamtbild (GET …/mapping-checks/artist-profile), geschrieben
// ausschließlich über die bestehenden Endpunkte mit deren ETags. Drei Vorgänge
// bleiben getrennt: Bestätigen (Whitelist), Bearbeiten und Löschen.
(function () {
  "use strict";

  const PROFILE_API = "/api/v1/admin/mapping-checks/artist-profile";
  const CHECKS_API = "/api/v1/admin/mapping-checks/consistency";
  const LEARN_API = "/api/v1/admin/mapping-checks/learn-genre";
  const manualUrl = (artist, extra = "") => `/api/v1/library/artists/${encodeURIComponent(artist)}/genre-mapping${extra}`;
  const MAX_SECONDARY = 20;
  const { panel, esc, fmt, field, chipField, learnBadge } = ccList;

  const STATES = {
    open: ["warn", "Offen"],
    manual_priority: ["override", "Durch manuelle Priorität übersteuert"],
    confirmed: ["ok", "Bestätigt"],
  };
  const EFFECTIVE = {
    manual: ["ok", "Manuelles Mapping wirkt"],
    "auto-learn": ["ok", "Auto Learn wirkt"],
    none: ["neutral", "Keine Artist-Zuordnung"],
  };
  const SOURCES = {
    "artist_genre.yaml": ["Manuelles Mapping", "/artist-genres"],
    "known_artists.yaml": ["Known Artists", "/artist-identity/known-artists"],
    "artist_overrides.json": ["Artist Overrides", "/artist-identity/artist-overrides"],
    "case_preserve.yaml": ["Case Preserve", "/artist-identity/case-preserve"],
    "auto_learned_genre.json": ["Auto Learn", "/auto-learn/learn-genre"],
    "auto_learned_artist_aliases.json": ["Auto Learn (Alias)", "/auto-learn/artist-aliases"],
  };

  let profile = null;
  let artist = "";
  let onChange = null;
  let token = 0;  // verwirft überholte Antworten

  const genreLine = (entry) => esc([entry.primary, ...entry.secondary].filter(Boolean).join(" · ") || "–");
  const button = (action, icon, label, tone = "", extra = "") =>
    `<button type="button" class="btn btn-sm${tone ? ` btn-${tone}` : ""}" data-artist-action="${action}"${extra}>${ccIcon(icon, "icon-sm me-1")}${esc(label)}</button>`;
  const card = (title, badge, body, actions) => `<div class="card mb-3"><div class="card-header py-2 d-flex flex-wrap gap-2">
      <h4 class="card-title me-auto">${title}</h4>${badge}</div>
    <div class="card-body py-3">${body}${actions ? `<div class="btn-list mt-3">${actions}</div>` : ""}</div></div>`;
  const row = (label, value) => `<div class="datagrid-item"><div class="datagrid-title">${label}</div><div class="datagrid-content text-break">${value}</div></div>`;

  // Beide Zuordnungen vorhanden: Sie stehen nebeneinander im Vergleich, die Karten darunter
  // zeigen dann nur noch die Einzelheiten.
  const comparing = () => !!(profile.manual && profile.learned);
  const DRIFT = "auto_learned_vs_manual";
  const isDrift = (finding) => finding.check.startsWith("auto_learned_");

  const promoteButton = () => (profile.learned.confidence === "OBSERVED" ? button("promote", "check", "Als gelernt") : "");
  const deleteButton = () => button("delete-learned", "trash", "Auto Learn löschen", "outline-danger");

  function confirmButton(finding, index, keepsManual) {
    return finding.whitelisted
      ? button("unconfirm", "x", "Bestätigung zurücknehmen", "", ` data-index="${index}"`)
      : button("confirm", "check", keepsManual ? "Manuelles Mapping behalten" : "Als korrekt bestätigen", "primary", ` data-index="${index}"`);
  }

  function compareSide(title, entry, active, note, action) {
    return `<div class="col-12 col-sm-6 d-flex"><div class="card flex-fill${active ? " border-teal" : ""}"><div class="card-body p-3 d-flex flex-column">
        <div class="d-flex flex-wrap gap-2 mb-1"><span class="subheader me-auto">${title}</span>${active ? ccStatusBadge("ok", "Wirkt") : ccStatusBadge("neutral", note)}</div>
        <div class="h3 mb-0 text-break">${esc(entry.primary || "–")}</div>
        <div class="text-secondary small text-break mb-2">${esc(entry.secondary.join(" · ") || "Keine Secondary-Genres")}</div>
        <div class="mt-auto">${action}</div></div></div></div>`;
  }

  function compareBlock() {
    if (!comparing()) return "";
    const { manual, learned, effective, findings } = profile;
    const index = findings.findIndex((finding) => finding.check === DRIFT || isDrift(finding));
    const finding = findings[index];
    const actions = [
      finding ? confirmButton(finding, index, true) : "",
      learned.editable ? promoteButton() : "",
      learned.deletable ? deleteButton().replace('class="btn btn-sm', 'class="btn btn-sm ms-auto') : "",
    ].join("");
    return `<div class="mb-3"><div class="d-flex flex-wrap align-items-center gap-2 mb-2"><h4 class="mb-0 me-auto">Manuell und Auto Learn</h4>
        ${finding ? ccStatusBadge(...STATES[finding.state]) : ccStatusBadge("ok", "Kein Widerspruch")}</div>
      <div class="row g-2">
        ${compareSide("Manuelles Mapping", manual, effective.source === "manual", "Nicht wirksam",
          button("edit-manual", "edit", "Manuell bearbeiten"))}
        ${compareSide(`Auto Learn · ${esc(learned.confidence)}`, learned, effective.source === "auto-learn",
          effective.source === "manual" ? "Übersteuert" : "Noch nicht verwendet",
          learned.editable ? button("edit-learned", "edit", "Auto Learn bearbeiten") : '<span class="text-secondary small">Abgeschlossen, nur löschbar</span>')}
      </div>
      ${actions ? `<div class="d-flex flex-wrap gap-2 mt-2">${actions}</div>` : ""}</div>`;
  }

  const genreRows = (entry) => (comparing() ? ""
    : row("Primary", `<strong>${esc(entry.primary || "–")}</strong>`) + row("Secondary", esc(entry.secondary.join(" · ") || "–")));

  function manualCard() {
    const manual = profile.manual;
    if (comparing()) {
      return manual.description ? card("Beschreibung", "", `<p class="small mb-0">${esc(manual.description)}</p>`, "") : "";
    }
    const body = manual
      ? `<div class="datagrid">${genreRows(manual)}</div>
          ${manual.description ? `<p class="text-secondary small mt-2 mb-0">${esc(manual.description)}</p>` : ""}`
      : '<p class="text-secondary mb-0">Kein Eintrag in artist_genre.yaml.</p>';
    return card("Manuelles Mapping", ccStatusBadge(manual ? "ok" : "neutral", manual ? "Vorhanden" : "Nicht angelegt"),
      body, button("edit-manual", manual ? "edit" : "plus", manual ? "Manuell bearbeiten" : "Zuordnung anlegen"));
  }

  function history(entry) {
    const log = entry.observation_log || [];
    if (!log.length) return '<p class="text-secondary small mt-2 mb-0">Kein Lernverlauf gespeichert.</p>';
    return `<details class="small mt-2"><summary>Lernverlauf (${fmt(log.length)})</summary><ol class="mt-2 mb-0 ps-3">${log.map((item) =>
      `<li>${genreLine(item)}${item.source ? ` <span class="text-secondary">(${esc(item.source)})</span>` : ""}</li>`).join("")}</ol></details>`;
  }

  function learnedCard() {
    const entry = profile.learned;
    if (!entry) {
      return card("Auto Learn", ccStatusBadge("neutral", "Kein Eintrag"),
        '<p class="text-secondary mb-0">Für diesen Artist wurde nichts gelernt.</p>', "");
    }
    const body = `<div class="datagrid">${genreRows(entry)}
        ${row("Beobachtungen", `${esc(fmt(entry.observations))}×`)}
        ${row("Quelle", esc((entry.sources || []).join(", ") || "–"))}</div>
      ${entry.confidence === "OBSERVED" ? '<p class="text-secondary small mt-2 mb-0">OBSERVED verwendet der Bot noch nicht.</p>' : ""}
      ${entry.editable || comparing() ? "" : '<p class="text-secondary small mt-2 mb-0">CONFIRMED ist abgeschlossen: nicht änderbar, nur löschbar.</p>'}
      ${history(entry)}`;
    const actions = comparing() ? "" : [
      ...(entry.editable ? [button("edit-learned", "edit", "Auto Learn bearbeiten"), promoteButton()] : []),
      entry.deletable ? deleteButton() : "",
    ].join("");
    return card(comparing() ? "Lernverlauf" : "Auto Learn", learnBadge(entry.confidence), body, actions);
  }

  function findingCard(finding, index) {
    // Der Widerspruch zum manuellen Mapping wird oben im Vergleich entschieden.
    const decided = comparing() && isDrift(finding);
    const open = finding.state === "open";
    const hint = finding.guidance
      ? `<details class="small"${open ? " open" : ""}><summary class="mb-2">Handlungsempfehlung</summary>${ccList.guidanceHtml(finding)}</details>` : "";
    return card(esc(finding.label), ccStatusBadge(...STATES[finding.state]),
      `${hint && open ? "" : `<div class="text-break mb-2">${esc(finding.message)}</div>`}${hint}`,
      decided ? "" : confirmButton(finding, index, finding.check.startsWith("auto_learned_") && profile.manual));
  }

  // Fundstellen eines Artists in den Mapping-Dateien, mit Link zum Eintrag.
  function sourceList(entries, emptyText = "Keine Quelle") {
    const items = entries.map((source) => {
      const [label, page] = SOURCES[source.filename] || [source.filename, ""];
      return `<div class="list-group-item px-0 py-2"><div class="d-flex gap-2"><strong>${esc(label)}</strong>
          ${page ? `<a class="ms-auto small" href="${esc(apiUrl(`${page}?q=${encodeURIComponent(source.name)}`))}">Eintrag öffnen</a>` : ""}</div>
        <div class="small text-break">${esc(source.name)} <span class="text-secondary">${esc(source.detail)}</span></div></div>`;
    }).join("");
    return `<div class="list-group list-group-flush">${items || `<span class="text-secondary small">${emptyText}</span>`}</div>`;
  }

  // Abschnitt „Verwendung“ in den Panels der Auto-Learn-Listen: Er füllt das Element
  // [data-usage] des offenen Panels. Wurde das Panel inzwischen neu gezeichnet, hängt
  // das Element nicht mehr im Dokument und die späte Antwort bleibt unsichtbar.
  async function showUsage(name) {
    const slot = document.getElementById("list-panel-body")?.querySelector("[data-usage]");
    if (!slot) return;
    const heading = '<hr class="my-3"><h4>Verwendung</h4>';
    slot.innerHTML = `${heading}<p class="text-secondary small mb-0">Wird geladen …</p>`;
    try {
      const data = await ccApi("GET", `${PROFILE_API}?artist=${encodeURIComponent(name)}`);
      slot.innerHTML = `${heading}
        ${data.source_errors.length ? `<div class="alert alert-warning" role="alert">Nicht auswertbar: ${esc(data.source_errors.join(", "))}</div>` : ""}
        <div class="d-flex flex-wrap align-items-center gap-2 mb-2">${ccStatusBadge(...EFFECTIVE[data.effective.source])}
          ${data.effective.source === "none" ? "" : `<span class="text-break">${genreLine(data.effective)}</span>`}</div>
        ${sourceList(data.sources, "Kein Eintrag in den Artist-Mappings.")}`;
    } catch (err) {
      if (err.status !== 401) slot.innerHTML = `${heading}<p class="text-secondary small mb-0">Verwendung nicht ladbar: ${esc(err.message)}</p>`;
    }
  }

  function identity() {
    return card("Identität und Herkunft", "",
      `<div class="cc-list-chips mb-2">${profile.spellings.map((name) => `<span class="badge bg-secondary-lt">${esc(name)}</span>`).join("")
        || '<span class="text-secondary small">Keine weiteren Schreibweisen</span>'}</div>
       ${sourceList(profile.sources)}`, "");
  }

  function overviewHtml() {
    const effective = profile.effective;
    const issues = profile.issues.map((issue) => `<div class="small text-break">${ccIcon("info", "icon-sm me-1")}${esc(issue.message)}</div>`).join("");
    return `${profile.source_errors.length ? `<div class="alert alert-warning" role="alert">${ccIcon("alert", "me-2")}Nicht auswertbar: ${esc(profile.source_errors.join(", "))}</div>` : ""}
      <div class="mb-3"><div class="d-flex flex-wrap align-items-center gap-2">${ccStatusBadge(...EFFECTIVE[effective.source])}
        ${button("reload", "refresh", "Neu prüfen", "", ' aria-label="Stand neu prüfen"')}</div>
        <div class="mt-1">${comparing() ? "" : effective.source === "none"
          ? '<span class="text-secondary">Der Bot bestimmt das Genre aus den übrigen Quellen.</span>'
          : `<strong>${genreLine(effective)}</strong>`}</div>${issues}</div>
      ${compareBlock()}${profile.findings.map(findingCard).join("")}${manualCard()}${learnedCard()}${identity()}`;
  }

  function showOverview(notice) {
    panel.open({ sub: "Artist-Details", title: profile.display_name, notice, html: overviewHtml() });
  }

  const fetchProfile = () => ccApi("GET", `${PROFILE_API}?artist=${encodeURIComponent(artist)}`);

  // Lädt das Gesamtbild und zeigt die Übersicht; false, wenn das nicht ging.
  async function load(notice) {
    const mine = ++token;
    try {
      const data = await fetchProfile();
      if (mine !== token) return false;
      profile = data;
    } catch (err) {
      if (mine === token && err.status !== 401) ccToast("error", "Artist nicht ladbar", err.message);
      return false;
    }
    showOverview(notice);
    return true;
  }

  async function open(name, options) {
    artist = name;
    onChange = options?.onChange || null;
    return load();
  }

  // Ein Schreibvorgang: Erfolg meldet erst die Antwort. Danach werden Panel und Liste neu geladen.
  async function write(request, ok, fail) {
    if (panel.busy) return;
    panel.setBusy(true);
    try {
      const result = await request();
      ccToast("ok", ok, result?.message || "Gespeichert.");
    } catch (err) {
      panel.setBusy(false);
      if (err.status === 401) return;
      if (err.status === 409) {
        ccToast("warning", "Änderungskonflikt", "Die Daten wurden zwischenzeitlich geändert. Es wurde nichts überschrieben.");
        await load("Die Daten wurden zwischenzeitlich geändert. Hier steht der aktuelle Stand; deine Eingabe wurde nicht gespeichert.");
        onChange?.();
      } else {
        ccToast("error", fail, err.message || "Unbekannter Fehler");
      }
      return;
    }
    await load();
    onChange?.();
  }

  // ── Bearbeiten ─────────────────────────────────────────────────────────

  const backButton = () => `<div class="mb-3">${button("back", "arrow-up", "Zurück zur Übersicht")}</div>`;

  function editForm({ sub, values, datalist, save }) {
    const secondary = chipField({
      id: "artist-secondary", label: "Secondary-Genres", items: values.secondary, max: MAX_SECONDARY,
      placeholder: "Genre hinzufügen", list: "artist-genres-known", taken: () => [panel.value("artist-primary")],
    });
    panel.open({
      sub, title: profile.display_name, fields: [secondary], saveLabel: "Vorschau und speichern",
      html: backButton()
        + field({ id: "artist-primary", label: "Primary-Genre", value: values.primary, list: "artist-genres-known" })
        + secondary.html()
        + (values.description === undefined ? "" : `<div class="mb-3"><label class="form-label" for="artist-description">Beschreibung</label>
            <textarea class="form-control" id="artist-description" rows="4" maxlength="1000">${esc(values.description)}</textarea></div>`)
        + `<datalist id="artist-genres-known">${datalist.map((name) => `<option value="${esc(name)}"></option>`).join("")}</datalist>`,
      save: () => {
        const primary = panel.value("artist-primary");
        if (!primary) { ccToast("warning", "Primary-Genre fehlt", "Bitte ein primäres Genre eintragen."); return; }
        save(primary, [...secondary.items]);
      },
    });
  }

  function editManual() {
    const manual = profile.manual;
    const name = manual?.key || profile.artist;
    const etag = profile.manual_etag;
    editForm({
      sub: manual ? "Manuelles Mapping bearbeiten" : "Manuelles Mapping anlegen",
      values: { primary: manual?.primary || "", secondary: manual?.secondary || [], description: manual?.description || "" },
      datalist: profile.known_genres,
      save: async (primary, secondary) => {
        const body = { primary, secondary, description: panel.value("artist-description") };
        let preview;
        try {
          preview = await ccApi("POST", manualUrl(name, "/preview"), body);
        } catch (err) {
          if (err.status !== 401) ccToast("error", "Vorschau fehlgeschlagen", err.message);
          return;
        }
        if (manual && preview.change === "unchanged") {
          ccToast("ok", "Nichts zu ändern", "Der Eintrag ist bereits so gespeichert.");
          return;
        }
        if (!(await ccConfirm({
          title: `${name}: Änderung speichern?`, text: ccList.genreChangeText(manual, body, preview),
          confirmLabel: preview.warnings?.length ? "Trotzdem speichern" : "Speichern",
        }))) return;
        // ETag vom Öffnen: eine Änderung während der Bearbeitung wird nicht überschrieben.
        write(() => ccApi("PUT", manualUrl(name), { ...body, etag }), "Manuelles Mapping gespeichert", "Speichern fehlgeschlagen");
      },
    });
  }

  function editLearned() {
    const entry = profile.learned;
    const etag = profile.learned_etag;
    editForm({
      sub: `Auto Learn bearbeiten · ${entry.confidence}`, values: entry, datalist: profile.known_genres,
      save: async (primary, secondary) => {
        const lines = [
          `Vorher: ${[entry.primary, ...entry.secondary].filter(Boolean).join(", ") || "–"}`,
          `Nachher: ${[primary, ...secondary].join(", ")}`,
          "Geschrieben wird nur auto_learned_genre.json.",
          profile.manual ? "Das manuelle Mapping behält Vorrang." : "",
        ];
        if (!(await ccConfirm({ title: `${entry.artist}: Auto Learn speichern?`, text: lines.filter(Boolean).join("\n"), confirmLabel: "Speichern" }))) return;
        write(() => ccApi("PUT", `${LEARN_API}/${encodeURIComponent(entry.artist)}`, { primary, secondary, expected_etag: etag }),
          "Auto Learn gespeichert", "Speichern fehlgeschlagen");
      },
    });
  }

  // ── Löschen und Entscheidungen ─────────────────────────────────────────

  // Vorschau der Löschung und Pflichtbegründung. Der ETag gehört zum angezeigten Stand.
  async function confirmDelete(data) {
    const entry = data.learned;
    const manual = data.manual;
    const points = [
      `Datensatz: „${esc(entry.artist)}“ (${esc(entry.confidence)}) in auto_learned_genre.json mit ${genreLine(entry)}.`,
      `Gelöscht werden auch ${fmt(entry.observations)} Beobachtung(en), der Lernverlauf und manuelle Korrekturen an diesem Eintrag.`,
      manual ? `Das manuelle Mapping (${genreLine(manual)}) bleibt unverändert und verhindert neues Lernen.`
        : "Ohne manuelles Mapping beginnt Auto Learn beim nächsten Download wieder bei OBSERVED.",
      "Vorher entsteht ein Backup. Der laufende Bot übernimmt die Änderung nach einem Neustart.",
    ];
    return ccPrompt({
      title: "Auto-Learn-Eintrag löschen?", label: "Begründung", required: true, danger: true, confirmLabel: "Endgültig löschen",
      text: `${entry.artist} aus auto_learned_genre.json löschen? Begründung:`,
      html: `<ul class="text-start mb-0">${points.map((point) => `<li>${point}</li>`).join("")}</ul>`,
    });
  }

  const deleteRequest = (data, reason) => () => ccApi("DELETE", `${LEARN_API}/${encodeURIComponent(data.learned.artist)}`,
    { expected_etag: data.learned_etag, reason });

  async function deleteLearned() {
    const data = profile;
    const reason = await confirmDelete(data);
    if (reason !== null) write(deleteRequest(data, reason), "Auto-Learn-Eintrag gelöscht", "Löschen fehlgeschlagen");
  }

  async function promote() {
    const entry = profile.learned;
    const etag = profile.learned_etag;
    if (!(await ccConfirm({
      title: "OBSERVED auf LEARNED setzen?",
      text: `${entry.artist} wird als LEARNED markiert. Die Beobachtungshistorie bleibt unverändert.`, confirmLabel: "Auf LEARNED setzen",
    }))) return;
    write(() => ccApi("POST", `${LEARN_API}/${encodeURIComponent(entry.artist)}/promote`, { expected_etag: etag }),
      "Auf LEARNED gesetzt", "Hochstufen fehlgeschlagen");
  }

  async function decide(finding, action) {
    const confirm = action === "confirm";
    const keep = confirm && finding.check.startsWith("auto_learned_") && profile.manual;
    if (!(await ccConfirm({
      title: keep ? "Manuelles Mapping behalten?" : confirm ? "Befund bestätigen?" : "Bestätigung zurücknehmen?",
      text: keep
        ? `${profile.artist}: Das manuelle Mapping bleibt wirksam. Nur die Entscheidung wird in der Whitelist gespeichert; kein Genre-Datensatz wird geändert oder gelöscht.`
        : confirm ? `${finding.message} Der Befund wird in die Whitelist aufgenommen. Keine Mapping-Datei wird geändert.`
          : `${finding.message} Der Befund gilt danach wieder als offen.`,
      confirmLabel: keep ? "Behalten" : confirm ? "Bestätigen" : "Zurücknehmen",
    }))) return;
    write(() => ccApi("POST", `${CHECKS_API}/${action}`, { check: finding.check, key: finding.key }),
      confirm ? "Entscheidung gespeichert" : "Bestätigung zurückgenommen", "Aktion fehlgeschlagen");
  }

  async function back() {
    if (panel.dirty() && !(await ccConfirm({
      title: "Änderungen verwerfen?", text: "Deine Eingaben sind noch nicht gespeichert.", confirmLabel: "Verwerfen", danger: true,
    }))) return;
    showOverview();
  }

  const ACTIONS = {
    "edit-manual": editManual, "edit-learned": editLearned, "delete-learned": deleteLearned, promote, back,
    reload: () => load(),
    confirm: (el) => decide(profile.findings[Number(el.dataset.index)], "confirm"),
    unconfirm: (el) => decide(profile.findings[Number(el.dataset.index)], "unconfirm"),
  };

  document.getElementById("list-panel-body")?.addEventListener("click", (event) => {
    const el = event.target.closest("[data-artist-action]");
    if (el && !panel.busy) ACTIONS[el.dataset.artistAction]?.(el);
  });

  window.ccArtistDetail = {
    open,
    showUsage,
    // Löschen aus der Learn-Genre-Liste: dieselbe Vorschau und Begründung wie in der Übersicht.
    async remove(name, list) {
      artist = name;
      let data;
      try {
        data = await fetchProfile();
      } catch (err) {
        if (err.status !== 401) ccToast("error", "Artist nicht ladbar", err.message);
        return;
      }
      if (!data.learned?.deletable) {
        ccToast("warning", "Nicht löschbar", "Der Eintrag ist nicht mehr vorhanden.");
        list.load();
        return;
      }
      const reason = await confirmDelete(data);
      if (reason === null) return;
      list.mutate(deleteRequest(data, reason), { ok: "Auto-Learn-Eintrag gelöscht", fail: "Löschen fehlgeschlagen" });
    },
  };

  // Direktlink: …?artist=Ellice öffnet die Übersicht.
  const linked = ccQueryParam("artist");
  if (linked) checkAuth().then((who) => { if (who) open(linked); });
})();
