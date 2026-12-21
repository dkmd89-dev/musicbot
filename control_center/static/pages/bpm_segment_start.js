// Music Intelligence › BPM Analyzer › Tag-Prüfung: Start der Segmentanalyse
//
//   Laden    GET  /segment-check   Anzahl und Statusverteilung, read-only
//   Starten  POST /segment-check   Auswahl trifft allein der Server
// Der Lauf ergänzt nur den Analyse-Cache; Tags und Audiodateien bleiben unverändert.
// Fortschritt und Abbruch übernimmt die Job-Anzeige aus bpm_analyzer.js.

const _BSEG_API = "/api/v1/music-intelligence/bpm/segment-check";

const _bseg = { data: null, starting: false };

const _BSEG_LABEL = {
  LOW_CONFIDENCE: "Niedrige Confidence", HALF_DOUBLE_AMBIGUOUS: "Halb-/Doppeltempo offen",
  ok: "Sichere Analyse (ausgeschlossen)", implausible: "Unplausibel (ausgeschlossen)",
  failed: "Fehlgeschlagen (ausgeschlossen)", cache_missing: "Ohne Analyse (ausgeschlossen)",
  cache_stale: "Analyse veraltet (ausgeschlossen)", done: "Bereits segmentweise geprüft",
  STABLE: "Ergebnis: stabil", STABLE_WITH_OUTLIERS: "Ergebnis: stabil mit Ausreißern",
  MULTI_CLUSTER: "Ergebnis: mehrere Tempogruppen", UNSTABLE: "Ergebnis: instabil",
  INSUFFICIENT: "Ergebnis: zu wenige Segmente",
};

function _bsegEl() { return document.getElementById("bpm-segment-start"); }

function _bsegRender() {
  const d = _bseg.data;
  const el = _bsegEl();
  if (!d || !d.scanned) { el.innerHTML = ""; return; }
  const counts = Object.entries({ ...d.by_status, ...d.excluded, ...d.segments })
    .filter(([, n]) => n > 0)
    .map(([key, n]) => `<li>${_escapeHtml(_BSEG_LABEL[key] || key)}: <strong>${_escapeHtml(String(n))}</strong></li>`).join("");
  const busy = _bseg.starting || _bpm.busy;
  const hint = d.startable ? "" : '<div class="text-secondary small mt-2">Kein Titel wartet auf eine Segmentanalyse.</div>';
  el.innerHTML = `<div class="card"><div class="card-body">
    <div class="mb-2"><strong>${_escapeHtml(String(d.selected))}</strong> Titel für die Segmentanalyse gefunden</div>
    <ul class="small mb-3 ps-3">${counts}</ul>
    <button type="button" class="btn btn-primary w-100 text-wrap bseg-start" ${d.startable && !busy ? "" : "disabled"}>Unsichere BPM-Tags segmentweise prüfen</button>
    ${hint}</div></div>`;
}

async function _bsegLoad() {
  try {
    _bseg.data = await ccApi("GET", _BSEG_API);
    _bsegRender();
  } catch (e) {
    if (e.status === 403) { _bsegEl().innerHTML = ""; return; }
    ccState.error(_bsegEl(), e.message, _bsegLoad);
  }
}

async function _bsegStart() {
  const d = _bseg.data;
  if (!d || !d.startable || _bseg.starting || _bpm.busy) return;
  const ok = await ccConfirm({
    title: `${d.selected} Segmentanalysen starten?`,
    text: "Vorhandene BPM-Tags und Audiodateien werden nicht verändert.",
    confirmLabel: "Analyse starten",
  });
  if (!ok || _bseg.starting || _bpm.busy) return;
  _bseg.starting = true;
  _bsegRender();
  try {
    // Der Server prüft vor dem Start jede Datei per SHA-256; das dauert etwas.
    const job = await ccApi("POST", _BSEG_API, { scan_id: d.scan_id, expected_count: d.selected, confirmed: true });
    _bseg.starting = false;
    _bpmTrackJob(job.job_id);
  } catch (e) {
    _bseg.starting = false;
    ccToast("error", "Segmentanalyse nicht gestartet", e.message);
    await _bsegLoad();
  }
}

function _bsegBind() {
  const tab = document.querySelector('a[href="#bpm-tab-audit"]');
  if (tab) tab.addEventListener("shown.bs.tab", _bsegLoad);
  document.getElementById("bpm-reload-btn").addEventListener("click", () => { if (_bseg.data) _bsegLoad(); });
  _bsegEl().addEventListener("click", (ev) => { if (ev.target.closest(".bseg-start")) _bsegStart(); });
  document.addEventListener("bpm:job-state", () => {
    if (!_bseg.data) return;
    _bsegRender();
    if (!_bpm.busy) {
      _bsegLoad();
      if (_baud.loaded) _baudLoad();
    }
  });
}

_bsegBind();
