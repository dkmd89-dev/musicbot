window.clear = window.clearTimeout; // Fix fuer 'clear is not defined'
// control_center/static/pages/library_artist_overview.js
// Artist-Detail: Kopf, Reiter und Übersicht nach dem Nutzer-Mockup vom
// 2026-09-30 (docs/CONTROL_CENTER_UI_STANDARD.md). Reine Darstellung der
// bereits geladenen artists-overview/{artist}-Antwort; der Metadaten-Editor
// (Offcanvas #md-editor) und der Track-Drawer bleiben in library_artist.js
// und werden nur über openMetadataEditor()/_quickEditAlbumField() geöffnet.
//
// Einzige zusätzliche Datenquelle: die Navidrome-Suche für Artist-Bild,
// Album-Cover und den Sprung in die Navidrome-Seite. Sie ist rein optional —
// schlägt sie fehl (Navidrome aus, kein Konto), bleiben Icons stehen.

const _AV_TRACK_PAGE_SIZE = { overview: 5, tracks: 25 };
const _AV_OVERVIEW_ALBUMS = 5;
const _AV_TABS = ["overview", "albums", "tracks", "lyrics", "genre", "dupes"];

let _avBody = null;
let _avActiveTab = "overview";
// Suche, Album-Filter und Seite je Tabelle (Übersicht und Reiter "Tracks").
const _avTrackView = {
  overview: { q: "", album: "", page: 1 },
  tracks: { q: "", album: "", page: 1 },
};

function _avHealthColor(score) {
  return score >= 90 ? "green" : score >= 70 ? "yellow" : "red";
}

function _avHealthLabel(score) {
  return score >= 90 ? "Sehr gut" : score >= 70 ? "Gut" : "Schwach";
}

// Genre-Tags sind komma-/semikolongetrennte Listen ("Deutschrap, Hip Hop").
function _avSplitGenres(raw) {
  return String(raw || "").split(/[;,]/).map((s) => s.trim()).filter(Boolean);
}

function _avGenres(body) {
  const counts = new Map();
  (body.tracks || []).forEach((t) => {
    _avSplitGenres(t.genre).forEach((g) => counts.set(g, (counts.get(g) || 0) + 1));
  });
  return Array.from(counts, ([name, count]) => ({ name, count }))
    .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name, "de"));
}

// Offene Themen des Artists: der aggregierte Report-Wert, sonst die Vereinigung
// der Track-Codes.
function _avTopicCodes(body) {
  if ((body.issue_codes || []).length) return body.issue_codes;
  const seen = new Set();
  (body.tracks || []).forEach((t) => (t.issue_codes || []).forEach((c) => seen.add(c)));
  return Array.from(seen);
}

function _avTopicLabel(code) { return _ISSUE_LABELS[code] || code; }

const _AV_TOPIC_BADGE_COLOR = { META_GENRE_MISSING: "red", ARTWORK_MISSING: "yellow", LYRICS_MISSING: "yellow", META_MB_RECORDING_MISSING: "yellow", META_MB_RELEASE_MISSING: "yellow", META_ISRC_MISSING: "yellow", META_YEAR_MISSING: "yellow", META_TRACK_NUMBER_MISSING: "yellow" };
function _avTopicBadgeColor(code) { return _AV_TOPIC_BADGE_COLOR[code] || "yellow"; }

// Verzeichnisbasierte Gruppierung wie bisher (album_directory), ergänzt um
// Anzeigename aus dem ©alb-Tag, Jahr und Vollständigkeit aus dem Album-Report.
function _avAlbumCards(body) {
  const albumsByDir = new Map((body.albums || []).map((a) => [a.album, a]));
  const entries = (body.albums || []).map((a) => a.album)
    .sort((a, b) => a.localeCompare(b, "de")).map((key) => ({ key, isSingles: false }));
  if ((body.tracks || []).some((t) => !t.album_directory)) entries.push({ key: "__singles__", isSingles: true });
  return entries.map((e) => {
    const tracks = _avTracksForAlbum(body, e.key);
    const tagName = _mostCommon(tracks.map((t) => t.album));
    const meta = albumsByDir.get(e.key);
    return {
      key: e.key,
      isSingles: e.isSingles,
      name: e.isSingles ? "Ohne Album" : (tagName || e.key),
      year: _mostCommon(tracks.map((t) => String(t.year || "").slice(0, 4))),
      trackCount: tracks.length,
      issueCodes: meta ? (meta.issue_codes || []) : [],
    };
  });
}

