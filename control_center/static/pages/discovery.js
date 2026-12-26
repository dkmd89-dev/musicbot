// control_center/static/pages/discovery.js
// Discover → Empfehlungen (GET /api/v1/music-intelligence/discovery und
// /similar-artists). Begründungen und Reihenfolge kommen fertig vom Server,
// Menü, Detailpanel und Status aus discovery_state.js.

const _DC_ROWS_VISIBLE = 4;
const _DC_TRACKS_VISIBLE = 5;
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

function _dcArtistLink(name, cls) {
  return `<a class="text-reset ${cls || ""}" href="${_escapeHtml(_dsUrl("artist-intelligence", { artist: name }))}">${_escapeHtml(name)}</a>`;
}

// "3 Genres · 126 BPM · 40 Plays": nur Werte, die es gibt.
function _dcFacts(entry) {
  const genres = (entry.genres || []).length;
  return [
    genres ? `${genres} ${genres === 1 ? "Genre" : "Genres"}` : "",
    entry.bpm ? `${entry.bpm} BPM` : "",
    entry.plays ? `${_stNum(entry.plays)} ${entry.plays === 1 ? "Play" : "Plays"}` : "",
  ].filter(Boolean).join(" · ");
}

function _dcRegisterArtist(area, entry) {
  return _dxRegister(area, {
    type: "artist", id: entry.name, name: entry.name, artist: entry.name, reasons: entry.reasons, genres: entry.genres,
    genreSource: _DC_GENRE_SOURCES[entry.genre_source], bpm: entry.bpm, plays: entry.plays,
    ownTracks: entry.own_tracks, appearances: entry.appearances, samples: entry.sample_tracks,
    // Gäste ohne eigene Tracks: Playlist aus den Tracks, auf denen sie mitwirken.
    playlist: entry.own_tracks ? { params: { similar_to: entry.name }, label: "Ähnliche Playlist" }
      : { params: { artist: entry.name }, label: "Playlist mit diesen Tracks" },
  });
}

function _dcRegisterTrack(area, track) {
  return _dxRegister(area, {
    type: "track", id: track.id, name: track.title, artist: track.artist, reasons: track.reasons,
    genres: track.genres, bpm: track.bpm, plays: track.plays, year: track.year,
    playlist: { params: { artist: track.artist }, label: "Playlist mit diesem Künstler" },
  });
}

// Eine Empfehlung als Zeile: Bild, Name, höchstens zwei Zeilen Text, Angaben,
// eine Hauptaktion und das Menü. Alles Weitere steht im Detailpanel.
function _dcRow(ref, image, title, text, facts) {
  return `<div class="d-flex align-items-center gap-2 cc-dc-row" data-dx-item="${_escapeHtml(ref)}">${image}<div class="flex-fill min-w-0">`
    + `<div class="d-flex align-items-center gap-2"><span class="fw-semibold text-truncate">${title}</span>${_dxBadge(ref)}</div>`
    + `<div class="text-secondary small cc-dc-clamp">${text}</div>`
    + (facts ? `<div class="text-secondary small text-truncate">${facts}</div>` : "")
    + `</div>${_dxPrimaryLink(ref)}${_dxMenu(ref)}</div>`;
}

function _dcArtistRow(area, entry, reasons) {
  return _dcRow(_dcRegisterArtist(area, entry), _stArtistImg(entry.name, "avatar-md"), _dcArtistLink(entry.name),
    _escapeHtml(reasons.join(" · ")), _dcFacts(entry));
}

function _dcNewRow(entry) { return _dcArtistRow("new", entry, entry.reasons.slice(0, 1)); }
function _dcSimilarRow(entry) { return _dcArtistRow("similar", entry, entry.reasons); }
// Letzter Grund: wie viel noch ungehört ist, erster: zu wem es passt.
function _dcTasteRow(entry) { return _dcArtistRow("taste", entry, [...new Set([entry.reasons.at(-1), entry.reasons[0]])]); }

function _dcDate(iso) {
  const [y, m, d] = String(iso).split("-");
  return `${Number(d)}.${Number(m)}.${y}`;
}

