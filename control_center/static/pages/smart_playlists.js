// control_center/static/pages/smart_playlists.js
// Discover → Smart Playlists: Regeln -> Vorschau -> Speichern als Navidrome-Playlist
// (/api/v1/music-intelligence/playlists/*). Auswahl und Prüfung passieren
// serverseitig; die Seite sendet nur Regeln bzw. die IDs der Vorschau.

const _spState = {
  presets: [], tracks: [], meta: null, options: null, playlists: [],
  started: false, link: "", // zuletzt angewendeter Link (?similar_to= / ?artist=)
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

const _SP_API = "/api/v1/navidrome/playlists"; // bestehende Playlist-Verwaltung
const _SP_VISIBLE = 8; // Tracks vor "Alle anzeigen"
const _SP_PRESET_ICONS = {
  deutschrap_discovery: "microphone", workout: "barbell", driving: "car", slow: "moon",
  new_discoveries: "sparkles", rising_tempo: "trending-up", favorites: "heart",
};
// Felder hinter "Weitere Filter": Ihre Anzahl steht am Knopf, damit eine
// Vorlage keine unsichtbaren Regeln setzt.
const _SP_MORE = ["album", "favorites_only", "exclude_genres", "exclude_artists", "year_min", "year_max",
  "min_plays", "max_plays", "min_bitrate", "added_within_days"];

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
  _spCountMore();
}

function _spCountMore() {
  const rules = _spReadRules();
  const active = _SP_MORE.filter((key) => (Array.isArray(rules[key]) ? rules[key].length
    : rules[key] !== undefined && rules[key] !== "" && rules[key] !== false)).length;
  _spEl("sp-more-count").textContent = active ? `(${active} aktiv)` : "";
}

function _spMarkPreset(id) {
  _spEl("sp-presets").querySelectorAll("[data-sp-preset]").forEach((b) => {
    b.classList.toggle("active", b.dataset.spPreset === id);
    b.setAttribute("aria-pressed", String(b.dataset.spPreset === id));
  });
}

function _spReset() {
  _spApplyRules({});
  _spMarkPreset("");
  _spEl("sp-name").value = "";
  _spState.tracks = [];
  _spEl("sp-summary").textContent = "";
  _spEl("sp-save").hidden = true;
  _spEmptyPreview();
}

