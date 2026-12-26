// Music Intelligence › BPM Analyzer › Referenz-Abgleich
//
// Zeigt die offenen Tracks neben externen BPM-Referenzwerten, die der Benutzer als
// CSV bereitstellt (siehe docs/music-intelligence/BPM_ANALYZER.md, Abschnitt Referenz-Abgleich).
//   Import   POST /reference/import/preview, danach /commit (nach Bestätigung)
//   Zuordnung POST /reference/link: Treffer bestätigen, ablehnen, zurücknehmen
// Diese Seite schreibt nie in die Bibliothek und löst nie das BPM-Schreiben aus; ein
// Referenzwert ist eine Information und kein Schreibwert. Es gibt keine Beatport-
// Netzwerkanbindung: alles beruht auf Daten, die der Benutzer selbst importiert.

const _BREF_API = "/api/v1/music-intelligence/bpm/reference";
const _BREF_PAGE_SIZE = 25;
const _BREF_MAX_CHARS = 5000000;

const _bref = { loaded: false, data: null, overview: null, filter: "all", query: "", page: 0, draft: null, busy: false };

const _BREF_RELATION = {
  MATCH: ["ok", "Übereinstimmung"],
  SMALL_DEVIATION: ["warn", "Geringe Abweichung"],
  HALF_DOUBLE: ["warn", "Halb-/Doppeltempo"],
  OTHER_DEVIATION: ["error", "Andere Abweichung"],
  NOT_COMPARABLE: ["neutral", "Nicht vergleichbar"],
  AMBIGUOUS_REFERENCE: ["warn", "Mehrdeutiger Treffer"],
  NO_REFERENCE: ["neutral", "Keine Referenz"],
};
const _BREF_ASSIGN = {
  CONFIRMED: ["ok", "Bestätigt"],
  UNIQUE: ["step", "Eindeutig, unbestätigt"],
  AMBIGUOUS: ["warn", "Mehrdeutig"],
  SUGGESTION: ["neutral", "Nur Vorschlag"],
  NONE: ["neutral", "Keine Zuordnung"],
};
const _BREF_QUALITY = {
  ISRC_EXACT: "ISRC exakt",
  ARTIST_TITLE_VERSION: "Artist + Titel + Version",
  ARTIST_TITLE_RELEASE_DURATION: "Artist + Titel + Release + Laufzeit",
  FUZZY_SUGGESTION: "Unscharfer Vorschlag",
  MANUAL: "Manuell gewählt",
};
const _BREF_EST = { essentia: "Essentia", percival: "Percival", second: "Zweitverfahren" };

function _brefEl(id) { return document.getElementById(id); }
function _brefNum(v, d) { return v == null ? "–" : Number(v).toFixed(d == null ? 1 : d); }

// Nur https-Links auf beatport.com werden als Link ausgegeben (der Server filtert ebenfalls).
function _brefSafeUrl(u) {
  try {
    const url = new URL(u);
    const h = url.hostname.toLowerCase();
    return url.protocol === "https:" && (h === "beatport.com" || h.endsWith(".beatport.com")) ? url.href : null;
  } catch (e) { return null; }
}

function _brefOffcanvas(id) {
  const Offcanvas = window.tabler && window.tabler.Offcanvas;
  return Offcanvas ? Offcanvas.getOrCreateInstance(_brefEl(id)) : null;
}

function _brefBadge(map, key) {
  const [kind, label] = map[key] || ["neutral", key];
  return ccStatusBadge(kind, label);
}

// ── Laden ────────────────────────────────────────────────────────────

async function _brefLoad() {
  const ov = _brefEl("bpm-ref-overview");
  const ct = _brefEl("bpm-ref-content");
  if (!_bref.loaded) { ccState.loading(ov); ccState.loading(ct); }
  try {
    const [overview, data] = await Promise.all([
      ccApi("GET", `${_BREF_API}/overview`), ccApi("GET", `${_BREF_API}/tracks`),
    ]);
    _bref.overview = overview;
    _bref.data = data;
    _bref.loaded = true;
    _brefRender();
  } catch (e) {
    if (e.status === 403) { ccState.denied(ov); ccState.denied(ct); return; }
    ccState.error(ov, e.message, _brefLoad);
    ccState.error(ct, e.message, _brefLoad);
  }
}

function _brefRender() {
  _brefRenderOverview();
  _brefRenderGuide();
  _brefRenderRows();
  _brefSyncBulkButton();
}

