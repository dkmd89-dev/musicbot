# Music Intelligence — Smart Playlists, Discovery, Artist-Profil, Rückblick

**Status:** CURRENT (2026-12-27). Herleitung: `docs/audits/MUSIC_INTELLIGENCE_AUDIT_2026-12-21.md`.

## Datenbasis

`services/music_intelligence/catalog.py` ist der gemeinsame, rein lesende
Katalog: Songs aus Navidrome (`search3`, seitenweise), kanonische Artist-Genres
aus `mapping/artist_genre.yaml`, Verlauf aus `history/user_histories/`. Nichts
davon wird zusätzlich gespeichert; der Katalog liegt 120 s im Speicher.

- Plays werden den Tracks in dieser Reihenfolge zugeordnet (`play_matching.py`): gleiche
  Navidrome-ID; gleicher Artist und Titel; gleicher Hauptartist, Basistitel und gleiche
  Version. Passen in der letzten Stufe mehrere Tracks, entscheiden Album und Dauer
  gemeinsam, sonst bleibt der Play offen. Nicht zuordenbare Plays bleiben erhalten, der
  Verlauf wird nie verändert. Die Zuordnung gilt auch für Smart Playlists und Artist-Profile,
  nicht für `/statistics`.
- Navidromes `playCount` zählt nur für den konfigurierten Account.
- Favoriten und Bewertungen gehören immer dem konfigurierten Account.

## Seiten und API

| Seite | API | Rechte |
|---|---|---|
| `/discover?tab=smart-playlists` | `GET /api/v1/music-intelligence/playlists/options`, `POST …/playlists/preview`, `POST …/playlists/plan`, `POST …/playlists/save` | ab USER |
| `/discover?tab=recommendations` | `GET …/discovery?days=7\|30\|90`, `GET …/similar-artists?artist=` (bis zu fünfmal), `GET …/similar-tracks?track=&strategy=`, `GET …/moods`, `GET …/sound-search`, `GET /api/v1/navidrome/search` (Titelsuche), `PUT …/discovery/state`, `POST …/discovery/events`, `GET …/new-releases`, `POST …/new-releases/refresh` | ab USER, eigene Merkliste |
| `/discover?tab=collection&status=` | `GET`/`PUT …/discovery/state` | ab USER, eigene Merkliste |
| `/discover?tab=artist-intelligence&artist=` | `GET …/artist-profile?artist=`, `GET …/discovery` (Auswahl) | ab USER |
| `/` (Block „Bibliothek“) | `GET …/library-summary` | ab USER |
| `/statistics` (Reiter „Rückblick“) | `GET /api/v1/statistics/me/recap?year=&month=` | ab USER, eigener Verlauf |

Discover ist eine Seite mit den drei Reitern Entdecken, Playlists und Sammlung. Die Künstleransicht ist kein
Reiter; sie öffnet sich aus den Empfehlungen oder über „Künstlerprofile“ im Seitenkopf. Reiter, Filter und Künstler
stehen in der Adresse (`static/pages/discover.js`). `/discovery` und `/smart-playlists` leiten
mit ihren Parametern dorthin weiter (307). Discover liest nur, verwaltet
Navidrome-Playlists und führt die eigene Merkliste: Genres, Aliase, Mappings und Metadaten werden weiterhin
ausschließlich in Library und Maintenance gepflegt.

## Smart Playlists

- „Deine Playlists“ zeigt die Navidrome-Playlists mit Umbenennen und Löschen
  (bestehende API `/api/v1/navidrome/playlists`). Ganze Playlists werden auf `/navidrome`
  abgespielt.
- Tracks, Künstler, Ø BPM und Dauer der Vorschau gelten für die angezeigten Tracks.
- Alle Filter werden UND-verknüpft; innerhalb von Genres/Artists genügt ein Treffer.
- Ein Bereichsfilter (BPM, Jahr, Bitrate) schließt Songs ohne den Wert aus.
- Gleicher Artist + Titel (Single und Album) kommt nur einmal vor; Remix-Titel
  bleiben eigenständig.
