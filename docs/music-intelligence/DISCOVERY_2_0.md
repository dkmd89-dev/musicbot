# Discovery 2.0 — Zielarchitektur und Fahrplan

**Status:** Phase 1 bis 6 umgesetzt (2026-12-27).
Das aktuelle Verhalten beschreibt [Music Intelligence](../MUSIC_INTELLIGENCE.md); dieses Dokument
enthält Bestand, Zielbild und Reihenfolge.

## 1. Bestand

| Baustein | Vorhanden | Verwendung in Discovery 2.0 |
|---|---|---|
| `catalog.py` | Songs aus Navidrome, Verlauf, Plays je Track | Grundlage, Zuordnung in Phase 1 verbessert |
| `discovery.py` | Künstlerprofile, Ähnlichkeit, neue Künstler, Wiederentdecken | bleibt die einzige Empfehlungslogik, wird erweitert |
| `playlists.py`, `/playlists/preview`, `/playlists/plan`, `/playlists/save` | Regeln, Vorschau, neu anlegen, ergänzen und ersetzen | seit Phase 5 Ziel aller Discovery-Playlists |
| `services/bpm/reference_text.py` | zerlegt Titel in Basistitel, Version, Gäste | Zuordnung und Versionserkennung |
| `navidrome_player.js` | Player mit Warteschlange | seit Phase 4 auch auf `/discover`; kein zweiter Player |
| `/api/v1/navidrome/cover/{id}` | Cover | Cover-Reihen |
| `/discover` | drei Reiter, Zustand in der Adresse | bleibt der Rahmen (seit 2026-12-27: Entdecken, Playlists, Sammlung) |
| `discovery_state.py` | Merkliste und Verlauf je Nutzer | seit Phase 3 |
| `releases.py`, `/new-releases` | Neue Veröffentlichungen der Künstler aus der Library | seit Phase 6, Quelle MusicBrainz |

### Datenlage (nur lesend gemessen, 2026-12-26)

| Datenquelle | Aussage |
|---|---|
| Verlauf | alle Einträge haben ID, Artist, Titel und Dauer; IDs veralten, wenn Dateien neu angelegt werden |
| Navidrome-Zähler | gehört dem eingerichteten Konto, ohne Datum je Play |
| Herzen, Bewertungen | gehören dem eingerichteten Konto, gelten nicht für andere Nutzer |
| BPM | fast vollständig, als ergänzendes Signal geeignet |
| Genres | vollständig; „Hip Hop“ und „Deutschrap“ sind für sich allein kein Signal |

## 2. Zielarchitektur

```text
Navidrome ─┐                    ┌─ discovery.py       Künstler, Wiederentdecken
Verlauf ───┼─ catalog.py ───────┼─ track_picks.py     Für dich, Noch nicht gehört, ähnliche Tracks
Mapping ───┘  play_matching.py  └─ playlists.py       Vorschau, Speichern
                                        │
             discovery_state.py ────────┤  Interaktionen, getrennt vom Verlauf
                                        ▼
             routers/music_intelligence.py → /discover
```

**Informationsarchitektur**

| Bereich | Inhalt | Phase |
|---|---|---|
| Für dich, Noch nicht gehört | Tracks der Library mit Gründen, Zeitraum 7/30/90 Tage | 2 |
| Wiederentdecken, Neue Künstler, Ähnliche Künstler | bestehend, Zeitraum für Wiederentdecken | 2 |
| Startseite mit Banner, Künstlerspalte, Merkliste und Verlauf | siehe Abschnitt 5 | 3 |
| Seitenpanel mit ähnlichen Tracks, Player, Künstlergruppen | siehe Abschnitt 6 | 4 |
| Auswahl als Playlist, mehrere Künstler, Genre | Vorschau und Speichern bestehen | 5 |
| Neue Musik, externe Quellen | nur nach eigener Freigabe | 6 |

**Datenmodell für Status und Verlauf:** siehe Abschnitt 5. Plays stehen nie darin: Die Quelle für
Wiedergaben bleibt allein der Hörverlauf.

