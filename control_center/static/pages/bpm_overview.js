// Music Intelligence › BPM Analyzer › Übersicht, Reiterzähler und Scan-Stand
//
//   Aufgaben  GET /next-steps   offene Aufgaben in empfohlener Reihenfolge, read-only
// Reihenfolge und Anzahl bestimmt der Server; diese Datei übersetzt sie nur in Text und Ziel.
// Sie wird vor bpm_analyzer.js geladen und bindet erst, wenn alle Skripte bereitstehen.

const _bov = { steps: null, error: false };

const _bovTracks = (n) => `${n} Track${n === 1 ? "" : "s"}`;
const _bovTags = (n) => `${n} Tag${n === 1 ? "" : "s"}`;

// code -> Überschrift, Erklärung, Knopf, Ziel; filter: Abschnitt der Vorschau oder Prüfstufe
const _BOV_STEP = {
  SCAN: { title: () => "Bibliothek scannen", text: "Es gibt noch keinen Scan. Er liest nur vorhandene BPM-Werte und schreibt nichts.", go: "Zum Scan", tab: "bpm-tab-scan" },
  ANALYSE_OPEN: { title: (n) => `${_bovTracks(n)} ohne BPM analysieren`, text: "Für diese Tracks gibt es noch keine aktuelle Analyse.", go: "Zur Analyse", tab: "bpm-tab-scan" },
  MEASURE_TAGS: { title: (n) => `${_bovTags(n)} genauer messen`, text: "Diesen Tags fehlt noch eine Messung. Sie schreibt nichts und verringert die offenen Fälle.", go: "Zur Tag-Prüfung", tab: "bpm-tab-audit", filter: "todo" },
  RELEASE_READY: { title: (n) => `${_bovTracks(n)} zur Freigabe bereit`, text: "Die Ergebnisse sind eindeutig. Geschrieben wird erst nach Vorschau und Bestätigung.", go: "Vorschau öffnen", tab: "bpm-tab-preview", filter: "ready" },
  TAG_CONFLICTS: { title: (n) => `${n === 1 ? "1 Widerspruch" : `${n} Widersprüche`} zur Referenz klären`, text: "Der vorhandene BPM-Tag passt nicht zur Referenz. Entschieden wird je Track.", go: "Widersprüche ansehen", tab: "bpm-tab-audit", filter: "CONFLICT" },
  DISAGREEMENTS: { title: (n) => `${n === 1 ? "1 Abweichung" : `${n} Abweichungen`} prüfen`, text: "Eine sichere Analyse weicht vom vorhandenen BPM-Tag ab. Überschrieben wird nur einzeln.", go: "Abweichungen ansehen", tab: "bpm-tab-preview", filter: "disagreement" },
  TAG_PRECISION: { title: (n) => `${n === 1 ? "1 ungenauen Tag" : `${n} ungenaue Tags`} korrigieren`, text: "Der Tag liegt wenige BPM neben dem genau gemessenen Tempo. Sie bestätigen die Liste gemeinsam.", go: "Zur Tag-Prüfung", tab: "bpm-tab-audit", filter: "todo" },
  TAG_CHANGE: { title: (n) => `Bei ${_bovTags(n)} ist ein anderes Tempo wahrscheinlicher`, text: "Halb oder doppelt gezählt, wenige BPM daneben oder ein anderer Takt. Geschrieben wird erst nach Ihrer Bestätigung.", go: "Vorschläge ansehen", tab: "bpm-tab-audit", filter: "CHANGE" },
  CONFIRM_PLAUSIBLE: { title: (n) => `${n} plausible${n === 1 ? "n Tag" : " Tags"} gemeinsam vermerken`, text: "Der gemessene Takt passt zum Tag. Der Vermerk ändert keine Musikdatei.", go: "Plausible Tags ansehen", tab: "bpm-tab-audit", filter: "PLAUSIBLE" },
  STALE_ANALYSES: { title: (n) => `${n === 1 ? "1 veraltete Analyse" : `${n} veraltete Analysen`} erneuern`, text: "Die Analyse passt nicht mehr zur Datei. Betroffene Tags fehlen in der Tag-Prüfung.", go: "Zur Analyse", tab: "bpm-tab-scan" },
  REVIEW_OPEN: { title: (n) => `${_bovTracks(n)} ohne BPM einzeln entscheiden`, text: "Die Analyse ist unsicher. Referenz und Segmentprüfung liefern zusätzliche Belege.", go: "Tracks ansehen", tab: "bpm-tab-preview", filter: "review" },
  TAG_REVIEW: { title: (n) => `${_bovTags(n)} selbst entscheiden`, text: "Hier reichen die Messungen nicht für eine Empfehlung. Das hat keine Eile.", go: "Tag-Prüfung öffnen", tab: "bpm-tab-audit", filter: "OPEN" },
};

async function _bovLoadSteps() {
  try {
    _bov.steps = await ccApi("GET", `${_BPM_API}/next-steps`);
    _bov.error = false;
  } catch (e) {
    _bov.steps = null;
    _bov.error = true;
  }
  _bpmRenderOverview();
  _bovRenderCounts();
}

