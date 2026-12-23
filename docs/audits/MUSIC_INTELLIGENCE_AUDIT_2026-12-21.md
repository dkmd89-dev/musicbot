# Music Intelligence — Audit und Roadmap

**Stand:** 2026-12-21, `main` @ `bf89a90`. Auftrag: `aufgabe.md`.
**Methode:** Code-Lektüre, read-only Auswertung der lokalen Daten, read-only Abfragen
(`search3`) gegen den eigenen Navidrome-Server. Keine Änderung an Code, Mappings,
Datenbanken oder Musikdateien während des Audits.

## 1. Übersicht

| Funktion | Status | Vorhandene Komponenten | Verbesserungspotenzial | Empfehlung |
|---|---|---|---|---|
| 1 Smart Playlists | PARTIALLY_IMPLEMENTED | Playlist-CRUD im Control Center (`routers/navidrome.py`), Telegram-Navidrome-Menü | Keine regelbasierte Auswahl | Bauen: Regeln + Vorschau + Speichern |
| 2 Music Discovery | MISSING | Nur `/navidrome/random`, `/newest` | Daten vorhanden, ungenutzt | Bauen (höchste Priorität) |
| 3 Music Timeline | PARTIALLY_IMPLEMENTED | `generate_timeline_stats()` (nur „heute“), `generate_year_stats()` (Monats-Plays) | Keine Monatsentwicklung | Calculator erweitern |
| 4 Dashboard | EXISTING_NEEDS_IMPROVEMENT | `/` (Overview): System, Health, Findings, Downloads, Navidrome, heute gehört | Keine Library-Kennzahlen, Genre-/BPM-Verteilung | Overview ergänzen, keine neue Seite |
| 5 Artist Intelligence | EXISTING_NEEDS_IMPROVEMENT | `/library/{artist}`, `artist_genre.yaml` (108 Artists, alle mit Beschreibung), Discogs-Store (89) | Keine ähnlichen Artists, kein BPM-Profil, keine Kollaborationen | Artist-Seite ergänzen |
| 6 Duplicate Intelligence | EXISTING_COMPLETE (für den aktuellen Bestand) | `services/duplicate/*`, `scripts/resolve_duplicates.py`, Health-Duplikatcodes, Artist-Reiter „Duplikate“ | Versionstypen (Remix/Live …) nur als Risiko-Flag | Nicht erweitern (1 Gruppe in 1188 Tracks) |
| 7 Library Quality | EXISTING_COMPLETE | Health-Seite (Findings, Repair, Cover, MusicBrainz, Album-Konsistenz, Verlauf), `finding_explain.py`, Accept/Unaccept, Score-Historie | Kleinigkeiten, im `FINDINGS_INDEX` geführt | Nicht erweitern |
| 8 Statistics & Recap | EXISTING_NEEDS_IMPROVEMENT | `StatisticsCalculator` (Woche/Monat/Jahr, Genres, Music DNA), Telegram-Jahresrückblick, Family Stats | Web zeigt keinen Rückblick; Top-Listen auf 10 gekappt; keine Alben, keine BPM | Calculator erweitern, Web-Rückblick |

## 2. Bestandsaufnahme je Funktion

Die zehn Prüffragen sind je Funktion zusammengefasst; „—“ heißt: nichts zu berichten.

### F1 Smart Playlists
- **Vorhanden:** `GET/POST/PUT/DELETE /api/v1/navidrome/playlists`, `POST …/{id}/songs` (max. Stapel), Frontend `static/pages/navidrome.js`.
- **Quellen:** Navidrome (Subsonic API) mit dem in der Konfiguration hinterlegten Konto.
- **Fehlt:** Filter, Presets, Vorschau, Duplikatvermeidung.
- **Nicht möglich/nicht sinnvoll:** `.nsp`-Smart-Playlists von Navidrome müssten als Datei in die produktive Library geschrieben werden. „Stimmung“ ist aus den Daten nicht zuverlässig ableitbar.
- **Risiko:** Schreibvorgang in Navidrome (keine Musikdateien). Nur nach ausdrücklicher Bestätigung.

### F2 Music Discovery
- **Vorhandene Daten:** 269 Tracks mit mehreren Artists; 202 Artists kommen als Mitwirkende vor und haben weniger als 3 eigene Tracks. `artist_genre.yaml` (Haupt-/Nebengenres), BPM für 1188/1188 Tracks, Hörhistorie.
- **Extern:** Last.fm verlangt für `getTopTags`/`getInfo` Pro (`lastfm_client.py`). `artist.getSimilar` und Navidromes `getSimilarSongs2` sind ungeprüft und werden nicht verwendet.
- **Risiko:** Erfundene Informationen. Gegenmaßnahme: jede Empfehlung nennt ihre Belege; Genres unbekannter Artists werden als Genres der gemeinsamen Tracks ausgewiesen.

### F3 Timeline
- **Vorhanden:** Tagesübersicht und Jahres-Monatsbalken (Telegram). `first_seen`-Logik für „neu“.
- **Datenlage:** Historie 2025-12 bis 2026-12, **2026-05 fehlt**; Genres erst ab 2026-09-13 (2367 von 5108 Plays ohne Genre). Erst-Sichtungen durch den Poller werden mit dem Erfassungszeitpunkt gestempelt (Init-Record) — „neu“ bedeutet „neu in der Aufzeichnung“.
- **Fehlt:** Monatsentwicklung (Genres, Top-Artists, neue Artists, BPM).

