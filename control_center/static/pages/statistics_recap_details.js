// control_center/static/pages/statistics_recap_details.js
// Sub-Tabs "Musikprofil" und "Entwicklung" des Rückblicks. Geladen wird in
// statistics_recap.js, hier wird nur gezeichnet.

// --- Musikprofil ------------------------------------------------------------

function _recapPerson(name) {
  return `<div class="text-center min-w-0" data-person="${_escapeHtml(name.toLowerCase())}">${_stArtistImg(name, "avatar-lg")}`
    + `<div class="small mt-1 text-break">${_escapeHtml(name)}</div></div>`;
}

const _RECAP_PEOPLE = 12; // sichtbare neue Artists, bevor aufgeklappt wird

function _recapDiscovered(data) {
  const names = data.new_artists;
  if (!names.length) return '<p class="text-secondary mb-0">Keine neuen Artists in diesem Zeitraum.</p>';
  const shown = names.length < data.new_artist_count
    ? `Die ${names.length} meistgehörten von ${_stNum(data.new_artist_count)} neuen Artists.`
    : `${_stNum(data.new_artist_count)} neue Artists.`;
  return (data.new_artists_reliable ? "" : `<div class="alert alert-info">${ccIcon("info", "me-2")}`
      + "<div>„Neu“ ist eingeschränkt, weil davor weniger als 90 Tage aufgezeichnet sind.</div></div>")
    + (names.length > _RECAP_PEOPLE ? '<div class="input-icon mb-3"><span class="input-icon-addon">'
      + `${ccIcon("search")}</span><input type="search" class="form-control" id="recap-people-search"`
      + ' placeholder="Artist suchen …" aria-label="Neue Artists durchsuchen"></div>' : "")
    + `<div class="cc-st-people" id="recap-people">${names.map(_recapPerson).join("")}</div>`
    + '<p class="text-secondary mb-0" id="recap-people-none" hidden>Kein Treffer.</p>'
    + '<div class="d-flex flex-wrap align-items-center gap-2 mt-3">'
    + `<span class="text-secondary small me-auto">${shown}</span>`
    + (names.length > _RECAP_PEOPLE
      ? '<button type="button" class="btn btn-sm btn-ghost-secondary" id="recap-people-more"></button>' : "") + "</div>";
}

// Suche durchsucht immer alle Namen; ohne Suche gilt "alle"/"weniger".
function _recapWirePeople() {
  const search = document.getElementById("recap-people-search");
  const more = document.getElementById("recap-people-more");
  if (!search || !more) return;
  const people = [...document.querySelectorAll("#recap-people [data-person]")];
  let all = false;
  const apply = () => {
    const query = search.value.trim().toLowerCase();
    let hits = 0;
    people.forEach((el, i) => {
      el.hidden = query ? !el.dataset.person.includes(query) : !all && i >= _RECAP_PEOPLE;
      if (!el.hidden) hits += 1;
    });
    document.getElementById("recap-people-none").hidden = hits > 0;
    more.hidden = !!query;
    more.textContent = all ? "Weniger anzeigen" : `Alle ${people.length} anzeigen`;
    more.setAttribute("aria-expanded", String(all));
  };
  search.addEventListener("input", apply);
  more.addEventListener("click", () => { all = !all; apply(); });
  apply();
}

