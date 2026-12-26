// Music Intelligence › BPM Analyzer › Tag-Prüfung
//
// Zeigt gültige BPM-Tags, deren Analyse unsicher ist (Confidence, Beat-Puls, Schätzer-Einigkeit
// oder Halb-/Doppeltempo), mit Prüfstufe, Referenz und Herkunft laut Journal.
//   Laden  GET /tag-audit   read-only
// Diese Seite ist rein lesend: sie bietet keine Freigabe, keine Korrektur und keinen Schreibzugriff
// und ruft keinen anderen Endpunkt auf. Eine Prüfstufe ist eine Information zur Reihenfolge einer
// manuellen Prüfung, kein Urteil über den richtigen Wert (siehe docs/music-intelligence/BPM_ANALYZER.md, Abschnitt 13).

const _BAUD_API = "/api/v1/music-intelligence/bpm/tag-audit";
const _BAUD_PAGE_SIZE = 25;

const _baud = { loaded: false, data: null, filter: "all", segment: "all", review: "open", query: "", page: 0, open: new Set() };

// Schätzer-Konsistenz (Verhältnis PRIMARY/PERCIVAL) und Tempo-Stabilität (BPM über die
// Laufzeit) sind zwei getrennte Aussagen und werden nie zusammengefasst.
const _BAUD_SEGMENT = {
  STABLE: ["ok", "Verhältnis stabil"], STABLE_WITH_OUTLIERS: ["neutral", "Verhältnis stabil, Ausreißer"],
  MULTI_CLUSTER: ["warn", "Verhältnis in Gruppen"], UNSTABLE: ["warn", "Verhältnis instabil"],
  INSUFFICIENT: ["neutral", "Zu wenige Segmente"], FAILED: ["error", "Fehlgeschlagen"],
};
const _BAUD_TEMPO = {
  TEMPO_STABLE: ["ok", "Tempo stabil"], TEMPO_STABLE_WITH_OUTLIERS: ["neutral", "Tempo stabil, Ausreißer"],
  TEMPO_VARIABLE: ["warn", "Tempo schwankt"], TEMPO_MULTI_CLUSTER: ["warn", "Mehrere Tempogruppen"],
  TEMPO_INSUFFICIENT: ["neutral", "Tempo nicht belegbar"], TEMPO_FAILED: ["error", "Tempo: fehlgeschlagen"],
};
const _BAUD_SEGMENT_STATE = {
  VALID: "gültig", OUT_OF_RANGE: "außerhalb 40–250 BPM", ERROR: "Fehler", TOO_SHORT: "zu kurz",
};

const _BAUD_LEVEL = {
  REFERENCE_CONFLICT: ["error", "Widerspruch zur Referenz", "Die eindeutige oder bestätigte Referenz passt nicht zum Tag."],
  TAG_OFF_ANALYSIS: ["warn", "Tag passt zu keinem Schätzer", "Weder Essentia noch Percival liegen in der Nähe des Tags."],
  LEVEL_UNCLEAR: ["warn", "Tempoebene offen", "Die Schätzer liegen im Verhältnis 2:1; ohne Referenz ist die Ebene nicht belegt."],
  REFERENCE_SUPPORTED: ["ok", "Referenz stützt den Tag", "Die eindeutige oder bestätigte Referenz stimmt mit dem Tag überein."],
  WEAK_QUALITY: ["neutral", "Schwache Analysequalität", "Die Schätzer stützen den Tag, die Analyse selbst ist aber nicht zuverlässig."],
};
const _BAUD_PRIORITY = { HIGH: "Hoch", MEDIUM: "Mittel", LOW: "Niedrig" };
const _BAUD_ORIGIN = {
  JOURNAL: ["ok", "Protokolliert"],
  JOURNAL_CHANGED: ["warn", "Protokolliert, später geändert"],
  UNJOURNALED: ["warn", "Nicht protokolliert"],
};
const _BAUD_RELATION = {
  MATCH: "stimmt überein", SMALL_DEVIATION: "geringe Abweichung", HALF_DOUBLE: "Halb-/Doppeltempo",
  OTHER_DEVIATION: "andere Abweichung",
};
const _BAUD_REF_STATUS = { CONFIRMED: "bestätigt", UNIQUE: "eindeutig, unbestätigt" };

function _baudEl(id) { return document.getElementById(id); }
function _baudNum(v, d) { return v == null ? "–" : Number(v).toFixed(d == null ? 1 : d); }

function _baudLevelBadge(level) {
  const [kind, label] = _BAUD_LEVEL[level] || ["neutral", level];
  return ccStatusBadge(kind, label);
}