function _dcLongRow(entry) {
  const track = entry.kind === "track", id = track ? entry.cover_id : entry.name;
  const ref = _dxRegister("long", {
    type: entry.kind, id, name: entry.name, artist: entry.artist, bpm: entry.bpm, plays: entry.plays, lastPlayed: entry.last_played,
    reasons: [`${_stNum(entry.plays)}-mal gehört, zuletzt am ${_dcDate(entry.last_played)}`],
    playlist: { params: { artist: entry.artist }, label: "Playlist mit diesem Künstler" },
  });
  return _dcRow(ref, track ? _stCoverImg(entry.cover_id, "music", "avatar-md") : _stArtistImg(entry.name, "avatar-md"),
    track ? _escapeHtml(entry.name) : _dcArtistLink(entry.name), track ? _dcArtistLink(entry.artist) : "Künstler",
    `${entry.bpm ? `${entry.bpm} BPM · ` : ""}${_stNum(entry.plays)} Plays · zuletzt ${_dxAgo(entry.last_played)}`);
}

// Track mit Cover, die Gründe stehen zum Aufklappen darunter.
function _dcTrack(track, showPlays) {
  const ref = _dcRegisterTrack("tracks", track), title = _escapeHtml(track.title);
  const plays = track.plays ? `${_stNum(track.plays)}-mal gehört` : "Noch nie gehört";
  return `<div class="cc-dc-track" data-dx-item="${_escapeHtml(ref)}">`
    + `<a class="cc-dc-cover" href="${_escapeHtml(_dxPrimary("track", track.id).href)}" title="Anhören" aria-label="Anhören: ${title}">`
    + `${_stCoverImg(track.id, "music", "avatar-2xl")}<span class="cc-dc-play">${ccIcon("player-play")}</span></a>`
    + '<div class="d-flex align-items-start mt-2"><div class="flex-fill min-w-0">'
    + `<div class="fw-semibold text-truncate" title="${title}">${title}</div>`
    + `<div class="text-secondary small text-truncate">${_dcArtistLink(track.artist)}</div></div>${_dxMenu(ref)}</div>`
    + (showPlays ? `<div class="text-secondary small">${plays}</div>` : "") + _dxBadge(ref)
    + `<details class="small"><summary>Warum? (${track.reasons.length})</summary><ul class="list-unstyled text-secondary mb-0">`
    + `${track.reasons.map((r) => `<li class="mb-1">${_escapeHtml(r)}</li>`).join("")}</ul></details></div>`;
}

function _dcTracks(tracks, showPlays) {
  const row = (list) => `<div class="cc-dc-gallery cc-dc-tracks">${list.map((t) => _dcTrack(t, showPlays)).join("")}</div>`;
  const rest = tracks.slice(_DC_TRACKS_VISIBLE);
  if (!rest.length) return row(tracks);
  const label = `Alle ${tracks.length} anzeigen`;
  return row(tracks.slice(0, _DC_TRACKS_VISIBLE)) + `<div><div class="mt-3" hidden>${row(rest)}</div>`
    + `<button type="button" class="btn btn-sm btn-ghost-secondary mt-2" data-st-more="${label}" aria-expanded="false">${label}</button></div>`;
}

// Banner: der Tagesvorschlag aus "Für dich". Ohne Vorschlag kein Banner.
function _dcHero(track) {
  const el = _dcEl("dc-hero");
  el.hidden = !track;
  if (!track) {
    el.innerHTML = "";
    return;
  }
  const ref = _dcRegisterTrack("hero", track);
  el.innerHTML = `<div class="card cc-dc-hero" data-dx-item="${_escapeHtml(ref)}">${_stCoverImg(track.id, "music", "avatar-2xl")}`
    + '<div class="cc-dc-hero-text"><div class="subheader text-teal">Dein Vorschlag für heute</div>'
    + `<h3 class="h1 mb-1 cc-dc-clamp">${_escapeHtml(track.title)}</h3><div class="mb-2">${_dcArtistLink(track.artist)} ${_dxBadge(ref)}</div>`
    + `<p class="text-secondary cc-dc-clamp mb-3">${_escapeHtml(track.reasons[0] || "")}</p>`
    + `<div class="d-flex align-items-center gap-2"><a class="btn btn-primary" href="${_escapeHtml(_dxPrimary("track", track.id).href)}">`
    + `${ccIcon("player-play", "me-1")}Jetzt entdecken</a>`
    + `<button type="button" class="btn" data-dx-open data-dx-ref="${_escapeHtml(ref)}">Warum?</button>${_dxMenu(ref)}</div></div></div>`;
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
    _dcRender("dc-similar", data.similar, (list) => _stMore(list.map(_dcSimilarRow), _DC_ROWS_VISIBLE),
      "Kein Künstler teilt genug Genres oder Tracks.");
    actions.innerHTML = `<div class="btn-list">${_dsPlaylistLink(artist, 1)}`
      + `<a class="btn btn-sm" href="${_escapeHtml(_dsUrl("artist-intelligence", { artist }))}">${ccIcon("trending-up", "me-1")}Artist Intelligence</a></div>`;
    actions.hidden = false;
    _stHydrateImages();
    _dxLogShown();
  } catch (err) {
    if (request === _dcRequest) _dsError(el, err, () => _dcLoadSimilar(artist));
  }
}

