# MusicBot — Telegram Inline-Menü-System

[Hauptdokumentation: Telegram-Bot](TELEGRAM_BOT.md) · [Index](INDEX.md) · Status: **CURRENT**

Aktuelle technische Referenz für Menübaum, Callback-Routing, Berechtigungen und
Erweiterungsmuster. Frühere Phasenprotokolle, entfernte Funktionen und alte
Testzahlen: [Archiv](archive/MusicBot_TELEGRAM_MENU_SYSTEM_PHASE_HISTORY.md)
(Abschnittsnummern in Code-Kommentaren beziehen sich darauf).

## 1. Architektur

```text
Telegram-Update → ExtendedBot (bot.py) → RichMenuHandler → RichMenuSystem
                                                          → handlers/menu/actions/* → Handler → services/
```

| Modul in `handlers/menu/` | Aufgabe |
|---|---|
| `rich_menu_handler.py` | Handler-Registrierung, Befehle, URL- und Texteingaben, Download-Start |
| `rich_menu_system.py` | Callback-Router, dünne Delegatoren, Sitzungen |
| `definitions.py` | Menübaum (`build_menu_tree`) und Registry |
| `rendering.py` | Tastaturen, Menütexte, Navigation unter Ergebnissen |
| `actions/` | Aktionen je Domäne, ohne Rückreferenz auf den Router |
| `content/` | `/start`- und `/help`-Texte |
| `permissions.py`, `session.py`, `models.py` | Rollen, Sitzungen, Datenklassen |
| `maintenance_gate.py`, `activity_tracking.py`, `text_workflow_dispatcher.py` | Wartungsmodus, Aktivität, mehrstufige Eingaben |

## 2. Befehle und Texteingaben

| Eingabe | Wirkung |
|---|---|
| `/start`, `/menu`, `/help` | Begrüßung mit Hauptmenü, Hauptmenü, Hilfe |
| `/error_stats`, `/error_report`, `/recent_errors`, `/reset_error_stats` | [Fehlerverwaltung](telegram/ERROR_HANDLING_AND_TEST_MENU.md) (Admin) |
| Text mit `http://` oder `https://` | Download-Verarbeitung |
| sonstiger Text | laufender Eingabe-Dialog |
| `cancel`, `abbrechen` | laufenden Dialog abbrechen |

Die Hilfe und einige Dialoge nennen auch `/cancel`. Nach Code-Analyse erreicht
dieser Befehl den Dialog nicht, weil der Text-Handler Befehle ausschließt
([Findings](FINDINGS_INDEX.md), DOC-14). `/status` steht im Befehlsmenü, hat aber
keinen Handler (DOC-01).

## 3. Menübaum

Stand `definitions.py`, ergänzt um den zur Laufzeit angehängten Navidrome-Scan.

```text
Hauptmenü
├── 📥 Downloads                         → Abschnitt 5
├── 📊 Statistiken
│   ├── 📅 Rückblicke: Diese Woche · Dieser Monat · Dieses Jahr
│   ├── 🏆 Rankings: Top Songs · Top Künstler
│   ├── 📈 Music Timeline
│   ├── 🧬 Music DNA
│   └── 📚 Meine Library
├── 👨‍👩‍👧‍👦 Familie                              → Abschnitt 6
│   ├── Familien-Statistik: Top Songs · Top Künstler · pro Person ·
│   │                       Musik-Champion · Hör-Aktivität · Monatsentwicklung
│   ├── Familien-Chat: senden · letzte Nachrichten · Benachrichtigungen
│   └── Familien-Challenge: heute · antworten · Punktestand
├── ⚙️ Administration (ADMIN)
│   ├── 🎵 Bibliothek & Navidrome: MusicBot Doctor · Library Health Review ·
│   │       Repair MusicBot · Library-Wartung · Duplikat-Check · Navidrome Scan
│   ├── 🤖 Bot & Betrieb: Backup-Verwaltung · Bot neu starten · Wartungsmodus
│   ├── 🩺 Diagnose & Monitoring: System-Status · System-Logs ·
│   │       Error-Verwaltung · Logger-Verwaltung
│   ├── ♻️ Duplikat-Verwaltung: Statistiken · Cache leeren
│   └── 👥 Benutzerverwaltung
├── 🧪 Test-System (ADMIN)               → Fehlerbehandlung und Test-System
└── 🎵 Navidrome Mediathek               → Navidrome-Menü
    ├── Durchsuchen: Künstler · Alben · Genres
    ├── Suchen: Überall · Künstler · Alben · Songs
    └── Meine Playlists · Favoriten · Zuletzt gespielt · Entdecken · Statistiken
```

Details: [Navidrome-Menü](MusicBot_NAVIDROME_MENU_ARCHITECTURE.md),
[Status-Menü](MusicBot_STATUS_MENU_CLOSURE.md),
[Doctor, Repair und Wartung](LIBRARY_REPAIR.md),
[Test-System](telegram/ERROR_HANDLING_AND_TEST_MENU.md).

Die Menüpunkte „Einzelner Track“ und „Playlist“ existieren noch im Baum, werden aber
nicht mehr angezeigt, weil „Downloads“ eine eigene Ansicht rendert.

## 4. Callback-Routing und Berechtigungen

Ein Callback-Präfix braucht **zwei** Einträge:

1. `RichMenuHandler.get_telegram_handlers()`: `CallbackQueryHandler(pattern="^<präfix>")`.
   Ohne passenden Eintrag verpufft der Klick ohne Fehlermeldung.
2. `RichMenuSystem.handle_callback()`: Dispatch auf die Aktion.

