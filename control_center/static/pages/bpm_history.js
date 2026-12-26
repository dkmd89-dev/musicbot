// Music Intelligence › BPM Analyzer › Verlauf
//
//   Liste       GET  /history               Schreibläufe, neueste zuerst
//   Lauf        GET  /history/{id}          Vorher/Nachher je Track, nur lesend
//   Rückgängig  POST /history/{id}/undo     nach Vorschau und Bestätigung (bpm_release.js)
//
// Ob ein Track zurückgesetzt werden kann und auf welchen Wert, entscheidet der Server aus dem
// Journal. Die Seite nennt nur Track-IDs.

const _BHIS_API = `${_BPM_API}/history`;
const _BHIS_MAX = 500; // je Durchgang, wie beim Schreiben
const _BHIS_SOURCE = {
  reference_match: "bestätigte Referenz",
  tag_audit: "Tag-Prüfung",
  tag_audit_bulk: "Tag-Prüfung, gesammelt",
  tag_precision: "Genauigkeit korrigiert",
  undo: "Rückgängig",
};

const _bhis = { runs: [], id: null, detail: null, back: null, next: null };

function _bhisEl(id) { return document.getElementById(id); }
function _bhisPanel() {
  const Offcanvas = window.tabler && window.tabler.Offcanvas;
  return Offcanvas ? Offcanvas.getOrCreateInstance(_bhisEl("bpm-run-panel")) : null;
}
const _bhisUndoable = () => ((_bhis.detail && _bhis.detail.tracks) || []).filter((t) => t.undoable);

// ── Liste ────────────────────────────────────────────────────────────

function _bhisKind(run) {
  if (!run.undo_of) return "Schreiben";
  const origin = _bhis.runs.find((r) => r.repair_id === run.undo_of);
  return `Rückgängig${origin ? `: Lauf vom ${_bpmTime(origin.started_at)}` : ""}`;
}

async function _bpmLoadHistory() {
  const el = _bhisEl("bpm-history-content");
  try {
    _bhis.runs = (await ccApi("GET", _BHIS_API)).runs;
  } catch (e) {
    ccState.error(el, e.message, _bpmLoadHistory);
    return;
  }
  if (!_bhis.runs.length) { ccState.empty(el, "Noch keine Schreibläufe", "Hier erscheinen alle BPM-Schreibläufe."); return; }
  const rows = _bhis.runs.map((r) => {
    const n = r.status_counts || {};
    return `<tr><td>${_escapeHtml(_bpmTime(r.started_at))}<div class="small text-secondary">${_escapeHtml(_bhisKind(r))}</div></td>
      <td>${ccStatusBadge(ccStatusKind(r.status), r.status)}</td>
      <td class="d-none d-md-table-cell">${_escapeHtml(r.triggered_by || "–")}</td>
      <td>${_escapeHtml(String(n.SUCCESS || 0))} geschrieben · ${_escapeHtml(String(n.FAILED || 0))} fehlgeschlagen · ${_escapeHtml(String(r.rejected || 0))} abgelehnt</td>
      <td class="text-end"><button type="button" class="btn btn-sm bhis-open" data-list-action="bpm-run" data-key="${_escapeHtml(r.repair_id)}"
          aria-label="Lauf vom ${_escapeHtml(_bpmTime(r.started_at))} ansehen">Ansehen</button></td></tr>`;
  }).join("");
  el.innerHTML = _bpmTable('<th>Zeit</th><th>Ergebnis</th><th class="d-none d-md-table-cell">Benutzer</th><th>Zähler</th><th></th>', rows);
}

// ── Ein Lauf ─────────────────────────────────────────────────────────

function _bhisBefore(t) {
  if (t.before_bpm != null) return `${t.before_bpm} BPM`;
  return t.before_state === "MISSING" ? "ohne BPM-Tag" : t.before_state === "INVALID" ? "ungültiger Wert" : "–";
}

function _bhisState(t) {
  if (t.status !== "SUCCESS") return ccStatusBadge(ccStatusKind(t.status), t.status) + (t.error ? `<div class="small text-secondary">${_escapeHtml(t.error)}</div>` : "");
  return t.undoable ? ccStatusBadge("ok", "Rückgängig möglich") : `<span class="small text-secondary">${_escapeHtml(t.undo_blocker || "")}</span>`;
}

function _bhisRender() {
  const { run, tracks } = _bhis.detail;
  const n = _bhisUndoable().length;
  _bhisEl("bpm-run-title").textContent = `Lauf vom ${_bpmTime(run.started_at)}`;
  const rows = tracks.map((t) => `<tr><td><div>${_escapeHtml(t.artist || "–")} – ${_escapeHtml(t.title || "–")}</div>
      <div class="text-secondary small text-break">${_escapeHtml(t.rel)}</div>
      ${t.source ? `<div class="text-secondary small">Herkunft: ${_escapeHtml(_BHIS_SOURCE[t.source] || t.source)}</div>` : ""}</td>
      <td>${_escapeHtml(_bhisBefore(t))}</td>
      <td><strong>${_escapeHtml(t.after_bpm == null ? (t.status === "SUCCESS" ? "ohne BPM-Tag" : "–") : `${t.after_bpm} BPM`)}</strong></td>
      <td>${_bhisState(t)}</td></tr>`).join("");
  _bhisEl("bpm-run-body").innerHTML = `<p class="text-secondary">${_escapeHtml(_bhisKind(run))} · ${tracks.length} Track${tracks.length === 1 ? "" : "s"}, ${n} davon rückgängig zu machen</p>`
    + (tracks.length ? `<div class="table-responsive"><table class="table table-vcenter"><thead><tr><th>Track</th><th>Vorher</th><th>Nachher</th><th>Rückgängig</th></tr></thead><tbody>${rows}</tbody></table></div>`
      : '<div class="text-secondary">Zu diesem Lauf gibt es keine Einträge im Journal.</div>');
  _bhisSync();
}

