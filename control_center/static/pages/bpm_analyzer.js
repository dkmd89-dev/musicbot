// Music Intelligence › BPM Analyzer
//
// Strikte Trennung (siehe docs/music-intelligence/BPM_ANALYZER.md):
//   Scan     POST /scan      liest Tags, schreibt nichts
//   Analyse  POST /analyze   Subprozess, schreibt nichts
//   Vorschau GET  /preview   read-only
//   Apply    POST /apply     EINZIGE schreibende Aktion - nur nach ausdrücklicher
//                            Bestätigung im Freigabe-Panel, serverseitig validiert
// Das Frontend bearbeitet nie selbst Dateien oder Metadaten. Jobs laufen über die
// gemeinsame Job-API (/api/v1/jobs/{id}); Abbrechen einer Analyse löst nie ein
// Schreiben aus.

const _BPM_API = "/api/v1/music-intelligence/bpm";
const _BPM_PAGE_SIZE = 25;

const _bpm = {
  overview: null,
  preview: null,
  query: "",
  pages: { ready: 0, review: 0, disagreement: 0, failed: 0, pending: 0 },
  selReady: new Set(),
  selPending: new Set(),
  jobTimer: null,
  jobId: null,
  busy: false,
  pendingApply: null,
};

const _BPM_STATUS = {
  OK: ["ok", "Sicher"],
  LOW_CONFIDENCE: ["warn", "Unsicher"],
  HALF_DOUBLE_AMBIGUOUS: ["warn", "Half-/Double-Time?"],
  IMPLAUSIBLE: ["warn", "Unplausibel"],
  FAILED: ["error", "Fehlgeschlagen"],
};
const _BPM_ISSUE = {
  BPM_MISSING: "BPM fehlt",
  BPM_INVALID: "BPM ungültig",
  BPM_ANALYSIS_FAILED: "Analyse fehlgeschlagen",
  BPM_DISAGREEMENT: "Abweichung",
};
const _BPM_JOB_LABEL = { bpm_scan: "Scan", bpm_analyze: "Analyse", bpm_apply: "Schreiben" };

function _bpmEl(id) { return document.getElementById(id); }
function _bpmNum(v, digits) { return v == null ? "–" : (digits == null ? String(v) : Number(v).toFixed(digits)); }
function _bpmTime(iso) {
  if (!iso) return "unbekannt";
  const d = new Date(iso);
  return isNaN(d.getTime()) ? String(iso) : d.toLocaleString("de-DE");
}

function _bpmStatusBadge(analysis) {
  if (!analysis) return '<span class="text-secondary">nicht analysiert</span>';
  const q = analysis.segment_quality;
  if (analysis.status === "OK" && q && q.status !== "STABLE") {
    return ccStatusBadge("warn", "Segmentprüfung: " + q.status);
  }
  const [kind, label] = _BPM_STATUS[analysis.status] || ["neutral", analysis.status];
  return ccStatusBadge(kind, label);
}

// ── Details zur Unsicherheit (reine Darstellung; Status und Kandidaten bleiben maßgeblich) ──

function _bpmReasonText(r) {
  const v = r.value, lim = r.limit;
  switch (r.code) {
    case "IMPLAUSIBLE_VALUE": return "Der erkannte Wert liegt außerhalb des plausiblen Bereichs.";
    case "HALF_DOUBLE": return `Halb-/Doppeltempo möglich: Die beiden Schätzer liegen im Verhältnis 2:1 (${_bpmNum(v, 2)}).`;
    case "ESTIMATORS_DISAGREE": return `Die Schätzer sind uneinig: Abweichung ${_bpmNum(v, 1)} % (erlaubt bis ${_bpmNum(lim, 1)} %).`;
    case "LOW_CONFIDENCE": return `Niedrige Confidence: ${_bpmNum(v, 2)} (Mindestwert ${_bpmNum(lim, 1)}).`;
    case "UNSTABLE_PULSE": return `Unregelmäßiger Puls: Beat-CV ${_bpmNum(v, 3)} (höchstens ${_bpmNum(lim, 2)}).`;
    default: return String(r.code);
  }
}

function _bpmQualityBadge(label, q) {
  if (!q) return "";
  const kind = q.ok === true ? "ok" : q.ok === false ? "warn" : "neutral";
  const verdict = q.ok === true ? "ok" : q.ok === false ? "unzureichend" : "nicht gemessen";
  return `<span class="me-2">${_escapeHtml(label)} ${_escapeHtml(_bpmNum(q.value, label === "Beat-CV" ? 3 : 2))} ${ccStatusBadge(kind, verdict)}</span>`;
}

