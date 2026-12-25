# Music Pipeline — Artist- und Titel-Erkennung

[Hauptdokumentation](../MUSIC_PIPELINE.md) · [Index](../INDEX.md)

## Verantwortungsgrenzen
| Komponente | Aufgabe |
|---|---|
| `utils/youtube_parser.py` | YouTube-Titel in Artist, Titel, Features zerlegen |
| `utils/artist_map.py::ArtistNormalizer` | Zeichenketten normalisieren |
| `services/metadata/artist_identity_resolver.py` | Identität bestimmen |
| `services/metadata/artist_processor.py` | Artist-Auswahl in der Pipeline |
| `services/metadata/title_cleaner.py`, `utils/title_cleanup.py` | Titel bereinigen |
| `services/metadata/auto_learn.py` | unbekannte Beziehungen lernen |

## Titel-Zusätze
„(Musikvideo)“, „[Musik Video]“, „| Musikvideo“ und gleichbedeutende Formen werden
entfernt (`utils/title_cleanup.py::strip_musikvideo_marker`). Ohne Klammer oder
Trennzeichen bleibt das Wort Teil des Titels.

Hinweise auf die Tonqualität („BEST QUALITY“, „(HQ Audio)“, „| High Quality“) fallen
in Klammern und am Ende ebenfalls weg (`strip_quality_marker`). Nach einem
Bindestrich bleiben sie stehen, weil „Artist - High Quality“ ein Songtitel sein kann.

## Identitätsauflösung
`ArtistIdentityResolver.resolve()` prüft Rohform und normalisierte Form. Die erste
Stufe mit Treffer gewinnt:

| Rang | `source` | Quelle |
|---|---|---|
| 1 | `artist_override` | `mapping/artist_overrides.json` |
| 2 | `case_preserve` | `mapping/case_preserve.yaml` |
| 3 | `known_artist` | `mapping/known_artists.yaml` |
| 4 | `auto_learned_alias` | `mapping/auto_learned_artist_aliases.json` |
| 5 | `library_identity` | Artist-Ordner der Library |
| 6 | `musicbrainz_mbid` | **nicht implementiert** (`_resolve_mbid`) |
| 7 | `parser` | keine Quelle, `known=False` |

## Lernen von Schreibweisen
`ArtistNormalizer.normalize()` speichert neue Schreibweisen (Akronyme, Präfixe
wie `DJ`) in `mapping/case_preserve.yaml`, sobald zwei verschiedene Songs sie
belegen. Dieselbe Regel gilt für gelernte Aliase und bekannte Artists. Bis dahin
steht die Angabe ohne Wirkung in `mapping/learning_candidates.json`
(`utils/learning_candidates.py`). Zusätze in Klammern machen keinen neuen Song
aus; ein abweichender Wert beginnt die Zählung neu. Außerhalb der
Track-Verarbeitung (`observing()`) wird nichts gelernt. Wird ein Name nur nachgeschlagen oder
verglichen und kann er auch ein Songtitel sein, ist `learn=False` zu übergeben
(`normalize()` und `resolve()`): So bei der Erkennung vertauschter
„Titel - Artist“-Angaben, im Duplikat-Check und beim Vergleich der
MusicBrainz-Suchtreffer.

## Offizielle Schreibweise aus MusicBrainz
Vor dem Zerlegen des Titels sucht `_protect_official_names()` den Song bei
MusicBrainz und übernimmt die Namen der beteiligten Artists („P!nk“, „a-ha“,
„Simon & Garfunkel“ als ein Artist). Übernommen wird nur, was sich allein in
Großschreibung, Akzenten oder Sonderzeichen vom Titel unterscheidet.

| Rang | Quelle |
|---|---|
| 1 | eigene Einträge, `known_artists`, gelernte Aliase, vorhandener Library-Ordner (Tabelle oben) |
| 2 | MusicBrainz |
| 3 | Titel bzw. Kanalname mit den Regeln des `ArtistNormalizer` |

Die Reihenfolge gilt für Tag, Feature-Artists und Zielordner gleichermaßen.

Antwortet MusicBrainz nicht, gilt Rang 3; im Log steht dann „Schreibweise …
nicht geprüft“. Ohne MusicBrainz erhält der Normalizer `!` und `$` an Wörtern,
Großbuchstaben im Wort („MoTrip“) und Initialen („B.I.G.“).

## Gast-Artists
`_complete_feature_artists()` führt die Gäste aus drei Quellen zusammen
(`utils/feature_artists.py`). Der Hauptartist ändert sich dadurch nie.

| Quelle | Regel |
|---|---|
| Titel | „feat.“, „ft.“, „featuring“, in Klammern auch „with“; auch ohne „Artist - “ davor |
| Artist-Liste von YouTube Music | nur, wenn der Hauptartist darin steht |
| MusicBrainz | gleicher Titel und Hauptartist; bei mehreren Fassungen muss jede den Gast nennen |

Gruppen („BHZ“) und Produzenten zählen, wenn die Quelle sie als Artist nennt.
Bleibt schon die erste MusicBrainz-Suche leer, entfällt die Suche nach Gästen.
Ergänzte Namen stehen im Log als „Gast-Artists ergänzt“.

## Namen mit Trennzeichen
`utils/protected_artist_names.py` verhindert, dass ein einzelner Artist an `,`,
`&`, `/`, `+` oder `and` zerlegt wird. Alle Trennstellen nutzen
`split_protected()`.

| Quelle | Regel |
|---|---|
| `artist_overrides.json` | Zielwerte mit Trennzeichen; Schlüssel nur, wenn sie sich bloß durch Kommas unterscheiden |
| Kanalname | gleicht (ohne Satzzeichen) dem Artist-Teil des Titels |
| „- Topic“-Kanal | trägt den Namen und nennt höchstens einen Artist |

Neue Namen trägst du im Control Center unter Artist-Identität ein: Schlüssel ist
der Name kleingeschrieben, Wert die gewünschte Schreibweise.

## Tests
`tests/test_artist_*.py`, `tests/test_youtube_parser*.py`,
`tests/test_feature_artists_from_sources.py`

Historie: [Migration Artist-Identität](../audits/ARTIST_IDENTITY_RESOLUTION_MIGRATION_2026-09-08.md),
[Architektur-Gate](../audits/ARTIST_RESOLUTION_ARCHITECTURE_GATE_2026-09-30.md).
