# MusicBot — Konfiguration

[Index](../INDEX.md) · Status: **CURRENT** · Quelle: `config.py`

`config.py` lädt `.env` aus dem Projekt- oder Arbeitsverzeichnis. Beim Import legt
`Config.init()` die Verzeichnisstruktur an.

## Umgebungsvariablen

| Variable | Zweck | Default |
|---|---|---|
| `BOT_TOKEN` | Telegram-Token (**geheim**, Pflicht) | – |
| `OWNER_USER_ID` | Owner (Pflicht) | – |
| `ADMIN_USER_IDS` | weitere Admins, kommagetrennt | Owner |
| `ADMIN_CHAT_ID` | Admin-Chat | Owner |
| `BOT_USERNAME` | für das Web-Login-Widget | leer |
| `NAVIDROME_URL`, `NAVIDROME_USER`, `NAVIDROME_PASS` | Navidrome (Passwort **geheim**) | leer |
| `NAVIDROME_CONTAINER_NAME` | Docker-Container | `navidrome` |
| `NAVIDROME_DB_PATH` | Pfad zur `navidrome.db`, nur lesend (Genre-Analyse) | leer (Analyse deaktiviert) |
| `AUDIOMUSE_URL`, `AUDIOMUSE_USER`, `AUDIOMUSE_PASSWORD` | AudioMuse-AI (Passwort **geheim**); eigenes Konto mit Rolle `user`, `http` nur auf demselben Rechner. Die Adresse muss direkt zu AudioMuse führen, z. B. `http://127.0.0.1:8000`; ein Reverse Proxy mit eigener Anmeldung lehnt MusicBot ab. Genutzt von der Auswahl bei „Ähnliche Titel“ in Discover (`GET …/similar-tracks` mit `strategy`), von „Nach Stimmung“ (`GET …/sound-search`, braucht DCLAP in AudioMuse) und von `scripts/audiomuse_check.py`; Änderungen wirken nach einem Neustart des Control Centers | leer (deaktiviert) |
| `GENIUS_ACCESS_TOKEN` | Lyrics (**geheim**) | leer |
| `LASTFM_API_KEY`, `LASTFM_API_SECRET` | Genre-Tags (**geheim**) | leer |
| `FANART_API_KEY` | Cover (**geheim**) | leer |
| `MUSICBRAINZ_CONTACT` | Kontaktadresse in der Kennung an MusicBrainz (von dort verlangt; direkt gelesen in `musicbrainz_client.py`, auch für „Neue Musik“ im Control Center) | Platzhalter |
| `DISCOGS_CONSUMER_KEY`, `DISCOGS_CONSUMER_SECRET` | Discogs (**geheim**); direkt gelesen in `discogs_artist_id_resolver.py` | leer |
| `AUDIO_FORMAT` / `AUDIO_QUALITY` | Zielformat | `m4a` / `192` |
| `PODCAST_DIR` | Podcast-Wurzel | `/mnt/musik_bilder/Podcast` |
| `LYRICS_CACHE_DIR` | Lyrics-Cache | `cache/lyrics_cache` |
| `LOG_LEVEL` / `DEBUG_MODE` | Logging, Fehlerdetails | `INFO` / `false` |
| `FAMILY_CHALLENGE_TIME` | tägliche Challenge | `20:00` |
| `SESSION_TIMEOUT` / `MAX_CONCURRENT_SESSIONS` | Menü-Sitzungen | `300` / `100` |
| `VERSION` | Anzeige | `2.0` |
| `DEFAULT_USER_ROLE` | ohne gefundenen Verbraucher (siehe unten) | `user` |
| `CONTROL_CENTER_DEV_AUTH_BYPASS` | **nur lokal**: Web ohne Login als Owner | `false` |

Nur von Skripten gelesen: `CACHE_DIR`, `BACKUP_DIR` (`cleanup_track_cache.py`),
`EDITOR`, `VISUAL` (Konsistenz-Skripte).

Auch für `ADMIN_CHAT_ID` und `NAVIDROME_CONTAINER_NAME` wurde außerhalb von
`config.py` und Dokumentation kein Verbraucher gefunden; ob die Werte innerhalb von
`config.py` wirken, ist nicht geprüft (UNVERIFIED).

## Feste Einstellungen (Änderung = Codeänderung)

| Bereich | Werte |
|---|---|
| Pfade | `BASE_DIR`, `LIBRARY_DIR` und `BACKUP_DEST_DIR` sind fest auf den Produktivrechner gesetzt |
| Download | `MAX_CONCURRENT_DOWNLOADS=3`; 3 Versuche je Download (im Code: `max_retries` in `download_utils.py`) |
| Cache | Lyrics 90 Tage; der Metadaten-Cache hat weder Ablauf noch Obergrenze |
| MusicBrainz | Mindestähnlichkeit 0.7, Artist 0.55; 4 Versuche, höchstens 12 s Wartezeit |
| Play-History | 380 Tage, Abfrage alle 3 Minuten |