function _avTracksForAlbum(body, key) {
  return (body.tracks || []).filter((t) =>
    key === "__singles__" ? !t.album_directory : t.album_directory === key);
}

function _avSortedTracks(body) {
  const num = (t) => (typeof t.track_number === "number" ? t.track_number : 9999);
  // Alben alphabetisch, die Ohne-Album-Gruppe (Singles) am Ende.
  return (body.tracks || []).slice().sort((a, b) =>
    (a.album_directory ? 0 : 1) - (b.album_directory ? 0 : 1)
    || (a.album_directory || "").localeCompare(b.album_directory || "", "de")
    || num(a) - num(b)
    || (a.title || a.filename).localeCompare(b.title || b.filename, "de"));
}

// Health-Ring als SVG: pathLength 100, damit dasharray direkt Prozent ist.
function _avRingHtml(score) {
  const pct = Math.max(0, Math.min(100, Number(score) || 0));
  const color = _avHealthColor(score);
  return `
    <div class="position-relative d-inline-flex align-items-center justify-content-center">
      <svg class="cc-ring text-${color}" viewBox="0 0 36 36" role="img" aria-label="Health ${pct} von 100">
        <circle cx="18" cy="18" r="15.9155" fill="none" stroke="currentColor" stroke-opacity="0.18" stroke-width="3"/>
        <circle cx="18" cy="18" r="15.9155" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"
                pathLength="100" stroke-dasharray="${pct} ${100 - pct}" transform="rotate(-90 18 18)"/>
      </svg>
      <span class="position-absolute h2 mb-0">${_escapeHtml(String(score))}</span>
    </div>`;
}

function _avTopicBadges(codes, limit) {
  const shown = codes.slice(0, limit);
  const rest = codes.length - shown.length;
  return shown.map((c) => `<span class="badge bg-${_avTopicBadgeColor(c)}-lt">${_escapeHtml(_avTopicLabel(c))}</span>`).join("")
    + (rest > 0 ? `<span class="badge bg-secondary-lt">+${rest}</span>` : "");
}

function _avRenderHero(body) {
  const codes = _avTopicCodes(body);
  const topicText = codes.length === 1 ? "1 offenes Thema" : `${codes.length} offene Themen`;
  const staleNote = body.stale
    ? ` · <span class="text-warning">Stand: ${_escapeHtml(_avFormatRelativeDay(body.generated_at))} (nicht mehr aktuell)</span>`
    : "";
  document.getElementById("artist-title").textContent = body.artist;
  document.getElementById("breadcrumb-artist").textContent = body.artist;
  document.title = `${body.artist} – Library – MusicBot Control Center`;
  document.getElementById("artist-subtitle").innerHTML =
    `${body.file_count} Tracks · ${body.album_count} Alben · ${codes.length ? topicText : "keine offenen Themen"}${staleNote}`;
  document.getElementById("artist-hero-topics").innerHTML = _avTopicBadges(codes, 3);

  const color = _avHealthColor(body.health_score);
  document.getElementById("artist-health-card").innerHTML = `
    <div class="subheader mb-2">Health</div>
    ${_avRingHtml(body.health_score)}
    <div class="mt-2"><span class="badge bg-${color}-lt">${_avHealthLabel(body.health_score)}</span></div>`;
  document.getElementById("artist-topics-card").innerHTML = `
    <div class="text-secondary small mb-2">${codes.length ? topicText : "Offene Themen"}</div>
    ${codes.length
      ? `<div class="d-flex flex-wrap gap-1">${_avTopicBadges(codes, 6)}</div>`
      : `<div>${ccStatusBadge("ok", "Alles in Ordnung")}</div>`}`;
  document.getElementById("artist-hero").hidden = false;
  document.getElementById("artist-tabs").hidden = false;
}

// Cover-Kachel: Icon liegt darunter, das Bild wird per DOM nachgeladen
// (siehe _avAttachCover) und verschwindet bei Ladefehler wieder.
function _avCoverBox(attr, value, fallbackIcon) {
  return `<div class="nav-cover-wrap" ${attr}="${_escapeHtml(value)}">
    <div class="nav-cover-fallback">${ccIcon(fallbackIcon, "icon-lg")}</div></div>`;
}

