// control_center/static/pages/artist_mapping_common.js
// Gemeinsame Seitenlogik der Artist-Identität (Artist Overrides, Known Artists,
// Case Preserve). Jeder Reiter übergibt nur seine Beschriftungen. Alle Schreibzugriffe
// laufen über /api/v1/admin/artist-mapping/<area>, die Prüfung über die bestehende
// /api/v1/admin/mapping-checks/all. Die Regeln (Duplikate, Schreibweise, ETag)
// entscheidet ausschließlich das Backend.
(function () {
  "use strict";

  const CHECKS_API = "/api/v1/admin/mapping-checks/all";

  window.initArtistMappingPage = function (cfg) {
    const API = `/api/v1/admin/artist-mapping/${cfg.area}`;
    const { panel, esc, field } = ccList;
    const hasValue = cfg.hasValue !== false;
    const url = (name) => `${API}?name=${encodeURIComponent(name)}`;
    let checks = null;
    let checking = false;

    const conflict = (item) => item.warnings.includes(cfg.peer?.warning);
    // Gleicher Name (nur die Schreibweise ist festgelegt) und nichts zu klären: Kurzform als Chip.
    const compact = (item) => item.same_name && !conflict(item);
    const known = (item) => item.warnings.filter((w) => cfg.warnings[w]);
    // Widerspricht der Eintrag der Nachbardatei (cfg.peer), lässt er sich gleich hier angleichen.
    const peerButton = (item) => `<button type="button" class="btn btn-sm mt-1" data-list-action="peer" data-key="${esc(item.name)}"
      aria-label="${esc(`${item.name}: ${cfg.peer.label} bearbeiten`)}">${ccIcon("edit", "icon-sm me-1")}${esc(cfg.peer.label)} bearbeiten</button>`;

    const list = ccList.create({
      content: "artist-mapping-content", refresh: "artist-mapping-refresh", title: cfg.title, api: API,
      note: `${cfg.restartNote} Änderungen wirken nach einem Bot-Neustart; vor jedem Schreiben entsteht ein Backup.`,
      showAll: true,
      items: (data) => data.results,
      key: (item) => item.name,
      search: (item) => `${item.name} ${item.value || ""}`,
      pills: {
        options: (data) => [
          ...(hasValue ? [["other", "Anderer Name"], ["same", "Nur Schreibweise"]] : []),
          ...Object.entries(cfg.pillLabels).filter(([w]) => data.results.some((item) => item.warnings.includes(w)))
            .map(([w, label]) => [w, label, "yellow"]),
        ],
        test: (item, value) => (value === "same" ? item.same_name : value === "other" ? !item.same_name : item.warnings.includes(value)),
      },
      unit: hasValue ? "Schreibungen" : "Artists",
      info: (_data, found) => (hasValue ? `${ccList.fmt(new Set(found.map((item) => item.value)).size)} Artists` : ""),
      body: bodyHtml,
      create: { label: "Neuer Eintrag", run: () => openEditor(null) },
      onAction: (action, item) => ({ edit: openEditor, add: addForm, peer: openPeer })[action](item),
      emptyText: "Die Datei enthält noch keine Einträge.",
      extra: renderCheckCard,
    });
    // Eigener Handler: die Karte liegt außerhalb der Listenzeilen.
    document.getElementById("artist-mapping-content")?.addEventListener("click", (event) => {
      if (event.target.closest("#am-check")) runChecks();
    });

    const chip = (item, text) => `<button type="button" class="cc-list-chip" data-list-action="edit" data-key="${esc(item.name)}"
      title="${esc([hasValue ? `${item.name} → ${item.value}` : item.name, ...known(item).map((w) => cfg.warnings[w])].join("\n"))}"
      aria-label="${esc(item.name)} bearbeiten">${known(item).length ? ccIcon("alert", "icon-sm text-warning me-1") : ""}${esc(text)}</button>`;

    // Je Ziel-Artist eine Zeile mit allen Schreibungen; reine Schreibweisen darunter als Block.
    function bodyHtml(items) {
      const groups = new Map();
      items.forEach((item) => {
        const key = hasValue ? item.value : item.name;
        groups.set(key, [...(groups.get(key) || []), item]);
      });
      const lines = [...groups].filter(([, members]) => !members.every(compact))
        .sort((a, b) => b[1].some(conflict) - a[1].some(conflict) || b[1].length - a[1].length || a[0].localeCompare(b[0], "de"));
      const spelling = [...groups].filter(([, members]) => members.every(compact)).sort((a, b) => a[0].localeCompare(b[0], "de"));
      const line = ([artist, members]) => `<div class="cc-list-line${members.some(conflict) ? " cc-list-todo" : ""}"><strong class="text-break">${esc(artist)}</strong>
        <div class="cc-list-forms"><div class="cc-list-chips">${members.map((item) => chip(item, item.name)).join("")}</div>
          ${members.filter((item) => known(item).length).map((item) => known(item).map((w) => `<div class="text-warning small mt-1">${ccIcon("alert", "icon-sm me-1")}${esc(item.name)}: ${esc(cfg.warnings[w])}
            ${w === cfg.peer?.warning ? peerButton(item) : ""}</div>`).join("")).join("")}</div>
        <button type="button" class="btn btn-sm btn-icon btn-ghost-secondary" data-list-action="add" data-key="${esc(members[0].name)}"
          title="Schreibung ergänzen" aria-label="Schreibung für ${esc(artist)} ergänzen">${ccIcon("plus")}</button></div>`;
      return (lines.length ? `<div class="cc-list-group">Verschiedene Schreibungen → ein Artist</div>${lines.map(line).join("")}` : "")
        + (spelling.length ? `${hasValue ? '<div class="cc-list-group">Nur Schreibweise festgelegt</div>' : ""}
          <div class="cc-list-chips p-3">${spelling.map(([artist, members]) => members.map((item) => chip(item, artist)).join("")).join("")}</div>` : "");
    }

    const addForm = (item) => openEditor(null, "", item.value);

    function openEditor(item, notice, presetValue) {
      panel.open({
        sub: cfg.title, title: item ? item.name : "Neuer Eintrag", notice,
        html: field({ id: "am-name", label: cfg.nameLabel, value: item?.name, hint: cfg.nameHint })
          + (hasValue ? field({ id: "am-value", label: cfg.valueLabel, value: item ? item.value : presetValue }) : ""),
        save: () => save(item),
        remove: item && { label: "Löschen", run: () => removeEntry(item) },
      });
    }

    async function save(item) {
      const name = panel.value("am-name");
      const value = panel.value("am-value");
      if (!name || (hasValue && !value)) {
        ccToast("warning", "Angaben fehlen", hasValue ? "Bitte beide Felder ausfüllen." : "Bitte einen Namen eintragen.");
        return;
      }
      const body = { expected_etag: list.data.etag };
      if (!item) {
        body.name = name;
        if (hasValue) body.value = value;
      } else {
        if (name !== item.name) body.new_name = name;
        if (hasValue && value !== (item.value ?? "")) body.value = value;
        if (Object.keys(body).length === 1) { panel.close(); return; }
      }
      const done = await list.mutate(() => (item ? ccApi("PUT", url(item.name), body) : ccApi("POST", API, body)), {
        ok: item ? "Eintrag gespeichert" : "Eintrag angelegt", fail: "Speichern fehlgeschlagen",
        reopen: reopen(item),
      });
      if (done && checks) runChecks();
    }

    // Nach einem Änderungskonflikt: aktuellen Stand im Panel zeigen.
    const reopen = (item) => (notice) => {
      const fresh = item && list.find(item.name);
      if (fresh || !item) openEditor(fresh, notice); else panel.close();
    };

    // Bearbeitet den gleichnamigen Eintrag der Nachbardatei. Geschrieben wird nur dort,
    // mit deren eigenem ETag; der Eintrag dieses Reiters bleibt unverändert.
    async function openPeer(item, notice) {
      const { area, filename, label } = cfg.peer;
      const api = `/api/v1/admin/artist-mapping/${area}`;
      let data;
      try {
        data = await ccApi("GET", api);
        if (data.error) throw new Error(data.error);
      } catch (err) {
        if (err.status !== 401) ccToast("error", `${filename} nicht lesbar`, err.message);
        return;
      }
      const entry = data.results.find((other) => other.name === item.peer);
      if (!entry) {
        panel.close();
        ccToast("warning", "Eintrag nicht mehr vorhanden", `„${item.name}“ steht nicht mehr in ${filename}.`);
        list.load();
        return;
      }
      panel.open({
        sub: `${cfg.title} · Widerspruch`, title: item.name, notice, saveLabel: `${label} speichern`,
        html: field({ id: "am-own", label: `${cfg.valueLabel} (${list.data.filename})`, value: item.value, readonly: true, hint: "Bleibt unverändert." })
          + field({ id: "am-peer", label: `${label} (${filename})`, value: entry.value })
          + `<button type="button" class="btn btn-sm" data-am-copy>${ccIcon("copy", "icon-sm me-1")}„${esc(item.value)}“ übernehmen</button>`,
        save: async () => {
          const value = panel.value("am-peer");
          if (!value) { ccToast("warning", "Angaben fehlen", "Bitte einen Wert eintragen."); return; }
          if (value === entry.value) { panel.close(); return; }
          const done = await list.mutate(
            () => ccApi("PUT", `${api}?name=${encodeURIComponent(entry.name)}`, { value, expected_etag: data.etag }), {
              ok: `${label} gespeichert`, fail: "Speichern fehlgeschlagen",
              reopen: (text) => { const fresh = list.find(item.name); if (fresh) openPeer(fresh, text); else panel.close(); },
            });
          if (done && checks) runChecks();
        },
      });
    }
    document.getElementById("list-panel-body")?.addEventListener("click", (event) => {
      if (!event.target.closest("[data-am-copy]")) return;
      document.getElementById("am-peer").value = document.getElementById("am-own").value;
    });

    async function removeEntry(item) {
      const target = hasValue ? ` → „${item.value}“` : "";
      const accepted = await ccConfirm({
        title: "Eintrag löschen?",
        text: `„${item.name}“${target} wird aus ${list.data.filename} entfernt (ein Backup wird angelegt). Die Änderung wirkt nach dem nächsten Bot-Neustart.`,
        confirmLabel: "Löschen", danger: true,
      });
      if (!accepted) return;
      const done = await list.mutate(
        () => ccApi("DELETE", `${url(item.name)}&expected_etag=${encodeURIComponent(list.data.etag)}`),
        { ok: "Eintrag gelöscht", fail: "Löschen fehlgeschlagen", reopen: reopen(item) });
      if (done && checks) runChecks();
    }

    // ── Prüfung dieser Datei ─────────────────────────────────────────────

    function checkResult(data) {
      if (checking) return '<span class="text-secondary">Prüfung läuft …</span>';
      if (!checks) return '<span class="text-secondary">Noch nicht geprüft. Die Prüfung verändert keine Datei.</span>';
      const syntax = [...(checks.yaml?.results || []), ...(checks.json?.results || [])].find((entry) => entry.filename === data.filename);
      const findings = (checks.consistency?.findings || []).filter((f) => f.filename === data.filename || cfg.relevantFinding(f));
      const state = !syntax ? ccStatusBadge("warn", "Datei nicht in der Prüfung gefunden")
        : syntax.ok ? ccStatusBadge("ok", "Syntax in Ordnung")
          : `${ccStatusBadge("error", "Syntaxfehler")} <span class="text-secondary">${esc(syntax.error)}${syntax.line ? ` (Zeile ${esc(syntax.line)})` : ""}</span>`;
      return `${state} ${findings.length ? "" : ccStatusBadge("ok", "Keine Konsistenzbefunde")}`
        + findings.map((f) => `<div class="mt-2 text-break">${ccStatusBadge(f.whitelisted ? "neutral" : "warn", f.whitelisted ? "Bestätigt" : "Offen")}
          <span class="text-secondary">${esc(f.label)}:</span> ${esc(f.message)}</div>`).join("");
    }

    function renderCheckCard(data) {
      return `<div class="card mt-3"><div class="card-header"><h3 class="card-title">Prüfung dieser Datei</h3>
        <div class="card-actions"><button type="button" id="am-check" class="btn btn-sm" ${checking ? "disabled" : ""}>
          ${ccIcon("scan", "icon-sm me-1")}Jetzt prüfen</button></div></div>
        <div class="card-body py-3">${checkResult(data)}</div></div>`;
    }

    async function runChecks() {
      if (checking) return;
      checking = true;
      list.render();
      try {
        checks = await ccApi("GET", CHECKS_API);
      } catch (err) {
        checks = null;
        if (err.status !== 401) ccToast("error", "Prüfung fehlgeschlagen", err.message);
      }
      checking = false;
      list.render();
    }
  };
})();
