// control_center/static/pages/smart_playlists.js
// Discover → Smart Playlists: Regeln -> Vorschau -> Speichern als Navidrome-Playlist
// (/api/v1/music-intelligence/playlists/*). Auswahl und Prüfung passieren
// serverseitig; die Seite sendet nur Regeln bzw. die IDs der Vorschau.

const _spState = {
  // `meta`: Antwort der Regel-Vorschau; null, wenn die Titel in Discover gesammelt wurden.
  presets: [], tracks: [], meta: null, options: null, playlists: [],
  plan: 0, // verwirft überholte Vergleiche mit der Ziel-Playlist
  preview: 0, // verwirft überholte Vorschau-Antworten
  edited: false, // aus der Regel-Vorschau wurden Titel entfernt
  started: false, link: "", // zuletzt angewendeter Link aus Discover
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
  _spSuggestName("");
  _spState.tracks = [];
  _spState.meta = null;
  _spState.edited = false;
  _dlSync();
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
    if (_spState.meta) ccState.empty(body, "Keine passenden Songs", "Regeln lockern und erneut versuchen.");
    else _spEmptyPreview();
    return;
  }
  const meta = _spState.meta;
  _spEl("sp-summary").textContent = !meta ? "Deine Auswahl aus Discover" : `${tracks.length} von ${meta.matched} Treffern`
    + (meta && meta.duplicates_removed ? ` · ${meta.duplicates_removed} Duplikate ausgelassen` : "");
  body.innerHTML = _spStats(tracks) + _stMore(tracks.map(_spTrackRow), _SP_VISIBLE);
  _stHydrateImages();
  _spShowPlan();
}

// Neuer Inhalt beginnt immer als neue Playlist. Sonst ergänzte oder ersetzte er
// das Ziel, das noch vom letzten Speichern eingestellt ist.
function _spSuggestName(name) {
  _spEl("sp-target").value = "";
  _spEl("sp-name").value = name.slice(0, 200);
  _spShowPlan();
}

// Titel aus Discover statt aus Regeln.
function _spUseSelection(tracks) {
  _spState.preview++; // Die Auswahl ist neuer als eine noch laufende Vorschau.
  _spState.edited = false;
  if (_spState.meta) {
    _spMarkPreset("");
    _spSuggestName("");
  }
  _spState.tracks = tracks;
  _spState.meta = null;
  _spRenderPreview();
}

// Von Hand gesammelte Titel und Änderungen an der Vorschau gehen nicht ungefragt verloren.
async function _spMayReplaceSelection() {
  const count = _dlSelected().length;
  if (count) {
    return ccConfirm({
      title: "Auswahl verwerfen?", danger: true, confirmLabel: "Verwerfen",
      text: `Du hast ${count} Titel aus Discover gesammelt und noch nicht gespeichert. Die neue Vorschau ersetzt sie.`,
    });
  }
  return !_spState.edited || ccConfirm({
    title: "Änderungen verwerfen?", danger: true, confirmLabel: "Verwerfen",
    text: "Du hast Titel aus der Vorschau entfernt und noch nicht gespeichert. Die neue Vorschau verwirft das.",
  });
}

