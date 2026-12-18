// control_center/static/pages/mapping_checks.js
// Read-only Oberfläche für YAML-, JSON- und Konsistenzprüfungen.
(function () {
  "use strict";

  const TABS = {
    yaml: { label: "YAML-Prüfung", endpoint: "/api/v1/admin/mapping-checks/yaml" },
    json: { label: "JSON-Prüfung", endpoint: "/api/v1/admin/mapping-checks/json" },
    consistency: { label: "Konsistenzprüfung", endpoint: "/api/v1/admin/mapping-checks/consistency" },
    "learn-genre": { label: "Learn Genre", endpoint: "/api/v1/admin/mapping-checks/learn-genre" },
  };

  const state = {
    active: "yaml",
    loading: false,
    data: null,
    error: null,
    actionBusy: null,
    learnDrafts: Object.create(null),
  };

  const root = document.getElementById("mapping-checks-root");
  const content = document.getElementById("mapping-checks-content");
  const refresh = document.getElementById("mapping-checks-refresh");

  if (!root || !content) return;

  const fmt = (value) => Number(value || 0).toLocaleString("de-DE");
  const esc = (value) => _escapeHtml(value == null ? "" : String(value));

  function badge(ok, yes, no) {
    return ok
      ? `<span class="badge bg-green-lt">${ccIcon("check", "icon-sm me-1")}${yes}</span>`
      : `<span class="badge bg-red-lt">${ccIcon("alert", "icon-sm me-1")}${no}</span>`;
  }

  function metric(label, value, kind) {
    const color = kind === "danger" ? "text-danger" :
      kind === "warning" ? "text-warning" : "text-teal";
    return `<div class="col-6 col-md-4">
      <div class="card card-sm h-100"><div class="card-body">
        <div class="subheader">${esc(label)}</div>
        <div class="h2 mb-0 ${color}">${esc(fmt(value))}</div>
      </div></div>
    </div>`;
  }

  function renderTabs() {
    root.querySelectorAll("[data-check-tab]").forEach((button) => {
      const active = button.dataset.checkTab === state.active;
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", String(active));
    });
  }

  function renderSyntax(data, kind) {
    const isYaml = kind === "yaml";
    const results = Array.isArray(data.results) ? data.results : [];
    const valid = Number(data.valid || 0);
    const invalid = Number(data.invalid || 0);

    const cards = `<div class="row row-cards mb-3">
      ${metric("Dateien geprüft", data.total)}
      ${metric("Valide", valid)}
      ${metric("Fehlerhaft", invalid, invalid ? "danger" : "success")}
    </div>`;

    if (!results.length) {
      return cards + `<div class="empty">
        <div class="empty-icon">${ccIcon("inbox")}</div>
        <p class="empty-title">Keine Dateien gefunden</p>
        <p class="empty-subtitle text-secondary">Im Mapping-Verzeichnis wurden keine passenden Dateien gefunden.</p>
      </div>`;
    }

    const rows = results.map((item) => {
      const position = item.line
        ? `Zeile ${esc(item.line)}, Spalte ${esc(item.column || 1)}`
        : "–";
      const detail = item.ok
        ? (isYaml ? esc(item.summary || "Syntax gültig") : "JSON-Syntax gültig")
        : `<div class="text-danger">${esc(item.error || "Unbekannter Fehler")}</div>
           ${item.source_line ? `<pre class="small text-secondary text-wrap mb-0 mt-1">${esc(item.source_line)}</pre>` : ""}`;

      return `<tr>
        <td class="text-break"><strong>${esc(item.filename)}</strong></td>
        <td>${badge(!!item.ok, "Valide", "Fehler")}</td>
        <td class="text-secondary small">${position}</td>
        <td class="text-break">${detail}</td>
      </tr>`;
    }).join("");

    return cards + `<div class="table-responsive">
      <table class="table table-vcenter card-table">
        <thead><tr><th>Datei</th><th>Status</th><th>Position</th><th>Ergebnis</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
  }

  function renderConsistency(data) {
    const summary = data.summary || {};
    const findings = Array.isArray(data.findings) ? data.findings : [];
    const errors = Array.isArray(data.errors) ? data.errors : [];

    let html = `<div class="row row-cards mb-3">
      ${metric("Befunde", summary.total)}
      ${metric("Offen", summary.open, summary.open ? "warning" : "success")}
      ${metric("Bestätigt / Whitelist", summary.confirmed)}
      ${metric("Whitelist-Einträge", summary.whitelist_entries)}
      ${metric("Prüffehler", summary.check_errors, summary.check_errors ? "danger" : "success")}
    </div>`;

    if (errors.length) {
      html += `<div class="alert alert-danger" role="alert">
        <div class="d-flex">${ccIcon("alert", "me-2")}
          <div><strong>Prüfbereiche mit Fehlern</strong>
            ${errors.map((item) => `<div class="mt-1">${esc(item.check)}: ${esc(item.message)}</div>`).join("")}
          </div>
        </div>
      </div>`;
    }

    if (!findings.length) {
      html += `<div class="empty">
        <div class="empty-icon">${ccIcon("check")}</div>
        <p class="empty-title">Keine Konsistenzbefunde</p>
        <p class="empty-subtitle text-secondary">Die Analyse hat keine Auffälligkeiten gefunden.</p>
      </div>`;
      return html;
    }

    const rows = findings.map((item) => {
      const status = item.whitelisted
        ? '<span class="badge bg-green-lt">Bestätigt</span>'
        : '<span class="badge bg-yellow-lt">Offen</span>';

      const action = item.whitelisted ? "unconfirm" : "confirm";
      const actionId = `${action}\\0${item.check}\\0${item.key}`;
      const busy = state.actionBusy === actionId;
      const actionLabel = busy
        ? "Wird gespeichert…"
        : item.whitelisted ? "Zurücknehmen" : "Bestätigen";
      const actionClass = item.whitelisted
        ? "btn-outline-secondary"
        : "btn-outline-success";

      return `<tr>
        <td class="text-break">${esc(item.label || item.check)}</td>
        <td class="text-break"><code>${esc(item.key)}</code></td>
        <td class="text-break">${esc(item.message)}</td>
        <td class="text-break d-none d-md-table-cell">${esc(item.filename || "–")}</td>
        <td>${status}</td>
        <td>
          <button type="button"
                  class="btn btn-sm ${actionClass}"
                  data-finding-action="${action}"
                  data-finding-check="${esc(item.check)}"
                  data-finding-key="${esc(item.key)}"
                  ${busy ? "disabled" : ""}>
            ${esc(actionLabel)}
          </button>
        </td>
      </tr>`;
    }).join("");

    html += `<div class="table-responsive">
      <table class="table table-vcenter card-table">
        <thead><tr>
          <th>Prüfbereich</th><th>Eintrag</th><th>Befund</th>
          <th class="d-none d-md-table-cell">Datei</th><th>Status</th>
          <th>Aktion</th>
        </tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
    return html;
  }

  function getLearnDraft(item) {
    if (!state.learnDrafts[item.artist]) {
      state.learnDrafts[item.artist] = {
        primary: item.primary || "",
        secondary: Array.isArray(item.secondary)
          ? [...item.secondary]
          : [],
        newSecondary: "",
      };
    }

    return state.learnDrafts[item.artist];
  }

  function isLearnDraftDirty(item) {
    const draft = state.learnDrafts[item.artist];
    if (!draft) return false;

    const originalPrimary = item.primary || "";
    const originalSecondary = Array.isArray(item.secondary)
      ? item.secondary
      : [];

    const sameSecondary =
      draft.secondary.length === originalSecondary.length &&
      draft.secondary.every((value, index) => value === originalSecondary[index]);

    return (
      draft.primary !== originalPrimary ||
      !sameSecondary ||
      Boolean((draft.newSecondary || "").trim())
    );
  }

  function renderLearnGenre(data) {
    const results = Array.isArray(data.results) ? data.results : [];

    let html = `<div class="row row-cards mb-3">
      ${metric("OBSERVED-Künstler", data.observed)}
    </div>`;

    if (data.error) {
      html += `<div class="alert alert-danger" role="alert">
        ${ccIcon("alert", "me-2")}${esc(data.error)}
      </div>`;
      return html;
    }

    if (!results.length) {
      return html + `<div class="empty">
        <div class="empty-icon">${ccIcon("inbox")}</div>
        <p class="empty-title">Keine Learn-Genre-Einträge vorhanden</p>
        <p class="empty-subtitle text-secondary">
          Aktuell sind keine Künstler mit dem Status OBSERVED oder LEARNED gespeichert.
        </p>
      </div>`;
    }

    const rows = results.map((item, index) => {
      const draft = getLearnDraft(item);
      const artistId = `learn-genre-${index}`;
      const secondaryHtml = draft.secondary.map((genre, genreIndex) =>
        `<span class="badge bg-secondary-lt me-1 mb-1">
          ${esc(genre)}
          <button type="button"
            class="btn btn-ghost-secondary btn-sm p-0 ms-1"
            data-learn-action="remove-genre"
            data-learn-artist="${esc(item.artist)}"
            data-learn-index="${genreIndex}"
            aria-label="${esc(genre)} entfernen">
            ${ccIcon("x", "icon-xs")}
          </button>
        </span>`
      ).join("");

      const sources = Array.isArray(item.sources) ? item.sources : [];
      const sourceHtml = sources.length
        ? sources.map((source) =>
            `<span class="badge bg-purple-lt me-1 mb-1">${esc(source)}</span>`
          ).join("")
        : '<span class="text-secondary">Keine Quelle gespeichert</span>';

      const log = Array.isArray(item.observation_log)
        ? item.observation_log
        : [];

      const logHtml = log.length
        ? `<ol class="mb-0 ps-3 small">${log.map((observation) => {
            const parts = [];

            if (observation.primary) {
              parts.push(esc(observation.primary));
            }

            if (
              Array.isArray(observation.secondary) &&
              observation.secondary.length
            ) {
              parts.push(
                `Weitere: ${observation.secondary.map((genre) => esc(genre)).join(", ")}`
              );
            }

            if (observation.source) {
              parts.push(`Quelle: ${esc(observation.source)}`);
            }

            return `<li class="mb-1">${
              parts.length
                ? parts.join(" · ")
                : "Keine Detailangaben gespeichert"
            }</li>`;
          }).join("")}</ol>`
        : '<span class="text-secondary small">Keine Detailhistorie gespeichert</span>';

      const isObserved = String(item.confidence || "").toUpperCase() === "OBSERVED";
      const statusBadge = isObserved
        ? `<span class="badge bg-yellow-lt">${ccIcon("eye", "icon-xs me-1")}OBSERVED</span>`
        : `<span class="badge bg-teal-lt">${ccIcon("check", "icon-xs me-1")}LEARNED</span>`;
      const draftDirty = isLearnDraftDirty(item);

      return `<tr>
        <td class="text-break">
          <strong>${esc(item.artist)}</strong>
          <div class="mt-1">${statusBadge}</div>
          <div class="text-secondary small mt-1">
            ${esc(fmt(item.observations))} Beobachtungen
          </div>
        </td>
        <td>
          <label class="form-label" for="${artistId}-primary">Primary</label>
          <input class="form-control form-control-sm mb-2"
            id="${artistId}-primary"
            type="text"
            maxlength="200"
            data-learn-primary="${esc(item.artist)}"
            value="${esc(draft.primary)}">
          <label class="form-label" for="${artistId}-secondary">Secondary</label>
          <div class="mb-2">${secondaryHtml || '<span class="text-secondary small">Keine Secondary-Genres</span>'}</div>
          <div class="input-group input-group-sm">
            <input class="form-control"
              id="${artistId}-secondary"
              type="text"
              maxlength="200"
              placeholder="Genre hinzufügen"
              data-learn-new-secondary="${esc(item.artist)}"
              value="${esc(draft.newSecondary)}">
            <button type="button" class="btn btn-outline-secondary"
              data-learn-action="add-genre"
              data-learn-artist="${esc(item.artist)}">
              ${ccIcon("plus", "icon-sm me-1")}Hinzufügen
            </button>
          </div>
          <div class="d-flex flex-wrap gap-2 mt-2">
            <button type="button" class="btn btn-primary btn-sm"
              data-learn-action="save"
              data-learn-artist="${esc(item.artist)}"
              ${state.actionBusy === `${item.artist}:save` ? "disabled" : ""}>
              ${ccIcon("check", "icon-sm me-1")}Genres speichern
            </button>
            ${isObserved ? `<button type="button" class="btn btn-outline-success btn-sm"
              data-learn-action="promote"
              data-learn-artist="${esc(item.artist)}"
              ${state.actionBusy === `${item.artist}:promote` ? "disabled" : ""}>
              ${ccIcon("check", "icon-sm me-1")}OBSERVED → LEARNED
            </button>` : ""}
          </div>
        </td>
        <td class="text-break">${sourceHtml}</td>
        <td class="text-break">${logHtml}</td>
      </tr>`;
    }).join("");

    return html + `<div class="table-responsive">
      <table class="table table-vcenter card-table">
        <thead><tr>
          <th>Artist</th>
          <th>Genres bearbeiten</th>
          <th>Quellen</th>
          <th>Beobachtung</th>
        </tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
  }

  function render() {
    renderTabs();

    if (state.loading) {
      ccState.loading(content);
      return;
    }

    if (state.error) {
      const err = state.error;
      if (err.status === 401) return;
      if (err.status === 403) {
        ccState.denied(content);
        return;
      }
      const retryable = !err.status || err.status >= 500;
      ccState.error(
        content,
        `${TABS[state.active].label} nicht erreichbar: ${err.message || "Unbekannter Fehler"}`,
        retryable ? loadActive : undefined
      );
      return;
    }

    if (!state.data) {
      ccState.empty(content, "Noch keine Prüfergebnisse", "Starte die Prüfung über „Prüfung starten“.");
      return;
    }

    if (state.active === "consistency") {
      content.innerHTML = renderConsistency(state.data);
    } else if (state.active === "learn-genre") {
      content.innerHTML = renderLearnGenre(state.data);
    } else {
      content.innerHTML = renderSyntax(state.data, state.active);
    }
  }

  async function loadActive() {
    state.loading = true;
    state.error = null;
    state.actionBusy = null;
    render();

    try {
      const loadedData = await ccApi("GET", TABS[state.active].endpoint);
      state.data = loadedData;

      if (state.active === "learn-genre") {
        // Neue Serverdaten und ETag bilden eine Einheit.
        // Alte Entwürfe dürfen nicht mit dem neuen ETag gespeichert werden.
        state.learnDrafts = Object.create(null);
      }
    } catch (err) {
      state.data = null;
      state.error = err;
    }

    state.loading = false;
    render();
  }

  async function handleFindingAction(button) {
    const action = button.dataset.findingAction;
    const check = button.dataset.findingCheck;
    const key = button.dataset.findingKey;

    if (!["confirm", "unconfirm"].includes(action) || !check || !key) {
      ccToast("error", "Ungültige Aktion", "Der Befund konnte nicht zugeordnet werden.");
      return;
    }

    const isConfirm = action === "confirm";
    const accepted = await ccConfirm({
      title: isConfirm ? "Befund bestätigen?" : "Bestätigung zurücknehmen?",
      text: isConfirm
        ? `Der Befund „${key}“ wird als korrekt bestätigt und in die Whitelist aufgenommen.`
        : `Die Bestätigung für „${key}“ wird aus der Whitelist entfernt.`,
      confirmLabel: isConfirm ? "Bestätigen" : "Zurücknehmen",
      danger: !isConfirm,
    });

    if (!accepted) return;

    const actionId = `${action}\\0${check}\\0${key}`;
    state.actionBusy = actionId;
    render();

    try {
      const result = await ccApi(
        "POST",
        `/api/v1/admin/mapping-checks/consistency/${action}`,
        { check, key }
      );

      ccToast(
        "ok",
        isConfirm ? "Befund bestätigt" : "Bestätigung zurückgenommen",
        result?.message || "Die Änderung wurde gespeichert."
      );

      await loadActive();
    } catch (err) {
      state.actionBusy = null;

      const detail = err.data?.detail;
      const message = typeof detail === "string"
        ? detail
        : detail?.message || err.message || "Unbekannter Fehler";

      ccToast("error", "Aktion fehlgeschlagen", message);
      render();
    }
  }

  function handleLearnInput(event) {
    const primaryInput = event.target.closest("[data-learn-primary]");
    const secondaryInput = event.target.closest("[data-learn-new-secondary]");

    if (primaryInput) {
      const artist = primaryInput.dataset.learnPrimary;
      const item = state.data?.results?.find((entry) => entry.artist === artist);
      if (!item) return;
      getLearnDraft(item).primary = primaryInput.value;
      return;
    }

    if (secondaryInput) {
      const artist = secondaryInput.dataset.learnNewSecondary;
      const item = state.data?.results?.find((entry) => entry.artist === artist);
      if (!item) return;
      getLearnDraft(item).newSecondary = secondaryInput.value;
    }
  }

  function handleLearnLocalAction(button) {
    const action = button.dataset.learnAction;
    const artist = button.dataset.learnArtist;
    const item = state.data?.results?.find((entry) => entry.artist === artist);

    if (!item) return false;

    const draft = getLearnDraft(item);

    if (action === "add-genre") {
      const input = root.querySelector(
        `[data-learn-new-secondary="${CSS.escape(artist)}"]`
      );
      const genre = (input?.value || "").trim();

      if (!genre) {
        ccToast("warning", "Genre fehlt", "Bitte zuerst ein Genre eingeben.");
        return true;
      }

      const duplicate = [draft.primary, ...draft.secondary]
        .some((value) => value.toLocaleLowerCase("de-DE") === genre.toLocaleLowerCase("de-DE"));

      if (duplicate) {
        ccToast("warning", "Genre bereits vorhanden", "Dieses Genre ist bereits eingetragen.");
        return true;
      }

      if (draft.secondary.length >= 20) {
        ccToast("warning", "Limit erreicht", "Maximal 20 Secondary-Genres sind erlaubt.");
        return true;
      }

      draft.secondary.push(genre);
      draft.newSecondary = "";
      render();
      return true;
    }

    if (action === "remove-genre") {
      const index = Number(button.dataset.learnIndex);
      if (!Number.isInteger(index) || index < 0 || index >= draft.secondary.length) {
        return true;
      }

      draft.secondary.splice(index, 1);
      render();
      return true;
    }

    return false;
  }

  function learnErrorMessage(err) {
    return err.data?.error?.message ||
      err.data?.detail?.message ||
      err.data?.detail ||
      err.message ||
      "Unbekannter Fehler";
  }

  async function handleLearnSave(artist) {
    const item = state.data?.results?.find((entry) => entry.artist === artist);
    if (!item) return;

    const draft = getLearnDraft(item);
    const etag = state.data?.etag;

    if (!etag) {
      ccToast("error", "Speichern nicht möglich", "Der ETag fehlt. Bitte Learn Genre neu laden.");
      return;
    }

    if (!draft.primary.trim()) {
      ccToast("warning", "Primary-Genre fehlt", "Bitte ein primäres Genre eintragen.");
      return;
    }

    state.actionBusy = `${artist}:save`;
    render();

    try {
      const result = await ccApi(
        "PUT",
        `/api/v1/admin/mapping-checks/learn-genre/${encodeURIComponent(artist)}`,
        {
          primary: draft.primary.trim(),
          secondary: draft.secondary,
          expected_etag: etag,
        }
      );

      ccToast("ok", "Genres gespeichert", result?.message || `Genres für ${artist} wurden gespeichert.`);
      delete state.learnDrafts[artist];
      state.actionBusy = null;
      await loadActive();
    } catch (err) {
      state.actionBusy = null;

      if (err.status === 409) {
        ccToast("warning", "Änderungskonflikt", "Die Datei wurde zwischenzeitlich geändert. Die aktuellen Daten werden neu geladen.");
        delete state.learnDrafts[artist];
        state.actionBusy = null;
        await loadActive();
        return;
      }

      ccToast("error", "Speichern fehlgeschlagen", learnErrorMessage(err));
      render();
    }
  }

  async function handleLearnPromote(artist) {
    const item = state.data?.results?.find((entry) => entry.artist === artist);
    if (!item) return;

    if (String(item.confidence || "").toUpperCase() !== "OBSERVED") {
      ccToast("warning", "Hochstufen nicht möglich", "Nur OBSERVED-Einträge können auf LEARNED gesetzt werden.");
      return;
    }

    if (isLearnDraftDirty(item)) {
      ccToast(
        "warning",
        "Ungespeicherte Änderungen",
        "Bitte speichere zuerst deine Genre-Änderungen. Danach kannst du den Artist auf LEARNED hochstufen."
      );
      return;
    }

    const etag = state.data?.etag;
    if (!etag) {
      ccToast("error", "Hochstufen nicht möglich", "Der ETag fehlt. Bitte Learn Genre neu laden.");
      return;
    }

    const accepted = await ccConfirm({
      title: "OBSERVED auf LEARNED setzen?",
      text: `${artist} wird als LEARNED markiert. Die vorhandene Beobachtungshistorie bleibt unverändert. Die Änderung wirkt sich nach dem nächsten Bot-Neustart auf die aktive Genre-Zuordnung aus.`,
      confirmLabel: "Auf LEARNED setzen",
      danger: false,
    });

    if (!accepted) return;

    state.actionBusy = `${artist}:promote`;
    render();

    try {
      const result = await ccApi(
        "POST",
        `/api/v1/admin/mapping-checks/learn-genre/${encodeURIComponent(artist)}/promote`,
        { expected_etag: etag }
      );

      ccToast("ok", "Auf LEARNED gesetzt", result?.message || `${artist} wurde auf LEARNED gesetzt.`);
      delete state.learnDrafts[artist];
      state.actionBusy = null;
      await loadActive();
    } catch (err) {
      state.actionBusy = null;

      if (err.status === 409) {
        ccToast("warning", "Änderungskonflikt", "Die Datei wurde zwischenzeitlich geändert. Die aktuellen Daten werden neu geladen.");
        delete state.learnDrafts[artist];
        state.actionBusy = null;
        await loadActive();
        return;
      }

      ccToast("error", "Hochstufen fehlgeschlagen", learnErrorMessage(err));
      render();
    }
  }

  function onClick(event) {
    const learnButton = event.target.closest("[data-learn-action]");
    if (learnButton) {
      const action = learnButton.dataset.learnAction;
      const artist = learnButton.dataset.learnArtist;

      if (handleLearnLocalAction(learnButton)) return;
      if (action === "save") {
        handleLearnSave(artist);
        return;
      }
      if (action === "promote") {
        handleLearnPromote(artist);
        return;
      }
    }

    const actionButton = event.target.closest("[data-finding-action]");
    if (actionButton) {
      handleFindingAction(actionButton);
      return;
    }

    const tab = event.target.closest("[data-check-tab]");
    if (tab && TABS[tab.dataset.checkTab]) {
      if (state.active === tab.dataset.checkTab) return;
      state.active = tab.dataset.checkTab;
      state.data = null;
      state.error = null;
      loadActive();
    }
  }

  root.addEventListener("click", onClick);
  root.addEventListener("input", handleLearnInput);
  refresh?.addEventListener("click", loadActive);

  checkAuth().then((authenticated) => {
    if (!authenticated) return;
    loadActive();
  });
})();
