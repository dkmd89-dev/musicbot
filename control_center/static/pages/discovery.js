// control_center/static/pages/discovery.js
// Discover → Empfehlungen (GET /api/v1/music-intelligence/discovery und
// /similar-artists). Begründungen und Reihenfolge kommen fertig vom Server,
// Menü, Detailpanel und Status aus discovery_state.js.

const _DC_ROWS_VISIBLE = 4;
const _DC_TRACKS_VISIBLE = 5;
const _DC_ARTISTS_VISIBLE = 6;
const _DC_CHOSEN_MAX = 5;
const _DC_GROUP_PER_ARTIST = 4; // damit kein Künstler die gemeinsame Playlist füllt
const _DC_PERIODS = [7, 30, 90];
// Ansichten von Entdecken (&view=, ohne Angabe die Startseite) und was jede zeigt.
const _DC_VIEWS = {
  start: ["search", "hero", "tiles", "for-you"],
  "fuer-dich": ["for-you"],
  ungehoert: ["ungehoert"],
  neu: ["neu"],
  kuenstler: ["kuenstler"],
  stoebern: ["stoebern"],
};
const _DC_PARTS = [...new Set(Object.values(_DC_VIEWS).flat())];
const _DC_GENRE_SOURCES = {
  mapping: "Genres laut Artist-Mapping",
  tracks: "Genres laut Track-Tags",
  shared_tracks: "Genres der gemeinsamen Tracks",
};

let _dcDays = 0; // geladener Zeitraum, 0 = noch nichts
let _dcRequest = 0; // verwirft überholte Antworten der Künstlerauswahl
let _dcArtistsReady = false; // der Zeitraum ändert die Künstlerauswahl nicht
let _dcChosen = []; // Künstler, zu denen ähnliche gesucht werden
let _dcPreset = false; // vorgegeben statt gewählt: die erste eigene Wahl ersetzt ihn
let _dcView = ""; // gezeigte Ansicht, leer = noch keine
let _dcReleases = false; // "Neue Musik" lädt erst beim ersten Öffnen ...
let _dcMoods = null; // ... die Stimmungen ebenso

function _dcEl(id) { return document.getElementById(id); }

function _dcArtistLink(name, cls) {
  return `<a class="text-reset ${cls || ""}" href="${_escapeHtml(_dsUrl("artist-intelligence", { artist: name }))}">${_escapeHtml(name)}</a>`;
}

function _dcCount(n, one, many) { return `${_stNum(n)} ${n === 1 ? one : many}`; }

// "126 BPM · 40 Plays": nur Werte, die es gibt.
function _dcFacts(entry) {
  return [entry.bpm ? `${entry.bpm} BPM` : "", entry.plays ? _dcCount(entry.plays, "Play", "Plays") : ""].filter(Boolean).join(" · ");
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
    album: track.album, duration: track.duration, starred: track.starred,
    playlist: { params: { artist: track.artist }, label: "Playlist mit diesem Künstler" },
  });
}

// Bild mit Hauptaktion und Status: Künstler öffnen, Titel abspielen. Der Status liegt auf dem Bild, damit er keine Textzeile kostet.
function _dcMedia(ref, image, cls) {
  const item = _dxItems.get(ref), primary = _dxPrimary(item.type, item.id);
  if (item.type === "track") {
    return `<div class="cc-dc-media ${cls || ""}">${_dpButton(ref, "cc-dc-cover", image + _dpIcon("cc-dc-play"))}${_dxBadge(ref)}</div>`;
  }
  return `<div class="cc-dc-media ${cls || ""}"><a class="cc-dc-cover" href="${_escapeHtml(primary.href)}" title="${primary.label}"`
    + ` aria-label="${primary.label}: ${_escapeHtml(item.name)}">${image}<span class="cc-dc-play">${ccIcon(primary.icon)}</span></a>${_dxBadge(ref)}</div>`;
}

