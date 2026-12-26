// control_center/static/pages/discover_releases.js
// Discover → Neue Musik (GET …/new-releases, POST …/new-releases/refresh).
// Auswahl, Gründe und Abgleich mit der Library kommen vom Server. Geladen wird
// nichts: Der Nutzer sucht einen Titel selbst und fügt den Link in Downloads ein.

const _DR_API = "/api/v1/music-intelligence/new-releases";
const _DR_VISIBLE = 6;
const _DR_KINDS = { album: "Album", ep: "EP", single: "Single" };

let _drData = null;
let _drRequest = 0; // verwirft überholte Antworten

function _drEl(id) { return document.getElementById(id); }

function _drToday() {
  const now = new Date();
  return [now.getFullYear(), now.getMonth() + 1, now.getDate()].map((n) => String(n).padStart(2, "0")).join("-");
}

function _drKind(release) { return _DR_KINDS[release.kind] + (release.note ? ` (${release.note})` : ""); }

function _drWhen(release) {
  return release.date > _drToday() ? `ab ${_dcDate(release.date)}` : _dxAgo(release.date);
}

function _drSearchUrl(item) {
  return `https://music.youtube.com/search?q=${encodeURIComponent(`${item.artist} ${item.name}`)}`;
}

function _drRegister(release) {
  return _dxRegister("releases", {
    type: "release", id: release.id, name: release.title, artist: release.credit, reasons: release.reasons,
    kind: _drKind(release), date: release.date,
  });
}

function _drRow(release) {
  const ref = _drRegister(release);
  return `<div class="d-flex align-items-center gap-2 cc-dc-row" data-dx-item="${_escapeHtml(ref)}">${_dsArtistImg(release.artist, "avatar-md", "rounded")}`
    + '<div class="flex-fill min-w-0"><div class="d-flex align-items-center gap-2">'
    + `<span class="fw-semibold text-truncate" title="${_escapeHtml(release.title)}">${_escapeHtml(release.title)}</span>${_dxBadge(ref)}</div>`
    + `<div class="text-secondary small d-flex gap-1"><span class="text-truncate" title="${_escapeHtml(release.credit)}">${_escapeHtml(release.credit)}</span>`
    + `<span class="text-nowrap">· ${_DR_KINDS[release.kind]} · ${_drWhen(release)}</span></div></div>${_dxPrimaryLink(ref)}${_dxMenu(ref)}</div>`;
}

function _drFiltered() {
  const kind = _drEl("dr-kind").value, group = _drEl("dr-group").value;
  return _drData.releases.filter((r) => (!kind || (kind === "single") === (r.kind === "single")) && (!group || r.groups.includes(group)));
}

function _drList(rows) {
  const grid = (list) => `<div class="cc-dr-grid">${list.join("")}</div>`;
  if (rows.length <= _DR_VISIBLE) return grid(rows);
  const label = `Alle ${rows.length} anzeigen`;
  return grid(rows.slice(0, _DR_VISIBLE)) + `<div><div hidden>${grid(rows.slice(_DR_VISIBLE))}</div>`
    + `<button type="button" class="btn btn-sm btn-ghost-secondary mt-2" data-st-more="${label}" aria-expanded="false">${label}</button></div>`;
}

function _drRender() {
  const el = _drEl("dc-releases"), rows = _drFiltered();
  const open = !!el.querySelector('[data-st-more][aria-expanded="true"]');
  if (rows.length) el.innerHTML = _drList(rows.map(_drRow));
  else if (_drData.releases.length) ccState.empty(el, "Nichts für diese Auswahl", "Andere Art oder andere Künstler wählen.");
  else if (!_drData.checked_at) ccState.empty(el, "Noch nicht geprüft", "„Jetzt prüfen“ fragt MusicBrainz nach neuen Veröffentlichungen deiner Künstler.");
  else ccState.empty(el, "Nichts Neues", "In den letzten sechs Monaten fehlt dir keine bekannte Veröffentlichung deiner Künstler.");
  const more = open && el.querySelector("[data-st-more]");
  if (more) more.click();
  _stHydrateImages();
  _dxLogShown();
}

function _drTime(iso) {
  return new Date(iso).toLocaleString("de-DE", { day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit" });
}

// Woher die Angaben stammen und was fehlt.
function _drNote(problem) {
  const d = _drData || {};
  const parts = [
    problem || (d.checked_at && !d.complete ? "Nicht alle Künstler konnten geprüft werden" : ""),
    d.checked_at ? `Stand ${_drTime(d.checked_at)}` : "",
    d.artists_known ? `${_stNum(d.artists_known)} von ${_stNum(d.artists_total)} Künstlern haben eine MusicBrainz-Kennung` : "",
    d.in_library ? `${_stNum(d.in_library)} schon in deiner Library` : "",
  ];
  _drEl("dr-note").textContent = parts.filter(Boolean).join(" · ");
}

function _drBusy(busy) {
  const button = _drEl("dr-refresh");
  button.disabled = busy;
  _drEl("dr-refresh-label").textContent = busy ? "Wird geprüft …" : "Jetzt prüfen";
}

// `asked`: vom Nutzer angestoßen, dann gibt es auch eine Rückmeldung.
async function _drCheck(asked) {
  const before = _drData && _drData.checked_at, request = ++_drRequest;
  _drBusy(true);
  try {
    const data = await ccApi("POST", `${_DR_API}/refresh`);
    if (request !== _drRequest) return;
    _drData = data;
    _drRender();
    const answered = data.checked_at !== before;
    _drNote(!answered && !data.complete ? "MusicBrainz antwortet gerade nicht" : "");
    if (asked) {
      if (answered) ccToast("ok", "Neue Musik geprüft", `${_dcCount(data.releases.length, "Veröffentlichung", "Veröffentlichungen")} gefunden.`);
      else if (data.complete) ccToast("ok", "Gerade erst geprüft", "MusicBrainz wird höchstens alle zehn Minuten gefragt.");
      else ccToast("warn", "MusicBrainz antwortet nicht", "In zehn Minuten noch einmal versuchen.");
    }
  } catch (err) {
    if (request === _drRequest && err.status !== 401) {
      _drNote(err.message);
      if (asked) ccToast("error", "Nicht geprüft", err.message);
    }
  } finally {
    if (request === _drRequest) _drBusy(false);
  }
}

// `quiet`: nach einer Statusänderung, ohne die Liste zwischendurch zu leeren.
async function _drLoad(quiet) {
  const el = _drEl("dc-releases"), request = ++_drRequest;
  if (!quiet) ccState.loading(el);
  try {
    const data = await ccApi("GET", _DR_API);
    if (request !== _drRequest) return;
    _drData = data;
    _drRender();
    _drNote();
    _drBusy(false);
    if (data.stale && !quiet) await _drCheck(false);
  } catch (err) {
    if (request !== _drRequest) return;
    _drBusy(false);
    if (!quiet) _dsError(el, err, () => _drLoad());
  }
}

function _drInit() {
  _drEl("dr-refresh").addEventListener("click", () => _drCheck(true));
  ["dr-kind", "dr-group"].forEach((id) => _drEl(id).addEventListener("change", () => { if (_drData) _drRender(); }));
  _drLoad();
}