function _baudReasonText(r) {
  switch (r.code) {
    case "IMPLAUSIBLE_VALUE": return "Wert außerhalb des plausiblen Bereichs";
    case "HALF_DOUBLE": return "Schätzer im Verhältnis 2:1";
    case "ESTIMATORS_DISAGREE": return `Schätzer uneinig (${_baudNum(r.value, 1)} %)`;
    case "LOW_CONFIDENCE": return `Confidence ${_baudNum(r.value, 2)} < ${_baudNum(r.limit, 1)}`;
    case "UNSTABLE_PULSE": return `Beat-CV ${_baudNum(r.value, 3)} > ${_baudNum(r.limit, 2)}`;
    default: return String(r.code);
  }
}

// anyLevel: ohne die Prüfstufe, für die Anzahl an den Filterknöpfen
function _baudFiltered(anyLevel) {
  const rows = (_baud.data && _baud.data.rows) || [];
  const q = _baud.query.trim().toLowerCase();
  return rows.filter((r) => (anyLevel || _baud.filter === "all" || r.audit_level === _baud.filter)
    && (_baud.review === "all" || (_baud.review === "reviewed") === Boolean(r.reviewed))
    && (_baud.segment === "all" || (r.segments ? r.segments.status : "NONE") === _baud.segment)
    && (!q || `${r.artist || ""} ${r.title || ""} ${r.album || ""} ${r.rel}`.toLowerCase().includes(q)));
}

function _baudTagCell(r) {
  const to = (rel) => (rel ? _BAUD_RELATION[rel] || rel : "nicht vergleichbar");
  const level = r.tag_level ? `<div class="small text-secondary">Tag auf der ${r.tag_level === "HIGH" ? "hohen" : "tiefen"} Ebene</div>` : "";
  return `<div><strong>${_escapeHtml(String(r.tag_bpm))}</strong> BPM</div>
    <div class="small text-secondary">Essentia: ${_escapeHtml(to(r.tag_vs_primary))}</div>
    <div class="small text-secondary">Percival: ${_escapeHtml(to(r.tag_vs_secondary))}</div>${level}`;
}

function _baudAnalysisCell(r) {
  const a = r.analysis;
  const reasons = a.reasons.length ? `<ul class="small mb-0 ps-3">${a.reasons.map((x) => `<li>${_escapeHtml(_baudReasonText(x))}</li>`).join("")}</ul>` : "";
  const levels = a.levels ? `<div class="small">Ebenen: ${_escapeHtml(String(a.levels.high.bpm))} / ${_escapeHtml(String(a.levels.low.bpm))} BPM</div>` : "";
  return `<div class="small">A ${_escapeHtml(_baudNum(a.raw_bpm))} · B ${_escapeHtml(_baudNum(a.secondary_bpm))}</div>${levels}${reasons}`;
}

function _baudReferenceCell(r) {
  const ref = r.reference;
  const rejected = ref.rejected ? `<div class="small text-secondary">${_escapeHtml(String(ref.rejected))} Treffer von Ihnen abgelehnt</div>` : "";
  if (ref.bpm == null) {
    return `<span class="text-secondary">${ref.status === "AMBIGUOUS" ? "mehrere mögliche Treffer" : "keine verwendbare Referenz"}</span>${rejected}`;
  }
  const rel = ref.tag_relation ? `<div class="small text-secondary">Tag: ${_escapeHtml(_BAUD_RELATION[ref.tag_relation] || ref.tag_relation)}</div>` : "";
  return `<div><strong>${_escapeHtml(_baudNum(ref.bpm))}</strong> BPM</div>
    <div class="small text-secondary">${_escapeHtml(_BAUD_REF_STATUS[ref.status] || ref.status)}</div>${rel}${rejected}`;
}

function _baudOriginCell(r) {
  const [kind, label] = _BAUD_ORIGIN[r.origin.state] || ["neutral", r.origin.state];
  const how = r.origin.source === "reference_match" ? "über bestätigte Referenz"
    : r.origin.source === "tag_audit" ? "in der Tag-Prüfung korrigiert"
    : r.origin.source === "tag_audit_bulk" ? "gesammelt in der Tag-Prüfung korrigiert"
    : r.origin.source === "undo" ? "durch Rückgängig wiederhergestellt"
    : r.origin.individually_confirmed ? "einzeln bestätigt" : r.origin.state === "UNJOURNALED" ? "" : "Sammelfreigabe";
  return ccStatusBadge(kind, label) + (how ? `<div class="small text-secondary">${_escapeHtml(how)}</div>` : "");
}

