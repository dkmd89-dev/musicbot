// control_center/static/pages/discover_player.js
// Discover → Abspielen und ähnliche Titel. Gespielt wird mit dem Player der
// Navidrome-Seite (navidrome_player.js, Markup in _player.html); hier entstehen
// nur die Warteschlange aus den Empfehlungen und die Liste ähnlicher Titel
// (GET /api/v1/music-intelligence/similar-tracks).

const _DP_SIMILAR_VISIBLE = 6;
const _dpSimilarRequests = {}; // "Strategie|Track-ID" -> laufende oder fertige Antwort
// Welche davon wählbar sind, sagt der Server: ohne AudioMuse nur "local".
const _DP_STRATEGIES = {
  local: ["Genre und Tempo", "Gemeinsame Genres, ähnliches Tempo, verwandte Künstler"],
  similarity: ["Mit Klang", "Genre und Tempo, dazu Titel, die ähnlich klingen"],
  hybrid: ["Mit Klang, mehr Künstler", "Wie „Mit Klang“, höchstens zwei Titel je Künstler"],
  flow: ["Klangverlauf", "Zum Durchhören ab diesem Titel: nach Klang gewählt, ohne unnötige Temposprünge, höchstens drei Titel je Künstler"],
};
const _DP_FALLBACK = {
  not_analyzed: "Zu diesem Titel gibt es noch keinen Klangvergleich.",
  unavailable: "Der Klangvergleich ist gerade nicht erreichbar.",
};
let _dpStrategy = "local";   // gilt für alle Titel, bis die Seite neu geladen wird
let _dpAvailable = ["local"];

function _dpSong(item) {
  return { id: item.id, title: item.name, artist: item.artist, album: item.album, duration: item.duration, starred: item.starred };
}

// Abspielknopf eines Titels; `_dpSync` hält Symbol und Beschriftung aktuell.
function _dpButton(ref, cls, content) {
  const item = _dxItems.get(ref);
  return `<button type="button" class="${cls}" data-dp-play="${_escapeHtml(ref)}" title="Abspielen"`
    + ` aria-label="Abspielen: ${_escapeHtml(item.name)}">${content}</button>`;
}

function _dpIcon(cls) { return `<span class="cc-dp-icon ${cls || ""}">${ccIcon("player-play", "m-0")}</span>`; }

// Die ganze Reihe wird zur Warteschlange, der angeklickte Titel beginnt.
// Außerhalb einer Reihe (Banner, Panel, Merkliste) spielt nur dieser Titel.
function _dpPlay(target) {
  const item = _dxItems.get(target.dataset.dpPlay), current = NavPlayer.current();
  if (!item) return;
  if (current && current.id === item.id) {
    NavPlayer.toggle();
    return;
  }
  const row = target.closest("[data-dp-queue]");
  const items = new Map(); // je Titel einmal
  (row ? [...row.querySelectorAll("[data-dp-play]")] : [target]).forEach((el) => {
    const entry = _dxItems.get(el.dataset.dpPlay);
    if (entry) items.set(entry.id, entry);
  });
  NavPlayer.playList([...items.values()].map(_dpSong), [...items.keys()].indexOf(item.id));
}

function _dpSync() {
  const current = NavPlayer.current();
  document.querySelectorAll("[data-dp-play]").forEach((btn) => {
    const item = _dxItems.get(btn.dataset.dpPlay);
    if (!item) return;
    const active = !!current && current.id === item.id, playing = active && NavPlayer.playing;
    const label = playing ? "Pause" : "Abspielen", icon = btn.querySelector(".cc-dp-icon"), text = btn.querySelector("[data-dp-label]");
    btn.classList.toggle("cc-dp-current", active);
    if (btn.title === label) return;
    btn.title = label;
    btn.setAttribute("aria-label", `${label}: ${item.name}`);
    if (icon) icon.innerHTML = ccIcon(playing ? "player-pause" : "player-play", "m-0");
    if (text) text.textContent = label;
  });
}

// --- Ähnliche Titel ----------------------------------------------------------------

function _dpSimilar(trackId) {
  const key = `${_dpStrategy}|${trackId}`;
  if (!_dpSimilarRequests[key]) {
    const request = ccApi("GET", `/api/v1/music-intelligence/similar-tracks?track=${encodeURIComponent(trackId)}`
      + (_dpStrategy === "local" ? "" : `&strategy=${_dpStrategy}`));
    const forget = () => { if (_dpSimilarRequests[key] === request) delete _dpSimilarRequests[key]; };
    _dpSimilarRequests[key] = request;
    // Nach einem Ausfall beim nächsten Öffnen erneut versuchen.
    request.then((data) => { if (data.fallback_reason === "unavailable") forget(); }, forget);
  }
  return _dpSimilarRequests[key];
}

function _dpStrategyHint() { return _DP_STRATEGIES[_dpStrategy][1]; }

// Ein vorhandenes Auswahlfeld bleibt stehen, sonst ginge beim Wechseln der Fokus verloren.
function _dpFillStrategy() {
  const el = document.getElementById("dp-strategy");
  if (!el || el.innerHTML || _dpAvailable.length < 2) return;
  el.innerHTML = '<div class="mb-3"><label class="form-label" for="dp-strategy-select">Auswahl nach</label>'
    + '<select class="form-select" id="dp-strategy-select" data-dp-strategy aria-describedby="dp-strategy-hint">'
    + _dpAvailable.filter((name) => _DP_STRATEGIES[name]).map((name) =>
      `<option value="${name}"${name === _dpStrategy ? " selected" : ""}>${_DP_STRATEGIES[name][0]}</option>`).join("")
    + `</select><div class="form-hint" id="dp-strategy-hint">${_dpStrategyHint()}</div></div>`;
}