**API-Konzept**

| Endpunkt | Phase | Zustand |
|---|---|---|
| `GET …/discovery?days=7\|30\|90` | 2 | umgesetzt, Felder nur ergänzt |
| `GET`/`PUT …/discovery/state`, `POST …/discovery/events` | 3 | umgesetzt |
| `GET …/new-releases`, `POST …/new-releases/refresh` | 6 | umgesetzt |
| `GET …/similar-tracks?track=`, `GET …/similar-artists?artist=A&artist=B` | 4 | umgesetzt |
| `POST …/playlists/save` mit `mode=create\|append\|replace` | 5 | geplant |
| `GET …/releases` | 6 | geplant, Quelle offen |

**Regeln für alle Phasen**

- Eine Empfehlungslogik, eine Hörstatistik. Discovery liest den Verlauf und schreibt ihn nie.
- Gründe nennen nur Signale, die in die Reihenfolge eingehen. Keine Match-Prozente.
- Mehrdeutige Plays werden nicht zugeordnet, mehrdeutige Versionen nicht ausgeschlossen.
- Health-Score, BPM-Confidence und Tageszeit sind keine Filter. Die Genre-Hierarchie ist höchstens ein
  schwacher Ersatz, wenn andere Signale fehlen.
- Playlists werden nur nach Bestätigung ersetzt oder ergänzt. Keine automatischen Downloads.
- Navidrome nicht erreichbar: 502 mit „Erneut versuchen“. Fehlender Verlauf: Hinweis und leere Bereiche.
- Zugriff ab Rolle USER, jeder sieht nur Empfehlungen aus seinem eigenen Verlauf.

## 3. Aufgaben Phase 1 und 2

| Nr. | Aufgabe | Dateien | Abhängig von | Tests und Abnahme | Risiko |
|---|---|---|---|---|---|
| 1.1 | Mobiles Menü bricht auf niedrigen Bildschirmen nicht mehr in eine zweite Spalte um | `static/common.css` | — | Browser: rechter Rand des geschlossenen Menüs ≤ 0 bei 660 bis 900 px Höhe | betrifft alle Seiten |
| 1.2 | Plays zuordnen: ID, dann Artist und Titel, dann Hauptartist, Basistitel und Version | `play_matching.py`, `catalog.py` | — | `test_music_intelligence_play_matching.py`; mehrdeutig bleibt offen, Verlauf unverändert | Play-Zahlen in Playlists und Artist-Profil ändern sich mit |
| 1.3 | Schon gehörte Versionen erkennen | `play_matching.py` | 1.2 | Instrumental ja; gleicher Titel mit anderer Länge, „Intro“ und anderer Artist nein | falscher Ausschluss |
| 1.4 | Herzen und Bewertungen nur für das eigene Konto | `catalog.py` | — | anderes Konto bekommt keine Herz-Gründe | — |
| 2.1 | „Für dich“ und „Noch nicht gehört“ mit Gründen | `track_picks.py`, `discovery.py` | 1.2 bis 1.4 | `test_music_intelligence_track_picks.py`; Zahlen in den Gründen stimmen | ein Artist dominiert: begrenzt je Artist |
| 2.2 | Zeitraum 7/30/90 Tage | `discovery.py`, Router, Schema | 2.1 | andere Zeiträume ergeben andere Daten, andere Werte 422 | — |
| 2.3 | Oberfläche mit Cover-Reihen, Laden, Leer und Fehler | `_discover_recommendations.html`, `discovery.js`, `discover.js`, `common.css` | 2.2 | node-Tests und Browser bei 1440, 768, 390 und 360 px | Cover laden langsam: `loading="lazy"` |

## 4. Ergebnis Phase 1 und 2 (gemessen 2026-12-26, nur lesend)

| Messwert | Vorher | Nachher |
|---|---|---|
| Plays mit zugeordnetem Track | 4.075 von 6.035 | 4.743 von 6.035 |
| Plays ohne Track in der Library | 1.960 | 1.292, mehrdeutig 0 |
| ungehörte Tracks | 495 | 477, davon 9 wegen schon gehörter Version entfernt |