function _baudValue(v, digits) { return v == null ? "fehlt" : Number(v).toFixed(digits); }
function _baudClock(s) {
  if (s == null) return "fehlt";
  const sec = Math.round(Number(s));
  return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
}

const _BAUD_KIND = { LEVEL_HIGH: "hohe Ebene", LEVEL_LOW: "tiefe Ebene", REFERENCE: "Referenz" };

// Die Knöpfe bedient bpm_tag_correct.js; diese Datei bleibt ohne Schreibzugriff.
function _baudActions(r) {
  const apply = (r.options || []).map((o) => `<button type="button" class="btn btn-sm btn-outline-primary baud-apply"
      data-id="${_escapeHtml(r.track_id)}" data-bpm="${_escapeHtml(String(o.bpm))}">${_escapeHtml(String(o.bpm))} BPM übernehmen
      <span class="text-secondary ms-1">(${_escapeHtml(o.kinds.map((k) => _BAUD_KIND[k] || k).join(", "))})</span></button>`).join("");
  const done = r.reviewed ? ccStatusBadge("ok", "Geprüft") : "";
  const review = `<button type="button" class="btn btn-sm baud-review" data-id="${_escapeHtml(r.track_id)}"
      data-reviewed="${r.reviewed ? "false" : "true"}">${r.reviewed ? "Markierung entfernen" : "Tag ist richtig"}</button>`;
  return `<div class="d-flex flex-wrap gap-1 mt-1">${done}${apply}${review}</div>`;
}

function _baudSegmentCell(r) {
  const s = r.segments;
  if (!s) return '<span class="text-secondary small">keine Segmentdaten</span>';
  const [kind, label] = _BAUD_SEGMENT[s.status] || ["neutral", s.status];
  const [tKind, tLabel] = _BAUD_TEMPO[s.tempo.status] || ["neutral", s.tempo.status];
  const median = (e) => _baudValue(e ? e.median : null, 1);
  const open = _baud.open.has(r.track_id);
  const values = s.details_available
    ? `<div class="small">PRIMARY ${_escapeHtml(median(s.tempo.primary))} · PERCIVAL ${_escapeHtml(median(s.tempo.percival))}</div>`
    : '<div class="small text-secondary">Einzelwerte noch nicht gespeichert</div>';
  return `${values}<div>${ccStatusBadge(kind, label)} ${ccStatusBadge(tKind, tLabel)}</div>
    <button type="button" class="btn btn-sm btn-ghost-secondary mt-1 baud-toggle" data-id="${_escapeHtml(r.track_id)}"
      aria-expanded="${open ? "true" : "false"}">${open ? "Segmente ausblenden" : "Segmente anzeigen"}</button>`;
}

function _baudSpread(label, e) {
  if (!e || e.median == null) return "";
  const groups = e.groups.map((g) => `${g.count}× ${Number(g.bpm).toFixed(1)}`).join(", ");
  return `<div>${_escapeHtml(label)}: Median ${_escapeHtml(_baudValue(e.median, 1))} BPM, Spanne ${_escapeHtml(_baudValue(e.min, 1))}–${_escapeHtml(_baudValue(e.max, 1))}
    (${_escapeHtml(_baudValue(e.spread_pct, 1))} %), Gruppen: ${_escapeHtml(groups)}</div>`;
}

