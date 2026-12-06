// control_center/static/pages/library.js
// Library-Übersicht = Metadaten-Werkstatt. Layout nach Nutzer-Mockup 2026-09-30:
// KPI-Bar mit fünf Segmenten, Filter-Chips, Health-Trend inline, Scan kollabiert.
// Endpunkte unverändert.

let _artistsOverviewCache = [];
const _ARTISTS_PAGE_SIZE = 15;
let _artistsVisibleCount = _ARTISTS_PAGE_SIZE;
const _ARTIST_FILTER_ANY = "__any";

// Feste Kategorien-Chips (Nutzer-Mockup 2026-09-30): immer sichtbar,
// unabhängig davon, ob aktuell Artists betroffen sind. Jede Kategorie
// bündelt ein oder mehrere Issue-Codes – Klick filtert auf alle Codes
// der Gruppe.
const _ISSUE_GROUPS = [
  { id: "genre",       label: "Genre",       codes: ["META_GENRE_MISSING"] },
  { id: "cover",       label: "Cover",       codes: ["ARTWORK_MISSING"] },
  { id: "lyrics",      label: "Lyrics",      codes: ["LYRICS_MISSING"] },
  { id: "musicbrainz", label: "MusicBrainz", codes: ["META_MB_RECORDING_MISSING", "META_MB_RELEASE_MISSING"] },
];

function _issueGroupById(id) {
  return _ISSUE_GROUPS.find((g) => g.id === id) || null;
}

function _issueLabel(code) { return _ISSUE_LABELS[code] || code; }

function _healthColorForScore(score) {
  if (typeof score !== "number") return "secondary";
  if (score >= 70) return "green";
  if (score >= 50) return "yellow";
  return "red";
}

function _artistRowHtml(a) {
  const href = `${CC_BASE}/library/${encodeURIComponent(a.artist)}`;
  const hs = a.health_score;
  const color = _healthColorForScore(hs);
  const pct = Math.max(0, Math.min(100, Number(hs) || 0));
  const codes = a.issue_codes || [];
  const topics = codes.length
    ? codes.map((c) => `<span class="badge bg-purple-lt me-1">${_escapeHtml(_issueLabel(c))}</span>`).join("")
    : '<span class="text-secondary">–</span>';

  return `
    <tr class="artist-row" data-href="${_escapeHtml(href)}" tabindex="0" role="link">
      <td><div class="d-flex align-items-center gap-2 min-w-0">
        ${ccIcon("chevron-right", "text-secondary flex-shrink-0")}
        <span class="fw-medium text-truncate" title="${_escapeHtml(a.artist)}">${_escapeHtml(a.artist)}</span>
      </div></td>
      <td class="text-secondary text-end">${a.file_count}</td>
      <td class="text-secondary text-end d-none d-sm-table-cell">${a.album_count}</td>
      <td><div class="d-flex align-items-center gap-2">
        <div class="progress progress-sm flex-fill" style="max-width: 80px;">
          <div class="progress-bar bg-${color}" style="width: ${pct}%"
               role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"></div>
        </div>
        <span class="fw-medium">${hs}</span>
      </div></td>
      <td class="d-none d-md-table-cell">${topics}</td>
      <td class="text-end">
        <a href="${_escapeHtml(href)}" class="btn btn-sm btn-ghost-teal"
           aria-label="${_escapeHtml(a.artist)} bearbeiten">
          ${ccIcon("edit")}<span class="d-none d-lg-inline ms-1">Bearbeiten</span>
        </a>
      </td>
    </tr>`;
}

const _ARTIST_SORT_COMPARATORS = {
  name: (a, b) => a.artist.localeCompare(b.artist),
  files: (a, b) => b.file_count - a.file_count || a.artist.localeCompare(b.artist),
  albums: (a, b) => b.album_count - a.album_count || a.artist.localeCompare(b.artist),
  health: (a, b) => b.health_score - a.health_score || a.artist.localeCompare(b.artist),
  health_asc: (a, b) => a.health_score - b.health_score || a.artist.localeCompare(b.artist),
};