Kontrolle im Rückblick: Von den Vorschlägen „Für dich“ liefen 6,1 % in den folgenden 14 Tagen,
bei zufälliger Auswahl 2,9 %; bei „Noch nicht gehört“ 4,0 % gegen 2,2 % (21 Stichtage, ohne
Herzen und Bewertungen). Die Zahl ordnet die Größe ein, sie ist kein Beleg für einzelne Titel.

**Grenzen**

- Eine geänderte Zuordnung wirkt auf Play-Zahlen in Smart Playlists und Artist-Profilen.
- `/statistics` zählt weiter nach dem aufgezeichneten Titel.
- Zeigt eine ID inzwischen auf einen anders benannten Titel, gilt die ID.
- Dieselben Daten ergeben dieselben Vorschläge. Abwechslung bringen der Tagesvorschlag und „Nicht interessiert“.

## 5. Phase 3: Startseite, Merkliste und Verlauf

### Bestand vor Phase 3

| Bereich | Gefunden | Folge |
|---|---|---|
| Phasenzuordnung | 3a bis 3c entsprechen Phase 3 des Gesamtauftrags | kein Widerspruch |
| Technik | FastAPI, Jinja2, Vanilla JS (im Auftrag steht Flask) | bestehende Schichten |
| `STATUS.md`, `TECHNISCHER_PROJEKTSTATUS.md` | gibt es nicht | Stand steht hier, im Findings-Index und in der Baseline |
| Speichern | `utils/file_lock.py`, `utils/atomic_file.py` | wiederverwendet |
| Abspielen | nur auf `/navidrome`, Titelseite `#/song/<id>` | „Anhören“ verlinkt dorthin |
| Empfehlungen für Alben und Genres | gibt es nicht | kein Bereich, keine Platzhalter |
| Playlist speichern | `POST …/playlists/save` | vermerkt übernommene Empfehlungen |

### Datenquellen

| Signal | Vorhanden | Quelle |
|---|---|---|
| Plays | ja | Hörverlauf je Nutzer, Navidrome-Zähler nur für das eigene Konto |
| Herzen, Bewertungen | ja | Navidrome, nur für das eigene Konto |
| Genres, BPM | ja | Track-Tags und `artist_genre.yaml` |
| Artist, Album | ja | Navidrome |
| Gemeinsame Hörer, externe Dienste | nicht verwendet | — |

### Funktionen

| Funktion | Status |
|---|---|
| Für dich, Noch nicht gehört | ERWEITERT: Menü, Status, Link zum Anhören |
| Neue Künstler, Künstler nach deinem Geschmack, Wiederentdecken, Ähnliche Künstler | ERWEITERT: kompakte Zeilen, Details im Panel |
| Banner mit Tagesvorschlag | NEU IMPLEMENTIERT |
| Künstler für dich entdecken | NEU IMPLEMENTIERT: fasst die beiden Künstlerlisten zusammen |
| Für später, Nicht interessiert, Bereits entdeckt | NEU IMPLEMENTIERT |
| In Playlist übernommen | NEU IMPLEMENTIERT, setzt der Server beim Speichern |
| Merkliste und Verlauf | NEU IMPLEMENTIERT |
| Player auf Discover, ähnliche Tracks, erweiterte Ähnlichkeit | seit Phase 4, siehe Abschnitt 6 |
| Playlist-Workflows aus Discovery | seit Phase 5, siehe Abschnitt 7 |
| Neue Veröffentlichungen | seit Phase 6, siehe Abschnitt 8 |

### Statusmodell

Eine Datei je Nutzer: `data/discovery_state/<Nutzer-ID>.json`.

| Feld | Inhalt |
|---|---|
| `schema_version`, `user_id` | Format 1; ein neueres Format wird nie überschrieben |
| `recommendations` | aktueller Status je Empfehlung: `later`, `not_interested`, `discovered`, `in_playlist` |
| `events` | Verlauf: `shown`, `viewed`, jede Statusänderung, `reopened` |
| `daily` | Tagesvorschläge der letzten 14 Tage samt Gründen |

