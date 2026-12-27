// control_center/static/pages/discover_selection.js
// Discover → Titel aus Empfehlungen für eine Playlist sammeln. Es gibt keine
// zweite Liste: Gesammelt wird direkt in der Vorschau von Smart Playlists
// (smart_playlists.js), dort wird geprüft, abgewählt und gespeichert.

const _DL_MAX = 200; // wie MAX_PLAYLIST_SIZE auf dem Server

function _dlTrack(item) {
  return { id: item.id, title: item.name, artist: item.artist, album: item.album || "", bpm: item.bpm,
    genres: item.genres || [], plays: item.plays || 0, duration: item.duration || 0 };
}

function _dlSelected() { return _spState.meta ? [] : _spState.tracks; }

function _dlHas(id) { return _dlSelected().some((t) => t.id === id); }

// Führt `run` aus. Würde dabei eine Vorschau aus Regeln durch die Auswahl ersetzt,
// wird vorher gefragt; ohne solche Vorschau läuft `run` sofort.
function _dlWithConsent(run) {
  if (!_spState.meta || !_spState.tracks.length) return run();
  return ccConfirm({
    title: "Vorschau ersetzen?", danger: true, confirmLabel: "Ersetzen",
    text: `Die Vorschau mit ${_spState.tracks.length} Titeln aus deinen Regeln wird durch deine Titelauswahl ersetzt.`,
  }).then((ok) => { if (ok) run(); });
}

// Titel anfügen. Liefert die Zahl der neuen Titel.
function _dlAdd(items) {
  const known = new Set(_dlSelected().map((t) => t.id)), tracks = [..._dlSelected()];
  items.forEach((item) => {
    if (known.has(item.id) || tracks.length >= _DL_MAX) return;
    known.add(item.id);
    tracks.push(_dlTrack(item));
  });
  const added = tracks.length - _dlSelected().length;
  if (added) _spUseSelection(tracks);
  _dlSync();
  return added;
}

// Beim ersten Titel würde ein Platz im Kopf sonst leer stehen.
function _dlSync() {
  const button = document.getElementById("dl-open"), count = _dlSelected().length;
  button.hidden = !count;
  document.getElementById("dl-count").textContent = String(count);
  button.setAttribute("aria-label", `Auswahl als Playlist öffnen, ${count} Titel`);
}

function _dlOpen() {
  const panel = window.tabler && window.tabler.Offcanvas.getInstance(document.getElementById("dx-panel"));
  if (panel) panel.hide();
  _dsGo(_dsUrl("smart-playlists"));
  const card = document.getElementById("sp-card-preview");
  card.tabIndex = -1;
  card.focus({ preventScroll: true });
  card.scrollIntoView();
}

// Ganze Reihe, auch die noch eingeklappten Titel. `data-dl-lead` an der Reihe
// nennt einen Titel, der vor ihr stehen soll.
function _dlTakeRow(target) {
  const row = document.getElementById(target.dataset.dlRow);
  const items = [...row.querySelectorAll("[data-dp-play]")].map((el) => _dxItems.get(el.dataset.dpPlay)).filter(Boolean);
  if (!items.length) {
    ccToast("warn", "Keine Titel", "Diese Reihe ist gerade leer.");
    return;
  }
  const lead = _dxItems.get(row.dataset.dlLead);
  return _dlWithConsent(() => {
    const before = _dlSelected().length;
    _dlAdd(lead ? [lead, ...items] : items);
    if (!before) _spSuggestName(target.dataset.dlName);
    _dlOpen();
  });
}

function _dlToggle(item) {
  if (_dlHas(item.id)) {
    _spUseSelection(_dlSelected().filter((t) => t.id !== item.id));
    _dlSync();
    ccToast("ok", "Aus der Auswahl entfernt", item.name);
    return undefined;
  }
  return _dlWithConsent(() => {
    if (_dlAdd([item])) ccToast("ok", "Für Playlist ausgewählt", item.name, { label: "Öffnen", run: _dlOpen });
    else ccToast("warn", "Auswahl ist voll", `Höchstens ${_DL_MAX} Titel.`);
  });
}

function _dlOnClick(event) {
  const target = event.target.closest && event.target.closest("[data-dl-row], [data-dl-toggle], #dl-open");
  if (!target) return;
  if (target.id === "dl-open") _dlOpen();
  else if (target.dataset.dlRow) _dlTakeRow(target);
  else if (_dxItems.has(target.dataset.dlToggle)) _dlToggle(_dxItems.get(target.dataset.dlToggle));
}
