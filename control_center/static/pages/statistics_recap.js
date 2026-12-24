// control_center/static/pages/statistics_recap.js
// Reiter "Rückblick" (GET /api/v1/statistics/me/recap): Laden, Filter und
// Sub-Tab "Zusammenfassung". "Musikprofil" und "Entwicklung" zeichnet
// statistics_recap_details.js aus derselben Antwort.

const _RECAP_MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni",
  "Juli", "August", "September", "Oktober", "November", "Dezember"];

// request: nur die zuletzt angeforderte Antwort wird gezeichnet (schneller
// Filterwechsel). list: gewählter Reiter der Bestenliste bleibt erhalten.
const _recapState = { request: 0, list: "artists", cache: new Map() };

const _RECAP_LISTS = [
  { key: "artists", title: "Artists", icon: "microphone", field: "top_artists" },
  { key: "tracks", title: "Tracks", icon: "music", field: "top_tracks" },
  { key: "albums", title: "Alben", icon: "disc", field: "top_albums" },
];

// Eine Abfrage je Zeitraum; die Sub-Tabs teilen sich das Ergebnis.
async function _recapFetch(year, month) {
  const query = new URLSearchParams();
  if (year) query.set("year", year);
  if (month) query.set("month", month);
  const key = query.toString();
  if (_recapState.cache.has(key)) return _recapState.cache.get(key);
  const data = await ccApi("GET", `/api/v1/statistics/me/recap?${key}`);
  _recapState.cache.set(key, data);
  return data;
}

function _recapImage(item, size) {
  return item.title === undefined ? _stArtistImg(item.name, size)
    : _stCoverImg(item.cover_id, "disc", size);
}

function _recapItems(items) {
  return (items || []).map((i) => ({
    label: i.title ?? i.name, sub: i.artist, count: i.count, image: _recapImage(i),
  }));
}

function _recapGenreItems(data) {
  return data.top_genres.map((g) => ({
    label: g.name, count: g.count, share: _stShare(g.count, data.plays_with_genre),
  }));
}

// Veränderung nur, wenn die Vorperiode vollständig aufgezeichnet ist.
function _recapChange(data, field, fallback) {
  const before = data.previous?.[field];
  if (!before) return fallback;
  const pct = ((data[field] - before) / before) * 100;
  return `${pct > 0 ? "+" : ""}${_stPct(Math.round(pct))} zu ${data.month ? "Vormonat" : "Vorjahr"}`;
}

function _recapKpis(data) {
  const durationNote = _stDurationNote(data.plays_with_duration, data.total_plays);
  // Vergleich nur, wenn die Hörzeit beider Zeiträume vollständig ist.
  const comparable = !durationNote && data.previous?.plays_with_duration === data.previous?.total_plays;
  const hours = data.plays_with_duration ? `${_stNum(Math.round(data.listening_seconds / 3600))} h` : "–";
  const hoursNote = !data.plays_with_duration ? "nicht aufgezeichnet" : durationNote
    || `rund ${_stNum(data.listening_seconds / 86400)} Tage`;
  return '<div class="row row-cards mb-3">'
    + _stKpi("player-play", "Plays", _stNum(data.total_plays), _recapChange(data, "total_plays",
      `${_stPct(_stShare(data.total_plays - data.total_songs, data.total_plays))} Wiederholungen`))
    + _stKpi("clock", "Hörzeit", hours,
      comparable ? _recapChange(data, "listening_seconds", hoursNote) : hoursNote)
    + _stKpi("users", "Artists", _stNum(data.total_artists), _recapChange(data, "total_artists", `in ${_stNum(data.total_songs)} Songs`))
    + _stKpi("disc", "Alben", _stNum(data.total_albums), _recapChange(data, "total_albums",
      data.total_albums ? `Ø ${_stNum(Math.round(data.total_plays / data.total_albums))} Plays je Album` : ""))
    + "</div>";
}

// Die Nummer 1 je Kategorie.
function _recapHighlights(data) {
  const best = [
    ["Top Artist", data.top_artists[0], (i) => _recapImage(i, "avatar-xl")],
    ["Top Track", data.top_tracks[0], (i) => _recapImage(i, "avatar-xl")],
    ["Top Album", data.top_albums[0], (i) => _recapImage(i, "avatar-xl")],
    ["Top Genre", data.top_genres[0], () => `<span class="avatar avatar-xl bg-teal-lt">${ccIcon("tag", "icon-lg")}</span>`],
  ];
  return '<div class="row row-cards mb-3">' + best.map(([label, item, image]) =>
    '<div class="col-6 col-xl-3"><div class="card card-sm h-100"><div class="card-body">'
    + `<div class="subheader mb-2">${ccIcon("trophy", "icon-sm me-1 text-teal")}${label}</div>`
    + (item ? `<div class="d-flex flex-column flex-sm-row align-items-sm-center gap-2">${image(item)}<div class="min-w-0 mw-100">`
      + `<div class="h3 mb-0 text-truncate">${_escapeHtml(item.title ?? item.name)}</div>`
      + (item.artist ? `<div class="text-secondary small text-truncate">${_escapeHtml(item.artist)}</div>` : "")
      + `<div class="small">${_stNum(item.count)} Plays</div></div></div>`
      : '<div class="text-secondary">Keine Daten.</div>')
    + "</div></div></div>").join("") + "</div>";
}

