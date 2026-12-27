// Music Intelligence › BPM Analyzer › Tag-Prüfung: Einzelkorrektur und Prüfvermerk
//
//   Übernehmen     POST /apply        nach Vorschau und Bestätigung (bpm_release.js), mit Backup und Journal
//   Tag ist richtig POST /tag-review  merkt den Vermerk, ändert keine Datei
//   Sammelvermerk  POST /tag-review/bulk  Tags behalten: plausibel oder ohne messbaren Takt
// Welche Werte erlaubt sind, entscheidet der Server.

const _BCOR_API = "/api/v1/music-intelligence/bpm";

const _bcor = { busy: false };

function _bcorClear() {
  return ((_baud.data && _baud.data.rows) || []).filter((r) => r.bulk_value != null && !r.reviewed);
}

function _bcorRenderBulk() {
  const el = document.getElementById("bpm-audit-bulk");
  const rows = _bcorClear();
  const plausible = _bcorPlausible().length;
  const beatless = _bcorBeatless().length;
  const card = (n, title, text, cls, label) => (!n ? "" : `<div class="col-md-6 col-xl"><div class="card card-sm h-100"><div class="card-body d-flex flex-column">
    <h3 class="mb-1"><strong>${n}</strong> ${title}</h3><div class="text-secondary small mb-3">${text}</div>
    <button type="button" class="btn btn-outline-primary mt-auto text-wrap bpm-act ${cls}" ${_bpm.busy ? "disabled" : ""}>${label}</button></div></div></div>`);
  el.innerHTML = rows.length + plausible + beatless ? `<div class="row g-2">
    ${card(rows.length, rows.length === 1 ? "klarer Fall" : "klare Fälle", "Halb oder doppelt gezählt; Messung oder Referenz spricht deutlich für den anderen Wert.", "bcor-review", "Werte gemeinsam ändern …")}
    ${card(plausible, plausible === 1 ? "plausibler Tag" : "plausible Tags", "Der Takt passt zum Tag. Der Vermerk ändert keine Musikdatei.", "bcor-plausible", "Gemeinsam als richtig vermerken …")}
    ${card(beatless, beatless === 1 ? "Tag ohne messbaren Takt" : "Tags ohne messbaren Takt", "Oft Skits und Zwischenspiele. Hier hilft keine Messung mehr.", "bcor-beatless", "Tags gemeinsam behalten …")}</div>` : "";
}

function _bcorPlausible() {
  return ((_baud.data && _baud.data.rows) || []).filter((r) => r.verdict.state === "PLAUSIBLE" && !r.reviewed);
}

function _bcorBeatless() {
  return ((_baud.data && _baud.data.rows) || []).filter((r) => r.verdict.state === "OPEN" && r.confirmable && !r.reviewed);
}

function _bcorOpenKeep(rows, reason, option) {
  if (!rows.length || _bcor.busy || _bpm.busy) return;
  _brelOpen({
    title: "Tags als geprüft vermerken",
    notice: `<p>${reason} Wählen Sie Zweifelsfälle ab.</p>`,
    note: { heads: ["Tag", option], foot: "Der Vermerk nimmt die Tracks aus der offenen Liste und lässt sich je Track wieder entfernen. Musikdateien bleiben unverändert." },
    items: rows.map((r) => ({ row: r, before: r.tag_bpm, after: (r.options || [])[0]?.bpm ?? "–", info: _baudWhy(r) })),
    pick: true,
    wording: (items) => ({ title: items.length === 1 ? "Tag als geprüft vermerken?" : `${items.length} Tags als geprüft vermerken?`,
      text: "Es wird keine Musikdatei geändert.", label: "Vermerken" }),
    send: _bcorSendKeep,
  });
}

async function _bcorSendKeep(items) {
  if (_bcor.busy) return false;
  _bcor.busy = true;
  try {
    const res = await ccApi("POST", `${_BCOR_API}/tag-review/bulk`, {
      scan_id: _baud.data.scan_id, track_ids: items.map(({ row }) => row.track_id), confirmed: true });
    ccToast(res.skipped.length ? "warning" : "ok", `${res.reviewed} Tag${res.reviewed === 1 ? "" : "s"} als geprüft vermerkt`,
      res.skipped.length ? `${res.skipped.length} übersprungen, weil sich ihr Stand geändert hat.` : "");
    await _baudLoad();
    _bpmAnnounce("bpm:reviewed");
    return true;
  } catch (e) {
    ccToast("error", "Vermerk nicht gespeichert", e.message);
    return false;
  } finally {
    _bcor.busy = false;
  }
}

const _bcorInfo = (r) => (r.reference && r.reference.bpm != null ? `Referenz ${_baudNum(r.reference.bpm)}` : _baudWhy(r));

function _bcorOpenBulk() {
  const rows = _bcorClear();
  if (!rows.length || _bcor.busy || _bpm.busy) return;
  _brelOpen({
    title: "Klare Fälle überschreiben",
    notice: `<div class="alert alert-danger" role="alert">${ccIcon("alert", "alert-icon")}<div>Diese Tracks haben einen gültigen BPM-Wert, der ersetzt wird.
      Der Takt bleibt gleich, nur die Zählweise wechselt. Hören Sie Stichproben an und wählen Sie Zweifelsfälle ab.</div></div>`,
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
  if (_bcor.busy) return false;
  _bcor.busy = true;
  try {
    await ccApi("POST", `${_BCOR_API}/tag-review`, { scan_id: _baud.data.scan_id, track_id: row.track_id, reviewed });
    row.reviewed = reviewed;
    row.open = !reviewed && row.verdict.state !== "CONFIRMED";
    _baudRenderSummary();
    _baudRenderRows();
    if (typeof _bpmAnnounce === "function") _bpmAnnounce("bpm:reviewed");
    return true;
  } catch (e) {
    ccToast("error", "Vermerk nicht gespeichert", e.message);
    return false;
  } finally {
    _bcor.busy = false;
  }
}

function _bcorBind() {
  document.getElementById("bpm-audit-bulk").addEventListener("click", (ev) => {
    if (ev.target.closest(".bcor-review")) _bcorOpenBulk();
    else if (ev.target.closest(".bcor-plausible")) _bcorOpenKeep(_bcorPlausible(), "Bei diesen Tracks passt der Takt zum Tag. Nicht ganz sicher ist, ob er halb oder doppelt gezählt wird: Im Vergleich mit Referenzen stimmte die übliche Zählweise bei rund drei von vier Titeln.", "Andere Zählweise");
    else if (ev.target.closest(".bcor-beatless")) _bcorOpenKeep(_bcorBeatless(), "Bei diesen Tracks ließ sich kein fester Takt messen. Ob der Tag stimmt, ist nicht belegt; der Vermerk hält nur fest, dass er so bleiben soll.", "Anderer Wert");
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
