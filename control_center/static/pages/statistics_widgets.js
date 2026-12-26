// control_center/static/pages/statistics_widgets.js
// Gemeinsame Bausteine für /statistics (Übersicht, Rückblick) und /discover:
// Zahlenformat, Ranglisten mit Bild, Ring, SVG-Diagramme. Keine Fachlogik -
// alle Werte kommen aus der API, hier entstehen nur Anteile für die Anzeige.

const _ST_TOP = 5; // So viele Einträge zeigt eine Rangliste vor "Mehr anzeigen".

function _stNum(value) {
  return typeof value === "number" ? value.toLocaleString("de-DE", { maximumFractionDigits: 1 }) : "–";
}

function _stPct(value) {
  return typeof value === "number" ? `${_stNum(value)} %` : "–";
}

function _stShare(count, total) {
  return total > 0 ? (count / total) * 100 : null;
}

// Frühe Einträge im Verlauf haben keine Songdauer; nur ein Teil lässt sich aus
// der Library ergänzen. Ganz ohne Dauer heißt: unbekannt - nicht: 0 Stunden.
function _stNoDuration(entry) {
  return entry.plays > 0 && !entry.plays_with_duration;
}

// "" bei vollständiger Hörzeit, sonst für wie viele Plays sie gilt.
function _stDurationNote(withDuration, plays) {
  return withDuration < plays ? `Dauer für ${_stNum(withDuration)} von ${_stNum(plays)} Plays` : "";
}

function _stSum(entries, field) {
  return entries.reduce((sum, entry) => sum + (entry[field] || 0), 0);
}

function _stHours(seconds) {
  return typeof seconds === "number" ? Math.round(seconds / 360) / 10 : null;
}

function _statsBar(pct) {
  const width = Math.max(0, Math.min(100, Number(pct) || 0));
  return '<div class="progress progress-sm">'
    + `<div class="progress-bar bg-teal" style="width: ${width}%" role="progressbar"`
    + ` aria-valuenow="${width.toFixed(1)}" aria-valuemin="0" aria-valuemax="100"></div></div>`;
}

// --- Bilder -----------------------------------------------------------------
// Im Markup steht zuerst nur das Icon. _stHydrateImages() legt das Bild darüber,
// sobald die ID bekannt ist; bei Ladefehlern bleibt das Icon sichtbar.

let _stArtistCovers = {};

function _stArtistKey(name) {
  // Der Server liefert Python-casefold(); in JS fehlt davon nur ß -> ss.
  return String(name || "").toLowerCase().replace(/ß/g, "ss");
}

function _stArtistImg(name, extraClass) {
  return `<span class="avatar rounded-circle cc-st-img ${extraClass || "avatar-sm"}" aria-hidden="true"`
    + ` data-st-artist="${_escapeHtml(_stArtistKey(name))}">${ccIcon("microphone")}</span>`;
}

function _stCoverImg(coverId, icon, extraClass) {
  return `<span class="avatar rounded cc-st-img ${extraClass || "avatar-sm"}" aria-hidden="true"`
    + ` data-st-cover="${_escapeHtml(coverId || "")}">${ccIcon(icon || "disc")}</span>`;
}

function _stHydrateImages() {
  document.querySelectorAll("[data-st-artist], [data-st-cover]").forEach((box) => {
    const id = box.dataset.stCover || _stArtistCovers[box.dataset.stArtist];
    if (!id || box.dataset.stDone) return;
    box.dataset.stDone = "1";
    const img = document.createElement("img");
    img.alt = "";
    img.loading = "lazy";
    img.addEventListener("error", () => img.remove());
    img.src = apiUrl(`/api/v1/navidrome/cover/${encodeURIComponent(id)}?size=${/avatar-2?xl/.test(box.className) ? 300 : 96}`)
      + (box.dataset.stReal ? "&placeholder=false" : "");
    box.appendChild(img);
  });
}

// Bilder sind Beiwerk: ohne Navidrome bleibt es bei den Icons.
async function _stLoadArtistCovers() {
  try {
    _stArtistCovers = (await ccApi("GET", "/api/v1/music-intelligence/artist-covers")).artists || {};
  } catch (err) {
    return;
  }
  _stHydrateImages();
}