- Höchstens 200 Songs. Jede Rückfrage nennt, ob eine Playlist neu
  angelegt, ergänzt oder ersetzt wird. „Ergänzen“ lässt schon enthaltene Titel aus,
  „Ersetzen“ überschreibt den ganzen Inhalt. Wurde die Playlist inzwischen geändert,
  wird nichts gespeichert. Von Navidrome erzeugte Playlists sind kein Ziel.
- Titel aus den Empfehlungen (ganze Reihe, einzeln, Künstlergruppe, Genre) landen in
  derselben Vorschau, siehe [Discovery 2.0](music-intelligence/DISCOVERY_2_0.md) Abschnitt 7.
- „Dynamisch“ heißt: Vorlage erneut ausführen und die Playlist ersetzen. Regeln
  werden nicht gespeichert, `.nsp`-Dateien nicht in die Library geschrieben.
- „BPM“ ist der Tag-Wert (mögliche Half/Double-Time), Stimmung wird nicht abgeleitet.

## Bedienwege

- Empfehlungen → ein Künstlerbild oder „Entdecken“ öffnet Artist Intelligence, ein Cover oder „Abspielen“ spielt den Titel
  und reiht den Rest seiner Reihe ein. Der Player ist derselbe wie auf `/navidrome` (`templates/_player.html`,
  `navidrome_player.js`). Im Menü (⋮) zusätzlich „Als Nächstes spielen“, „Zur Warteschlange“ und bei Künstlern
  „Ähnliche Künstler finden“, außerdem: „Für später“, „Bereits entdeckt“, „Nicht interessiert“,
  „Weitere Informationen“ (Panel mit allen Gründen) und die passende Playlist.
- „Sammlung“ zeigt alles Markierte nach Status gefiltert und den Verlauf; dort lässt sich jeder Status zurücksetzen
  und das Zurücksetzen rückgängig machen.
- Die Startseite von „Entdecken“ zeigt Suche, Tagesvorschlag, vier Einstiege und „Für dich“. „Neue Musik“, „Künstler“
  (mit Wiederentdecken und ähnlichen Künstlern), „Stöbern“ (Genre und Stimmung) und „Noch nicht gehört“ sind eigene
  Ansichten mit eigener Adresse (`&view=`).
- Das Suchfeld oben auf der Startseite findet jeden eigenen Titel. Sein Panel zeigt ähnliche Titel, mit AudioMuse
  wahlweise auch nach Klang oder als Klangverlauf, siehe [Hybrid Discovery](music-intelligence/HYBRID_DISCOVERY_BLUEPRINT_1_0.md).
- „Nach Stimmung“ findet Titel über acht Stimmungen, kombinierte deutsche Begriffe oder eine eigene
  Beschreibung des Klangs, auf Wunsch mit BPM-Bereich, und übernimmt sie als Playlist. Sichtbar nur mit eingerichtetem AudioMuse, siehe
  [Hybrid Discovery](music-intelligence/HYBRID_DISCOVERY_BLUEPRINT_1_0.md) §21.
- Artist Intelligence → „Ähnliche Playlist“, „Discovery“, „In der Library öffnen“.
- Library-Artist-Seite → „In Discover öffnen“.
- Deep-Links: `/discover?tab=smart-playlists&similar_to=<Artist>`, `&artist=<Artist>` (mehrfach möglich)
  oder `&genre=<Genre>`, dazu `&max_plays=`, `&per_artist=` und `&name=`.
- Nach dem Speichern führt ein Link direkt zur Playlist auf der Navidrome-Seite (Abspielen).

## Empfehlungen

- **Zeitraum:** 7, 30 (Vorgabe) oder 90 Tage bis zum letzten aufgezeichneten Play, als
  `&days=` in der Adresse. Er bestimmt die Plays hinter „Für dich“ und „Noch nicht gehört“
  und den Mindestabstand bei „Wiederentdecken“.
- **Für dich** (`for_you`, `track_picks.py`): Tracks der Library, die im Zeitraum nicht
  liefen, höchstens zwei je Artist. Die Reihenfolge ergibt sich aus 45 % Artist (eigene Plays
  im Zeitraum oder Ähnlichkeit zu einem der zehn meistgehörten Artists), 25 % Genres,
  20 % Herzen und Bewertungen, 10 % Tempo. Tracks mit ein oder zwei Sternen entfallen.
