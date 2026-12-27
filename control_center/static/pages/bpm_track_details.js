// Music Intelligence › BPM Analyzer › Track-Details
//
// Ein Seitenpanel zu einem Track: oben Ergebnis, Entscheidung und Belege (bpm_track_summary.js),
// darunter aufklappbar alle Messwerte: Kennzahlen, Tempoebenen, Kandidaten, Segmente, Herkunft.
// Es führt nur zusammen, was /preview, /reference/tracks und /tag-audit bereits liefern,
// und bewertet nichts selbst. Schreiben läuft über die vorhandenen Wege der Reiter und
// damit immer über das Freigabe-Panel (bpm_release.js).

// list: Tracks der Liste, aus der das Panel geöffnet wurde, in deren Reihenfolge.
// more: Messdetails aufgeklappt; bleibt beim Blättern so.
const _bdet = { id: null, back: null, next: null, list: [], errors: {}, more: false };

function _bdetEl(id) { return document.getElementById(id); }
function _bdetPanel() {
  const Offcanvas = window.tabler && window.tabler.Offcanvas;
  return Offcanvas ? Offcanvas.getOrCreateInstance(_bdetEl("bpm-details-panel")) : null;
}
const _bdetFind = (source) => ((source && source.rows) || []).find((r) => r.track_id === _bdet.id) || null;

// Die drei Quellen eines Tracks. reference gibt es nur für offene Tracks, audit nur für
// gültige Tags mit unsicherer Analyse.
function _bdetData() {
  const preview = _bdetFind(_bpm.preview), reference = _bdetFind(_bref.data), audit = _bdetFind(_baud.data);
  const row = preview || audit || reference;
  if (!row) return null;
  const tag = preview ? preview.existing_bpm : audit ? audit.tag_bpm : null;
  const valid = preview ? preview.existing_state === "VALID" : Boolean(audit);
  return { preview, reference, audit, row, tag, valid, analysis: (preview && preview.analysis) || (audit && audit.analysis) || null };
}

const _bdetText = (text) => `<div class="text-secondary">${text}</div>`;
function _bdetSection(key, title, body, tag = "h3") {
  return `<section class="mb-4" aria-labelledby="bpm-details-${key}"><${tag} class="h4 mb-2" id="bpm-details-${key}">${title}</${tag}>${body}</section>`;
}
function _bdetItem(title, value, note) {
  return `<div class="datagrid-item"><div class="datagrid-title">${title}</div><div class="datagrid-content"><strong>${value}</strong>
    <div class="small text-secondary">${note}</div></div></div>`;
}

// Kennzahlen
function _bdetMetrics(d) {
  const a = d.analysis;
  const q = (a && a.quality) || {};
  const verdict = (x) => (!x || x.value == null ? "nicht gemessen" : x.ok ? "Grenzwert eingehalten" : "Grenzwert verfehlt");
  const tagState = d.valid ? "gültig" : d.preview && d.preview.existing_state === "INVALID" ? "ungültig" : d.preview && d.preview.existing_state === "UNREADABLE" ? "nicht lesbar" : "fehlt";
  const proposal = d.preview ? d.preview.proposed_bpm : null;
  const grid = `<div class="datagrid">
    ${_bdetItem("Vorhandener Tag", _escapeHtml(_bpmNum(d.tag)), tagState)}
    ${_bdetItem("Vorschlag", _escapeHtml(_bpmNum(proposal)), proposal == null ? "kein eindeutiger Vorschlag" : "aus der Analyse")}
    ${_bdetItem("Feinmessung", _escapeHtml(_bpmNum(a && a.exact_bpm)), a && a.exact_bpm != null ? "über den ganzen Track eindeutig, Halb/Doppelt offen" : "kein eindeutiger Wert")}
    ${_bdetItem("Confidence", _escapeHtml(_bpmNum(a && a.confidence, 2)), verdict(q.confidence))}
    ${_bdetItem("Beat-CV", _escapeHtml(_bpmNum(a && a.beat_cv, 3)), verdict(q.beat_cv) + (q.beat_cv ? `, höchstens ${_escapeHtml(_bpmNum(q.beat_cv.limit, 2))}` : ""))}</div>`;
  if (!a || a.confidence == null || !q.confidence) return grid;
  return `${grid}<div class="mt-3" role="img" aria-label="Confidence ${_escapeHtml(_bpmNum(a.confidence, 2))} auf der Skala 0 bis ${_BPM_CONFIDENCE_MAX}, Schwelle ${_escapeHtml(_bpmNum(q.confidence.limit, 1))}">
      ${_bpmConfidenceBar(q.confidence)}
      <div class="d-flex small text-secondary mt-1"><span style="width: ${_bpmConfidencePct(q.confidence.limit)}%">0</span><span class="flex-fill">Schwelle ${_escapeHtml(_bpmNum(q.confidence.limit, 1))}</span><span>${_BPM_CONFIDENCE_MAX}</span></div></div>`;
}

