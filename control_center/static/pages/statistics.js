// control_center/static/pages/statistics.js
// Reiter "Übersicht" von /statistics (GET /api/v1/statistics/me*).
// Darstellung nach docs/control-center/UI_STANDARD.md, gemeinsame Bausteine in
// statistics_widgets.js. Alle Werte kommen fertig aus der API.

const _statsState = { month: null, dna: null, metric: "plays" };

const _STATS_PERIOD_LABELS = { week: "Woche", month: "Monat", year: "Jahr" };
const _STATS_PERIOD_TEXT = { week: "Diese Woche", month: "Dieser Monat", year: "Dieses Jahr" };

function _statsPeriod() {
  return document.getElementById("statistics-period")?.value || "month";
}

function _updateKpiHeader() {
  const m = _statsState.month;
  const d = _statsState.dna;
  const set = (id, text) => {
    const el = document.getElementById(id);
    if (el) el.textContent = text;
  };
  set("kpi-plays", _stNum(m?.total_plays));
  set("kpi-songs", _stNum(d?.unique_songs));
  set("kpi-repeat", _stPct(d?.repeat_rate_pct));
  // Top-Genre statt "Genres": top_genres_pct ist auf top_n gekappt, dessen
  // Länge war keine Genre-Anzahl (Nutzerentscheidung 2026-09-28).
  const topGenre = d?.top_genres_pct?.[0];
  set("kpi-genres", topGenre ? topGenre.label : "–");
  set("kpi-genres-sub", topGenre ? `All-Time, ${_stPct(topGenre.pct)}` : "All-Time");
}

function _statsRenderActivity() {
  const hours = _statsState.metric === "hours";
  document.querySelectorAll("[data-activity]").forEach((btn) => {
    const on = btn.dataset.activity === _statsState.metric;
    btn.classList.toggle("btn-primary", on);
    btn.setAttribute("aria-pressed", String(on));
  });
  const activity = _statsState.month?.activity || [];
  const note = hours ? _stDurationNote(_stSum(activity, "plays_with_duration"), _stSum(activity, "plays")) : "";
  document.getElementById("stats-activity-period").textContent = _STATS_PERIOD_TEXT[_statsPeriod()] + (note ? `, ${note}` : "");
  _stChart("stats-activity", {
    type: "bars", title: hours ? "Hörzeit in Stunden" : "Plays", unit: hours ? "h" : "Plays",
    points: activity.map((a) => ({
      label: a.label, value: !hours ? a.plays : _stNoDuration(a) ? null : _stHours(a.listening_seconds),
      note: hours ? _stDurationNote(a.plays_with_duration, a.plays) : "",
      tip: _statsPeriod() === "month" ? `${a.label}. des Monats` : a.label,
    })),
  });
}

// Top Artists und Höraktivität kommen aus derselben Antwort (/me?period=).
function renderMonthlyArtists(el, stats) {
  _statsState.month = stats;
  _updateKpiHeader();
  _statsRenderActivity();
  // Aufgeteilte Artists wie im Rückblick ("A • B" zählt für beide).
  const artists = stats.top_artists_split || [];
  if (!stats.has_data || !artists.length) {
    ccState.empty(el, "Keine Wiedergaben", "Für diesen Zeitraum liegen keine Wiedergabedaten vor.");
    return;
  }
  el.innerHTML = _stRanked(artists.map((a) => ({
    label: a.label, count: a.count, image: _stArtistImg(a.label),
  })));
  _stHydrateImages();
}

function renderAllTimeGenres(el, body) {
  if (!body.has_data || !body.top_genres || !body.top_genres.length) {
    ccState.empty(el, "Keine Genre-Daten");
    return;
  }
  el.innerHTML = _stRanked(body.top_genres.map((g) => ({
    label: g.label, count: g.count, share: _stShare(g.count, body.total_plays_with_genre),
  })));
}

function _statsFormatDuration(seconds) {
  const totalMinutes = Math.floor(Number(seconds || 0) / 60);
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  return hours ? `${hours}h ${minutes}m` : `${minutes}m`;
}

function _statsTimelineRow(track) {
  const time = new Date(track.played_at).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
  return '<div class="d-flex align-items-center gap-2 cc-st-row">'
    + _stCoverImg(track.cover_id, "music")
    + `<div class="flex-fill min-w-0"><div class="text-truncate">${_escapeHtml(track.title)}</div>`
    + `<div class="text-secondary small text-truncate">${_escapeHtml(track.artist)}</div></div>`
    + `<div class="text-secondary small flex-shrink-0">${time}</div></div>`;
}

