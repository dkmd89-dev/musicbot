// control_center/static/pages/genre_solutions.js
// Lösungen der Genre-Analyse: Karten im Seitenpanel, Vorschau vorher/nachher und der passende
// Schreibaufruf mit Rücknahme. Welche Lösungen es gibt und was sie bewirken, entscheidet allein das
// Backend (`guidance`); hier wird nichts bewertet.
(function () {
  "use strict";

  const API = "/api/v1/admin/genre-analysis";
  const MAPPINGS = "/api/v1/admin/mappings";
  const HIERARCHY = `${MAPPINGS}/genre-hierarchy`;
  const ALIASES = `${MAPPINGS}/genre-aliases`;
  const FILTERS = `${MAPPINGS}/genre-filters`;
  const MAX_ARTISTS = 10;
  const { esc, fmt } = ccList;

  const LABELS = {
    merge: "Zusammenführen", separate: "Als eigenes Genre behalten", unfilter: "Verwenden", unlist: "Ausfiltern",
    alias: "Als Alias anlegen", subgenre: "Als Subgenre einordnen", remove: "Entfernen",
  };
  const RULES = { alias: "Genre-Alias", hierarchy: "Genre-Hierarchie", filter: "Genre-Filter", artists: "Artist-Zuordnung" };

  const same = (a, b) => String(a).toLowerCase() === String(b).toLowerCase();
  const hint = (text) => `<div class="d-flex gap-2 small text-break mt-2">${ccIcon("info", "icon-sm flex-shrink-0 mt-1")}<span>${esc(text)}</span></div>`;
  const steps = (solution) => `<ol class="mb-2 ps-3">${solution.steps.map((s) => `<li class="text-break">${esc(s)}</li>`).join("")}</ol>`;
  const effect = (solution) => `<div class="text-break"><span class="text-secondary">Danach:</span> ${esc(solution.effect)}</div>`;

  // Die Analyse und die Mapping-Datei passen nicht mehr zusammen: wie ein Änderungskonflikt behandeln.
  const outdated = () => Object.assign(new Error("Der Stand hat sich seit der Analyse geändert."), { status: 409 });

  // ── Karten ─────────────────────────────────────────────────────────────

  function cardHtml(item, solution) {
    const badge = (color, icon, text) => `<span class="badge bg-${color}-lt">${ccIcon(icon, "icon-sm me-1")}${text}</span>`;
    const tone = solution.recommended && solution.id !== "remove" ? "btn-primary" : solution.id === "remove" ? "btn-outline-danger" : "";
    // `blocked` sperrt nur den Knopf: Die Lösung bleibt lesbar, samt Grund.
    const action = solution.blocked
      ? `<div class="alert alert-warning mb-0 mt-3 text-break">${ccIcon("lock", "me-2")}${esc(`Derzeit nicht möglich: ${solution.blocked}`)}</div>`
      : `<button type="button" class="btn ${tone} mt-3" data-list-action="solve:${esc(solution.id)}" data-key="${esc(item.genre)}">${esc(LABELS[solution.id] || solution.title)} …</button>`;
    return `<div class="cc-genre-solution${solution.recommended ? " cc-genre-solution-best" : ""}">
      <div class="d-flex flex-wrap gap-2 align-items-center mb-1"><strong class="text-break">${esc(solution.title)}</strong>
        ${solution.recommended ? badge("teal", "check", "Empfohlen") : ""}${solution.destructive ? badge("yellow", "alert", "Entfernt eine Regel") : ""}</div>
      ${solution.basis ? `<div class="text-secondary small mb-2">${esc(solution.basis)}</div>` : ""}
      ${steps(solution)}${effect(solution)}${solution.notes.map(hint).join("")}${action}</div>`;
  }

  // ── Vorschau ───────────────────────────────────────────────────────────

  function artistsHtml(moves) {
    if (!moves?.length) return "";
    const more = moves.length > MAX_ARTISTS ? `<li class="text-secondary">und ${fmt(moves.length - MAX_ARTISTS)} weitere</li>` : "";
    return `<h4 class="mt-3 mb-1">Artist-Zuordnungen</h4><ul class="mb-0 ps-3">${moves.slice(0, MAX_ARTISTS).map((m) =>
      `<li class="text-break"><strong>${esc(m.artist)}</strong>: ${esc(m.before.join(", "))} → ${esc(m.after.join(", "))}</li>`).join("")}${more}</ul>`;
  }

  // Geänderte Regeln nebeneinander, unveränderte nur als Zeile.
  function previewHtml(item, solution, prepared) {
    const changed = solution.changes.filter((c) => c.before !== c.after);
    const kept = solution.changes.filter((c) => c.before === c.after);
    const name = (change) => RULES[change.rule] || change.rule;
    const column = (title, side) => `<div class="col-sm-6"><div class="cc-genre-solution h-100"><h4 class="mb-2">${title}</h4><dl class="mb-0">${changed.map((c) =>
      `<dt class="text-secondary fw-normal small">${esc(name(c))}</dt><dd class="mb-2 text-break${side === "after" ? " fw-bold" : ""}">${esc(c[side])}</dd>`).join("")}</dl></div></div>`;
    const tracks = item.tracks ? `${fmt(item.tracks)} ${item.tracks === 1 ? "Track trägt" : "Tracks tragen"} diesen Tag; die Tags selbst bleiben unverändert.` : "Kein Track trägt diesen Tag.";
    return `${changed.length ? `<div class="row g-2">${column("Vorher", "before")}${column("Nachher", "after")}</div>` : ""}
      ${kept.length ? `<div class="text-secondary small mt-2 text-break">Bleibt gleich: ${esc(kept.map((c) => `${name(c)} (${c.before})`).join(", "))}</div>` : ""}
      ${artistsHtml(prepared.artists)}
      <h4 class="mt-3 mb-1">Schritte</h4>${steps(solution)}${effect(solution)}
      <div class="text-secondary small mt-2">${esc(tracks)} Wirkt erst nach einem Bot-Neustart.</div>
      ${[...solution.notes, ...prepared.warnings.filter(Boolean)].map(hint).join("")}`;
  }

  // Dieselbe Aussage als Text, für die Rückfrage ohne Dialog.
  const previewText = (solution, prepared) =>
    [`${solution.steps.join(". ")}.`, solution.effect, ...solution.notes, ...prepared.warnings.filter(Boolean), "Wirkt erst nach einem Bot-Neustart."].join(" ");

  // ── Schreibaufrufe ─────────────────────────────────────────────────────

  // Jeder Plan prüft gegen den aktuellen Mapping-Stand, ohne zu schreiben, und liefert
  // { warnings, artists, write(reason), undo(result) }. `undo` gibt nichts zurück, wenn nichts geschrieben wurde.

  // Zurück auf die Version vor dem Speichern. Das ETag aus dem Speichern sorgt dafür, dass eine
  // spätere Änderung nicht mit zurückgesetzt wird.
  const restore = (url) => (saved) => (saved?.written !== false && saved?.backup_version_id
    ? () => ccApi("POST", `${url}/backups/${encodeURIComponent(saved.backup_version_id)}/restore`, { etag: saved.new_etag }) : undefined);

  // Der Stand vom Laden des Baums zählt: ändert er sich bis zum Speichern, lehnt das Backend ab.
  async function planHierarchy(change) {
    const current = await ccApi("GET", HIERARCHY);
    const entries = change(current.entries.map((e) => ({ genre: e.genre, parent: e.parent })));
    const preview = await ccApi("POST", `${HIERARCHY}/preview`, { entries });
    return {
      etag: current.etag, warnings: preview.warnings, undo: restore(HIERARCHY),
      write: (reason) => ccApi("PUT", HIERARCHY, { entries, etag: current.etag, reason }),
    };
  }

  // Nimmt genau ein Element aus der Liste; fehlt es schon, ist die Analyse veraltet.
  function without(values, genre, nameOf = (value) => value) {
    const rest = values.filter((value) => !same(nameOf(value), genre));
    if (rest.length !== values.length - 1) throw outdated();
    return rest;
  }

  // Entfernen, einzeln oder gesammelt: Das Backend prüft Empfehlung und Begründung selbst und schreibt alles oder nichts.
  async function planRemoval(genres) {
    const plan = await planHierarchy((entries) => entries.filter((e) => !genres.includes(e.genre)));
    return { ...plan, write: (reason) => ccApi("POST", `${API}/remove-genres`, { genres, etag: plan.etag, reason }) };
  }

  const PLANS = {
    remove: (item) => planRemoval([item.genre]),
    subgenre: (item, { target }) => planHierarchy((entries) => [...entries, { genre: item.genre, parent: target }]),
    unlist: (item) => planHierarchy((entries) => without(entries, item.genre, (e) => e.genre)),

    async alias(item, { target }) {
      const query = `?key=${encodeURIComponent(item.genre)}`;
      const preview = await ccApi("POST", `${ALIASES}/preview${query}`, { canonical: target });
      return {
        warnings: [...preview.warnings, preview.comment_warning], undo: restore(ALIASES),
        write: (reason) => ccApi("PUT", `${ALIASES}${query}`, { canonical: target, etag: preview.etag, reason }),
      };
    },

    async separate(item) {
      const impact = await ccApi("GET", `${ALIASES}/removal-preview?key=${encodeURIComponent(item.genre)}`);
      if (!same(impact.canonical, item.alias)) throw outdated();
      const query = new URLSearchParams({ key: item.genre, etag: impact.etag, acknowledged: String(impact.requires_acknowledgement) });
      return {
        warnings: [impact.comment_warning], undo: restore(ALIASES),
        write: (reason) => ccApi("DELETE", `${ALIASES}?${query}`, { reason }),
      };
    },

    async unfilter(item) {
      const current = await ccApi("GET", FILTERS);
      const values = without(current.values, item.genre);
      const preview = await ccApi("POST", `${FILTERS}/preview`, { values });
      return {
        warnings: [...preview.warnings, preview.comment_warning], undo: restore(FILTERS),
        write: (reason) => ccApi("PUT", FILTERS, { values, etag: current.etag, reason }),
      };
    },

    async merge(item) {
      const preview = await ccApi("GET", `${API}/merge-preview?genre=${encodeURIComponent(item.genre)}`);
      return {
        warnings: [], artists: preview.artists,
        write: (reason) => ccApi("POST", `${API}/merge`, { genre: item.genre, etag: preview.etag, reason }),
        // Betrifft zwei Dateien; das Backend nimmt beide zusammen zurück.
        undo: (saved) => (saved?.undo ? () => ccApi("POST", `${API}/merge/undo`, saved.undo) : undefined),
      };
    },
  };

  window.ccGenreSolutions = {
    labels: LABELS, planRemoval, previewHtml, previewText,
    cardsHtml: (item) => item.guidance.solutions.map((solution) => cardHtml(item, solution)).join(""),
    plan(item, solution) {
      const make = PLANS[solution.id];
      if (!make) throw new Error(`Die Lösung „${solution.title}“ kennt diese Oberfläche nicht. Bitte Seite neu laden.`);
      return make(item, solution);
    },
  };
})();