### F4 Dashboard
- **Vorhanden:** `overview.js` mit sechs Endpunkten.
- **Redundanz-Risiko:** Eine zweite Dashboard-Seite würde Overview, Statistics und Health duplizieren.

### F5 Artist Intelligence
- **Vorhanden:** Artist-Detail (Übersicht, Alben, Tracks, Genre, Duplikate), Biografie = `description` in `artist_genre.yaml`, Genre-Editor, Discogs-Evidenz (Auto-Learn-Seite).
- **Fehlt:** Ähnliche Artists, BPM-Verteilung, Jahre, Featured Artists, Herkunft der Genres.
- **Datenqualität:** 9 Library-Artists ohne Mapping-Eintrag, 10 Mapping-Einträge ohne Library-Tracks.

### F6 Duplicate Intelligence
- **Vorhanden:** Identität über Artist/Titel, ISRC, MusicBrainz Recording ID, Dauer-Konsistenz; Album-Kontext-Risiko für Remix/Live/Acoustic/Edit; Resolution mit Vorschau.
- **Aktuell:** 1 Duplikatgruppe (`recording`). ISRC fehlt bei 817, Recording-ID bei 634 Tracks — ein Versionsvergleich hätte wenig Evidenz.
- **Entscheidung:** Kein messbarer Mehrwert, keine Änderung.

### F7 Library Quality
- **Vorhanden:** Erkennung (`services/library_health/`), Priorisierung (Severity, Score), Ursachen (`finding_explain.py`), Verknüpfung zu Executoren, Jobs mit Fortschritt, Journal/Verlauf.
- **Entscheidung:** Keine Änderung; Executoren bleiben die einzigen Schreiber.

### F8 Statistics & Recap
- **Vorhanden:** `GET /api/v1/statistics/me{,/genres,/music-dna,/timeline}`, `/statistics/{user}` (Admin), Telegram Woche/Monat/Jahr/Top/DNA/Timeline.
- **Fehlt:** Web-Rückblick, Top 50/100, Alben, BPM, Vergleich zur Vorperiode.
- **Grenze:** Ein Vorjahresvergleich ist erst möglich, wenn das Vorjahr erfasst ist (Retention 380 Tage, Historie ab 2025-12-23).

## 3. Datenquellen und gemeinsame Datenbasis

| Quelle | Inhalt | Autorität für |
|---|---|---|
| Navidrome `search3` | 1188 Songs mit ID, Artists, Genres, BPM (1188), Jahr, Bitrate, `playCount`, Favoriten (157), Bewertungen (188), `created` | Track-Katalog |
| `mapping/artist_genre.yaml` | Haupt-/Nebengenres, Beschreibung | Artist-Genres (kanonisch) |
| `history/user_histories/*.json` | Plays mit Zeitstempel je Nutzer | Zeitliche Entwicklung |
| `data/library_health_report.json` | Dateien, Issues, ISRC/MBID | Qualität |
| `data/bpm_scan.json`, `bpm_analysis_cache.json` | Tag-BPM, Analysewerte | BPM-Prüfung |
| `mapping/discogs_artist_ids.json` | Discogs-ID, Genre-Evidenz | externe Belege |

**Entscheidung:** Keine neue Datenbank. Ein gemeinsamer, lesender Katalog
(`services/music_intelligence/catalog.py`) verbindet Navidrome-Songs und
`artist_genre.yaml`; er wird nur kurz im Speicher gehalten. Smart Playlists,
Discovery, Artist-Profil und Dashboard lesen denselben Katalog.

Die Navidrome-Song-IDs in alten Verlaufseinträgen sind teilweise veraltet
(407 von 912 noch vorhanden). Verknüpft wird deshalb über (Artist, Titel).

## 4. Redundanzen

| Stelle | Befund | Umgang |
|---|---|---|
| Telegram- und Web-Statistik | Gemeinsamer Calculator, zwei Darstellungen | gewollt |
| Untracked Skripte im Repo-Root (`bpm_tag.py`, `scan_bpm_m4a.py`, `make_unsicher_report.py`) | Überschneiden sich mit `services/bpm/` | fremde Dateien, nicht angefasst |

## 5. Technische Risiken

| Risiko | Gegenmaßnahme |
|---|---|
| Playlist-Schreiben mit falschen IDs | IDs werden serverseitig gegen den Katalog geprüft |
| Zu lange Subsonic-URL | Höchstens 200 Songs je Playlist |
| Konto-Vermischung: Favoriten/Bewertungen gehören dem konfigurierten Konto | In der UI benannt; Play-Zahlen kommen aus der Historie des angemeldeten Nutzers |
| Half/Double-Time bei Tag-BPM | Als „BPM laut Tag“ benannt |
| Katalog-Abfrage bei jedem Seitenaufruf | 120-s-Zwischenspeicher im Prozess |

## 6. Roadmap

| Phase | Inhalt | Abhängigkeit |
|---|---|---|
| 1 | Track-Katalog, Smart Playlists (API + Seite) | — |
| 2 | Music Discovery (API + Seite) | 1 |
| 3 | Rückblick und Monatsentwicklung (Calculator, API, Statistics-Seite) | 1 (BPM) |
| 4 | Artist-Profil auf der Artist-Seite, Library-Kennzahlen auf Overview | 1, 2 |
| — | F6, F7 | keine Änderung |

**Kleinste sinnvolle Phase:** Phase 1 — sie liefert den Katalog, den alle
weiteren Phasen verwenden.

**Freigabepflichtig und nicht Teil der Phasen:** Änderungen an kanonischen
Mappings, an Musikdateien, an Datenbankstrukturen oder Sicherheitsmechanismen.
