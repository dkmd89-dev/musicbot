# Discovery 2.0 — Zielarchitektur und Fahrplan

**Status:** Phase 1 und 2 umgesetzt (2026-12-26), Phase 3 bis 6 geplant und **noch nicht freigegeben**.
Das aktuelle Verhalten beschreibt [Music Intelligence](../MUSIC_INTELLIGENCE.md); dieses Dokument
enthält Bestand, Zielbild und Reihenfolge.

## 1. Bestand

| Baustein | Vorhanden | Verwendung in Discovery 2.0 |
|---|---|---|
| `catalog.py` | Songs aus Navidrome, Verlauf, Plays je Track | Grundlage, Zuordnung in Phase 1 verbessert |
| `discovery.py` | Künstlerprofile, Ähnlichkeit, neue Künstler, Wiederentdecken | bleibt die einzige Empfehlungslogik, wird erweitert |
| `playlists.py`, `/playlists/preview`, `/playlists/save` | Regeln, Vorschau, neu anlegen und ersetzen | Phase 5; „ergänzen“ fehlt |
| `services/bpm/reference_text.py` | zerlegt Titel in Basistitel, Version, Gäste | Zuordnung und Versionserkennung |
| `navidrome_player.js` | Player mit Warteschlange, nur auf `/navidrome` | Phase 4; kein zweiter Player |
| `/api/v1/navidrome/cover/{id}` | Cover | Cover-Reihen |
| `/discover` | drei Reiter, Zustand in der Adresse | bleibt der Rahmen |
| Speicher für „Für später“ / „Nicht interessiert“ | fehlt | Phase 3 |
| Quelle für neue Veröffentlichungen | fehlt | Phase 6, braucht Entscheidung |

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
Verlauf ───┼─ catalog.py ───────┼─ track_picks.py     Für dich, Noch nicht gehört
Mapping ───┘  play_matching.py  └─ playlists.py       Vorschau, Speichern
                                        │
             discovery_state (Phase 3) ─┤  Interaktionen, getrennt vom Verlauf
                                        ▼
             routers/music_intelligence.py → /discover
```

**Informationsarchitektur**

| Bereich | Inhalt | Phase |
|---|---|---|
| Für dich, Noch nicht gehört | Tracks der Library mit Gründen, Zeitraum 7/30/90 Tage | 2 |
| Wiederentdecken, Neue Künstler, Ähnliche Künstler | bestehend, Zeitraum für Wiederentdecken | 2 |
| Startseite mit Banner, „Alle anzeigen“ mit Genre- und Tempofilter | Prototyp liegt vor | 3 |
| Seitenpanel mit ähnlichen Tracks, Player | vorhandener Player wird seitenübergreifend nutzbar | 4 |
| Auswahl als Playlist, mehrere Künstler, Genre | Vorschau und Speichern bestehen | 5 |
| Neue Musik, externe Quellen | nur nach eigener Freigabe | 6 |

**Datenmodell für Phase 3 (Entwurf):** ein Eintrag je Navidrome-Nutzer und Track mit Status
(`later`, `dismissed`, `in_playlist`, `discovered`) und Zeitpunkt, dazu ein begrenztes Ereignisprotokoll.
Schlüssel ist Artist und Titel plus ID, weil IDs veralten. Plays stehen nie darin: Die Quelle für
Wiedergaben bleibt allein der Verlauf.

**API-Konzept**

| Endpunkt | Phase | Zustand |
|---|---|---|
| `GET …/discovery?days=7\|30\|90` | 2 | umgesetzt, Felder nur ergänzt |
| `PUT …/discovery/state` (Status je Track) | 3 | geplant |
| `GET …/similar-tracks?track=` | 4 | geplant |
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
- Dieselben Daten ergeben dieselben Vorschläge; Abwechslung kommt mit Phase 3.

## 5. Offene Entscheidungen

| Punkt | Phase |
|---|---|
| Speicherort des Discovery-Status (Datei je Nutzer wie der Verlauf, oder SQLite wie der Family Hub) | 3 |
| Player auf allen Seiten oder nur zusätzlich auf Discover | 4 |
| Quelle für neue Veröffentlichungen, Last.fm | 6 |

## Zugehörige Dokumentationen

[Music Intelligence](../MUSIC_INTELLIGENCE.md) · [UI-Standard](../control-center/UI_STANDARD.md) ·
[Findings-Index](../FINDINGS_INDEX.md) · [Index](../INDEX.md)