// Eindeutige, noch unbestätigte Treffer, deren BPM mit den eigenen Schätzern übereinstimmt.
function _brefBulkCandidates() {
  if (!_bref.data || !_bref.data.rows) return [];
  return _bref.data.rows.filter((r) => r.filter_class === "match" && r.assignment.status === "UNIQUE"
    && r.assignment.candidates.length === 1);
}

// Bestätigte Übereinstimmungen, für die der Server einen schreibbaren Analyse-Wert berechnet hat.
function _brefWritable() {
  if (!_bref.data || !_bref.data.rows) return [];
  return _bref.data.rows.filter((r) => r.reference_apply !== null && r.reference_apply !== undefined);
}

// Schritt 1 und 2 der Freigabe (bpm_release.js); gesendet wird erst danach.
function _brefWrite(rows) {
  if (!rows.length || _bref.busy || _bpm.busy) return;
  _brelOpen({
    title: "Bestätigte Referenzwerte schreiben",
    notice: `<p>Geschrieben wird die ganze BPM der bestätigten Referenz, sofern sie höchstens 4 % von den eigenen Schätzern abweicht.
      Halb-/Doppeltempo und größere Abweichungen sind ausgeschlossen. Vorhandene gültige Werte bleiben unberührt.
      Sehr viele Tracks werden in mehreren Durchgängen geschrieben.</p>`,
    items: rows.map((r) => ({ row: r, before: null, after: r.reference_apply,
      info: r.reference ? `Referenz ${_brefNum(r.reference.bpm)} · ${r.reference.source_name || r.reference.source || "unbekannt"}` : "bestätigte Referenz" })),
    pick: rows.length > 1,
    confirmText: "Grundlage ist die ganze BPM der bestätigten Referenz.",
    send: (items) => _brefSend(items.map(({ row }) => row)),
  });
}

async function _brefSend(rows) {
  if (_bref.busy) return;
  _bref.busy = true;
  _brefSyncBulkButton();
  try {
    const res = await ccApi("POST", `${_BREF_API}/apply`, {
      scan_id: _bref.data.scan_id, track_ids: rows.map((r) => r.track_id), confirmed: true,
    });
    const extra = res.remaining ? ` ${res.remaining} weitere folgen im nächsten Durchgang.` : "";
    ccToast("ok", `Schreiben von ${res.planned} Werten gestartet`, extra.trim());
    if (typeof _bpmTrackJob === "function") _bpmTrackJob(res.job.job_id);
    return true;
  } catch (e) {
    ccToast("error", "Schreiben nicht gestartet", e.message);
    if (e.status === 409) await _brefLoad();
    return false;
  } finally {
    _bref.busy = false;
    if (_bref.loaded) _brefSyncBulkButton();
  }
}

function _brefSyncBulkButton() {
  const n = _brefBulkCandidates().length;
  const btn = _brefEl("bpm-ref-bulk-btn");
  btn.disabled = n === 0 || _bref.busy;
  const w = _brefWritable().length;
  _brefEl("bpm-ref-write-btn").disabled = w === 0 || _bref.busy;
  _brefEl("bpm-ref-write-label").textContent = w ? `${w} bestätigte Werte schreiben` : "Keine bestätigten Werte zum Schreiben";
  _brefEl("bpm-ref-bulk-label").textContent = n ? `${n} Übereinstimmungen bestätigen` : "Keine offenen Übereinstimmungen";
}

async function _brefBulkConfirm() {
  const rows = _brefBulkCandidates();
  if (!rows.length || _bref.busy) return;
  const ok = await ccConfirm({
    title: `${rows.length} Übereinstimmungen bestätigen?`,
    text: `Bestätigt werden nur eindeutige Treffer, deren Referenz-BPM zu Essentia oder Percival passt (Übereinstimmung). Mehrdeutige Treffer, Vorschläge, Abweichungen und Halb-/Doppeltempo bleiben unberührt. Es werden keine BPM-Werte in die Bibliothek geschrieben.`,
    confirmLabel: "Bestätigen",
  });
  if (!ok) return;
  _bref.busy = true;
  _brefSyncBulkButton();
  try {
    const res = await ccApi("POST", `${_BREF_API}/link/bulk`, {
      items: rows.map((r) => ({ track_id: r.track_id, ref_id: r.assignment.candidates[0].ref_id })),
      confirmed: true,
    });
    const skipped = res.skipped.length;
    ccToast("ok", `${res.confirmed} Zuordnungen bestätigt`, skipped ? `${skipped} übersprungen (Stand hat sich geändert).` : "");
    await _brefChanged();
  } catch (e) {
    ccToast("error", "Sammelbestätigung nicht gespeichert", e.message);
  } finally {
    _bref.busy = false;
    if (_bref.loaded) _brefSyncBulkButton();
  }
}

