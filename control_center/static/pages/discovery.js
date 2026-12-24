// control_center/static/pages/discovery.js
// Discover → Empfehlungen (GET /api/v1/music-intelligence/discovery und
// /similar-artists). Begründungen und Reihenfolge kommen fertig vom Server.

const _DC_NEW_VISIBLE = 3;
const _DC_GENRE_SOURCES = {
  mapping: "Genres laut Artist-Mapping",
  tracks: "Genres laut Track-Tags",
  shared_tracks: "Genres der gemeinsamen Tracks",
};

let _dcLoaded = false;
let _dcRequest = 0; // verwirft überholte Antworten der Künstlerauswahl

function _dcEl(id) { return document.getElementById(id); }

function _dcFacts(entry) {
  const own = entry.own_tracks && entry.own_tracks < entry.appearances ? ` (${entry.own_tracks} eigene)` : "";
  const fact = (icon, text) => `<span class="text-nowrap">${ccIcon(icon, "icon-sm me-1")}${text}</span>`;
  return '<div class="d-flex flex-wrap gap-2 text-secondary small mb-1">'
    + (entry.bpm ? fact("metronome", `${entry.bpm} BPM`) : "")
    + fact("music", `${entry.appearances} ${entry.appearances === 1 ? "Track" : "Tracks"}${own}`)
    + fact("player-play", `${_stNum(entry.plays)} Plays`) + "</div>";
}

function _dcArtistLink(name, cls) {
  return `<a class="text-reset ${cls || ""}" href="${_escapeHtml(_dsUrl("artist-intelligence", { artist: name }))}">${_escapeHtml(name)}</a>`;
}

// Große Karte: neue Künstler.
function _dcCard(entry) {
  const samples = entry.sample_tracks || [];
  return '<div class="col-xl-4"><div class="card card-sm h-100"><div class="card-body d-flex flex-column">'
    + `<div class="d-flex gap-3 mb-2">${_dsArtistTile(entry.name, "avatar-xl")}<div class="min-w-0">`
    + `<h4 class="h3 mb-1 text-break">${_dcArtistLink(entry.name)}</h4>${_dcFacts(entry)}`
    + `<div class="small" title="${_DC_GENRE_SOURCES[entry.genre_source] || ""}">${ccTags((entry.genres || []).slice(0, 4))}</div></div></div>`
    + `<ul class="list-unstyled text-secondary small mb-2">${entry.reasons.map((r) => `<li>${_escapeHtml(r)}</li>`).join("")}</ul>`
    + (samples.length ? '<details class="small mb-2"><summary>Zum Reinhören</summary>'
      + `<ul class="list-unstyled text-secondary mb-0">${samples.map((s) => `<li>${_escapeHtml(s)}</li>`).join("")}</ul></details>` : "")
    + `<div class="mt-auto">${_dsPlaylistLink(entry.name, entry.own_tracks, "btn-primary w-100")}</div>`
    + "</div></div></div>";
}

function _dcCards(entries) {
  const row = (list, attrs) => `<div${attrs}><div class="row row-cards">${list.map(_dcCard).join("")}</div></div>`;
  const rest = entries.slice(_DC_NEW_VISIBLE);
  if (!rest.length) return row(entries, "");
  const label = `Alle ${entries.length} anzeigen`;
  return row(entries.slice(0, _DC_NEW_VISIBLE), "") + `<div>${row(rest, ' class="mt-3" hidden')}`
    + `<button type="button" class="btn btn-sm btn-ghost-secondary mt-2" data-st-more="${label}" aria-expanded="false">${label}</button></div>`;
}

function _dcRow(image, title, lines, bpm, action) {
  return `<div class="d-flex align-items-center gap-3 cc-dc-row">${image}<div class="flex-fill min-w-0">`
    + `<div class="fw-semibold text-truncate">${title}</div>`
    + `${lines.map((l) => `<div class="text-secondary small">${l}</div>`).join("")}</div>`
    + (bpm ? `<span class="text-secondary small text-nowrap d-none d-sm-inline">${ccIcon("metronome", "icon-sm me-1")}${bpm} BPM</span>` : "")
    + `${action}</div>`;
}

function _dcIconLink(params, label) {
  return `<a class="btn btn-sm btn-icon btn-ghost-teal" href="${_escapeHtml(_dsUrl("smart-playlists", params))}"`
    + ` title="${label}" aria-label="${label}">${ccIcon("playlist")}</a>`;
}

