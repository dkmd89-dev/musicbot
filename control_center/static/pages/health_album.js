// Health › Reiter „Album-Konsistenz“ (gespeicherter Report, kein Health-Scan)
//
// Bereich A: ALBUM_COVER_INCONSISTENT  — GET /api/v1/library/repair-plan/album-cover,
//            POST /api/v1/jobs/repair-album-cover
// Bereich B: ALBUM_RELEASE_ID_INCONSISTENT — GET /api/v1/library/repair-plan/album-release-id,
//            POST /api/v1/jobs/repair-album-release-id
//
// Läuft nach health.js und nutzt dessen Job-Anzeige-Helfer (_jobRunningHtml,
// _jobResultHtml, _jobTailHtml, loadRepairHistory …). Jede Reparatur betrifft
// genau EIN Album und braucht eine ausdrückliche Bestätigung. Die Release-ID
// wird nie vorausgewählt; angeboten werden nur IDs, die der Server im Album
// gefunden hat (die Prüfung passiert zusätzlich serverseitig). Die Läufe sind
// atomare Subprozesse — bewusst kein Abbrechen-Button.

const _ALB_PAGE_SIZE = 15;

const _alb = {
  cover: { preview: null, loaded: false, selected: null, page: 0, query: "" },
  release: { preview: null, loaded: false, selected: null, page: 0, query: "", choice: null },
  busy: false,
  timer: null,
  jobId: null,
  jobTarget: null,
};

function _albStopPolling() {
  if (_alb.timer) { clearInterval(_alb.timer); _alb.timer = null; }
}

function _albTime(iso) {
  if (!iso) return "unbekannt";
  const d = new Date(iso);
  return isNaN(d.getTime()) ? String(iso) : d.toLocaleString("de-DE");
}

function _albEl(kind, part) {
  return document.getElementById(`album-${kind}-${part}`);
}

function _albApplyButtonState() {
  document.getElementById("album-reload-btn").disabled = _alb.busy;
  document.querySelectorAll(".album-start-btn").forEach((btn) => {
    const kind = btn.dataset.kind;
    const ready = kind === "cover" ? btn.dataset.ready === "1" : !!_alb.release.choice;
    btn.disabled = _alb.busy || !ready;
  });
  document.querySelectorAll(".album-select-btn, .album-release-choice").forEach((el) => {
    el.disabled = _alb.busy;
  });
}

function _albStaleHtml(p) {
  if (!p.report_scanned_at) {
    return '<div class="alert alert-warning mb-3" role="alert">'
      + `${ccIcon("alert", "me-1")}Der Report enthält keinen Scan-Zeitpunkt. Die Reparatur ist erst nach einem neuen, manuell gestarteten Health-Scan möglich.</div>`;
  }
  if (!p.stale) return "";
  return '<div class="alert alert-warning mb-3" role="alert">'
    + `${ccIcon("alert", "me-1")}Der gespeicherte Report ist veraltet (Stand ${_escapeHtml(_albTime(p.report_scanned_at))}). `
    + "Er wird nicht automatisch erneuert. Ein neuer Health-Scan lässt sich im Seitenkopf manuell starten.</div>";
}

function _albTrackNo(t) {
  return t.track_number == null ? "–" : _escapeHtml(String(t.track_number));
}

function _albFilteredAlbums(kind) {
  const s = _alb[kind];
  const q = s.query.trim().toLowerCase();
  const all = s.preview.albums;
  if (!q) return all;
  return all.filter((a) => `${a.artist || ""} ${a.album || ""}`.toLowerCase().includes(q));
}