- Der Schlüssel ist Artist und Titel, denn Navidrome-IDs ändern sich, wenn eine Datei neu angelegt wird.
- `shown` und `viewed` zählen je Empfehlung und Tag einmal. Es bleiben höchstens 2.000 Anzeigen und
  getrennt davon 2.000 übrige Ereignisse, damit Anzeigen keine Entscheidungen verdrängen.
- Geschrieben wird atomar und unter einer Dateisperre. Eine beschädigte Datei bleibt beim Lesen
  unverändert; vor dem nächsten Schreiben wird sie als `*.corrupt-<Zeit>` beiseitegelegt.

### Wirkung auf Empfehlungen

| Status | Wirkung |
|---|---|
| `not_interested` | entfällt überall in Discover; bei Tracks jede Version, bei Artists auch deren Titel. Andere Vorschläge rücken nach |
| `later`, `discovered` | bleibt in den Vorschlägen und trägt eine Kennzeichnung |
| `in_playlist` | wie `discovered`; nur für Tracks, die empfohlen wurden, und nie über einen eigenen Status hinweg |

Artist Intelligence und Smart Playlists filtern nicht nach Status: Das eine ist eine Analyse, das andere
folgt den eingestellten Regeln.

**Tagesvorschlag:** der beste Titel aus „Für dich“, der in den letzten 14 Tagen nicht im Banner war. Er bleibt
den Tag über gleich, auch bei anderem Zeitraum. Nach „Nicht interessiert“ kommt sofort der nächste.

### Prüfung (2026-12-26)

| Prüfung | Ergebnis |
|---|---|
| Bedienung im Browser (Menü, Status, Rückgängig, Panel, Merkliste, Banner) bei 1440 und 390 px | 39 von 39 |
| Aufbau im Browser bei 1440, 1200, 768, 390 und 360 px | 30 von 30, keine JavaScript-Fehler |
| Drei Prozesse schreiben gleichzeitig | kein Eintrag verloren |
| Hörverlauf | unverändert bis auf neue Plays des laufenden Bots |

**Grenzen**

- „Bereits entdeckt“ entsteht nur durch eine Aktion, nicht aus Plays.
- Eine Merkung ohne Track in der Library bleibt sichtbar, lässt sich aber nicht zurücksetzen.
- Genre- und Tempofilter unter „Alle anzeigen“ sind nicht enthalten.

### Phase 3a – UI-Feinschliff umgesetzt (2026-12-26)

Nur Darstellung. Auswahl, Reihenfolge, Statusregeln und Speicherformat sind unverändert.

| Bereich | Jetzt | Status |
|---|---|---|
| Abschnitte | offen, Abstand statt Rahmen; Erklärung hinter dem Info-Symbol (Maus, Antippen, Tastatur) | ERWEITERT |
| Track-Karte | Cover mit Play und Menü, Titel, Künstler; alle Gründe im Detailpanel | ERWEITERT |
| Künstler-Karte | rundes Bild, Name, eine Angabe („3 ungehörte Tracks“, „10 Tracks · 86 Plays“, „3 gemeinsame Genres“) | ERWEITERT |
| Wiederentdecken | nur Künstler, Zeile mit „40 Plays · zuletzt vor 7 Wochen“ | ERWEITERT |
| Play-Knopf | mit Maus beim Überfahren, ohne Maus immer sichtbar; öffnet die Titelseite in Navidrome | ERWEITERT |
| Banner | Türkis-Verlauf ohne Rahmen, Cover zum Text hin ausgeblendet, „Warum?“ als leiser Knopf | ERWEITERT |
| Navigation | Marken mit aktivem Abschnitt; Auslaufen am rechten Rand nur, wenn dort noch etwas kommt | ERWEITERT |
| Zeitraum 7/30/90 | eigene Segmentleiste, getrennt von den Marken | ERWEITERT |
| Schlanke Startseite (2026-12-27) | ersetzt die Sprungmarken: vier große Einstiege, die übrigen Abschnitte als Ansichten `&view=`; Auswahl und Reihenfolge unverändert | ERWEITERT |
| Laden | Platzhalter in Bannergröße, die Seite springt nicht | NEU IMPLEMENTIERT |
| Direktes Abspielen auf Discover | — | seit Phase 4, siehe Abschnitt 6 |

