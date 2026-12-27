// control_center/static/pages/discovery_state.js
// Discover → Umgang mit Empfehlungen: Aktionsmenü, Detailpanel, Sammlung und
// das Festhalten von Anzeigen (GET/PUT …/discovery/state, POST …/discovery/events).
// Der Status liegt auf dem Server; hier entsteht nur die Anzeige.

const _DX_API = "/api/v1/music-intelligence/discovery";
const _DX_STATUS = {
  later: { label: "Vorgemerkt", action: "Für später", undo: "Vormerkung entfernen", icon: "clock", color: "teal" },
  discovered: { label: "Entdeckt", full: "Bereits entdeckt", action: "Bereits entdeckt", undo: "Nicht mehr als entdeckt führen", icon: "check", color: "secondary", cls: " cc-dx-neutral" },
  not_interested: { label: "Nicht interessiert", action: "Nicht interessiert", undo: "Wieder vorschlagen", icon: "x", color: "secondary" },
  in_playlist: { label: "In Playlist", icon: "playlist", color: "purple" },
};
const _DX_CHOICES = ["later", "discovered", "not_interested"]; // im Menü
const _DX_PANEL_ACTIONS = ["later", "not_interested"]; // "Bereits entdeckt" ist im Panel ein Status, keine Aktion
const _DX_EVENTS = {
  viewed: "Angesehen", later: "Vorgemerkt", not_interested: "Nicht interessiert",
  discovered: "Als entdeckt markiert", in_playlist: "In Playlist übernommen", reopened: "Zurückgesetzt",
};

// Status je Inhalt, Angaben je Fundstelle: Derselbe Künstler kann in zwei
// Bereichen stehen, mit jeweils eigenen Gründen.
let _dxStates = {};         // "artist:nina" -> {status, updated_at}
const _dxItems = new Map(); // "new|artist:nina" -> Angaben für Menü und Panel
const _dxLogged = new Set();
const _dxBusy = new Set();
let _dxPanelRef = "";
let _dxFilter = "later"; // gewählter Filter der Sammlung
let _dxRequest = 0;      // verwirft überholte Antworten der Sammlung

function _dxEl(id) { return document.getElementById(id); }

function _dxContentKey(type, id) { return type === "artist" ? `artist:${_stArtistKey(String(id).trim())}` : `${type}:${id}`; }

function _dxPrimary(type, id) {
  return type === "artist"
    ? { href: _dsUrl("artist-intelligence", { artist: id }), label: "Entdecken", icon: "compass" }
    : { href: apiUrl(`/navidrome#/song/${encodeURIComponent(id)}`), label: "In Navidrome öffnen", icon: "headphones" };
}

// item: {type, id, name, artist, reasons, genres, bpm, plays, ownTracks, …}
function _dxRegister(area, item) {
  const key = _dxContentKey(item.type, item.id), ref = `${area}|${key}`;
  _dxItems.set(ref, { ...item, key });
  return ref;
}

function _dxStatusOf(ref) { return (_dxStates[_dxItems.get(ref).key] || {}).status || null; }

// "vor 3 Wochen" zum Kalendertag; das genaue Datum steht im title.
function _dxAgo(iso) {
  const day = (d) => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 86400000;
  const date = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  const days = Math.max(0, day(new Date()) - day(date));
  const [n, unit] = days < 14 ? [days, "day"] : days < 60 ? [Math.round(days / 7), "week"]
    : days < 700 ? [Math.round(days / 30.4), "month"] : [Math.round(days / 365), "year"];
  const text = new Intl.RelativeTimeFormat("de", { numeric: "auto" }).format(-n, unit);
  return `<span title="${date.toLocaleDateString("de-DE")}">${text}</span>`;
}

// --- Bausteine -------------------------------------------------------------------

function _dxBadgeHtml(ref, full) {
  const status = _DX_STATUS[_dxStatusOf(ref)];
  return status ? `<span class="badge bg-${status.color}-lt${status.cls || ""}">${ccIcon(status.icon, "icon-sm me-1")}${(full && status.full) || status.label}</span>` : "";
}

function _dxBadge(ref) {
  return `<span class="cc-dx-badge" data-dx-badge="${_escapeHtml(ref)}">${_dxBadgeHtml(ref)}</span>`;
}

