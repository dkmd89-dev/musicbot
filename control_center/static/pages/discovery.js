// control_center/static/pages/discovery.js
// Empfehlungen (GET /api/v1/music-intelligence/discovery und /similar-artists).
// Begründungen und Reihenfolge kommen fertig vom Server.

const _DC_GENRE_SOURCES = {
  mapping: "Genres laut Artist-Mapping",
  tracks: "Genres laut Track-Tags",
  shared_tracks: "Genres der gemeinsamen Tracks",
};

function _dcList(items) {
  return `<ul class="list-group list-group-flush mb-2">${items
    .map((i) => `<li class="list-group-item px-0 py-1 small">${_escapeHtml(i)}</li>`).join("")}</ul>`;
}

function _dcCard(entry) {
  const genres = (entry.genres || []).slice(0, 4);
  const samples = entry.sample_tracks || [];
  const facts = `${entry.own_tracks} ${entry.own_tracks === 1 ? "eigener Track" : "eigene Tracks"} · ${entry.plays} Plays`
    + (entry.bpm ? ` · ${entry.bpm} BPM` : "");
  const name = encodeURIComponent(entry.name);
  // Gäste ohne eigene Tracks: Playlist aus den Tracks, auf denen sie mitwirken.
  const actions = entry.own_tracks
    ? `<a class="btn btn-sm" href="${apiUrl(`/smart-playlists?similar_to=${name}`)}">${ccIcon("playlist", "me-1")}Ähnliche Playlist</a>`
      + `<a class="btn btn-sm" href="${apiUrl(`/library/${name}`)}">${ccIcon("books", "me-1")}Artist ansehen</a>`
    : `<a class="btn btn-sm" href="${apiUrl(`/smart-playlists?artist=${name}`)}">${ccIcon("playlist", "me-1")}Playlist mit diesen Tracks</a>`;
  return '<div class="col-md-6 col-xl-4"><div class="card card-sm h-100"><div class="card-body">'
    + `<div class="h3 mb-1">${_escapeHtml(entry.name)}</div>`
    + `<div class="text-secondary small mb-2">${facts}</div>`
    + (genres.length ? `<div>${ccTags(genres)}</div>`
      + `<div class="text-secondary small mb-2">${_DC_GENRE_SOURCES[entry.genre_source] || ""}</div>` : "")
    + _dcList(entry.reasons)
    + (samples.length ? `<div class="subheader">Zum Reinhören</div>${_dcList(samples)}` : "")
    + `</div><div class="card-footer"><div class="btn-list">${actions}</div></div></div></div>`;
}

function _dcRender(id, entries, emptyText) {
  const el = document.getElementById(id);
  if (!entries.length) {
    ccState.empty(el, "Keine Empfehlungen", emptyText);
    return;
  }
  el.innerHTML = entries.map(_dcCard).join("");
}

async function _dcLoadSimilar(artist) {
  const el = document.getElementById("dc-similar");
  if (!artist) {
    ccState.empty(el, "Kein Artist gewählt", "Oben rechts einen Artist auswählen.");
    return;
  }
  ccState.loading(el);
  try {
    const data = await ccApi("GET", `/api/v1/music-intelligence/similar-artists?artist=${encodeURIComponent(artist)}`);
    _dcRender("dc-similar", data.similar, "Kein Artist teilt genug Genres oder Tracks.");
  } catch (err) {
    ccState.error(el, err.message, () => _dcLoadSimilar(artist));
  }
}

async function _dcLoad() {
  const status = document.getElementById("dc-status");
  ccState.loading(status);
  try {
    const data = await ccApi("GET", "/api/v1/music-intelligence/discovery");
    status.innerHTML = data.history_available ? ""
      : '<div class="alert alert-info mb-0">Für deinen Account liegt kein Hörverlauf vor - geschmacksbasierte Empfehlungen fehlen.</div>';
    _dcRender("dc-new", data.new_artists, "Keine Gast-Artists mit ausreichend Belegen.");
    _dcRender("dc-rediscover", data.rediscover, "Dafür braucht es Hörverlauf und passende, wenig gehörte Artists.");
    document.getElementById("dc-artist").innerHTML = '<option value="">Artist wählen</option>'
      + data.artists.map((a) => `<option value="${_escapeHtml(a)}">${_escapeHtml(a)}</option>`).join("");
  } catch (err) {
    ccState.error(status, err.message, _dcLoad);
  }
}

async function initPage() {
  const who = await checkAuth();
  if (!who) return;
  document.getElementById("dc-artist").addEventListener("change", (e) => _dcLoadSimilar(e.target.value));
  _dcLoadSimilar("");
  _dcLoad();
}

initPage();
