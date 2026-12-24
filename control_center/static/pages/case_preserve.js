// Mapping Checks › case_preserve: mapping/case_preserve.yaml verwalten.
// Schlüssel (kleingeschrieben) → gewünschte Schreibweise. Schreibweisen werden
// nie verändert; Schlüssel mit Großbuchstaben lehnt das Backend ab.
// Logik und Schreibzugriffe: artist_mapping_common.js.
window.initArtistMappingPage({
  area: "case-preserve",
  title: "Case Preserve",
  nameLabel: "Schlüssel (kleingeschrieben)",
  valueLabel: "Schreibweise",
  nameHint: "Muss kleingeschrieben sein; die gewünschte Schreibweise steht im Feld darunter und bleibt exakt erhalten.",
  restartNote: "case_preserve.yaml wird auch vom Bot beim Normalisieren ergänzt.",
  warnings: {
    overrides_differs: "artist_overrides.json enthält denselben Schlüssel mit anderem Ziel",
    solo_group: "Solo-Name wird auf einen Gruppennamen abgebildet",
  },
  pillLabels: { overrides_differs: "Widerspruch", solo_group: "Solo → Gruppe" },
  peer: { warning: "overrides_differs", area: "overrides", filename: "artist_overrides.json", label: "Override" },
  relevantFinding: () => false,
});