function _artistMatchesIssueFilter(a, filter) {
  if (!filter) return true;
  const codes = a.issue_codes || [];
  if (filter === _ARTIST_FILTER_ANY) return codes.length > 0;
  const group = _issueGroupById(filter);
  if (group) return group.codes.some((c) => codes.includes(c));
  return codes.includes(filter);
}

function _getActiveIssueFilter() {
  const active = document.querySelector("#artist-filter-chips [data-issue].active");
  return active ? active.dataset.issue : "";
}

function _renderArtistFilterChips() {
  const container = document.getElementById("artist-filter-chips");
  if (!container) return;
  const current = _getActiveIssueFilter() || "";

  // Anzahl Artists mit mindestens einem offenen Thema
  let withAny = 0;
  _artistsOverviewCache.forEach((a) => {
    if ((a.issue_codes || []).length > 0) withAny += 1;
  });

  const chip = (value, label, count) => {
    const active = value === current;
    const cls = active
      ? "btn btn-sm btn-primary active"
      : "btn btn-sm btn-outline-secondary";
    // Anzahl nur zeigen, wenn > 0 (sonst leere Pille wie im Mockup)
    const badge = (typeof count === "number" && count > 0)
      ? ` <span class="badge bg-white-lt ms-1">${count}</span>`
      : "";
    return `<button type="button" class="${cls}" data-issue="${_escapeHtml(value)}">${_escapeHtml(label)}${badge}</button>`;
  };

  // 1. Feste Chips: Alle + Offene Themen
  const fixedChips = [
    chip("", "Alle", _artistsOverviewCache.length),
    chip(_ARTIST_FILTER_ANY, "Offene Themen", withAny),
  ];

  // 2. Feste Kategorien: Genre, Cover, Lyrics, MusicBrainz – IMMER sichtbar
  const groupChips = _ISSUE_GROUPS.map((g) => {
    const n = _artistsOverviewCache.filter((a) =>
      g.codes.some((c) => (a.issue_codes || []).includes(c))
    ).length;
    return chip(g.id, g.label, n);
  });

  // 3. Restliche individuelle Codes (nicht in einer Gruppe gebündelt)
  const groupedCodes = new Set(_ISSUE_GROUPS.flatMap((g) => g.codes));
  const counts = {};
  _artistsOverviewCache.forEach((a) => {
    (a.issue_codes || []).forEach((c) => {
      if (!groupedCodes.has(c)) counts[c] = (counts[c] || 0) + 1;
    });
  });
  const otherCodes = Object.keys(counts)
    .sort((x, y) => counts[y] - counts[x] || _issueLabel(x).localeCompare(_issueLabel(y)));
  const otherChips = otherCodes.map((c) => chip(c, _issueLabel(c), counts[c]));

  container.innerHTML = [...fixedChips, ...groupChips, ...otherChips].join("");
}