function renderMusicTimeline(el, timeline) {
  const total = document.getElementById("music-timeline-total");
  total.textContent = "Heute";
  if (!timeline?.has_data || !timeline.track_count) {
    ccState.empty(el, "Heute noch nichts gehört");
    return;
  }
  total.textContent = `Heute: ${_stNum(timeline.track_count)} Plays, ${_statsFormatDuration(timeline.listening_seconds)}, `
    + `${_stNum(timeline.new_track_count)} neu`;
  const plays = (value) => (value ? `${_stNum(value.count)} ${value.count === 1 ? "Play" : "Plays"}` : "");
  const fact = (icon, label, value) => _stFact(_stIconBox(icon), label, value?.label || "–", plays(value));
  el.innerHTML = _stMore((timeline.recent_tracks || []).map(_statsTimelineRow))
    + '<details class="mt-1"><summary class="text-secondary small">Bestwerte des Tages</summary><div class="cc-st-facts mt-2">'
    + fact("microphone", "Top Artist", timeline.top_artist)
    + fact("disc", "Top Album", timeline.top_album)
    + fact("tag", "Top Genre", timeline.top_genre)
    + fact("heart", "Meistgehört", timeline.most_replayed_track)
    + "</div></details>";
  _stHydrateImages();
}

function renderMusicDna(el, dna) {
  _statsState.dna = dna;
  _updateKpiHeader();
  if (!dna.has_data) {
    ccState.empty(el, "Noch kein Hörprofil", "Die Music DNA entsteht aus deinen Wiedergaben in Navidrome.");
    return;
  }
  const artist = dna.top_artists_pct?.[0];
  el.innerHTML = _stDnaBody({
    genres: (dna.top_genres_pct || []).map((g) => ({ label: g.label, share: g.pct })),
    artist: artist?.label, artistShare: artist?.pct,
    times: dna.time_of_day_pct || {}, timesTotal: 100,
    repeat: dna.repeat_rate_pct, songs: dna.unique_songs, plays: dna.total_plays,
  });
  _stHydrateImages();
}

// Lädt einen Endpunkt in eine Karte; Fehler/Leer/Berechtigung über ccState.
async function _statsLoad(elementId, path, renderFn) {
  const el = document.getElementById(elementId);
  if (!el) return;
  const request = (el._stRequest || 0) + 1;
  el._stRequest = request;
  ccState.loading(el);
  try {
    const data = await ccApi("GET", path);
    // Schneller Zeitraum-Wechsel: nur die zuletzt angeforderte Antwort zeigen.
    if (el._stRequest === request) renderFn(el, data);
  } catch (err) {
    if (err.status === 401 || el._stRequest !== request) return;
    if (err.status === 403) { ccState.denied(el); return; }
    if (err.status === 404) {
      // z. B. NAVIDROME_USER_NOT_CONFIGURED - kein Fehler, sondern fehlende Zuordnung.
      ccState.empty(el, "Keine Statistik verfügbar", err.message);
      return;
    }
    ccState.error(el, err.message || "Fehler beim Laden.", () => _statsLoad(elementId, path, renderFn));
  }
}

// Vom Zeitraum abhängig: Plays, Höraktivität, Top Artists.
function _statsLoadPeriod() {
  const period = _statsPeriod();
  const text = _STATS_PERIOD_TEXT[period];
  document.getElementById("kpi-plays-scope").textContent = _STATS_PERIOD_LABELS[period];
  document.getElementById("monthly-artists-period").textContent = text;
  document.getElementById("stats-activity-period").textContent = text;
  _statsState.month = null;
  ccState.loading(document.getElementById("stats-activity"));
  return _statsLoad("monthly-artists", `/api/v1/statistics/me?period=${encodeURIComponent(period)}`, renderMonthlyArtists)
    .then(() => {
      // Fehler oder Leerzustand steht in "Top Artists"; das Diagramm bleibt nicht im Ladezustand.
      if (!_statsState.month) _statsRenderActivity();
    });
}

function loadStatistics() {
  return Promise.all([
    _statsLoadPeriod(),
    _statsLoad("all-time-genres", "/api/v1/statistics/me/genres", renderAllTimeGenres),
    _statsLoad("music-dna-content", "/api/v1/statistics/me/music-dna", renderMusicDna),
    _statsLoad("music-timeline", "/api/v1/statistics/me/timeline", renderMusicTimeline),
    _stLoadArtistCovers(),
  ]);
}

function initStatisticsPage() {
  document.getElementById("statistics-period")?.addEventListener("change", _statsLoadPeriod);
  document.querySelectorAll("[data-activity]").forEach((btn) => btn.addEventListener("click", () => {
    _statsState.metric = btn.dataset.activity;
    _statsRenderActivity();
  }));
  // Übersicht und Rückblick haben eigene Filter im Seitenkopf.
  document.getElementById("stats-tabs")?.addEventListener("shown.bs.tab", (e) => {
    const overview = e.target.id === "stats-tab-overview-link";
    document.getElementById("stats-period-box").classList.toggle("d-none", !overview);
    document.getElementById("recap-filter-box").classList.toggle("d-none", overview);
  });
  document.getElementById("stats-dna-details")?.addEventListener("click", () => {
    document.getElementById("stats-tab-recap-link").click();
    document.getElementById("recap-tab-profile-link").click();
  });
  loadStatistics();
}

async function initPage() {
  const who = await checkAuth();
  if (!who) return;
  initStatisticsPage();
}

initPage();
