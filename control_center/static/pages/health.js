// control_center/static/pages/health.js
// JS für die konsolidierte Health-Seite (api_health.md) — vereint
// MusicBot Doctor (vormals health.html), Library Health Review (vormals
// findings.html), Repair MusicBot (vormals repairs.html) und die
// Job-Liste (vormals jobs.html) auf einer Seite. Reine Wiederverwendung
// bestehender Panel-Logik (unveraendert aus den vier Vorseiten
// uebernommen) plus drei neue Ergaenzungen: Score-History-Anzeige,
// Health-Scan als Job, Findings-Filter (Severity/Kategorie) und
// Repair-History/-Statistik. Layout A (Tabs): Kopf mit Score/Kennzahlen/
// Navidrome-Chip, darunter die Tabler-Tabs Findings | Repair | Cover | Musicbrainz | Verlauf.
// Es wurden nur Render-Funktionen umgestellt, die Job-/Polling-/API-Logik
// ist unveraendert. Nutzt die gemeinsamen Helfer aus
// common.js (apiUrl()/_loadInto()/_escapeHtml()/showOnly()/checkAuth()) —
// keine Duplikate.

// ── A) MusicBot Doctor ──────────────────────────────────────────────────

// _HEALTH_STATUS_COLOR lebt seit Phase E (CC-LIB-FINAL) in common.js
// (zweiter Konsument: library.html's Library-Health-Karte) - reine
// Verschiebung, keine Verhaltensaenderung.

function _healthNumber(n) {
  return typeof n === "number" ? n.toLocaleString("de-DE") : _escapeHtml(String(n));
}

// Signatur (el, data) ist der _loadInto()-Vertrag (renderFn(el, body)). Bis zum
// Layout-A-Umbau hiess sie renderHealth(data): _loadInto uebergab das DOM-
// Element als `data`, die Kacheln zeigten immer "Keine Dateien in der Library
// gefunden." (Score "–") — auch bei gueltigem /health/cached-Report.
function renderHealth(el, data) {
  if (!data.library || !data.library.files) {
    el.innerHTML = '<div class="col-12"><p class="mb-0">Keine Dateien in der Library gefunden.</p></div>';
    return;
  }
  const hasScore = data.health.score != null;
  const score = hasScore ? data.health.score : "–";
  const status = data.health.status || "UNSCORED";
  const color = _HEALTH_STATUS_COLOR[status] || "secondary";
  const pct = hasScore ? Math.max(0, Math.min(100, Number(score))) : 0;
  el.innerHTML = `
    <div class="col-12 col-md-6">
      <div class="subheader">Health Score</div>
      <div class="d-flex align-items-baseline gap-2">
        <div class="h1 mb-0">${_escapeHtml(String(score))}</div>
        <span class="badge bg-${color}-lt">${_escapeHtml(status)}</span>
      </div>
      ${hasScore ? `<div class="progress progress-sm mt-2"><div class="progress-bar bg-${color}" style="width: ${pct}%" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"></div></div>` : ""}
    </div>
    <div class="col-4 col-md-2"><div class="subheader">Dateien</div><div class="h2 mb-0">${_healthNumber(data.library.files)}</div></div>
    <div class="col-4 col-md-2"><div class="subheader">Artists</div><div class="h2 mb-0">${_healthNumber(data.library.artists)}</div></div>
    <div class="col-4 col-md-2"><div class="subheader">Alben</div><div class="h2 mb-0">${_healthNumber(data.library.albums)}</div></div>
  `;
}
function loadHealth() {
  return _loadInto("health-tiles", "/api/v1/library/health/cached", renderHealth);
}

// _sparklineSvg() lebt seit Phase E (CC-LIB-FINAL) in common.js (zweiter
// Konsument: library.html's Library-Health-Karte) - reine Verschiebung,
// keine Verhaltensaenderung.

function renderScoreHistory(el, body) {
  if (!body.entries.length) {
    el.innerHTML = '<span>Noch kein Score-Verlauf vorhanden — nach dem ersten Health-Scan sichtbar.</span>';
    return;
  }
  const last = body.entries[body.entries.length - 1];
  const facts = [];
  facts.push(`${body.entries.length} Lauf/Läufe`);
  if (last.timestamp) facts.push("zuletzt gescannt " + _escapeHtml(new Date(last.timestamp).toLocaleString()));
  if (last.total_issues != null) facts.push(_healthNumber(last.total_issues) + " offene Issues laut Scan");
  if (last.total_files != null) facts.push(_healthNumber(last.total_files) + " Dateien");
  el.innerHTML = `<div class="subheader mb-1">Score-Verlauf</div>${_sparklineSvg(body.entries)}<div class="mt-1">${facts.join(" · ")}</div>`;
}
function loadScoreHistory() {
  return _loadInto("score-history-content", "/api/v1/library/health/score-history?limit=20", renderScoreHistory);
}

// ── Gemeinsame Job-Anzeige (UI-Standard Abschnitt 9) ─────────────────────
// Health-Scan, SAFE_AUTOMATIC und L3 zeigen denselben Aufbau: Status-Badge,
// Fortschrittsbalken und Meldung; Log-Auszüge im Terminal-Stil.
function _jobRunningHtml(job) {
  const pct = Math.max(0, Math.min(100, Math.round(job.progress || 0)));
  const label = job.status === "PENDING" ? "Wartet" : "Läuft";
  return '<div class="d-flex align-items-center gap-2 mb-1">'
    + ccStatusBadge(ccStatusKind(job.status), label)
    + `<span class="small text-secondary text-truncate">${_escapeHtml(job.message || "")}</span>`
    + `<span class="small text-secondary ms-auto">${pct} %</span></div>`
    + `<div class="progress progress-sm"><div class="progress-bar bg-teal" style="width: ${pct}%" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"></div></div>`;
}
function _jobResultHtml(kind, label, text) {
  return `<div class="d-flex align-items-start gap-2">${ccStatusBadge(kind, label)}`
    + (text ? `<span class="small">${text}</span>` : "") + "</div>";
}
function _jobTailHtml(tail) {
  if (!tail) return "";
  return `<pre class="cc-terminal rounded p-2 mt-2 mb-0">${_escapeHtml(tail.slice(-1200))}</pre>`;
}

let _healthScanJobPollTimer = null;
let _currentHealthScanJobId = null;

function _stopHealthScanJobPolling() {
  if (_healthScanJobPollTimer) { clearInterval(_healthScanJobPollTimer); _healthScanJobPollTimer = null; }
}

function _renderHealthScanJobStatus(job) {
  const el = document.getElementById("health-scan-job-content");
  const startBtn = document.getElementById("health-scan-btn");

  if (job.status === "PENDING" || job.status === "RUNNING") {
    startBtn.disabled = true;
    el.innerHTML = _jobRunningHtml(job);
    return;
  }

  startBtn.disabled = false;
  _stopHealthScanJobPolling();

  if (job.status === "SUCCEEDED") {
    el.innerHTML = _jobResultHtml("ok", "Fertig", "Health-Scan abgeschlossen.");
    ccToast("ok", "Health-Scan abgeschlossen");
    loadHealth();
    loadScoreHistory();
    loadFindings();
  } else if (job.status === "CANCELLED") {
    el.innerHTML = _jobResultHtml("neutral", "Abgebrochen", "");
  } else {
    el.innerHTML = _jobResultHtml("error", "Fehlgeschlagen", _escapeHtml(job.error || "Unbekannter Fehler"));
  }
}

async function _pollHealthScanJob(jobId) {
  try {
    const res = await fetch(apiUrl(`/api/v1/jobs/${encodeURIComponent(jobId)}`), { credentials: "same-origin" });
    if (res.status === 401) { showOnly("login-view"); _stopHealthScanJobPolling(); return; }
    if (!res.ok) return;
    _renderHealthScanJobStatus(await res.json());
  } catch (err) {}
}

async function startHealthScanJob() {
  const startBtn = document.getElementById("health-scan-btn");
  startBtn.disabled = true;
  document.getElementById("health-scan-job-content").innerHTML = _jobRunningHtml({ status: "PENDING", progress: 0, message: "Wird gestartet …" });

  let job;
  try {
    job = await ccApi("POST", "/api/v1/jobs/health-scan");
  } catch (err) {
    if (err.status === 401) return;
    document.getElementById("health-scan-job-content").innerHTML = "";
    ccToast("error", "Health-Scan nicht gestartet", err.message);
    startBtn.disabled = false;
    return;
  }
  _currentHealthScanJobId = job.job_id;
  _renderHealthScanJobStatus(job);
  _stopHealthScanJobPolling();
  _healthScanJobPollTimer = setInterval(() => _pollHealthScanJob(_currentHealthScanJobId), 1000);
}
document.getElementById("health-scan-btn").addEventListener("click", startHealthScanJob);

function _setNavidromeChip(color, html) {
  const el = document.getElementById("navidrome-status");
  el.className = "badge bg-" + color + "-lt";
  el.innerHTML = html;
}
async function loadNavidromeStatus() {
  try {
    const res = await fetch(apiUrl("/api/v1/navidrome/status"), { credentials: "same-origin" });
    if (res.status === 401) { showOnly("login-view"); return; }
    if (!res.ok) { _setNavidromeChip("secondary", "Navidrome: Status nicht abrufbar."); return; }
    const status = await res.json();
    const dot = status.connected ? "status-green" : "status-red";
    const label = status.connected ? "Verbunden" : "Nicht erreichbar";
    const count = status.connected && status.artist_count != null
      ? ` (${status.artist_count} Artists)` : "";
    _setNavidromeChip(status.connected ? "green" : "red", `<span class="status-dot ${dot} me-1"></span>Navidrome: ${label}${count}`);
  } catch (err) {
    _setNavidromeChip("secondary", "Navidrome: Netzwerkfehler.");
  }
}

// ── B) Library Health Review (Findings) ─────────────────────────────────

