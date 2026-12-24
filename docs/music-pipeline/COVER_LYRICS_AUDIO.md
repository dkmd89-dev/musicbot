# Music Pipeline — Cover, Lyrics und Audio

[Hauptdokumentation](../MUSIC_PIPELINE.md) · [Index](../INDEX.md)

## Cover
`services/metadata/cover_processor.py::CoverProcessor.get_cover_art` fragt die
Quellen mit Priorität ab 80 parallel ab (das YouTube-Thumbnail nur danach als Rückfall), bewertet Auflösung und Bildqualität und nimmt den besten
Kandidaten (vorzeitiger Abbruch bei ausreichend hohem Score).

| Priorität | Quelle | Voraussetzung |
|---|---|---|
| 100 | Cover Art Archive | MusicBrainz-Release-ID |
| 99 | Fanart.tv Album | `FANART_API_KEY`, Release-Group-ID |
| 90 | Apple Music | Artist und Titel |
| 85 | Deezer | Artist und Titel |
| 80 | Fanart.tv Artist | `FANART_API_KEY`, Artist-ID |
| 30 | YouTube-Thumbnail | Video-ID |

API-Schlüssel werden in Fehlertexten maskiert (`_scrub_credentials`).

## Lyrics
`lyrics_processor.py` fragt Genius (`services/clients/genius_client.py`), erst mit
dem Hauptartist, dann mit Feature-Artists. Cache `cache/lyrics_cache/`, 90 Tage
(`utils/lyrics_cache.py`). Ohne `GENIUS_ACCESS_TOKEN` keine Genius-API.

## Audio
- yt-dlp extrahiert die Tonspur mit FFmpeg (`download_executor.py`,
  `FFmpegExtractAudio`; `AUDIO_FORMAT`, `AUDIO_QUALITY`).
- Lautheit: nur ein ReplayGain-Tag (`rsgain`, ersatzweise FFmpeg-Analyse); der
  Audiostrom bleibt unverändert. Ziel für Musik −16 LUFS.
- `utils/audio_enhancer.py::normalize_loudness` (Re-Encode) wird in der
  Download-Pipeline nicht mehr verwendet; `get_target_lufs` schon.

## Nachträgliche Reparatur
Cover, Lyrics und ReplayGain für bestehende Dateien:
[Library Repair](../library/LIBRARY_REPAIR.md) §5a, §6b, §6e.

## Tests
`tests/test_cover_*.py`, `tests/test_lyrics_*.py`, `tests/test_genius_*.py`
