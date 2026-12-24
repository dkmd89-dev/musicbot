// control_center/static/pages/statistics_recap.js
// Jahres-/Monatsrückblick (GET /api/v1/statistics/me/recap). Alle Zahlen
// kommen fertig aus der API; fehlende Daten werden sichtbar benannt.

const _RECAP_MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni",
  "Juli", "August", "September", "Oktober", "November", "Dezember"];

// request: nur die zuletzt angeforderte Antwort wird gezeichnet (schneller
// Filterwechsel). list: gewählter Reiter der Bestenliste bleibt erhalten.
const _recapState = { request: 0, list: "artists" };

const _RECAP_LISTS = [
  { key: "artists", title: "Artists", icon: "microphone", field: "top_artists" },
  { key: "tracks", title: "Tracks", icon: "music", field: "top_tracks" },
  { key: "albums", title: "Alben", icon: "disc", field: "top_albums" },
];

function _recapItems(items) {
  return (items || []).map((i) => ({ label: i.title ?? i.name, sub: i.artist, count: i.count }));
}

function _recapRank(items, emptyText, withRank) {
  return items.length ? _statsRankedList(items, (i) => i.count, "", withRank)
    : `<p class="text-secondary mb-0">${emptyText}</p>`;
}

function _recapCard(icon, title, body, width) {
  return `<div class="${width}"><div class="card h-100"><div class="card-header">`
    + `<h3 class="card-title">${ccIcon(icon, "me-2 text-teal")}${title}</h3></div>`
    + `<div class="card-body">${body}</div></div></div>`;
}

function _recapKpi(icon, color, label, value, sub) {
  return '<div class="col-6 col-lg-3"><div class="card card-sm h-100"><div class="card-body">'
    + '<div class="row align-items-center g-3">'
    + `<div class="col-auto d-none d-sm-block"><span class="avatar bg-${color}-lt">${ccIcon(icon)}</span></div>`
    + `<div class="col min-w-0"><div class="subheader">${label}</div><div class="h2 mb-0">${_escapeHtml(value)}</div>`
    + `<div class="text-secondary small">${_escapeHtml(sub)}</div></div></div></div></div></div>`;
}

function _recapChange(data) {
  const previous = data.previous_total_plays;
  if (previous === null) return "Vorperiode nicht aufgezeichnet";
  if (!previous) return `Vorperiode: ${previous}`;
  const pct = Math.round(((data.total_plays - previous) / previous) * 100);
  return `${pct > 0 ? "+" : ""}${pct} % zur Vorperiode (${previous})`;
}

function _recapKpis(data) {
  return '<div class="row row-cards mb-3">'
    + _recapKpi("headphones", "teal", "Plays", data.total_plays, _recapChange(data))
    + _recapKpi("clock", "purple", "Hörzeit", `${Math.round(data.listening_seconds / 3600)} h`, `${data.total_songs} Songs`)
    + _recapKpi("users", "blue", "Artists", data.total_artists, `${data.new_artist_count} neu`)
    + _recapKpi("disc", "orange", "Alben", data.total_albums, data.median_bpm ? `Median ${data.median_bpm} BPM` : "")
    + "</div>";
}

// Die Nummer 1 je Kategorie, im selben Stil wie die Highlights der Music DNA.
function _recapHighlights(data) {
  const best = [
    ["microphone", "Top Artist", data.top_artists[0]],
    ["music", "Top Track", data.top_tracks[0]],
    ["disc", "Top Album", data.top_albums[0]],
    ["tag", "Top Genre", data.top_genres[0]],
  ];
  return '<div class="row g-3 mb-3">' + best.map(([icon, label, item]) => _statsHighlight(icon, label,
    item ? _escapeHtml(item.title ?? item.name) : "–",
    item ? `${item.count} Plays${item.artist ? ` · ${_escapeHtml(item.artist)}` : ""}` : "keine Daten")).join("")
    + "</div>";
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
    + `<div class="cc-recap-scroll pe-2">${_recapRank(_recapItems(data[l.field]), "Keine Daten.")}</div></div>`).join("");
  return '<div class="col-lg-7"><div class="card h-100"><div class="card-header">'
    + `<ul class="nav nav-tabs card-header-tabs" role="tablist" aria-label="Bestenliste">${nav}</ul></div>`
    + `<div class="card-body"><div class="tab-content">${panes}</div></div></div></div>`;
}