function _albListHtml(kind) {
  const s = _alb[kind];
  const albums = _albFilteredAlbums(kind);
  const pages = Math.max(1, Math.ceil(albums.length / _ALB_PAGE_SIZE));
  if (s.page >= pages) s.page = pages - 1;
  const slice = albums.slice(s.page * _ALB_PAGE_SIZE, (s.page + 1) * _ALB_PAGE_SIZE);
  const rows = slice.map((a) => {
    const active = a.album_id === s.selected;
    const extra = kind === "cover"
      ? `<td class="d-none d-md-table-cell">${_escapeHtml(String(a.tracks_to_change))}</td>`
      : `<td class="d-none d-md-table-cell">${_escapeHtml(String(a.groups.length))}</td>`;
    return `<tr${active ? ' class="table-active"' : ""}>
      <td>${_escapeHtml(a.artist || "–")}</td>
      <td>${_escapeHtml(a.album || "–")}</td>
      <td>${_escapeHtml(String(a.tracks.length))}</td>
      ${extra}
      <td class="text-end"><button type="button" class="btn btn-sm btn-outline-primary album-select-btn"
          data-kind="${kind}" data-album="${_escapeHtml(a.album_id)}"
          aria-label="Details zu ${_escapeHtml(a.artist || "")} – ${_escapeHtml(a.album || "")}">Details</button></td>
    </tr>`;
  }).join("");
  const extraHead = kind === "cover" ? "Anzupassen" : "Verschiedene IDs";
  const pager = pages > 1
    ? `<div class="d-flex align-items-center gap-2 mt-2">
        <button type="button" class="btn btn-sm btn-outline-secondary album-page-btn" data-kind="${kind}" data-dir="-1" ${s.page === 0 ? "disabled" : ""}>Zurück</button>
        <span class="small text-secondary">Seite ${s.page + 1} von ${pages} · ${albums.length} Alben</span>
        <button type="button" class="btn btn-sm btn-outline-secondary album-page-btn" data-kind="${kind}" data-dir="1" ${s.page >= pages - 1 ? "disabled" : ""}>Weiter</button>
      </div>`
    : "";
  const body = slice.length
    ? `<div class="table-responsive"><table class="table card-table table-vcenter">
        <thead><tr><th>Artist</th><th>Album</th><th>Tracks</th><th class="d-none d-md-table-cell">${extraHead}</th><th></th></tr></thead>
        <tbody>${rows}</tbody></table></div>${pager}`
    : '<p class="small text-secondary mb-0">Kein Album passt zur Suche.</p>';
  return body;
}

function _albCoverDetailHtml(a) {
  const target = a.target
    ? `<div class="mb-2">Gemeinsames Cover: <strong>${_escapeHtml(`${a.target.width}x${a.target.height}`)}</strong>
         <span class="text-secondary small">(vom Track ${_escapeHtml(a.target.path.split("/").pop())})</span></div>`
    : '<div class="alert alert-warning mb-2" role="alert">Im Album gibt es kein brauchbares (quadratisches, dekodierbares) Cover — es kann nichts vereinheitlicht werden.</div>';
  const dims = (a.dimensions || []).map((d) => `<span class="badge bg-secondary-lt me-1">${_escapeHtml(d)}</span>`).join("");
  const actionBadge = (t) => {
    if (t.action === "UNIFY") return ccStatusBadge("warn", "Wird angepasst");
    if (t.action === "KEEP") return ccStatusBadge("ok", "Zielcover");
    return ccStatusBadge("neutral", "Unverändert");
  };
  const rows = a.tracks.map((t) => `<tr>
    <td>${_albTrackNo(t)}</td>
    <td>${_escapeHtml(t.title || t.path)}</td>
    <td>${_escapeHtml(t.cover || "–")}</td>
    <td>${actionBadge(t)}<div class="small text-secondary">${_escapeHtml(t.reason || "")}</div></td>
  </tr>`).join("");
  return `<div class="card-body">
    <h5 class="mb-1">${_escapeHtml(a.artist || "")} – ${_escapeHtml(a.album || "")}</h5>
    <div class="mb-2"><span class="small text-secondary me-1">Erkannte Cover-Abmessungen:</span>${dims || "–"}</div>
    ${target}
    <div class="table-responsive"><table class="table card-table table-vcenter">
      <thead><tr><th>Nr.</th><th>Titel</th><th>Aktuelles Cover</th><th>Geplant</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
    <div class="mt-3"><button type="button" class="btn btn-primary album-start-btn" data-kind="cover"
        data-ready="${a.can_execute ? "1" : "0"}" disabled>Album-Cover vereinheitlichen</button></div>
  </div>`;
}

function _albReleaseChange(a, choice) {
  const norm = (v) => (v || "").trim().toLowerCase();
  return a.tracks.filter((t) => norm(t.release_id) !== norm(choice));
}

