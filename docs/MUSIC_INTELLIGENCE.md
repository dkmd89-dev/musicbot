# Music Intelligence — Smart Playlists, Discovery, Artist-Profil, Rückblick

**Status:** CURRENT (2026-12-24). Herleitung: `docs/audits/MUSIC_INTELLIGENCE_AUDIT_2026-12-21.md`.

## Datenbasis

`services/music_intelligence/catalog.py` ist der gemeinsame, rein lesende
Katalog: Songs aus Navidrome (`search3`, seitenweise), kanonische Artist-Genres
aus `mapping/artist_genre.yaml`, Verlauf aus `history/user_histories/`. Nichts
davon wird zusätzlich gespeichert; der Katalog liegt 120 s im Speicher.

- Verlauf und Katalog werden über (Artist, Titel) verknüpft, nicht über IDs.
- Navidromes `playCount` zählt nur für den konfigurierten Account.
- Favoriten und Bewertungen gehören immer dem konfigurierten Account.

## Seiten und API

| Seite | API | Rechte |
|---|---|---|
| `/discover?tab=smart-playlists` | `GET /api/v1/music-intelligence/playlists/options`, `POST …/playlists/preview`, `POST …/playlists/save` | ab USER |
| `/discover?tab=recommendations` | `GET …/discovery`, `GET …/similar-artists?artist=` | ab USER |
| `/discover?tab=artist-intelligence&artist=` | `GET …/artist-profile?artist=`, `GET …/discovery` (Auswahl) | ab USER |
| `/` (Block „Bibliothek“) | `GET …/library-summary` | ab USER |
| `/statistics` (Reiter „Rückblick“) | `GET /api/v1/statistics/me/recap?year=&month=` | ab USER, eigener Verlauf |

Discover ist eine Seite mit drei Reitern; Reiter und Künstler stehen in der
Adresse (`static/pages/discover.js`). `/discovery` und `/smart-playlists` leiten
mit ihren Parametern dorthin weiter (307). Discover liest nur und verwaltet
Navidrome-Playlists: Genres, Aliase, Mappings und Metadaten werden weiterhin
ausschließlich in Library und Maintenance gepflegt.

## Smart Playlists

- „Deine Playlists“ zeigt die Navidrome-Playlists mit Umbenennen und Löschen
  (bestehende API `/api/v1/navidrome/playlists`). Abgespielt wird auf `/navidrome`,
  nur dort läuft der Player.
- Tracks, Künstler, Ø BPM und Dauer der Vorschau gelten für die angezeigten Tracks.
- Alle Filter werden UND-verknüpft; innerhalb von Genres/Artists genügt ein Treffer.
- Ein Bereichsfilter (BPM, Jahr, Bitrate) schließt Songs ohne den Wert aus.
- Gleicher Artist + Titel (Single und Album) kommt nur einmal vor; Remix-Titel
  bleiben eigenständig.
- Höchstens 200 Songs. Gespeichert wird mit `createPlaylist`; „Ersetzen“
  überschreibt den Inhalt einer bestehenden Playlist nach Bestätigung.
- „Dynamisch“ heißt: Vorlage erneut ausführen und die Playlist ersetzen. Regeln
  werden nicht gespeichert, `.nsp`-Dateien nicht in die Library geschrieben.
- „BPM“ ist der Tag-Wert (mögliche Half/Double-Time), Stimmung wird nicht abgeleitet.

## Bedienwege

- Empfehlungen → „Ähnliche Playlist“ / „Playlist mit diesen Tracks“; der Name öffnet
  Artist Intelligence.
- Artist Intelligence → „Ähnliche Playlist“, „Discovery“, „In der Library öffnen“.
- Library-Artist-Seite → „In Discover öffnen“.
- Deep-Links: `/discover?tab=smart-playlists&similar_to=<Artist>` und `&artist=<Artist>`.
- Nach dem Speichern führt ein Link direkt zur Playlist auf der Navidrome-Seite (Abspielen).

## Empfehlungen

- **Ähnlich:** 70 % gemeinsame Genres (seltene zählen mehr), 15 % Tempo-Nähe,
  15 % gemeinsame Tracks. Ohne Genre- oder Track-Verbindung keine Empfehlung.
- **Neue Artists:** weniger als 3 eigene Tracks, aber als Gast auf
  Library-Tracks (mindestens zwei Auftritte oder einmal gehört).
- **Passt zu deinem Geschmack** (API-Feld `rediscover`): mindestens 3 eigene Tracks,
  mindestens die Hälfte ungehört, ähnlich zu einem der 10 meistgehörten Artists.
- **Wiederentdecken** (API-Feld `long_unplayed`): Artists ab 10 und Tracks ab 5
  datierten Plays, seit 30 Tagen nicht gehört und noch in der Library. Gemessen ab
  dem letzten aufgezeichneten Play, damit ein Ausfall der Aufzeichnung nicht alles
  als vergessen erscheinen lässt. Navidromes Zähler zählt hier nicht, er kennt kein
  Datum je Play.
- Angezeigt werden Begründungen, keine Match-Prozente: `score` dient nur der Reihenfolge.
- Keine externen Aufrufe. Discogs erscheint nur im Artist-Profil, als externer
  Beleg gekennzeichnet; Mappings werden nicht verändert.

## Artist Intelligence

- Reine Lese- und Analyseansicht. Kanonische Genres (`genres`) und die Verteilung der
  Track-Tags (`genre_distribution`, eigene Tracks) stehen getrennt; ein Track hat oft
  mehrere Genres, die Anteile ergeben zusammen mehr als 100 %.
- „BPM im Mittel“ ist der Median. Gemeinsame Tracks gibt es als Anzahl je Künstler.

## Rückblick

`StatisticsCalculator.generate_recap()` — dieselbe Klasse wie die übrige
Statistik. Fehlende Monate, fehlende Genres/BPM und ein nicht belastbares „neu“
werden ausgewiesen; die Vorperiode wird nur verglichen, wenn sie vollständig
aufgezeichnet ist.

Die Anzeige liegt im Reiter „Rückblick“ von `/statistics`
([Statistics](control-center/STATISTICS.md)).

Cover-IDs für Artists, Tracks und Alben liefert `CoverIndex`
(`services/music_intelligence/covers.py`) aus demselben Katalog, fehlende
Songdauern `DurationIndex` (`durations.py`). Artist-Bilder
kommen gesammelt über `GET /api/v1/music-intelligence/artist-covers` (ab USER).

## Grenzen

- Der Verlauf bleibt vollständig erhalten (keine automatische Bereinigung). Ein
  Vorjahresvergleich erscheint, sobald das Vorjahr vollständig aufgezeichnet ist.
  `PLAY_HISTORY_RETENTION_DAYS` wirkt nur noch bei einem ausdrücklichen Aufruf von
  `cleanup_old_entries()`.
- Kein Telegram-Rückblick über den bestehenden Jahresrückblick hinaus.

## Zugehörige Dokumentationen

| Dokumentation | Inhalt |
|---|---|
| [BPM Analyzer](music-intelligence/BPM_ANALYZER.md) | BPM messen, Werte empfehlen, nach Bestätigung schreiben, vorhandene Tags prüfen und korrigieren |
| [BPM-Konsistenztest](music-intelligence/BPM_CONSISTENCY_CHECK.md) | unabhängige Stichprobe |
| [Control Center](CONTROL_CENTER.md) | Web-Oberfläche |
| [API-Referenz](control-center/API_REFERENCE.md) | Endpunkte |
| [Index](INDEX.md) | Übersicht |