**Neue Zahlen vom Server.** Die Oberfläche liest keine Zahl aus einem Begründungssatz.

| Feld | Bedeutung |
|---|---|
| `shared_genres` | alle gemeinsamen Genres zweier Künstler; der Satz nennt höchstens vier |
| `unheard_tracks` | nie abgespielte eigene Titel des Künstlers |
| `matching_genres` | Genres des Titels, die im Zeitraum oft liefen, ohne sehr verbreitete wie „Hip Hop“ |

Fehlt eine Zahl oder ist sie 0, zeigt die Karte BPM und Plays oder nichts. Der Tagesvorschlag wird mit
seinen Angaben gespeichert; ein vor diesem Stand gespeicherter erscheint an seinem Tag ohne die Genre-Zahl.

**Bekannt eingeschränkt:** Der Banner nutzt einen festen Verlauf, eine Farbe aus dem Cover wird nicht
berechnet. Empfehlungen für Alben gibt es nicht, daher auch keine Album-Karten.

### Phase 3a.1 – Datenkorrektheit und Bedeutung (2026-12-26)

**Kennzahl „X/Y neu“.** Zähler waren die eigenen Titel eines Künstlers ohne einen einzigen Play, Nenner alle
seine eigenen Titel in der Library. Beide zählen dieselben Titel, unabhängig vom gewählten Zeitraum; Gastauftritte
zählen nicht mit. Der Zähler kann deshalb nicht größer sein als der Nenner. Nachgerechnet mit echten Daten
für 7, 30 und 90 Tage: kein einziger Fall. Falsch war die Darstellung:

| Problem | Jetzt |
|---|---|
| „neu“ klingt nach neu erschienen, gemeint war „noch nie gehört“ | „16 ungehörte Tracks“ |
| Der Bruch ist auf kleinen Karten leicht falsch zu lesen | nur die Anzahl; „16 von 16 Tracks noch nicht gehört“ steht im Panel |
| Panel nannte „Plays: 10“ neben „16 von 16 nicht gehört“, weil Plays auch Gastauftritte zählen | „Plays, auch als Gast“ |
| Eine unmögliche oder fehlende Angabe | wird nicht gezeigt und nicht gekappt, die Karte zeigt BPM und Plays |

**Bedeutung in der Oberfläche**

| Bereich | Regel | Status |
|---|---|---|
| Genres | überall „gemeinsame Genres“: bei Künstlern mit dem Vergleichskünstler, im Banner mit dem, was du gerade hörst | ERWEITERT |
| Künstler ohne Foto | Anfangsbuchstabe. Navidrome liefert für sie ein Standardbild (Stern) wie ein echtes aus; der Cover-Endpunkt lässt es mit `placeholder=false` weg | NEU IMPLEMENTIERT |
| Karten | keine Hinweise und Symbole mehr je Kachel, der kurze Grund steht nur im Banner | ERWEITERT |
| Menü (⋮) | auf dem Cover; mit Maus beim Überfahren und bei Fokus, sonst immer sichtbar | ERWEITERT |
| Panel | Entdecken, Für später, Nicht interessiert in einer Zeile, schmal in zwei; beim Speichern gesperrt | ERWEITERT |
| „Bereits entdeckt“ | im Panel ein Status neben dem Namen, keine Aktion; gesetzt und zurückgenommen wird er im Menü | ERWEITERT |
| Wiederentdecken | nur Künstler | ERWEITERT |

**Grenzen**

- Das Standardbild wird an seinem Inhalt erkannt. Liefert eine neue Navidrome-Version ein anderes, erscheint es wieder,
  bis `_ARTIST_PLACEHOLDER_SHA256` in `navidrome_api.py` angepasst ist. Seiten außerhalb von Discover zeigen es weiterhin.