function _avAttachCover(box, coverId) {
  if (!box || !coverId || box.querySelector(".nav-cover-img")) return;
  const img = document.createElement("img");
  img.className = "nav-cover-img";
  img.alt = "";
  img.loading = "lazy";
  img.addEventListener("error", () => img.remove());
  img.src = apiUrl(`/api/v1/navidrome/cover/${encodeURIComponent(coverId)}?size=300`);
  box.appendChild(img);
}

function _avInfoRow(label, valueHtml) {
  return `<div class="row g-2 mb-2"><div class="col-4 col-sm-3 text-secondary">${label}</div><div class="col min-w-0 text-break">${valueHtml}</div></div>`;
}

function _avInfoCardHtml(body) {
  const genres = _avGenres(body);
  const folder = _mostCommon((body.tracks || []).map((t) => t.artist_directory));
  const genreText = genres.length ? _escapeHtml(genres.map((g) => g.name).join(", ")) : "–";
  const genreEdit = _trackDrawerIsAdmin
    ? `<button type="button" class="btn btn-sm btn-icon btn-ghost-teal ms-1" data-av-open-editor="genre" title="Genre bearbeiten" aria-label="Genre bearbeiten">${ccIcon("edit")}</button>`
    : "";
  return `
    <div class="card">
      <div class="card-header"><h3 class="card-title">${ccIcon("microphone", "me-2 text-teal")}Artist-Informationen</h3></div>
      <div class="card-body">
        <div class="d-flex gap-3 flex-column flex-sm-row">
          <div class="cc-artist-cover-lg nav-cover flex-shrink-0 align-self-start ${_trackDrawerIsAdmin ? 'cc-clickable-cover' : ''}" id="artist-info-cover" ${_trackDrawerIsAdmin ? 'data-av-open-editor="cover" title="Cover bearbeiten"' : ''}>${_avCoverBox("data-av-artist-cover", "1", "microphone")}</div>
          <div class="flex-fill min-w-0">
            ${_avInfoRow("Name", _escapeHtml(body.artist))}
            ${_avInfoRow("Ordner", folder ? _escapeHtml(folder) : "–")}
            ${_avInfoRow("Tracks", String(body.file_count))}
            ${_avInfoRow("Alben", String(body.album_count))}
            ${_avInfoRow("Genre (aktuell)", genreText + genreEdit)}
          </div>
        </div>
        <div class="alert alert-info mt-3 mb-0" role="note">
          ${ccIcon("info", "me-2")}Die Metadaten werden aus den Tags der Mediendateien und den Mapping-Dateien (Genre, Artist, …) gelesen und können hier bearbeitet werden.
        </div>
      </div>
    </div>`;
}

function _avQuickActionsHtml() {
  const admin = _trackDrawerIsAdmin;
  const adminBtns = admin ? `
      <button type="button" id="artist-edit-open-btn" class="btn btn-primary" data-av-open-editor="artist">${ccIcon("edit", "me-2")}Metadaten bearbeiten</button>
      <button type="button" class="btn" data-av-open-editor="cover">${ccIcon("photo", "me-2")}Cover bearbeiten</button>
      <button type="button" class="btn" data-av-open-editor="genre">${ccIcon("tag", "me-2")}Genre bearbeiten</button>
      <button type="button" class="btn" data-av-open-editor="dupes">${ccIcon("copy", "me-2")}Duplikate prüfen</button>` : `
      <div class="text-secondary small">Bearbeiten benötigt Admin-Berechtigung.</div>`;
  return `
    <div class="card">
      <div class="card-header"><h3 class="card-title">Schnellaktionen</h3></div>
      <div class="card-body d-grid gap-2 align-content-start">
        ${adminBtns}
        <a href="#" id="artist-navidrome-link" class="btn" hidden>${ccIcon("headphones", "me-2")}Artist in Navidrome öffnen</a>
      </div>
    </div>`;
}

