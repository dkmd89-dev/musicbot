// Music Intelligence › BPM Analyzer › Tag-Prüfung
//
// Zeigt gültige BPM-Tags mit unsicherer Analyse, geordnet nach dem Urteil des Servers
// (services/bpm/tag_verdict.py): anderes Tempo empfohlen, plausibel, offen, automatisch bestätigt.
//   Laden  GET /tag-audit   read-only
// Diese Datei ist rein lesend: Sie übersetzt das Urteil in Text und ruft keinen anderen Endpunkt auf.
// Alle Messwerte stehen in den Track-Details (bpm_track_details.js).

const _BAUD_API = "/api/v1/music-intelligence/bpm/tag-audit";
const _BAUD_PAGE_SIZE = 25;

const _baud = { loaded: false, data: null, filter: "todo", query: "", page: 0 };

// Filterknöpfe in Reihenfolge der Arbeit. "todo" fasst alles zusammen, was noch offen ist.
const _BAUD_GROUP = {
  todo: "Alle offenen", CONFLICT: "Widerspruch zur Referenz", CHANGE: "Anderes Tempo empfohlen", PLAUSIBLE: "Plausibel",
  OPEN: "Selbst entscheiden", CONFIRMED: "Automatisch bestätigt", REVIEWED: "Von Ihnen geprüft",
};
const _BAUD_DONE = ["CONFIRMED", "REVIEWED"];
const _BAUD_VERDICT = { CONFIRMED: ["ok", "Tag bestätigt"], PLAUSIBLE: ["step", "Plausibel"], CHANGE: ["warn", "Anderes Tempo empfohlen"], OPEN: ["neutral", "Selbst entscheiden"] };

// basis -> [Kurzgrund für die Liste, Erklärung für die Track-Details]; {bpm} wird ersetzt.
const _BAUD_WHY = {
  REFERENCE: ["Referenz", "Die Referenz nennt {bpm} BPM."],
  REFERENCE_NEAR: ["Referenz weicht leicht ab", "Die Referenz liegt nah am Tag, stimmt aber nicht genau überein."],
  REFERENCE_CONFLICT: ["Referenz passt nicht", "Die Referenz nennt ein ganz anderes Tempo. Bitte die Zuordnung prüfen."],
  EXACT: ["Takt eindeutig", "Der Takt liegt bei {bpm} BPM. In diesem Bereich ist nur diese Zählweise üblich."],
  LEVEL_SLOW: ["langsame Zählweise üblich", "Bei diesem Takt ist die langsame Zählweise üblich."],
  LEVEL_FAST: ["schnelle Zählweise üblich", "Bei diesem Takt ist meist die schnelle Zählweise richtig, bei gut 7 von 10 Vergleichstiteln."],
  LEVEL_FAST_SEGMENTS: ["schnelle Zählweise, Abschnitte stützen sie", "Bei diesem Takt ist die schnelle Zählweise üblich, und die einzelnen Abschnitte stützen sie."],
  UNDECIDED: ["halb oder doppelt offen", "Der Takt passt. Ob er halb oder doppelt gezählt wird, lässt sich nicht messen."],
  NO_PULSE: ["Messungen uneinig", "Die Schätzer widersprechen sich. „Vorhandene Tags genau messen“ sucht im ganzen Tempobereich."],
  NO_BEAT: ["kein fester Takt messbar", "Auch die Suche im ganzen Tempobereich fand keinen eindeutigen Takt. Das ist typisch für Skits, Zwischenspiele und freies Tempo."],
  OTHER_PULSE: ["anderer Takt gemessen", "Die Messung fand einen anderen Takt als den im Tag. Dafür gibt es kaum Vergleichstitel, bitte vorher anhören."],
  IMPRECISE: ["wenige BPM daneben", "Genau gemessen liegt das Tempo bei {bpm} BPM, der Tag wenige BPM daneben."],
};

