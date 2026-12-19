// control_center/static/pages/auto_learn_genre.js
// Auto Learn › Learn Genre: OBSERVED-/LEARNED-Genre-Einträge prüfen und bearbeiten.
// Die Bearbeitung läuft unverändert über die bestehenden Endpunkte unter
// /api/v1/admin/mapping-checks/learn-genre (Etag, Lock und Backup im Backend).
(function () {
  "use strict";

  const ENDPOINT = "/api/v1/admin/mapping-checks/learn-genre";

  const state = {
    loading: false,
    data: null,
    error: null,
    actionBusy: null,
    learnDrafts: Object.create(null),
  };

  const root = document.getElementById("auto-learn-root");
  const content = document.getElementById("auto-learn-content");
  const refresh = document.getElementById("auto-learn-refresh");

  if (!root || !content) return;

  const fmt = (value) => Number(value || 0).toLocaleString("de-DE");
  const esc = (value) => _escapeHtml(value == null ? "" : String(value));

  function metric(label, value) {
    return `<div class="col-6 col-md-4">
      <div class="card card-sm h-100"><div class="card-body">
        <div class="subheader">${esc(label)}</div>
        <div class="h2 mb-0 text-teal">${esc(fmt(value))}</div>
      </div></div>
    </div>`;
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

      const confidence = String(item.confidence || "").toUpperCase();
      const isObserved = confidence === "OBSERVED";
      const isTransferEligible = confidence === "OBSERVED" || confidence === "LEARNED";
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
            ${isTransferEligible ? `<button type="button" class="btn btn-outline-primary btn-sm"
              data-learn-action="transfer"
              data-learn-artist="${esc(item.artist)}"
              ${state.actionBusy === `${item.artist}:transfer` ? "disabled" : ""}>
              ${ccIcon("arrow-right", "icon-sm me-1")}In Artist-Genres übernehmen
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
        `Learn Genre nicht erreichbar: ${err.message || "Unbekannter Fehler"}`,
        retryable ? loadActive : undefined
      );
      return;
    }

    if (!state.data) {
      ccState.empty(content, "Keine Daten", "Über „Neu laden“ erneut versuchen.");
      return;
    }

    content.innerHTML = renderLearnGenre(state.data);
  }

  async function loadActive() {
    state.loading = true;
    state.error = null;
    state.actionBusy = null;
    render();

    try {
      state.data = await ccApi("GET", ENDPOINT);
      // Neue Serverdaten und ETag bilden eine Einheit.
      // Alte Entwürfe dürfen nicht mit dem neuen ETag gespeichert werden.
      state.learnDrafts = Object.create(null);
    } catch (err) {
      state.data = null;
      state.error = err;
    }

    state.loading = false;
    render();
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

  async function handleLearnTransfer(artist) {
    const item = state.data?.results?.find((entry) => entry.artist === artist);
    if (!item) return;

    const confidence = String(item.confidence || "").toUpperCase();
    if (confidence !== "OBSERVED" && confidence !== "LEARNED") {
      ccToast(
        "warning",
        "Übernahme nicht möglich",
        "Nur OBSERVED- und LEARNED-Einträge dürfen übernommen werden."
      );
      return;
    }

    if (isLearnDraftDirty(item)) {
      ccToast(
        "warning",
        "Ungespeicherte Änderungen",
        "Bitte speichere zuerst deine Genre-Änderungen."
      );
      return;
    }

    const etag = state.data?.etag;
    if (!etag) {
      ccToast(
        "error",
        "Übernahme nicht möglich",
        "Der ETag fehlt. Bitte Learn Genre neu laden."
      );
      return;
    }

    const accepted = await ccConfirm({
      title: "In Artist-Genres übernehmen?",
      text: `${artist} wird mit Primary und Secondary neu in artist_genre.yaml angelegt. Bestehende Artist-Einträge werden nicht verändert. Learn Genre und die Beobachtungshistorie bleiben erhalten.`,
      confirmLabel: "In Artist-Genres übernehmen",
      danger: false,
    });

    if (!accepted) return;

    state.actionBusy = `${artist}:transfer`;
    render();

    try {
      const result = await ccApi(
        "POST",
        `/api/v1/admin/mapping-checks/learn-genre/${encodeURIComponent(artist)}/transfer`,
        { expected_etag: etag }
      );

      ccToast(
        "ok",
        "Artist übernommen",
        result?.message || `${artist} wurde in Artist-Genres übernommen.`
      );
      state.actionBusy = null;
      await loadActive();
    } catch (err) {
      state.actionBusy = null;

      const code = err.data?.detail?.code;
      if (err.status === 409 && code === "ARTIST_ALREADY_EXISTS") {
        ccToast(
          "warning",
          "Artist bereits vorhanden",
          learnErrorMessage(err)
        );
        render();
        return;
      }

      if (err.status === 409) {
        ccToast(
          "warning",
          "Änderungskonflikt",
          "Learn Genre wurde zwischenzeitlich geändert. Die aktuellen Daten werden neu geladen."
        );
        await loadActive();
        return;
      }

      ccToast("error", "Übernahme fehlgeschlagen", learnErrorMessage(err));
      render();
    }
  }

  function onClick(event) {
    const learnButton = event.target.closest("[data-learn-action]");
    if (!learnButton) return;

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
    if (action === "transfer") {
      handleLearnTransfer(artist);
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