function _bovGo(tab, filter) {
  if (tab === "bpm-tab-audit" && filter) _baudSetGroup(filter);
  if (tab === "bpm-tab-preview") { _bpmResetFilters(); _bpm.group = filter || ""; _bpmFiltersChanged(); }
  _bpmShowTab(tab);
}

const _bovTarget = (tab, filter) => `data-tab="${_escapeHtml(tab)}" data-filter="${_escapeHtml(filter || "")}"`;

function _bovStepsHtml() {
  if (_bov.error) {
    return `<div class="alert alert-warning" role="alert">${ccIcon("alert", "alert-icon")}<div>Der nächste Schritt konnte nicht ermittelt werden.
      <button type="button" class="btn btn-sm ms-2 bov-retry">Erneut versuchen</button></div></div>`;
  }
  if (!_bov.steps) return "";
  const steps = _bov.steps.steps.filter((s) => _BOV_STEP[s.code]);
  if (!steps.length) return `<div class="alert alert-success" role="status">${ccIcon("check", "alert-icon")}<div>Alles erledigt. Es gibt keine offenen BPM-Aufgaben.</div></div>`;
  const [first, ...rest] = steps;
  const f = _BOV_STEP[first.code];
  const later = rest.map((s) => {
    const x = _BOV_STEP[s.code];
    return `<li class="list-group-item d-flex justify-content-between align-items-center gap-2"><span>${_escapeHtml(x.title(s.count))}</span>
      <button type="button" class="btn btn-sm flex-shrink-0 bov-go" ${_bovTarget(x.tab, x.filter)} aria-label="${_escapeHtml(`${x.title(s.count)}: öffnen`)}">Öffnen</button></li>`;
  }).join("");
  return `<div class="card mb-3"><div class="card-status-start bg-teal"></div>
    <div class="card-body d-flex flex-wrap align-items-center gap-3">
      <div class="flex-fill"><div class="subheader">Nächster Schritt</div><h3 class="mb-1">${_escapeHtml(f.title(first.count))}</h3>
        <div class="text-secondary">${_escapeHtml(f.text)}</div></div>
      <button type="button" class="btn btn-primary bov-go" ${_bovTarget(f.tab, f.filter)}>${_escapeHtml(f.go)}</button></div>
    ${later ? `<div class="card-body py-2"><div class="subheader">Danach</div></div><ul class="list-group list-group-flush">${later}</ul>` : ""}</div>`;
}

function _bpmKpi(label, value, icon, color, hint, tab, filter) {
  const body = `<div class="card-body w-100"><div class="row align-items-center g-3">
    <div class="col-auto"><span class="avatar bg-${color}-lt">${ccIcon(icon)}</span></div>
    <div class="col min-w-0"><div class="subheader">${_escapeHtml(label)}</div>
    <div class="h2 mb-0">${_escapeHtml(String(value))}</div>
    <div class="text-secondary small text-truncate">${_escapeHtml(hint || "")}</div></div></div></div>`;
  return `<div class="col-6 col-lg-3">${tab
    ? `<button type="button" class="card card-sm card-link h-100 w-100 p-0 text-start justify-content-start bov-go" ${_bovTarget(tab, filter)}>${body}</button>`
    : `<div class="card card-sm h-100">${body}</div>`}</div>`;
}

function _bpmRenderOverview() {
  const el = _bpmEl("bpm-overview-content");
  const o = _bpm.overview;
  if (!o) return;
  if (!o.scanned) {
    ccState.empty(el, "Noch kein Scan", "Scannen Sie die Bibliothek, um fehlende und ungültige BPM-Werte zu finden.",
      '<button type="button" class="btn btn-primary bov-go" data-tab="bpm-tab-scan">Zum Scan</button>');
    return;
  }
  let progress = "";
  if (o.analysis_running) {
    const p = o.progress || {};
    const pct = p.total ? Math.round(100 * (p.done || 0) / p.total) : 0;
    progress = `<div class="card mb-3"><div class="card-body">
      <div class="d-flex justify-content-between mb-1"><span>Analyse läuft</span><span>${pct} %</span></div>
      <div class="progress progress-sm"><div class="progress-bar bg-teal" style="width: ${pct}%" role="progressbar" aria-label="Fortschritt" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"></div></div>
      <div class="text-secondary small mt-1">${_escapeHtml(String(p.done || 0))} von ${_escapeHtml(String(p.total || 0))} Tracks</div>
    </div></div>`;
  }
  const s = _bov.steps;
  const conflicts = s ? s.open_conflicts : 0;
  const open = o.missing + o.invalid;
  const rest = [["ungültig", o.invalid], ["Analyse fehlgeschlagen", o.failed], ["Abweichungen", o.disagreements], ["nicht lesbar", o.unreadable]]
    .map(([label, n]) => `${label}: ${n}`).join(" · ");
  el.innerHTML = progress + _bautoHtml() + _bovStepsHtml() + '<div class="row row-cards">'
    + _bpmKpi("Mit BPM", `${o.with_bpm} / ${o.tracks_total}`, "check", "green", "gültiger Wert")
    + _bpmKpi("Ohne BPM", open, "alert", open ? "yellow" : "green", open ? "noch offen" : "nichts offen", "bpm-tab-preview")
    + _bpmKpi("Offene Tags", s ? s.open_reviews : "–", "tag", conflicts ? "red" : "teal", conflicts === 1 ? "1 Widerspruch" : `${conflicts} Widersprüche`, "bpm-tab-audit", "todo")
    + _bpmKpi("Veraltet", o.stale, "refresh", o.stale ? "yellow" : "green", "neu analysieren", "bpm-tab-scan")
    + "</div>"
    + `<div class="text-secondary small mt-3">Scan vom ${_escapeHtml(_bpmTime(o.scanned_at))} · analysiert: ${_escapeHtml(String(o.analysed))}, davon ${_escapeHtml(String(o.analysis_ok))} sicher ·
       ${_escapeHtml(rest)} · Engine: ${_escapeHtml(o.engine)}</div>`;
  _bautoSync();
}

