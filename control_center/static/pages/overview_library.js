// control_center/static/pages/overview_library.js
// Library-Kennzahlen auf der Overview (GET
// /api/v1/music-intelligence/library-summary). Health, Downloads und "heute
// gehört" zeigen bereits eigene Karten und werden hier nicht wiederholt.

function _olBars(items) {
  const max = Math.max(1, ...items.map((i) => i.count));
  return items.map((i) => '<div class="mb-2"><div class="d-flex justify-content-between small">'
    + `<span class="text-truncate">${_escapeHtml(i.name)}</span><span class="fw-semibold">${i.count}</span></div>`
    + '<div class="progress progress-sm"><div class="progress-bar bg-teal" '
    + `style="width: ${(i.count / max) * 100}%"></div></div></div>`).join("");
}

async function _olLoad() {
  const el = document.getElementById("library-summary");
  if (!el) return;
  ccState.loading(el);
  try {
    const data = await ccApi("GET", "/api/v1/music-intelligence/library-summary");
    const kpi = (label, value) => ccKpi(label, value, "", "col-4");
    el.innerHTML = '<div class="row row-cards mb-3">' + kpi("Tracks", data.tracks) + kpi("Artists", data.artists)
      + kpi("Alben", data.albums) + "</div>"
      + '<div class="row g-4">'
      + `<div class="col-md-4"><div class="subheader mb-2">Genres</div>${_olBars(data.genres)}</div>`
      + `<div class="col-md-4"><div class="subheader mb-2">BPM laut Tag</div>${_olBars(data.bpm_distribution)}</div>`
      + '<div class="col-md-4"><div class="subheader mb-2">Zuletzt hinzugefügt</div>'
      + '<div class="list-group list-group-flush">'
      + data.recently_added.map((t) => `<div class="list-group-item px-0 py-1"><div class="text-truncate">${_escapeHtml(t.title)}</div>`
        + `<div class="text-secondary small text-truncate">${_escapeHtml(t.artist)} · ${new Date(t.added).toLocaleDateString("de-DE")}</div></div>`).join("")
      + "</div></div></div>";
  } catch (err) {
    if (err.status === 401) return;
    ccState.error(el, err.message, _olLoad);
  }
}

_olLoad();
