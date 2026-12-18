# MusicBot

Privat entwickelter Telegram-Bot für Musik-Download (YouTube), automatische Metadaten-Anreicherung (Artist, Genre, Cover, Lyrics), Library-Organisation und Steuerung eines [Navidrome](https://www.navidrome.org/)-Servers.

Historisch organisch gewachsenes Hobbyprojekt — siehe [`CLAUDE.md`](CLAUDE.md) für die Engineering-Leitlinien und [`docs/MusicBot_ENGINEERING_BASELINE_v13.md`](docs/MusicBot_ENGINEERING_BASELINE_v13.md) für den eingefrorenen technischen Referenzpunkt (Freeze 2026-09-30 — Architektur, Testabdeckung, Security, Technical Debt; löst [`docs/archive/MusicBot_ENGINEERING_BASELINE_v12.md`](docs/archive/MusicBot_ENGINEERING_BASELINE_v12.md) ab). Der laufende Stand aller offenen/zurückgestellten Punkte steht in [`docs/FINDINGS_INDEX.md`](docs/FINDINGS_INDEX.md).

---

## Was der Bot macht

- Nimmt YouTube-Links per Telegram entgegen (auch Playlists; YouTube-Videos aus bekannten Podcast-Kanälen werden automatisch erkannt und gesondert einsortiert)
- Lädt Audio via [`yt-dlp`](https://github.com/yt-dlp/yt-dlp) herunter
- Reichert Metadaten an: Artist-Normalisierung, Genre-Erkennung (MusicBrainz/Last.fm-Tags, Mapping-Regeln, Fuzzy-Matching), Lyrics (Genius), Cover-Art (Cover Art Archive, Fanart.tv, Apple Music, Deezer, YouTube-Thumbnail als Fallback-Kette)
- Erkennt Duplikate über mehrere Ebenen (URL, YouTube-ID, Artist+Titel, Library-Abgleich)
- Organisiert die fertige Datei in der Musik-Library (Dateiname, Verzeichnisstruktur, ID3/MP4-Tags)
- Steuert einen laufenden Navidrome-Server (Scan anstoßen, Status abfragen, Bibliothek durchsuchen) über die Subsonic-API
- Bietet ein Telegram-Menüsystem für Statistiken, Nutzerverwaltung, Logs und Backups (rollenbasiert: Owner/Admin/User), inkl. eines Download-Control-Centers mit Live-Fortschritt und Hard-Cancel für laufende Downloads (Details: [`docs/MusicBot_TELEGRAM_MENU_SYSTEM.md`](docs/MusicBot_TELEGRAM_MENU_SYSTEM.md))
- Family Hub für explizit konfigurierte Familienmitglieder (keine automatische Zuordnung): Familien-Statistik (Top Songs/Künstler, Statistik pro Person, Musik-Champion, Hörzeiten, Monatsentwicklung — aggregiert aus der bestehenden Play-History, keine zweite Statistik-Engine), ein bot-interner Familien-Chat, sowie eine tägliche Familien-Musik-Challenge mit Punktestand (Details: [`docs/MusicBot_TELEGRAM_MENU_SYSTEM.md`](docs/MusicBot_TELEGRAM_MENU_SYSTEM.md) Abschnitt 6)
- Prüft und repariert die eigene Library selbstständig: read-only Health-Scan + sichere Reparaturen über den Telegram-Menüpunkt „🩺 MusicBot Doctor" (Admin-only), löst nach erfolgreichen Reparaturen automatisch einen Navidrome-Scan aus, zeigt eine Library-Statistik-Übersicht (Tracks/Albums/Artists/Genre-Verteilung) und führt pro Download eine Metadata-Checkliste im Verlauf mit (Details: [`docs/LIBRARY_HEALTH.md`](docs/LIBRARY_HEALTH.md), [`docs/LIBRARY_REPAIR.md`](docs/LIBRARY_REPAIR.md))

## Architektur (vereinfacht)

```text
Telegram
   ↓
ExtendedBot (bot.py)
   ↓
RichMenuHandler
   ↓
DownloadHandler
   ↓
YouTube (yt-dlp)
           ↓
   Metadata-Pipeline (EnhancedMetadataProcessor)
           ↓
   Artist / Title / Genre
           ↓
   MusicBrainz / Last.fm / Genius (Lyrics) / Cover-Quellen
           ↓
   Audio-Verarbeitung (FFmpeg)
           ↓
   Tags / Dateiname / Library
           ↓
   Navidrome (Subsonic-API)
```

Ausführlicher, mit Datenfluss/Fehlerbehandlung pro Bereich: [`CLAUDE.md`](CLAUDE.md), Abschnitt 4–5.

## Projektstruktur

| Verzeichnis | Inhalt |
|---|---|
| `bot.py` | Einstiegspunkt — initialisiert Telegram-Application, Error-Handler, `RichMenuHandler` |
| `config.py` | Zentrale Konfiguration, lädt Secrets aus `.env` |
| `klassen/` | `download_handler.py` — zentraler Download-Orchestrator (YouTube), einziges verbliebenes Modul in diesem Verzeichnis |
| `services/downloader/` | Download-Pipeline: `downloader.py`, `playlist_processor.py`, `download_utils.py`, `download_result_reporter.py`, `download_artifact_cleanup.py`, `download_history.py` (Verlauf mit Metadata-Checkliste pro Download), `download_quality_guard.py` (Beobachtungs-Check für Dauer/Bitrate der fertigen Datei, rein Logging, kein Reject), `progress_tracker.py`, `errors.py`, `metadata_result_translator.py`, `models.py` (neutrale Datenmodelle, u. a. `DuplicateEntry`), sowie `download/` mit den ausgelagerten Orchestrierungs-Modulen (Cache/Jahr/Channel/Executor/Formatters) |
| `services/metadata/` | Metadaten-Pipeline (ARCH-010): `enhanced_metadata_processor.py` als Facade, sowie die Unterprozessoren `album_processor.py`, `artist_processor.py`, `auto_learn.py`, `cache.py`, `cover_processor.py`, `genre_processor.py`, `lyrics_processor.py`, `tag_writer.py`, `title_cleaner.py`, `models.py` |
| `services/clients/` | Reine externe Integrationsadapter (keine Telegram-Präsentation, keine Fachlogik): `genius_client.py`, `lastfm_client.py`, `musicbrainz_client.py`, `navidrome_api.py` |
| `services/duplicate/` | Duplicate-Detection-Kern (ARCH-018, Telegram-frei): `detector.py` (URL-/Content-/Parser-/Library-Fallback-Kaskade, nutzt seit P1 denselben `ArtistProcessor`/`ArtistNormalizer`-Pfad wie `services/metadata/`), `cache.py` (JSON-Persistenz-Cache), `classification.py`, `resolution.py`, `execution.py` |
| `services/library_health/` | Read-only Library-Health-Scanner (Muster wie `services/duplicate/`): Discovery + Per-Datei-Analyse (Metadata/Artwork/Lyrics/Audio/Loudness/Genre/Multi-Artist/Struktur) + Group-Analyse (Album-/Artist-Konsistenz, Duplicate-Klassen) + deterministischer Health-Score. Erzeugt nur einen Report, keine Mutationen (technisch nachgewiesen). Details: [`docs/LIBRARY_HEALTH.md`](docs/LIBRARY_HEALTH.md) |
| `services/library_repair/` | Leitet aus dem Health-Report konkrete Reparaturaktionen ab und führt sie aus: Planner (Issue-Code → Repair-Level, read-only) + 7 Executoren (Tag-Fixes, Renames, Cover, Album-Cover-Vereinheitlichung, MusicBrainz-IDs/ISRC, volle Neuverarbeitung, ReplayGain) mit Per-Datei-Backup außerhalb der Library, Audio-Essenz-Verifikation, Rollback bei Fehler und Append-Only-Journal; Duplicate-Auflösung dockt separat an `scripts/resolve_duplicates.py` an. Automatischer Navidrome-Scan nach `--apply` mit echter Änderung. `doctor_runner.py` orchestriert Health-Scan + SAFE_AUTOMATIC-Apply als Subprozesse für den Telegram-Menüpunkt „MusicBot Doctor". Seit ARCH-032 zusätzlich eine zweite, Command-getriebene „Library-Maintenance-Actions"-Schicht (kein Health-Finding-Bezug): Artist-Casing-Korrektur, Legacy-Genre-Bereinigung, gezieltes Genre-Setzen — `artist.py`/`genre.py` (Domain) + drei neue Executor-Funktionen + geteiltes `run_tracking.py` (Lock/Journal/Run-Index mit dem Finding-Flow), erreichbar über `scripts/library_repair.py --maintenance-action` und den Telegram-Menüpunkt „🧹 Library-Wartung". Alle Executoren gegen die Produktions-Library gelaufen. Details: [`docs/LIBRARY_REPAIR.md`](docs/LIBRARY_REPAIR.md) |
| `services/` (übrige Dateien) | `statistik_service.py` (dünne Fassade) + `services/statistik/` (`play_history_repository.py`, `play_history_poller.py`, `statistics_calculator.py`, `chart_renderer.py`) |
| `services/family/` | Family Hub (Telegram-frei): `family_service.py`/`family_repository.py` (Membership/Berechtigung), `family_stats_service.py` (Familien-Statistik, wiederverwendet `PlayHistoryRepository`/`StatisticsCalculator` unverändert), `family_chat_service.py`/`family_message_repository.py` (bot-interner Chat), `family_challenge_service.py`/`family_challenge_repository.py` (tägliche Musik-Challenge). Details: [`docs/MusicBot_TELEGRAM_MENU_SYSTEM.md`](docs/MusicBot_TELEGRAM_MENU_SYSTEM.md) Abschnitt 6 |
| `handlers/` | Telegram-Handler: Menüsystem (`handlers/menu/`), Admin-Funktionen (`handlers/admin/`), Navidrome-Menü, Statistik (inkl. Library-Übersicht), Family Hub (`family_stats_handler.py`, `family_chat_handler.py`, `family_challenge_handler.py` + `family_challenge_scheduler.py`), MusicBot Doctor (`library_doctor_handler.py`), Fehlerbehandlung |
| `control_center/` | Web-Control-Center (FastAPI, eigener Prozess neben `bot.py`): `app.py` (App-Factory), `routers/` (`health.py`/`findings.py`/`auth.py`/`ui.py`), `schemas/` (dünne Pydantic-Response-Modelle, kein 1:1-Durchreichen interner Reports), `dependencies.py` (Telegram-Login-Widget-Auth, Sessions), `templates/dashboard.html` (Jinja2 + Vanilla-JS). Ruft ausschließlich bestehende `services/`-Funktionen auf, keine eigene Fachlogik. Details: [`docs/audits/CONTROL_CENTER_ARCHITECTURE_2026-09-15.md`](docs/audits/CONTROL_CENTER_ARCHITECTURE_2026-09-15.md) |
| `utils/` | Wiederverwendbare Bausteine: `genre_map.py`, `artist_map.py`, `filenamefixer.py`, `helpers.py`, Caches (`lyrics_cache.py` u. a.), Singleton-Basisklasse, sowie lokale technische Runner ohne Telegram-/API-Kopplung (`navidrome_scan_trigger.py`, `audio_enhancer.py`) |
| `mapping/` | YAML-/JSON-Dateien mit Fachlogik (Genre-/Artist-Regeln) — **keine belanglose Konfiguration**, siehe unten |
| `scripts/` | Eigenständige Wartungs-Tools, die außerhalb des Bot-Laufzeitbetriebs auf isolierten Testdaten bzw. (mit expliziten Sicherheitsgates) gegen die Produktions-Library arbeiten, z. B. `reprocess_artist_metadata.py` — bestehende Library-Tracks erneut durch die Metadaten-Pipeline laufen lassen (Tags/Cover/Lyrics/Genre/Multi-Artist/MusicBrainz), ohne Download, ohne Audio-Reencoding (Details: [`docs/METADATA_REPROCESSING.md`](docs/METADATA_REPROCESSING.md)); sowie `library_health_check.py` (read-only Health-Report) und `library_repair.py` (Reparatur-Plan/-Ausführung aus dem Health-Report, Details: [`docs/LIBRARY_REPAIR.md`](docs/LIBRARY_REPAIR.md)) |
| `tests/` | 7217 Tests (pytest), 0 bekannte Fehlschläge, 1 umgebungsbedingt übersprungen, 11 subtests passed (Stand 2026-09-30, v13-Freeze — Details: [`docs/MusicBot_ENGINEERING_BASELINE_v13.md`](docs/MusicBot_ENGINEERING_BASELINE_v13.md)) — Characterization-Tests für die Produktionsklassen |
| `docs/` | Engineering-Baseline v10 (eingefrorener Referenzpunkt, Freeze 2026-09-14, löst [`archive/MusicBot_ENGINEERING_BASELINE_v9.md`](docs/archive/MusicBot_ENGINEERING_BASELINE_v9.md) ab) + [`FINDINGS_INDEX.md`](docs/FINDINGS_INDEX.md) (lebender aktueller Stand) + [`MusicBot_PHASE3_MUSIC_QUALITY_LIBRARY_INTELLIGENCE.md`](docs/archive/MusicBot_PHASE3_MUSIC_QUALITY_LIBRARY_INTELLIGENCE.md) (Phase 3, CLOSED) + Findings-Audits (P0-Metadata/Duplicate-Detection, Artist-Identity-Resolution, Download Pipeline Stability, Metadata Quality, Einzelfunde) + Telegram-Menü-System-Doku + Reprocessing-Tool-Doku + ARCH-Characterization-Dokumente (historisch), siehe [`docs/INDEX.md`](docs/INDEX.md) |

## Setup

**Voraussetzungen:** Python 3.12, `ffmpeg` (Systempaket, für Audio-Konvertierung), ein laufender Navidrome-Server (optional, aber für die Navidrome-Funktionen nötig).

```bash
pip install -r requirements.txt
```

Für Tests zusätzlich:

```bash
pip install -r requirements-dev.txt
```

Konfiguration erfolgt über eine `.env`-Datei im Projektwurzel-Verzeichnis (wird von `config.py` automatisch geladen). Relevante Variablen (siehe `config.py` für die vollständige, kommentierte Liste inkl. Defaults):

```text
BOT_TOKEN=                  # Telegram Bot-Token (erforderlich)
OWNER_USER_ID=               # Telegram-User-ID des Bot-Owners (erforderlich)
ADMIN_USER_IDS=               # Kommagetrennte Liste weiterer Admin-User-IDs
ADMIN_CHAT_ID=

NAVIDROME_URL=
NAVIDROME_USER=
NAVIDROME_PASS=
NAVIDROME_CONTAINER_NAME=

GENIUS_ACCESS_TOKEN=          # optional, für Lyrics
LASTFM_API_KEY=               # optional, für Genre-Tags
LASTFM_API_SECRET=
FANART_API_KEY=               # optional, für Cover-Fallback

AUDIO_FORMAT=                 # z.B. m4a
AUDIO_QUALITY=                # z.B. 192
LOG_LEVEL=
DEBUG_MODE=

FAMILY_CHALLENGE_TIME=        # optional, HH:MM lokale Bot-Zeit, Default 20:00

BOT_USERNAME=                  # optional, für Control-Center-Login-Widget (ohne @)
CONTROL_CENTER_DEV_AUTH_BYPASS=  # optional, NUR lokale Entwicklung, siehe unten
```

## Bot starten

```bash
python3 bot.py
```

## Control Center starten (optional, Web-UI)

Eigener Prozess neben dem Bot. Lokal ohne Reverse-Proxy/TLS oder produktiv hinter nginx unter `/controlcenter/` (Konfiguration und Header: [`docs/CONTROL_CENTER_REVERSE_PROXY.md`](docs/CONTROL_CENTER_REVERSE_PROXY.md)) (das Telegram-Login-Widget braucht produktiv eine bei BotFather hinterlegte HTTPS-Domain, siehe [`docs/audits/CONTROL_CENTER_ARCHITECTURE_2026-09-15.md`](docs/audits/CONTROL_CENTER_ARCHITECTURE_2026-09-15.md) Abschnitt 3/7):

```bash
CONTROL_CENTER_DEV_AUTH_BYPASS=true python3 -m uvicorn control_center.app:app --host 127.0.0.1 --port 8420
```

Danach `http://127.0.0.1:8420/` öffnen — mit gesetztem `CONTROL_CENTER_DEV_AUTH_BYPASS` ohne Telegram-Login direkt als Owner angemeldet (**niemals in einer von außen erreichbaren Umgebung aktivieren**, siehe `config.py::Config.CONTROL_CENTER_DEV_AUTH_BYPASS`-Docstring). Aktuell verfügbar: Library-Health-Dashboard (mind. Rolle User) und Findings-Übersicht (mind. Rolle Admin, `GET /api/v1/library/findings`) — read-only.

## Tests ausführen

```bash
python -m pytest tests/ -q
```

`pytest-asyncio` (siehe `requirements-dev.txt`) wird für die `@pytest.mark.asyncio`-Tests in `tests/test_suite.py` benötigt. Aktueller Teststand siehe [`docs/MusicBot_ENGINEERING_BASELINE_v13.md`](docs/MusicBot_ENGINEERING_BASELINE_v13.md).

## Mapping-Dateien

Die YAML-/JSON-Dateien in `mapping/` (Genre-Aliase, Genre-Hierarchie, Genre-Overrides, Genre-Filter, Genre-Regeln, Artist-Genre-Zuordnungen, Artist-Overrides, bekannte Artists, Special-Channels, Channel-Genre) steuern reales fachliches Verhalten — welches Genre ein Track bekommt, wie ein Artist-Name normalisiert wird, ob ein Kanal als Podcast erkannt wird. Änderungen daran werden wie Code-Änderungen behandelt: mit konkreten Vorher/Nachher-Beispielen und Tests, nicht als Bulk-Edit. Details siehe `CLAUDE.md`, Abschnitt 10. Fünf davon (Channel-Genre, Genre-Aliase, Genre-Overrides, Genre-Filter, Special-Channels) sind im Control Center unter **Mappings** bearbeitbar (Artist-Overrides, Known Artists und Case-Preserve unter **Mapping Checks**, siehe `docs/CONTROL_CENTER_MAPPING_MANAGEMENT.md` §12) — mit Vorschau/Diff, Etag, Backup und Restore, Anzeige „gespeichert vs. vom Bot angewendet“ und optionalem YAML-Editor; siehe `docs/GENRE_SYSTEM.md` §3.1.

## Entwicklung

Dieses Projekt wird nicht neu geschrieben, sondern kontrolliert weiterentwickelt: bestehendes Verhalten zuerst verstehen und mit Characterization-Tests absichern, dann verbessern. Die verbindlichen Arbeitsregeln stehen in [`CLAUDE.md`](CLAUDE.md). [`docs/MusicBot_ENGINEERING_BASELINE_v13.md`](docs/MusicBot_ENGINEERING_BASELINE_v13.md) ist der eingefrorene technische Referenzpunkt zum Freeze-Zeitpunkt 2026-09-30 (7217 passed/0 failed — löst [`docs/archive/MusicBot_ENGINEERING_BASELINE_v12.md`](docs/archive/MusicBot_ENGINEERING_BASELINE_v12.md), eingefrorener Stand vom 2026-09-29 mit 6576 passed/0 failed, ab; ältere Baselines bleiben unter [`docs/archive/`](docs/archive/) unverändert bestehen). Der tatsächlich *aktuelle* Stand aller offenen/zurückgestellten Punkte steht laufend gepflegt in [`docs/FINDINGS_INDEX.md`](docs/FINDINGS_INDEX.md). Ältere Architektur-Analysen (ARCH-xxx/POST-ARCH-xxx) liegen vollständig erhalten unter [`docs/archive/`](docs/archive/), siehe [`docs/INDEX.md`](docs/INDEX.md).
