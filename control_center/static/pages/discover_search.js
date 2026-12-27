// control_center/static/pages/discover_search.js
// Discover → Suche nach eigenen Titeln, auch solchen ohne Empfehlung. Gesucht
// wird wie auf der Navidrome-Seite (GET /api/v1/navidrome/search); ein Treffer
// öffnet dasselbe Panel mit ähnlichen Titeln wie der Player (discover_player.js).

const _DQ_VISIBLE = 6, _DQ_LIMIT = 100, _DQ_MIN = 2, _DQ_WAIT = 300;
let _dqTimer = null;
let _dqText = ""; // zuletzt gesuchter Text, verwirft überholte Antworten

function _dqEl(id) { return document.getElementById(id); }

// Ohne data-dx-item: Treffer sind keine Empfehlungen und zählen nicht als gezeigt.
function _dqRow(song) {
  const ref = _dcRegisterTrack("search", { ...song, artist: song.artist || "Unbekannter Künstler", genres: [], reasons: [] });
  const title = _escapeHtml(song.title), artist = _escapeHtml(_dxItems.get(ref).artist);
  return '<div class="d-flex align-items-center gap-2 cc-dc-row">'
    + `<button type="button" class="cc-dq-open" data-dq-open="${_escapeHtml(song.id)}" aria-label="Ähnliche Titel zu ${title} von ${artist}">`
    + `${_stCoverImg(song.id, "music")}<span class="flex-fill min-w-0"><span class="d-block fw-semibold text-truncate">${title}</span>`
    + `<span class="d-block text-secondary small text-truncate">${artist}${song.album ? ` · ${_escapeHtml(song.album)}` : ""}</span></span>`
    + `${ccIcon("sparkles", "text-secondary flex-shrink-0")}</button>`
    + `${_dpButton(ref, "btn btn-sm btn-icon flex-shrink-0", _dpIcon())}</div>`;
}

function _dqClear() {
  _dqText = "";
  _dqEl("dq-results").innerHTML = "";
  _dqEl("dq-results").hidden = true;
  _dqEl("dq-status").textContent = "";
}

async function _dqSearch() {
  clearTimeout(_dqTimer);
  const text = _dqEl("dq-input").value.trim(), el = _dqEl("dq-results");
  if (text.length < _DQ_MIN) {
    _dqClear();
    return;
  }
  if (text === _dqText) return;
  _dqText = text;
  el.hidden = false;
  ccState.loading(el);
  try {
    const data = await ccApi("GET", `/api/v1/navidrome/search?q=${encodeURIComponent(text)}&type=songs&limit=${_DQ_LIMIT}`);
    if (text !== _dqText) return;
    const found = data.songs.length;
    _dqEl("dq-status").textContent = found ? `${found} Titel gefunden` : "Keine Titel gefunden";
    el.innerHTML = found ? '<p class="text-secondary small mb-2">Titel antippen, um ähnliche zu sehen.</p>'
      + _stMore(data.songs.map(_dqRow), _DQ_VISIBLE)
      : '<p class="text-secondary mb-0">Kein Titel in deiner Library passt dazu.</p>';
    _stHydrateImages();
    _dpSync();
  } catch (err) {
    if (text !== _dqText) return;
    _dqText = ""; // derselbe Text darf erneut gesucht werden
    _dsError(el, err, _dqSearch);
  }
}

function _dqInit() {
  _dqEl("dq-input").addEventListener("input", () => {
    clearTimeout(_dqTimer);
    _dqTimer = setTimeout(_dqSearch, _DQ_WAIT);
  });
  _dqEl("dq-form").addEventListener("submit", (event) => {
    event.preventDefault();
    _dqSearch();
  });
  _dqEl("dq-results").addEventListener("click", (event) => {
    const target = event.target.closest("[data-dq-open]");
    if (target) _dpOpenCurrent({ id: target.dataset.dqOpen }, target);
  });
}
