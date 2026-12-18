// control_center/static/pages/auto_learn_aliases.js
// Auto Learn › Artist Aliases: auto_learned_artist_aliases.json verwalten.
// Alle Schreibzugriffe laufen über /api/v1/admin/auto-learn/artist-aliases.
// Manuelle Zuordnungen (artist_overrides, known_artists) werden nie verändert;
// das Backend lehnt kollidierende Aliase ab und markiert Auffälligkeiten.
(function () {
  "use strict";

  const API = "/api/v1/admin/auto-learn/artist-aliases";

  const WARNINGS = {
    self_alias: "Alias zeigt auf sich selbst (wird zur Laufzeit ignoriert)",
    raw_in_overrides: "Name steht auch in artist_overrides.json (manuell hat Vorrang)",
    raw_in_known_artists: "Name steht auch in known_artists.yaml (manuell hat Vorrang)",
    canonical_is_alias: "Ziel ist selbst ein Alias (Kette)",
    raw_is_target: "Name ist Ziel eines anderen Alias (Kette)",
  };

  const state = { loading: false, data: null, error: null, busy: null, drafts: Object.create(null), search: "", newRaw: "", newCanonical: "" };

  const root = document.getElementById("auto-learn-root");
  const content = document.getElementById("auto-learn-content");
  const refresh = document.getElementById("auto-learn-refresh");

  if (!root || !content) return;

  const fmt = (value) => Number(value || 0).toLocaleString("de-DE");
  const esc = (value) => _escapeHtml(value == null ? "" : String(value));
  const findItem = (raw) => state.data?.results?.find((entry) => entry.raw === raw);
  const draftValue = (item) => (item.raw in state.drafts ? state.drafts[item.raw] : item.canonical);

  function renderData(data) {
    if (data.error) {
      return `<div class="alert alert-danger" role="alert">${ccIcon("alert", "me-2")}${esc(data.error)}</div>`;
    }
    const needle = state.search.trim().toLocaleLowerCase("de-DE");
    const results = data.results.filter((item) =>
      !needle || item.raw.toLocaleLowerCase("de-DE").includes(needle) || item.canonical.toLocaleLowerCase("de-DE").includes(needle));

    const head = `<div class="alert alert-warning" role="note">${ccIcon("alert", "me-2")}
        Aliase wirken zur Laufzeit auf die Artist-Erkennung. Änderungen werden erst nach einem Bot-Neustart aktiv.</div>
      <div class="row row-cards mb-3"><div class="col-6 col-md-3"><div class="card card-sm h-100"><div class="card-body">
        <div class="subheader">Aliase</div><div class="h2 mb-0 text-teal">${esc(fmt(data.total))}</div>
      </div></div></div></div>
      <form id="alias-create-form" class="row g-2 align-items-end mb-3" autocomplete="off">
        <div class="col-12 col-md"><label class="form-label" for="alias-new-raw">Alias (Rohname)</label>
          <input id="alias-new-raw" class="form-control form-control-sm" maxlength="200" value="${esc(state.newRaw)}"></div>
        <div class="col-12 col-md"><label class="form-label" for="alias-new-canonical">Kanonischer Artist</label>
          <input id="alias-new-canonical" class="form-control form-control-sm" maxlength="200" value="${esc(state.newCanonical)}"></div>
        <div class="col-12 col-md-auto"><button type="submit" class="btn btn-primary btn-sm">
          ${ccIcon("plus", "icon-sm me-1")}Alias anlegen</button></div>
      </form>
      <div class="mb-3"><label class="visually-hidden" for="alias-search">Aliase durchsuchen</label>
        <input id="alias-search" type="search" class="form-control form-control-sm w-auto" placeholder="Suchen …" value="${esc(state.search)}"></div>`;

    if (!results.length) {
      return head + `<div class="empty"><div class="empty-icon">${ccIcon("inbox")}</div>
        <p class="empty-title">Keine Aliase</p><p class="empty-subtitle text-secondary">Keine Einträge für diesen Filter.</p></div>`;
    }

    const rows = results.map((item, index) => {
      const warnings = item.warnings.map((w) =>
        `<span class="badge bg-yellow-lt me-1 mb-1">${esc(WARNINGS[w] || w)}</span>`).join("");
      const dirty = draftValue(item) !== item.canonical;
      return `<tr>
        <td class="text-break"><strong>${esc(item.raw)}</strong><div class="mt-1">${warnings}</div></td>
        <td><label class="visually-hidden" for="alias-${index}">Kanonischer Artist für ${esc(item.raw)}</label>
          <input id="alias-${index}" class="form-control form-control-sm" maxlength="200"
            data-alias-input="${esc(item.raw)}" value="${esc(draftValue(item))}"></td>
        <td class="text-nowrap">
          <button type="button" class="btn btn-primary btn-sm" data-alias-action="save"
            data-alias-raw="${esc(item.raw)}" ${dirty && state.busy !== item.raw ? "" : "disabled"}>
            ${ccIcon("check", "icon-sm me-1")}Speichern</button>
          <button type="button" class="btn btn-outline-danger btn-sm" data-alias-action="delete"
            data-alias-raw="${esc(item.raw)}" ${state.busy === item.raw ? "disabled" : ""}>
            ${ccIcon("trash", "icon-sm me-1")}Löschen</button>
        </td>
      </tr>`;
    }).join("");

    return head + `<div class="table-responsive"><table class="table table-vcenter card-table">
      <thead><tr><th>Alias</th><th>Kanonischer Artist</th><th>Aktionen</th></tr></thead>
      <tbody>${rows}</tbody></table></div>`;
  }

  function render() {
    if (state.loading) return ccState.loading(content);
    if (state.error) {
      const err = state.error;
      if (err.status === 401) return;
      if (err.status === 403) return ccState.denied(content);
      const retryable = !err.status || err.status >= 500;
      return ccState.error(content, `Artist Aliases nicht erreichbar: ${err.message || "Unbekannter Fehler"}`,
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

  async function mutate(busyKey, request, okTitle, failTitle) {
    state.busy = busyKey;
    render();
    try {
      const result = await request();
      ccToast("ok", okTitle, result?.message || "Gespeichert.");
      state.busy = null;
      return (await load(), true);
    } catch (err) {
      state.busy = null;
      if (err.status === 409) {
        ccToast("warning", "Änderungskonflikt", "Die Datei wurde zwischenzeitlich geändert. Die aktuellen Daten werden neu geladen.");
        await load();
        return false;
      }
      ccToast("error", failTitle, errorMessage(err));
      render();
      return false;
    }
  }

  const url = (raw) => `${API}?name=${encodeURIComponent(raw)}`;

  async function removeAlias(raw) {
    const ok = await ccConfirm({
      title: "Alias löschen?",
      text: `Der Alias „${raw}“ wird aus auto_learned_artist_aliases.json entfernt (ein Backup wird angelegt). Die Änderung wirkt nach dem nächsten Bot-Neustart.`,
      confirmLabel: "Löschen",
      danger: true,
    });
    if (!ok) return;
    mutate(raw, () => ccApi("DELETE", `${url(raw)}&expected_etag=${encodeURIComponent(state.data.etag)}`),
      "Alias gelöscht", "Löschen fehlgeschlagen");
  }

  root.addEventListener("click", (event) => {
    const button = event.target.closest("[data-alias-action]");
    if (!button) return;
    const raw = button.dataset.aliasRaw;
    if (!findItem(raw)) return;
    if (button.dataset.aliasAction === "delete") {
      removeAlias(raw);
    } else if (button.dataset.aliasAction === "save") {
      mutate(raw, () => ccApi("PUT", url(raw), { canonical: draftValue(findItem(raw)).trim(), expected_etag: state.data.etag }),
        "Alias gespeichert", "Speichern fehlgeschlagen");
    }
  });

  root.addEventListener("submit", (event) => {
    if (event.target.id !== "alias-create-form") return;
    event.preventDefault();
    const raw = state.newRaw.trim();
    const canonical = state.newCanonical.trim();
    if (!raw || !canonical) {
      ccToast("warning", "Angaben fehlen", "Bitte Alias und kanonischen Artist eintragen.");
      return;
    }
    mutate("create", () => ccApi("POST", API, { raw, canonical, expected_etag: state.data.etag }),
      "Alias angelegt", "Anlegen fehlgeschlagen").then((done) => {
      if (done) { state.newRaw = ""; state.newCanonical = ""; render(); }
    });
  });

  root.addEventListener("input", (event) => {
    const target = event.target;
    if (target.id === "alias-new-raw") { state.newRaw = target.value; return; }
    if (target.id === "alias-new-canonical") { state.newCanonical = target.value; return; }
    if (target.id === "alias-search") {
      state.search = target.value;
      const caret = target.selectionStart;
      render();
      const input = document.getElementById("alias-search");
      input?.focus();
      input?.setSelectionRange(caret, caret);
      return;
    }
    const field = target.closest("[data-alias-input]");
    if (field) {
      state.drafts[field.dataset.aliasInput] = field.value;
      const save = root.querySelector(`[data-alias-action="save"][data-alias-raw="${CSS.escape(field.dataset.aliasInput)}"]`);
      const item = findItem(field.dataset.aliasInput);
      if (save && item) save.disabled = field.value === item.canonical;
    }
  });

  refresh?.addEventListener("click", load);
  checkAuth().then((authenticated) => {
    if (authenticated) load();
  });
})();