let _lastFindingGroups = [];

// Reihenfolge der Gruppen: schwerste Severity zuerst, dann groesste Gruppe.
const _FINDING_TIER_ORDER = ["CRITICAL", "ERROR", "WARNING", "SUSPECTED", "INFO"];
const _FINDING_TIER_COLOR = {
  CRITICAL: "red", ERROR: "orange", WARNING: "yellow", SUSPECTED: "purple", INFO: "secondary",
};
const _FINDING_PREVIEW_ROWS = 5;
const _LYRICS_ISSUE_CODES = new Set(["LYRICS_MISSING", "LYRICS_EMPTY", "LYRICS_INVALID"]);
// UI-Zustand ueber Re-Renders hinweg (Filter/Suche/Reload nach Aktion).
const _findingsOpenCodes = new Set();
const _findingsExpandedCodes = new Set();
let _findingsOpenInitialized = false;

function _findingLabel(f) {
  return f.path || [f.artist, f.album, f.title].filter(Boolean).join(" — ") || f.finding_id;
}

function _findingsSearchQuery() {
  const input = document.getElementById("findings-search");
  return input ? (input.value || "").trim().toLowerCase() : "";
}

function _findingMatchesQuery(f, q) {
  return [_findingLabel(f), f.artist, f.album, f.title].filter(Boolean).join(" ").toLowerCase().indexOf(q) !== -1;
}

function _applyFindingsFilter(groups) {
  const severity = document.getElementById("findings-severity-filter").value;
  const category = document.getElementById("findings-category-filter").value;
  const q = _findingsSearchQuery();
  return groups
    .filter((g) => !category || g.code === category)
    .map((g) => {
      let findings = severity ? g.findings.filter((f) => f.severity === severity) : g.findings;
      if (q && String(g.code).toLowerCase().indexOf(q) === -1) {
        findings = findings.filter((f) => _findingMatchesQuery(f, q));
      }
      return { ...g, findings };
    })
    .filter((g) => g.findings.length > 0);
}

function _sortFindingGroups(groups) {
  const rank = (g) => {
    const i = _FINDING_TIER_ORDER.indexOf(g.tier);
    return i === -1 ? _FINDING_TIER_ORDER.length : i;
  };
  return groups.slice().sort((a, b) =>
    rank(a) - rank(b) || b.findings.length - a.findings.length || String(a.code).localeCompare(String(b.code)));
}

function _populateCategoryFilterOptions(groups) {
  const select = document.getElementById("findings-category-filter");
  const previous = select.value;
  const codes = [...new Set(groups.map((g) => g.code))].sort();
  select.innerHTML = '<option value="">Kategorie: alle</option>' +
    codes.map((c) => `<option value="${_escapeHtml(c)}">${_escapeHtml(c)}</option>`).join("");
  if (codes.includes(previous)) select.value = previous;
}

// Aufgeklappte Detailzeilen (finding_id) ueber Re-Renders hinweg.
const _findingsOpenDetails = new Set();

// ── Finding-Analyse (GET /findings/{id}/details, read-only) ─────────────
// Belege werden beim Aufklappen frisch geladen (Tags von der Platte). Cache nur,
// solange die Zeile offen ist; Zuklappen verwirft ihn (naechstes Oeffnen = frisch).
const _findingExplainCache = new Map();
const _findingExplainErrors = new Map();
const _findingExplainPending = new Set();

function _diffLineHtml(segments, side) {
  const key = side === "a" ? "a" : "b";
  const cls = side === "a" ? "bg-red-lt" : "bg-green-lt";
  return segments.map((seg) => {
    const text = _escapeHtml(seg[key]);
    if (!text) return "";
    return seg.op === "equal" ? text : `<mark class="${cls} text-reset px-0">${text}</mark>`;
  }).join("");
}

function _renderFindingExplain(b) {
  if (!b.supported) {
    return '<span class="text-secondary">Für diesen Finding-Code gibt es keine Detailanalyse.</span>';
  }
  if (b.file_status !== "ok" || !b.evidence) {
    return `<span class="text-secondary">${_escapeHtml(b.message || "Analyse nicht möglich.")}</span>`;
  }
  const ev = b.evidence;
  const scanNote = ev.title_at_scan && ev.title_at_scan !== ev.title
    ? ` <span class="text-secondary">(beim Scan: ${_escapeHtml(ev.title_at_scan)})</span>` : "";
  const result = ev.matches
    ? '<span class="badge bg-green-lt">gleich</span> <span class="text-secondary">Datei wurde seit dem Scan angepasst — das Finding ist veraltet.</span>'
    : '<span class="badge bg-red-lt">unterschiedlich</span>';
  return `
    <div class="subheader mb-1">Analyse (frisch von der Platte gelesen)</div>
    <dl class="row gx-2 mb-1">
      ${_findingDetailRow("Dateiname", `<span class="font-monospace">${_escapeHtml(ev.stem)}</span>`)}
      ${ev.prefix ? _findingDetailRow("Abgetrennt", `<span class="font-monospace">„${_escapeHtml(ev.prefix)}“</span> <span class="text-secondary">(Nummer/Artist-Präfix)</span>`) : ""}
      ${_findingDetailRow("Titel-Tag", `<span class="font-monospace">${_escapeHtml(ev.title)}</span>${scanNote}`)}
      ${_findingDetailRow("Verglichen: Dateiname", `<span class="font-monospace">${_diffLineHtml(ev.segments, "a")}</span>`)}
      ${_findingDetailRow("Verglichen: Titel-Tag", `<span class="font-monospace">${_diffLineHtml(ev.segments, "b")}</span>`)}
      ${_findingDetailRow("Ergebnis", result)}
    </dl>
    <div class="text-secondary">„Verglichen“ = nach der Normalisierung des Scanners (Groß/Klein, Leerzeichen, ungültige Dateinamenzeichen, feat.-Klammern, Klammern ohne Zusatz wie Remix/Live).</div>`;
}

function _findingExplainInnerHtml(fid) {
  if (_findingExplainCache.has(fid)) return _renderFindingExplain(_findingExplainCache.get(fid));
  if (_findingExplainErrors.has(fid)) {
    return `<span class="text-danger">Analyse nicht verfügbar: ${_escapeHtml(_findingExplainErrors.get(fid))}</span>`;
  }
  return '<span class="text-secondary">Analyse lädt…</span>';
}

async function _loadFindingExplain(fid) {
  if (_findingExplainCache.has(fid) || _findingExplainPending.has(fid)) return;
  _findingExplainPending.add(fid);
  try {
    const res = await fetch(apiUrl(`/api/v1/library/findings/${encodeURIComponent(fid)}/details`), { credentials: "same-origin" });
    if (res.status === 401) { showOnly("login-view"); return; }
    if (!res.ok) {
      const body = await res.json().catch(() => null);
      const detail = body && (body.error || body.detail);
      _findingExplainErrors.set(fid, (detail && detail.message) || ("HTTP " + res.status));
    } else {
      _findingExplainCache.set(fid, await res.json());
    }
  } catch (err) {
    _findingExplainErrors.set(fid, "Netzwerkfehler: " + err.message);
  } finally {
    _findingExplainPending.delete(fid);
  }
  // Nur noch anzeigen, wenn die Zeile inzwischen nicht wieder zugeklappt wurde.
  const target = document.getElementById("finding-explain-" + fid);
  if (target && _findingsOpenDetails.has(fid)) target.innerHTML = _findingExplainInnerHtml(fid);
}

function _findingDetailRow(label, valueHtml) {
  return `<dt class="col-4 col-md-3">${_escapeHtml(label)}</dt><dd class="col-8 col-md-9 mb-1 text-break">${valueHtml}</dd>`;
}

// Nur Felder, die die Findings-API tatsaechlich liefert (FindingSchema) —
// keine abgeleiteten/erfundenen Vergleichswerte.
function _findingDetailHtml(f) {
  const rows = [];
  if (f.path) rows.push(_findingDetailRow("Pfad", `<span class="font-monospace">${_escapeHtml(f.path)}</span>`));
  if (f.artist) rows.push(_findingDetailRow("Artist", _escapeHtml(f.artist)));
  if (f.album) rows.push(_findingDetailRow("Album", _escapeHtml(f.album)));
  if (f.title) rows.push(_findingDetailRow("Titel", _escapeHtml(f.title)));
  const sev = [f.severity, f.confidence].filter(Boolean).join(" · ");
  if (sev) rows.push(_findingDetailRow("Severity", _escapeHtml(sev)));
  if (f.occurrences != null) rows.push(_findingDetailRow("Auftreten", _escapeHtml(String(f.occurrences))));
  if (f.first_seen) rows.push(_findingDetailRow("Erstmals gesehen", _escapeHtml(f.first_seen)));
  if (f.last_seen) rows.push(_findingDetailRow("Zuletzt gesehen", _escapeHtml(f.last_seen)));
  return `
      <div class="health-finding-detail small mt-1 mb-2">
        <div class="text-break mb-2">${f.message ? _escapeHtml(f.message) : '<span class="text-secondary">Keine Meldung gespeichert.</span>'}</div>
        <dl class="row gx-2 mb-2 text-secondary">${rows.join("")}</dl>
        <div class="mb-2" id="finding-explain-${_escapeHtml(f.finding_id)}">${_findingExplainInnerHtml(f.finding_id)}</div>
        <button type="button" class="btn btn-sm btn-outline-secondary finding-copy-btn" data-finding-id="${_escapeHtml(f.finding_id)}">Kopieren</button>
      </div>`;
}