function _renderArtistsOverviewList() {
  const el = document.getElementById("artists-overview-content");
  const query = (document.getElementById("artist-search").value || "").trim().toLowerCase();
  const sortKey = document.getElementById("artist-sort").value || "name";
  const issueFilter = _getActiveIssueFilter();

  const filtered = _artistsOverviewCache.filter((a) =>
    (!query || a.artist.toLowerCase().includes(query)) &&
    _artistMatchesIssueFilter(a, issueFilter));

  const countEl = document.getElementById("artists-overview-count");
  if (countEl) {
    countEl.textContent = filtered.length === _artistsOverviewCache.length
      ? `${filtered.length} Artists`
      : `${filtered.length} von ${_artistsOverviewCache.length} Artists`;
  }

  if (!filtered.length) {
    ccState.empty(el,
      query || issueFilter ? "Keine Artists für diese Auswahl" : "Keine Artists gefunden",
      query || issueFilter ? "Suche oder Filter anpassen." : "Der Library-Report enthält noch keine Artists.");
    return;
  }
  filtered.sort(_ARTIST_SORT_COMPARATORS[sortKey] || _ARTIST_SORT_COMPARATORS.name);

  const shown = filtered.slice(0, _artistsVisibleCount);
  const rest = filtered.length - shown.length;
  const loadMore = rest > 0
    ? `<div class="card-footer text-center">
         <p class="text-secondary small mb-2">${shown.length} von ${filtered.length} Artists</p>
         <button type="button" class="btn btn-sm" id="artists-load-more-btn">Weitere laden</button>
       </div>`
    : "";

  el.innerHTML = `
    <div class="table-responsive">
      <table class="table table-vcenter card-table table-hover mb-0">
        <thead><tr>
          <th>Artist</th>
          <th class="text-end">Tracks</th>
          <th class="text-end d-none d-sm-table-cell">Alben</th>
          <th>Health</th>
          <th class="d-none d-md-table-cell">Offene Themen</th>
          <th class="w-1"><span class="visually-hidden">Aktion</span></th>
        </tr></thead>
        <tbody>${shown.map((a) => _artistRowHtml(a)).join("")}</tbody>
      </table>
    </div>
    ${loadMore}`;

  const artistTbody = el.querySelector("table")?.querySelector("tbody");
  artistTbody?.addEventListener("click", (event) => {
    if (event.target.closest("a")) return;
    const row = event.target.closest("tr[data-href]");
    if (!row) return;
    window.location.href = row.dataset.href;
  });
  artistTbody?.addEventListener("keydown", (event) => {
    const row = event.target.closest("tr[data-href]");
    if (!row || (event.key !== "Enter" && event.key !== " ")) return;
    event.preventDefault();
    window.location.href = row.dataset.href;
  });
  document.getElementById("artists-load-more-btn")?.addEventListener("click", () => {
    _artistsVisibleCount += _ARTISTS_PAGE_SIZE;
    _renderArtistsOverviewList();
  });
}

function renderArtistsOverview(el, body) {
  _artistsOverviewCache = body.artists;
  _artistsVisibleCount = _ARTISTS_PAGE_SIZE;

  const staleEl = document.getElementById("artists-overview-stale");
  if (staleEl) {
    staleEl.hidden = !body.stale;
    staleEl.textContent = body.stale
      ? `Stand: ${body.generated_at || "unbekannt"} (nicht mehr aktuell)${body.stale_reason ? ` – ${body.stale_reason}` : ""}` : "";
  }
  const refreshBtn = document.getElementById("artists-refresh-btn");
  if (refreshBtn) refreshBtn.hidden = !body.stale;

  const badge = document.getElementById("artists-open-issues-badge");
  if (badge) {
    const withAny = _artistsOverviewCache.filter((a) => (a.issue_codes || []).length > 0).length;
    if (withAny > 0) { badge.hidden = false; badge.textContent = `${withAny} Artists mit offenen Themen`; }
    else badge.hidden = true;
  }

  _renderArtistFilterChips();
  _renderArtistsOverviewList();

  if (_pendingIssueFilter) {
    const code = _pendingIssueFilter;
    _pendingIssueFilter = null;
    _showArtistsWithIssue(code);
  }

  if (_pendingArtistFilter) {
    const name = _pendingArtistFilter;
    _pendingArtistFilter = null;
    const searchEl = document.getElementById("artist-search");
    if (searchEl) {
      searchEl.value = name;
      _resetArtistsPagingAndRender();
      document.getElementById("library-artists-card")
        ?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    }
  }
}

let _pendingIssueFilter = (() => {
  try {
    return new URLSearchParams((window.location && window.location.search) || "").get("issue");
  } catch (e) { return null; }
})();

let _pendingArtistFilter = (() => {
  try {
    return new URLSearchParams((window.location && window.location.search) || "").get("artist");
  } catch (e) { return null; }
})();

async function _libLoad(elementId, path, renderFn, retryFn) {
  const el = document.getElementById(elementId);
  if (!el) return;
  try {
    renderFn(el, await ccApi("GET", path));
  } catch (err) {
    if (err.status === 401) return;
    if (err.status === 403) { ccState.denied(el); return; }
    if (err.status === 404) { ccState.empty(el, "Nicht gefunden", err.message); return; }
    ccState.error(el, err.message || "Fehler beim Laden.", retryFn);
  }
}

function loadArtistsOverview() {
  return _libLoad("artists-overview-content", "/api/v1/library/artists-overview",
    renderArtistsOverview, loadArtistsOverview);
}

