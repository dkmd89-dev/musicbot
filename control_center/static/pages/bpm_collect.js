// Music Intelligence › BPM Analyzer › Vormerken unsicherer Werte
//
// Werte für unsichere Tracks werden je Track gewählt, gesammelt und am Ende gemeinsam geprüft
// und geschrieben. Diese Datei sendet nichts: Vorschau und Bestätigung übernimmt das
// Freigabe-Panel, den Auftrag sendet bpm_analyzer.js, und der Server prüft jeden Track einzeln.
// Die Auswahl liegt nur in diesem Browser und übersteht ein Neuladen der Seite.

const _BCOL_KEY = "cc-bpm-collected";
const _BCOL_ACTIONS = ["REVIEW_REQUIRED", "SET_BPM"];
const _bcol = { picks: _bcolRead() };

function _bcolRead() {
  try {
    const raw = JSON.parse(localStorage.getItem(_BCOL_KEY) || "{}");
    return new Map(Object.entries(raw || {}).filter(([, bpm]) => Number.isInteger(bpm)));
  } catch (e) { return new Map(); }
}
function _bcolStore() {
  try { localStorage.setItem(_BCOL_KEY, JSON.stringify(Object.fromEntries(_bcol.picks))); }
  catch (e) { /* gesperrter Speicher: Die Auswahl gilt nur bis zum Neuladen */ }
}

function _bcolButton(row, bpm) {
  const on = _bcol.picks.get(row.track_id) === bpm;
  const tip = Boolean(row.recommendation && row.recommendation.bpm === bpm);
  return `<button type="button" class="btn btn-sm bpm-review-pick${on ? " btn-primary" : tip ? " btn-outline-primary" : ""}" aria-pressed="${on}" data-tip="${tip}"
    data-id="${_escapeHtml(row.track_id)}" data-bpm="${_escapeHtml(String(bpm))}"
    aria-label="${_escapeHtml(`${row.artist || "–"} – ${row.title || "–"}: ${bpm} BPM vormerken${tip ? ", empfohlen" : ""}`)}">${_escapeHtml(String(bpm))} BPM</button>`;
}

// Derselbe Wert noch einmal hebt die Vormerkung auf, ein anderer Wert ersetzt sie.
function _bcolToggle(id, bpm) {
  if (_bcol.picks.get(id) === bpm) _bcol.picks.delete(id); else _bcol.picks.set(id, bpm);
  _bcolStore();
  _bcolRender();
}

// Nur die Knöpfe umschalten: Neu zeichnen würde Fokus und Scrollposition verlieren.
function _bcolRender() {
  document.querySelectorAll(".bpm-review-pick").forEach((b) => {
    const on = _bcol.picks.get(b.dataset.id) === Number(b.dataset.bpm);
    b.classList.toggle("btn-primary", on);
    b.classList.toggle("btn-outline-primary", !on && b.dataset.tip === "true");
    b.setAttribute("aria-pressed", String(on));
  });
  const n = _bcol.picks.size;
  _bpmEl("bpm-collect-bar").classList.toggle("d-none", !n);
  _bpmEl("bpm-collect-count").textContent = n ? `${n} ${n === 1 ? "Wert" : "Werte"} vorgemerkt` : "";
}

// Nach jedem Laden: Geschriebene Tracks fallen still heraus. Ist ein Wert aus anderem Grund nicht
// mehr wählbar (neue Analyse, Datei entfernt), wird das gemeldet statt still übergangen.
function _bcolSync() {
  if (!_bpm.preview || !_bpm.preview.scanned) return;
  let lost = 0;
  [..._bcol.picks].forEach(([id, bpm]) => {
    const row = _bpmRowById(id);
    if (row && _BCOL_ACTIONS.includes(row.action) && row.candidates.includes(bpm)) return;
    _bcol.picks.delete(id);
    if (!row || row.existing_state !== "VALID") lost += 1;
  });
  _bcolStore();
  _bcolRender();
  if (lost) ccToast("warning", `${lost} ${lost === 1 ? "Vormerkung" : "Vormerkungen"} entfallen`, "Der Stand dieser Tracks hat sich geändert. Bitte neu wählen.");
}

// Merkt Empfehlungen vor, ohne eine eigene Wahl zu ändern. Ergebnis: Anzahl der neuen Werte.
function _bcolAddRecommended(onlyCertain) {
  let added = 0;
  _bpm.preview.rows.forEach((row) => {
    const tip = row.recommendation;
    const bpm = row.action === "SET_BPM" && row.bulk_eligible ? row.proposed_bpm
      : row.action === "REVIEW_REQUIRED" && tip && (tip.certainty === "HIGH" || !onlyCertain) ? tip.bpm : null;
    if (bpm == null || _bcol.picks.has(row.track_id)) return;
    _bcol.picks.set(row.track_id, bpm);
    added += 1;
  });
  _bcolStore();
  _bcolRender();
  return added;
}

function _bcolReview() {
  if (_bpm.busy) { ccToast("warning", "Ein Auftrag läuft", "Die Vormerkungen bleiben erhalten. Bitte danach erneut öffnen."); return; }
  const entries = [..._bcol.picks].map(([id, bpm]) => ({ row: _bpmRowById(id), bpm })).filter(({ row }) => row);
  if (entries.length) _bpmOpenApply("collect", entries);
}

async function _bcolClear() {
  const n = _bcol.picks.size;
  const sure = await ccConfirm({
    title: n === 1 ? "Vormerkung verwerfen?" : `${n} Vormerkungen verwerfen?`,
    text: "Musikdateien bleiben unverändert.", confirmLabel: "Verwerfen", danger: true,
  });
  if (!sure) return;
  _bcol.picks.clear();
  _bcolStore();
  _bcolRender();
  _bpmEl("bpm-search").focus();
}

function _bcolBind() {
  _bpmEl("bpm-collect-review").addEventListener("click", _bcolReview);
  _bpmEl("bpm-collect-clear").addEventListener("click", _bcolClear);
}