function _spEmptyPreview() {
  ccState.empty(_spEl("sp-preview"), "Noch keine Vorschau", "Wähle eine Vorlage oder stelle Regeln ein.");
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
    _spCountMore();
  });
  _spEl(`${id}-chosen`).addEventListener("click", (e) => {
    const chip = e.target.closest("[data-sp-chip]");
    if (!chip) return;
    _spState.chosen[key].splice(Number(chip.dataset.spChip), 1);
    _spRenderChips(key, id);
    _spCountMore();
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

function _spStat(icon, label, value) {
  return `<div class="d-flex align-items-center gap-2">${_stIconBox(icon)}<div class="min-w-0"><div class="subheader">${label}</div>`
    + `<div class="fw-semibold">${_escapeHtml(value)}</div></div></div>`;
}

// Kennzahlen der angezeigten Tracks, daher auch nach dem Entfernen richtig.
function _spStats(tracks) {
  const artists = new Set(tracks.map((t) => t.artist.split(" • ")[0].toLowerCase()));
  const tempos = tracks.map((t) => t.bpm).filter((bpm) => typeof bpm === "number");
  const average = tempos.length ? _stNum(Math.round(tempos.reduce((sum, bpm) => sum + bpm, 0) / tempos.length)) : "–";
  return `<div class="cc-sp-stats mb-3">${_spStat("music", "Tracks", _stNum(tracks.length))}`
    + _spStat("users", "Künstler", _stNum(artists.size)) + _spStat("metronome", "Ø BPM", average)
    + `${_spStat("clock", "Dauer", _spDuration(tracks.reduce((sum, t) => sum + t.duration, 0)))}</div>`;
}

function _spTrackRow(t, i) {
  return '<div class="d-flex align-items-center gap-2 cc-dc-row">'
    + _stCoverImg(t.id, "music", "avatar-sm")
    + `<div class="flex-fill min-w-0"><div class="fw-semibold text-truncate">${_escapeHtml(t.title)}</div>`
    + `<div class="text-secondary small text-truncate">${_escapeHtml(t.artist)} · ${_escapeHtml(t.album)}</div></div>`
    + `<span class="text-secondary small text-nowrap">${t.bpm ? `${t.bpm} BPM` : "–"}</span>`
    + `<span class="text-secondary small text-nowrap text-end d-none d-md-inline cc-sp-plays">${_stNum(t.plays)} ${t.plays === 1 ? "Play" : "Plays"}</span>`
    + `<button type="button" class="btn btn-sm btn-icon btn-ghost-secondary" data-sp-remove="${i}" title="Aus Vorschau entfernen" aria-label="${_escapeHtml(t.title)} aus Vorschau entfernen">${ccIcon("x")}</button></div>`;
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
  _spEl("sp-summary").textContent = `${tracks.length} von ${meta.matched} Treffern`
    + (meta.duplicates_removed ? ` · ${meta.duplicates_removed} Duplikate ausgelassen` : "");
  body.innerHTML = _spStats(tracks) + _stMore(tracks.map(_spTrackRow), _SP_VISIBLE);
  _stHydrateImages();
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
    _dsError(body, err, _spPreview);
  }
}

function _spPlaylistUrl(id) {
  return apiUrl(`/navidrome#/playlist/${encodeURIComponent(id)}`);
}

function _spPlaylistRow(p) {
  const name = _escapeHtml(p.name), url = _spPlaylistUrl(p.id);
  const action = (key, icon, label, cls) => `<button type="button" class="btn btn-sm btn-icon ${cls}" data-sp-${key}="${_escapeHtml(p.id)}"`
    + ` title="${label}" aria-label="${name}: ${label}">${ccIcon(icon)}</button>`;
  return '<div class="d-flex align-items-center gap-3 cc-dc-row">'
    + _stCoverImg(p.id, "playlist", "avatar-md")
    + `<div class="flex-fill min-w-0"><a class="text-reset fw-semibold text-truncate d-block" href="${url}">${name}</a>`
    + `<div class="text-secondary small">${_stNum(p.song_count)} Tracks${p.duration ? ` · ${_spDuration(p.duration)}` : ""}</div></div>`
    + `<div class="btn-list flex-nowrap gap-1"><a class="btn btn-sm btn-icon btn-ghost-teal" href="${url}" title="Öffnen und abspielen" aria-label="${name}: Öffnen und abspielen">${ccIcon("player-play")}</a>`
    + action("rename", "edit", "Umbenennen", "btn-ghost-secondary") + action("delete", "trash", "Löschen", "btn-ghost-danger")
    + "</div></div>";
}

async function _spLoadPlaylists() {
  const list = _spEl("sp-playlists");
  ccState.loading(list);
  try {
    const data = await ccApi("GET", `${_SP_API}?page_size=100`);
    _spState.playlists = data.items;
    _spEl("sp-target").innerHTML = '<option value="">Als neue Playlist</option>'
      + data.items.map((p) => `<option value="${_escapeHtml(p.id)}">Ersetzen: ${_escapeHtml(p.name)}</option>`).join("");
    if (data.items.length) {
      list.innerHTML = _stMore(data.items.map(_spPlaylistRow), 0, true)
        + (data.has_next ? `<a class="btn btn-sm btn-ghost-secondary" href="${apiUrl("/navidrome")}">Weitere auf der Navidrome-Seite</a>` : "");
      _stHydrateImages();
    } else {
      ccState.empty(list, "Noch keine Playlists", "Speichere oben eine Vorschau als Playlist.");
    }
  } catch (err) {
    // Speichern als neue Playlist bleibt möglich.
    ccDebug("Playlists nicht ladbar", err.message, "WARNING");
    _dsError(list, err, _spLoadPlaylists);
  }
}

async function _spRename(playlist) {
  const raw = await ccPrompt({
    title: "Playlist umbenennen", label: "Neuer Name", value: playlist.name, required: true, confirmLabel: "Umbenennen",
  });
  const name = (raw || "").trim();
  if (!name || name === playlist.name) return;
  try {
    await ccApi("PUT", `${_SP_API}/${encodeURIComponent(playlist.id)}`, { name });
    ccToast("success", "Playlist umbenannt", name);
    await _spLoadPlaylists();
  } catch (err) { ccToast("error", "Umbenennen fehlgeschlagen", err.message); }
}

async function _spDelete(playlist) {
  const ok = await ccConfirm({
    title: `Playlist „${playlist.name}“ löschen?`,
    text: "Diese Aktion kann nicht rückgängig gemacht werden. Musikdateien bleiben erhalten.",
    confirmLabel: "Löschen", danger: true,
  });
  if (!ok) return;
  try {
    await ccApi("DELETE", `${_SP_API}/${encodeURIComponent(playlist.id)}`);
    ccToast("success", "Playlist gelöscht", playlist.name);
    await _spLoadPlaylists();
  } catch (err) { ccToast("error", "Löschen fehlgeschlagen", err.message); }
}

function _spOnPlaylistClick(event) {
  const button = event.target.closest("[data-sp-rename], [data-sp-delete]");
  const playlist = button && _spState.playlists.find((p) => p.id === (button.dataset.spRename || button.dataset.spDelete));
  if (playlist) (button.dataset.spRename ? _spRename : _spDelete)(playlist);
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
    _spEl("sp-saved").innerHTML = `<div class="alert alert-success mb-3">${ccIcon("check", "me-2")}Playlist gespeichert. `
      + `<a href="${_spPlaylistUrl(result.playlist_id)}">Öffnen und abspielen</a></div>`;
    await _spLoadPlaylists();
  } catch (err) {
    ccToast("error", "Nicht gespeichert", err.message);
  } finally {
    button.disabled = false;
  }
}

