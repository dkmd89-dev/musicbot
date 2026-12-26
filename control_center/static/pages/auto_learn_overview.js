// control_center/static/pages/auto_learn_overview.js
// Auto Learn › Übersicht: alle gelernten Genres einschließlich CONFIRMED (nur lesend).
// Bearbeitet und gelöscht wird in den Artist-Details; die Schwellenwerte kommen aus dem Backend.
(function () {
  "use strict";

  const { esc, fmt, mobileLine, wide, wideHead, learnBadge } = ccList;
  const status = (item) => String(item.confidence || "").toUpperCase();
  const genres = (item) => [item.primary, ...item.secondary].filter(Boolean).join(" · ");

  const openConflict = (item) => !!(item.conflict && item.conflict.effective && item.conflict.state === "open");

  function conflictBadge(item) {
    const conflict = item.conflict;
    if (!conflict) return "";
    if (conflict.state !== "open") return ccStatusBadge("override", "Übersteuert");
    return conflict.effective ? ccStatusBadge("warn", "Konflikt offen") : ccStatusBadge("neutral", "Abweichung");
  }

  function settings(data) {
    const limits = data.thresholds || {};
    return `<div class="card mt-3"><div class="card-header py-2"><h3 class="card-title">Lernstufen</h3></div>
      <div class="card-body py-3"><div class="datagrid">
        <div class="datagrid-item"><div class="datagrid-title">OBSERVED</div><div class="datagrid-content">1 Beobachtung, wird noch nicht verwendet</div></div>
        <div class="datagrid-item"><div class="datagrid-title">LEARNED</div><div class="datagrid-content">ab ${esc(limits.learned)} Beobachtungen</div></div>
        <div class="datagrid-item"><div class="datagrid-title">CONFIRMED</div><div class="datagrid-content">ab ${esc(limits.confirmed)} Beobachtungen</div></div>
        <div class="datagrid-item"><div class="datagrid-title">Lernverlauf</div><div class="datagrid-content">höchstens ${esc(limits.observation_log)} Beobachtungen</div></div>
      </div><div class="text-secondary small mt-2">Feste Werte, hier nicht änderbar.</div></div></div>`;
  }

  // Offene Konflikte vor ungeprüften Einträgen.
  function nextStep(data) {
    const conflict = data.results.find(openConflict);
    const item = conflict || data.results.filter((entry) => status(entry) === "OBSERVED").sort((a, b) => b.observations - a.observations)[0];
    if (!item) return data.results.length ? ccList.allClear("Keine Konflikte, nichts zu prüfen.") : "";
    return ccList.nextStep({
      title: item.artist,
      text: conflict ? "Gelerntes und manuelles Primary-Genre unterscheiden sich." : `Beobachtet, aber noch nicht verwendet: ${genres(item)}`,
      action: "artist", label: "Artist-Details öffnen", key: item.artist,
    });
  }

  const findings = window.ccDecisionDialog?.watch({ checks: /^(auto_learned_|learned_genre_)/, list: () => list });

  const list = ccList.create({
    content: "auto-learn-content", refresh: "auto-learn-refresh", title: "Gelernte Genres",
    api: "/api/v1/admin/mapping-checks/learn-genre?include_confirmed=true",
    note: "Manuelle Zuordnungen in artist_genre.yaml haben Vorrang vor gelernten Genres.",
    items: (data) => data.results,
    key: (item) => item.artist,
    search: (item) => `${item.artist} ${genres(item)}`,
    pills: {
      options: () => [["OBSERVED", "OBSERVED", "yellow"], ["LEARNED", "LEARNED"], ["CONFIRMED", "CONFIRMED"],
        ["conflict", "Konflikt offen", "yellow", "Gelerntes und manuelles Primary-Genre unterscheiden sich und wurden noch nicht entschieden"]],
      test: (item, value) => (value === "conflict" ? openConflict(item) : status(item) === value),
    },
    groups: {
      options: [["conflict", "Konflikt offen – zuerst klären", "yellow"], ["OBSERVED", "Zu prüfen", "yellow"],
        ["LEARNED", "Gelernt", "teal"], ["CONFIRMED", "Abgeschlossen", "green", true]],
      of: (item) => (openConflict(item) ? "conflict" : ["OBSERVED", "LEARNED"].includes(status(item)) ? status(item) : "CONFIRMED"),
    },
    sorts: [["artist", "Artist", ccList.byText((item) => item.artist)], ["observations", "Beobachtungen", (a, b) => b.observations - a.observations]],
    pageSizes: [25, 50, 100],
    slashSearch: true,
    searchHint: "Artists durchsuchen (/)",
    notice: nextStep,
    head: ["<th>Artist</th>", wideHead("Stufe"), wideHead("Genres"), wideHead("Beobachtet"), wideHead("Manuell")],
    row: (item) => [
      `<td class="text-break"><strong>${esc(item.artist)}</strong>${mobileLine(`${learnBadge(status(item))}<div>${esc(genres(item))}</div>${conflictBadge(item)}`)}</td>`,
      wide(learnBadge(status(item)), "text-nowrap"),
      wide(esc(genres(item))),
      wide(`${esc(fmt(item.observations))}×`, "text-nowrap"),
      wide(conflictBadge(item), "text-nowrap"),
    ],
    actions: (item) => [...(findings?.actions([item.artist]) || []), { id: "artist", icon: "users", label: "Artist-Details" }],
    onAction: (action, item) => (action === "decide" ? findings.open([item.artist])
      : window.ccArtistDetail?.open(item.artist, { onChange: list.load })),
    emptyTitle: "Noch nichts gelernt", emptyText: "Auto Learn hat noch kein Genre beobachtet.",
    extra: settings,
  });
})();
