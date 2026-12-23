// control_center/static/pages/library_artist_intelligence.js
// Profilkarte unter der Artist-Ansicht (GET
// /api/v1/music-intelligence/artist-profile). Ergänzt die Seite; schlägt der
// Abruf fehl, bleibt die übrige Artist-Ansicht unberührt.

function _aiSection(title, html, width) {
  return `<div class="${width || "col-md-6"}"><div class="subheader mb-2">${title}</div>${html}</div>`;
}

function _aiRender(el, p) {
  const counted = (i) => `${i.name} (${i.count})`;
  const source = p.genre_source === "mapping"
    ? "Quelle: artist_genre.yaml (kanonisch)" : "Quelle: Genre-Tags der Tracks";
  const similar = p.similar.length
    ? '<div class="list-group list-group-flush">' + p.similar.map((s) =>
      `<a href="${apiUrl(`/library/${encodeURIComponent(s.name)}`)}" class="list-group-item list-group-item-action px-0">`
      + `<div class="fw-semibold">${_escapeHtml(s.name)}</div>`
      + `<div class="text-secondary small">${_escapeHtml(s.reasons.join(" · "))}</div></a>`).join("") + "</div>"
    : '<span class="text-secondary">Kein Artist teilt genug Genres oder Tracks.</span>';
  const discogs = p.discogs
    ? _aiSection("Discogs (externe Belege)",
      `<div>${ccTags([...p.discogs.genres, ...p.discogs.styles].map(counted))}</div>`
      + `<div class="text-secondary small">Aus ${p.discogs.release_count} Releases; ändert das Mapping nicht.</div>`)
    : "";
  el.innerHTML = (p.description ? `<p>${_escapeHtml(p.description)}</p>` : "")
    + '<div class="row g-4">'
    + _aiSection("Genres", `<div>${ccTags(p.genres)}</div><div class="text-secondary small">${source}</div>`)
    + _aiSection("In deiner Library",
      `<div>${p.own_tracks} eigene Tracks in ${p.albums} Alben · ${p.appearances} Auftritte · ${p.plays} Plays`
      + (p.median_bpm ? ` · ${p.median_bpm} BPM im Mittel` : "") + "</div>")
    + _aiSection("BPM-Verteilung", `<div>${ccTags(p.bpm_distribution.map(counted))}</div>`)
    + _aiSection("Veröffentlichungsjahre (deine Tracks)", `<div>${ccTags(p.years.map(counted))}</div>`)
    + _aiSection("Gemeinsame Tracks mit", `<div>${ccTags(p.collaborators.map(counted))}</div>`)
    + _aiSection("Ähnliche Artists", similar)
    + discogs
    + "</div>"
    + '<div class="btn-list mt-4">'
    + `<a class="btn btn-sm" href="${apiUrl(`/smart-playlists?similar_to=${encodeURIComponent(p.name)}`)}">${ccIcon("playlist", "me-1")}Ähnliche Playlist</a>`
    + `<a class="btn btn-sm" href="${apiUrl("/discovery")}">${ccIcon("shuffle", "me-1")}Discovery</a>`
    + "</div>";
}

async function _aiLoad(artist) {
  const card = document.getElementById("artist-intelligence");
  const el = document.getElementById("artist-intelligence-content");
  card.hidden = false;
  ccState.loading(el);
  try {
    _aiRender(el, await ccApi("GET", `/api/v1/music-intelligence/artist-profile?artist=${encodeURIComponent(artist)}`));
  } catch (err) {
    if (err.status === 401 || err.status === 403 || err.status === 404) { card.hidden = true; return; }
    ccState.error(el, err.message, () => _aiLoad(artist));
  }
}

(function initArtistIntelligence() {
  const parts = window.location.pathname.split("/").filter(Boolean);
  const artist = decodeURIComponent(parts[parts.length - 1] || "");
  if (artist) _aiLoad(artist);
})();