// ── Übersicht ────────────────────────────────────────────────────────

function _brefRenderOverview() {
  const o = _bref.overview;
  const providers = o.providers.map((p) => `<li class="list-group-item d-flex justify-content-between align-items-start gap-2">
      <div><div>${_escapeHtml(p.label)}</div>${p.reason ? `<div class="text-secondary small">${_escapeHtml(p.reason)}</div>` : ""}</div>
      ${p.available ? ccStatusBadge("ok", "Aktiv") : ccStatusBadge("neutral", "Deaktiviert")}</li>`).join("");
  const g = o.groups || {};
  const stat = (label, v) => `<div class="col-6 col-md-3"><div class="subheader">${_escapeHtml(label)}</div><div class="h3 mb-0">${_escapeHtml(String(v))}</div></div>`;
  const notes = [];
  if (!o.scanned) notes.push("Es gibt noch keinen Bibliotheks-Scan. Bitte zuerst scannen.");
  else if (!o.scan_has_isrc) notes.push("Der vorhandene Scan enthält keine ISRC und Laufzeiten. Für den ISRC-Abgleich bitte die Bibliothek neu scannen (rein lesend).");
  if (o.entries_total === 0) notes.push("Es sind noch keine Referenzdaten importiert.");
  const last = o.imports[0];
  _brefEl("bpm-ref-overview").innerHTML = `<div class="card"><div class="card-body">
      <div class="row g-3 mb-3">${stat("Offene Tracks", o.open_tracks)}${stat("Referenzeinträge", o.entries_total)}
        ${stat("Bestätigte Zuordnungen", o.confirmed)}${stat("Übereinstimmung", g.match || 0)}</div>
      ${notes.map((n) => `<div class="alert alert-info py-2 mb-2" role="status">${ccIcon("info", "me-1")}${_escapeHtml(n)}</div>`).join("")}
      <ul class="list-group list-group-flush mb-2">${providers}</ul>
      <div class="text-secondary small">${last
        ? `Letzter Import: ${_escapeHtml(last.filename)} · ${_escapeHtml(new Date(last.imported_at).toLocaleString("de-DE"))} · ${_escapeHtml(String(last.added))} neu, ${_escapeHtml(String(last.replaced))} ersetzt`
        : "Noch kein Import."}</div>
    </div></div>`;
}

// Weg zu eigenen Referenzwerten, solange offene Tracks ohne Treffer sind.
function _brefRenderGuide() {
  const n = (_bref.overview.groups || {}).none || 0;
  _brefEl("bpm-ref-guide").innerHTML = !n ? "" : `<div class="card mb-3"><div class="card-header"><h3 class="card-title">${n === 1 ? "1 offener Track hat" : `${_escapeHtml(String(n))} offene Tracks haben`} keine Referenz</h3></div>
    <div class="card-body"><ol class="mb-3 ps-3">
      <li>Arbeitsliste herunterladen. Sie enthält die offenen Tracks mit einem Suchlink je Zeile.</li>
      <li>In Excel oder LibreOffice die Spalte <code>beatport_bpm</code> ausfüllen, bei Remixes und Edits auch <code>beatport_version</code>. Leere Zeilen werden übersprungen.</li>
      <li>Als CSV speichern und hier importieren. Vor der Übernahme sehen Sie eine Vorschau.</li></ol>
      <div class="btn-list"><a class="btn" href="${_escapeHtml(apiUrl(`${_BREF_API}/worksheet`))}" download="bpm_offene_tracks.csv">${ccIcon("download", "me-1")}Arbeitsliste herunterladen</a>
        <button type="button" class="btn bref-guide-import">Ausgefüllte Liste importieren …</button></div></div></div>`;
}

// ── Tabelle ──────────────────────────────────────────────────────────

function _brefFiltered() {
  const q = _bref.query.trim().toLowerCase();
  return _bref.data.rows.filter((r) =>
    (_bref.filter === "all" || r.filter_class === _bref.filter)
    && (!q || `${r.artist || ""} ${r.title || ""} ${r.album || ""} ${r.rel}`.toLowerCase().includes(q)));
}

