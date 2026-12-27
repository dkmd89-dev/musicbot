// control_center/static/pages/discover_moods.js
// Discover → Nach Stimmung: Titel über eine Stimmung, kombinierte Begriffe oder
// eine Beschreibung des Klangs finden (GET …/moods und …/sound-search). Ohne eingerichtetes AudioMuse
// bleibt der Abschnitt verborgen. Zeilen, Abspielen und Playlist wie bei den
// ähnlichen Titeln (discover_player.js, discover_selection.js).

const _DM_API = "/api/v1/music-intelligence";
const _DM_VISIBLE = 8;
const _DM_PROBLEM = {
  not_configured: "AudioMuse ist nicht eingerichtet.",
  not_understood: "Davon ist kein Begriff bekannt. Nimm die Begriffe von oben oder beschreibe den Klang auf Englisch.",
  search_off: "Die Klangsuche ist in AudioMuse nicht bereit. Dafür muss dort DCLAP eingeschaltet und die Analyse einmal durchgelaufen sein.",
  unavailable: "AudioMuse ist gerade nicht erreichbar. Bitte in einer Minute noch einmal versuchen.",
};
let _dmAsk = null;    // {mood}, {q} oder {terms: [je Gruppe höchstens einer]}: was gerade gezeigt wird
let _dmRequest = 0;   // verwirft überholte Antworten

function _dmEl(id) { return document.getElementById(id); }