function _dcPeriodNote(period) {
  if (!period.start) return "";
  return `Grundlage: ${_stNum(period.plays)} Plays vom ${_dcDate(period.start)} bis ${_dcDate(period.end)}`;
}

// `quiet`: neu laden, ohne die Seite zwischendurch zu leeren.
async function _dcLoad(quiet) {
  const status = _dcEl("dc-status"), select = _dcEl("dc-artist"), days = _dcDays;
  const areas = ["dc-for-you", "dc-unheard", "dc-new", "dc-rediscover", "dc-long"];
  const opened = quiet ? areas.filter((id) => _dcEl(id).querySelector('[data-st-more][aria-expanded="true"]')) : [];
  if (!quiet) {
    status.innerHTML = "";
    _dcEl("dc-period-note").textContent = "";
    _dcEl("dc-unheard-sub").textContent = "";
    _dcEl("dc-hero").hidden = true;
    areas.forEach((id) => ccState.loading(_dcEl(id)));
  }
  _dcEl("dc-long-sub").textContent = `Früher oft gehört, seit ${days} Tagen nicht`;
  if (!_dcArtistsReady) select.disabled = true;
  try {
    const data = await _dsDiscovery(days);
    if (days !== _dcDays) return; // inzwischen ein anderer Zeitraum
    _dxStates = { ...(data.states || {}) };
    _dcEl("dc-period-note").textContent = _dcPeriodNote(data.period);
    _dcHero(data.daily);
    const needsHistory = data.period.start ? "" : "Dafür braucht es deinen Hörverlauf.";
    // Der Titel aus dem Banner steht nicht gleich darunter noch einmal.
    _dcRender("dc-for-you", data.for_you.filter((t) => !data.daily || t.id !== data.daily.id), (list) => _dcTracks(list, true),
      needsHistory || `Zu deinen Plays der letzten ${days} Tage passt kein weiterer Titel.`);
    _dcRender("dc-unheard", data.unheard, (list) => _dcTracks(list, false),
      needsHistory || "Zu deinem Geschmack passt kein weiterer ungehörter Titel.");
    if (data.unheard.length) {
      _dcEl("dc-unheard-sub").textContent = `Passend ausgewählt aus ${_stNum(data.unheard_total)} nie abgespielten Titeln`;
    }
    status.innerHTML = data.state_available === false ? _DX_DAMAGED : "";
    if (!data.history_available) {
      status.innerHTML += `<div class="alert alert-info mb-3">${ccIcon("info", "me-2")}`
        + "Für deinen Account liegt kein Hörverlauf vor – geschmacksbasierte Empfehlungen fehlen.</div>";
    }
    _dcRender("dc-new", data.new_artists, (list) => _stMore(list.map(_dcNewRow), _DC_ROWS_VISIBLE), "Keine Gast-Künstler mit ausreichend Belegen.");
    _dcRender("dc-rediscover", data.rediscover, (list) => _stMore(list.map(_dcTasteRow), _DC_ROWS_VISIBLE),
      "Dafür braucht es Hörverlauf und passende, wenig gehörte Künstler.");
    _dcRender("dc-long", data.long_unplayed, (list) => _stMore(list.map(_dcLongRow), _DC_ROWS_VISIBLE),
      `Alles, was du oft gehört hast, lief in den letzten ${days} Tagen.`);
    opened.forEach((id) => { const more = _dcEl(id).querySelector("[data-st-more]"); if (more) more.click(); });
    _dxLogShown();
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
    if (days !== _dcDays) return;
    // Beim stillen Nachladen bleibt stehen, was schon da ist.
    if (quiet) ccToast("error", "Nicht aktualisiert", err.message);
    else areas.forEach((id) => _dsError(_dcEl(id), err, () => _dcLoad()));
  }
}

// Nach einer Statusänderung sind gespeicherte Antworten überholt. `reload`:
// Die Auswahl selbst hat sich geändert, also Listen auffüllen.
function _dcStateChanged(reload) {
  Object.keys(_dsDiscoveryRequests).forEach((days) => { delete _dsDiscoveryRequests[days]; });
  if (!reload || !_dcDays) return null;
  return Promise.all([_dcLoad(true), _dcLoadSimilar(_dcEl("dc-artist").value)]);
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
