// Mapping Checks › artist_overrides: mapping/artist_overrides.json verwalten.
// Manuelle, autoritative Zuordnung Rohname → kanonischer Artist (höchste Priorität
// der Artist-Erkennung). Logik und Schreibzugriffe: artist_mapping_common.js.
window.initArtistMappingPage({
  area: "overrides",
  title: "Artist Overrides",
  nameLabel: "Rohname (Schlüssel)",
  valueLabel: "Kanonischer Artist",
  nameHint: "Wird so gespeichert, wie eingegeben (nur getrimmt). Der Bot vergleicht ohne Groß-/Kleinschreibung und Akzente.",
  restartNote: "Overrides wirken zur Laufzeit direkt auf die Artist-Erkennung.",
  warnings: {
    case_preserve_differs: "case_preserve.yaml enthält denselben Schlüssel mit anderer Schreibweise",
  },
  peer: { warning: "case_preserve_differs", area: "case-preserve", filename: "case_preserve.yaml", label: "Schreibweise" },
  pillLabels: { case_preserve_differs: "Widerspruch" },
  relevantFinding: (finding) => finding.check === "case_preserve_vs_overrides",
});