function _bhisSync() {
  const n = Math.min(_bhisUndoable().length, _BHIS_MAX);
  const btn = _bhisEl("bpm-run-undo");
  btn.textContent = n ? `${n} Track${n === 1 ? "" : "s"} rückgängig machen …` : "Nichts rückgängig zu machen";
  btn.disabled = !n || _bpm.busy;
}

async function _bhisLoadRun() {
  const id = _bhis.id;
  const body = _bhisEl("bpm-run-body");
  _bhis.detail = null;
  _bhisSync();
  ccState.loading(body);
  try {
    const detail = await ccApi("GET", `${_BHIS_API}/${encodeURIComponent(id)}`);
    if (_bhis.id !== id) return;
    _bhis.detail = detail;
    _bhisRender();
  } catch (e) {
    if (_bhis.id === id) ccState.error(body, e.message, _bhisLoadRun);
  }
}

function _bhisOpen(id, back) {
  _bhis.id = id;
  _bhis.back = back || ccRememberFocus();
  _bhisEl("bpm-run-title").textContent = "Schreiblauf";
  _bhisPanel()?.show();
  return _bhisLoadRun();
}

// ── Rückgängig ───────────────────────────────────────────────────────

function _bhisUndo() {
  const rows = _bhisUndoable().slice(0, _BHIS_MAX);
  if (!rows.length || _bpm.busy || _bhis.next) return;
  const { id, back, detail } = _bhis;
  const rest = _bhisUndoable().length - rows.length;
  // Wie bei den Track-Details: erst dieses Panel schließen, dann die Vorschau öffnen.
  _bhis.next = () => {
    _brelReturnTo(() => _bhisOpen(id, back), back);
    _brelOpen({
      title: "Schreiblauf rückgängig machen",
      notice: `<div class="alert alert-warning" role="alert">${ccIcon("alert", "alert-icon")}<div>Zurückgesetzt wird nur das BPM-Feld. Spätere Änderungen an anderen Tags bleiben erhalten.
        ${rest ? `Dieser Durchgang umfasst ${rows.length} Tracks, ${rest} weitere folgen in einem zweiten.` : ""}</div></div>`,
      items: rows.map((t) => ({ row: t, before: t.after_bpm, after: t.before_bpm, info: `Stand vor dem ${_bpmTime(detail.run.started_at)}` })),
      pick: rows.length > 1,
      wording: (items) => {
        const removed = items.filter(({ after }) => after == null).length;
        const n = items.length;
        const tag = !removed ? "" : n === 1 ? "; der BPM-Tag wird entfernt" : `; bei ${removed} davon wird der BPM-Tag entfernt`;
        return {
          title: n === 1 ? "BPM-Wert zurücksetzen?" : `${n} BPM-Werte zurücksetzen?`,
          text: `${n === 1 ? "Eine Musikdatei erhält" : `${n} Musikdateien erhalten`} wieder den Stand vor diesem Lauf${tag}.`,
          label: n === 1 ? "Zurücksetzen" : `${n} Werte zurücksetzen`,
        };
      },
      send: (items) => _bhisSend(id, detail.scan_id, items.map(({ row }) => row.track_id)),
    });
  };
  const panel = _bhisPanel();
  if (panel) panel.hide(); else _bhisHidden();
}

async function _bhisSend(id, scanId, trackIds) {
  try {
    const job = await ccApi("POST", `${_BHIS_API}/${encodeURIComponent(id)}/undo`, { scan_id: scanId, track_ids: trackIds, confirmed: true });
    _bpmTrackJob(job.job_id);
    return true;
  } catch (e) {
    ccToast("error", "Rückgängig nicht gestartet", e.message);
    return false;
  }
}

function _bhisHidden() {
  const { next, back } = _bhis;
  Object.assign(_bhis, { next: null, id: null });
  if (next) next(); else back?.();
}

function _bhisBind() {
  _bhisEl("bpm-history-content").addEventListener("click", (ev) => {
    const b = ev.target.closest(".bhis-open");
    if (b) _bhisOpen(b.dataset.key);
  });
  _bhisEl("bpm-run-undo").addEventListener("click", _bhisUndo);
  _bhisEl("bpm-run-panel").addEventListener("hidden.bs.offcanvas", _bhisHidden);
  document.addEventListener("bpm:job-state", () => { if (_bhis.id) _bhisSync(); });
}

_bhisBind();