function _brefEstimates(r) {
  const a = r.analysis;
  if (!a) return '<span class="text-secondary">nicht analysiert</span>';
  const per = (r.comparison && r.comparison.per_estimator) || {};
  const line = (key, value) => {
    const rel = per[key];
    const mark = rel === "MATCH" ? ` ${ccIcon("check", "icon-sm text-green")}` : "";
    return value == null ? "" : `<div class="small"><span class="text-secondary">${_BREF_EST[key]}</span> ${_escapeHtml(_brefNum(value))}${mark}</div>`;
  };
  return line("essentia", a.essentia) + line("percival", a.percival) + line("second", a.second);
}

function _brefReferenceCell(r) {
  const ref = r.reference;
  if (!ref) {
    const n = r.assignment.candidates.length;
    return r.assignment.status === "AMBIGUOUS" ? `<span class="text-secondary">${n} mögliche Treffer</span>`
      : r.assignment.status === "SUGGESTION" ? `<span class="text-secondary">${n} Vorschlag/Vorschläge, nicht verwendet</span>`
      : '<span class="text-secondary">–</span>';
  }
  const url = ref.url ? _brefSafeUrl(ref.url) : null;
  const link = url ? ` <a href="${_escapeHtml(url)}" target="_blank" rel="noopener noreferrer" title="Track bei Beatport öffnen" aria-label="Track bei Beatport öffnen">${ccIcon("link", "icon-sm")}</a>` : "";
  const version = ref.version ? ` (${_escapeHtml(ref.version)})` : "";
  return `<div><strong>${_escapeHtml(_brefNum(ref.bpm))}</strong> BPM${link}</div>
    <div class="small text-truncate">${_escapeHtml(ref.artist || "")} – ${_escapeHtml(ref.title || "")}${version}</div>
    <div class="text-secondary small text-truncate">${_escapeHtml(ref.release || "")}${ref.label ? " · " + _escapeHtml(ref.label) : ""}</div>
    <div class="text-secondary small">Quelle: ${_escapeHtml(ref.source_name || ref.source || "unbekannt")}</div>`;
}

function _brefComparisonCell(r) {
  const c = r.comparison;
  const delta = c.delta_bpm == null ? "" : `<div class="text-secondary small">Referenz − Schätzer: ${_escapeHtml(_brefNum(c.delta_bpm))} BPM</div>`;
  const note = c.note ? `<div class="text-secondary small">${_escapeHtml(c.note)}</div>` : "";
  const support = c.supports_candidate != null ? `<div class="text-secondary small">Entspricht dem Kandidaten ${_escapeHtml(String(c.supports_candidate))} BPM</div>` : "";
  return _brefBadge(_BREF_RELATION, c.relation) + delta + support + note;
}

function _brefActions(r) {
  const a = r.assignment;
  const id = _escapeHtml(r.track_id);
  const btn = (act, icon, label, cls) => `<button type="button" class="btn btn-sm btn-icon ${cls} bref-act" data-act="${act}" data-id="${id}"
      ${a.candidates[0] ? `data-ref="${_escapeHtml(a.candidates[0].ref_id)}"` : ""} title="${label}" aria-label="${label}">${ccIcon(icon)}</button>`;
  if (a.status === "UNIQUE") return btn("confirm", "check", "Zuordnung bestätigen", "btn-ghost-success") + btn("reject", "x", "Zuordnung ablehnen", "btn-ghost-danger");
  if (a.status === "CONFIRMED") return btn("clear", "refresh", "Bestätigung zurücknehmen", "btn-ghost-secondary") + `<button type="button" class="btn btn-sm bref-act bref-pick" data-id="${id}">Prüfen …</button>`;
  if (a.status === "AMBIGUOUS" || a.status === "SUGGESTION") return `<button type="button" class="btn btn-sm bref-act bref-pick" data-id="${id}">Treffer wählen …</button>`;
  return "";
}