function _albReleasePlanHtml(a) {
  const choice = _alb.release.choice;
  if (!choice) {
    return '<p class="small text-secondary mb-0">Wähle eine der vorhandenen Release-IDs, um die geplanten Änderungen zu sehen. Es gibt keine Vorauswahl.</p>';
  }
  const changes = _albReleaseChange(a, choice);
  const list = changes.map((t) => `<li>${_albTrackNo(t)} – ${_escapeHtml(t.title || t.path)}
      <span class="text-secondary small">(${_escapeHtml(t.release_id || "keine ID")})</span></li>`).join("");
  return `<div class="alert alert-info mb-0" role="status">
    Nach der Vereinheitlichung verwendet das Album die Release-ID <code>${_escapeHtml(choice)}</code>.
    ${changes.length
      ? `<div class="mt-1">${changes.length} Track(s) werden geändert:</div><ul class="mb-0">${list}</ul>`
      : '<div class="mt-1">Alle Tracks haben diese ID bereits — es gibt nichts zu ändern.</div>'}
  </div>`;
}

function _albReleaseDetailHtml(a) {
  const choice = _alb.release.choice;
  const groups = a.groups.map((g, i) => `<tr>
    <td><input class="form-check-input album-release-choice" type="radio" name="album-release-choice"
        id="album-release-choice-${i}" value="${_escapeHtml(g.release_id)}" ${choice === g.release_id ? "checked" : ""}
        aria-label="Release-ID ${_escapeHtml(g.release_id)} verwenden"></td>
    <td><label for="album-release-choice-${i}"><code>${_escapeHtml(g.release_id)}</code></label></td>
    <td>${_escapeHtml(String(g.count))}</td>
  </tr>`).join("");
  const rows = a.tracks.map((t) => `<tr>
    <td>${_albTrackNo(t)}</td>
    <td>${_escapeHtml(t.title || t.path)}</td>
    <td>${t.release_id ? `<code class="small">${_escapeHtml(t.release_id)}</code>` : '<span class="text-secondary">keine ID</span>'}</td>
  </tr>`).join("");
  const missing = a.tracks_without_id
    ? `<p class="small text-secondary">${_escapeHtml(String(a.tracks_without_id))} Track(s) haben keine Release-ID; sie erhalten die gewählte ID ebenfalls.</p>`
    : "";
  return `<div class="card-body">
    <h5 class="mb-1">${_escapeHtml(a.artist || "")} – ${_escapeHtml(a.album || "")}</h5>
    <div class="subheader mb-1">Im Album vorhandene Release-IDs</div>
    <div class="table-responsive"><table class="table card-table table-vcenter">
      <thead><tr><th>Wählen</th><th>Release-ID</th><th>Tracks</th></tr></thead>
      <tbody>${groups}</tbody></table></div>
    ${missing}
    <div class="subheader mb-1 mt-2">Aktuelle ID je Track</div>
    <div class="table-responsive"><table class="table card-table table-vcenter">
      <thead><tr><th>Nr.</th><th>Titel</th><th>Release-ID</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
    <div id="album-release-plan" class="mt-3">${_albReleasePlanHtml(a)}</div>
    <div class="mt-3"><button type="button" class="btn btn-primary album-start-btn" data-kind="release" disabled>Release-ID vereinheitlichen</button></div>
  </div>`;
}

function _albSelectedAlbum(kind) {
  const s = _alb[kind];
  return s.preview && s.preview.albums.find((a) => a.album_id === s.selected) || null;
}