function _avAlbumCardHtml(a) {
  const status = a.isSingles
    ? ccStatusBadge("neutral", "Singles")
    : a.issueCodes.length
      ? `<span class="badge bg-yellow-lt" title="${_escapeHtml(a.issueCodes.map(_avTopicLabel).join(", "))}">${ccIcon("alert", "icon-sm me-1")}${a.issueCodes.length} ${a.issueCodes.length === 1 ? "Thema" : "Themen"}</span>`
      : ccStatusBadge("ok", "vollständig");
  const edit = (_trackDrawerIsAdmin && !a.isSingles)
    ? `<button type="button" class="btn btn-sm btn-icon btn-ghost-teal" data-av-edit-album="${_escapeHtml(a.key)}" title="Album bearbeiten" aria-label="Album bearbeiten: ${_escapeHtml(a.name)}">${ccIcon("edit")}</button>`
    : "";
  return `
    <div class="col">
      <div class="card card-sm cc-album-tile-card"><div class="card-body d-flex flex-column gap-1">
        <button type="button" class="cc-album-tile nav-tile" data-av-album-filter="${_escapeHtml(a.key)}" title="Tracks von ${_escapeHtml(a.name)} anzeigen">
          <div class="nav-cover">${_avCoverBox("data-av-album-cover", a.name.toLowerCase(), a.isSingles ? "music" : "disc")}</div>
          <div class="nav-tile-title">${_escapeHtml(a.name)}</div>
        </button>
        <div class="text-secondary small">${a.year ? _escapeHtml(a.year) : "&nbsp;"}</div>
        <div class="text-secondary small">${a.trackCount} ${a.trackCount === 1 ? "Track" : "Tracks"}</div>
        <div class="d-flex align-items-center justify-content-between gap-1 mt-auto pt-1">${status}${edit}</div>
      </div></div>
    </div>`;
}

function _avAlbumsCardHtml(cards, limit) {
  const shown = limit ? cards.slice(0, limit) : cards;
  const more = limit && cards.length > limit
    ? `<a href="#" class="card-actions small text-nowrap" data-av-tab="albums">Alle anzeigen (${cards.length})</a>` : "";
  return `
    <div class="card">
      <div class="card-header">
        <h3 class="card-title">${ccIcon("disc", "me-2 text-teal")}Alben <span class="text-secondary">(${cards.length})</span></h3>
        ${more ? `<div class="card-actions">${more}</div>` : ""}
      </div>
      <div class="card-body">
        ${shown.length
          ? `<div class="cc-albums-grid">${shown.map(_avAlbumCardHtml).join("")}</div>`
          : '<div class="text-secondary">Keine Alben vorhanden.</div>'}
      </div>
    </div>`;
}

function _avTracksCardHtml(pane, cards) {
  const options = cards.map((a) => `<option value="${_escapeHtml(a.key)}">${_escapeHtml(a.name)}</option>`).join("");
  return `
    <div class="card">
      <div class="card-header flex-wrap gap-2">
        <h3 class="card-title">${ccIcon("music", "me-2 text-teal")}Tracks <span class="text-secondary">(${_avBody.tracks.length})</span></h3>
        <div class="card-actions d-flex flex-nowrap gap-2">
          <div class="input-icon cc-track-search">
            <span class="input-icon-addon">${ccIcon("search")}</span>
            <input type="text" class="form-control form-control-sm" placeholder="Track suchen …" autocomplete="off"
                   aria-label="Track suchen" data-av-search="${pane}">
          </div>
          <select class="form-select form-select-sm cc-track-album" aria-label="Nach Album filtern" data-av-album-select="${pane}">
            <option value="">Alle Alben</option>${options}
          </select>
        </div>
      </div>
      <div id="av-table-${pane}"></div>
    </div>`;
}

function _avTrackHealthHtml(t) {
  if (typeof t.health_score !== "number") return '<span class="text-secondary">–</span>';
  const score = Math.round(t.health_score);
  const color = _avHealthColor(score);
  return `<div class="d-flex align-items-center gap-2"><div class="progress progress-sm cc-track-health"><div class="progress-bar bg-${color}" style="width: ${score}%" role="progressbar" aria-valuenow="${score}" aria-valuemin="0" aria-valuemax="100"></div></div><span>${score}</span></div>`;
}

