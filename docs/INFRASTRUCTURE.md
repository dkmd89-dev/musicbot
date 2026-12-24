# MusicBot — Infrastruktur und Deployment

[Index](INDEX.md) · Status: **CURRENT**

## Prozesse (systemd auf dem Produktivrechner)

| Unit | Aufgabe | Start |
|---|---|---|
| `bot.service` | Telegram-Bot inkl. Hintergrundaufgaben | `python bot.py`, `Restart=always` |
| `control-center.service` | Web-Oberfläche | `uvicorn control_center.app:app --host 127.0.0.1 --port 8420` |
| `bot-logs.service` | tmux-Sitzung mit `tail -F bot.log` | Komfort, keine Funktion |

Die Unit-Dateien liegen unter `/etc/systemd/system/` und sind nicht Teil des
Repositorys. Navidrome läuft als Docker-Container; Scans löst
`utils/navidrome_scan_trigger.py` aus.

## Installation
Python 3.12 laut README (der Entwicklungsrechner läuft mit 3.14), Systempaket `ffmpeg` (optional `rsgain`), dann
`pip install -r requirements.txt` und eine `.env` ([Konfiguration](infrastructure/CONFIGURATION.md)).
Es gibt keine CI-Pipeline und kein Container-Image im Repository.

## Deployment
Code im Produktivverzeichnis aktualisieren, dann `bot.service` und
`control-center.service` neu starten. Ein Neustart ist auch nötig, damit geänderte
Mapping-Dateien wirken.

## Dateisystem
| Pfad (relativ zu `BASE_DIR`) | Inhalt |
|---|---|
| `cache/downloads`, `cache/prozess`, `cache/fail`, `cache/archiv` | Arbeitsverzeichnisse |
| `cache/metadata_cache`, `duplicate_cache`, `lyrics_cache`, `download_history` | Caches und Verlauf |
| `data/` | `user_data.json`, Zustände, Mapping-Backups |
| `history/` | Play-History, Diagramme |
| `logs/` | Logdateien |
| `mapping/` | Fachregeln (nicht versioniert) |

Library und Podcasts liegen außerhalb (`LIBRARY_DIR`, `PODCAST_DIR`).

## Gleichzeitiger Zugriff
Bot, Web-Dienst und CLI teilen Dateien: `utils/file_lock.py::cross_process_lock`,
atomares Schreiben (`utils/atomic_file.py`), eigener Repair-Lock
(`services/library_repair/run_tracking.py`), Download-Slots.

## Logging
`logger.py`: Konsole (ab INFO) und rotierende Datei (ab DEBUG, 2 MB, 5 Kopien;
Modul-Logs 3 Kopien).
Bot → `bot.log`, Web-Dienst → `control_center.log`, dazu Modul-Logs. Secrets dürfen
nie geloggt werden (`CLAUDE.md` §12). Ansicht: [Logs](control-center/LOGS.md).

## Backup und Wiederherstellung
| Gegenstand | Mechanismus |
|---|---|
| Bot-Verzeichnis, Library | `services/backup_admin.py` (Telegram und Web), Ziel `BACKUP_DEST_DIR`, höchstens `BACKUP_MAX_KEEP` |
| Mapping-Editor (Kanal-Genres, Genre-Aliase, Genre-Filter, Spezialkanäle, Genre-Hierarchie) | Kopie vor dem Schreiben in `data/mapping_backups/` (20 Versionen); Restore im Control Center |
| Artist-Mappings, Auto-Learn-Aliase und -Featured, Artist-Genres, Discogs-IDs | Kopie in `data/mapping_backups/`; **kein** Restore im Control Center |
| Learn Genre (inkl. Übernahme nach `artist_genre.yaml`), Whitelist der Mapping-Prüfung | Kopie in `mapping/backups/`; **kein** Restore im Control Center |
| Reparaturen | Datei-Backup und Journal je Lauf ([Library Repair](library/LIBRARY_REPAIR.md)) |

Für Bot-/Library-Archive gibt es **keine** Restore-Funktion; die Wiederherstellung
ist manuelles Entpacken. `cache`, `.git` und `library` sind im Bot-Backup
ausgeschlossen (`BACKUP_EXCLUDE_PATTERNS`).

## Zugehörige Dokumentationen
[Reverse Proxy](infrastructure/REVERSE_PROXY.md) · [Konfiguration](infrastructure/CONFIGURATION.md) ·
[Administration](control-center/ADMINISTRATION.md)