function _albRender(kind) {
  const s = _alb[kind];
  const p = s.preview;
  const el = _albEl(kind, "content");
  if (!p) return;
  const statusBadge = p.stale ? ccStatusBadge("warn", "Veraltet") : ccStatusBadge("ok", "Aktuell");
  const head = `${_albStaleHtml(p)}
    <div class="d-flex flex-wrap align-items-center gap-2 mb-3">
      ${statusBadge}
      <span class="small">Letzter Health-Scan: ${_escapeHtml(_albTime(p.report_scanned_at))}</span>
      <span class="small text-secondary ms-md-auto">Betroffene Alben: <strong>${_escapeHtml(String(p.total))}</strong></span>
    </div>`;
  if (!p.total) {
    el.innerHTML = head + '<div class="empty py-4"><div class="empty-icon">' + ccIcon("check")
      + '</div><p class="empty-title">Keine betroffenen Alben</p>'
      + '<p class="empty-subtitle text-secondary">Im gespeicherten Report gibt es hierzu keine offenen Findings.</p></div>';
    return;
  }
  const sel = _albSelectedAlbum(kind);
  const detail = sel
    ? `<div class="card mt-3" id="album-${kind}-detail">${kind === "cover" ? _albCoverDetailHtml(sel) : _albReleaseDetailHtml(sel)}</div>`
    : '<p class="small text-secondary mt-2 mb-0">Wähle ein Album über „Details“, um die Vorschau zu sehen.</p>';
  el.innerHTML = `${head}
    <div class="mb-2"><input type="search" class="form-control form-control-sm album-search" data-kind="${kind}"
        placeholder="Artist oder Album suchen" aria-label="Alben suchen" value="${_escapeHtml(s.query)}"></div>
    ${_albListHtml(kind)}${detail}`;
  _albApplyButtonState();
}

async function _albLoad(kind, path) {
  const el = _albEl(kind, "content");
  ccState.loading(el);
  const s = _alb[kind];
  s.preview = null;
  s.selected = null;
  if (kind === "release") s.choice = null;
  try {
    const body = await ccApi("GET", path);
    s.loaded = true;
    s.preview = body;
    s.page = 0;
    _albRender(kind);
  } catch (err) {
    if (err.status === 401) return;
    if (err.status === 403) { ccState.denied(el); return; }
    if (err.status === 404) {
      s.loaded = true;
      ccState.empty(el, "Noch kein Health-Report vorhanden",
        "Starte oben im Seitenkopf manuell einen Health Scan. Dieser Reiter liest anschließend den gespeicherten Report.");
      return;
    }
    ccState.error(el, err.message, () => _albLoad(kind, path));
  }
}

function loadAlbumPreviews() {
  _albLoad("cover", "/api/v1/library/repair-plan/album-cover");
  _albLoad("release", "/api/v1/library/repair-plan/album-release-id");
}

// ── Bestätigung ───────────────────────────────────────────────────────────

function _albStaleNote(p) {
  return p && p.stale
    ? ` ACHTUNG: Der Report ist veraltet (Stand ${_albTime(p.report_scanned_at)}) und wird nicht erneuert.`
    : "";
}

function _albCoverConfirmText(a, p) {
  return `Album: ${a.artist} – ${a.album}. ${a.tracks_to_change} Track(s) erhalten das gemeinsame Cover `
    + `(${a.target.width}x${a.target.height}) des Tracks ${a.target.path.split("/").pop()}. `
    + "Tracks mit größerem oder nicht lesbarem Cover bleiben unverändert. "
    + "Es wird ausschließlich das Cover dieses Albums geschrieben — keine ARTWORK_*-Reparatur, keine anderen Tags, keine anderen Alben. "
    + "Backup und Rollback bleiben aktiv, die Audio-Daten bleiben unverändert. "
    + "Es wird kein neuer Health-Scan gestartet; die Findings werden erst durch einen späteren manuellen Scan aktualisiert."
    + _albStaleNote(p);
}

function _albReleaseConfirmText(a, choice, changes, p) {
  return `Album: ${a.artist} – ${a.album}. Alle ${a.tracks.length} Tracks verwenden danach die Release-ID ${choice}; `
    + `${changes.length} Track(s) werden geändert. `
    + "Es wird ausschließlich das Release-ID-Feld dieses Albums überschrieben — keine anderen Metadatenfelder, keine anderen Alben, kein Audio. "
    + "Vor dem Schreiben wird geprüft, dass die Dateien seit der Vorschau unverändert sind. Backup und Rollback bleiben aktiv. "
    + "Es wird kein neuer Health-Scan gestartet; die Findings werden erst durch einen späteren manuellen Scan aktualisiert."
    + _albStaleNote(p);
}

// ── Job-Anzeige ───────────────────────────────────────────────────────────