function _recapLists(data) {
  const nav = _RECAP_LISTS.map((l) => {
    const active = l.key === _recapState.list;
    return '<li class="nav-item" role="presentation">'
      + `<a href="#recap-list-${l.key}" class="nav-link${active ? " active" : ""}" data-bs-toggle="tab" role="tab"`
      + ` data-list="${l.key}" aria-selected="${active}">${ccIcon(l.icon, "me-1")}${l.title}</a></li>`;
  }).join("");
  const panes = _RECAP_LISTS.map((l) =>
    `<div class="tab-pane${l.key === _recapState.list ? " active show" : ""}" id="recap-list-${l.key}" role="tabpanel">`
    + `${_stRanked(_recapItems(data[l.field]), { cols: true })}</div>`).join("");
  return '<div class="card card-sm h-100"><div class="card-header">'
    + `<ul class="nav nav-tabs card-header-tabs" role="tablist" aria-label="Bestenliste">${nav}</ul></div>`
    + `<div class="card-body"><div class="tab-content">${panes}</div></div></div>`;
}

// Datenlücken werden benannt, stehen aber als Fußnote unter den Ergebnissen.
function _recapCoverage(data) {
  const notes = [`Aufzeichnung seit ${new Date(data.first_entry).toLocaleDateString("de-DE")}.`];
  if (data.missing_months.length) notes.push(`Ohne Daten: ${data.missing_months.join(", ")}.`);
  const noDuration = data.months.filter(_stNoDuration).map((m) => m.name);
  if (data.plays_with_duration < data.total_plays) {
    notes.push(`Hörzeit liegt für ${_stNum(data.plays_with_duration)} von ${_stNum(data.total_plays)} Plays vor`
      + `${noDuration.length ? `, gar nicht für ${noDuration.join(", ")}` : ""}.`);
  }
  if (data.plays_with_genre < data.total_plays) {
    notes.push(`Genres liegen für ${_stNum(data.plays_with_genre)} von ${_stNum(data.total_plays)} Plays vor.`);
  }
  if (data.plays_with_bpm < data.total_plays) {
    notes.push(`BPM liegen für ${_stNum(data.plays_with_bpm)} von ${_stNum(data.total_plays)} Plays vor (Rest nicht mehr in der Library).`);
  }
  return `<div class="text-secondary small">${ccIcon("info", "icon-sm me-1")}${notes.map(_escapeHtml).join(" ")}</div>`;
}

function _recapRenderSummary(data) {
  const el = document.getElementById("recap-summary");
  el.innerHTML = _recapKpis(data) + _recapHighlights(data)
    + `<div class="row row-cards"><div class="col-xl-8">${_recapLists(data)}</div>`
    + `<div class="col-xl-4">${_stCard("tag", "Lieblingsgenres", _stRanked(_recapGenreItems(data), { empty: "Keine Genre-Daten." }),
      { sub: "von Plays mit Genre" })}</div></div>`;
  el.querySelectorAll("[data-list]").forEach((link) =>
    link.addEventListener("shown.bs.tab", () => { _recapState.list = link.dataset.list; }));
}

// Entweder der Zustand (Laden/Leer/Fehler) oder die Inhalte sind sichtbar.
function _recapShowState(render) {
  const state = document.getElementById("recap-state");
  document.getElementById("recap-panes").hidden = !!render;
  state.hidden = !render;
  if (render) render(state);
}

async function _recapLoad() {
  const yearEl = document.getElementById("recap-year");
  const month = document.getElementById("recap-month").value;
  const request = ++_recapState.request;
  _recapShowState((el) => ccState.loading(el));
  try {
    const data = await _recapFetch(yearEl.value, month);
    // "Entwicklung" zeigt immer das ganze Jahr, auch wenn ein Monat gewählt ist.
    const yearData = month && data.has_data ? await _recapFetch(String(data.year), "") : data;
    if (request !== _recapState.request) return;
    if (!yearEl.options.length && data.available_years.length) {
      yearEl.innerHTML = data.available_years.map((y) => `<option value="${y}">${y}</option>`).join("");
      yearEl.value = data.year;
    }
    if (!data.has_data || !data.total_plays) {
      _recapShowState((el) => ccState.empty(el, "Keine Wiedergaben", "Für diesen Zeitraum liegt kein Verlauf vor."));
      return;
    }
    _recapShowState(null);
    _recapRenderSummary(data);
    _recapRenderProfile(data);
    if (month) _recapTrends.month = Number(month); // "Top des Monats" folgt dem Filter
    _recapRenderTrends(yearData);
    document.getElementById("recap-coverage").innerHTML = _recapCoverage(data);
    _stHydrateImages();
  } catch (err) {
    if (err.status === 401 || request !== _recapState.request) return;
    _recapShowState((el) => {
      if (err.status === 403) ccState.denied(el);
      else if (err.status === 404) ccState.empty(el, "Kein Rückblick verfügbar", err.message);
      // Ohne Status = Netzwerkfehler; 4xx ändert sich durch Wiederholen nicht.
      else ccState.error(el, err.message, !err.status || err.status >= 500 ? _recapLoad : null);
    });
  }
}

function initRecap() {
  const monthEl = document.getElementById("recap-month");
  monthEl.insertAdjacentHTML("beforeend",
    _RECAP_MONTHS.map((name, i) => `<option value="${i + 1}">${name}</option>`).join(""));
  monthEl.addEventListener("change", _recapLoad);
  document.getElementById("recap-year").addEventListener("change", _recapLoad);
  // Erst beim ersten Öffnen des Reiters laden - der Rückblick ist eine große Abfrage.
  document.getElementById("stats-tab-recap-link").addEventListener("shown.bs.tab", _recapLoad, { once: true });
}

initRecap();