function _findingRowHtml(f) {
  const id = _escapeHtml(f.finding_id);
  const open = _findingsOpenDetails.has(f.finding_id);
  return `
    <div class="list-group-item py-1 health-finding-row" data-finding-id="${id}">
      <div class="d-flex align-items-center gap-2">
        <button type="button" class="finding-toggle health-path font-monospace small text-truncate" data-finding-id="${id}" aria-expanded="${open}" title="Details ${open ? "ausblenden" : "anzeigen"}">${_escapeHtml(_findingLabel(f))}</button>
        <div class="dropdown">
          <button type="button" class="btn btn-sm btn-ghost-secondary" data-bs-toggle="dropdown" aria-expanded="false" aria-label="Aktionen für dieses Finding">⋮</button>
          <div class="dropdown-menu dropdown-menu-end">
            <button type="button" class="dropdown-item resolve-btn" data-finding-id="${id}">Als repariert markieren</button>
            <button type="button" class="dropdown-item accept-btn" data-finding-id="${id}">Akzeptieren …</button>
          </div>
        </div>
        ${_LYRICS_ISSUE_CODES.has(f.code) && f.artist ? `<button type="button" class="btn btn-sm btn-outline-primary fix-lyrics-btn" data-artist="${_escapeHtml(f.artist)}">Lyrics reparieren</button>` : ""}
      </div>${open ? _findingDetailHtml(f) : ""}
    </div>`;
}

// Text fuer "Kopieren": Code, Meldung, Pfad — genau das, was im Detail steht.
function _findingCopyText(finding, code) {
  return [code, finding.message, finding.path].filter(Boolean).join("\n");
}

async function _copyToClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch (err) {
    // Fallback (kein Secure Context / Berechtigung verweigert).
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      document.body.removeChild(ta);
      return ok;
    } catch (err2) {
      return false;
    }
  }
}

function _findFindingById(findingId) {
  for (const g of _lastFindingGroups) {
    for (const f of g.findings) {
      if (f.finding_id === findingId) return { finding: f, code: g.code };
    }
  }
  return null;
}

async function _copyFinding(btn) {
  const hit = _findFindingById(btn.dataset.findingId);
  if (!hit) return;
  const ok = await _copyToClipboard(_findingCopyText(hit.finding, hit.code));
  btn.textContent = ok ? "Kopiert" : "Kopieren nicht möglich";
  setTimeout(() => { btn.textContent = "Kopieren"; }, 1500);
}

function _findingGroupHtml(g, searching) {
  const code = _escapeHtml(g.code);
  const open = searching || _findingsOpenCodes.has(g.code);
  const expanded = _findingsExpandedCodes.has(g.code);
  const shown = expanded ? g.findings : g.findings.slice(0, _FINDING_PREVIEW_ROWS);
  const rest = g.findings.length - shown.length;
  let more = "";
  if (rest > 0) {
    more = `<button type="button" class="list-group-item list-group-item-action text-secondary health-more-btn" data-code="${code}">${rest} weitere anzeigen</button>`;
  } else if (expanded && g.findings.length > _FINDING_PREVIEW_ROWS) {
    more = `<button type="button" class="list-group-item list-group-item-action text-secondary health-more-btn" data-code="${code}">Weniger anzeigen</button>`;
  }
  const color = _FINDING_TIER_COLOR[g.tier] || "secondary";
  return `
    <details class="card health-group" data-code="${code}"${open ? " open" : ""}>
      <summary class="card-header d-flex align-items-center gap-2">
        <span class="badge bg-${color}-lt">${_escapeHtml(g.tier)}</span>
        <span class="font-monospace fw-semibold flex-fill text-truncate">${code}</span>
        <span class="text-secondary">${g.findings.length}</span>
      </summary>
      <div class="list-group list-group-flush">${shown.map(_findingRowHtml).join("")}${more}</div>
    </details>`;
}

function renderFindings(el, groups) {
  _lastFindingGroups = groups;
  _populateCategoryFilterOptions(groups);
  const countEl = document.getElementById("health-findings-count");
  if (countEl) {
    const total = groups.reduce((n, g) => n + g.findings.length, 0);
    countEl.textContent = total ? total.toLocaleString("de-DE") : "";
  }
  const filtered = _sortFindingGroups(_applyFindingsFilter(groups));
  if (!filtered.length) { el.innerHTML = '<p class="mb-0">Keine offenen Findings (für die aktuelle Filterauswahl).</p>'; return; }
  if (!_findingsOpenInitialized) {
    _findingsOpenInitialized = true;
    _findingsOpenCodes.add(filtered[0].code);
  }
  const searching = _findingsSearchQuery() !== "";
  el.innerHTML = '<div class="d-flex flex-column gap-2">' +
    filtered.map((g) => _findingGroupHtml(g, searching)).join("") + "</div>";
}
function loadFindings() {
  return _loadInto("findings-content", "/api/v1/library/findings", renderFindings);
}
function _rerenderFindings() {
  renderFindings(document.getElementById("findings-content"), _lastFindingGroups);
}
document.getElementById("findings-severity-filter").addEventListener("change", _rerenderFindings);
document.getElementById("findings-category-filter").addEventListener("change", _rerenderFindings);
document.getElementById("findings-search").addEventListener("input", _rerenderFindings);

// Nutzerentscheidung 2026-09-28: ein Dialog mit Eingabefeld statt
// prompt() + confirm() (Grund Pflicht beim Akzeptieren, Notiz optional).
async function acceptFinding(findingId, buttonEl) {
  const reason = await ccPrompt({
    title: "Finding akzeptieren?",
    text: "Das Finding gilt danach als bewusst akzeptiert und erscheint nicht mehr unter den offenen Findings.",
    label: "Grund",
    required: true,
    confirmLabel: "Akzeptieren",
  });
  if (reason === null) return;
  if (!reason.trim()) { ccToast("error", "Ein Grund ist erforderlich."); return; }

  buttonEl.disabled = true;
  try {
    await ccApi("POST", `/api/v1/library/findings/${encodeURIComponent(findingId)}/accept`, { reason });
  } catch (err) {
    if (err.status !== 401) ccToast("error", "Finding nicht akzeptiert", err.message);
    buttonEl.disabled = false;
    return;
  }
  ccToast("ok", "Finding akzeptiert");
  await loadFindings();
  if (!document.getElementById("accepted-findings-content").hidden) {
    await loadAcceptedFindings();
  }
}

async function resolveFinding(findingId, buttonEl) {
  const note = await ccPrompt({
    title: "Als repariert markieren?",
    text: "Das Finding wird als behoben geführt.",
    label: "Notiz zur Behebung",
    required: false,
    confirmLabel: "Als repariert markieren",
  });
  if (note === null) return;

  buttonEl.disabled = true;
  try {
    await ccApi("POST", `/api/v1/library/findings/${encodeURIComponent(findingId)}/review`, { status: "RESOLVED", note: note || null });
  } catch (err) {
    if (err.status !== 401) ccToast("error", "Finding nicht geändert", err.message);
    buttonEl.disabled = false;
    return;
  }
  ccToast("ok", "Als repariert markiert");
  await loadFindings();
}

document.getElementById("findings-content").addEventListener("click", (event) => {
  const moreBtn = event.target.closest(".health-more-btn");
  if (moreBtn) {
    const code = moreBtn.dataset.code;
    if (_findingsExpandedCodes.has(code)) _findingsExpandedCodes.delete(code); else _findingsExpandedCodes.add(code);
    _rerenderFindings();
    return;
  }
  const toggleBtn = event.target.closest(".finding-toggle");
  if (toggleBtn) {
    const fid = toggleBtn.dataset.findingId;
    if (_findingsOpenDetails.has(fid)) {
      _findingsOpenDetails.delete(fid);
      _findingExplainCache.delete(fid);  // naechstes Oeffnen liest wieder frisch
      _findingExplainErrors.delete(fid);
      _rerenderFindings();
    } else {
      _findingsOpenDetails.add(fid);
      _findingExplainErrors.delete(fid);
      _rerenderFindings();
      _loadFindingExplain(fid);
    }
    return;
  }
  const copyBtn = event.target.closest(".finding-copy-btn");
  if (copyBtn) { _copyFinding(copyBtn); return; }
  const acceptBtn = event.target.closest(".accept-btn");
  if (acceptBtn) { acceptFinding(acceptBtn.dataset.findingId, acceptBtn); return; }
  const resolveBtn = event.target.closest(".resolve-btn");
  if (resolveBtn) { resolveFinding(resolveBtn.dataset.findingId, resolveBtn); return; }
  const fixLyricsBtn = event.target.closest(".fix-lyrics-btn");
  if (fixLyricsBtn) { window.location.href = apiUrl(`/library/${encodeURIComponent(fixLyricsBtn.dataset.artist)}?tab=lyrics`); return; }
});
// Auf-/Zuklappen merken (toggle bubbelt nicht -> Capture). Waehrend einer
// Suche sind alle Gruppen automatisch offen: das ist kein Nutzer-Wunsch.
document.getElementById("findings-content").addEventListener("toggle", (event) => {
  const d = event.target;
  if (!d || !d.classList || !d.classList.contains("health-group") || _findingsSearchQuery() !== "") return;
  if (d.open) _findingsOpenCodes.add(d.dataset.code); else _findingsOpenCodes.delete(d.dataset.code);
}, true);

function renderAcceptedFindings(el, body) {
  if (!body.findings.length) {
    el.innerHTML = '<p class="mb-0">Keine akzeptierten Findings.</p>';
    return;
  }
  const truncNote = body.total > body.findings.length
    ? `<p class="small mb-2">Zeige ${body.findings.length} von ${body.total} — ältere/weitere nicht geladen (kein Auto-Rendern großer Listen).</p>`
    : "";
  el.innerHTML = truncNote + '<div class="list-group list-group-flush border rounded">' + body.findings.map((f) => `
    <div class="list-group-item d-flex align-items-center gap-2" data-finding-id="${_escapeHtml(f.finding_id)}">
      <div class="health-path" title="${_escapeHtml(f.message)}">
        <span class="badge bg-secondary-lt me-1">${_escapeHtml(f.code)}</span>
        <span class="font-monospace small">${_escapeHtml(_findingLabel(f))}</span>
        ${f.present_in_latest_scan === false ? '<span class="text-secondary small">(veraltet — nicht mehr erkannt)</span>' : ""}
        <div class="text-secondary small">${_escapeHtml(f.review_note || "")}</div>
      </div>
      <button type="button" class="btn btn-sm btn-outline-secondary unaccept-btn" data-finding-id="${_escapeHtml(f.finding_id)}">Reaktivieren</button>
    </div>
  `).join("") + "</div>";
}
function loadAcceptedFindings() {
  return _loadInto(
    "accepted-findings-content", "/api/v1/library/findings/accepted", renderAcceptedFindings
  );
}

