# MusicBot — Music Pipeline

[Index](INDEX.md) · Status: **CURRENT**

## Zweck

Vom YouTube-Link zur fertig getaggten Datei in der Library. Telegram und Control
Center benutzen dieselbe Pipeline.

## Ablauf

```text
URL
 ↓ Domain-Prüfung, Download-Slot (max. 3, prozessübergreifend)
 ↓ Duplikat-Prüfung                       → music-pipeline/DUPLICATE_DETECTION.md
 ↓ yt-dlp-Download (Single oder Playlist) → music-pipeline/DOWNLOAD.md
 ↓ EnhancedMetadataProcessor              → music-pipeline/METADATA.md
 ↓   Artist und Titel                     → music-pipeline/ARTIST_TITLE.md
 ↓   Discogs-IDs und Secondary-Genres     → DISCOGS_INTEGRATION.md
 ↓   Genre                                → GENRE_SYSTEM.md
 ↓   Lyrics, Cover, Lautheit              → music-pipeline/COVER_LYRICS_AUDIO.md
 ↓   Ablage und Tags                      → music-pipeline/METADATA.md
Library → Navidrome
```

## Beteiligte Module

| Schicht | Module |
|---|---|
| Orchestrierung Telegram | `klassen/download_handler.py` |
| Gemeinsame Bausteine | `services/downloader/download_pipeline_core.py` |
| Download | `services/downloader/` (`downloader.py`, `download_utils.py`, `download/`) |
| Metadaten | `services/metadata/` |
| Duplikate | `services/duplicate/` |
| Externe Dienste | `services/clients/` (MusicBrainz, Genius, Last.fm, Navidrome) |
| Ablage | `utils/filenamefixer.py` |

## Fachregeln liegen in `mapping/`

Die YAML-/JSON-Dateien steuern Artist-Namen, Genres und Spezialkanäle. Sie sind
**nicht versioniert** (`.gitignore`) und werden beim Bot-Start geladen.

| Datei | Wirkung | Doku |
|---|---|---|
| `artist_overrides.json`, `known_artists.yaml`, `case_preserve.yaml` | Artist-Identität und Schreibweise | [Artist & Titel](music-pipeline/ARTIST_TITLE.md) |
| `artist_genre.yaml`, `channel_genre.yaml`, `genre_*.yaml` | Genre | [Genre-System](GENRE_SYSTEM.md) |
| `special_channel.yaml` | Podcast-/Compilation-Kanäle | [Metadaten](music-pipeline/METADATA.md) |
| `auto_learned_*.json`, `discogs_artist_ids.json` | automatisch gelernt | [Auto Learn](control-center/AUTO_LEARN.md) |

## Zugehörige Dokumentationen

| Dokumentation | Inhalt |
|---|---|
| [Download](music-pipeline/DOWNLOAD.md) | Einstieg, Retry, Playlists, Abbruch, Fehler |
| [Metadaten-Verarbeitung](music-pipeline/METADATA.md) | die Schritte 1–20, Cache, Ablage, Tags |
| [Artist & Titel](music-pipeline/ARTIST_TITLE.md) | Parsing und Identitätsauflösung |
| [Duplikat-Erkennung](music-pipeline/DUPLICATE_DETECTION.md) | Prüfstufen beim Download |
| [Cover, Lyrics, Audio](music-pipeline/COVER_LYRICS_AUDIO.md) | Quellen und Verarbeitung |
| [Genre-System](GENRE_SYSTEM.md) | Genre-Bestimmung |
| [Discogs](music-pipeline/DISCOGS_INTEGRATION.md) | Artist-IDs und Secondary-Genres |
| [Duplikat-Bereinigung](audits/DUPLICATE_RESOLUTION_ARCHITECTURE_2026-09-01.md) | Duplikate in der bestehenden Library |
