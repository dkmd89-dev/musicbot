# MusicBot — Konfiguration

[Index](INDEX.md) · Status: **CURRENT** · Quelle: `config.py`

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
| `GENIUS_ACCESS_TOKEN` | Lyrics (**geheim**) | leer |
| `LASTFM_API_KEY`, `LASTFM_API_SECRET` | Genre-Tags (**geheim**) | leer |
| `FANART_API_KEY` | Cover (**geheim**) | leer |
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

## Feste Einstellungen (Änderung = Codeänderung)

| Bereich | Werte |
|---|---|
| Pfade | `BASE_DIR`, `LIBRARY_DIR` und `BACKUP_DEST_DIR` sind fest auf den Produktivrechner gesetzt |
| Download | `MAX_CONCURRENT_DOWNLOADS=3`; 3 Versuche je Download (im Code: `max_retries` in `download_utils.py`) |
| Cache | Lyrics 90 Tage; der Metadaten-Cache hat weder Ablauf noch Obergrenze |
| MusicBrainz | Mindestähnlichkeit 0.7, Artist 0.55; 4 Versuche, höchstens 12 s Wartezeit |
| Play-History | 380 Tage, Abfrage alle 3 Minuten |

## Schlüssel ohne gefundenen Verbraucher
Außerhalb von `config.py` wurde im Produktivcode keine Verwendung gefunden:
`ESCAPE_DIR`, `LEGACY_HANDLER_SUPPORT`, `MENU_SYSTEM_ENABLED`, `TELEGRAM_ENABLED`,
`DUPLICATE_AUTO_SKIP`, `DUPLICATE_SIMILARITY_THRESHOLD`, `FINGERPRINT_MATCHING`,
`LYRICS_FALLBACK_SOURCES`, `PROCESSING_TIMEOUT`, `PROCESSING_PARALLEL_TRACKS`,
`INTERACTIVE_TAGGING`, `METADATA_CONFIG`, `MAX_COVER_SIZE`, `DEFAULT_USER_ROLE`,
`GENRE_CONFIDENCE_THRESHOLD`, `GENRE_FUZZY_THRESHOLD`, `DOWNLOAD_RETRY_COUNT`,
`METADATA_CACHE_TTL`, `METADATA_CACHE_MAX_ENTRIES`, `COVER_MIN_RESOLUTION`,
`COVER_MAX_RESOLUTION`.
Sie zu ändern hat vermutlich keine Wirkung. Die Liste ist nicht garantiert vollständig.
