// control_center/static/pages/smart_playlists.js
// Smart Playlists: Regeln -> Vorschau -> Speichern als Navidrome-Playlist
// (/api/v1/music-intelligence/playlists/*). Auswahl und Prüfung passieren
// serverseitig; die Seite sendet nur Regeln bzw. die IDs der Vorschau.

const _spState = {
  presets: [], tracks: [], meta: null,
  // Mehrfachauswahl je Feld: Auswählen fügt hinzu, der Chip entfernt wieder.
  chosen: { genres: [], exclude_genres: [], artists: [], exclude_artists: [] },
};

const _SP_NUMBERS = {
  bpm_min: "sp-bpm-min", bpm_max: "sp-bpm-max",
  year_min: "sp-year-min", year_max: "sp-year-max",
  min_plays: "sp-min-plays", max_plays: "sp-max-plays",
  min_bitrate: "sp-bitrate", added_within_days: "sp-days",
  max_per_artist: "sp-per-artist", limit: "sp-limit",
};
const _SP_LISTS = {
  genres: "sp-genres", exclude_genres: "sp-exclude-genres",
  artists: "sp-artists", exclude_artists: "sp-exclude-artists",
};

function _spEl(id) { return document.getElementById(id); }

function _spReadRules() {
  const rules = {
    sort: _spEl("sp-sort").value,
    favorites_only: _spEl("sp-favorites").checked,
    album: _spEl("sp-album").value.trim(),
    similar_to: _spEl("sp-similar").value,
  };
  for (const [key, id] of Object.entries(_SP_LISTS)) {
    rules[key] = [..._spState.chosen[key]];
  }
  for (const [key, id] of Object.entries(_SP_NUMBERS)) {
    const value = _spEl(id).value.trim();
    if (value !== "") rules[key] = Number(value);
  }
  return rules;
}

function _spApplyRules(rules) {
  _spEl("sp-form").reset();
  _spEl("sp-sort").value = rules.sort || "random";
  _spEl("sp-favorites").checked = !!rules.favorites_only;
  _spEl("sp-album").value = rules.album || "";
  _spEl("sp-similar").value = rules.similar_to || "";
  for (const [key, id] of Object.entries(_SP_LISTS)) {
    _spState.chosen[key] = [...(rules[key] || [])];
    _spRenderChips(key, id);
  }
  for (const [key, id] of Object.entries(_SP_NUMBERS)) {
    if (rules[key] !== undefined) _spEl(id).value = rules[key];
  }
}

function _spRenderChips(key, id) {
  _spEl(`${id}-chosen`).innerHTML = _spState.chosen[key]
    .map((value, i) => `<button type="button" class="btn btn-sm" data-sp-chip="${i}" title="Entfernen" aria-label="${_escapeHtml(value)} entfernen">`
      + `${_escapeHtml(value)}${ccIcon("x", "icon-sm ms-1")}</button>`)
    .join("");
}

function _spBindPicker(key, id) {
  _spEl(id).addEventListener("change", (e) => {
    const value = e.target.value;
    e.target.value = "";
    if (value && !_spState.chosen[key].includes(value)) _spState.chosen[key].push(value);
    _spRenderChips(key, id);
  });
  _spEl(`${id}-chosen`).addEventListener("click", (e) => {
    const chip = e.target.closest("[data-sp-chip]");
    if (!chip) return;
    _spState.chosen[key].splice(Number(chip.dataset.spChip), 1);
    _spRenderChips(key, id);
  });
}

function _spFillOptions(id, items) {
  _spEl(id).innerHTML = '<option value="">Hinzufügen …</option>' + items
    .map((i) => `<option value="${_escapeHtml(i.name)}">${_escapeHtml(i.name)} (${i.count})</option>`)
    .join("");
}

function _spDuration(seconds) {
  const minutes = Math.round((seconds || 0) / 60);
  return minutes >= 60 ? `${Math.floor(minutes / 60)} h ${minutes % 60} min` : `${minutes} min`;
}