async function unacceptFinding(findingId, buttonEl) {
  const confirmed = await ccConfirm({
    title: "Akzeptanz zurücknehmen?",
    text: "Das Finding wird wieder als offen geführt.",
    confirmLabel: "Zurücknehmen",
  });
  if (!confirmed) return;

  buttonEl.disabled = true;
  try {
    await ccApi("POST", `/api/v1/library/findings/${encodeURIComponent(findingId)}/unaccept`, {});
  } catch (err) {
    if (err.status !== 401) ccToast("error", "Akzeptanz nicht zurückgenommen", err.message);
    buttonEl.disabled = false;
    return;
  }
  ccToast("ok", "Akzeptanz zurückgenommen");
  await loadAcceptedFindings();
  await loadFindings();
}

document.getElementById("accepted-findings-content").addEventListener("click", (event) => {
  const btn = event.target.closest(".unaccept-btn");
  if (!btn) return;
  unacceptFinding(btn.dataset.findingId, btn);
});

document.getElementById("accepted-findings-toggle").addEventListener("click", async () => {
  const content = document.getElementById("accepted-findings-content");
  const toggleBtn = document.getElementById("accepted-findings-toggle");
  const willShow = content.hidden;
  content.hidden = !willShow;
  toggleBtn.textContent = willShow ? "Akzeptierte Findings verbergen" : "Akzeptierte Findings anzeigen";
  if (willShow) {
    ccState.loading(content);
    await loadAcceptedFindings();
  }
});

// ── C) Repair MusicBot ───────────────────────────────────────────────────

let _lastSafeAutomaticCount = null;

// Schrittanzeige (reine Orientierung, kein Zustandsautomat): 1 Plan, 2 SAFE_AUTOMATIC,
// 3 L3. Markiert den zuletzt begonnenen Schritt.
function _setRepairStep(n) {
  const list = document.getElementById("repair-steps");
  if (!list) return;
  Array.prototype.forEach.call(list.children, (li, i) => {
    li.classList.toggle("active", i === n - 1);
  });
}

function renderRepairPlan(el, plan) {
  const counts = Object.entries(plan.counts_by_level)
    .map(([lvl, n]) => `<div class="col-6 col-sm-4"><div class="subheader">${_escapeHtml(lvl)}</div><div class="h3 mb-0">${n}</div></div>`).join("");
  el.innerHTML = `
    <div class="row g-3 mb-3">${counts || '<div class="col-12">keine Kandidaten</div>'}</div>
    <p class="small mb-0">${plan.actionable_total} automatisch reparierbar (alle Level zusammen), davon ${plan.counts_by_level.SAFE_AUTOMATIC || 0} SAFE_AUTOMATIC (per Button unten ausführbar) — der Rest (Cover/L3 usw.) erfordert bewusste manuelle Auswahl. ${plan.manual_review_total} zur manuellen Prüfung (Health Score ${plan.health_score ?? "–"}). Reine Vorschau — es wird nichts ausgeführt.</p>
  `;
  _lastSafeAutomaticCount = plan.counts_by_level.SAFE_AUTOMATIC || 0;
  const startBtn = document.getElementById("repair-start-btn");
  startBtn.disabled = false;
  startBtn.textContent = `SAFE_AUTOMATIC reparieren (${_lastSafeAutomaticCount})`;
  const hint = document.getElementById("repair-start-hint");
  if (hint) hint.hidden = true;
  _setRepairStep(2);
}
function loadRepairPlan() {
  document.getElementById("repair-plan-content").innerHTML =
    '<div class="d-flex align-items-center gap-2 text-secondary"><span class="spinner-border spinner-border-sm"></span>Scan läuft, kann eine Weile dauern …</div>';
  return _loadInto("repair-plan-content", "/api/v1/library/repair-plan", renderRepairPlan);
}

let _repairJobPollTimer = null;
let _currentRepairJobId = null;

function _stopRepairJobPolling() {
  if (_repairJobPollTimer) { clearInterval(_repairJobPollTimer); _repairJobPollTimer = null; }
}

function _renderRepairJobStatus(job) {
  const el = document.getElementById("repair-job-content");
  const cancelBtn = document.getElementById("repair-cancel-btn");
  const startBtn = document.getElementById("repair-start-btn");

  if (job.status === "PENDING" || job.status === "RUNNING") {
    cancelBtn.hidden = false;
    startBtn.disabled = true;
    el.innerHTML = _jobRunningHtml(job);
    return;
  }

  cancelBtn.hidden = true;
  startBtn.disabled = false;
  _stopRepairJobPolling();

  if (job.status === "SUCCEEDED") {
    const tail = (job.result && job.result.stdout_tail) || "";
    el.innerHTML = _jobResultHtml("ok", "Fertig", "Reparatur abgeschlossen.") + _jobTailHtml(tail);
    ccToast("ok", "SAFE_AUTOMATIC-Reparatur abgeschlossen");
    loadRepairHistory();
    loadRepairStatistics();
    loadJobs();
  } else if (job.status === "CANCELLED") {
    el.innerHTML = _jobResultHtml("neutral", "Abgebrochen", "");
  } else {
    const tail = (job.result && job.result.stdout_tail) || (job.result && job.result.stderr_tail) || "";
    el.innerHTML = _jobResultHtml("error", "Fehlgeschlagen", _escapeHtml(job.error || "Unbekannter Fehler")) + _jobTailHtml(tail);
  }
}

async function _pollRepairJob(jobId) {
  try {
    const res = await fetch(apiUrl(`/api/v1/jobs/${encodeURIComponent(jobId)}`), { credentials: "same-origin" });
    if (res.status === 401) { showOnly("login-view"); _stopRepairJobPolling(); return; }
    if (!res.ok) return;
    _renderRepairJobStatus(await res.json());
  } catch (err) {}
}

async function startRepairJob() {
  const count = _lastSafeAutomaticCount ?? "unbekannt viele";
  const confirmed = await ccConfirm({
    title: "SAFE_AUTOMATIC-Reparatur starten?",
    text: `Betrifft ${count} Kandidat(en) aus der zuletzt geladenen Vorschau. `
      + "Verlustfrei/deterministisch, mit Backup + Rollback abgesichert — "
      + "aber es werden tatsächlich Dateien in der Library verändert.",
    confirmLabel: "Reparatur starten",
    danger: true,
  });
  if (!confirmed) return;

  const startBtn = document.getElementById("repair-start-btn");
  startBtn.disabled = true;
  document.getElementById("repair-job-content").innerHTML = _jobRunningHtml({ status: "PENDING", progress: 0, message: "Wird gestartet …" });

  let job;
  try {
    job = await ccApi("POST", "/api/v1/jobs/repair-safe-automatic");
  } catch (err) {
    if (err.status === 401) return;
    document.getElementById("repair-job-content").innerHTML = "";
    ccToast("error", "Reparatur nicht gestartet", err.message);
    startBtn.disabled = false;
    return;
  }
  _currentRepairJobId = job.job_id;
  _renderRepairJobStatus(job);
  _stopRepairJobPolling();
  _repairJobPollTimer = setInterval(() => _pollRepairJob(_currentRepairJobId), 1000);
}

async function cancelRepairJob() {
  if (!_currentRepairJobId) return;
  // Nutzerentscheidung 2026-09-28: Abbrechen mit Nachfrage (wie Downloads).
  const confirmed = await ccConfirm({
    title: "Reparatur abbrechen?",
    text: "Bereits reparierte Dateien bleiben unverändert; der Lauf endet nach dem aktuellen Schritt.",
    confirmLabel: "Abbrechen",
    danger: true,
  });
  if (!confirmed || !_currentRepairJobId) return;
  const cancelBtn = document.getElementById("repair-cancel-btn");
  cancelBtn.disabled = true;
  try {
    await ccApi("POST", `/api/v1/jobs/${encodeURIComponent(_currentRepairJobId)}/cancel`);
  } catch (err) {
    if (err.status !== 401) ccToast("error", "Abbrechen fehlgeschlagen", err.message);
  } finally {
    cancelBtn.disabled = false;
  }
}

document.getElementById("repair-start-btn").addEventListener("click", startRepairJob);
document.getElementById("repair-cancel-btn").addEventListener("click", cancelRepairJob);
document.getElementById("repair-plan-btn").addEventListener("click", loadRepairPlan);

// ── L3-Reparatur (Pro-Artist; L2 in CC-LIB-FINAL entfernt) ─────────────────────────────────────────
const _LEVEL23_LABELS = {
  l3: "L3 (MusicBrainz — Netzwerk, kann pro Datei fehlschlagen)",
};

let _level23JobPollTimer = null;
let _level23JobId = null;

function _stopLevel23JobPolling() {
  if (_level23JobPollTimer) { clearInterval(_level23JobPollTimer); _level23JobPollTimer = null; }
}

function _setLevel23ButtonsDisabled(disabled) {
  document.querySelectorAll(".level23-btn").forEach((btn) => { btn.disabled = disabled; });
}