// --- Karten und Listen --------------------------------------------------------

// Einzeiliger Kopf: Titel, Bezug klein daneben, Bedienelemente rechts.
// chart: Karteninhalt streckt sich, damit Diagramme die Zeilenhöhe füllen.
function _stCard(icon, title, body, opts) {
  const o = opts || {};
  return `<div class="card card-sm h-100${o.cls ? ` ${o.cls}` : ""}"${o.id ? ` id="${o.id}"` : ""}><div class="card-header">`
    + `<h3 class="card-title">${ccIcon(icon, "me-2 text-teal")}${title}</h3>`
    + (o.sub ? `<span class="cc-st-sub"${o.subId ? ` id="${o.subId}"` : ""}>${_escapeHtml(o.sub)}</span>` : "")
    + `${o.actions ? `<div class="card-actions">${o.actions}</div>` : ""}</div>`
    + `<div class="card-body${o.chart ? " d-flex flex-column" : ""}">${body}</div></div>`;
}

// Sprungmarken für lange Bereiche, nur ohne mehrspaltiges Raster sichtbar.
function _stJump(links) {
  return '<nav class="cc-st-jump d-xl-none" aria-label="Zu Abschnitt springen">'
    + links.map(([id, label]) => `<a class="btn btn-sm btn-pill" href="#${id}">${label}</a>`).join("") + "</nav>";
}

function _stKpi(icon, label, value, sub) {
  return '<div class="col-6 col-lg-3"><div class="card card-sm h-100"><div class="card-body">'
    + '<div class="row align-items-center g-3">'
    + `<div class="col-auto d-none d-sm-block"><span class="avatar bg-teal-lt">${ccIcon(icon)}</span></div>`
    + `<div class="col min-w-0"><div class="subheader">${label}</div>`
    + `<div class="h2 mb-0 text-truncate">${_escapeHtml(value)}</div>`
    + `<div class="text-secondary small">${_escapeHtml(sub || "")}</div></div></div></div></div></div>`;
}

// Kompakte Angabe mit Icon, z. B. "Lieblingszeit: Nachts".
function _stFact(iconHtml, label, value, sub) {
  return `<div class="d-flex align-items-center gap-3">${iconHtml}<div class="min-w-0">`
    + `<div class="subheader">${label}</div><div class="fw-semibold text-truncate">${_escapeHtml(value)}</div>`
    + (sub ? `<div class="text-secondary small text-truncate">${_escapeHtml(sub)}</div>` : "") + "</div></div>";
}

function _stIconBox(icon) {
  return `<span class="avatar avatar-sm bg-teal-lt">${ccIcon(icon)}</span>`;
}

// Zeigt `limit` Einträge, der Rest erscheint auf Knopfdruck. Mit `cols` stehen
// die Plätze 1-5 und 6-10 nebeneinander; auf dem Handy bleiben es zunächst fünf.
function _stMore(parts, limit, cols) {
  const max = cols ? 2 * _ST_TOP : limit || _ST_TOP;
  if (parts.length <= (cols ? _ST_TOP : max)) return parts.join("");
  const row = (left, right, cls) => `<div class="row gx-4"><div class="col-md-6">${left.join("")}</div>`
    + `<div class="col-md-6${cls}">${right.join("")}</div></div>`;
  const rest = parts.slice(max), half = Math.ceil(rest.length / 2);
  const label = `Alle ${parts.length} anzeigen`;
  return '<div class="cc-st-more">'
    + (cols ? row(parts.slice(0, _ST_TOP), parts.slice(_ST_TOP, max), " cc-st-second") : parts.slice(0, max).join(""))
    + `<div class="cc-recap-scroll" hidden>${cols ? row(rest.slice(0, half), rest.slice(half), "") : rest.join("")}</div>`
    + `<button type="button" class="btn btn-sm btn-ghost-secondary${rest.length ? "" : " d-md-none"}"`
    + ` data-st-more="${label}" aria-expanded="false">${label}</button></div>`;
}