function _spRenderPreview() {
  const body = _spEl("sp-preview");
  const tracks = _spState.tracks;
  _spEl("sp-save").hidden = tracks.length === 0;
  if (!tracks.length) {
    _spEl("sp-summary").textContent = "";
    ccState.empty(body, "Keine passenden Songs", "Regeln lockern und erneut versuchen.");
    return;
  }
  const meta = _spState.meta;
  _spEl("sp-summary").textContent = `${tracks.length} von ${meta.matched} Treffern · `
    + `${_spDuration(tracks.reduce((sum, t) => sum + t.duration, 0))}`
    + (meta.duplicates_removed ? ` · ${meta.duplicates_removed} Duplikate ausgelassen` : "");
  body.innerHTML = '<div class="table-responsive"><table class="table card-table table-vcenter">'
    + '<thead><tr><th>Titel</th><th class="d-none d-md-table-cell">BPM</th>'
    + '<th class="d-none d-md-table-cell">Plays</th><th></th></tr></thead><tbody>'
    + tracks.map((t, i) => "<tr><td>"
      + `<div class="fw-semibold">${_escapeHtml(t.title)}</div>`
      + `<div class="text-secondary small">${_escapeHtml(t.artist)} · ${_escapeHtml(t.album)}</div></td>`
      + `<td class="d-none d-md-table-cell">${t.bpm ?? "–"}</td>`
      + `<td class="d-none d-md-table-cell">${t.plays}</td>`
      + `<td class="text-end"><button type="button" class="btn btn-sm btn-icon btn-ghost-secondary" data-sp-remove="${i}" title="Aus Vorschau entfernen" aria-label="Aus Vorschau entfernen">${ccIcon("x")}</button></td>`
      + "</tr>").join("")
    + "</tbody></table></div>";
}

async function _spPreview() {
  const body = _spEl("sp-preview");
  ccState.loading(body);
  _spEl("sp-save").hidden = true;
  try {
    const result = await ccApi("POST", "/api/v1/music-intelligence/playlists/preview", _spReadRules());
    _spState.tracks = result.tracks;
    _spState.meta = result;
    _spRenderPreview();
  } catch (err) {
    ccState.error(body, err.message, _spPreview);
  }
}

async function _spLoadPlaylists() {
  try {
    const data = await ccApi("GET", "/api/v1/navidrome/playlists?page_size=100");
    _spEl("sp-target").innerHTML = '<option value="">Als neue Playlist</option>'
      + data.items.map((p) => `<option value="${_escapeHtml(p.id)}">Ersetzen: ${_escapeHtml(p.name)}</option>`).join("");
  } catch (err) {
    // Speichern als neue Playlist bleibt möglich.
    ccDebug("Playlists nicht ladbar", err.message, "WARNING");
  }
}

async function _spSave() {
  const target = _spEl("sp-target");
  const name = _spEl("sp-name").value.trim();
  const replace = target.value;
  if (!replace && !name) {
    ccToast("error", "Name fehlt", "Bitte einen Namen für die neue Playlist eingeben.");
    return;
  }
  const count = _spState.tracks.length;
  const ok = await ccConfirm(replace
    ? { title: "Playlist ersetzen?", text: `Der Inhalt von „${target.selectedOptions[0].textContent.replace("Ersetzen: ", "")}“ wird durch ${count} Songs ersetzt.`, confirmLabel: "Ersetzen", danger: true }
    : { title: "Playlist speichern?", text: `„${name}“ mit ${count} Songs in Navidrome anlegen.`, confirmLabel: "Speichern" });
  if (!ok) return;
  const button = _spEl("sp-save-btn");
  button.disabled = true;
  try {
    const result = await ccApi("POST", "/api/v1/music-intelligence/playlists/save", {
      track_ids: _spState.tracks.map((t) => t.id), name: replace ? "" : name, playlist_id: replace,
    });
    ccToast("success", "Gespeichert", `${result.song_count} Songs in Navidrome.`);
    _spEl("sp-saved").innerHTML = `<div class="alert alert-success mb-0">${ccIcon("check", "me-2")}Playlist gespeichert. `
      + `<a href="${apiUrl(`/navidrome#/playlist/${encodeURIComponent(result.playlist_id)}`)}">Öffnen und abspielen</a></div>`;
    await _spLoadPlaylists();
  } catch (err) {
    ccToast("error", "Nicht gespeichert", err.message);
  } finally {
    button.disabled = false;
  }
}