// Findings #4/#6: gleiche Semantik wie Telegram (_result_headline()) -
// "geändert" nur aus changed_files, nie aus affected_files.
function _repairOutcomeText(r) {
  if (r.failed) return (r.success || r.unresolved) ? "teilweise abgeschlossen" : "fehlgeschlagen";
  if (r.status === "UNRESOLVED" || r.unresolved) return "abgeschlossen – Überprüfung nötig";
  if (r.success) return "abgeschlossen";
  if (r.skipped) return "nichts zu tun";
  return "leerer Lauf";
}
function _repairCountsText(r) {
  const exitNote = (r.exit_code != null && r.exit_code !== 0)
    ? ` Repair-Subprozess meldete Exit-Code ${_escapeHtml(String(r.exit_code))} (Verification-Regression oder Abbruch) – Ergebnis bitte prüfen.`
    : "";
  return `${r.success} erfolgreich, ${r.skipped} übersprungen, ` +
    (r.unresolved ? `${r.unresolved} zu überprüfen, ` : "") +
    `${r.failed} fehlgeschlagen, ${r.resolved_count} Finding(s) verifiziert behoben, ` +
    `${(r.changed_files || []).length} Datei(en) geändert.` + exitNote;
}

function _renderLevel23JobStatus(job) {
  const el = document.getElementById("level23-job-content");

  if (job.status === "PENDING" || job.status === "RUNNING") {
    el.innerHTML = _jobRunningHtml(job);
    return;
  }

  _stopLevel23JobPolling();
  _setLevel23ButtonsDisabled(false);
  const r = job.result || {};

  if (job.status === "SUCCEEDED") {
    if (r.total === 0) {
      el.innerHTML = _jobResultHtml("ok", "Fertig",
        `${_escapeHtml(r.artist || "")}: keine offenen ${_escapeHtml(_LEVEL23_LABELS[r.level] || "")}-Befunde (mehr) vorhanden.`);
    } else {
      const kind = r.status === "SUCCESS" ? "ok" : (r.failed ? "error" : "warn");
      el.innerHTML = _jobResultHtml(kind, _repairOutcomeText(r),
        `${_escapeHtml(r.artist || "")} — ${_escapeHtml(r.level || "")}: ` + _repairCountsText(r));
    }
    ccToast(r.failed ? "error" : "ok", `L3 ${_repairOutcomeText(r)}`, r.artist || "");
    loadRepairHistory();
    loadRepairStatistics();
    loadJobs();
  } else {
    el.innerHTML = _jobResultHtml("error", "Fehlgeschlagen", _escapeHtml(job.error || "Unbekannter Fehler"));
  }
}

async function _pollLevel23Job(jobId) {
  try {
    const res = await fetch(apiUrl(`/api/v1/jobs/${encodeURIComponent(jobId)}`), { credentials: "same-origin" });
    if (res.status === 401) { showOnly("login-view"); _stopLevel23JobPolling(); return; }
    if (!res.ok) return;
    _renderLevel23JobStatus(await res.json());
  } catch (err) {}
}

async function startLevel23Job(level, artist, count) {
  const confirmed = await ccConfirm({
    title: `${_LEVEL23_LABELS[level]} starten?`,
    text: `Artist „${artist}“ — betrifft ${count} Kandidat(en) aus der zuletzt geladenen Vorschau. `
      + "Mit Backup abgesichert — aber es werden tatsächlich Dateien in der Library verändert."
      + (level === "l3" ? " L3 ruft MusicBrainz auf — einzelne Dateien können bei Netzwerk-/Rate-Limit-Fehlern fehlschlagen." : ""),
    confirmLabel: "Reparatur starten",
    danger: true,
  });
  if (!confirmed) return;

  _setLevel23ButtonsDisabled(true);
  document.getElementById("level23-job-content").innerHTML = _jobRunningHtml({ status: "PENDING", progress: 0, message: "Wird gestartet …" });

  let job;
  try {
    job = await ccApi("POST", "/api/v1/jobs/repair-level3", { artist });
  } catch (err) {
    if (err.status === 401) return;
    document.getElementById("level23-job-content").innerHTML = "";
    ccToast("error", "L3-Reparatur nicht gestartet", err.message);
    _setLevel23ButtonsDisabled(false);
    return;
  }
  _level23JobId = job.job_id;
  _renderLevel23JobStatus(job);
  _stopLevel23JobPolling();
  _level23JobPollTimer = setInterval(() => _pollLevel23Job(_level23JobId), 1000);
}

function renderLevel23Artists(el, plan) {
  if (!plan.artists.length) {
    el.innerHTML = '<p class="mb-0">Keine L3-Kandidaten.</p>';
    return;
  }
  _setRepairStep(3);
  el.innerHTML = '<div class="list-group list-group-flush border rounded">' + plan.artists.map((a) => `
    <div class="list-group-item d-flex align-items-center gap-2">
      <span class="health-path text-truncate">${_escapeHtml(a.artist)}</span>
      <div class="btn-list flex-nowrap">
        ${a.l3_count > 0 ? `<button type="button" class="btn btn-sm btn-outline-primary level23-btn" data-level="l3" data-artist="${_escapeHtml(a.artist)}" data-count="${a.l3_count}">L3 (${a.l3_count})</button>` : ""}
      </div>
    </div>
  `).join("") + "</div>";
}
function loadLevel23Artists() {
  document.getElementById("level23-artists-content").innerHTML =
    '<div class="d-flex align-items-center gap-2 text-secondary"><span class="spinner-border spinner-border-sm"></span>Scan läuft, kann eine Weile dauern …</div>';
  return _loadInto("level23-artists-content", "/api/v1/library/repair-plan/by-artist", renderLevel23Artists);
}

document.getElementById("level23-artists-content").addEventListener("click", (event) => {
  const btn = event.target.closest(".level23-btn");
  if (!btn) return;
  startLevel23Job(btn.dataset.level, btn.dataset.artist, btn.dataset.count);
});
document.getElementById("level23-plan-btn").addEventListener("click", loadLevel23Artists);

// ── Cover-Reparatur (gespeicherter Report, kein Health-Scan) ─────────────────
// Vorschau: GET /api/v1/library/repair-plan/cover liest nur den persistierten
// Report. Start: POST /api/v1/jobs/repair-cover mit der Report-Kennung der
// geladenen Vorschau. Der Lauf ist ein atomarer Subprozess und daher nicht
// abbrechbar — bewusst kein Abbrechen-Button.

const _COVER_CODES = ["ARTWORK_MISSING", "ARTWORK_INVALID", "ARTWORK_LOW_RESOLUTION", "ARTWORK_NON_SQUARE"];
const _COVER_CODE_LABELS = {
  ARTWORK_MISSING: "Cover fehlt",
  ARTWORK_INVALID: "Cover ungültig",
  ARTWORK_LOW_RESOLUTION: "Cover zu niedrig aufgelöst",
  ARTWORK_NON_SQUARE: "Cover nicht quadratisch",
};
const _COVER_CANDIDATE_ROWS = 200;

let _coverPreview = null;
let _coverLoaded = false;
let _coverBusy = false;
let _coverJobPollTimer = null;
let _coverJobId = null;

function _stopCoverJobPolling() {
  if (_coverJobPollTimer) { clearInterval(_coverJobPollTimer); _coverJobPollTimer = null; }
}

function _coverScanTimeText(iso) {
  if (!iso) return "unbekannt";
  const d = new Date(iso);
  return isNaN(d.getTime()) ? String(iso) : d.toLocaleString("de-DE");
}

// Aktiviert/deaktiviert alle Start-Buttons anhand von Job-Zustand und Vorschau.
function _applyCoverButtonState() {
  const p = _coverPreview;
  const canStart = !!(p && p.report_scanned_at && !_coverBusy);
  const allBtn = document.getElementById("cover-start-all-btn");
  allBtn.disabled = !(canStart && p.total > 0);
  document.getElementById("cover-reload-btn").disabled = _coverBusy;
  document.querySelectorAll(".cover-start-btn").forEach((btn) => {
    const n = (p && p.counts_by_issue_code[btn.dataset.code]) || 0;
    btn.disabled = !(canStart && n > 0);
  });
}

function _coverCandidateRowHtml(c) {
  return `<tr>
    <td>${c.artist ? _escapeHtml(c.artist) : '<span class="text-secondary">nicht im Report</span>'}</td>
    <td>${c.title ? _escapeHtml(c.title) : '<span class="text-secondary">nicht im Report</span>'}</td>
    <td class="d-none d-md-table-cell"><span class="health-path text-secondary small">${_escapeHtml(c.path || "–")}</span></td>
    <td><span class="small">${_escapeHtml(c.issue_code)}</span></td>
    <td class="d-none d-md-table-cell">${ccStatusBadge(ccStatusKind(c.severity), c.severity)}</td>
  </tr>`;
}

