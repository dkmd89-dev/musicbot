// control_center/static/pages/discover_player.js
// Discover → Abspielen und ähnliche Titel. Gespielt wird mit dem Player der
// Navidrome-Seite (navidrome_player.js, Markup in _player.html); hier entstehen
// nur die Warteschlange aus den Empfehlungen und die Liste ähnlicher Titel
// (GET /api/v1/music-intelligence/similar-tracks).

const _DP_SIMILAR_VISIBLE = 6;
const _dpSimilarRequests = {}; // Track-ID -> laufende oder fertige Antwort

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
  if (!_dpSimilarRequests[trackId]) {
    _dpSimilarRequests[trackId] = ccApi("GET", `/api/v1/music-intelligence/similar-tracks?track=${encodeURIComponent(trackId)}`);
    _dpSimilarRequests[trackId].catch(() => { delete _dpSimilarRequests[trackId]; });
  }
  return _dpSimilarRequests[trackId];
}

// Abgelehntes fehlt in neuen Antworten, gespeicherte sind dann überholt.
function _dpForget() {
  Object.keys(_dpSimilarRequests).forEach((id) => { delete _dpSimilarRequests[id]; });
  const item = _dxItems.get(_dxPanelRef);
  if (item && item.type === "track" && _dxPanelOpen()) _dpFillSimilar(document.getElementById("dp-similar"), item.id);
}

function _dpRow(track) {
  const ref = _dcRegisterTrack("similar-tracks", track);
  const facts = [track.shared_genres ? _dcCount(track.shared_genres, "gemeinsames Genre", "gemeinsame Genres") : "",
    track.bpm ? `${track.bpm} BPM` : ""].filter(Boolean).join(" · ");
  return `<div class="d-flex align-items-center gap-2 cc-dc-row" data-dx-item="${_escapeHtml(ref)}">${_stCoverImg(track.id, "music")}`
    + `<div class="flex-fill min-w-0"><div class="fw-semibold text-truncate" title="${_escapeHtml(track.title)}">${_escapeHtml(track.title)}</div>`
    + `<div class="text-secondary small text-truncate">${_escapeHtml(track.artist)}</div>`
    + (facts ? `<div class="text-secondary small text-truncate">${facts}</div>` : "") + `${_dxBadge(ref)}</div>`
    + `${_dpButton(ref, "btn btn-sm btn-icon flex-shrink-0", _dpIcon())}${_dxMenu(ref)}</div>`;
}

// Füllt den Bereich im Detailpanel. Wechselt das Panel inzwischen den Titel,
// ist das Element nicht mehr auf der Seite und die Antwort verfällt.
async function _dpFillSimilar(el, trackId) {
  if (!el) return;
  ccState.loading(el);
  try {
    const data = await _dpSimilar(trackId);
    if (!el.isConnected) return;
    if (!data.tracks.length) el.innerHTML = '<p class="text-secondary mb-0">Kein Titel teilt genug Genres mit diesem.</p>';
    else el.innerHTML = _stMore(data.tracks.map(_dpRow), _DP_SIMILAR_VISIBLE);
    _stHydrateImages();
    _dpSync();
    _dxLogShown();
  } catch (err) {
    if (el.isConnected) _dsError(el, err, () => _dpFillSimilar(el, trackId));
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
}