function _albResultRow(label, valueHtml) {
  return `<div class="col-6 col-md-3"><div class="subheader">${_escapeHtml(label)}</div><div>${valueHtml}</div></div>`;
}

function _albTrackResultsHtml(tracks) {
  if (!tracks || !tracks.length) return "";
  const rows = tracks.map((t) => `<tr>
    <td><span class="health-path small">${_escapeHtml(t.file || "–")}</span></td>
    <td>${ccStatusBadge(ccStatusKind(t.status), t.status || "–")}</td>
    <td class="small text-secondary">${_escapeHtml(t.error || "")}</td>
  </tr>`).join("");
  return `<div class="table-responsive mt-2"><table class="table card-table table-vcenter">
    <thead><tr><th>Track</th><th>Ergebnis</th><th>Hinweis</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

function _albRenderJob(job) {
  const el = _albEl(_alb.jobTarget, "job-content");
  if (job.status === "PENDING" || job.status === "RUNNING") {
    _alb.busy = true;
    _albApplyButtonState();
    el.innerHTML = _jobRunningHtml(job);
    return;
  }
  _albStopPolling();
  _alb.busy = false;
  _albApplyButtonState();
  const r = job.result || {};
  const tail = r.stderr_tail && !r.stdout_tail ? r.stderr_tail : (r.stdout_tail || "");
  if (job.status === "SUCCEEDED" || job.status === "FAILED") {
    const kind = job.status === "FAILED" ? "error" : (r.failed ? "warn" : (r.status === "SUCCESS" ? "ok" : "warn"));
    const num = (v) => _escapeHtml(String(v ?? 0));
    const album = r.artist || r.album ? `${r.artist || ""} – ${r.album || ""}` : "–";
    el.innerHTML = _jobResultHtml(kind, job.status === "FAILED" ? "Fehlgeschlagen" : (r.status || "Fertig"),
        job.status === "FAILED" ? _escapeHtml(job.error || r.error_message || "Unbekannter Fehler") : _escapeHtml(_repairOutcomeText(r)))
      + `<div class="row g-2 mt-2">
          ${_albResultRow("Album", _escapeHtml(album))}
          ${_albResultRow("Repair-ID", _escapeHtml(r.repair_id || "–"))}
          ${_albResultRow("Erfolgreich", num(r.success))}
          ${_albResultRow("Fehlgeschlagen", num(r.failed))}
          ${_albResultRow("Übersprungen", num(r.skipped))}
          ${_albResultRow("Zu überprüfen", num(r.unresolved))}
          ${_albResultRow("Geänderte Dateien", num((r.changed_files || []).length))}
          ${_albResultRow("Exit-Code", _escapeHtml(r.exit_code == null ? "–" : String(r.exit_code)))}
        </div>`
      + (r.release_id ? `<p class="small mt-2 mb-0">Gewählte Release-ID: <code>${_escapeHtml(r.release_id)}</code></p>` : "")
      + _albTrackResultsHtml(r.tracks)
      + (r.error_message && job.status !== "FAILED" ? `<div class="text-danger small mt-2">${_escapeHtml(r.error_message)}</div>` : "")
      + (r.note ? `<p class="small text-secondary mt-2 mb-0">${_escapeHtml(r.note)}</p>` : "")
      + _jobTailHtml(tail);
    if (job.status === "FAILED") {
      ccToast("error", "Album-Reparatur fehlgeschlagen", job.error || r.error_message || "");
    } else {
      ccToast(r.failed ? "error" : "ok", `Album-Reparatur ${_repairOutcomeText(r)}`);
    }
    loadRepairHistory();
    loadRepairStatistics();
    loadJobs();
  } else {
    el.innerHTML = _jobResultHtml("neutral", "Abgebrochen", "");
  }
}

async function _albPoll(jobId) {
  try {
    const res = await fetch(apiUrl(`/api/v1/jobs/${encodeURIComponent(jobId)}`), { credentials: "same-origin" });
    if (res.status === 401) { showOnly("login-view"); _albStopPolling(); return; }
    if (!res.ok) return;
    _albRenderJob(await res.json());
  } catch (err) {}
}

async function _albStartJob(kind) {
  if (_alb.busy) return;
  const s = _alb[kind];
  const p = s.preview;
  const a = _albSelectedAlbum(kind);
  if (!p || !p.report_scanned_at || !a) return;

  let path;
  let body;
  let title;
  let text;
  if (kind === "cover") {
    if (!a.can_execute || !a.target) return;
    path = "/api/v1/jobs/repair-album-cover";
    body = { report_scanned_at: p.report_scanned_at, album_id: a.album_id, target_sha256: a.target.sha256 || "", confirmed: true };
    title = `Album-Cover vereinheitlichen: ${a.artist} – ${a.album}?`;
    text = _albCoverConfirmText(a, p);
  } else {
    const choice = _alb.release.choice;
    const known = a.groups.some((g) => g.release_id === choice);
    if (!choice || !known) return;
    const changes = _albReleaseChange(a, choice);
    if (!changes.length) { ccToast("warn", "Nichts zu ändern", "Alle Tracks haben diese Release-ID bereits."); return; }
    path = "/api/v1/jobs/repair-album-release-id";
    body = { report_scanned_at: p.report_scanned_at, album_id: a.album_id, release_id: choice, confirmed: true };
    title = `Release-ID vereinheitlichen: ${a.artist} – ${a.album}?`;
    text = _albReleaseConfirmText(a, choice, changes, p);
  }

  const confirmed = await ccConfirm({ title, text, confirmLabel: "Reparatur starten", danger: true });
  if (!confirmed) return;

  _alb.busy = true;
  _alb.jobTarget = kind;
  _albApplyButtonState();
  _albEl(kind, "job-content").innerHTML = _jobRunningHtml({ status: "PENDING", progress: 0, message: "Wird gestartet …" });
  let job;
  try {
    job = await ccApi("POST", path, body);
  } catch (err) {
    _alb.busy = false;
    _albApplyButtonState();
    _albEl(kind, "job-content").innerHTML = "";
    if (err.status === 401) return;
    ccToast("error", "Album-Reparatur nicht gestartet", err.message);
    return;
  }
  _alb.jobId = job.job_id;
  _albRenderJob(job);
  _albStopPolling();
  _alb.timer = setInterval(() => _albPoll(_alb.jobId), 1000);
}

// ── Ereignisse ────────────────────────────────────────────────────────────

document.getElementById("album-reload-btn").addEventListener("click", loadAlbumPreviews);

document.getElementById("health-tab-album").addEventListener("click", (event) => {
  const sel = event.target.closest(".album-select-btn");
  if (sel && !sel.disabled) {
    const kind = sel.dataset.kind;
    _alb[kind].selected = sel.dataset.album;
    if (kind === "release") _alb.release.choice = null;
    _albRender(kind);
    return;
  }
  const pg = event.target.closest(".album-page-btn");
  if (pg && !pg.disabled) {
    _alb[pg.dataset.kind].page += Number(pg.dataset.dir);
    _albRender(pg.dataset.kind);
    return;
  }
  const start = event.target.closest(".album-start-btn");
  if (start && !start.disabled) _albStartJob(start.dataset.kind);
});

document.getElementById("health-tab-album").addEventListener("change", (event) => {
  const radio = event.target.closest(".album-release-choice");
  if (!radio || _alb.busy) return;
  _alb.release.choice = radio.value;
  const a = _albSelectedAlbum("release");
  if (a) document.getElementById("album-release-plan").innerHTML = _albReleasePlanHtml(a);
  _albApplyButtonState();
});

document.getElementById("health-tab-album").addEventListener("input", (event) => {
  const box = event.target.closest(".album-search");
  if (!box) return;
  _alb[box.dataset.kind].query = box.value;
  _alb[box.dataset.kind].page = 0;
  _albRender(box.dataset.kind);
  const again = document.querySelector(`.album-search[data-kind="${box.dataset.kind}"]`);
  if (again) { again.focus(); again.setSelectionRange(box.value.length, box.value.length); }
});

// Der gespeicherte Report wird erst beim ersten Öffnen des Reiters gelesen.
document.getElementById("health-tab-album-link").addEventListener("shown.bs.tab", () => {
  if (!_alb.cover.loaded && !_alb.release.loaded) loadAlbumPreviews();
});