- Vergessene Einzeltitel standen in keinem Bereich; seit Phase 4 können sie in „Für dich“ erscheinen.

### Phase 3a.2 – Panel-Feinschliff (2026-12-26)

| Punkt | Umsetzung | Status |
|---|---|---|
| Panel-Aktionen | kompakterer Innenabstand, damit „Nicht interessiert“ auch bei 320 px und vergrößerter Schrift in eine Zeile passt | ERWEITERT |
| „Bereits entdeckt“ | neutrales graues Badge statt grün, im Panel und auf den Karten; nicht klickbar | ERWEITERT |

## 6. Phase 4: Künstler und Player (2026-12-26)

### Entscheidungen

| Frage | Entscheidung | Grund |
|---|---|---|
| Player auf allen Seiten? | nein, auf `/navidrome` und `/discover` | [UI-Standard](../control-center/UI_STANDARD.md) §15 schließt eine Leiste in der gemeinsamen Hülle aus |
| Play-Knopf | spielt sofort; die Titelseite steht im Menü als „In Navidrome öffnen“ | im Bestand vorhandener Player |
| Vergessene Einzeltitel | nehmen an „Für dich“ teil | „Wiederentdecken“ zeigt nur Künstler |

### Funktionen

| Funktion | Verhalten | Status |
|---|---|---|
| Abspielen | Der angeklickte Titel beginnt, seine Reihe wird zur Warteschlange. Banner, Panel und Sammlung spielen nur den einen Titel. Derselbe Knopf hält an | NEU IMPLEMENTIERT |
| Menü eines Titels | „Als Nächstes spielen“, „Zur Warteschlange“ | NEU IMPLEMENTIERT |
| Ähnliche Titel | im Detailpanel jedes Titels und über das Funkeln-Symbol im Player zum laufenden Titel | NEU IMPLEMENTIERT |
| Titelsuche | Suchfeld über den Empfehlungen, ab zwei Zeichen, Titel oder Künstler, bis zu 100 Treffer (`discover_search.js`); ein Treffer öffnet dasselbe Panel, auch ohne Empfehlung. Treffer zählen nicht als gezeigte Empfehlung | NEU IMPLEMENTIERT (2026-12-27) |
| Auswahl nach Klang | mit eingerichtetem AudioMuse im Detailpanel wählbar, siehe [Hybrid Discovery](HYBRID_DISCOVERY_BLUEPRINT_1_0.md) | seit 2026-12-27 |
| Ähnliche Künstler | bis zu fünf auswählen; ab zwei zählen nur Künstler, die zu mindestens zweien passen | ERWEITERT |
| Verbreitete Genres | „Hip Hop“ oder „Deutschrap“ allein macht Künstler nicht mehr ähnlich | ERWEITERT |

### Regeln

- **Ähnliche Titel** (`similar_tracks()`, Auswahl „Genre und Tempo“): 60 % gemeinsame Genres (seltene zählen mehr), 25 % Tempo, 15 % Künstler.
  Voraussetzung ist ein nicht sehr verbreitetes gemeinsames Genre oder ein gemeinsamer Künstler; Tempo allein genügt nicht.
  Höchstens zwei je Künstler, keine andere Version desselben Titels, nichts Abgelehntes.
- **Verbreitet** ist ein Genre, das mehr als ein Drittel der Künstler hat, ab zehn Künstlern in der Library
  (`broad_genres()`). Die Regel gilt überall, wo Künstlerähnlichkeit zählt, auch für `similar_to` in Smart Playlists.
- **Künstlergruppe** (`similar_to_group()`): Reihenfolge nach dem Mittel über alle gewählten Künstler.
- Die Wiedergabe läuft beim Wechsel der Reiter weiter. Ein Seitenwechsel hält sie an, Titel und Position bleiben erhalten.
- Gezählt wird eine Wiedergabe wie auf `/navidrome` (Scrobble über das eingerichtete Konto). Discovery schreibt den Hörverlauf nicht.

