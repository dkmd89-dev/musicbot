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
    ? `<a class="btn btn-sm btn-primary" href="${apiUrl(`/smart-playlists?similar_to=${name}`)}">${ccIcon("playlist", "me-1")}Ähnliche Playlist</a>`
      + `<a class="btn btn-sm" href="${apiUrl(`/library/${name}`)}">${ccIcon("books", "me-1")}Artist ansehen</a>`
    : `<a class="btn btn-sm btn-primary" href="${apiUrl(`/smart-playlists?artist=${name}`)}">${ccIcon("playlist", "me-1")}Playlist mit diesen Tracks</a>`;
  return '<div class="col-md-6 col-xl-4"><div class="card card-sm h-100"><div class="card-body">'
    + `<h4 class="h3 mb-1 text-break">${_escapeHtml(entry.name)}</h4>`
    + `<div class="text-secondary small mb-2">${facts}</div>`
    + (genres.length ? `<div>${ccTags(genres)}</div>`
      + `<div class="text-secondary small mb-2">${_DC_GENRE_SOURCES[entry.genre_source] || ""}</div>` : "")
    + _dcList(entry.reasons)
    + (samples.length ? `<div class="subheader">Zum Reinhören</div>${_dcList(samples)}` : "")
    + `</div><div class="card-footer"><div class="btn-list">${actions}</div></div></div></div>`;
}

// Die Zielbereiche sind Raster (.row): Zustände brauchen eine volle Spalte,
// sonst schrumpfen sie auf ihre Inhaltsbreite.
function _dcStateBox(id) {
  const el = document.getElementById(id);
  el.innerHTML = '<div class="col-12"><div class="card"><div class="card-body"></div></div></div>';
  return el.querySelector(".card-body");
}

function _dcError(id, err, retryFn) {
  if (err.status === 401) return; // ccApi zeigt bereits die Login-Ansicht
  const body = _dcStateBox(id);
  if (err.status === 403) {
    ccState.denied(body);
    return;
  }
  body.parentElement.insertAdjacentHTML("afterbegin", '<div class="card-status-start bg-danger"></div>');
  // Ohne Status = Netzwerkfehler; 4xx ändert sich durch Wiederholen nicht.
  const retry = !err.status || err.status >= 500 ? retryFn : null;
  ccState.error(body, `Empfehlungen nicht erreichbar – ${err.message}`, retry);
}

function _dcRender(id, entries, emptyText) {
  if (!entries.length) {
    ccState.empty(_dcStateBox(id), "Keine Empfehlungen", emptyText);
    return;
  }
  document.getElementById(id).innerHTML = entries.map(_dcCard).join("");
}

async function _dcLoadSimilar(artist) {
  if (!artist) {
    ccState.empty(_dcStateBox("dc-similar"), "Kein Artist gewählt", "Oben rechts einen Artist auswählen.");
    return;
  }
  ccState.loading(_dcStateBox("dc-similar"));
  try {
    const data = await ccApi("GET", `/api/v1/music-intelligence/similar-artists?artist=${encodeURIComponent(artist)}`);
    _dcRender("dc-similar", data.similar, "Kein Artist teilt genug Genres oder Tracks.");
  } catch (err) {
    _dcError("dc-similar", err, () => _dcLoadSimilar(artist));
  }
}

async function _dcLoad() {
  const status = document.getElementById("dc-status");
  const select = document.getElementById("dc-artist");
  status.innerHTML = "";
  select.disabled = true;
  ["dc-new", "dc-rediscover"].forEach((id) => ccState.loading(_dcStateBox(id)));
  try {
    const data = await ccApi("GET", "/api/v1/music-intelligence/discovery");
    if (!data.history_available) {
      status.innerHTML = `<div class="alert alert-info mb-3">${ccIcon("info", "me-2")}`
        + "Für deinen Account liegt kein Hörverlauf vor – geschmacksbasierte Empfehlungen fehlen.</div>";
    }
    _dcRender("dc-new", data.new_artists, "Keine Gast-Artists mit ausreichend Belegen.");
    _dcRender("dc-rediscover", data.rediscover, "Dafür braucht es Hörverlauf und passende, wenig gehörte Artists.");
    select.innerHTML = '<option value="">Artist wählen</option>'
      + data.artists.map((a) => `<option value="${_escapeHtml(a)}">${_escapeHtml(a)}</option>`).join("");
    select.disabled = false;
  } catch (err) {
    ["dc-new", "dc-rediscover"].forEach((id) => _dcError(id, err, _dcLoad));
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
