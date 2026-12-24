// Mapping Checks › known_artists: mapping/known_artists.yaml verwalten.
// Liste bestätigter Artist-Identitäten (nur Namen, kein Zielwert).
// Logik und Schreibzugriffe: artist_mapping_common.js.
window.initArtistMappingPage({
  area: "known-artists",
  title: "Known Artists",
  hasValue: false,
  nameLabel: "Artist",
  nameHint: "Originalschreibweise wird unverändert gespeichert. Duplikate werden ohne Groß-/Kleinschreibung und Akzente erkannt.",
  restartNote: "known_artists.yaml wird auch von der Auto-Learn-Pipeline ergänzt.",
  warnings: {
    also_override_key: "Name ist auch Schlüssel in artist_overrides.json (Override hat Vorrang)",
  },
  hints: ["also_override_key"],
  pillLabels: { also_override_key: "Auch Override" },
  relevantFinding: () => false,
});