## Schlüssel ohne gefundenen Verbraucher
Geprüft am 2026-12-23 per Wortsuche im versionierten Code außerhalb von `config.py`
und `tests/` und am selben Tag in einem zweiten Lauf gegengeprüft (von Git verwaltete
Dateien außer Dokumentation; die gefundenen `getattr`-Zugriffe verwenden feste Namen).
`ESCAPE_DIR` kommt nur noch in `config_test.py` und Tests vor. Zugriffe über
zusammengesetzte Namen wären so nicht sichtbar. Diese
Schlüssel zu ändern hat nach diesem Befund **keine Wirkung**, auch wenn viele wie
Schalter aussehen ([Findings](../FINDINGS_INDEX.md), DOC-03).

| Bereich | Schlüssel |
|---|---|
| Schalter für Funktionen | `DUPLICATE_CACHE_ENABLED`, `DUPLICATE_AUTO_SKIP`, `LYRICS_EMBED_IN_FILES`, `GENIUS_ENABLED`, `LASTFM_ENABLED`, `GENRE_FALLBACK_ENABLED`, `GENRE_AUTO_ASSIGNMENT`, `GENRE_FUZZY_MATCHING`, `ARTIST_LIBRARY_SCAN`, `ARTIST_OVERRIDE_AUTO_UPDATE`, `ARTIST_COLLABORATION_DETECTION`, `TELEGRAM_ENABLED`, `MENU_SYSTEM_ENABLED`, `LEGACY_HANDLER_SUPPORT` |
| Duplikate und Matching | `DUPLICATE_SIMILARITY_THRESHOLD`, `FINGERPRINT_MATCHING`, `CONTENT_HASH_ENABLED`, `FUZZY_ARTIST_MATCHING`, `FUZZY_TITLE_MATCHING` |
| Genre, Parser, Playlist | `GENRE_CONFIDENCE_THRESHOLD`, `GENRE_FUZZY_THRESHOLD`, `YOUTUBE_PARSER_PRIORITY`, `YOUTUBE_TITLE_PARSING`, `COLLABORATION_PARSING`, `DOMINANT_ARTIST_DETECTION`, `PLAYLIST_AS_SINGLE_THRESHOLD`, `YEAR_CONSISTENCY_ANALYSIS` |
| Dateinamen und Ablage | `ALBUM_DIR_TEMPLATE`, `ALBUM_FILENAME_TEMPLATE`, `ARTIST_DIR_TEMPLATE`, `SINGLE_DIR_TEMPLATE`, `SINGLE_FILENAME_TEMPLATE`, `PLAYLIST_FILENAME_TEMPLATE`, `DEFAULT_ALBUM_NAME`, `NORMALIZE_FILENAMES`, `TITLE_CLEANING_AGGRESSIVE`, `AUTO_SORT_AFTER_TAGGING`, `ESCAPE_DIR` |
| Metadaten, Cover, Download | `METADATA_CONFIG`, `METADATA_DEFAULTS`, `METADATA_CACHE_TTL`, `METADATA_CACHE_MAX_ENTRIES`, `EXTRACT_METADATA`, `EMBED_THUMBNAILS`, `INTERACTIVE_TAGGING`, `COVER_DOWNLOAD_TIMEOUT`, `COVER_MIN_RESOLUTION`, `COVER_MAX_RESOLUTION`, `MAX_COVER_SIZE`, `LYRICS_FALLBACK_SOURCES`, `DOWNLOAD_RETRY_COUNT`, `DOWNLOAD_RETRY_DELAY`, `PROCESSING_TIMEOUT`, `PROCESSING_PARALLEL_TRACKS`, `PROGRESS_DETAILED_LOGGING`, `PROGRESS_UPDATE_INTERVAL` |
| Externe Dienste, Sonstiges | `GENIUS_TIMEOUT`, `LASTFM_CACHE_TTL`, ein MusicBrainz-Konfigurationsblock samt Hostname, `DEFAULT_USER_ROLE` |

Außerhalb von `config.py` ebenfalls ohne Verbraucher, innerhalb der Datei aber noch
gelesen (Wirkung dort nicht geprüft): `ARTIST_MAP_FALLBACK_ENABLED`,
`ARTIST_NORMALIZATION_ENABLED`, `DUPLICATE_DETECTION_ENABLED`, `GENRE_MAPPING_ENABLED`,
`LYRICS_CACHE_ENABLED`, `LYRICS_ENABLED`, `METADATA_CACHE_ENABLED`,
`PLAYLIST_ANALYSIS_ENHANCED`, `YOUTUBE_PARSER_ENABLED`, `GENIUS_AVAILABLE` und das
entsprechende MusicBrainz-Flag. Die Liste ist nicht garantiert vollständig.
