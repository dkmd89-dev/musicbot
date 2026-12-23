# MusicBot — Telegram-Bot

[Index](INDEX.md) · Status: **CURRENT**

## Zweck

Der Telegram-Bot (`bot.py`, Klasse `ExtendedBot`) ist die erste Oberfläche von
MusicBot: Downloads per Link, Statistiken, Navidrome-Mediathek, Family Hub und
Administration.

## Aufbau

```text
Telegram → ExtendedBot (bot.py) → RichMenuHandler → RichMenuSystem
                                        ↓                ↓
                                 DownloadHandler    handlers/menu/actions/*
                                 (klassen/)         handlers/*.py → services/
```

| Teil | Datei |
|---|---|
| Einstieg, Hintergrundaufgaben | `bot.py` |
| Handler-Registrierung, URL- und Texteingaben | `handlers/menu/rich_menu_handler.py` |
| Menübaum, Callback-Dispatch | `handlers/menu/rich_menu_system.py`, `definitions.py`, `rendering.py` |
| Aktionen je Bereich | `handlers/menu/actions/` |
| Start/Hilfe-Texte | `handlers/menu/content/` |
| Fehlerbehandlung | `handlers/enhanced_error_handler.py` |
| Formatierung (MarkdownV2) | `helfer/markdown_helfer.py` |

## Befehle

| Befehl | Zweck | Registriert in |
|---|---|---|
| `/start`, `/menu`, `/help` | Begrüßung, Hauptmenü, Hilfe | `rich_menu_handler.py` |
| `/error_stats`, `/error_report`, `/recent_errors`, `/reset_error_stats` | Fehlerverwaltung (Admin) | `enhanced_error_handler.py` |

Im Telegram-Befehlsmenü eingetragen sind `start`, `menu`, `help`, `status`,
`error_stats`, `error_report`. Für `/status` ist **kein** `CommandHandler`
registriert ([Findings](FINDINGS_INDEX.md)).

Freitext mit `http(s)://` startet die Download-Verarbeitung; anderer Text geht an
den laufenden Eingabe-Dialog (`text_workflow_dispatcher.py`).

## Menübereiche

| Hauptbereich | Inhalt | Mindestrolle |
|---|---|---|
| Downloads | Einzeltrack, Playlist, aktive Downloads, Verlauf | USER |
| Statistiken | Rückblicke, Rankings, Timeline, Music DNA, Library | USER |
| Familie | Familien-Statistik, Chat, tägliche Challenge | konfigurierte Mitglieder |
| Navidrome Mediathek | Durchsuchen, Suchen, Playlists, Favoriten | USER |
| Administration | Bibliothek & Navidrome, Bot & Betrieb, Diagnose & Monitoring, Duplikat-Verwaltung, Benutzerverwaltung | ADMIN |
| Test-System | Testläufe; derzeit ohne Wirkung, weil die erwarteten Testverzeichnisse fehlen ([Details](telegram/ERROR_HANDLING_AND_TEST_MENU.md)) | ADMIN |

Der vollständige Menübaum steht in [Menü-System](MusicBot_TELEGRAM_MENU_SYSTEM.md).

## Berechtigungen und Wartungsmodus

- Rollen: `services/access_control.py`. Owner und Admins kommen aus der
  Konfiguration, weitere Rollen aus `data/user_data.json`.
- Im Wartungsmodus werden alle außer Admin und Owner abgewiesen
  (`handlers/menu/maintenance_gate.py`).

## Hintergrundaufgaben (laufen im Bot-Prozess)

| Aufgabe | Takt | Implementierung |
|---|---|---|
| Aufräumen (Sessions u. a.) | 5 Minuten | `ExtendedBot._periodic_cleanup` |
| Laufzeit-Snapshot für das Control Center | 60 Sekunden | `_periodic_runtime_snapshot` |
| Play-History-Poller | `PLAY_HISTORY_AUTOSAVE_INTERVAL_MIN` (3 min) | `services/statistik/play_history_poller.py` |
| Familien-Challenge | täglich `FAMILY_CHALLENGE_TIME` | `handlers/family_challenge_scheduler.py` |

## Statusmeldungen beim Download

`DownloadHandler` aktualisiert eine Statusnachricht durch sechs Schritte:
URL-Prüfung → Duplikat → Download → Metadaten → Bibliothek → Zusammenfassung.
Abbruch ist über „Aktive Downloads“ möglich. Details: [Download](music-pipeline/DOWNLOAD.md).

## Zugehörige Dokumentationen

| Dokumentation | Inhalt |
|---|---|
| [Menü-System](MusicBot_TELEGRAM_MENU_SYSTEM.md) | Routing, Menübaum, Download-Control-Center, Family Hub, Erweiterungsmuster |
| [Navidrome-Menü](MusicBot_NAVIDROME_MENU_ARCHITECTURE.md) | Callback-Matrix und API-Fähigkeiten |
| [Status-Menü](MusicBot_STATUS_MENU_CLOSURE.md) | System-Status-Handler |
| [Fehlerbehandlung und Test-System](telegram/ERROR_HANDLING_AND_TEST_MENU.md) | Error-Handler, Fehlerbefehle, Test-Menü |
| [Music Pipeline](MUSIC_PIPELINE.md) | was nach einem Link passiert |
| [Library Repair](LIBRARY_REPAIR.md) | Doctor, Repair und Wartung im Menü (§9–§12) |