// Links aus Empfehlungen und Artist Intelligence: ?similar_to=<Artist> oder ?artist=<Artist>.
// Unbekannte Namen werden ignoriert.
// Derselbe Link wird nur einmal angewendet, sonst gingen beim Reiterwechsel
// eigene Anpassungen verloren.
function _spApplyDeepLink(params) {
  const options = _spState.options;
  const similarTo = params.get("similar_to"), artist = params.get("artist");
  const link = JSON.stringify([similarTo, artist]);
  if (!options || link === _spState.link) return;
  _spState.link = link;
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
  _spMarkPreset("");
  _spPreview();
}

async function _spLoadOptions(params) {
  const status = _spEl("sp-status");
  ccState.loading(status);
  try {
    const options = await ccApi("GET", "/api/v1/music-intelligence/playlists/options");
    status.innerHTML = options.history_available ? ""
      : '<div class="alert alert-info mb-3">Für deinen Account liegt kein Hörverlauf vor – Play-Filter zählen jeden Song als ungehört.</div>';
    _spState.options = options;
    _spState.presets = options.presets;
    _spFillOptions("sp-genres", options.genres);
    _spFillOptions("sp-exclude-genres", options.genres);
    _spFillOptions("sp-artists", options.artists);
    _spFillOptions("sp-exclude-artists", options.artists);
    _spEl("sp-similar").innerHTML = '<option value="">–</option>' + options.artists
      .map((a) => `<option value="${_escapeHtml(a.name)}">${_escapeHtml(a.name)}</option>`).join("");
    _spEl("sp-presets").innerHTML = options.presets
      .map((p) => `<button type="button" class="cc-sp-preset" data-sp-preset="${_escapeHtml(p.id)}" aria-pressed="false">`
        + `<span class="cc-sp-art">${ccIcon(_SP_PRESET_ICONS[p.id] || "playlist")}</span><span class="fw-semibold">${_escapeHtml(p.label)}</span>`
        + `<span class="text-secondary small">${_escapeHtml(p.description)}</span></button>`)
      .join("");
    _spApplyDeepLink(params);
  } catch (err) {
    _dsError(status, err, () => _spLoadOptions(params));
  }
}

function _spInit(params) {
  _spEl("sp-form").addEventListener("submit", (e) => { e.preventDefault(); _spPreview(); });
  _spEl("sp-presets").addEventListener("click", (e) => {
    const button = e.target.closest("[data-sp-preset]");
    const preset = button && _spState.presets.find((p) => p.id === button.dataset.spPreset);
    if (!preset) return;
    _spApplyRules(preset.rules);
    _spMarkPreset(preset.id);
    _spEl("sp-name").value = preset.label;
    _spPreview();
  });
  for (const [key, id] of Object.entries(_SP_LISTS)) _spBindPicker(key, id);
  _spEl("sp-form").addEventListener("change", _spCountMore);
  _spEl("sp-reset").addEventListener("click", _spReset);
  _spEl("sp-playlists").addEventListener("click", _spOnPlaylistClick);
  _spEmptyPreview();
  _spEl("sp-preview").addEventListener("click", (e) => {
    const button = e.target.closest("[data-sp-remove]");
    if (!button) return;
    const open = !!_spEl("sp-preview").querySelector(".cc-st-more.open");
    _spState.tracks.splice(Number(button.dataset.spRemove), 1);
    _spRenderPreview();
    // Aufgeklappte Liste bleibt nach dem Entfernen offen.
    const more = open && _spEl("sp-preview").querySelector("[data-st-more]");
    if (more) more.click();
  });
  _spEl("sp-save-btn").addEventListener("click", _spSave);
  _spLoadOptions(params);
  _spLoadPlaylists();
}

function showSmartPlaylists(params) {
  if (_spState.started) {
    _spApplyDeepLink(params);
    return;
  }
  _spState.started = true;
  _spInit(params);
}