| Präfix | Bereich | Prüfung |
|---|---|---|
| `menu:` | Navigation und Menü-Aktionen | `access_level` des Menüpunkts vor dem Handler |
| `logger_`, `usermgmt_`, `dup:`, `backup_`, `status_` | Administration | zentrales Admin-Gate im Router |
| `erradmin:`, `restart:`, `maint:`, `doctor:`, `review:`, `repair:`, `l23rep:`, `libmaint:`, `dupcheck:` | Administration | Admin-Prüfung im jeweiligen Dispatcher bzw. Handler |
| `dl:` | Download-Control-Center | keine Admin-Prüfung, bezieht sich auf den eigenen Chat |
| `nav_` | Navidrome-Mediathek | keine Admin-Prüfung |
| `help:` | Hilfeseiten | keine |

- Admin bedeutet: Owner oder in `ADMIN_USER_IDS`
  (`permissions.is_admin_or_owner`).
- Callback-Daten können von jedem Client frei gesendet werden. Ausgeblendete Buttons
  sind deshalb kein Schutz; geprüft wird beim Empfang.
- Im Wartungsmodus werden alle außer Admin und Owner abgewiesen.

### Navigation

- `menu:back` geht in der Sitzungs-Historie zurück, `menu:close` löscht das Menü.
- Unter den Ergebnissen der persönlichen Statistiken und des Family Hub baut
  `rendering.render_result_navigation` Buttons zum Elternmenü und zum Hauptmenü.
  Dafür wird bewusst nicht `menu:back` benutzt, weil Aktionen die Sitzung nicht
  weiterschalten.

## 5. Download-Control-Center

| Callback | Inhalt |
|---|---|
| `menu:download`, `dl:menu` | Neuer Download, Aktive Downloads, Verlauf; „Abbrechen“ nur bei laufendem Download |
| `dl:new` | Hinweis: YouTube-Link senden |
| `dl:active` | Titel, Fortschritt, aktueller und zuletzt fertige Tracks |
| `dl:details` | URL, Typ, Laufzeit, Fortschritt |
| `dl:cancel` | Abbruch anfordern |
| `dl:history` | letzte Einträge des Chats (höchstens 20) |
| `dl:retry:<position>` | Download aus dem Verlauf erneut starten |

Fortschritt kommt aus dem `ProgressTracker` des laufenden Downloads,
`services/downloader/active_downloads.py` hält einen aktiven Download je Chat,
`download_history.py` den Verlauf. In diesen Ansichten wird bewusst kein
`parse_mode` gesetzt, weil Titel und URLs Markdown-Zeichen enthalten können.
Pipeline: [Download](music-pipeline/DOWNLOAD.md).

## 6. Family Hub

Fachlogik in `services/family/`, Telegram-Handler in `handlers/family_*.py`.

**Zugriff:** Jeder Zugriff prüft serverseitig, ob die Telegram-ID ein aktives
Familienmitglied ist. Die Familien-ID wird nie aus Nutzereingaben übernommen.
Mitglieder werden nicht automatisch angelegt.

| Datei in `data/` | Inhalt |
|---|---|
| `family_data.json` | Familien und Mitglieder (Anzeigename, Navidrome-Benutzer, aktiv, Benachrichtigungen) |
| `family_messages.json` | Chat, je Familie höchstens 500 Nachrichten, je Nachricht höchstens 2000 Zeichen |
| `family_challenges.json`, `family_challenge_answers.json` | Aufgaben, Antworten, Punkte |

- **Statistik:** `FamilyStatsService` wertet die Play-History der Mitglieder aus.
  „Hör-Aktivität“ zählt Wiedergabezeitpunkte, keine Hördauer, weil die Dauer in der
  Play-History meist fehlt.
- **Challenge:** drei Typen im täglichen Wechsel (Top-Artist der Familie, Top-Song
  der Familie, eigener Top-Song), 1 Punkt je richtiger Antwort, eine Antwort je
  Aufgabe. Versand um `FAMILY_CHALLENGE_TIME`
  (`handlers/family_challenge_scheduler.py`).

## 7. Weitere Aktionen

- **Wartungsmodus** (`maint:show`, `maint:toggle`): Zustand in
  `services/bot_maintenance.py`, auch vom Control Center genutzt.
- **Bot-Neustart** (`restart:`): über `utils/bot_restart_trigger.py` (systemd).
- **Statistik-Regeln:** Kalenderperioden, Artist-Trennung und Identität liegen in
  `services/statistik/statistics_calculator.py`. Artists werden nur an `" • "` und
  `" & "` getrennt.

## 8. Neue Menüfunktion hinzufügen

1. `MenuItem` in `definitions.py::build_menu_tree` ergänzen, `access_level` setzen.
2. Fachlogik nach `services/`, die Telegram-Aktion nach `actions/<domäne>.py`, im
   Router nur ein dünner Delegator mit explizit übergebenen Abhängigkeiten.
   Reine Hilfe- und Begrüßungstexte gehören nach `content/`.
3. Neuer Präfix: beide Routing-Ebenen (Abschnitt 4) und die Berechtigung festlegen.
4. Kein `parse_mode="Markdown"` für dynamische Inhalte.
5. Keine toten Buttons.
6. Tests für Rendering, Dispatch, Berechtigung und bei Langläufern für
   Nicht-Blockieren.
7. Dieses Dokument und bei Bedarf die [Findings](FINDINGS_INDEX.md) aktualisieren.

## Tests

`tests/test_rich_menu_*.py`, `tests/test_family_*.py`