function _dxPrimaryLink(ref, cls) {
  const item = _dxItems.get(ref), primary = _dxPrimary(item.type, item.id);
  if (item.type === "track") {
    return _dpButton(ref, `btn btn-sm flex-shrink-0 ${cls || ""}`, `${_dpIcon()}<span class="cc-dx-label ms-1" data-dp-label>Abspielen</span>`);
  }
  if (item.type === "release") {
    return `<a class="btn btn-sm flex-shrink-0 ${cls || ""}" href="${_escapeHtml(_drSearchUrl(item))}" target="_blank" rel="noopener noreferrer"`
      + ` title="Auf YouTube Music suchen" aria-label="Auf YouTube Music suchen: ${_escapeHtml(item.name)}">`
      + `${ccIcon("search", "m-0")}<span class="cc-dx-label ms-1">Suchen</span></a>`;
  }
  return `<a class="btn btn-sm flex-shrink-0 ${cls || ""}" href="${_escapeHtml(primary.href)}"`
    + ` title="${primary.label}" aria-label="${primary.label}: ${_escapeHtml(item.name)}">`
    + `${ccIcon(primary.icon, "m-0")}<span class="cc-dx-label ms-1">${primary.label}</span></a>`;
}

// Der Inhalt entsteht erst beim Öffnen, dann passt er zum aktuellen Status.
// "fixed": sonst schneiden die seitlich scrollenden Reihen das Menü ab.
function _dxMenu(ref) {
  const name = _escapeHtml(_dxItems.get(ref).name);
  return '<div class="dropdown flex-shrink-0">'
    + '<button type="button" class="btn btn-sm btn-icon btn-ghost-secondary" data-bs-toggle="dropdown" aria-expanded="false"'
    + ` data-bs-popper-config='{"strategy":"fixed"}' data-dx-menu="${_escapeHtml(ref)}"`
    + ` title="Weitere Aktionen" aria-label="Weitere Aktionen: ${name}">${ccIcon("dots-vertical")}</button>`
    + '<div class="dropdown-menu dropdown-menu-end"></div></div>';
}

function _dxMenuItems(ref) {
  const item = _dxItems.get(ref), current = _dxStatusOf(ref);
  const button = (attrs, icon, text) =>
    `<button type="button" class="dropdown-item" data-dx-ref="${_escapeHtml(ref)}" ${attrs}>${ccIcon(icon, "me-2")}${text}</button>`;
  const choices = _DX_CHOICES.map((status) => {
    const s = _DX_STATUS[status];
    return status === current ? button('data-dx-set=""', "refresh", s.undo) : button(`data-dx-set="${status}"`, s.icon, s.action);
  });
  const link = (href, icon, text) => `<a class="dropdown-item" href="${_escapeHtml(href)}">${ccIcon(icon, "me-2")}${text}</a>`;
  const add = (where, icon, text) =>
    `<button type="button" class="dropdown-item" data-dp-add="${where}" data-dp-ref="${_escapeHtml(ref)}">${ccIcon(icon, "me-2")}${text}</button>`;
  const play = item.type === "track"
    ? add("next", "skip-forward", "Als Nächstes spielen") + add("end", "plus", "Zur Warteschlange")
      + `<button type="button" class="dropdown-item" data-dl-toggle="${_escapeHtml(ref)}">${ccIcon("playlist", "me-2")}`
      + `${_dlHas(item.id) ? "Aus Playlist-Auswahl entfernen" : "Für Playlist auswählen"}</button>` + '<div class="dropdown-divider"></div>' : "";
  const page = _dxPrimary(item.type, item.id);
  if (item.type === "release") {
    return `${choices.join("")}<div class="dropdown-divider"></div>${button("data-dx-open", "info-circle", "Weitere Informationen")}`;
  }
  return play + choices.join("") + '<div class="dropdown-divider"></div>'
    + button("data-dx-open", "info-circle", item.type === "track" ? "Details und ähnliche Titel" : "Weitere Informationen")
    + (item.type === "track" ? link(page.href, page.icon, page.label)
      : `<button type="button" class="dropdown-item" data-dc-similar="${_escapeHtml(item.id)}">${ccIcon("users", "me-2")}Ähnliche Künstler finden</button>`)
    + (item.playlist ? link(_dsUrl("smart-playlists", item.playlist.params), "playlist", item.playlist.label) : "");
}

// --- Detailpanel -----------------------------------------------------------------