function _bpmDetails(a) {
  if (!a || (!a.reasons && !a.quality && !a.levels && !a.segment_quality)) return "";
  const reasons = (a.reasons || []).length
    ? `<ul class="mb-1 ps-3">${a.reasons.map((r) => `<li>${_escapeHtml(_bpmReasonText(r))}</li>`).join("")}</ul>` : "";
  const levels = a.levels
    ? `<div class="mb-1">Hohe Ebene <strong>${_escapeHtml(String(a.levels.high.bpm))}</strong> BPM (Schätzer ${a.levels.high.source === "primary" ? "A" : "B"})
        · Tiefe Ebene <strong>${_escapeHtml(String(a.levels.low.bpm))}</strong> BPM (Schätzer ${a.levels.low.source === "primary" ? "A" : "B"})</div>` : "";
  const q = a.quality || {};
  const quality = `<div>${_bpmQualityBadge("Confidence", q.confidence)}${_bpmQualityBadge("Beat-CV", q.beat_cv)}</div>`;
  const sq = a.segment_quality;
  const segment = sq ? `<div class="mt-1">Segmentprüfung: <strong>${_escapeHtml(sq.status || "unbekannt")}</strong>
    · ${_escapeHtml(String(sq.segment_count || 0))} Segmente
    · Schätzerverhältnis (Median PRIMARY/PERCIVAL): ${_escapeHtml(_bpmNum(sq.median_ratio, 4))}
    · größte Gruppe: ${_escapeHtml(String(Math.round((sq.largest_cluster_share || 0) * 100)))} %</div>` : "";
  return `<div class="small mt-1 bpm-details">${reasons}${levels}${quality}${segment}</div>`;
}

function _bpmTrackCell(row) {
  return `<div>${_escapeHtml(row.artist || "–")} – ${_escapeHtml(row.title || "–")}</div>`
    + `<div class="text-secondary small text-truncate" title="${_escapeHtml(row.rel)}">${_escapeHtml(row.album || "–")} · ${_escapeHtml(row.rel)}</div>`;
}

// ── Laden ────────────────────────────────────────────────────────────

async function _bpmLoadAll() {
  const ov = _bpmEl("bpm-overview-content");
  const pv = _bpmEl("bpm-preview-content");
  if (!_bpm.overview) { ccState.loading(ov); ccState.loading(pv); }
  try {
    const [overview, preview] = await Promise.all([
      ccApi("GET", `${_BPM_API}/overview`), ccApi("GET", `${_BPM_API}/preview`),
    ]);
    _bpm.overview = overview;
    _bpm.preview = preview;
    _bpm.selReady = new Set([..._bpm.selReady].filter((id) => preview.rows.some((r) => r.track_id === id && r.bulk_eligible)));
    _bpm.selPending = new Set([..._bpm.selPending].filter((id) => preview.rows.some((r) => r.track_id === id)));
    _bpmRenderAll();
  } catch (e) {
    const handler = e.status === 403 ? () => { ccState.denied(ov); ccState.denied(pv); }
      : () => { ccState.error(ov, e.message, _bpmLoadAll); ccState.error(pv, e.message, _bpmLoadAll); };
    handler();
  }
}

function _bpmRenderAll() {
  _bpmRenderEngine();
  _bpmRenderOverview();
  _bpmRenderScanInfo();
  _bpmRenderPreview();
  _bpmApplyBusy();
}

function _bpmApplyBusy() {
  const o = _bpm.overview || {};
  const noScan = !o.scanned;
  const noEngine = o.engine_available === false;
  _bpmEl("bpm-scan-btn").disabled = _bpm.busy || !!o.analysis_running;
  _bpmEl("bpm-analyze-all-btn").disabled = _bpm.busy || noScan || noEngine;
  _bpmEl("bpm-analyze-selected-btn").disabled = _bpm.busy || noScan || noEngine || _bpm.selPending.size === 0;
  document.querySelectorAll(".bpm-act").forEach((b) => { b.disabled = _bpm.busy; });
}

function _bpmRenderEngine() {
  const el = _bpmEl("bpm-engine-alert");
  const o = _bpm.overview;
  el.innerHTML = o && o.engine_available === false
    ? `<div class="alert alert-warning mb-0" role="alert">${ccIcon("alert", "me-1")}Die BPM-Engine (Essentia) ist nicht installiert. Scan und Vorschau funktionieren, eine Analyse ist erst nach der Installation möglich.</div>`
    : "";
}

// ── Übersicht ────────────────────────────────────────────────────────

function _bpmKpi(label, value, icon, color, hint) {
  return `<div class="col-6 col-lg-3"><div class="card card-sm h-100"><div class="card-body"><div class="row align-items-center g-3">
    <div class="col-auto"><span class="avatar bg-${color}-lt">${ccIcon(icon)}</span></div>
    <div class="col min-w-0"><div class="subheader">${_escapeHtml(label)}</div>
    <div class="h2 mb-0">${_escapeHtml(String(value))}</div>
    <div class="text-secondary small text-truncate">${_escapeHtml(hint || "")}</div></div>
  </div></div></div></div>`;
}