function _recapMonths(months) {
  if (!months.length) return "";
  const names = (list) => list.map((x) => x.name).join(", ") || "–";
  const max = Math.max(1, ...months.map((m) => m.plays));
  return '<div class="card mb-3"><div class="card-header">'
    + `<h3 class="card-title">${ccIcon("chart", "me-2 text-teal")}Entwicklung je Monat</h3></div>`
    + '<div class="table-responsive"><table class="table card-table table-vcenter"><thead><tr>'
    + '<th>Monat</th><th class="w-25">Plays</th><th>Top-Artists</th>'
    + '<th class="d-none d-md-table-cell">Top-Genres</th><th class="d-none d-md-table-cell text-end">Neue Artists</th>'
    + '<th class="d-none d-md-table-cell text-end">BPM (Median)</th></tr></thead><tbody>'
    + months.map((m) => `<tr><td>${_escapeHtml(m.name)}</td>`
      + `<td><div class="fw-semibold mb-1">${m.plays}</div>${_statsBar((m.plays / max) * 100)}</td>`
      + `<td>${_escapeHtml(names(m.top_artists))}</td>`
      + `<td class="d-none d-md-table-cell">${_escapeHtml(names(m.top_genres))}</td>`
      + `<td class="d-none d-md-table-cell text-end">${m.new_artists}</td>`
      + `<td class="d-none d-md-table-cell text-end">${m.median_bpm ?? "–"}</td></tr>`).join("")
    + "</tbody></table></div></div>";
}

// Datenlücken werden benannt, stehen aber als Fußnote unter den Ergebnissen.
function _recapCoverage(data) {
  const notes = [`Aufzeichnung seit ${new Date(data.first_entry).toLocaleDateString("de-DE")}.`];
  if (data.missing_months.length) notes.push(`Ohne Daten: ${data.missing_months.join(", ")}.`);
  if (data.plays_with_genre < data.total_plays) {
    notes.push(`Genres liegen für ${data.plays_with_genre} von ${data.total_plays} Plays vor.`);
  }
  if (data.plays_with_bpm < data.total_plays) {
    notes.push(`BPM liegen für ${data.plays_with_bpm} von ${data.total_plays} Plays vor (Rest nicht mehr in der Library).`);
  }
  return `<div class="text-secondary small">${ccIcon("info", "icon-sm me-1")}${notes.map(_escapeHtml).join(" ")}</div>`;
}

function _recapRender(el, data) {
  if (!data.has_data || !data.total_plays) {
    ccState.empty(el, "Keine Wiedergaben", "Für diesen Zeitraum liegt kein Verlauf vor.");
    return;
  }
  // Schränkt die Aussage "neu" ein und steht deshalb sichtbar oben.
  const warning = data.new_artists_reliable ? ""
    : `<div class="alert alert-info">${ccIcon("info", "me-2")}`
      + "<div>„Neu“ ist eingeschränkt, weil davor weniger als 90 Tage aufgezeichnet sind.</div></div>";
  const genres = data.top_genres.map((g) => ({ label: g.name, count: g.count }));
  const tempos = data.bpm_distribution.map((b) => ({ label: `${b.name} BPM`, count: b.count }));
  el.innerHTML = warning
    + _recapKpis(data)
    + _recapHighlights(data)
    + '<div class="row row-cards mb-3">'
    + _recapLists(data)
    + _recapCard("tag", "Lieblingsgenres",
      `<div class="cc-recap-scroll pe-2">${_recapRank(genres, "Keine Genre-Daten.")}</div>`, "col-lg-5")
    + _recapCard("metronome", "BPM-Verteilung", _recapRank(tempos, "Keine BPM-Daten.", false), "col-lg-7")
    + _recapCard("flame", "Neu entdeckt", data.new_artists.length
      ? `<div class="cc-recap-scroll">${ccTags(data.new_artists)}</div>`
      : '<p class="text-secondary mb-0">Keine neuen Artists.</p>', "col-lg-5")
    + "</div>"
    + _recapMonths(data.months)
    + _recapCoverage(data);
  el.querySelectorAll("[data-list]").forEach((link) =>
    link.addEventListener("shown.bs.tab", () => { _recapState.list = link.dataset.list; }));
}

async function _recapLoad() {
  const el = document.getElementById("recap-content");
  const yearEl = document.getElementById("recap-year");
  const month = document.getElementById("recap-month").value;
  const query = new URLSearchParams();
  if (yearEl.value) query.set("year", yearEl.value);
  if (month) query.set("month", month);
  const request = ++_recapState.request;
  ccState.loading(el);
  try {
    const data = await ccApi("GET", `/api/v1/statistics/me/recap?${query}`);
    if (request !== _recapState.request) return;
    if (!yearEl.options.length && data.available_years.length) {
      yearEl.innerHTML = data.available_years.map((y) => `<option value="${y}">${y}</option>`).join("");
      yearEl.value = data.year;
    }
    _recapRender(el, data);
  } catch (err) {
    if (err.status === 401 || request !== _recapState.request) return;
    if (err.status === 403) { ccState.denied(el); return; }
    if (err.status === 404) { ccState.empty(el, "Kein Rückblick verfügbar", err.message); return; }
    // Ohne Status = Netzwerkfehler; 4xx ändert sich durch Wiederholen nicht.
    ccState.error(el, err.message, !err.status || err.status >= 500 ? _recapLoad : null);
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