function _dxPanelHtml(ref) {
  const item = _dxItems.get(ref), state = _dxStates[item.key];
  const fact = (title, html, cls) => `<div class="datagrid-item${cls ? ` ${cls}` : ""}"><div class="datagrid-title">${title}</div><div class="datagrid-content">${html}</div></div>`;
  const facts = [
    item.genres && item.genres.length ? fact("Genres", ccTags(item.genres), "cc-dx-wide") : "",
    item.bpm ? fact("BPM", _escapeHtml(String(item.bpm))) : "",
    typeof item.plays === "number" ? fact(item.type === "artist" && item.appearances > item.ownTracks ? "Plays, auch als Gast" : "Plays", _stNum(item.plays)) : "",
    item.lastPlayed ? fact("Zuletzt gehört", _dxAgo(item.lastPlayed)) : "",
    item.kind ? fact("Art", _escapeHtml(item.kind)) : "",
    item.date ? fact(item.date > _drToday() ? "Erscheint am" : "Erschienen am", _dcDate(item.date)) : "",
    item.year ? fact("Jahr", _escapeHtml(String(item.year))) : "",
    typeof item.ownTracks === "number" ? fact("Eigene Tracks", _stNum(item.ownTracks)) : "",
    item.appearances ? fact("Auftritte in der Library", _stNum(item.appearances)) : "",
  ].join("");
  const samples = item.samples || [];
  const list = (title, values) => (values.length ? `<h3 class="subheader mt-4 mb-2">${title}</h3>`
    + `<ul class="ps-3 mb-0">${values.map((v) => `<li class="mb-1">${_escapeHtml(v)}</li>`).join("")}</ul>` : "");
  return '<div class="d-flex align-items-center gap-3">'
    + (item.type === "artist" ? _dsArtistTile(item.name, "avatar-xl") : item.type === "release" ? "" : _stCoverImg(item.id, "music", "avatar-xl"))
    + `<div class="min-w-0"><div class="h3 mb-0 text-break">${_escapeHtml(item.name)}</div>`
    + (item.type === "artist" ? "" : `<div class="text-secondary">${_escapeHtml(item.artist)}</div>`)
    + (state ? `<div class="mt-1" data-dx-status>${_dxBadgeHtml(ref, true)} <span class="text-secondary small">${_dxAgo(state.updated_at)}</span></div>` : "")
    + "</div></div>"
    + list("Warum dieser Vorschlag?", item.reasons || [])
    + (facts ? `<h3 class="subheader mt-4 mb-2">Angaben</h3><div class="datagrid">${facts}</div>` : "")
    + (item.genreSource ? `<div class="text-secondary small mt-2">${item.genreSource}</div>` : "")
    + list("Zum Reinhören", samples)
    + (item.type === "release" ? _dxReleaseHelp(item) : "")
    + (item.type === "track" ? '<div class="d-flex align-items-center mt-4 mb-2"><h3 class="subheader m-0">Ähnliche Titel</h3>'
      + `<button type="button" class="btn btn-sm btn-ghost-secondary ms-auto" data-dl-row="dp-similar" data-dl-name="${_escapeHtml(`Ähnlich wie ${item.name}`)}">`
      + `${ccIcon("playlist", "me-1")}Als Playlist</button></div><div id="dp-strategy"></div><div id="dp-similar" data-dp-queue></div>` : "");
}

// Der Weg in die Library bleibt eine bewusste Entscheidung, geladen wird hier nichts.
function _dxReleaseHelp(item) {
  return '<h3 class="subheader mt-4 mb-2">In die Library holen</h3>'
    + `<p class="mb-2">„Suchen“ öffnet YouTube Music in einem neuen Tab. Den Link von dort fügst du unter <a href="${apiUrl("/downloads")}">Downloads</a> ein.</p>`
    + `<a href="https://musicbrainz.org/release-group/${encodeURIComponent(item.id)}" target="_blank" rel="noopener noreferrer">${ccIcon("link", "icon-sm me-1")}Eintrag bei MusicBrainz</a>`;
}

function _dxPanelActions(ref) {
  const current = _dxStatusOf(ref);
  return `<div class="cc-dx-actions">${_dxPrimaryLink(ref, "btn-primary")}${_DX_PANEL_ACTIONS.map((status) => {
    const s = _DX_STATUS[status], on = status === current;
    return `<button type="button" class="btn btn-sm${on ? " active" : ""}" aria-pressed="${on}" data-dx-ref="${_escapeHtml(ref)}"`
      + ` data-dx-set="${on ? "" : status}">${ccIcon(s.icon, "me-1")}${s.action}</button>`;
  }).join("")}</div>`;
}