function _avTrackRowHtml(t) {
  const codes = t.issue_codes || [];
  const label = t.title || t.filename;
  const issues = codes.length
    ? `<span class="badge bg-yellow-lt ms-2" title="${_escapeHtml(codes.map(_avTopicLabel).join(", "))}">${ccIcon("alert", "icon-sm me-1")}${codes.length}</span>`
    : "";
  const edit = _trackDrawerIsAdmin
    ? `<div class="dropdown">
        <button type="button" class="btn btn-sm btn-icon btn-ghost-secondary" data-bs-toggle="dropdown" aria-label="Weitere Aktionen: ${_escapeHtml(label)}">${ccIcon("dots-vertical")}</button>
        <div class="dropdown-menu dropdown-menu-end">
          <button type="button" class="dropdown-item" data-quick-edit-title="${_escapeHtml(t.relative_path)}">${ccIcon("edit", "me-2")}Titel bearbeiten</button>
        </div>
      </div>`
    : "";
  return `
    <tr>
      <td class="text-secondary">${t.track_number ? _escapeHtml(String(t.track_number).padStart(2, "0")) : "–"}</td>
      <td class="cc-col-name"><a href="#" class="text-reset text-truncate d-inline-block mw-100 align-middle" data-track-path="${_escapeHtml(t.relative_path)}" title="${_escapeHtml(t.relative_path)}">${_escapeHtml(label)}</a>${issues}</td>
      <td class="text-secondary d-none d-md-table-cell text-truncate cc-col-name">${_escapeHtml(t.album || "–")}</td>
      <td class="text-secondary d-none d-lg-table-cell">${_escapeHtml(_avSplitGenres(t.genre).join(", ") || "–")}</td>
      <td>${_avTrackHealthHtml(t)}</td>
      <td class="text-end"><div class="btn-list flex-nowrap justify-content-end">
        <button type="button" class="btn btn-sm btn-icon btn-ghost-secondary" data-track-path="${_escapeHtml(t.relative_path)}" title="Details" aria-label="Details: ${_escapeHtml(label)}">${ccIcon("eye")}</button>${edit}
      </div></td>
    </tr>`;
}

function _avFilteredTracks(pane) {
  const v = _avTrackView[pane];
  const q = v.q.trim().toLowerCase();
  return _avSortedTracks(_avBody).filter((t) => {
    if (v.album && (v.album === "__singles__" ? t.album_directory : t.album_directory !== v.album)) return false;
    if (!q) return true;
    return [t.title, t.filename, t.album, t.genre].some((s) => String(s || "").toLowerCase().includes(q));
  });
}

function _avPagerHtml(pane, page, pages) {
  if (pages <= 1) return "";
  const nums = [];
  for (let p = 1; p <= pages; p += 1) {
    if (p === 1 || p === pages || Math.abs(p - page) <= 1) nums.push(p);
    else if (nums[nums.length - 1] !== "…") nums.push("…");
  }
  const item = (label, target, extra) => `<li class="page-item${extra || ""}"><a class="page-link" href="#" data-av-page="${target}" data-av-pane="${pane}">${label}</a></li>`;
  return `<ul class="pagination pagination-sm m-0 ms-auto">
    ${item(ccIcon("arrow-left"), Math.max(1, page - 1), page === 1 ? " disabled" : "")}
    ${nums.map((n) => (n === "…" ? '<li class="page-item disabled"><span class="page-link">…</span></li>' : item(n, n, n === page ? " active" : ""))).join("")}
    ${item(ccIcon("chevron-right"), Math.min(pages, page + 1), page === pages ? " disabled" : "")}
  </ul>`;
}

function _avRenderTable(pane) {
  const el = document.getElementById(`av-table-${pane}`);
  if (!el) return;
  const size = _AV_TRACK_PAGE_SIZE[pane];
  const rows = _avFilteredTracks(pane);
  const pages = Math.max(1, Math.ceil(rows.length / size));
  const v = _avTrackView[pane];
  v.page = Math.min(v.page, pages);
  if (!rows.length) {
    el.innerHTML = '<div class="card-body text-secondary">Keine passenden Tracks.</div>';
    return;
  }
  el.innerHTML = `
    <div class="table-responsive">
      <table class="table card-table table-vcenter">
        <thead><tr><th class="w-1">#</th><th>Titel</th><th class="d-none d-md-table-cell">Album</th><th class="d-none d-lg-table-cell">Genre</th><th>Health</th><th class="text-end">Aktionen</th></tr></thead>
        <tbody>${rows.slice((v.page - 1) * size, v.page * size).map(_avTrackRowHtml).join("")}</tbody>
      </table>
    </div>
    <div class="card-footer d-flex align-items-center">
      <span class="text-secondary small">${rows.length} ${rows.length === 1 ? "Track" : "Tracks"}${rows.length === _avBody.tracks.length ? " insgesamt" : ` von ${_avBody.tracks.length}`}</span>
      ${_avPagerHtml(pane, v.page, pages)}
    </div>`;
}