// Links aus Discovery und Artist-Seite: ?similar_to=<Artist> oder ?artist=<Artist>.
// Unbekannte Namen werden ignoriert.
function _spApplyDeepLink(options) {
  const params = new URLSearchParams(window.location.search);
  const similarTo = params.get("similar_to");
  const artist = params.get("artist");
  const known = (name) => options.artists.some((a) => a.name === name);
  if (similarTo && known(similarTo)) {
    _spApplyRules({ similar_to: similarTo });
    _spEl("sp-name").value = `Ähnlich wie ${similarTo}`;
  } else if (artist && known(artist)) {
    _spApplyRules({ artists: [artist] });
    _spEl("sp-name").value = `Mit ${artist}`;
  } else {
    return;
  }
  _spPreview();
}

async function _spLoadOptions() {
  const status = _spEl("sp-status");
  ccState.loading(status);
  try {
    const options = await ccApi("GET", "/api/v1/music-intelligence/playlists/options");
    status.innerHTML = options.history_available ? ""
      : '<div class="alert alert-info mb-0">Für deinen Account liegt kein Hörverlauf vor - Play-Filter zählen jeden Song als ungehört.</div>';
    _spState.presets = options.presets;
    _spFillOptions("sp-genres", options.genres);
    _spFillOptions("sp-exclude-genres", options.genres);
    _spFillOptions("sp-artists", options.artists);
    _spFillOptions("sp-exclude-artists", options.artists);
    _spEl("sp-similar").innerHTML = '<option value="">–</option>' + options.artists
      .map((a) => `<option value="${_escapeHtml(a.name)}">${_escapeHtml(a.name)}</option>`).join("");
    _spEl("sp-presets").innerHTML = options.presets
      .map((p) => `<button type="button" class="btn btn-sm" data-sp-preset="${_escapeHtml(p.id)}" aria-pressed="false">${_escapeHtml(p.label)}</button>`)
      .join("");
    _spApplyDeepLink(options);
  } catch (err) {
    ccState.error(status, err.message, _spLoadOptions);
  }
}

function initSmartPlaylistsPage() {
  _spEl("sp-form").addEventListener("submit", (e) => { e.preventDefault(); _spPreview(); });
  _spEl("sp-presets").addEventListener("click", (e) => {
    const button = e.target.closest("[data-sp-preset]");
    const preset = button && _spState.presets.find((p) => p.id === button.dataset.spPreset);
    if (!preset) return;
    _spApplyRules(preset.rules);
    _spEl("sp-presets").querySelectorAll("[data-sp-preset]").forEach((b) => {
      b.classList.toggle("active", b === button);
      b.setAttribute("aria-pressed", String(b === button));
    });
    _spEl("sp-preset-hint").textContent = preset.description;
    _spEl("sp-name").value = preset.label;
    _spPreview();
  });
  for (const [key, id] of Object.entries(_SP_LISTS)) _spBindPicker(key, id);
  ccState.empty(_spEl("sp-preview"), "Noch keine Vorschau", "Wähle eine Vorlage oder stelle Regeln ein.");
  _spEl("sp-preview").addEventListener("click", (e) => {
    const button = e.target.closest("[data-sp-remove]");
    if (!button) return;
    _spState.tracks.splice(Number(button.dataset.spRemove), 1);
    _spRenderPreview();
  });
  _spEl("sp-save-btn").addEventListener("click", _spSave);
  _spLoadOptions();
  _spLoadPlaylists();
}

async function initPage() {
  const who = await checkAuth();
  if (!who) return;
  initSmartPlaylistsPage();
}

initPage();
