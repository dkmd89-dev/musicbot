// Music Intelligence › BPM Analyzer › Filter und Sortierung der Vorschau
//
// Suche, Abschnitt, Grund und Reihenfolge wirken nur auf die Anzeige der bereits geladenen
// Tracks (_bpm.preview in bpm_analyzer.js). Status, Kandidaten und Freigaberegeln kommen
// unverändert vom Server.

// Abschnitte der Vorschau in Anzeigereihenfolge, zugleich die Filterknöpfe.
const _BPM_GROUPS = [["ready", "Bereit"], ["review", "Unsicher"], ["disagreement", "Abweichung"],
  ["failed", "Fehlgeschlagen"], ["pending", "Nicht analysiert"]];
const _BPM_REASONS = {
  HALF_DOUBLE: "Halb-/Doppeltempo",
  ESTIMATORS_DISAGREE: "Schätzer uneinig",
  LOW_CONFIDENCE: "Niedrige Confidence",
  UNSTABLE_PULSE: "Unregelmäßiger Puls",
  IMPLAUSIBLE_VALUE: "Unplausibler Wert",
  SEGMENTS: "Segmente nicht stabil",
};

function _bpmReasonCodes(row) {
  const a = row.analysis || {};
  const codes = (a.reasons || []).map((r) => r.code);
  return a.segment_quality && a.segment_quality.status !== "STABLE" ? [...codes, "SEGMENTS"] : codes;
}

// Fehlende Werte stehen in jeder Richtung am Ende; ohne Auswahl gilt die Reihenfolge des Servers.
function _bpmSorted(rows) {
  const by = (get, dir) => (a, b) => {
    const [x, y] = [get(a), get(b)];
    if (x == null || y == null) return (x == null) - (y == null);
    return dir * (x - y);
  };
  const confidence = (r) => r.analysis && r.analysis.confidence;
  const name = (r) => `${r.artist || ""} ${r.title || ""}`;
  const order = {
    artist: (a, b) => name(a).localeCompare(name(b), "de", { sensitivity: "base", numeric: true }),
    "confidence-desc": by(confidence, -1),
    "confidence-asc": by(confidence, 1),
    "bpm-asc": by((r) => r.analysis && r.analysis.raw_bpm, 1),
  }[_bpm.sort];
  return order ? [...rows].sort(order) : rows;
}

// Tracks in der Reihenfolge der Anzeige, über alle Seiten; ein Track kann in zwei Abschnitten stehen.
function _bpmVisibleRows(s) {
  return [...new Set(_BPM_GROUPS.filter(([key]) => !_bpm.group || key === _bpm.group).flatMap(([key]) => s[key]))];
}

function _bpmRenderFilters(s) {
  const pills = _bpmEl("bpm-preview-pills");
  const focused = pills.contains?.(document.activeElement);
  const total = new Set(_BPM_GROUPS.flatMap(([key]) => s[key])).size;
  pills.innerHTML = [["", "Alle", total], ..._BPM_GROUPS.map(([key, label]) => [key, label, s[key].length])]
    .map(([key, label, n]) => `<button type="button" class="cc-list-pill${_bpm.group === key ? " active" : ""}" data-group="${key}"
      aria-pressed="${_bpm.group === key}">${_escapeHtml(label)} <strong>${n}</strong></button>`).join("");
  if (focused) pills.querySelector(".active")?.focus();
  // Die Anzahl je Grund zählt innerhalb von Suche und Abschnitt.
  const counts = {};
  _bpmVisibleRows(_bpmSections(true)).forEach((r) => new Set(_bpmReasonCodes(r)).forEach((c) => { counts[c] = (counts[c] || 0) + 1; }));
  const select = _bpmEl("bpm-preview-reason");
  select.innerHTML = '<option value="">Alle Gründe</option>' + Object.entries(_BPM_REASONS)
    .filter(([code]) => counts[code] || code === _bpm.reason)
    .map(([code, label]) => `<option value="${code}">${_escapeHtml(label)} (${counts[code] || 0})</option>`).join("");
  select.value = _bpm.reason;
}

function _bpmResetFilters() {
  Object.assign(_bpm, { query: "", group: "", reason: "" });
  _bpmEl("bpm-search").value = "";
  _bpmFiltersChanged();
}

function _bpmFiltersChanged() {
  Object.keys(_bpm.pages).forEach((k) => { _bpm.pages[k] = 0; });
  if (_bpm.preview) { _bpmRenderPreview(); _bpmApplyBusy(); }
}

function _bpmBindFilters() {
  _bpmEl("bpm-search").addEventListener("input", (ev) => {
    _bpm.query = ev.target.value;
    _bpmFiltersChanged();
  });
  _bpmEl("bpm-preview-pills").addEventListener("click", (ev) => {
    const pill = ev.target.closest("[data-group]");
    if (pill) { _bpm.group = pill.dataset.group; _bpmFiltersChanged(); }
  });
  _bpmEl("bpm-preview-reason").addEventListener("change", (ev) => { _bpm.reason = ev.target.value; _bpmFiltersChanged(); });
  _bpmEl("bpm-preview-sort").addEventListener("change", (ev) => { _bpm.sort = ev.target.value; _bpmFiltersChanged(); });
}
