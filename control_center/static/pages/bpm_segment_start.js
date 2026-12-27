// Music Intelligence › BPM Analyzer › Start der Segmentanalyse
//
//   Laden    GET  /segment-check?scope=…   Anzahl und Statusverteilung, read-only
//   Starten  POST /segment-check           Auswahl trifft allein der Server
// Zwei Umfänge: gültige, aber unsichere Tags (Tag-Prüfung) und offene Tracks ohne BPM (Vorschau).
// Der Lauf ergänzt nur den Analyse-Cache; Tags und Audiodateien bleiben unverändert.
// Fortschritt und Abbruch übernimmt die Job-Anzeige aus bpm_analyzer.js.

const _BSEG_API = "/api/v1/music-intelligence/bpm/segment-check";

const _BSEG_SCOPE = {
  tags: { host: "bpm-segment-start", tab: "bpm-tab-audit", button: "Unsichere BPM-Tags segmentweise prüfen" },
  open: { host: "bpm-segment-open", tab: "bpm-tab-preview", button: "Offene Tracks segmentweise prüfen" },
};
const _bseg = { data: {}, starting: false };

const _BSEG_LABEL = {
  LOW_CONFIDENCE: "Niedrige Confidence", HALF_DOUBLE_AMBIGUOUS: "Halb-/Doppeltempo offen",
  ok: "Sichere Analyse (ausgeschlossen)", implausible: "Unplausibel (ausgeschlossen)",
  failed: "Fehlgeschlagen (ausgeschlossen)", cache_missing: "Ohne Analyse (ausgeschlossen)",
  cache_stale: "Analyse veraltet (ausgeschlossen)", done: "Bereits segmentweise geprüft",
  STABLE: "Ergebnis: stabil", STABLE_WITH_OUTLIERS: "Ergebnis: stabil mit Ausreißern",
  MULTI_CLUSTER: "Ergebnis: mehrere Tempogruppen", UNSTABLE: "Ergebnis: instabil",
  INSUFFICIENT: "Ergebnis: zu wenige Segmente",
};

function _bsegEl(scope) { return document.getElementById(_BSEG_SCOPE[scope].host); }

function _bsegRender(scope) {
  const d = _bseg.data[scope];
  const el = _bsegEl(scope);
  if (!d || !d.scanned) { el.innerHTML = ""; return; }
  const busy = _bseg.starting || _bpm.busy;
  const button = (cls) => `<button type="button" class="btn ${cls} text-wrap bseg-start" ${d.startable && !busy ? "" : "disabled"}>${_escapeHtml(_BSEG_SCOPE[scope].button)}</button>`;
  if (scope === "open") {
    // In der Vorschau nur ein kurzer Hinweis, und nur solange es etwas zu messen gibt.
    el.innerHTML = !d.startable ? "" : `<div class="card mb-3"><div class="card-body d-flex flex-wrap align-items-center gap-3">
      <div class="flex-fill"><strong>${_escapeHtml(String(d.selected))}</strong> unsichere ${d.selected === 1 ? "Track ohne BPM hat" : "Tracks ohne BPM haben"} noch keine Segmentdaten.
        <div class="text-secondary small">Die Messung zeigt in den Track-Details, wie stabil das Tempo im Verlauf ist. Freigegeben wird weiterhin einzeln.</div></div>
      ${button("btn-outline-primary")}</div></div>`;
    return;
  }
  if (!d.startable) { el.innerHTML = ""; return; }
  const counts = Object.entries({ ...d.by_status, ...d.excluded, ...d.segments })
    .filter(([, n]) => n > 0)
    .map(([key, n]) => `<li>${_escapeHtml(_BSEG_LABEL[key] || key)}: <strong>${_escapeHtml(String(n))}</strong></li>`).join("");
  el.innerHTML = `<div class="card card-sm"><div class="card-body d-flex flex-wrap align-items-center gap-3">
    <div class="flex-fill"><strong>${_escapeHtml(String(d.selected))}</strong> ${d.selected === 1 ? "Titel ist" : "Titel sind"} noch nicht abschnittsweise gemessen.
      <div class="text-secondary small">Die Messung macht die Einschätzung sicherer und schreibt nichts.</div>
      <details class="small mt-1"><summary>Auswahl im Einzelnen</summary><ul class="mb-0 ps-3">${counts}</ul></details></div>
    ${button("btn-outline-primary w-100")}</div></div>`;
}

async function _bsegLoad(scope) {
  try {
    _bseg.data[scope] = await ccApi("GET", `${_BSEG_API}?scope=${scope}`);
    _bsegRender(scope);
  } catch (e) {
    if (e.status === 403) { _bsegEl(scope).innerHTML = ""; return; }
    ccState.error(_bsegEl(scope), e.message, () => _bsegLoad(scope));
  }
}

async function _bsegStart(scope) {
  const d = _bseg.data[scope];
  if (!d || !d.startable || _bseg.starting || _bpm.busy) return;
  const ok = await ccConfirm({
    title: `${d.selected} Segmentanalysen starten?`,
    text: "Vorhandene BPM-Tags und Audiodateien werden nicht verändert.",
    confirmLabel: "Analyse starten",
  });
  if (!ok || _bseg.starting || _bpm.busy) return;
  _bseg.starting = true;
  _bsegRender(scope);
  try {
    // Der Server prüft vor dem Start jede Datei per SHA-256; das dauert etwas.
    const job = await ccApi("POST", _BSEG_API, { scan_id: d.scan_id, expected_count: d.selected, confirmed: true, scope });
    _bseg.starting = false;
    _bpmTrackJob(job.job_id);
  } catch (e) {
    _bseg.starting = false;
    ccToast("error", "Segmentanalyse nicht gestartet", e.message);
    await _bsegLoad(scope);
  }
}

const _bsegLoaded = () => Object.keys(_bseg.data);

function _bsegBind() {
  Object.entries(_BSEG_SCOPE).forEach(([scope, { tab }]) => {
    document.querySelector(`a[href="#${tab}"]`)?.addEventListener("shown.bs.tab", () => _bsegLoad(scope));
    _bsegEl(scope).addEventListener("click", (ev) => { if (ev.target.closest(".bseg-start")) _bsegStart(scope); });
  });
  document.getElementById("bpm-reload-btn").addEventListener("click", () => _bsegLoaded().forEach(_bsegLoad));
  document.addEventListener("bpm:job-state", () => {
    _bsegLoaded().forEach(_bsegRender);
    if (_bpm.busy) return;
    _bsegLoaded().forEach(_bsegLoad);
    if (_baud.loaded) _baudLoad();
  });
}

_bsegBind();