function _recapRenderProfile(data) {
  const best = data.top_artists[0];
  const times = data.time_of_day || {};
  const dna = _stDnaBody({
    genres: _recapGenreItems(data).slice(0, _ST_TOP),
    artist: best?.name, artistShare: best ? _stShare(best.count, data.total_plays) : null,
    times, timesTotal: data.total_plays,
    repeat: _stShare(data.total_plays - data.total_songs, data.total_plays),
    songs: data.total_songs, plays: data.total_plays,
  });
  const rotation = _stRanked(data.top_artists.slice(0, 10).map((a) => ({
    label: a.name, count: a.count, share: _stShare(a.count, data.total_plays), image: _stArtistImg(a.name),
  })), { shareOnly: true });
  const clock = _stRanked(_ST_TIMES.map(([key, label, icon, hours]) => ({
    label, sub: hours, count: times[key] || 0, share: _stShare(times[key] || 0, data.total_plays), image: _stIconBox(icon),
  })), { noRank: true });
  const tempos = _stRanked(data.bpm_distribution.map((b) => ({
    label: `${b.name} BPM`, count: b.count, share: _stShare(b.count, data.plays_with_bpm),
  })), { noRank: true, limit: 20, empty: "Keine BPM-Daten." });

  document.getElementById("recap-profile").innerHTML = '<div class="row row-cards">'
    + `<div class="col-12">${_stCard("dna", "Music DNA", dna, { cls: "cc-dna-hero", sub: "Dein Hörprofil im gewählten Zeitraum" })}</div>`
    + `<div class="col-lg-6">${_stCard("clock", "Tageszeit", clock, { sub: "Wann du am liebsten Musik hörst" })}</div>`
    + `<div class="col-lg-6">${_stCard("flame", "Heavy Rotation", rotation, { sub: "Anteil an allen Plays" })}</div>`
    + `<div class="col-lg-6">${_stCard("metronome", "BPM-Verteilung", tempos,
      { sub: data.median_bpm ? `Plays je Tempo-Bereich, Median ${data.median_bpm} BPM` : "Plays je Tempo-Bereich" })}</div>`
    + `<div class="col-lg-6">${_stCard("sparkles", "Neu entdeckt", _recapDiscovered(data))}</div></div>`;
  _recapWirePeople();
}

// --- Entwicklung --------------------------------------------------------------

const _RECAP_METRICS = {
  plays: { label: "Plays", unit: "Plays", value: (m) => m.plays },
  hours: { label: "Hörzeit", unit: "h", value: (m) => _stHours(m.listening_seconds) },
  artists: { label: "Neue Artists", unit: "neue Artists", value: (m) => m.new_artists },
};
const _recapTrends = { metric: "plays", month: 0 };

// Immer zwölf Monate; ohne Aufzeichnung oder in der Zukunft bleibt eine Lücke.
function _recapMonthPoints(data, value) {
  const byMonth = new Map(data.months.map((m) => [m.month, m]));
  return _RECAP_MONTHS.map((name, i) => ({
    label: name.slice(0, 3), tip: name, value: byMonth.has(i + 1) ? value(byMonth.get(i + 1)) ?? null : null,
  }));
}

function _recapDrawTrend(data) {
  const metric = _RECAP_METRICS[_recapTrends.metric];
  _stChart("recap-chart-months", {
    type: "area", title: `${metric.label} je Monat ${data.year}`, unit: metric.unit,
    points: _recapMonthPoints(data, metric.value),
  });
  document.querySelectorAll("[data-trend]").forEach((btn) => {
    const on = btn.dataset.trend === _recapTrends.metric;
    btn.classList.toggle("btn-primary", on);
    btn.setAttribute("aria-pressed", String(on));
  });
}

function _recapMonthTable(months) {
  const names = (list) => list.map((x) => x.name).join(", ") || "–";
  return '<div class="table-responsive"><table class="table card-table table-vcenter"><thead><tr>'
    + '<th>Monat</th><th class="text-end">Plays</th><th class="text-end">Hörzeit</th><th>Top-Artists</th>'
    + '<th class="d-none d-md-table-cell">Top-Genres</th><th class="d-none d-md-table-cell text-end">Neue Artists</th>'
    + '<th class="d-none d-md-table-cell text-end">BPM (Median)</th></tr></thead><tbody>'
    + months.map((m) => `<tr><td>${_escapeHtml(m.name)}</td><td class="text-end">${_stNum(m.plays)}</td>`
      + `<td class="text-end">${_stNum(_stHours(m.listening_seconds))} h</td><td>${_escapeHtml(names(m.top_artists))}</td>`
      + `<td class="d-none d-md-table-cell">${_escapeHtml(names(m.top_genres))}</td>`
      + `<td class="d-none d-md-table-cell text-end">${_stNum(m.new_artists)}</td>`
      + `<td class="d-none d-md-table-cell text-end">${m.median_bpm ?? "–"}</td></tr>`).join("")
    + "</tbody></table></div>";
}