function _dxFillPanel(ref) {
  _dxEl("dx-panel-body").innerHTML = _dxPanelHtml(ref);
  _dxEl("dx-panel-actions").innerHTML = _dxPanelActions(ref);
  _stHydrateImages();
  _dpSync();
  const item = _dxItems.get(ref);
  if (item.type === "track") _dpFillSimilar(_dxEl("dp-similar"), item.id);
}

// Nach dem Schließen kehrt der Fokus zum Auslöser zurück.
function _dxShowOffcanvas(id, trigger) {
  const el = _dxEl(id);
  el.addEventListener("hidden.bs.offcanvas", () => { if (trigger && trigger.isConnected) trigger.focus(); }, { once: true });
  window.tabler.Offcanvas.getOrCreateInstance(el).show();
}

function _dxOpen(ref, trigger) {
  if (!_dxItems.has(ref)) return;
  const panel = _dxEl("dx-panel"), open = panel.classList.contains("show");
  _dxPanelRef = ref;
  _dxFillPanel(ref);
  if (open) { // von einem ähnlichen Titel zum nächsten: oben neu beginnen
    _dxEl("dx-panel-body").scrollTop = 0;
    panel.focus({ preventScroll: true });
  } else _dxShowOffcanvas("dx-panel", trigger);
  const item = _dxItems.get(ref);
  _dxLog("viewed", [{ content_type: item.type, content_id: item.id }]);
}

// --- Status ändern -----------------------------------------------------------------

function _dxRefresh(keys) {
  document.querySelectorAll("[data-dx-badge]").forEach((el) => {
    const item = _dxItems.get(el.dataset.dxBadge);
    if (item && keys.includes(item.key)) el.innerHTML = _dxBadgeHtml(el.dataset.dxBadge);
  });
  if (_dxPanelRef && keys.includes(_dxItems.get(_dxPanelRef).key)) _dxFillPanel(_dxPanelRef);
}

function _dxPanelOpen() { return _dxEl("dx-panel").classList.contains("show"); }

function _dxToast(ref, status, before) {
  const item = _dxItems.get(ref);
  const text = !status ? "Status zurückgesetzt." : status === "not_interested"
    ? { artist: "Der Künstler und seine Titel werden nicht mehr vorgeschlagen.", track: "Der Titel wird nicht mehr vorgeschlagen.",
      release: "Die Veröffentlichung wird nicht mehr angezeigt." }[item.type]
    : status === "later" ? "Du findest es in der Sammlung." : "Der Status ist gespeichert.";
  // "In Playlist" vergibt nur der Server, dorthin gibt es kein Zurück.
  const undo = before === "in_playlist" ? null : { label: "Rückgängig", run: () => { _dxSet(ref, before, true); } };
  ccToast("ok", status ? `${_DX_STATUS[status].label}: ${item.name}` : item.name, text, undo);
}

// Während des Speicherns sind die Aktionen im Panel sichtbar gesperrt.
function _dxPanelLocked(locked) {
  document.querySelectorAll("#dx-panel-actions button").forEach((btn) => { btn.disabled = locked; });
}

async function _dxSet(ref, status, isUndo) {
  const item = _dxItems.get(ref);
  if (!item || _dxBusy.has(item.key)) return;
  _dxBusy.add(item.key);
  _dxPanelLocked(true);
  const before = _dxStatusOf(ref);
  try {
    const result = await ccApi("PUT", `${_DX_API}/state`, { content_type: item.type, content_id: item.id, status: status || null });
    const keys = [...new Set([item.key, ...result.keys])];
    keys.forEach((k) => { if (result.state) _dxStates[k] = result.state; else delete _dxStates[k]; });
    _dxRefresh(keys);
    // Das Panel zeigt den neuen Status selbst, ein Hinweis läge über seinen Knöpfen.
    if (!isUndo && !_dxPanelOpen()) _dxToast(ref, status, before);
    // Abgelehntes verschwindet und macht Platz für den nächsten Vorschlag.
    await _dcStateChanged(status === "not_interested" || before === "not_interested");
    if (!_dxEl("discover-collection").hidden) await _dxLoadCollection();
  } catch (err) {
    if (err.status !== 401) ccToast("error", "Nicht gespeichert", err.message);
  } finally {
    _dxBusy.delete(item.key);
    _dxPanelLocked(false);
  }
}

// --- Sammlung: Markiertes und Verlauf -------------------------------------------------
const _DX_FILTERS = ["later", "discovered", "in_playlist", "not_interested", "history"];

