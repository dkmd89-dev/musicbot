// Music Intelligence › BPM Analyzer › Empfehlung bei mehreren möglichen Werten
//
// Welcher Wert empfohlen wird, entscheidet der Server (services/bpm/recommendation.py). Diese
// Datei erklärt die Empfehlung nur; sie wählt nichts aus und schreibt nichts.

// basis -> [Kurzgrund für die Liste, Erklärung für die Track-Details]
const _BREC_BASIS = {
  REFERENCE: ["", "Die Referenz liegt höchstens 4 % neben diesem Wert und passt zu keinem anderen."],
  REFERENCE_CONFLICT: ["passt zu keinem Wert", "Die Referenz passt nicht eindeutig zu einem der angebotenen Werte. Bitte nichts schreiben, solange das nicht geklärt ist."],
  EXACT: ["genau gemessen", "Das Tempo ist über den ganzen Track eindeutig messbar. Halb- oder Doppeltempo kam in diesem Bereich bei keinem der 84 Vergleichstracks vor."],
  LEVEL_SLOW: ["übliche Tempoebene", "Liegt der langsame Wert bei 84 BPM oder höher, stimmte er bei allen Vergleichstracks. Bei genau 83 BPM waren es 13 von 15."],
  LEVEL_FAST: ["übliche Tempoebene", "Liegt der langsame Wert unter 83 BPM, stimmte bei gut 7 von 10 Vergleichstracks der schnelle."],
  LEVEL_FAST_SEGMENTS: ["Segmente stützen ihn", "Der langsame Wert liegt unter 83 BPM und die Segmente sprechen für den schnellen. Das stimmte bei 92 von 107 Vergleichstracks."],
  SEGMENTS: ["Segmente stützen ihn", "Die Schätzer sind uneinig, die Segmente sprechen klar für diesen Wert. Das stimmte bei allen 7 Vergleichstracks; die Grundlage ist also klein."],
  UNDECIDED: ["Messung unentschieden", "Bei vergleichbaren Tracks traf keiner der Werte verlässlich zu. Bitte anhören oder eine Referenz suchen."],
};

function _brecRef(r) { return r.reference_bpm == null ? "" : `Referenz ${_bpmNum(r.reference_bpm, Number.isInteger(r.reference_bpm) ? null : 1)} BPM`; }

function _brecBadge(r) {
  if (r.bpm == null) return ccStatusBadge(r.basis === "REFERENCE_CONFLICT" ? "warn" : "neutral", "Keine Empfehlung");
  return r.certainty === "HIGH" ? ccStatusBadge("ok", `Empfohlen: ${r.bpm}`) : ccStatusBadge("step", `Eher ${r.bpm}`);
}

// Unter den Wertknöpfen in der Liste
function _brecCell(row) {
  const r = row.recommendation;
  if (!r || !_BREC_BASIS[r.basis]) return "";
  const why = [_brecRef(r), _BREC_BASIS[r.basis][0]].filter(Boolean).join(" ");
  return `<div class="mt-2 text-wrap">${_brecBadge(r)}<div class="text-secondary small">${_escapeHtml(why)}</div></div>`;
}

// Im Abschnitt „Entscheidung“ der Track-Details. Hier lässt sich eine passende Referenz direkt bestätigen.
function _brecDetails(row, reference) {
  const r = row && row.recommendation;
  if (!r || !_BREC_BASIS[r.basis]) return "";
  const found = r.reference_step === "CONFIRM" && reference && reference.reference;
  const step = found
    ? `<div class="mt-2">Halten Sie die Referenz für richtig, bestätigen Sie sie. Danach lässt sich genau ihr Wert schreiben.</div>
       <button type="button" class="btn btn-sm btn-primary mt-2 bref-choose" data-act="confirm" data-id="${_escapeHtml(row.track_id)}"
         data-ref="${_escapeHtml(found.ref_id)}">${ccIcon("check", "me-1")}${_escapeHtml(_brecRef(r))} bestätigen</button>`
    : r.reference_step === "WRITE" ? '<div class="mt-2">Die Referenz ist bestätigt. Ihr Wert steht unten unter „Sofort schreiben“ und im Reiter „Referenz-Abgleich“.</div>' : "";
  return `<div class="card mb-3"><div class="card-body">${_brecBadge(r)}
    <div class="small mt-1">${r.reference_bpm == null ? "" : `<strong>${_escapeHtml(_brecRef(r))}.</strong> `}${_escapeHtml(_BREC_BASIS[r.basis][1])}</div>${step}</div></div>`;
}

// Eine geänderte Zuordnung ändert die Empfehlung; Scan und Analyse sind davon nicht betroffen.
async function _brecRefresh() {
  if (!_bpm.preview || !_bpm.preview.scanned) return;
  try {
    _bpm.preview = await ccApi("GET", `${_BPM_API}/preview`);
  } catch (e) {
    ccToast("warning", "Empfehlungen nicht aktualisiert", "Bitte die Seite aktualisieren.");
    return;
  }
  _bpmRenderPreview();
  _bpmApplyBusy();
  _bcolSync();
}
