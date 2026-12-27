// Music Intelligence › BPM Analyzer › Tag-Prüfung: Werte vormerken, gemeinsam schreiben, Prüfvermerk
//
//   Vormerken      sendet nichts; die Auswahl liegt nur in diesem Browser und übersteht ein Neuladen
//   Schreiben      POST /apply        nach Vorschau und Bestätigung (bpm_release.js), mit Backup und Journal
//   Tag ist richtig POST /tag-review  merkt den Vermerk, ändert keine Datei
//   Sammelvermerk  POST /tag-review/bulk  Tags behalten: plausibel oder ohne messbaren Takt
// Welche Werte erlaubt sind, entscheidet der Server.

const _BCOR_API = "/api/v1/music-intelligence/bpm";

const _BCOR_KEY = "cc-bpm-tag-picks";
const _BCOR_MAX = 500; // so viele Tracks nimmt eine Freigabe auf dem Server an

const _bcor = { busy: false, picks: _bcorRead() };

function _bcorRead() {
  try {
    const raw = JSON.parse(localStorage.getItem(_BCOR_KEY) || "{}");
    return new Map(Object.entries(raw || {}).filter(([, bpm]) => Number.isInteger(bpm)));
  } catch (e) { return new Map(); }
}
function _bcorStore() {
  try { localStorage.setItem(_BCOR_KEY, JSON.stringify(Object.fromEntries(_bcor.picks))); }
  catch (e) { /* gesperrter Speicher: Die Auswahl gilt nur bis zum Neuladen */ }
}

const _bcorPickLabel = (bpm, on) => `${bpm} BPM ${on ? "vorgemerkt" : "vormerken"}`;

function _bcorPickButton(row, bpm, cls) {
  const on = _bcor.picks.get(row.track_id) === bpm;
  return `<button type="button" class="btn ${on ? "btn-primary" : "btn-outline-primary"} ${cls}" aria-pressed="${on}"
      data-id="${_escapeHtml(row.track_id)}" data-bpm="${_escapeHtml(String(bpm))}">${_escapeHtml(_bcorPickLabel(bpm, on))}</button>`;
}

// Derselbe Wert noch einmal hebt die Vormerkung auf, ein anderer ersetzt sie. Ergebnis: ist er jetzt vorgemerkt?
function _bcorToggle(id, bpm) {
  const on = _bcor.picks.get(id) !== bpm;
  if (on) _bcor.picks.set(id, bpm); else _bcor.picks.delete(id);
  _bcorStore();
  _bcorRenderPicks();
  return on;
}

// Nur die Knöpfe umschalten: Neu zeichnen würde Fokus und Scrollposition verlieren.
function _bcorRenderPicks() {
  document.querySelectorAll(".baud-apply").forEach((b) => {
    const on = _bcor.picks.get(b.dataset.id) === Number(b.dataset.bpm);
    b.classList.toggle("btn-primary", on);
    b.classList.toggle("btn-outline-primary", !on);
    b.setAttribute("aria-pressed", String(on));
    b.textContent = _bcorPickLabel(b.dataset.bpm, on);
  });
  const n = _bcor.picks.size;
  document.getElementById("bpm-tag-collect-bar").classList.toggle("d-none", !n);
  document.getElementById("bpm-tag-collect-count").textContent = n ? `${n} ${n === 1 ? "Wert" : "Werte"} vorgemerkt` : "";
}

// Nach jedem Laden: Geschriebene und als richtig vermerkte Tags fallen still heraus. Bietet der Server
// einen Wert nicht mehr an, wird das gemeldet statt still übergangen.
function _bcorSync() {
  if (!_baud.data || !_baud.data.scanned) return;
  let lost = 0;
  [..._bcor.picks].forEach(([id, bpm]) => {
    const row = _bcorRow(id);
    if (row && !row.reviewed && (row.options || []).some((o) => o.bpm === bpm)) return;
    _bcor.picks.delete(id);
    if (!row || (!row.reviewed && row.tag_bpm !== bpm)) lost += 1;
  });
  _bcorStore();
  _bcorRenderPicks();
  if (lost) ccToast("warning", `${lost} ${lost === 1 ? "Vormerkung" : "Vormerkungen"} entfallen`, "Der Stand dieser Tracks hat sich geändert. Bitte neu wählen.");
}