function renderCoverPreview(el, p) {
  _coverPreview = p;
  const staleHtml = p.stale
    ? '<div class="alert alert-warning mb-3" role="alert">'
      + `${ccIcon("alert", "me-1")}Der gespeicherte Report ist veraltet (Stand ${_escapeHtml(_coverScanTimeText(p.report_scanned_at))}). `
      + "Er wird nicht automatisch erneuert — die Kandidaten können nicht mehr dem aktuellen Stand der Library entsprechen. "
      + "Ein neuer Health-Scan lässt sich im Seitenkopf manuell starten.</div>"
    : "";
  const noStampHtml = !p.report_scanned_at
    ? '<div class="alert alert-warning mb-3" role="alert">'
      + `${ccIcon("alert", "me-1")}Der Report enthält keinen Scan-Zeitpunkt. Die Reparatur ist erst nach einem neuen, manuell gestarteten Health-Scan möglich.</div>`
    : "";
  const statusBadge = p.stale
    ? ccStatusBadge("warn", "Veraltet")
    : ccStatusBadge("ok", "Aktuell");

  const kpis = _COVER_CODES.map((code) => {
    const n = p.counts_by_issue_code[code] || 0;
    return `<div class="col-6 col-lg">
      <div class="card card-sm"><div class="card-body">
        <div class="subheader">${_escapeHtml(_COVER_CODE_LABELS[code])}</div>
        <div class="h2 mb-1">${_escapeHtml(String(n))}</div>
        <div class="text-secondary small text-truncate mb-2">${_escapeHtml(code)}</div>
        <button type="button" class="btn btn-sm btn-outline-warning cover-start-btn" data-code="${_escapeHtml(code)}" data-count="${n}"
                aria-label="${_escapeHtml(_COVER_CODE_LABELS[code])} reparieren" disabled>Reparieren</button>
      </div></div>
    </div>`;
  }).join("");

  let tableHtml;
  if (!p.candidates.length) {
    tableHtml = '<div class="empty py-4"><div class="empty-icon">' + ccIcon("check")
      + '</div><p class="empty-title">Keine offenen Cover-Probleme</p>'
      + '<p class="empty-subtitle text-secondary">Im gespeicherten Report gibt es keine offenen ARTWORK-Findings.</p></div>';
  } else {
    const shown = p.candidates.slice(0, _COVER_CANDIDATE_ROWS);
    const more = p.candidates.length > shown.length
      ? `<p class="small text-secondary mt-2 mb-0">Zeige ${shown.length} von ${p.candidates.length} Kandidaten — die Reparatur betrifft alle ${p.candidates.length}.</p>`
      : "";
    tableHtml = `<div class="table-responsive"><table class="table card-table table-vcenter">
      <thead><tr><th>Artist</th><th>Titel</th><th class="d-none d-md-table-cell">Dateipfad</th><th>Issue-Code</th><th class="d-none d-md-table-cell">Severity</th></tr></thead>
      <tbody>${shown.map(_coverCandidateRowHtml).join("")}</tbody></table></div>${more}`;
  }

  el.innerHTML = `${staleHtml}${noStampHtml}
    <div class="d-flex flex-wrap align-items-center gap-2 mb-3">
      ${statusBadge}
      <span class="small">Letzter Health-Scan: ${_escapeHtml(_coverScanTimeText(p.report_scanned_at))}</span>
      <span class="small text-secondary ms-md-auto">Offene Cover-Findings gesamt: <strong>${_escapeHtml(String(p.total))}</strong></span>
    </div>
    <div class="row g-2 mb-3">${kpis}</div>
    ${tableHtml}`;
  _applyCoverButtonState();
}

async function loadCoverPreview() {
  const el = document.getElementById("cover-content");
  ccState.loading(el);
  _coverPreview = null;
  _applyCoverButtonState();
  try {
    const body = await ccApi("GET", "/api/v1/library/repair-plan/cover");
    _coverLoaded = true;
    renderCoverPreview(el, body);
  } catch (err) {
    if (err.status === 401) return;
    if (err.status === 403) { ccState.denied(el); return; }
    if (err.status === 404) {
      _coverLoaded = true;
      ccState.empty(el, "Noch kein Health-Report vorhanden",
        "Starte oben im Seitenkopf manuell einen Health Scan. Der Cover-Reiter liest anschließend den gespeicherten Report.");
      return;
    }
    ccState.error(el, err.message, loadCoverPreview);
  }
}

function _coverSelectionLabel(code) {
  return code ? `${_COVER_CODE_LABELS[code] || code} (${code})` : "alle vier Cover-Typen";
}

function _coverConfirmText(code, count) {
  const p = _coverPreview;
  const stale = p && p.stale
    ? ` ACHTUNG: Der Report ist veraltet (Stand ${_coverScanTimeText(p.report_scanned_at)}) und wird nicht erneuert.`
    : "";
  return `Betrifft ${count} offene Kandidat(en) aus der geladenen Vorschau: ${_coverSelectionLabel(code)}. `
    + "Es werden externe Cover-Suchen ausgeführt. Cover können in Audiodateien eingebettet oder ersetzt werden. "
    + "Die bestehenden Backup- und Rollback-Sicherungen bleiben aktiv. "
    + "Es wird kein neuer Health-Scan gestartet; die Findings werden erst durch einen späteren manuellen Scan aktualisiert."
    + stale;
}

function _coverResultRow(label, valueHtml) {
  return `<div class="col-6 col-md-3"><div class="subheader">${_escapeHtml(label)}</div><div>${valueHtml}</div></div>`;
}

function _renderCoverJobStatus(job) {
  const el = document.getElementById("cover-job-content");

  if (job.status === "PENDING" || job.status === "RUNNING") {
    _coverBusy = true;
    _applyCoverButtonState();
    el.innerHTML = _jobRunningHtml(job);
    return;
  }

  _stopCoverJobPolling();
  _coverBusy = false;
  _applyCoverButtonState();
  const r = job.result || {};
  const tail = r.stderr_tail && !r.stdout_tail ? r.stderr_tail : (r.stdout_tail || "");

  if (job.status === "SUCCEEDED" || job.status === "FAILED") {
    const kind = job.status === "FAILED" ? "error" : (r.failed ? "warn" : (r.status === "SUCCESS" ? "ok" : "warn"));
    const num = (v) => _escapeHtml(String(v ?? 0));
    const changed = (r.changed_files || []).length;
    const affected = (r.affected_files || []).length;
    el.innerHTML = _jobResultHtml(kind, job.status === "FAILED" ? "Fehlgeschlagen" : (r.status || "Fertig"),
        job.status === "FAILED" ? _escapeHtml(job.error || r.error_message || "Unbekannter Fehler") : _escapeHtml(_repairOutcomeText(r)))
      + `<div class="row g-2 mt-2">
          ${_coverResultRow("Repair-ID", _escapeHtml(r.repair_id || "–"))}
          ${_coverResultRow("Typ", _escapeHtml(r.issue_code || "alle vier"))}
          ${_coverResultRow("Kandidaten", num(r.candidates_total))}
          ${_coverResultRow("Exit-Code", _escapeHtml(r.exit_code == null ? "–" : String(r.exit_code)))}
          ${_coverResultRow("Erfolgreich", num(r.success))}
          ${_coverResultRow("Fehlgeschlagen", num(r.failed))}
          ${_coverResultRow("Übersprungen", num(r.skipped))}
          ${_coverResultRow("Zu überprüfen", num(r.unresolved))}
          ${_coverResultRow("Betroffene Dateien", num(affected))}
          ${_coverResultRow("Geänderte Dateien", num(changed))}
        </div>`
      + (r.error_message && job.status !== "FAILED" ? `<div class="text-danger small mt-2">${_escapeHtml(r.error_message)}</div>` : "")
      + (r.note ? `<p class="small text-secondary mt-2 mb-0">${_escapeHtml(r.note)}</p>` : "")
      + _jobTailHtml(tail);
    if (job.status === "FAILED") {
      ccToast("error", "Cover-Reparatur fehlgeschlagen", job.error || r.error_message || "");
    } else {
      ccToast(r.failed ? "error" : "ok", `Cover-Reparatur ${_repairOutcomeText(r)}`);
    }
    loadRepairHistory();
    loadRepairStatistics();
    loadJobs();
  } else {
    el.innerHTML = _jobResultHtml("neutral", "Abgebrochen", "");
  }
}

async function _pollCoverJob(jobId) {
  try {
    const res = await fetch(apiUrl(`/api/v1/jobs/${encodeURIComponent(jobId)}`), { credentials: "same-origin" });
    if (res.status === 401) { showOnly("login-view"); _stopCoverJobPolling(); return; }
    if (!res.ok) return;
    _renderCoverJobStatus(await res.json());
  } catch (err) {}
}

async function startCoverJob(code, count) {
  const p = _coverPreview;
  if (!p || !p.report_scanned_at || _coverBusy) return;
  const confirmed = await ccConfirm({
    title: code ? `${_COVER_CODE_LABELS[code] || code}: Cover-Reparatur starten?` : "Alle Cover-Probleme reparieren?",
    text: _coverConfirmText(code, count),
    confirmLabel: "Cover-Reparatur starten",
    danger: true,
  });
  if (!confirmed) return;

  _coverBusy = true;
  _applyCoverButtonState();
  document.getElementById("cover-job-content").innerHTML = _jobRunningHtml({ status: "PENDING", progress: 0, message: "Wird gestartet …" });

  const body = { report_scanned_at: p.report_scanned_at };
  if (code) body.issue_code = code;
  let job;
  try {
    job = await ccApi("POST", "/api/v1/jobs/repair-cover", body);
  } catch (err) {
    _coverBusy = false;
    _applyCoverButtonState();
    document.getElementById("cover-job-content").innerHTML = "";
    if (err.status === 401) return;
    ccToast("error", "Cover-Reparatur nicht gestartet", err.message);
    return;
  }
  _coverJobId = job.job_id;
  _renderCoverJobStatus(job);
  _stopCoverJobPolling();
  _coverJobPollTimer = setInterval(() => _pollCoverJob(_coverJobId), 1000);
}

document.getElementById("cover-reload-btn").addEventListener("click", loadCoverPreview);
document.getElementById("cover-start-all-btn").addEventListener("click", () => {
  if (_coverPreview) startCoverJob(null, _coverPreview.total);
});
document.getElementById("cover-content").addEventListener("click", (event) => {
  const btn = event.target.closest(".cover-start-btn");
  if (!btn || btn.disabled) return;
  startCoverJob(btn.dataset.code, btn.dataset.count);
});
// Der gespeicherte Report wird erst beim ersten Öffnen des Reiters gelesen.
document.getElementById("health-tab-cover-link").addEventListener("shown.bs.tab", () => {
  if (!_coverLoaded) loadCoverPreview();
});

// ── Musicbrainz-Reparatur (gespeicherter Report, kein Health-Scan) ───────────
// Vorschau: GET /api/v1/library/repair-plan/metadata liest nur den persistierten
// Report. Start: POST /api/v1/jobs/repair-metadata mit der Report-Kennung der
// geladenen Vorschau. Der Lauf ist ein Subprozess ohne zuverlässigen Abbruch —
// bewusst kein Abbrechen-Button. Die Tracknummern-Prüfung ist kein Teil dieses Reiters.

