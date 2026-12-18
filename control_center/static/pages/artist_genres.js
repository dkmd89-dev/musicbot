// Eigenständige Verwaltung von mapping/artist_genre.yaml.
// Verwendet ausschließlich die bestehenden Genre-Mapping-API-Endpunkte.

(() => {
  "use strict";

  const API_LIST = "/api/v1/library/artists/genre-mappings";
  const state = {
    entries: [],
    editingKey: null,
    etag: null,
    saving: false,
  };

  const el = (id) => document.getElementById(id);

  function showEditor(show) {
    el("artist-genres-editor").hidden = !show;
  }

  function closeEditor() {
    state.editingKey = null;
    state.etag = null;
    el("artist-genres-form").reset();
    el("artist-genres-name").readOnly = false;
    showEditor(false);
  }

  function secondaryValues() {
    return el("artist-genres-secondary").value
      .split("\n")
      .map((value) => value.trim())
      .filter(Boolean);
  }

  function filteredEntries() {
    const query = el("artist-genres-search").value.trim().toLocaleLowerCase();
    if (!query) return state.entries;
    return state.entries.filter((entry) => [
      entry.key, entry.primary, ...(entry.secondary || []), entry.description || "",
    ].join(" ").toLocaleLowerCase().includes(query));
  }

  function render() {
    const entries = filteredEntries();
    el("artist-genres-count").textContent =
      `${entries.length.toLocaleString("de-DE")} von ${state.entries.length.toLocaleString("de-DE")} Artists`;

    if (!entries.length) {
      ccState.empty(
        el("artist-genres-content"),
        state.entries.length ? "Keine Treffer" : "Keine Artist-Genres vorhanden",
        state.entries.length ? "Passe den Suchbegriff an." : "Du kannst einen neuen Artist hinzufügen."
      );
      return;
    }

    const rows = entries.map((entry) => `
      <tr>
        <td>
          <div class="fw-semibold">${_escapeHtml(entry.key)}</div>
          <div class="text-secondary small">${_escapeHtml(entry.description || "")}</div>
        </td>
        <td>${_escapeHtml(entry.primary)}</td>
        <td>${(entry.secondary || []).map((genre) =>
          `<span class="badge bg-secondary-lt me-1 mb-1">${_escapeHtml(genre)}</span>`
        ).join("") || '<span class="text-secondary">—</span>'}</td>
        <td class="text-end">
          <div class="btn-list flex-nowrap justify-content-end">
            <button type="button" class="btn btn-sm btn-outline-primary"
                    data-artist-edit="${_escapeHtml(entry.key)}"
                    aria-label="Artist ${_escapeHtml(entry.key)} bearbeiten">
              <svg class="icon"><use href="#i-edit"/></svg>
              <span class="d-none d-md-inline">Bearbeiten</span>
            </button>
            <button type="button" class="btn btn-sm btn-ghost-danger"
                    data-artist-delete="${_escapeHtml(entry.key)}"
                    aria-label="Artist ${_escapeHtml(entry.key)} löschen">
              <svg class="icon"><use href="#i-trash"/></svg>
              <span class="d-none d-md-inline">Löschen</span>
            </button>
          </div>
        </td>
      </tr>
    `).join("");

    el("artist-genres-content").innerHTML = `
      <div class="table-responsive">
        <table class="table table-vcenter">
          <thead>
            <tr>
              <th>Artist</th>
              <th>Primary</th>
              <th>Secondary</th>
              <th class="text-end">Aktionen</th>
            </tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      </div>`;
  }

  async function loadEntries() {
    ccState.loading(el("artist-genres-content"));
    try {
      const result = await ccApi("GET", API_LIST);
      state.entries = Array.isArray(result.entries) ? result.entries : [];
      render();
    } catch (error) {
      if (error.status === 401) return;
      ccState.error(el("artist-genres-content"), error.message || "Artist-Genres konnten nicht geladen werden.");
    }
  }

  async function openEditor(key) {
    closeEditor();
    el("artist-genres-editor-title").textContent =
      key == null ? "Neuen Artist hinzufügen" : "Artist bearbeiten";
    el("artist-genres-name").readOnly = key != null;

    if (key == null) {
      state.editingKey = null;
      state.etag = null;
      showEditor(true);
      el("artist-genres-name").focus();
      return;
    }

    try {
      const result = await ccApi(
        "GET",
        `/api/v1/library/artists/${encodeURIComponent(key)}/genre-mapping`
      );
      if (!result.exists || !result.entry) {
        ccToast("error", "Artist nicht gefunden", "Die Zuordnung existiert nicht mehr.");
        await loadEntries();
        return;
      }
      state.editingKey = result.entry.key;
      state.etag = result.etag;
      el("artist-genres-name").value = result.entry.key;
      el("artist-genres-primary").value = result.entry.primary;
      el("artist-genres-secondary").value = (result.entry.secondary || []).join("\n");
      el("artist-genres-description").value = result.entry.description || "";
      showEditor(true);
      el("artist-genres-primary").focus();
    } catch (error) {
      if (error.status !== 401) ccToast("error", "Artist konnte nicht geladen werden", error.message);
    }
  }

  async function saveEntry(event) {
    event.preventDefault();
    if (state.saving) return;

    const name = el("artist-genres-name").value.trim();
    const primary = el("artist-genres-primary").value.trim();
    const secondary = secondaryValues();
    const description = el("artist-genres-description").value.trim();

    if (!name || !primary) {
      ccToast("error", "Eingaben fehlen", "Artist und Primary Genre sind erforderlich.");
      return;
    }

    state.saving = true;
    const button = el("artist-genres-save");
    button.disabled = true;

    try {
      // Bei neuen Artists zuerst den aktuellen (nicht vorhandenen) ETag laden.
      let etag = state.etag;
      if (state.editingKey == null) {
        const current = await ccApi(
          "GET",
          `/api/v1/library/artists/${encodeURIComponent(name)}/genre-mapping`
        );
        if (current.exists) {
          ccToast("error", "Artist existiert bereits", "Bitte den vorhandenen Eintrag bearbeiten.");
          return;
        }
        etag = current.etag;
      }

      const body = { primary, secondary, description };
      const preview = await ccApi(
        "POST",
        `/api/v1/library/artists/${encodeURIComponent(name)}/genre-mapping/preview`,
        body
      );

      if (preview.warnings && preview.warnings.length) {
        const proceed = await ccConfirm({
          title: "Hinweise zur Genre-Zuordnung",
          text: preview.warnings.join(" "),
          confirmLabel: "Trotzdem speichern",
        });
        if (!proceed) return;
      }

      const result = await ccApi(
        "PUT",
        `/api/v1/library/artists/${encodeURIComponent(name)}/genre-mapping`,
        { ...body, etag: preview.etag || etag }
      );

      closeEditor();
      ccToast(
        "ok",
        result.written ? "Artist-Genre gespeichert" : "Keine Änderung",
        result.message || ""
      );
      await loadEntries();
    } catch (error) {
      if (error.status === 409) {
        ccToast("error", "Eintrag wurde zwischenzeitlich geändert",
          "Bitte die aktuelle Liste neu laden und den Artist erneut bearbeiten.");
        await loadEntries();
      } else if (error.status !== 401) {
        ccToast("error", "Speichern fehlgeschlagen", error.message);
      }
    } finally {
      state.saving = false;
      button.disabled = false;
    }
  }

  async function deleteEntry(key) {
    const entry = state.entries.find((item) => item.key === key);
    if (!entry) return;

    const confirmed = await ccConfirm({
      title: "Artist wirklich löschen?",
      text: `Die manuelle Genre-Zuordnung für „${key}“ wird aus artist_genre.yaml entfernt. Bereits getaggte Dateien bleiben unverändert.`,
      confirmLabel: "Artist löschen",
      danger: true,
    });
    if (!confirmed) return;

    try {
      // ETag aus der Liste schützt vor dem Löschen eines inzwischen geänderten Eintrags.
      const result = await ccApi(
        "DELETE",
        `/api/v1/library/artists/${encodeURIComponent(key)}/genre-mapping`,
        { etag: entry.etag }
      );
      ccToast("ok", "Artist gelöscht", result.message || "Zuordnung entfernt.");
      await loadEntries();
    } catch (error) {
      if (error.status === 409) {
        ccToast("error", "Eintrag wurde geändert", "Bitte die Liste aktualisieren.");
        await loadEntries();
      } else if (error.status !== 401) {
        ccToast("error", "Löschen fehlgeschlagen", error.message);
      }
    }
  }

  el("artist-genres-refresh").addEventListener("click", loadEntries);
  el("artist-genres-add").addEventListener("click", () => openEditor(null));
  el("artist-genres-cancel").addEventListener("click", closeEditor);
  el("artist-genres-form").addEventListener("submit", saveEntry);
  el("artist-genres-search").addEventListener("input", render);

  el("artist-genres-content").addEventListener("click", (event) => {
    const edit = event.target.closest("[data-artist-edit]");
    const remove = event.target.closest("[data-artist-delete]");
    if (edit) openEditor(edit.dataset.artistEdit);
    if (remove) deleteEntry(remove.dataset.artistDelete);
  });

  // Abhängigkeiten prüfen, bevor der erste API-Aufruf startet.
  const missingHelpers = [];
  if (typeof ccApi !== "function") missingHelpers.push("ccApi");
  if (typeof ccState !== "object" || ccState === null) missingHelpers.push("ccState");
  if (typeof _escapeHtml !== "function") missingHelpers.push("_escapeHtml");
  if (typeof ccToast !== "function") missingHelpers.push("ccToast");
  if (typeof ccConfirm !== "function") missingHelpers.push("ccConfirm");

  if (missingHelpers.length) {
    console.error(
      "[Artist-Genres] Benötigte Control-Center-Helfer fehlen:",
      missingHelpers.join(", ")
    );
    const content = el("artist-genres-content");
    if (content) {
      content.textContent =
        "Artist-Genres konnte nicht gestartet werden. " +
        "Benötigte JavaScript-Helfer fehlen: " + missingHelpers.join(", ");
    }
    const count = el("artist-genres-count");
    if (count) count.textContent = "JavaScript-Initialisierung fehlgeschlagen";
    return;
  }

  checkAuth().then((who) => {
    if (!who) return;
    loadEntries();
  });
})();
