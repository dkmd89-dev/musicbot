// control_center/static/pages/artist_intelligence.js
// Discover → Artist Intelligence (GET /api/v1/music-intelligence/artist-profile).
// Reine Lese- und Analyseansicht; Pflege bleibt in Library und Maintenance.

let _aiShown = null;  // Name des angezeigten Künstlers, "" = Einstieg
let _aiRequest = 0;   // verwirft überholte Antworten
let _aiReady = false;

function _aiEl(id) { return document.getElementById(id); }

function _aiKpi(icon, label, value, sub) {
  return `<div class="col-6 col-md-3"><div class="d-flex align-items-center gap-2">${_stIconBox(icon)}<div class="min-w-0">`
    + `<div class="h2 mb-0">${_escapeHtml(value)}</div><div class="text-secondary small">${_escapeHtml(label)}</div>`
    + (sub ? `<div class="text-secondary small">${_escapeHtml(sub)}</div>` : "") + "</div></div></div>";
}

// Lücken zwischen erstem und letztem Wert sichtbar lassen (Wert 0).
function _aiPoints(items, step, labelFn) {
  const counts = new Map(items.map((i) => [parseInt(i.name, 10), i.count]));
  const keys = [...counts.keys()].filter((k) => !Number.isNaN(k));
  const points = [];
  for (let k = Math.min(...keys); keys.length && k <= Math.max(...keys); k += step) {
    points.push({ label: labelFn(k), value: counts.get(k) || 0 });
  }
  return points;
}

function _aiChartBox(id, title, items, emptyText) {
  return `<div class="col-md-6 d-flex flex-column"><div class="subheader mb-2">${title}</div>`
    + (items.length ? `<div class="cc-st-chart" id="${id}"></div>` : `<p class="text-secondary mb-0">${emptyText}</p>`) + "</div>";
}

function _aiRender(el, p) {
  const counted = (i) => `${i.name} (${i.count})`;
  const base = p.own_tracks || p.appearances;
  const source = p.genre_source === "mapping"
    ? "Quelle: artist_genre.yaml (kanonisch)" : "Quelle: Genre-Tags der Tracks";
  const genres = p.genre_distribution.map((g) => ({ label: g.name, count: g.count, share: _stShare(g.count, base) }));
  const partners = p.collaborators.map((c) => ({
    label: c.name, count: c.count, image: _dsArtistImg(c.name), href: _dsUrl("artist-intelligence", { artist: c.name }),
  }));

  const hero = `<div class="card card-sm cc-dna-hero"><div class="card-body"><div class="row g-3 align-items-center">`
    + `<div class="col-12 col-sm-auto text-center">${_dsArtistTile(p.name, "avatar-2xl cc-ai-photo")}</div>`
    + `<div class="col-12 col-sm min-w-0"><h3 class="h1 mb-1 text-break">${_escapeHtml(p.name)}</h3>`
    + `<div>${ccTags(p.genres)}</div><div class="text-secondary small">${source}</div>`
    + (p.description ? `<p class="mt-2 mb-0">${_escapeHtml(p.description)}</p>` : "")
    + '<div class="row g-3 border-top mt-2">'
    + _aiKpi("music", "Eigene Tracks", _stNum(p.own_tracks), `${_stNum(p.appearances)} Auftritte gesamt`)
    + _aiKpi("disc", "Alben", _stNum(p.albums))
    + _aiKpi("player-play", "Plays", _stNum(p.plays))
    + _aiKpi("metronome", "BPM im Mittel", _stNum(p.median_bpm), "Median")
    + "</div></div></div></div></div>";

  const profile = '<div class="row g-4">'
    + `<div class="col-12"><div class="subheader mb-2">Genre-Verteilung</div>${_stRanked(genres, { noRank: true, limit: 5, empty: "Keine Genre-Tags." })}`
    + `<div class="text-secondary small">Track-Tags aus ${_stNum(base)} ${base === 1 ? "Track" : "Tracks"}; mehrere Genres je Track möglich.</div></div>`
    + _aiChartBox("ai-chart-bpm", "BPM-Verteilung", p.bpm_distribution, "Keine BPM-Angaben.")
    + _aiChartBox("ai-chart-years", "Veröffentlichungsjahre", p.years, "Keine Jahresangaben.") + "</div>";

  const discogs = p.discogs
    ? '<div class="border-top pt-3 mt-3"><div class="subheader mb-1">Discogs (externe Belege)</div>'
      + `<div>${ccTags([...p.discogs.genres, ...p.discogs.styles].map(counted))}</div>`
      + `<div class="text-secondary small">Aus ${_stNum(p.discogs.release_count)} Releases; ändert das Mapping nicht.</div></div>`
    : "";

  const similar = p.similar.length ? _dsGallery(p.similar, (e) => e.reasons.join(" · "))
    : '<p class="text-secondary mb-0">Kein Künstler teilt genug Genres oder Tracks.</p>';

  el.innerHTML = '<div class="row row-cards">'
    + `<div class="col-12">${hero}</div>`
    + `<div class="col-xl-7">${_stCard("chart", "Musikalisches Profil", profile, { sub: "deine Tracks" })}</div>`
    + `<div class="col-xl-5">${_stCard("users", "Gemeinsame Tracks", _stRanked(partners, { limit: 10, empty: "Keine gemeinsamen Tracks in deiner Library." }) + discogs, { sub: "Anzahl je Künstler" })}</div>`
    + `<div class="col-12">${_stCard("microphone", "Ähnliche Künstler", similar, { sub: "aus deiner Library, mit Begründung" })}</div>`
    + '</div><div class="btn-list mt-3">'
    + _dsPlaylistLink(p.name, p.own_tracks, "btn-primary")
    + `<a class="btn btn-sm" href="${_escapeHtml(_dsUrl("recommendations"))}">${ccIcon("shuffle", "me-1")}Discovery</a>`
    + (p.own_tracks ? `<a class="btn btn-sm" href="${apiUrl(`/library/${encodeURIComponent(p.name)}`)}">${ccIcon("books", "me-1")}In der Library öffnen</a>` : "")
    + "</div>";

  const chart = { type: "bars", unit: "Tracks", showValues: true };
  if (p.bpm_distribution.length) {
    _stChart("ai-chart-bpm", { ...chart, title: "Tracks je Tempobereich in BPM", labelWidth: 52,
      points: _aiPoints(p.bpm_distribution, 20, (k) => `${k}–${k + 19}`) });
  }
  if (p.years.length) {
    _stChart("ai-chart-years", { ...chart, title: "Tracks je Veröffentlichungsjahr", labelWidth: 36,
      points: _aiPoints(p.years, 1, String) });
  }
  _stHydrateImages();
}

