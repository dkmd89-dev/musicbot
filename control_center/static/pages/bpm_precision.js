// Music Intelligence › BPM Analyzer › Tag-Prüfung: ungenaue Tags korrigieren
//
//   Laden     GET  /tag-precision              read-only
//   Messen    POST /analyze (scope precision)  ergänzt nur den Analyse-Cache
//   Schreiben POST /apply                      nach Vorschau und Bestätigung (bpm_release.js)
// Halb-/Doppeltempo wird hier nie geändert. Welcher Wert erlaubt ist, prüft der Server je Track.

const _BPRE_API = "/api/v1/music-intelligence/bpm";
const _BPRE_MAX = 500; // so viele Tracks nimmt eine Freigabe auf dem Server an
const _bpre = { data: null, sending: false };

async function _bpreLoad() {
  const el = document.getElementById("bpm-precision");
  try {
    _bpre.data = await ccApi("GET", `${_BPRE_API}/tag-precision`);
    _bpreRender();
  } catch (e) {
    if (e.status === 403) { el.innerHTML = ""; return; } // den Hinweis zeigt schon die Tag-Prüfung
    ccState.error(el, e.message, _bpreLoad);
  }
}

function _bpreRender() {
  const el = document.getElementById("bpm-precision");
  const d = _bpre.data;
  if (!d || !d.scanned) { el.innerHTML = ""; return; }
  const n = d.rows.length;
  const off = _bpm.busy ? "disabled" : "";
  const minutes = Math.max(1, Math.round(d.measurable / 100));
  const measure = !d.measurable ? "" : `<div class="mb-2"><strong>${_escapeHtml(String(d.measurable))}</strong> ${d.measurable === 1 ? "Tag ist" : "Tags sind"} noch nicht genau gemessen.
      Das dauert ungefähr ${minutes} ${minutes === 1 ? "Minute" : "Minuten"} und schreibt nichts.</div>
    <button type="button" class="btn ${n ? "" : "btn-primary "}bpm-act bpre-measure" ${off}>Vorhandene Tags genau messen</button>`;
  const fix = !n ? "" : `<div class="mb-2"><strong>${_escapeHtml(String(n))}</strong> ${n === 1 ? "Tag liegt" : "Tags liegen"} wenige BPM neben dem genau gemessenen Tempo.</div>
    <button type="button" class="btn btn-primary bpm-act bpre-fix" ${off}>Ungenaue Tags prüfen …</button>`;
  // Ohne Arbeit bleibt nur eine Zeile: Die Karte soll nicht von der Liste ablenken.
  el.innerHTML = !measure && !fix ? `<div class="text-secondary small">${ccIcon("check", "icon-sm text-green me-1")}Alle Tags sind genau gemessen, keiner braucht eine Korrektur.</div>`
    : `<div class="card"><div class="card-body"><h3 class="mb-2">Genauigkeit der Tags</h3>${fix}${fix && measure ? '<hr class="my-3">' : ""}${measure}</div></div>`;
}

function _bpreOpen() {
  if (_bpre.sending || _bpm.busy || !_bpre.data) return;
  const rows = _bpre.data.rows.slice(0, _BPRE_MAX);
  if (!rows.length) return;
  const more = _bpre.data.rows.length - rows.length;
  _brelOpen({
    title: "Ungenaue Tags korrigieren",
    notice: `<div class="alert alert-warning" role="alert">${ccIcon("alert", "alert-icon")}<div>Vorhandene BPM-Werte werden ersetzt. Halb- und Doppeltempo bleibt, wie es ist.
      Größere Abweichungen stehen oben; wählen Sie Zweifelsfälle ab.${more ? ` Weitere ${more} folgen in einem zweiten Durchgang.` : ""}</div></div>`,
    items: rows.map((r) => ({ row: r, before: r.tag_bpm, after: r.exact_bpm,
      info: `Feinmessung${r.reference_bpm == null ? "" : `, Referenz ${_bpmNum(r.reference_bpm, Number.isInteger(r.reference_bpm) ? null : 1)}`}` })),
    pick: true,
    send: _bpreSend,
  });
}

async function _bpreSend(items) {
  if (_bpre.sending) return false;
  _bpre.sending = true;
  try {
    const job = await ccApi("POST", `${_BPRE_API}/apply`, {
      scan_id: _bpre.data.scan_id, confirmed: true,
      items: items.map(({ row, after }) => ({ track_id: row.track_id, new_bpm: after,
        individually_confirmed: false, overwrite_confirmed: true, source: "tag_precision" })),
    });
    _bpmTrackJob(job.job_id);
    return true;
  } catch (e) {
    ccToast("error", "Schreiben nicht gestartet", e.message);
    if (e.status === 409) await _bpreLoad();
    return false;
  } finally {
    _bpre.sending = false;
  }
}

function _bpreBind() {
  document.getElementById("bpm-precision").addEventListener("click", (ev) => {
    if (ev.target.closest(".bpre-measure")) _bpmStart("/analyze", { scope: "precision" }, "Messung");
    else if (ev.target.closest(".bpre-fix")) _bpreOpen();
  });
  const tab = document.querySelector('a[href="#bpm-tab-audit"]');
  if (tab) tab.addEventListener("shown.bs.tab", () => { if (!_bpre.data) _bpreLoad(); });
  document.getElementById("bpm-reload-btn").addEventListener("click", () => { if (_bpre.data) _bpreLoad(); });
  // Nach jedem Job (Messung, Scan, Schreiben) und nach einem Prüfvermerk hat sich die Liste geändert.
  document.addEventListener("bpm:job-state", () => { if (_bpre.data && !_bpm.busy) _bpreLoad(); });
  document.addEventListener("bpm:reviewed", () => { if (_bpre.data) _bpreLoad(); });
}

_bpreBind();