const _bdetEstimator = (source) => (source === "primary" ? "Essentia" : "Percival");

// Tempoebenen
function _bdetLevels(d) {
  const a = d.analysis;
  if (!a) return _bdetText("Der Track ist noch nicht analysiert.");
  if (!a.levels) return _bdetText("Kein Hinweis auf Halb- oder Doppeltempo: Die Schätzer liegen nicht im Verhältnis 2:1.");
  const line = (name, l) => `<li class="list-group-item d-flex flex-wrap justify-content-between gap-2 px-0"><span><strong>${_escapeHtml(String(l.bpm))} BPM</strong>
      <span class="text-secondary ms-1">${name}</span></span><span class="small text-secondary">gemessen von ${_bdetEstimator(l.source)} (${_escapeHtml(_bpmNum(l.raw, 1))})${d.tag === l.bpm ? " · entspricht dem Tag" : ""}</span></li>`;
  return `<ul class="list-group list-group-flush">${line("hohe Ebene", a.levels.high)}${line("tiefe Ebene", a.levels.low)}</ul>`;
}

// Analyse-Kandidaten
function _bdetCandidates(d) {
  const a = d.analysis;
  if (!a) return _bdetText("Der Track ist noch nicht analysiert.");
  const reasons = (a.reasons || []).map((r) => `<li>${_escapeHtml(_bpmReasonText(r))}</li>`).join("");
  return `<div class="datagrid">${_bdetItem("Essentia (PRIMARY)", _escapeHtml(_bpmNum(a.raw_bpm, 1)), "Schätzer A")}
      ${_bdetItem("Percival", _escapeHtml(_bpmNum(a.secondary_bpm, 1)), "Schätzer B")}
      ${_bdetItem("Mögliche Werte", _escapeHtml((a.candidates || []).join(" · ") || "–"), "ganze BPM, wie im Tag gespeichert")}</div>
    ${reasons ? `<ul class="small mt-2 mb-0 ps-3">${reasons}</ul>` : ""}`;
}

// Referenz
function _bdetReference(d) {
  const key = d.valid ? "audit" : "reference";
  if (_bdet.errors[key]) return `<div class="text-danger mb-2">${ccIcon("alert", "me-1")}Referenzdaten nicht geladen.</div><button type="button" class="btn btn-sm bdet-retry">Erneut versuchen</button>`;
  if (!(d.valid ? _baud.loaded : _bref.loaded)) return '<span class="spinner-border spinner-border-sm me-2" aria-hidden="true"></span>Lädt …';
  if (d.audit) return _baudReferenceCell(d.audit);
  if (d.valid) return _bdetText("Referenzen vergleicht die Tag-Prüfung nur für Tags mit unsicherer Analyse. Dieser Track gehört nicht dazu.");
  const r = d.reference;
  if (!r || !r.assignment.candidates.length) return _bdetText("Für diesen Track gibt es keine Referenz.");
  const clear = r.assignment.confirmed ? `<button type="button" class="btn btn-sm bref-choose" data-act="clear" data-id="${_escapeHtml(r.track_id)}">Bestätigung zurücknehmen</button>` : "";
  return `<div class="mb-2">${_brefComparisonCell(r)}</div>${r.assignment.candidates.map((c) => _brefCandidateHtml(c, r)).join("")}${clear}`;
}