document.addEventListener("click", (event) => {
  const btn = event.target.closest && event.target.closest("[data-st-more]");
  if (!btn) return;
  const open = btn.parentElement.classList.toggle("open");
  btn.previousElementSibling.hidden = !open;
  btn.setAttribute("aria-expanded", String(open));
  btn.textContent = open ? "Weniger anzeigen" : btn.dataset.stMore;
});

// Rangliste. items: {label, count, sub?, image?, share?, href?}. Der Balken bezieht
// sich auf den größten Wert - nicht jede Liste ist nach Größe sortiert (BPM).
function _stRanked(items, opts) {
  const o = opts || {};
  if (!items.length) return `<p class="text-secondary mb-0">${o.empty || "Keine Daten."}</p>`;
  const max = Math.max(0, ...items.map((i) => i.count));
  return _stMore(items.map((item, i) => '<div class="d-flex align-items-center gap-2 cc-st-row">'
    + (o.noRank ? "" : `<span class="text-secondary flex-shrink-0 cc-st-rank">${i + 1}.</span>`)
    + (item.image || "")
    + '<div class="flex-fill min-w-0"><div class="d-flex align-items-baseline gap-2 mb-1">'
    + `<span class="flex-fill text-truncate">${item.href
      ? `<a class="text-reset" href="${_escapeHtml(item.href)}">${_escapeHtml(item.label)}</a>` : _escapeHtml(item.label)}</span>`
    + `<span class="fw-semibold flex-shrink-0">${o.shareOnly ? _stPct(item.share) : _stNum(item.count)}</span>`
    + (typeof item.share === "number" && !o.shareOnly
      ? `<span class="text-secondary small flex-shrink-0">${_stPct(item.share)}</span>` : "")
    + "</div>"
    + (item.sub ? `<div class="text-secondary small text-truncate mb-1">${_escapeHtml(item.sub)}</div>` : "")
    + `${_statsBar(max > 0 ? (item.count / max) * 100 : 0)}</div></div>`), o.limit, o.cols);
}

// Ring für EINEN Anteil. Genres überschneiden sich (ein Song hat mehrere),
// deshalb gibt es bewusst kein Tortendiagramm über alle Genres.
function _stRing(pct, label) {
  const p = Math.max(0, Math.min(100, Number(pct) || 0));
  return '<div class="position-relative d-inline-flex align-items-center justify-content-center">'
    + `<svg class="cc-st-ring text-teal" viewBox="0 0 36 36" role="img" aria-label="${_escapeHtml(label)}: ${_stPct(p)}">`
    + '<circle cx="18" cy="18" r="15.9155" fill="none" stroke="currentColor" stroke-opacity="0.18" stroke-width="3"/>'
    + '<circle cx="18" cy="18" r="15.9155" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"'
    + ` pathLength="100" stroke-dasharray="${p} ${100 - p}" transform="rotate(-90 18 18)"/></svg>`
    + `<div class="position-absolute text-center"><div class="h2 mb-0">${_stPct(p)}</div>`
    + `<div class="text-secondary small">${_escapeHtml(label)}</div></div></div>`;
}

// Umschalter innerhalb einer Karte (Plays / Hörzeit ...).
function _stToggle(name, options, active) {
  return `<div class="btn-group" role="group" aria-label="Messwert">${options.map(([key, label]) =>
    `<button type="button" class="btn btn-sm${key === active ? " btn-primary" : ""}" data-${name}="${key}"`
    + ` aria-pressed="${key === active}">${label}</button>`).join("")}</div>`;
}

// --- Diagramme ----------------------------------------------------------------

function _stTicks(min, max) {
  const raw = (max - min) / 4 || 1;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((f) => f * pow).find((s) => s >= raw);
  const ticks = [];
  for (let v = Math.floor(min / step) * step; v < max + step; v += step) ticks.push(Math.round(v * 1000) / 1000);
  return ticks;
}