const _MB_CODES = ["META_MB_RECORDING_MISSING", "META_MB_RELEASE_MISSING", "META_ISRC_MISSING"];
const _MB_CODE_LABELS = {
  META_MB_RECORDING_MISSING: "MusicBrainz Recording-ID fehlt",
  META_MB_RELEASE_MISSING: "MusicBrainz Release-ID fehlt",
  META_ISRC_MISSING: "ISRC fehlt",
};
const _MB_CANDIDATE_ROWS = 200;

let _mbPreview = null;
let _mbLoaded = false;
let _mbBusy = false;
let _mbJobPollTimer = null;
let _mbJobId = null;

function _stopMbJobPolling() {
  if (_mbJobPollTimer) { clearInterval(_mbJobPollTimer); _mbJobPollTimer = null; }
}

function _mbScanTimeText(iso) {
  if (!iso) return "unbekannt";
  const d = new Date(iso);
  return isNaN(d.getTime()) ? String(iso) : d.toLocaleString("de-DE");
}

// Album-Kontext: Feld aus dem Report, sonst aus dem Pfad (…/Artist/Album/Datei).
function _mbAlbumContext(c) {
  if (c.album) return c.album;
  const parts = String(c.path || "").split("/").filter(Boolean);
  return parts.length >= 3 ? parts[parts.length - 2] : "";
}

function _applyMbButtonState() {
  const p = _mbPreview;
  const canStart = !!(p && p.report_scanned_at && !_mbBusy);
  document.getElementById("musicbrainz-start-all-btn").disabled = !(canStart && p.total > 0);
  document.getElementById("musicbrainz-reload-btn").disabled = _mbBusy;
  document.querySelectorAll(".musicbrainz-start-btn").forEach((btn) => {
    const n = (p && p.counts_by_issue_code[btn.dataset.code]) || 0;
    btn.disabled = !(canStart && n > 0);
  });
}

function _mbCandidateRowHtml(c) {
  const album = _mbAlbumContext(c);
  const missing = '<span class="text-secondary">nicht im Report</span>';
  return `<tr>
    <td>${c.artist ? _escapeHtml(c.artist) : missing}</td>
    <td>${c.title ? _escapeHtml(c.title) : missing}</td>
    <td class="d-none d-md-table-cell">${album ? _escapeHtml(album) : '<span class="text-secondary">–</span>'}</td>
    <td class="d-none d-md-table-cell"><span class="health-path text-secondary small">${_escapeHtml(c.path || "–")}</span></td>
    <td><span class="small">${_escapeHtml(c.issue_code)}</span></td>
    <td class="d-none d-md-table-cell">${ccStatusBadge(ccStatusKind(c.severity), c.severity)}</td>
  </tr>`;
}

function renderMbPreview(el, p) {
  _mbPreview = p;
  const staleHtml = p.stale
    ? '<div class="alert alert-warning mb-3" role="alert">'
      + `${ccIcon("alert", "me-1")}Der gespeicherte Report ist veraltet (Stand ${_escapeHtml(_mbScanTimeText(p.report_scanned_at))}). `
      + "Er wird nicht automatisch erneuert — die Kandidaten können nicht mehr dem aktuellen Stand der Library entsprechen. "
      + "Ein neuer Health-Scan lässt sich im Seitenkopf manuell starten.</div>"
    : "";
  const noStampHtml = !p.report_scanned_at
    ? '<div class="alert alert-warning mb-3" role="alert">'
      + `${ccIcon("alert", "me-1")}Der Report enthält keinen Scan-Zeitpunkt. Die Reparatur ist erst nach einem neuen, manuell gestarteten Health-Scan möglich.</div>`
    : "";
  const statusBadge = p.stale
    ? ccStatusBadge("warn", "Veraltet")
    : ccStatusBadge("ok", "Aktuell");

  const kpis = _MB_CODES.map((code) => {
    const n = p.counts_by_issue_code[code] || 0;
    return `<div class="col-12 col-sm-6 col-lg-4">
      <div class="card card-sm"><div class="card-body">
        <div class="subheader">${_escapeHtml(_MB_CODE_LABELS[code])}</div>
        <div class="h2 mb-1">${_escapeHtml(String(n))}</div>
        <div class="text-secondary small text-truncate mb-2">${_escapeHtml(code)}</div>
        <button type="button" class="btn btn-sm btn-outline-warning musicbrainz-start-btn" data-code="${_escapeHtml(code)}" data-count="${n}"
                aria-label="${_escapeHtml(_MB_CODE_LABELS[code])} reparieren" disabled>Reparieren</button>
      </div></div>
    </div>`;
  }).join("");

  let tableHtml;
  if (!p.candidates.length) {
    tableHtml = '<div class="empty py-4"><div class="empty-icon">' + ccIcon("check")
      + '</div><p class="empty-title">Keine offenen Metadaten-Probleme</p>'
      + '<p class="empty-subtitle text-secondary">Im gespeicherten Report gibt es keine offenen MusicBrainz-/ISRC-Findings.</p></div>';
  } else {
    const shown = p.candidates.slice(0, _MB_CANDIDATE_ROWS);
    const more = p.candidates.length > shown.length
      ? `<p class="small text-secondary mt-2 mb-0">Zeige ${shown.length} von ${p.candidates.length} Kandidaten — die Reparatur betrifft alle ${p.candidates.length}.</p>`
      : "";
    tableHtml = `<div class="table-responsive"><table class="table card-table table-vcenter">
      <thead><tr><th>Artist</th><th>Titel</th><th class="d-none d-md-table-cell">Album</th><th class="d-none d-md-table-cell">Dateipfad</th><th>Issue-Code</th><th class="d-none d-md-table-cell">Severity</th></tr></thead>
      <tbody>${shown.map(_mbCandidateRowHtml).join("")}</tbody></table></div>${more}`;
  }

  el.innerHTML = `${staleHtml}${noStampHtml}
    <div class="d-flex flex-wrap align-items-center gap-2 mb-3">
      ${statusBadge}
      <span class="small">Letzter Health-Scan: ${_escapeHtml(_mbScanTimeText(p.report_scanned_at))}</span>
      <span class="small text-secondary ms-md-auto">Offene Metadaten-Findings gesamt: <strong>${_escapeHtml(String(p.total))}</strong></span>
    </div>
    <div class="row g-2 mb-3">${kpis}</div>
    ${tableHtml}`;
  _applyMbButtonState();
}

async function loadMbPreview() {
  const el = document.getElementById("musicbrainz-content");
  ccState.loading(el);
  _mbPreview = null;
  _applyMbButtonState();
  try {
    const body = await ccApi("GET", "/api/v1/library/repair-plan/metadata");
    _mbLoaded = true;
    renderMbPreview(el, body);
  } catch (err) {
    if (err.status === 401) return;
    if (err.status === 403) { ccState.denied(el); return; }
    if (err.status === 404) {
      _mbLoaded = true;
      ccState.empty(el, "Noch kein Health-Report vorhanden",
        "Starte oben im Seitenkopf manuell einen Health Scan. Der Musicbrainz-Reiter liest anschließend den gespeicherten Report.");
      return;
    }
    ccState.error(el, err.message, loadMbPreview);
  }
}

function _mbSelectionLabel(code) {
  return code ? `${_MB_CODE_LABELS[code] || code} (${code})` : "alle drei Metadaten-Typen";
}

function _mbConfirmText(code, count) {
  const p = _mbPreview;
  const stale = p && p.stale
    ? ` ACHTUNG: Der Report ist veraltet (Stand ${_mbScanTimeText(p.report_scanned_at)}) und wird nicht erneuert.`
    : "";
  return `Betrifft ${count} offene Kandidat(en) aus der geladenen Vorschau: ${_mbSelectionLabel(code)}. `
    + "Die MusicBrainz-Abfragen werden extern ausgeführt. "
    + "Es werden nur fehlende IDs bzw. ISRC ergänzt; vorhandene IDs werden nicht überschrieben. "
    + "Nicht eindeutig zuordenbare Fälle werden übersprungen. "
    + "Die bestehenden Backup- und Rollback-Sicherungen bleiben aktiv, die Audio-Daten bleiben unverändert. "
    + "Es wird kein neuer Health-Scan gestartet; die Findings werden erst durch einen späteren manuellen Scan aktualisiert."
    + stale;
}

function _mbResultRow(label, valueHtml) {
  return `<div class="col-6 col-md-3"><div class="subheader">${_escapeHtml(label)}</div><div>${valueHtml}</div></div>`;
}