// Segmente: Schätzer-Konsistenz und Tempo-Stabilität sind zwei getrennte Aussagen.
function _bdetSegments(d) {
  const q = d.analysis && d.analysis.segment_quality;
  const s = (d.audit && d.audit.segments) || (q ? { status: q.status, segment_count: q.segment_count || 0, median_ratio: q.median_ratio,
    details_available: Array.isArray(q.segments), items: q.segments || [], tempo: null } : null);
  if (!s) return _bdetText("Für diesen Track gibt es keine Segmentanalyse.");
  const [kind, label] = _BAUD_SEGMENT[s.status] || ["neutral", s.status || "unbekannt"];
  const [tKind, tLabel] = s.tempo ? _BAUD_TEMPO[s.tempo.status] || ["neutral", s.tempo.status] : ["neutral", "Nicht bewertet"];
  const line = (name, question, badge) => `<div class="d-flex justify-content-between align-items-center gap-2 mb-2"><div><strong>${name}</strong>
      <div class="small text-secondary">${question}</div></div>${badge}</div>`;
  return line("Schätzer-Konsistenz", "Bleibt das Verhältnis der beiden Schätzer gleich?", ccStatusBadge(kind, label))
    + line("Tempo-Stabilität", s.tempo ? "Bleibt das Tempo über die Laufzeit gleich?" : "Bewertet die Tag-Prüfung nur für gültige Tags mit unsicherer Analyse.", ccStatusBadge(tKind, tLabel))
    + `<div class="small">${_baudSegmentBody(s)}</div>`;
}

// Entscheidung: dieselben Aktionen und Bedingungen wie in den Reitern. Der empfohlene Knopf ist gefüllt.
function _bdetDecision(d) {
  const p = d.preview;
  const parts = [];
  const button = (act, bpm, label, extra, first, pressed) => `<button type="button" class="btn ${first ? "btn-primary" : "btn-outline-primary"} bpm-act bdet-act" data-act="${act}" data-bpm="${_escapeHtml(String(bpm))}" ${pressed == null ? "" : `aria-pressed="${pressed}"`}
      ${parts.length < 9 ? `aria-keyshortcuts="${parts.length + 1}"` : ""}>${_escapeHtml(label)}${extra ? `<span class="${first ? "" : "text-secondary "}ms-1">(${_escapeHtml(extra)})</span>` : ""}</button>`;
  if (p && p.bulk_eligible) parts.push(button("ready", p.proposed_bpm, `${p.proposed_bpm} BPM prüfen …`, "Vorschlag"));
  else if (p && p.action === "REVIEW_REQUIRED") p.candidates.forEach((c) => parts.push(button("review", c, `${c} BPM prüfen …`, "Kandidat")));
  else if (p && p.issue_code === "BPM_DISAGREEMENT") parts.push(button("overwrite", p.proposed_bpm, `${p.proposed_bpm} BPM prüfen …`, "ersetzt den Tag"));
  if (d.reference && d.reference.reference_apply != null) parts.push(button("reference", d.reference.reference_apply, `${d.reference.reference_apply} BPM prüfen …`, "bestätigte Referenz"));
  if (d.audit) {
    const { state, bpm: best } = d.audit.verdict;
    const change = state === "CHANGE" && !d.audit.reviewed;
    const note = `<button type="button" class="btn ${d.audit.reviewed || change || state === "CONFIRMED" ? "" : "btn-primary "}bdet-act" data-act="note">${
      d.audit.reviewed ? "Markierung entfernen" : `${_escapeHtml(String(d.tag))} BPM ist richtig`}</button>`;
    if (!change) parts.push(note);
    [...(d.audit.options || [])].sort((x, y) => (y.bpm === best) - (x.bpm === best))
      .forEach((o) => {
        const pick = _bcor.picks.get(d.audit.track_id);
        const on = pick === o.bpm;
        parts.push(button("audit", o.bpm, _bcorPickLabel(o.bpm, on), _baudKind(d.audit, o), on || (pick == null && change && o.bpm === best), on));
      });
    if (change) parts.push(note);
  }
  const intro = parts.length && _bpm.busy ? "Ein Auftrag läuft. Danach lässt sich hier ein Wert wählen."
    : d.audit && (d.audit.options || []).length ? "Vormerken schreibt noch nichts und öffnet gleich den nächsten Titel. Am Ende bestätigen Sie alle Werte gemeinsam."
    : parts.length ? "Ein neuer Wert öffnet zuerst die Vorschau. Geschrieben wird erst nach Ihrer Bestätigung."
    : d.analysis && d.analysis.failed ? "Es gibt keinen verwertbaren Wert. Hier ist nichts freizugeben."
      : !d.analysis ? "Erst nach einer Analyse gibt es etwas zu entscheiden." : "Es ist keine Änderung nötig oder möglich.";
  const collect = p && p.action === "REVIEW_REQUIRED" && p.candidates.length
    ? `<div class="mb-3"><div class="subheader mb-1">Vormerken und später gemeinsam schreiben</div><div class="btn-list">${p.candidates.map((c) => _bcolButton(p, c)).join("")}</div></div>
       <div class="subheader mb-1">Sofort schreiben</div>` : "";
  const picked = d.audit ? _bcor.picks.size : 0;
  const review = picked ? `<button type="button" class="btn btn-sm mt-2 bpm-act bdet-act" data-act="picks">${picked} ${picked === 1 ? "Wert" : "Werte"} vorgemerkt: prüfen und schreiben …</button>` : "";
  return `${_brecDetails(p, d.reference)}${collect}<div class="btn-list">${parts.join("")}</div><div class="text-secondary small mt-2">${intro}</div>${review}`;
}