function _resetArtistsPagingAndRender() {
  _artistsVisibleCount = _ARTISTS_PAGE_SIZE;
  _renderArtistsOverviewList();
}
// Report neu schreiben (derselbe Scan wie Telegram-Doctor). Nur auf Klick, nie beim Laden.
async function refreshLibraryReport() {
  const btn = document.getElementById("artists-refresh-btn");
  if (!btn || btn.disabled) return;
  const label = btn.innerHTML;
  btn.disabled = true;
  btn.textContent = "Scan läuft … (bis zu einer Minute)";
  try {
    await ccApi("POST", "/api/v1/library/report/refresh");
    ccToast("ok", "Report aktualisiert", "Die Library-Liste ist auf dem aktuellen Stand.");
    await Promise.all([loadArtistsOverview(), loadLibraryKpis()]);
  } catch (err) {
    if (err.status === 401) return;
    ccToast("error", "Report-Scan fehlgeschlagen", err.message || "Unbekannter Fehler.");
  } finally {
    btn.disabled = false;
    btn.innerHTML = label;
  }
}
document.getElementById("artists-refresh-btn")?.addEventListener("click", refreshLibraryReport);

document.getElementById("artist-search").addEventListener("input", _resetArtistsPagingAndRender);
document.getElementById("artist-sort").addEventListener("change", _resetArtistsPagingAndRender);

document.getElementById("artist-filter-chips")?.addEventListener("click", (event) => {
  const btn = event.target.closest("[data-issue]");
  if (!btn) return;
  document.querySelectorAll("#artist-filter-chips [data-issue]").forEach((b) => {
    const isActive = b.dataset.issue === btn.dataset.issue;
    b.classList.toggle("btn-primary", isActive);
    b.classList.toggle("btn-outline-secondary", !isActive);
    b.classList.toggle("active", isActive);
  });
  _resetArtistsPagingAndRender();
});

function _showArtistsWithIssue(code) {
  const container = document.getElementById("artist-filter-chips");
  if (!container) return;
  let target = container.querySelector(`[data-issue="${CSS.escape(code)}"]`);
  if (!target) {
    target = document.createElement("button");
    target.type = "button";
    target.className = "btn btn-sm btn-outline-secondary";
    target.dataset.issue = code;
    target.textContent = _issueLabel(code);
    container.appendChild(target);
  }
  document.querySelectorAll("#artist-filter-chips [data-issue]").forEach((b) => {
    const isActive = b.dataset.issue === code;
    b.classList.toggle("btn-primary", isActive);
    b.classList.toggle("btn-outline-secondary", !isActive);
    b.classList.toggle("active", isActive);
  });
  _resetArtistsPagingAndRender();
  document.getElementById("library-artists-card")
    ?.scrollIntoView?.({ behavior: "smooth", block: "start" });
}

async function loadLibraryKpis() {
  try {
    const body = await ccApi("GET", "/api/v1/library/health/cached");
    const lib = body.library || {};
    if (typeof lib.artists === "number" && typeof lib.files === "number" && typeof lib.albums === "number") {
      document.getElementById("library-kpi-artists").textContent = lib.artists;
      document.getElementById("library-kpi-tracks").textContent = lib.files;
      document.getElementById("library-kpi-albums").textContent = lib.albums;
      document.getElementById("library-kpi-tiles").hidden = false;
    }
    const scanEl = document.getElementById("library-last-scan-inline");
    const scan = body.scan || {};
    if (scanEl) {
      scanEl.textContent = scan.completed_at ? _formatRelativeDay(scan.completed_at) : "–";
    }
    const h = body.health || {};
    const healthEl = document.getElementById("library-kpi-health");
    if (healthEl) healthEl.textContent = (typeof h.score === "number") ? h.score : "–";
    loadLibraryHealthTrend();
  } catch (err) {
    if (err.status === 401) { showOnly("login-view"); return; }
    if (err.status === 404) {
      document.getElementById("library-kpi-tiles").hidden = true;
    }
  }
}

async function loadLibraryHealthTrend() {
  try {
    const body = await ccApi("GET", "/api/v1/library/health/score-history?limit=20");
    const entries = body.entries || [];
    _renderLibraryHealthTrend(entries);
    const sparkEl = document.getElementById("library-health-sparkline");
    if (sparkEl && entries.length && typeof _sparklineSvg === "function") {
      sparkEl.innerHTML = _sparklineSvg(entries);
    }
  } catch (err) {}
}

