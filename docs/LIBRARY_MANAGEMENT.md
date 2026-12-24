# MusicBot — Library-Pflege

[Index](INDEX.md) · Status: **CURRENT**

## Zweck
Die bestehende Musikbibliothek prüfen und reparieren — getrennt von der
Download-[Pipeline](MUSIC_PIPELINE.md).

## Ablauf
```text
Library Health (read-only Report) → Findings → Repair-Plan → Ausführung → Navidrome-Scan
                         Library-Maintenance (gezielte Änderungen, ohne Finding)
```

## Bedienwege
| Weg | Einstieg |
|---|---|
| CLI | `scripts/library_health_check.py`, `library_health_review.py`, `library_repair.py`, `resolve_duplicates.py`, `revalidate_genre.py` |
| Telegram | Administration → Bibliothek & Navidrome |
| Web | [Health & Repair](control-center/HEALTH_REPAIR.md), [Artist-Detail](control-center/LIBRARY_ARTIST.md) |

## Zugehörige Dokumentationen
| Dokumentation | Inhalt |
|---|---|
| [Library Health](library/LIBRARY_HEALTH.md) | Scanner, Issue-Codes, Score, Findings |
| [Library Repair](library/LIBRARY_REPAIR.md) | Executoren, Backup/Rollback, Maintenance, Metadaten-Editor |
| [Duplikat-Bereinigung](audits/DUPLICATE_RESOLUTION_ARCHITECTURE_2026-09-01.md) | Entscheidungsregeln (Audit mit historischem Codestand) |
| [Metadata Reprocessing](archive/METADATA_REPROCESSING.md) | **entfernt**, nur Historie |
| [BPM Analyzer](music-intelligence/BPM_ANALYZER.md) | BPM-Tags analysieren und schreiben |

Architekturentscheidungen: [`adr/`](adr/), Übersicht Telegram-Integration:
[`designs/`](designs/library-repair-telegram-integration-overview.md).
