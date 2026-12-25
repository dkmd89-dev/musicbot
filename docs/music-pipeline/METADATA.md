# Music Pipeline — Metadaten-Verarbeitung

[Hauptdokumentation](../MUSIC_PIPELINE.md) · [Index](../INDEX.md)

## Komponente
`services/metadata/enhanced_metadata_processor.py::EnhancedMetadataProcessor.process_single_track`
ist die Fassade über die Unterprozessoren.

## Schritte
Die Nummern entsprechen den Logzeilen.

| Schritt | Inhalt | Modul |
|---|---|---|
| 1–2 | Start, Cache-Prüfung | `cache.py` |
| 3–5 | Basisdaten, Titel parsen, Artist-Map-Fallback | `utils/youtube_parser.py`, `utils/artist_map.py` |
| 5.5–5.6 | Spezialkanal-Vorprüfung, Roh-Artist bereinigen | |
| 6 | Artist bestimmen (inkl. „Titel - Artist“-Tausch, Kollaborationen) | [Artist & Titel](ARTIST_TITLE.md) |
| 7 | Titel bereinigen | `title_cleaner.py` |
| nach 7 | [Discogs](DISCOGS_INTEGRATION.md): Artist-IDs für Haupt- und Featured-Artists auflösen; für den Hauptartist ggf. Secondary-Genres ins Mapping schreiben. Läuft auch bei Cache-Treffern. | `discogs_artist_id_resolver.py`, `discogs_genre_secondary.py` |
| 8 | Duplikat-Hinweis | |
| 9 | Genre | [Genre-System](../GENRE_SYSTEM.md) |
| 9b | MusicBrainz-IDs aus der Genre-Bestimmung übernehmen (nur leere Felder) | `enhanced_metadata_processor.py` |
| 10 | Lyrics | `lyrics_processor.py` |
| 11a | Fehlen die IDs noch: MusicBrainz-Metadaten und IDs abfragen (nicht bei Spezialkanälen), sonst vorhandene IDs weiterverwenden | `album_processor.py::fetch_album_from_musicbrainz` |
| 11b | Cover-Art anhand der IDs und weiterer Quellen suchen; ein bereits vorhandenes Cover bleibt | `cover_processor.py::get_cover_art` |
| 12–13 | Album, Jahr, Tracknummer | `album_processor.py` |
| 14–15 | Quelldatei prüfen, Spezialkanal-Regeln | |
| 15b | ReplayGain-Tag (kein Re-Encode) | `loudness_replaygain.py` |
| 16 | Verschieben in die Library | `utils/filenamefixer.py` |
| 17 | Tags schreiben | `tag_writer.py` |
| 18 | Ergebnis (`MetadataResult`), Abbruch bei Dateikonflikt | `models.py` |
| 19–19d | Cache, Auto-Learn, Feature-Artists, Identity-Index auffrischen | `cache.py`, `auto_learn.py` |
| 20 | Erfolgsmeldung | |

Die Reihenfolge ist fachlich relevant und darf nicht ohne Tests geändert werden.

## Jahr bei Einzel-Downloads
| Reihenfolge | Quelle |
|---|---|
| 1 | MusicBrainz-Release-Gruppe (Single, EP, Album ohne Live, Sampler, Remix) mit gleichem Titel und Artist: frühestes Datum |
| 2 | YouTube: Erscheinungsjahr, sonst Upload-Jahr |

Ist das YouTube-Jahr früher als das von MusicBrainz, gilt es. Titel mit Zusätzen
wie „Remix“, „Live“ oder „Version“ bekommen kein Originaljahr. Das Datum des
Aufnahmen-Treffers zählt nicht, weil er eine Live- oder Sampler-Fassung sein kann.
Alben und Playlists sind davon unberührt.

## Cache
- Lookup über die **YouTube-Video-ID**, weil Artist und Titel erst später bereinigt
  werden. Ein Eintrag zählt nicht, wenn seine Library-Datei fehlt.
- Ablage `cache/metadata_cache/` (`utils/metadata_cache.py`). Einträge haben **kein
  Ablaufdatum**, es gibt keine Obergrenze. `METADATA_CACHE_TTL` und
  `METADATA_CACHE_MAX_ENTRIES` aus `config.py` werden nicht gelesen.
- Leere und korrupte Dateien werden beim Lesen gelöscht. `MetadataCache.cleanup()`
  entfernt zusätzlich Einträge ohne Library-Datei; ein automatischer Aufruf im
  laufenden Bot wurde nicht gefunden.
- Einzelne Titel entfernt das interaktive `scripts/cleanup_track_cache.py`.

## Ablage in der Library
`FilenameFixerTool.build_final_path`:

| Fall | Pfad |
|---|---|
| Single | `<library>/<Hauptartist>/Singles/<Jahr> - <Titel>.<ext>` |
| Album/Playlist | `<library>/<Hauptartist>/<Jahr> - <Album>/<NN> - <Titel>.<ext>` |
| Spezialkanal (Compilation u. a.) | `<library>/<Kategorie>/<Kanal>/<Artist> - <Titel>.<ext>` |
| Podcast | `<PODCAST_DIR>/<Kanal>/[<Playlist>/]<Titel>.<ext>` |

Fehlt das Jahr, steht `####`. Pfade außerhalb der Wurzeln werden abgewiesen
(`_ensure_within_roots`). Spezialkanäle stehen in `mapping/special_channel.yaml`
(Fallback `Config.SPECIAL_CHANNELS`).

## Fehlerverhalten
Externe Dienste dürfen ausfallen: Lyrics, Cover, ReplayGain und Discogs sind nicht
kritisch. Ergebnis ist immer ein `MetadataResult` mit `success` und ggf. `error`.

## Tests
`tests/test_enhanced_metadata_processor*.py`, `tests/test_album_processor.py`,
`tests/test_tag_writer*.py`

Hintergrund: [Characterization von `process_single_track`](../audits/ENHANCED_METADATA_PROCESSOR_PROCESS_SINGLE_TRACK_2026-09-01.md).