function _renderLibraryHealthTrend(entries) {
  const trendEl = document.getElementById("library-kpi-health-trend");
  if (!trendEl) return;
  const scored = entries.filter((e) => typeof e.score === "number");
  if (scored.length < 2) { trendEl.textContent = ""; return; }
  const delta = Math.round((scored[scored.length - 1].score - scored[0].score) * 10) / 10;
  if (delta > 0) trendEl.innerHTML = `<span class="text-success">${ccIcon("arrow-up")} +${delta}</span>`;
  else if (delta < 0) trendEl.innerHTML = `<span class="text-danger">${ccIcon("arrow-down")} ${delta}</span>`;
  else trendEl.innerHTML = `<span class="text-secondary">±0</span>`;
}

function _formatRelativeDay(iso) {
  try {
    const d = new Date(iso);
    if (isNaN(d.getTime())) return iso;
    const pad = (n) => String(n).padStart(2, "0");
    const time = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
    const today = new Date();
    if (d.toDateString() === today.toDateString()) return `Heute, ${time}`;
    const y = new Date(today);
    y.setDate(today.getDate() - 1);
    if (d.toDateString() === y.toDateString()) return `Gestern, ${time}`;
    return `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()} ${time}`;
  } catch (e) { return iso; }
}

// ── Live-Scan ────────────────────────────────────────────────────────────
const _METADATA_PAGE_SIZE = 50;

function _metadataTruncHint(shown, total) {
  return total > shown
    ? `<div class="alert alert-info">${ccIcon("info", "me-1")}Zeige ${shown} von ${total} — weitere nicht geladen.</div>`
    : "";
}

function _metadataTable(head, rows) {
  return '<div class="table-responsive"><table class="table table-vcenter table-sm mb-0">'
    + `<thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div>`;
}

function _artistEditLink(dir) {
  return dir
    ? `<a href="${CC_BASE}/library/${encodeURIComponent(dir)}" class="btn btn-sm btn-ghost-teal" aria-label="${_escapeHtml(dir)} bearbeiten">${ccIcon("edit")}</a>`
    : "";
}

function renderTracks(el, body) {
  if (!body.tracks.length) { ccState.empty(el, "Keine Tracks", "Kein Track entspricht dem Filter."); return; }
  el.innerHTML = _metadataTruncHint(body.tracks.length, body.total) + _metadataTable(
    '<th>Artist</th><th>Titel</th><th class="d-none d-md-table-cell">Album</th><th class="w-1"></th>',
    body.tracks.map((t) => `
      <tr title="${_escapeHtml(t.relative_path)}">
        <td class="text-truncate cc-col-name">${_escapeHtml(t.artist || "?")}</td>
        <td class="text-truncate cc-col-name">${_escapeHtml(t.title || t.filename)}</td>
        <td class="text-secondary text-truncate cc-col-name d-none d-md-table-cell">${_escapeHtml(t.album || "")}</td>
        <td>${_artistEditLink(t.artist_directory)}</td>
      </tr>`).join(""));
}

function renderMetadataArtists(el, body) {
  if (!body.artists.length) { ccState.empty(el, "Keine Artists"); return; }
  el.innerHTML = _metadataTruncHint(body.artists.length, body.total) + _metadataTable(
    '<th>Artist</th><th class="text-end">Dateien</th><th class="text-end">Alben</th><th class="text-end">Score</th><th class="w-1"></th>',
    body.artists.map((a) => `
      <tr>
        <td class="text-truncate cc-col-name">${_escapeHtml(a.artist)}</td>
        <td class="text-end">${a.file_count}</td>
        <td class="text-end">${a.album_count}</td>
        <td class="text-end">${a.health_score}</td>
        <td>${_artistEditLink(a.artist)}</td>
      </tr>`).join(""));
}