function _bovCount(id, n, label) {
  const el = _bpmEl(id);
  el.classList.toggle("d-none", !n);
  el.innerHTML = n ? `${_escapeHtml(String(n))}<span class="visually-hidden"> ${_escapeHtml(label)}</span>` : "";
}

function _bovRenderCounts() {
  const g = (_bpm.preview && _bpm.preview.groups) || {};
  _bovCount("bpm-count-preview", (g.ready || 0) + (g.review || 0) + (g.disagreement || 0) + (g.failed || 0), "offene Tracks");
  _bovCount("bpm-count-audit", _bov.steps ? _bov.steps.open_conflicts : 0, "Widersprüche zur Referenz");
}

function _bpmRenderScanInfo() {
  const el = _bpmEl("bpm-scan-result");
  const o = _bpm.overview;
  if (!o.scanned) {
    el.innerHTML = '<span class="text-secondary">Noch kein Scan durchgeführt.</span>';
    _bpmEl("bpm-stale-content").innerHTML = "";
    return;
  }
  const item = (title, value) => `<div class="datagrid-item"><div class="datagrid-title">${_escapeHtml(title)}</div><div class="datagrid-content">${_escapeHtml(String(value))}</div></div>`;
  el.innerHTML = `<div class="datagrid">${item("Stand", _bpmTime(o.scanned_at))}${item("Tracks", o.tracks_total)}${item("Gültiger BPM", o.with_bpm)}
    ${item("Fehlend", o.missing)}${item("Ungültig", o.invalid)}${item("Nicht lesbar", o.unreadable)}</div>`;
  _bpmEl("bpm-stale-content").innerHTML = o.stale ? `<div class="alert alert-warning mb-0" role="status">${ccIcon("alert", "alert-icon")}<div>
      <div class="mb-2"><strong>${_escapeHtml(String(o.stale))}</strong> ${o.stale === 1 ? "Analyse passt" : "Analysen passen"} nicht mehr zur Datei, weil sich diese geändert hat oder die Analyse neuer ist.
        Betroffene Tags fehlen in der Tag-Prüfung.</div>
      <button type="button" class="btn btn-sm" id="bpm-analyze-stale-btn">Veraltete neu analysieren (${_escapeHtml(String(o.stale))})</button></div></div>` : "";
}

// Der offene Reiter steht in der Adresse und bleibt so beim Neuladen erhalten.
function _bovBindTabs() {
  document.querySelectorAll('a[href^="#bpm-tab-"]').forEach((link) => {
    link.addEventListener("shown.bs.tab", () => window.history?.replaceState(null, "", link.getAttribute("href")));
  });
  const id = (window.location?.hash || "").slice(1);
  if (!/^bpm-tab-[a-z]+$/.test(id) || !document.getElementById(id)) return;
  // Tabler öffnet den Reiter aus der Adresse schon vor diesen Skripten. show() meldet dann nichts mehr,
  // und der Inhalt würde nie geladen; deshalb das Ereignis selbst auslösen.
  const link = document.querySelector(`a[href="#${id}"]`);
  if (link?.classList.contains("active")) link.dispatchEvent(new Event("shown.bs.tab")); else _bpmShowTab(id);
}

function _bovBind() {
  _bpmEl("bpm-overview-content").addEventListener("click", (ev) => {
    if (ev.target.closest(".bauto-start")) { _bautoRun(); return; }
    if (ev.target.closest(".bov-retry")) { _bovLoadSteps(); return; }
    const b = ev.target.closest(".bov-go");
    if (b) _bovGo(b.dataset.tab, b.dataset.filter);
  });
  _bpmEl("bpm-stale-content").addEventListener("click", (ev) => {
    if (ev.target.closest("#bpm-analyze-stale-btn")) _bpmStart("/analyze", { scope: "stale" }, "Analyse");
  });
  document.addEventListener("bpm:reviewed", _bovLoadSteps);
  _bovBindTabs();
}

document.addEventListener("DOMContentLoaded", _bovBind);