// Künstler: rundes Bild, Name und eine Angabe. Gründe, Genres und Titel stehen im Detailpanel.
function _dcArtistCard(area, entry, text, title) {
  const ref = _dcRegisterArtist(area, entry);
  return `<div class="cc-dc-artist" data-dx-item="${_escapeHtml(ref)}">${_dcMedia(ref, _dsArtistImg(entry.name, "avatar-2xl"), "cc-dc-round")}`
    + `<div class="fw-semibold text-truncate" title="${_escapeHtml(entry.name)}">${_dcArtistLink(entry.name)}</div>`
    + `<div class="text-secondary small"${title ? ` title="${title}"` : ""}>${text}</div>${_dxMenu(ref)}</div>`;
}

function _dcNewCard(entry) {
  return _dcArtistCard("new", entry, [_dcCount(entry.appearances, "Track", "Tracks"),
    entry.plays ? _dcCount(entry.plays, "Play", "Plays") : ""].filter(Boolean).join(" · "));
}

function _dcSimilarCard(entry) {
  if (entry.matched_artists) return _dcArtistCard("similar", entry, `passt zu ${entry.matched_artists} von ${_dcChosen.length}`);
  return _dcArtistCard("similar", entry, entry.shared_genres
    ? _dcCount(entry.shared_genres, "gemeinsames Genre", "gemeinsame Genres") : _dcFacts(entry));
}

// "Ungehört" = eigener Titel in der Library ohne einen einzigen Play, unabhängig
// vom gewählten Zeitraum. Mehr ungehörte als vorhandene Titel kann es nicht
// geben; eine solche Angabe wäre falsch und wird nicht gezeigt.
function _dcTasteCard(entry) {
  const unheard = entry.unheard_tracks, valid = Number.isInteger(unheard) && unheard > 0 && unheard <= entry.own_tracks;
  if (!valid) return _dcArtistCard("taste", entry, _dcFacts(entry));
  return _dcArtistCard("taste", entry, _dcCount(unheard, "ungehörter Track", "ungehörte Tracks"),
    `${unheard} von ${entry.own_tracks} Tracks noch nicht gehört`);
}

function _dcDate(iso) {
  const [y, m, d] = String(iso).split("-");
  return `${Number(d)}.${Number(m)}.${y}`;
}

function _dcLongRow(entry) {
  const ref = _dxRegister("long", {
    type: "artist", id: entry.name, name: entry.name, artist: entry.artist, plays: entry.plays, lastPlayed: entry.last_played,
    reasons: [`${_stNum(entry.plays)}-mal gehört, zuletzt am ${_dcDate(entry.last_played)}`],
    playlist: { params: { artist: entry.artist }, label: "Playlist mit diesem Künstler" },
  });
  return `<div class="d-flex align-items-center gap-2 cc-dc-row" data-dx-item="${_escapeHtml(ref)}">${_dsArtistImg(entry.name, "avatar-md")}`
    + `<div class="flex-fill min-w-0"><div class="d-flex align-items-center gap-2"><span class="fw-semibold text-truncate">`
    + `${_dcArtistLink(entry.name)}</span>${_dxBadge(ref)}</div>`
    + `<div class="text-secondary small text-truncate">${_dcCount(entry.plays, "Play", "Plays")} · zuletzt ${_dxAgo(entry.last_played)}</div></div>`
    + `${_dxPrimaryLink(ref)}${_dxMenu(ref)}</div>`;
}

// Der kurze Grund im Banner. Auf den Karten stünde er in jeder Kachel; dort
// führt das Menü zu allen Gründen. Ohne Zahl vom Server steht hier nichts.
function _dcReason(track) {
  return track.matching_genres
    ? `<span class="text-secondary" title="Gemeinsam mit dem, was du gerade hörst">· ${_dcCount(track.matching_genres, "gemeinsames Genre", "gemeinsame Genres")}</span>` : "";
}

// Track: Cover mit Play und Menü, Titel, Künstler. Alle Gründe stehen im Detailpanel.
function _dcTrack(track) {
  const ref = _dcRegisterTrack("tracks", track), title = _escapeHtml(track.title);
  return `<div class="cc-dc-track" data-dx-item="${_escapeHtml(ref)}">${_dcMedia(ref, _stCoverImg(track.id, "music", "avatar-2xl"))}`
    + `<div class="fw-semibold text-truncate mt-2" title="${title}">${title}</div>`
    + `<div class="text-secondary small text-truncate">${_dcArtistLink(track.artist)}</div>${_dxMenu(ref)}</div>`;
}

