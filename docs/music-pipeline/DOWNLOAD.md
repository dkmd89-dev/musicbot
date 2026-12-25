# Music Pipeline — Download

[Hauptdokumentation](../MUSIC_PIPELINE.md) · [Index](../INDEX.md)

## Einstieg
| Weg | Funktion |
|---|---|
| Telegram | `klassen/download_handler.py::DownloadHandler.handle_url` → `handle_youtube_links` |
| Web | `control_center/routers/jobs.py::start_download_job` |
| gemeinsam | `services/downloader/download_pipeline_core.py` |

Es werden nur YouTube-Domains angenommen (`is_supported_download_url`); andere
Links werden mit einer Meldung abgelehnt.

## Ablauf
1. Download-Slot belegen (`download_concurrency.py`, `MAX_CONCURRENT_DOWNLOADS`).
   Sind alle belegt, wird gewartet. Slots beendeter Prozesse oder von vor dem
   letzten Systemstart werden dabei freigegeben.
2. Aktiven Download registrieren (`active_downloads.py`; Grundlage für Abbrechen).
3. Duplikat-Prüfung mit yt-dlp-Vorabfrage ([Details](DUPLICATE_DETECTION.md)). Bei
   Einzel-Links zählen auch nummerierte Album-Dateien, bei Playlists nicht.
4. `download_utils.py::enhanced_download_with_retry`: yt-dlp-Optionen bauen, bis zu
   3 Versuche, dann Playlist- oder Single-Pfad.
5. Je Ergebnis Metadaten-Verarbeitung.
6. Zusammenfassung, Verlaufseintrag, Duplikat-Registrierung.

## Single
`_process_single_download`: Cache-Prüfung → Download → Qualitätsbeobachtung
(`download_quality_guard.py`, nur Logging nach `data/quality_observations.jsonl`,
kein Verwerfen) → Metadaten.

## Playlist
`_process_playlist_download` mit
`download/channel_router.py` (dominanter Artist), `year_resolver.py` (Jahr),
`cache_manager.py`, `download_executor.py`. Ein vorhandener Single desselben Titels
wird vor dem Playlist-Track entfernt, damit das Album vollständig bleibt
(`DuplicateDetector.resolve_playlist_single_conflict` — **löscht die Single-Datei**).

`list=RD…`-Links (Mix/Radio) werden als Einzeltrack geladen (`noplaylist`).

## Fehler und Abbruch
| Fall | Verhalten |
|---|---|
| Fehler klassifiziert | `_classify_ytdlp_error`, Taxonomie in `errors.py` |
| alle Versuche gescheitert | Ergebnis `success: False` → Fehlermeldung an den Nutzer |
| Abbruch | Hook bricht yt-dlp ab; fertige Playlist-Tracks bleiben und werden registriert |
| Teildateien | `download_artifact_cleanup.py` |
| Zieldatei existiert schon | neue Datei mit Suffix ` (N)` → als Duplikat behandelt |

## Konfiguration
`AUDIO_FORMAT`, `AUDIO_QUALITY`, `COOKIES_FILE` (YouTube-Cookies,
`cookie_handler.py`); siehe [Konfiguration](../infrastructure/CONFIGURATION.md).

## Dateinamen im Download-Ordner
Einzel-Downloads heißen dort `Titel [Video-ID].ext`: Zwei Videos mit gleichem
Titel können so parallel laden, ohne sich dieselbe Datei zu teilen. Der Name in
der Library wird davon unabhängig aus den Metadaten gebildet.

## Tests
`tests/test_download_*.py`, `tests/test_playlist_*.py`