function _avGenrePaneHtml(body) {
  const genres = _avGenres(body);
  const total = (body.tracks || []).length || 1;
  const edit = _trackDrawerIsAdmin
    ? `<div class="card-actions"><button type="button" class="btn btn-sm" data-av-open-editor="genre">${ccIcon("edit", "me-1")}Genre bearbeiten</button></div>` : "";
  const body_ = genres.length ? `
      <div class="table-responsive"><table class="table card-table table-vcenter">
        <thead><tr><th>Genre</th><th class="w-1 text-end">Tracks</th><th class="d-none d-sm-table-cell w-25">Anteil</th></tr></thead>
        <tbody>${genres.map((g) => {
          const pct = Math.round((g.count / total) * 100);
          return `<tr><td><span class="badge bg-teal-lt">${_escapeHtml(g.name)}</span></td>
            <td class="text-end text-secondary">${g.count}</td>
            <td class="d-none d-sm-table-cell"><div class="progress progress-sm"><div class="progress-bar bg-teal" style="width: ${pct}%" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"></div></div></td></tr>`;
        }).join("")}</tbody>
      </table></div>`
    : '<div class="card-body"><div class="empty"><p class="empty-title">Noch keine Genres</p><p class="empty-subtitle text-secondary">Für diesen Artist ist in den Tags kein Genre gesetzt.</p></div></div>';
  return `
    <div class="card">
      <div class="card-header"><h3 class="card-title">${ccIcon("tag", "me-2 text-teal")}Genre-Verteilung</h3>${edit}</div>
      ${body_}
    </div>`;
}

function _avDupesPaneHtml() {
  const action = _trackDrawerIsAdmin
    ? `<div class="empty-action"><button type="button" class="btn btn-primary" data-av-open-editor="dupes">${ccIcon("copy", "me-2")}Duplikate prüfen</button></div>` : "";
  return `
    <div class="card"><div class="card-body"><div class="empty">
      <div class="empty-icon">${ccIcon("copy", "icon-lg")}</div>
      <p class="empty-title">Duplikate dieses Artists</p>
      <p class="empty-subtitle text-secondary">Die Prüfung sucht höher-bitratige Versionen und schlägt vor, welche bleibt. Sie ist rein lesend — gelöscht wird nichts.</p>
      ${action}
    </div></div></div>`;
}

function _avShowTab(tab) {
  if (!_AV_TABS.includes(tab)) return;
  _avActiveTab = tab;
  document.querySelectorAll("#artist-tabs [data-av-tab]").forEach((a) => {
    const active = a.dataset.avTab === tab;
    a.classList.toggle("active", active);
    a.setAttribute("aria-selected", active ? "true" : "false");
  });
  document.querySelectorAll("#artist-content [data-av-pane]").forEach((p) => { p.hidden = p.dataset.avPane !== tab; });
}

// Navidrome-Anreicherung (optional): Artist-Bild, Album-Cover, Sprunglink.
async function _avLoadNavidrome(body) {
  let res;
  try {
    res = await ccApi("GET", `/api/v1/navidrome/search?q=${encodeURIComponent(body.artist)}`);
  } catch (err) {
    return;
  }
  const want = body.artist.trim().toLowerCase();
  const artist = (res.artists || []).find((a) => String(a.name || "").trim().toLowerCase() === want);
  if (!artist) return;
  document.querySelectorAll("[data-av-artist-cover]").forEach((box) => _avAttachCover(box, artist.id));
  _avAttachCover(document.querySelector("#artist-hero-cover .nav-cover-wrap"), artist.id);
  const link = document.getElementById("artist-navidrome-link");
  if (link) {
    link.href = `${CC_BASE}/navidrome#/artist/${encodeURIComponent(artist.id)}`;
    link.hidden = false;
  }
  const covers = new Map();
  (res.albums || []).forEach((al) => {
    if (al.cover_art && String(al.artist || "").trim().toLowerCase() === want) {
      covers.set(String(al.name || "").trim().toLowerCase(), al.cover_art);
    }
  });
  document.querySelectorAll("[data-av-album-cover]").forEach((box) => {
    _avAttachCover(box, covers.get(box.dataset.avAlbumCover));
  });
}

// Aktuell/Neu-Kästchen der Artist-Vorschau im Editor.
function _avSyncArtistPreviewBoxes() {
  const input = document.getElementById("artist-edit-new-artist");
  document.getElementById("artist-preview-current").textContent = currentArtistFromPath();
  document.getElementById("artist-preview-new").textContent = (input && input.value.trim()) || "–";
}

