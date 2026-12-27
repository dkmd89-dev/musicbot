// Music Intelligence › BPM Analyzer › Automatisch vorbereiten
//
// Ein Klick führt die vorhandenen Schritte nacheinander aus: Scan, Analyse, Segmentprüfung und die
// Messung vorhandener Tags.
// Danach sind alle sicheren Werte vorgemerkt und das Freigabe-Panel ist offen. Geschrieben wird
// erst nach der Bestätigung dort; wird die Seite vorher geschlossen, passiert nichts weiter.

const _bauto = { step: null };

function _bautoHtml() {
  const o = _bpm.overview;
  const measure = _bov.steps && _bov.steps.steps.some((s) => s.code === "MEASURE_TAGS");
  if (!(o.missing + o.invalid) && !o.pending && !measure) return "";
  return `<div class="card mb-3"><div class="card-body d-flex flex-wrap align-items-center gap-3">
    <div class="flex-fill"><h3 class="mb-1">Automatisch vorbereiten</h3>
      <div class="text-secondary" id="bauto-text" role="status"></div></div>
    <button type="button" class="btn btn-primary bauto-start" id="bauto-start">${ccIcon("refresh", "me-1")}Starten</button></div></div>`;
}

function _bautoSync() {
  const text = document.getElementById("bauto-text");
  const btn = document.getElementById("bauto-start");
  if (!text || !btn) return;
  text.textContent = _bauto.step || "Scannt, misst und merkt sichere Werte vor. Sie bestätigen am Ende einmal.";
  btn.disabled = _bpm.busy || Boolean(_bauto.step) || (_bpm.overview || {}).engine_available === false;
}

function _bautoSay(step) { _bauto.step = step; _bautoSync(); }

// Wartet auf das Ende eines Jobs. bpm:job-state meldet auch den Beginn, deshalb zählt busy.
async function _bautoJob(path, body) {
  const job = await ccApi("POST", `${_BPM_API}${path}`, body);
  const ended = new Promise((resolve) => {
    const check = () => { if (!_bpm.busy) { document.removeEventListener("bpm:job-state", check); resolve(); } };
    document.addEventListener("bpm:job-state", check);
  });
  _bpm.busy = true;
  _bpmTrackJob(job.job_id);
  await ended;
  if (!_bpm.lastJob || _bpm.lastJob.status !== "SUCCEEDED") throw new Error("Der Schritt wurde nicht abgeschlossen. Der Grund steht oben auf der Seite.");
}

async function _bautoRun() {
  if (_bauto.step || _bpm.busy) return;
  try {
    _bautoSay("Schritt 1 von 4: Bibliothek wird gelesen …");
    await _bautoJob("/scan");
    if (_bpm.overview.missing + _bpm.overview.invalid) {
      _bautoSay("Schritt 2 von 4: Tempo wird gemessen …");
      await _bautoJob("/analyze", { scope: "eligible" });
      _bautoSay("Schritt 3 von 4: Unsichere Tracks werden abschnittsweise geprüft …");
      const seg = await ccApi("GET", `${_BPM_API}/segment-check?scope=open`);
      if (seg.startable) await _bautoJob("/segment-check", { scan_id: seg.scan_id, expected_count: seg.selected, confirmed: true, scope: "open" });
    }
    const tags = await _bautoTags();
    _bautoSay(null);
    _bautoFinish(tags);
  } catch (e) {
    ccToast("error", "Vorbereitung angehalten", e.message);
  } finally {
    _bautoSay(null);
  }
}

// Vorhandene Tags mit unsicherer Analyse: fehlende Messungen und Abschnitte nachholen
async function _bautoTags() {
  _bautoSay("Schritt 4 von 4: Vorhandene Tags werden genauer gemessen …");
  const { measurable } = await ccApi("GET", `${_BPM_API}/tag-precision`);
  if (measurable) await _bautoJob("/analyze", { scope: "precision" });
  const seg = await ccApi("GET", `${_BPM_API}/segment-check?scope=tags`);
  if (seg.startable) await _bautoJob("/segment-check", { scan_id: seg.scan_id, expected_count: seg.selected, confirmed: true, scope: "tags" });
  return measurable;
}

function _bautoFinish(tags) {
  _bcolAddRecommended(true);
  const rest = _bpm.preview.rows.filter((r) => r.action === "REVIEW_REQUIRED" && !_bcol.picks.has(r.track_id)).length;
  if (!_bcol.picks.size) { ccToast("ok", "Vorbereitung abgeschlossen", rest ? `Keine sicheren Werte; ${rest} Tracks brauchen Ihre Entscheidung.` : tags ? `${tags} ${tags === 1 ? "Tag" : "Tags"} gemessen. Die Vorschläge stehen in der Tag-Prüfung.` : "Es gibt keine offenen Tracks."); return; }
  if (rest) ccToast("ok", "Vorbereitung abgeschlossen", `${rest} Tracks brauchen noch Ihre Entscheidung.`);
  _bcolReview();
}

function _bautoPick(onlyCertain) {
  const n = _bcolAddRecommended(onlyCertain);
  ccToast(n ? "ok" : "warning", n ? `${n} ${n === 1 ? "Wert" : "Werte"} vorgemerkt` : "Keine weiteren Empfehlungen",
    n ? "Geschrieben wird erst nach „Prüfen und schreiben“." : "Offene Tracks brauchen Ihre Entscheidung.");
}

document.addEventListener("DOMContentLoaded", () => {
  _bpmEl("bpm-pick-certain").addEventListener("click", () => _bautoPick(true));
  _bpmEl("bpm-pick-all").addEventListener("click", () => _bautoPick(false));
});