function _bpmRenderOverview() {
  const el = _bpmEl("bpm-overview-content");
  const o = _bpm.overview;
  if (!o.scanned) {
    ccState.empty(el, "Noch kein Scan", "Scannen Sie die Bibliothek, um fehlende und ungültige BPM-Werte zu finden.",
      '<button type="button" class="btn btn-primary bpm-go-scan">Zum Scan</button>');
    el.querySelector(".bpm-go-scan")?.addEventListener("click", () => _bpmShowTab("bpm-tab-scan"));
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
  el.innerHTML = progress + '<div class="row row-cards">'
    + _bpmKpi("Tracks gesamt", o.tracks_total, "music", "teal", `Scan vom ${_bpmTime(o.scanned_at)}`)
    + _bpmKpi("Mit BPM", o.with_bpm, "check", "green", "gültiger Wert vorhanden")
    + _bpmKpi("BPM fehlt", o.missing, "alert", "yellow", "kein tmpo-Atom")
    + _bpmKpi("BPM ungültig", o.invalid, "alert", "red", "Wert außerhalb 30–300 o. a.")
    + _bpmKpi("Analysiert", o.analysed, "metronome", "teal", `${o.analysis_ok} sicher`)
    + _bpmKpi("Unsicher", o.uncertain, "info", "yellow", "manuelle Prüfung")
    + _bpmKpi("Fehlgeschlagen", o.failed, "x", "red", "Datei nicht analysierbar")
    + _bpmKpi("Abweichungen", o.disagreements, "tag", "purple", "vorhandener Wert weicht ab")
    + "</div>"
    + `<div class="text-secondary small mt-3">Noch nicht analysiert: ${_escapeHtml(String(o.pending))} ·
       veraltete Analysen: ${_escapeHtml(String(o.stale))} · nicht lesbar: ${_escapeHtml(String(o.unreadable))} ·
       Engine: ${_escapeHtml(o.engine)}</div>`;
}

function _bpmRenderScanInfo() {
  const el = _bpmEl("bpm-scan-result");
  const o = _bpm.overview;
  if (!o.scanned) { el.innerHTML = '<span class="text-secondary">Noch kein Scan durchgeführt.</span>'; return; }
  el.innerHTML = `<div class="datagrid">
    <div class="datagrid-item"><div class="datagrid-title">Stand</div><div class="datagrid-content">${_escapeHtml(_bpmTime(o.scanned_at))}</div></div>
    <div class="datagrid-item"><div class="datagrid-title">Tracks</div><div class="datagrid-content">${_escapeHtml(String(o.tracks_total))}</div></div>
    <div class="datagrid-item"><div class="datagrid-title">Gültiger BPM</div><div class="datagrid-content">${_escapeHtml(String(o.with_bpm))}</div></div>
    <div class="datagrid-item"><div class="datagrid-title">Fehlend</div><div class="datagrid-content">${_escapeHtml(String(o.missing))}</div></div>
    <div class="datagrid-item"><div class="datagrid-title">Ungültig</div><div class="datagrid-content">${_escapeHtml(String(o.invalid))}</div></div>
    <div class="datagrid-item"><div class="datagrid-title">Nicht lesbar</div><div class="datagrid-content">${_escapeHtml(String(o.unreadable))}</div></div>
  </div>`;
}

// ── Vorschau & Freigabe ──────────────────────────────────────────────

function _bpmSections() {
  const q = _bpm.query.trim().toLowerCase();
  const rows = _bpm.preview.rows.filter((r) => !q
    || `${r.artist || ""} ${r.title || ""} ${r.album || ""} ${r.rel}`.toLowerCase().includes(q));
  return {
    ready: rows.filter((r) => r.bulk_eligible),
    review: rows.filter((r) => r.action === "REVIEW_REQUIRED"),
    disagreement: rows.filter((r) => r.issue_code === "BPM_DISAGREEMENT"),
    failed: rows.filter((r) => r.issue_code === "BPM_ANALYSIS_FAILED"
      || (r.analysis && r.analysis.status === "IMPLAUSIBLE" && r.issue_code)),
    pending: rows.filter((r) => r.cache_state !== "CURRENT" && r.existing_state !== "UNREADABLE"
      && r.existing_state !== "VALID"),
  };
}

function _bpmPager(key, total) {
  const pages = Math.max(1, Math.ceil(total / _BPM_PAGE_SIZE));
  if (_bpm.pages[key] >= pages) _bpm.pages[key] = pages - 1;
  if (pages <= 1) return "";
  const p = _bpm.pages[key];
  return `<div class="d-flex align-items-center gap-2 p-2">
    <button type="button" class="btn btn-sm bpm-page" data-key="${key}" data-dir="-1" ${p === 0 ? "disabled" : ""}>Zurück</button>
    <span class="small text-secondary">Seite ${p + 1} von ${pages} · ${total} Tracks</span>
    <button type="button" class="btn btn-sm bpm-page" data-key="${key}" data-dir="1" ${p >= pages - 1 ? "disabled" : ""}>Weiter</button></div>`;
}

function _bpmSlice(key, rows) {
  return rows.slice(_bpm.pages[key] * _BPM_PAGE_SIZE, (_bpm.pages[key] + 1) * _BPM_PAGE_SIZE);
}

function _bpmCard(title, subtitle, actionsHtml, bodyHtml) {
  return `<div class="card mb-3"><div class="card-header"><div>
      <h3 class="card-title mb-0">${_escapeHtml(title)}</h3>
      <div class="text-secondary small">${_escapeHtml(subtitle)}</div></div>
      <div class="card-actions btn-list">${actionsHtml || ""}</div></div>${bodyHtml}</div>`;
}

function _bpmTable(head, bodyRows) {
  return `<div class="table-responsive"><table class="table card-table table-vcenter">
    <thead><tr>${head}</tr></thead><tbody>${bodyRows}</tbody></table></div>`;
}

function _bpmReadySection(rows) {
  const slice = _bpmSlice("ready", rows);
  const body = slice.map((r) => `<tr>
      <td><input type="checkbox" class="form-check-input bpm-sel-ready" data-id="${_escapeHtml(r.track_id)}"
           aria-label="${_escapeHtml((r.artist || "") + " – " + (r.title || ""))} auswählen" ${_bpm.selReady.has(r.track_id) ? "checked" : ""}></td>
      <td>${_bpmTrackCell(r)}</td>
      <td class="d-none d-md-table-cell">${_escapeHtml(_BPM_ISSUE[r.issue_code] || "")}</td>
      <td>${r.existing_bpm == null ? "–" : _escapeHtml(String(r.existing_bpm))}</td>
      <td><strong>${_escapeHtml(String(r.proposed_bpm))}</strong></td>
      <td class="d-none d-md-table-cell">${_escapeHtml(_bpmNum(r.analysis && r.analysis.confidence, 2))}</td>
      <td>${_bpmStatusBadge(r.analysis)}</td></tr>`).join("");
  const head = '<th></th><th>Track</th><th class="d-none d-md-table-cell">Befund</th><th>Bisher</th><th>Neu</th><th class="d-none d-md-table-cell">Confidence</th><th>Status</th>';
  const actions = `<button type="button" class="btn btn-sm bpm-act" id="bpm-ready-all">Alle ${rows.length} auswählen</button>
    <button type="button" class="btn btn-sm bpm-act" id="bpm-ready-none">Keine</button>
    <button type="button" class="btn btn-primary btn-sm bpm-act" id="bpm-ready-apply" ${_bpm.selReady.size ? "" : "disabled"}>${ccIcon("check", "me-1")}Auswahl freigeben (${_bpm.selReady.size})</button>`;
  return _bpmCard("Bereit zur Freigabe",
    "Eindeutige Ergebnisse für Tracks ohne gültigen BPM-Wert. Nichts ist vorausgewählt.",
    actions, _bpmTable(head, body) + _bpmPager("ready", rows.length));
}

function _bpmReviewSection(rows) {
  const slice = _bpmSlice("review", rows);
  const body = slice.map((r) => {
    const a = r.analysis || {};
    const buttons = (r.candidates || []).map((c) => `<button type="button" class="btn btn-sm bpm-act bpm-review-pick"
        data-id="${_escapeHtml(r.track_id)}" data-bpm="${_escapeHtml(String(c))}">${_escapeHtml(String(c))} BPM</button>`).join(" ");
    return `<tr><td>${_bpmTrackCell(r)}</td>
      <td>${_bpmStatusBadge(r.analysis)}</td>
      <td class="d-none d-md-table-cell">${_escapeHtml(_bpmNum(a.raw_bpm, 1))} / ${_escapeHtml(_bpmNum(a.secondary_bpm, 1))}</td>
      <td class="d-none d-md-table-cell">${_escapeHtml(_bpmNum(a.confidence, 2))}</td>
      <td class="text-secondary small">${_escapeHtml(r.reason || "")}${_bpmDetails(a)}</td>
      <td class="text-nowrap"><div class="btn-list">${buttons}</div></td></tr>`;
  }).join("");
  const head = '<th>Track</th><th>Status</th><th class="d-none d-md-table-cell">Schätzer A / B</th><th class="d-none d-md-table-cell">Confidence</th><th>Hinweis</th><th>Wert wählen</th>';
  return _bpmCard("Unsicher – manuelle Prüfung",
    "Half-/Double-Time oder geringe Zuverlässigkeit. Nie in der Sammelfreigabe; jeder Track wird einzeln bestätigt.",
    "", _bpmTable(head, body) + _bpmPager("review", rows.length));
}

function _bpmDisagreementSection(rows) {
  const slice = _bpmSlice("disagreement", rows);
  const body = slice.map((r) => `<tr><td>${_bpmTrackCell(r)}</td>
      <td>${_escapeHtml(String(r.existing_bpm))}</td><td><strong>${_escapeHtml(String(r.proposed_bpm))}</strong></td>
      <td class="d-none d-md-table-cell">${_escapeHtml(_bpmNum(r.analysis && r.analysis.confidence, 2))}</td>
      <td class="text-secondary small">${_escapeHtml(r.reason || "")}</td>
      <td class="text-end"><button type="button" class="btn btn-sm btn-outline-danger bpm-act bpm-overwrite"
          data-id="${_escapeHtml(r.track_id)}">Überschreiben …</button></td></tr>`).join("");
  const head = '<th>Track</th><th>Vorhanden</th><th>Analysiert</th><th class="d-none d-md-table-cell">Confidence</th><th>Begründung</th><th></th>';
  return _bpmCard("Abweichungen (BPM_DISAGREEMENT)",
    "Der vorhandene Wert ist gültig, die Analyse weicht ab. Es wird nichts automatisch übernommen; Überschreiben nur einzeln und mit Bestätigung.",
    "", _bpmTable(head, body) + _bpmPager("disagreement", rows.length));
}

function _bpmFailedSection(rows) {
  const slice = _bpmSlice("failed", rows);
  const body = slice.map((r) => `<tr><td>${_bpmTrackCell(r)}</td><td>${_bpmStatusBadge(r.analysis)}</td>
      <td class="text-secondary small">${_escapeHtml((r.analysis && (r.analysis.error || r.analysis.reason)) || r.reason || "")}</td></tr>`).join("");
  return _bpmCard("Fehlgeschlagen oder unplausibel",
    "Für diese Tracks gibt es keinen verwertbaren Wert. Es wird nichts geschrieben.",
    "", _bpmTable("<th>Track</th><th>Status</th><th>Grund</th>", body) + _bpmPager("failed", rows.length));
}

function _bpmPendingSection(rows) {
  const slice = _bpmSlice("pending", rows);
  const body = slice.map((r) => `<tr>
      <td><input type="checkbox" class="form-check-input bpm-sel-pending" data-id="${_escapeHtml(r.track_id)}"
           aria-label="${_escapeHtml((r.artist || "") + " – " + (r.title || ""))} auswählen" ${_bpm.selPending.has(r.track_id) ? "checked" : ""}></td>
      <td>${_bpmTrackCell(r)}</td>
      <td>${_escapeHtml(_BPM_ISSUE[r.issue_code] || "")}</td>
      <td>${r.cache_state === "STALE" ? ccStatusBadge("warn", "Analyse veraltet") : '<span class="text-secondary">nicht analysiert</span>'}</td>
      <td class="text-end"><button type="button" class="btn btn-sm btn-icon btn-ghost-secondary bpm-act bpm-analyze-one"
          data-id="${_escapeHtml(r.track_id)}" title="Diesen Track analysieren" aria-label="Diesen Track analysieren">${ccIcon("metronome")}</button></td></tr>`).join("");
  const head = '<th></th><th>Track</th><th>Befund</th><th>Analyse</th><th></th>';
  const actions = `<button type="button" class="btn btn-sm bpm-act" id="bpm-pending-page">Seite auswählen</button>
    <button type="button" class="btn btn-sm bpm-act" id="bpm-pending-none">Keine</button>`;
  return _bpmCard("Noch nicht analysiert",
    "Tracks ohne gültigen BPM-Wert und ohne aktuelle Analyse.",
    actions, _bpmTable(head, body) + _bpmPager("pending", rows.length));
}

function _bpmRenderPreview() {
  const el = _bpmEl("bpm-preview-content");
  const pv = _bpm.preview;
  if (!pv.scanned) {
    ccState.empty(el, "Noch kein Scan", "Scannen Sie zuerst die Bibliothek.");
    return;
  }
  const s = _bpmSections();
  const parts = [];
  if (s.ready.length) parts.push(_bpmReadySection(s.ready));
  if (s.review.length) parts.push(_bpmReviewSection(s.review));
  if (s.disagreement.length) parts.push(_bpmDisagreementSection(s.disagreement));
  if (s.failed.length) parts.push(_bpmFailedSection(s.failed));
  if (s.pending.length) parts.push(_bpmPendingSection(s.pending));
  if (!parts.length) {
    ccState.empty(el, "Nichts zu tun", _bpm.query ? "Keine Treffer für die Suche." : "Es gibt keine Tracks mit Handlungsbedarf.");
    return;
  }
  el.innerHTML = parts.join("");
}

// ── Freigabe-Panel (vollständige Vorschau vor jedem Schreiben) ────────

function _bpmOffcanvas() {
  const Offcanvas = window.tabler && window.tabler.Offcanvas;
  return Offcanvas ? Offcanvas.getOrCreateInstance(_bpmEl("bpm-apply-panel")) : null;
}

function _bpmOpenApply(kind, entries) {
  const o = _bpm.overview;
  _bpm.pendingApply = { kind, entries, scanId: o.scan_id };
  const title = { bulk: "Sammelfreigabe prüfen", review: "Unsicheres Ergebnis freigeben", overwrite: "Vorhandenen Wert überschreiben" }[kind];
  _bpmEl("bpm-apply-title").textContent = title;
  const rows = entries.map(({ row, bpm }) => `<tr>
      <td>${_bpmTrackCell(row)}</td>
      <td>${row.existing_bpm == null ? "–" : _escapeHtml(String(row.existing_bpm))}</td>
      <td><strong>${_escapeHtml(String(bpm))}</strong></td>
      <td class="d-none d-sm-table-cell">${_escapeHtml(_bpmNum(row.analysis && row.analysis.confidence, 2))}</td></tr>`).join("");
  let notice = '<p class="text-secondary">Vor jeder Änderung wird ein Backup außerhalb der Bibliothek angelegt. Es wird nur das Tempo-Atom geschrieben, das Audio wird nicht verändert.</p>';
  let confirmBox = "";
  if (kind === "review") {
    const a = entries[0].row.analysis || {};
    notice += `<div class="alert alert-warning" role="alert">${ccIcon("alert", "me-1")}${_escapeHtml(a.reason || "Das Ergebnis ist unsicher.")}${_bpmDetails(a)}</div>`;
    confirmBox = '<label class="form-check"><input type="checkbox" id="bpm-apply-check" class="form-check-input"><span class="form-check-label">Ich habe den Wert geprüft und übernehme ihn für diesen Track.</span></label>';
  } else if (kind === "overwrite") {
    const r = entries[0].row;
    notice += `<div class="alert alert-danger" role="alert">${ccIcon("alert", "me-1")}Der Track hat bereits einen gültigen BPM-Wert (<strong>${_escapeHtml(String(r.existing_bpm))}</strong>).
      Die Analyse ergibt <strong>${_escapeHtml(String(entries[0].bpm))}</strong>. Begründung: ${_escapeHtml(r.reason || "")}</div>`;
    confirmBox = `<label class="form-check"><input type="checkbox" id="bpm-apply-check" class="form-check-input"><span class="form-check-label">Ja, ${_escapeHtml(String(r.existing_bpm))} durch ${_escapeHtml(String(entries[0].bpm))} ersetzen.</span></label>`;
  } else {
    notice += `<p>${entries.length} Track${entries.length === 1 ? "" : "s"} ohne gültigen BPM-Wert erhalten den vorgeschlagenen Wert.</p>`;
  }
  _bpmEl("bpm-apply-body").innerHTML = notice
    + `<div class="table-responsive"><table class="table table-vcenter"><thead><tr><th>Track</th><th>Bisher</th><th>Neu</th><th class="d-none d-sm-table-cell">Confidence</th></tr></thead><tbody>${rows}</tbody></table></div>`
    + confirmBox;
  const btn = _bpmEl("bpm-apply-confirm");
  btn.className = "btn w-100 " + (kind === "overwrite" ? "btn-danger" : "btn-primary");
  btn.textContent = kind === "overwrite" ? "Weiter zur Bestätigung" : "BPM schreiben";
  btn.disabled = kind !== "bulk";
  _bpmEl("bpm-apply-check")?.addEventListener("change", (ev) => { btn.disabled = !ev.target.checked; });
  const oc = _bpmOffcanvas();
  if (oc) oc.show();
}

async function _bpmConfirmApply() {
  const p = _bpm.pendingApply;
  if (!p || _bpm.busy) return;
  // Sammelfreigabe darf nie einen vorhandenen gültigen Wert ersetzen; der Server
  // lehnt das ebenfalls ab, hier wird gar nicht erst gesendet.
  if (p.kind === "bulk" && p.entries.some(({ row }) => row.existing_state === "VALID")) {
    ccToast("error", "Sammelfreigabe nicht möglich", "Vorhandene gültige BPM-Werte werden nie gesammelt überschrieben.");
    return;
  }
  // Überschreiben: zweite, unabhängige Bestätigung (Dialog) unmittelbar vor dem
  // Start des Jobs. Die erste ist die Checkbox im Freigabe-Panel.
  if (p.kind === "overwrite") {
    const { row, bpm } = p.entries[0];
    const sure = await ccConfirm({
      title: "Vorhandenen BPM-Wert wirklich überschreiben?",
      text: `${row.artist || "–"} – ${row.title || "–"}: ${row.existing_bpm} BPM wird durch ${bpm} BPM ersetzt. Ein Backup wird angelegt.`,
      confirmLabel: `${bpm} BPM schreiben`, danger: true,
    });
    if (!sure || _bpm.busy) return;
  }
  const items = p.entries.map(({ row, bpm }) => ({
    track_id: row.track_id, new_bpm: bpm,
    individually_confirmed: p.kind !== "bulk",
    overwrite_confirmed: p.kind === "overwrite",
  }));
  _bpmOffcanvas()?.hide();
  _bpm.pendingApply = null;
  try {
    const job = await ccApi("POST", `${_BPM_API}/apply`, { scan_id: p.scanId, confirmed: true, items });
    _bpmTrackJob(job.job_id);
  } catch (e) {
    ccToast("error", "Schreiben nicht gestartet", e.message);
    if (e.status === 409) _bpmLoadAll();
  }
}

// ── Jobs ─────────────────────────────────────────────────────────────

function _bpmJobHtml(job) {
  const running = job.status === "PENDING" || job.status === "RUNNING";
  const label = _BPM_JOB_LABEL[job.kind] || job.kind;
  const pct = Math.round(job.progress || 0);
  let body = `<div class="d-flex justify-content-between align-items-center mb-2">
      <div><strong>${_escapeHtml(label)}</strong> ${ccStatusBadge(ccStatusKind(job.status), job.status)}</div>
      ${running && job.kind === "bpm_analyze" ? '<button type="button" class="btn btn-sm btn-ghost-danger" id="bpm-cancel-btn">Abbrechen</button>' : ""}</div>`;
  if (running) {
    body += `<div class="progress progress-sm mb-1"><div class="progress-bar bg-teal" style="width: ${pct}%" role="progressbar" aria-label="Fortschritt" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"></div></div>
      <div class="text-secondary small">${_escapeHtml(job.message || "")} · ${pct} %</div>`;
  } else if (job.error) {
    body += `<div class="text-danger">${ccIcon("alert", "me-1")}${_escapeHtml(job.error)}</div>`;
  }
  const r = job.result;
  if (!running && r && job.kind === "bpm_apply") {
    body += `<div>Geschrieben: <strong>${_escapeHtml(String(r.success))}</strong> · fehlgeschlagen: ${_escapeHtml(String(r.failed))}
      · übersprungen: ${_escapeHtml(String(r.skipped))}</div>`;
    if ((r.rejected || []).length) {
      body += '<ul class="mt-2 mb-0">' + r.rejected.map((x) => `<li>${_escapeHtml(x.rel || x.track_id)}: ${_escapeHtml(x.reason)}</li>`).join("") + "</ul>";
    }
    const bad = (r.tracks || []).filter((t) => t.status !== "SUCCESS");
    if (bad.length) {
      body += '<ul class="mt-2 mb-0">' + bad.map((t) => `<li>${_escapeHtml(t.file)}: ${_escapeHtml(t.status)}${t.error ? " – " + _escapeHtml(t.error) : ""}</li>`).join("") + "</ul>";
    }
  }
  return `<div class="card"><div class="card-body">${body}</div></div>`;
}

// Andere Reiter-Skripte erfahren so, dass ein Job begonnen oder geendet hat.
function _bpmAnnounce(name) {
  if (typeof document.dispatchEvent === "function") document.dispatchEvent(new CustomEvent(name));
}

function _bpmTrackJob(jobId) {
  _bpm.jobId = jobId;
  _bpm.busy = true;
  _bpmApplyBusy();
  _bpmAnnounce("bpm:job-state");
  if (_bpm.jobTimer) clearInterval(_bpm.jobTimer);
  const tick = async () => {
    try {
      const job = await ccApi("GET", `/api/v1/jobs/${encodeURIComponent(jobId)}`);
      _bpmEl("bpm-job-content").innerHTML = _bpmJobHtml(job);
      _bpmEl("bpm-cancel-btn")?.addEventListener("click", _bpmCancel);
      if (["SUCCEEDED", "FAILED", "CANCELLED"].includes(job.status)) {
        clearInterval(_bpm.jobTimer);
        _bpm.jobTimer = null;
        _bpm.busy = false;
        if (job.status === "SUCCEEDED") ccToast("ok", `${_BPM_JOB_LABEL[job.kind] || "Job"} abgeschlossen`);
        else if (job.status === "FAILED") ccToast("error", `${_BPM_JOB_LABEL[job.kind] || "Job"} fehlgeschlagen`, job.error || "");
        await _bpmLoadAll();
        _bpmLoadHistory();
        if (job.kind === "bpm_apply") _bpmAnnounce("bpm:apply-finished");
        _bpmAnnounce("bpm:job-state");
      } else if (job.kind === "bpm_analyze") {
        _bpm.overview = { ..._bpm.overview, analysis_running: true };
      }
    } catch (e) {
      clearInterval(_bpm.jobTimer);
      _bpm.jobTimer = null;
      _bpm.busy = false;
      _bpmApplyBusy();
      _bpmAnnounce("bpm:job-state");
      ccState.error(_bpmEl("bpm-job-content"), e.message);
    }
  };
  tick();
  _bpm.jobTimer = setInterval(tick, 1000);
}

async function _bpmCancel() {
  if (!_bpm.jobId) return;
  const ok = await ccConfirm({
    title: "Analyse abbrechen?",
    text: "Bereits berechnete Ergebnisse bleiben erhalten. Es wird nichts geschrieben.",
    confirmLabel: "Analyse abbrechen", danger: true,
  });
  if (!ok) return;
  try {
    await ccApi("POST", `/api/v1/jobs/${encodeURIComponent(_bpm.jobId)}/cancel`);
    ccToast("ok", "Abbruch angefordert");
  } catch (e) {
    ccToast("error", "Abbruch nicht möglich", e.message);
  }
}

async function _bpmStart(path, body, label) {
  if (_bpm.busy) return;
  try {
    const job = await ccApi("POST", `${_BPM_API}${path}`, body);
    _bpmTrackJob(job.job_id);
  } catch (e) {
    ccToast("error", `${label} nicht gestartet`, e.message);
  }
}

// ── Verlauf ──────────────────────────────────────────────────────────

async function _bpmLoadHistory() {
  const el = _bpmEl("bpm-history-content");
  try {
    const data = await ccApi("GET", `${_BPM_API}/history`);
    if (!data.runs.length) { ccState.empty(el, "Noch keine Schreibläufe", "Hier erscheinen alle BPM-Schreibläufe."); return; }
    const rows = data.runs.map((r) => `<tr><td>${_escapeHtml(_bpmTime(r.started_at))}</td>
      <td>${ccStatusBadge(ccStatusKind(r.status), r.status)}</td>
      <td>${_escapeHtml(r.triggered_by || "–")}</td>
      <td>${_escapeHtml(String((r.status_counts || {}).SUCCESS || 0))} geschrieben · ${_escapeHtml(String((r.status_counts || {}).FAILED || 0))} fehlgeschlagen · ${_escapeHtml(String(r.rejected || 0))} abgelehnt</td>
      <td class="text-secondary small text-truncate">${_escapeHtml((r.issue_codes || []).join(", "))}</td></tr>`).join("");
    el.innerHTML = _bpmTable("<th>Zeit</th><th>Ergebnis</th><th>Benutzer</th><th>Zähler</th><th>Befunde</th>", rows);
  } catch (e) {
    ccState.error(el, e.message, _bpmLoadHistory);
  }
}

// ── Ereignisse ───────────────────────────────────────────────────────

function _bpmShowTab(id) {
  const link = document.querySelector(`a[href="#${id}"]`);
  const Tab = window.tabler && window.tabler.Tab;
  if (link && Tab) Tab.getOrCreateInstance(link).show();
}

function _bpmRowById(id) {
  return _bpm.preview.rows.find((r) => r.track_id === id);
}

function _bpmBind() {
  _bpmEl("bpm-reload-btn").addEventListener("click", () => { _bpmLoadAll(); _bpmLoadHistory(); });
  _bpmEl("bpm-scan-btn").addEventListener("click", () => _bpmStart("/scan", undefined, "Scan"));
  _bpmEl("bpm-analyze-all-btn").addEventListener("click", () => _bpmStart("/analyze",
    { scope: "eligible", include_valid: _bpmEl("bpm-include-valid").checked }, "Analyse"));
  _bpmEl("bpm-analyze-selected-btn").addEventListener("click", () => _bpmStart("/analyze",
    { scope: "selected", track_ids: [..._bpm.selPending] }, "Analyse"));
  _bpmEl("bpm-search").addEventListener("input", (ev) => {
    _bpm.query = ev.target.value;
    Object.keys(_bpm.pages).forEach((k) => { _bpm.pages[k] = 0; });
    if (_bpm.preview) _bpmRenderPreview();
  });
  _bpmEl("bpm-apply-confirm").addEventListener("click", _bpmConfirmApply);

  const host = _bpmEl("bpm-preview-content");
  host.addEventListener("change", (ev) => {
    const t = ev.target;
    if (t.classList.contains("bpm-sel-ready")) {
      t.checked ? _bpm.selReady.add(t.dataset.id) : _bpm.selReady.delete(t.dataset.id);
      _bpmRenderPreview();
    } else if (t.classList.contains("bpm-sel-pending")) {
      t.checked ? _bpm.selPending.add(t.dataset.id) : _bpm.selPending.delete(t.dataset.id);
      _bpmApplyBusy();
    }
  });
  host.addEventListener("click", (ev) => {
    const b = ev.target.closest("button");
    if (!b || b.disabled) return;
    const s = _bpmSections();
    if (b.classList.contains("bpm-page")) {
      _bpm.pages[b.dataset.key] += Number(b.dataset.dir);
      _bpmRenderPreview();
    } else if (b.id === "bpm-ready-all") {
      s.ready.forEach((r) => _bpm.selReady.add(r.track_id)); _bpmRenderPreview();
    } else if (b.id === "bpm-ready-none") {
      _bpm.selReady.clear(); _bpmRenderPreview();
    } else if (b.id === "bpm-ready-apply") {
      const entries = s.ready.filter((r) => _bpm.selReady.has(r.track_id)).map((row) => ({ row, bpm: row.proposed_bpm }));
      if (entries.length) _bpmOpenApply("bulk", entries);
    } else if (b.classList.contains("bpm-review-pick")) {
      const row = _bpmRowById(b.dataset.id);
      if (row) _bpmOpenApply("review", [{ row, bpm: Number(b.dataset.bpm) }]);
    } else if (b.classList.contains("bpm-overwrite")) {
      const row = _bpmRowById(b.dataset.id);
      if (row) _bpmOpenApply("overwrite", [{ row, bpm: row.proposed_bpm }]);
    } else if (b.id === "bpm-pending-page") {
      _bpmSlice("pending", s.pending).forEach((r) => _bpm.selPending.add(r.track_id)); _bpmRenderPreview(); _bpmApplyBusy();
    } else if (b.id === "bpm-pending-none") {
      _bpm.selPending.clear(); _bpmRenderPreview(); _bpmApplyBusy();
    } else if (b.classList.contains("bpm-analyze-one")) {
      _bpmStart("/analyze", { scope: "selected", track_ids: [b.dataset.id] }, "Analyse");
    }
  });
}

async function _bpmResumeRunningJob() {
  try {
    const list = await ccApi("GET", "/api/v1/jobs");
    const active = (list.jobs || []).find((j) => (j.kind || "").startsWith("bpm_") && (j.status === "PENDING" || j.status === "RUNNING"));
    if (active) _bpmTrackJob(active.job_id);
  } catch (e) { /* kein Job-Zugriff: Seite funktioniert trotzdem */ }
}

async function initBpmPage() {
  const who = await checkAuth();
  if (!who) return;
  _bpmBind();
  await _bpmLoadAll();
  _bpmLoadHistory();
  _bpmResumeRunningJob();
}

initBpmPage();
