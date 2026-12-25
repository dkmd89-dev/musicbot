# Artist- und Genre-Workflow: Analyse (2026-12-25)

Status: Analyse abgeschlossen, noch keine Produktionsänderung. Grundlage: `main` @ `aa34202`, 1278 Library-Dateien, alle Mapping-Dateien, Logs und Stichproben aus MusicBrainz. Das heutige Verhalten halten die Tests in `tests/test_artist_genre_hard_cases.py` fest.

## Ergebnis

Die meisten falschen Genres haben eine gemeinsame Ursache: MusicBrainz liefert zu jedem Genre eine Stimmenzahl, der Bot wertet sie nicht aus. Eine einzelne Stimme zählt so viel wie fünfzig. Bei den Artist-Namen gehen Sonderzeichen und offizielle Schreibweisen verloren, und einige Werte werden schon beim ersten Auftreten dauerhaft gelernt.

## Ablauf heute

| Schritt | Quelle und Reihenfolge |
|---|---|
| Name wählen | Playlist-Artist → Titel → Metadaten → Kanal |
| Name bereinigen | `ArtistNormalizer.normalize()`: Zeichenfilter, Trennzeichen, Großschreibung |
| Schreibweise festlegen | `artist_overrides` → `case_preserve` → `known_artists` → gelernte Aliase → Library-Ordner → Parser |
| Genre wählen | `artist_genre.yaml` → gelernt (ab 2 Beobachtungen) → MusicBrainz → Kanal → lokale Regeln und ähnliche Namen → Last.fm (gesperrt) → Gast-Artists |
| Lernen | Genre, Alias, bekannter Artist, Gast-Artist, Schreibweise |

## Befunde

| Nr. | Prio | Befund | Beleg | Fundstelle |
|---|---|---|---|---|
| G1 | P1 | Stimmenzahl wird verworfen. Es gewinnt die Tiefe in der Hierarchie, bei Gleichstand das Alphabet. | Toto: „pagan black metal“ (1 Stimme) schlägt „pop rock“ (9). AC/DC: „Blues Rock“ (12) schlägt „Hard Rock“ (50). | `genre_processor.py::_fetch_genre_from_musicbrainz`, `prioritize_genres` |
| G2 | P1 | Die kuratierten MusicBrainz-Genres kommen nie an: `musicbrainzngs` 0.7.1 verwirft `genre-list`. Genutzt werden nur freie Nutzer-Tags. | Log: 104-mal Artist-Tags, 17-mal Release-Tags, 0-mal Genres. | `musicbrainz_client.py::_fetch_genre_entity_data` |
| G3 | P2 | Ähnliche Namen übernehmen ein fremdes Genre, weil Teiltreffer 90 Punkte erhalten (Schwelle 85). | „Juli“ → Julia Engelmann, „Max“ → Max Giesinger, „Ella“ → Okfella. | `genre_map.py::_find_best_match` |
| G4 | P2 | Aus Gast-Artists oder dem Kanal abgeleitete Genres dürfen gelernt werden. | `auto_learn_disabled` bleibt `False`. | `genre_processor.py::_infer_genre_from_feat_artists`, Kanal-Zweig |
| A1 | P1 | Der Zeichenfilter entfernt Bestandteile des Namens. | „P!nk“ → „Pnk“, „Ke$ha“ → „Keha“, „A$AP Rocky“ → „AAP Rocky“. | `artist_map.py::_compile_patterns` |
| A2 | P2 | Die offizielle Schreibweise geht verloren, wenn kein Eintrag existiert. | „a-ha“ → „A-Ha“, „AnnenMayKantereit“ → „Annenmaykantereit“. | `artist_map.py::_normalize_rest` |
| A3 | P2 | Bands mit „&“ werden ohne Eintrag getrennt. | „Simon & Garfunkel“ → „Simon“ + „Garfunkel“, „Mumford & Sons“ → „Mumford“. | `youtube_parser.py`, `artist_map.py` |
| L1 | P1 | Aliase, bekannte Artists und Schreibweisen gelten nach einer einzigen Beobachtung. Nur Genres haben eine Schwelle. | Entfernte Fehleinträge: „AC/DC → AC“, „Earth Wind & Fire → Earth“. `case_preserve`: 158 Einträge, viele ohne Library-Ordner. | `auto_learn.py::learn_artist`, `artist_map.py::_save_case_preserve_entry` |
| M1 | P3 | Die MusicBrainz-Artist-ID stammt vom ersten genannten Artist, nicht vom Hauptartist. | Eine ID liegt in den Ordnern `makko` und `Toobrokeforfiji`. | `musicbrainz_client.py::_build_metadata` |

## Datenbestand

| Prüfung | Ergebnis |
|---|---|
| Dateien ohne Genre | 19 von 1278 |
| Dateien ohne MusicBrainz-IDs | 582 von 1278 |
| Artists mit mehreren Schreibweisen in den Tags | 18 (z. B. `Sido`/`SIDO`, `KASIMIR1441`/`Kasimir1441`) |
| Ordner weicht von der gepflegten Schreibweise ab | 4: `ACDC`, `Gustav`, `Milleniumkid`, `Montez` |
| Doppelte Artist-Ordner | 0 |
| Gelernte Genres, die G1 vermutlich verfälscht hat | u. a. AC/DC (Blues Rock), Sigur Rós (Ambient), Florence + The Machine (Alternative Rock) |

Korrektur zu einem früheren Eintrag: `REPLEKA`, `FRISO`, `KAYEF` und `TOOLOUDFORTHEROOM` stehen in `artist_overrides.json`, weil sie am 2026-12-25 im Control Center so eingetragen wurden. Das ist kein Lernfehler.

## Vergleich der Genre-Regeln

Stichprobe: 15 Artists mit manuell gepflegtem Genre und MusicBrainz-Genres. Die Stichprobe ist klein, und die manuellen Werte sind teils bewusst gröber als MusicBrainz.

| Regel | Primärgenre stimmt | Primär- oder Sekundärgenre stimmt |
|---|---|---|
| heute | 0 von 15 | 7 von 15 |
| meiste Stimmen, bei Gleichstand das spezifischere Genre | 5 von 15 | 12 von 15 |
| spezifischstes Genre mit mindestens halb so vielen Stimmen wie das stärkste | 3 von 15 | 12 von 15 |

## Vorgeschlagene Pakete

| Paket | Inhalt | Befunde |
|---|---|---|
| 1 Genre-Auswahl | Kuratierte Genres laden, nach Stimmen wählen, Teiltreffer bei ähnlichen Namen ausschließen, abgeleitete Genres nicht lernen | G1–G4 |
| 2 Lernregeln | Aliase, bekannte Artists und Schreibweisen erst nach mehreren Beobachtungen aktivieren | L1 |
| 3 Artist-Namen | Sonderzeichen erhalten, offizielle Schreibweise aus MusicBrainz als Stufe unter den manuellen Einträgen, Bandnamen mit „&“ erkennen, richtige Artist-ID | A1–A3, M1 |
| 4 Bestand | Vorschau, dann Korrektur gelernter Genres, fehlender Genres und abweichender Schreibweisen | Datenbestand |

`artist_genre.yaml` und `artist_overrides.json` bleiben in allen Paketen die höchste Autorität. Gelernte Daten bleiben davon getrennt.