// Eine Reihe Karten, der Rest hinter "Alle … anzeigen".
function _dcShelf(cards, visible, cls) {
  const row = (list) => `<div class="cc-dc-gallery ${cls}">${list.join("")}</div>`;
  if (cards.length <= visible) return row(cards);
  const label = `Alle ${cards.length} anzeigen`;
  return row(cards.slice(0, visible)) + `<div><div class="mt-3" hidden>${row(cards.slice(visible))}</div>`
    + `<button type="button" class="btn btn-sm btn-ghost-secondary mt-2" data-st-more="${label}" aria-expanded="false">${label}</button></div>`;
}

// Die eigene Ansicht zeigt alle Titel, die Startseite nur die erste Reihe. Die
// übrigen stehen auch dort im Dokument, damit die Warteschlange vollständig ist.
function _dcExpand() {
  [["dc-for-you", "fuer-dich"], ["dc-unheard", "ungehoert"]].forEach(([id, view]) => {
    const more = _dcEl(id).querySelector("[data-st-more]");
    if (more && more.previousElementSibling) more.previousElementSibling.hidden = _dcView !== view;
  });
}

// Ohne Genres und ohne AudioMuse bliebe "Stöbern" leer und unerklärt.
async function _dcBrowseNote() {
  const moods = _dcMoods;
  if (!moods) return;
  const shown = await moods;
  _dcEl("dc-browse-empty").hidden = shown || !_dcEl("dc-card-genres").hidden;
}

// Adressen der Kacheln und Schalter: Ansicht und Zeitraum bleiben erhalten.
function _dcHref(view) {
  const params = {};
  if (view !== "start") params.view = view;
  if (_dcDays !== 30) params.days = _dcDays;
  return _dsUrl("recommendations", params);
}

function _dcShowView(view) {
  const changed = view !== _dcView, entered = changed && !!_dcView;
  _dcView = view;
  _DC_PARTS.forEach((part) => { _dcEl(`dc-view-${part}`).hidden = !_DC_VIEWS[view].includes(part); });
  const start = view === "start";
  _dcEl("dc-view-for-you").classList.toggle("cc-dc-full", view === "fuer-dich");
  _dcEl("dc-view-ungehoert").classList.toggle("cc-dc-full", view === "ungehoert");
  _dcEl("dc-back").hidden = start;
  _dcEl("dc-period").hidden = start || view === "neu";
  _dcEl("dc-all").hidden = !start;
  _dcEl("dc-back").href = _dcHref("start");
  _dcEl("dc-all").href = _dcHref("fuer-dich");
  Object.keys(_DC_VIEWS).filter((name) => _dcEl(`dc-tile-${name}`)).forEach((name) => { _dcEl(`dc-tile-${name}`).href = _dcHref(name); });
  _DC_PERIODS.forEach((n) => {
    _dcEl(`dc-days-${n}`).href = _dsUrl("recommendations", { ...(start ? {} : { view }), days: n });
  });
  if (view === "neu" && !_dcReleases) {
    _dcReleases = true;
    _drInit();
  }
  if (view === "stoebern") {
    _dcMoods = _dcMoods || _dmInit();
    _dcBrowseNote();
  }
  _dcExpand();
  if (changed) _dxLogShown();
  // Der angeklickte Einstieg ist ausgeblendet, der Fokus bliebe sonst ohne Ziel.
  if (entered && !start) _dcEl("dc-back").focus({ preventScroll: true });
}

function _dcTracks(tracks) { return _dcShelf(tracks.map(_dcTrack), _DC_TRACKS_VISIBLE, "cc-dc-tracks"); }
function _dcArtists(entries, cardFn) { return _dcShelf(entries.map(cardFn), _DC_ARTISTS_VISIBLE, "cc-dc-people"); }

