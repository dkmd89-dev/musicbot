# Control Center — Artist-Detail

[Hauptdokumentation](../CONTROL_CENTER.md) · [API-Referenz](API_REFERENCE.md) · [Index](../INDEX.md)

## Zweck
`/library/{artist}`: alle Alben und Tracks eines Artists und sämtliche
Metadaten-Aktionen dafür.

## Funktionsumfang
| Aktion | API (Präfix `/api/v1`) | Ausführung |
|---|---|---|
| Artist-Casing korrigieren, Artist umbenennen | `admin/maintenance/artist-casing`, `…/artist-rename` | `maintenance_service` |
| Titel, Album, Album-Artist, Jahr, Tracknummer, Feature-Artists ändern | `admin/maintenance/{title,album,albumartist,year,track-number,feature-artists}-edit` | `maintenance_service` |
| Legacy-Genres bereinigen | `admin/maintenance/legacy-genre-cleanup` | `maintenance_service` |
| Genre in Dateien schreiben | `library/artists/{artist}/genre-preview`, `…/set-genre` | `maintenance_service` |
| Genre-Mapping (Primary/Secondary) festlegen | `library/artists/{artist}/genre-mapping` | `services/library_repair/genre.py` |
| Cover einbetten / automatisch suchen | `admin/maintenance/cover-edit` | `services/library_repair/cover_embed.py` |
| Lyrics suchen und reparieren | `library/artists/{artist}/lyrics` | `lyrics_repairs.py` |
| Genre revalidieren, Duplikat-Check, MusicBrainz-IDs nachtragen | `jobs/genre-revalidation-*`, `jobs/duplicate-check`, `jobs/repair-level3` | Jobs |
| „In Discover öffnen“ (Analyse: Plays, Genres, BPM, Discogs) | keine, Link auf `/discover?tab=artist-intelligence&artist=` | [Music Intelligence](../MUSIC_INTELLIGENCE.md) |

Schreibende Aktionen folgen dem Muster **Vorschau → Bestätigung → Ausführen**;
Details zu Backup, Verifikation und Journal in [Library Repair](../library/LIBRARY_REPAIR.md)
(§11, §14–§18). Mindestrolle: ADMIN.

## Implementierung
`templates/library_artist_detail.html`; `static/pages/library_artist*.js`;
`routers/admin_maintenance.py`, `admin_cover.py`, `metadata_actions.py`,
`library_artist_lyrics.py`, `library_overview.py`.

## Berechtigungen und Fehlerverhalten
Daten und Aktionen: ADMIN. Die verlinkte Analyse in Discover: USER.

- `404 ARTIST_NOT_FOUND`/`LIBRARY_REPORT_MISSING`: Artist nicht im Report bzw. kein Report.
- `409 REPAIR_ALREADY_RUNNING`: eine andere Reparatur hält den Lock.
- `422 MAINTENANCE_VALIDATION_ERROR`: ungültige Eingabe im Editor.
- `413`/`415`: Cover zu groß bzw. falsches Format.

Allgemeines Verhalten bei `401`/`403` und Netzwerkfehlern:
[Control Center](../CONTROL_CENTER.md#fehlerverhalten).

## Tests
`tests/test_control_center_artist_page.py`, `…_admin_maintenance_api.py`,
`…_genre_mapping_api.py`, `…_genre_revalidation_jobs.py`, `…_duplicate_check_job.py`,
`…_discover_page.py` (Link zu Discover)