### Messung (nur lesend, 1.370 Titel)

| Messwert | Ergebnis |
|---|---|
| Künstlerpaare, die nur über sehr verbreitete Genres ähnlich waren | 84 von 1.231, jetzt 0 |
| Künstler ohne ähnlichen Künstler | 10 von 144, vorher 6 |
| „Für dich“ bei 7 und 90 Tagen | unverändert |
| „Für dich“ bei 30 Tagen | 2 von 18 Titeln anders, beide neuen sind vergessene Einzeltitel |
| Titel mit vollen 12 ähnlichen Titeln | 110 von 120 geprüften, einer ohne Treffer |

**Grenzen**

- Doppeltes oder halbes Tempo (70 zu 140 BPM) gilt nicht als ähnlich.
- Stücke unter 45 Sekunden (Skits, Interludes) fehlen bei den ähnlichen Titeln. Als Ausgangstitel gehen sie.
- Vergessene Einzeltitel erscheinen nur, wenn sie zum Geschmack des Zeitraums passen, höchstens zwei je Künstler.

## 7. Phase 5: Discovery-Playlists (2026-12-27)

Alle Wege führen in die Vorschau von „Smart Playlists“. Gespeichert wird nur dort und nur nach einer Rückfrage.

| Funktion | Verhalten | Status |
|---|---|---|
| Empfehlungsreihe | „Als Playlist“ an „Für dich“, „Noch nicht gehört“ und den ähnlichen Titeln nimmt die ganze Reihe, auch eingeklappte Titel; beim Klangverlauf steht der Ausgangstitel davor | NEU IMPLEMENTIERT |
| Einzelne Titel | Menü „Für Playlist auswählen“; der Knopf „Auswahl“ zeigt die Anzahl und öffnet die Vorschau | NEU IMPLEMENTIERT |
| Künstlergruppe | „Playlist mit diesen Künstlern“ übernimmt die gewählten Künstler und ihre gemeinsamen Treffer, höchstens vier Titel je Künstler | NEU IMPLEMENTIERT |
| Genre entdecken | bis zu sieben prägende Genres des Zeitraums mit der Zahl nie gespielter Titel; ein Klick stellt sie zusammen | NEU IMPLEMENTIERT |
| Bestehende Playlist ergänzen | Songs kommen ans Ende, der Rest bleibt unverändert | NEU IMPLEMENTIERT |
| Vorschau | entfernen, neue und schon enthaltene Titel vor dem Speichern | ERWEITERT |

### Regeln

- **Neu, ergänzen, ersetzen** steht im Ziel, auf dem Knopf und in der Rückfrage. Neuer Inhalt beginnt immer als neue
  Playlist, nie mit dem zuletzt eingestellten Ziel.
- **Schon enthalten** ist ein Titel auch dann, wenn Künstler und Titel aus einer anderen Datei übereinstimmen. Er wird
  beim Ergänzen ausgelassen, außer der Nutzer verlangt ihn ausdrücklich.
- **Zwischenzeitlich geändert:** Weicht Navidromes Änderungszeitpunkt vom angezeigten Stand ab, wird nichts geschrieben
  (409 `PLAYLIST_CHANGED`).
- **Automatisch erzeugte Playlists** (`.nsp`) baut Navidrome selbst neu auf. Sie sind kein Ziel, der Server lehnt sie ab.
- Nichts verschwindet ungefragt: weder von Hand gesammelte Titel durch eine andere Vorschau, noch eine Vorschau aus
  Regeln durch eine Titelauswahl, noch entfernte Titel durch eine neue Vorschau. Eine verspätete Vorschau-Antwort wird
  verworfen. All das liegt nur in der geöffneten Seite; Neuladen verwirft es.
- „Genre entdecken“ lässt sehr verbreitete Genres aus, wie die Empfehlungen.

**Grenzen**

- Zwischen der letzten Prüfung und dem Schreiben bleibt ein kurzer Moment; Navidrome bietet keine Sperre an.
- Ersetzen lässt sich nicht rückgängig machen.
- Playlists gehören dem eingerichteten Navidrome-Konto.
- Neue Veröffentlichungen sammelt die Merkliste, siehe Abschnitt 8.

