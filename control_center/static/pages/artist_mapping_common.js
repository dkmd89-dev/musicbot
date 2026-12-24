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
    const { panel, esc, mobileLine, wide, wideHead, field } = ccList;
    const hasValue = cfg.hasValue !== false;
    const url = (name) => `${API}?name=${encodeURIComponent(name)}`;
    let checks = null;
    let checking = false;

    // Harmlose Merkmale (cfg.notes) stehen ruhig in Grau, echte Hinweise in Gelb.
    const notes = cfg.notes || {};
    const real = (item) => item.warnings.filter((w) => !notes[w]);
    const hints = (item) => item.warnings.map((w) => (notes[w]
      ? `<div class="text-secondary small">${esc(notes[w])}</div>`
      : `<div class="text-warning small">${ccIcon("alert", "icon-sm me-1")}${esc(cfg.warnings[w] || w)}</div>`)).join("");

    const list = ccList.create({
      content: "artist-mapping-content", refresh: "artist-mapping-refresh", title: cfg.title, api: API,
      note: `${cfg.restartNote} Änderungen wirken nach einem Bot-Neustart; vor jedem Schreiben entsteht ein Backup.`,
      items: (data) => data.results,
      key: (item) => item.name,
      search: (item) => `${item.name} ${item.value || ""}`,
      kpis: (data) => [
        ["Einträge", data.total],
        ["Mit Hinweis", data.results.filter((item) => real(item).length).length],
        ...Object.entries(notes).map(([w, label]) => [label, data.results.filter((item) => item.warnings.includes(w)).length]),
      ],
      filters: [{
        id: "warning", label: "Hinweis",
        options: (data) => Object.keys(cfg.warnings).filter((w) => data.results.some((item) => item.warnings.includes(w)))
          .map((w) => [w, cfg.warnings[w]]),
        test: (item, value) => item.warnings.includes(value),
      }],
      head: [`<th>${esc(cfg.nameLabel)}</th>`, ...(hasValue ? [wideHead(cfg.valueLabel)] : [])],
      row: (item) => [
        `<td class="text-break"><strong>${esc(item.name)}</strong>${hasValue ? mobileLine(`→ ${esc(item.value)}`) : ""}${hints(item)}</td>`,
        ...(hasValue ? [wide(esc(item.value))] : []),
      ],
      actions: () => [
        { id: "edit", icon: "edit", label: "Bearbeiten" },
        { id: "delete", icon: "trash", label: "Löschen", tone: "danger" },
      ],
      create: { label: "Neuer Eintrag", run: () => openEditor(null) },
      onAction: (action, item) => (action === "edit" ? openEditor(item) : removeEntry(item)),
      emptyText: "Die Datei enthält noch keine Einträge.",
      extra: renderCheckCard,
    });
    // Eigener Handler: die Karte liegt außerhalb der Listenzeilen.
    document.getElementById("artist-mapping-content")?.addEventListener("click", (event) => {
      if (event.target.closest("#am-check")) runChecks();
    });

    function openEditor(item, notice) {
      panel.open({
        sub: cfg.title, title: item ? item.name : "Neuer Eintrag", notice,
        html: field({ id: "am-name", label: cfg.nameLabel, value: item?.name, hint: cfg.nameHint })
          + (hasValue ? field({ id: "am-value", label: cfg.valueLabel, value: item?.value }) : ""),
        save: () => save(item),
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
        reopen: (notice) => { const fresh = item && list.find(item.name); if (fresh || !item) openEditor(fresh, notice); else panel.close(); },
      });
      if (done && checks) runChecks();
    }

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
        { ok: "Eintrag gelöscht", fail: "Löschen fehlgeschlagen" });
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
