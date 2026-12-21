// Music Intelligence › BPM Analyzer › Tag-Prüfung: Einzelkorrektur und Prüfvermerk
//
//   Übernehmen     POST /apply        genau ein Track, nach Bestätigung, mit Backup und Journal
//   Tag ist richtig POST /tag-review  merkt den Vermerk, ändert keine Datei
// Welche Werte erlaubt sind, entscheidet der Server.

const _BCOR_API = "/api/v1/music-intelligence/bpm";

// open: Liste sichtbar, skip: abgewählte Tracks
const _bcor = { busy: false, open: false, skip: new Set() };

function _bcorClear() {
  return ((_baud.data && _baud.data.rows) || []).filter((r) => r.bulk_value != null && !r.reviewed);
}

function _bcorRenderBulk() {
  const el = document.getElementById("bpm-audit-bulk");
  const rows = _bcorClear();
  if (!rows.length) { el.innerHTML = ""; return; }
  const count = rows.filter((r) => !_bcor.skip.has(r.track_id)).length;
  const list = !_bcor.open ? "" : `<div class="table-responsive mt-3"><table class="table table-sm table-vcenter mb-2">
      <thead><tr><th></th><th>Track</th><th>Alt</th><th>Neu</th></tr></thead><tbody>${rows.map((r) => `<tr>
        <td><input type="checkbox" class="form-check-input bcor-pick" data-id="${_escapeHtml(r.track_id)}"
          aria-label="${_escapeHtml(`${r.artist || "–"} – ${r.title || "–"}`)} auswählen" ${_bcor.skip.has(r.track_id) ? "" : "checked"}></td>
        <td>${_escapeHtml(r.artist || "–")} – ${_escapeHtml(r.title || "–")}</td>
        <td>${_escapeHtml(String(r.tag_bpm))}</td><td><strong>${_escapeHtml(String(r.bulk_value))}</strong></td></tr>`).join("")}</tbody></table></div>
    <button type="button" class="btn btn-danger w-100 text-wrap bcor-write" ${count ? "" : "disabled"}>${count} BPM-Werte schreiben</button>`;
  el.innerHTML = `<div class="card"><div class="card-body">
    <div class="mb-2"><strong>${rows.length}</strong> klare Fälle: Der Tag steht auf dem doppelten Tempo, Referenz und Percival sagen den halben Wert.</div>
    <button type="button" class="btn btn-outline-primary w-100 text-wrap bcor-toggle" aria-expanded="${_bcor.open}">${_bcor.open ? "Liste schließen" : "Klare Fälle übernehmen"}</button>
    ${list}</div></div>`;
}

async function _bcorWriteBulk() {
  if (_bcor.busy || _bpm.busy) return;
  const rows = _bcorClear().filter((r) => !_bcor.skip.has(r.track_id));
  if (!rows.length) return;
  const ok = await ccConfirm({
    title: `${rows.length} BPM-Tags überschreiben?`,
    text: "Die ausgewählten Werte werden ersetzt. Für jede Datei wird ein Backup angelegt.",
    confirmLabel: `${rows.length} Werte schreiben`, danger: true,
  });
  if (!ok || _bcor.busy || _bpm.busy) return;
  _bcor.busy = true;
  try {
    const job = await ccApi("POST", `${_BCOR_API}/apply`, {
      scan_id: _baud.data.scan_id, confirmed: true,
      items: rows.map((r) => ({ track_id: r.track_id, new_bpm: r.bulk_value, individually_confirmed: false,
        overwrite_confirmed: true, source: "tag_audit_bulk" })),
    });
    _bcor.open = false;
    _bpmTrackJob(job.job_id);
  } catch (e) {
    ccToast("error", "Schreiben nicht gestartet", e.message);
  } finally {
    _bcor.busy = false;
  }
}

function _bcorRow(id) {
  return ((_baud.data && _baud.data.rows) || []).find((r) => r.track_id === id);
}

async function _bcorApply(row, value) {
  if (_bcor.busy || _bpm.busy) return;
  const ok = await ccConfirm({
    title: "BPM-Tag überschreiben?",
    text: `${row.artist || "–"} – ${row.title || "–"}: ${row.tag_bpm} BPM wird durch ${value} BPM ersetzt. Ein Backup wird angelegt.`,
    confirmLabel: `${value} BPM schreiben`, danger: true,
  });
  if (!ok || _bcor.busy || _bpm.busy) return;
  _bcor.busy = true;
  try {
    const job = await ccApi("POST", `${_BCOR_API}/apply`, {
      scan_id: _baud.data.scan_id, confirmed: true,
      items: [{ track_id: row.track_id, new_bpm: value, individually_confirmed: true,
        overwrite_confirmed: true, source: "tag_audit" }],
    });
    _bpmTrackJob(job.job_id);
  } catch (e) {
    ccToast("error", "Schreiben nicht gestartet", e.message);
  } finally {
    _bcor.busy = false;
  }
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
  const bulk = document.getElementById("bpm-audit-bulk");
  bulk.addEventListener("click", (ev) => {
    if (ev.target.closest(".bcor-toggle")) { _bcor.open = !_bcor.open; _bcorRenderBulk(); return; }
    if (ev.target.closest(".bcor-write")) _bcorWriteBulk();
  });
  bulk.addEventListener("change", (ev) => {
    const box = ev.target.closest(".bcor-pick");
    if (!box) return;
    box.checked ? _bcor.skip.delete(box.dataset.id) : _bcor.skip.add(box.dataset.id);
    _bcorRenderBulk();
  });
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