// Kopfdaten des Editors (Artist-Karte, Genre-Zuordnung).
function _avFillEditorHeader(body) {
  document.getElementById("md-editor-name").textContent = body.artist;
  document.getElementById("md-editor-sub").textContent = `${body.file_count} Tracks · ${body.album_count} Alben`;
  document.getElementById("md-editor-genre-chips").innerHTML = _avGenres(body)
    .map((g) => `<span class="badge bg-teal-lt">${_escapeHtml(g.name)}</span>`).join("")
    || '<span class="text-secondary">Kein Genre gesetzt</span>';
}

function renderArtistOverview(el, body) {
  _avBody = body;
  Object.values(_avTrackView).forEach((v) => { v.q = ""; v.album = ""; v.page = 1; });
  const cards = _avAlbumCards(body);
  _avRenderHero(body);
  _avFillEditorHeader(body);
  el.innerHTML = `
    <section data-av-pane="overview">
      <div class="row row-cards mb-3">
        <div class="col-lg-8">${_avInfoCardHtml(body)}</div>
        <div class="col-lg-4">${_avQuickActionsHtml()}</div>
      </div>
      <div class="mb-3">${_avAlbumsCardHtml(cards, _AV_OVERVIEW_ALBUMS)}</div>
      ${_avTracksCardHtml("overview", cards)}
    </section>
    <section data-av-pane="albums" hidden>${_avAlbumsCardHtml(cards, 0)}</section>
    <section data-av-pane="tracks" hidden>${_avTracksCardHtml("tracks", cards)}</section>
    <section data-av-pane="genre" hidden>${_avGenrePaneHtml(body)}</section>
    <section data-av-pane="dupes" hidden>${_avDupesPaneHtml()}</section>`;
  _avRenderTable("overview");
  _avRenderTable("tracks");
  if (typeof document.dispatchEvent === "function") {
    document.dispatchEvent(new CustomEvent("artist-overview-loaded", { detail: body }));
  }
  const urlParams = new URLSearchParams(window.location.search);
  const tabParam = urlParams.get('tab');
  if (tabParam && _AV_TABS.includes(tabParam)) {
    _avShowTab(tabParam);
  } else {
    _avShowTab(_avActiveTab);
  }
  _avLoadNavidrome(body);
}

// ── Ereignisse ─────────────────────────────────────────────────────────────
document.getElementById("artist-tabs").addEventListener("click", (event) => {
  const link = event.target.closest("[data-av-tab]");
  if (!link) return;
  event.preventDefault();
  _avShowTab(link.dataset.avTab);
});

document.getElementById("artist-content").addEventListener("click", (event) => {
  const tab = event.target.closest("[data-av-tab]");
  if (tab) { event.preventDefault(); _avShowTab(tab.dataset.avTab); return; }

  const opener = event.target.closest("[data-av-open-editor]");
  if (opener) { openMetadataEditor(opener.dataset.avOpenEditor); return; }

  const editAlbum = event.target.closest("[data-av-edit-album]");
  if (editAlbum) {
    openMetadataEditor("album");
    _quickEditAlbumField(editAlbum.dataset.avEditAlbum, "album-edit-album-select", "album-edit-new-album");
    return;
  }

  const filter = event.target.closest("[data-av-album-filter]");
  if (filter) {
    _avTrackView.tracks.album = filter.dataset.avAlbumFilter;
    _avTrackView.tracks.page = 1;
    const select = document.querySelector('[data-av-album-select="tracks"]');
    if (select) select.value = _avTrackView.tracks.album;
    _avRenderTable("tracks");
    _avShowTab("tracks");
    return;
  }

  const page = event.target.closest("[data-av-page]");
  if (page) {
    event.preventDefault();
    _avTrackView[page.dataset.avPane].page = Number(page.dataset.avPage) || 1;
    _avRenderTable(page.dataset.avPane);
  }
});

document.getElementById("artist-content").addEventListener("input", (event) => {
  const pane = event.target.dataset && event.target.dataset.avSearch;
  if (!pane) return;
  _avTrackView[pane].q = event.target.value;
  _avTrackView[pane].page = 1;
  _avRenderTable(pane);
});

document.getElementById("artist-content").addEventListener("change", (event) => {
  const pane = event.target.dataset && event.target.dataset.avAlbumSelect;
  if (!pane) return;
  _avTrackView[pane].album = event.target.value;
  _avTrackView[pane].page = 1;
  _avRenderTable(pane);
});