function _bcorOpenPicks() {
  if (_bpm.busy) { ccToast("warning", "Ein Auftrag läuft", "Die Vormerkungen bleiben erhalten. Bitte danach erneut öffnen."); return; }
  const all = [..._bcor.picks].map(([id, bpm]) => ({ row: _bcorRow(id), bpm })).filter(({ row }) => row);
  if (!all.length || _bcor.busy) return;
  const more = all.length - _BCOR_MAX;
  _brelOpen({
    title: "Vorgemerkte Werte schreiben",
    notice: `<div class="alert alert-danger" role="alert">${ccIcon("alert", "alert-icon")}<div>Diese Tracks haben einen gültigen BPM-Wert, der ersetzt wird.
      Abgewählte Tracks bleiben vorgemerkt.${more > 0 ? ` Weitere ${more} folgen in einem zweiten Durchgang.` : ""}</div></div>`,
    items: all.slice(0, _BCOR_MAX).map(({ row, bpm }) => ({ row, before: row.tag_bpm, after: bpm,
      info: _baudKind(row, (row.options || []).find((o) => o.bpm === bpm) || { bpm, kinds: [""] }) })),
    pick: true,
    send: (items) => _bcorSend(items, "tag_audit"),
  });
}

async function _bcorClearPicks() {
  const n = _bcor.picks.size;
  const sure = await ccConfirm({
    title: n === 1 ? "Vormerkung verwerfen?" : `${n} Vormerkungen verwerfen?`,
    text: "Musikdateien bleiben unverändert.", confirmLabel: "Verwerfen", danger: true,
  });
  if (!sure) return;
  _bcor.picks.clear();
  _bcorStore();
  _bcorRenderPicks();
  document.getElementById("bpm-audit-search").focus();
}

function _bcorClear() {
  return ((_baud.data && _baud.data.rows) || []).filter((r) => r.bulk_value != null && !r.reviewed);
}

function _bcorRenderBulk() {
  _bcorSync();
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
  document.getElementById("bpm-tag-collect-review").addEventListener("click", _bcorOpenPicks);
  document.getElementById("bpm-tag-collect-clear").addEventListener("click", _bcorClearPicks);
  document.getElementById("bpm-audit-bulk").addEventListener("click", (ev) => {
    if (ev.target.closest(".bcor-review")) _bcorOpenBulk();
    else if (ev.target.closest(".bcor-plausible")) _bcorOpenKeep(_bcorPlausible(), "Bei diesen Tracks passt der Takt zum Tag. Nicht ganz sicher ist, ob er halb oder doppelt gezählt wird: Im Vergleich mit Referenzen stimmte die übliche Zählweise bei rund drei von vier Titeln.", "Andere Zählweise");
    else if (ev.target.closest(".bcor-beatless")) _bcorOpenKeep(_bcorBeatless(), "Bei diesen Tracks ließ sich kein fester Takt messen. Ob der Tag stimmt, ist nicht belegt; der Vermerk hält nur fest, dass er so bleiben soll.", "Anderer Wert");
  });
  document.getElementById("bpm-audit-content").addEventListener("click", (ev) => {
    const apply = ev.target.closest(".baud-apply");
    if (apply) { _bcorToggle(apply.dataset.id, Number(apply.dataset.bpm)); return; }
    const review = ev.target.closest(".baud-review");
    if (!review) return;
    const row = _bcorRow(review.dataset.id);
    if (row) _bcorReview(row, review.dataset.reviewed === "true");
  });
}

_bcorBind();