function _dxMarkRow(item) {
  const ago = _dxAgo(item.updated_at);
  const text = (title, sub) => `<div class="flex-fill min-w-0"><div class="fw-semibold text-truncate">${title}</div>`
    + `<div class="text-secondary small">${sub}</div></div>`;
  // Künstler erkennt man am runden Bild; ohne Bild steht es dabei.
  const sub = item.content_type === "artist" ? ago : `${_escapeHtml(item.artist)} · ${ago}`;
  if (item.content_id === null) {
    return `<div class="d-flex align-items-center gap-2 cc-dc-row">${text(_escapeHtml(item.name), `${item.content_type === "artist" ? "Künstler · " : ""}${sub} · nicht mehr in der Library`)}</div>`;
  }
  const ref = _dxRegister("marks", { type: item.content_type, id: item.content_id, name: item.name, artist: item.artist });
  const image = item.content_type === "artist" ? _dsArtistImg(item.name)
    : item.content_type === "release" ? _dsArtistImg(item.artist, "avatar-sm", "rounded") : _stCoverImg(item.content_id, "music");
  return `<div class="d-flex align-items-center gap-2 cc-dc-row">${image}${text(_escapeHtml(item.name), sub)}`
    + `${_dxPrimaryLink(ref)}<button type="button" class="btn btn-sm btn-icon btn-ghost-secondary" data-dx-ref="${_escapeHtml(ref)}" data-dx-set=""`
    + ` title="Zurücksetzen" aria-label="Zurücksetzen: ${_escapeHtml(item.name)}">${ccIcon("x")}</button></div>`;
}

// Ohne `filter` alle Gruppen samt Verlauf.
function _dxMarksHtml(data, filter) {
  const wanted = (name) => !filter || filter === name;
  const groups = _DX_FILTERS.filter((status) => status !== "history" && wanted(status)).map((status) => {
    const rows = data.items.filter((i) => i.status === status).map(_dxMarkRow);
    return rows.length ? `<section class="mb-4"><h3 class="subheader mb-1">${_DX_STATUS[status].label} (${rows.length})</h3>${_stMore(rows, 8)}</section>` : "";
  }).join("");
  return (data.state_available ? "" : _DX_DAMAGED) + groups + (wanted("history") ? _dxHistoryHtml(data) : "");
}

function _dxHistoryHtml(data) {
  const events = data.events.map((e) => '<div class="d-flex gap-2 small mb-1">'
    + `<span class="flex-fill min-w-0 text-truncate">${_escapeHtml(_DX_EVENTS[e.event_type] || e.event_type)}: ${_escapeHtml(e.name)}</span>`
    + `<span class="text-secondary text-nowrap">${_dxAgo(e.timestamp)}</span></div>`);
  return `<section><h3 class="subheader mb-1">Verlauf</h3>${events.length ? _stMore(events, 8) : '<p class="text-secondary mb-1">Noch keine Aktionen.</p>'}`
    + `<div class="text-secondary small mt-2">${_stNum(data.shown_total)} Anzeigen festgehalten, je Vorschlag und Tag eine. `
    + "Dein Hörverlauf bleibt davon getrennt.</div></section>";
}

const _DX_DAMAGED = '<div class="alert alert-warning mb-3">Deine Sammlung ist nicht vollständig lesbar. '
  + "Die Datei bleibt erhalten, abgelehnte Vorschläge können wieder erscheinen.</div>";

function _dxRenderCollection(data) {
  const el = _dxEl("dx-collection-body");
  _DX_FILTERS.filter((name) => name !== "history").forEach((status) => {
    const count = data.items.filter((i) => i.status === status).length;
    _dxEl(`dx-count-${status}`).textContent = count ? String(count) : "";
  });
  // Der Status steht auch ohne vorher geladene Empfehlungen fest, sonst ginge "Rückgängig" ins Leere.
  data.items.filter((i) => i.content_id !== null).forEach((i) => {
    _dxStates[_dxContentKey(i.content_type, i.content_id)] = { status: i.status, updated_at: i.updated_at };
  });
  const empty = _dxFilter !== "history" && data.state_available && !data.items.some((i) => i.status === _dxFilter);
  if (empty) ccState.empty(el, "Hier ist noch nichts", "Über das Menü neben einer Empfehlung merkst du sie für später.");
  else el.innerHTML = _dxMarksHtml(data, _dxFilter);
  _stHydrateImages();
  _dpSync();
}

