// control_center/static/pages/artist_mapping_common.js
// Gemeinsame Seitenlogik der Artist-Identität (Artist Overrides, Known Artists,
// Case Preserve). Jeder Reiter übergibt nur seine Beschriftungen. Alle Schreibzugriffe
// laufen über /api/v1/admin/artist-mapping/<area>, die Prüfung über die bestehende
// /api/v1/admin/mapping-checks/all. Die Regeln (Duplikate, Schreibweise, ETag)
// entscheidet ausschließlich das Backend.
(function () {
  "use strict";

  const CHECKS_API = "/api/v1/admin/mapping-checks/all";

  // Weitere Schreibungen einer Zeile stehen hinter „+N“.
  const MAX_CHIPS = 3;

  window.initArtistMappingPage = function (cfg) {
    const API = `/api/v1/admin/artist-mapping/${cfg.area}`;
    const { panel, esc, fmt, field } = ccList;
    const hasValue = cfg.hasValue !== false;
    const url = (name) => `${API}?name=${encodeURIComponent(name)}`;
    let checks = null;
    let checking = false;

    const known = (item) => item.warnings.filter((w) => cfg.warnings[w]);
    const conflict = (item) => item.warnings.includes(cfg.peer?.warning);
    // Hinweise ohne Handlungsbedarf (cfg.hints) sind grau, alles andere ist zu prüfen.
    const hint = (warning) => (cfg.hints || []).includes(warning);
    const row = {
      conflict: (group) => group.members.some(conflict),
      warning: (group) => group.members.some((item) => known(item).some((w) => !hint(w))),
      ok: (group) => !group.members.some((item) => known(item).length),
    };

    // Je Ziel-Artist eine Zeile mit allen Schreibungen.
    function groups(data) {
      if (!data.groups) {
        const byArtist = new Map();
        data.results.forEach((item) => {
          const artist = hasValue ? item.value : item.name;
          byArtist.set(artist, [...(byArtist.get(artist) || []), item]);
        });
        data.groups = [...byArtist].map(([artist, members]) => ({ artist, members, same: members.every((item) => item.same_name) }));
      }
      return data.groups;
    }

    // Sortierungen: Nach Artist stehen zu klärende vor A–Z, Konflikte zuerst.
    const byName = (a, b) => a.artist.localeCompare(b.artist, "de");
    const byArtist = (a, b) => row.warning(b) - row.warning(a) || row.conflict(b) - row.conflict(a) || byName(a, b);
    const rank = (group) => (row.conflict(group) ? 0 : row.warning(group) ? 1 : row.ok(group) ? 3 : 2);
    const byStatus = (a, b) => rank(a) - rank(b) || byName(a, b);
    const bySpellings = (a, b) => b.members.length - a.members.length || byName(a, b);

    const status = (group) => (row.conflict(group) ? ccStatusBadge("warn", "Konflikt")
      : row.warning(group) ? ccStatusBadge("warn", "Warnung")
        : row.ok(group) ? ccStatusBadge("ok", "OK") : ccStatusBadge("neutral", "Hinweis"));

    // Widerspricht der Eintrag der Nachbardatei (cfg.peer), lässt er sich gleich hier angleichen.
    const peerButton = (item) => `<button type="button" class="btn btn-sm ms-1" data-list-action="peer" data-key="${esc(item.name)}"
      aria-label="${esc(`${item.name}: ${cfg.peer.label} bearbeiten`)}">${ccIcon("edit", "icon-sm me-1")}${esc(cfg.peer.label)} bearbeiten</button>`;
    const hintsHtml = (members, action) => members.map((item) => known(item).map((w) => `<div class="small mt-1 ${hint(w) ? "text-secondary" : "text-warning"}">
      ${ccIcon(hint(w) ? "info" : "alert", "icon-sm me-1")}${hasValue ? `${esc(item.name)}: ` : ""}${esc(cfg.warnings[w])}
      ${action && w === cfg.peer?.warning ? peerButton(item) : ""}</div>`).join("")).join("");

    function chipsHtml(group) {
      const more = group.members.length - MAX_CHIPS;
      return `<div class="cc-list-chips">${group.members.map((item, index) => `<button type="button" class="cc-list-chip${index >= MAX_CHIPS ? " cc-ag-extra" : ""}"
          data-list-action="edit" data-key="${esc(item.name)}" title="${esc(`${item.name} → ${item.value}`)}" aria-label="${esc(item.name)} bearbeiten">${esc(item.name)}</button>`).join("")}
        ${more > 0 ? `<button type="button" class="badge bg-teal-lt border-0 cc-ag-count" data-list-action="expand" data-key="${esc(group.members[0].name)}" aria-expanded="false"
          title="${esc(group.members.slice(MAX_CHIPS).map((item) => item.name).join("\n"))}" aria-label="${fmt(more)} weitere Schreibungen anzeigen">+${fmt(more)}</button>` : ""}
        ${group.same ? "" : '<span class="badge bg-secondary-lt align-self-center">Anderer Name</span>'}</div>`;
    }

    const findings = window.ccDecisionDialog?.watch({ checks: /^case_preserve_/, list: () => list });
    const namesOf = (group) => group.members.map((item) => item.name);

    const list = ccList.create({
      content: "artist-mapping-content", refresh: "artist-mapping-refresh", title: cfg.title, api: API,
      note: `${cfg.restartNote} Änderungen wirken nach einem Bot-Neustart; vor jedem Schreiben entsteht ein Backup.`,
      showAll: true,
      items: groups,
      // Aktionen meinen immer eine einzelne Schreibung; eine Zeile steht für ihre erste.
      key: (group) => group.members[0].name,
      label: (group) => group.artist,
      find: (data, name) => data.results.find((item) => item.name === name),
      search: (group) => [group.artist, ...group.members.map((item) => item.name)].join(" "),
      letter: (group) => group.artist,
      pinned: row.warning,
      sorts: [["artist", "Artist", byArtist], ["status", "Status", byStatus],
        ...(hasValue ? [["spellings", "Anzahl Schreibungen", bySpellings]] : [])],
      slashSearch: true,
      searchHint: hasValue ? "Artist oder Schreibung …" : "Artist suchen …",
      // Nur Filter, die in dieser Datei vorkommen können; ohne `peer` gibt es keinen Konflikt.
      pills: {
        options: () => [
          ...(hasValue ? [["other", "Anderer Name", "", "Mindestens eine Schreibung führt zu einem anderen Namen"],
            ["same", "Nur Schreibweise", "", "Legt nur Groß-/Kleinschreibung fest"]] : []),
          ["ok", "OK", "", "Einträge ohne Auffälligkeit"],
          ...(cfg.peer ? [["conflict", "Konflikte", "red", `Konflikt: ${cfg.warnings[cfg.peer.warning]}`]] : []),
          ...Object.entries(cfg.pillLabels).map(([w, label]) => [w, label, hint(w) ? "" : "yellow", `${hint(w) ? "Hinweis" : "Warnung"}: ${cfg.warnings[w]}`]),
        ],
        test: (group, value) => ({ same: group.same, other: !group.same, ok: row.ok(group), conflict: row.conflict(group) }[value]
          ?? group.members.some((item) => item.warnings.includes(value))),
      },
      unit: "Artists",
      info: (_data, found) => (hasValue ? `${fmt(found.reduce((sum, group) => sum + group.members.length, 0))} Schreibungen` : ""),
      tableClass: "cc-ag-table cc-am-table",
      head: ["Artist", hasValue ? "Schreibungen" : "Hinweis", "Status"].map((label) => `<th>${label}</th>`),
      rowClass: (group) => (row.warning(group) ? "cc-list-todo" : ""),
      row: (group) => [
        `<td class="cc-ag-name"><button type="button" class="cc-ag-open-button" data-list-action="open" data-key="${esc(group.members[0].name)}">${esc(group.artist)}</button></td>`,
        `<td class="cc-ag-secondary">${hasValue ? chipsHtml(group) : ""}${hintsHtml(group.members, true)}</td>`,
        `<td class="cc-ag-status">${status(group)}</td>`,
      ],
      actions: (group) => [...(findings?.actions(namesOf(group)) || []), ...(hasValue ? [{ id: "add", icon: "plus", label: "Schreibung ergänzen" }] : []), { id: "artist", icon: "users", label: "Artist-Details" }, { id: "open", icon: "edit", label: "Bearbeiten" }],
      create: { label: "Neuer Eintrag", run: () => openEditor(null) },
      onAction: (action, item) => ({ open: openGroup, edit: openEditor, add: addForm, peer: openPeer, artist: openArtist, decide: decideGroup })[action](item),
      emptyText: "Die Datei enthält noch keine Einträge.",
      extra: renderCheckCard,
    });
    // Eigener Handler: die Karte liegt außerhalb der Listenzeilen.
    document.getElementById("artist-mapping-content")?.addEventListener("click", (event) => {
      if (event.target.closest("#am-check")) runChecks();
    });

    const decideGroup = (item) => findings.open(namesOf(groups(list.data).find((group) => group.members.includes(item))));
    const addForm = (item) => openEditor(null, "", item.value);
    // Die Zeile bündelt alle Schreibungen eines Ziel-Artists.
    const openArtist = (item) => window.ccArtistDetail?.open(hasValue ? item.value : item.name, { onChange: list.load });

    // Mehrere Schreibungen: erst auswählen. Gespeichert wird je Schreibung einzeln, wie im Backend.
    function openGroup(item) {
      const group = groups(list.data).find((other) => other.members.includes(item));
      if (group.members.length === 1) { openEditor(item); return; }
      panel.open({
        sub: cfg.title, title: group.artist,
        html: `<div class="mb-3">${status(group)}${hintsHtml(group.members, true)}</div>
          <h4>${fmt(group.members.length)} Schreibungen</h4><div class="text-secondary small">Zum Bearbeiten oder Löschen eine Schreibung wählen.</div>
          <div class="list-group list-group-flush mb-3">${group.members.map((member) => `<button type="button" class="list-group-item list-group-item-action d-flex align-items-center px-0 py-2"
            data-list-action="edit" data-key="${esc(member.name)}" aria-label="${esc(member.name)} bearbeiten"><span class="text-break">${esc(member.name)}</span>${ccIcon("edit", "icon-sm ms-auto")}</button>`).join("")}</div>
          <button type="button" class="btn" data-list-action="add" data-key="${esc(item.name)}">${ccIcon("plus", "me-1")}Schreibung ergänzen</button><div data-usage></div>`,
      });
      window.ccArtistDetail?.showUsage(group.artist);
    }

    function openEditor(item, notice, presetValue) {
      panel.open({
        sub: cfg.title, title: item ? item.name : "Neuer Eintrag", notice,
        html: (item ? `<div class="mb-3">${status({ members: [item] })}${hintsHtml([item])}</div>` : "")
          + field({ id: "am-name", label: cfg.nameLabel, value: item?.name, hint: cfg.nameHint })
          + (hasValue ? field({ id: "am-value", label: cfg.valueLabel, value: item ? item.value : presetValue }) : "")
          + (item ? "<div data-usage></div>" : ""),
        save: () => save(item),
        remove: item && { label: "Löschen", run: () => removeEntry(item) },
      });
      if (item) window.ccArtistDetail?.showUsage(hasValue ? item.value : item.name);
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
      const reason = await ccPrompt({
        title: "Eintrag löschen?", label: "Begründung", required: true,
        text: `„${item.name}“${target} wird aus ${list.data.filename} entfernt (ein Backup wird angelegt). Die Änderung wirkt nach dem nächsten Bot-Neustart.`,
        confirmLabel: "Löschen", danger: true,
      });
      if (reason === null) return;
      const done = await list.mutate(
        () => ccApi("DELETE", `${url(item.name)}&expected_etag=${encodeURIComponent(list.data.etag)}`, { reason }),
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
