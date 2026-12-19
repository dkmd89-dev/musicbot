// control_center/static/pages/auto_learn_discogs.js
// Auto Learn › Discogs Artist: discogs_artist_ids.json einsehen, einzelne Einträge verwerfen und
// Genres aus der Evidenz als Secondary in einen vorhandenen artist_genre.yaml-Eintrag übernehmen.
// Alle Schreibzugriffe laufen über /api/v1/admin/auto-learn/discogs-artists
// (Etag, Sperre und Backup im Backend); die Seite schreibt nie direkt in Dateien.
(function () {
  "use strict";

  const API = "/api/v1/admin/auto-learn/discogs-artists";

  const state = {
    loading: false,
    data: null,
    error: null,
    busy: null,
    selected: Object.create(null),
    status: "ALL",
    role: "ALL",
    search: "",
  };

  const root = document.getElementById("auto-learn-root");
  const content = document.getElementById("auto-learn-content");
  const refresh = document.getElementById("auto-learn-refresh");

  if (!root || !content) return;

  const fmt = (value) => Number(value || 0).toLocaleString("de-DE");
  const esc = (value) => _escapeHtml(value == null ? "" : String(value));

  const STATUS_LABEL = {
    confirmed: ["bg-green-lt", "check", "Bestätigt"],
    ambiguous: ["bg-yellow-lt", "alert", "Mehrdeutig"],
    unresolved: ["bg-secondary-lt", "info", "Ungeklärt"],
  };
  const REASON_LABEL = {
    no_matching_track_credit: "Kein passender Track-Credit bei Discogs",
    search_incomplete: "Suche unvollständig (zu viele Treffer)",
    api_error: "Discogs-Fehler (wird erneut versucht)",
  };
  const SOURCE_LABEL = { release: "Release-Suche", master: "Master-Suche" };

  function findItem(key) {
    return state.data?.results?.find((entry) => entry.key === key);
  }

  function statusBadge(item) {
    const [cls, icon, label] = STATUS_LABEL[item.status] || ["bg-secondary-lt", "info", item.status || "–"];
    return `<span class="badge ${cls}">${ccIcon(icon, "icon-xs me-1")}${esc(label)}</span>`;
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
      if (state.status !== "ALL" && item.status !== state.status) return false;
      if (state.role !== "ALL" && item.role !== state.role) return false;
      return !needle || item.artist.toLocaleLowerCase("de-DE").includes(needle);
    });
  }

  const selectedOf = (key) => state.selected[key] || (state.selected[key] = []);

  // Ein Chip ist nur anklickbar, wenn der Artist einen Eintrag in artist_genre.yaml hat.
  function tagBadges(item, rows, cls) {
    const writable = Boolean(item.manual?.exists);
    return rows.map((row) => {
      const label = `${esc(row.name)} · ${esc(fmt(row.count))}×`;
      if (row.in_mapping) {
        return `<span class="badge bg-green-lt me-1 mb-1" title="Steht bereits im Mapping">${ccIcon("check", "icon-xs me-1")}${label}</span>`;
      }
      if (!writable) return `<span class="badge ${cls} me-1 mb-1">${label}</span>`;
      if (row.umbrella) {
        return `<span class="badge bg-secondary-lt me-1 mb-1" title="Discogs-Sammelbegriff, kein nutzbares Genre">${label}</span>`;
      }
      const on = selectedOf(item.key).includes(row.name);
      return `<button type="button" class="badge ${on ? "bg-primary text-primary-fg" : cls} border-0 me-1 mb-1"
        data-disc-action="toggle" data-disc-key="${esc(item.key)}" data-disc-genre="${esc(row.name)}"
        aria-pressed="${on}" title="Zum Übernehmen auswählen">${label}</button>`;
    }).join("");
  }

  function renderMapping(item) {
    if (!item.manual) return "";
    if (!item.manual.exists) {
      return `<div class="text-secondary small mt-2">Kein Eintrag in artist_genre.yaml: Übernahme nicht möglich
        (es wird kein neuer Eintrag angelegt).</div>`;
    }
    const picked = selectedOf(item.key);
    const busy = state.busy === `${item.key}:secondary`;
    const secondary = item.manual.secondary.length ? item.manual.secondary.join(", ") : "–";
    return `<div class="text-secondary small mt-2">artist_genre.yaml: <strong>${esc(item.manual.primary)}</strong>
        · Secondary: ${esc(secondary)}</div>
      <button type="button" class="btn btn-outline-primary btn-sm mt-2" data-disc-action="apply"
        data-disc-key="${esc(item.key)}" ${picked.length && !busy ? "" : "disabled"}>
        ${ccIcon("plus", "icon-sm me-1")}Als Secondary übernehmen${picked.length ? ` (${picked.length})` : ""}</button>`;
  }

  function renderEvidence(item) {
    const evidence = item.genre_evidence;
    if (!evidence) return '<span class="text-secondary small">–</span>';
    const excluded = evidence.excluded_compilations
      ? ` · ${esc(fmt(evidence.excluded_compilations))} Compilation(s) nicht gezählt` : "";
    return `<div class="text-secondary small mb-1">${esc(fmt(evidence.release_count))} Release(s)${excluded}</div>
      <div>${tagBadges(item, evidence.genres, "bg-blue-lt")}${tagBadges(item, evidence.styles, "bg-purple-lt")}</div>
      ${renderMapping(item)}`;
  }

  function renderIdentity(item) {
    if (!item.discogs_artist_id) {
      const reason = REASON_LABEL[item.reason] || item.reason || "–";
      const candidates = item.candidate_count
        ? ` · ${esc(fmt(item.candidate_count))} Kandidat(en)` : "";
      return `<span class="text-secondary small">${esc(reason)}${candidates}</span>`;
    }
    const name = item.discogs_artist_name && item.discogs_artist_name !== item.artist
      ? ` (${esc(item.discogs_artist_name)})` : "";
    const source = SOURCE_LABEL[item.search_source] || "";
    return `<a href="${esc(item.discogs_url)}" target="_blank" rel="noopener noreferrer">
        ID ${esc(item.discogs_artist_id)}</a>${name}
      ${source ? `<div class="text-secondary small">${esc(source)}</div>` : ""}`;
  }

  function renderRows(results) {
    return results.map((item) => {
      const busy = state.busy === item.key;
      return `<tr>
        <td class="text-break"><strong>${esc(item.artist)}</strong>
          <div class="mt-1">${statusBadge(item)}
            <span class="badge bg-secondary-lt ms-1">${item.role === "featured" ? "Featured" : "Main"}</span></div></td>
        <td class="text-break">${renderIdentity(item)}</td>
        <td>${renderEvidence(item)}</td>
        <td class="text-break small">${esc(item.track_title || "–")}
          <div class="text-secondary">${esc(item.last_checked ? item.last_checked.replace("T", " ").slice(0, 16) : "–")}</div></td>
        <td class="text-end">
          <button type="button" class="btn btn-outline-danger btn-sm" data-disc-action="delete"
            data-disc-key="${esc(item.key)}" ${busy ? "disabled" : ""}>
            ${ccIcon("trash", "icon-sm me-1")}Verwerfen</button>
        </td>
      </tr>`;
    }).join("");
  }

  function filterGroup(attr, current, options) {
    return options.map(([value, label]) =>
      `<button type="button" class="btn btn-sm ${current === value ? "btn-primary" : "btn-outline-secondary"}"
        ${attr}="${value}">${label}</button>`).join("");
  }

  function renderData(data) {
    if (data.error) {
      return `<div class="alert alert-danger" role="alert">${ccIcon("alert", "me-2")}${esc(data.error)}</div>`;
    }
    const counts = data.counts || {};
    const head = `<div class="row row-cards mb-3">
      ${metric("Einträge", data.total)}${metric("Bestätigt", counts.confirmed)}
      ${metric("Ungeklärt", counts.unresolved)}${metric("Mehrdeutig", counts.ambiguous)}
    </div>
    <div class="alert alert-info" role="note">${ccIcon("info", "me-2")}
      Zuordnung von Künstlern zu Discogs-IDs, bestätigt über Track-Credits. Die Genre-Evidenz (Genres blau, Styles lila,
      mit Anzahl der Releases) speist die Secondary-Genres. Chips lassen sich auswählen und von Hand als Secondary in einen
      vorhandenen Eintrag von artist_genre.yaml übernehmen (grün: steht schon drin). Ein verworfener Eintrag wird beim nächsten Download neu aufgelöst;
      ungeklärte Einträge werden sonst erst nach 24 Stunden erneut geprüft.</div>
    <div class="d-flex flex-wrap gap-2 align-items-center mb-3">
      <div class="btn-list">${filterGroup("data-disc-status", state.status, [
        ["ALL", "Alle"], ["confirmed", "Bestätigt"], ["unresolved", "Ungeklärt"], ["ambiguous", "Mehrdeutig"]])}</div>
      <div class="btn-list">${filterGroup("data-disc-role", state.role, [
        ["ALL", "Main + Featured"], ["main", "Main"], ["featured", "Featured"]])}</div>
      <label class="visually-hidden" for="discogs-search">Discogs-Artists durchsuchen</label>
      <input id="discogs-search" type="search" class="form-control form-control-sm w-auto"
        placeholder="Suchen …" value="${esc(state.search)}">
    </div>`;

    const results = visibleResults();
    if (!results.length) {
      return head + `<div class="empty"><div class="empty-icon">${ccIcon("inbox")}</div>
        <p class="empty-title">Keine Einträge</p>
        <p class="empty-subtitle text-secondary">Für diesen Filter gibt es keine Discogs-Artists.</p></div>`;
    }
    return head + `<div class="table-responsive"><table class="table table-vcenter card-table">
      <thead><tr><th>Artist</th><th>Discogs</th><th>Genre-Evidenz</th><th>Letzter Track</th><th></th></tr></thead>
      <tbody>${renderRows(results)}</tbody></table></div>`;
  }

  function render() {
    if (state.loading) return ccState.loading(content);
    if (state.error) {
      const err = state.error;
      if (err.status === 401) return;
      if (err.status === 403) return ccState.denied(content);
      const retryable = !err.status || err.status >= 500;
      return ccState.error(content, `Discogs-Artists nicht erreichbar: ${err.message || "Unbekannter Fehler"}`,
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
      // Daten und Mapping-Etags bilden eine Einheit: alte Auswahl verwerfen.
      state.selected = Object.create(null);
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

  async function discard(key) {
    const item = findItem(key);
    if (!item) return;
    const ok = await ccConfirm({
      title: "Discogs-Eintrag verwerfen?",
      text: `Der Eintrag „${item.artist}“ (${item.role === "featured" ? "Featured" : "Main"}) wird aus discogs_artist_ids.json entfernt ` +
        "(ein Backup wird angelegt). Der Künstler wird beim nächsten Download neu bei Discogs aufgelöst.",
      confirmLabel: "Verwerfen",
      danger: true,
    });
    if (!ok) return;
    state.busy = key;
    render();
    try {
      const result = await ccApi("DELETE",
        `${API}?key=${encodeURIComponent(key)}&expected_etag=${encodeURIComponent(state.data.etag)}`);
      ccToast("ok", "Verworfen", result?.message || "Eintrag entfernt.");
      state.busy = null;
      await load();
    } catch (err) {
      state.busy = null;
      if (err.status === 409) {
        ccToast("warning", "Änderungskonflikt",
          "Die Datei wurde zwischenzeitlich geändert (z. B. durch einen laufenden Download). Die aktuellen Daten werden neu geladen.");
        await load();
        return;
      }
      ccToast("error", "Verwerfen fehlgeschlagen", errorMessage(err));
      render();
    }
  }

  async function applySecondary(key) {
    const item = findItem(key);
    const picked = [...selectedOf(key)];
    if (!item?.manual?.exists || !picked.length) return;
    const ok = await ccConfirm({
      title: "Als Secondary übernehmen?",
      text: `${picked.join(", ")} wird in artist_genre.yaml als Secondary-Genre von „${item.artist}“ ergänzt ` +
        `(Primary ${item.manual.primary} bleibt, ein Backup wird angelegt). Der Bot übernimmt die Änderung nach einem Neustart.`,
      confirmLabel: "Übernehmen",
      danger: false,
    });
    if (!ok) return;
    state.busy = `${key}:secondary`;
    render();
    try {
      const result = await ccApi("POST", `${API}/secondary-genres`,
        { key, genres: picked, expected_etag: item.manual.etag });
      ccToast("ok", result.changed ? "Übernommen" : "Nichts zu tun", result.message || "Gespeichert.");
      state.busy = null;
      await load();
    } catch (err) {
      state.busy = null;
      if (err.status === 409) {
        ccToast("warning", "Änderungskonflikt",
          "Der Mapping-Eintrag wurde zwischenzeitlich geändert. Die aktuellen Daten werden neu geladen.");
        await load();
        return;
      }
      ccToast("error", "Übernehmen fehlgeschlagen", errorMessage(err));
      render();
    }
  }

  root.addEventListener("click", (event) => {
    const status = event.target.closest("[data-disc-status]");
    if (status) {
      state.status = status.dataset.discStatus;
      render();
      return;
    }
    const role = event.target.closest("[data-disc-role]");
    if (role) {
      state.role = role.dataset.discRole;
      render();
      return;
    }
    const button = event.target.closest("[data-disc-action]");
    if (!button) return;
    const action = button.dataset.discAction;
    if (action === "delete") discard(button.dataset.discKey);
    else if (action === "apply") applySecondary(button.dataset.discKey);
    else if (action === "toggle") {
      const picked = selectedOf(button.dataset.discKey);
      const at = picked.indexOf(button.dataset.discGenre);
      if (at >= 0) picked.splice(at, 1);
      else picked.push(button.dataset.discGenre);
      render();
    }
  });

  root.addEventListener("input", (event) => {
    if (event.target.id !== "discogs-search") return;
    // Nur die Tabelle neu zeichnen, damit der Fokus im Suchfeld erhalten bleibt.
    state.search = event.target.value;
    const caret = event.target.selectionStart;
    render();
    const input = document.getElementById("discogs-search");
    input?.focus();
    input?.setSelectionRange(caret, caret);
  });

  refresh?.addEventListener("click", load);
  checkAuth().then((authenticated) => {
    if (authenticated) load();
  });
})();