function renderMetadataAlbums(el, body) {
  if (!body.albums.length) { ccState.empty(el, "Keine Alben"); return; }
  el.innerHTML = _metadataTruncHint(body.albums.length, body.total) + _metadataTable(
    '<th>Album</th><th class="d-none d-sm-table-cell">Artist</th><th class="text-end">Dateien</th><th class="text-end">Score</th>',
    body.albums.map((a) => `
      <tr>
        <td class="text-truncate cc-col-name">${_escapeHtml(a.album)}</td>
        <td class="text-secondary text-truncate cc-col-name d-none d-sm-table-cell">${_escapeHtml(a.artist)}</td>
        <td class="text-end">${a.file_count}</td>
        <td class="text-end">${a.health_score}</td>
      </tr>`).join(""));
}

const _METADATA_RENDERERS = {
  tracks: renderTracks, artists: renderMetadataArtists, albums: renderMetadataAlbums,
};

function _setMetadataActive(btnId) {
  ["metadata-tracks-btn", "metadata-artists-btn", "metadata-albums-btn", "metadata-mapping-btn"].forEach((id) => {
    document.getElementById(id)?.classList?.toggle("active", id === btnId);
  });
}

function loadMetadataList(mode) {
  const el = document.getElementById("metadata-content");
  if (!el) {
    console.warn("[library] metadata-content fehlt im DOM.");
    return;
  }
  _setMetadataActive(`metadata-${mode}-btn`);
  ccState.loading(el);
  el.insertAdjacentHTML?.(
    "afterbegin",
    `<div class="text-secondary small mb-2">${ccIcon("scan", "me-1")}Scan läuft, kann eine Weile dauern…</div>`
  );

  let url = `/api/v1/library/${mode}?limit=${_METADATA_PAGE_SIZE}&offset=0`;
  if (mode === "tracks") {
    const missing = document.getElementById("metadata-missing-filter").value;
    if (missing) url += `&issue_code=${encodeURIComponent(missing)}`;
  }

  console.log(`[library] GET ${url}`);
  const t0 = performance.now();

  return ccApi("GET", url)
    .then((body) => {
      const ms = Math.round(performance.now() - t0);
      console.log(`[library] ${mode} OK (${ms} ms)`, body);
      const renderer = _METADATA_RENDERERS[mode];
      if (!renderer) {
        throw new Error(`Kein Renderer für Modus "${mode}" registriert.`);
      }
      renderer(el, body);
    })
    .catch((err) => {
      const ms = Math.round(performance.now() - t0);
      console.error(`[library] ${mode} FEHLER nach ${ms} ms`, err);
      if (err && err.status === 401) {
        showOnly("login-view");
        return;
      }
      const msg = err && err.message ? err.message : "Unbekannter Fehler beim Scan.";
      ccState.error(el, `Scan (${mode}) fehlgeschlagen: ${msg}`, () => loadMetadataList(mode));
    });
}

document.getElementById("metadata-tracks-btn").addEventListener("click", () => loadMetadataList("tracks"));
document.getElementById("metadata-artists-btn").addEventListener("click", () => loadMetadataList("artists"));
document.getElementById("metadata-albums-btn").addEventListener("click", () => loadMetadataList("albums"));

function renderMappingSummary(el, body) {
  const item = (label, value) => '<div class="datagrid-item">'
    + `<div class="datagrid-title">${label}</div><div class="datagrid-content h3 mb-0">${_escapeHtml(value)}</div></div>`;
  el.innerHTML = '<div class="datagrid">'
    + item("Artists", body.artists)
    + item("Channels", body.channels)
    + item("Hierarchy", body.hierarchy)
    + item("Rules", body.rules)
    + item("Aliases", body.aliases)
    + item("Overrides", body.overrides)
    + item("Primäre Genres", body.unique_primary_genres)
    + "</div>";
}
function loadMappingSummary() {
  _setMetadataActive("metadata-mapping-btn");
  ccState.loading(document.getElementById("metadata-content"));
  return _libLoad("metadata-content", "/api/v1/library/mapping-summary", renderMappingSummary, loadMappingSummary);
}
document.getElementById("metadata-mapping-btn").addEventListener("click", loadMappingSummary);

function initPage() {
  checkAuth().then((who) => {
    if (!who) return;
    loadArtistsOverview();
    loadLibraryKpis();
  });
}
initPage();
