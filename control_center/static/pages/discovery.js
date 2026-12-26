// control_center/static/pages/discovery.js
// Discover → Empfehlungen (GET /api/v1/music-intelligence/discovery und
// /similar-artists). Begründungen und Reihenfolge kommen fertig vom Server.

const _DC_NEW_VISIBLE = 3;
const _DC_TRACKS_VISIBLE = 6;
const _DC_PERIODS = [7, 30, 90];
const _DC_GENRE_SOURCES = {
  mapping: "Genres laut Artist-Mapping",
  tracks: "Genres laut Track-Tags",
  shared_tracks: "Genres der gemeinsamen Tracks",
};

let _dcDays = 0; // geladener Zeitraum, 0 = noch nichts
let _dcRequest = 0; // verwirft überholte Antworten der Künstlerauswahl
let _dcArtistsReady = false; // der Zeitraum ändert die Künstlerauswahl nicht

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

// Track mit Cover, die Gründe stehen zum Aufklappen darunter.
function _dcTrack(track, showPlays) {
  const plays = track.plays ? `${_stNum(track.plays)}-mal gehört` : "Noch nie gehört";
  return `<div class="cc-dc-track">${_stCoverImg(track.id, "music", "avatar-2xl")}`
    + `<div class="fw-semibold text-truncate mt-2" title="${_escapeHtml(track.title)}">${_escapeHtml(track.title)}</div>`
    + `<div class="text-secondary small text-truncate">${_dcArtistLink(track.artist)}</div>`
    + (showPlays ? `<div class="text-secondary small">${plays}</div>` : "")
    + `<details class="small"><summary>Warum? (${track.reasons.length})</summary><ul class="list-unstyled text-secondary mb-0">`
    + `${track.reasons.map((r) => `<li class="mb-1">${_escapeHtml(r)}</li>`).join("")}</ul></details></div>`;
}

function _dcTracks(tracks, showPlays) {
  const row = (list, attrs) => `<div class="cc-dc-gallery cc-dc-tracks${attrs}">${list.map((t) => _dcTrack(t, showPlays)).join("")}</div>`;
  const rest = tracks.slice(_DC_TRACKS_VISIBLE);
  if (!rest.length) return row(tracks, "");
  const label = `Alle ${tracks.length} anzeigen`;
  return row(tracks.slice(0, _DC_TRACKS_VISIBLE), "") + `<div><div class="mt-3" hidden>${row(rest, "")}</div>`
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

function _dcPeriodNote(period) {
  if (!period.start) return "";
  return `Grundlage: ${_stNum(period.plays)} Plays vom ${_dcDate(period.start)} bis ${_dcDate(period.end)}`;
}

async function _dcLoad() {
  const status = _dcEl("dc-status"), select = _dcEl("dc-artist"), days = _dcDays;
  const areas = ["dc-for-you", "dc-unheard", "dc-new", "dc-rediscover", "dc-long"];
  status.innerHTML = "";
  _dcEl("dc-period-note").textContent = "";
  _dcEl("dc-unheard-sub").textContent = "";
  _dcEl("dc-long-sub").textContent = `Früher oft gehört, seit ${days} Tagen nicht`;
  if (!_dcArtistsReady) select.disabled = true;
  areas.forEach((id) => ccState.loading(_dcEl(id)));
  try {
    const data = await _dsDiscovery(days);
    if (days !== _dcDays) return; // inzwischen ein anderer Zeitraum
    _dcEl("dc-period-note").textContent = _dcPeriodNote(data.period);
    const needsHistory = data.period.start ? "" : "Dafür braucht es deinen Hörverlauf.";
    _dcRender("dc-for-you", data.for_you, (list) => _dcTracks(list, true),
      needsHistory || `Zu deinen Plays der letzten ${days} Tage passt kein weiterer Titel.`);
    _dcRender("dc-unheard", data.unheard, (list) => _dcTracks(list, false),
      needsHistory || "Zu deinem Geschmack passt kein weiterer ungehörter Titel.");
    if (data.unheard.length) {
      _dcEl("dc-unheard-sub").textContent = `Passend ausgewählt aus ${_stNum(data.unheard_total)} nie abgespielten Titeln`;
    }
    if (!data.history_available) {
      status.innerHTML = `<div class="alert alert-info mb-3">${ccIcon("info", "me-2")}`
        + "Für deinen Account liegt kein Hörverlauf vor – geschmacksbasierte Empfehlungen fehlen.</div>";
    }
    _dcRender("dc-new", data.new_artists, _dcCards, "Keine Gast-Künstler mit ausreichend Belegen.");
    _dcRender("dc-rediscover", data.rediscover, (list) => _stMore(list.map(_dcTasteRow), 4),
      "Dafür braucht es Hörverlauf und passende, wenig gehörte Künstler.");
    _dcRender("dc-long", data.long_unplayed, (list) => _stMore(list.map(_dcLongRow), 6),
      `Alles, was du oft gehört hast, lief in den letzten ${days} Tagen.`);
    if (_dcArtistsReady) {
      _stHydrateImages();
      return;
    }
    _dcArtistsReady = true;
    // Einstieg: der meistgehörte Künstler, sonst freie Wahl.
    const first = data.favorites.length ? data.favorites[0].name : "";
    select.innerHTML = _dsOptions(data.artists, first);
    select.disabled = false;
    _stHydrateImages();
    _dcLoadSimilar(first);
  } catch (err) {
    if (days === _dcDays) areas.forEach((id) => _dsError(_dcEl(id), err, _dcLoad));
  }
}

// Der Zeitraum steht als &days= in der Adresse, die Schalter sind Links.
function showRecommendations(params) {
  const wanted = Number(params.get("days"));
  const days = _DC_PERIODS.includes(wanted) ? wanted : 30;
  if (days === _dcDays) return;
  const first = !_dcDays;
  _dcDays = days;
  _DC_PERIODS.forEach((n) => {
    const link = _dcEl(`dc-days-${n}`);
    link.classList.toggle("active", n === days);
    if (n === days) link.setAttribute("aria-current", "true");
    else link.removeAttribute("aria-current");
  });
  if (first) {
    _dcEl("dc-artist").addEventListener("change", (e) => _dcLoadSimilar(e.target.value));
    _dcLoadSimilar("");
  }
  _dcLoad();
}