async function _spPreview() {
  const body = _spEl("sp-preview"), request = ++_spState.preview;
  ccState.loading(body);
  _spEl("sp-save").hidden = true;
  try {
    const result = await ccApi("POST", "/api/v1/music-intelligence/playlists/preview", _spReadRules());
    if (request !== _spState.preview) return;
    _spState.tracks = result.tracks;
    _spState.meta = result;
    _spState.edited = false;
    _dlSync();
    _spRenderPreview();
  } catch (err) {
    if (request === _spState.preview) _dsError(body, err, _spPreview);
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
    + `<div class="text-secondary small">${_stNum(p.song_count)} Tracks${p.duration ? ` · ${_spDuration(p.duration)}` : ""}${p.readonly ? " · automatisch erzeugt" : ""}</div></div>`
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
    // Automatisch erzeugte Playlists überschreibt Navidrome selbst, sie sind kein Ziel.
    const own = data.items.filter((p) => !p.readonly);
    const group = (label, mode) => (own.length ? `<optgroup label="${label}">${own.map((p) =>
      `<option value="${mode}:${_escapeHtml(p.id)}">${label}: ${_escapeHtml(p.name)}</option>`).join("")}</optgroup>` : "");
    const target = _spEl("sp-target"), before = target.value;
    target.innerHTML = '<option value="">Als neue Playlist</option>' + group("Ergänzen", "append") + group("Ersetzen", "replace");
    if (own.some((p) => before.endsWith(`:${p.id}`))) target.value = before;
    _spShowPlan();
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

// Ziel aus der Auswahl: {mode: "create" | "append" | "replace", id, name}
function _spTarget() {
  const [mode, id] = _spEl("sp-target").value.split(/:(.*)/s);
  if (!mode) return { mode: "create", id: "", name: _spEl("sp-name").value.trim() };
  return { mode, id, name: (_spState.playlists.find((p) => p.id === id) || {}).name || "" };
}

function _spFetchPlan(target) {
  return ccApi("POST", "/api/v1/music-intelligence/playlists/plan", {
    track_ids: _spState.tracks.map((t) => t.id), playlist_id: target.id,
  });
}

function _spKeepDuplicates() { return !!(_spEl("sp-duplicates") || {}).checked; }

// Steht vor dem Speichern unter dem Ziel: Was passiert mit der gewählten Playlist?
async function _spShowPlan() {
  const el = _spEl("sp-plan"), target = _spTarget(), request = ++_spState.plan;
  _spEl("sp-name").disabled = target.mode !== "create";
  _spEl("sp-save-label").textContent = { create: "Neu anlegen", append: "Ergänzen", replace: "Ersetzen" }[target.mode];
  if (target.mode === "create" || !_spState.tracks.length) {
    el.innerHTML = "";
    return;
  }
  const keep = _spKeepDuplicates();
  try {
    const plan = await _spFetchPlan(target);
    if (request !== _spState.plan) return;
    if (target.mode === "replace") {
      el.innerHTML = `<div class="text-secondary small">Die ${_stNum(plan.song_count)} Titel in „${_escapeHtml(plan.name)}“ werden durch ${_stNum(_spState.tracks.length)} ersetzt.</div>`;
      return;
    }
    const twice = plan.already_in.length;
    el.innerHTML = `<div class="text-secondary small">${_stNum(plan.new_tracks)} neu für „${_escapeHtml(plan.name)}“ (${_stNum(plan.song_count)} Titel)`
      + `${twice ? `, ${_stNum(twice)} schon enthalten: ${_escapeHtml(plan.already_in.slice(0, 3).join(", "))}${twice > 3 ? " …" : ""}` : ""}</div>`
      + (twice ? `<label class="form-check mt-1 mb-0"><input class="form-check-input" type="checkbox" id="sp-duplicates"${keep ? " checked" : ""}>`
        + '<span class="form-check-label">Auch schon enthaltene Titel noch einmal hinzufügen</span></label>' : "");
  } catch (err) {
    if (request === _spState.plan && err.status !== 401) {
      el.innerHTML = `<div class="text-danger small">Vergleich nicht möglich: ${_escapeHtml(err.message)}</div>`;
    }
  }
}

function _spQuestion(target, plan, count) {
  if (target.mode === "create") {
    const same = _spState.playlists.some((p) => p.name.toLowerCase() === target.name.toLowerCase());
    return { title: "Neue Playlist anlegen?", confirmLabel: "Neu anlegen",
      text: `„${target.name}“ mit ${count} Songs in Navidrome anlegen.${same ? " Eine Playlist mit diesem Namen gibt es schon, sie bleibt unverändert." : ""}` };
  }
  if (target.mode === "append") {
    return { title: "Playlist ergänzen?", confirmLabel: "Ergänzen",
      text: `${count} Songs kommen ans Ende von „${plan.name}“. Die vorhandenen ${plan.song_count} bleiben unverändert.` };
  }
  return { title: "Playlist ersetzen?", confirmLabel: "Ersetzen", danger: true,
    text: `Alle ${plan.song_count} Songs in „${plan.name}“ werden durch ${count} andere ersetzt. Das lässt sich nicht rückgängig machen.` };
}

async function _spSave() {
  const target = _spTarget(), button = _spEl("sp-save-btn");
  if (target.mode === "create" && !target.name) {
    ccToast("error", "Name fehlt", "Bitte einen Namen für die neue Playlist eingeben.");
    return;
  }
  const ids = _spState.tracks.map((t) => t.id), keep = _spKeepDuplicates();
  button.disabled = true;
  try {
    const plan = target.mode === "create" ? null : await _spFetchPlan(target);
    const count = target.mode === "append" && !keep ? plan.new_tracks : ids.length;
    if (!count) {
      ccToast("warn", "Nichts zu ergänzen", `Alle Titel sind schon in „${plan.name}“.`);
      return;
    }
    if (!await ccConfirm(_spQuestion(target, plan, count))) return;
    const result = await ccApi("POST", "/api/v1/music-intelligence/playlists/save", {
      track_ids: ids, mode: target.mode, name: target.mode === "create" ? target.name : "", playlist_id: target.id,
      allow_duplicates: keep, expected_changed: plan ? plan.changed : "",
    });
    ccToast("success", { create: "Playlist angelegt", append: "Playlist ergänzt", replace: "Playlist ersetzt" }[target.mode],
      `${result.song_count} Songs in „${plan ? plan.name : target.name}“.`);
    _spEl("sp-saved").innerHTML = `<div class="alert alert-success mb-3">${ccIcon("check", "me-2")}Playlist gespeichert. `
      + `<a href="${_spPlaylistUrl(result.playlist_id)}">Öffnen und abspielen</a></div>`;
    // Während des Speicherns Entferntes bleibt eine ungespeicherte Änderung.
    if (ids.length === _spState.tracks.length) _spState.edited = false;
    // Gespeichert ist gespeichert: Die nächste Auswahl beginnt leer.
    if (!_spState.meta) _spReset();
    _spEl("sp-target").value = "";
    _dcStateChanged(false); // Übernommene Empfehlungen tragen jetzt einen Status.
    await _spLoadPlaylists();
  } catch (err) {
    ccToast("error", err.status === 409 ? "Playlist wurde inzwischen geändert" : "Nicht gespeichert",
      err.status === 409 ? "Es wurde nichts gespeichert. Bitte die neuen Angaben prüfen und erneut speichern." : err.message);
    if (err.status === 409) await _spLoadPlaylists();
  } finally {
    button.disabled = false;
  }
}

// Links aus Discover: ?similar_to=<Artist>, ?artist=<Artist> (auch mehrfach) oder
// ?genre=<Genre>, dazu max_plays, per_artist und name. Unbekanntes wird ignoriert.
// Derselbe Link wird nur einmal angewendet, sonst gingen beim Reiterwechsel
// eigene Anpassungen verloren.
async function _spApplyDeepLink(params) {
  const options = _spState.options;
  const similarTo = params.get("similar_to"), wanted = params.getAll("artist"), genre = params.get("genre");
  const link = [...params].filter(([key]) => key !== "tab").join("|");
  if (!options || link === _spState.link) return;
  const known = (list, name) => list.some((entry) => entry.name === name);
  const artists = wanted.filter((name) => known(options.artists, name)).slice(0, 200);
  const rules = {};
  let name = "";
  if (similarTo && known(options.artists, similarTo)) {
    rules.similar_to = similarTo;
    name = `Ähnlich wie ${similarTo}`;
  } else if (artists.length) {
    rules.artists = artists;
    name = `Mit ${artists[0]}`;
  } else if (genre && known(options.genres, genre)) {
    rules.genres = [genre];
    name = genre;
  } else {
    _spState.link = link;
    return;
  }
  for (const [key, rule] of [["max_plays", "max_plays"], ["per_artist", "max_per_artist"]]) {
    if (/^\d{1,3}$/.test(params.get(key) || "")) rules[rule] = Number(params.get(key));
  }
  _spState.link = link;
  if (!await _spMayReplaceSelection()) return;
  _spApplyRules(rules);
  _spSuggestName(params.get("name") || name);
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
  _spEl("sp-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (await _spMayReplaceSelection()) _spPreview();
  });
  _spEl("sp-presets").addEventListener("click", async (e) => {
    const button = e.target.closest("[data-sp-preset]");
    const preset = button && _spState.presets.find((p) => p.id === button.dataset.spPreset);
    if (!preset || !await _spMayReplaceSelection()) return;
    _spApplyRules(preset.rules);
    _spMarkPreset(preset.id);
    _spSuggestName(preset.label);
    _spPreview();
  });
  _spEl("sp-target").addEventListener("change", _spShowPlan);
  for (const [key, id] of Object.entries(_SP_LISTS)) _spBindPicker(key, id);
  _spEl("sp-form").addEventListener("change", _spCountMore);
  _spEl("sp-reset").addEventListener("click", async () => {
    if (!await _spMayReplaceSelection()) return;
    _spState.preview++; // Eine noch laufende Vorschau füllt die geleerte Seite nicht wieder.
    _spReset();
  });
  _spEl("sp-playlists").addEventListener("click", _spOnPlaylistClick);
  if (_spState.tracks.length) _spRenderPreview();
  else _spEmptyPreview();
  _spEl("sp-preview").addEventListener("click", (e) => {
    const button = e.target.closest("[data-sp-remove]");
    if (!button) return;
    const open = !!_spEl("sp-preview").querySelector(".cc-st-more.open");
    _spState.tracks.splice(Number(button.dataset.spRemove), 1);
    if (_spState.meta) _spState.edited = true;
    _spRenderPreview();
    _dlSync();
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