function _brefRenderRows() {
  const el = _brefEl("bpm-ref-content");
  if (!_bref.data.scanned) { ccState.empty(el, "Noch kein Scan", "Scannen Sie zuerst die Bibliothek."); return; }
  const rows = _brefFiltered();
  if (!rows.length) { ccState.empty(el, "Keine Tracks", _bref.data.open_tracks ? "Kein Track passt zu Filter und Suche." : "Es gibt keine offenen Tracks."); return; }
  const pages = Math.max(1, Math.ceil(rows.length / _BREF_PAGE_SIZE));
  if (_bref.page >= pages) _bref.page = pages - 1;
  const slice = rows.slice(_bref.page * _BREF_PAGE_SIZE, (_bref.page + 1) * _BREF_PAGE_SIZE);
  const body = slice.map((r) => `<tr>
      <td><button type="button" class="btn btn-link p-0 text-start text-wrap bpm-details-open" data-list-action="bpm-details"
        data-key="${_escapeHtml(r.track_id)}" title="Track-Details öffnen">${_escapeHtml(r.artist || "–")} – ${_escapeHtml(r.title || "–")}</button>
        <div class="text-secondary small text-truncate" title="${_escapeHtml(r.rel)}">${_escapeHtml(r.album || "–")} · ${_escapeHtml(r.rel)}</div></td>
      <td>${_brefEstimates(r)}</td>
      <td>${_brefReferenceCell(r)}</td>
      <td class="d-none d-lg-table-cell">${_brefBadge(_BREF_ASSIGN, r.assignment.status)}
        ${r.assignment.quality ? `<div class="text-secondary small">${_escapeHtml(_BREF_QUALITY[r.assignment.quality] || r.assignment.quality)}</div>` : ""}</td>
      <td>${_brefComparisonCell(r)}</td>
      <td class="text-end text-nowrap"><div class="btn-list justify-content-end">${_brefActions(r)}</div></td></tr>`).join("");
  const pager = pages > 1 ? `<div class="d-flex align-items-center gap-2 p-2">
      <button type="button" class="btn btn-sm bref-page" data-dir="-1" ${_bref.page === 0 ? "disabled" : ""}>Zurück</button>
      <span class="small text-secondary">Seite ${_bref.page + 1} von ${pages} · ${rows.length} Tracks</span>
      <button type="button" class="btn btn-sm bref-page" data-dir="1" ${_bref.page >= pages - 1 ? "disabled" : ""}>Weiter</button></div>` : "";
  el.innerHTML = `<div class="card"><div class="table-responsive"><table class="table card-table table-vcenter">
    <thead><tr><th>Track</th><th>Eigene Schätzer (BPM)</th><th>Externe Referenz</th><th class="d-none d-lg-table-cell">Zuordnung</th><th>Vergleich</th><th></th></tr></thead>
    <tbody>${body}</tbody></table></div>${pager}</div>`;
}

// ── Zuordnung ────────────────────────────────────────────────────────

// Nach einer geänderten Zuordnung stimmen auch die Empfehlungen der Vorschau nicht mehr.
async function _brefChanged() {
  await _brefLoad();
  if (typeof _brecRefresh === "function") await _brecRefresh();
}

async function _brefLink(trackId, action, refId) {
  if (_bref.busy) return;
  _bref.busy = true;
  try {
    await ccApi("POST", `${_BREF_API}/link`, { track_id: trackId, action, ref_id: refId || null });
    ccToast("ok", action === "confirm" ? "Zuordnung bestätigt" : action === "reject" ? "Treffer abgelehnt" : "Entscheidung zurückgenommen");
    await _brefChanged();
  } catch (e) {
    ccToast("error", "Zuordnung nicht gespeichert", e.message);
  } finally {
    _bref.busy = false;
  }
}