function _dmMark() {
  document.querySelectorAll("[data-dm-mood]").forEach((btn) => {
    const active = !!_dmAsk && _dmAsk.mood === btn.dataset.dmMood;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
  document.querySelectorAll("[data-dm-term]").forEach((btn) => {
    const active = _dmTerms().includes(btn.dataset.dmTerm);
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
}

function _dmTerms() { return (_dmAsk && _dmAsk.terms) || []; }

// Ein Begriff ersetzt den bisherigen seiner Gruppe, ein zweites Antippen nimmt ihn weg.
function _dmToggleTerm(key, group) {
  const rest = _dmTerms().filter((term) => !group.includes(term));
  const terms = _dmTerms().includes(key) ? rest : [...rest, key];
  return _dmChoose(terms.length ? { terms } : null);
}

// Wonach wirklich gesucht wurde; die Stimmungsknöpfe erklären sich selbst.
function _dmSearched(data) {
  const el = _dmEl("dm-searched"), parts = [];
  if (data && data.searched && !_dmAsk.mood) parts.push(`Gesucht: ${data.searched}`);
  if (data && data.unknown.length) parts.push(`Nicht verstanden und weggelassen: ${data.unknown.join(", ")}`);
  el.textContent = parts.join(" · ");
  el.hidden = !parts.length;
}

function _dmTempo() {
  const [min, max] = ["dm-bpm-min", "dm-bpm-max"].map((id) => _dmEl(id).value.trim());
  return { min, max, text: min && max ? `${min} bis ${max} BPM` : min ? `ab ${min} BPM` : max ? `bis ${max} BPM` : "" };
}

function _dmShow(html, status) {
  _dmEl("dm-results").innerHTML = html;
  _dmEl("dm-status").textContent = status;
}

// `quiet`: Die bisherige Liste bleibt stehen, bis die neue da ist.
async function _dmLoad(quiet) {
  if (!_dmAsk) return;
  const request = ++_dmRequest, el = _dmEl("dm-results"), take = _dmEl("dm-take"), tempo = _dmTempo();
  const query = new URLSearchParams(_dmAsk.terms ? _dmAsk.terms.map((term) => ["term", term]) : _dmAsk);
  if (tempo.min) query.set("bpm_min", tempo.min);
  if (tempo.max) query.set("bpm_max", tempo.max);
  if (!quiet) {
    take.hidden = true;
    _dmSearched(null);
    _dmEl("dm-status").textContent = "";
    ccState.loading(el);
  }
  try {
    const data = await ccApi("GET", `${_DM_API}/sound-search?${query}`);
    if (request !== _dmRequest) return;
    take.hidden = true;
    _dmSearched(data);
    if (data.status !== "ok") {
      const text = _DM_PROBLEM[data.status] || _DM_PROBLEM.unavailable;
      _dmShow(`<p class="text-secondary mb-0">${ccIcon("info-circle", "icon-sm me-1")}${text}</p>`, text);
      return;
    }
    if (!data.tracks.length) {
      const text = tempo.text ? `Kein passender Titel mit ${tempo.text} gefunden.` : "Keine passenden Titel gefunden.";
      _dmShow(`<p class="text-secondary mb-0">${_escapeHtml(text)}</p>`, text);
      return;
    }
    const name = data.label.charAt(0).toUpperCase() + data.label.slice(1);
    take.dataset.dlName = tempo.text ? `${name}, ${tempo.text}` : name;
    take.hidden = false;
    _dmShow(_stMore(data.tracks.map((track) => _dpRow(track, "moods")), _DM_VISIBLE), `${_dcCount(data.tracks.length, "Titel", "Titel")} zu ${name}`);
    _stHydrateImages();
    _dpSync();
    _dxLogShown();
  } catch (err) {
    if (request === _dmRequest) _dsError(el, err, () => _dmLoad());
  }
}

function _dmChoose(ask) {
  _dmAsk = ask;
  if (!ask || !ask.q) _dmEl("dm-text").value = "";
  _dmMark();
  if (ask) return _dmLoad();
  _dmRequest++;
  _dmEl("dm-take").hidden = true;
  _dmSearched(null);
  _dmShow("", "");
  return null;
}

// Schnellwahl oder Kombinieren: Es steht immer nur eine Liste da, weil beide
// teils dieselben Wörter tragen. Die Auswahl der anderen Liste fällt weg.
function _dmMode(mode) {
  const combine = mode === "combine";
  _dmEl("dm-moods").hidden = combine;
  _dmEl("dm-terms").hidden = !combine;
  [["dm-mode-quick", !combine], ["dm-mode-combine", combine]].forEach(([id, active]) => {
    _dmEl(id).classList.toggle("active", active);
    _dmEl(id).setAttribute("aria-pressed", String(active));
  });
  if (_dmAsk && (combine ? _dmAsk.mood : _dmAsk.terms)) _dmChoose(null);
}

function _dmSubmit(event) {
  event.preventDefault();
  const text = _dmEl("dm-text").value.trim();
  if (text.length >= 2) _dmChoose({ q: text });
}

async function _dmInit() {
  _dmEl("dm-moods").addEventListener("click", (event) => {
    const btn = event.target.closest("[data-dm-mood]");
    if (btn) _dmChoose({ mood: btn.dataset.dmMood });
  });
  _dmEl("dm-terms").addEventListener("click", (event) => {
    const btn = event.target.closest("[data-dm-term]");
    if (btn) _dmToggleTerm(btn.dataset.dmTerm, btn.dataset.dmGroup.split(" "));
  });
  _dmEl("dm-form").addEventListener("submit", _dmSubmit);
  ["quick", "combine"].forEach((mode) => _dmEl(`dm-mode-${mode}`).addEventListener("click", () => _dmMode(mode)));
  // Das Tempo steht auch zugeklappt in der Zeile, sonst filtert es unsichtbar.
  ["dm-bpm-min", "dm-bpm-max"].forEach((id) => _dmEl(id).addEventListener("change", () => {
    const text = _dmTempo().text;
    _dmEl("dm-tempo").textContent = text ? ` · ${text}` : "";
    _dmLoad();
  }));
  try {
    const data = await ccApi("GET", `${_DM_API}/moods`);
    if (!data.available) return false;
    _dmEl("dm-moods").innerHTML = data.moods.map((mood) => '<button type="button" class="btn btn-pill"'
      + ` data-dm-mood="${_escapeHtml(mood.key)}" aria-pressed="false">${_escapeHtml(mood.label)}</button>`).join("");
    _dmEl("dm-terms").innerHTML = data.groups.map((group, i) => `<div class="subheader mb-1" id="dm-group-${i}">${_escapeHtml(group.label)}</div>`
      + `<div class="cc-dc-chosen" role="group" aria-labelledby="dm-group-${i}">` + group.terms.map((term) => '<button type="button" class="btn btn-pill"'
        + ` data-dm-term="${_escapeHtml(term.key)}" data-dm-group="${_escapeHtml(group.terms.map((t) => t.key).join(" "))}"`
        + ` aria-pressed="false">${_escapeHtml(term.label)}</button>`).join("") + "</div>").join("");
    _dmEl("dc-card-moods").hidden = false;
    return true;
  } catch (err) {
    // Zusatzbereich: Die übrigen Empfehlungen melden eine Störung selbst.
    return false;
  }
}