// Platzhalter in Bannergröße, damit die Seite beim Laden nicht springt.
function _dcHeroLoading() {
  _dcEl("dc-hero").hidden = false;
  _dcEl("dc-hero").innerHTML = '<div class="cc-dc-hero placeholder-glow" aria-hidden="true"><div class="cc-dc-hero-text">'
    + '<div class="placeholder col-4 mb-3"></div><div class="placeholder placeholder-lg col-9 mb-2"></div><div class="placeholder col-5"></div></div></div>';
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
  el.innerHTML = `<div class="cc-dc-hero" data-dx-item="${_escapeHtml(ref)}">${_stCoverImg(track.id, "music", "avatar-2xl")}`
    + '<div class="cc-dc-hero-text"><div class="subheader">Dein Vorschlag für heute</div>'
    + `<h3 class="h1 mb-1 cc-dc-clamp">${_escapeHtml(track.title)}</h3>`
    + `<div class="d-flex flex-wrap align-items-center gap-2 mb-3">${_dcArtistLink(track.artist)}${_dcReason(track)}${_dxBadge(ref)}</div>`
    + `<div class="d-flex align-items-center gap-2">${_dpButton(ref, "btn btn-primary btn-pill", `${_dpIcon("me-1")}<span data-dp-label>Abspielen</span>`)}`
    + `<button type="button" class="btn btn-ghost-secondary btn-pill" data-dx-open data-dx-ref="${_escapeHtml(ref)}">Warum?</button>${_dxMenu(ref)}</div></div></div>`;
}

function _dcRender(id, entries, renderFn, emptyText) {
  if (!entries.length) ccState.empty(_dcEl(id), "Keine Empfehlungen", emptyText);
  else _dcEl(id).innerHTML = renderFn(entries);
}

function _dcRenderChosen() {
  _dcEl("dc-chosen").innerHTML = _dcChosen.map((name) => `<button type="button" class="btn btn-sm btn-pill" data-dc-remove="${_escapeHtml(name)}"`
    + ` title="Entfernen" aria-label="${_escapeHtml(name)} entfernen"><span class="text-truncate">${_escapeHtml(name)}</span>${ccIcon("x", "ms-1 me-0")}</button>`).join("");
  const select = _dcEl("dc-artist"), full = _dcChosen.length >= _DC_CHOSEN_MAX;
  select.value = "";
  select.disabled = !_dcArtistsReady || full;
  select.title = full ? `Höchstens ${_DC_CHOSEN_MAX} Künstler` : "";
}

function _dcChoose(names, preset) {
  _dcChosen = [...new Set(names)].slice(0, _DC_CHOSEN_MAX);
  _dcPreset = !!preset;
  _dcRenderChosen();
  return _dcLoadSimilar();
}

function _dcAddArtist(name) {
  return name ? _dcChoose([...(_dcPreset ? [] : _dcChosen), name]) : null;
}

function _dcOnSimilarClick(event) {
  const target = event.target.closest && event.target.closest("[data-dc-remove], [data-dc-similar]");
  if (!target) return;
  if (target.dataset.dcRemove) {
    _dcChoose(_dcChosen.filter((name) => name !== target.dataset.dcRemove));
    _dcEl("dc-artist").focus({ preventScroll: true });
    return;
  }
  const card = _dcEl("dc-card-similar");
  if (_dcView !== "kuenstler") _dsGo(_dcHref("kuenstler"));
  _dcChoose([target.dataset.dcSimilar]);
  card.tabIndex = -1;
  card.focus({ preventScroll: true });
  card.scrollIntoView();
}

// Die gewählten Künstler und ihre gemeinsamen Treffer; im Builder einzeln abwählbar.
function _dcGroupPlaylist(names, similar) {
  const params = { artist: [...names, ...similar.map((e) => e.name)], per_artist: _DC_GROUP_PER_ARTIST, name: names.join(", ") };
  return `<a class="btn btn-sm" href="${_escapeHtml(_dsUrl("smart-playlists", params))}">${ccIcon("playlist", "me-1")}Playlist mit diesen ${params.artist.length} Künstlern</a>`;
}