// Sprung aus dem Artist-Reiter des Editors in den Genre-Reiter.
document.getElementById("md-editor").addEventListener("click", (event) => {
  const mdTab = event.target.closest("[data-av-md-tab]");
  if (mdTab) _showMetaTab(mdTab.dataset.avMdTab);
});

function _avFormatRelativeDay(iso) {
  try {
    const d = new Date(iso);
    if (isNaN(d.getTime())) return iso || "unbekannt";
    const pad = (n) => String(n).padStart(2, "0");
    const time = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
    const today = new Date();
    if (d.toDateString() === today.toDateString()) return `Heute, ${time}`;
    const y = new Date(today); y.setDate(today.getDate() - 1);
    if (d.toDateString() === y.toDateString()) return `Gestern, ${time}`;
    return `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()} ${time}`;
  } catch (e) { return iso || "unbekannt"; }
}




// --- Cover-Tab Logik (verschoben aus library_artist_cover.js) ---
document.addEventListener("artist-overview-loaded", () => {
  setTimeout(() => {
    const $ = (id) => document.getElementById(id);
    const scopeEl = $("cover-edit-scope");
    if (!scopeEl) return;

    // 1. Dropdowns befüllen
    const fillTargets = () => {
      const target = $("cover-edit-target");
      if (!target) return;
      const scope = scopeEl.value;
      const old = target.value;
      let options = [];
      
      if (scope === "track") {
        const list = document.querySelectorAll("#title-edit-list [data-title-path]");
        options = [...list].map((el) => ({
          value: el.dataset.titlePath,
          label: el.textContent.trim(),
        }));
      } else {
        const select = $("album-edit-album-select");
        if (select) {
          options = [...select.options]
            .filter((o) => o.value)
            .map((o) => ({ value: o.value, label: o.textContent.trim() }));
        }
      }
      
      target.innerHTML = '<option value="">Ziel wählen …</option>' + options.map((o) =>
        `<option value="${_escapeHtml(o.value)}">${_escapeHtml(o.label)}</option>`).join("");
      if (options.some((o) => o.value === old)) target.value = old;
    };

    // 2. Button einfügen
    const fileInputEl = $("cover-edit-file");
    if (fileInputEl && clear("btn-auto-cover")) {
      const autoBtn = document.createElement("button");
      autoBtn.id = "btn-auto-cover";
      autoBtn.type = "button";
      autoBtn.className = "btn btn-teal w-100 mb-3";
      autoBtn.innerHTML = ccIcon("search", "me-1") + " Cover automatisch über Bot-Engine suchen";

      autoBtn.addEventListener("click", async () => {
        const target = $("cover-edit-target").value;
        if (!target) {
          ccToast("error", "Bitte zuerst ein Ziel (Track oder Album) auswählen.");
          return;
        }

        autoBtn.disabled = true;
        autoBtn.innerHTML = "Suche läuft …";
        try {
          const res = await ccApi("POST", "/api/v1/admin/maintenance/cover-edit/fetch-auto", {
            artist: _avBody.artist,
            target: target,
            scope: scopeEl.value
          });
          ccToast("ok", "Cover erfolgreich eingebettet", "Quelle: " + (res.source || "Unbekannt"));
          if (typeof invalidatePreview === "function") invalidatePreview(); // nur falls im Scope
        } catch (e) {
          ccToast("error", "Fehler bei Cover-Suche", e.message);
        } finally {
          autoBtn.disabled = false;
          autoBtn.innerHTML = ccIcon("search", "me-1") + " Cover automatisch über Bot-Engine suchen";
        }
      });

      const wrapper = fileInputEl.closest(".mb-3") || fileInputEl.parentElement.parentElement;
      if (wrapper && wrapper.parentElement) {
        wrapper.parentElement.insertBefore(autoBtn, wrapper);
      }
    }

    // 3. Events verknüpfen
    scopeEl.addEventListener("change", fillTargets);
    const tabBtn = document.querySelector('[data-av-md-tab="cover"]');
    if (tabBtn) {
      tabBtn.addEventListener("click", () => setTimeout(fillTargets, 100));
    }
    
    // 4. Initial befüllen
    fillTargets();
  }, 100); // Kurz warten, bis der Editor vollständig im DOM ist
});
