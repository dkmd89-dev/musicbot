// Music Intelligence › BPM Analyzer › Track-Details: Ergebnis und Belege auf einen Blick
//
// Oberer Teil des Seitenpanels: Welches Tempo hat der Titel, wie sicher ist das und was ergaben die Messungen?
// Das Urteil und jede Bewertung kommen vom Server (/tag-audit, /preview); diese Datei stellt nur dar.

// Verhältnis einer Messung zum Tag
const _BSUM_RELATION = { SAME: "wie der Tag", HALF: "gleicher Takt, halb gezählt", DOUBLE: "gleicher Takt, doppelt gezählt", OTHER: "anderer Takt" };
const _bsumFits = (relation) => (relation == null ? null : relation !== "OTHER");
const _bsumBpm = (v) => (v == null ? "–" : String(Number(Number(v).toFixed(1))));

// ok: true passt, false widerspricht, null sagt nichts
function _bsumEvidence(ok, title, text, value, extra) {
  const [icon, color, said] = ok === true ? ["check", "green", "passt"] : ok === false ? ["alert", "yellow", "widerspricht"] : ["minus", "secondary", "ohne Aussage"];
  return `<li class="list-group-item px-0 py-2"><div class="d-flex align-items-center gap-3"><span class="text-${color}">${ccIcon(icon)}<span class="visually-hidden">${said}</span></span>
    <div class="flex-fill min-w-0"><div class="fw-medium">${title}</div><div class="small text-secondary">${text}</div></div>
    ${value ? `<div class="fw-medium text-nowrap">${value}</div>` : ""}</div>${extra || ""}</li>`;
}

// Ein Feld je Abschnitt des Titels
function _bsumStrip(fits) {
  const cell = (f) => `<span class="${f === true ? "bg-green" : f === false ? "bg-yellow" : "bg-secondary"}"></span>`;
  return `<div class="cc-bpm-strip mt-2" aria-hidden="true">${fits.map(cell).join("")}</div>`;
}

// Belege eines Tags aus der Tag-Prüfung
function _bsumAuditEvidence(audit) {
  const { evidence: e, segments: s } = audit.verdict;
  const m = e.measured, a = e.primary, b = e.secondary;
  // Bis rund 4 % daneben ist derselbe Takt gemeint, der Tag nur ungenau
  const near = (x) => x.relation === "OTHER" && [0.5, 1, 2].some((k) => Math.abs(x.bpm / (audit.tag_bpm * k) - 1) <= 0.045);
  const said = (x) => (near(x) ? "wenige BPM daneben" : _BSUM_RELATION[x.relation] || "kein Wert");
  const both = a.relation === b.relation;
  const estimators = both ? _bsumFits(a.relation) : _bsumFits(a.relation) && _bsumFits(b.relation);
  const ref = audit.reference;
  const refFits = ref.bpm == null ? null : ["MATCH", "SMALL_DEVIATION"].includes(ref.tag_relation);
  return _bsumEvidence(_bsumFits(m.relation), "Genaue Messung", m.bpm == null ? "kein eindeutiges Ergebnis" : said(m), _bsumBpm(m.bpm))
    + _bsumEvidence(estimators, "Zwei Schätzer", both ? said(a) : `Essentia: ${said(a)}<br>Percival: ${said(b)}`, `${_bsumBpm(a.bpm)} · ${_bsumBpm(b.bpm)}`)
    + (s ? _bsumEvidence(s.valid ? s.matching * 2 > s.valid : null, "Verlauf im Titel", `${s.matching} von ${s.valid} Abschnitten treffen den Takt`, "", _bsumStrip(s.fits)) : "")
    + _bsumEvidence(refFits, "Referenz", ref.bpm == null ? (ref.status === "AMBIGUOUS" ? "mehrere mögliche Treffer" : "keine vorhanden")
      : _escapeHtml(_BAUD_REF_STATUS[ref.status] || ref.status), ref.bpm == null ? "" : _bsumBpm(ref.bpm));
}

// Belege eines Tracks aus der Vorschau: Hier gibt es keinen Tag, mit dem sich etwas vergleichen ließe.
function _bsumPreviewEvidence(a) {
  const conf = a.quality && a.quality.confidence;
  return _bsumEvidence(a.exact_bpm == null ? null : true, "Genaue Messung", a.exact_bpm == null ? "kein eindeutiges Ergebnis" : "über den ganzen Titel eindeutig", _bsumBpm(a.exact_bpm))
    + _bsumEvidence(null, "Zwei Schätzer", "Essentia und Percival", `${_bsumBpm(a.raw_bpm)} · ${_bsumBpm(a.secondary_bpm)}`)
    + (conf ? _bsumEvidence(conf.ok == null ? null : conf.ok, "Sicherheit der Schätzung", conf.ok ? "ausreichend" : "unter der Schwelle", _escapeHtml(_bpmNum(a.confidence, 2))) : "");
}

function _bsumEvidenceList(d) {
  if (!d.audit && (!d.analysis || d.analysis.failed)) return "";
  return `<section class="mb-4" aria-labelledby="bpm-details-evidence"><h3 class="h4 mb-1" id="bpm-details-evidence">${d.audit ? "Messungen im Vergleich zum Tag" : "Messungen"}</h3>
    <ul class="list-group list-group-flush">${d.audit ? _bsumAuditEvidence(d.audit) : _bsumPreviewEvidence(d.analysis)}</ul></section>`;
}

// Kopf: aktuelles Tempo, bei einem Vorschlag daneben das neue
function _bsumHero(d) {
  const r = d.preview && d.preview.recommendation;
  const next = d.audit ? (d.audit.verdict.state === "CHANGE" && !d.audit.reviewed ? d.audit.verdict.bpm : null)
    : d.preview ? d.preview.proposed_bpm ?? (r ? r.bpm : null) : null;
  const badge = d.audit ? _baudVerdictBadge(d.audit) : _bpmStatusBadge(d.analysis);
  const text = d.audit ? _baudWhy(d.audit, true) : (d.preview && d.preview.reason) || "";
  const number = (label, v, cls) => `<div><div class="subheader">${label}</div><div class="cc-bpm-number ${cls}">${_escapeHtml(_bpmNum(v))}</div></div>`;
  const shown = next != null && next !== d.tag;
  return `<div class="card mb-3"><div class="card-body">
    <div class="d-flex flex-wrap align-items-end gap-3 mb-2">${number(d.tag == null ? "Ohne BPM" : "Tag", d.tag, shown ? "text-secondary" : "")}
      ${shown ? `<div class="pb-1 text-secondary">${ccIcon("arrow-right")}</div>${number("Vorschlag", next, "text-teal")}` : ""}
      <div class="ms-auto">${badge}</div></div>
    <div class="text-secondary">${_escapeHtml(text)}</div></div></div>`;
}
