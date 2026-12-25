# Music Pipeline — Duplikat-Erkennung

[Hauptdokumentation](../MUSIC_PIPELINE.md) · [Index](../INDEX.md)

## Komponenten
| Datei | Aufgabe |
|---|---|
| `services/duplicate/detector.py` | Prüfung und Registrierung beim Download |
| `services/duplicate/cache.py` | `url_duplicates.json`, `content_duplicates.json` in `cache/duplicate_cache/` |
| `services/duplicate/admin.py` | Statistik und Leeren (Telegram und Web) |
| `handlers/duplicate_handler.py` | Telegram-Darstellung |

## Prüfstufen (`check_for_duplicates`)
| Stufe | Ergebnis |
|---|---|
| 1. URL-Hash im Cache | `url` |
| 2. URL gerade in Bearbeitung | `in_flight` |
| 3. normalisierter Artist + Titel im Cache oder in Bearbeitung | `content`, `in_flight` |
| 4. aus dem YouTube-Titel geparster Artist + Titel | Cache-Treffer |
| 5. Library-Suche (`check_library_duplicate`) | vorhandene Datei (`library`) |
| kein Treffer | URL und Inhalt werden reserviert |

Artist und Titel stammen aus einer yt-dlp-Vorabfrage (ohne Download). Scheitert sie
oder ist es eine Playlist, wirkt nur die URL-Stufe; Playlist-Tracks werden einzeln
in der Pipeline geprüft.

Bei Einzel-Links findet Stufe 5 auch nummerierte Album-Dateien (`06 - Titel`) und
prüft zusätzlich den geparsten Titel („Artist x Gast - Titel“). Bei Playlists nicht:
Sonst würde ein gleichnamiger Titel eines anderen Albums übersprungen und das Album
bliebe unvollständig.

## Grenzen
`in_flight` gilt nur innerhalb eines Prozesses; Bot und Control Center können
denselben Link parallel laden ([Findings](../FINDINGS_INDEX.md)).

## Abgrenzung
Die Bereinigung bereits vorhandener Duplikate ist ein eigener Ablauf:
[Architektur](../audits/DUPLICATE_RESOLUTION_ARCHITECTURE_2026-09-01.md),
`scripts/resolve_duplicates.py`, [Duplikat-Check](../library/LIBRARY_HEALTH.md).

## Tests
`tests/test_duplicate*.py`