## 8. Phase 6: Neue Musik (2026-12-27)

Der Bereich „Neue Musik“ zeigt Alben, EPs und Singles der eigenen Künstler, die
in der Library fehlen: erschienen in den letzten 180 Tagen oder angekündigt.

### Entscheidungen

| Frage | Entscheidung | Grund |
|---|---|---|
| Quelle | MusicBrainz | schon eingebunden, kein neuer Dienst und kein neuer Schlüssel |
| Last.fm „ähnliche Künstler“ | nicht umgesetzt | der vorhandene Zugang antwortet mit Fehler 33 „Pro Required“ |
| Veröffentlichungen fremder, ähnlicher Künstler | nicht umgesetzt | ohne externe Ähnlichkeit gäbe es dafür keine belegte Grundlage |
| Filter | Künstler (oft gehört, mit Herz, vorgemerkt) und Art (Alben und EPs, Singles) | Genre und BPM stehen bei MusicBrainz nicht; für die Library filtern Smart Playlists danach |
| Download | keiner | „Suchen“ öffnet YouTube Music, den Link fügt der Nutzer selbst unter Downloads ein |
| Sammlung | Merkliste | „Für später“ gilt auch für Veröffentlichungen; eine Playlist kann nur vorhandene Titel enthalten |

### Ablauf

1. `GET /new-releases` liefert nur den abgelegten Stand aus `new_releases.json` im
   Datenordner, ohne Anfrage nach außen.
2. Ist er älter als 24 Stunden, stößt die Seite `POST /new-releases/refresh` an.
   Die alte Liste bleibt dabei stehen. „Jetzt prüfen“ tut dasselbe.
3. Die Künstler-Kennungen kommen aus den Tags über Navidrome (`getArtists`), je 25
   gehen in eine Anfrage. An MusicBrainz gehen nur diese Kennungen und der Zeitraum.

### Regeln

- Höchstens eine Prüfung in zehn Minuten, auch nach einem Fehlschlag. Nach zwei
  unbeantworteten Anfragen endet sie; für nicht beantwortete Künstler bleibt der alte
  Stand, und die Seite sagt, dass nicht alle geprüft wurden. Die nächste Prüfung fragt
  nur nach ihnen. MusicBrainz lehnt zeitweise viele Anfragen ab (503), dann füllt sich
  die Liste über mehrere Prüfungen.
- Eine Veröffentlichung zählt nur, wenn neben der Kennung auch der Name passt. In den
  Tags stehen falsche Kennungen (etwa führt die von „01099“ zu „Paul“).
- Künstler ohne Kennung fehlen; die Seite nennt ihre Zahl (93 von 139 haben eine).
- Ohne vollständiges Datum, als Zusammenstellung, DJ-Mix, Demo oder Gesprochenes
  erscheint nichts. Live und Remix werden im Panel benannt.
- Je Anfrage kommen höchstens 100 Treffer; gemessen wurden bis zu 48.
- „In der Library“: gleicher Künstler und Albumname, bei Singles auch gleicher Titel.
  Andere Versionen gelten als andere Titel.
- Eine abgelehnte Veröffentlichung sperrt weder den Künstler noch einen Titel der Library.
- Herzen zählen nur beim eingerichteten Navidrome-Konto.
- Eine ältere Fassung des Programms kennt gemerkte Veröffentlichungen nicht und hält
  diese Einträge für beschädigt. Nach einem Rückschritt also nichts auf der Merkliste ändern.

## 9. Offene Entscheidungen

| Punkt | Phase |
|---|---|
| Last.fm „ähnliche Künstler“: nur mit kostenpflichtigem Zugang | offen |

## Zugehörige Dokumentationen

[Music Intelligence](../MUSIC_INTELLIGENCE.md) · [UI-Standard](../control-center/UI_STANDARD.md) ·
[Findings-Index](../FINDINGS_INDEX.md) · [Index](../INDEX.md)