- **Noch nicht gehört** (`unheard`): dieselbe Reihenfolge, nur nie abgespielte Tracks, die
  nicht schon unter „Für dich“ stehen. `unheard_total` zählt alle ungehörten Tracks.
- **Schon gehörte Versionen** gelten nicht als ungehört: gleicher Hauptartist und Basistitel,
  und entweder nennt ein Titel die Version („(Instrumental)“, „(Live)“) oder beide Aufnahmen
  sind gleich lang (±5 s). Mehrdeutige Fälle und Titel wie „Intro“ werden nicht ausgeschlossen.
- **Banner** (`daily`): Tagesvorschlag aus „Für dich“, je Nutzer und Tag gleich.
- **Status:** „Nicht interessiert“ entfernt einen Track in jeder Version oder einen Artist samt
  seiner Titel aus allen Vorschlägen. Speicherung und Regeln: [Discovery 2.0](music-intelligence/DISCOVERY_2_0.md) §5.
- **Gründe** nennen nur Signale, die in die Reihenfolge eingehen, mit Zahlen aus den Daten.
  Genres, die mehr als ein Drittel der Artists hat („Hip Hop“, „Deutschrap“), zählen hier nicht.
- **Herzen und Bewertungen** zählen nur für das konfigurierte Konto, andere Nutzer bekommen
  Empfehlungen allein aus ihrem Verlauf.
- **Ähnlich:** 70 % gemeinsame Genres (seltene zählen mehr), 15 % Tempo-Nähe,
  15 % gemeinsame Tracks. Ohne Genre- oder Track-Verbindung keine Empfehlung; ein Genre, das mehr als
  ein Drittel der Artists hat, reicht allein nicht. Bei mehreren gewählten Artists zählt nur, wer zu
  mindestens zweien passt.
- **Ähnliche Titel** (`similar_tracks()`): 60 % Genres, 25 % Tempo, 15 % Artist, siehe
  [Discovery 2.0](music-intelligence/DISCOVERY_2_0.md) §6.
- **Nach Stimmung** (`sound_search.py`): Reihenfolge aus der Textsuche von AudioMuse, Tempo aus den eigenen Tags.
  Ohne AudioMuse gibt es eine Meldung und keine Ersatztitel.
- **Neue Artists:** weniger als 3 eigene Tracks, aber als Gast auf
  Library-Tracks (mindestens zwei Auftritte oder einmal gehört).
- **Neue Musik** (`releases.py`): fehlende Veröffentlichungen der eigenen Künstler aus
  MusicBrainz, höchstens einmal am Tag von selbst geprüft und ohne Download, siehe
  [Discovery 2.0](music-intelligence/DISCOVERY_2_0.md) §8.
- **Künstler nach deinem Geschmack** (API-Feld `rediscover`): mindestens 3 eigene Tracks,
  mindestens die Hälfte ungehört, ähnlich zu einem der 10 meistgehörten Artists.
- **Wiederentdecken** (API-Feld `long_unplayed`): Artists ab 10 und Tracks ab 5
  datierten Plays, im gewählten Zeitraum nicht gehört und noch in der Library. Gemessen ab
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
| [Discovery 2.0](music-intelligence/DISCOVERY_2_0.md) | Zielarchitektur, Fahrplan der sechs Phasen, offene Entscheidungen |
| [BPM Analyzer](music-intelligence/BPM_ANALYZER.md) | BPM messen, Werte empfehlen, nach Bestätigung schreiben, vorhandene Tags prüfen und korrigieren |
| [BPM-Konsistenztest](music-intelligence/BPM_CONSISTENCY_CHECK.md) | unabhängige Stichprobe |
| [Control Center](CONTROL_CENTER.md) | Web-Oberfläche |
| [API-Referenz](control-center/API_REFERENCE.md) | Endpunkte |
| [Index](INDEX.md) | Übersicht |