// Genres, die im Zeitraum prägend waren und noch Ungehörtes haben.
function _dcGenres(genres) {
  _dcEl("dc-card-genres").hidden = !genres.length;
  _dcEl("dc-genres").innerHTML = genres.map((g) =>
    `<a class="cc-sp-preset" href="${_escapeHtml(_dsUrl("smart-playlists", { genre: g.name, max_plays: 0, name: `${g.name}: noch nicht gehört` }))}">`
    + `<span class="cc-sp-art">${ccIcon("tag")}</span><span class="fw-semibold">${_escapeHtml(g.name)}</span>`
    + `<span class="text-secondary small">${_dcCount(g.count, "ungehörter Titel", "ungehörte Titel")}</span></a>`).join("");
}

async function _dcLoadSimilar() {
  const names = _dcChosen, artist = names[0];
  const el = _dcEl("dc-similar"), actions = _dcEl("dc-similar-actions"), request = ++_dcRequest;
  actions.hidden = true;
  if (!artist) {
    ccState.empty(el, "Kein Künstler gewählt", "Oben einen Künstler auswählen.");
    return;
  }
  ccState.loading(el);
  try {
    const query = names.map((name) => `artist=${encodeURIComponent(name)}`).join("&");
    const data = await ccApi("GET", `/api/v1/music-intelligence/similar-artists?${query}`);
    if (request !== _dcRequest) return;
    _dcRender("dc-similar", data.similar, (list) => _dcArtists(list, _dcSimilarCard),
      names.length > 1 ? "Kein Künstler passt zu mindestens zwei der gewählten." : "Kein Künstler teilt genug Genres oder Tracks.");
    actions.innerHTML = names.length > 1 ? _dcGroupPlaylist(names, data.similar) : `<div class="btn-list">${_dsPlaylistLink(artist, 1)}`
      + `<a class="btn btn-sm" href="${_escapeHtml(_dsUrl("artist-intelligence", { artist }))}">${ccIcon("trending-up", "me-1")}Artist Intelligence</a></div>`;
    actions.hidden = false;
    _stHydrateImages();
    _dxLogShown();
  } catch (err) {
    if (request === _dcRequest) _dsError(el, err, () => _dcLoadSimilar());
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
  // Die Titelreihen öffnet die Ansicht selbst, siehe _dcExpand.
  const opened = quiet ? areas.slice(2).filter((id) => _dcEl(id).querySelector('[data-st-more][aria-expanded="true"]')) : [];
  if (!quiet) {
    status.innerHTML = "";
    _dcEl("dc-period-note").textContent = "";
    _dcEl("dc-unheard-sub").textContent = "";
    _dcHeroLoading();
    areas.forEach((id) => ccState.loading(_dcEl(id)));
  }
  _dcEl("dc-long-sub").textContent = `Früher oft gehört, seit ${days} Tagen nicht`;
  if (!_dcArtistsReady) select.disabled = true;
  try {
    const data = await _dsDiscovery(days);
    if (days !== _dcDays) return; // inzwischen ein anderer Zeitraum
    _dxStates = { ...(data.states || {}) };
    // "Neue Musik" lädt unabhängig und kann schon ohne Status dastehen.
    _dxRefresh(Object.keys(_dxStates).filter((key) => key.startsWith("release:")));
    _dcEl("dc-period-note").textContent = _dcPeriodNote(data.period);
    _dcHero(data.daily);
    const needsHistory = data.period.start ? "" : "Dafür braucht es deinen Hörverlauf.";
    // Der Titel aus dem Banner steht nicht gleich darunter noch einmal.
    _dcRender("dc-for-you", data.for_you.filter((t) => !data.daily || t.id !== data.daily.id), _dcTracks,
      needsHistory || `Zu deinen Plays der letzten ${days} Tage passt kein weiterer Titel.`);
    _dcRender("dc-unheard", data.unheard, _dcTracks,
      needsHistory || "Zu deinem Geschmack passt kein weiterer ungehörter Titel.");
    if (data.unheard.length) {
      _dcEl("dc-unheard-sub").textContent = `Passend ausgewählt aus ${_stNum(data.unheard_total)} nie abgespielten Titeln`;
    }
    _dcGenres(data.genres || []);
    _dcBrowseNote();
    status.innerHTML = data.state_available === false ? _DX_DAMAGED : "";
    if (!data.history_available) {
      status.innerHTML += `<div class="alert alert-info mb-3">${ccIcon("info", "me-2")}`
        + "Für deinen Account liegt kein Hörverlauf vor – geschmacksbasierte Empfehlungen fehlen.</div>";
    }
    _dcRender("dc-new", data.new_artists, (list) => _dcArtists(list, _dcNewCard), "Keine Gast-Künstler mit ausreichend Belegen.");
    _dcRender("dc-rediscover", data.rediscover, (list) => _dcArtists(list, _dcTasteCard),
      "Dafür braucht es Hörverlauf und passende, wenig gehörte Künstler.");
    // Hier geht es um Künstler; vergessene Einzeltitel liefert der Server mit, sie bleiben außen vor.
    _dcRender("dc-long", data.long_unplayed.filter((e) => e.kind === "artist"), (list) => _stMore(list.map(_dcLongRow), _DC_ROWS_VISIBLE),
      `Jeder Künstler, den du oft gehört hast, lief in den letzten ${days} Tagen.`);
    _dpSync();
    opened.forEach((id) => { const more = _dcEl(id).querySelector("[data-st-more]"); if (more) more.click(); });
    _dcExpand();
    _dxLogShown();
    if (_dcArtistsReady) {
      _stHydrateImages();
      return;
    }
    _dcArtistsReady = true;
    // Einstieg: der meistgehörte Künstler, sonst freie Wahl.
    const first = data.favorites.length ? data.favorites[0].name : "";
    select.innerHTML = _dsOptions(data.artists, "").replace("Künstler wählen", "Künstler hinzufügen");
    _stHydrateImages();
    _dcChoose(first ? [first] : [], true);
  } catch (err) {
    if (days !== _dcDays) return;
    // Beim stillen Nachladen bleibt stehen, was schon da ist.
    if (quiet) ccToast("error", "Nicht aktualisiert", err.message);
    else {
      _dcHero(null);
      _dcGenres([]);
      areas.forEach((id) => _dsError(_dcEl(id), err, () => _dcLoad()));
    }
  }
}

// Nach einer Statusänderung sind gespeicherte Antworten überholt. `reload`:
// Die Auswahl selbst hat sich geändert, also Listen auffüllen.
function _dcStateChanged(reload) {
  Object.keys(_dsDiscoveryRequests).forEach((days) => { delete _dsDiscoveryRequests[days]; });
  if (reload) _dpForget();
  if (!reload || !_dcDays) return null;
  return Promise.all([_dcLoad(true), _dcLoadSimilar(), _dcReleases ? _drLoad(true) : null, _dmLoad(true)]);
}

// --- Erklärungen und Ansichten ------------------------------------------------------

// Text aus dem Knopf selbst: Vorlesegeräte lesen ihn immer, alle anderen beim
// Überfahren, Antippen oder Ansteuern mit der Tastatur.
function _dcInitInfo() {
  if (!window.tabler) return;
  document.querySelectorAll("[data-dc-info]").forEach((btn) => {
    const text = btn.querySelector(".visually-hidden");
    new window.tabler.Tooltip(btn, { title: () => text.textContent, trigger: "hover focus" });
  });
}

// Ansicht und Zeitraum stehen in der Adresse (&view=, &days=).
function showRecommendations(params) {
  const wanted = Number(params.get("days"));
  const days = _DC_PERIODS.includes(wanted) ? wanted : 30;
  const view = Object.hasOwn(_DC_VIEWS, params.get("view")) ? params.get("view") : "start";
  const first = !_dcDays, reload = days !== _dcDays;
  _dcDays = days;
  if (first) {
    _dcEl("dc-artist").addEventListener("change", (e) => _dcAddArtist(e.target.value));
    document.addEventListener("click", _dcOnSimilarClick);
    _dcLoadSimilar();
    _dcInitInfo();
  }
  _dcShowView(view);
  if (!reload) return;
  _DC_PERIODS.forEach((n) => {
    const link = _dcEl(`dc-days-${n}`);
    link.classList.toggle("active", n === days);
    if (n === days) link.setAttribute("aria-current", "true");
    else link.removeAttribute("aria-current");
  });
  _dcLoad();
}