function _dpOnChange(event) {
  const select = event.target, item = _dxItems.get(_dxPanelRef);
  if (!select.matches || !select.matches("[data-dp-strategy]") || !_DP_STRATEGIES[select.value] || !item) return;
  _dpStrategy = select.value;
  document.getElementById("dp-strategy-hint").textContent = _dpStrategyHint();
  _dpFillSimilar(document.getElementById("dp-similar"), item.id);
}

// Abgelehntes fehlt in neuen Antworten, gespeicherte sind dann überholt.
function _dpForget() {
  Object.keys(_dpSimilarRequests).forEach((id) => { delete _dpSimilarRequests[id]; });
  const item = _dxItems.get(_dxPanelRef);
  if (item && item.type === "track" && _dxPanelOpen()) _dpFillSimilar(document.getElementById("dp-similar"), item.id);
}

// `area`: Fundstelle, an der die Gründe dieses Titels gelten.
function _dpRow(track, area) {
  const ref = _dcRegisterTrack(area, track);
  const sources = track.sources || []; // leer: ohne Klangvergleich, dann ist Platz für den langen Text
  const facts = [sources.includes("audiomuse") ? "Klang" : "",
    !track.shared_genres ? "" : sources.length ? _dcCount(track.shared_genres, "Genre", "Genres")
      : _dcCount(track.shared_genres, "gemeinsames Genre", "gemeinsame Genres"),
    track.bpm ? `${track.bpm} BPM` : ""].filter(Boolean).join(" · ");
  return `<div class="d-flex align-items-center gap-2 cc-dc-row" data-dx-item="${_escapeHtml(ref)}">${_stCoverImg(track.id, "music")}`
    + `<div class="flex-fill min-w-0"><div class="fw-semibold text-truncate" title="${_escapeHtml(track.title)}">${_escapeHtml(track.title)}</div>`
    + `<div class="text-secondary small text-truncate">${_escapeHtml(track.artist)}</div>`
    + (facts ? `<div class="text-secondary small">${facts}</div>` : "") + `${_dxBadge(ref)}</div>`
    + `${_dpButton(ref, "btn btn-sm btn-icon flex-shrink-0", _dpIcon())}${_dxMenu(ref)}</div>`;
}

// Füllt den Bereich im Detailpanel. Wechselt inzwischen der Titel (dann ist das
// Element nicht mehr auf der Seite) oder die Strategie, verfällt die Antwort.
async function _dpFillSimilar(el, trackId) {
  if (!el) return;
  const strategy = _dpStrategy, current = () => el.isConnected && strategy === _dpStrategy;
  _dpFillStrategy();
  ccState.loading(el);
  try {
    const data = await _dpSimilar(trackId);
    if (!current()) return;
    // Der Klangverlauf beginnt beim Ausgangstitel, eine Playlist daraus deshalb auch.
    el.dataset.dlLead = data.strategy === "flow" ? _dxPanelRef : "";
    _dpAvailable = data.strategies || ["local"];
    _dpFillStrategy();
    const note = data.fallback_reason ? `<p class="text-secondary" role="status">${ccIcon("info-circle", "icon-sm me-1")}`
      + `${_DP_FALLBACK[data.fallback_reason] || _DP_FALLBACK.unavailable} Gezeigt wird die Auswahl nach Genre und Tempo.</p>` : "";
    const empty = data.strategy && data.strategy !== "local" ? "Keine passenden Titel gefunden." : "Kein Titel teilt genug Genres mit diesem.";
    el.innerHTML = note + (data.tracks.length ? _stMore(data.tracks.map((track) => _dpRow(track, "similar-tracks")), _DP_SIMILAR_VISIBLE)
      : `<p class="text-secondary mb-0">${empty}</p>`);
    _stHydrateImages();
    _dpSync();
    _dxLogShown();
  } catch (err) {
    if (current()) _dsError(el, err, () => _dpFillSimilar(el, trackId));
  }
}

// Aus dem Player: Panel des laufenden Titels, auch wenn er in keiner Empfehlung steht.
async function _dpOpenCurrent(song, trigger) {
  try {
    const data = await _dpSimilar(song.id);
    const full = window.tabler.Offcanvas.getInstance(document.getElementById("nav-fullplayer"));
    if (full) full.hide();
    _dxOpen(_dcRegisterTrack("player", data.track), trigger);
  } catch (err) {
    if (err.status !== 401) ccToast("error", "Keine ähnlichen Titel", err.message);
  }
}

function _dpOnClick(event) {
  const target = event.target.closest && event.target.closest("[data-dp-play], [data-dp-add]");
  if (!target) return;
  if (target.dataset.dpPlay) {
    _dpPlay(target);
    return;
  }
  const item = _dxItems.get(target.dataset.dpRef);
  if (!item) return;
  if (target.dataset.dpAdd === "next") NavPlayer.addNext([_dpSong(item)]);
  else NavPlayer.addEnd([_dpSong(item)]);
}

function _dpInit() {
  NavPlayer.linkBase = apiUrl("/navidrome");
  NavPlayer.onSimilar = _dpOpenCurrent;
  NavPlayer.onRender = _dpSync;
  NavPlayer.init();
  document.addEventListener("click", _dpOnClick);
  document.addEventListener("change", _dpOnChange);
}