function _renderMbJobStatus(job) {
  const el = document.getElementById("musicbrainz-job-content");

  if (job.status === "PENDING" || job.status === "RUNNING") {
    _mbBusy = true;
    _applyMbButtonState();
    el.innerHTML = _jobRunningHtml(job);
    return;
  }

  _stopMbJobPolling();
  _mbBusy = false;
  _applyMbButtonState();
  const r = job.result || {};
  const tail = r.stderr_tail && !r.stdout_tail ? r.stderr_tail : (r.stdout_tail || "");

  if (job.status === "SUCCEEDED" || job.status === "FAILED") {
    const kind = job.status === "FAILED" ? "error" : (r.failed ? "warn" : (r.status === "SUCCESS" ? "ok" : "warn"));
    const num = (v) => _escapeHtml(String(v ?? 0));
    const changed = (r.changed_files || []).length;
    const affected = (r.affected_files || []).length;
    el.innerHTML = _jobResultHtml(kind, job.status === "FAILED" ? "Fehlgeschlagen" : (r.status || "Fertig"),
        job.status === "FAILED" ? _escapeHtml(job.error || r.error_message || "Unbekannter Fehler") : _escapeHtml(_repairOutcomeText(r)))
      + `<div class="row g-2 mt-2">
          ${_mbResultRow("Repair-ID", _escapeHtml(r.repair_id || "–"))}
          ${_mbResultRow("Typ", _escapeHtml(r.issue_code || "alle drei"))}
          ${_mbResultRow("Kandidaten", num(r.candidates_total))}
          ${_mbResultRow("Exit-Code", _escapeHtml(r.exit_code == null ? "–" : String(r.exit_code)))}
          ${_mbResultRow("Erfolgreich", num(r.success))}
          ${_mbResultRow("Fehlgeschlagen", num(r.failed))}
          ${_mbResultRow("Übersprungen", num(r.skipped))}
          ${_mbResultRow("Zu überprüfen", num(r.unresolved))}
          ${_mbResultRow("Betroffene Dateien", num(affected))}
          ${_mbResultRow("Geänderte Dateien", num(changed))}
        </div>`
      + (r.error_message && job.status !== "FAILED" ? `<div class="text-danger small mt-2">${_escapeHtml(r.error_message)}</div>` : "")
      + (r.note ? `<p class="small text-secondary mt-2 mb-0">${_escapeHtml(r.note)}</p>` : "")
      + _jobTailHtml(tail);
    if (job.status === "FAILED") {
      ccToast("error", "Metadaten-Reparatur fehlgeschlagen", job.error || r.error_message || "");
    } else {
      ccToast(r.failed ? "error" : "ok", `Metadaten-Reparatur ${_repairOutcomeText(r)}`);
    }
    loadRepairHistory();
    loadRepairStatistics();
    loadJobs();
  } else {
    el.innerHTML = _jobResultHtml("neutral", "Abgebrochen", "");
  }
}

async function _pollMbJob(jobId) {
  try {
    const res = await fetch(apiUrl(`/api/v1/jobs/${encodeURIComponent(jobId)}`), { credentials: "same-origin" });
    if (res.status === 401) { showOnly("login-view"); _stopMbJobPolling(); return; }
    if (!res.ok) return;
    _renderMbJobStatus(await res.json());
  } catch (err) {}
}

async function startMbJob(code, count) {
  const p = _mbPreview;
  if (!p || !p.report_scanned_at || _mbBusy) return;
  if (code && !_MB_CODES.includes(code)) return;
  const confirmed = await ccConfirm({
    title: code ? `${_MB_CODE_LABELS[code] || code}: Metadaten-Reparatur starten?` : "Alle Metadaten-Probleme reparieren?",
    text: _mbConfirmText(code, count),
    confirmLabel: "Metadaten-Reparatur starten",
    danger: true,
  });
  if (!confirmed) return;

  _mbBusy = true;
  _applyMbButtonState();
  document.getElementById("musicbrainz-job-content").innerHTML = _jobRunningHtml({ status: "PENDING", progress: 0, message: "Wird gestartet …" });

  const body = { report_scanned_at: p.report_scanned_at };
  if (code) body.issue_code = code;
  let job;
  try {
    job = await ccApi("POST", "/api/v1/jobs/repair-metadata", body);
  } catch (err) {
    _mbBusy = false;
    _applyMbButtonState();
    document.getElementById("musicbrainz-job-content").innerHTML = "";
    if (err.status === 401) return;
    ccToast("error", "Metadaten-Reparatur nicht gestartet", err.message);
    return;
  }
  _mbJobId = job.job_id;
  _renderMbJobStatus(job);
  _stopMbJobPolling();
  _mbJobPollTimer = setInterval(() => _pollMbJob(_mbJobId), 1000);
}

document.getElementById("musicbrainz-reload-btn").addEventListener("click", loadMbPreview);
document.getElementById("musicbrainz-start-all-btn").addEventListener("click", () => {
  if (_mbPreview) startMbJob(null, _mbPreview.total);
});
document.getElementById("musicbrainz-content").addEventListener("click", (event) => {
  const btn = event.target.closest(".musicbrainz-start-btn");
  if (!btn || btn.disabled) return;
  startMbJob(btn.dataset.code, btn.dataset.count);
});
// Der gespeicherte Report wird erst beim ersten Öffnen des Reiters gelesen.
document.getElementById("health-tab-musicbrainz-link").addEventListener("shown.bs.tab", () => {
  if (!_mbLoaded) loadMbPreview();
});

// ── Repair-History / Repair-Statistik / Jobs ─────────────────────────────

function _statCard(label, value) {
  return `<div class="col-6 col-md-3"><div class="card card-sm"><div class="card-body"><div class="subheader">${_escapeHtml(label)}</div><div class="h2 mb-0">${_escapeHtml(String(value))}</div></div></div></div>`;
}
function renderRepairStatistics(el, stats) {
  if (!stats.total_runs) { el.innerHTML = '<p class="mb-0">Noch keine Reparaturläufe vorhanden.</p>'; return; }
  const topCodes = stats.most_common_issue_codes.slice(0, 5)
    .map(([code, n]) => `<span class="badge bg-secondary-lt">${_escapeHtml(code)} <strong>${_escapeHtml(String(n))}</strong></span>`).join("");
  el.innerHTML = `
    <div class="row g-3">
      ${_statCard("Läufe", stats.total_runs)}
      ${_statCard("Erfolgreich", stats.success)}
      ${_statCard("Fehlgeschlagen", stats.failed)}
      ${_statCard("Übersprungen", stats.skipped)}
    </div>
    ${topCodes ? `<div class="small mt-3 mb-1">Häufigste Issue-Codes</div><div class="d-flex flex-wrap gap-2">${topCodes}</div>` : ""}
  `;
}
function loadRepairStatistics() {
  return _loadInto("repair-statistics-content", "/api/v1/library/repairs/statistics", renderRepairStatistics);
}

const _HISTORY_PREVIEW_ROWS = 5;
let _lastRepairHistory = null;
let _repairHistoryExpanded = false;

function _repairStatusColor(status) {
  return status === "SUCCESS" ? "green" : (status === "FAILED" ? "red" : "yellow");
}

function renderRepairHistory(el, body) {
  _lastRepairHistory = body;
  if (!body.runs.length) { el.innerHTML = '<p class="mb-0">Noch keine Reparaturläufe vorhanden.</p>'; return; }
  const truncNote = body.total > body.runs.length
    ? `<p class="small mb-2">Zeige ${body.runs.length} von ${body.total} — ältere nicht geladen.</p>`
    : "";
  const shown = _repairHistoryExpanded ? body.runs : body.runs.slice(0, _HISTORY_PREVIEW_ROWS);
  const rest = body.runs.length - shown.length;
  const toggle = rest > 0
    ? `<button type="button" class="list-group-item list-group-item-action text-secondary history-more-btn">${rest} weitere anzeigen</button>`
    : (_repairHistoryExpanded && body.runs.length > _HISTORY_PREVIEW_ROWS
      ? '<button type="button" class="list-group-item list-group-item-action text-secondary history-more-btn">Weniger anzeigen</button>' : "");
  el.innerHTML = truncNote + '<div class="list-group list-group-flush border rounded">' + shown.map((r) => `
    <div class="list-group-item d-flex align-items-start gap-2">
      ${ccStatusBadge(ccStatusKind(r.status), r.status)}
      <div class="health-path">
        <div>${_escapeHtml(r.level)}${r.artist ? " · " + _escapeHtml(r.artist) : ""}</div>
        <div class="text-secondary small">${_escapeHtml(r.kind)} · ${_escapeHtml(r.triggered_by)}</div>
      </div>
      <div class="text-secondary small text-nowrap">${_escapeHtml(new Date(r.started_at).toLocaleString())}</div>
    </div>
  `).join("") + toggle + "</div>";
}
function loadRepairHistory() {
  return _loadInto("repair-history-content", "/api/v1/library/repairs/history?limit=20", renderRepairHistory);
}
document.getElementById("repair-history-content").addEventListener("click", (event) => {
  if (!event.target.closest(".history-more-btn") || !_lastRepairHistory) return;
  _repairHistoryExpanded = !_repairHistoryExpanded;
  renderRepairHistory(document.getElementById("repair-history-content"), _lastRepairHistory);
});

const _JOB_STATUS_COLOR = {
  SUCCEEDED: "green", FAILED: "red", CANCELLED: "red",
};

function renderJobs(el, body) {
  if (!body.jobs.length) { ccState.empty(el, "Keine Jobs.", "Hier erscheinen Health-Scans und Reparaturen."); return; }
  el.innerHTML = '<div class="list-group list-group-flush border rounded">' + body.jobs.map((j) => {
    // Laufende Jobs türkis (Standard Abschnitt 2), abgebrochene wie bisher rot.
    const done = j.status in _JOB_STATUS_COLOR;
    const kind = j.status === "CANCELLED" ? "error" : ccStatusKind(j.status);
    const statusHtml = ccStatusBadge(kind, done ? j.status : `${j.status} (${j.progress.toFixed(0)}%)`);
    const errorHtml = j.error ? `<div class="text-danger small">${_escapeHtml(j.error)}</div>` : "";
    return `
      <div class="list-group-item d-flex align-items-start gap-2">
        ${statusHtml}
        <div class="health-path">
          <div>${_escapeHtml(j.kind)}</div>
          <div class="text-secondary small">Initiator: ${_escapeHtml(j.initiator)} · ${_escapeHtml(j.job_id)}</div>
          ${errorHtml}
        </div>
        <div class="text-secondary small text-nowrap">${_escapeHtml(new Date(j.created_at).toLocaleString())}</div>
      </div>
    `;
  }).join("") + "</div>";
}
function loadJobs() {
  return _loadInto("jobs-content", "/api/v1/jobs?limit=20", renderJobs);
}
document.getElementById("jobs-refresh-btn").addEventListener("click", loadJobs);

// ── Init ──────────────────────────────────────────────────────────────

function initPage() {
  checkAuth().then((who) => {
    if (!who) return;
    loadHealth();
    loadScoreHistory();
    loadFindings();
    loadRepairStatistics();
    loadRepairHistory();
    loadJobs();
    loadNavidromeStatus();
  });
}
initPage();