function _bdetRender() {
  const body = _bdetEl("bpm-details-body");
  const d = _bdetData();
  if (!d) { ccState.empty(body, "Track nicht gefunden", "Der Stand hat sich geändert. Bitte die Ansicht neu laden."); return; }
  _bdetEl("bpm-details-title").textContent = `${d.row.artist || "–"} – ${d.row.title || "–"}`;
  // Die Referenz eines Tags steht bei den Belegen; offene Tracks und Ladefehler brauchen Knöpfe dazu.
  const reference = d.audit && !_bdet.errors.audit ? "" : _bdetSection("reference", "Referenz", _bdetReference(d));
  const origin = d.audit ? _bdetSection("origin", "Herkunft des Tags", _baudOriginCell(d.audit), "h4") : "";
  body.innerHTML = `<div class="text-secondary small text-break mb-2">${_escapeHtml(d.row.album || "–")}</div>`
    + _bsumHero(d)
    + _bdetSection("decision", "Entscheidung", _bdetDecision(d))
    + _bsumEvidenceList(d) + reference
    + `<details class="card card-sm" id="bpm-details-more"${_bdet.more ? " open" : ""}><summary class="card-header cc-summary">Messdetails</summary><div class="card-body">`
    + _bdetSection("metrics", "Kennzahlen", _bdetMetrics(d), "h4")
    + _bdetSection("levels", "Tempoebenen", _bdetLevels(d), "h4")
    + _bdetSection("candidates", "Analyse-Kandidaten", _bdetCandidates(d), "h4")
    + _bdetSection("segments", "Segmentanalyse", _bdetSegments(d), "h4")
    + origin
    + `<div class="small text-secondary text-break">Datei: ${_escapeHtml(d.row.rel)}</div></div></details>`;
  _bdetRenderNav();
  _bpmApplyBusy();
}

// Nächster Track der Liste in einer Richtung (1 oder -1); inzwischen verschwundene werden übersprungen.
function _bdetNeighbour(dir) {
  const known = new Set([_bpm.preview, _bref.data, _baud.data].flatMap((s) => ((s && s.rows) || []).map((r) => r.track_id)));
  const at = _bdet.list.indexOf(_bdet.id);
  if (at < 0) return null;
  for (let i = at + dir; i >= 0 && i < _bdet.list.length; i += dir) if (known.has(_bdet.list[i])) return _bdet.list[i];
  return null;
}

