// control_center/static/pages/statistics_recap.js
// Jahres-/Monatsrückblick (GET /api/v1/statistics/me/recap). Alle Zahlen
// kommen fertig aus der API; fehlende Daten werden sichtbar benannt.

const _RECAP_MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni",
  "Juli", "August", "September", "Oktober", "November", "Dezember"];

function _recapRows(items, label, sub) {
  return '<div class="table-responsive cc-recap-scroll"><table class="table card-table table-vcenter"><tbody>'
    + items.map((item, i) => `<tr><td class="text-secondary w-1">${i + 1}</td><td>`
      + `<div>${_escapeHtml(label(item))}</div>`
      + (sub ? `<div class="text-secondary small">${_escapeHtml(sub(item))}</div>` : "")
      + `</td><td class="text-end fw-semibold">${item.count}</td></tr>`).join("")
    + "</tbody></table></div>";
}

function _recapBlock(title, html, width) {
  return `<div class="${width || "col-lg-4"}"><div class="subheader mb-2">${title}</div>${html}</div>`;
}

function _recapCoverage(data) {
  const notes = [`Aufzeichnung seit ${new Date(data.first_entry).toLocaleDateString("de-DE")}.`];
  if (data.missing_months.length) notes.push(`Ohne Daten: ${data.missing_months.join(", ")}.`);
  if (data.plays_with_genre < data.total_plays) {
    notes.push(`Genres liegen für ${data.plays_with_genre} von ${data.total_plays} Plays vor.`);
  }
  if (data.plays_with_bpm < data.total_plays) {
    notes.push(`BPM liegen für ${data.plays_with_bpm} von ${data.total_plays} Plays vor (Rest nicht mehr in der Library).`);
  }
  if (!data.new_artists_reliable) notes.push("„Neu“ ist eingeschränkt, weil davor weniger als 90 Tage aufgezeichnet sind.");
  return `<div class="alert alert-info">${notes.map(_escapeHtml).join(" ")}</div>`;
}

function _recapMonths(months) {
  if (!months.length) return "";
  const names = (list) => list.map((x) => x.name).join(", ") || "–";
  return '<div class="subheader mt-4 mb-2">Entwicklung je Monat</div>'
    + '<div class="table-responsive"><table class="table card-table table-vcenter"><thead><tr>'
    + '<th>Monat</th><th class="text-end">Plays</th><th>Top-Artists</th>'
    + '<th class="d-none d-md-table-cell">Top-Genres</th><th class="d-none d-md-table-cell text-end">Neue Artists</th>'
    + '<th class="d-none d-md-table-cell text-end">BPM (Median)</th></tr></thead><tbody>'
    + months.map((m) => `<tr><td>${_escapeHtml(m.name)}</td><td class="text-end">${m.plays}</td>`
      + `<td>${_escapeHtml(names(m.top_artists))}</td>`
      + `<td class="d-none d-md-table-cell">${_escapeHtml(names(m.top_genres))}</td>`
      + `<td class="d-none d-md-table-cell text-end">${m.new_artists}</td>`
      + `<td class="d-none d-md-table-cell text-end">${m.median_bpm ?? "–"}</td></tr>`).join("")
    + "</tbody></table></div>";
}

function _recapRender(el, data) {
  if (!data.has_data || !data.total_plays) {
    ccState.empty(el, "Keine Wiedergaben", "Für diesen Zeitraum liegt kein Verlauf vor.");
    return;
  }
  const previous = data.previous_total_plays;
  const change = previous === null ? "Vorperiode nicht aufgezeichnet" : `Vorperiode: ${previous}`;
  el.innerHTML = _recapCoverage(data)
    + '<div class="row row-cards mb-4">'
    + ccKpi("Plays", data.total_plays, change)
    + ccKpi("Hörzeit", `${Math.round(data.listening_seconds / 3600)} h`, `${data.total_songs} Songs`)
    + ccKpi("Artists", data.total_artists, `${data.new_artist_count} neu`)
    + ccKpi("Alben", data.total_albums, data.median_bpm ? `Median ${data.median_bpm} BPM` : "")
    + "</div>"
    + '<div class="row g-4">'
    + _recapBlock("Top 50 Artists", _recapRows(data.top_artists, (a) => a.name))
    + _recapBlock("Top 100 Tracks", _recapRows(data.top_tracks, (t) => t.title, (t) => t.artist))
    + _recapBlock("Meistgehörte Alben", _recapRows(data.top_albums, (a) => a.title, (a) => a.artist))
    + _recapBlock("Lieblingsgenres", data.top_genres.length ? _recapRows(data.top_genres, (g) => g.name) : '<p class="text-secondary">Keine Genre-Daten.</p>')
    + _recapBlock("BPM-Verteilung", data.bpm_distribution.length
      ? _recapRows(data.bpm_distribution, (b) => `${b.name} BPM`) : '<p class="text-secondary">Keine BPM-Daten.</p>')
    + _recapBlock("Neu entdeckt", data.new_artists.length
      ? `<div class="cc-recap-scroll">${ccTags(data.new_artists)}</div>`
      : '<p class="text-secondary">Keine neuen Artists.</p>')
    + "</div>"
    + _recapMonths(data.months);
}

async function _recapLoad() {
  const el = document.getElementById("recap-content");
  const yearEl = document.getElementById("recap-year");
  const month = document.getElementById("recap-month").value;
  const query = new URLSearchParams();
  if (yearEl.value) query.set("year", yearEl.value);
  if (month) query.set("month", month);
  ccState.loading(el);
  try {
    const data = await ccApi("GET", `/api/v1/statistics/me/recap?${query}`);
    if (!yearEl.options.length && data.available_years.length) {
      yearEl.innerHTML = data.available_years.map((y) => `<option value="${y}">${y}</option>`).join("");
      yearEl.value = data.year;
    }
    _recapRender(el, data);
  } catch (err) {
    if (err.status === 401) return;
    if (err.status === 404) { ccState.empty(el, "Kein Rückblick verfügbar", err.message); return; }
    ccState.error(el, err.message, _recapLoad);
  }
}

function initRecap() {
  const monthEl = document.getElementById("recap-month");
  monthEl.insertAdjacentHTML("beforeend",
    _RECAP_MONTHS.map((name, i) => `<option value="${i + 1}">${name}</option>`).join(""));
  monthEl.addEventListener("change", _recapLoad);
  document.getElementById("recap-year").addEventListener("change", _recapLoad);
  _recapLoad();
}

initRecap();
