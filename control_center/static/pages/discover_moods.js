// control_center/static/pages/discover_moods.js
// Discover → Nach Stimmung: Titel über eine Stimmung oder eine Beschreibung des
// Klangs finden (GET …/moods und …/sound-search). Ohne eingerichtetes AudioMuse
// bleibt der Abschnitt verborgen. Zeilen, Abspielen und Playlist wie bei den
// ähnlichen Titeln (discover_player.js, discover_selection.js).

const _DM_API = "/api/v1/music-intelligence";
const _DM_VISIBLE = 8;
const _DM_PROBLEM = {
  not_configured: "AudioMuse ist nicht eingerichtet.",
  search_off: "Die Klangsuche ist in AudioMuse nicht bereit. Dafür muss dort DCLAP eingeschaltet und die Analyse einmal durchgelaufen sein.",
  unavailable: "AudioMuse ist gerade nicht erreichbar. Bitte in einer Minute noch einmal versuchen.",
};
let _dmAsk = null;    // {mood} oder {q}: was gerade gezeigt wird
let _dmRequest = 0;   // verwirft überholte Antworten

function _dmEl(id) { return document.getElementById(id); }

function _dmMark() {
  document.querySelectorAll("[data-dm-mood]").forEach((btn) => {
    const active = !!_dmAsk && _dmAsk.mood === btn.dataset.dmMood;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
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
  const query = new URLSearchParams(_dmAsk);
  if (tempo.min) query.set("bpm_min", tempo.min);
  if (tempo.max) query.set("bpm_max", tempo.max);
  if (!quiet) {
    take.hidden = true;
    _dmEl("dm-status").textContent = "";
    ccState.loading(el);
  }
  try {
    const data = await ccApi("GET", `${_DM_API}/sound-search?${query}`);
    if (request !== _dmRequest) return;
    take.hidden = true;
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
  if (ask.mood) _dmEl("dm-text").value = "";
  _dmMark();
  return _dmLoad();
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
  _dmEl("dm-form").addEventListener("submit", _dmSubmit);
  ["dm-bpm-min", "dm-bpm-max"].forEach((id) => _dmEl(id).addEventListener("change", () => _dmLoad()));
  try {
    const data = await ccApi("GET", `${_DM_API}/moods`);
    if (!data.available) return;
    _dmEl("dm-moods").innerHTML = data.moods.map((mood) => '<button type="button" class="btn btn-pill"'
      + ` data-dm-mood="${_escapeHtml(mood.key)}" aria-pressed="false">${_escapeHtml(mood.label)}</button>`).join("");
    _dmEl("dc-card-moods").hidden = false;
    _dmEl("dc-chip-moods").hidden = false;
  } catch (err) {
    // Zusatzbereich: Die übrigen Empfehlungen melden eine Störung selbst.
  }
}