async function _aiLoad(artist) {
  const el = _aiEl("ai-content"), request = ++_aiRequest;
  _aiShown = artist;
  _aiEl("ai-start").hidden = !!artist;
  _aiSelect();
  if (!artist) {
    el.innerHTML = "";
    return;
  }
  el.innerHTML = '<div class="card"><div class="card-body"></div></div>';
  const box = el.querySelector(".card-body");
  ccState.loading(box);
  try {
    const profile = await ccApi("GET", `/api/v1/music-intelligence/artist-profile?artist=${encodeURIComponent(artist)}`);
    if (request === _aiRequest) _aiRender(el, profile);
    _dxLog("viewed", [{ content_type: "artist", content_id: profile.name }]);
  } catch (err) {
    if (request !== _aiRequest) return;
    if (err.status === 404) ccState.empty(box, "Künstler nicht gefunden", `„${artist}“ kommt in deiner Navidrome-Library nicht vor.`);
    else _dsError(box, err, () => _aiLoad(artist));
  }
}

let _aiArtists = [];
function _aiSelect() {
  // Gäste ohne eigene Tracks fehlen in der Auswahl, lassen sich aber öffnen.
  const known = !_aiShown || _aiArtists.includes(_aiShown);
  _aiEl("ai-artist").innerHTML = _dsOptions(known ? _aiArtists : [_aiShown, ..._aiArtists], _aiShown);
}

// Einstieg ohne Auswahl: die meistgehörten Künstler.
async function _aiLoadStart() {
  const el = _aiEl("ai-start");
  ccState.loading(el);
  try {
    const data = await _dsDiscovery();
    _aiArtists = data.artists;
    _aiSelect();
    if (data.favorites.length) {
      el.innerHTML = '<div class="subheader mb-2">Deine meistgehörten Künstler</div>'
        + _dsGallery(data.favorites, (e) => `${_stNum(e.plays)} Plays · ${e.genres.slice(0, 2).join(" · ")}`);
      _stHydrateImages();
    } else {
      ccState.empty(el, "Noch kein Hörverlauf", "Oben rechts einen Künstler auswählen.");
    }
  } catch (err) {
    _dsError(el, err, _aiLoadStart);
  }
}

function showArtistIntelligence(params) {
  if (!_aiReady) {
    _aiReady = true;
    _aiEl("ai-artist").addEventListener("change", (e) =>
      _dsGo(_dsUrl("artist-intelligence", e.target.value ? { artist: e.target.value } : {})));
    _aiLoadStart();
  }
  const artist = params.get("artist") || "";
  if (artist !== _aiShown) _aiLoad(artist);
}