function _bdetRenderNav() {
  const at = _bdet.list.indexOf(_bdet.id);
  _bdetEl("bpm-details-prev").disabled = !_bdetNeighbour(-1);
  _bdetEl("bpm-details-next").disabled = !_bdetNeighbour(1);
  _bdetEl("bpm-details-position").textContent = at < 0 ? "" : `Track ${at + 1} von ${_bdet.list.length}`;
}

function _bdetGo(dir) {
  const id = _bdetNeighbour(dir);
  if (!id || _bdet.next) return;
  _bdetOpen(id, _bdet.back, _bdet.list);
  _bdetKeepFocus(dir);
}

// Ein neu gezeichneter oder gesperrter Knopf gibt den Fokus an die Seite ab; er bleibt im Panel.
function _bdetKeepFocus(dir) {
  const active = document.activeElement;
  if (active && active !== document.body && !active.disabled) return;
  const [first, second] = [_bdetEl("bpm-details-next"), _bdetEl("bpm-details-prev")];
  const target = dir < 0 ? [second, first] : [first, second];
  (target.find((b) => !b.disabled) || _bdetEl("bpm-details-panel")).focus();
}

// Die gefilterte und sortierte Liste des Reiters, in dem der Titel angeklickt wurde.
function _bdetListOf(button) {
  const rows = button.closest("#bpm-ref-content") ? _brefFiltered()
    : button.closest("#bpm-audit-content") ? _baudFiltered() : _bpmVisibleRows(_bpmSections());
  return rows.map((r) => r.track_id);
}

// Lädt nur die Quelle nach, die für diesen Track zuständig ist und noch fehlt.
async function _bdetEnsure() {
  const id = _bdet.id;
  const d = _bdetData();
  if (!d) return;
  const [key, store, load] = d.valid ? ["audit", _baud, _baudLoad] : ["reference", _bref, _brefLoad];
  if (store.loaded) return;
  delete _bdet.errors[key];
  await load();
  if (!store.loaded) _bdet.errors[key] = true;
  if (_bdet.id === id) _bdetRender();
}

function _bdetOpen(id, back, list) {
  _bdet.id = id;
  _bdet.list = list || [];
  _bdet.back = back || ccRememberFocus();
  _bdet.errors = {};
  _bdetRender();
  _bdetEl("bpm-details-body").scrollTop = 0;
  _bdetPanel()?.show();
  return _bdetEnsure();
}

// Zwei offene Seitenpanels würden sich den Fokus streitig machen: Details erst schließen, dann die
// Freigabe öffnen. „Zurück“ in der Freigabe führt wieder hierher.
function _bdetHandOver(open, goOn = true) {
  const { id, back, list } = _bdet;
  const following = goOn && _bdetNeighbour(1);
  _bdet.next = () => {
    const reopen = () => _bdetOpen(id, back, list);
    _brelReturnTo(reopen, back, following && (() => _bdetOpen(following, back, list)));
    open();
    if (!_brel.current) { _brelReturnTo(null); reopen(); }
  };
  const panel = _bdetPanel();
  if (panel) panel.hide(); else _bdetHidden();
}

function _bdetHidden() {
  const { id, next, back } = _bdet;
  _bdet.next = null;
  _bdet.id = null;
  if (next) { next(); return; }
  // Nach dem Blättern gehört der Fokus zum zuletzt gezeigten Track, sofern er auf der Listenseite steht.
  const shown = [...document.querySelectorAll(".tab-pane.active .bpm-details-open")].find((b) => b.dataset.key === id);
  if (shown) shown.focus(); else back?.();
  if (document.activeElement === document.body) document.querySelector(_BDET_SEARCH)?.focus();
}

// Tastenkürzel öffnen und blättern nur. Bestätigt und geschrieben wird nie per Kürzel.
const _BDET_SEARCH = '.tab-pane.active input[type="search"]';
function _bdetKey(ev) {
  if (ev.ctrlKey || ev.metaKey || ev.altKey || ev.repeat || ev.target.closest?.("input, textarea, select, [contenteditable]")
    || document.querySelector(".modal.show")) return;
  const overlay = document.querySelector(".offcanvas.show");
  const key = ev.key.toLowerCase();
  if (!overlay) {
    const search = key === "/" && document.querySelector(_BDET_SEARCH);
    if (search) { ev.preventDefault(); search.focus(); }
    return;
  }
  if (overlay.id !== "bpm-details-panel" || _bdet.next) return;
  if (key === "n") _bdetGo(1);
  else if (key === "v") _bdetGo(-1);
  else if (/^[1-9]$/.test(key)) _bdetEl("bpm-details-body").querySelector(`[aria-keyshortcuts="${key}"]`)?.click();
}

