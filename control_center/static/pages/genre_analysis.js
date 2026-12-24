// control_center/static/pages/genre_analysis.js
// Mapping Checks, Reiter „Genre-Analyse“: Tabelle der Genres mit Status und Empfehlung,
// Details im Seitenpanel. Bewertet wird ausschließlich im Backend. Übernommen wird eine
// Empfehlung nur nach Vorschau und Bestätigung über die bestehenden Mapping-Endpunkte.
(function () {
  "use strict";

  const content = document.getElementById("mapping-checks-content");
  if (!content || content.dataset.checkTab !== "genres") return;

  const API = "/api/v1/admin/genre-analysis";
  const MAPPINGS = "/api/v1/admin/mappings";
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
  const APPLICABLE = ["alias", "subgenre", "remove"];

  const status = (item) => STATUS[item.status] || ["neutral", item.status];
  // [Art, Text] je Badge: Status oder Konfliktursachen, dann Zusätze und Entscheidung.
  const badgeList = (item) => {
    const kinds = item.status === "CONFLICT" ? item.conflict_kinds || [] : [];
    return [
      ...(kinds.length ? kinds.map((k) => ["error", CONFLICTS[k] || "Konflikt"]) : [status(item)]),
      // „Ungenutzt“ ist als Status bereits das erste Badge.
      ...(item.status === "CONFLICT" && !item.tracks ? [["neutral", "Ungenutzt"]] : []),
      ...item.flags.map((f) => ["neutral", FLAGS[f] || f]),
      ...(item.decision ? [["ok", DECISIONS[item.decision] || item.decision]] : [])];
  };
  const badges = (item) => badgeList(item).map((badge) => ccStatusBadge(...badge)).join(" ");
  const action = (item) => {
    const { action: kind, target } = item.recommendation;
    return {
      none: "Nichts zu tun", tags_stale: `Mapping wirkt (→ ${target}), Tag ist alt`, alias: `Als Alias zu „${target}“`,
      subgenre: `Als Subgenre von „${target}“`, remove: "Aus der Hierarchie entfernen", keep: "Behalten",
      manual_review: "Manuell prüfen",
    }[kind] || kind;
  };
  const percent = (value) => `${Math.round(value * 100)} %`;
  const count = (value, one, many) => `${fmt(value)} ${value === 1 ? one : many}`;
  const usage = (item) => (item.tracks
    ? `${count(item.tracks, "Track", "Tracks")} · ${count(item.albums, "Album", "Alben")}` : "Nicht verwendet");

  const isStale = (item) => item.flags.includes("STALE_TAG");
  // Jeder offene Befund steht oben, auch „Aus der Hierarchie entfernen“; „Info“ enthält nur, was nichts verlangt.
  const groupOf = (item) => (item.status === "CONFLICT" ? "conflict" : item.open ? "decision" : "info");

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
        ["conflict", "Konflikte", "red"],
        ["decision", "Entscheidungen", "yellow", "Offene Befunde außer Konflikten."],
        ["stale", "Alte Tags", "", "Verwendete Tags, die nur über einen Alias aufgelöst werden: Das Mapping wirkt, der Tag in Navidrome ist alt."],
        ["unused", "Ungenutzt", "", "Hierarchie-Genres ohne Track. Widersprüchliche zählen unter „Konflikte“."]],
      test: (item, value) => (value === "stale" ? isStale(item) : value === "unused" ? item.status === "UNUSED" : groupOf(item) === value),
    },
    groups: {
      options: [
        ["conflict", "Konflikte", "red"], ["decision", "Entscheidungen nötig", "yellow"],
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
    notice: (data) => (data.available ? ""
      : `<div class="alert alert-warning" role="alert">${ccIcon("alert", "me-2")}<strong>Die Genre-Analyse ist deaktiviert.</strong>
        <div class="mt-1 text-break">${esc(data.message)}</div></div>`) + bulkBar(data),
    head: ["<th>Genre</th>", wideHead("Verwendung"), wideHead("Status"), wideHead("Empfehlung")],
    row: (item) => [
      `<td class="text-break"><strong>${esc(item.genre)}</strong>${mobileLine(`${badges(item)}<div>${esc(usage(item))}</div><div>${esc(action(item))}</div>`)}</td>`,
      wide(`<span class="text-secondary small">${esc(usage(item))}</span>`, "text-nowrap"),
      wide(badges(item)),
      wide(esc(action(item))),
    ],
    actions: () => [{ id: "review", icon: "eye", label: "Prüfen", tone: "primary" }],
    onAction: (id, item) => {
      if (id === "review") openDetail(item);
      else if (id === "reopen") reopen(item);
      else decide(item, id);
    },
    emptyTitle: "Keine Genres", emptyText: "Es gibt nichts zu bewerten.",
  });

  // ── Details ────────────────────────────────────────────────────────────

  const section = (title, body) => (body ? `<h4 class="mt-3 mb-2">${esc(title)}</h4>${body}` : "");
  const bullets = (values) => (values.length ? `<ul class="mb-0 ps-3">${values.map((v) => `<li class="text-break">${esc(v)}</li>`).join("")}</ul>` : "");
  const facts = (rows) => `<dl class="row mb-0">${rows.filter(([, v]) => v !== "" && v !== null).map(([k, v]) =>
    `<dt class="col-5 text-secondary fw-normal">${esc(k)}</dt><dd class="col-7 text-break mb-1">${esc(v)}</dd>`).join("")}</dl>`;
  const names = (values) => (values.length ? `${values.slice(0, 15).join(", ")}${values.length > 15 ? ` (+${values.length - 15})` : ""}` : "–");

  // Kopf des Panels: was ist los, wie viel hängt daran, warum. Die Abschnitte darunter wiederholen das nicht.
  function summaryHtml(item) {
    const { reasons } = item.recommendation;
    const figures = [["Tracks", item.tracks], ["Alben", item.albums], ["Artists", item.artists]].map(([label, value]) =>
      `<div class="col-4"><div class="h2 mb-0">${esc(fmt(value))}</div><div class="text-secondary small">${label}</div></div>`).join("");
    return `<div>${badges(item)}</div><div class="row g-2 text-center my-2">${figures}</div>`
      + (reasons.length === 1 ? `<div class="text-break">${esc(reasons[0])}</div>` : bullets(reasons));
  }

  function detailHtml(item) {
    const rec = item.recommendation;
    // Der Baum zeigt den Knoten selbst; fehlt das Genre dort noch, das vorgeschlagene Elterngenre.
    const links = item.topics.map((t) => {
      const [label, query] = t === "alias"
        ? ["Genre-Aliase", `type=genre-aliases&q=${encodeURIComponent(item.genre)}`]
        : ["Genre-Hierarchie", `type=genre-hierarchy&focus=${encodeURIComponent(item.in_hierarchy ? item.genre : rec.target || item.genre)}`];
      return `<a class="btn" href="${esc(apiUrl(`/mappings?${query}`))}">${ccIcon("arrow-right", "icon-sm me-1")}${label}</a>`;
    }).join("");
    const button = (id, label, title) => `<button type="button" class="btn" data-list-action="${id}" data-key="${esc(item.genre)}"${title ? ` title="${esc(title)}"` : ""}>${label}</button>`;
    let decision = "";
    if (item.check && !item.decision) {
      decision = button("rejected", "Eigenständig behalten", "Empfehlung ablehnen – Genre bleibt eigenständig bestehen")
        + button("ignored", "Ignorieren") + button("deferred", "Zurückstellen");
    } else if (item.check && item.decision !== "confirmed") {
      decision = button("reopen", "Wieder öffnen");
    }
    const group = (html) => (html ? `<div class="d-flex flex-wrap gap-2 cc-genre-actions">${html}</div>` : "");
    const actions = decision || links
      ? `<div class="mt-4">${group(decision)}${decision && links ? '<hr class="my-3">' : ""}${group(links)}</div>` : "";
    return summaryHtml(item)
      + section("Empfehlung", `<div class="fw-bold text-break">${esc(action(item))}</div>
        <div class="text-secondary small">Konfidenz ${esc(percent(rec.confidence))} – ${esc(rec.confidence_reason)}</div>`)
      + section("Mögliche Nebenwirkungen", bullets(rec.side_effects))
      + section("Verwendung in Navidrome", item.tracks ? facts([
        ["Als erstes Genre", count(item.primary_tracks, "Track", "Tracks")],
        ["Häufigste Artists", item.top_artists.map((a) => `${a.name} (${a.tracks})`).join(", ")],
      ]) + (item.sample_tracks.length ? `<div class="text-secondary small mt-2">Beispiel-Tracks</div>${bullets(item.sample_tracks)}` : "") : "")
      + section("Abhängigkeiten", facts([
        ["Alias auf", item.alias || "–"],
        ["Hierarchie", item.in_hierarchy ? (item.parent ? `unter ${item.parent} (Tiefe ${item.depth})` : "Wurzel") : "nicht enthalten"],
        ["Genre-Filter", item.filtered ? "enthalten" : "–"],
        ["Artists (manuell)", names(item.manual_artists)], ["Artists (gelernt)", names(item.learned_artists)], ["Channels", names(item.channels)],
      ]))
      + section("Auflösung zur Laufzeit", facts([["Externe Tags", item.normalized], ["Library-Prüfung", item.normalized_exact]]))
      + section("Datenquellen", bullets(rec.sources))
      + actions;
  }

  function openDetail(item) {
    const applicable = APPLICABLE.includes(item.recommendation.action) && item.open;
    panel.open({
      sub: "Genre prüfen", title: item.genre, html: detailHtml(item),
      saveLabel: "Änderung übernehmen …", save: applicable ? () => apply(item) : undefined,
    });
  }

  // ── Aktionen ───────────────────────────────────────────────────────────

  async function decide(item, reason) {
    const title = { rejected: "Genre eigenständig behalten?", ignored: "Befund ignorieren?", deferred: "Befund zurückstellen?" }[reason];
    if (!title) return;
    const note = await ccPrompt({
      title, label: "Begründung",
      text: `„${item.genre}“: ${action(item)}. Der Befund zählt danach nicht mehr als offen; an den Mappings ändert sich nichts.`,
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

  // Setzt die Mapping-Datei auf die Version vor dem Speichern zurück. Das ETag aus dem Speichern
  // sorgt dafür, dass eine spätere Änderung nicht mit zurückgesetzt wird.
  async function restore(url, saved) {
    const done = await list.mutate(
      () => ccApi("POST", `${url}/backups/${encodeURIComponent(saved.backup_version_id)}/restore`, { etag: saved.new_etag }),
      { ok: "Änderung zurückgenommen", fail: "Rückgängig fehlgeschlagen" });
    if (done) window.ccMappingRestart?.refresh();
  }

  // Entfernen, einzeln oder gesammelt: Das Backend prüft Empfehlung und Begründung selbst und schreibt alles oder nichts.
  async function planRemoval(genres) {
    const url = `${MAPPINGS}/genre-hierarchy`;
    const current = await ccApi("GET", url);
    const entries = current.entries.filter((e) => !genres.includes(e.genre)).map((e) => ({ genre: e.genre, parent: e.parent }));
    const preview = await ccApi("POST", `${url}/preview`, { entries });
    return {
      url, warnings: preview.warnings,
      text: genres.length === 1 ? `„${genres[0]}“ wird aus der Hierarchie entfernt.`
        : `Aus der Hierarchie entfernt werden: ${genres.map((g) => `„${g}“`).join(", ")}.`,
      write: (reason) => ccApi("POST", `${API}/remove-genres`, { genres, etag: current.etag, reason }),
    };
  }

  // Liefert Vorschau und Schreibaufruf gegen den aktuellen Mapping-Stand.
  async function plan(item) {
    const { action: kind, target } = item.recommendation;
    if (kind === "remove") return planRemoval([item.genre]);
    if (kind === "alias") {
      const url = `${MAPPINGS}/genre-aliases`;
      const query = `?key=${encodeURIComponent(item.genre)}`;
      const preview = await ccApi("POST", `${url}/preview${query}`, { canonical: target });
      return {
        url, text: `Neuer Alias „${item.genre}“ → „${target}“.`, warnings: [...preview.warnings, preview.comment_warning],
        write: (reason) => ccApi("PUT", `${url}${query}`, { canonical: target, etag: preview.etag, reason }),
      };
    }
    const url = `${MAPPINGS}/genre-hierarchy`;
    const current = await ccApi("GET", url);
    const entries = [...current.entries.map((e) => ({ genre: e.genre, parent: e.parent })), { genre: item.genre, parent: target }];
    const preview = await ccApi("POST", `${url}/preview`, { entries });
    return {
      url, text: `„${item.genre}“ wird Untergenre von „${target}“.`,
      warnings: preview.warnings,
      // Der Stand vom Laden des Baums zählt: ändert er sich dazwischen, lehnt das Backend ab.
      write: (reason) => ccApi("PUT", url, { entries, etag: current.etag, reason }),
    };
  }

  async function apply(item) {
    panel.setBusy(true);
    let prepared = null;
    try {
      // Die Empfehlung kann veraltet sein: nur übernehmen, was die Analyse jetzt noch vorschlägt.
      const fresh = (await ccApi("GET", API)).rows.find((r) => r.genre === item.genre);
      if (!fresh || !fresh.open || fresh.recommendation.action !== item.recommendation.action
        || fresh.recommendation.target !== item.recommendation.target) {
        ccToast("warning", "Empfehlung veraltet", "Die Daten wurden zwischenzeitlich geändert. Der aktuelle Stand wird geladen.");
        panel.close();
        await list.load();
        return;
      }
      prepared = await plan(fresh);
    } catch (err) {
      if (err.status !== 401) ccToast("error", "Vorschau fehlgeschlagen", err.message || "Unbekannter Fehler");
      return;
    } finally {
      panel.setBusy(false);
    }
    await confirmAndWrite(prepared, item.recommendation.action === "remove");
  }

  async function confirmAndWrite(prepared, removes, reopen) {
    const reason = await ccPrompt({
      title: "Änderung übernehmen?", label: "Begründung", required: removes, danger: removes,
      text: [prepared.text, ...prepared.warnings.filter(Boolean), "Wirkt erst nach einem Bot-Neustart."].join(" "),
      confirmLabel: removes ? "Entfernen" : "Übernehmen",
    });
    if (reason === null) return;
    const saved = await list.mutate(() => prepared.write(reason), {
      ok: "Mapping gespeichert – Neustart erforderlich", fail: "Speichern fehlgeschlagen", reopen,
      undo: (result) => result?.written && result.backup_version_id && (() => restore(prepared.url, result)),
    });
    if (saved) window.ccMappingRestart?.refresh();
  }

  // ── Gesammelt entfernen ────────────────────────────────────────────────

  const removable = (data) => data.rows.filter((r) => r.open && r.recommendation.action === "remove");
  // Ausgewählte Genres; beim Öffnen leer, denn Entfernen wird nie vorausgewählt.
  let picked = new Set();

  // Einstieg über der Liste. Ein einzelnes Genre braucht ihn nicht, dafür gibt es „Prüfen“.
  function bulkBar(data) {
    const count = removable(data).length;
    return count < 2 ? "" : `<div class="alert alert-info d-flex flex-wrap align-items-center gap-2">${ccIcon("info")}
      <span><strong>${fmt(count)} ungenutzte Genres</strong> können aus der Hierarchie entfernt werden</span>
      <button type="button" class="btn btn-sm btn-primary ms-auto" data-genre-bulk>Gesammelt prüfen</button></div>`;
  }

  function bulkHtml(rows) {
    const box = (attrs, on, label, sub) => `<label class="list-group-item px-0 d-flex gap-2 align-items-start">
      <input type="checkbox" class="form-check-input m-0 mt-1 flex-shrink-0" ${attrs}${on ? " checked" : ""}>
      <span class="min-w-0"><strong class="d-block text-break">${esc(label)}</strong><span class="text-secondary small text-break">${esc(sub)}</span></span></label>`;
    return `<p class="text-secondary">Diese Genres trägt kein Track, und weder Untergenres noch Aliase oder Zuordnungen hängen daran. Entfernt wird in einem Schreibvorgang: alles oder nichts.</p>
      <div class="list-group list-group-flush">${box("data-genre-pick-all", picked.size === rows.length, "Alle auswählen", `${fmt(picked.size)} von ${fmt(rows.length)} ausgewählt`)}
      ${rows.map((r) => box(`data-genre-pick="${esc(r.genre)}"`, picked.has(r.genre), r.genre,
        `unter ${r.parent || "–"}${r.filtered ? " · steht im Genre-Filter" : ""} · Konfidenz ${percent(r.recommendation.confidence)}`)).join("")}</div>`;
  }

  function openBulk(notice) {
    const rows = removable(list.data);
    if (!rows.length) { panel.close(); return; }
    picked = new Set();
    panel.open({
      sub: "Genre-Analyse", title: "Ungenutzte Genres entfernen", html: `<div id="genre-bulk-list">${bulkHtml(rows)}</div>`, notice, bulk: true,
      saveLabel: "Ausgewählte entfernen …", save: removePicked,
    });
  }

  async function removePicked() {
    const genres = removable(list.data).map((r) => r.genre).filter((g) => picked.has(g));
    if (!genres.length) { ccToast("warning", "Nichts ausgewählt", "Wähle mindestens ein Genre aus."); return; }
    let prepared = null;
    panel.setBusy(true);
    try {
      prepared = await planRemoval(genres);
    } catch (err) {
      if (err.status !== 401) ccToast("error", "Vorschau fehlgeschlagen", err.message || "Unbekannter Fehler");
      return;
    } finally {
      panel.setBusy(false);
    }
    await confirmAndWrite(prepared, true, openBulk);
  }

  content.addEventListener("click", (event) => { if (event.target.closest("[data-genre-bulk]")) openBulk(); });
  document.getElementById("list-panel-body")?.addEventListener("change", (event) => {
    const { genrePick, genrePickAll } = event.target.dataset;
    if (!panel.current?.bulk || (genrePick === undefined && genrePickAll === undefined)) return;
    const rows = removable(list.data);
    if (genrePick === undefined) picked = new Set(event.target.checked ? rows.map((r) => r.genre) : []);
    else if (event.target.checked) picked.add(genrePick);
    else picked.delete(genrePick);
    const body = document.getElementById("genre-bulk-list");
    body.innerHTML = bulkHtml(rows);
    const again = genrePick === undefined ? body.querySelector("[data-genre-pick-all]")
      : [...body.querySelectorAll("[data-genre-pick]")].find((el) => el.dataset.genrePick === genrePick);
    again?.focus();
  });
})();
