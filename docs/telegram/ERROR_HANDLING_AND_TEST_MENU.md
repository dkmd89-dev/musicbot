# Telegram-Bot — Fehlerbehandlung und Test-System

[Hauptdokumentation](../TELEGRAM_BOT.md) · [Menü-System](../MusicBot_TELEGRAM_MENU_SYSTEM.md) · [Index](../INDEX.md)

## Fehlerbehandlung

`handlers/enhanced_error_handler.py` sammelt Fehler des Bot-Prozesses, ordnet sie
ein, loggt sie und antwortet dem Nutzer.

### Bestandteile

| Klasse | Aufgabe |
|---|---|
| `ExceptionMonitor` | Verlauf (höchstens 1000 Einträge) und Zähler |
| `DebugTracker` | Schritte je Fehlerbehandlung (höchstens 100 Sitzungen) |
| `EnhancedErrorHandler` | Ablauf, Wiederherstellungsversuch, Nutzermeldung |
| `ErrorHandlerAdminInterface` | Admin-Befehle und `erradmin:`-Menüpunkte |

### Einbindung

| Stelle | Wirkung |
|---|---|
| `bot.py`: `add_error_handler(handle_telegram_error)` | fängt Fehler aus Telegram-Handlern |
| `RichMenuSystem.handle_callback` → `handle_callback_error` | Fehler beim Verarbeiten eines Buttons |
| einzelne Handler rufen `handle_exception` direkt auf | z. B. Library Doctor, Familien-Challenge-Scheduler |

### Ablauf in `handle_exception`

1. Fehler mit Kontext aufzeichnen.
2. Kategorie und Schwere bestimmen.
3. Details loggen.
4. Bei einer Telegram-Anfrage: Wiederherstellungsstrategie der Kategorie ausführen
   (vorhanden für `network`, `timeout`, `parsing`, `file_system`, `telegram`).
5. War sie nicht erfolgreich: Nutzer benachrichtigen. Mit `DEBUG_MODE=true`
   enthält die Meldung Fehlertyp und Sitzungs-ID.

Kategorien: `telegram`, `file_system`, `network`, `parsing`, `memory`, `runtime`,
`import`, `data`, `async`, sonst `unknown`. Passen mehrere, gewinnt die
spezifischste Fehlerklasse.

### Grenzen

- Je Nutzer und Kategorie gibt es höchstens 3 Wiederherstellungsversuche. Der
  Zähler wird nur durch „Statistiken zurücksetzen“ oder einen Neustart geleert.
- Alle Zähler liegen im Speicher des Bot-Prozesses. Das Control Center sieht sie
  über den Laufzeit-Snapshot (alle 60 Sekunden), zurücksetzen geht nur in Telegram.
- Bereinigt werden nur alte Debug-Sitzungen (älter als 24 Stunden).

### Befehle und Menü

| Befehl | Menüpunkt | Inhalt |
|---|---|---|
| `/error_stats` | Statistiken | Zähler |
| `/error_report` | Gesundheitsbericht | zusammengefasster Bericht |
| `/recent_errors` | Letzte Fehler | letzte Einträge |
| `/reset_error_stats` | Statistiken zurücksetzen | mit Bestätigung |

Menüpfad: Administration → Diagnose & Monitoring → Error-Verwaltung. Nur Admin und Owner.

## Test-System

Menü „Test-System“ (Admin und Owner), Handler
`handlers/test_menu_handler.py::TestMenuHandler`, registriert in
`RichMenuHandler._register_test_handlers`.

| Menüpunkt | Verzeichnis | Zeitlimit | Zusatz |
|---|---|---|---|
| Unit Tests | `tests/unit` | 600 s | Coverage, falls installiert |
| Integration Tests | `tests/integration` | 600 s | Abbruch beim ersten Fehler |
| Performance Tests | `tests/performance` | 900 s | Marker `performance` |

Der Lauf startet `pytest` als Unterprozess; je Nutzer läuft höchstens ein Testlauf.

**Aktueller Zustand:** Keines der drei Verzeichnisse existiert im Repository (die
Tests liegen direkt in `tests/`). Jeder Menüpunkt antwortet deshalb mit „Keine
Tests gefunden“ ([Findings](../FINDINGS_INDEX.md), DOC-13). Tests werden über die
Kommandozeile ausgeführt, siehe [Testen](../TESTING.md).

## Tests

`tests/test_enhanced_error_handler*.py`, `tests/test_test_menu_handler.py`