function _brefCandidateHtml(c, row) {
  const url = c.url ? _brefSafeUrl(c.url) : null;
  const confirmed = row.assignment.confirmed && row.reference && row.reference.ref_id === c.ref_id;
  return `<div class="card mb-2"><div class="card-body">
    <div class="d-flex justify-content-between gap-2"><div class="min-w-0">
      <div><strong>${_escapeHtml(_brefNum(c.bpm))}</strong> BPM · ${_escapeHtml(c.artist || "")} – ${_escapeHtml(c.title || "")}${c.version ? ` (${_escapeHtml(c.version)})` : ""}</div>
      <div class="text-secondary small">${_escapeHtml(c.release || "–")}${c.label ? " · " + _escapeHtml(c.label) : ""}${c.release_date ? " · " + _escapeHtml(c.release_date) : ""}</div>
      <div class="text-secondary small">${c.isrc ? "ISRC " + _escapeHtml(c.isrc) + " · " : ""}${c.duration ? "Laufzeit " + _escapeHtml(_brefNum(c.duration, 0)) + " s · " : ""}Quelle: ${_escapeHtml(c.source_name || c.source || "unbekannt")}</div>
      <div class="small mt-1">${ccStatusBadge(c.quality === "FUZZY_SUGGESTION" ? "neutral" : "step", _BREF_QUALITY[c.quality] || c.quality)}
        ${c.note ? `<span class="text-secondary ms-1">${_escapeHtml(c.note)}</span>` : ""}</div>
      ${url ? `<div class="small mt-1"><a href="${_escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${ccIcon("link", "icon-sm me-1")}Bei Beatport ansehen</a></div>` : ""}
    </div><div class="btn-list flex-nowrap align-items-start">
      ${confirmed ? ccStatusBadge("ok", "Bestätigt") : `<button type="button" class="btn btn-sm btn-primary bref-choose" data-act="confirm" data-id="${_escapeHtml(row.track_id)}" data-ref="${_escapeHtml(c.ref_id)}">${ccIcon("check", "me-1")}Bestätigen</button>`}
      <button type="button" class="btn btn-sm btn-ghost-danger bref-choose" data-act="reject" data-id="${_escapeHtml(row.track_id)}" data-ref="${_escapeHtml(c.ref_id)}" title="Treffer ablehnen" aria-label="Treffer ablehnen">${ccIcon("x")}</button>
    </div></div></div></div>`;
}

function _brefOpenPick(trackId) {
  const row = _bref.data.rows.find((r) => r.track_id === trackId);
  if (!row) return;
  const a = row.assignment;
  const hint = a.status === "SUGGESTION"
    ? "Diese Treffer sind nur Vorschläge. Sie fließen erst nach Ihrer Bestätigung in den Vergleich ein."
    : a.status === "AMBIGUOUS" ? "Mehrere Einträge passen. Bitte den richtigen auswählen; vorher wird kein Referenzwert verwendet."
      : "Bestätigte Zuordnung. Sie können sie ablehnen oder im Hauptfenster zurücknehmen.";
  _brefEl("bpm-ref-pick-body").innerHTML = `<div class="mb-3"><div><strong>${_escapeHtml(row.artist || "–")} – ${_escapeHtml(row.title || "–")}</strong></div>
      <div class="text-secondary small">${_escapeHtml(row.album || "–")} · ${_escapeHtml(row.rel)}</div></div>
    <div class="alert alert-info py-2" role="status">${ccIcon("info", "me-1")}${_escapeHtml(hint)}</div>
    ${a.candidates.map((c) => _brefCandidateHtml(c, row)).join("")}`;
  const panel = _brefOffcanvas("bpm-ref-pick-panel");
  if (panel) panel.show();
}

// ── Import ───────────────────────────────────────────────────────────

async function _brefChooseFile(file) {
  if (!file) return;
  const text = await file.text();
  if (text.length > _BREF_MAX_CHARS) { ccToast("error", "Datei zu groß", "Maximal 5 Millionen Zeichen. Bitte die Datei teilen."); return; }
  try {
    const pv = await ccApi("POST", `${_BREF_API}/import/preview`, { filename: file.name, content: text });
    _bref.draft = { filename: file.name, content: text, preview: pv };
    _brefRenderImport();
    const panel = _brefOffcanvas("bpm-ref-import-panel");
    if (panel) panel.show();
  } catch (e) {
    ccToast("error", "Datei konnte nicht geprüft werden", e.message);
  }
}

function _brefImportTable(head, rowsHtml) {
  return `<div class="table-responsive"><table class="table table-sm table-vcenter"><thead><tr>${head}</tr></thead><tbody>${rowsHtml}</tbody></table></div>`;
}

function _brefRenderImport() {
  const pv = _bref.draft.preview;
  const t = pv.totals;
  const body = _brefEl("bpm-ref-import-body");
  const btn = _brefEl("bpm-ref-import-confirm");
  if (!pv.valid) {
    body.innerHTML = `<div class="alert alert-danger" role="alert">${ccIcon("alert", "me-1")}Die Datei kann nicht importiert werden.
      <ul class="mb-0 mt-1">${pv.file_errors.map((e) => `<li>${_escapeHtml(e)}</li>`).join("")}</ul></div>
      <div class="text-secondary small">Pflichtspalten: artist, title, bpm. Optional: version/mix, remixers, label, release, release_date, isrc, duration/length, url.</div>`;
    btn.disabled = true;
    return;
  }
  const stat = (label, v) => `<tr><td>${_escapeHtml(label)}</td><td class="text-end"><strong>${_escapeHtml(String(v))}</strong></td></tr>`;
  const invalid = pv.invalid_rows.length ? `<h4 class="mt-3">Ungültige Zeilen (werden nicht importiert)</h4>`
    + _brefImportTable("<th>Zeile</th><th>Grund</th>", pv.invalid_rows.map((r) => `<tr><td>${_escapeHtml(String(r.line))}</td><td>${r.errors.map((e) => _escapeHtml(e)).join("; ")}</td></tr>`).join("")) : "";
  const kinds = { conflict_existing: "Anderer Wert als im Bestand", conflict_in_file: "Widerspruch in der Datei", duplicate_in_file: "Doppelte Zeile" };
  const conflicts = pv.conflicts.length ? `<h4 class="mt-3">Konflikte und Doppelte</h4>`
    + _brefImportTable("<th>Zeile</th><th>Track</th><th>Neu</th><th>Anderer Wert</th><th>Art</th>", pv.conflicts.map((c) => `<tr><td>${_escapeHtml(String(c.line))}</td>
      <td>${_escapeHtml(c.artist)} – ${_escapeHtml(c.title)}</td><td>${_escapeHtml(_brefNum(c.bpm))}</td><td>${_escapeHtml(_brefNum(c.other_bpm))}</td><td>${_escapeHtml(kinds[c.kind] || c.kind)}</td></tr>`).join("")) : "";
  const warnings = pv.warnings.length ? `<h4 class="mt-3">Hinweise (Zeile wird trotzdem importiert)</h4><ul class="small">${pv.warnings.map((w) => `<li>Zeile ${_escapeHtml(String(w.line))}: ${_escapeHtml(w.text)}</li>`).join("")}</ul>` : "";
  const sample = pv.new_sample.length ? `<h4 class="mt-3">Beispiele neuer Einträge</h4>`
    + _brefImportTable("<th>Zeile</th><th>Artist – Titel</th><th>BPM</th>", pv.new_sample.map((r) => `<tr><td>${_escapeHtml(String(r.line))}</td><td>${_escapeHtml(r.artist)} – ${_escapeHtml(r.title)}${r.version ? " (" + _escapeHtml(r.version) + ")" : ""}</td><td>${_escapeHtml(_brefNum(r.bpm))}</td></tr>`).join("")) : "";
  const policy = t.conflict_existing ? `<div class="mb-3"><div class="form-label">Konflikte mit vorhandenen Referenzen</div>
      <label class="form-check"><input type="radio" class="form-check-input" name="bpm-ref-policy" value="skip" checked><span class="form-check-label">Vorhandene Werte behalten (Standard)</span></label>
      <label class="form-check"><input type="radio" class="form-check-input" name="bpm-ref-policy" value="replace"><span class="form-check-label">Vorhandene Werte ersetzen (der alte Wert bleibt im Verlauf)</span></label></div>` : "";
  body.innerHTML = `<div class="text-secondary mb-2">${_escapeHtml(_bref.draft.filename)} · Quelle: ${_escapeHtml(pv.source_name)} · Trennzeichen „${_escapeHtml(pv.delimiter === "\t" ? "Tab" : pv.delimiter || ",")}“</div>
    <table class="table table-sm mb-2"><tbody>${stat("Zeilen gesamt", t.rows)}${pv.worksheet ? stat("Noch nicht ausgefüllt (übersprungen)", pv.unfilled) : ""}${stat("Gültig", t.valid)}${stat("Ungültig", t.invalid)}
      ${stat("Neu", t.new)}${stat("Bereits vorhanden (gleicher Wert)", t.already_present)}${stat("Konflikt mit Bestand", t.conflict_existing)}
      ${stat("Doppelt in der Datei", t.duplicate_in_file)}${stat("Widerspruch in der Datei", t.conflict_in_file)}</tbody></table>
    <div class="alert alert-info py-2" role="status">${ccIcon("info", "me-1")}Die Originaldatei wird nicht verändert. Es wird nur ein Auszug in den Referenzspeicher übernommen, nie in die Musikbibliothek.</div>
    ${policy}${invalid}${conflicts}${warnings}${sample}
    <label class="form-check mt-3"><input id="bpm-ref-import-check" type="checkbox" class="form-check-input"><span class="form-check-label">Ich habe die Vorschau geprüft.</span></label>`;
  btn.disabled = true;
}

// Übernehmen ist nur möglich, wenn die Vorschau bestätigt wurde und es etwas zu importieren gibt.
function _brefSyncImportButton() {
  const d = _bref.draft;
  if (!d || !d.preview.valid) return;
  const t = d.preview.totals;
  const policy = document.querySelector('input[name="bpm-ref-policy"]:checked');
  const replace = !!policy && policy.value === "replace";
  const checked = _brefEl("bpm-ref-import-check");
  _brefEl("bpm-ref-import-confirm").disabled = !(checked && checked.checked && (t.new > 0 || (replace && t.conflict_existing > 0)));
}

async function _brefCommitImport() {
  const d = _bref.draft;
  if (!d || _bref.busy) return;
  const replace = (document.querySelector('input[name="bpm-ref-policy"]:checked') || {}).value === "replace";
  if (replace && d.preview.totals.conflict_existing > 0) {
    const ok = await ccConfirm({
      title: "Vorhandene Referenzwerte ersetzen?",
      text: `${d.preview.totals.conflict_existing} vorhandene Referenzwerte werden durch die neuen ersetzt. Die alten Werte bleiben im Verlauf des Eintrags erhalten.`,
      confirmLabel: "Ersetzen", danger: true,
    });
    if (!ok) return;
  }
  _bref.busy = true;
  try {
    const res = await ccApi("POST", `${_BREF_API}/import/commit`, {
      filename: d.filename, content: d.content, content_sha256: d.preview.content_sha256,
      confirmed: true, conflict_policy: replace ? "replace" : "skip",
    });
    ccToast("ok", res.written ? "Referenzdaten importiert" : "Nichts Neues",
      res.written ? `${res.added} neu, ${res.replaced} ersetzt, ${res.invalid} ungültig.` : "Alle gültigen Zeilen waren bereits vorhanden.");
    _bref.draft = null;
    const panel = _brefOffcanvas("bpm-ref-import-panel");
    if (panel) panel.hide();
    await _brefChanged();
  } catch (e) {
    ccToast("error", "Import fehlgeschlagen", e.message);
  } finally {
    _bref.busy = false;
  }
}

// ── Start ────────────────────────────────────────────────────────────

function _brefBind() {
  const tab = document.querySelector('a[href="#bpm-tab-reference"]');
  if (tab) tab.addEventListener("shown.bs.tab", () => { if (!_bref.loaded) _brefLoad(); });
  _brefEl("bpm-reload-btn").addEventListener("click", () => { if (_bref.loaded) _brefLoad(); });
  _brefEl("bpm-ref-search").addEventListener("input", (ev) => {
    _bref.query = ev.target.value; _bref.page = 0;
    if (_bref.loaded) _brefRenderRows();
  });
  _brefEl("bpm-ref-filter").addEventListener("change", (ev) => {
    _bref.filter = ev.target.value; _bref.page = 0;
    if (_bref.loaded) _brefRenderRows();
  });
  _brefEl("bpm-ref-import-btn").addEventListener("click", () => _brefEl("bpm-ref-file").click());
  _brefEl("bpm-ref-guide").addEventListener("click", (ev) => { if (ev.target.closest(".bref-guide-import")) _brefEl("bpm-ref-file").click(); });
  _brefEl("bpm-ref-bulk-btn").addEventListener("click", _brefBulkConfirm);
  _brefEl("bpm-ref-write-btn").addEventListener("click", () => _brefWrite(_brefWritable()));
  document.addEventListener("bpm:apply-finished", () => { if (_bref.loaded) _brefLoad(); });
  _brefEl("bpm-ref-file").addEventListener("change", async (ev) => {
    const file = ev.target.files && ev.target.files[0];
    ev.target.value = "";
    await _brefChooseFile(file);
  });
  _brefEl("bpm-ref-import-confirm").addEventListener("click", _brefCommitImport);
  _brefEl("bpm-ref-import-body").addEventListener("change", _brefSyncImportButton);
  _brefEl("bpm-ref-content").addEventListener("click", (ev) => {
    const b = ev.target.closest("button");
    if (!b) return;
    if (b.classList.contains("bref-page")) { _bref.page += Number(b.dataset.dir); _brefRenderRows(); }
    else if (b.classList.contains("bref-pick")) _brefOpenPick(b.dataset.id);
    else if (b.classList.contains("bref-act")) _brefLink(b.dataset.id, b.dataset.act, b.dataset.ref);
  });
  _brefEl("bpm-ref-pick-body").addEventListener("click", async (ev) => {
    const b = ev.target.closest("button.bref-choose");
    if (!b) return;
    await _brefLink(b.dataset.id, b.dataset.act, b.dataset.ref);
    const panel = _brefOffcanvas("bpm-ref-pick-panel");
    if (panel) panel.hide();
  });
}

_brefBind();