function _recapYearComparison(data) {
  if (!data.previous) {
    return '<p class="text-secondary mb-0">Der Vergleich erscheint, sobald ein Vorjahr vollständig aufgezeichnet ist.</p>';
  }
  const hours = (seconds) => `${_stNum(Math.round(seconds / 3600))} h`;
  const rows = [["Plays", "total_plays", _stNum], ["Hörzeit", "listening_seconds", hours],
    ["Artists", "total_artists", _stNum], ["Alben", "total_albums", _stNum]];
  return '<div class="table-responsive"><table class="table table-vcenter mb-0"><thead><tr><th></th>'
    + `<th class="text-end">${data.year - 1}</th><th class="text-end">${data.year}</th></tr></thead><tbody>`
    + rows.map(([label, field, format]) => `<tr><td>${label}</td><td class="text-end">${format(data.previous[field])}</td>`
      + `<td class="text-end fw-semibold">${format(data[field])}</td></tr>`).join("") + "</tbody></table></div>";
}

// Ranglisten eines Monats: dieselbe API mit month=, Ergebnis im Cache.
async function _recapLoadMonth(year) {
  const month = _recapTrends.month;
  const el = document.getElementById("recap-month-lists");
  ccState.loading(el);
  try {
    const data = await _recapFetch(String(year), String(month));
    if (month !== _recapTrends.month || !el.isConnected) return;
    el.innerHTML = '<div class="row g-4">'
      + `<div class="col-md-6"><div class="subheader mb-3">Top Artists</div>${_stRanked(_recapItems(data.top_artists.slice(0, 10)))}</div>`
      + `<div class="col-md-6"><div class="subheader mb-3">Top Genres</div>${_stRanked(_recapGenreItems(data), { empty: "Keine Genre-Daten." })}</div></div>`;
    _stHydrateImages();
  } catch (err) {
    if (err.status === 401 || month !== _recapTrends.month) return;
    ccState.error(el, err.message, !err.status || err.status >= 500 ? () => _recapLoadMonth(year) : null);
  }
}

function _recapRenderTrends(data) {
  const el = document.getElementById("recap-trends");
  if (!data.months.length) {
    ccState.empty(el, "Keine Wiedergaben", "Für dieses Jahr liegt kein Verlauf vor.");
    return;
  }
  const last = data.months[data.months.length - 1].month;
  if (!data.months.some((m) => m.month === _recapTrends.month)) _recapTrends.month = last;
  const toggle = _stToggle("trend", Object.entries(_RECAP_METRICS).map(([k, m]) => [k, m.label]), _recapTrends.metric);
  const monthSelect = '<select class="form-select form-select-sm w-auto" id="recap-trend-month" aria-label="Monat der Ranglisten">'
    + data.months.map((m) => `<option value="${m.month}"${m.month === _recapTrends.month ? " selected" : ""}>${_escapeHtml(m.name)}</option>`).join("")
    + "</select>";
  el.innerHTML = '<div class="row row-cards">'
    + `<div class="col-12">${_stCard("trending-up", `Entwicklung ${data.year}`,
      `<div class="mb-3">${toggle}</div><div class="cc-st-chart" id="recap-chart-months"></div>`,
      { sub: "Je Monat, Monate ohne Aufzeichnung bleiben leer" })}</div>`
    + `<div class="col-12">${_stCard("trophy", "Top des Monats", '<div id="recap-month-lists"></div>', { actions: monthSelect })}</div>`
    + `<div class="col-lg-7">${_stCard("metronome", "BPM-Median je Monat", '<div class="cc-st-chart" id="recap-chart-bpm"></div>',
      { sub: "Skala beginnt nicht bei 0" })}</div>`
    + `<div class="col-lg-5">${_stCard("calendar", "Jahresvergleich", _recapYearComparison(data))}</div>`
    + '<div class="col-12"><details class="card"><summary class="card-header cc-summary">'
    + `<h3 class="card-title">${ccIcon("layout-grid", "me-2 text-teal")}Alle Monate als Tabelle</h3></summary>`
    + `${_recapMonthTable(data.months)}</details></div></div>`;
  _recapDrawTrend(data);
  _stChart("recap-chart-bpm", {
    type: "line", title: `BPM-Median je Monat ${data.year}`, unit: "BPM", points: _recapMonthPoints(data, (m) => m.median_bpm),
  });
  el.querySelectorAll("[data-trend]").forEach((btn) => btn.addEventListener("click", () => {
    _recapTrends.metric = btn.dataset.trend;
    _recapDrawTrend(data);
  }));
  document.getElementById("recap-trend-month").addEventListener("change", (event) => {
    _recapTrends.month = Number(event.target.value);
    _recapLoadMonth(data.year);
  });
  _recapLoadMonth(data.year);
}
