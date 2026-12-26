// control_center/static/pages/auto_learn_discogs.js
// Auto Learn › Discogs Artist: discogs_artist_ids.json einsehen, einzelne Einträge verwerfen und
// Genres aus der Evidenz als Secondary in einen vorhandenen artist_genre.yaml-Eintrag übernehmen.
// Alle Schreibzugriffe laufen über /api/v1/admin/auto-learn/discogs-artists
// (Etag, Sperre und Backup im Backend); die Seite schreibt nie direkt in Dateien.
(function () {
  "use strict";

  const API = "/api/v1/admin/auto-learn/discogs-artists";
  const { panel, esc, fmt, mobileLine, wide, wideHead } = ccList;
  // Im Panel ausgewählte Genres; gilt nur für den gerade geöffneten Eintrag.
  let selected = [];

  const STATUS_LABEL = {
    confirmed: ["ok", "Bestätigt"],
    ambiguous: ["warn", "Mehrdeutig"],
    unresolved: ["neutral", "Ungeklärt"],
  };
  const REASON_LABEL = {
    no_matching_track_credit: "Kein passender Track-Credit bei Discogs",
    search_incomplete: "Suche unvollständig (zu viele Treffer)",
    api_error: "Discogs-Fehler (wird erneut versucht)",
  };
  const SOURCE_LABEL = { release: "Release-Suche", master: "Master-Suche" };

  const statusBadge = (item) => ccStatusBadge(...(STATUS_LABEL[item.status] || ["neutral", item.status || "–"]));
  const roleLabel = (item) => (item.role === "featured" ? "Featured" : "Main");
  const topGenres = (item) => [...(item.genre_evidence?.genres || []), ...(item.genre_evidence?.styles || [])]
    .sort((a, b) => b.count - a.count).slice(0, 3).map((row) => row.name);

  // Ein Chip ist nur anklickbar, wenn der Artist einen Eintrag in artist_genre.yaml hat.
  function tagBadges(item, rows, cls) {
    const writable = Boolean(item.manual?.exists);
    return rows.map((row) => {
      const label = `${esc(row.name)} · ${esc(fmt(row.count))}×`;
      if (row.in_mapping) {
        return `<span class="badge bg-green-lt me-1 mb-1" title="Steht bereits im Mapping">${ccIcon("check", "icon-xs me-1")}${label}</span>`;
      }
      if (!writable) return `<span class="badge ${cls} me-1 mb-1">${label}</span>`;
      if (row.umbrella) {
        return `<span class="badge bg-secondary-lt me-1 mb-1" title="Discogs-Sammelbegriff, kein nutzbares Genre">${label}</span>`;
      }
      const on = selected.includes(row.name);
      return `<button type="button" class="badge ${on ? "bg-primary text-primary-fg" : cls} border-0 me-1 mb-1"
        data-disc-genre="${esc(row.name)}"
        aria-pressed="${on}" title="Zum Übernehmen auswählen">${label}</button>`;
    }).join("");
  }

  function renderMapping(item) {
    if (!item.manual) return "";
    if (!item.manual.exists) {
      return `<p class="text-secondary small mt-3 mb-0">Kein Eintrag in artist_genre.yaml: Übernahme nicht möglich
        (es wird kein neuer Eintrag angelegt).</p>`;
    }
    return `<p class="small mt-3 mb-0">artist_genre.yaml: <strong>${esc(item.manual.primary)}</strong>
      <span class="text-secondary">· Secondary: ${esc(item.manual.secondary.join(", ") || "–")}</span></p>
      <p class="text-secondary small mb-0">Genres auswählen und als Secondary übernehmen. Grün: steht schon im Mapping.</p>`;
  }

  function renderEvidence(item) {
    const evidence = item.genre_evidence;
    if (!evidence) return '<p class="text-secondary small">Keine Genre-Evidenz vorhanden.</p>';
    const excluded = evidence.excluded_compilations
      ? ` · ${esc(fmt(evidence.excluded_compilations))} Compilation(s) nicht gezählt` : "";
    return `<div class="text-secondary small mb-1">${esc(fmt(evidence.release_count))} Release(s)${excluded}</div>
      <div>${tagBadges(item, evidence.genres, "bg-blue-lt")}${tagBadges(item, evidence.styles, "bg-purple-lt")}</div>
      ${renderMapping(item)}`;
  }

  function renderIdentity(item) {
    if (!item.discogs_artist_id) {
      const reason = REASON_LABEL[item.reason] || item.reason || "–";
      const candidates = item.candidate_count
        ? ` · ${esc(fmt(item.candidate_count))} Kandidat(en)` : "";
      return `<span class="text-secondary small">${esc(reason)}${candidates}</span>`;
    }
    const name = item.discogs_artist_name && item.discogs_artist_name !== item.artist
      ? ` (${esc(item.discogs_artist_name)})` : "";
    const source = SOURCE_LABEL[item.search_source] || "";
    return `<a href="${esc(item.discogs_url)}" target="_blank" rel="noopener noreferrer">
        ID ${esc(item.discogs_artist_id)}</a>${name}
      ${source ? `<div class="text-secondary small">${esc(source)}</div>` : ""}`;
  }

  const list = ccList.create({
    content: "auto-learn-content", refresh: "auto-learn-refresh", title: "Discogs Artist", api: API,
    note: "Verworfene Einträge werden beim nächsten Download neu aufgelöst, ungeklärte sonst nach 24 Stunden erneut geprüft.",
    items: (data) => data.results,
    key: (item) => item.key,
    search: (item) => `${item.artist} ${item.discogs_artist_name || ""} ${item.discogs_artist_id || ""}`,
    pills: {
      options: () => Object.entries(STATUS_LABEL).map(([id, [kind, label]]) => [id, label, kind === "warn" ? "yellow" : ""]),
      test: (item, value) => item.status === value,
    },
    groups: {
      options: [["ambiguous", "Mehrdeutig", "yellow"], ["unresolved", "Ungeklärt", "secondary"], ["confirmed", "Bestätigt", "green", true]],
      of: (item) => (STATUS_LABEL[item.status] ? item.status : "unresolved"),
    },
    sorts: [["artist", "Artist", ccList.byText((item) => item.artist)],
      ["checked", "Zuletzt geprüft", (a, b) => String(b.last_checked || "").localeCompare(String(a.last_checked || ""))]],
    pageSizes: [25, 50, 100],
    slashSearch: true,
    searchHint: "Artists durchsuchen (/)",
    filters: [
      { id: "role", label: "Rolle", options: () => [["main", "Main"], ["featured", "Featured"]], test: (item, value) => item.role === value },
    ],
    head: ["<th>Artist</th>", wideHead("Discogs"), wideHead("Häufigste Genres"), wideHead("Letzter Track")],
    row: (item) => [
      `<td class="text-break"><strong>${esc(item.artist)}</strong>
        <div>${statusBadge(item)} <span class="text-secondary small">${roleLabel(item)}</span></div>
        ${mobileLine(ccTags(topGenres(item)))}</td>`,
      wide(renderIdentity(item)),
      wide(ccTags(topGenres(item))),
      wide(`${esc(item.track_title || "–")}<div class="text-secondary small">${esc((item.last_checked || "–").replace("T", " ").slice(0, 16))}</div>`),
    ],
    actions: () => [{ id: "details", icon: "edit", label: "Genres ansehen und übernehmen" }],
    onAction: (_action, item) => openDetails(item),
    emptyText: "Es wurden noch keine Artists bei Discogs aufgelöst.",
  });

  const detailsHtml = (item) => `<div class="mb-3">${statusBadge(item)} <span class="ms-1">${renderIdentity(item)}</span></div>
    <h4>Genre-Evidenz</h4>${renderEvidence(item)}`;

  function openDetails(item, notice) {
    selected = [];
    const choice = { items: selected, addPending: () => true, html: () => "" };
    panel.open({
      sub: `Discogs Artist · ${roleLabel(item)}`, title: item.artist, notice,
      html: `<div id="disc-details">${detailsHtml(item)}</div><div data-usage></div>`, fields: [choice],
      saveLabel: "Als Secondary übernehmen",
      remove: { label: "Verwerfen", run: () => discard(item) },
      save: item.manual?.exists ? () => applySecondary(item) : undefined,
    });
    window.ccArtistDetail?.showUsage(item.artist);
    document.getElementById("disc-details").onclick = (event) => {
      const chip = event.target.closest("[data-disc-genre]");
      if (!chip || list.busy) return;
      const at = selected.indexOf(chip.dataset.discGenre);
      if (at >= 0) selected.splice(at, 1); else selected.push(chip.dataset.discGenre);
      document.getElementById("disc-details").innerHTML = detailsHtml(item);
    };
  }

  // Nach einem Änderungskonflikt: aktuellen Stand im Panel zeigen.
  const reopen = (key) => (text) => { const fresh = list.find(key); if (fresh) openDetails(fresh, text); else panel.close(); };

  async function applySecondary(item) {
    const picked = [...selected];
    if (!picked.length) { ccToast("warning", "Nichts ausgewählt", "Bitte zuerst Genres aus der Evidenz auswählen."); return; }
    const accepted = await ccConfirm({
      title: "Als Secondary übernehmen?",
      text: `${picked.join(", ")} wird in artist_genre.yaml als Secondary-Genre von „${item.artist}“ ergänzt `
        + `(Primary ${item.manual.primary} bleibt, ein Backup wird angelegt). Der Bot übernimmt die Änderung nach einem Neustart.`,
      confirmLabel: "Übernehmen", danger: false,
    });
    if (!accepted) return;
    list.mutate(() => ccApi("POST", `${API}/secondary-genres`, { key: item.key, genres: picked, expected_etag: item.manual.etag }), {
      ok: "Übernommen", fail: "Übernehmen fehlgeschlagen",
      reopen: reopen(item.key),
    });
  }

  async function discard(item) {
    const reason = await ccPrompt({
      title: "Discogs-Eintrag verwerfen?", label: "Begründung", required: true,
      text: `Der Eintrag „${item.artist}“ (${roleLabel(item)}) wird aus discogs_artist_ids.json entfernt (ein Backup wird angelegt). `
        + "Der Künstler wird beim nächsten Download neu bei Discogs aufgelöst.",
      confirmLabel: "Verwerfen", danger: true,
    });
    if (reason === null) return;
    list.mutate(() => ccApi("DELETE", `${API}?key=${encodeURIComponent(item.key)}&expected_etag=${encodeURIComponent(list.data.etag)}`, { reason }),
      { ok: "Verworfen", fail: "Verwerfen fehlgeschlagen", reopen: reopen(item.key) });
  }
})();