// points: {label, value|null}; null bleibt eine sichtbare Lücke.
// type: "bars" und "area" beginnen bei 0, "line" zeigt den Wertebereich.
function _stChartSvg(spec, width, height) {
  const H = height || 220, L = 44, R = 10, T = spec.showValues ? 24 : 12, B = 26;
  const values = spec.points.map((p) => p.value).filter((v) => typeof v === "number");
  const max = Math.max(...values), min = spec.type === "line" ? Math.min(...values) : 0;
  const ticks = _stTicks(min, max > min ? max : min + 1);
  const lo = ticks[0], hi = ticks[ticks.length - 1];
  const slot = (width - L - R) / spec.points.length;
  const x = (i) => L + slot * (i + 0.5);
  const y = (v) => T + (H - T - B) * (1 - (v - lo) / (hi - lo));
  const f = (n) => n.toFixed(1);

  const grid = ticks.map((t) => `<line class="cc-st-grid" x1="${L}" x2="${f(width - R)}" y1="${f(y(t))}" y2="${f(y(t))}"/>`
    + `<text x="${L - 8}" y="${f(y(t) + 4)}" text-anchor="end">${_stNum(t)}</text>`).join("");
  const every = Math.ceil((spec.labelWidth || 30) / slot);
  const labels = spec.points.map((p, i) => (i % every ? ""
    : `<text x="${f(x(i))}" y="${H - 6}" text-anchor="middle">${_escapeHtml(p.label)}</text>`)).join("");

  let marks = "";
  if (spec.type === "bars") {
    const w = Math.min(36, Math.max(2, slot - 4));
    marks = spec.points.map((p, i) => {
      if (!p.value) return "";
      const top = y(p.value), h = y(0) - top, r = Math.min(4, w / 2, h);
      return `<path fill="currentColor" d="M${f(x(i) - w / 2)} ${f(y(0))}v${f(-(h - r))}q0 ${f(-r)} ${f(r)} ${f(-r)}`
        + `h${f(w - 2 * r)}q${f(r)} 0 ${f(r)} ${f(r)}v${f(h - r)}z"/>`;
    }).join("");
  } else {
    const runs = [];
    spec.points.forEach((p, i) => {
      if (typeof p.value !== "number") { runs.push([]); return; }
      if (!runs.length) runs.push([]);
      runs[runs.length - 1].push([x(i), y(p.value)]);
    });
    marks = runs.filter((r) => r.length).map((r) => {
      const line = r.map(([px, py]) => `${f(px)},${f(py)}`).join(" ");
      return (spec.type === "area" && r.length > 1
        ? `<polygon fill="currentColor" fill-opacity="0.18" points="${f(r[0][0])},${f(y(0))} ${line} ${f(r[r.length - 1][0])},${f(y(0))}"/>` : "")
        + `<polyline fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" points="${line}"/>`
        + r.map(([px, py]) => `<circle cx="${f(px)}" cy="${f(py)}" r="4" fill="currentColor"/>`).join("");
    }).join("");
  }
  const numbers = spec.showValues ? spec.points.map((p, i) => (typeof p.value === "number"
    ? `<text x="${f(x(i))}" y="${f(y(p.value) - 6)}" text-anchor="middle">${_stNum(p.value)}</text>` : "")).join("") : "";
  const slots = spec.points.map((p, i) => `<rect class="cc-st-slot" data-slot="${i}" x="${f(L + slot * i)}" y="${T}"`
    + ` width="${f(slot)}" height="${H - T - B}"/>`).join("");
  const text = spec.points.filter((p) => typeof p.value === "number")
    .map((p) => `${p.label}: ${_stNum(p.value)}`).join(", ");
  return `<svg viewBox="0 0 ${width} ${H}" height="${H}" role="img" aria-label="${_escapeHtml(`${spec.title}. ${text}`)}">`
    + `${grid}${marks}${labels}${numbers}${slots}</svg>`;
}

