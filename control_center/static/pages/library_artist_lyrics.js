// control_center/static/pages/library_artist_lyrics.js
// Lyrics-Suche auf der Hauptseite eines Artists. Die eigentliche Suche und
// das Einbetten laufen ausschliesslich ueber services/library_repair.
(() => {
  const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);

  const artistName = () => {
    const parts = window.location.pathname.split("/").filter(Boolean);
    return decodeURIComponent(parts[parts.length - 1] || "");
  };

  const apiRequest = async (mode) => {
    const artist = artistName();
    const url = `/api/v1/library/artists/${encodeURIComponent(artist)}/lyrics/${mode}`;
    const response = await fetch(apiUrl(url), {
      method: "POST",
      credentials: "same-origin",
      headers: { "Accept": "application/json" },
    });
    const body = await response.json().catch(() => ({}));
    if (response.status === 401) {
      showOnly("login-view");
      throw new Error("Sitzung abgelaufen. Bitte erneut anmelden.");
    }
    if (response.status === 409) {
      const error = new Error(
        "Eine andere Lyrics-Suche oder Reparatur läuft bereits. Bitte warten und danach erneut versuchen."
      );
      error.status = 409;
      throw error;
    }
    if (!response.ok) {
      throw new Error(body.error?.message || body.detail || `HTTP ${response.status}`);
    }
    return body;
  };

  const outcomeRows = (body, mode) => {
    if (!body.outcomes?.length) {
      return `<div class="text-secondary small">${esc(body.message || "Keine Ergebnisse.")}</div>`;
    }
    return `<ul class="list-unstyled mb-0">${body.outcomes.map((item) => {
      const found = mode === "preview" ? item.status === "DRY_RUN" : item.status === "SUCCESS";
      const label = found
        ? (mode === "preview" ? "Lyrics gefunden" : "Gespeichert")
        : item.status === "SKIPPED" ? "Übersprungen" : "Fehler";
      const color = found ? "success" : item.status === "FAILED" ? "danger" : "secondary";
      const details = item.after?.lyrics_chars
        ? ` · ${Number(item.after.lyrics_chars)} Zeichen · Quelle: ${esc(item.after.source || "Genius")}`
        : "";
      return `<li class="border-bottom py-2">
        <div><span class="badge bg-${color}-lt me-2">${label}</span><strong>${esc(item.file)}</strong></div>
        ${details ? `<div class="small text-secondary">${details}</div>` : ""}
        ${item.reason ? `<div class="small text-secondary">${esc(item.reason)}</div>` : ""}
        ${item.backup ? `<div class="small text-secondary">Backup: ${esc(item.backup)}</div>` : ""}
      </li>`;
    }).join("")}</ul>`;
  };

  const renderPanel = (body) => {
    const root = document.getElementById("artist-content");
    if (!root || root.querySelector('[data-av-pane="lyrics"]')) return;

    const lyricsIssues = new Set(["LYRICS_MISSING", "LYRICS_EMPTY", "LYRICS_INVALID"]);
    const missing = (body.tracks || []).filter((track) =>
      (track.issue_codes || []).some((code) => lyricsIssues.has(code))).length;

    const section = document.createElement("section");
    section.dataset.avPane = "lyrics";
    section.hidden = true;
    section.innerHTML = `
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">Lyrics dieses Artists</h3>
          <span class="badge bg-yellow-lt">${missing} offene Lyrics-Befunde</span>
        </div>
        <div class="card-body">
          <p class="text-secondary">
            Sucht fehlende, leere oder ungültige Lyrics über den bestehenden Genius-Stack
            (inklusive Fallbacks und Cache). Die Vorschau verändert keine Mediendateien.
          </p>
          <div class="alert alert-info small">
            Beim Speichern wird die Suche erneut ausgeführt. Es werden nur Lyrics-Tags
            ergänzt, wenn unmittelbar vor dem Schreiben weiterhin keine Lyrics vorhanden sind.
            Audio-Essenz, übrige Tags, Backup und Rollback werden vom bestehenden Executor geprüft.
          </div>
          <div class="d-flex flex-wrap gap-2">
            <button type="button" class="btn btn-primary" id="artist-lyrics-search">
              <svg class="icon me-1"><use href="#i-search"/></svg>Fehlende Lyrics suchen
            </button>
            <button type="button" class="btn btn-success" id="artist-lyrics-save" disabled>
              <svg class="icon me-1"><use href="#i-check"/></svg>Gefundene Lyrics speichern
            </button>
          </div>
          <div id="artist-lyrics-status" class="mt-3" aria-live="polite"></div>
          <div id="artist-lyrics-results" class="mt-3"></div>
        </div>
      </div>`;
    root.appendChild(section);

    const searchButton = section.querySelector("#artist-lyrics-search");
    const saveButton = section.querySelector("#artist-lyrics-save");
    const status = section.querySelector("#artist-lyrics-status");
    const results = section.querySelector("#artist-lyrics-results");
    let previewReady = false;
    let requestInFlight = false;

    const setBusy = (busy) => {
      searchButton.disabled = busy || requestInFlight;
      saveButton.disabled = busy || requestInFlight || !previewReady;
    };

    searchButton.addEventListener("click", async () => {
      if (requestInFlight) return;
      requestInFlight = true;
      previewReady = false;
      setBusy(true);
      status.innerHTML = '<div class="text-secondary">Library wird geprüft und Genius-Suche läuft …</div>';
      results.innerHTML = "";
      try {
        const result = await apiRequest("preview");
        previewReady = result.found_count > 0;
        status.innerHTML = `<div class="alert alert-${previewReady ? "success" : "secondary"} mb-0">
          ${Number(result.found_count)} Lyrics gefunden · ${Number(result.skipped_count)} übersprungen ·
          ${Number(result.failed_count)} Fehler. Es wurde nichts gespeichert.
        </div>`;
        results.innerHTML = outcomeRows(result, "preview");
      } catch (error) {
        const alertType = error.status === 409 ? "warning" : "danger";
        status.innerHTML = `<div class="alert alert-${alertType} mb-0">${esc(error.message)}</div>`;
      } finally {
        requestInFlight = false;
        setBusy(false);
      }
    });

    saveButton.addEventListener("click", async () => {
      if (!previewReady || requestInFlight) return;
      const confirmed = window.confirm(
        `Gefundene Lyrics für ${artistName()} jetzt in die betroffenen Mediendateien einbetten?\n\n` +
        "Die Suche wird wiederholt. Vor jedem Schreibvorgang wird die Datei erneut geprüft; " +
        "ein Backup wird außerhalb der Library angelegt."
      );
      if (!confirmed) return;

      requestInFlight = true;
      previewReady = false;
      setBusy(true);
      status.innerHTML = '<div class="text-secondary">Lyrics werden erneut gesucht und sicher eingebettet …</div>';
      try {
        const result = await apiRequest("execute");
        status.innerHTML = `<div class="alert alert-${result.failed_count ? "warning" : "success"} mb-0">
          ${Number(result.success_count)} gespeichert · ${Number(result.skipped_count)} übersprungen ·
          ${Number(result.failed_count)} Fehler.
        </div>`;
        results.innerHTML = outcomeRows(result, "execute");
      } catch (error) {
        const alertType = error.status === 409 ? "warning" : "danger";
        status.innerHTML = `<div class="alert alert-${alertType} mb-0">${esc(error.message)}</div>`;
      } finally {
        requestInFlight = false;
        setBusy(false);
      }
    });
  };

  document.addEventListener("artist-overview-loaded", (event) => {
    if (event.detail) renderPanel(event.detail);
  });
})();