function _baudGroup(r) {
  if (r.reviewed) return "REVIEWED";
  if (r.open && r.audit_level === "REFERENCE_CONFLICT") return "CONFLICT";
  return r.verdict.state;
}
function _baudVerdictBadge(r) {
  const [kind, label] = r.reviewed ? ["ok", "Von Ihnen geprüft"] : _BAUD_VERDICT[r.verdict.state] || ["neutral", r.verdict.state];
  return ccStatusBadge(kind, label);
}
function _baudWhy(r, long) {
  const text = (_BAUD_WHY[r.verdict.basis] || [r.verdict.basis, r.verdict.basis])[long ? 1 : 0];
  return text.replace("{bpm}", r.verdict.bpm ?? "–");
}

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

// anyGroup: ohne den Filterknopf, für dessen Anzahl
function _baudFiltered(anyGroup) {
  const rows = (_baud.data && _baud.data.rows) || [];
  const q = _baud.query.trim().toLowerCase();
  return rows.filter((r) => (anyGroup || (_baud.filter === "todo" ? !_BAUD_DONE.includes(_baudGroup(r)) : _baudGroup(r) === _baud.filter))
    && (!q || `${r.artist || ""} ${r.title || ""} ${r.album || ""} ${r.rel}`.toLowerCase().includes(q)));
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

// Woher ein angebotener Wert stammt, in den Worten des Benutzers
function _baudKind(r, o) {
  const ratio = o.bpm / r.tag_bpm;
  const near = (x) => Math.abs(ratio / x - 1) <= 0.05;
  const counted = near(0.5) ? "halb gezählt" : near(2) ? "doppelt gezählt" : near(1) ? "genauer gemessen" : "anderer Takt";
  return o.kinds.map((k) => (k === "REFERENCE" ? "Referenz" : counted)).filter((t, i, all) => all.indexOf(t) === i).join(", ");
}

// Höchstens zwei Knöpfe je Zeile, der empfohlene zuerst; weitere Werte stehen in den Details.
// Die Knöpfe bedient bpm_tag_correct.js; diese Datei bleibt ohne Schreibzugriff.
function _baudActions(r) {
  const id = _escapeHtml(r.track_id);
  if (r.reviewed) return `<button type="button" class="btn btn-sm baud-review" data-id="${id}" data-reviewed="false">Markierung entfernen</button>`;
  const change = r.verdict.state === "CHANGE" ? `<button type="button" class="btn btn-sm btn-outline-primary bpm-act baud-apply" data-id="${id}"
      data-bpm="${_escapeHtml(String(r.verdict.bpm))}">${_escapeHtml(String(r.verdict.bpm))} BPM übernehmen</button>` : "";
  const keep = r.verdict.state === "CONFIRMED" ? "" : `<button type="button" class="btn btn-sm baud-review" data-id="${id}" data-reviewed="true">Tag ist richtig</button>`;
  return change + keep;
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

function _baudRenderPills() {
  const el = _baudEl("bpm-audit-pills");
  const focused = el.contains?.(document.activeElement);
  const groups = _baudFiltered(true).map(_baudGroup);
  const count = (key) => groups.filter((g) => (key === "todo" ? !_BAUD_DONE.includes(g) : g === key)).length;
  // Widersprüche gibt es selten; ohne sie entfällt der Knopf.
  el.innerHTML = Object.entries(_BAUD_GROUP).filter(([key]) => key !== "CONFLICT" || count(key) || _baud.filter === key)
    .map(([key, label]) => `<button type="button" class="cc-list-pill${_baud.filter === key ? " active" : ""}" data-group="${key}"
      aria-pressed="${_baud.filter === key}">${_escapeHtml(label)} <strong>${count(key)}</strong></button>`).join("");
  if (focused) el.querySelector(".active")?.focus();
}

function _baudSetGroup(group) {
  _baud.filter = group;
  _baud.page = 0;
  if (_baud.loaded) _baudRenderRows();
}

// Ein Balken sagt, wie viel erledigt ist; die Zahlen dahinter stehen an den Filterknöpfen.
function _baudRenderSummary() {
  const el = _baudEl("bpm-audit-summary");
  const d = _baud.data;
  if (!d.scanned) { el.innerHTML = ""; return; }
  const t = d.totals;
  const open = d.rows.filter((r) => r.open).length;
  const done = t.valid_tags - open - (t.stale || 0);
  el.innerHTML = `<div class="d-flex flex-wrap justify-content-between gap-2 mb-1"><strong>${done} von ${t.valid_tags} Tags erledigt</strong>
      <span class="text-secondary">${open ? `${open} offen` : "nichts offen"}</span></div>
    <progress class="progress progress-sm" value="${done}" max="${t.valid_tags || 1}" aria-label="Erledigte Tags"></progress>${t.stale ? `<div class="text-secondary small mt-2">${_escapeHtml(String(t.stale))} weitere Tags fehlen hier, weil ihre Analyse veraltet ist.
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
    ccState.empty(el, "Keine Tracks", !d.rows.length ? "Kein gültiger Tag hat eine unsichere Analyse."
      : _baud.filter === "todo" && !_baud.query ? "Alles erledigt. Kein Tag wartet auf Sie." : "Kein Track passt zu Filter und Suche.");
    return;
  }
  const pages = Math.max(1, Math.ceil(rows.length / _BAUD_PAGE_SIZE));
  if (_baud.page >= pages) _baud.page = pages - 1;
  const slice = rows.slice(_baud.page * _BAUD_PAGE_SIZE, (_baud.page + 1) * _BAUD_PAGE_SIZE);
  const tempo = (r) => (r.verdict.state === "CHANGE" && !r.reviewed
    ? `<span class="text-secondary">${_escapeHtml(String(r.tag_bpm))} →</span> <strong>${_escapeHtml(String(r.verdict.bpm))}</strong>`
    : `<strong>${_escapeHtml(String(r.tag_bpm))}</strong>`);
  const body = slice.map((r) => `<tr>
      <td><button type="button" class="btn btn-link p-0 text-start text-wrap bpm-details-open" data-list-action="bpm-details"
        data-key="${_escapeHtml(r.track_id)}" title="Track-Details öffnen">${_escapeHtml(r.title || "–")}</button>
        <div class="text-secondary small">${_escapeHtml(r.artist || "–")}</div></td>
      <td class="text-nowrap">${tempo(r)}</td>
      <td>${_baudVerdictBadge(r)}<div class="text-secondary small">${_escapeHtml(_baudWhy(r))}</div></td>
      <td><div class="btn-list justify-content-md-end">${_baudActions(r)}</div></td></tr>`).join("");
  const pager = pages > 1 ? `<div class="d-flex align-items-center gap-2 p-2">
      <button type="button" class="btn btn-sm baud-page" data-dir="-1" ${_baud.page === 0 ? "disabled" : ""}>Zurück</button>
      <span class="small text-secondary">Seite ${_baud.page + 1} von ${pages} · ${rows.length} Tracks</span>
      <button type="button" class="btn btn-sm baud-page" data-dir="1" ${_baud.page >= pages - 1 ? "disabled" : ""}>Weiter</button></div>` : "";
  el.innerHTML = `<div class="card"><table class="table card-table table-vcenter cc-bpm-verdicts">
    <thead><tr><th>Titel</th><th>BPM</th><th>Einschätzung</th><th></th></tr></thead><tbody>${body}</tbody></table>${pager}</div>`;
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
    const pill = ev.target.closest("[data-group]");
    if (pill) _baudSetGroup(pill.dataset.group);
  });
  _baudEl("bpm-audit-summary").addEventListener("click", (ev) => { if (ev.target.closest(".baud-stale")) _bpmShowTab("bpm-tab-scan"); });
  _baudEl("bpm-audit-content").addEventListener("click", (ev) => {
    const btn = ev.target.closest(".baud-page");
    if (!btn) return;
    _baud.page = Math.max(0, _baud.page + Number(btn.dataset.dir));
    _baudRenderRows();
  });
}

_baudBind();