function _dcTasteRow(entry) {
  return _dcRow(_stArtistImg(entry.name, "avatar-md"), _dcArtistLink(entry.name),
    [_escapeHtml(entry.reasons.join(" · "))], entry.bpm,
    _dcIconLink({ similar_to: entry.name }, "Ähnliche Playlist"));
}

function _dcDate(iso) {
  const [y, m, d] = String(iso).split("-");
  return `${Number(d)}.${Number(m)}.${y}`;
}

function _dcLongRow(entry) {
  const track = entry.kind === "track";
  return _dcRow(track ? _stCoverImg(entry.cover_id, "music", "avatar-md") : _stArtistImg(entry.name, "avatar-md"),
    track ? _escapeHtml(entry.name) : _dcArtistLink(entry.name),
    [track ? _dcArtistLink(entry.artist) : "Künstler",
      `${_stNum(entry.plays)}-mal gehört, zuletzt am ${_dcDate(entry.last_played)}`], entry.bpm,
    _dcIconLink({ artist: entry.artist }, "Playlist mit diesem Künstler"));
}

function _dcRender(id, entries, renderFn, emptyText) {
  if (!entries.length) ccState.empty(_dcEl(id), "Keine Empfehlungen", emptyText);
  else _dcEl(id).innerHTML = renderFn(entries);
}

async function _dcLoadSimilar(artist) {
  const el = _dcEl("dc-similar"), actions = _dcEl("dc-similar-actions"), request = ++_dcRequest;
  _dcEl("dc-similar-sub").textContent = artist ? `zu ${artist}` : "";
  actions.hidden = true;
  if (!artist) {
    ccState.empty(el, "Kein Künstler gewählt", "Oben rechts einen Künstler auswählen.");
    return;
  }
  ccState.loading(el);
  try {
    const data = await ccApi("GET", `/api/v1/music-intelligence/similar-artists?artist=${encodeURIComponent(artist)}`);
    if (request !== _dcRequest) return;
    _dcRender("dc-similar", data.similar, (list) => _dsGallery(list, (e) => e.reasons.join(" · ")),
      "Kein Künstler teilt genug Genres oder Tracks.");
    actions.innerHTML = `<div class="btn-list">${_dsPlaylistLink(artist, 1)}`
      + `<a class="btn btn-sm" href="${_escapeHtml(_dsUrl("artist-intelligence", { artist }))}">${ccIcon("trending-up", "me-1")}Artist Intelligence</a></div>`;
    actions.hidden = false;
    _stHydrateImages();
  } catch (err) {
    if (request === _dcRequest) _dsError(el, err, () => _dcLoadSimilar(artist));
  }
}

async function _dcLoad() {
  const status = _dcEl("dc-status"), select = _dcEl("dc-artist"), areas = ["dc-new", "dc-rediscover", "dc-long"];
  status.innerHTML = "";
  select.disabled = true;
  areas.forEach((id) => ccState.loading(_dcEl(id)));
  try {
    const data = await _dsDiscovery();
    if (!data.history_available) {
      status.innerHTML = `<div class="alert alert-info mb-3">${ccIcon("info", "me-2")}`
        + "Für deinen Account liegt kein Hörverlauf vor – geschmacksbasierte Empfehlungen fehlen.</div>";
    }
    _dcRender("dc-new", data.new_artists, _dcCards, "Keine Gast-Künstler mit ausreichend Belegen.");
    _dcRender("dc-rediscover", data.rediscover, (list) => _stMore(list.map(_dcTasteRow), 4),
      "Dafür braucht es Hörverlauf und passende, wenig gehörte Künstler.");
    _dcRender("dc-long", data.long_unplayed, (list) => _stMore(list.map(_dcLongRow), 6),
      "Alles, was du oft gehört hast, lief in den letzten 30 Tagen.");
    // Einstieg: der meistgehörte Künstler, sonst freie Wahl.
    const first = data.favorites.length ? data.favorites[0].name : "";
    select.innerHTML = _dsOptions(data.artists, first);
    select.disabled = false;
    _stHydrateImages();
    _dcLoadSimilar(first);
  } catch (err) {
    areas.forEach((id) => _dsError(_dcEl(id), err, _dcLoad));
  }
}

function showRecommendations() {
  if (_dcLoaded) return;
  _dcLoaded = true;
  _dcEl("dc-artist").addEventListener("change", (e) => _dcLoadSimilar(e.target.value));
  _dcLoadSimilar("");
  _dcLoad();
}