async function _dxLoadCollection() {
  const request = ++_dxRequest;
  try {
    const data = await ccApi("GET", `${_DX_API}/state`);
    if (request === _dxRequest) _dxRenderCollection(data);
  } catch (err) {
    if (request === _dxRequest) _dsError(_dxEl("dx-collection-body"), err, _dxLoadCollection);
  }
}

// Bei jedem Öffnen frisch: Der Stand ändert sich auch in den anderen Bereichen.
function showCollection(params) {
  const wanted = params.get("status");
  _dxFilter = _DX_FILTERS.includes(wanted) ? wanted : "later";
  _DX_FILTERS.forEach((name) => {
    const link = _dxEl(`dx-filter-${name}`);
    link.classList.toggle("active", name === _dxFilter);
    if (name === _dxFilter) link.setAttribute("aria-current", "true");
    else link.removeAttribute("aria-current");
  });
  ccState.loading(_dxEl("dx-collection-body"));
  return _dxLoadCollection();
}

// --- Ereignisse ------------------------------------------------------------------------

// Beiwerk: Schlägt das Festhalten fehl, bleibt die Seite davon unberührt.
async function _dxLog(eventType, items) {
  const fresh = items.filter((i) => !_dxLogged.has(`${eventType}|${_dxContentKey(i.content_type, i.content_id)}`)).slice(0, 200);
  if (!fresh.length) return;
  fresh.forEach((i) => _dxLogged.add(`${eventType}|${_dxContentKey(i.content_type, i.content_id)}`));
  try {
    await ccApi("POST", `${_DX_API}/events`, { event_type: eventType, items: fresh });
  } catch (err) {
    ccDebug(`Discovery-Ereignis nicht gespeichert: ${err.message}`, null, "WARN");
  }
}

// Nur was wirklich sichtbar ist: eingeklappte Vorschläge zählen erst nach "Alle anzeigen".
function _dxLogShown() {
  const refs = new Set([...document.querySelectorAll("[data-dx-item]")]
    .filter((el) => !el.closest("[hidden]")).map((el) => el.dataset.dxItem));
  _dxLog("shown", [...refs].map((ref) => _dxItems.get(ref)).filter(Boolean).map((i) => ({ content_type: i.type, content_id: i.id })));
}

// --- Bedienung -------------------------------------------------------------------------

// Der angeklickte Eintrag kann verschwinden; der Fokus bleibt dann in seinem Bereich.
async function _dxSetFrom(target) {
  const menu = target.closest(".dropdown"), area = target.closest("[id^='dc-card-'], #dc-hero, #dx-collection, .offcanvas");
  const next = menu ? menu.querySelector("[data-dx-menu]") : null;
  const actions = target.closest("#dx-panel-actions");
  const position = actions ? [...actions.querySelectorAll("[data-dx-ref]")].indexOf(target) : -1;
  await _dxSet(target.dataset.dxRef, target.dataset.dxSet);
  if (actions) {
    actions.querySelectorAll("[data-dx-ref]")[position].focus();
    return;
  }
  if (document.activeElement !== document.body && !(next && next.isConnected)) return;
  const focus = next && next.isConnected ? next : area && !area.hidden ? area : _dxEl("dx-collection");
  if (focus === area) area.tabIndex = -1;
  focus.focus({ preventScroll: true });
}

function _dxOnClick(event) {
  const target = event.target.closest && event.target.closest("[data-dx-set], [data-dx-open], [data-st-more], .offcanvas a[href]");
  if (!target) return;
  if (target.dataset.dxRef && "dxOpen" in target.dataset) {
    const menu = target.closest(".dropdown");
    _dxOpen(target.dataset.dxRef, menu ? menu.querySelector("[data-dx-menu]") : target);
  } else if (target.dataset.dxRef) {
    _dxSetFrom(target);
  } else if (target.dataset.stMore) {
    _dxLogShown();
  } else if (target.href) {
    const panel = window.tabler && window.tabler.Offcanvas.getInstance(target.closest(".offcanvas"));
    if (panel) panel.hide();
  }
}

function _dxInit() {
  document.addEventListener("click", _dxOnClick);
  document.addEventListener("show.bs.dropdown", (event) => {
    const ref = event.target.dataset && event.target.dataset.dxMenu;
    if (ref) event.target.nextElementSibling.innerHTML = _dxMenuItems(ref);
  });
}