async function _bdetAct(act, bpm) {
  const d = _bdetData();
  if (!d || _bpm.busy || _bdet.next) return;
  if (act === "note") {
    const id = _bdet.id;
    const mark = !d.audit.reviewed;
    const saved = await _bcorReview(d.audit, mark);
    // Nach dem Abhaken gleich zum nächsten Titel; „Voriger“ führt zurück, dort lässt sich der Vermerk entfernen.
    if (saved && mark && _bdet.id === id && _bdetNeighbour(1)) { _bdetGo(1); return; }
    if (_bdet.id === id) { _bdetRender(); _bdetEl("bpm-details-body").querySelector('[data-act="note"]')?.focus(); }
    return;
  }
  if (act === "audit") {
    if (_bcorToggle(d.audit.track_id, bpm) && _bdetNeighbour(1)) { _bdetGo(1); return; }
    _bdetRender();
    _bdetEl("bpm-details-body").querySelector(`[data-act="audit"][data-bpm="${bpm}"]`)?.focus();
    return;
  }
  if (act === "picks") { _bdetHandOver(_bcorOpenPicks, false); return; }
  const open = {
    ready: () => _bpmOpenApply("bulk", [{ row: d.preview, bpm }]),
    review: () => _bpmOpenApply("review", [{ row: d.preview, bpm }]),
    overwrite: () => _bpmOpenApply("overwrite", [{ row: d.preview, bpm }]),
    reference: () => _brefWrite([d.reference]),
  }[act];
  if (open) _bdetHandOver(open);
}

function _bdetBind() {
  document.addEventListener("click", (ev) => {
    const b = ev.target.closest?.(".bpm-details-open");
    if (b) _bdetOpen(b.dataset.key, null, _bdetListOf(b));
  });
  document.addEventListener("keydown", _bdetKey);
  _bdetEl("bpm-details-prev").addEventListener("click", () => _bdetGo(-1));
  _bdetEl("bpm-details-next").addEventListener("click", () => _bdetGo(1));
  _bdetEl("bpm-details-panel").addEventListener("hidden.bs.offcanvas", _bdetHidden);
  _bdetEl("bpm-details-body").addEventListener("click", async (ev) => {
    const b = ev.target.closest("button");
    if (!b || b.disabled) return;
    if (b.classList.contains("bdet-act")) { await _bdetAct(b.dataset.act, Number(b.dataset.bpm)); return; }
    if (b.classList.contains("bpm-review-pick")) { _bcolToggle(b.dataset.id, Number(b.dataset.bpm)); return; }
    if (b.classList.contains("bdet-retry")) { _bdet.errors = {}; _bdetRender(); await _bdetEnsure(); return; }
    if (!b.classList.contains("bref-choose")) return;
    const id = _bdet.id;
    await _brefLink(b.dataset.id, b.dataset.act, b.dataset.ref);
    if (_bdet.id !== id) return;
    _bdetRender();
    // Der angeklickte Knopf wurde neu gezeichnet; der Fokus bleibt im Referenz-Abschnitt.
    _bdetEl("bpm-details-body").querySelector(".bref-choose")?.focus();
  });
  // toggle steigt nicht auf, deshalb in der Einfangphase.
  _bdetEl("bpm-details-body").addEventListener("toggle", (ev) => {
    if (ev.target.id === "bpm-details-more") _bdet.more = ev.target.open;
  }, true);
  // Nach einem Job sind Vorschau und Tag-Prüfung neu geladen; ein offenes Panel zieht nach.
  document.addEventListener("bpm:job-state", () => {
    if (!_bdet.id) return;
    _bdetRender();
    if (!_bdet.next && !document.querySelector(".modal.show")) _bdetKeepFocus(1);
  });
}

_bdetBind();