// Einzelwerte der Segmente; ohne s.tempo (Tempo-Stabilität nicht bewertet) entfällt deren Auswertung.
function _baudSegmentBody(s) {
  if (!s.details_available) {
    return `<div class="text-secondary">Für diese Analyse sind keine Einzelwerte gespeichert. Ein neuer Segmentlauf ergänzt sie.
      Schätzerverhältnis (Median): ${_escapeHtml(_baudValue(s.median_ratio, 4))} aus ${_escapeHtml(String(s.segment_count))} Segmenten.</div>`;
  }
  if (!s.items.length) return '<div class="text-secondary">Keine Segmente: Der Track ist kürzer als ein Analysefenster.</div>';
  const t = s.tempo;
  const valid = t ? t.valid_segments : s.items.filter((i) => i.status === "VALID").length;
  const rows = s.items.map((i) => `<tr><td>${_escapeHtml(String(i.index))}</td>
        <td class="text-nowrap">${_escapeHtml(_baudClock(i.start))}–${_escapeHtml(_baudClock(i.end))}</td>
        <td>${_escapeHtml(_baudValue(i.primary, 1))}</td><td>${_escapeHtml(_baudValue(i.percival, 1))}</td>
        <td>${_escapeHtml(_baudValue(i.ratio, 3))}</td><td>${_escapeHtml(_baudValue(i.confidence, 2))}</td>
        <td>${_escapeHtml(_baudValue(i.beat_cv, 3))}</td>
        <td>${ccStatusBadge(i.status === "VALID" ? "ok" : "warn", _BAUD_SEGMENT_STATE[i.status] || i.status)}</td></tr>`).join("");
  return `<div class="mb-2">Schätzerverhältnis (Median): ${_escapeHtml(_baudValue(s.median_ratio, 4))}
        · gültige Segmente: ${_escapeHtml(String(valid))} von ${_escapeHtml(String(t ? t.total_segments : s.items.length))}
        ${t ? _baudSpread("PRIMARY", t.primary) + _baudSpread("PERCIVAL", t.percival) : ""}</div>
      <div class="table-responsive"><table class="table table-sm table-vcenter mb-0"><thead><tr><th>Nr.</th><th>Zeit</th><th>PRIMARY</th>
        <th>PERCIVAL</th><th>Verhältnis</th><th>Confidence</th><th>Beat-CV</th><th>Status</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

function _baudSegmentDetails(r) {
  if (!r.segments || !_baud.open.has(r.track_id)) return "";
  return `<tr><td colspan="7" class="small">${_baudSegmentBody(r.segments)}</td></tr>`;
}

function _baudRenderPills() {
  const el = _baudEl("bpm-audit-pills");
  const focused = el.contains?.(document.activeElement);
  const rows = _baudFiltered(true);
  const levels = Object.entries(_BAUD_LEVEL).map(([key, [, label]]) => [key, label, rows.filter((r) => r.audit_level === key).length]);
  el.innerHTML = [["all", "Alle", rows.length], ...levels].map(([key, label, n]) => `<button type="button"
      class="cc-list-pill${_baud.filter === key ? " active" : ""}" data-level="${key}" aria-pressed="${_baud.filter === key}">${_escapeHtml(label)} <strong>${n}</strong></button>`).join("");
  if (focused) el.querySelector(".active")?.focus();
}

function _baudSetLevel(level) {
  _baud.filter = level;
  _baud.page = 0;
  if (_baud.loaded) _baudRenderRows();
}

function _baudRenderSummary() {
  const el = _baudEl("bpm-audit-summary");
  const d = _baud.data;
  if (!d.scanned) { el.innerHTML = ""; return; }
  const t = d.totals;
  const item = (title, value) => `<div class="datagrid-item"><div class="datagrid-title">${_escapeHtml(title)}</div><div class="datagrid-content">${_escapeHtml(String(value))}</div></div>`;
  el.innerHTML = `<div class="datagrid">${item("Gültige Tags", t.valid_tags)}${item("Davon sichere Analyse", t.analysis_ok)}${item("Geprüft (unsicher)", t.audited)}
    ${item("Nicht protokolliert", d.origins.UNJOURNALED || 0)}</div>${t.stale ? `<div class="text-secondary small mt-2">${_escapeHtml(String(t.stale))} weitere Tags fehlen hier, weil ihre Analyse veraltet ist.
      <button type="button" class="btn btn-link btn-sm p-0 align-baseline baud-stale">Zu „Scan &amp; Analyse“</button></div>` : ""}`;
}

function _baudRenderRows() {
  // Der Kasten für die Sammelübernahme gehört zu bpm_tag_correct.js.
  if (typeof _bcorRenderBulk === "function") _bcorRenderBulk();
  const el = _baudEl("bpm-audit-content");
  const d = _baud.data;
  if (!d.scanned) { ccState.empty(el, "Noch kein Scan", "Scannen Sie zuerst die Bibliothek."); return; }
  _baudRenderPills();
  const rows = _baudFiltered();
  if (!rows.length) {
    ccState.empty(el, "Keine Tracks", d.rows.length ? "0 Treffer: Kein Track passt zu Filter und Suche." : "Kein gültiger Tag hat eine unsichere Analyse.");
    return;
  }
  const pages = Math.max(1, Math.ceil(rows.length / _BAUD_PAGE_SIZE));
  if (_baud.page >= pages) _baud.page = pages - 1;
  const slice = rows.slice(_baud.page * _BAUD_PAGE_SIZE, (_baud.page + 1) * _BAUD_PAGE_SIZE);
  const body = slice.map((r) => `<tr>
      <td><button type="button" class="btn btn-link p-0 text-start text-wrap bpm-details-open" data-list-action="bpm-details"
        data-key="${_escapeHtml(r.track_id)}" title="Track-Details öffnen">${_escapeHtml(r.artist || "–")} – ${_escapeHtml(r.title || "–")}</button>
        <div class="text-secondary small text-truncate" title="${_escapeHtml(r.rel)}">${_escapeHtml(r.album || "–")} · ${_escapeHtml(r.rel)}</div></td>
      <td>${_baudTagCell(r)}${_baudActions(r)}</td>
      <td>${_baudAnalysisCell(r)}</td>
      <td>${_baudSegmentCell(r)}</td>
      <td class="d-none d-lg-table-cell">${_baudReferenceCell(r)}</td>
      <td class="d-none d-md-table-cell">${_baudOriginCell(r)}</td>
      <td>${_baudLevelBadge(r.audit_level)}<div class="small text-secondary">Priorität: ${_escapeHtml(_BAUD_PRIORITY[r.priority] || r.priority)}</div></td></tr>${_baudSegmentDetails(r)}`).join("");
  const pager = pages > 1 ? `<div class="d-flex align-items-center gap-2 p-2">
      <button type="button" class="btn btn-sm baud-page" data-dir="-1" ${_baud.page === 0 ? "disabled" : ""}>Zurück</button>
      <span class="small text-secondary">Seite ${_baud.page + 1} von ${pages} · ${rows.length} Tracks</span>
      <button type="button" class="btn btn-sm baud-page" data-dir="1" ${_baud.page >= pages - 1 ? "disabled" : ""}>Weiter</button></div>` : "";
  el.innerHTML = `<div class="small text-secondary mb-2">${rows.length} Treffer</div><div class="card"><div class="table-responsive"><table class="table card-table table-vcenter">
    <thead><tr><th>Track</th><th>Tag</th><th>Analyse (A Essentia, B Percival)</th><th>Segmente</th><th class="d-none d-lg-table-cell">Referenz</th><th class="d-none d-md-table-cell">Herkunft</th><th>Prüfstufe</th></tr></thead>
    <tbody>${body}</tbody></table></div>${pager}</div>`;
}

async function _baudLoad() {
  const sm = _baudEl("bpm-audit-summary");
  const ct = _baudEl("bpm-audit-content");
  if (!_baud.loaded) { ccState.loading(ct); }
  try {
    _baud.data = await ccApi("GET", _BAUD_API);
    _baud.loaded = true;
    _baudRenderSummary();
    _baudRenderRows();
  } catch (e) {
    sm.innerHTML = "";
    if (e.status === 403) { ccState.denied(ct); return; }
    ccState.error(ct, e.message, _baudLoad);
  }
}

function _baudBind() {
  const tab = document.querySelector('a[href="#bpm-tab-audit"]');
  if (tab) tab.addEventListener("shown.bs.tab", () => { if (!_baud.loaded) _baudLoad(); });
  _baudEl("bpm-reload-btn").addEventListener("click", () => { if (_baud.loaded) _baudLoad(); });
  // Nach einem Schreiblauf tragen korrigierte Tracks einen neuen Tag.
  document.addEventListener("bpm:apply-finished", () => { if (_baud.loaded) _baudLoad(); });
  _baudEl("bpm-audit-search").addEventListener("input", (ev) => {
    _baud.query = ev.target.value; _baud.page = 0;
    if (_baud.loaded) _baudRenderRows();
  });
  _baudEl("bpm-audit-pills").addEventListener("click", (ev) => {
    const pill = ev.target.closest("[data-level]");
    if (pill) _baudSetLevel(pill.dataset.level);
  });
  _baudEl("bpm-audit-summary").addEventListener("click", (ev) => { if (ev.target.closest(".baud-stale")) _bpmShowTab("bpm-tab-scan"); });
  _baudEl("bpm-audit-segment-filter").addEventListener("change", (ev) => {
    _baud.segment = ev.target.value; _baud.page = 0;
    if (_baud.loaded) _baudRenderRows();
  });
  _baudEl("bpm-audit-review-filter").addEventListener("change", (ev) => {
    _baud.review = ev.target.value; _baud.page = 0;
    if (_baud.loaded) _baudRenderRows();
  });
  _baudEl("bpm-audit-content").addEventListener("click", (ev) => {
    const btn = ev.target.closest(".baud-page");
    if (!btn) {
      const toggle = ev.target.closest(".baud-toggle");
      if (!toggle) return;
      const id = toggle.dataset.id;
      _baud.open.has(id) ? _baud.open.delete(id) : _baud.open.add(id);
      _baudRenderRows();
      return;
    }
    _baud.page = Math.max(0, _baud.page + Number(btn.dataset.dir));
    _baudRenderRows();
  });
}

_baudBind();
