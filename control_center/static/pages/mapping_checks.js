// control_center/static/pages/mapping_checks.js
// Mapping Checks: YAML-, JSON- und Konsistenzprüfung. Jeder Reiter ist eine eigene
// Adresse (?tab=…), der Server setzt data-check-tab. Die Mapping-Dateien werden nur
// gelesen; Bestätigungen landen über das Backend in der Whitelist.
(function () {
  "use strict";

  const API = "/api/v1/admin/mapping-checks";
  const content = document.getElementById("mapping-checks-content");
  const refresh = document.getElementById("mapping-checks-refresh");
  if (!content) return;

  // Die Genre-Analyse hat ein eigenes Skript (genre_analysis.js).
  if (content.dataset.checkTab === "genres") return;
  if (content.dataset.checkTab === "consistency") initConsistency();
  else initSyntax(content.dataset.checkTab === "json" ? "json" : "yaml");

  // ── YAML-/JSON-Syntax ──────────────────────────────────────────────────

  function initSyntax(kind) {
    const label = `${kind.toUpperCase()}-Prüfung`;
    const esc = (value) => _escapeHtml(value == null ? "" : String(value));

    const REPAIR = { yaml: ["edit", "Im Editor korrigieren", "btn-primary"], versions: ["history", "Version wiederherstellen", ""] };

    // Die Wege zur Korrektur liefert das Backend; ohne Weg bleibt nur der Server.
    function repairHtml(item) {
      if (!item.repair?.length) {
        return '<div class="text-secondary small mt-1">Im Control Center nicht bearbeitbar: Datei auf dem Server korrigieren, dann die Prüfung erneut starten.</div>';
      }
      return `<div class="btn-list mt-2">${item.repair.map(({ kind, link }) => {
        const [icon, label, tone] = REPAIR[kind];
        return `<a class="btn btn-sm ${tone}" href="${esc(apiUrl(link))}">${ccIcon(icon, "me-1")}${label}</a>`;
      }).join("")}</div>`;
    }

    function row(item) {
      const where = item.line ? `Zeile ${esc(item.line)}, Spalte ${esc(item.column || 1)}` : "";
      const detail = item.ok
        ? `<span class="text-secondary">${esc(item.summary || "Syntax gültig")}</span>`
        : `<div class="text-danger">${esc(item.error || "Unbekannter Fehler")}</div>${where ? `<div class="text-secondary small">${where}</div>` : ""}
           ${item.source_line ? `<pre class="small text-wrap mb-0 mt-1">${esc(item.source_line)}</pre>` : ""}
           ${repairHtml(item)}`;
      return `<tr><td class="text-break"><strong>${esc(item.filename)}</strong><div class="d-lg-none small">${detail}</div></td>
        <td class="text-nowrap">${ccStatusBadge(item.ok ? "ok" : "error", item.ok ? "Gültig" : "Fehler")}</td>
        <td class="d-none d-lg-table-cell text-break">${detail}</td></tr>`;
    }

    function render(data) {
      const results = [...(data.results || [])].sort((a, b) => Number(a.ok) - Number(b.ok));
      content.innerHTML = `<div class="card"><div class="card-header"><h3 class="card-title me-auto">${label}
            <span class="text-secondary fw-normal">· ${esc(data.total)} Dateien</span></h3>
          ${ccStatusBadge("ok", `${data.valid} gültig`)} ${ccStatusBadge(data.invalid ? "error" : "neutral", `${data.invalid} fehlerhaft`)}
        </div><div id="mapping-checks-table"></div></div>`;
      const table = document.getElementById("mapping-checks-table");
      if (!results.length) {
        ccState.empty(table, "Keine Dateien gefunden", "Im Mapping-Verzeichnis gibt es keine passenden Dateien.");
        return;
      }
      table.innerHTML = `<div class="table-responsive"><table class="table table-vcenter card-table cc-list-table">
        <thead><tr><th>Datei</th><th>Status</th><th class="d-none d-lg-table-cell">Ergebnis</th></tr></thead>
        <tbody>${results.map(row).join("")}</tbody></table></div>`;
    }

    async function load() {
      ccState.loading(content);
      if (refresh) refresh.disabled = true;
      try {
        render(await ccApi("GET", `${API}/${kind}`));
      } catch (err) {
        if (err.status === 403) ccState.denied(content);
        else if (err.status !== 401) {
          ccState.error(content, `${label} nicht erreichbar: ${err.message || "Unbekannter Fehler"}`,
            !err.status || err.status >= 500 ? load : undefined);
        }
      }
      if (refresh) refresh.disabled = false;
    }

    refresh?.addEventListener("click", load);
    checkAuth().then((who) => { if (who) load(); });
  }

  // ── Konsistenzprüfung ──────────────────────────────────────────────────

  function initConsistency() {
    const { esc, mobileLine, wide, wideHead } = ccList;
    const SEVERITY = { error: ["error", "Fehler"], warning: ["warn", "Warnung"], info: ["neutral", "Hinweis"] };
    const RANK = { error: 0, warning: 1, info: 2 };
    const severity = (item) => (SEVERITY[item.severity] ? item.severity : "warning");
    const STATE = {
      open: ["warn", "Offen"],
      manual_priority: ["override", "Durch manuelle Priorität übersteuert"],
      confirmed: ["ok", "Bestätigt"],
    };
    const state = (item) => STATE[item.state] || STATE[item.whitelisted ? "confirmed" : "open"];
    // Prüfbereiche, deren Betreff ein Artist ist (wie im Artist-Profil des Backends).
    const ARTIST_CHECK = /^(auto_learned_|case_preserve_|featured_artists_)/;
    const guidance = (item) => (item.guidance ? `<div class="px-2">${ccList.guidanceHtml(item)}</div>` : "");
    const position = (item) => `${item.filename || "–"}${item.line ? `, Zeile ${item.line}` : ""}`;

    const isArtist = (item) => ARTIST_CHECK.test(item.check) && !!item.subject;
    const keyOf = (item) => `${item.check} ${item.key}`;
    const byUrgency = (a, b) => Number(a.whitelisted) - Number(b.whitelisted) || RANK[severity(a)] - RANK[severity(b)];

    // Der dringlichste offene Befund mit dem Weg, ihn zu klären.
    function nextStep(data) {
      const item = data.findings.filter((f) => !f.whitelisted).sort(byUrgency)[0];
      if (!item) {
        return data.findings.length ? ccList.allClear("Keine offenen Befunde.") : "";
      }
      const [action, label] = isArtist(item) ? ["artist", "Artist-Details öffnen"]
        : item.link ? ["open", "Eintrag öffnen"] : item.guidance ? ["details", "Empfehlung anzeigen"] : [];
      return ccList.nextStep({
        tone: { error: "danger", warning: "warning", info: "info" }[severity(item)],
        title: item.label, text: item.message, action, label, key: keyOf(item),
      });
    }

    const list = ccList.create({
      content: "mapping-checks-content", refresh: "mapping-checks-refresh", title: "Befunde", api: `${API}/consistency`,
      note: "Bestätigte Befunde bleiben sichtbar, zählen aber nicht als offen.",
      items: (data) => (data.sorted ||= [...data.findings].sort(byUrgency)),
      key: keyOf,
      search: (item) => `${item.label} ${item.key} ${item.message} ${item.filename || ""}`,
      // Erste Ebene: was noch zu tun ist. Zweite Ebene: wie schwer es wiegt.
      pills: {
        initial: "open",
        options: () => [["open", "Offen"], ["confirmed", "Bestätigt"]],
        test: (item, value) => (value === "confirmed" ? item.whitelisted : !item.whitelisted),
      },
      chips: {
        options: () => [["error", "Fehler", "red"], ["warning", "Warnungen", "yellow"], ["info", "Hinweise"]],
        test: (item, value) => severity(item) === value,
      },
      groups: {
        options: [["error", "Fehler – zuerst klären", "red"], ["warning", "Warnungen – bitte prüfen", "yellow"],
          ["info", "Hinweise", "secondary"]],
        of: severity,
      },
      sorts: [["status", "Status", byUrgency], ["check", "Prüfbereich", ccList.byText((item) => item.label)], ["entry", "Eintrag", ccList.byText((item) => item.key)]],
      pageSizes: [25, 50, 100],
      slashSearch: true,
      searchHint: "Befunde durchsuchen (/)",
      empty: (data, narrowed) => (!narrowed && data.findings.length
        ? ["Keine offenen Befunde", "Alle Befunde sind bestätigt.",
          '<button type="button" class="btn" data-list-pill="">Alle anzeigen</button>'] : null),
      info: (data) => `${ccList.fmt(data.summary.whitelist_entries)} Whitelist-Einträge`,
      notice: (data) => (data.errors.length
        ? `<div class="alert alert-danger" role="alert">${ccIcon("alert", "me-2")}<strong>Nicht prüfbar:</strong>
          ${data.errors.map((e) => `<div class="mt-1 text-break">${esc(e.check)}: ${esc(e.message)}</div>`).join("")}</div>` : "")
        + nextStep(data),
      filters: [
        { id: "check", label: "Prüfbereich",
          options: (data) => [...new Map(data.findings.map((f) => [f.check, f.label]))],
          test: (item, value) => item.check === value },
      ],
      head: ["<th>Befund</th>", wideHead("Datei"), wideHead("Status")],
      row: (item) => [
        `<td class="text-break">${ccStatusBadge(...SEVERITY[severity(item)])} <span class="text-secondary small">${esc(item.label)}</span>
          <div class="mt-1">${esc(item.message)}</div>
          ${mobileLine(`${esc(position(item))} · ${state(item)[1]}`)}</td>`,
        wide(`<span class="text-secondary small">${esc(position(item))}</span>`, "text-nowrap"),
        wide(ccStatusBadge(...state(item))),
      ],
      detail: guidance,
      actions: (item) => [
        ...(item.guidance ? [{ id: "details", icon: "info", label: "Handlungsempfehlung" }] : []),
        ...(isArtist(item) ? [{ id: "artist", icon: "users", label: "Artist-Details" }] : []),
        ...(item.link ? [{ id: "open", icon: "arrow-right", label: "Eintrag öffnen", tone: "primary" }] : []),
        item.whitelisted
          ? { id: "unconfirm", icon: "x", label: "Bestätigung zurücknehmen" }
          : { id: "confirm", icon: "check", label: "Als korrekt bestätigen", tone: "primary" },
      ],
      onAction: (action, item) => {
        if (action === "open") window.location.href = apiUrl(item.link);
        else if (action === "artist") window.ccArtistDetail?.open(item.subject, { onChange: list.load });
        else setConfirmed(item, action);
      },
      emptyTitle: "Keine Konsistenzbefunde", emptyText: "Die Prüfung hat keine Auffälligkeiten gefunden.",
    });

    async function setConfirmed(item, action) {
      const confirm = action === "confirm";
      const accepted = await ccConfirm({
        title: confirm ? "Befund bestätigen?" : "Bestätigung zurücknehmen?",
        text: confirm
          ? `${item.message} Der Befund wird als korrekt bestätigt und in die Whitelist aufgenommen.`
          : `${item.message} Der Befund gilt danach wieder als offen.`,
        confirmLabel: confirm ? "Bestätigen" : "Zurücknehmen", danger: !confirm,
      });
      if (!accepted) return;
      list.mutate(() => ccApi("POST", `${API}/consistency/${action}`, { check: item.check, key: item.key }),
        { ok: confirm ? "Befund bestätigt" : "Bestätigung zurückgenommen", fail: "Aktion fehlgeschlagen" });
    }
  }
})();
