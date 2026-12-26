// Music Intelligence › BPM Analyzer › Tag-Prüfung: Einzelkorrektur und Prüfvermerk
//
//   Übernehmen     POST /apply        nach Vorschau und Bestätigung (bpm_release.js), mit Backup und Journal
//   Tag ist richtig POST /tag-review  merkt den Vermerk, ändert keine Datei
// Welche Werte erlaubt sind, entscheidet der Server.

const _BCOR_API = "/api/v1/music-intelligence/bpm";

const _bcor = { busy: false };

function _bcorClear() {
  return ((_baud.data && _baud.data.rows) || []).filter((r) => r.bulk_value != null && !r.reviewed);
}

function _bcorRenderBulk() {
  const el = document.getElementById("bpm-audit-bulk");
  const rows = _bcorClear();
  el.innerHTML = !rows.length ? "" : `<div class="card"><div class="card-body">
    <div class="mb-2"><strong>${rows.length}</strong> klare Fälle: Der Tag steht auf dem doppelten Tempo, Referenz und Percival sagen den halben Wert.</div>
    <button type="button" class="btn btn-outline-primary w-100 text-wrap bpm-act bcor-review" ${_bpm.busy ? "disabled" : ""}>Klare Fälle prüfen …</button></div></div>`;
}

const _bcorInfo = (r) => (r.reference && r.reference.bpm != null ? `Referenz ${_baudNum(r.reference.bpm)}` : "Tempoebene der Analyse");

function _bcorOpenBulk() {
  const rows = _bcorClear();
  if (!rows.length || _bcor.busy || _bpm.busy) return;
  _brelOpen({
    title: "Klare Fälle überschreiben",
    notice: `<div class="alert alert-danger" role="alert">${ccIcon("alert", "alert-icon")}<div>Diese Tracks haben einen gültigen BPM-Wert, der ersetzt wird.
      Referenz und Percival sind keine Ground Truth: Hören Sie vorher Stichproben an und wählen Sie Zweifelsfälle ab.</div></div>`,
    items: rows.map((r) => ({ row: r, before: r.tag_bpm, after: r.bulk_value, info: _bcorInfo(r) })),
    pick: true,
    send: (items) => _bcorSend(items, "tag_audit_bulk"),
  });
}

async function _bcorSend(items, source) {
  if (_bcor.busy) return;
  _bcor.busy = true;
  try {
    const job = await ccApi("POST", `${_BCOR_API}/apply`, {
      scan_id: _baud.data.scan_id, confirmed: true,
      items: items.map(({ row, after }) => ({ track_id: row.track_id, new_bpm: after,
        individually_confirmed: source === "tag_audit", overwrite_confirmed: true, source })),
    });
    _bpmTrackJob(job.job_id);
    return true;
  } catch (e) {
    ccToast("error", "Schreiben nicht gestartet", e.message);
    return false;
  } finally {
    _bcor.busy = false;
  }
}

function _bcorRow(id) {
  return ((_baud.data && _baud.data.rows) || []).find((r) => r.track_id === id);
}

function _bcorApply(row, value) {
  if (_bcor.busy || _bpm.busy) return;
  _brelOpen({
    title: "Vorhandenen Wert überschreiben",
    notice: `<div class="alert alert-danger" role="alert">${ccIcon("alert", "alert-icon")}<div>Der Track hat bereits einen gültigen BPM-Wert.</div></div>`,
    items: [{ row, before: row.tag_bpm, after: value, info: _bcorInfo(row) }],
    check: `Ja, ${row.tag_bpm} durch ${value} ersetzen.`,
    send: (items) => _bcorSend(items, "tag_audit"),
  });
}

async function _bcorReview(row, reviewed) {
  if (_bcor.busy) return;
  _bcor.busy = true;
  try {
    await ccApi("POST", `${_BCOR_API}/tag-review`, { scan_id: _baud.data.scan_id, track_id: row.track_id, reviewed });
    row.reviewed = reviewed;
    _baudRenderRows();
  } catch (e) {
    ccToast("error", "Vermerk nicht gespeichert", e.message);
  } finally {
    _bcor.busy = false;
  }
}

function _bcorBind() {
  document.getElementById("bpm-audit-bulk").addEventListener("click", (ev) => { if (ev.target.closest(".bcor-review")) _bcorOpenBulk(); });
  document.getElementById("bpm-audit-content").addEventListener("click", (ev) => {
    const apply = ev.target.closest(".baud-apply");
    if (apply) {
      const row = _bcorRow(apply.dataset.id);
      if (row) _bcorApply(row, Number(apply.dataset.bpm));
      return;
    }
    const review = ev.target.closest(".baud-review");
    if (!review) return;
    const row = _bcorRow(review.dataset.id);
    if (row) _bcorReview(row, review.dataset.reviewed === "true");
  });
}

_bcorBind();