// Zeichnet passend zur Breite des Elements und bei jeder Größenänderung neu -
// auch wenn ein ausgeblendeter Reiter erstmals sichtbar wird.
function _stChart(id, spec) {
  const host = document.getElementById(id);
  if (!host) return;
  if (host._stObserver) host._stObserver.disconnect();
  if (!spec.points.some((p) => p.value)) {
    ccState.empty(host, "Keine Daten", "Für diesen Zeitraum liegen keine Werte vor.");
    return;
  }
  const draw = () => {
    const width = Math.round(host.clientWidth || 0);
    if (width) host.innerHTML = _stChartSvg(spec, width, Math.round(host.clientHeight));
  };
  // pointerdown: auf dem Handy zeigt ein Tippen den Wert.
  host.onpointermove = host.onpointerdown = (event) => {
    const slot = event.target.closest && event.target.closest("[data-slot]");
    let tip = host.querySelector(".cc-st-tip");
    if (!slot) { if (tip) tip.remove(); return; }
    if (!tip) {
      tip = document.createElement("div");
      tip.className = "cc-st-tip";
      host.appendChild(tip);
    }
    const point = spec.points[Number(slot.dataset.slot)];
    tip.textContent = `${point.tip || point.label}: `
      + (typeof point.value === "number" ? `${_stNum(point.value)} ${spec.unit}${point.note ? ` (${point.note})` : ""}` : "keine Daten");
    const box = host.getBoundingClientRect(), mark = slot.getBoundingClientRect();
    const left = mark.left - box.left + mark.width / 2 - tip.offsetWidth / 2;
    tip.style.left = `${Math.max(0, Math.min(box.width - tip.offsetWidth, left))}px`;
  };
  host.onpointerleave = () => { const tip = host.querySelector(".cc-st-tip"); if (tip) tip.remove(); };
  if (typeof ResizeObserver === "function") {
    host._stObserver = new ResizeObserver(draw);
    host._stObserver.observe(host);
  } else {
    host.innerHTML = _stChartSvg(spec, 640);
  }
}

// Tageszeit-Buckets aus services/statistik/statistics_calculator.py.
const _ST_TIMES = [
  ["morgens", "Morgens", "sunrise", "6–11 Uhr"],
  ["nachmittags", "Nachmittags", "sun", "12–17 Uhr"],
  ["abends", "Abends", "sunset", "18–22 Uhr"],
  ["nachts", "Nachts", "moon", "23–5 Uhr"],
];

function _stPeakTime(values) {
  const best = _ST_TIMES.reduce((a, b) => ((values[b[0]] || 0) > (values[a[0]] || 0) ? b : a));
  return values[best[0]] ? best : null;
}

// Hörprofil. Übersicht (gesamter Verlauf) und Rückblick (gewählter Zeitraum)
// nutzen dieselbe Darstellung. d: {genres:[{label,share}], artist, artistShare,
// times, timesTotal, repeat, songs, plays}. Mit `detail` kommen Genre-Verteilung
// und Repeat-Rate dazu; in der Übersicht stehen beide schon in eigenen Karten.
function _stDnaBody(d, detail) {
  const top = d.genres[0];
  const peak = _stPeakTime(d.times);
  const genres = d.genres.map((g) => ({ label: g.label, count: g.share, share: g.share }));
  const ring = `<div class="col-12 col-sm-auto text-center">${top ? _stRing(top.share, top.label) : ""}</div>`;
  const facts = [
    _stFact(d.artist ? _stArtistImg(d.artist) : _stIconBox("flame"), "Heavy Rotation", d.artist || "–",
      d.artist ? `${_stPct(d.artistShare)} der Plays` : "keine Daten"),
    _stFact(_stIconBox(peak ? peak[2] : "clock"), "Lieblingszeit", peak ? peak[1] : "–",
      peak ? `${_stPct(_stShare(d.times[peak[0]], d.timesTotal))} der Plays` : "keine Daten"),
  ];
  if (!detail) {
    return `<div class="row g-3 align-items-center my-auto">${ring}`
      + `<div class="col-12 col-sm min-w-0"><div class="cc-st-facts">${facts.join("")}</div></div></div>`;
  }
  facts.push(_stFact(_stIconBox("repeat"), "Repeat-Rate", _stPct(d.repeat), `${_stNum(d.songs)} Songs`));
  return `<div class="row g-3 align-items-center">${ring}`
    + `<div class="col-12 col-sm min-w-0">${_stRanked(genres, { shareOnly: true, noRank: true, empty: "Keine Genre-Daten." })}</div></div>`
    + `<div class="cc-st-facts cc-st-facts-row border-top pt-3 mt-3">${facts.join("")}</div>`
    + '<div class="text-secondary small mt-2">Genre-Anteile an Plays mit Genre-Angabe. Songs haben oft mehrere Genres, '
    + "die Summe liegt über 100 %.</div>";
}
