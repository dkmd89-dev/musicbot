// control_center/static/pages/auto_learn_featured.js
// Auto Learn › Featured Artists: auto_learned_featured_artists.json verwalten.
// Alle Schreibzugriffe laufen über /api/v1/admin/auto-learn/featured-artists
// (Etag, Lock und Backup im Backend); die Seite schreibt nie direkt in Dateien.
(function () {
  "use strict";

  const API = "/api/v1/admin/auto-learn/featured-artists";
  const MAX_PRIMARY = 10;

  const state = {
    loading: false,
    data: null,
    error: null,
    busy: null,
    drafts: Object.create(null),
    filter: "ALL",
    search: "",
  };

  const root = document.getElementById("auto-learn-root");
  const content = document.getElementById("auto-learn-content");
  const refresh = document.getElementById("auto-learn-refresh");

  if (!root || !content) return;

  const fmt = (value) => Number(value || 0).toLocaleString("de-DE");
  const esc = (value) => _escapeHtml(value == null ? "" : String(value));
  const same = (a, b) => a.length === b.length && a.every((v, i) => v === b[i]);
  const editable = (item) => ["OBSERVED", "LEARNED"].includes(item.status);

  function findItem(artist) {
    return state.data?.results?.find((entry) => entry.artist === artist);
  }

  function draftOf(item) {
    if (!state.drafts[item.artist]) {
      state.drafts[item.artist] = {
        canonical: item.canonical || item.artist,
        primary: [...item.primary_artists],
        newPrimary: "",
      };
    }
    return state.drafts[item.artist];
  }

  function isDirty(item) {
    const draft = state.drafts[item.artist];
    if (!draft) return false;
    return (
      draft.canonical.trim() !== (item.canonical || item.artist) ||
      !same(draft.primary, item.primary_artists) ||
      Boolean(draft.newPrimary.trim())
    );
  }

  function statusBadge(item) {
    const map = {
      OBSERVED: ["bg-yellow-lt", "eye"],
      LEARNED: ["bg-teal-lt", "check"],
      CONFIRMED: ["bg-green-lt", "check"],
    };
    const [cls, icon] = map[item.status] || ["bg-secondary-lt", "info"];
    const manual = item.manual_floor ? " · manuell" : "";
    return `<span class="badge ${cls}">${ccIcon(icon, "icon-xs me-1")}${esc(item.status || "–")}${manual}</span>`;
  }

  function metric(label, value) {
    return `<div class="col-6 col-md-3"><div class="card card-sm h-100"><div class="card-body">
      <div class="subheader">${esc(label)}</div>
      <div class="h2 mb-0 text-teal">${esc(fmt(value))}</div>
    </div></div></div>`;
  }

  function visibleResults() {
    const needle = state.search.trim().toLocaleLowerCase("de-DE");
    return state.data.results.filter((item) => {
      if (state.filter !== "ALL" && item.status !== state.filter) return false;
      return !needle || item.artist.toLocaleLowerCase("de-DE").includes(needle);
    });
  }

  function renderRows(results) {
    return results.map((item, index) => {
      const id = `featured-${index}`;
      if (!editable(item)) {
        return `<tr>
          <td class="text-break"><strong>${esc(item.artist)}</strong>
            <div class="mt-1">${statusBadge(item)}</div></td>
          <td class="text-secondary small" colspan="3">
            ${esc(fmt(item.observations))} Beobachtungen · ${esc(item.primary_artists.join(", ") || "–")}
            · Status ${esc(item.status)} wird hier nicht bearbeitet.</td>
        </tr>`;
      }

      const draft = draftOf(item);
      const chips = draft.primary.map((name, i) =>
        `<span class="badge bg-secondary-lt me-1 mb-1">${esc(name)}
          <button type="button" class="btn btn-ghost-secondary btn-sm p-0 ms-1"
            data-feat-action="remove-primary" data-feat-artist="${esc(item.artist)}"
            data-feat-index="${i}" aria-label="${esc(name)} entfernen">${ccIcon("x", "icon-xs")}</button>
        </span>`).join("");
      const busySave = state.busy === `${item.artist}:save`;
      const busyPromote = state.busy === `${item.artist}:promote`;
      const busyDelete = state.busy === `${item.artist}:delete`;

      return `<tr>
        <td class="text-break">
          <label class="form-label" for="${id}-name">Artist</label>
          <input class="form-control form-control-sm" id="${id}-name" type="text" maxlength="200"
            data-feat-name="${esc(item.artist)}" value="${esc(draft.canonical)}">
          <div class="mt-2">${statusBadge(item)}</div>
          <div class="text-secondary small mt-1">${esc(fmt(item.observations))} Beobachtungen</div>
        </td>
        <td>
          <label class="form-label" for="${id}-primary">Primary Artists</label>
          <div class="mb-2">${chips || '<span class="text-secondary small">Keine Primary Artists</span>'}</div>
          <div class="input-group input-group-sm">
            <input class="form-control" id="${id}-primary" type="text" maxlength="200"
              placeholder="Primary Artist hinzufügen"
              data-feat-new-primary="${esc(item.artist)}" value="${esc(draft.newPrimary)}">
            <button type="button" class="btn btn-outline-secondary"
              data-feat-action="add-primary" data-feat-artist="${esc(item.artist)}">
              ${ccIcon("plus", "icon-sm me-1")}Hinzufügen</button>
          </div>
          <div class="d-flex flex-wrap gap-2 mt-2">
            <button type="button" class="btn btn-primary btn-sm" data-feat-action="save"
              data-feat-artist="${esc(item.artist)}" ${busySave ? "disabled" : ""}>
              ${ccIcon("check", "icon-sm me-1")}Speichern</button>
            ${item.status === "OBSERVED" ? `<button type="button" class="btn btn-outline-success btn-sm"
              data-feat-action="promote" data-feat-artist="${esc(item.artist)}" ${busyPromote ? "disabled" : ""}>
              ${ccIcon("check", "icon-sm me-1")}OBSERVED → LEARNED</button>` : ""}
            <button type="button" class="btn btn-outline-danger btn-sm" data-feat-action="delete"
              data-feat-artist="${esc(item.artist)}" ${busyDelete ? "disabled" : ""}>
              ${ccIcon("trash", "icon-sm me-1")}Verwerfen</button>
          </div>
        </td>
        <td class="text-break small">${item.sources.map((s) => `<span class="badge bg-purple-lt me-1">${esc(s)}</span>`).join("") || "–"}</td>
        <td class="text-break small">${esc(item.last_observed_track || "–")}</td>
      </tr>`;
    }).join("");
  }

  function renderData(data) {
    if (data.error) {
      return `<div class="alert alert-danger" role="alert">${ccIcon("alert", "me-2")}${esc(data.error)}</div>`;
    }
    const counts = data.counts || {};
    const filters = ["ALL", "OBSERVED", "LEARNED", "CONFIRMED"].map((f) =>
      `<button type="button" class="btn btn-sm ${state.filter === f ? "btn-primary" : "btn-outline-secondary"}"
        data-feat-filter="${f}">${f === "ALL" ? "Alle" : f}</button>`).join("");

    const head = `<div class="row row-cards mb-3">
      ${metric("Einträge", data.total)}${metric("OBSERVED", counts.OBSERVED)}
      ${metric("LEARNED", counts.LEARNED)}${metric("CONFIRMED", counts.CONFIRMED)}
    </div>
    <div class="alert alert-info" role="note">${ccIcon("info", "me-2")}
      Featured Artists werden nur beobachtet und haben keine Laufzeitwirkung auf Artist- oder Genre-Zuordnung.
      Verworfene Namen beginnen bei erneutem Auftreten wieder bei OBSERVED.</div>
    <div class="d-flex flex-wrap gap-2 align-items-center mb-3">
      <div class="btn-list">${filters}</div>
      <label class="visually-hidden" for="featured-search">Featured Artists durchsuchen</label>
      <input id="featured-search" type="search" class="form-control form-control-sm w-auto"
        placeholder="Suchen …" value="${esc(state.search)}">
    </div>`;

    const results = visibleResults();
    if (!results.length) {
      return head + `<div class="empty"><div class="empty-icon">${ccIcon("inbox")}</div>
        <p class="empty-title">Keine Einträge</p>
        <p class="empty-subtitle text-secondary">Für diesen Filter gibt es keine Featured Artists.</p></div>`;
    }
    return head + `<div class="table-responsive"><table class="table table-vcenter card-table">
      <thead><tr><th>Artist</th><th>Primary Artists bearbeiten</th><th>Quellen</th><th>Letzter Track</th></tr></thead>
      <tbody>${renderRows(results)}</tbody></table></div>`;
  }

  function render() {
    if (state.loading) return ccState.loading(content);
    if (state.error) {
      const err = state.error;
      if (err.status === 401) return;
      if (err.status === 403) return ccState.denied(content);
      const retryable = !err.status || err.status >= 500;
      return ccState.error(content, `Featured Artists nicht erreichbar: ${err.message || "Unbekannter Fehler"}`,
        retryable ? load : undefined);
    }
    if (!state.data) return ccState.empty(content, "Keine Daten", "Über „Neu laden“ erneut versuchen.");
    content.innerHTML = renderData(state.data);
  }

  async function load() {
    state.loading = true;
    state.error = null;
    state.busy = null;
    render();
    try {
      state.data = await ccApi("GET", API);
      // Daten und ETag bilden eine Einheit: alte Entwürfe verwerfen.
      state.drafts = Object.create(null);
    } catch (err) {
      state.data = null;
      state.error = err;
    }
    state.loading = false;
    render();
  }

  function errorMessage(err) {
    const detail = err.data?.detail;
    return (typeof detail === "string" ? detail : detail?.message) ||
      err.data?.error?.message || err.message || "Unbekannter Fehler";
  }

  async function mutate(artist, kind, request, okTitle, failTitle) {
    state.busy = `${artist}:${kind}`;
    render();
    try {
      const result = await request();
      ccToast("ok", okTitle, result?.message || "Gespeichert.");
      state.busy = null;
      await load();
    } catch (err) {
      state.busy = null;
      if (err.status === 409) {
        ccToast("warning", "Änderungskonflikt", "Die Datei wurde zwischenzeitlich geändert. Die aktuellen Daten werden neu geladen.");
        await load();
        return;
      }
      ccToast("error", failTitle, errorMessage(err));
      render();
    }
  }

  const url = (artist, extra = "") => `${API}${extra}?name=${encodeURIComponent(artist)}`;

  function save(artist) {
    const item = findItem(artist);
    if (!item) return;
    const draft = draftOf(item);
    if (!draft.canonical.trim()) {
      ccToast("warning", "Name fehlt", "Bitte einen Artist-Namen eintragen.");
      return;
    }
    return mutate(artist, "save", () => ccApi("PUT", url(artist), {
      canonical: draft.canonical.trim(),
      primary_artists: draft.primary,
      expected_etag: state.data.etag,
    }), "Gespeichert", "Speichern fehlgeschlagen");
  }

  async function promote(artist) {
    const item = findItem(artist);
    if (!item) return;
    if (isDirty(item)) {
      ccToast("warning", "Ungespeicherte Änderungen", "Bitte zuerst speichern, danach hochstufen.");
      return;
    }
    const ok = await ccConfirm({
      title: "OBSERVED auf LEARNED setzen?",
      text: `${artist} wird als LEARNED markiert. Die Beobachtungszahl bleibt unverändert; die Pipeline stuft den Status nicht mehr zurück.`,
      confirmLabel: "Auf LEARNED setzen",
      danger: false,
    });
    if (!ok) return;
    return mutate(artist, "promote", () => ccApi("POST", url(artist, "/promote"),
      { expected_etag: state.data.etag }), "Auf LEARNED gesetzt", "Hochstufen fehlgeschlagen");
  }

  async function discard(artist) {
    const ok = await ccConfirm({
      title: "Featured Artist verwerfen?",
      text: `Der Eintrag „${artist}“ wird aus auto_learned_featured_artists.json entfernt (ein Backup wird angelegt).`,
      confirmLabel: "Verwerfen",
      danger: true,
    });
    if (!ok) return;
    return mutate(artist, "delete", () => ccApi("DELETE",
      `${url(artist)}&expected_etag=${encodeURIComponent(state.data.etag)}`),
      "Verworfen", "Verwerfen fehlgeschlagen");
  }

  function localAction(button) {
    const artist = button.dataset.featArtist;
    const item = findItem(artist);
    if (!item) return true;
    const draft = draftOf(item);
    const action = button.dataset.featAction;

    if (action === "add-primary") {
      const name = (root.querySelector(`[data-feat-new-primary="${CSS.escape(artist)}"]`)?.value || "").trim();
      if (!name) return ccToast("warning", "Name fehlt", "Bitte zuerst einen Namen eingeben."), true;
      if (draft.primary.some((v) => v.toLocaleLowerCase("de-DE") === name.toLocaleLowerCase("de-DE"))) {
        return ccToast("warning", "Bereits vorhanden", "Dieser Primary Artist ist bereits eingetragen."), true;
      }
      if (draft.primary.length >= MAX_PRIMARY) {
        return ccToast("warning", "Limit erreicht", `Maximal ${MAX_PRIMARY} Primary Artists sind erlaubt.`), true;
      }
      draft.primary.push(name);
      draft.newPrimary = "";
      render();
      return true;
    }
    if (action === "remove-primary") {
      draft.primary.splice(Number(button.dataset.featIndex), 1);
      render();
      return true;
    }
    return false;
  }

  root.addEventListener("click", (event) => {
    const filter = event.target.closest("[data-feat-filter]");
    if (filter) {
      state.filter = filter.dataset.featFilter;
      render();
      return;
    }
    const button = event.target.closest("[data-feat-action]");
    if (!button) return;
    if (localAction(button)) return;
    const artist = button.dataset.featArtist;
    if (button.dataset.featAction === "save") save(artist);
    else if (button.dataset.featAction === "promote") promote(artist);
    else if (button.dataset.featAction === "delete") discard(artist);
  });

  root.addEventListener("input", (event) => {
    if (event.target.id === "featured-search") {
      // Nur die Tabelle neu zeichnen, damit der Fokus im Suchfeld erhalten bleibt.
      state.search = event.target.value;
      const caret = event.target.selectionStart;
      render();
      const input = document.getElementById("featured-search");
      input?.focus();
      input?.setSelectionRange(caret, caret);
      return;
    }
    const name = event.target.closest("[data-feat-name]");
    if (name) {
      const item = findItem(name.dataset.featName);
      if (item) draftOf(item).canonical = name.value;
      return;
    }
    const added = event.target.closest("[data-feat-new-primary]");
    if (added) {
      const item = findItem(added.dataset.featNewPrimary);
      if (item) draftOf(item).newPrimary = added.value;
    }
  });

  refresh?.addEventListener("click", load);
  checkAuth().then((authenticated) => {
    if (authenticated) load();
  });
})();
