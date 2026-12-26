// control_center/static/pages/genre_analysis.js
// Mapping Checks, Reiter „Genre-Analyse“: Tabelle der Genres mit Status und Empfehlung,
// Lösungen im Seitenpanel. Bewertet wird ausschließlich im Backend. Geschrieben wird nur nach
// Vorschau und Bestätigung; Karten, Vorschau und Schreibaufrufe stehen in genre_solutions.js.
(function () {
  "use strict";

  const content = document.getElementById("mapping-checks-content");
  if (!content || content.dataset.checkTab !== "genres") return;

  content.tabIndex = -1;

  const API = "/api/v1/admin/genre-analysis";
  const { esc, fmt, mobileLine, wide, wideHead, panel } = ccList;

  const STATUS = {
    CONFLICT: ["error", "Konflikt"], UNMAPPED: ["warn", "Ohne Zuordnung"],
    POSSIBLE_DUPLICATE: ["warn", "Schreibvariante"], POSSIBLE_ALIAS: ["warn", "Möglicher Alias"],
    POSSIBLE_SUBGENRE: ["warn", "Mögliches Subgenre"], UNUSED: ["neutral", "Ungenutzt"], MAPPED: ["ok", "Zugeordnet"],
  };
  // Ursachen eines Konflikts; sie ersetzen das allgemeine „Konflikt“.
  const CONFLICTS = { runtime: "Laufzeit-Konflikt", filter: "Filter-Konflikt" };
  const FLAGS = { STALE_TAG: "Alter Tag", VARIANT: "Mehrere Schreibweisen" };
  const DECISIONS = { rejected: "Eigenständig behalten", ignored: "Ignoriert", deferred: "Zurückgestellt", confirmed: "Als Ausnahme bestätigt" };
  // Bei einem Konflikt heißt „Eigenständig behalten“ schon eine der Lösungen.
  const keepLabel = (item) => (item.status === "CONFLICT" ? "So lassen" : DECISIONS.rejected);
  // Zeilenknöpfe für Befunde mit genau einem Vorschlag. Geschrieben wird erst nach Vorschau und Bestätigung.
  const DIRECT = Object.fromEntries([["alias", "check", "primary"], ["subgenre", "hierarchy", "primary"], ["remove", "trash", "danger"]]
    .map(([kind, icon, tone]) => {
      const text = ccGenreSolutions.labels[kind];
      return [kind, { id: `solve:${kind}`, icon, label: `${text} …`, text, tone }];
    }));

  const status = (item) => STATUS[item.status] || ["neutral", item.status];
  // [Art, Text] je Badge: Status oder Konfliktursachen, dann Zusätze und Entscheidung.
  const badgeList = (item) => {
    const kinds = item.status === "CONFLICT" ? item.conflict_kinds || [] : [];
    return [
      ...(kinds.length ? kinds.map((k) => ["error", CONFLICTS[k] || "Konflikt"]) : [status(item)]),
      // „Ungenutzt“ ist als Status bereits das erste Badge.
      ...(item.status === "CONFLICT" && !item.tracks ? [["neutral", "Ungenutzt"]] : []),
      ...item.flags.map((f) => ["neutral", FLAGS[f] || f]),
      ...(item.decision ? [["ok", item.decision === "rejected" ? keepLabel(item) : DECISIONS[item.decision] || item.decision]] : [])];
  };
  const badges = (item) => badgeList(item).map((badge) => ccStatusBadge(...badge)).join(" ");
  const percent = (value) => `${Math.round(value * 100)} %`;
  const count = (value, one, many) => `${fmt(value)} ${value === 1 ? one : many}`;
  const usage = (item) => (item.tracks
    ? `${count(item.tracks, "Track", "Tracks")} · ${count(item.albums, "Album", "Alben")}` : "Nicht verwendet");

  const isStale = (item) => item.flags.includes("STALE_TAG");
  const isRemovable = (item) => item.open && item.recommendation.action === "remove";
  // Jeder offene Befund steht oben, auch „Aus der Hierarchie entfernen“; „Info“ enthält nur, was nichts verlangt.
  const groupOf = (item) => (item.status === "CONFLICT" ? "conflict" : item.open ? "decision" : "info");

  const removable = (data) => (data?.rows || []).filter(isRemovable);
  // Ein einzelnes Genre braucht keine Sammelauswahl, dafür gibt es den Knopf in der Zeile.
  const bulkOffered = (data) => removable(data).length > 1;

  const topic = ccQueryParam("topic");
  const list = ccList.create({
    content: "mapping-checks-content", refresh: "mapping-checks-refresh", title: "Genres", api: API, unit: "Genres",
    note: "Die Analyse ändert nichts. Übernommene Änderungen wirken erst nach einem Bot-Neustart.",
    items: (data) => data.rows,
    key: (item) => item.genre,
    search: (item) => `${item.genre} ${item.recommendation.target || ""} ${item.alias || ""}`,
    pills: {
      initial: topic ? "" : "open",
      options: (data) => {
        const unused = data.rows.filter((r) => !r.tracks);
        const plain = unused.filter((r) => r.status === "UNUSED").length;
        const all = `${fmt(data.rows.length - unused.length)} in Navidrome verwendete Genre-Tags (jede Schreibweise einzeln) und `
          + `${fmt(unused.length)} Hierarchie-Genres ohne Track (${fmt(plain)} „Ungenutzt“, ${fmt(unused.length - plain)} „Konflikt“).`;
        return [
          ["open", "Offen", "", "Befunde mit Handlungsbedarf ohne Entscheidung. Ungenutzte Genres, die bleiben müssen, zählen nicht."],
          ["", "Alle", "", all],
          ["decided", "Entschieden"]];
      },
      test: (item, value) => (value === "open" ? item.open : !!item.decision),
    },
    chips: {
      options: () => [
        ["conflict", "Konflikte", "red", "Regeln widersprechen sich. Diese Befunde zuerst klären."],
        ["decision", "Entscheidungen", "yellow", "Offene Befunde außer Konflikten."],
        ["stale", "Alte Tags", "secondary", "Verwendete Tags, die nur über einen Alias aufgelöst werden: Das Mapping wirkt, der Tag in Navidrome ist alt."],
        ["unused", "Ungenutzt", "", "Hierarchie-Genres ohne Track. Widersprüchliche zählen unter „Konflikte“."]],
      test: (item, value) => (value === "stale" ? isStale(item) : value === "unused" ? item.status === "UNUSED" : groupOf(item) === value),
    },
    groups: {
      options: [
        ["conflict", "Konflikte – zuerst klären", "red"], ["decision", "Entscheidungen – bitte einordnen", "yellow"],
        ["info", "Info – kein Handlungsbedarf", "secondary", true]],
      of: groupOf,
    },
    sorts: [
      ["tracks", "Tracks", (a, b) => b.tracks - a.tracks || a.genre.localeCompare(b.genre, "de")],
      ["name", "Name", (a, b) => a.genre.localeCompare(b.genre, "de")]],
    pageSizes: [25, 50, 100],
    slashSearch: true,
    searchHint: "Genres durchsuchen …",
    filters: [{
      id: "topic", label: "Bereich", initial: topic,
      options: () => [["alias", "Genre-Aliase"], ["hierarchy", "Genre-Hierarchie"]],
      test: (item, value) => item.topics.includes(value),
    }],
    notice: (data) => {
      // Ohne Daten wären Kennzahlen und Filter mit lauter Nullen irreführend.
      content.classList.toggle("cc-genre-offline", !data.available);
      return data.available ? nextBar(data) + kpis(data) + bulkBar(data) : "";
    },
    empty: emptyState,
    get head() {
      return [...(bulkOffered(list.data) ? ['<th class="w-1"><span class="visually-hidden">Auswahl</span></th>'] : []),
        "<th>Genre</th>", wideHead("Verwendung"), wideHead("Status"), wideHead("Was ist zu tun?")];
    },
    row: (item) => {
      const { todo, summary } = item.guidance;
      const task = item.open ? `<div class="fw-bold">${esc(todo)}</div><div class="text-secondary small">${esc(summary)}</div>`
        : `<span class="text-secondary small">${esc(summary)}</span>`;
      return [
        ...(bulkOffered(list.data) ? [pickCell(item)] : []),
        `<td class="text-break cc-genre-name"><strong>${esc(item.genre)}</strong>${mobileLine(`<div class="my-1">${badges(item)}</div><div>${esc(usage(item))}</div><div class="${item.open ? "text-body mt-1" : ""}">${esc(item.open ? todo : summary)}</div>`)}</td>`,
        wide(`<span class="text-secondary small">${esc(usage(item))}</span>`, "text-nowrap"),
        wide(badges(item)),
        wide(task),
      ];
    },
    actions: (item) => {
      const { solutions } = item.guidance;
      const direct = item.open && solutions.length === 1 && !solutions[0].blocked && DIRECT[solutions[0].id];
      if (item.open && item.decision_dialog) {
        // Der direkte Weg zum einzigen Vorschlag bleibt, hier ohne Beschriftung.
        return [{ id: "decision", icon: "check", label: "Befund entscheiden", text: "Entscheiden", tone: "primary" },
          ...(direct ? [{ ...direct, text: undefined }] : []), { id: "review", icon: "eye", label: "Details ansehen" }];
      }
      if (direct) return [direct, { id: "review", icon: "eye", label: "Details ansehen" }];
      const text = item.status === "CONFLICT" ? "Lösen" : "Prüfen";
      return [item.open ? { id: "review", icon: "eye", label: text, text, tone: "primary" }
        : { id: "review", icon: "eye", label: "Details ansehen" }];
    },
    onAction: (id, item) => {
      if (id === "review") openDetail(item);
      else if (id.startsWith("solve:")) solve(item, id.slice("solve:".length));
      else if (id === "reopen") reopen(item);
      else if (id === "decision") openDecision(item);
      else decide(item, id);
    },
    emptyTitle: "Keine Genres", emptyText: "Es gibt nichts zu bewerten.",
  });

  // ── Übersicht über der Liste ───────────────────────────────────────────

  // Der wichtigste offene Befund: Konflikte vor Einordnungen, darin nach Tracks.
  // Ungenutzte Genres stehen stattdessen in der Sammelleiste.
  function nextBar(data) {
    const open = data.rows.filter((r) => r.open);
    const byTracks = (rows) => rows.sort((a, b) => b.tracks - a.tracks || a.genre.localeCompare(b.genre, "de"));
    const conflicts = byTracks(open.filter((r) => groupOf(r) === "conflict"));
    const same = conflicts.length ? conflicts : byTracks(open.filter((r) => groupOf(r) === "decision" && !isRemovable(r)));
    if (!same.length) return "";
    const [first] = same;
    const lead = conflicts.length
      ? count(same.length, "Konflikt wartet auf deine Entscheidung", "Konflikte warten auf deine Entscheidung")
      : count(same.length, "Genre wartet auf eine Einordnung", "Genres warten auf eine Einordnung");
    const rest = open.length - same.length;
    return `<div class="card mb-3 cc-genre-next ${conflicts.length ? "cc-genre-next-conflict" : ""}"><div class="card-body d-flex flex-column flex-lg-row gap-3 align-items-lg-center">
      <div class="flex-fill min-w-0"><h3 class="mb-1">${esc(lead)}</h3>
        <div class="text-break">${same.length > 1 ? "Beginne mit " : ""}<strong>${esc(first.genre)}</strong> (${first.tracks ? count(first.tracks, "Track", "Tracks") : "kein Track"}): ${esc(first.guidance.summary)}</div>
        ${rest ? `<div class="text-secondary small mt-1">Danach ${rest === 1 ? "bleibt 1 weiterer offener Befund" : `bleiben ${fmt(rest)} weitere offene Befunde`}.</div>` : ""}</div>
      <button type="button" class="btn btn-primary" data-list-action="${first.decision_dialog ? "decision" : "review"}" data-key="${esc(first.genre)}">${ccIcon("arrow-right", "me-1")}<span class="text-truncate">„${esc(first.genre)}“ ${conflicts.length ? "lösen" : "prüfen"}</span></button></div></div>`;
  }

  function kpis(data) {
    const tile = (label, test, sub) => ccKpi(label, fmt(data.rows.filter(test).length), sub);
    return `<div class="row row-cards mb-3">${tile("Genres", () => true, "Tags und Hierarchie")}${tile("Offen", (r) => r.open, "Entscheidung nötig")}
      ${tile("Konflikte", (r) => r.open && r.status === "CONFLICT", "Regeln widersprechen sich")}
      ${tile("Ungenutzt", (r) => r.status === "UNUSED", `${fmt(removable(data).length)} davon entfernbar`)}</div>`;
  }

  // Leere Liste: Navidrome nicht lesbar oder alles erledigt; sonst gilt „Keine Treffer“ aus ccList.
  function emptyState(data, narrowed) {
    if (!data.available) {
      return ["Genre-Analyse nicht verfügbar", data.message,
        `<button type="button" class="btn btn-primary" data-genre-retry>${ccIcon("refresh", "me-1")}Erneut versuchen</button>`];
    }
    if (narrowed || list.pill !== "open" || !data.rows.length) return null;
    return ["Keine offenen Befunde", "Alle Genres sind zugeordnet oder entschieden. Du musst nichts tun.",
      '<button type="button" class="btn btn-primary" data-list-pill="">Alle Genres ansehen</button>'];
  }

  // ── Details ────────────────────────────────────────────────────────────

  const section = (title, body) => (body ? `<h4 class="mt-3 mb-2">${esc(title)}</h4>${body}` : "");
  const more = (title, body) => (body ? `<details class="cc-genre-more"><summary class="cc-summary fw-medium">${esc(title)}</summary><div class="pb-3">${body}</div></details>` : "");
  const bullets = (values) => (values.length ? `<ul class="mb-0 ps-3">${values.map((v) => `<li class="text-break">${esc(v)}</li>`).join("")}</ul>` : "");
  const facts = (rows) => `<dl class="row mb-0">${rows.filter(([, v]) => v !== "" && v !== null).map(([k, v]) =>
    `<dt class="col-5 text-secondary fw-normal">${esc(k)}</dt><dd class="col-7 text-break mb-1">${esc(v)}</dd>`).join("")}</dl>`;
  const names = (values) => (values.length ? `${values.slice(0, 15).join(", ")}${values.length > 15 ? ` (+${values.length - 15})` : ""}` : "–");
  const group = (html) => (html ? `<div class="d-flex flex-wrap gap-2 cc-genre-actions">${html}</div>` : "");

  function linksHtml(item) {
    // Der Baum zeigt den Knoten selbst; fehlt das Genre dort noch, das vorgeschlagene Elterngenre.
    return group(item.topics.map((t) => {
      const [label, query] = t === "alias"
        ? ["Genre-Aliase", `type=genre-aliases&q=${encodeURIComponent(item.genre)}`]
        : ["Genre-Hierarchie", `type=genre-hierarchy&focus=${encodeURIComponent(item.in_hierarchy ? item.genre : item.recommendation.target || item.genre)}`];
      return `<a class="btn" href="${esc(apiUrl(`/mappings?${query}`))}">${ccIcon("arrow-right", "icon-sm me-1")}${label}</a>`;
    }).join(""));
  }

  function decisionHtml(item) {
    if (!item.check || item.decision === "confirmed") return "";
    const button = (id, label, title) => `<button type="button" class="btn" data-list-action="${id}" data-key="${esc(item.genre)}"${title ? ` title="${esc(title)}"` : ""}>${label}</button>`;
    if (item.decision) return `<div class="mt-3">${group(button("reopen", "Wieder öffnen"))}</div>`;
    return (item.decision_dialog ? section("Entscheiden", `<button type="button" class="btn btn-primary w-100" data-list-action="decision" data-key="${esc(item.genre)}">${ccIcon("check", "me-1")}Empfehlung und alle Optionen ansehen</button>`) : "")
      + section("Nichts ändern", `<div class="text-secondary small mb-2">Der Befund zählt dann nicht mehr als offen. Die Regeln bleiben, wie sie sind.</div>${group(
      button("rejected", keepLabel(item), item.status === "CONFLICT" ? "Den Widerspruch bewusst so lassen" : "Empfehlung ablehnen – Genre bleibt eigenständig bestehen")
      + button("ignored", "Ignorieren") + button("deferred", "Zurückstellen"))}`);
  }

  // Erst was los ist und was man tun kann; Zahlen und Technik stehen eingeklappt darunter.
  function detailHtml(item) {
    const { guidance, recommendation: rec } = item;
    const cards = ccGenreSolutions.cardsHtml(item);
    // Beim Vorschlag hilft die Begründung bei der Entscheidung; beim Konflikt steht sie schon oben.
    const technicalReasons = !item.open || item.status === "CONFLICT";
    return `<div>${badges(item)}</div>
      <div class="text-secondary mt-2">${esc(usage(item))}${item.tracks ? ` · ${esc(count(item.artists, "Artist", "Artists"))}` : ""}</div>
      <h3 class="mt-3 mb-1">${esc(guidance.title)}</h3><p class="mb-2 text-break">${esc(guidance.summary)}</p>`
      + (guidance.today.length ? section("Was passiert heute?", guidance.today.map((t) => `<p class="mb-2 text-break">${esc(t)}</p>`).join("")) : "")
      + section(guidance.solutions.length > 1 ? "Mögliche Lösungen – wähle eine" : "Vorschlag", cards)
      + (technicalReasons ? "" : section("Begründung", bullets(rec.reasons)))
      + decisionHtml(item)
      + section(item.open && !cards ? "Selbst eine Regel anlegen" : "Regeln ansehen", linksHtml(item))
      + `<div class="mt-4">${more("Verwendung in Navidrome", item.tracks ? facts([
        ["Als erstes Genre", count(item.primary_tracks, "Track", "Tracks")],
        ["Häufigste Artists", item.top_artists.map((a) => `${a.name} (${a.tracks})`).join(", ")],
      ]) + (item.sample_tracks.length ? `<div class="text-secondary small mt-2">Beispiel-Tracks</div>${bullets(item.sample_tracks)}` : "") : "")}
      ${more("Abhängigkeiten", facts([
        ["Alias auf", item.alias || "–"],
        ["Hierarchie", item.in_hierarchy ? (item.parent ? `unter ${item.parent} (Tiefe ${item.depth})` : "Wurzel") : "nicht enthalten"],
        ["Genre-Filter", item.filtered ? "enthalten" : "–"],
        ["Artists (manuell)", names(item.manual_artists)], ["Artists (gelernt)", names(item.learned_artists)], ["Channels", names(item.channels)],
      ]))}
      ${more("Technische Details", facts([
        ["Konfidenz", `${percent(rec.confidence)} – ${rec.confidence_reason}`],
        ["Externe Tags werden zu", item.normalized], ["Library-Prüfung", item.normalized_exact],
      ]) + (technicalReasons ? section("Begründung", bullets(rec.reasons)) : "") + section("Nebenwirkungen", bullets(rec.side_effects)) + section("Datenquellen", bullets(rec.sources)))}</div>`;
  }

  function openDetail(item, notice) {
    panel.open({ sub: item.open ? "Offener Befund" : "Genre", title: item.genre, html: detailHtml(item), notice });
  }

  // ── Aktionen ───────────────────────────────────────────────────────────

  // Gemeinsamer Entscheidungsdialog. Regeländerungen laufen weiter über Vorschau und Rücknahme in `solve`.
  function openDecision(item, select) {
    window.ccDecisionDialog?.open({
      finding: item, select,
      reload: async () => { await list.load(); const row = list.find(item.genre); return row?.open ? row : undefined; },
      done: list.load,
      solve: (option, reason) => solve(item, option.run.solution, { option, reason }),
      undo: () => reopen(item),
    });
  }

  const OPTION_OF = { rejected: "keep", ignored: "ignore", deferred: "defer" };

  async function decide(item, reason) {
    if (item.decision_dialog) { openDecision(item, OPTION_OF[reason]); return; }
    const title = { rejected: item.status === "CONFLICT" ? "Konflikt so lassen?" : "Genre eigenständig behalten?", ignored: "Befund ignorieren?", deferred: "Befund zurückstellen?" }[reason];
    if (!title) return;
    const note = await ccPrompt({
      title, label: "Begründung",
      text: `„${item.genre}“: ${item.guidance.summary} Der Befund zählt danach nicht mehr als offen; an den Mappings ändert sich nichts.`,
      confirmLabel: "Speichern",
    });
    if (note === null) return;
    list.mutate(() => ccApi("POST", `${API}/decision`, { check: item.check, key: item.key, reason, note }),
      { ok: "Entscheidung gespeichert", fail: "Speichern fehlgeschlagen", undo: (result) => result?.changed && (() => reopen(item)) });
  }

  function reopen(item) {
    list.mutate(() => ccApi("POST", `${API}/decision/remove`, { check: item.check, key: item.key }),
      { ok: "Befund wieder offen", fail: "Aktion fehlgeschlagen" });
  }

  async function takeBack(request) {
    const done = await list.mutate(request, { ok: "Änderung zurückgenommen", fail: "Rückgängig fehlgeschlagen" });
    if (done) window.ccMappingRestart?.refresh();
  }

  async function reportOutdated() {
    ccToast("warning", "Empfehlung veraltet", "Die Daten wurden zwischenzeitlich geändert. Der aktuelle Stand wird geladen.");
    panel.close();
    await list.load();
  }

  // Vorschau gegen den aktuellen Stand; null, wenn sie scheitert oder der Befund sich geändert hat.
  async function prepare(request) {
    panel.setBusy(true);
    try {
      return await request();
    } catch (err) {
      if (err.status === 409 || err.status === 404) await reportOutdated();
      else if (err.status !== 401) ccToast("error", "Vorschau fehlgeschlagen", err.message || "Unbekannter Fehler");
      return null;
    } finally {
      panel.setBusy(false);
    }
  }

  // Ein Genre-Kandidat des Dialogs, den die Analyse nicht als Lösung vorschlägt, in der Form einer Lösung.
  function candidate(fresh, { id, label, effect }) {
    const option = fresh.decision_dialog?.options.find((o) => o.id === id && !o.blocked);
    return option && {
      id: option.run.solution, target: option.run.target, title: label, steps: [`Alias „${fresh.genre}“ → „${option.run.target}“ anlegen`],
      effect, notes: [], destructive: false, changes: [{ rule: "alias", ...option.diff }],
    };
  }

  // Aus der Zeile wie aus der Lösungskarte: Stand prüfen, Vorschau, Bestätigung, Schreiben.
  // Ein zweiter Klick während der Vorschau öffnet keinen zweiten Dialog.
  let solving = false;
  // `choice` kommt aus dem Entscheidungsdialog: { option, reason }.
  async function solve(item, id, choice) {
    if (solving) return;
    solving = true;
    const back = ccRememberFocus();
    try {
      const shown = item.guidance.solutions.find((s) => s.id === id);
      const ready = await prepare(async () => {
        // Nur übernehmen, was die Analyse jetzt noch vorschlägt.
        const fresh = (await ccApi("GET", API)).rows.find((r) => r.genre === item.genre);
        const solution = fresh?.open && (choice && !shown ? candidate(fresh, choice.option)
          : fresh.guidance.solutions.find((s) => s.id === id && !s.blocked && s.target === shown?.target));
        if (!solution) { await reportOutdated(); return null; }
        return { fresh, solution, prepared: await ccGenreSolutions.plan(fresh, solution) };
      });
      if (!ready) return;
      const { fresh, solution, prepared } = ready;
      await confirmAndWrite(prepared, {
        title: `${ccGenreSolutions.labels[id]}: ${item.genre}`, confirmLabel: ccGenreSolutions.labels[id],
        html: ccGenreSolutions.previewHtml(fresh, solution, prepared), text: ccGenreSolutions.previewText(solution, prepared),
        danger: solution.destructive, value: choice?.reason, back, reopen: (notice) => {
          const row = list.find(item.genre);
          if (row) openDetail(row, notice); else panel.close();
        },
      });
    } finally {
      solving = false;
    }
  }

  // Wer eine Regel entfernt, muss sagen warum.
  async function confirmAndWrite(prepared, { title, confirmLabel, html, text, danger, value, back, reopen }) {
    const reason = await ccPrompt({ title, label: "Begründung", required: danger, danger, html, text, confirmLabel, value });
    if (reason === null) { back(); return; }
    const saved = await list.mutate(() => prepared.write(reason), {
      ok: "Mapping gespeichert – Neustart erforderlich", fail: "Speichern fehlgeschlagen", reopen,
      undo: (result) => { const revert = prepared.undo(result); return revert && (() => takeBack(revert)); },
    });
    if (saved) window.ccMappingRestart?.refresh();
    // Ist das Seitenpanel offen, gibt es den Fokus selbst zurück.
    if (!panel.current) back();
    // Die gelöste Zeile gibt es nicht mehr: Weiter geht es am Anfang der Liste, nicht der Seite.
    if (saved && document.activeElement === document.body) content.focus({ preventScroll: true });
  }

  // ── Gesammelt entfernen ────────────────────────────────────────────────

  // Eine Auswahl für Tabelle und Seitenpanel. Sie beginnt leer, denn Entfernen wird nie vorausgewählt.
  let picked = new Set();
  const pickedCount = (rows) => `${fmt(rows.filter((r) => picked.has(r.genre)).length)} von ${fmt(rows.length)} ausgewählt`;

  const pickCell = (item) => `<td class="w-1">${isRemovable(item) ? `<label class="cc-genre-pick"><input type="checkbox" class="form-check-input m-0"
    data-genre-pick="${esc(item.genre)}"${picked.has(item.genre) ? " checked" : ""} aria-label="${esc(item.genre)} zum Entfernen auswählen"></label>` : ""}</td>`;

  // Einstieg über der Liste.
  function bulkBar(data) {
    const rows = removable(data);
    return !bulkOffered(data) ? "" : `<div class="alert alert-info d-flex flex-wrap align-items-center gap-2">${ccIcon("info")}
      <div><strong>${fmt(rows.length)} ungenutzte Genres</strong> können aus der Hierarchie entfernt werden
        <div class="text-secondary small" data-genre-count aria-live="polite">${pickedCount(rows)}</div></div>
      <button type="button" class="btn btn-sm btn-primary ms-auto" data-genre-bulk>Gesammelt prüfen</button></div>`;
  }

  function bulkHtml(rows) {
    const box = (attrs, on, label, sub) => `<label class="list-group-item px-0 d-flex gap-2 align-items-start">
      <input type="checkbox" class="form-check-input m-0 mt-1 flex-shrink-0" ${attrs}${on ? " checked" : ""}>
      <span class="min-w-0"><strong class="d-block text-break">${esc(label)}</strong><span class="text-secondary small text-break">${esc(sub)}</span></span></label>`;
    return `<p class="text-secondary">Diese Genres trägt kein Track, und weder Untergenres noch Aliase oder Zuordnungen hängen daran. Entfernt wird in einem Schreibvorgang: alles oder nichts.</p>
      <div class="list-group list-group-flush">${box("data-genre-pick-all", rows.every((r) => picked.has(r.genre)), "Alle auswählen", pickedCount(rows))}
      ${rows.map((r) => box(`data-genre-pick="${esc(r.genre)}"`, picked.has(r.genre), r.genre,
        `unter ${r.parent || "–"}${r.filtered ? " · steht im Genre-Filter" : ""} · Konfidenz ${percent(r.recommendation.confidence)}`)).join("")}</div>`;
  }

  // Nach einem Änderungskonflikt (`notice`) beginnt die Auswahl leer, sonst gilt die aus der Tabelle.
  function openBulk(notice) {
    const rows = removable(list.data);
    if (notice) {
      picked = new Set();
      list.render();
    }
    if (!rows.length) { panel.close(); return; }
    panel.open({
      sub: "Genre-Analyse", title: "Ungenutzte Genres entfernen", html: `<div id="genre-bulk-list">${bulkHtml(rows)}</div>`, notice, bulk: true,
      saveLabel: "Ausgewählte entfernen …", save: removePicked,
    });
  }

  async function removePicked() {
    const genres = removable(list.data).map((r) => r.genre).filter((g) => picked.has(g));
    if (!genres.length) { ccToast("warning", "Nichts ausgewählt", "Wähle mindestens ein Genre aus."); return; }
    const back = ccRememberFocus();
    const prepared = await prepare(() => ccGenreSolutions.planRemoval(genres));
    if (!prepared) return;
    await confirmAndWrite(prepared, {
      title: "Ausgewählte Genres entfernen?", confirmLabel: "Entfernen", danger: true, back, reopen: openBulk,
      text: [`Aus der Hierarchie entfernt werden: ${genres.map((g) => `„${g}“`).join(", ")}.`, ...prepared.warnings, "Wirkt erst nach einem Bot-Neustart."].join(" "),
    });
  }

  // Zähler und Häkchen der Tabelle folgen der Auswahl, ohne die Liste neu zu zeichnen.
  function syncPicks() {
    const counter = content.querySelector("[data-genre-count]");
    if (counter) counter.textContent = pickedCount(removable(list.data));
    content.querySelectorAll("[data-genre-pick]").forEach((box) => { box.checked = picked.has(box.dataset.genrePick); });
  }

  function pick({ checked, dataset }) {
    if (dataset.genrePick === undefined) picked = new Set(checked ? removable(list.data).map((r) => r.genre) : []);
    else if (checked) picked.add(dataset.genrePick);
    else picked.delete(dataset.genrePick);
    syncPicks();
  }

  content.addEventListener("click", (event) => {
    if (event.target.closest("[data-genre-bulk]")) openBulk();
    else if (event.target.closest("[data-genre-retry]")) list.load();
  });
  content.addEventListener("change", (event) => { if (event.target.dataset.genrePick !== undefined) pick(event.target); });
  document.getElementById("list-panel-body")?.addEventListener("change", (event) => {
    const { genrePick, genrePickAll } = event.target.dataset;
    if (!panel.current?.bulk || (genrePick === undefined && genrePickAll === undefined)) return;
    pick(event.target);
    const body = document.getElementById("genre-bulk-list");
    body.innerHTML = bulkHtml(removable(list.data));
    const again = genrePick === undefined ? body.querySelector("[data-genre-pick-all]")
      : [...body.querySelectorAll("[data-genre-pick]")].find((el) => el.dataset.genrePick === genrePick);
    again?.focus();
  });
})();
