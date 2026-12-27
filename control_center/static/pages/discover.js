// control_center/static/pages/discover.js
// Rahmen von /discover: Reiter, Adresse und gemeinsame Bausteine der
// Bereiche (discovery.js mit discovery_state.js , discover_player.js, discover_selection.js und discover_releases.js, smart_playlists.js, artist_intelligence.js). Reiter
// und Künstler stehen in der Adresse, damit Zurück, Vorwärts, Neu laden und
// kopierte Links funktionieren. Wird zuletzt geladen.

const _DS_TABS = {
  "recommendations": (params) => showRecommendations(params),
  "smart-playlists": (params) => showSmartPlaylists(params),
  "collection": (params) => showCollection(params),
  "artist-intelligence": (params) => showArtistIntelligence(params),
};

// Zuletzt geöffnete Adresse je Reiter: Zurück zum Reiter = zurück zur Auswahl.
const _dsLast = {};

function _dsUrl(tab, params) {
  const pairs = Object.entries(params || {}).flatMap(([key, value]) => [value].flat().map((v) => [key, v]));
  return apiUrl(`/discover?${new URLSearchParams([["tab", tab], ...pairs])}`);
}

function _dsRoute() {
  const params = new URLSearchParams(window.location.search);
  const tab = Object.hasOwn(_DS_TABS, params.get("tab")) ? params.get("tab") : "recommendations";
  _dsLast[tab] = window.location.pathname + window.location.search;
  document.querySelectorAll("[data-discover-tab]").forEach((link) => {
    const active = link.dataset.discoverTab === tab;
    link.classList.toggle("active", active);
    if (active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  Object.keys(_DS_TABS).forEach((name) => {
    document.getElementById(`discover-${name}`).hidden = name !== tab;
  });
  _DS_TABS[tab](params);
}

function _dsGo(url) {
  if (url !== window.location.pathname + window.location.search) window.history.pushState(null, "", url);
  window.scrollTo(0, 0);
  _dsRoute();
}

// Links innerhalb von Discover wechseln ohne Neuladen. Neuer Tab, neues
// Fenster und Sprungmarken (#…) bleiben Sache des Browsers.
function _dsOnClick(event) {
  const link = event.target.closest && event.target.closest("a[href]");
  if (!link || event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  const url = new URL(link.href, window.location.href);
  if (url.pathname !== window.location.pathname || url.origin !== window.location.origin || url.hash) return;
  event.preventDefault();
  // Aus einem anderen Bereich zurück = zurück zur Auswahl; der Reiter des offenen Bereichs führt an dessen Anfang.
  const tab = link.dataset.discoverTab;
  const current = new URLSearchParams(window.location.search).get("tab") || "recommendations";
  _dsGo((tab && tab !== current && _dsLast[tab]) || url.pathname + url.search);
}

// --- gemeinsame Bausteine -------------------------------------------------------

// Empfehlungen und Artist Intelligence brauchen dieselbe Antwort: ein Abruf je
// Zeitraum. Ohne `days` genügt die zuletzt geladene, die Künstler sind gleich.
const _dsDiscoveryRequests = {};
let _dsDiscoveryDays = 30;
function _dsDiscovery(days) {
  const key = days || _dsDiscoveryDays;
  _dsDiscoveryDays = key;
  if (!_dsDiscoveryRequests[key]) {
    _dsDiscoveryRequests[key] = ccApi("GET", `/api/v1/music-intelligence/discovery?days=${key}`);
    _dsDiscoveryRequests[key].catch(() => { delete _dsDiscoveryRequests[key]; });
  }
  return _dsDiscoveryRequests[key];
}

function _dsError(el, err, retryFn) {
  if (err.status === 401) return; // ccApi zeigt bereits die Login-Ansicht
  if (err.status === 403) {
    ccState.denied(el);
    return;
  }
  el.innerHTML = '<div class="card"><div class="card-status-start bg-danger"></div><div class="card-body"></div></div>';
  // Ohne Status = Netzwerkfehler; 4xx ändert sich durch Wiederholen nicht.
  const retry = !err.status || err.status >= 500 ? retryFn : null;
  ccState.error(el.querySelector(".card-body"), `Nicht erreichbar – ${err.message}`, retry);
}

// Künstlerbild mit Anfangsbuchstaben als Ersatz: "stReal" lässt Navidromes
// Standardbild weg, dann bleibt der Buchstabe stehen.
function _dsArtistImg(name, sizeClass, shape) {
  const letter = (String(name).match(/[\p{L}\p{N}]/u) || ["?"])[0].toUpperCase();
  return `<span class="avatar ${shape || "rounded-circle"} cc-st-img cc-ds-initial ${sizeClass || "avatar-sm"}" aria-hidden="true"`
    + ` data-st-real="1" data-st-artist="${_escapeHtml(_stArtistKey(name))}">${_escapeHtml(letter)}</span>`;
}

// Als abgerundetes Quadrat (Kopfkarten).
function _dsArtistTile(name, sizeClass) { return _dsArtistImg(name, sizeClass, "rounded"); }

function _dsOptions(names, selected) {
  return '<option value="">Künstler wählen</option>' + names
    .map((n) => `<option value="${_escapeHtml(n)}"${n === selected ? " selected" : ""}>${_escapeHtml(n)}</option>`).join("");
}

// Gäste ohne eigene Tracks: Playlist aus den Tracks, auf denen sie mitwirken.
function _dsPlaylistLink(name, ownTracks, cls) {
  const [params, label] = ownTracks
    ? [{ similar_to: name }, "Ähnliche Playlist"] : [{ artist: name }, "Playlist mit diesen Tracks"];
  return `<a class="btn btn-sm ${cls || ""}" href="${_escapeHtml(_dsUrl("smart-playlists", params))}">${ccIcon("playlist", "me-1")}${label}</a>`;
}

// Künstler-Galerie: Bild, Name und worauf der Vorschlag beruht (noteFn).
function _dsGallery(entries, noteFn) {
  return `<div class="cc-dc-gallery${entries.length % 5 ? "" : " cc-dc-fives"}">${entries.map((e) =>
    `<a class="cc-dc-person" href="${_escapeHtml(_dsUrl("artist-intelligence", { artist: e.name }))}">`
    + _dsArtistImg(e.name, "avatar-xl")
    + `<span class="fw-semibold text-truncate mw-100">${_escapeHtml(e.name)}</span>`
    + `<span class="text-secondary small">${_escapeHtml(noteFn(e))}</span></a>`).join("")}</div>`;
}

async function initPage() {
  const who = await checkAuth();
  if (!who) return;
  document.addEventListener("click", _dsOnClick);
  _dxInit();
  _dpInit();
  _dqInit();
  document.addEventListener("click", _dlOnClick);
  window.addEventListener("popstate", _dsRoute);
  _dsRoute();
  _stLoadArtistCovers();
}

initPage();
