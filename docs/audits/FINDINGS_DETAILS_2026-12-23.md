# Findings — Detailbegründungen (Stand 2026-12-23)

Vollständiger Wortlaut aller Zeilen des [Findings-Index](../FINDINGS_INDEX.md) und seines früheren Vorspanns,
übernommen beim Verdichten des Registers. Den aktuellen Status führt der Index; neue ausführliche
Begründungen werden hier ergänzt oder in einem eigenen Audit-Dokument abgelegt.

## Einträge

<a id="f-001"></a>
### F-001

**ID:** — (CC-AC-10D, Logger-Konfiguration Web-API, Cross-Prozess-Blocker)

**Status:** CLOSED (2026-09-26, umgesetzt in CC-LOGGER-L2–L7)

**Priorität:** war P2

Ursprünglicher Befund (2026-09-22): `ModuleLoggerManager._load_module_configs()` lädt `data/module_logger_config.json` nur einmal beim Bot-Start ohne Laufzeit-Reload — eine Web-API dafür hätte die Datei korrekt geschrieben, aber eine Wirkung auf den laufenden Bot-Prozess vorgetäuscht, die nicht existiert. **Nutzer-Entscheidung (2026-09-22):** zunächst bewusst NICHT gebaut. Der separate Phasenplan CC-LOGGER-L1–L7 (2026-09-23–26) hat den Blocker seither aufgelöst: Stufe 0 (Startup-Apply-Bugfix, CC-LOGGER-L4) macht die persistierte Config erstmals tatsächlich zur Runtime-Basis nach einem Neustart; `GET/PATCH /api/v1/admin/logger/config` (L4), `GET /runtime-status` + `POST /apply` mit Preflight (L5) und die Control-Center-UI (L6) liefern eine ehrliche, nicht vortäuschende Web-API mit klar kommunizierter „wirksam beim nächsten Start"-Semantik. CC-LOGGER-L7 hat zusätzlich Telegram auf dieselbe Fachlogik migriert (`toggle_module`/`set_module_level`/`enable_all_modules`/`disable_all_modules`/Log-Datei-Ansicht/-Liste/-Statistik). Der Error-Administration-Teil des ursprünglichen Befundes bleibt separat offen (siehe folgender Eintrag).

**Quelle:** `docs/audits/CC-LOGGER-L3_RUNTIME_CONTROL_ARCHITECTURE_DECISION_2026-09-23.md` bis `CC-LOGGER-L7_TELEGRAM_MIGRATION_2026-09-26.md`

<a id="f-002"></a>
### F-002

**ID:** — (CC-AC-10D, Error-Administration ohne Web-API, Cross-Prozess-Blocker)

**Status:** CLOSED (2026-09-28, Web-Paritäts-Entscheidung 1 = E1 umgesetzt; Reset bewusst Telegram-only)

**Priorität:** war P2

`ExceptionMonitor`/`EnhancedErrorHandler`-Zustand lebte nur im Bot-Speicher, das CC konnte ihn nicht sehen. **Umsetzung E1:** neu `services/bot_runtime_snapshot.py` — der Bot schreibt alle 60 s (plus Start/Shutdown, `bot.py::_periodic_runtime_snapshot()`) atomar `data/bot_runtime_snapshot.json` mit den Abschnitten `errors` (`EnhancedErrorHandler.export_snapshot_section()`: Zähler nach Kategorie/Typ/Modul/Schwere, Performance/Recovery, letzte 50 Fehler) und `duplicates` (`DuplicateDetector.snapshot_section()`, Sitzungszähler aus 4b); das CC liest nur (`GET /api/v1/admin/runtime-snapshot`, ADMIN, Zustände available/stale/missing/corrupt, stale ab 3 min) und zeigt Karte „Fehlerstatistik (Bot)“ + Sitzungszähler in der Duplikat-Karte mit sichtbarem Datenstand. **Datenschutz streng** (CLAUDE.md §12): Fehler-Einträge nur id/Zeit/Typ/Kategorie/Schwere/Modul + auf 200 Zeichen gekürzte, per `services/logs/reader.py::redact_secrets()` redigierte Message — nie Telegram-Kontext, nie Stacktrace (einzige Stelle: `sanitize_exception_record()`). Zurücksetzen bleibt Telegram (`/reset_error_stats`); bekannte Eigenheit dort unverändert: `reset_statistics()` leert `exception_history` nicht. Tests: `test_bot_runtime_snapshot.py` (12), `test_runtime_snapshot_sections.py` (4), `test_bot_runtime_snapshot_task.py` (5), `test_control_center_runtime_snapshot_api.py` (6), UI (+1).

**Quelle:** `docs/audits/ERROR_ADMINISTRATION_ARCHITECTURE_ANALYSIS_2026-09-27.md` §6, `docs/audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md` §17

<a id="f-003"></a>
### F-003

**ID:** — (`services/bot_maintenance.py::MaintenanceModeStore`, Wartungsmodus aus dem Control Center wirkt nicht auf den laufenden Bot)

**Status:** CLOSED (2026-09-27)

**Priorität:** war P2

Bei der Error-Administration-Architekturanalyse gefunden, pre-existing seit CC-AC-10C: `MaintenanceModeStore` lädt den Zustand nur im Konstruktor, `is_active()` liest den Cache. Der Bot hält eine langlebige Instanz (`handlers/menu/rich_menu_handler.py:170`), `control_center/routers/admin_operations.py::_maintenance_store()` erzeugt pro Request eine neue. Reproduziert (zwei Instanzen, CC-Instanz setzt `active=True` → frische Instanz `True`, Bot-Instanz `False`): `POST /api/v1/admin/maintenance` meldet und `GET` zeigt „aktiv", der laufende Bot lässt aber bis zum nächsten Neustart alle Nutzer durch (Telegram → CC funktioniert). Täuscht damit genau die Live-Wirkung vor, die CC-AC-10.md §39 verbietet. Fix-Optionen (Entscheidung offen): `is_active()` liest bei geänderter mtime neu (klein, dateibasiert), oder CC-Endpunkt ehrlich als „wirksam nach Neustart" kennzeichnen. Bewusst nicht in der Analysephase behoben. **Fix (2026-09-27, Option a):** `MaintenanceModeStore.is_active()`/`get_state()` prüfen per `stat()` (mtime_ns, Größe, Inode) ob die Datei seit dem letzten Lesen/Schreiben geändert wurde und laden sie dann neu — ein Umschalten im Control Center wirkt damit im laufenden Bot ohne Neustart. Ohne Änderung kostet ein Check nur den `stat()`; eigener Write zieht die Signatur nach (kein Doppel-Laden); Sicherheitsdefault unverändert (fehlende/korrupte Datei == nicht aktiv). Praxis-Prüfung: `bot.service` läuft mit `WorkingDirectory=/mnt/128ssd/musicbot/`, das relative `data/maintenance_mode.json` des Bots ist dieselbe Datei wie `Config.DATA_DIR/maintenance_mode.json` des CC. Regressionstests: `tests/test_bot_maintenance_store.py::TestCrossInstanceVisibility` (am ungefixten Stand 7 rot), `tests/test_control_center_admin_operations_api.py::TestMaintenanceModeReachesTheRunningBot`, `tests/test_maintenance_gate.py::TestGateSeesChangesFromControlCenter`.

**Quelle:** `docs/audits/ERROR_ADMINISTRATION_ARCHITECTURE_ANALYSIS_2026-09-27.md` Abschnitt 5

<a id="f-004"></a>
### F-004

**ID:** — (CC-AC-10A, Bot-Neustart Web-Exposition-Widerspruch)

**Status:** CLOSED (2026-09-22, umgesetzt in CC-AC-10C)

**Priorität:** war P2

Bei der CC-AC-10A-Admin-Inventur gefunden: die `CONTROL_CENTER_CAPABILITY_MATRIX_2026-09-15.md` stufte Bot-Neustart bewusst als ⚪ „nicht für Web vorgesehen" ein (hohes Blast-Radius-Risiko), die jetzt freigegebene `CC-AC-10.md`-Master-Prompt fordert dagegen explizit Restart als Pflichtfunktion (§26: „Read-only ist niemals das Abschlusskriterium"). **Nutzer-Entscheidung (2026-09-22):** Web-fähig machen, mit denselben Schutzmechanismen wie die bestehende Telegram-Seite (Owner-/Admin-Check) plus CSRF, keine zusätzliche Preview/Confirm-Stufe. Umgesetzt: `POST /api/v1/admin/system/restart` (`control_center/routers/admin_operations.py`), ruft `utils/bot_restart_trigger.py::BotRestartTrigger.trigger_restart()` direkt auf, identisches `call_later()`-Timing wie Telegram.

**Quelle:** `docs/audits/CC-AC-10C_BOT_OPERATIONS_API_2026-09-22.md`

<a id="f-005"></a>
### F-005

**ID:** — (CC-AC-10A, Logger-Konfiguration Endpunkt-Granularität)

**Status:** CLOSED (2026-09-26, beantwortet durch CC-LOGGER-L2–L6)

**Priorität:** war P3

Ursprüngliche Sorge (2026-09-22): der in CC-AC-10.md §7 vorgeschlagene einzelne `GET/PATCH /api/v1/admin/logger`-Endpunkt reiche für die >15 Telegram-Callbacks von `EnhancedLoggerMenuHandler` vermutlich nicht. Beantwortet durch den separaten Phasenplan CC-LOGGER-L1–L6 (2026-09-23): mehrere spezialisierte Endpunkte statt eines einzelnen (`/logger/files`, `/files/stats`, `/files/{name}` für Klasse A; `/logger/config` GET+PATCH für persistente Konfiguration; `/logger/runtime-status` für den Snapshot; `/logger/apply` für den kontrollierten Restart), sauber nach Klasse getrennt statt auf einen Endpunkt gepresst.

**Quelle:** `docs/audits/CC_LOGGER_L2_READ_API_2026-09-23.md`, `docs/audits/CC-LOGGER-L4_STARTUP_CONFIG_API_2026-09-23.md`, `docs/audits/CC-LOGGER-L5_RUNTIME_SNAPSHOT_CONTROLLED_APPLY_2026-09-23.md`

<a id="f-006"></a>
### F-006

**ID:** — (ARCH-032, Library Maintenance Consolidation)

**Status:** CLOSED (2026-09-14)

**Priorität:** war P2

Setzt die in ARCH-031 beschlossene Zielarchitektur vollständig um (Phasen 1–4): `services/library_repair/artist.py`/`genre.py` (Domain, rein), `executor.py` um `apply_artist_casing()`/`apply_legacy_genre_cleanup()`/`apply_set_genre()`/`tags_fingerprint()` erweitert, `run_tracking.py` (ADR-0004, aus `repair_service.py` extrahiert, geteilter Lock/Journal/Run-Index für Finding-Repair UND Maintenance), `maintenance_service.py` (Command-Flow, kein Health-Finding-Bezug), `library_artists.py` (index-basierte Artist-Auswahl), `scripts/library_repair.py --maintenance-action {artist-casing,legacy-genre-cleanup,set-genre}` (zentraler CLI-Einstiegspunkt), Telegram-Menüpunkt „🧹 Library-Wartung" (`handlers/library_maintenance_handler.py`, Callback-Präfix `libmaint:` — bewusst nicht `maint:`, echte Kollision mit dem Bot-Wartungsmodus gefunden und vermieden). `scripts/fix_artist_casing.py`/`remove_legacy_genre_atom.py`/`set_genre.py` nach Removal-Audit entfernt (keine funktionalen Aufrufer, kein dokumentierter Produktionslauf). 116 neue Tests, thematische Suite (321+ Tests über alle vier Phasen) grün, 0 Regressionen. Details: `docs/library/LIBRARY_REPAIR.md` §11.

**Quelle:** `docs/archive/arch/MusicBot_ARCH-031_Library_Repair_Telegram_Integration_Characterization.md`, `docs/adr/0001`–`0004`, `docs/library/LIBRARY_REPAIR.md` §11

<a id="f-007"></a>
### F-007

**ID:** — (`services/duplicate/cache.py`/`services/metadata/cache.py`, kaputter Modul-Import)

**Status:** CLOSED (2026-09-14, Nutzer-Auftrag im Anschluss an ARCH-032)

**Priorität:** war P1

Bei der ARCH-032-Verifikation entdeckt: vorbestehende uncommitted Änderungen versuchten `DUPLICATE_CACHE_DIR`/`METADATA_CACHE_DIR` per `from config import X` zu importieren — beide existieren nur als `Config`-Klassenattribute, nicht als Modul-Level-Namen. Brach jeden Import von `handlers/menu/rich_menu_system.py` (transitiv über `klassen/download_handler.py` → `services/duplicate/detector.py`/`services/metadata/__init__.py`). Fix: Import auf `from config import Config` korrigiert; `DuplicateCache.cache_dir`-Parameter wiederhergestellt (Entfernen hätte `detector.py`/`duplicate_handler.py` + 6 Testaufrufer gebrochen, die alle explizit `cache_dir=` übergeben — Default jetzt `None` → `Config.DUPLICATE_CACHE_DIR`, behebt nebenbei einen vorbestehenden toten Fallback-Zweig); `MetadataCacheHandler._video_id_index_path` wieder aus dem injizierten `metadata_cache.cache_path` abgeleitet statt aus einem fest verdrahteten zentralen Verzeichnis (sonst echte Test-Isolations-Regression, TESTENV-01-Fehlerklasse — isolierte Test-`MetadataCache`-Instanzen hätten den Index sonst im echten Produktionsverzeichnis abgelegt). 36 gezielte + 106 thematische Tests grün, voller ARCH-032-Regressionslauf (482 Tests) jetzt ohne Workaround grün.

**Quelle:** `services/duplicate/cache.py`, `services/metadata/cache.py`, Commit `0f873e2`

<a id="f-008"></a>
### F-008

**ID:** — (`control-center-navidrome`, Navidrome Control-Center-Vollintegration: `control_center/routers/navidrome.py`/`schemas/navidrome.py`, `control_center/templates/navidrome.html`, `control_center/static/pages/navidrome.js`, `services/clients/navidrome_api.py::fetch_cover_art`)

**Status:** CLOSED (2026-09-23)

**Priorität:** war P2

Bisher waren nur `GET /status` und `POST /scan` im Control Center verfügbar; der `NavidromeMenuHandler` des Telegram-Bots bot deutlich mehr (Browse Artists/Albums/Genres, Detail-Ansichten, Suche, Playlist-CRUD, Favoriten, Random/Newest, Top-Songs). Jetzt vollständige Parität: 18 neue Endpunkte (20 gesamt), ~25 neue Schemas, neuer `fetch_cover_art()` (Subsonic `getCoverArt` liefert Bytes, nicht JSON), Cover-Proxy-Endpunkt (Browser kann `<img src>` nicht direkt auf Navidrome zeigen lassen — Subsonic-Auth-Parameter würden das Navidrome-Passwort im Klartext tragen). Serverseitige Pagination von Anfang an. Telegram-Seite bewusst unverändert; beide Consumer teilen weiterhin denselben `NavidromeAPI`-Adapter, keinen gemeinsamen Zustand, keine Business-Logik. Volle Suite: 5445 passed / 1 skipped / 6 warnings / 11 subtests passed (322,78 s, 2026-09-23). Details: `docs/CONTROL_CENTER_ARCHITECTURE_2026-09-15.md`.

**Quelle:** Branch `control-center-navidrome`, `docs/CONTROL_CENTER_ARCHITECTURE_2026-09-15.md`

<a id="f-009"></a>
### F-009

**ID:** ARCH-031-Follow-up F2 (`tags_fingerprint()` rückwirkend für `apply_level1()`)

**Status:** OPEN (DEFER, 2026-09-14)

**Priorität:** P3

Bei ARCH-031 bewusst zurückgestellt, mit Library Genre Management v2 (2026-09-15) bewusst weiterhin NICHT angefasst (explizit außerhalb des Scopes dieser Phase, Regressionsrisiko gegen 55 bestehende Executor-Tests). Eigene Characterization/Nutzerentscheidung weiterhin nötig, bevor umgesetzt wird.

**Quelle:** `docs/library/LIBRARY_REPAIR.md` §11.4

<a id="f-010"></a>
### F-010

**ID:** — (ARCH-031-Follow-ups F1/F3/F4 + Library Genre Management v2, Telegram Genre-Verwaltung)

**Status:** CLOSED (2026-09-15)

**Priorität:** war P3

Schließt drei der vier ARCH-031-Follow-ups (F2 bleibt separat OPEN, siehe Zeile oben) UND fügt eine neue, nicht ursprünglich in ARCH-031 gelistete Funktion hinzu: **✏️ Genre setzen erweitert** (`libmaint:gs:*`) — manuelle Telegram-Freitext-Eingabe (bestehendes Freitext-Muster wie Family-Chat, zentrale `normalize_genre_input()` wiederverwendet, keine neue Normalisierung) zusätzlich zur bestehenden Mapping-Quelle; `--only-if-missing` als Telegram-Modus-Wahl (löst F4); `--update-manual-mapping`-Logik nach `services/library_repair/genre.py::save_manual_genre_mapping()` extrahiert und im Telegram-Flow nutzbar (löst F3, CLI-Wrapper bleibt verhaltensgleich). **🧹 Fehlende Genres** (`libmaint:missing`) — liest den bestehenden Health-Scan/Planner read-only nach offenen `GENRE_EMPTY`/`META_GENRE_MISSING`-Findings und führt in den `gs:*`-Flow (löst F1 — Planner-Routing selbst bewusst unverändert, dies ist ein zusätzlicher Einstiegspunkt, kein Ersatz). **🔄 Genre revalidieren** (`libmaint:gr:*`, NEU, nicht Teil der ursprünglichen ARCH-031-Follow-up-Liste) — `services/library_repair/genre_revalidation.py`/`scripts/revalidate_genre.py`/`genre_revalidation_runner.py`: fragt Last.fm gezielt für einen Artist erneut ab, wendet die unveränderte, bestehende Auto-Learn-Overturn-Regel (`challenger_count >= 3 × locked_count`) über `preview_genre_learning()`/`learn_genre()` an — keine eigene Entscheidungslogik; manuelle Mappings (`artist_genre.yaml`) absolut geschützt (blockiert vor jedem Last.fm-Call); läuft als Subprozess wie ARCH-033 L2/L3 (SingletonMixin-Risiko bei GenreMapper/ArtistNormalizer), NIE in-process, NIE automatisch im Download-Pfad; geteilter Repair-Lock (ADR-0004-Prinzip). 81 neue Tests (8 + 14 + 9 + 58 über vier Testdateien), thematische Suite (1658 Tests über `genre`/`maintenance`/`menu`/`auto_learn`/`library_repair`) grün, 0 Regressionen durch diese Phase selbst (4 zum Zeitpunkt dieses Laufs vorbestehende, unabhängige Failures aus `test_genre_alias_characterization.py`/`test_genre_specificity_characterization.py`, Commit `b67b56d` — separat als eigener Fund unten aufgenommen und geschlossen, siehe nächste Zeile). Details: `docs/library/LIBRARY_REPAIR.md` §14, `docs/GENRE_SYSTEM.md` §6.

**Quelle:** `docs/library/LIBRARY_REPAIR.md` §14, `docs/GENRE_SYSTEM.md` §6

<a id="f-011"></a>
### F-011

**ID:** — (`mapping/genre_aliases.yaml`, Commit `b67b56d` überschrieb die ARCH-013-Entscheidung „Britpop ist ein eigenständiges Genre, keine Pop-Variante")

**Status:** CLOSED (2026-09-15)

**Priorität:** P2

Bei der Nutzer-Verifikation der vollen Testsuite entdeckt (4 Failures: `test_genre_alias_characterization.py`, 3× `test_genre_specificity_characterization.py`). Ursache: der automatisierte „fehlende Genre-Aliases ergänzen"-Lauf aus Commit `b67b56d` (GENRE_INVALID-Fix) fügte `"brit pop": "Pop"`/`"britpop": "Pop"` zu `genre_aliases.yaml` hinzu — widerspricht der in `docs/archive/arch/MusicBot_ARCH-013_Genre_Alias_Decision.md` dokumentierten, bewussten Entscheidung, dass „britpop" (kein gültiger Wortgrenzen-Treffer für den generischen Alias „pop") über den Title-Case-Fallback zu `Britpop` werden soll, nicht zu generischem `Pop`. Fix: beide Alias-Einträge entfernt (restauriert ARCH-013-Verhalten). Zusätzlich: die restlichen ~60 neuen Aliases aus `b67b56d` erzeugen 17 zusätzliche, programmatisch hergeleitete Spezifitäts-Kollisionspaare (58→75 in `test_genre_specificity_characterization.py`) — einzeln verifiziert (`still_generic == []`), dass ALLE 75 Paare weiterhin korrekt über die bestehende Längen-Regel (ARCH-014 Phase 2) aufgelöst werden, keine Verhaltensregression, nur die erwartete Folge der absichtlich erweiterten Alias-Menge. Erwartete Paarzahl in beiden Tests von 58 auf 75 aktualisiert (Docstrings mit Herleitung). Volle Suite danach grün (4535 passed / 1 skipped / 11 subtests, vom Nutzer verifiziert).

**Quelle:** `mapping/genre_aliases.yaml`, `tests/test_genre_specificity_characterization.py`, `docs/archive/arch/MusicBot_ARCH-013_Genre_Alias_Decision.md`

<a id="f-012"></a>
### F-012

**ID:** — (`utils/genre_map.py::GenreMapper.reload()`, ignoriert konfiguriertes `mapping_dir`)

**Status:** OPEN (DEFER, 2026-09-15)

**Priorität:** P3

Bei der Implementierung von Library Genre Management v2 entdeckt (nicht dadurch verursacht): `reload()` ruft intern `self._find_mapping_dir("mapping")` mit einem hartkodierten String-Literal statt dem bei der Konstruktion tatsächlich übergebenen `mapping_dir` der Instanz — ein `reload()`-Aufruf auf einer mit abweichendem `mapping_dir` konstruierten Instanz kann dadurch unbemerkt aus einem komplett anderen Verzeichnis nachladen (im laufenden Produktionsbetrieb mit konstantem `mapping/`-Verzeichnis folgenlos; bei isolierten Tests mit abweichendem `mapping_dir` potenziell ein stiller Fehlerquell — genau so entdeckt: `genre_revalidation.py::_build_dependencies()` rief `reload()` initial "zur Sicherheit" auf, wodurch isolierte Tests unbeabsichtigt reale Produktions-Mapping-Daten lasen). Workaround: `_build_dependencies()` ruft `reload()` bewusst nicht auf (unnötig für Subprozess-Nutzung, da `_do_init()` das korrekte `mapping_dir` ohnehin respektiert). Fix am `GenreMapper` selbst bewusst nicht vorgenommen (außerhalb des Scopes dieser Phase, keine reproduzierte Produktionsauswirkung).

**Quelle:** `utils/genre_map.py::GenreMapper.reload()`, `services/library_repair/genre_revalidation.py::_build_dependencies()`, `docs/GENRE_SYSTEM.md` §7

<a id="f-013"></a>
### F-013

**ID:** — (ARCH-033, Telegram Level-2/Level-3 Repair)

**Status:** CLOSED (2026-09-14)

**Priorität:** war P2

Letzte in ARCH-031 beschlossene Phase, umgesetzt in vier Phasen: `execute_level2_repair(artist)`/`execute_level3_repair(artist)` (`services/library_repair/repair_service.py`, Subprozess-Pfad über `doctor_runner.run_level2_repair()`/`run_level3_repair()` — bewusste, nutzerbestätigte Abweichung von in-process/`asyncio.to_thread()` wegen echtem Singleton-Thread-Safety-Risiko mit `EnhancedMetadataProcessor`), `group_candidates_by_artist()` (`planner.py`), Pro-Artist-Sub-Flow `l23rep:*` in `repair_musicbot_handler.py` (Artist-Liste/Aktions-Auswahl/Preview/Confirm/Execute, index-basiert, gecacht, nie global, ADR-0003), Registry-Erweiterungspunkt für künftige COVER/LOUDNESS/DUPLICATE-Phasen dokumentiert (ARCH-034/035, kein aktiver Code). 62 neue Tests (19+9+6+28 über vier Phasen), thematische Suite (1305 Tests) grün, 0 Regressionen. Details: `docs/library/LIBRARY_REPAIR.md` §12.

**Quelle:** `docs/adr/0003-telegram-level2-level3-per-artist-confirmation.md`, `docs/library/LIBRARY_REPAIR.md` §12

<a id="f-014"></a>
### F-014

**ID:** ARCH-033-F1 (`handlers/repair_musicbot_handler.py::_format_l23_result()`, L3-Ergebnis-Zusammenfassung zeigt UNRESOLVED nicht)

**Status:** CLOSED (2026-09-21, Adversarial-Review-verifiziert)

**Priorität:** war P3

Nutzer-Fund: `LevelRepairResult.unresolved` (`services/library_repair/repair_service.py`, korrekt aus `status_counts.get("UNRESOLVED", 0)` befüllt) wurde in `_format_l23_result()` nirgends gelesen — ein per L3 als `UNRESOLVED` journaliertes Ergebnis (reproduziert: Artist „Lena", `library_repair_journal.jsonl` 17:24:26/17:25:25) erschien in keiner der drei angezeigten Kategorien (Erfolgreich/Übersprungen/Fehlgeschlagen). Zwei verwandte Anzeigefehler in derselben Funktion behoben: (1) „Geänderte Dateien" zählte bisher `len(result.affected_files)`, das aus **allen** Journal-Einträgen mit `file`-Feld gebildet wird (auch SKIPPED). Fix: neues additives Feld `LevelRepairResult.changed_files`, von `_format_l23_result()` genutzt; `affected_files` selbst bewusst unverändert gelassen (weiterer Konsument `control_center/routers/jobs.py`/`static/pages/health.js` [vormals `repairs.html`, seit der Health-Konsolidierung 2026-09-22 dorthin verschoben] mit „berührt"-Semantik, außerhalb des Scopes, s. eigene Zeile unten). (2) Der ❌-Header erschien auch bei 0 Fehlgeschlagenen, wenn alle Kandidaten unter `SKIPPED`/`UNRESOLVED` fielen. Fix: eigene Zweige `🟠` (unresolved > 0) und `🟡` (reiner SKIPPED-Lauf) statt Fallback auf `❌`. Neue Summary-Zeile „Überprüfen: {unresolved}" nur wenn > 0. **Nachträge aus einem Adversarial-Code-Review derselben PR (Critic/Author-Debatte, vor Merge):** (a) `changed_files` filterte anfangs nur auf Status `SUCCESS`/`UNRESOLVED` — für L2 (`apply_level2()`, volle Pipeline pro Datei) markiert ein `SKIPPED`-Eintrag aber nur, dass DIESES Issues Zielfeld unverändert blieb, während andere Felder trotzdem geschrieben worden sein können (Datei real geändert, aber unterzählt). Fix: `changed_files` nimmt zusätzlich `SKIPPED`-Einträge mit `sha256_before != sha256_after` auf. (b) Die ursprüngliche Fix-Variante behielt das alte `⚠️` für „failed UND success, ohne unresolved" bei — nicht-monoton (ein zusätzlicher UNRESOLVED-Fund kippte denselben Lauf von ⚠️ auf ❌) und widersprach der eigenen Begründung „❌ bleibt FAILED-Läufen vorbehalten". Fix: `failed > 0` dominiert jetzt unbedingt (❌), Header unterscheidet „teilweise"/„vollständig" fehlgeschlagen über `success`/`unresolved`. (c) Ein Subprozess-Absturz vor dem ersten Journal-Write (`scripts/library_repair.py` Exit-Code 2/3, kein `doctor_runner`-`error_message`) erschien vor dem Fix als ❌ (zufällig korrekt), nach der ursprünglichen Fix-Variante aber als harmloses „⚪ leerer Lauf" — Fix: `_execute_level_repair()` erkennt Exit-Code ≠ 0 ohne Journal-Einträge jetzt explizit als Fehler. Keine Änderung an Job-Endpunkten/-Schemas/Control-Center.

**Quelle:** `handlers/repair_musicbot_handler.py::_format_l23_result()`, `services/library_repair/repair_service.py::LevelRepairResult`/`_execute_level_repair()`, `tests/test_repair_handler_level23.py::TestFormatL23ResultErweiterungen`, `tests/test_repair_service_level23.py::TestChangedFilesVsAffectedFiles`/`TestCrashWithoutJournalEntries`, `docs/library/LIBRARY_REPAIR.md` §12

<a id="f-015"></a>
### F-015

**ID:** — (`handlers/repair_musicbot_handler.py::_format_result()`, SAFE_AUTOMATIC-Ergebnis-Zusammenfassung hat dieselben Anzeigefehler wie ARCH-033-F1)

**Status:** CLOSED (2026-09-27, Branch `fix/findings-4-5-6-repair-result-semantics`, gemeinsam mit den zwei Zeilen darunter)

**Priorität:** war P2

Alle vier Anzeigefehler behoben, gemeinsam mit #5/#6 als EIN Semantik-Fix (nicht drei Einzelfixes): `_format_result()` nutzt jetzt denselben `_result_headline()` wie `_format_l23_result()` (❌ `failed>0` dominiert, 🟠 UNRESOLVED, ✅, 🟡 nur SKIPPED, ⚪ leer), zeigt „Überprüfen: n" und „Geänderte Dateien" aus dem neuen `RepairRunResult.changed_files` (statt `affected_files`); „teilweise abgeschlossen" nur bei `success>0` oder `unresolved>0`. `RepairRunResult` um `changed_files`, `exit_code` und die Property `unresolved` erweitert (Rohdaten, keine UI-Neuberechnung). **Bewusste Abweichung vom Auftragstext (Fall B):** „geändert" zählt tatsächlich geschriebene Dateien inkl. UNRESOLVED (ARCH-033-F1-Definition, identisch zu `scripts/library_repair.py::wrote_to_disk`), nicht nur SUCCESS.

**Quelle:** `services/library_repair/repair_service.py::_overall_status()`/`_changed_files()`/`_process_error_message()`, `handlers/repair_musicbot_handler.py::_result_headline()`, `tests/test_repair_result_semantics.py` (56 Tests, 53 davon schlagen am ungefixten Stand fehl), `docs/library/LIBRARY_REPAIR.md` Abschnitt „Einheitliche Ergebnissemantik"

<a id="f-016"></a>
### F-016

**ID:** — (`services/library_repair/repair_service.py::_execute_level_repair()`, L2/L3-Lauf ignoriert `exit_code != 0` mit vorhandenen Journal-Einträgen)

**Status:** CLOSED (2026-09-27, siehe Zeile darüber)

**Priorität:** war P3

Neuer gemeinsamer `_overall_status()` für SAFE_AUTOMATIC UND L2/L3: Exit-Code ≠ 0 trotz geschriebener Einträge → Run-Status `UNRESOLVED` (neu, `run_tracking.STATUS_UNRESOLVED`), ohne geschriebene Einträge → `FAILED`; nur-UNRESOLVED-Lauf → `UNRESOLVED` (vorher fälschlich `SKIPPED`). Das Problem betraf auch SAFE_AUTOMATIC, das den Exit-Code bisher komplett ignorierte (inkl. Absturz vor dem ersten Journal-Write → still `SKIPPED`, jetzt `FAILED` mit Fehlermeldung über den geteilten `_process_error_message()`). Exit-Code wird in Result und Anzeige (Telegram-/UI-Hinweis) durchgereicht. `regressed_issue_codes` (SAFE_AUTOMATIC-eigene Pro-Code-Regressionserkennung) bleibt unverändert zusätzlich bestehen.

**Quelle:** `services/library_repair/repair_service.py::_overall_status()`/`_changed_files()`/`_process_error_message()`, `handlers/repair_musicbot_handler.py::_result_headline()`, `tests/test_repair_result_semantics.py` (56 Tests, 53 davon schlagen am ungefixten Stand fehl), `docs/library/LIBRARY_REPAIR.md` Abschnitt „Einheitliche Ergebnissemantik"

<a id="f-017"></a>
### F-017

**ID:** — (`control_center/routers/jobs.py`/`static/pages/health.js`/`library_artist_detail.html`, L2/L3-Job-Ergebnis zeigt `affected_files` als „geändert" und lässt `unresolved` ganz weg)

**Status:** CLOSED (2026-09-27, siehe Zeilen darüber)

**Priorität:** war P3

Job-Ergebnis-Dict (`_run_level_repair_job()`) enthält zusätzlich `unresolved`, `changed_files`, `exit_code` (`affected_files` bleibt kompatibel erhalten). Beide UI-Stellen rendern über identische `_repairOutcomeText()`/`_repairCountsText()` (gleiche Priorität wie Telegram), „Datei(en) geändert" aus `changed_files`, „n zu überprüfen", Exit-Code-Hinweis, gelber `dot-warn` für nicht-SUCCESS; ein SKIPPED-Lauf mit Kandidaten erscheint als „nichts zu tun" statt „keine offenen Befunde". Repair-History-Badge: `UNRESOLVED`/`SKIPPED` neu `status-warn` statt rot (`common.css`: `.dot-warn`, `.badge-status-warn`). Telegram und Control Center zeigen für denselben Lauf jetzt dieselbe „geändert"-Zahl.

**Quelle:** `services/library_repair/repair_service.py::_overall_status()`/`_changed_files()`/`_process_error_message()`, `handlers/repair_musicbot_handler.py::_result_headline()`, `tests/test_repair_result_semantics.py` (56 Tests, 53 davon schlagen am ungefixten Stand fehl), `docs/library/LIBRARY_REPAIR.md` Abschnitt „Einheitliche Ergebnissemantik"

<a id="f-018"></a>
### F-018

**ID:** — (`services/library_repair/run_tracking.py::compute_repair_statistics()`, aggregierte Repair-Statistik weist `UNRESOLVED` nicht separat aus)

**Status:** OPEN (DEFER, 2026-09-27)

**Priorität:** P3

Beim Fix von #4/#5/#6 gefunden, pre-existing: `total` summiert alle Status-Zähler inkl. `UNRESOLVED`, ausgewiesen werden aber nur `success`/`failed`/`skipped` — in Telegram-„Statistik" und CC-`renderRepairStatistics()` gilt daher `success+failed+skipped < total`, sobald UNRESOLVED-Einträge existieren. Bewusst NICHT im Semantik-Fix miterledigt (anderer Konsumentenpfad: API-Schema `RepairStatisticsResponse` + zwei Renderer; nicht Teil des Auftrags-Scopes Core/Job/Telegram-Ergebnis/UI-Job-Anzeige). Fix wäre additiv: `unresolved`-Key + Schemafeld + je eine Anzeigezeile.

**Quelle:** `services/library_repair/run_tracking.py::compute_repair_statistics()`, `control_center/schemas/repair.py::RepairStatisticsResponse`, `handlers/repair_musicbot_handler.py::handle_statistics()`, `control_center/static/pages/health.js::renderRepairStatistics()`

<a id="f-019"></a>
### F-019

**ID:** — (`services/clients/musicbrainz_client.py`, HTTP 503/Netzwerkfehler wird als „Kein Ergebnis“ gemeldet; Metadaten-Reparatur im Control-Center-Reiter „Musicbrainz“ kann „Server nicht erreichbar“ nicht von „kein Treffer“ unterscheiden)

**Status:** OPEN (DEFER, 2026-12-19)

**Priorität:** P3

Beim Trockenlauf des neuen Musicbrainz-Reiters beobachtet (MusicBrainz antwortete zeitweise mit 503, ca. 3 statt ca. 60 Dateien/Minute). Folge ist nur `SKIPPED` ohne Dateiänderung, der Lauf ist idempotent wiederholbar. Fix wäre ein eigener Fehlerstatus im Client/Executor — bewusst nicht im Scope des Reiters (`docs/library/LIBRARY_REPAIR.md`, Abschnitt „Nur META_MB_*/ISRC“).

**Quelle:** —

<a id="f-020"></a>
### F-020

**ID:** — (ARCH-034/035, COVER/LOUDNESS/DUPLICATE über Telegram)

**Status:** OPEN (DEFER, 2026-09-14, nicht begonnen)

**Priorität:** P3

Von ARCH-033 bewusst ausgeklammert (Scope-Option A): COVER/LOUDNESS bleiben CLI-only mangels Nutzerauftrag; DUPLICATE zusätzlich destruktiv (`is_destructive=True`) und bräuchte eine eigene Sicherheitsbetrachtung vor jeder Telegram-Freigabe. Erweiterungspunkt bereits in `handlers/repair_musicbot_handler.py` neben den `_L23REP_*`-Dicts dokumentiert — der bestehende `l23rep:`-Flow ist bereits generisch genug, keine neue Callback-Struktur nötig. **Audit 2026-09-27:** unverändert — nur Kommentar-Erweiterungspunkt in `handlers/repair_musicbot_handler.py`, kein Code; nächster Entscheidungspunkt: expliziter Nutzerauftrag je Level (DUPLICATE mit eigener Sicherheitsbetrachtung).

**Quelle:** `handlers/repair_musicbot_handler.py` (Kommentarblock „Registry-Vorbereitung"), `docs/library/LIBRARY_REPAIR.md` §12

<a id="f-021"></a>
### F-021

**ID:** — (`_split_artists()`, `services/statistik/statistics_calculator.py`)

**Status:** OPEN (akzeptiert)

**Priorität:** P3

Artist-Split-Regeln (nur `" • "`/`" & "` als Trenner, Master-Prompt „Statistics UX & Architecture (v Final)") zerlegen Bandnamen, die selbst „&" enthalten (z. B. „Simon & Garfunkel"), fälschlich in zwei Artists. Bewusst akzeptiert — die Trennermenge ist explizit und abschließend definiert, eine Ausnahmeliste für bekannte Bandnamen wäre unwartbar (welche Namen, nach welcher Quelle gepflegt?). Echte Lösung, falls dies je zum echten Problem wird: kanonische Artist-Auflösung über die im Track-Dict bereits vorhandene Navidrome-`id` statt String-Heuristik. Regressionstest pinnt das akzeptierte (nicht das wünschenswerte) Verhalten.

**Quelle:** `tests/test_statistics_calculator.py::TestSplitArtists::test_split_artists_breaks_ampersand_band_names`

<a id="f-022"></a>
### F-022

**ID:** TGPERM-001 (Telegram Permission-Bypass, Logger-/Test-System-Menü)

**Status:** CLOSED (2026-09-12)

**Priorität:** war P1

Full-Project-Architecture-Audit vom 2026-09-12 fand: 7 Logger-MenuItems (`logger_main_menu` u. a., `handlers/menu/rich_menu_system.py`) sowie `test_unit`/`test_integration`/`test_performance` (`handlers/test_menu_handler.py`) tragen `access_level=AccessLevel.ADMIN`, aber ihr automatisch generiertes `callback_data` (`"menu:<id>"`) erreichte NICHT `_ADMIN_ONLY_PREFIXES` und wurde über den generischen `menu:`-Fallback in `RichMenuSystem.handle_callback()` ohne jede Berechtigungsprüfung an den jeweiligen Handler durchgereicht — jeder Bot-Nutzer konnte globales Log-Level ändern (hebelt den SEC-001-Schutz aus), Log-Dateien einsehen oder einen bis zu 900s-Testlauf auslösen. Der ursprüngliche SEC-003-Regressionstest (`tests/test_rich_menu_access_control.py`) testete dabei den literalen ID-String statt des real gesendeten `callback_data` und schlug deshalb nie an. Fix: die 7 Logger-Items erhalten jetzt explizites `callback_data="logger_<id>"` und routen damit über den bereits vorhandenen, gegateten `logger_`-Präfixpfad (`_handle_logger_callback()`s `routing_map` kannte dieselben IDs bereits); die dadurch obsoleten `_handle_logger_*`-Wrapper-Methoden wurden entfernt. Für die drei Test-System-Items (kein existierender gegateter Präfix) neuer `TestMenuHandler._is_admin()`-Check in `_execute_test_run()` (Defense-in-Depth-Muster wie `admin_users`/`admin_logs`/`admin_navidrome`). Neuer Registry-weiter Sweep-Test `TestPrivilegedMenuItemsAreGatedTGPERM001` verhindert dieselbe Fehlerklasse für zukünftige Admin-/Owner-Menüpunkte, statt nur die konkret gefundenen Items abzudecken. Pre-Fix-Diskriminierung via `git stash` bestätigt (3 neue Tests schlagen gegen den ungefixten Code fehl); thematische Suite (Rich-Menu/Logger/Test-Menu/User-Management/Navidrome/Family) 513/0 grün.

**Quelle:** `docs/audits/FULL_PROJECT_ARCHITECTURE_AUDIT_2026-09-12.md` Abschnitt 5/6

<a id="f-023"></a>
### F-023

**ID:** — (Family Hub, Challenge-Typ „Rate den Song")

**Status:** OPEN (DEFER)

**Priorität:** P3

Master-Prompt nennt „Rate den Song!" als Beispiel-Challenge; nicht umgesetzt — bräuchte eine Audio-/Lyrics-Snippet-Auslieferung über Telegram, kein bestehender Baustein dafür vorhanden. `FamilyChallengeService` unterstützt aktuell nur 3 Play-History-basierte Typen.

**Quelle:** `docs/telegram/MENU_SYSTEM.md` Abschnitt 6.12

<a id="f-024"></a>
### F-024

**ID:** — (Family Hub, Challenge-Typ „Playlist für Stimmung erstellen")

**Status:** OPEN (DEFER)

**Priorität:** P3

Master-Prompt-Beispiel „Erstelle eine Playlist mit 5 Songs für [Stimmung]" nicht umgesetzt — keine automatisch prüfbare korrekte Antwort, würde manuelle Bewertung erfordern.

**Quelle:** `docs/telegram/MENU_SYSTEM.md` Abschnitt 6.12

<a id="f-025"></a>
### F-025

**ID:** F-01 (Artist Identity Resolution)

**Status:** CLOSED (2026-09-08, Migration Phase B/D)

**Priorität:** war P1

Keine dedizierte Identity Resolution nach der Kandidatenwahl — `normalize()` war String-Normalizer + opportunistischer Override-Lookup ohne Signal. Behoben: neue Komponente `services/metadata/artist_identity_resolver.py` (`ArtistIdentity{canonical, source, known}`), in `EnhancedMetadataProcessor` Schritt 6b nach `determine_best_artist()` verdrahtet; `normalize()` seit Phase D reine String-Normalisierung. Priorität `artist_override > known_artist > auto_learned_alias > library_identity > musicbrainz_mbid > parser`.

**Quelle:** `docs/audits/ARTIST_IDENTITY_RESOLUTION_MIGRATION_2026-09-08.md`

<a id="f-026"></a>
### F-026

**ID:** F-02 (`artist_source`-Überschreibung)

**Status:** CLOSED (2026-09-08, Migration Phase B)

**Priorität:** war P1

`EnhancedMetadataProcessor` überschrieb `artist_source` bedingungslos mit `"first_artist_from_title"` → Mapping-Wirkung nicht nachweisbar. Überschreibung ersatzlos entfernt; `artist_source`/`artist_known` stammen jetzt aus dem Resolver, `MetadataResult.artist_known` neu (+ Cache-Roundtrip).

**Quelle:** `docs/audits/ARTIST_IDENTITY_RESOLUTION_MIGRATION_2026-09-08.md`

<a id="f-027"></a>
### F-027

**ID:** F-03 (`known_artists.yaml` nicht im Entscheidungspfad)

**Status:** CLOSED (2026-09-08, Migration Phase B)

**Priorität:** war P2

Datei wurde nur von `AutoLearnManager._is_artist_known()` als Post-Decision-Dedup gelesen, nie in der Namensbestimmung. Jetzt Resolver-Tier 2 (`source="known_artist"`, `known=True`).

**Quelle:** `docs/audits/ARTIST_IDENTITY_RESOLUTION_MIGRATION_2026-09-08.md`

<a id="f-028"></a>
### F-028

**ID:** F-04 (AutoLearn kompensiert fehlende Resolution)

**Status:** CLOSED (2026-09-08, Migration Phase B)

**Priorität:** war P2

Uncommitteter EMP-Fallback registrierte den bestimmten Artist selbst in `known_artists.yaml` (Identity Registration im Lern-Subsystem, nach der Entscheidung). Fallback entfernt; Artist-AutoLearn-Gate ist jetzt `not artist_known`.

**Quelle:** `docs/audits/ARTIST_IDENTITY_RESOLUTION_MIGRATION_2026-09-08.md`

<a id="f-029"></a>
### F-029

**ID:** F-05 (Library → `artist_overrides.json`-Persistenz)

**Status:** CLOSED (2026-09-08, Migration Phase C/E)

**Priorität:** war P2

`ArtistNormalizer` spiegelte Library-Ordner beim Start persistent in die manuelle Fachdatei (Git-Rauschen). Phase C: nur in-memory + refreshbarer `library_index`; Phase E: auch der in-memory-Spiegel und jeder Schreibpfad (`_save_overrides`) entfernt. Bestehende auto-generierte Einträge bewusst unangetastet (Nutzerentscheidung).

**Quelle:** `docs/audits/ARTIST_IDENTITY_RESOLUTION_MIGRATION_2026-09-08.md`

<a id="f-030"></a>
### F-030

**ID:** AR-1 (`artist_genre.yaml` ohne Prozess-Lock)

**Status:** CLOSED (2026-09-30, Artist Resolution Phase B)

**Priorität:** war P1

Control Center, Telegram und CLI schreiben `artist_genre.yaml` per Read-Modify-Write; Telegram/CLI ohne Lock, Control Center nur mit Thread-Lock → Lost Update möglich. `save_manual_genre_mapping()` läuft jetzt unter `cross_process_lock`; `apply_manual_genre_mapping()` hält den Lock um Etag-Prüfung UND Write (ungesperrter Kern `_save_manual_genre_mapping_unlocked`, Lock ist nicht reentrant). Keine Verhaltensänderung sonst.

**Quelle:** `services/library_repair/genre.py`, `tests/test_artist_genre_cross_process_lock.py`, `docs/audits/ARTIST_RESOLUTION_ARCHITECTURE_GATE_2026-09-30.md`

<a id="f-031"></a>
### F-031

**ID:** AR-2 (`GenreProcessor` labelt gelernte Einträge als `artist_exact_manual`)

**Status:** CLOSED (2026-09-30, Artist Resolution AR-2)

**Priorität:** war P2

`GenreMapper` führt jetzt `learned_artist_keys` (Keys, die aus `auto_learned_genre.json` in `artist_map` gemergt wurden); `GenreProcessor` liefert für diese `source="artist_exact_learned"`, für `artist_genre.yaml` weiter `artist_exact_manual`. `auto_learn_disabled=True` bleibt unverändert (das separat charakterisierte Nicht-Weiterlernen ab `LEARNED` ist bewusst NICHT Teil dieses Fixes). Kein Produktions-Konsument des Labels (nur Anzeige/Cache `genre_source`); bereits gecachte Ergebnisse behalten ihr altes Label. Zwei gepinnte Assertions in `test_genre_processor_revalidation_gap.py` auf das neue Label umgestellt (bewusste Entscheidung, keine Abschwächung).

**Quelle:** `utils/genre_map.py`, `services/metadata/genre_processor.py::_manual_or_learned_source`, `tests/test_genre_processor_learned_source.py`, `docs/GENRE_SYSTEM.md`

<a id="f-032"></a>
### F-032

**ID:** AR-3 (`auto_learned_genre.json` ohne Cross-Process-Lock)

**Status:** CLOSED (2026-09-30, Artist Resolution AR-3)

**Priorität:** war P2

Bot-Prozess (Download-Pfad) und Revalidierungs-Subprozess (`scripts/revalidate_genre.py`) schreiben die Datei per Read-Modify-Write, bisher nur mit Thread-Lock → verlorene Beobachtung möglich. `_write_genre_observation_sync()` hält jetzt zusätzlich `cross_process_lock` um Lesen, Aggregieren und Schreiben. Bewusst nur diese Datei: `known_artists.yaml`, `auto_learned_artist_aliases.json` und `auto_learned_featured_artists.json` schreibt nur der Bot-Prozess (geprüft: kein Subprozess/Skript ruft `learn_artist`/`observe_featured_artists` auf), dort genügt der Thread-Lock. Reader (`GenreMapper`) lesen weiter lock-frei und sehen dank atomarem Write nie eine halbe Datei.

**Quelle:** `services/metadata/auto_learn.py::_write_genre_observation_sync`, `tests/test_auto_learned_genre_cross_process_lock.py`

<a id="f-033"></a>
### F-033

**ID:** AR-4 (`known_artists.yaml` Hybrid)

**Status:** DEFER / ARCHITECTURE DECISION

**Priorität:** P2

Auto-erzeugt, aber als Identitäts-Autorität (Resolver Tier 2) gelesen. Entscheidung 2026-09-30: zurückgestellt (Phase E). **Gate-Analyse 2026-09-30: Entscheidung C, DEFER** — ein Writer (`AutoLearnManager._write_known_artist_sync`, nur Bot, `threading.Lock`, atomar), Reader Resolver (mit `refresh()`) und `_is_artist_known`; Override schlägt `known_artists`, Auto-Learn schreibt nur bei `_is_artist_known == False`; in den 44 Einträgen kein Konflikt (einzige Überschneidung `Toobrokeforfiji` identisch mit dem Override). Trigger: zweiter Writer-Prozess oder belegte falsch eingefrorene Schreibweise.

**Quelle:** `docs/audits/ARTIST_RESOLUTION_ARCHITECTURE_GATE_2026-09-30.md`

<a id="f-034"></a>
### F-034

**ID:** AR-5 (`GenreMapper.reload()`)

**Status:** DEFER / ARCHITECTURE DECISION (2026-09-30, Entscheidung A)

**Priorität:** P3

Analyse ohne Codeänderung: `reload()` ist fehlerhaft (hartcodiertes `"mapping"`; empirisch: Instanz mit tmp-`mapping_dir` lädt nach `reload()` 163 Keys aus dem Repo-`mapping/` statt ihres eigenen Verzeichnisses), hat aber **keinen einzigen** Aufrufer (weder Produktion noch Tests). Ein Runtime-Reload ohne Bot-Neustart ist kein Architekturvertrag: `docs/GENRE_SYSTEM.md` §3/§7 legt Neustart als Mechanismus fest (`bot_reload_required`, `pending_restart`, SHA-256-Vergleich im Laufzeit-Snapshot). `reload()` wäre zudem ein Teilreload (`GenreProcessor.GENRE_PRIORITY/IGNORE_SECONDARY/GENRE_NORMALIZATION` werden nur im `__init__` berechnet) und nicht thread-sicher (`clear()` vor Neuaufbau, `_lock` ungenutzt). Kein Code geändert, kein Caller ergänzt. Verwandt mit der älteren Zeile „`GenreMapper.reload()` ignoriert konfiguriertes `mapping_dir`“ (DEFER 2026-09-15).

**Quelle:** `utils/genre_map.py::reload`, `docs/audits/ARTIST_RESOLUTION_ARCHITECTURE_GATE_2026-09-30.md` §11

<a id="f-035"></a>
### F-035

**ID:** AR-6 (Candidate/Accept/Reject für Auto-Learn)

**Status:** DEFER / ARCHITECTURE DECISION

**Priorität:** P3

Konzept existiert nicht; `LEARNED` wird ohne Nutzerentscheidung aktiv. Entscheidung 2026-09-30: zurückgestellt (Phase D). `artist_overrides.json` ist Namens-Identität, kein Genre-Override. **Gate-Analyse 2026-09-30: DEFER** — `LEARNED` (≥2 Beobachtungen) wird erst nach Bot-Neustart aktiv, `OBSERVED` bleibt inaktiv (NOAH-Schutz); manuelle Einträge in `artist_genre.yaml` gewinnen immer; aktive Einträge frieren durch `auto_learn_disabled=True` ein, Korrektur nur über die manuelle Revalidierung. Bestand 17 Einträge (10 `OBSERVED`, 6 `LEARNED`, 1 `CONFIRMED`), kein belegter Fehlgriff. Trigger: belegter Fehlgriff eines aktiven `LEARNED`-Eintrags oder Wunsch nach einer Review-Queue im CC.

**Quelle:** `docs/audits/ARTIST_RESOLUTION_ARCHITECTURE_GATE_2026-09-30.md`

<a id="f-036"></a>
### F-036

**ID:** HIER-1 (drei Hierarchie-Tests mit festem Zählstand `== 187`)

**Status:** CLOSED (Testrobustheit 2026-09-30, #403; `Afro-Hip` 2026-12-25)

**Priorität:** war P2, Rest P3

**Befund:** `test_mapping_hierarchy_service.py::test_real_file_state`, `test_mapping_hierarchy_runtime_parity.py::test_admin_depths_equal_the_runtime_priority_for_every_genre` und `test_control_center_mapping_hierarchy_api.py::test_get_returns_tree_with_depth_children_and_etag` erwarten fest 187 Einträge in der **echten** `mapping/genre_hierarchy.yaml`; sie hat 188. **Ursache (belegt):** der M6/M7-Commit `cc460f3` (2026-09-30) fügt in `mapping/genre_hierarchy.yaml` die Zeile `Afro-Hip: Afro` hinzu (Zeile 248); die Commit-Message erwähnt sie nicht, der dort genannte Nutzer-Lauf „7205 passed, 0 failed“ lief offenbar ohne sie (7205 − 3 + 12 neue AR-Tests = 7214, passt zum aktuellen Lauf). `Afro-Hip` steht sonst nirgends (weder in Aliasen noch in Tests oder Doku). **Einordnung:** keine Artist-Resolution-Regression (am Stand vor AR-1 per `git stash` ebenfalls rot; die AR-Änderungen berühren die Hierarchie nicht) und kein Codefehler, sondern eine Mapping-Änderung ohne Testnachzug (CLAUDE.md §10: Mapping ist Fachlogik). **Zwei Möglichkeiten, beide brauchen deine Entscheidung:** (a) `Afro-Hip` ist gewollt → Zählstand in den drei Tests auf 188 (und das Beispiel/„Afro“-Kinderzahl prüfen); (b) versehentlich mitcommittet → Zeile entfernen. Unabhängig davon ist ein fester Zählstand auf einer Produktionsdatei brüchig; robuster wäre, die Anzahl aus der Datei abzuleiten und nur die Invarianten (Tiefe = Runtime-Priorität, Baumform, Etag-Länge) zu pinnen — das wäre eine eigene, kleine Test-Änderung. **Erledigt mit #403 (Teil 1):** die drei Tests zählen die Keys jetzt direkt aus der Datei (Invariante „Administration zeigt genau die Keys der Datei“ bleibt gepinnt); Volllauf danach 7217 passed / 0 failed. **Offen (Teil 2):** ob `Afro-Hip: Afro` fachlich gewollt ist — Mapping-Daten wurden nicht angefasst; bei „gewollt“ genügt eine Notiz hier bzw. in `docs/GENRE_SYSTEM.md`, bei „versehentlich“ Zeile entfernen (Mapping-Änderung nach CLAUDE.md §10 mit Test).

**Entscheidung (2026-12-25):** Der Eintrag bleibt. Seit der Alias-Überarbeitung (Stand 2026-12-23) zeigt `afro trap: Afro-Hip` in `mapping/genre_aliases.yaml` darauf; ohne den Eintrag in der Hierarchie hätte der Alias kein gültiges Ziel. Die Mapping-Dateien wurden nicht geändert. `tests/test_genre_canonical_case_acronym_characterization.py` hält `Afro-Hip` als kanonischen Wert mit stabiler Schreibweise fest.

**Quelle:** `mapping/genre_hierarchy.yaml:248`, `tests/test_mapping_hierarchy_service.py:87`, `tests/test_mapping_hierarchy_runtime_parity.py:53`, `tests/test_control_center_mapping_hierarchy_api.py:75`, `docs/archive/MusicBot_ENGINEERING_BASELINE_v13.md` §1/§3/§5

<a id="f-037"></a>
### F-037

**ID:** — (Statistik: `PlayHistoryPoller`-Task starb beim Start still, keine neuen Plays in der History)

**Status:** CLOSED (2026-09-30, #408)

**Priorität:** war P2

Die playCount-Version des Pollers nutzte `get_config()` in `_run_history_updater`, importierte es aber nur lokal in `__init__`: der Hintergrund-Task starb sofort mit `NameError`, ohne Log-Spur (Task-Referenz gehalten, `bot.py` loggt „gestartet“ direkt nach `create_task`, kein Done-Callback). Nach dem Bot-Neustart (11:14) wurde nichts mehr in die History geschrieben. **Fix:** Modul-Import, `_on_polling_task_done` loggt ein unerwartetes Task-Ende als Fehler; Poller nutzt Navidromes serverseitigen `playCount` (Repeat/mehrfache Starts werden über die Differenz erfasst, live belegt: Zähler 56→65, je ein Eintrag). Nicht ursächlich (belegt): `PlayHistoryRepository` (zustandslos, atomar, einziger Writer der Bot-Poller), Control Center (nur lesend), Telegram-Kette, Navidrome-Client.

**Quelle:** `tests/test_statistics_runtime_diagnosis.py` (10), `tests/test_play_history_poller.py` (an playCount angepasst)

<a id="f-038"></a>
### F-038

**ID:** — (Metadaten: Verlierer eines Dateikonflikts schrieb Cache und Auto-Learn)

**Status:** CLOSED (2026-09-30, #407)

**Priorität:** war P3

`process_single_track()` lief nach `renamed_due_to_conflict=True` weiter durch Cache-Store und Auto-Learn (überschrieb den Cache-Eintrag des Gewinners mit dem Pfad der später gelöschten `(1)`-Kopie, doppelte Genre-Beobachtung). Early Exit („18b“) vor Schritt 19; Ergebnis und Konfliktmeldung unverändert.

**Quelle:** `tests/test_metadata_processor_conflict_early_exit.py` (5)

<a id="f-039"></a>
### F-039

**ID:** — (Statistik-Poller: Tracker wächst ohne Bereinigung, `getSong` blockiert den Event-Loop)

**Status:** OPEN (DEFER, 2026-09-30)

**Priorität:** P3

`last_seen` wird bei jedem Poll für jeden getrackten Song erneuert, die dokumentierte 30-Minuten-`TRACKER_TTL_MINUTES` greift nie; der Tracker in `history/play_count_states/` wächst mit jedem Song. `_NavidromeSubsonicClient.get_song()` nutzt synchrones `urllib` im async-Code und blockiert den Bot-Event-Loop pro Song (~70 ms; bei 10 Songs ~0,7 s je Poll). Bei einigen hundert Songs würden Polls Sekunden blockieren. Bewusst nicht gefixt (Nutzer testet Repeat-Erfassung; Tracker-Wachstum ist für Repeat sogar nützlich). Eskalation: Poll-Dauer > 5 s oder Bot-Reaktionslücken.

**Quelle:** `services/statistik/play_history_poller.py`, Memory `project_statistics_poller_playcount`

<a id="f-040"></a>
### F-040

**ID:** — (Control Center: Statistik-/Dashboard-/Log-Ansicht laden nur einmal)

**Status:** OPEN (DEFER, 2026-09-30)

**Priorität:** P3

`statistics.js` (`initStatisticsPage` → `loadStatistics`) und die Log-Ansicht laden beim Öffnen einmal, ohne Auto-Aktualisierung; ein offener Tab zeigt veraltete Werte, bis neu geladen wird. Verhalten, kein Regressionsfehler. Produktentscheidung, ob ein Intervall (z. B. 60 s) gewünscht ist.

**Quelle:** `control_center/static/pages/statistics.js`

<a id="f-041"></a>
### F-041

**ID:** — (Bot-Log-Stille nach dem Poller-Ausfall, nicht erklärt)

**Status:** OPEN (DEFER, 2026-09-30)

**Priorität:** P3

Im Lauf ab 11:14:03 endeten `bot.log` und Journal identisch um 11:14:04 („Starte Hintergrund-Task“), obwohl der Prozess lebte (Runtime-Snapshot aktuell, Telegram-Verbindung offen). Der stumm gestorbene Poller-Task erklärt das nicht; er wurde erst beim Beenden um 12:47:33 als „Task exception was never retrieved“ geloggt. Nach dem Fix in #408 nicht wieder aufgetreten (Logs laufen durchgehend). Ursache unbelegt, kein Fix.

**Quelle:** `logs/bot.log` (11:14:04–12:47:33)

<a id="f-042"></a>
### F-042

**ID:** — (Auto Learn: Featured-/Alias-Datei wurde vom Bot nur mit Thread-Lock geschrieben, kein Schutz gegen den Control-Center-Prozess)

**Status:** CLOSED (2026-12-18)

**Priorität:** war P2

`_write_alias_sync`/`_write_featured_observation_sync` halten jetzt zusätzlich `cross_process_lock`, dasselbe Muster wie `auto_learned_genre.json` (AR-3). Das Control Center schreibt beide Dateien unter demselben Lock (`services/auto_learn_admin.py`). Zusätzlich respektiert die Pipeline `manual_confidence_floor` bei Featured Artists

**Quelle:** `services/metadata/auto_learn.py`, `docs/control-center/AUTO_LEARN.md`

<a id="f-043"></a>
### F-043

**ID:** — (`known_artists.yaml`/`case_preserve.yaml`: Bot-Writer ohne Datei-Lock, `case_preserve.yaml` nicht atomar geschrieben)

**Status:** CLOSED (2026-12-18)

**Priorität:** war P2

`ArtistNormalizer._save_case_preserve_entry` (jetzt `cross_process_lock` + `atomic_write_text`, Format unverändert) und `AutoLearnManager._write_known_artist_sync` (zusätzlich `cross_process_lock`) teilen sich den Lock mit dem Control Center (`services/artist_mapping_admin.py`). Regressionstest: `tests/test_artist_mapping_bot_writers_lock.py`

**Quelle:** `utils/artist_map.py`, `services/metadata/auto_learn.py`

<a id="f-044"></a>
### F-044

**ID:** — (Mapping Checks › Verwaltung: Änderungen an `artist_overrides`/`known_artists`/`case_preserve` wirken erst nach Bot-Neustart)

**Status:** OPEN (akzeptiert, 2026-12-18)

**Priorität:** P3

Der Bot lädt die Dateien beim Start (kein Reload-Pfad). Die UI weist darauf hin; die Dateien sind nicht in der Runtime-Status-Allowlist (`mapping_runtime_state`), also keine „gespeichert vs. angewendet“-Anzeige. Entscheidung 2026-12-18: separat, später

**Quelle:** `services/mapping_runtime_state.py`

<a id="f-045"></a>
### F-045

**ID:** — (Mapping Checks › Verwaltung: kein Restore-UI für die drei Dateien)

**Status:** OPEN (DEFER, 2026-12-18)

**Priorität:** P3

Backups liegen unter `data/mapping_backups/{artist-overrides,known-artists,case-preserve}/`, die Seite „Mappings“ kennt diese IDs nicht (gleiche Lage wie bei Auto Learn). Wiederherstellung derzeit manuell

**Quelle:** `services/mapping_backups.py`

<a id="f-046"></a>
### F-046

**ID:** AR-4-Nachtrag (`known_artists.yaml`: manuell gelöschter Eintrag kann von Auto-Learn neu gelernt werden)

**Status:** OPEN (Hinweis zu AR-4, 2026-12-18)

**Priorität:** P3

Die Datei bleibt Hybrid (Bot ergänzt, Nutzer verwaltet). Löschen im Control Center verhindert kein erneutes Lernen; eine Sperrliste existiert nicht. AR-4 bleibt DEFER

**Quelle:** `services/metadata/auto_learn.py`

<a id="f-047"></a>
### F-047

**ID:** — (Auto Learn: Alias-Änderungen im Control Center wirken erst nach Bot-Neustart)

**Status:** OPEN (akzeptiert, 2026-12-18)

**Priorität:** P3

`ArtistIdentityResolver._load_aliases` und `utils/artist_map.py` lesen die Datei beim Start, `reload_auto_learned()` hat keinen Aufrufer; die Oberfläche weist darauf hin. Ein Runtime-Status wie bei den Mapping-Dateien (Snapshot-Hash) wäre eine Bot-Änderung und ist nicht umgesetzt

**Quelle:** `services/metadata/artist_identity_resolver.py`, `static/pages/auto_learn_aliases.js`

<a id="f-048"></a>
### F-048

**ID:** — (Auto Learn: Learn Genre sichert nach `mapping/backups/`, Featured/Aliase nach `data/mapping_backups/`)

**Status:** OPEN (DEFER, 2026-12-18)

**Priorität:** P3

Learn Genre behielt bewusst sein bisheriges Backup-Verhalten (Rückwärtskompatibilität, bestehende Tests); die neuen Dateien nutzen `mapping_backups.snapshot`. Vereinheitlichung wäre ein eigener Schritt

**Quelle:** `services/learn_genre_actions.py`

<a id="f-049"></a>
### F-049

**ID:** — (Repository: `mapping/` nicht unter Versionskontrolle)

**Status:** OPEN (akzeptiert, 2026-12-18)

**Priorität:** P3

`9e646f7` (2026-12-06) nahm die 15 Dateien unter `mapping/` per `.gitignore` aus dem Tracking („runtime-generated“); die Dateien sind aber Fachlogik (CLAUDE.md §10). Nutzerentscheidung 2026-12-18: bleibt ignoriert. Folgen: keine Git-Historie der Regeln, Sicherung nur über `mapping_backups/`; 98 Testdateien referenzieren `mapping/`, in einem frischen Checkout nicht reproduzierbar. Eskalation: Verlust/Korruption einer Mapping-Datei ohne passendes Backup oder CI-Einführung

**Quelle:** `.gitignore:71`, `docs/engineering/MusicBot_ENGINEERING_BASELINE_v14.md` §3

<a id="f-050"></a>
### F-050

**ID:** — (Statistik: `PlayHistoryPoller` verlor Plays bei Erst-Sichtung, TTL-Ablauf und State-Verlust)

**Status:** CLOSED (2026-12-06, `8bd36fc`)

**Priorität:** war P2

Persistente `baselines` (ohne TTL), Init-Record (Cap 3), negative Deltas ohne Eintrag, `.bak` des State. Die Zeile zu Tracker-Wachstum/Event-Loop-Blockade bleibt OPEN und wurde nicht neu geprüft

**Quelle:** `services/statistik/play_history_poller.py`

<a id="f-051"></a>
### F-051

**ID:** F-06 (toter Alias-Code in `artist_map.py`)

**Status:** CLOSED (2026-09-08, Migration Phase E)

**Priorität:** war P3

`_check_overrides` / `_mirror_library_artists_in_overrides` / `_save_overrides` / `learn_from_feedback` entfernt (0 Aufrufer); `ALLOWED_ARTIST_SOURCES` auf `{"youtube_parsed"}` reduziert. Leere `auto_learned_artist_aliases.json` ist jetzt korrekt eine reine Resolver-Lesequelle. Verbleibender deprecateter Rest → F-08.

**Quelle:** `docs/audits/ARTIST_IDENTITY_RESOLUTION_MIGRATION_2026-09-08.md`

<a id="f-052"></a>
### F-052

**ID:** F-07 (MusicBrainz Artist-MBID nicht als Identitätssignal)

**Status:** OPEN (DEFER, 2026-09-08, Migration Phase F — Entscheidung B)

**Priorität:** P3

MBID entsteht in der Genre-Pipeline (EMP Schritt 9), **nach** `ArtistIdentityResolver.resolve()` (Schritt 6b) — nicht rechtzeitig verfügbar. Vorziehen nur mit unzulässigem Umbau (MB-Suche nutzt `final_artist` als Query, läuft in `genre_processor`). Zusätzlich Zuverlässigkeitsvorbehalt: die wertschöpfende Nutzung (MB-Artist-Korrektur bei abweichendem Credit) ist repoweit bereits als „noch nicht kalibriert" zurückgestellt (`MusicBrainzClient` `WEICHT AB`-Characterization, MB-01). Resolver-Tier-Slot #5 reserviert (`_resolve_mbid()` → `None`). Spätere Integration = separater Architekturentscheid.

**Quelle:** `docs/audits/ARTIST_IDENTITY_RESOLUTION_MIGRATION_2026-09-08.md`

<a id="f-053"></a>
### F-053

**ID:** F-08 (deprecated Artist-Code, Cleanup)

**Status:** CLOSED (2026-09-08)

**Priorität:** war P3

`utils/artist_map.py::add_auto_learned_alias()` / `::_save_auto_learned_entry()` und `services/metadata/auto_learn.py::_is_non_artist_channel()` hatten nach der Migration keine Produktions-Aufrufer mehr (repoweit erneut verifiziert), besaßen aber weiterhin Tests. Entfernt: beide Funktionen in `artist_map.py` (inkl. `__main__`-Demo-Aufruf) sowie `_is_non_artist_channel()` in `auto_learn.py` (inkl. dadurch ungenutztem `import re`). Ausschließlich dadurch obsolet gewordene Tests entfernt: `tests/test_artist_normalizer.py::TestSaveAutoLearnedEntryAtomicWrite` (2 Tests), `tests/test_auto_learn.py::test_is_non_artist_channel`. Übrige AutoLearn-/Identity-Tests unverändert. Keine Änderung an `artist_overrides.json` / `known_artists.yaml` / `auto_learned_artist_aliases.json` / der Identity-Priorität. Gezielte Tests (49) + thematische Suite `-k "artist or auto_learn"` (532) grün, 0 Regressionen.

**Quelle:** `docs/audits/ARTIST_IDENTITY_RESOLUTION_MIGRATION_2026-09-08.md`

<a id="f-054"></a>
### F-054

**ID:** INV-01 (`duplicate/cache.py`)

**Status:** CLOSED (2026-09-08, akzeptiertes Risiko)

**Priorität:** war P2

Synchrone Filesystem-Persistenz im Event-Loop-Thread; 3 Lösungsoptionen bewertet (A verboten laut Architecture-Evolution-Gate, B/C bräuchten je ein eigenes Sicherheitsnetz und führen neue Risikoklassen ein). Analog zu DUP-05 (seinerzeit über mehrere Baselines als „akzeptiert" geführt) formal als Restrisiko akzeptiert und geschlossen — keine Code-Änderung, kein bekannter aktiver Datenverlust/Fehlverhalten, nur strukturelles Risiko bei künftigem Wachstum. Wiedereröffnung nur bei geänderter Problemgröße als neuer Befund.

**Quelle:** `docs/audits/SERVICES_ARCHITECTURE_AUDIT_2026-09-01.md` §22 (Entscheidung 2026-09-08)

<a id="f-055"></a>
### F-055

**ID:** — (`download_executor.py::download_single_track()`/`download_utils.py::_process_single_download()`, verwaiste Teildatei bei echter Task-Cancellation)

**Status:** CLOSED (2026-09-02)

**Priorität:** P2

War in Baseline v8 als „kein akutes Risiko, wird vom 24h-Start-Sweep erfasst" zurückgestellt — diese Begründung ist inzwischen widerlegt (siehe Zeile oben zum Hard-Cancel-`.part`-Fund: der Sweep schließt `.part`/`.ytdl`-Dateien bewusst aus). Gezielte Untersuchung (Nutzer-Auftrag, direkter Folgeschritt zum Hard-Cancel-Fund): `asyncio.CancelledError` (echte Task-Cancellation, z. B. Bot-Shutdown während eines laufenden Downloads — `asyncio.run()` bricht beim Beenden alle noch offenen Tasks ab, real reproduzierbar über exakt dieselben Bot-Neustarts, die in dieser Session mehrfach durchgeführt wurden) erbt seit Python 3.8 von `BaseException`, nicht von `Exception` — wurde von keinem der bestehenden `except`-Blöcke in `download_single_track()`/`_process_single_download()` gefangen (weder `except DownloadCancelledError`/`except DownloadError` noch `except Exception`), lief unbehandelt durch, kein Cleanup. Klar abzugrenzen vom bereits gefixten Nutzer-Hard-Cancel (`DownloadCancelledError`, eigener Mechanismus, siehe Zeile oben) und vom bereits bestehenden `except asyncio.CancelledError`-Zweig in `_process_playlist_download()` (DL-08) — der sichert nur die Teilergebnis-Liste für die Duplicate-Registrierung, hat aber keinen Zugriff auf `raw_downloaded_path` des gerade laufenden Tracks. Fix: neuer `except asyncio.CancelledError:`-Zweig in beiden Funktionen (Playlist-Track und Single-Download), identische Bereinigung wie beim Nutzer-Hard-Cancel (`cleanup_single_download_artifact()`, profitiert vom `tmpfilename`-Fix der Zeile oben), danach unverändertes `raise` — Cancellation wird nicht unterdrückt. Pre-Fix-Diskriminierung via `git stash` bestätigt (2 neue Tests schlagen ungefixt fehl, inkl. Bestätigung, dass `asyncio.CancelledError` als Typ unverändert propagiert). Vollständige Suite: 1914 passed, 1 skipped, 0 Regressionen. **Closure-Audit (2026-09-03, Nutzer-Auftrag):** gezielt geprüft, ob `_process_single_download()` eine vom bereits gefixten `download_single_track()` unabhängige Variante der Lücke besitzt — struktureller Unterschied gefunden: der try-Block dort umschließt zusätzlich zum reinen Download auch die nachfolgende Metadaten-Verarbeitung (`call_process_single_track()`), ein weiterer `await`-Punkt für eine mögliche `CancelledError`. Per `git stash`-Probe verifiziert, dass ein neuer, gezielter Test diese Lücke *erkennen würde* (except-Zweig testweise deaktiviert → Test schlägt korrekt fehl); gegen den echten Code bereits grün — der bestehende `except asyncio.CancelledError`-Zweig deckt beide await-Punkte gleichermaßen ab, `cleanup_single_download_artifact()`s Existenz-/Pfad-Checks verhindern zusätzlich jede Fehlwirkung, falls die Datei zwischenzeitlich bereits in die Library verschoben wurde. `download_artifact_cleanup.py` (beide Strategien) und deren Aufrufer (`bot.py`, exakt vor `start_polling()`, einziger Aufrufer) ebenfalls geprüft — Sicherheitsgrenzen (`_is_within_directory()`, Endungs-Whitelist, `.part`/`.ytdl`-Ausschluss) intakt. Ergebnis: **CLOSED bestätigt, kein weiterer Fix notwendig** — neuer Regressionstest verankert die Absicherung dauerhaft. Thematische Download-Suite: 100 passed, 0 Regressionen (kein Produktionscode geändert).

**Quelle:** `tests/test_download_executor_cancel.py::TestAsyncioCancelledErrorDuringDownload`, `tests/test_download_utils_single_download_cleanup.py::TestAsyncioCancelledErrorDuringDownload` (inkl. `test_cancelled_error_after_successful_download_during_metadata_processing_still_cleans_up`)

<a id="f-056"></a>
### F-056

**ID:** — (`mugge_statistik_handler.py`)

**Status:** CLOSED (won't-fix, 2026-09-02)

**Priorität:** —

Kein `error_handler` integriert. Nutzer-Entscheidung final bestätigt: jeder `except`-Block editiert die separat gesendete Zwischennachricht, nicht die `callback_query`-Nachricht — mechanisches Verdrahten würde die falsche Nachricht treffen. Bestehende lokale `except`-Blöcke sind bereits funktional äquivalent. Dokumentiert direkt im Code (Klassen-Docstring).

**Quelle:** `handlers/mugge_statistik_handler.py` (Docstring); Historie: `docs/archive/MusicBot_ENGINEERING_BASELINE_v6.md` §8

<a id="f-057"></a>
### F-057

**ID:** — (`YoutubeDownloader.download_audio`)

**Status:** CLOSED (2026-09-02)

**Priorität:** war P3

`AttributeError` bei `download_result=None` behoben — sauberer Guard liefert jetzt `{"success": False, "error": ...}` statt zu crashen. Pre-Fix-Diskriminierung via `git stash` bestätigt.

**Quelle:** `tests/test_youtube_downloader_telegram_decoupling.py::test_empty_result_returns_clean_error_dict`

<a id="f-058"></a>
### F-058

**ID:** — (Downloader-Fehlertaxonomie)

**Status:** CLOSED (2026-09-03, kein Fix nötig)

**Priorität:** —

Charakterisierung bestätigt: `FormatNotAvailableError`/`PermissionError` bleiben bewusst ungenutzte, aber korrekt verdrahtete Infrastruktur — `_classify_ytdlp_error()` klassifiziert laut eigenem Docstring nur eindeutig belegte yt-dlp-Fälle („kein Raten bei Unsicherheit"), kein Log-Beleg für einen real aufgetretenen, fälschlich als retry-würdig behandelten Format-/Permission-Fehler. Ein echter OS-`PermissionError` beim Library-Move fällt bereits über `enhanced_metadata_processor.py`s generisches `except Exception` zu `MetadataResult(success=False)` → `MetadataError` (bereits non-retryable) — Schutzzweck ist erfüllt, nur die granulare Diagnose fehlt. Neuer Charakterisierungstest: `tests/test_download_error_taxonomy_characterization.py`.

**Quelle:** `docs/archive/MusicBot_ENGINEERING_BASELINE_v8.md` §6/8

<a id="f-059"></a>
### F-059

**ID:** — (`FileProcessingError`)

**Status:** CLOSED (2026-09-03, kein Fix nötig)

**Priorität:** —

Charakterisierung bestätigt die bereits im Code dokumentierte Begründung (`download_utils.py`-Kommentar zu `_NON_RETRYABLE_ERROR_TYPES`): wird nirgends geworfen, keine Klassifikation ohne belegten Erzeugungspfad — bewusst außerhalb der Non-Retryable-Menge. Kein Fix. Siehe Zeile oben (gemeinsamer Charakterisierungstest).

**Quelle:** `docs/archive/MusicBot_ENGINEERING_BASELINE_v8.md` §6/8

<a id="f-060"></a>
### F-060

**ID:** — (14 Delegate-Methoden, `EnhancedMetadataProcessor`)

**Status:** CLOSED (2026-09-02)

**Priorität:** war P3

Alle 14 entfernt — 0 externe Aufrufer UND 0 interne Selbstaufrufe repoweit erneut verifiziert (Beweispflicht vor Löschung, CLAUDE.md Abschnitt 20), 0 Testreferenzen. `_fetch_album_info_from_musicbrainz()` (ebenfalls 0 Aufrufer, aber außerhalb des benannten Blocks) bewusst nicht mitentfernt — separater, nicht angefragter Fund.

**Quelle:** `services/metadata/enhanced_metadata_processor.py`

<a id="f-061"></a>
### F-061

**ID:** MIG-04

**Status:** CLOSED (nicht umgesetzt, 2026-09-02)

**Priorität:** war P3

Vertiefte Prüfung statt Verschiebung: `CoverProcessor` orchestriert 5 externe Quellen + eigenes Scoring/Caching — kein „reiner Client" laut CLAUDE.md-Definition, an seinem jetzigen Ort (`services/metadata/`) korrekt einsortiert; Verschiebung nach `services/clients/` wäre Fehlklassifizierung. `DownloadExecutor` würde strukturell passen (ein externes Tool), aber Verschiebung hätte 0 Funktionsnutzen bei ~6 Importpfad-Änderungen — nicht gerechtfertigt.

**Quelle:** `docs/FINDINGS_INDEX.md` (diese Zeile); ursprünglich `docs/audits/SERVICES_ARCHITECTURE_AUDIT_2026-09-01.md`

<a id="f-062"></a>
### F-062

**ID:** MIG-06

**Status:** CLOSED (2026-09-02)

**Priorität:** war P3

Automatisierter Layer-Boundary-Test ergänzt (AST-basiert, `services/` darf nie `handlers`/`klassen`/`telegram` importieren) — Grenze war bereits sauber, ist jetzt dauerhaft gegen Regression abgesichert.

**Quelle:** `tests/test_services_layer_boundary.py`

<a id="f-063"></a>
### F-063

**ID:** DUP-05

**Status:** CLOSED (2026-09-02)

**Priorität:** war P1 (akzeptiert)

Check-then-Register-Race ohne Lock — behoben durch In-Memory-„in Bearbeitung"-Markierung (URL-/Content-Hash, TTL-basiert selbstheilend). Kein reiner UX-Feinschliff: schließt eine reale Race-Bedingung.

**Quelle:** `docs/audits/DUP05_IN_FLIGHT_RACE_FIX_2026-09-02.md`

<a id="f-064"></a>
### F-064

**ID:** — (`DuplicateCache.duplicate_count`)

**Status:** CLOSED (2026-09-03)

**Priorität:** P3

Vollständig charakterisiert (Nutzer-Auftrag: Stellen ermitteln, Bedeutung feststellen, URL-/Content-Verhalten vergleichen, Tests prüfen, Soll-Semantik festlegen): Feld wird repoweit von keinem Konsumenten gelesen (reine Persistenz-Telemetrie), live an echten Testdaten belegte Asymmetrie bestätigt (Artist „Zartmann": `url_duplicates.json` zwei Einträge mit `duplicate_count` 2/12, `content_duplicates.json` nur 2). Nutzer-Entscheidung: „Konsistent zählen" — beide Pfade zählen jetzt gleich (jeder Treffer, auch reine Checks) und werden zuverlässig persistiert (`check_url_duplicate()`/`check_content_duplicate()` rufen beide `_save_caches()` auf). Vollständige Suite: 2034 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_duplicate_cache_duplicate_count_consistency.py`

<a id="f-065"></a>
### F-065

**ID:** — (`DuplicateCache._normalize_url_for_cache`)

**Status:** CLOSED (2026-09-03)

**Priorität:** P3

`/embed/<id>`, `/live/<id>` normalisierten bisher nicht auf dieselbe Video-ID wie `/watch?v=<id>` (analog zum P0-F-Shorts-Fix) — fielen in den generischen netloc+path-Fallback-Zweig, dadurch als andere URL behandelt. Fix analog zum bereits vorhandenen Shorts-Zweig: beide Pfad-Formen teilen sich einen neuen `elif`-Zweig (Video-ID an derselben Position — letzter Pfad-Abschnitt), Query-String (z. B. `?start=30`/`?feature=share`) stört die Erkennung nicht. Pre-Fix-Diskriminierung bestätigt (6 neue Tests schlagen ungefixt fehl). Vollständige Suite: 2040 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_duplicate_handler.py::TestEmbedUrlNormalization`, `::TestLiveUrlNormalization`

<a id="f-066"></a>
### F-066

**ID:** — (`ArtistConfig`/`ArtistNormalizer`-Verdrahtung, `DuplicateDetector`)

**Status:** CLOSED (P1, PR #102)

**Priorität:** —

War offen seit P0-E — durch P1 vollständig behoben, `DuplicateDetector` nutzt jetzt denselben `ArtistProcessor`-Pfad wie die Metadaten-Pipeline. Zeile bewusst als Beispiel für den CLOSED-Zustand stehen gelassen (siehe Geltungsbereich oben).

**Quelle:** `docs/audits/P1_DUPLICATE_DETECTOR_ARTIST_NORMALIZER_WIRING_2026-09-02.md`

<a id="f-067"></a>
### F-067

**ID:** — (`run_test_bot.py` BOT_TOKEN-Leak)

**Status:** CLOSED (2026-09-02)

**Priorität:** P0

Security-Sweep (erster systematischer Secrets-in-Logs-Durchgang): `BOT_TOKEN` (URL-Pfad-Auth der Telegram-Bot-API) landete bei Verbindungsfehlern unmaskiert in der Exception-Message. Gefixt (Maskierung + `__main__`-Guard, der die Datei erst sicher testbar machte). Alle anderen geprüften Secrets (`NAVIDROME_PASS` bereits gefixt, `LASTFM_API_KEY`/`_SECRET`/`GENIUS_ACCESS_TOKEN` strukturell nicht betroffen — Header/POST-Body statt URL) unauffällig.

**Quelle:** `docs/audits/SECURITY_SECRETS_IN_LOGS_SWEEP_2026-09-02.md`

<a id="f-068"></a>
### F-068

**ID:** YTPARSE-01

**Status:** CLOSED (2026-09-02)

**Priorität:** P0

Live-Fund beim End-to-End-Testdownload über den echten Test-Bot: `_parse_artist_and_title()` in `utils/youtube_parser.py` splittete den generischen Bindestrich-Trenner (`\s*[-–—]\s*`, kein Whitespace zwingend) am erstbesten BAREN Bindestrich — bei „Miksu/Macloud, makko, t-low - Ich will" traf das den Bindestrich in „t-low" selbst statt des echten Artist/Titel-Trenners: Artist-Liste enthielt fälschlich isoliertes „t", Titel begann mit Leak „low - Ich will". Analog zum bereits bestehenden, aber hier fehlenden Schutz in `artist_processor.py::clean_artist_before_normalization()`. Gefixt: Regex verlangt jetzt `\s+` (zwingend Leerzeichen) auf beiden Seiten. Pre-Fix-Diskriminierung via `git stash` bestätigt (Test schlägt ungefixt fehl).

**Quelle:** `tests/test_youtube_parser.py::TestParseYoutubeTitleDocumentedExamples::test_t_low_comma_separated_no_x_keyword_is_not_split_on_bare_hyphen`

<a id="f-069"></a>
### F-069

**ID:** — (`mapping/artist_overrides.json` + `enhanced_metadata_processor.py` Schritt 6a, Kollab „Fritz & Paul Kalkbrenner")

**Status:** CLOSED (2026-09-09, PR #194)

**Priorität:** P2

Live-Fund End-to-End-Testdownload: „Fritz & Paul Kalkbrenner - Sky and Sand" landete im Ordner „Fritz/" mit Genre „Indie". `_split_multi_artists()` zerlegt „&"/„x"/„/"/„und" überall als Kollab-Trenner (an vielen Titeln korrekt) → `all_artists = ["Fritz", "Paul Kalkbrenner"]`; der abgeschnittene Primär „Fritz" ist eine andere, reale Band (australisch), der Resolver findet keinen Override → `source="parser"`, Last.fm-Tags der Band Fritz („shoegaze"/„dream pop"/„indie rock") → Genre „Indie". Gleiche Fehlerklasse wie Finding B/D. Ein generischer „gemeinsamer-Nachname"-Split-Fix ist unsicher (Macklemore & Ryan Lewis, Jay-Z & Kanye West sind echte Doppel-Primär-Acts) → gezielter Mapping-Override analog Miksu-Präzedenzfall. Fix: 8 Override-Einträge (Kollab-Schreibweisen von „Fritz … Paul Kalkbrenner" + Self-Eintrag „fritz kalkbrenner" → „Fritz Kalkbrenner"; Nutzer-Entscheid: Primär „Fritz Kalkbrenner", Paul als Zweit-Artist) **plus** neuer EMP-Schritt 6a: der UNGESPLITTETE Roh-Artist-String (`raw_artist_string` bzw. die stabile Komma-Form `", ".join(all_artists)`) wird gegen die Override-Stufe des `ArtistIdentityResolver` geprüft; greift ein Override, das eine Erweiterung des abgeschnittenen ersten Künstlers ist, wird `all_artists[0]` ersetzt (Paul bleibt über den all_artists-Rest-Zweig Zweit-Artist). Bare „Fritz" bleibt unberührt. Pre-Fix-Diskriminierung via `git stash` bestätigt (E2E-Test schlägt ungefixt fehl: `result.artist == "Fritz"`).

**Quelle:** `tests/test_collab_artist_shared_surname_kalkbrenner.py`

<a id="f-070"></a>
### F-070

**ID:** — (`mapping/artist_overrides.json`, Duo „Miksu & Macloud")

**Status:** CLOSED (2026-09-02)

**Priorität:** P1

Selber Live-Testdownload: der Schrägstrich in „Miksu/Macloud" wird überall bewusst als Kollaborations-Trenner behandelt (korrektes Verhalten für andere Titel), zerlegte hier aber den echten Duo-Namen — YT-Parser lieferte `parsed_artist="Miksu"` (nur `all_artists[0]`), das gewann laut Prioritätskette gegen den korrekten, unzerlegten `raw_artist`/`channel_name` „Miksu / Macloud" → finaler Artist „MIKSU" (Macloud komplett verloren). Bereits vorhandene Overrides deckten nur die „&"-Schreibweisen ab. Fix: 4 neue Override-Einträge (bare „miksu", „miksu / macloud", „miksu/macloud", „miksu x macloud" → „Miksu & Macloud"), Nutzer-Entscheidung für Mapping-Override statt Code-Änderung an der generischen Slash-Behandlung. Verifiziert mit echten Produktionsklassen (`ArtistProcessor.determine_best_artist()`), Pre-Fix-Diskriminierung via `git stash` bestätigt.

**Quelle:** `tests/test_artist_overrides_miksu_macloud_duo.py`

<a id="f-071"></a>
### F-071

**ID:** — (`filenamefixer.py::extract_main_artist()`, Library-Ordner „Miksu & Macloud")

**Status:** CLOSED (2026-09-02)

**Priorität:** P1

Nutzer-Fund nach obigem Mapping-Fix: der Tag zeigte korrekt „Miksu & Macloud", der Library-ORDNER blieb aber „Miksu" — `extract_main_artist()` splittet jeden Artist-String an „,"/„&"/„feat."/„ft."/„ x " fürs Ordner-Grouping (sinnvoll für echte Ad-hoc-Kollaborationen), zerlegte aber den bereits als atomaren Duo-Namen normalisierten Override-Wert zurück in „Miksu". Nebenwirkung: `check_library_duplicate()` (`services/duplicate/detector.py`) fand den vorhandenen Ordner dadurch auch nicht mehr (dessen `ArtistNormalizer` liefert seit dem Override-Fix ebenfalls „Miksu & Macloud"). Fix: Artist-Strings, die exakt einem Zielwert aus `artist_overrides.json` entsprechen, gelten als bereits kanonisch/atomar und werden nicht mehr gesplittet — Ad-hoc-Kollaborationen ohne eigenen Override-Eintrag unverändert. Pre-Fix-Diskriminierung via `git stash` bestätigt. Live end-to-end verifiziert (sauberer Testdownload nach vollständiger Miksu-Bereinigung: Ordner korrekt „Miksu & Macloud", erneuter Download desselben Tracks nach URL-Cache-Leerung korrekt als Duplikat über die Content-Cache-Ebene erkannt, keine erneute Datei-Verschwendung, korrekte Telegram-Meldung).

**Quelle:** `tests/test_filenamefixer.py::TestBuildFinalPathKnownGroupNames`

<a id="f-072"></a>
### F-072

**ID:** TAG-02 (`tag_writer.py::write_tags()`, doppelter Artist im ARTISTS-Tag)

**Status:** CLOSED (2026-09-02)

**Priorität:** P1

Nutzer-Fund am tatsächlich getaggten Testfile im Anschluss an obige zwei Funde: `ARTISTS`-Tag zeigte „Miksu & Macloud; Miksu & Macloud; MACLOUD; makko" — Duo-Name doppelt. Root Cause: `feat_artists` (roh: `["Miksu", "Macloud", "makko"]`, aus `enhanced_metadata_processor.py`s Fallback-Restartisten-Logik, die rohe geparste Artists gegen den bereits normalisierten `final_artist`-String vergleicht — funktionierte zufällig, solange kein Override einen rohen Fragment-Namen auf einen mehrteiligen kanonischen String abbildete) wird in `write_tags()` PRO EINTRAG normalisiert (Zeile 43-46) — „Miksu" trifft über den neuen Override auf denselben String wie der bereits finale Haupt-Artist „Miksu & Macloud", ohne Dedup danach. Fix: nach der Normalisierung case-insensitiv gegen `artist` und untereinander dedupen, `artist` behält immer den ersten Slot. Pre-Fix-Diskriminierung via `git stash` bestätigt. Verwandter, NICHT gefixter Punkt (separater Scope): die rohe-vs-normalisierte Vergleichslogik in `enhanced_metadata_processor.py` (Zeilen ~488-497) bleibt strukturell fragil für zukünftige ähnliche Override-Kollisionen — der Dedup in `write_tags()` fängt das Symptom robust ab, behebt aber nicht die eigentliche Ursache dort.

**Quelle:** `tests/test_tag_writer_multi_value_artists_tag.py::TestFeatArtistDuplicateAfterNormalizationIsDeduped`

<a id="f-073"></a>
### F-073

**ID:** — (Playlist-Downloads ohne Pro-Track-Duplikatprüfung)

**Status:** CLOSED (2026-09-02)

**Priorität:** P1

Nutzer-Fund beim Playlist-Testdownload: „Zartmann - schönhauser" existierte bereits als Single (`Zartmann/Singles/...`), wurde aber beim Download der Playlist „schönhauser EP" für denselben Track erneut heruntergeladen und als zweite Kopie unter `Zartmann/2025 - schönhauser EP/03 - schönhauser.m4a` abgelegt — der alte Duplicate-Cache-Eintrag wurde dabei durch den neuen (identischer Content-Hash) stillschweigend überschrieben. Root Cause: `_probe_artist_title_for_duplicate_check()` (`klassen/download_handler.py`) liefert für Playlist-URLs bewusst `(None, None)` zurück (dokumentiert, kein Zufallsbug) — `check_for_duplicates()` prüft für Playlists dadurch nur die URL-Ebene der Playlist selbst, nie Artist/Titel der einzelnen enthaltenen Tracks. Fix: `duplicate_detector` wird jetzt optional durch `YoutubeDownloader` → `enhanced_download_with_retry()` → `_process_playlist_download()` durchgereicht; die Playlist-Schleife ruft vor jedem Track-Download `check_for_duplicates()` mit dem eigenen Artist/Titel dieses Tracks auf und überspringt ihn bei Treffer (`DownloadResult(success=False, is_duplicate=True, ...)`, wird von `_register_playlist_track_duplicates()` korrekt nicht erneut registriert). `duplicate_detector=None` (Default) erhält das bisherige Verhalten für Aufrufer ohne eigenen Detector. Pre-Fix-Diskriminierung via `git stash` bestätigt.

**Quelle:** `tests/test_playlist_per_track_duplicate_check.py`

<a id="f-074"></a>
### F-074

**ID:** — (Metadata-Cache-Hit + Duplicate-Cache leer, verwaiste Rohdatei)

**Status:** CLOSED (2026-09-02)

**Priorität:** P2

Beim gezielten Testen der Library-Fallback-Ebene entdeckt (nicht der ursprünglich gemeldete Fund): wird `url_duplicates.json`/`content_duplicates.json` für einen Track geleert, dessen Library-Datei aber noch existiert UND dessen `metadata_cache`-Eintrag noch vorhanden ist, lädt die Pipeline die Audiodatei komplett neu von YouTube, der Metadata-Cache-Hit in `process_single_track()` (`enhanced_metadata_processor.py:283-287`) gibt aber sofort das alte `MetadataResult` zurück — `move_to_library()` (Schritt 16) wird dadurch nie aufgerufen. Die frisch heruntergeladene Datei blieb dadurch unverschoben/verwaist im `DOWNLOAD_DIR` liegen. Untersucht (vorher offene Frage): der bestehende 24h-Start-Sweep (`download_artifact_cleanup.py::cleanup_download_artifacts()`) erfasst solche Dateien zwar irgendwann (bekannte Endung, `mtime` > 24h), aber erst beim nächsten Bot-Neustart — bis dahin liegt die Datei ungenutzt in `DOWNLOAD_DIR`. Fix: `process_single_track()` ruft im Cache-Hit-Zweig jetzt sofort `cleanup_single_download_artifact()` (bereits bestehende Strategie-C-Utility, hier wiederverwendet statt dupliziert) für `track_metadata["filepath"]` auf — No-op, falls kein `filepath` vorhanden ist oder es (Normalfall, kein Cache-Hit) bereits außerhalb von `DOWNLOAD_DIR` liegt. Pre-Fix-Diskriminierung via direktem Testlauf bestätigt (Regressionstest schlägt ungefixt fehl: verwaiste zweite Rohdatei bleibt liegen). Bewusst NICHT Teil dieses Fixes: die redundante Netzwerk-Download selbst — das Leeren der Duplicate-Caches ist eine bewusste Nutzeraktion, die genau diese Schutzebene entfernt (kein Bug, sondern Absicht); die „Download erfolgreich"-Meldung mit dem (weiterhin korrekten) alten Library-Pfad bleibt technisch korrekt, nur uninformativ darüber, dass kein neuer Download tatsächlich übernommen wurde — als reine UX-Nuance nicht weiterverfolgt.

**Quelle:** `tests/test_metadata_processor_happy_path.py::test_cache_hit_after_redundant_redownload_cleans_up_orphaned_raw_file`

<a id="f-075"></a>
### F-075

**ID:** — (Playlist-Album unvollständig durch Singles-Vorrang)

**Status:** CLOSED (2026-09-02)

**Priorität:** P1

Folge-Fund zur Zeile oben (Playlist-Downloads ohne Pro-Track-Duplikatprüfung): der dortige Fix übersprang den doppelten Track nur, das Album blieb dadurch unvollständig — zusätzlich griff bereits VOR diesem Check der Metadata-Cache-Kurzschluss in `CacheManager.lookup_playlist_track()`/`_build_result()`, der einen Treffer als „Erfolg" meldet, ohne die Datei in den Album-Ordner zu verschieben. Live beobachtet: „wie du manchmal fehlst" fehlte im Album „Zartmann - dafür bin ich frei EP" (Track 6/8), obwohl bereits unter `Zartmann/Singles/` vorhanden. Nutzer-Entscheidung: Playlist-/Album-Vollständigkeit hat bewusst Vorrang vor der älteren Einzeldatei. Fix: neue Methode `DuplicateDetector.resolve_playlist_single_conflict()` — findet einen Treffer ausschließlich in einem Ordner, der exakt „Singles" heißt (andere, bereits existierende Alben werden nicht angetastet), löscht die Datei physisch und invalidiert den zugehörigen Duplicate-Cache-Eintrag. Läuft in `_process_playlist_download()` jetzt VOR dem Cache-Check, sodass dieser die Datei danach korrekt als fehlend erkennt und der Track normal (neu) heruntergeladen wird. Pre-Fix-Diskriminierung via `git stash` bestätigt. Live end-to-end verifiziert (Album „Zartmann - 11 bis 2", Track „Ritalin 4K" existierte als Singles-Datei aus einem vorherigen Testdownload — Datei korrekt gelöscht, Track neu heruntergeladen, Album 6/6 vollständig).

**Quelle:** `tests/test_duplicate_detector_playlist_singles_priority.py`, `tests/test_playlist_singles_priority_pre_check.py`

<a id="f-076"></a>
### F-076

**ID:** — (`youtube_parser.py::_clean_bracket_content()`, freistehende Auflösungsangabe im Titel)

**Status:** CLOSED (2026-09-02)

**Priorität:** P1

Direkter Folge-Fund desselben Live-Testdownloads (Album „Zartmann - 11 bis 2"): 3 von 6 Tracks wurden mit angehängter Auflösungsangabe getaggt (Titel „Mama 4K"/„Ritalin 4K"/„Easy 4k" statt „Mama"/„Ritalin"/„Easy"). Root Cause: im Original-YouTube-Titel (z.B. „Zartmann - Mama (prod. by Drumla) [Official Video] 4K") stand „4K" NICHT in eigenen Klammern wie im bereits behandelten Fall „[4K]" — nach Entfernen von „[Official Video]" blieb „4K" als freistehendes, durch Whitespace abgetrenntes Suffix zurück, das keines der bestehenden Klammer-Patterns erfasste. Fix: zusätzliches Pattern in `_clean_bracket_content()` entfernt einen freistehenden Auflösungs-/Qualitäts-Marker (4k/8k/2k/hd/uhd/1080p/720p/480p/360p etc.) am Ende des (Titel-)Strings, unabhängig davon ob geklammert. Pre-Fix-Diskriminierung via `git stash` bestätigt (4 Tests schlagen ungefixt fehl).

**Quelle:** `tests/test_youtube_parser.py::TestCleanBracketContent::test_removes_bare_trailing_resolution_marker`, `tests/test_youtube_parser.py::TestParseYoutubeTitleBareTrailingResolutionMarker`

<a id="f-077"></a>
### F-077

**ID:** — (`progress_tracker.py::ProgressTracker`, Playlist-Progress-State-Erweiterung)

**Status:** CLOSED (2026-09-02)

**Priorität:** P3

Nutzer-Vorschlag (kein Bug-Report): `compute_progress_message()` erhöhte `processed_items` bisher bei JEDEM Aufruf blind um 1, unabhängig davon ob ein Element tatsächlich fertig war — zu grob für eine Playlist mit mehreren Status-Updates pro Track. Aktuell in Produktion nirgends live verdrahtet (`init_tracker()`/`self.progress_tracker` in `download_utils.py`/`download_handler.py` werden konstruiert, aber `compute_progress_message()`/`set_current_item()` haben 0 Aufrufer im Repo — bereits in `tests/test_progress_tracker.py` dokumentiert), daher kein akuter Produktionsfehler, aber ein Semantik-Fix vor künftiger Verdrahtung. Erweiterung (Architektur bewusst NICHT neu gebaut): neue `completed_items`-Liste + `mark_completed(item_name)` — `processed_items` wird jetzt ausschließlich daraus abgeleitet (Anzahl echter Abschlüsse), `compute_progress_message()` erhöht nichts mehr selbst. Dabei entdeckter Nebeneffekt gefixt: der 0-Elemente-Zweig der Nachrichtenerzeugung zeigte `current_item` bisher nicht an (durch den alten blinden Zähler faktisch nie mit `processed_items == 0` erreichbar, jetzt ein echter, häufiger Zustand — z.B. erster Track lädt noch). Telegram-spezifische Darstellung (Fortschrittsbalken, Emoji-Sektionen) bleibt bewusst Aufgabe der aufrufenden Schicht, nicht Teil dieser Erweiterung. Pre-Fix-Diskriminierung via `git stash` bestätigt (8 Tests schlagen ungefixt fehl).

**Quelle:** `tests/test_progress_tracker.py::TestMarkCompleted`, `tests/test_progress_tracker.py::TestComputeProgressMessage`

<a id="f-078"></a>
### F-078

**ID:** — (Playlist-Fortschrittsanzeige, `ProgressTracker`-Verdrahtung)

**Status:** CLOSED (2026-09-02)

**Priorität:** P3

Direkter Folgeschritt zur Zeile oben (Nutzer-Freigabe): der bis dahin ungenutzte `ProgressTracker` wird jetzt tatsächlich live verdrahtet, damit Schritt 3/6 ("Audio-Download") während eines Playlist-Downloads laufend aktualisiert statt eine statische Meldung für die gesamte Download-Dauer zu zeigen. `_process_playlist_download()` (`services/downloader/download_utils.py`) erzeugt pro Playlist einen `ProgressTracker`, ruft `set_current_item()`/`mark_completed()` pro Track (`mark_completed()` in einem neuen `finally:`-Block, damit auch fehlgeschlagene Tracks den Zähler korrekt weiterschalten) und ruft `status_callback` (throttled über `tracker.compute_progress_message()`) mit dem `ProgressTracker`-Objekt selbst auf — reiner Zustand, kein vorformatierter Text, `services/` bleibt dadurch weiterhin frei von Telegram-Importen (durch `tests/test_services_layer_boundary.py` automatisiert abgesichert, bleibt grün). Ersetzt die vorherige `status_callback`-Signatur `(chat_id, step, total, message, module)`, die 0 echte Aufrufer hatte. `status_callback` wird jetzt durch `YoutubeDownloader` (`services/downloader/downloader.py`) durchgereicht und in `klassen/download_handler.py` als neue Methode `_on_playlist_progress()` gebunden — baut dort die eigentliche Telegram-Darstellung (Fortschrittsbalken + "⬇️ Aktuell"/"✅ Abgeschlossen"-Sektionen, letztere auf die letzten 8 Einträge begrenzt) und sendet über das bestehende `status_msg`. Pre-Fix-Diskriminierung via `git stash` bestätigt (13 Tests schlagen ungefixt fehl).

**Quelle:** `tests/test_playlist_progress_callback.py`, `tests/test_download_handler_playlist_progress_callback.py`, `tests/test_youtube_downloader_telegram_decoupling.py`

<a id="f-079"></a>
### F-079

**ID:** — (Dead-Code-/Legacy-Cleanup-Audit, 8 Kandidaten)

**Status:** CLOSED (2026-09-02)

**Priorität:** P3

Nutzer-Auftrag: vollständiges Read-Only-Audit des `main`-Baums auf verwaiste Dateien, danach explizite Freigabe „lösche 1-8". Entfernt: `handlers/error_handler.py` (415 Zeilen, unveraendert seit Initial-Commit, 0 Referenzen, vollstaendig durch `handlers/enhanced_error_handler.py` ersetzt), `handlers/status_handler.py` (1-Zeilen-Stub, 0 Referenzen, ersetzt durch `handlers/enhanced_status_handler.py`), `handlers/adapters/__init__.py` (leeres Scaffold-Verzeichnis — bereits von zwei frueheren Audits als tot markiert, aber nie entfernt, siehe `docs/archive/POST-SERVICES_PROJECT-WIDE_ARCHITECTURE_AUDIT.md` G.4), `helfer/telegram_escaper.py` (0 Referenzen, 0 Tests, kein `__main__`), `Download_Pipeline.txt` (versehentlich eingechecktes rohes Log-Mitschnitt-Artefakt), `migration_report.json` (einmaliger Migrationsreport vom 2025-09-30 mit Pfadverweis auf eine andere Maschine), `mapping/test_genre_map.py` (falsch platzierte Legacy-Testdatei ausserhalb `tests/`, dadurch vom etablierten `pytest tests/`-Workflow nie erfasst — beim Baseline-Lauf mit bloßem `pytest` **7 von 8 Tests bereits fehlschlagend**, bestätigt echten Bitrot statt nur Fehlplatzierung), `__init__.py` (Root, 0 Bytes, 0 Referenzen). Vor/nach der Löschung mit bloßem `pytest` (sammelt auch außerhalb `tests/` ein) verglichen: exakt die 8 entfernten Testfälle fehlen danach, alle übrigen 1829 unveraendert gruen, 0 Regressionen. Alle anderen Audit-Funde (`scripts/*`, `mapping/*.yaml`, `docs/archive/*`) als aktiv/historisch bestaetigt, nicht angetastet.

**Quelle:** `git diff --stat` dieses Commits (reine Loeschungen, keine Code-Aenderung)

<a id="f-080"></a>
### F-080

**ID:** — (Telegram Download-Control-Center: Cancel + Live-Status)

**Status:** CLOSED (2026-09-02)

**Priorität:** P1

Nutzer-Vorgabe (neue Phase): „📥 Downloads" wird von einer statischen 2-Optionen-Liste zu einem echten Steuerzentrum mit Live-Status und Abbruch-Funktion. Neu: `services/downloader/active_downloads.py::ActiveDownloadRegistry` (prozessweite, threadsichere Registry, auf `RichMenuHandler` verankert — im Gegensatz zu `DownloadHandler`, das pro Update neu instanziiert wird) + `DownloadCancelledError` (`services/downloader/errors.py`, non-retryable). Hard-Cancel: ein Cancel-Check-Hook wird einmalig in `ydl_opts["progress_hooks"]` injiziert (`enhanced_download_with_retry()`) und dadurch automatisch von jedem nachfolgenden yt-dlp-Aufruf (Single **und** jeder Playlist-Track) mitgezogen — bricht den *gerade laufenden* Track sofort ab, nicht erst den nächsten. Soft-Cancel: `_process_playlist_download()` prüft vor jedem Track zusätzlich `is_cancel_requested()` und startet dann keine weiteren Tracks. `DownloadHandler.handle_youtube_links()` registriert/deregistriert (finally-Block) den aktiven Download und unterscheidet „echter Fehlschlag" von „abgebrochen" (eigene, kurze Meldung bei 0 fertigen Tracks; bei Playlists mit bereits fertigen Tracks läuft die normale Metadaten-/Bibliotheks-/Zusammenfassungs-Pipeline weiter — die Zusammenfassung selbst zeigt „🛑 Download abgebrochen" statt des Erfolgs-Headers). Telegram-Seite (`handlers/menu/rich_menu_system.py`, neuer `dl:`-Callback-Präfix, bewusst nicht admin-gated): „🔄 Aktive Downloads" zeigt Titel/Fortschrittsbalken/aktuellen Track/zuletzt abgeschlossene Tracks/verbleibende Anzahl aus demselben geteilten `ProgressTracker`, den auch die automatischen Zwischen-Updates nutzen; „❌ Abbrechen" erscheint nur, wenn tatsächlich ein Download aktiv ist (keine toten Buttons); „ℹ️ Details" zeigt URL/Typ/Laufzeit/Fortschritt. Bewusst **nicht** Teil dieser Ausbaustufe (Nutzer-Priorisierung): „📋 Download-Verlauf"/„🔁 Erneut versuchen" (brauchen persistenten JSON-Verlaufsspeicher, eigener Folgeschritt — aktuell nur Platzhalter „kommt in einem späteren Schritt"), „🔄 Reprocessing" (eigener Bereich laut Nutzer-Entscheidung), Pause/Resume (Nutzer-Entscheidung: technisch deutlich anspruchsvoller als Cancel bei yt-dlp/Playlist-Orchestrierung, unnötige Komplexität). Pre-Fix-Diskriminierung via `git stash` für jeden Teilschritt bestätigt. Vollständige Suite: 1895 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_active_download_registry.py`, `tests/test_download_executor_cancel.py`, `tests/test_playlist_download_cancellation.py`, `tests/test_download_handler_active_download_lifecycle.py`, `tests/test_rich_menu_download_control_center.py`

<a id="f-081"></a>
### F-081

**ID:** — (Download-Verlauf/Erneut-versuchen, persistenter Speicher)

**Status:** CLOSED (2026-09-03)

**Priorität:** war P2

Umgesetzt: neuer `services/downloader/download_history.py::DownloadHistoryStore` (struktureller Zwilling zu `duplicate/cache.py` — atomares Schreiben, `Config.DOWNLOAD_HISTORY_DIR`, gedeckelt auf 20 Einträge/Chat), als geteilte, prozessweite Instanz analog zu `ActiveDownloadRegistry` auf `RichMenuHandler` verankert. Vier Schreib-Hooks in `klassen/download_handler.py` (Single-Erfolg, Playlist-Erfolg pro Track, Fehlschlag, Abbruch) über `_record_history_entry()`, No-op-sicher falls kein Store injiziert (bestehende Tests bypassen `__init__()`). „📋 Download-Verlauf" zeigt jetzt die letzten Einträge des Chats (neueste zuerst, Status-Icons ✅/❌/🛑) mit je einem „🔁 Erneut versuchen"-Button. Retry baut bewusst KEINEN Eingriff in `handle_youtube_links()` (als „große Klasse" geschützt, CLAUDE.md Abschnitt 19), sondern ein schreibgeschütztes Duck-Typing-Adapterobjekt anstelle des eingefrorenen PTB-`Update`/`Message` und reicht es an den bereits produktiv genutzten `_process_url()`-Pfad weiter — keine Parallel-Implementierung der Pipeline. Volle Suite: 2097 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_download_history_store.py`, `tests/test_download_handler_history_recording.py`, `tests/test_rich_menu_download_history.py`

<a id="f-082"></a>
### F-082

**ID:** — (`rich_menu_handler.py::_process_url()`, Bot blockiert während Downloads)

**Status:** CLOSED (2026-09-02)

**Priorität:** P0

Live-Fund direkt beim Testen der Zeile oben (Nutzer-Report: „sobald Download läuft öffnet sich das Menü nicht"): die Telegram-`Application` läuft ohne `concurrent_updates=True` (`bot.py`) — PTB holt das nächste Update aus der Warteschlange erst, NACHDEM der Handler für das aktuelle Update komplett zurückgekehrt ist. `_process_url()` awaitete `handler.handle_url()` bisher direkt — das blockierte dadurch die Verarbeitung JEDES weiteren Updates (inkl. Menü-Klicks) für die gesamte Downloaddauer, live bestätigt über einen „Query is too old"-`BadRequest` für einen während eines laufenden Downloads geklickten Button. Damit war „🔄 Aktive Downloads"/„❌ Abbrechen" aus der Zeile oben *praktisch unerreichbar*, solange ein Download lief — trotz korrekter Implementierung dort. Root Cause vorbestehend (nicht durch das Control-Center verursacht), aber erst durch dessen Anwendungsfall (Interaktion WÄHREND eines Downloads) überhaupt bemerkbar. Fix: der Download läuft jetzt als eigenständiger `asyncio.create_task()` in `_process_url()` statt inline awaited zu werden — PTB verarbeitet das nächste Update ohne Wartezeit. Bewusst NICHT die globale `concurrent_updates`-Einstellung geändert (deutlich größerer Blast-Radius). Pre-Fix-Diskriminierung ungewöhnlich eindeutig: der Kern-Regressionstest hängt am ungefixten Code tatsächlich (echter Deadlock, kein Assertion-Fehlschlag) — entspricht exakt dem gemeldeten Symptom. Vollständige Suite: 1899 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_rich_menu_handler.py::TestProcessUrlRunsAsBackgroundTask`

<a id="f-083"></a>
### F-083

**ID:** — (`rich_menu_handler.py::get_telegram_handlers()`, fehlender `^dl:`-CallbackQueryHandler)

**Status:** CLOSED (2026-09-02)

**Priorität:** P1

Live-Fund direkt beim erneuten Testen nach der Zeile oben (Nutzer-Report: „Downloads lässt sich öffnen aber die restlichen Buttons sind tot außer Hauptmenü"): `CallbackQueryHandler` werden PTB-seitig über feste `pattern=`-Allowlists geroutet (`^menu:`, `^dup:`, `^backup_`, `^status_`, …) — das interne `dl:`-Präfix-Routing in `RichMenuSystem.handle_callback()` (bereits korrekt implementiert, siehe Zeile „Telegram Download-Control-Center" oben) wurde dadurch nie erreicht, weil in `get_telegram_handlers()` schlicht **kein** Handler für `^dl:` registriert war. PTB fand für `dl:*`-Callback-Daten dadurch keinen passenden Handler und tat gar nichts — weder Log-Eintrag noch Exception, was die Fehlersuche erschwerte (kein Fehlerbild, nur Stille). `menu:download` selbst funktionierte bereits (passt auf das bestehende `^menu:`-Pattern), nur die `dl:*`-Folge-Callbacks liefen ins Leere. Fix: `CallbackQueryHandler(self.menu_system.handle_callback, pattern="^dl:")` ergänzt. Pre-Fix-Diskriminierung via `git stash` bestätigt (3 Tests schlagen ungefixt fehl). Vollständige Suite: 1902 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_rich_menu_handler.py::TestGetTelegramHandlersRegistersDlPrefix`

<a id="f-084"></a>
### F-084

**ID:** — (`download_result_reporter.py::build_final_summary_message()`, „N/A" nach Mid-Track-Abbruch)

**Status:** CLOSED (2026-09-02)

**Priorität:** P2

Live-Fund beim ersten erfolgreichen End-to-End-Test des Hard-Cancel (Nutzer bricht Playlist-Download während Track 2 ab, Track 1 bereits fertig): die Abschluss-Zusammenfassung zeigte „Beispiel-Track: N/A" / „Speicherort: N/A" trotz erfolgreich abgeschlossenem Track 1. Root Cause: der Pfad wurde blind aus `tracks[-1]` gelesen — bei einem Abbruch ist der letzte Listeneintrag aber der neue, durch `DownloadCancelledError` erzeugte fehlgeschlagene Track-2-Eintrag ohne `library_path`. Fix: für Playlists wird jetzt `reversed(tracks)` nach dem ersten Eintrag mit einem tatsächlich vorhandenen `library_path` durchsucht statt blind der letzte genommen; Single-Downloads unverändert über `result.get("library_path")`. Zusätzlich Header/Tracks-Zeile der Zusammenfassung angepasst: „🛑 Download abgebrochen" / „N/M abgebrochen bei" statt „🎉 … erfolgreich" bei `cancelled=True`. Live end-to-end verifiziert (korrekte „1/2 abgebrochen bei"-Meldung nach dem Fix).

**Quelle:** `tests/test_download_result_reporter.py::TestBuildFinalSummaryMessageCancelled`, `tests/test_download_result_reporter.py::test_cancelled_mid_track_shows_last_successful_track_not_na`

<a id="f-085"></a>
### F-085

**ID:** — (`rich_menu_system.py`, dl:-Menüs mit `parse_mode="Markdown"` an dynamischen Inhalten)

**Status:** CLOSED (2026-09-02)

**Priorität:** P1

Live-Fund direkt im Anschluss an den N/A-Fix oben (Nutzer testete erneut live): Klick auf „ℹ️ Details" während eines laufenden Downloads warf zweimal reproduzierbar `BadRequest: Can't parse entities: can't find end of the entity starting at byte offset 120`. Ursache: `active.url` (eine echte YouTube-Playlist-URL mit „_", z. B. „…list=OLAK5uy_nRANgdz-…") wurde roh in eine mit `parse_mode="Markdown"` gesendete Nachricht eingebettet — Telegrams Legacy-Markdown-Parser interpretiert ein einzelnes „_" als unvollständig geschlossene Kursiv-Formatierung. Dieselbe Gefahr bestand systemisch in allen dl:-Bildschirmen mit dynamischen/externen Inhalten (Tracktitel, Artist-/Albumnamen aus `tracker.current_item`/`completed_items`, `active.title`): `_render_download_menu()`, `_handle_download_active()`, `_handle_download_details()`. Fix: `parse_mode="Markdown"` aus der gesamten dl:-Sektion entfernt (alle 5 Methoden, auch die beiden bislang statischen/sicheren, für Konsistenz und um die ganze Risikoklasse zu eliminieren statt einzelne Felder selektiv zu escapen — genau dieses selektive Escapen hatte die URL im vorherigen Stand bereits übersehen). `*bold*`-Syntax aus den Kopfzeilen entfernt, da ohne `parse_mode` sonst wörtliche Sternchen erschienen wären. Pre-Fix-Diskriminierung via `git stash` bestätigt (3/5 neue Tests schlagen ungefixt fehl). Vollständige Suite: 1908 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_rich_menu_download_control_center.py::TestDlMessagesAvoidMarkdownParseErrors`

<a id="f-086"></a>
### F-086

**ID:** — (`download_executor.py::download_single_track()`/`download_utils.py::_process_single_download()`, `.part`-Datei nach Hard-Cancel bleibt dauerhaft liegen)

**Status:** CLOSED (2026-09-02)

**Priorität:** P2

Gezielte Untersuchung des verbleibenden Cancellation-P2-Punkts (Nutzer-Auftrag): der `_capture_raw_downloaded_path`-Hook beider Download-Pfade wertete bisher nur `status=="finished"` aus. Ein Hard-Cancel (oder jeder andere Fehler) WÄHREND des eigentlichen Downloads — `status=="downloading"`, der weitaus größte Teil der gesamten Downloaddauer und damit der realistische Fall für einen Nutzer-Abbruch — ließ `raw_downloaded_path` dadurch auf `None` stehen, obwohl yt-dlp zu diesem Zeitpunkt bereits real eine `.part`-Datei auf der Platte hat (`status["tmpfilename"]`, per yt-dlp-Quellcode verifiziert: `FileDownloader.temp_name()` = `filename + ".part"`, `status["filename"]` bleibt bis `status=="finished"` der noch nicht existierende Zielname). `cleanup_single_download_artifact()` griff dadurch im Cancel-/Fehlerfall faktisch nie, solange der Fehler während statt nach dem Rohdownload auftrat. Verifiziert (Kernfrage des Auftrags): der 24h-Start-Sweep (`download_artifact_cleanup.py::cleanup_download_artifacts()`) erfasst `.part`/`.ytdl`-Dateien bewusst NIE (dokumentierte Design-Entscheidung, siehe dortiger Docstring) — für exakt diese Artefaktklasse existierte damit **kein einziger** Cleanup-Pfad, weder sofort noch verzögert. Fix: beide `_capture_raw_downloaded_path`-Hooks werten jetzt jeden Hook-Aufruf aus (`status.get("tmpfilename") or status.get("filename")`) statt nur `"finished"` — nutzt yt-dlps eigenes, autoritatives Feld für die tatsächlich physisch vorhandene Datei, keine eigene Pfad-Rekonstruktion. Kein Verhaltensunterschied im Erfolgsfall (`"finished"` liefert kein `tmpfilename`, Fallback auf `"filename"` identisch zum bisherigen Wert). Pre-Fix-Diskriminierung via `git stash` bestätigt (3 neue Tests schlagen ungefixt fehl). Vollständige Suite: 1912 passed, 1 skipped, 0 Regressionen. Verbleibendes, bewusst nicht behobenes Restrisiko (sehr schmales Zeitfenster: Abbruch exakt vor dem allerersten Hook-Aufruf, sowie ein Bot-Crash/Kill statt eines regulären Cancel — dort läuft kein except-Block) als `OPEN (akzeptiert)` in der Zeile darunter dokumentiert.

**Quelle:** `tests/test_download_executor_cancel.py::TestDownloadCancelledErrorIsNotRetried::test_cancel_during_downloading_status_cleans_up_part_file`, `tests/test_download_utils_single_download_cleanup.py::TestDownloadingStatusPartFileCleanup`

<a id="f-087"></a>
### F-087

**ID:** — (`utils/youtube_parser.py::_clean_title_suffixes()`, "OFFICIAL ... VERSION"-Klammer-Suffix)

**Status:** CLOSED (2026-09-03)

**Priorität:** P2

Live-Fund (echter Testdownload über den Test-Bot): "SIDO - AUGEN AUF (OFFICIAL HD VERSION AGGROTV)" / "SIDO - SCHLECHTES VORBILD (OFFICIAL HD VERSION AGGRO BERLIN)" behielten den kompletten Klammer-Suffix in Datei-/Tag-Namen. Ursache: keine bestehende Regel in `_clean_title_suffixes()` (der YouTube-Titel-PARSING-Stufe, vor `title_cleaner.py::light_title_cleanup()`) erfasste eine Klammer, deren erstes Wort ein Marketing-Schlüsselwort ist, gefolgt von einem reinen Kanalnamen — „OFFICIAL HD VERSION AGGROTV" enthält weder „video" noch „audio" noch ein anderes bereits erkanntes Schlüsselwort. Fix: neue Regel in `_clean_title_suffixes()` entfernt die komplette Klammer, sobald das erste Wort ein bekanntes Marketing-Schlüsselwort ist (official/music/lyric/video/audio/live/version/remaster/hd/4k/vevo/explicit), unabhängig von allen Folgewörtern — nur am Titelende verankert, analog zu den übrigen Regeln dieser Funktion. Erst versuchsweise in `title_cleaner.py::light_title_cleanup()` gelöst, auf Nutzer-Entscheidung stattdessen in die vorgelagerte `youtube_parser.py`-Parsing-Stufe verlegt (konsistent mit dem bereits etablierten Bare-„prod."-Fix dort). Pre-Fix-Diskriminierung bestätigt (5 von 7 neuen Tests schlagen ungefixt fehl). Volle Suite: 2102 passed, 1 skipped, 2 vorbestehende/unabhängige Fehlschläge (siehe Zeile unten), 0 durch diesen Fix verursachte Regressionen. **Nachtrag, selbiger Tag** (zweiter echter Testdownload: "Christina Stürmer - Ein Teil von mir (offical Video) - Lyric Video" → blieb bei "Ein Teil von mir (offical Video) - Lyric"): zwei weitere Lücken am selben Muster — (1) „offical" (Tippfehler, fehlendes zweites „i", verbreiteter YouTube-Tippfehler) matchte „official" nicht, `offici?al` deckt beide Schreibweisen ab; (2) die Klammer-Regel war zwingend an das Titelende verankert — eine Marketing-Klammer, der noch ein weiterer Suffix folgt, wurde dadurch nie erfasst, selbst bei korrekter Schreibweise. Anker entfernt (bewusster Trade-off: erkennt jetzt auch eine Marketing-Klammer mitten im Titel — identische, bereits etablierte Risikoklasse wie die längst bestehenden unverankerten „(live)"/„(live in …)"-Muster in `_clean_bracket_content()`) + neue, weiterhin verankerte Regel für einen zusätzlichen, nicht geklammerten Bindestrich-Suffix am Titelende („- Lyric Video"). Pre-Fix-Diskriminierung bestätigt (5 von 7 neuen Tests schlagen ungefixt fehl). Volle Suite: 2108 passed, 1 skipped, dieselben 2 vorbestehenden/unabhängigen Fehlschläge, 0 neue Regressionen.

**Quelle:** `tests/test_youtube_parser.py::TestCleanTitleSuffixesOfficialVersionSuffix`, `::TestCleanTitleSuffixesOfficialVersionSuffixNachtrag`

<a id="f-088"></a>
### F-088

**ID:** — (`mapping/artist_overrides.json`, verwaister „Toobrokeforfiji"-Eintrag)

**Status:** CLOSED (2026-09-03)

**Priorität:** war P3

Beim Vollsuite-Lauf des TitleCleaner-Fixes entdeckt: `tests/test_artist_overrides_orphan_cleanup.py` schlug fehl, weil „Toobrokeforfiji" (aus den viel früheren Live-Tests der Genre-Lock-in-Phase dieser Session) in der echten `mapping/artist_overrides.json` steht, aber nicht in der statischen Test-Whitelist (`WHITELIST_VALUES_LOWER`) erfasst war. Nutzer-Entscheidung: „Toobrokeforfiji" ist ein gewollter, dauerhafter Override — Whitelist entsprechend erweitert (20 statt 19 erwartete Keys), Eintrag in `artist_overrides.json` bleibt bestehen.

**Quelle:** `tests/test_artist_overrides_orphan_cleanup.py`

<a id="f-089"></a>
### F-089

**ID:** — (`BotStatusTracker.update_handler_status`/`record_user_activity`, Funktionslücke aus dem Handler-Sweep)

**Status:** CLOSED (2026-09-03)

**Priorität:** war P3

Der "🤖 Bot-Status"-Screen (`handlers/enhanced_status_handler.py::show_bot_status()`) zeigt "Handler: Gesamt/Aktiv" und "User-Aktivität: Aktive Users/Letzte Aktivitäten" aus `BotStatusTracker.get_handler_overview()`/`get_user_activity()` an — beide Methoden lasen aus Feldern, die nie beschrieben wurden (`update_handler_status()`/`record_user_activity()` hatten 0 Aufrufer), Anzeige dadurch dauerhaft 0/leer. Fix: `record_user_activity()` an denselben 7 Telegram-Einstiegspunkten aufgerufen, die bereits für den Wartungsmodus-Gate-Check instrumentiert sind (gemeinsamer neuer Helfer `handlers/menu/activity_tracking.py::record_activity()`, analog zu `maintenance_gate.py`) — nur tatsächlich durchgelassene (nicht per Wartungsmodus blockierte) Interaktionen zählen. `update_handler_status()` wird in einer neuen, isoliert testbaren Methode `RichMenuHandler._record_initial_handler_statuses()` aufgerufen (aus `initialize()` herausgezogen, das selbst wegen vieler echter Handler-Konstruktionen nicht end-to-end unit-testbar ist) — zeichnet "active"/"error" für alle 10 dort initialisierten Handler auf, je nachdem ob deren Konstruktion erfolgreich war. `update_service_status()` (dritte, ebenfalls ungenutzte Methode derselben Klasse) bewusst NICHT mitbehoben — ihre "gesund"-Semantik für die 4 vordefinierten Services würde neue, nicht belegte Business-Logik über mehrere Dateien hinweg erfordern (kein Rateraten bei Unsicherheit). Pre-Fix-Diskriminierung bestätigt (10 neue Tests schlagen ungefixt fehl). Volle Suite: 2168 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_activity_tracking.py`, `tests/test_rich_menu_activity_tracking.py`, `tests/test_rich_menu_handler_activity_tracking.py`

<a id="f-090"></a>
### F-090

**ID:** — (Handler-Methoden-Level-Sweep, Cleanup der 22 bestätigten DEAD-Kandidaten)

**Status:** CLOSED (2026-09-03)

**Priorität:** war P3

Fortsetzung/Abschluss der Cleanup-Phase des `HANDLER_METHOD_LEVEL_SWEEP_2026-09-03.md` (Nutzer-Freigabe „Punkt 4"): alle 22 damals katalogisierten DEAD-Kandidaten vor der Löschung nochmals frisch repoweit gegrept (CLAUDE.md Abschnitt 20 — Wiederholungsnachweis unmittelbar vor Löschung, nicht nur Verlass auf den älteren Audit-Stand), keiner hatte einen echten Aufrufer bekommen. Dabei 2 zusätzliche, transitiv tote Funde entdeckt und mitentfernt: `create_enhanced_logger_handler()` (einziger Aufrufer war das bereits als DEAD gelistete `integrate_enhanced_logger_handler()`) und `EnhancedErrorHandler._menu_fallback_recovery()` (einziger Aufrufer war das gelistete `handle_menu_system_error()`). Entfernt aus 10 Dateien: `handlers/enhanced_error_handler.py` (`integrate_enhanced_error_handler`, `install_global_exception_handler`, `try_catch_decorator`, `handle_menu_system_error`, `_menu_fallback_recovery`), `handlers/enhanced_logger_menu_handler.py` (`handle_log_level_change`, komplette Klassen `LoggerModuleManager`/`LoggerStatsTracker`, `create_enhanced_logger_handler`, `integrate_enhanced_logger_handler`, `ModuleLoggerManager.get_module_log_file`), `handlers/enhanced_status_handler.py` (`format_bytes`, `integrate_status_handler`), `handlers/mugge_statistik_handler.py` (`create_statistics_handler`), `handlers/navidrome_menu_handler.py` (Klasse `MediaItem` inkl. `get_display_text`, `handle_recent`, `create_navidrome_handler`, zusätzlich das dabei entdeckte, selbst nie gelesene/geschriebene `self.search_cache`-Attribut), `handlers/test_menu_handler.py` (`create_test_handler`), `handlers/menu/rich_menu_handler.py` (`set_download_handler`/`set_admin_handler` inkl. der nie anderweitig gelesenen `self.download_handler`/`self.admin_handler`-Attribute), `handlers/menu/rich_menu_system.py` (`_handle_backup_bot_start`, `_handle_backup_lib_start`, `_find_menu_by_callback`), `handlers/admin/user_management_handler.py` (`add_new_user`), `services/clients/musicbrainz_client.py` (`_extract_release_group_id`). Begleitend 2 Tests angepasst, die direkt auf gelöschte Symbole zeigten (`tests/test_test_menu_handler.py::test_create_test_handler_factory`, `tests/test_enhanced_status_handler.py::TestFormatBytes`, beide entfernt statt umgeschrieben — testeten ausschließlich die gelöschte Funktion selbst). Bewusst nicht Teil dieser PR: die 2 UNCERTAIN-Fälle (`_initiate_download`/`_handle_regular_url`, weiterhin dokumentierte Legacy-Kompat-Wrapper), die 182 SELF_ONLY-Kandidaten (bräuchten einen Reachability-Graph statt Einzel-Grep). Volle Suite: 2165 passed, 1 skipped, 0 Regressionen. **Korrektur (2026-09-03, nachträglich):** die ursprüngliche Aussage in diesem Absatz, `logger.py::setup_module_logging()` sei nach diesem Cleanup verwaist, war falsch — die Funktion hat zwei echte, aktive Aufrufer (`EnhancedLoggerMenuHandler.__init__`, `EnhancedMetadataProcessor.__init__`), verifiziert bei der separaten Analyse des Logger-Toggle-Bugs (siehe Zeile darunter). Nicht mit `toggle_module()`/`ModuleLoggerManager` verwechseln, wo der tatsächliche Bug lag.

**Quelle:** `docs/audits/HANDLER_METHOD_LEVEL_SWEEP_2026-09-03.md`

<a id="f-091"></a>
### F-091

**ID:** — (`handlers/enhanced_logger_menu_handler.py::ModuleLoggerManager.toggle_module()`, Modul-Aktivierung schaltet Logger stumm statt Log-Datei einzurichten)

**Status:** CLOSED (2026-09-03)

**Priorität:** war P1

Live-Fund (Nutzer-Report): das Aktivieren eines Moduls über „📁 Log-Datei umschalten" (vormals irreführend „🔄 Toggle Debug" beschriftet) im Inline-Button-Menü führte NICHT dazu, dass eine dedizierte Log-Datei geschrieben wurde. Auf den ersten Blick zwei mögliche Ursachen — separat geprüft: (1) `logger.py::setup_module_logging()` selbst ist entgegen einer fehlerhaften Aussage im vorherigen Cleanup-PR **nicht** verwaist (siehe Korrektur in der Zeile oben), (2) der tatsächliche Root Cause lag in `toggle_module()`: togglete bisher `config["enabled"]` statt `config["file_handler"]`. Für jedes real aktive, aber noch nie über dieses Menü konfigurierte Modul (praktisch alle — die einzigen 6 vorkonfigurierten Default-Einträge entsprechen keinem echten Logger-Namen mehr, verifiziert per Grep) liefert `get_module_config()` per Default `enabled=True`; der erste Klick invertierte das zu `False`, und `_apply_module_config()` behandelt `enabled=False` als kompletten Logger-Stopp (`logger.disabled = True; return`), bevor die FileHandler-Logik überhaupt erreicht wird — das Modul wurde dadurch stummgeschaltet statt eine Log-Datei zu bekommen. Reproduziert per Skript am echten Produktionscode vor dem Fix (`logger.disabled=True`, `logger.handlers=[]` nach dem „Aktivieren"). Fix: `toggle_module()` ermittelt den Ausgangszustand jetzt aus der tatsächlichen Handler-Belegung des echten Loggers (Grundwahrheit statt notionellem Config-Default) und togglet ausschließlich `config["file_handler"]`; `config["enabled"]` wird dabei explizit auf `True` gesetzt (heilt auch bereits unter dem alten Verhalten kaputt-getoggelte Module beim nächsten Klick). Button-Beschriftung und Erfolgsmeldungen entsprechend klargestellt. Pre-Fix-Diskriminierung bestätigt (3 von 5 neuen Tests schlagen ungefixt fehl).

**Quelle:** `tests/test_enhanced_logger_menu_handler_module_toggle.py`

<a id="f-092"></a>
### F-092

**ID:** — (Hard-Cancel während FFmpeg-Postprocessing wird nicht erkannt)

**Status:** OPEN (akzeptiert)

**Priorität:** P3

Nebenfund derselben Untersuchung (nicht der ursprünglich gemeldete Fund, separater Mechanismus als die Zeile oben): der Cancel-Check-Hook ist ausschließlich in `ydl_opts["progress_hooks"]` verdrahtet — yt-dlp ruft `progress_hooks` nur während des eigentlichen Rohdownloads auf, NICHT während des nachfolgenden FFmpeg-Postprocessing-Schritts (`FFmpegExtractAudio`, Konvertierung nach m4a/mp3). Ein Cancel-Request, der exakt in dieses Zeitfenster fällt, wird dadurch nicht bemerkt — der Download läuft als vollständiger Erfolg durch, der `cancel_event` bleibt bis zum nächsten Track/Aufruf gesetzt, ohne Wirkung auf den bereits laufenden Postprocessing-Schritt. `postprocessor_hooks` (separater yt-dlp-Mechanismus für Postprocessing-Fortschritt) ist nirgends verdrahtet. Praktische Auswirkung als gering eingeschätzt (Postprocessing eines einzelnen Audio-Tracks dauert typischerweise nur wenige Sekunden, verglichen mit der gesamten Downloaddauer) — deshalb bewusst nicht behoben, sondern als akzeptiertes Restrisiko dokumentiert statt ungefragt eine `postprocessor_hooks`-Integration zu bauen (Scope-Erweiterung über den erteilten Auftrag hinaus). Bei Bedarf eigener, dedizierter Untersuchungsauftrag.

**Quelle:** Code-Analyse `services/downloader/download/download_executor.py::build_ydl_opts()` (nur `progress_hooks`, kein `postprocessor_hooks`), yt-dlp-Quellcode (`FileDownloader._hook_progress()` wird nur aus den Downloader-Klassen aufgerufen, nicht aus `PostProcessor`)

<a id="f-093"></a>
### F-093

**ID:** — (`scripts/reprocess_artist_metadata.py::process_file()`, beschädigte Datei bricht den gesamten Artist-Lauf ab)

**Status:** CLOSED (2026-09-02)

**Priorität:** P1

Phase-1-Optimierungsauftrag für `reprocess_artist_metadata.py` (Nutzer-Auftrag, vollständiger Vertragsaudit): `before = snapshot(path, artist_root)` (inkl. `mutagen.mp4.MP4(path)`) lief VOR dem umschließenden `try:`-Block der Datei-Verarbeitung — eine echte unlesbare/beschädigte `.m4a`-Datei (mutagen wirft z. B. `MP4StreamInfoError`) propagierte dadurch ungefangen aus `process_file()` heraus und brach die gesamte `for`-Schleife über alle Dateien des Artists in `main()` ab, statt nur diese eine Datei als `error` zu protokollieren — Verstoß gegen den expliziten Vertrag „ein fehlerhafter Track darf nicht automatisch den gesamten Artist-Lauf zerstören". Fix: eigener, dedizierter `try`/`except` um den BEFORE-Snapshot-Read mit identischer `result`-Struktur wie der bestehende Haupt-except-Block, damit `main()`s Aggregation (Fehler-Zählung, Summary) für beide Fehlerklassen gleich funktioniert. Pre-Fix-Diskriminierung bestätigt (2 neue Tests schlagen ungefixt fehl, inkl. direkter Loop-Reproduktion: gesunde Datei nach der beschädigten wurde vorher nie erreicht). Vollständige Suite: 1926 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_reprocess_artist_metadata.py::TestCorruptedFileErrorIsolation`

<a id="f-094"></a>
### F-094

**ID:** — (`scripts/reprocess_artist_metadata.py::process_file()`, reichhaltigerer Genre-Tag wird durch schwächeres frisches Ergebnis ersetzt)

**Status:** CLOSED (2026-09-02)

**Priorität:** P2

Gleicher Phase-1-Auftrag: eine frische `determine_genre_with_fallbacks()`-Antwort ist normales Antwortverhalten externer Quellen und kann — ohne Fehler — diesmal weniger Genre-Werte liefern als bereits im `©gen`-Tag stehen (z. B. aus einem früheren, reichhaltigeren Lauf); `_write_genres_m4a()`/`_write_genres_mp3()` (`tag_writer.py`, Produktionscode) überschreiben den Tag dann mit nur dem `primary`-Wert. Fehlte bisher ein zur MB-IDs-Regel (`before.get(key) or fresh.get(key)`) analoges Schutzmuster für Genre. Fix ausschließlich im Reprocessing-Skript (kein Eingriff in `tag_writer.py`, das auch der Produktions-Download-Pfad nutzt): neue Funktion `genre_would_downgrade()` — zählt bestehende Genre-Einträge (erkennt sowohl den aktuellen `"; "`- als auch den älteren `" / "`-Separator, siehe TagWriter-Separator-Wechsel 2026-09) gegen die frische Anzahl; bei Downgrade wird `genres_result=None` an `write_tags()` übergeben (bestehender Tag bleibt unangetastet) und `UNRESOLVED` protokolliert — symmetrisch auch in der Dry-Run-Vorhersage. Liefert die frische Bestimmung gleich viele oder mehr Werte, greift der Schutz nicht. Pre-Fix-Diskriminierung bestätigt (3 von 4 neuen Tests schlagen ungefixt fehl, die Gegenprobe war bereits korrekt grün). Vollständige Suite: 1926 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_reprocess_artist_metadata.py::TestGenreDowngradeProtection`

<a id="f-095"></a>
### F-095

**ID:** — (`scripts/reprocess_artist_metadata.py`, `DEFAULT_PRODUCTION_ROOT` veraltet — Post-Run-Safety-Check faktisch wirkungslos)

**Status:** CLOSED (2026-09-02)

**Priorität:** P1

Nutzer-Fund nach erstem echten Testlauf (Artist „Möwe"): `DEFAULT_PRODUCTION_ROOT = Path("/mnt/4tb/library")` war veraltet — die Produktions-Library wurde inzwischen nach `/mnt/musik_bilder/library` verschoben (`config.py::Config.LIBRARY_DIR` bestätigt dies bereits, `/mnt/4tb/` wird nur noch für `BACKUP_DEST_DIR` verwendet). Wichtiger Nebeneffekt, beim Fix entdeckt: da `/mnt/4tb/library` auf dem aktuellen System vermutlich gar nicht mehr existiert, war `production_check_enabled = ... and production_root.exists()` dadurch stillschweigend `False` — der automatische Post-Run-Safety-Check gegen die Produktionsbibliothek lief effektiv nie, ohne dass dies im Log sichtbar aufgefallen wäre (`Production check enabled: False` steht zwar im Log, ist aber leicht zu übersehen). Fix: Pfad korrigiert, `docs/archive/METADATA_REPROCESSING.md` an 3 Stellen mit aktualisiert, neuer Regressionstest verhindert künftiges stilles Veralten. Zusätzlich (Nutzer-Wunsch, gleicher Commit): feste, dauerhafte Log-Datei (`Config.LOG_DIR/script.log`, analog zu `logs/bot.log`) statt einer neuen zeit-gestempelten Datei pro Lauf eingeführt — **auf erneuten Nutzer-Wunsch (2026-09-02) wieder zurückgenommen**, siehe eigene Zeile weiter unten.

**Quelle:** `tests/test_reprocess_artist_metadata.py::TestPathSafety::test_default_production_root_matches_current_production_library`

<a id="f-096"></a>
### F-096

**ID:** — (`scripts/reprocess_artist_metadata.py::process_file()`, Remix-Zusatz landet unnötig im Album-Fallback)

**Status:** CLOSED (2026-09-02)

**Priorität:** P2

Nutzer-Fund, gleicher Testlauf („Möwe", Track „Blauer Tag (Robin Schulz Remix)"): fehlte ein echter Album-Tag, fiel `album_info["album"]` blind auf den kompletten `clean_title` zurück — Album wurde dadurch 1:1 identisch zum Titel inkl. Remix-Zusatz (`album: ['Blauer Tag (Robin Schulz Remix)']`). Nutzer-Entscheidung bei Rückfrage (3 Optionen vorgelegt): Album = Titel ohne den Remix-Zusatz (`'Blauer Tag'`), der Titel-Tag selbst bleibt unverändert. Fix: neue Funktion `strip_remix_suffix_for_album()` — entfernt ausschließlich ein abschließendes `(...Remix...)`-Klammerpaar (case-insensitiv), andere Klammerinhalte (z. B. `(feat. X)`) bleiben unangetastet; bleibt nach dem Strip nichts Sinnvolles übrig, wird der Originaltitel unverändert verwendet (kein leeres Album raten). Greift nur, wenn kein Album-Tag bereits vorhanden ist — bestehende Werte haben weiterhin Vorrang. Pre-Fix-Diskriminierung bestätigt (4 von 5 neuen Tests schlagen ungefixt fehl, die Gegenprobe mit vorhandenem Album-Tag war bereits korrekt grün). Vollständige Suite: 1929 passed (+5 neue), 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_reprocess_artist_metadata.py::TestAlbumFallbackStripsRemixSuffix`

<a id="f-097"></a>
### F-097

**ID:** — (`scripts/reprocess_artist_metadata.py::process_file()`, Produzenten-Credit bleibt im Titel-Tag stehen)

**Status:** CLOSED (2026-09-02)

**Priorität:** P2

Nutzer-Fund, gleicher Testlauf (Artist „makko", Track `'"ADLIBS" prod. Safecall777'`): der Titel-Tag behielt den Produzenten-Credit unverändert. Verifiziert per echtem `utils.youtube_parser.parse_youtube_title()`-Aufruf: selbst die volle Download-Pipeline liesse diesen exakten Titel unverändert — die dortige `_clean_title_suffixes()`-Regel erkennt nur die geklammerte `"(prod...)"`- oder Bindestrich-getrennte `"- prod..."`-Form, nicht die hier vorliegende klammerlose, trennerlose Form (Nutzer-Annahme „wie bei meiner Download Pipeline" war unzutreffend — siehe eigenständiger Fund darunter). Fix ausschließlich im Reprocessing-Skript (kein Eingriff in die geteilte Produktionslogik): neue Funktion `strip_producer_credit()`, angewendet direkt auf `clean_title` nach `TitleCleaner.light_title_cleanup()` — deckt geklammerte und klammerlose Form ab, `\bprod\b` mit zwingendem „."/Whitespace danach verhindert Fehltreffer in Wörtern wie „Producer"/„Production". Pre-Fix-Diskriminierung bestätigt (5 von 6 neuen Tests schlagen ungefixt fehl). Thematische Suite (Regel 8.A: kein Grund für volle Suite bei diesem eng umrissenen Einzel-Fix): 75 passed.

**Quelle:** `tests/test_reprocess_artist_metadata.py::TestProducerCreditStrippedFromTitle`

<a id="f-098"></a>
### F-098

**ID:** — (`utils/youtube_parser.py::_clean_title_suffixes()`, klammerlose/trennerlose „prod. X"-Form wird nicht erkannt)

**Status:** CLOSED (2026-09-03)

**Priorität:** P3

Die bestehenden Regeln deckten nur `\(prod[^)]*\)` (geklammert) und `\s*[-–—]\s*prod[^)]*$` (Bindestrich-getrennt) ab — ein Titel wie `'"ADLIBS" prod. Safecall777'` (kein Bindestrich, keine Klammer vor „prod.") blieb dadurch auch in der echten `parse_youtube_title()`-Pipeline unverändert. Fix analog zum bereits etablierten Muster in `title_cleaner.py::light_title_cleanup()` (dort für den finalen Titel-Tag bereits gelöst, hier für die vorgelagerte Artist-/Titel-Parsing-Stufe): neue Regel `\s*\bprod\.?\s+\S.*$`, `\bprod\b` mit zwingendem „."/Whitespace danach verhindert Fehltreffer in Wörtern wie „Producer"/„Production". Pre-Fix-Diskriminierung bestätigt (3 von 9 neuen Tests schlagen ungefixt fehl, inkl. End-to-End über `parse_youtube_title()`). Ein bestehender Test (`test_youtube_parser_double_space_multi_artist.py`, PR #118) dokumentierte das alte, unvollständige Verhalten im erwarteten `song_title` mit — Assertion auf das jetzt korrekte, bereinigte Ergebnis aktualisiert (Multi-Artist-Comma-Prefix-Kern des Tests unberührt). Änderung an geteilter Produktionslogik (breiter Blast-Radius) — vollständige Suite: 2045 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_youtube_parser.py::TestCleanTitleSuffixesBareProdForm`

<a id="f-099"></a>
### F-099

**ID:** — (`title_cleaner.py::light_title_cleanup()`, Produzenten-Credit bleibt im Titel-Tag)

**Status:** CLOSED (2026-09-02)

**Priorität:** P1

Nutzer-Fund, echter Testdownload (Artist „makko", Track `'"ADLIBS" prod. Safecall777'`): der Titel-Tag behielt den Produzenten-Credit unverändert — live im Bot-Log bestätigt (Title/Album/Dateiname/MusicBrainz-Suchtitel alle betroffen). Root Cause, repoweit verifiziert: `light_title_cleanup()` ist der EINZIGE tatsächlich erreichbare Titel-Cleanup-Pfad der Produktions-Pipeline (`enhanced_metadata_processor.py` Schritt 7 ruft ausschließlich diese Methode auf) und hatte keinerlei „prod."-Regel. Nebenfund dabei: `TitleCleaner.clean_track_title_enhanced()`/`apply_title_cleanup_rules()` — mit deutlich reichhaltigeren Cleanup-Regeln (u. a. feat./ft.-Entfernung, Marketing-Suffixe) — haben repoweit verifiziert **keine Produktionsaufrufer**, laufen im echten Betrieb nie; nur in eigenen, isolierten Unit-Tests direkt aufgerufen (`test_title_cleaner_feat_ft_no_space.py`, `test_title_cleaner_marketing_suffix_bracket.py` u. a.) — bewusst NICHT in dieser Änderung angefasst/reaktiviert (separater, nicht angefragter Fund, eigene Entscheidung nötig ob Wiederverdrahtung oder Entfernung als toter Code). Fix: zwei neue Regeln direkt in `light_title_cleanup()` — geklammerte Form (`"(prod. by X)"`) und klammerlose/trennerlose Form am Titelende (`"Titel prod. X"`, auch von `utils/youtube_parser.py::_clean_title_suffixes()` nicht erkannt, per `parse_youtube_title()`-Direktaufruf verifiziert). `\bprod\b` mit zwingendem „."/Whitespace danach verhindert Fehltreffer in Wörtern wie „Producer"/„Production". Pre-Fix-Diskriminierung bestätigt (5 von 7 neuen Tests schlagen ungefixt fehl). Änderung an geteilter Produktionslogik (breiter Blast-Radius, alle künftigen Downloads) — vollständige Suite gemäß CLAUDE.md Abschnitt 8.A durchgelaufen: 1929 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_title_cleaner_producer_credit_suffix.py`

<a id="f-100"></a>
### F-100

**ID:** — (`title_cleaner.py::light_title_cleanup()`, umschließende Anführungszeichen bleiben im Titel-Tag)

**Status:** CLOSED (2026-09-02)

**Priorität:** P2

Nutzer-Auftrag im Anschluss an die Zeile oben: vollständiger Scan von `/tmp/musicbot_test/metadaten` (13 Dateien, 2 Artists) nach weiteren ungültigen Symbolen, bevor der TitleCleaner erneut geändert wird. Fund: 7 von 13 Tracks des Artists „makko" haben einen Titel, der vollständig von Anführungszeichen umschlossen ist (`'"ADLIBS"'`, `'"Bequem"'`, `'"Grad mal ein Jahr"'`, `'"Dein Lügner"'`, `'"Pueblo"'`, `'"Ausreden"'`, `'"Jänner"'`, `'"Zickzack"'`) — offenbar eine YouTube-seitige Stilisierung dieses Artists, bisher nie entfernt. Zusätzlich gegen `/tmp/musicbot_test/library` (114 Dateien) auf sonstige verdächtige Unicode-Kategorien geprüft — einziger weiterer Treffer (`"Superst✩rs"`, 01099) als bewusste künstlerische Stilisierung identifiziert (auch im Dateinamen identisch vorhanden) und bewusst NICHT angefasst — Bereinigung darf keine fachlich relevante Information zerstören. Fix: entfernt genau EIN Anführungszeichen-Paar, das den GESAMTEN (bereits um Produzenten-Credits bereinigten — Reihenfolge-kritisch, siehe Zeile oben) Titel umschließt; deckt gerade sowie gängige typografische Varianten (deutsch/französisch/englisch) ab. Ein einzelnes Apostroph MITTEN im Titel (`"It Ain't Me"`, `"als ob ich's einfach hätte"`, beide real in der Library bestätigt) sowie normale Interpunktion (`"für immer?"`) bleiben unangetastet, da sie nicht gleichzeitig Anfang UND Ende des Titels bilden. Pre-Fix-Diskriminierung bestätigt (3 von 8 neuen Tests schlagen ungefixt fehl — die übrigen 5 sind Sicherheitsfälle, die auch ungefixt bereits korrekt unverändert bleiben). Vollständige Suite: 1929 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_title_cleaner_wrapping_quotes.py`

<a id="f-101"></a>
### F-101

**ID:** — (`enhanced_metadata_processor.py`, MusicBrainz-Suche nutzt unbereinigten Titel)

**Status:** CLOSED (2026-09-02)

**Priorität:** P2

Nutzer-Fund, gleicher Live-Testdownload: der finale Titel-Tag wurde nach den beiden Zeilen oben korrekt bereinigt (`ADLIBS`), aber MusicBrainz (Genre- UND Album-Suche) suchte weiterhin mit dem unbereinigten Titel (`'"ADLIBS" prod. Safecall777'`) — live im Bot-Log bestätigt, während Lyrics/Cover zur selben Zeit bereits korrekt `ADLIBS` verwendeten. Root Cause: `search_title_for_genre` (an `GenreProcessor` UND `AlbumProcessor.fetch_album_from_musicbrainz()` weitergereicht) wurde über `TitleCleaner.build_search_title()` NEU aus den rohen Quellen (`youtube_parsed.get("song_title")`/`raw_title`) berechnet — ein separater Pfad, der von `light_title_cleanup()` (inkl. dessen Produzenten-Credit-/Anführungszeichen-Fixes) nie profitierte; `clean_title` (der tatsächlich final geschriebene, bereits vollständig bereinigte Titel) wurde nur für Lyrics/Cover verwendet. Fix: `search_title_for_genre` wird jetzt aus dem bereits bereinigten `clean_title` abgeleitet — `build_search_title()` macht darauf weiterhin seine eigene, zusätzliche Versions-/Remaster-Bereinigung für die Suchanfrage, keine doppelte/abweichende Bereinigungslogik. Pre-Fix-Diskriminierung bestätigt (neuer Test schlägt gegen unfixierten Code fehl, real reproduziert mit echten Produktionsklassen). Änderung an zentraler Produktionslogik (breiter Blast-Radius) — vollständige Suite: 1930 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_enhanced_metadata_processor_search_title_uses_cleaned_title.py`

<a id="f-102"></a>
### F-102

**ID:** — (`scripts/reprocess_artist_metadata.py::process_file()`, vorhandenes Album-Tag wird nie bereinigt)

**Status:** CLOSED (2026-09-02)

**Priorität:** P2

Nutzer-Fund, echter Testlauf Artist „makko" über `main` (vor Merge dieses Branches): das bisherige `existing_album or strip_remix_suffix_for_album(clean_title)` nahm ein vorhandenes Album-Tag IMMER unverändert — reale Bestandsdateien haben aber so gut wie immer bereits ein Album-Tag (meist eine 1:1-Kopie des ursprünglich dirty Titels), wodurch der Album-Fallback-Schutz (Zeile oben, `strip_remix_suffix_for_album()`) in der Praxis kaum je griff. `'"Bequem"'`/`'"Zickzack"'`/`'"ADLIBS" prod. Safecall777'` blieben live als Album-Wert unverändert stehen, obwohl der zugehörige Titel zur selben Zeit korrekt bereinigt wurde (dank der bereits gemergten `light_title_cleanup()`-Fixes). Nutzer-Entscheidung bei Rückfrage: ein vorhandenes Album-Tag wird jetzt denselben Bereinigungsregeln unterzogen wie der Titel — `processor.title_cleaner.light_title_cleanup(existing_album, "")` (leerer Artist-Parameter, kein Artist-Präfix-Muster bei Albumnamen), keine zweite, abweichende Bereinigungslogik, dieselbe bereits produktiv laufende Regelmenge (Produzenten-Credit + umschließende Anführungszeichen). Pre-Fix-Diskriminierung bestätigt (3 von 4 neuen Tests schlagen ungefixt fehl, die Gegenprobe mit bereits sauberem Album war bereits korrekt grün). Branch zusätzlich mit `main` synchronisiert (PR #114/#115 nachgezogen), damit `light_title_cleanup()` die dafür nötigen Regeln überhaupt enthält. Vollständige Suite: 1960 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_reprocess_artist_metadata.py::TestExistingAlbumTagIsAlsoCleaned`

<a id="f-103"></a>
### F-103

**ID:** — (`scripts/reprocess_artist_metadata.py`, feste Log-Datei wieder zurückgenommen)

**Status:** CLOSED (2026-09-02)

**Priorität:** —

Nutzer-Wunsch: die zuvor eingeführte feste, dauerhafte Log-Datei (`Config.LOG_DIR/script.log`, analog zu `logs/bot.log`) wurde wieder zurückgenommen — zurück zu einer eigenen, zeit-gestempelten Datei pro Lauf (`/tmp/musicbot_test/metadata_reprocessing_<ARTIST>_<TIMESTAMP>.log`, ursprüngliches Verhalten). Die beiden zugehörigen Tests (`test_log_written_to_fixed_persistent_path_under_log_dir`, `test_second_run_appends_to_same_log_file_instead_of_new_file`) durch einen neuen Test ersetzt, der das wiederhergestellte Timestamp-Verhalten charakterisiert. `docs/archive/METADATA_REPROCESSING.md` entsprechend zurückgesetzt.

**Quelle:** `tests/test_reprocess_artist_metadata.py::TestMainIntegration::test_log_written_to_new_timestamped_file_per_run`

<a id="f-104"></a>
### F-104

**ID:** — (`title_cleaner.py::light_title_cleanup()`, nie geschlossene Klammer bleibt im Titel-Tag)

**Status:** CLOSED (2026-09-02)

**Priorität:** P2

Nutzer-Fund, echter Testlauf Artist „makko": `'MAKKO 7er STOCK (Dir.'` blieb unverändert stehen (vermutlich ein abgeschnittener Regie-/Video-Credit, dessen schließende Klammer im YouTube-Titel fehlt). Dasselbe Muster existierte bereits als letztes Sicherheitsnetz in `TitleCleaner.apply_title_cleanup_rules()` (`r"\s*\([^)]*$"`) — diese Methode hat aber repoweit verifiziert keine Produktionsaufrufer (siehe Zeilen oben zu den Produzenten-Credit-/Anführungszeichen-Funden) und lief für diesen Titel nie; `light_title_cleanup()` hatte bisher keine entsprechende Regel. Fix: dieselbe, bereits etablierte Regel (nie geschlossene `(` bzw. `[` bis Titelende entfernen) als letzte Regel in `light_title_cleanup()` ergänzt — balancierte Klammern mit echtem schließendem Gegenstück (`"(feat. X)"`, `"[Remix]"`) bleiben unangetastet. Pre-Fix-Diskriminierung bestätigt (2 von 6 neuen Tests schlagen ungefixt fehl, die 4 Sicherheitsfälle waren bereits korrekt grün). Änderung an geteilter Produktionslogik (breiter Blast-Radius) — vollständige Suite: 1965 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_title_cleaner_dangling_bracket.py`

<a id="f-105"></a>
### F-105

**ID:** — (`utils/youtube_parser.py::parse_youtube_title()`, Multi-Artist-Praefix nur durch doppeltes Leerzeichen getrennt wird nicht erkannt)

**Status:** CLOSED (2026-09-02)

**Priorität:** P2

Nutzer-Fund, echter Testdownload nach Loeschen von `Toobrokeforfiji` aus der isolierten Test-Library: `'toobrokeforfiji, Sin Davis & makko  40 Stunden Woche prod. overshiaat official video'` wurde zu `'toobrokeforfiji, Sin Davis & makko 40 Stunden Woche'` statt zu `'40 Stunden Woche'` bereinigt. Root Cause: YouTube trennt bei Feature-Collabs die komplette Artist-Liste vom Songtitel manchmal NUR durch ein doppeltes Leerzeichen, kein von `_parse_artist_and_title()` erkanntes Standard-Trennzeichen (`-–—: | `) — der Titel landete komplett im „Kein Artist gefunden"-Fallback. Zwei Loesungsversuche AN SPAETERER STELLE scheiterten zuerst: (1) `light_title_cleanup()` — das Doppel-Leerzeichen-Signal war dort bereits durch `parse_youtube_title()`s eigene Whitespace-Normalisierung (`_clean_bracket_content()`) verloren, live per Redownload-Test verifiziert fehlgeschlagen; (2) „bekannte Feature-Artists als Parameter nutzen" (Nutzer-Entscheidung nach vorgelegten Optionen) — in genau diesem Fall sind die Feature-Artists nirgends in der Pipeline bekannt, weil der Parser selbst am Erkennen scheiterte (das IST das Problem). Fix (nach Ruecksprache, korrigierter Vorschlag): Vorverarbeitungsschritt GANZ am Anfang von `parse_youtube_title()`, auf dem noch unveraenderten Roh-Titel — ersetzt ein doppeltes Leerzeichen durch das bereits unterstuetzte Standard-Trennzeichen `" - "`, wenn der linke Teil als Multi-Artist-Liste erkennbar ist (>= 2 Namen via `_split_multi_artists()`); die bestehende, bereits getestete Parsing-Pipeline laeuft danach unveraendert weiter, keine Logik-Duplizierung. `original_title` bleibt durch separate Variable der echte, unveraenderte Rohtitel. Pre-Fix-Diskriminierung bestätigt (3 von 8 neuen Tests schlagen ungefixt fehl, 5 Sicherheitsfaelle — inkl. zufaelliges Doppel-Leerzeichen ohne Namensliste — waren bereits korrekt gruen). Aenderung an zentraler, breit genutzter Parser-Komponente (breiter Blast-Radius) — vollständige Suite: 1973 passed, 1 skipped, 0 Regressionen. Live-verifiziert per echtem Redownload in der isolierten Testumgebung: Titel-Tag `'40 Stunden Woche'`, Dateiname `2021 - 40 Stunden Woche.m4a`, Artist-Tag korrekt als `['Toobrokeforfiji', 'SIN Davis', 'makko']` (alle drei Feature-Artists werden dank des Fixes jetzt zusätzlich korrekt erkannt statt nur als Titel-Text zu verbleiben).

**Quelle:** `tests/test_youtube_parser_double_space_multi_artist.py`

<a id="f-106"></a>
### F-106

**ID:** ARCH-022 (`genre_processor.py::determine_genre_with_fallbacks()`, CONFIRMED-Genre-Eintrag wird nie mit frischen Last.fm-Daten abgeglichen)

**Status:** CLOSED (won't-fix, nur manuell, 2026-09-03)

**Priorität:** P2

Nutzer-Fund, Live-Recherche Artist „Toobrokeforfiji": Last.fm liefert heute 8 Tags, aus denen der aktuelle `prioritize_genres()`-Code bereits `secondary=[Hip Hop]` ableiten würde — der gespeicherte Bestandseintrag hatte `secondary: []` und wurde nie aktualisiert. Root Cause, im Code verifiziert: sobald ein Genre-Eintrag `LEARNED` wird (>= 2 Beobachtungen), landet er in `GenreMapper.artist_map` und wird von Schritt 1/2 der Fallback-Kette als „bekanntes Genre" behandelt — Schritt 3 (MusicBrainz) läuft weiterhin für IDs, Schritt 4 (Last.fm) wird aber nie mehr erreicht (`genre_processor.py:164`, frühes `return known_result`), `learn_genre()` wird dadurch auch nie erneut aufgerufen. Nutzer-Entscheidung nach vorgelegten Trade-off-Optionen (zeitbasiert/beobachtungsbasiert/nur-manuell): bewusst KEIN automatisches Revalidieren im kritischen Download-Pfad — kleinste, risikoärmste Änderung, kein neues Zeit-/Zähler-Verhalten. Wer einen Artist neu bewerten lassen möchte, nutzt gezielt `scripts/reprocess_artist_metadata.py`. Charakterisiert (nicht gefixt) in `tests/test_genre_processor_revalidation_gap.py`, inkl. einer während der Testentwicklung selbst korrigierten, zu pauschalen Erst-Annahme (MusicBrainz wird weiterhin für IDs aufgerufen, nur Last.fm wird übersprungen). Im selben ARCH-022-Zug zusätzlich behoben: Namespace-Trennung von `auto_learned_artists.yaml` (vermischte zwei komplett getrennte Systeme in einer Datei) in zwei eigene Dateien, nicht-atomarer Schreibpfad in `ArtistNormalizer._save_auto_learned_entry()` gefixt, YAML→JSON-Migration der drei rein maschinell geschriebenen Auto-Learn-Dateien, Reset der als Migrations-Artefakt erkannten Bestandsdaten (32 Genre-Einträge mit je exakt 4 identischen Beobachtungen, 1 fehlerhafter Artist-Alias). Vollständige Doku in `docs/GENRE_SYSTEM.md`. Vollständige Suite über beide Teil-PRs: 1982 passed, 1 skipped, 0 Regressionen.

**Quelle:** `docs/GENRE_SYSTEM.md`, `tests/test_genre_processor_revalidation_gap.py`

<a id="f-107"></a>
### F-107

**ID:** — (`auto_learn.py`, Genre-Mehrheitsvotum stabilisiert sich nie zu einem artist-weiten Mapping)

**Status:** CLOSED (2026-09-03)

**Priorität:** P2

Nutzer-Fund direkt im Anschluss an die Zeile oben, Artist „Toobrokeforfiji": reines Mehrheitsvotum über die letzten 10 Beobachtungen berechnet `primary` bei *jeder* neuen Beobachtung neu — bei vielen Tracks/wechselnden Last.fm-Tags stellt sich nie ein stabiles, artist-weites Genre-Mapping ein. Nutzer-Auftrag: neue Lock-in-Regel — sobald ein Genre 3x als `primary` beobachtet wurde, wird es dauerhaft gelockt; ein Herausforderer übernimmt den Lock erst bei der 3-fachen (live, nicht eingefrorenen) Beobachtungszahl des gelockten Werts. Abgelehnte Herausforderer erscheinen (Nutzerentscheidung) explizit in `secondary`. Fix: neue reine Funktionen `_compute_genre_lock_decision()`/`_derive_genre_primary_secondary()`, additive Felder `locked_primary`/`genre_counts` (ungekappt, im Unterschied zum weiterhin auf 10 gekappten `observation_log`) — `utils/genre_map.py` liest unverändert nur `primary`/`secondary`, kompatibel. Siehe `docs/GENRE_SYSTEM.md` Abschnitt 4.a. Vollständige Suite: 1996 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_auto_learn_genre_lock_in.py`

<a id="f-108"></a>
### F-108

**ID:** — (`auto_learn.py::learn_genre()`, Artist-Namens-Override blockiert Genre-Lernen vollständig)

**Status:** CLOSED (2026-09-03)

**Priorität:** P1

Bei derselben Untersuchung entdeckt: `learn_genre()` schrieb NIE einen Genre-Eintrag für einen in `mapping/artist_overrides.json` gelisteten Artist (Artist-**Namens**-Normalisierung, raw_name → canonical_name — kein Genre-Bezug). Verifiziert betraf das 78 von 174 Override-Artists ohne manuelles Genre in `artist_genre.yaml` (u. a. Toobrokeforfiji) — diese konnten dadurch nie ein Auto-Learn-Genre erhalten, unabhängig von der Lock-in-Regel (Zeile oben). Pre-Fix-Diskriminierung bestätigt (2 neue Tests schlagen ungefixt fehl, per `git stash` re-verifiziert nach einer Testüberarbeitung). Fix: Override-Block in `learn_genre()` vollständig entfernt — Genre-Learning und Artist-Namens-Normalisierung sind jetzt unabhängige Mechanismen. Der separate Feature-Artist-Override-Check (`_is_artist_known()`/`_compute_featured_artist_decision()`/`observe_featured_artists()`) blieb unverändert (als direkte Regression re-verifiziert: `test_featured_artist_already_in_overrides_is_skipped`). Vollständige Suite: 2001 passed, 1 skipped, 0 Regressionen.

**Quelle:** `tests/test_auto_learn_genre_learning_independent_of_name_override.py`

<a id="f-109"></a>
### F-109

**ID:** — (`mapping/artist_overrides.json`, 174 verwaiste Einträge aus früherer, größerer Library)

**Status:** CLOSED (2026-09-03)

**Priorität:** P2

Im selben Zug identifiziert: die Produktions-Library (`config.LIBRARY_DIR`) wurde kürzlich neu aufgebaut und hat nur noch 12 Artist-Ordner — `artist_overrides.json` enthielt weiterhin 174 eindeutige Werte aus einem früheren, deutlich größeren Bestand (inkl. eines offensichtlichen Datenmüll-Eintrags `"__pycache__"`). Nutzer-Entscheidung: nicht strikt auf die 12 Library-Artists reduziert (Risiko, bereits live bestätigte Normalisierungs-Fixes für nicht mehr in der Library vorhandene Artists zu verlieren), sondern Whitelist = 12 Library-Artists ∪ Werte, die von den bestehenden Daten-Integritätstests `test_artist_overrides_t_low_case_preserve.py`/`test_artist_overrides_miksu_macloud_duo.py` direkt gegen diese Datei geprüft werden. Bereinigt von 174 auf 19 eindeutige Keys. Neuer Integritätstest schützt gegen erneutes Anwachsen. Blast-Radius (`filenamefixer.py`, `download_utils.py`, `playlist_processor.py`, `duplicate/detector.py` — alle nur Leser über `ArtistNormalizer`) verifiziert, keine Regressionen.

**Quelle:** `tests/test_artist_overrides_orphan_cleanup.py`

<a id="f-110"></a>
### F-110

**ID:** — (`scripts/reprocess_artist_metadata.py`, Härtung vor geplanter Telegram-Menü-Integration: Singleton-Bleeding + `sys.exit()` + ungeschützter Post-Run-Check)

**Status:** CLOSED (2026-09-03)

**Priorität:** P0

Nutzer-Auftrag „Punkt 3, final prüfen, bevor an Telegram-Menü angebunden wird": Read-only-Audit fand 2 neue P0- und 1 P1-Kandidat, alle selbst am Code verifiziert (nicht nur vom Auditor übernommen), spezifisch relevant erst bei einem künftigen in-process-Aufruf aus dem laufenden Bot (nicht beim heutigen CLI-Subprozess-Betrieb). **P0.1:** `EnhancedMetadataProcessor`/`ArtistNormalizer`/`GenreMapper` sind `SingletonMixin` (`utils/singleton.py`, „First Mover gewinnt") — ein in-process-Aufruf aus einem bereits laufenden Bot würde trotz importiertem `config_test.Config` unbemerkt die mit echter `config.Config` konstruierte Produktivinstanz zurückbekommen und über `auto_learn_manager` direkt in echte `mapping/auto_learned_*.json` schreiben; `processor.aclose()`/`cleanup()` am Skriptende würden zusätzlich Ressourcen (Genius-Session, Metadata-Cache) der laufenden Produktivinstanz abreissen. Exakt dieses Singleton-Bleeding-Muster hat in diesem Repo bereits real `mapping/case_preserve.yaml` und `mapping/artist_overrides.json` verunreinigt (siehe `tests/conftest.py::reset_singletons()`-Docstring), bisher nur über einen anderen Auslöser (Tests). **P0.2:** `sys.exit(1)` bei ungültigem `--input` wirft `SystemExit` (erbt von `BaseException`, nicht von einem `except Exception` eines künftigen Telegram-Handlers gefangen) — könnte bei in-process-Aufruf den gesamten Bot-Prozess für alle Nutzer beenden. **P1:** Post-Run-Safety-Check (Struktur-/Production-Snapshot NACH dem Lauf) lag komplett ohne Fehlerbehandlung hinter dem Datei-Loop — ein Crash dort nach bereits erfolgreichem, sicherem Lauf hätte wie ein harter Absturz ausgesehen, Log wäre unvollständig offen geblieben. Architektur-Entscheidung (Nutzer, statt den Singleton-Mechanismus der geteilten Metadata-Pipeline-Klassen selbst anzufassen — CLAUDE.md „kein Refactor als erste Reaktion"): die künftige Telegram-Integration ruft dieses Skript weiterhin ausschließlich als eigenständigen Subprozess auf (`docs/archive/METADATA_REPROCESSING.md` Abschnitt 2a), wodurch P0.1/P0.2 durch Bauweise irrelevant werden. Zusätzlich, unabhängig vom Aufruf-Modell, als aktives Sicherheitsnetz gehärtet: neue `assert_processor_singletons_are_fresh()` bricht mit `SingletonSafetyError` ab, sobald eine der drei Klassen in diesem Prozess bereits initialisiert wurde, BEVOR irgendeine Datei angefasst wird; `sys.exit(1)` nur noch im CLI-Entry-Point, `main()` wirft regulär `PathSafetyError`; Post-Run-Block in eigenes `try/except` gefasst (Log wird in jedem Fall sauber abgeschlossen, Exception wird nicht verschluckt). 3 unsichere Nebenfunde (AutoLearn-Zähler-Dedup bei wiederholten Live-Läufen, TOCTOU zwischen Symlink-Check und Zugriff, Log-Handle-Leak bei Crash außerhalb `process_file()`) bewusst nicht behoben — P2/P3, keine konkrete Ausnutzbarkeit belegt. Pre-Fix-Diskriminierung bestätigt (8 von 8 neuen Tests schlagen ungefixt fehl). Vollständige Suite: 2178 passed, 1 skipped, 0 Regressionen.

**Quelle:** `docs/archive/METADATA_REPROCESSING.md` Abschnitt 2a/12, `tests/test_reprocess_artist_metadata.py::TestSingletonSafetyGuard`/`TestMainNoLongerCallsSysExit`/`TestPostRunSafetyCheckExceptionIsolation`

<a id="f-111"></a>
### F-111

**ID:** — (Metadata-Reprocessing, Telegram-Menü-Integration)

**Status:** CLOSED (2026-09-03)

**Priorität:** war P3

Direkter Folgeschritt zur Härtung in der Zeile oben: `scripts/reprocess_artist_metadata.py` jetzt über einen neuen „🔧 Reprocessing"-Menüpunkt im Admin-Menü nutzbar, nicht mehr nur per CLI. Nutzer-Entscheidungen (vorab geklärt): nur Owner (nicht Owner+Admin, greift auf Metadata-/Auto-Learn-Dateien zu), Artist-Auswahl über Buttons aus den vorhandenen Verzeichnissen unter `/tmp/musicbot_test/metadaten/` (kein Freitext), zwingend erst Dry-Run mit anschließendem „🔴 Jetzt LIVE ausführen"-Button statt direktem Live-Einstieg. Neu: `services/metadata/reprocessing_runner.py` (reine Subprozess-Orchestrierung, `asyncio.create_subprocess_exec`, kein Telegram-Import — Schichtgrenze `services/`) und `handlers/menu/reprocessing_menu_handler.py::ReprocessingMenuHandler` (Artist-Liste, Dry-Run/Live-Flow, HTML-escapte Ergebnis-Formatierung). Läuft als Hintergrund-Task (`asyncio.create_task()`, identisches Muster zu `_process_url()`/Bug A) — verhindert, dass ein mehrminütiger Lauf jedes weitere Telegram-Update blockiert. `^reprocess:`-Pattern in `get_telegram_handlers()` sofort mitregistriert (Bug-B-Regressionstest inklusive, nicht erst nach einem Live-Fund nachgezogen wie bei `dl:`/`maint:`). Volle Suite: 2216 passed, 1 skipped, 0 Regressionen.

**Quelle:** `docs/telegram/MENU_SYSTEM.md` Abschnitt 5, `tests/test_reprocessing_runner.py`, `tests/test_reprocessing_menu_handler.py`, `tests/test_rich_menu_reprocessing.py`

<a id="f-112"></a>
### F-112

**ID:** — (`scripts/reprocess_artist_metadata.py`, Titel-Remix-Zusatz jetzt konsistent zur Download-Pipeline entfernt)

**Status:** CLOSED (2026-09-03)

**Priorität:** P2

Nutzer-Fund über die neue Telegram-Reprocessing-Integration (Zeile oben), Artist „Möwe", Track „Blauer Tag (Robin Schulz Remix)": Titel-Tag blieb unverändert mit Remix-Zusatz stehen. Verifiziert per Code-Lesung: die echte Download-Pipeline (`utils/youtube_parser.py::parse_youtube_title()` Schritt 7, `_clean_bracket_content(song_title, preserve_remix=False)`) entfernt einen Remix-Zusatz aus dem finalen Titel — die frühere Entscheidung vom 2026-09-02 (siehe Zeile „Remix-Zusatz landet unnötig im Album-Fallback" weiter oben: nur Album bereinigen, Titel unverändert lassen) war damit inkonsistent zur echten Pipeline. Nutzer-Entscheidung (explizit bestätigt): bewusste Umkehr — Titel folgt jetzt derselben Regel. `strip_remix_suffix_for_album()` umbenannt zu `strip_remix_suffix()` (identische Regex, jetzt generisch), im TitleCleaner-Schritt direkt auf `clean_title` angewendet statt nur im separaten Album-Fallback. Da `clean_title` auch für den Dateinamen (`expected_stem`) verwendet wird, betrifft die Bereinigung bewusst (Nutzer-Entscheidung: „konsequent wie die Download-Pipeline") automatisch auch bestehende Dateinamen mit Remix-Zusatz — Rename-Logik wandelt z. B. `2013 - Blauer Tag (Robin Schulz Remix).m4a` in `2013 - Blauer Tag.m4a` um. Album-Fallback vereinfacht (erbt den bereits remix-freien `clean_title`, kein zweiter Strip-Aufruf mehr nötig). Pre-Fix-Diskriminierung bestätigt (5 von 5 aktualisierten Tests schlagen gegen den alten Code fehl).

**Quelle:** `docs/archive/METADATA_REPROCESSING.md` Abschnitt 5, `tests/test_reprocess_artist_metadata.py::TestAlbumFallbackStripsRemixSuffix`

<a id="f-113"></a>
### F-113

**ID:** — (`scripts/reprocess_artist_metadata.py`, Album einer Single blieb trotz bereinigtem Titel mit Remix-Zusatz stehen)

**Status:** CLOSED (2026-09-03)

**Priorität:** P2

Nutzer-Fund direkt im Anschluss an die Zeile oben (Nutzer-Report: „title: ['Blauer Tag'] / album: ['Blauer Tag (Robin Schulz Remix)'] — bei einer Single muss Album immer gleich Titel sein"): ein vorhandenes Album-Tag durchläuft nur `light_title_cleanup()`, das laut eigenem Docstring bewusst konservativ ist und keine Remix-Zusätze entfernt (anders als `strip_remix_suffix()`, das jetzt auf den Titel angewendet wird, Zeile oben) — Titel und Album liefen dadurch auseinander, sobald bereits ein Album-Tag mit Remix-Zusatz vorhanden war. Nutzer-Regel (explizit): bei einer Single (Track im Singles-Ordner, `is_singles`) ist das Album per Definition IMMER identisch zum Titel — ein davon abweichender, vorhandener Album-Name wird dort NICHT mehr übernommen, sondern immer durch `clean_title` ersetzt. Für Album-Tracks (eigener Ordner mit Tracknummer) bleibt ein vorhandener, eigenständiger Album-Name weiterhin maßgeblich — dort ist ein vom Titel abweichender Name die Regel, nicht die Ausnahme (unverändert seit der 2026-09-02-Entscheidung, gegengeprüft). Pre-Fix-Diskriminierung bestätigt (1 von 2 neuen/überarbeiteten Tests schlägt gegen den alten Code fehl, die Gegenprobe für Album-Tracks war bereits korrekt grün).

**Quelle:** `docs/archive/METADATA_REPROCESSING.md` Abschnitt 5, `tests/test_reprocess_artist_metadata.py::TestAlbumFallbackStripsRemixSuffix::test_single_existing_album_tag_is_overridden_to_match_title`/`test_album_track_existing_album_tag_is_still_preserved`

<a id="f-114"></a>
### F-114

**ID:** — (Smart Library Repair, Phase 2 — alle 6 Executoren + Duplicate implementiert)

**Status:** CLOSED (2026-09-04)

**Priorität:** war P2

Phase 2 „Smart Library Repair" auf demselben Branch/PR. **Repair Planner (erledigt):** `services/library_repair/`, `scripts/library_repair.py` — `plan_repairs(health_report) -> RepairPlan`, Registry mit genau einem Mapping pro Health-Issue-Code auf Level + bestehende ausführende Komponente. Read-only. **Level-1-Executor (erledigt):** `apply_level1()` — nur die vier verlustfreien Tag-Fixes (Genre-Delimiter, Multi-Artist-Split/Dedup, Album-Artist). Pro Datei: `safety_check` (Symlink/Root/Typ/leer), Reparaturwert via reine `tag_repairs`-Funktionen, Backup außerhalb der Library, Schreiben auf temp-Sibling + Verifikation (Ziel-Atome + **Audio-Essenz-MD5 byte-identisch**) + atomarer replace, Rollback bei Fehler, Append-Only-Journal, Verification-Scan (Ziel-Codes ↓, keine neuen/gestiegenen Issues → sonst Exit 1). **Erster Produktionslauf 2026-09-04:** 12/12 SUCCESS, Ton unverändert, Health 97.9→97.9, GENRE_DELIMITER_INCONSISTENT 3→0, MULTI_ARTIST_INCONSISTENT 9→0. **L1-Rename (erledigt):** `apply_level1_rename()` für `FILENAME_TITLE_MISMATCH`/`FILENAME_SUSPICIOUS` — ersetzt nur den Titel-Teil, behält den `NN - `/`YYYY - `-Präfix (kein Konvention-Raten), nur bei additivem Zusatz (`prod./feat./(…)`), im selben Verzeichnis, `O_EXCL`-Claim, Byte-Inhalt verifiziert. DRY-RUN gegen Produktion: 7 sichere Renames (Producer-Credits aus Dateinamen), 7 korrekt als SKIPPED (Tag-Tippfehler / nicht-triviale Abweichung). 2026-09-04 gegen Produktion ausgeführt: 7/7 SUCCESS (Producer-Credits aus Dateinamen), `FILENAME_TITLE_MISMATCH 14→7`, keine neuen Issues. **Cover-Executor (erledigt):** `apply_cover_repairs()` für `ARTWORK_MISSING/INVALID/LOW_RESOLUTION/NON_SQUARE` — `CoverProcessor.get_cover_art()` + reine `cover_repairs.decide_cover_action()` (only-if-better: ≥400px, quadratisch, +200px bei LOW_RES, kein Auflösungsverlust bei NON_SQUARE), sonst SKIP (vorhandenes Cover nie durch gleich gutes ersetzt). Backup + covr-Atom auf temp + Cover-SHA-/Audio-Verifikation. `--level COVER`/`--issue ARTWORK_*` (nie im Default-`--apply`). Album-Cache (eine Suche pro Album-Ordner → verhindert selbstverursachte ALBUM_COVER_INCONSISTENT). 2026-09-04 ausgeführt: makko-Album 6× 300→3000px; `ALBUM_COVER_INCONSISTENT`-Executor (offline: alle Album-Tracks auf das beste vorhandene Album-Cover, nie Downscale) → **198 SUCCESS**, `ALBUM_COVER_INCONSISTENT 19→0`, `ARTWORK_MISSING 5→1`, `LOW_RESOLUTION 13→3`, `NON_SQUARE 11→2`, **Health 97.9→98.0**. Übrige ARTWORK-Fälle (Singles/Bootlegs ohne besseres Cover) SKIPPED. **L3 MusicBrainz-IDs (erledigt):** `apply_external_metadata()` — `MusicBrainzClient.fetch_metadata()` (Eindeutigkeit prüft der Client) + reine `external_metadata.plan_id_writes()` (`title_is_trustworthy()` blockt unsaubere Titel, MB-Titel muss zum Datei-Titel passen, UUID-/ISRC-Formatcheck, nur FEHLENDE Felder). `--level EXTERNAL_METADATA`/`--issue META_MB_*`. DRY-RUN 01099: 6 Nachträge (Recording/Release-ID), 10 kein sicherer Match; Produktionslauf 2026-09-04: 0 sichere Treffer (Deutschrap/2Pac-Bootlegs kaum in MusicBrainz — erwartetes Verhalten des Eindeutigkeits-Guards, kein Bug). **Merge-Status:** PR #145 (2026-09-04) hat per Squash nur Planner + L1-Tag-Fixes gemergt; L1-Rename, Cover, ALBUM_COVER_INCONSISTENT und L3 (Commits `81277b0`..`742640f`) wurden per PR #146 auf `main` nachgezogen — Rebase konfliktfrei, volle Suite 2421 passed / 1 skipped / 0 Regressionen. **ALBUM_COVER_INCONSISTENT abgeschlossen:** nach PR #146 im Produktions-Report 0 verbleibende Fälle (Executor + Album-Cache verhindern Neuentstehung). **`META_TITLE_NOT_CLEAN` (PR #147):** neuer read-only Health-Check über `utils/title_cleanup.py::light_title_cleanup` (aus `TitleCleaner` ausgelagert, damit der Scanner `services/metadata/` nicht in den Import-Graph zieht) — erkennt Titel-Tags mit Parsing-/Formatierungsresten (Anführungszeichen, `prod.`-Credit, Marketing-Suffix), Severity WARNING, Planner-Mapping → METADATA_REPROCESSING. Realer Bestand: 19 Fälle (alle echt), Score 98.0→97.8. **L2-Executor (PR #148, erledigt):** Option 2a — der ~925-Zeilen-Kern (`process_file()` + `snapshot()` + alle Helfer) aus `scripts/reprocess_artist_metadata.py` liegt jetzt in `services/metadata/track_reprocessor.py` (verhaltensgleich, die importlib-Tests `test_reprocess_artist_metadata*` sind die Charakterisierung; Script behält `ALLOWED_ROOT=/tmp/musicbot_test` + Path-Safety + ReprocessLogger, re-importiert den Kern; Telegram-Menü unberührt). Neuer `apply_level2(reprocess)` in `executor.py`: ein `process_file`-Lauf pro Datei über die echte `config.Config`-Pipeline, Per-Datei-Backup ausserhalb der Library VOR dem in-place-Write, verbindliche Audio-Essenz-Prüfung danach, Rollback (inkl. Rename-Rücknahme) bei Abweichung/Pipeline-Fehler/gemeldeter Audio-Änderung, `unresolved`-Durchreichung, Auto-Learn-Mapping-Update als bewusster Nebeneffekt (CLI-Hinweis im EXECUTE-Modus). `--level METADATA_REPROCESSING` / `--issue META_TITLE_NOT_CLEAN` etc., nie im Default-`--apply`. **Produktionslauf 2026-09-04 (`--artist makko --issue META_TITLE_NOT_CLEAN`):** 19/19 SUCCESS, Audio byte-identisch; Titel `"X"`/`"X" prod. Y` → `X`, 2 Renames, 1 Rename korrekt blockiert (`/` im Titel → unresolved), 7 Dateien MB-IDs ergänzt, 1× Lyrics; `META_TITLE_NOT_CLEAN 19→0`, `LYRICS_MISSING 12→11`, Health 97.8→98.0. **Betriebs-Lehre:** `process_file` tauscht Cover, sobald die Pipeline ein abweichendes liefert (nicht „only-if-better") → bei Teil-Album-L2-Läufen entsteht `ALBUM_COVER_INCONSISTENT`; Verification-Scan fängt es (Exit 1), Nacharbeit = `--issue ALBUM_COVER_INCONSISTENT --apply` (hier 4/4 SUCCESS, `2→0`). **Loudness (PR #151, erledigt):** (1) neuer read-only Health-Check `LOUDNESS_OFF_TARGET` (Severity INFO) — nur bei `library_health_check.py --measure-loudness` (FFmpeg-loudnorm-Analyse `-f null -`, kein Re-Encode; `tag_reader.measure_loudness`); Melde-Schwelle > 2 dB von −16 LUFS, **berücksichtigt einen vorhandenen `replaygain_track_gain`** (`effective = gemessen + gain`) → setzt einen RG-fähigen Player voraus (Navidrome). (2) **Nutzer-Entscheidung 2026-09-04: kein Re-Encode** — die Download-Pipeline (`enhanced_metadata_processor.py` Schritt 15b) normalisiert frische Downloads bereits per loudnorm und läuft konstant. Neuer `apply_replaygain(measure_fn)` in `executor.py` schreibt stattdessen **verlustfrei** einen `replaygain_track_gain`-/`_peak`-Freeform-Tag — bzw. **entfernt** einen bereits vorhandenen, jetzt irreführenden RG-Tag (`compute_replaygain` → SET/CLEAR/None, berücksichtigt den bestehenden Gain). Ziel −16 LUFS — bewusst nicht die RG-2.0-Norm −18, damit getaggte Altbestände in Navidrome so laut klingen wie die ungetaggten Neu-Downloads). Sicherheitsmodell wie L1: `safety_check`, Backup ausserhalb Library, temp-Sibling + Verifikation (Atome gesetzt **und Audio-Essenz-MD5 byte-identisch**), atomarer replace, Rollback, Verification-Scan mit `--measure-loudness`. `--level LOUDNESS`/`--issue LOUDNESS_OFF_TARGET`, nie im Default-`--apply`. Der vollständige Re-Encode-Executor wurde bewusst nicht gebaut; `scripts/normalize_test_library_loudness.py` bleibt test-only. Planner: `LOUDNESS_TAG_MISSING` → NOT_REPAIRABLE, `LOUDNESS_TAG_INVALID/_PARTIAL` → MANUAL_REVIEW. **Realer Bestand 2026-09-04 (`--measure-loudness`):** 133/388 off-target — 99 SET (zu laut, Median +5,2 dB, bis +7,9; teils clippend: makko 89 / Levin Liam 8 / 2Pac 2) + 34 CLEAR (Badchieff 33 + 2Pac 1: Datei schon bei −16, aber stale RG-Tag aus früherer Quelle). **Produktionslauf 2026-09-04 durchgeführt: 133/133 SUCCESS, 0 failed, `LOUDNESS_OFF_TARGET 133→0`, Health 98.0, Verification-Scan grün (keine neuen/gestiegenen Issues) — Loudness damit abgeschlossen.** Produktionslauf = eigener Freigabe-Schritt. **Duplicate (erledigt):** `library_repair.py --allow-delete --artist <X>` dockt als Subprozess an das bereits gehärtete `scripts/resolve_duplicates.py` an — **kein neuer Lösch-Code** (Klassifikation/Resolution-Matrix/Zwei-Stufen-Execute-Sicherheit dort unverändert, `docs/audits/DUPLICATE_RESOLUTION_ARCHITECTURE_2026-09-01.md`). Läuft unabhängig vom Health-Report (`resolve_duplicates.py` hat seine eigene Duplicate-Erkennung). Erfordert `--artist` (nie der gesamte Root, spiegelt dessen eigene `--confirm-production-execute`-Zusatzsperre). **Neu: Backup-vor-Delete** — `services/duplicate/execution.py::execute_group(backup_fn=…)`, optionaler DI-Parameter (wie die bestehenden `validate_file_within_root`/`build_candidate_from_path`); ohne `backup_fn` exakt unverändertes Verhalten (Charakterisierung: alle bestehenden Tests weiterhin grün, die frühere Architekturentscheidung „kein Rollback-Versprechen" bleibt für Aufrufer ohne `backup_fn` in Kraft). Mit `backup_fn`: Kopie VOR jedem `unlink()`, schlägt sie fehl → kein Delete. `resolve_duplicates.py` bekommt `--backup-dir` (Default `<root>/../.library_repair_backups`) + `backup_path` im Audit-Log. **Read-only Dry-Run gegen Produktion 2026-09-04** (`--path /mnt/musik_bilder/library`, ohne Code-Änderung bereits vorher production-fähig): 388 Dateien, 2 Duplicate-Gruppen, 0 auto-resolvable, beide korrekt `MANUAL_REVIEW` (2Pac „Changes" Album- vs. Single-Edit Δ11,3s; makko „Nachts wach" zwei Tracks im selben Remix-EP-Ordner, `album_context_risk: HIGH`) — kein `--execute`-Produktionslauf angezeigt, da keine sicher auflösbaren Duplikate vorhanden. Tests +9. Volle Suite: 2499 passed, 1 skipped, 0 Regressionen. **Phase 2 damit vollständig abgeschlossen.**

**Quelle:** `docs/library/LIBRARY_REPAIR.md`; Prompt `docs/prompts/Claude-Code-Production-Prompt v2.md`

<a id="f-115"></a>
### F-115

**ID:** — (`enhanced_metadata_processor.py` Schritt 15b — LUFS-Ziel der Download-Pipeline verifizieren)

**Status:** CLOSED (2026-09-09, PR #188)

**Priorität:** war P3

Bei der Download-Pipeline-Performance-Analyse (Log Akon „Smack That") bestätigt: Schritt 15b lief bis dahin als **voller AAC→AAC-Re-Encode** (`AudioEnhancer.normalize_loudness()`, 2 FFmpeg-Passes mit `-c:a aac -b:a 192k`, ~22 s = ~49 % der Pipeline, gemessen) — funktional auf −16 LUFS zielend, aber mit Generationsverlust und ohne RG-Tag. Ersetzt durch `services/metadata/loudness_replaygain.py::apply_replaygain_tags()`: EBU-R128-Scan (rsgain ~1,5 s, Fallback FFmpeg-Analyse) + verlustfreier `replaygain_track_gain`/`_peak`-Tag (lowercase, Format deckungsgleich zu `library_repair/replaygain_repairs.py`), Audio byte-identisch. Deckt sich mit der Nutzer-Entscheidung 2026-09-04 für den Repair-Pfad (`docs/library/LIBRARY_REPAIR.md` §6b). `normalize_loudness()` bleibt für `scripts/normalize_test_library_loudness.py` (test-only).

**Quelle:** `tests/test_loudness_replaygain.py`; PR #188

<a id="f-116"></a>
### F-116

**ID:** — (Library Health Scanner, Phase 1)

**Status:** CLOSED (2026-09-04, PR #145)

**Priorität:** war P2

Neue Phase „Music Library Health Scanner" (`scripts/library_health_check.py` / `services/library_health/`), read-only, inkrementell in 3 Teilen auf einem Branch. **Discovery + Per-Datei-Analyse** (Metadata/Genre/Artwork/Lyrics/Audio/Loudness-**Tag**/Multi-Artist/Struktur/Dateiname; strikte `AnalysisState`s; Observation≠Defect: Loudness-Tag/MB-IDs/Lyrics = INFO). **Group-Analyse:** Album-Konsistenz (Track-Lücken, Dublette-Tracknr pro Disc, abweichende Album-Name/-Artist/Jahr/Genre/Release-ID/Cover), Artist-Konsistenz (Verzeichnis↔dominanter Tag, Schreibvarianten), Duplicate-Gruppen (EXACT via SHA256 mit Größen-Vorfilter, RECORDING via MB-Recording-ID/ISRC, SUSPECTED via `services/duplicate/classification.py` — DUP-03: Remix/Live getrennt, nur Observation; `resolution.py`/`execution.py` nicht importiert). **Deterministischer Health-Score** (`file_/album_/artist_/library_health_score` 0–100; feste Severity-Gewichte CRITICAL −40 / ERROR −15 / WARNING −4 / INFO 0; Library-Abzug für Duplicate-Gruppen bei −15 gedeckelt; Status-Bänder; `health.weights` im Report). Read-only technisch bewiesen: SHA256/mtime/size/Pfade vorher==nachher (`run_scan` + CLI-Subprozess, inkl. defekter Datei), Import-Graph frei von TagWriter/FilenameFixer/AudioEnhancer/EnhancedMetadataProcessor/duplicate.execution, kein `ArtistNormalizer` (schreibt beim Library-Scan). 99 neue Tests (`tests/test_library_health_*.py`), volle Suite 2326 passed / 1 skipped / 0 Regressionen. **Phase-1-Finalaudit gegen die Produktions-Library** (388 Dateien): (a) `MULTI_ARTIST_DUPLICATE` verglich `©ART` gegen das `ARTISTS`-Freeform-Atom, deren Ueberlappung `tag_writer.py` bewusst erzeugt — 54 FP bei Solo-Artists, jetzt nur noch feld-intern. (b) Kalibrierung am realen Bestand: `ARTWORK_NON_SQUARE` mit 5%-Toleranz (1416x1407 ist praktisch quadratisch), `ARTWORK_LOW_RESOLUTION` Schwelle 500->400 + INFO, `AUDIO_VERY_SHORT` 30->20s + INFO + Skit/Intro-Titelunterdrueckung, `GENRE_INVALID` -> INFO (Tag-Hygiene, kein Defekt; „Alternative Hip Hop"/„Indie-Pop" sind KORREKT als nicht-konventionskonform erkannt — nur die Severity war unverhaeltnismaessig), `ALBUM_COVER_INCONSISTENT` nur noch bei Cover-Abmessungs-Unterschieden (25->19), Compilation-Erkennung (`_is_compilation_like`) stuft `ALBUM_TRACK_GAP` herab und unterdrueckt `ALBUM_RELEASE_ID_INCONSISTENT`. Score danach 97.9/EXCELLENT (vorher 96.8) — die verbleibenden 1 ERROR (Levin Liam doppelte Tracknr 1) + 13 WARNING sind echt. Regenerierter Report: `cache/data/library_health_report.{json,txt}`. Nächste Phasen (Navidrome-Abgleich, Smart-Repair-Planner) bewusst NICHT Teil davon.

**Quelle:** `docs/library/LIBRARY_HEALTH.md`; PR #145; Prompt `docs/prompts/Claude-Code-Production-Prompt v2.md`

<a id="f-117"></a>
### F-117

**ID:** — (Phase 3 „Music Quality & Library Intelligence" — Musicbot.md-Ideen gegen IST-Zustand geprüft, Kandidaten umgesetzt)

**Status:** CLOSED (2026-09-07, PR #157–#161)

**Priorität:** war P1/P2

Research + Research-Review gegen `Musicbot.md` (15 Ideen klassifiziert: ALREADY/PARTIALLY IMPLEMENTED, SUPERSEDED, STILL VALID, NOT RECOMMENDED — Audio-Fingerprint als bereits im Anti-Overengineering-Gate verworfen erkannt, nicht als offener Kandidat). Planning + Umsetzung: **P1.1 Library Statistics** (neue Telegram-Ansicht Tracks/Albums/Artists/Genre-Verteilung/Health-Score, `genre_distribution` in `services/library_health/report.py`). **P1.2 Navidrome-Scan-Automation** (`scripts/library_repair.py` löst nach `--apply` mit echtem `SUCCESS` automatisch einen Navidrome-Scan aus, wiederverwendet die bestehende `tally`-SUCCESS-Semantik unverändert, `--no-navidrome-scan`-Opt-out). **P1.3 MusicBot Doctor** (neuer Admin-only Telegram-Menüpunkt, `services/library_repair/doctor_runner.py` als reine Subprozess-Orchestrierung um `library_health_check.py`/`library_repair.py --level SAFE_AUTOMATIC --apply`, Muster von `reprocessing_runner.py`). **P2.2 Import History** (`DownloadHistoryEntry` um 5 dreiwertige `Optional[bool]`-Checklisten-Felder erweitert, „unbekannt" wird nie als `False` gespeichert). **P2.3 Bad Download Detector Stufe A** (neues, von `services/library_health` bewusst entkoppeltes `services/downloader/download_quality_guard.py`, rein beobachtend/Logging, kein Reject). **P2.1 Audio Quality Analyzer** und **P3.1 Cover-Dateigrößen-Plausibilität** nach Schritt-0-Kalibrierung gegen die reale 388-Datei-Produktionslibrary explizit NICHT umgesetzt (kein Bedarf belegt — 100 % Stereo ohne Varianz bzw. beide B/px-Ausreißer bereits anderweitig erfasst oder legitim). Jeweils eigener PR pro Einheit (kein Sammel-PR), volle Suite nach Merge aller 5 PRs: 2573 passed, 1 skipped, 0 Regressionen. **Nachtrag (PR #163, 2026-09-07):** Health-Scan-Ausgabe des Doctor-Menüpunkts benutzerfreundlicher gestaltet (Issue-Codes → Klartext aus `services/library_health/issues.py::REGISTRY`, Trennung Score-relevant/reine Beobachtung) — volle Suite danach 2580 passed, 1 skipped, 0 Regressionen. Vollständige Doku: `docs/archive/MusicBot_PHASE3_MUSIC_QUALITY_LIBRARY_INTELLIGENCE.md`.

**Quelle:** `docs/archive/MusicBot_PHASE3_MUSIC_QUALITY_LIBRARY_INTELLIGENCE.md`; `docs/library/LIBRARY_HEALTH.md`; `docs/library/LIBRARY_REPAIR.md` §8/§9; PR #157–#161, #163

<a id="f-118"></a>
### F-118

**ID:** — (P2.3 Stufe B — Bad Download Detector Reject-Gate)

**Status:** OPEN (DEFER, 2026-09-15 mit realer Charakterisierung aktualisiert)

**Priorität:** P2

Stufe A (reine Beobachtung/Logging, siehe Zeile oben) ist produktiv; ein echter Reject-Gate (Datei vor Metadaten-Pipeline verwerfen) ist bewusst NICHT Teil davon. Reale `data/quality_observations.jsonl` ausgewertet (43 echte Beobachtungen, 2026-09-13 bis 2026-09-15, nach Bereinigung der Testkontamination — siehe Zeile unten): 29/43 (67 %) SUSPICIOUS, ALLE ausschließlich über „niedrige Bitrate", NIE über „sehr kurz"/„kürzer als erwartet". Die beobachteten Bitraten clustern scharf um drei Werte (~48,7 kbps / ~97,4 kbps / ~129,4 kbps) statt zufällig zu streuen — passt zu YouTubes eigenen, diskreten Audio-Itag-Stufen (unabhängig verifiziert: `duration_seconds` entspricht in JEDEM SUSPICIOUS-Fall exakt `expected_duration_seconds` — vollständige, nicht abgebrochene Downloads, nur mit einer niedrigeren, von YouTube tatsächlich angebotenen Bitrate). Kein einziger echter Fall eines tatsächlich abgebrochenen/verstümmelten Downloads im gesamten Beobachtungsfenster. **Fachliche Konsequenz:** ein Bitrate-Schwellenwert von 128 kbps (der aktuelle Stufe-A-Hinweiswert, aus dem Health-Scanner übernommen) wäre als Stufe-B-Reject-Schwelle brandgefährlich — er würde 67 % aller echten, vollständigen Downloads verwerfen. Die Bitrate-Beobachtung allein ist damit als Reject-Signal ungeeignet; das einzige Signal, das tatsächlich auf einen kaputten statt nur niedrigbitratigen Download hindeuten würde (Dauer-Mismatch/sehr kurz), wurde im gesamten Fenster kein einziges Mal real ausgelöst — dafür fehlen noch Kalibrierungsdaten. Empfehlung: Stufe B NICHT auf Bitrate stützen; falls überhaupt umgesetzt, ausschließlich auf Dauer-Mismatch, mit weiterhin ausstehender Kalibrierungsperiode. Weiterhin ein separates, explizites Nutzer-Go erforderlich, jetzt zusätzlich mit dieser Erkenntnis als Entscheidungsgrundlage.

**Quelle:** `services/downloader/download_quality_guard.py` (Modul-Docstring), `data/quality_observations.jsonl` **Nachtrag 2026-09-29 (Folgemessung, P2.3 weiter DEFER):** Auswertung auf jetzt 83 echten Beobachtungen (nach derselben Bereinigung wie oben): 54 OK, 29 SUSPICIOUS. Die 29 SUSPICIOUS wurden erneut **ausschließlich** über die Bitrate-Schwelle < 128 kbps markiert — kein Fall über Duration-Mismatch oder „zu kurz“. Die gemessene Laufzeit lag in **allen** 29 Fällen zwischen 99,7 % und 100,4 % der erwarteten Laufzeit. Kein Duration-Mismatch, kein abgebrochener Download. Die Folgemessung bestätigt damit an größerer Stichprobe die Konsequenz aus 2026-09-15: die Bitrate-Schwelle ist als Reject-Kriterium ungeeignet (reiner False-Positive-Indikator in dieser Stichprobe). P2.3 bleibt DEFER bis echte abgebrochene/verkürzte Downloads beobachtet werden — das dann geeignete Signal ist Duration-/Frame-Count-Mismatch, nicht die Bitrate.

<a id="f-119"></a>
### F-119

**ID:** — (`tests/test_download_quality_guard.py`/`test_download_utils_*.py`, echte `data/quality_observations.jsonl` durch Testläufe kontaminiert)

**Status:** CLOSED (2026-09-15)

**Priorität:** P1

Viertes Auftreten desselben, bereits in `tests/conftest.py::_safe_config_defaults` dokumentierten Musters (echte Produktionsdaten durch ungepatchte Tests verunreinigt): `QUALITY_OBSERVATIONS_PATH` in `services/downloader/download_quality_guard.py` ist eine MODUL-LEVEL-Konstante aus `Config.DATA_DIR`, berechnet beim Import — ein reines `Config.DATA_DIR`-Patchen danach hätte nicht gegriffen. Über 20 Tests riefen den echten `check_download_quality()` auf, ohne diesen Pfad zu patchen — jeder volle Testlauf hängte ~20 synthetische Zeilen (`song.m4a`/`broken.m4a`/`T1-T3.m4a`/`Song.webm` u. ä., identisch wiederholt) an die ECHTE `data/quality_observations.jsonl` an, vermischt mit echten Download-Beobachtungen. Entdeckt beim Auswerten der Datei für die P2.3-Stufe-B-Charakterisierung (siehe Zeile oben) — ohne diesen Fix wäre die gesamte Analyse auf kontaminierten Daten aufgebaut gewesen. Fix: `download_quality_guard.QUALITY_OBSERVATIONS_PATH` zusätzlich in der bestehenden `_safe_config_defaults`-Fixture auf einen sicheren tmp-Pfad gepatcht (derselbe zentrale Fix-Ort wie die drei vorherigen Auftreten), Regressionstest ergänzt (`TestObservationsWriteIsolation`, verifiziert Zeilenzahl der echten Datei vor/nach Testlauf unverändert).

**Quelle:** `tests/conftest.py::_safe_config_defaults`, `tests/test_download_quality_guard.py::TestObservationsWriteIsolation`

<a id="f-120"></a>
### F-120

**ID:** — (Metadata Confidence Score — Wiederverwendung vs. separater Score)

**Status:** OPEN (DEFER)

**Priorität:** —

Aus Phase-3-Planning zurückgestellte Entscheidung: bestehenden `file_/album_/artist_/library_health_score` (`services/library_health/scoring.py`) für eine „Confidence"-Ansicht wiederverwenden (Option A, kein neuer Code) vs. einen separaten, feld-gewichteten Score bauen (Option B) — Letzteres widerspräche der bewussten Phase-1-Entscheidung, `META_MB_*_MISSING`/`LYRICS_MISSING` als INFO (0 Strafe) statt als Defekt zu werten, und würde für dieselbe Datei zwei unterschiedliche Zahlen erzeugen. Keine Implementierung ohne diese Entscheidung.

**Quelle:** Phase-3-Plan (Abschnitt „Metadata Confidence Score — Entscheidungsanalyse")

<a id="f-121"></a>
### F-121

**ID:** — (Control Center, Betrieb hinter nginx unter `/controlcenter/`)

**Status:** CLOSED (2026-09-20)

**Priorität:** P2

Root-absolute URLs (12 Nav-Links, Assets, ~45 `/api/v1/…`-Aufrufe, Session-Cookie-Path `/`) verloren unter Subpath-Betrieb den Prefix. Umgesetzt in drei Phasen: (1) `ForwardedPrefixMiddleware` (`X-Forwarded-Prefix` → `scope["root_path"]`, streng validiert), (2) Templates/JS über `base_path`/`apiUrl()`, (3) Cookie-`Path` an den Prefix gebunden (kein Versand an Immich/Navidrome derselben Domain). Direktbetrieb `:8420` unverändert. Belegt mit echtem nginx 1.24 + uvicorn 0.23.2 (Redirect `/downloads/` → `/controlcenter/downloads`, Origin-Check, Cookie-Path); Pre-Fix-Diskriminierung je Phase per `git stash` bestätigt. Details und nginx-Konfiguration: `docs/infrastructure/REVERSE_PROXY.md`.

**Quelle:** `tests/test_control_center_root_path.py`, `tests/test_control_center_subpath_ui.py`, `tests/test_control_center_cookie_path.py`

<a id="f-122"></a>
### F-122

**ID:** — (Control Center, Subpath-Betrieb: echter Browser-/Telegram-Login-Test)

**Status:** OPEN (DEFER)

**Priorität:** P3

Nicht belegt: Durchlauf im echten Browser und Telegram-Widget-Login über HTTPS auf der Produktionsdomain (BotFather-`/setdomain`, `Secure`-Cookie, Seiten-JS im Browser statt Node-Harness). Bewusst ausstehend, bis die nginx-Location in der Produktiv-Config (`romajagijo`) eingetragen ist.

**Quelle:** `docs/infrastructure/REVERSE_PROXY.md` §6

<a id="f-123"></a>
### F-123

**ID:** — (Library Closure Phase — Review-Vokabular, ID-CLI, Per-Repair-Verification, Coverage-Matrix)

**Status:** CLOSED (2026-09-09, Branch `feat/library-closure-cp1`)

**Priorität:** war P1/P2

Read-only-Analyse → 7 identifizierte Lücken in 7 PRs geschlossen. **PR A:** `disposition_for_level()`/`disposition_for_code()` in `planner.py` (Roll-up der 8 `RepairLevel` auf `AUTO_REPAIR`/`MANUAL_REVIEW`/`UNREPAIRABLE`), `docs/audits/LIBRARY_CLOSURE_COVERAGE_MATRIX_2026-09-09.md`, `test_library_repair_disposition_matrix.py` (11) — 53 Codes: 29/22/2. **PR B:** `accept_finding`/`unaccept_finding`/`get_accepted_findings`/`get_review_summary` + `ReviewSummary`-Dataclass in `findings.py`. „⚪ Akzeptiert" == bestehendes `FALSE_POSITIVE` (Nutzerentscheidung, kein neuer Status); `unaccept_finding` ist die einzige neue Fähigkeit (Reaktivierung → `OPEN`, vom Scan-Merge getrennt). **PR C:** `scripts/library_health_review.py` `--accept`/`--unaccept`/`--accepted`/`--show`/`--summary` additiv, interaktiver Kategorie-Review bleibt Default. **PR D:** `report.py` Labels 🔴 Offen / 🟢 Repariert / ⚪ Akzeptiert (abwärtskompatibel). **PR E:** `_verify_issue_resolved()` in `executor.py` — nach jedem echten `SUCCESS` bei `apply_level1`/`apply_level1_rename`/`apply_cover_repairs`/`apply_external_metadata` eine frische Einzeldatei-Health-Analyse; Befund weiterhin da → `ExecOutcome.status = "UNRESOLVED"` (Journal ebenso). Album-scope + `LOUDNESS_OFF_TARGET` + L2 bewusst ausgenommen (im Code + Coverage-Matrix begründet); `repair_service` markiert ein UNRESOLVED-Finding über sein Rescan-Gate weiterhin nicht als RESOLVED. `scripts/library_repair.py`: UNRESOLVED in Tally, „geschrieben" = SUCCESS ∪ UNRESOLVED für Navidrome-Auto-Scan/`touched`. **PR F:** §34-Lifecycle-Tests, §35-Idempotenz (`apply_level1`/`_rename`, scan→repair→scan→repair), §41-End-to-End-Closure (`test_repair_integration.py`, `auto-repairable remaining == 0`). **PR G:** Doku (`LIBRARY_HEALTH.md` §1a, `LIBRARY_REPAIR.md` §5b, `INDEX.md`, v10-DRAFT, dieser Index) + Closure-Audit. **Zurückgestellt:** Telegram-UI für Accepted-Ansicht/Unaccept (Core-API steht, siehe nächste Zeile). 674 thematische Tests grün / 0 Regressionen; **volle Suite durch den Nutzer**.

**Quelle:** `docs/audits/LIBRARY_CLOSURE_AUDIT_2026-09-09.md`; `docs/audits/LIBRARY_CLOSURE_COVERAGE_MATRIX_2026-09-09.md`

<a id="f-124"></a>
### F-124

**ID:** — (Telegram-UI für ⚪ Accepted-Findings-Ansicht + Unaccept)

**Status:** CLOSED (2026-09-09, Branch `feat/library-review-accepted-telegram`)

**Priorität:** war P2

Direkt nach der Library-Closure-Phase umgesetzt (nach CLI-Test gegen die echte Registry durch den Nutzer). `handlers/library_health_review_handler.py` um `handle_accepted_list`/`handle_accepted_category`/`handle_accepted_show`/`handle_unaccept` erweitert; `rich_menu_system.py`-Review-Dispatcher um `review:accepted`/`review:acccode:<code>`/`review:accshow:<fid>`/`review:unaccept:<fid>`. Übersicht zeigt „⚪ Akzeptierte Findings (N)" nur wenn welche vorhanden → Liste nach Issue-Code → Detail mit Grund/Scan-Status → „↩️ Reaktivieren" (`unaccept_finding()` → OPEN, Stale-Revalidierung wie bei allen Statusänderungen). Rein lesend bis zum expliziten Tap; stale (`present_in_latest_scan==False`) mit ⚠️ markiert. Kein neues Menüsystem, gleiche `FindingsRegistry`-API + Admin-Gating (Defense-in-Depth) wie der Rest des Handlers. Tests: `test_library_health_review_handler.py` +11 (TestAcceptedFindings), `test_rich_menu_review.py` +8 (Dispatch/Gating).

**Quelle:** `handlers/library_health_review_handler.py`; `docs/library/LIBRARY_HEALTH.md` §1a

<a id="f-125"></a>
### F-125

**ID:** — (Library Repair Production Audit — reale Findings zeigten `FILENAME_TITLE_MISMATCH` als SKIPPED trotz „actionable" und `LYRICS_MISSING` als SUCCESS trotz nicht gefundener Lyrics)

**Status:** CLOSED (2026-09-08, PR #172–#174)

**Priorität:** war P1/P2/P3

Vollständiger read-only End-to-End-Audit des Repair-Stacks (Finding → Planner → Executor → `track_reprocessor.process_file()` → Verification), ausgelöst durch zwei reale Produktionsbefunde. Kein P0-Fund (Audio-Essenz überall geschützt, keine Verzeichnisüberschreitung, kein Safety-Gate umgangen). **P1 (PR #172):** Root Cause des `LYRICS_MISSING`-Befunds behoben — `apply_level2()` band `SUCCESS` bisher an „irgendein Feld der Datei hat sich geändert" statt an das für den jeweiligen Issue-Code relevante Zielfeld (`process_file()` läuft immer als volle Pipeline, ändert oft mehrere Felder gleichzeitig); jetzt ein `ExecOutcome` pro Issue-Code mit korrekter Zielfeld-Bindung. Vier strukturell tote `EXTERNAL_METADATA`-Codes aufgelöst: `META_GENRE_MISSING`/`GENRE_EMPTY` → `METADATA_REPROCESSING` (GenreProcessor läuft dort bereits identisch zu `GENRE_INVALID`), `META_YEAR_MISSING`/`ALBUM_RELEASE_ID_INCONSISTENT` → `MANUAL_REVIEW` (keine Jahr-Fetch-Implementierung vorhanden bzw. würde bereits vorhandene Werte überschreiben müssen) — unblockt 14 real offene `ALBUM_RELEASE_ID_INCONSISTENT`-Findings. `FILENAME_TITLE_MISMATCH`-Root-Cause (real >85 % Skip-Rate) identifiziert: Planner markiert pauschal `SAFE_AUTOMATIC`/keine Freigabe nötig, obwohl `rename_repairs.py` bewusst nur additive Abweichungen sicher auflöst — Executor-Logik korrekt konservativ belassen, `expected_change`-Text stattdessen präzisiert. **P2 (PR #173):** irreführendes `reuses_component="reprocess_artist_metadata.py"`-Label bereinigt (das Skript ist entgegen der ursprünglichen Auftragsannahme NICHT Teil des automatisierten Pfads — `apply_level2()` ruft `track_reprocessor.process_file()` direkt in-process auf, das Skript ist ein eigenständiges, auf `/tmp/musicbot_test` beschränktes CLI-Testwerkzeug); Tests für externe Service-Fehler und Batch-/Mixed-Outcomes ergänzt; doppelte Rename-Safety-Logik (`rename_repairs.py` vs. `track_reprocessor.py`) untersucht und bewusst NICHT extrahiert (beide Prüfungen bereits trivial, Extraktion würde nur Kopplung zwischen unabhängigen Paketen einführen — Cross-Reference-Kommentare stattdessen); Verification-Asymmetrie CLI/Telegram angeglichen (`execute_safe_automatic_repair()` erkennt jetzt Regressionen: Issue-Codes, die nicht berührt wurden, aber nach dem Scan mehr offene Findings zeigen). **P3 (PR #174):** `docs/library/LIBRARY_REPAIR.md` an den neuen Planner-Stand angepasst; dedizierte Testfiles für `track_reprocessor.py` (29 Tests) und `journal.py` (9 Tests) ergänzt (bisher nur indirekt mitgetestet); Entscheidung dokumentiert, Lyrics-Volltext/Cover-Binärdaten bewusst NICHT im Journal zu speichern (Copyright-/Speicherplatz-Risiko ohne Nutzen). Insgesamt 55 neue Tests über alle drei Phasen. **Closure-Audit (2026-09-08):** unabhängig neu verifiziert — volle Suite frisch ausgeführt (2865 passed/1 skipped/0 failed, Zuwachs exakt erklärbar), frischer Produktions-Health-Scan (387 Dateien, Health 98.0) + `plan_repairs()` direkt gegen die frischen Findings bestätigt korrekte Reklassifizierung (`ALBUM_RELEASE_ID_INCONSISTENT` jetzt `MANUAL_REVIEW`, 15 reale Findings), Journal-Kreuzabgleich ohne durch den Audit verursachte Aktivität. Verdikt: 🟢 APPROVED.

**Quelle:** `docs/audits/LIBRARY_REPAIR_P1_P2_P3_CLOSURE_AUDIT_2026-09-08.md`; `docs/library/LIBRARY_REPAIR.md` §3/§4/§6a; PR #172–#174

<a id="f-126"></a>
### F-126

**ID:** — (`utils/title_cleanup.py::light_title_cleanup()`, deutscher „(MIT Artist)"-Feature-Credit bleibt im Titel-Tag)

**Status:** CLOSED (2026-09-08, PR #177 Commit `f510365`, nachdokumentiert PR #178)

**Priorität:** war P2

In PR #177 als Teil-Commit `fix(title-cleanup): handle German feature credits` mitgelaufen, ohne eigene Findings-Zeile. Muster wie „IMMER (MIT MAKKO)" (deutsche Schreibweise des Feature-Credits am Titelende) wurde von keiner bestehenden Regel in `light_title_cleanup()` — dem einzigen produktiv erreichbaren Titel-Cleanup-Pfad — erfasst. Fix: neue Regel `\s*\(\s*mit\s+[^()]+\s*\)\s*$` (case-insensitiv, nur ein abschließender Klammer-Block; normale „mit"-Vorkommen im Titel bleiben unangetastet, andere Klammerinhalte wie „(Live)" ebenfalls). Regressionstest lag PR #177 bei.

**Quelle:** `tests/test_title_cleaner_german_feature_credit.py`

<a id="f-127"></a>
### F-127

**ID:** — (`services/library_health/file_analysis.py::_normalize_for_compare()`, `FILENAME_TITLE_MISMATCH`-False-Positives bei harmlosen Schreibvarianten)

**Status:** CLOSED (2026-09-08, PR #177 Commit `9ec7699`, nachdokumentiert PR #178)

**Priorität:** war P2

In PR #177 als `test(library-health): …`-betitelter Commit mitgelaufen, obwohl er `_normalize_for_compare()` (Dateiname↔Titel-Tag-Vergleich des Health-Scanners) real verändert. Vorher: NFD/NFC-unterschiedliche, aber gleiche Unicode-Titel sowie reine Formatierungsvarianten (`More Love feat. Okfella` ↔ `More Love (feat. Okfella)`, `Souvenir Industrie` ↔ `Souvenir (Industrie)`) wurden fälschlich als Mismatch gemeldet. Fix: `unicodedata.normalize("NFC", …)` + `casefold()` statt `lower()` + Angleichung von `(feat. …)`-Klammern und rein formatierenden Klammern (nur wenn kein semantischer Marker wie „Remix"/„Live"/„Version" — diese bleiben unterscheidend). Echte Titelabweichungen (Tippfehler, Zusätze) bleiben Mismatch. Read-only-Charakter des Scanners unberührt. Regressionstests lagen PR #177 bei (`test_library_health_file_analysis.py`, erweitert).

**Quelle:** `tests/test_library_health_file_analysis.py`

<a id="f-128"></a>
### F-128

**ID:** — (`services/library_repair/executor.py::apply_level2()`, `requested_issue` nur im DRY-RUN durchgereicht → Vorschau ≠ Execute)

**Status:** CLOSED (2026-09-08, PR #178)

**Priorität:** war P2

PR #177 Commit `8248441` führte `process_file(requested_issue=…)` ein: ein issue-spezifischer L2-Repair (`LYRICS_MISSING`/`GENRE_INVALID`) soll bestehende Artist-Tags NICHT nebenbei über den `ArtistNormalizer` umschreiben und kein „ReplayGain/Loudness fehlt"-UNRESOLVED anhängen. **Beim Schreiben des Regressionstests (PR #178) entdeckt:** `apply_level2()` reichte `requested_issue` nur im DRY-RUN-Zweig durch — der EXECUTE-Zweig rief weiterhin `reprocess(path, artist_root, False)` ohne den Hint auf. Folge: die Vorschau zeigte weniger Änderungen/UNRESOLVED als der tatsächliche `--apply`-Lauf dann schrieb (dieselbe Preview-≠-Execute-Klasse wie die in PR #173 behobene CLI/Telegram-Verification-Asymmetrie). Pre-Fix-Diskriminierung: der neue Test schlägt gegen den PR-#177-Stand fehl (©ART wird trotz `LYRICS_MISSING` groß­geschrieben). Fix: EXECUTE-Zweig reicht denselben `requested_issue=codes[0] if len(codes) == 1 else None` durch. 3 lokale Reprocess-Stubs in `test_library_repair_executor.py` auf die reale Callable-Signatur (`…, requested_issue=None`) nachgezogen.

**Quelle:** `tests/test_library_repair_executor_l2_real_pipeline.py::test_lyrics_repair_does_not_renormalize_existing_artist_tag`/`::test_broad_reprocess_still_normalizes_artist_tag`

<a id="f-129"></a>
### F-129

**ID:** — (`mapping/genre_aliases.yaml`/`genre_hierarchy.yaml`/`case_preserve.yaml`/`known_artists.yaml`, manuelle Ergänzungen ohne Testabdeckung)

**Status:** CLOSED (2026-09-08, PR #177 Commit `d895834`, nachdokumentiert PR #178)

**Priorität:** war P3

In PR #177 als `chore(mapping): update metadata mappings` mitgelaufen — neben maschinell geschriebenen Auto-Learn-Dateien enthielt der Commit manuelle Fachlogik-Ergänzungen (CLAUDE.md §10/§28) ohne konkrete Beispiele/Test: `genre_aliases.yaml` „new wave"/„new-wave"/„neue welle" → „Pop"; `genre_hierarchy.yaml` „Piano Pop" → Parent „Pop"; `case_preserve.yaml` „lea" → „LEA"; `known_artists.yaml` + LEA, Tom Odell, Unheilig, Xavier Naidoo (aus Live-Testdownloads deutscher Pop-Artists). PR #178: Charakterisierungstest gegen die echten Mapping-Dateien nachgezogen (Input → erwartetes Ergebnis über `GenreMapper`, plus Datei-Integritätsprüfungen). Keine Bewertung, ob die Zuordnungen fachlich optimal sind — nur Schutz gegen versehentliches Zurücksetzen.

**Quelle:** `tests/test_mapping_additions_2026_09_08.py`

<a id="f-130"></a>
### F-130

**ID:** A (`enhanced_metadata_processor.py`, Feature-Artists aus `feat.`/`ft.` im Titel werden verworfen)

**Status:** CLOSED (2026-09-09, PR #180)

**Priorität:** war P1

Download-Pipeline-Testlauf 2026-09-09 (live, Test-Bot): ein Feature-Artist, der nur über ein `feat.`/`ft.`/`featuring` **im Titel** erscheint („Akon - Smack That ft. Eminem", „Marteria - Verstrahlt feat. Yasha"), landet vom YouTube-Parser korrekt in `youtube_parsed["featuring"]` — der `EnhancedMetadataProcessor` hat diese Liste aber nie gelesen. `feat_artists` kam ausschließlich aus (a) dem, was `determine_best_artist()` aus dem Artist-Teil splittet, und (b) dem `all_artists`-Rest bei >1 Primärartist. `feat.` nach dem Songtitel fiel durch beide Raster → Eminem/Yasha komplett aus `©ART`/`ARTISTS`/Dateiname. Kein Regression aus #176 — Lücke besteht mind. seit v9. Fix: `youtube_parsed["featuring"]` wird nach der bestehenden Bestimmung additiv zusammengeführt (`split_main_and_featuring()`, case-insensitiv dedupliziert gegen `feat_artists`/`final_artist`, kein Podcast). Pre-Fix-Diskriminierung: neuer E2E-Test schlägt gegen den alten Code fehl.

**Quelle:** `tests/test_metadata_processor_happy_path.py::test_feat_from_title_reaches_feat_artists_in_tag_write`

<a id="f-131"></a>
### F-131

**ID:** F (`utils/youtube_parser.py::_extract_features()`, Video-Marker klebt am Feature-Namen)

**Status:** CLOSED (2026-09-09, PR #182)

**Priorität:** war P3→P1

Download-Pipeline-Testlauf 2026-09-09: ein Video-/Marketing-Marker **hinter** dem Feature-Namen („Marteria - Verstrahlt feat. Yasha **(Offizielles Musikvideo)**") landete komplett im Artist-Namen → `featuring == ['Yasha Offizielles Musikvideo']`. Ursache: das klammerlose Feature-Pattern fängt `(.+?)$` bis Stringende inkl. eines nachfolgenden `(...)`-Blocks; die Bereinigung entfernte nur die Klammer-Zeichen, nicht den Marker-Text. Der Titel selbst wird bereits korrekt bereinigt. Durch PR #180 (Finding A) von P3 auf P1 gehoben — vorher wurde der Wert verworfen, seither landet er sichtbar im `ARTISTS`-Tag (live bestätigt). Fix: `feat_raw` wird ab der ersten öffnenden Klammer abgeschnitten. Pre-Fix-Diskriminierung: 4/8 neue Tests schlagen gegen den alten Code fehl.

**Quelle:** `tests/test_youtube_parser_feat_video_marker.py`

<a id="f-132"></a>
### F-132

**ID:** C (`utils/artist_map.py::_standard_normalization()` RULE 2, 8-Zeichen-All-Caps-Name als Akronym gelernt)

**Status:** CLOSED (2026-09-09, PR #183)

**Priorität:** war P2

Download-Pipeline-Testlauf 2026-09-09: der YouTube-Kanal von Marteria heißt „MARTERIA" (8 Zeichen). RULE 2 klassifizierte jeden All-Caps-String ≤ 8 Zeichen ohne Leerzeichen als Akronym (SDP/SSIO/UFO361), erhielt „MARTERIA" **und persistierte** `marteria → MARTERIA` in `case_preserve.yaml` (`_save_case_preserve_entry()`). Danach normalisierte jedes „Marteria" (auch der saubere Titel-Artist) zu „MARTERIA" → falscher Library-Ordner/©ART-Tag, self-perpetuating über den `ArtistIdentityResolver`-Tier `library_identity`. Fix: Schwelle `<= 8` → `<= 6` (echte Akronyme sind kurz; UFO361=6 bleibt, MARTERIA=8 wird title-cased ohne Persistenz). Bestehende `case_preserve.yaml`-Einträge unverändert. Nebenbefund: 15 bereits persistierte 7+-Zeichen-All-Caps-Einträge in `mapping/case_preserve.yaml` (teils legitim, teils evtl. fälschlich auto-gelernt) — eigene Mapping-Entscheidung, nicht in diesem Fix. Pre-Fix-Diskriminierung: 2/4 neue Tests schlagen gegen den alten Code fehl.

**Quelle:** `tests/test_artist_normalizer.py::TestStandardNormalizationRules::test_long_all_caps_word_is_title_cased_not_treated_as_acronym`

<a id="f-133"></a>
### F-133

**ID:** B (`utils/genre_map.py::determine_genre()`, Fuzzy-Channel-Match zu locker)

**Status:** CLOSED (2026-09-09, PR #185)

**Priorität:** war P1/P2

Download-Pipeline-Testlauf 2026-09-09: `_find_best_match()` (rapidfuzz `WRatio`, Schwelle **75** für Channels) matchte `channel='Akon'` → `kontor.tv` (77.1, `partial_ratio` auf 4-Zeichen-Query) und `channel='Digster Pop Music'` → `vibe music` (85.5, gemeinsames Wort „music") → falsches `Electronic`-Genre, das als Stufe 1/2 die MB/Last.fm-Kette kurzschließt. Fix: Channel-Fuzzy-Schwelle **75 → 90** (beide Aufrufe). Empirisch verifiziert: echte Namensvarianten (`Kontor.TV` exakt / `kontortv` 94.1 / `<name> official` 90.0) liegen ≥ 90, die Fehltreffer darunter. Artist-Fuzzy bleibt bei 85. Pre-Fix-Diskriminierung: 3/6 neue Tests schlagen gegen den alten Code fehl.

**Quelle:** `tests/test_genre_map_channel_fuzzy_false_positive.py`

<a id="f-134"></a>
### F-134

**ID:** E (`services/clients/musicbrainz_client.py::_build_metadata()`, Compilation als Quell-Release → falsches Jahr/Album)

**Status:** CLOSED (2026-09-09, PR #196)

**Priorität:** war P2

Download-Pipeline-Log-Analyse 2026-09-09: MusicBrainz liefert die `release-list` einer Aufnahme **unsortiert**. `_build_metadata()` nahm blind `release_list[0]` als Quell-Release für Album, `release_id`, `release_group_id` und (Fallback-)Jahr. Real regelmäßig eine Compilation / ein DJ-Mix statt der Original-Veröffentlichung: Akon „Smack That" → „Bravo Hits 00's" (2021) / „Casino Royale, Volume 2" (2007) statt der „Smack That"-Single (2006-11-13); live falsches Jahr 2009 bzw. Avicii „Levels" → 2022. Fix: neue Auswahl `_select_primary_release()` — Releases, deren Release-Group `secondary-type-list` „Compilation"/„DJ-mix" enthält (oder deren `type`/`primary-type` „Compilation" ist), werden zurückgestellt; unter den verbleibenden (bzw. der ganzen Liste, falls es nur Compilations gibt) gewinnt die **früheste datierte** Veröffentlichung (ISO-Datum lexikografisch). `release_date` fällt zusätzlich auf `first_release["date"]` zurück, wenn weder Recording noch Release-Group ein `first-release-date` tragen. `match["first-release-date"]`/`recording_info`/`release_group["first-release-date"]` bleiben höher priorisiert (Regressions-Guard). Pre-Fix-Diskriminierung via `git stash` bestätigt (3/4 neue Tests schlagen ungefixt fehl). **Folge-Fund (PR #197, Fritz Kalkbrenner – „Sky and Sand", Test-Bot-Re-Download 2026-09-09):** existiert die gewählte Aufnahme in MB **ausschließlich** auf Compilations/DJ-Mixen (kein Single-/Album-Release), war deren Datum trotzdem das Ergebnis-Jahr — real eine 2018er DJ-Mix-Compilation für einen Song von 2009/2010. Fix: bei „nur Compilations" wird `release_date` NICHT mehr aus dem Release-/Release-Group-Datum abgeleitet (`None`), die Pipeline fällt auf das YouTube-/Upload-Jahr zurück; `release_id`/`album` weiterhin vom frühesten Release. Recording-Level-Auswahl in `_get_best_match()` (die 2009er Version ist als „Paul & Fritz Kalkbrenner" gecreditet und verliert gegen die exakt-credit-gleiche 2018er Solo-Version) bleibt ein separater, größerer Schritt.

**Quelle:** `tests/test_musicbrainz_client.py::TestSelectPrimaryReleaseFindingE`

<a id="f-135"></a>
### F-135

**ID:** G (`services/clients/musicbrainz_client.py::fetch_metadata()`, MB-Timeout als „unerwarteter Fehler" geloggt)

**Status:** CLOSED (2026-09-09, PR #195)

**Priorität:** war P3

Download-Pipeline-Log-Analyse 2026-09-09: das `async with async_timeout.timeout(Config.MUSICBRAINZ_TIMEOUT)` in `fetch_metadata()` feuert bei langsamen MB-Antworten regelmäßig (v. a. bei Playlists mit dem 1-req/s-Limit). Die daraus resultierende `asyncio.TimeoutError` wurde vom generischen `except Exception`-Zweig gefangen und als `[…] 💥 Unerwarteter Fehler` **mit vollem Stacktrace auf ERROR** geloggt — obwohl der Aufrufer (`genre_processor`/`album_processor`) sauber auf Last.fm zurückfällt, also der Normalfall. Bei jedem größeren Download blähten sich die Logs mit Tracebacks auf. Fix: eigener `except asyncio.TimeoutError`-Zweig **vor** dem generischen, Log auf **WARNING ohne exc_info** (`⏱️ MusicBrainz-Timeout nach {N}s – Fallback auf Last.fm`), Rückgabe unverändert `{}`. Pre-Fix-Diskriminierung via `git stash` bestätigt (neuer Test schlägt ungefixt fehl: Log kommt als ERROR + „Unerwarteter Fehler").

**Quelle:** `tests/test_musicbrainz_client.py::TestFetchMetadata::test_timeout_is_logged_as_warning_not_error_and_returns_empty_dict`

<a id="f-136"></a>
### F-136

**ID:** I (`utils/youtube_parser.py::_clean_title_suffixes()`, Live-/Session-Marker „ @ …" am Songtitel)

**Status:** CLOSED (2026-09-09, PR #198)

**Priorität:** war P3

Test-Bot-Re-Download 2026-09-09: „Leony - Remedy @ Deluxe Music Session 2022" ergab den Songtitel **„Remedy @ Deluxe Music Session"** (Titel-Tag, Album-Tag, Dateiname). YouTube-Uploads von TV-/Radio-/Live-Session-Auftritten hängen den Session-/Sendungsnamen mit „ @ " an den Songnamen (`@ Deluxe Music Session`, `@ MTV Unplugged`, `@ Rock am Ring`) — nicht Teil des Songtitels. Keine bestehende Regel erfasste das. Fix: `_clean_title_suffixes()` schneidet ein am Titelende stehendes `\s+@\s+.+$` ab (Leerzeichen auf beiden Seiten des `@` — in echten Songtiteln praktisch nie gebraucht), läuft vor der Upload-Jahr-Regel, sodass ein nachgestelltes Jahr mitgeht. Bewusst nur im Erfolgspfad dieser Funktion (nach Artist/Titel-Split), **nicht** in `title_cleaner.light_title_cleanup()`. Pre-Fix-Diskriminierung via `git stash` bestätigt (5/5 neue „entfernt"-Tests schlagen ungefixt fehl, Regressions-Guards grün).

**Quelle:** `tests/test_youtube_parser_live_session_suffix.py`

<a id="f-137"></a>
### F-137

**ID:** H (`services/metadata/genre_processor.py::prioritize_genres()`, Last.fm-User-Tags werden zu Genres)

**Status:** CLOSED (2026-09-09, PR #187)

**Priorität:** war P2

Durch den B-Fix sichtbar geworden: für „Andreas Bourani – Auf uns" lieferte Last.fm Tags `[pop, german, deutsch, indie, laut mitsing, eingedeutscht, radio, …]`. `prioritize_genres()` filtert `pop`/`indie`/`german` über `IGNORE_SECONDARY` (595 Einträge, u. a. bewusst die zu breiten Top-Genres) heraus → übrig `[laut mitsing, eingedeutscht, radio]` (Last.fm-User-Stimmungs-Tags). Keiner in `GENRE_PRIORITY` → der Fallback-Zweig nahm **blind `valid_tags[0]`** → `©gen: 'Laut Mitsing; Eingedeutscht; Radio'` (+ Auto-Learn). Vorher maskierte der falsche `channel_fuzzy`-Treffer „Electronic" das. Fix: der Fallback-Zweig verlangt jetzt ein **als Genre erkennbares** Tag (in `GENRE_PRIORITY` ODER von `normalize_genre_name()` über einen Alias verändert — ein blosser Title-Case zählt nicht); sonst werden die über `IGNORE_SECONDARY` herausgefilterten **echten** generischen Genres (`pop`/`rock`/`indie`) als Notnagel genutzt, sonst `Unknown`. Charakterisierungstest `test_only_unknown_tags_falls_back_to_first_tag_as_primary` (ARCH-022) fror das alte Verhalten ein → auf das neue Sollverhalten umgestellt. Pre-Fix-Diskriminierung: 3/4 neue/geänderte Tests schlagen gegen den alten Code fehl.

**Quelle:** `tests/test_genre_processor.py::TestPrioritizeGenres::test_lastfm_user_tags_do_not_become_genre`

<a id="f-138"></a>
### F-138

**ID:** — (ARCH-021 Menu-Subsystem, Session-Legacy-State: `max_sessions` ohne Durchsetzung + `MenuSession.state`/`.data`/`.message_id` ungenutzt)

**Status:** OPEN (DEFER)

**Priorität:** P3

Während der ARCH-021/P-4-Charakterisierung (Session/State-Extraktion nach `handlers/menu/session.py::SessionManager`) entdeckt, bewusst nicht behoben (Move-Only-Prinzip, keine Verhaltensänderung außerhalb des Extraktions-Scopes): (1) `max_sessions`/`MAX_CONCURRENT_SESSIONS` wird gehalten, aber nirgends geprüft — keine Kapazitätsbegrenzung trotz des Namens. (2) `MenuSession.state` (`MenuState`-Enum) bleibt dauerhaft auf Default `IDLE`, wird nie gesetzt/gelesen. (3) `MenuSession.data: Dict[str, Any]` vollständig ungenutzt. (4) `MenuSession.message_id` write-only (in `show_menu()` gesetzt, nirgends gelesen). Alle vier repoweit verifiziert (kein Aufrufer/Leser). Charakterisiert in `tests/test_menu_session_characterization.py::test_max_sessions_is_stored_but_not_enforced`.

**Quelle:** `docs/archive/arch/MusicBot_ARCH-021_Menu_Architecture_Migration.md`

<a id="f-139"></a>
### F-139

**ID:** F1 (`handlers/enhanced_error_handler.py`, zwei unabhängige `EnhancedErrorHandler`-Instanzen)

**Status:** CLOSED (ARCH-027)

**Priorität:** war P2

ARCH-026-Audit fand: `bot.py` erstellt Instanz A (PTB-registriert via `add_error_handler`), `RichMenuHandler.initialize()` erstellt unabhängig eine zweite Instanz B. Fix (ARCH-027): `RichMenuHandler.__init__()` erhält neuen optionalen Parameter `error_handler=None`; `bot.py` injiziert seine Instanz A via `RichMenuHandler(self.config, error_handler=self.error_handler)`; `initialize()` erzeugt nur noch einen Fallback, wenn `self.error_handler is None` (Standalone-/Test-Konstruktion). Production-Lifecycle hat jetzt genau eine geteilte Instanz. Minimal-invasiv (2 Dateien, additive Parameter, keine bestehende Konstruktionsstelle betroffen).

**Quelle:** `docs/archive/arch/MusicBot_ARCH-027_Error_Handler_Consolidation.md`

<a id="f-140"></a>
### F-140

**ID:** F2 (`handlers/enhanced_error_handler.py::ErrorHandlerAdminInterface`, Monitoring-Blindspot)

**Status:** CLOSED (ARCH-027)

**Priorität:** war P2

Folge von F1, mit F1 automatisch behoben: `ErrorHandlerAdminInterface` (unverändert die einzige Instanz, gebaut aus `bot.py`s Instanz) sieht jetzt dieselbe Instanz, die auch von allen `handle_callback_error`/`handle_command_error`-Aufrufen aus Navidrome/Duplicate/Backup/Logger/UserMgmt/RichMenuSystem verwendet wird — `/error_stats`, `/error_report`, `/recent_errors`, `erradmin:*` zeigen jetzt den tatsächlichen Zustand.

**Quelle:** `docs/archive/arch/MusicBot_ARCH-027_Error_Handler_Consolidation.md`

<a id="f-141"></a>
### F-141

**ID:** F3 (`handlers/enhanced_error_handler.py::EnhancedErrorHandler.recovery_attempts`, unbegrenztes Wachstum bei Instanz B)

**Status:** CLOSED (ARCH-027)

**Priorität:** war P3

Folge von F1, mit F1 automatisch behoben: es existiert nur noch eine `recovery_attempts`-Instanz im Production-Lifecycle; `reset_statistics()` (Admin-Befehl) setzt jetzt dieselbe Instanz zurück, die auch tatsächlich befüllt wird. Kein separater, unerreichbarer Zähler mehr.

**Quelle:** `docs/archive/arch/MusicBot_ARCH-027_Error_Handler_Consolidation.md`

<a id="f-142"></a>
### F-142

**ID:** F4 (`klassen/download_handler.py`, keine `EnhancedErrorHandler`-Integration in der P0-Download-Pipeline)

**Status:** CLOSED (ARCH-028)

**Priorität:** war P1

ARCH-026-Audit fand: die Download-Pipeline hatte 0 `error_handler`-Referenzen. Fix: `DownloadHandler.__init__()` erhält optionalen `error_handler`-Parameter (Klassenattribut-Fallback `None` für die 10 bestehenden `object.__new__(DownloadHandler)`-Testdateien); `create_download_handler()`/`RichMenuHandler._create_download_handler()` reichen die zentrale, geteilte Instanz durch. `_log_background_download_task_exception()` (das einzige Sicherheitsnetz für wirklich unerwartete, durchrutschende Exceptions) meldet zusätzlich zum bestehenden lokalen Logging an `handle_exception()` (Fire-and-Forget per `asyncio.create_task()`, da Sync-Callback) — die bereits vorhandene, breite Fehlerbehandlung in `handle_youtube_links()` bleibt unverändert (keine Doppel-Registrierung).

**Quelle:** `docs/archive/arch/MusicBot_ARCH-028_Error_Handler_Closure.md`

<a id="f-143"></a>
### F-143

**ID:** F5 (`handlers/enhanced_error_handler.py::handle_async_exceptions`/`handle_sync_exceptions`, totes Decorator-Paar mit latentem Bug)

**Status:** CLOSED (ARCH-028)

**Priorität:** war P3

ARCH-026-Audit fand `self.config.get(...)` auf einer `Config`-Instanz ohne `.get()`-Methode. Fix: `getattr(self.config, "SUPPRESS_HANDLED_EXCEPTIONS", False)` an beiden Stellen. Zusätzlicher, beim Testen entdeckter zweiter Bug im Sync-Decorator: `asyncio.create_task(...)` ohne laufenden Event-Loop wirft `RuntimeError` (reproduziert: `handle_sync_exceptions()` dekoriert per Definition synchronen Code, der nicht zwingend aus einem async-Kontext aufgerufen wird) — behoben durch `asyncio.get_running_loop()`-Check mit `asyncio.run()`-Fallback ohne laufenden Loop. Beide Decorators bleiben als LEGACY API bestehen (weiterhin 0 produktive Aufrufer, aber jetzt korrekt statt fehlerhaft) — nicht entfernt.

**Quelle:** `docs/archive/arch/MusicBot_ARCH-028_Error_Handler_Closure.md`

<a id="f-144"></a>
### F-144

**ID:** F6 (4 Handler mit injiziertem, aber ungenutztem `error_handler`)

**Status:** CLOSED (ARCH-028)

**Priorität:** war P3

ARCH-026-Audit fand: `ReprocessingMenuHandler`, `LibraryDoctorHandler`, `LibraryHealthReviewHandler`, `RepairMusicBotHandler` erhielten den Handler injiziert, riefen ihn aber nie auf. Fix: die jeweils generischen `except Exception`-Blöcke in den Hintergrund-Task-Methoden (`_run_and_report`/`_run_scan_and_report`/`_run_repair_and_report`/`_run_analyze_and_report`/`_run_execute_and_report`) sowie `LibraryHealthReviewHandler._load_registry()` (synchron, daher Fire-and-Forget per `asyncio.create_task()`) rufen jetzt `handle_exception()` — ohne Doppel-Benachrichtigung (kein `update` verfügbar) und ohne die bereits vorhandenen, spezifischeren erwarteten Fehler (`HealthScanFailedError`/`RepairAlreadyRunningError`/`FindingsRegistryError`) zentral zu registrieren (bleiben lokal, da bereits mit eigener Nutzer-Nachricht behandelt).

**Quelle:** `docs/archive/arch/MusicBot_ARCH-028_Error_Handler_Closure.md`

<a id="f-145"></a>
### F-145

**ID:** — (`handlers/family_challenge_scheduler.py`, keine `EnhancedErrorHandler`-Integration + Config-Klassenzugriffs-Bug)

**Status:** CLOSED (ARCH-028)

**Priorität:** war P1

Live-Fund (Nutzer-Report): `'property' object has no attribute 'split'`. Ursache: `_seconds_until_next_run()` griff auf `Config.FAMILY_CHALLENGE_TIME` über die bloße KLASSE zu — `FAMILY_CHALLENGE_TIME` ist aber eine `@property` der Config-INSTANZ (`config.py`), der Klassenzugriff liefert das `property`-Objekt selbst statt des Strings. Verifikation nach F4/F5/F6 bestätigte zusätzlich: der Scheduler hatte (auch nach der Instanz-Konsolidierung aus ARCH-027) 0 `error_handler`-Referenzen und wurde von `bot.py` ohne `config`/`error_handler` konstruiert — FALL B der ARCH-027-Folgeprüfung. Fix: `FamilyChallengeScheduler` erhält `config`(Fallback `get_config()`) und `error_handler` (Fallback `None`) injiziert; `bot.py` übergibt seine eigene, bereits existierende `config`- und `error_handler`-Instanz; `_seconds_until_next_run()` nutzt jetzt `self.config.FAMILY_CHALLENGE_TIME`; alle 3 `except Exception`-Blöcke (Daily-Loop, pro Familie, pro Broadcast-Empfänger) melden zusätzlich an `handle_exception()` — Fehlerisolation zwischen Familien/Empfängern bleibt unverändert erhalten.

**Quelle:** `docs/archive/arch/MusicBot_ARCH-028_Error_Handler_Closure.md`

<a id="f-146"></a>
### F-146

**ID:** F7 (`FamilyChatHandler`/`FamilyChallengeHandler`/`BotRestartHandler`, undokumentierte Nicht-Integration)

**Status:** CLOSED (ARCH-030)

**Priorität:** war P3

ARCH-026-Audit: anders als `StatistikHandler`/`FamilyStatsHandler` (dokumentierter, bewusster Verzicht) haben diese drei weder `error_handler`-Injection noch einen Docstring-/Findings-Hinweis auf einen bewussten Verzicht. Ursprünglich als "kein Coverage-Loch" eingestuft (zentraler `RichMenuSystem.handle_callback()`-Catch-All greift für alle Callback-Pfade). ARCH-030-Verifikation deckte einen echten, bisher unentdeckten Zusatzfund auf: `FamilyChatHandler.process_pending_message()`s Pro-Empfänger-`except`-Block (Broadcast-Schleife) loggt nur lokal und wird über `RichMenuHandler.handle_text_message()` aufgerufen — diese Methode hat (anders als `handle_callback()`) KEINEN zentralen Catch-All; eine fehlgeschlagene Zustellung erreichte dadurch nie irgendeine `EnhancedErrorHandler`-Instanz — strukturell identisch zum in ARCH-028 behobenen `FamilyChallengeScheduler._broadcast()`-Fall. Fix: `FamilyChatHandler` erhält `error_handler`-Injection (analog `NavidromeMenuHandler`), der Broadcast-`except`-Block meldet zusätzlich zentral (`handle_exception()`, kein `update` für den jeweiligen Empfänger verfügbar). `FamilyChallengeHandler`/`BotRestartHandler` haben dagegen 0 lokale `except`-Blöcke (repoweit verifiziert) — dort echt nichts zu integrieren; beide erhalten stattdessen einen dokumentierten Verzicht im Klassen-Docstring (analog `StatistikHandler`), keine Codeänderung.

**Quelle:** `docs/archive/arch/MusicBot_ARCH-030_Error_Handler_F7_Closure.md`

<a id="f-147"></a>
### F-147

**ID:** F8 (`handlers/enhanced_error_handler.py`, doppelte `start_session()`/`end_session()`-Aufrufe)

**Status:** CLOSED (ARCH-029)

**Priorität:** war P3

ARCH-026-Audit: jeder High-Level-Entry-Point (`handle_telegram_error`/`handle_command_error`/`handle_callback_error`) sowie beide Decorators riefen `debug_tracker.start_session()`/`end_session()` selbst auf UND übergaben denselben `session_id` an `handle_exception()`, das intern erneut `start_/end_session()` aufrief — überschrieb den entry-point-spezifischen Debug-Kontext. Fix: `handle_exception()` erhält `manage_session: bool = True` (Default, unverändert für alle bestehenden Direktaufrufer aus ARCH-028); die 3 Entry-Points haben keinen eigenen Session-Vorlauf mehr (`handle_exception()` alleiniger Besitzer, übernimmt jetzt den vollen `context`-Dict statt nur dessen Keys — echte Verbesserung ggü. dem vorher dokumentierten Kontextverlust); die 2 Decoratoren übergeben `manage_session=False` (besitzen die Session weiterhin selbst, auch für ihren Erfolgspfad). Zusatzfund beim Testen: im `asyncio.create_task()`-Zweig von `handle_sync_exceptions()` (bereits laufender Loop) kehrte die Kontrolle vor Task-Start zum synchronen `finally` zurück — ein sofortiges `end_session()` hätte die Session vorzeitig geschlossen und `DebugTracker.log_step()`s Auto-Create-Fallback zu einer zweiten, kontextlosen Session gezwungen; behoben über `task.add_done_callback(...)` (etabliertes Muster wie `_log_background_download_task_exception()`, ARCH-028/F4).

**Quelle:** `docs/archive/arch/MusicBot_ARCH-029_Error_Handler_F8_F12_Closure.md`

<a id="f-148"></a>
### F-148

**ID:** F9 (`handlers/enhanced_error_handler.py::EnhancedErrorHandler.handle_error`, Kompatibilitäts-Wrapper)

**Status:** CLOSED (ARCH-029)

**Priorität:** war P3

ARCH-026-Audit: `handle_error()` hatte 0 Aufrufer außerhalb der eigenen Definition. Finaler Usage-Check (repoweit, inkl. Tests/Docs/Reflection) bestätigte dies erneut — vollständig entfernt, keine Ersatz-API eingeführt. Die spezialisierten Entry-Points (`handle_telegram_error`/`handle_command_error`/`handle_callback_error`/`handle_exception`) bleiben unverändert die einzigen Einstiegspunkte.

**Quelle:** `docs/archive/arch/MusicBot_ARCH-029_Error_Handler_F8_F12_Closure.md`

<a id="f-149"></a>
### F-149

**ID:** F10 (`handlers/enhanced_error_handler.py::EnhancedErrorHandler.export_debug_session`, externe DebugTracker-API)

**Status:** CLOSED (ARCH-029)

**Priorität:** war P3

ARCH-026-Audit: `export_debug_session()`/direkte externe `.debug_tracker.*`-Nutzung hatten 0 produktive Verwendungen (nur das Dokumentationsbeispiel 5 am Dateiende). Finaler Usage-Check bestätigte dies erneut — `export_debug_session()` entfernt, das veraltete Dokumentationsbeispiel durch einen Hinweis ersetzt, dass `DebugTracker` ein interner Mechanismus ohne externe Aufrufer ist (konsistent mit ARCH-027 Abschnitt 10). `DebugTracker` selbst bleibt unverändert als interne Implementierungsstruktur bestehen — keine neue öffentliche Debug-API.

**Quelle:** `docs/archive/arch/MusicBot_ARCH-029_Error_Handler_F8_F12_Closure.md`

<a id="f-150"></a>
### F-150

**ID:** F11 (`handlers/enhanced_error_handler.py::ExceptionMonitor.categorize_exception`, `OSError` in zwei Kategorien)

**Status:** CLOSED (2026-09-14, Re-Evaluation der akzeptierten Risiken)

**Priorität:** P3

ARCH-026-Audit fand ursprünglich nur `OSError` doppelt (`file_system`+`network`). Re-Evaluation deckte zwei weitere, bisher unbemerkte Duplikate auf: `PermissionError` (`file_system`+`authentication`) und `ValueError`/`KeyError` (`parsing`+`data`) — `categorize_exception()` gibt immer den ersten Dict-Treffer zurück (Iterationsreihenfolge = Einfügereihenfolge), die jeweils später gelistete Kategorie war für den doppelten Typ dadurch permanent unerreichbar. Am schwersten: `authentication` (einziger Eintrag `PermissionError`) konnte dadurch NIE zurückgegeben werden — nicht nur „Recovery-Nachrichtentext" wie ursprünglich angenommen, `category` steuert in `_attempt_recovery()` (Zeile ~730) auch die tatsächliche Recovery-Strategie-Auswahl (aktuell ohne Funktionsauswirkung, da für `authentication`/`data` nie eine Strategie registriert war). Fix: alle unerreichbaren Duplikate entfernt (`network` verliert `OSError`, `authentication` komplett entfernt statt als toter Platzhalter, `data` verliert `ValueError`/`KeyError`) — reine Bereinigung, kein Typ liefert ein anderes Ergebnis als vorher (Regressionstests). Separat, bewusst NICHT mitgefixt (eigener, größerer Scope): `ConnectionError`/`TimeoutError` erben in Python von `OSError` und werden dadurch von `file_system` abgefangen, bevor `network` geprüft wird — bereits vor dieser Phase characterisiert und bewusst nicht behoben, siehe neue Zeile unten.

**Quelle:** `docs/archive/arch/MusicBot_ARCH-026_Error_Handler_Integration_Audit.md`, `tests/test_enhanced_error_handler.py::TestExceptionMonitor`

<a id="f-151"></a>
### F-151

**ID:** — (`handlers/enhanced_error_handler.py::ExceptionMonitor.categorize_exception`, `network`-Kategorie für `ConnectionError`/`TimeoutError` faktisch unerreichbar)

**Status:** CLOSED (ARCH-029)

**Priorität:** war P3

Bei der F11-Re-Evaluation (2026-09-14) zunächst formal nachgezogen als bewusst zurückgestellter Punkt (Verhalten durch einen Characterization-Test gepinnt: `ConnectionError`/`TimeoutError` erben von `OSError`; `file_system`, listet `OSError` explizit und steht im Dict vor `network`, fing beide immer zuerst ab). ARCH-029 hat dies doch behoben (der ursprünglich vermutete größere Blast-Radius blieb aus): `categorize_exception()` wählt jetzt nicht mehr den ersten Dict-Treffer, sondern deterministisch den spezifischsten (unter allen Treffern denjenigen, der kein anderer Treffer als echte Unterklasse hat) — unabhängig von der Dict-Reihenfolge. `ConnectionError`/`TimeoutError` → `network`; generischer `OSError` sowie `FileNotFoundError`/`PermissionError`/`IsADirectoryError` bleiben unverändert `file_system`. Keine Kategorie umbenannt, keine Recovery-Strategie-Zuordnung verändert.

**Quelle:** `docs/archive/arch/MusicBot_ARCH-029_Error_Handler_F8_F12_Closure.md`, `tests/test_enhanced_error_handler.py::TestExceptionMonitor::test_connection_error_and_timeout_error_categorized_as_network`

<a id="f-152"></a>
### F-152

**ID:** F12 (`handlers/enhanced_error_handler.py::_extract_update_info`/`_build_full_context`/`_log_exception_details`, personenbezogene Daten im Log)

**Status:** CLOSED (ARCH-029)

**Priorität:** war P3

ARCH-026-Audit: User-ID/Username/First-Name/Language-Code, Chat-ID/-Titel, Message-Text-Preview (100 Zeichen), Callback-Data sowie Stack-Frame-`locals_keys` (nur Variablennamen) werden von `_extract_update_info()`/`_build_full_context()` gesammelt. ARCH-029-Analyse: tatsächlich über den Standard-Logger ausgegeben wird davon nur der `user`- und `message`-Block in `_log_exception_details()` (First-Name/Username/User-ID, Message-ID/Text-Preview) — `chat_id`/`chat_title`/`locals_keys` landen zwar in `full_context`, erreichen aber nirgends direkt den Logger (nur in-memory in `exception_history`, admin-seitig nur als Boolean sichtbar), daher unverändert gelassen (kein Logging-Pfad). Fix: `user`-/`message`-Block in `_log_exception_details()` hinter den bereits vorhandenen `self.debug_mode`-Schalter gestaffelt (dieselbe Unterscheidung wie die bereits vorhandene `CALL STACK`-Sektion) — Production loggt nur `user_id`/`message_id`, Debug-Modus bleibt unverändert vollständig. `callback_data` bleibt in beiden Modi sichtbar (bot-interne IDs, keine PII, für Diagnose essenziell — keine übertriebene Redaction). `_extract_update_info()`/`_build_full_context()` selbst unverändert gelassen.

**Quelle:** `docs/archive/arch/MusicBot_ARCH-029_Error_Handler_F8_F12_Closure.md`

<a id="f-153"></a>
### F-153

**ID:** NAV-F1 (`handlers/navidrome_menu_handler.py`, tote „Zurück"-Navigation)

**Status:** CLOSED (2026-09-13)

**Priorität:** P0

Navidrome-Menu-System-Audit fand: alle 12 „🔙 Zurück"/„❌ Abbrechen"-Buttons im gesamten Navidrome-Bereich nutzten `callback_data="menu_navidrome"`/`"menu_main"` (Unterstrich) statt des seit ARCH-021 verbindlichen `"menu:<id>"`-Formats — weder als PTB-`CallbackQueryHandler`-Pattern registriert noch von `RichMenuSystem.handle_callback()` geroutet, jeder Klick verpuffte stillschweigend. Fix: auf `"menu:navidrome"`/`"menu:main"` umgestellt (bestehende, unveränderte Menu-IDs, kein neuer Callback-Präfix).

**Quelle:** `docs/telegram/NAVIDROME_MENU.md`

<a id="f-154"></a>
### F-154

**ID:** NAV-F2 (`handlers/menu/actions/navidrome.py::handle_navidrome_callback`, Genre-„weitere anzeigen"-Fehlroutung)

**Status:** CLOSED (2026-09-13)

**Priorität:** P0

`nav_genre_songs_all_<name>` ("➕ N weitere anzeigen") wurde vom generischen `nav_genre_`-Präfix-Zweig abgefangen, lieferte einen korrupten Genre-Namen (`"songs_all_<name>"`) an `handle_genre_detail()`. Fix: eigener Zweig für `nav_genre_songs_all_` VOR dem generischen `nav_genre_`-Check (zeigt bewusst denselben STUB-Platzhaltertext wie die übrigen noch nicht implementierten Navidrome-Funktionen, keine neue Feature-Umsetzung).

**Quelle:** `docs/telegram/NAVIDROME_MENU.md`

<a id="f-155"></a>
### F-155

**ID:** NAV-F10 (`handlers/mugge_statistik_handler.py::handle_last_played`, ARCH-029-Nachtrag)

**Status:** CLOSED (2026-09-13)

**Priorität:** P1

`handle_last_played()` (erreicht über `nav_recent` im Navidrome-Menü) hatte kein `reply_markup` — in der ARCH-029-Phase („Menu Navigation Continuity") übersehen, da über `nav_recent`, nicht über eine `stats_*`-ID erreichbar. Fix: `reply_markup` additiv nachgezogen, ARCH-029-Muster wiederverwendet (`RichMenuSystem.get_result_navigation("nav_recent")` → `actions/navidrome.py::handle_recent()` → `handle_last_played(reply_markup=...)`).

**Quelle:** `docs/telegram/NAVIDROME_MENU.md`

<a id="f-156"></a>
### F-156

**ID:** NAV-F6 (`handlers/navidrome_menu_handler.py::handle_reconnect`)

**Status:** CLOSED (2026-09-13)

**Priorität:** P1

`handle_reconnect()` („🔄 Erneut versuchen") prüfte nie den echten `NavidromeAPI.check_connection()` (`ping`), nur die lokale Config-Präsenz — meldete dadurch auch bei nicht erreichbarem Server Erfolg. Fix: echter `await NavidromeAPI.check_connection()`-Aufruf vor der Erfolgsmeldung; `connection_status` wird bei fehlgeschlagenem Ping zurückgesetzt. Der schnelle lokale Vorab-Check vor den übrigen 8 Browse-/Such-Methoden bleibt bewusst unverändert (kein `ping` vor jedem Klick).

**Quelle:** `docs/telegram/NAVIDROME_MENU.md`

<a id="f-157"></a>
### F-157

**ID:** NAV-F9 (`handlers/navidrome_menu_handler.py::handle_album_detail`/`handle_song_detail`)

**Status:** CLOSED (2026-09-13)

**Priorität:** P1

`nav_album_<id>`/`nav_song_<id>` waren vollständig STUB, obwohl an 6 Stellen im Code bereits verlinkt (Browse/Artist-Detail/Genre-Detail/Favoriten/Suche). Fix: `getAlbum`/`getSong` via `make_request` implementiert, analog zu `handle_artist_detail()`/`handle_genre_detail()`; Tracklist bewusst auf 25 Songs gedeckelt (keine neue Pagination-Button-Fehlerquelle).

**Quelle:** `docs/telegram/NAVIDROME_MENU.md`

<a id="f-158"></a>
### F-158

**ID:** NAV-F11 (`handlers/menu/actions/navidrome.py::handle_navidrome_callback`, entdeckt bei NAV-F9)

**Status:** CLOSED (2026-09-13)

**Priorität:** P0

`nav_artist_albums_all_<id>` (Button „➕ N weitere Alben" in `handle_artist_detail()`) wurde vom generischen `nav_artist_`-Präfix-Zweig fehlerhaft abgefangen, lieferte korrupten Parameter an `handle_artist_detail()` — derselbe Bug-Typ wie NAV-F2. Fix: eigener Zweig vor dem generischen Check.

**Quelle:** `docs/telegram/NAVIDROME_MENU.md`

<a id="f-159"></a>
### F-159

**ID:** NAV-F3 (`handlers/navidrome_menu_handler.py::handle_stats`)

**Status:** CLOSED (2026-09-13)

**Priorität:** P2

`handle_stats()` (getIndexes-basiert) war vollständig unerreichbar (kein Menüpunkt zeigte darauf; `nav_link_stats` verlinkt korrekt auf die Personal-Statistics-Domain) — toter Code inkl. eigenem Test für den unerreichbaren Pfad. Fix: Methode + zugehöriger Test (`test_stats_routes_through_error_handler_when_set`) vollständig entfernt, triple-grep-verifiziert (keine Aufrufer in `handlers/`, `handlers/menu/`, `tests/`), stale Doku-/Kommentar-Referenzen bereinigt.

**Quelle:** `docs/telegram/NAVIDROME_MENU.md`

<a id="f-160"></a>
### F-160

**ID:** NAV-F4 (`handlers/menu/definitions.py`/`handlers/menu/rich_menu_system.py`/`handlers/menu/actions/navidrome.py`, Playlist-Menü-Duplikat)

**Status:** CLOSED (2026-09-13)

**Priorität:** P1

`nav_browse_playlists` (unter „Durchsuchen", STUB) und `nav_playlists` („Meine Playlists", Top-Level, real) zeigten dasselbe Konzept doppelt an. Nutzer-Entscheidung: `nav_playlists` bleibt, `nav_browse_playlists` entfernt. Fix: MenuItem in `definitions.py`, Wrapper `_handle_navidrome_browse_playlists()` in `rich_menu_system.py` sowie Action-Funktion `handle_browse_playlists()` in `actions/navidrome.py` vollständig entfernt, zugehöriger toter Test entfernt.

**Quelle:** `docs/telegram/NAVIDROME_MENU.md`

<a id="f-161"></a>
### F-161

**ID:** NAV-F5 (`handlers/navidrome_menu_handler.py::handle_playlist_detail`, `handlers/menu/actions/navidrome.py::handle_navidrome_callback`)

**Status:** CLOSED (2026-09-13)

**Priorität:** P1

`nav_playlist_<id>`-Buttons wurden in `handle_my_playlists()` erzeugt, aber es existierte kein Dispatcher-Zweig dafür (fiel auf generisches „Funktion nicht implementiert"). Fix: `handle_playlist_detail()` implementiert (`getPlaylist` via `make_request`, analog zu `handle_album_detail()`, Tracklist auf 25 Songs gedeckelt); Dispatcher-Zweig `nav_playlist_` ergänzt — kollisionsfrei zu `nav_playlists` (läuft über das separate `menu:nav_playlists`-Format, erreicht diesen Präfix-Dispatcher nie), per Regressionstest abgesichert.

**Quelle:** `docs/telegram/NAVIDROME_MENU.md`

<a id="f-162"></a>
### F-162

**ID:** NAV-F7 (`handlers/navidrome_menu_handler.py::_process_genre_search_query`)

**Status:** CLOSED (2026-09-13)

**Priorität:** P3

`nav_search_genres` war ein STUB. Fix: eigener `search_type="genres"`-Pfad in `handle_search()`/`process_search_query()` — case-insensitiver Teilstring-Filter über die bereits von `handle_browse_genres()` genutzte `getGenres()`-Liste (Subsonic hat keine dedizierte Genre-Such-API, keine neue Pipeline), Treffer als `nav_genre_<name>`-Buttons.

**Quelle:** `docs/telegram/NAVIDROME_MENU.md`

<a id="f-163"></a>
### F-163

**ID:** NAV-F8 (`services/statistik/statistics_calculator.py::generate_genre_stats`, `handlers/mugge_statistik_handler.py::handle_genre_stats`)

**Status:** CLOSED (2026-09-13)

**Priorität:** P3

`nav_genre_stats` war ein STUB. Nutzer-Vorgabe: einfache Top-10-Genre-Statistik nach Plays, bestehendes Statistics-/Scrobble-System wiederverwenden, keine neue Pipeline; strukturiertes Navidrome-`"genres"`-Feld (`[{"name": "Hip Hop"}, ...]`) ist die bevorzugte Datenquelle, NICHT ausschließlich das einfache `"genre"`-Feld. Befund vorab: der Wiedergabeverlauf erfasste bisher gar kein Genre-Feld pro Play (dokumentierter TODO in `generate_timeline_stats()`) — die bereits vorhandene `genre_distribution` in `handle_library_overview()` ist eine andere Datenquelle (Library-Datei-Anzahl, kein Hörverhalten). Nutzer-Entscheidung: `PlayHistoryPoller` additiv um `"genres"` (strukturierte Liste) UND `"genre"` (einfacher String, bleibt für andere Consumer erhalten) pro Play erweitert. Nachtrag: `NavidromeAPI.get_now_playing()` verwarf beide Felder bisher komplett (Adapter reichte nur `title`/`artist`/`album`/`id` durch) — ohne diesen zusätzlichen Fix wäre die Erfassung im Poller nie befüllt worden, unabhängig vom Poller-Code selbst. Fix: `StatisticsCalculator.generate_genre_stats()` (All-Time Top-10 nach Plays, reine Wiederverwendung von `_parse_history_entries()`/`self.repository`) zählt jedes einem Track zugeordnete Genre einmal (Multi-Genre-Track → Summe der Genre-Counts kann `total_plays_with_genre` übersteigen, analog `top_artists_split`), Duplikate innerhalb desselben Plays werden dedupliziert (Set), + `StatistikService`-Delegator + `StatistikHandler.handle_genre_stats()`; Dispatcher delegiert analog zu `nav_recent`/`handle_recent()`. Ältere Verlaufseinträge ohne `"genres"` werden stillschweigend übersprungen (keine „Unbekannt"-Sammelkategorie, keine rückwirkende Rekonstruktion aus Datei-Tags/Library), laufen über die bestehende Retention aus.

**Quelle:** `docs/telegram/NAVIDROME_MENU.md`

<a id="f-164"></a>
### F-164

**ID:** NAV-F12 (`handlers/menu/actions/navidrome.py::handle_navidrome_callback`, entdeckt bei NAV-F8)

**Status:** CLOSED (2026-09-13)

**Priorität:** P0

`nav_genre_stats` wurde vom generischen `nav_genre_`-Präfix-Zweig fehlerhaft abgefangen (startet ebenfalls mit `"nav_genre_"`), lieferte `handle_genre_detail(..., "stats")` statt den `nav_genre_stats`-Zweig zu erreichen — derselbe Bug-Typ wie NAV-F2/NAV-F11, bisher unbemerkt, da der STUB-Zweig ebenfalls nie erreicht wurde. Entdeckt per Regressionstest beim Implementieren von NAV-F8. Fix: eigener Zweig vor dem generischen `nav_genre_`-Check.

**Quelle:** `docs/telegram/NAVIDROME_MENU.md`

<a id="f-165"></a>
### F-165

**ID:** NAV-F13 (`handlers/navidrome_menu_handler.py::handle_genre_detail`)

**Status:** CLOSED (2026-09-13)

**Priorität:** P0

Live-Fund aus den Produktionslogs des Nutzers: `handle_genre_detail()` sendete den statischen Text `"(erste 10 angezeigt)"` unescaped in einer `parse_mode="MarkdownV2"`-Nachricht — Telegram lehnte dadurch JEDEN erfolgreichen Genre-Lookup mit gefundenen Songs mit `"Can't parse entities: character '(' is reserved and must be escaped"` ab (reproduzierbar bei jedem Genre, nicht auf ein bestimmtes beschränkt). Anders als BUG-007/NAV-F1-artige Findings kein dynamischer Escaping-Bug, sondern ein statischer String-Literal-Fehler. Fix: `\\(erste 10 angezeigt\\)`.

**Quelle:** `docs/telegram/NAVIDROME_MENU.md`

<a id="f-166"></a>
### F-166

**ID:** NAV-F14 (`handlers/navidrome_menu_handler.py::handle_browse_genres`)

**Status:** CLOSED (2026-09-13)

**Priorität:** P3

Entdeckt beim Schreiben von Characterization-Tests für die Architecture-Refactoring-Audit-Migrationsstufe 3 (Browse-Rendering-Extraktion). Zwei zusammenhängende Bugs: (1) bei nicht-numerischem `songCount` (z. B. `"n/a"`) fing der Sortier-`try/except` die Konvertierung zwar ab und fiel auf alphabetische Sortierung zurück, aber die anschließende Anzeige-Schleife nutzte denselben rohen, nicht konvertierten `song_count`-Wert direkt in `if song_count > 0:` — das crashte mit `TypeError`, landete im äußeren Exception-Handler und zeigte die generische Fehlermeldung statt einer Genre-Liste. (2) Der Sortier-Fallback sortierte nach `x.get("name", "")` statt nach dem tatsächlich für die Anzeige genutzten `x.get("value")`-Feld (das reale Subsonic-Feld). Fix: `songCount` wird jetzt EINMALIG vor Sortierung und Anzeige sicher zu `int` normalisiert (fehlerhafte Werte → 0, mit Warn-Log), Sortierung erfolgt über `(-songCount, name.lower())` mit demselben `value`-bevorzugenden Namensfeld wie die Anzeige — behebt beide Bugs in einem Schritt, kein Crash mehr, fehlerhafte Einträge landen sortiert am Listenende statt in willkürlicher Reihenfolge.

**Quelle:** `docs/telegram/NAVIDROME_MENU.md`, `docs/audits/NAVIDROME_MENU_HANDLER_REFACTORING_MIGRATION_PLAN_2026-09-13.md`

<a id="f-167"></a>
### F-167

**ID:** NAV-F15 (`handlers/navidrome_renderer.py::render_playlist_detail`)

**Status:** CLOSED (2026-09-13)

**Priorität:** P0

Gefunden und behoben vom Nutzer selbst: der Tracklist-Overflow-Hinweis (`"_+N weitere Songs nicht angezeigt_"`, bei Playlists mit >25 Songs) enthielt ein rohes `+` in einer `parse_mode="MarkdownV2"`-Nachricht — `+` ist ein reserviertes MarkdownV2-Zeichen, Telegram lehnt die Nachricht mit `BadRequest` ab. Dieselbe Bug-Klasse wie NAV-F13 (statischer String-Literal-Bug, kein dynamischer Escaping-Bug). Fix: `+` entfernt (reines Stilmittel ohne inhaltliche Bedeutung). Regressionstest: `tests/test_navidrome_renderer.py::TestNavF15RegressionPlaylistOverflowNoRawPlus`.

**Quelle:** `handlers/navidrome_renderer.py`

<a id="f-168"></a>
### F-168

**ID:** NAV-F16 (`handlers/navidrome_renderer.py::render_album_detail`)

**Status:** CLOSED (2026-09-13)

**Priorität:** P0

Derselbe Bug wie NAV-F15 (rohes `+` im Tracklist-Overflow-Hinweis, `"_+N weitere Songs nicht angezeigt_"`), in `render_album_detail()` (bei Alben mit >25 Songs). Fix: `+` entfernt (reines Stilmittel), identisch zu NAV-F15. `TestRenderAlbumDetail::test_tracklist_capped_at_25_songs` (bis dahin bewusste Charakterisierung des fehlerhaften Verhaltens) sowie neuer dedizierter Regressionstest `TestNavF16RegressionAlbumOverflowNoRawPlus` aktualisiert.

**Quelle:** `handlers/navidrome_renderer.py`

<a id="f-169"></a>
### F-169

**ID:** NAV-F17 (`handlers/navidrome_menu_handler.py`, Discovery-Erweiterung)

**Status:** CLOSED (2026-09-14)

**Priorität:** P2

Auf Nutzerwunsch umgesetzt: neues Menü „🎵 Entdecken" (`nav_discover`-MenuItem als Einstieg). Zwei Design-Entscheidungen vom Nutzer getroffen, weichen bewusst vom ursprünglichen Zielmenü-Vorschlag ab: (1) „🔥 Top Songs je Künstler" (`getTopSongs`) ist kein eigener Menüpunkt im Entdecken-Menü, sondern ein neuer Button in `render_artist_detail()` — der Artist-Name ist dort bereits bekannt, kein neuer Freitext-Workflow nötig. (2) „🎲 Zufällige Songs" (`getRandomSongs`)/„🆕 Neue Alben" (`getAlbumList2 type=newest`) sind reine Inline-Buttons innerhalb der Entdecken-Nachricht, kein eigenes MenuItem je Option (analog NAV-F7/F8). Neuer Dispatcher-Zweig `nav_artist_topsongs_` MUSS vor dem generischen `nav_artist_`-Präfix-Check stehen (derselbe Bug-Typ wie NAV-F2/F11/F8, per Regressionstest abgesichert).

**Quelle:** `docs/telegram/NAVIDROME_MENU.md`

<a id="f-170"></a>
### F-170

**ID:** NAV-F18 (`handlers/navidrome_menu_handler.py`, Playlist-CRUD)

**Status:** CLOSED (2026-09-14)

**Priorität:** P2

Auf Nutzerwunsch umgesetzt, bewusst reduzierter Zuschnitt (Nutzerentscheidung): Erstellung nur mit Name (leere Playlist, kein Song-Auswahl-Schritt — bräuchte einen im Bot aktuell nirgends vorhandenen Mehrfachauswahl-Song-Picker, eigener Folge-Scope), Umbenennung, Löschung mit Bestätigungsdialog (analog `UserManagementHandler.delete_user_confirm()`). `handle_my_playlists()`s früher Return bei leerer Liste entfernt (der „➕ Neue Playlist"-Button muss auch dort erscheinen). Vier neue Dispatcher-Zweige (`nav_playlist_create_prompt`/`_rename_`/`_delete_confirm_`/`_delete_execute_`) MÜSSEN vor dem generischen `nav_playlist_`-Präfix-Check stehen — derselbe Bug-Typ wie NAV-F2/F11/F17, per Regressionstest abgesichert. Freitext-Workflows (Name-Eingabe) über dasselbe `browse_states`-Flag-Muster wie die bestehende Suche.

**Quelle:** `docs/telegram/NAVIDROME_MENU.md`

<a id="f-171"></a>
### F-171

**ID:** PMA-F1 (`handlers/admin/user_management_handler.py::show_user_detail`/`show_user_management_menu`)

**Status:** CLOSED (2026-09-14)

**Priorität:** P1

Parse-Mode-Audit: `navidrome_user` ist admin-eingegebener Freitext und wurde unescaped in `parse_mode="Markdown"`-Texten gerendert — ein unpaariges Legacy-Markdown-Sonderzeichen (`_ * \` [`, z. B. „john_doe") ließ Telegram mit „Can't parse entities" ablehnen (dieselbe Fehlerklasse wie NAV-F13/F14). Neben der im Audit benannten Detailansicht (`show_user_detail`) betraf dies zusätzlich, im Audit nicht benannt, die Listenansicht `show_user_management_menu()`. Fix: beide Stellen escapen jetzt über den wiederverwendeten `enhanced_status_handler._escape_markdown()` (Legacy-v1-Zeichensatz) statt einer dritten unabhängigen Neu-Definition. Korrektur gegenüber der ursprünglichen Audit-Vermutung: `process_new_navidrome_user`/`process_edit_navidrome_user` senden bereits ohne `parse_mode` (Plain-Text) und waren nie tatsächlich betroffen.

**Quelle:** `docs/audits/PARSE_MODE_AUDIT_2026-09-13.md`

<a id="f-172"></a>
### F-172

**ID:** PMA-F2 (`handlers/enhanced_error_handler.py::_reply_or_edit`/`handle_recent_errors_command`)

**Status:** CLOSED (2026-09-14)

**Priorität:** P1

Parse-Mode-Audit: `_reply_or_edit()` hatte `parse_mode: str = "Markdown"` als Default — alle vier `error_msg = f"...: {e}"`-Aufrufer (roher, unkontrollierter Exception-Text, z. B. Dateipfade) erbten diesen Default ungewollt und ließen die Fehleranzeige selbst an einem einzelnen `_`/`` ` ``/`[` im Exception-Text abstürzen. Fix: Default auf `None` (Plain-Text) geändert, analog zur bewussten Entscheidung in `handlers/menu/actions/download.py`; Aufrufer mit explizitem `parse_mode="Markdown"` (statischer, kontrollierter Text) bleiben unverändert. Zusatzfund beim Implementieren: `handle_recent_errors_command()` embeddet `message_preview` (echter Exception-Text-Ausschnitt) trotz explizitem `parse_mode="Markdown"` unescaped — vom Default-Fix allein nicht abgedeckt, separat mit demselben `_escape_markdown()`-Helper gefixt.

**Quelle:** `docs/audits/PARSE_MODE_AUDIT_2026-09-13.md`

<a id="f-173"></a>
### F-173

**ID:** — (`utils/lyrics_cache.py::store()`, `services/statistik/play_history_repository.py::save()`, keine atomare Persistenz)

**Status:** CLOSED (2026-09-27, Branch `fix/findings-17-atomic-persistence`)

**Priorität:** war P2

INV-02-Verletzung, ursprünglich in `docs/archive/MusicBot_ARCHITECTURE_EVOLUTION.md` (Abschnitt 26/29) dokumentiert, 2026-09-15 wiederentdeckt. **Fix:** beide Pfade schreiben jetzt über eine lokale `_write_json_atomic()`-Staticmethod (write-tmp + `Path.replace()`, Muster wie `MetadataCache.store()`/`DownloadHistory._write_json_atomic()`). Temp-Datei als versteckter Sibling `.<name>.tmp_<uuid4>` im selben Verzeichnis (gleiches Dateisystem → `replace()` atomar; uuid statt ms-Zeitstempel gegen Kollision paralleler Writes; kein `mkstemp`, da dessen 0600-Rechte auf die Zieldatei übergehen würden). Der Name matcht weder `LyricsCache.cleanup()`s `*.json`-Glob noch `play_history_*.json`. Bei jedem Fehler (inkl. `BaseException`) wird die Temp-Datei entfernt, die alte Zieldatei bleibt unverändert. Fehlervertrag unverändert: `LyricsCache.store()` loggt jede Exception; `PlayHistoryRepository.save()` loggt `OSError` und reicht andere Exceptions weiter (jetzt ohne die Zieldatei abzuschneiden). Die Corrupt-Recovery in `load()` bleibt als zweite Verteidigungslinie bestehen. Parent-Verzeichnis-Erzeugung unverändert (`LyricsCache.__init__` bzw. `StatistikService.__init__`). **Bewusst nicht:** kein `fsync()` — abgesichert wird Prozessabbruch/Neustart, nicht Stromausfall; kein anderer Atomic-Writer im Projekt nutzt fsync. Kein Sweep verwaister Temp-Dateien (entstehen nur bei SIGKILL genau im Schreibfenster, werden von keinem Leser erfasst — gleiche Haltung wie alle übrigen Atomic-Writer). Kein gemeinsames Shared-Util (utils→services-Import wäre Schichtverletzung; Konsolidierung der ~10 lokalen Varianten wäre ein eigener Refactor).

**Quelle:** `utils/lyrics_cache.py::_write_json_atomic()`, `services/statistik/play_history_repository.py::_write_json_atomic()`, `tests/test_atomic_persistence_finding17.py` (12 Tests, 4 davon schlagen am ungefixten Stand fehl)

<a id="f-174"></a>
### F-174

**ID:** — (`docs/adr/0001-library-maintenance-actions-not-finding-driven.md`, `docs/adr/0002-consolidate-repair-script-boilerplate.md`, veraltete Status-Header)

**Status:** CLOSED (2026-09-27, Branch `docs/findings-consistency-audit`)

**Priorität:** war P3

Beide ADR-Frontmatter sagen weiterhin `status: PROPOSED … noch nicht implementiert`, obwohl die dort beschriebenen Entscheidungen vollständig umgesetzt sind: ADR-0001 (Library-Maintenance-Actions als eigener Flow) über ARCH-032 (`services/library_repair/{artist,genre,maintenance_service,library_artists}.py`, `handlers/library_maintenance_handler.py`); ADR-0002 (Safety-/Backup-/Verify-Konsolidierung) ebenfalls über ARCH-032 (`safety_check()`/`_sha256()`/`_audio_essence_md5()`/`tags_fingerprint()` bereits zentral in `services/library_repair/executor.py`, code-seitig verifiziert). Reine Status-Header-Korrektur auf `IMPLEMENTED (ARCH-032, 2026-09-14)`, analog zu ADR-0003/0004 — keine inhaltliche Änderung nötig. **Geschlossen:** Implementierung erneut gegen den Code verifiziert (`apply_artist_casing()`/`apply_legacy_genre_cleanup()`/`apply_set_genre()` in `executor.py` nutzen die gemeinsamen Safety-/Verify-Helfer, Scripts in `c6e0a42` entfernt, Maintenance-Flow in `services/library_repair/{artist,genre,library_artists,maintenance_service}.py`); beide Header auf `IMPLEMENTED (ARCH-032 Phase 3, 2026-09-14)` gesetzt (Konvention wie ADR-0004) plus kurzer Abschnitt „Implementierungsstatus". ADR-0002 verweist dabei ausdrücklich darauf, dass die L1-Nutzung von `tags_fingerprint()` NICHT Teil der Umsetzung ist (bleibt ARCH-031-Follow-up F2).

**Quelle:** `docs/adr/0001-library-maintenance-actions-not-finding-driven.md`, `docs/adr/0002-consolidate-repair-script-boilerplate.md`

<a id="f-175"></a>
### F-175

**ID:** — (`config.py::DOWNLOAD_RETRY_COUNT`/`DOWNLOAD_RETRY_DELAY`, totes Config)

**Status:** OPEN (DEFER, 2026-09-15)

**Priorität:** P3

Bereits in `docs/audits/SERVICES_ARCHITECTURE_AUDIT_2026-09-01.md` und `docs/audits/DL_RETRY_CLASSIFICATION_2026-09-01.md` als „ungeklärt, ob tatsächlich als `max_retries`-Quelle genutzt" dokumentiert, aber nie final entschieden und nie in dieses Register übernommen. Code-Verifikation (2026-09-15): beide Werte werden repoweit außerhalb von `config.py` selbst nirgends referenziert; `enhanced_download_with_retry()` nutzt ausschließlich seinen eigenen Funktions-Default `max_retries=3`. Analog zum bereits entfernten AE-05 (`DOWNLOAD_TIMEOUT`/`YTDL_BASE_OPTIONS`) vermutlich sicher entfernbar — noch keine Nutzerentscheidung „verdrahten oder entfernen" eingeholt.

**Quelle:** `docs/audits/SERVICES_ARCHITECTURE_AUDIT_2026-09-01.md`, `docs/audits/DL_RETRY_CLASSIFICATION_2026-09-01.md`, `config.py:364-365`

<a id="f-176"></a>
### F-176

**ID:** — (Music DNA v1, bewusst zurückgestellte Dimensionen)

**Status:** OPEN (DEFER, 2026-09-15)

**Priorität:** P3

Bei der Chat-Charakterisierung vor der Implementierung von `StatisticsCalculator.generate_music_dna()` identifiziert und bewusst nicht in v1 aufgenommen: (1) Erscheinungsjahr/-jahrzehnt — Play-History speichert nur den Play-Zeitpunkt, kein Erscheinungsjahr; bräuchte einen zusätzlichen Metadaten-Join pro Track. (2) Skip-Verhalten — `PlayHistoryPoller` erkennt nur „läuft gerade" per Intervall-Polling, kein Start-/Skip-/Ende-Ereignis; mit dem aktuellen Datenmodell nicht messbar, ohne das Polling-Modell selbst zu ändern. (3) Favoriten-Abgleich (Navidrome `getStarred2`) — `StatisticsCalculator` macht bewusst keinen externen API-Zugriff, und `getStarred2` läuft ohnehin nur gegen den EINEN in `Config.NAVIDROME_USER` hinterlegten Account, nicht pro `navidrome_username` (mehrere Play-History-User via Family Hub) — ein Abgleich pro Person wäre damit nicht korrekt möglich.

**Quelle:** `docs/telegram/MENU_SYSTEM.md` Abschnitt 15.2

<a id="f-177"></a>
### F-177

**ID:** — (Health-Score-Verlauf, `services/library_health/score_history.py`)

**Status:** CLOSED (2026-09-15)

**Priorität:** war P3

Nutzer-Idee „Health-Score-Verlauf statt Snapshot". Neue, fünfte additive Ausgabedatei `library_health_score_history.jsonl` (append-only JSONL), geschrieben von `scripts/library_health_check.py` nach jedem Scan (CLI UND Telegram, da `doctor_runner.run_health_scan()` genau dieses Skript als Subprozess startet) — bewusst NICHT von `services/library_health/scanner.py` selbst aufgerufen, der reine Scan-Kern bleibt frei von Schreibzugriff. Telegram-Anzeige über neuen „📈 Score-Verlauf"-Button in MusicBot Doctor (Trendpfeile, Gesamt-Delta). Neuer `--score-history`-CLI-Override analog zu `--json`/`--findings-registry`, genutzt um `tests/test_library_health_readonly_safety.py`s vier echte CLI-Subprozess-Läufe von der echten `Config.DATA_DIR` zu isolieren (vorher unisoliert, aber bereits vorbestehend für `--findings-registry`/`--output`/`--summary` — nicht mitgefixt, außerhalb des Scopes dieser Änderung). 10+8 neue Tests. Details: `docs/library/LIBRARY_HEALTH.md` §9.

**Quelle:** `docs/library/LIBRARY_HEALTH.md` §9

<a id="f-178"></a>
### F-178

**ID:** — (Duplikat-Check, `services/library_repair/duplicate_runner.py`)

**Status:** CLOSED (2026-09-15)

**Priorität:** war P2

Nutzer-Idee „bei höher-bitratigem Duplikat automatisch ersetzen statt nur melden" — im Chat auf Erkennung+Vorschlag reduziert (Begründung: automatische Ausführung hätte als einzige vollautomatische destruktive Library-Mutation im Projekt die überall sonst etablierte Plan→Preview→Bestätigung→Execute-Philosophie durchbrochen). Macht die bereits bestehende, gehärtete `resolve_duplicates.py`-Engine (Bitrate-Vergleich + Safety-Gate) über einen neuen Telegram-Menüpunkt „🔁 Duplikat-Check" sichtbar — read-only Dry-Run-Scan pro Artist, kein Execute/Delete über Telegram. Tatsächliches Löschen bleibt CLI-only (`scripts/library_repair.py --allow-delete --artist <Name> --apply`, bereits bestehend). Bei der Charakterisierung entdeckt: `--artist` beim Skript löst IMMER gegen die Testbibliothek auf, nie Produktion — der neue Runner verwendet deshalb ausschließlich `--path <Config.LIBRARY_DIR>/<Artist>`. 17+20 neue Tests, ein echter Logikfehler durch die Tests gefangen und gefixt (Safety-Violation-Zweig war durch falsche `success`-Prüfung unerreichbar). Details: `docs/library/LIBRARY_REPAIR.md` §13.

**Quelle:** `docs/library/LIBRARY_REPAIR.md` §13

<a id="f-179"></a>
### F-179

**ID:** — (Telegram-Delete für Duplikat-Check, Follow-up)

**Status:** OPEN (DEFER, 2026-09-15)

**Priorität:** P3

Der neue Duplikat-Check-Handler zeigt nur Vorschläge (read-only); eine Telegram-Anbindung des tatsächlichen Löschens (`--execute --confirm-production-execute`) wäre eine eigene, spätere Entscheidung nach demselben Preview→Bestätigung→Execute-Muster wie L2/L3 (ADR-0003). Bewusst nicht Teil dieser Phase.

**Quelle:** `docs/library/LIBRARY_REPAIR.md` §13.1

<a id="f-180"></a>
### F-180

**ID:** — (`scripts/resolve_duplicates.py`, veralteter Kopf-Kommentar zu `ALLOWED_READONLY_ROOTS`)

**Status:** CLOSED (2026-09-27, Branch `docs/findings-consistency-audit`)

**Priorität:** war P3

Bei der Duplikat-Check-Charakterisierung entdeckt: der Datei-Kopf-Kommentar behauptet „es gibt keinen Codepfad, der Mutation gegen einen ALLOWED_READONLY_ROOTS-Eintrag zulässt" — `validate_scan_root()` selbst erlaubt das aber mit `--execute --confirm-production-execute` + konkretem Unterverzeichnis (vermutlich bei „Freigabe Schritt 3" nachgezogen, Kommentar seither nicht aktualisiert). Reine Doku-Korrektur, keine Verhaltensänderung. **Geschlossen:** gegen `validate_scan_root()` verifiziert — Kommentar war tatsächlich veraltet; neu formuliert (Dry-Run uneingeschränkt, `--execute` nur mit `--confirm-production-execute` und nur für ein Unterverzeichnis, nie den Root selbst). Nebenbefund im selben Zug korrigiert: der Docstring „Denylist zuerst" widersprach dem Code (Allowlist wird zwingend zuerst geprüft, da `/mnt/musik_bilder/library` unter dem verbotenen `/mnt/musik_bilder` liegt). Reine Kommentaränderung, kein Verhalten geändert.

**Quelle:** `scripts/resolve_duplicates.py` Zeilen 104-114

<a id="f-181"></a>
### F-181

**ID:** — (Manual Metadata Editing v1/v2, manuell gesetzter Titel kann durch `METADATA_REPROCESSING` stillschweigend zurückgesetzt werden)

**Status:** **OBSOLETE (CC-LIB-FINAL, 2026-09-27)**, war OPEN (DEFER, 2026-09-20)

**Priorität:** war P2

Bei einer Code-Review von PR #274 entdeckt: `apply_title_edit()`/`apply_album_edit()`/`apply_album_artist_edit()` schreiben absichtlich ohne Bezug zum Health-Finding-System (ARCH-031 B.1). Ein bewusst „unsauber" belassener manueller Titel (z. B. mit Anführungszeichen/`prod.`-Zusatz — genau der Auftrag §8/§9-Fall) wurde vom Health-Scanner weiterhin als `META_TITLE_NOT_CLEAN` erkannt und beim nächsten `METADATA_REPROCESSING`-Lauf (CLI `--level METADATA_REPROCESSING`/Telegram L2-Pro-Artist-Repair) automatisch überschrieben — der manuelle Edit wurde dadurch ohne Warnung rückgängig gemacht. **Obsolet durch CC-LIB-FINAL:** Level 2 (`METADATA_REPROCESSING`) wurde vollständig entfernt (`apply_level2()`, `track_reprocessor.py`, `reprocess_artist_metadata.py`, das Telegram-Reprocessing-Menü) — es existiert keine automatische Neuableitung mehr, die einen manuell gesetzten Titel/Artist/Album/Genre überschreiben könnte. Sieben der zehn betroffenen Health-Issue-Codes (u. a. `META_TITLE_NOT_CLEAN`) sind jetzt `MANUAL_REVIEW`; die restlichen drei (`LYRICS_MISSING`/`_EMPTY`/`_INVALID`) sind `NOT_REPAIRABLE`, nicht `MANUAL_REVIEW` (Korrektur 2026-09-27, Web-Parity-Audit §7/8: kein Lyrics-Editor im Control Center, `MANUAL_REVIEW` wäre ohne Behebungs-Aktion irreführend). Ein Fund bleibt in beiden Fällen als Finding sichtbar, wird aber nie mehr automatisch „repariert". Damit ist die ursprüngliche Nutzerentscheidungsfrage gegenstandslos, nicht nur zurückgestellt. Verifiziert durch `tests/test_library_repair_planner.py::test_former_l2_codes_are_manual_review_and_not_actionable` + `::test_lyrics_codes_are_not_repairable_without_editor` und `tests/test_library_repair_disposition_matrix.py`.

**Quelle:** `services/library_repair/executor.py::apply_title_edit()`, `docs/library/LIBRARY_REPAIR.md` §15.2/§6a

<a id="f-182"></a>
### F-182

**ID:** — (Manual Album Artist Editing, `aART` kann durch das bestehende `ALBUM_ARTIST_INCONSISTENT`-SAFE_AUTOMATIC-Repair auf den Verzeichnisnamen zurückgesetzt werden)

**Status:** OPEN (DEFER, 2026-09-20)

**Priorität:** P3

Bei derselben Review entdeckt: `tag_repairs.py::repair_album_artist()` (Teil des bestehenden, unveränderten Level-1-Executors) bevorzugt bei `ALBUM_ARTIST_INCONSISTENT`/`META_ALBUM_ARTIST_MISSING` den Verzeichnis-Artist als Zielwert. Ein manuell gesetzter, vom Verzeichnisnamen abweichender Albuminterpret (Auftrag v2 §10-13-Kernfall) kann dadurch bei einem späteren `SAFE_AUTOMATIC`-Repair-Lauf überschrieben werden. Auftrag v2 §12 verbietet explizit jede automatische Synchronisierung zwischen Artist/Album-Artist — ein Fix müsste stattdessen den bestehenden Level-1-Executor anfassen, was außerhalb des v2-Scopes lag. Kein bekannter aktiver Datenverlust (Preview/Confirm bleibt vor jeder Level-1-Ausführung bestehen), aber ein Admin sollte dies wissen, bevor er beide Funktionen kombiniert.

**Quelle:** `services/library_repair/tag_repairs.py::repair_album_artist()`, `services/library_repair/executor.py::apply_album_artist_edit()`, `docs/library/LIBRARY_REPAIR.md` §16.2

<a id="f-183"></a>
### F-183

**ID:** — (Manual Artist Editing, tag-wert-getriebener Scope kann Dateien mit abweichendem Artist-Tag dauerhaft aus dem Rename ausschließen)

**Status:** OPEN (akzeptiert, 2026-09-20)

**Priorität:** P3

Bei derselben Review entdeckt: `apply_artist_rename()` ändert eine Datei nur, wenn ihr tatsächlicher `©ART`-Wert (casefold) exakt dem gewählten Ausgangs-Artist entspricht (Auftrag v1 §6/§7/§15 — bewusst tag-wert- statt verzeichnisname-getrieben, keine neue Artist-Identity-Matching-Logik). Eine Datei mit z. B. `©ART = "Bausa feat. X"` wird dadurch nie erfasst; nach einer erfolgreichen Umbenennung (`©ART` jetzt `"Miksu & Macloud"`) passt der ursprüngliche Ausgangswert (`"Macloud"`) auf keine Datei mehr, ein Rückgängigmachen über denselben Flow müsste den NEUEN Wert als Ausgangswert wählen — funktioniert, ist aber für den Admin nicht offensichtlich. Dies ist die im Auftrag explizit verlangte Semantik (keine neue Matching-/Normalisierungslogik), kein Bug — als bewusst akzeptiertes UX-Limit dokumentiert statt stillschweigend hingenommen.

**Quelle:** `services/library_repair/executor.py::apply_artist_rename()`, `docs/library/LIBRARY_REPAIR.md` §15.1

<a id="f-184"></a>
### F-184

**ID:** — (Manual Metadata Editing v1/v2, `handlers/library_maintenance_handler.py`: gemeinsamer `libmaint_meta_new_value`-Session-Key ohne Flow-Identität/Generation-Token in `confirm`/`execute`-Callbacks)

**Status:** OPEN (akzeptiert, 2026-09-20)

**Priorität:** P3

Bei der Selbst-Review von PR #278 entdeckt (bereits bei PR #274 latent vorhanden, durch v2 von 2 auf 4 Flows erweitert statt neu eingeführt): alle vier manuellen Editoren (Artist/Titel/Album/Albuminterpret) speichern den validierten Zielwert im selben `context.user_data["libmaint_meta_new_value"]`. Ein `confirm`-/`execute`-Button einer älteren, abgebrochenen Telegram-Nachricht bleibt beliebig lange antippbar; wird er NACH dem Start eines anderen Flows angetippt, liest der zugehörige Handler den inzwischen überschriebenen Wert eines fremden Flows (z. B. ein Albuminterpret-Name würde als neuer Albumname vorgeschlagen). Mitigation: die Bestätigungs-/Vorschau-Anzeige zeigt immer den TATSÄCHLICH zu schreibenden Wert vor jeder Ausführung (kein blindes Schreiben) — ein aufmerksamer Admin erkennt eine Fehlzuordnung dort. Ein vollständiger Fix (pro Flow eigene Keys oder ein Generation-Token je `confirm`/`execute`-Callback) wäre ein Eingriff in die gemeinsame State-Architektur aller vier Flows, bewusst nicht im Rahmen dieser Review vorgenommen (kein isolierter kleiner Fix, Regressionsrisiko gegen die bestehende v1/v2-Testsuite). Einziger Admin-Nutzer, keine Multi-Tenant-Gefährdung — als akzeptiertes Risiko dokumentiert statt stillschweigend hingenommen.

**Quelle:** `handlers/library_maintenance_handler.py` (`libmaint_meta_new_value`, alle `handle_meta_*_confirm`/`handle_meta_*_execute`-Methoden)

<a id="f-185"></a>
### F-185

**ID:** — (`services/library_repair/maintenance_service.py::artist_targets()`, kein Containment-Check auf `artist` bei den vier bestehenden Control-Center-Endpunkten `artist-casing`/`legacy-genre-cleanup`/`artist-rename`/`title-edit`)

**Status:** CLOSED (CC-AC-6, 2026-09-21)

**Priorität:** war P1

Bei der Adversarial-Review von PR #283 (CC-AC-3, Manual Album/Albuminterpret Editing, 3 Runden) entdeckt und für die zwei DORT neu hinzugekommenen Endpunkte (`album-edit`/`albumartist-edit`) behoben (`album_targets()` prüft seit dort `artist` UND `album` über eine positive `Path.resolve()`-Containment-Prüfung, siehe `docs/audits/CONTROL_CENTER_ARCHITECTURE_2026-09-15.md`). `artist_targets()` selbst — verwendet von den VIER bereits vor PR #283 gemergten Control-Center-Endpunkten `artist-casing`/`legacy-genre-cleanup`/`artist-rename`/`title-edit` — hatte dieselbe Schwäche, aber schlimmer als zunächst eingeschätzt (Runde-3-Verifikation, konkret reproduziert): (1) `artist="."` war ein **bestätigter destruktiver Live-Schreibzugriff über die gesamte Library**, nicht nur eine zu weite Zielmenge — `POST .../legacy-genre-cleanup/execute?artist=.` entfernte das Legacy-Genre-Atom bei ALLEN Artists in einer Testbibliothek (nicht nur beim gewählten). (2) `artist=".."` lieferte Ziel-Pfade AUSSERHALB der Library-Wurzel zurück (`../<sibling>/...`) — einzig `executor.py::safety_check()` verhinderte dort den tatsächlichen Schreibzugriff, keine bewusste zweite Verteidigungslinie. (3) `title-edit` nahm zusätzlich einen rohen `rel_path` ohne Artist-Scope-Bindung entgegen — bestätigt reproduziert: `artist="A"` + `rel_path="AndererArtist/Album/01.m4a"` schrieb erfolgreich bei einem fremden Artist. **Fix (CC-AC-6):** neuer gemeinsamer Containment-Helper `_resolve_within(base_path, candidate, *, must_exist=True)` (positive `Path.resolve()`+Containment-Prüfung, verallgemeinert das CC-AC-3-Muster) — `artist_targets()` und `album_targets()` (reiner Refactor, keine Verhaltensänderung) nutzen ihn jetzt beide; `title-edit` bekam einen neuen `_title_edit_targets()`-Helper, der `rel_path` (weiterhin root-relativ, wie `artist_targets()`s Rückgabeformat, NICHT relativ zum Artist-Verzeichnis — abweichend vom ursprünglichen Task-Entwurf, aber konsistent mit der bereits etablierten, getesteten Konvention) zusätzlich gegen das aufgelöste Artist-Verzeichnis auf Containment prüft. Bei Verletzung weiterhin leere Zielmenge, keine neue Fehlerform. **Adversarial-Review vor Merge (2 Runden) fand zusätzlich:** (a) `_title_edit_targets()` gab ursprünglich den AUFGELÖSTEN Pfad zurück statt des unveränderten `rel_path` — ein Symlink-Track hätte dadurch `executor.py::safety_check()`s `is_symlink()`-Schutz umgangen (Symlink war nach `resolve()` per Definition keiner mehr); behoben, indem `_title_edit_targets()` `rel_path` unverändert zurückliefert und den aufgelösten Pfad nur intern für die Containment-Entscheidung nutzt. (b) Containment-Ablehnungen und gefangene Exceptions waren komplett unprotokolliert (`logger` im Modul ungenutzt) — `logger.warning()` ergänzt (mit `%r`, log-injection-sicher), bewusst NICHT bei einem gewöhnlichen `must_exist`-Miss (Tippfehler), um das Log nicht zu fluten. (c) Telegram-Handler-Regression: `_run_title_edit_preview_and_report()` interpretierte eine jetzt mögliche leere Zielmenge (Datei zwischen Auswahl und Eingabe verschwunden) fälschlich als "Wert entspricht bereits dem aktuellen Wert" — neuer `target_count == 0`-Zweig ergänzt (`handlers/library_maintenance_handler.py`). (d) ein Test (`test_artist_rename_execute_rejects_path_traversal_artist_value`) war nicht diskriminierend, da `apply_artist_rename()` tag-wert- statt verzeichnisname-getrieben ist — zusätzliche `target_count == 0`-Assertion ergänzt. 37 neue Tests (12 Unit-Tests direkt für `_resolve_within()`, 12 Unit-Tests `artist_targets()`-Containment, 6 Unit-Tests `title-edit`-`rel_path`-Containment inkl. Symlink-Regressionstest, 6 HTTP-Level-Regressionstests für die vier betroffenen Endpunkte, 1 zusätzlicher diskriminierender Traversal-Vektor) — alle grün, bestehende CC-AC-3-Containment-Tests unverändert grün.

**Quelle:** `services/library_repair/maintenance_service.py::_resolve_within()`/`artist_targets()`/`album_targets()`/`_title_edit_targets()`, `handlers/library_maintenance_handler.py::_run_title_edit_preview_and_report()`, PR #283, PR #287, CC-AC-6

<a id="f-186"></a>
### F-186

**ID:** — (`services/library_repair/maintenance_service.py::album_targets()`, totes `is_symlink()`-Check im Einzeldatei-Scope-Zweig — Symlink-Dateien innerhalb des Artist-/Album-Scopes umgehen `executor.py::safety_check()`s Symlink-Schutz)

**Status:** OPEN (DEFER, 2026-09-21)

**Priorität:** P3

Beim Adversarial-Review von PR #287 (CC-AC-6) entdeckt, aber PRE-EXISTING seit CC-AC-3 (Commit 8785c58) — nicht durch CC-AC-6 verursacht: `album_targets()`s Einzeldatei-Scope-Zweig (`candidate.is_file() and not candidate.is_symlink() and ...`) prüft `is_symlink()` auf einem bereits `Path.resolve()`-aufgelösten `candidate` — ein aufgelöster Pfad ist per Definition nie ein Symlink, die Prüfung ist seit Einführung von `resolve()` in CC-AC-3 tot. Ein `album`-Wert, der auf einen Symlink innerhalb des Artist-Verzeichnisses zeigt (z. B. `"Singles/link.m4a"` → echte Datei), wird dadurch als normales Ziel zurückgegeben statt (wie vor CC-AC-3 und wie beim analogen title-edit-Pfad seit dessen CC-AC-6-Fix) von `safety_check()`s Symlink-Schutz abgelehnt. Containment bleibt gewahrt (kein Escape), nur die Symlink-Ablehnung selbst geht verloren. Bewusst NICHT im Rahmen von CC-AC-6 mitgefixt (Hard-Stop-Bedingung des Tasks: `album_targets()` durfte nur reinen Refactor ohne Verhaltensänderung erhalten, ein Fix hier hätte die bestehende, gut abgedeckte CC-AC-3-Testsuite berührt) — Fix gehört in einen eigenen, gezielten Folgeschritt (voraussichtlich: den unaufgelösten Kandidaten statt des aufgelösten `candidate` auf `is_symlink()` prüfen).

**Quelle:** `services/library_repair/maintenance_service.py::album_targets()`, PR #287

<a id="f-187"></a>
### F-187

**ID:** — (CC-AC-5-Analyse-Korrektur, library.html "Artists"-Button)

**Status:** CLOSED (2026-09-21)

**Priorität:** P3

Der "Artists"-Button ist NICHT redundant (Live-Scan vs. gecachter Report) — die CC-AC-5-Analyse war hier unvollständig. Kein Code-Change.

**Quelle:** `docs/audits/CONTROL_CENTER_ARCHITECTURE_2026-09-15.md`

<a id="f-188"></a>
### F-188

**ID:** — (CC-LOGGER-L2, Logger Read API: `services/logger_admin.py`, `control_center/routers/logger.py`, `control_center/schemas/logger.py`)

**Status:** CLOSED (2026-09-23)

**Priorität:** war P3

Read-only-API für die Klasse-A-Log-Funktionen (Logdatei-Liste, Datei-Detail mit Filtern, Datei-Statistiken) unter `/api/v1/admin/logger/*`. Erste Logger-Integration des Control Centers über die bestehende `services/logs/reader.py`-Schicht, kein zweiter Parser. **Klasse B (Runtime-Control: Modul-/Global-Level, Enable/Disable, Handler-Manipulation) bewusst nicht implementiert** — L1-Analyse ergab prozesslokalen Bot-Zustand ohne Inbound-Kanal (einziger Mechanismus ist `systemctl restart`, kein Skalpell); DEFERRED bis L3-Architekturentscheid. `module_logger_config.json` bewusst nicht exponiert — L1-Fund: `ModuleLoggerManager._load_module_configs()` wendet die JSON beim Bot-Start nicht an, die Datei ist keine Runtime-Wahrheit. Route-Reihenfolge kritisch (`/files/stats` vor `/files/{name}`). Limit-Grenzen server-seitig: Default 200, Min 1, Max 2000, HTTP 422 bei Verletzung — kein stilles Clamping, zusätzlich defensiv im App-Layer. Testergebnis: 86 passed (Log-Suiten) + 529 passed (`control_center`). Details: `docs/audits/CC_LOGGER_L2_READ_API_2026-09-23.md`.

**Quelle:** `services/logger_admin.py`, `control_center/routers/logger.py`, `control_center/schemas/logger.py`, `tests/test_logger_admin.py`, `tests/test_control_center_logger_api.py`, `docs/audits/CC_LOGGER_L2_READ_API_2026-09-23.md`

<a id="f-189"></a>
### F-189

**ID:** — (CC-LOGGER-L3, Runtime-Control Architecture Decision)

**Status:** CLOSED (Decision, 2026-09-23)

**Priorität:** war P2

Analyse-Phase (docs-only, kein Code). Architecture Decision Record für Logger-Runtime-Control im MusicBot. **Kernbefund:** es existiert heute keine Cross-Process-Runtime-Infrastruktur — keine IPC, kein Unix-Socket, kein Localhost-Kanal, kein File-Watcher, kein Reload-Trigger. Einziger vorhandener Steuerungs-Mechanismus ist `sudo systemctl restart bot` (`utils/bot_restart_trigger.py`, aus CC-AC-10C über `POST /api/v1/admin/system/restart` erreichbar). **Zusätzlicher Architektur-Bug offengelegt:** `ModuleLoggerManager._load_module_configs()` liest die persistente Config beim Bot-Start, ruft aber `_apply_module_config()` nicht auf — die Datei ist keine Runtime-Wahrheit. **Entscheidung:** inkrementeller Pfad statt Big-Bang-IPC: Stufe 0 (Startup-Apply-Bugfix, harte Vorbedingung) → Stufe 1 (E2: CC darf persistente Config schreiben, Semantik „wirksam beim nächsten Bot-Start") → Stufe 2 (Runtime Snapshot, read-only) → Stufe 3 (kontrollierter Apply/Restart mit Preflight + Rate-Limit). **Stufe 4 (Unix-Socket Runtime Write) explizit deferred** — nur bei belegtem Bedarf. **Verworfen:** File-Watcher als dauerhafte Runtime-Infrastruktur, Localhost-HTTP-Control-Server, jeder unnötige neue IPC-Stack. **Offene Messwerte:** Restart-Dauer `[UNBEKANNT]`, realer Debug-Toggle-Bedarf `[UNBEKANNT]`, Häufigkeit aktiver Jobs während gewünschter Logger-Änderungen `[UNBEKANNT]`. Details: `docs/audits/CC-LOGGER-L3_RUNTIME_CONTROL_ARCHITECTURE_DECISION_2026-09-23.md`.

**Quelle:** `docs/audits/CC-LOGGER-L3_RUNTIME_CONTROL_ARCHITECTURE_DECISION_2026-09-23.md`

<a id="f-190"></a>
### F-190

**ID:** — (CC-LOGGER-L4, Startup Apply + Persistent Logger Configuration)

**Status:** CLOSED (2026-09-23)

**Priorität:** war P2

Erster Umsetzungsschritt nach der L3-Entscheidung. **Stufe 0:** `ModuleLoggerManager._load_module_configs()` ruft jetzt `_apply_module_config()` für jedes geladene Modul auf — vorher wurde die persistierte JSON beim Bot-Start gelesen, aber nicht angewendet (die Code-Defaults galten). **Stufe 1:** Neue Application-Layer-Funktionen in `services/logger_admin.py` (`read_logger_config()`, `validate_logger_config_patch()`, `update_logger_config()` mit atomarem Write via `.tmp`+`replace()`, `LoggerConfigError` mit stabilem `code`); neue Endpunkte `/api/v1/admin/logger/config` (GET + PATCH, ADMIN, PATCH zusätzlich CSRF). **Semantik ehrlich: „wirksam beim nächsten Bot-Start", kein Fake-Live.** Merge-by-module + merge-by-field, strikte Validierung (unbekannte Module/Felder → 422, invalide Level → 422, fehlende Config → 409). **Verhaltensänderung quantifiziert:** 40 Module mit `file_handler=true` legen beim nächsten Neustart je eine Log-Datei an, 18 davon auf DEBUG. Kein Runtime-Control, kein IPC, kein Restart, kein Schema-Bruch. 47 neue Tests (12 Startup-Apply + 35 App-Layer/HTTP), Regressionsergebnis: 131 + 540 + 168 passed, 0 Regressionen. Details: `docs/audits/CC-LOGGER-L4_STARTUP_CONFIG_API_2026-09-23.md`.

**Quelle:** `handlers/enhanced_logger_menu_handler.py`, `services/logger_admin.py`, `control_center/routers/logger.py`, `control_center/schemas/logger.py`, `tests/test_module_logger_startup_apply.py`, `tests/test_logger_config_service.py`, `tests/test_control_center_logger_api.py`, `docs/audits/CC-LOGGER-L4_STARTUP_CONFIG_API_2026-09-23.md`

<a id="f-191"></a>
### F-191

**ID:** — (CC-LOGGER-L5, Runtime Snapshot + Controlled Apply/Restart)

**Status:** CLOSED (2026-09-23)

**Priorität:** war P2

Stufe 2 + Stufe 3 aus der L3-Entscheidung. **Stufe 2 (Snapshot):** Bot schreibt beim erfolgreichen Startup \`data/logger_runtime_snapshot.json\` (atomic write, gelesen aus dem tatsaechlichen Python-Logger-Zustand, nicht aus der Config). Neuer Endpoint \`GET /api/v1/admin/logger/runtime-status\` (ADMIN, read-only) mit drei Zustaenden (\`available\`/\`missing\`/\`corrupt\`), Semantik explizit \`state_after_last_successful_bot_start\`. **Stufe 3 (Apply):** Neuer Endpoint \`POST /api/v1/admin/logger/apply\` (ADMIN + CSRF + Rate-Limit 60s, Single-Flight via threading.Lock). Dreistufige Preflight-Semantik: \`blocked\` (Repair-Lock aktiv → 409, keine Mutation, kein Restart), \`unverified\` (Lock frei, Downloads/Backups strukturell unpruefbar → Restart mit Warnung), \`clear\` (aktuell unerreichbar). Restart ueber bestehenden \`BotRestartTrigger.trigger_restart("bot")\`, unveraendert. **Kein IPC, kein Socket, keine neue State-Registry.** Bugfix am globalen HTTPException-Handler (\`exc.headers\` wird jetzt durchgereicht, betrifft \`Retry-After\` bei 429). Bekannte Einschraenkungen: Race-Fenster zwischen Preflight und Restart (~2s), Stale-Lock nach Crash, Restart-Erfolg nicht verifizierbar, Downloads/Backups unpruefbar. Alle dokumentiert, nicht in L5 gefixt. Tests: 103 + 552 passed. Details: \`docs/audits/CC-LOGGER-L5_RUNTIME_SNAPSHOT_CONTROLLED_APPLY_2026-09-23.md\`.

**Quelle:** \`services/logger_admin.py\`, \`control_center/routers/logger.py\`, \`control_center/schemas/logger.py\`, \`control_center/app.py\`, \`bot.py\`, \`tests/test_logger_runtime_snapshot.py\`, \`tests/test_logger_apply_preflight.py\`, \`tests/test_control_center_logger_api.py\`, \`docs/audits/CC-LOGGER-L5_RUNTIME_SNAPSHOT_CONTROLLED_APPLY_2026-09-23.md\`

<a id="f-192"></a>
### F-192

**ID:** — (CC-LOGGER-L6, Logger-Verwaltungs-UI)

**Status:** CLOSED (2026-09-23)

**Priorität:** war P3

UI-only, keine Backend-Aenderung. Neue Seite /logger mit vier Panels: Runtime-Status (KPI + Tabelle, Zustaende available/missing/corrupt), Persistierte Konfiguration (read-only Tabelle), Desired-vs-Actual-Diff (berechnet aus State, kein neuer Call), Apply (einziger POST /apply-Call). Rate-Limit-Countdown aus Retry-After-Header. Wiederverwendet common.js-Helper, common.css-Klassen, Tabler-Komponenten. Kein Config-PATCH-UI (bewusst ausserhalb L6). Details: docs/audits/CC-LOGGER-L6_LOGGER_UI_2026-09-23.md.

**Quelle:** control_center/templates/logger.html, control_center/static/pages/logger.js, control_center/routers/ui.py, control_center/templates/_base.html, tests/test_control_center_ui.py, docs/audits/CC-LOGGER-L6_LOGGER_UI_2026-09-23.md

<a id="f-193"></a>
### F-193

**ID:** — (CC-LOGGER-L7, Telegram-Migration)

**Status:** CLOSED (2026-09-26)

**Priorität:** war P2

Migriert `EnhancedLoggerMenuHandler` (Telegram) auf dieselbe Fachlogik wie Control Center: `toggle_module`/`set_module_level`/`enable_all_modules`/`disable_all_modules` nutzen jetzt `services/logger_admin.py::update_logger_config()` (statt eigenem, nicht-atomarem Save-Pfad); `show_log_file_detail`/`show_log_files_list`/`show_log_files_stats` nutzen `get_log_file()`/`list_log_files()`/`get_log_file_stats()` (statt eigener Datei-I/O). **Verifizierter Vorbefund:** 54 von 75 real aktiven Modulnamen fehlten in `data/module_logger_config.json` (41 davon real reaktivierbar, mehrheitlich P0 — Duplicate Detection, Metadata, Genre, Library, Download); eine naive Migration hätte für die Mehrheit der Module eine Funktionsregression bedeutet. **Nutzerentscheidung:** neue, nicht per HTTP exponierte `services/logger_admin.py::ensure_module_config_entry()` schließt die Lücke, ohne die L4-Entscheidung (CC lehnt unbekannte Module strikt ab) aufzuweichen. Bewusste, dokumentierte Verhaltensänderungen: korrekte statt naive Level-Zählung, konsolidierte Traversal-Fehlermeldung, Sortierung nach mtime statt Größe (Nutzerentscheidung), rotierte Logs jetzt sichtbar, erweiterte Datei-Statistik. Kategorie-D-Funktionen (globales Log-Level, Modul-/Fehler-Statistiken, volle loggerDict-Introspektion, In-Process-Reload, Cleanup) bewusst nicht migriert — siehe eigene Einträge unten. 2 vorbestehende Defekte gefunden (nicht in L7-Scope behoben): kaputte Cleanup-Callback-Verdrahtung, tote `logger_search_module`-Route. Volle Testsuite (Nutzer, 2026-09-26): 5633 passed / 1 skipped / 11 subtests passed / 0 failed. Details: `docs/audits/CC-LOGGER-L7_TELEGRAM_MIGRATION_2026-09-26.md`.

**Quelle:** `handlers/enhanced_logger_menu_handler.py`, `services/logger_admin.py`, `tests/test_logger_config_service.py`, `tests/test_enhanced_logger_menu_handler_module_toggle.py`, `tests/test_enhanced_logger_menu_handler_error_handler.py`, `tests/test_logger_menu_path_traversal.py`, `tests/test_enhanced_logger_menu_handler_file_detail.py`, `tests/test_enhanced_logger_menu_handler_files_list.py`, `docs/audits/CC-LOGGER-L7_TELEGRAM_MIGRATION_2026-09-26.md`

<a id="f-194"></a>
### F-194

**ID:** — (CC-LOGGER-L6.1, File Handler Control)

**Status:** CLOSED (2026-09-27)

**Priorität:** war P3

UI-only-Nachtrag zu L6, kein neuer Endpoint, keine neue Page, keine Backend-Änderung. Spalte „File" in Panel 2 der `/logger`-Seite ist ein Schalter, der über das bestehende `PATCH /api/v1/admin/logger/config` ausschließlich `file_handler` eines bereits in `module_logger_config.json` persistierten Moduls setzt (expliziter Zielwert, `enabled` wird bewusst nicht mitgesetzt). Wirksam erst nach „Konfiguration anwenden" (L5-Restart), kein Live-Control (L3). Unbekannte Module weiterhin 422 (L4); `ensure_module_config_entry()` unverändert In-Process-exklusiv (L7). Hebt die L6-Scope-Grenze „Kein Config-PATCH-UI" nur für `file_handler` auf. +11 Tests.

**Quelle:** `docs/audits/CC-LOGGER-L6.1_FILE_HANDLER_CONTROL_2026-09-27.md`

<a id="f-195"></a>
### F-195

**ID:** — (CC-LOGGER-L6.2, Level Control)

**Status:** CLOSED (2026-09-27)

**Priorität:** war P3

UI-only-Nachtrag zu L6/L6.1, kein neuer Endpoint, keine neue Page, keine Backend-Änderung. Spalte „Level" in Panel 2 der `/logger`-Seite ist eine Auswahl mit exakt `ALLOWED_LOG_LEVELS` (DEBUG/INFO/WARNING/ERROR/CRITICAL, Reihenfolge wie Telegram `log_levels`); Änderung sendet über das bestehende `PATCH /api/v1/admin/logger/config` nur `{level}`. Nur persistierte Module, wirksam erst nach Apply/Restart (L5), kein Live-Control (L3). PATCH-Ablauf mit L6.1 zusammengeführt (`_loggerPatchModuleConfig()`). +27 Tests (8 davon führen `logger.js` real per node aus). Einschränkung: für Module mit `setup_module_logging()` wirkungslos (bestehender OPEN-Befund, ergänzt).

**Quelle:** `docs/audits/CC-LOGGER-L6.2_LEVEL_CONTROL_2026-09-27.md`

<a id="f-196"></a>
### F-196

**ID:** — (CC-LOGGER-L6, Diff erkennt `EnhancedRotatingFileHandler` nicht als Log-Datei)

**Status:** CLOSED (2026-09-27)

**Priorität:** war P3

`control_center/static/pages/logger.js::renderDiff()` prüfte Runtime-Handler per exaktem Typnamen `"FileHandler"`; `EnhancedRotatingFileHandler` (Unterklasse, via `logger.py::setup_module_logging()`) galt als „ohne Log-Datei" → False Positive bei `file_handler=true`, False Negative bei `false` (real: `EnhancedMetadataProcessor`). **Fix:** `_loggerHandlerKind()` klassifiziert jeden Typnamen mit Suffix `FileHandler` als Datei (Pendant zur `isinstance(h, logging.FileHandler)`-Prüfung in `_apply_module_config()`), `renderDiff()` nutzt diese Funktion statt `indexOf("FileHandler")`. Regressionstest führt `logger.js` real mit node aus (`tests/test_logger_js_diff_file_handler_detection.py`, 5 Tests, am ungefixten Stand 4 rot).

**Quelle:** `docs/audits/CC-LOGGER-L6.1_FILE_HANDLER_CONTROL_2026-09-27.md` §7/§8

<a id="f-197"></a>
### F-197

**ID:** — (CC-LOGGER, `setup_module_logging()` übersteuert persistierte `file_handler`-/`level`-Config)

**Status:** CLOSED (2026-09-27, durch CC-LOGGER-L7.1, PR #308 `14a0324`)

**Priorität:** war P3

`services/metadata/enhanced_metadata_processor.py:70` (`EnhancedMetadataProcessor.__init__`) und `handlers/enhanced_logger_menu_handler.py:261` rufen `logger.py::setup_module_logging()` auf, das alle Handler des Moduls entfernt und bedingungslos einen `EnhancedRotatingFileHandler` + `StreamHandler` installiert — unabhängig von `module_logger_config.json`. Belegt am realen Snapshot (2026-09-26T21:50Z, nach Startup geschrieben): `EnhancedMetadataProcessor` hat eine aktive Log-Datei, Config sagt `file_handler=false`. Seit dem Diff-Fix zeigt Panel 3 diese Abweichung korrekt an (`an → aus`), „Konfiguration anwenden" (L5-Restart) kann sie aber nicht auflösen. Der L6.1-Schalter ist für solche Module faktisch wirkungslos. **Ergänzt 2026-09-27 (L6.2):** `setup_module_logging()` setzt zusätzlich `logger.setLevel()` mit dem hart codierten Aufrufwert (`EnhancedMetadataProcessor`/`EnhancedLoggerHandler`: `"DEBUG"`) — auch die L6.2-Level-Auswahl ist für diese Module wirkungslos. Vorbestehend, nicht behoben; Fix wäre eine Verhaltensänderung am Logger-Core bzw. an P0-Metadata-Code (eigene Entscheidung). **Geschlossen durch L7.1 (Audit 2026-09-27 gegen den Code verifiziert):** beide Aufrufer (`services/metadata/enhanced_metadata_processor.py` und `handlers/enhanced_logger_menu_handler.py`) lesen die persistierte Config über `read_logger_config()` und übergeben `level`/`enable_file_handler`/`enable_console_handler`; `tests/test_setup_module_logging.py` grün. Die Zeile blieb nach dem L7.1-Merge fälschlich OPEN, obwohl L7.1 eine eigene CLOSED-Zeile anlegte (siehe CC-LOGGER-L7.1 unten).

**Quelle:** `docs/audits/CC-LOGGER-L6.1_FILE_HANDLER_CONTROL_2026-09-27.md` §8, `docs/audits/CC-LOGGER-L6.2_LEVEL_CONTROL_2026-09-27.md` §6

<a id="f-198"></a>
### F-198

**ID:** — (CC-LOGGER-L7, globales Log-Level ohne Persistenz-Schema)

**Status:** OPEN (DEFER, 2026-09-26)

**Priorität:** P3

`EnhancedLoggerMenuHandler.set_global_log_level()` bleibt Telegram-lokal ohne zentrales Äquivalent: `Config.LOG_LEVEL` ist kein Teil des von L4 persistierten Schemas (`data/module_logger_config.json` kennt nur Modul-Einträge, kein globales Feld). Eine Persistenz wäre eine echte Schemaerweiterung (z. B. `{"global": {...}, "modules": {...}}`), keine Migration bestehender Fachlogik — eigene, separat zu treffende Design-Entscheidung. **Audit 2026-09-27:** unverändert (`services/logger_admin.py` kennt weiterhin nur Modul-Einträge). Nächster Entscheidungspunkt: Nutzerentscheidung zur Schemaerweiterung `{"global": …, "modules": …}`.

**Quelle:** `docs/audits/CC-LOGGER-L7_TELEGRAM_MIGRATION_2026-09-26.md`

<a id="f-199"></a>
### F-199

**ID:** — (CC-LOGGER-L7, Modul-Statistiken + volle Logger-Introspektion, Cross-Prozess-Blocker)

**Status:** OPEN (DEFER, 2026-09-26)

**Priorität:** P3

`show_comprehensive_statistics()`/`_collect_comprehensive_stats()` (Modul-Log-Counts aus `EnhancedLogger.stats`), `configure_handlers()`/`handler_details()`/`manage_handlers_advanced()` (volle `logging.Logger.manager.loggerDict`-Introspektion) und `reload_handlers()` (In-Process-Reapply) bleiben Telegram-/Bot-prozess-lokal ohne zentrales Äquivalent. Gleicher struktureller Cross-Process-Blocker wie beim bestehenden Error-Administration-Finding (Prozessspeicher-Zustand, aus dem CC-Prozess nicht sichtbar) — der L5-Runtime-Snapshot deckt nur `effective_levels`/`handlers`/`disabled` für `_module_loggers`-Module ab, keine Log-Zähler und nicht die volle `loggerDict`. Keine Aktion erforderlich, solange keine CC-Parität für diese Ansichten gewünscht ist. **Audit 2026-09-27:** unverändert. Nächster Entscheidungspunkt: gekoppelt an die Cross-Prozess-Architekturentscheidung der Error-Administration (`docs/audits/ERROR_ADMINISTRATION_ARCHITECTURE_ANALYSIS_2026-09-27.md`) — dieselbe Variante würde auch diese Ansichten erschließen.

**Quelle:** `docs/audits/CC-LOGGER-L7_TELEGRAM_MIGRATION_2026-09-26.md`

<a id="f-200"></a>
### F-200

**ID:** — (CC-LOGGER-L7, Cleanup-Funktionen ohne Control-Center-Pendant + kaputte Callback-Verdrahtung)

**Status:** CLOSED (2026-09-27, Branch `fix/findings-31-32-logger-callbacks`)

**Priorität:** war P3

Analyse: keine der sieben Cleanup-Callbacks (`logger_cleanup_old`/`_large`/`_empty`/`_rotated`/`_all_confirm`/`_archive` im Cleanup-Menü, `logger_cleanup_all_files` in der Dateiliste) war geroutet, und es existierte **nirgends** Cleanup-Fachlogik (weder Telegram noch Application Layer) — kein reiner Routing-Defekt. Entscheidung nach Regel „Application-Layer-Logik fehlt → kleine zentrale Service-Funktion": `services/logger_admin.py::cleanup_rotated_log_files(log_dir, older_than_days=None, dry_run=False)` löscht **ausschließlich rotierte Backups** (`<name>.log.<N>`, nicht rekursiv, keine Symlinks, Containment-Check, Einzelfehler gesammelt). Grund: Bot UND Control Center schreiben in dasselbe Log-Verzeichnis; ein aktiver Handler hält nur `<name>.log` offen, eine gelöschte offene Datei würde als unlinked inode weiterbeschrieben (Logs bis Neustart verloren) — der aufrufende Prozess sieht fremde Handler nicht. Telegram: Cleanup-Menü bietet nur noch „Alte rotierte Logs (>30 Tage)" (`logger_cleanup_old`) und „Alle rotierten Logs" (`logger_cleanup_rotated`) mit Dry-Run-Vorschau → `…_confirm` → Ausführung (frische Trefferliste); Routing als explizite Whitelist in `handlers/menu/actions/admin_diagnostics.py`, Admin-Gating unverändert über den zentralen `logger_`-Präfix. **Bewusst entfernt (nicht migriert):** „Große Dateien (>10MB)" (Handler rotieren bei 2 MB → hätte nur aktive Dateien treffen können), „Leere Dateien" (leer sind praktisch nur aktive, evtl. von einem anderen Prozess offene Dateien), „Alle bereinigen"/`logger_cleanup_all_files` (würde aktive Logs löschen), „Archivieren" (kein Archivziel/-format definiert). Kein Control-Center-Endpunkt — die Logger-CC-Architektur (L2–L6) sieht keinen schreibenden Datei-Endpunkt vor.

**Quelle:** `services/logger_admin.py::cleanup_rotated_log_files()`, `handlers/enhanced_logger_menu_handler.py::show_cleanup_preview()`/`execute_cleanup()`, `tests/test_logger_cleanup_and_dead_routes.py`, `docs/audits/CC-LOGGER-L7_TELEGRAM_MIGRATION_2026-09-26.md` (Nachtrag)

<a id="f-201"></a>
### F-201

**ID:** — (CC-LOGGER-L7, tote Route `logger_search_module`)

**Status:** CLOSED (2026-09-27, Branch `fix/findings-31-32-logger-callbacks`)

**Priorität:** war P4

Verifiziert: `search_module()` existierte seit dem Initial-Commit nie (`git log -S "def search_module"` leer), kein Button/Callback-Erzeuger im Repo, keine Fachlogik für eine Modulsuche — totes Legacy-Routing. Entscheidung „Route/Feature tot → sauber entfernen" (keine Dummy-Methode): die Sonderroute in `rich_menu_system.py::handle_callback()` ist entfernt; der Callback fällt jetzt in den admin-gegateten `logger_`-Präfixpfad und endet dort kontrolliert in „Funktion nicht implementiert" (kein `AttributeError`, kein Aufruf des zentralen Error-Handlers mehr).

**Quelle:** `handlers/menu/rich_menu_system.py`, `tests/test_logger_cleanup_and_dead_routes.py::TestRichMenuLogger` (schlägt am ungefixten Stand fehl)

<a id="f-202"></a>
### F-202

**ID:** — (CC-LOGGER-L7.1, `logger.py::setup_module_logging()` respektiert persistierte Config)

**Status:** CLOSED (2026-09-27)

**Priorität:** war P3

Folgebefund aus L6.1/L6.2 (Browser-Test). `setup_module_logging()` setzte `level` hart und haengte IMMER einen FileHandler + ConsoleHandler an — unabhaengig von `data/module_logger_config.json`. Zwei Aufrufer (`EnhancedMetadataProcessor`, `EnhancedLoggerMenuHandler`) haben dadurch die Config-Werte ueberschrieben, sobald sie nach dem `_load_module_configs()`-Lauf konstruiert wurden. Fix: zwei additive Parameter `enable_file_handler`/`enable_console_handler` (Default True, bisheriges Verhalten fuer alle anderen Aufrufer); die zwei Aufrufer lesen die Config jetzt ueber `read_logger_config()` und uebergeben die konkreten Werte; Rotation (EnhancedRotatingFileHandler, 2 MB x 3) bleibt erhalten. 9 neue Tests (`tests/test_setup_module_logging.py`). Details: `docs/audits/CC-LOGGER-L7.1_SETUP_MODULE_LOGGING_CONFIG_2026-09-27.md`.

**Quelle:** `logger.py`, `handlers/enhanced_logger_menu_handler.py`, `services/metadata/enhanced_metadata_processor.py`, `tests/test_setup_module_logging.py`

<a id="f-203"></a>
### F-203

**ID:** — (CC-Health, Doctor-Kacheln zeigen immer „Keine Dateien in der Library gefunden.“)

**Status:** CLOSED (2026-09-27)

**Priorität:** war P2

`control_center/static/pages/health.js::renderHealth(data)` wurde von `_loadInto()` (`common.js`, Vertrag `renderFn(el, body)`) mit dem DOM-Element als `data` aufgerufen → `data.library` war immer `undefined`, Score/Dateien/Artists/Alben waren auf `/health` nie sichtbar, auch bei gültigem `/health/cached`-Report (Header-Badge „–“). **Fix:** Signatur `renderHealth(el, data)`. Regressionstest führt `health.js` + echtes `common.js` mit node aus (`tests/test_health_page_layout_a.py::test_health_tiles_render_from_cached_report_via_real_load_into`, am ungefixten Stand rot).

**Quelle:** `control_center/static/pages/health.js`, `tests/test_health_page_layout_a.py`

<a id="f-204"></a>
### F-204

**ID:** — (CC-Health, Layout A: Tabs statt acht Karten)

**Status:** CLOSED (2026-09-27)

**Priorität:** war P3

UI-only, keine Backend-Änderung, keine neue API. `/health` bekommt Kopf (Navidrome-Chip, Health-Scan, Score/Kennzahlen, Sparkline) und Tabler-Tabs Findings \| Repair \| Verlauf. Findings nach Severity/Größe sortiert, klappbar, 5 Zeilen Vorschau, Suche, Aktionen (Repariert/Akzeptieren) im ⋮-Menü. Alle DOM-IDs, Overview-Deep-Link `/health#findings-content` und Job-/Polling-Logik unverändert. Ziellayout-Auswahl: Variante A (B „Triage nach Datei“ als mögliche spätere Ergänzung, nicht beauftragt).

**Quelle:** `tests/test_health_page_layout_a.py`

<a id="f-205"></a>
### F-205

**ID:** — (CC-Health, Finding-Details nur als unsichtbarer Tooltip)

**Status:** CLOSED (2026-09-27)

**Priorität:** war P3

Die Findings-Zeilen zeigten `message` (bei `FILENAME_TITLE_MISMATCH`: Dateiname-Stamm + Titel-Tag) nur als `title=`-Tooltip — auf dem Handy unsichtbar. **Fix (UI-only):** Pfad-Zeile ist ein Toggle-Button; aufgeklappt zeigt sie `message` und die von der Findings-API gelieferten Felder (Pfad, Artist, Album, Titel, Severity/Confidence, Auftreten, erstmals/zuletzt gesehen) plus „Kopieren“. Keine abgeleiteten Werte. **Nachtrag:** die zunächst offenen Belege (normalisierte Werte, exakter Unterschied) sind durch die Zeile „Finding-Erklärung“ darunter geschlossen.

**Quelle:** `tests/test_health_page_layout_a.py`

<a id="f-206"></a>
### F-206

**ID:** — (CC-Health, Finding-Erklärung: warum ist `FILENAME_TITLE_MISMATCH` offen?)

**Status:** CLOSED (2026-09-27)

**Priorität:** war P3

Die persistierte Findings-Registry speichert nur `message`, nicht die Scanner-`details` (Stamm, Titel, normalisierte Werte). **Neu (read-only):** `services/library_health/finding_explain.py::explain_finding()` liest bei Bedarf die Tags **frisch von der Platte** (`read_tags`), vergleicht mit `file_analysis.compare_filename_to_title()` — jetzt die **einzige** Vergleichsfunktion, die auch der Scanner benutzt (Konsistenztest gegen den echten `analyze_file()`), und liefert Dateiname, Titel-Tag, normalisierte Werte und einen Zeichen-Diff. Dünner Wrapper `GET /api/v1/library/findings/{finding_id}/details` (ADMIN, kein Schreibzugriff, nur `finding_id` vom Client, Registry-Pfad wird gegen die Library-Wurzel geprüft inkl. Symlinks). Unbekannte Codes → `supported=false` (keine Fake-Analyse); fehlende Datei/unlesbare Tags/kein Titel-Tag sind HTTP 200 mit `file_status`. Neue Codes: in `_EXPLAINERS` registrieren. Web und Telegram sind gleichrangige Clients dieser Service-Funktion (Telegram-Anbindung nicht Teil dieses Schritts). UI: beim Aufklappen einer Finding-Zeile wird die Analyse nachgeladen, der Unterschied ist markiert. Hinweis: NFC/NFD kann kein Mismatch auslösen (beide Seiten werden NFC-normalisiert).

**Quelle:** `tests/test_finding_explain.py`, `tests/test_control_center_finding_details_api.py`, `tests/test_health_page_layout_a.py`

<a id="f-207"></a>
### F-207

**ID:** — (`services/library_repair/genre.py::save_manual_genre_mapping()`, doppelter Key bei gemischt geschriebenen Artist-Keys)

**Status:** CLOSED (2026-09-27)

**Priorität:** war P2

Der gemeinsame Writer (CLI, Telegram, jetzt auch Control Center) schrieb immer `artist.lower()`. `mapping/artist_genre.yaml` enthält 9 Keys mit Großschreibung (`Dua Lipa`, `Billie Eilish`, `The Weeknd`, `Ariana Grande`, `Doja Cat`, `Olivia Rodrigo`, `Post Malone`, `Harry Styles`, `Lady Gaga`): ein Save legte einen zweiten, kleingeschriebenen Key an. `genre_from_mapping()` (erster casefold-Treffer → alter Eintrag, wirkt auf „Genre setzen") und `GenreMapper._parse_genre_mappings()` (`key.lower()`, späterer Key gewinnt → neuer Eintrag) lösten unterschiedlich auf — eine Genre-Korrektur blieb für diese Artists wirkungslos bzw. inkonsistent. Reproduziert mit dem echten Service auf einer Kopie der Produktionsdatei. **Fix:** bestehender Eintrag wird unter seinem tatsächlichen Key aktualisiert (casefold), neue Einträge bekommen weiter den lowercase-Key. Regressionstests inkl. Cross-Consistency gegen `GenreMapper`.

**Quelle:** `services/library_repair/genre.py`, `tests/test_genre_mapping_edit.py`, `docs/library/LIBRARY_REPAIR.md` §17

<a id="f-208"></a>
### F-208

**ID:** — (CC-Genre, Genre-Mapping bearbeiten: Primary + Secondary im Control Center)

**Status:** CLOSED (2026-09-27)

**Priorität:** war P2

`save_manual_genre_mapping()` war nur über CLI/Telegram erreichbar. Neu: `GET/POST-preview/PUT /api/v1/library/artists/{artist}/genre-mapping` (dünne Wrapper um `genre.py::get_genre_mapping/plan_manual_genre_mapping/apply_manual_genre_mapping`), Etag gegen veraltete Stände (409), Vorschau mit entfernt/neu und Tippfehler-Warnung, Editor in „🎭 Genre-Verwaltung“ der Artist-Seite; die Tag-Vorschau des bestehenden „Genre setzen“ lädt nach dem Speichern automatisch. Kein Löschen eines Mappings (nicht beauftragt). Wirkung für **neue Downloads erst nach Bot-Neustart** (`GenreMapper` lädt das Mapping beim Start, `reload()` wird produktiv nicht aufgerufen) — API und UI sagen das ehrlich. Genre-Revalidierung im CC bleibt ein eigener, noch offener Schritt.

**Quelle:** `docs/library/LIBRARY_REPAIR.md` §17

<a id="f-209"></a>
### F-209

**ID:** — (Artist-Seite `library_artist_detail.html`, Tag-Vorschau `renderMetadataEditPreview()`: `.row-count` läuft auf schmalen Bildschirmen über)

**Status:** CLOSED (2026-09-28, CC-UI Library L3b)

**Priorität:** war P3

**Behoben:** Diff steht jetzt unter dem Dateinamen (`text-break`) statt als `.row-count` daneben, Grid-Spalten des Editors dürfen schrumpfen (`.md-edit-grid > * { min-width: 0 }`) — bei 420 px mit langer Vorschau scrollWidth 405, vorher 497; Regressionstest `test_preview_diff_is_below_filename_not_beside_it`. Ursprünglich: Beim Browser-Test des Genre-Mapping-Editors bei 420 px gefunden, pre-existing und nicht durch die Änderung verursacht: die lange Diff-Zeile `genre: A → B` in `.row-count` (`flex-shrink: 0`, `common.css`) verbreitert die Seite (scrollWidth 482 > 420) nach dem Laden einer Tag-Vorschau. Gilt für alle Editoren, die `renderMetadataEditPreview()` nutzen. Bewusst nicht mitgefixt (gemeinsame Komponente, anderer Scope).

**Quelle:** `control_center/templates/library_artist_detail.html`, `control_center/static/common.css`

<a id="f-210"></a>
### F-210

**ID:** — (`genre_revalidation_runner.py` + `scripts/revalidate_genre.py`, Doppel-Lock: jede Anwendung über den Runner scheitert)

**Status:** CLOSED (2026-09-27)

**Priorität:** war P2

Der Runner nimmt den globalen Repair-Lock für den ganzen Lauf und startet dann das Skript; bei `--apply` nahm `run_genre_revalidation()` im Kind denselben Lock ein zweites Mal → `RepairAlreadyRunningError`, Exit-Code 3, keine Ergebnisdatei. Betroffen: jede Anwendung über den Runner (Telegram „Genre revalidieren → anwenden"); Vorschau und direkter CLI-Aufruf funktionierten (die History enthielt nur `cli`-Läufe). Reproduziert durch die echte Kette (Runner → Skript-`main()` → Service). **Fix:** `lock_held_by_caller` / `--lock-held-by-caller` (Runner setzt es immer, CLI-Direktaufruf behält seinen Lock), dazu `--triggered-by` für einen ehrlichen History-Eintrag.

**Quelle:** `tests/test_genre_revalidation_lock_chain.py`, `docs/library/LIBRARY_REPAIR.md` §18

<a id="f-211"></a>
### F-211

**ID:** — (CC-Genre, Genre revalidieren im Control Center)

**Status:** CLOSED (2026-09-27)

**Priorität:** war P2

`POST /api/v1/jobs/genre-revalidation-preview` und `-apply` (Job, ADMIN, CSRF) über `run_genre_revalidation_subprocess()`; UI in der Artist-Seite ersetzt den Hinweis „nur in Telegram". Verändert keine Audio-Dateien und nicht `artist_genre.yaml`, höchstens das gelernte Genre (`auto_learned_genre.json`, wirksam nach Bot-Neustart); Artists mit manuellem Mapping bleiben blockiert. Bekannte Grenze: Artist-Namen mit führendem `-` werden abgelehnt (Kommandozeilenargument des Skripts; der Runner nutzt `--artist <name>` statt `--artist=<name>`).

**Quelle:** `docs/library/LIBRARY_REPAIR.md` §18

<a id="f-212"></a>
### F-212

**ID:** — (Web-Parität / Telegram als Client, Audit 2026-09-27)

**Status:** CLOSED (2026-09-28, alle Entscheidungen getroffen und umgesetzt: D.10–D.13, 4b, E1, Backlog 9, Abmelden — Rest nur noch als eigene Zeilen: Familie DEFER, `_in_flight`, `enhanced_metadata_processor.log`; zuvor DECISIONS MADE, Umsetzung backlogweise; zuvor ANALYSIS COMPLETE, DECISION PENDING, 2026-09-27; Matrix zuletzt aktualisiert nach Backlog-Abarbeitung Backups/Duplikat-Check/AccessLevel-Move, §12)

**Priorität:** war P2

Ziel des Nutzers: Web vollständig unabhängig von Telegram, Telegram nur noch Client derselben `services/`. Audit am Code (Menübaum, 96 CC-Routen, Importgraph, Handler-I/O): User-Verwaltung, Backups, Neustart und Wartungsmodus **existieren** im CC (CC-AC-10A ist überholt); die Lücken sind Doppelimplementierungen (B), fehlende Funktionen mit vorhandener Fachlogik (A), Cross-Prozess-Zustand (C) und Identität/Paketstruktur (D). Fünf offene Nutzerentscheidungen und ein priorisierter Backlog im Dokument. **Nachtrag (Phase C, 2026-09-27):** von ursprünglich sechs Doppelimplementierungen (B) sind zwei durch Phase A/B geschlossen (Benutzerverwaltung, Logger-Konfiguration → siehe die beiden separaten CLOSED-Zeilen unten). **Nachtrag (Backlog-Abarbeitung, 2026-09-27, §12):** drei weitere Punkte geschlossen — Backups (PR #333), Duplikat-Check im CC (PR #334, Kategorie A), `AccessLevel`/`permissions`-Move (PR #335, Kategorie D). Verbleibend offen: Duplikat-Verwaltung/-Cache (Kategorie B/C), Error-Verwaltung, Downloads-UI, Familie, Login ohne Telegram, Test-System. Alle fünf Nutzerentscheidungen unverändert offen, Gesamtstatus daher weiterhin DECISION PENDING. **Nachtrag (2026-09-28, §14):** Downloads im Web abgeschlossen (Client Consolidation D.10–D.13: Start/Status/Cancel, UI, Logs, Job-Verlauf, Cross-Process-Persistenz); Entscheidung 2 „Downloads aus dem Web“ = JA, umgesetzt. Verbleibend offen: Duplikat-Verwaltung/-Cache, Error-Verwaltung, Familie, Login ohne Telegram, Test-System sowie die übrigen Nutzerentscheidungen. **Nachtrag (2026-09-28, §15): alle fünf Nutzerentscheidungen getroffen** — 1 = E1 Snapshot, 3 = eigener Login mit Navidrome-Benutzer (auch ohne Telegram-Bindung), 4 = Familie zurückgestellt, 5 = Test-System nicht ins Web. Reihenfolge: Duplikat-Verwaltung im Web (4b, seit D.13 ohne Abhängigkeit zu Entscheidung 1) → E1-Snapshot Error-Verwaltung → Navidrome-Login.

**Quelle:** `docs/audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md` §8, §12, §14, §15

<a id="f-213"></a>
### F-213

**ID:** — (User-Verwaltung: Doppelimplementierung Telegram ↔ CC)

**Status:** CLOSED (2026-09-27, Client Consolidation Phase A)

**Priorität:** war P2

`handlers/admin/user_management_handler.py::UserManagementHandler` besitzt keine eigene Rollen-/Owner-Guard-/Permission-/Persistenzlogik mehr — `set_user_role`/`toggle_user_permission`/`delete_user`/`process_new_navidrome_user`/`process_edit_navidrome_user` delegieren an `services/user_admin.py` (dort ergänzt: `toggle_user_permission()`, vorher nur im Handler). `_save_users()` delegiert an `services/user_data.py::save_user_data()` (einzige verbleibende Schreibimplementierung). **A.7 Cross-Process-Race zusätzlich geschlossen** (ursprünglich als Randnotiz in diesem Finding, nicht Teil der Ursprungs-Entscheidung): neue `services/user_data.py::update_user_data(mutator)` sperrt den kompletten Load→Mutator→Save-Zyklus prozessübergreifend per `fcntl.flock` auf einer `<path>.lock`-Datei — sowohl Telegram (`UserManagementHandler._update_users()`) als auch `control_center/routers/admin.py` (alle 5 mutierenden Endpunkte) nutzen ausschließlich diesen Zyklus statt getrennter `load_user_data()`/`save_user_data()`-Aufrufe. Reine Lesezugriffe (Menü-/Listen-Rendering, GET `/api/v1/admin/users`) bleiben unlocked. Tests: `tests/test_user_admin_service.py` (neu: `toggle_user_permission`-Fälle), `tests/test_user_data.py` (neu: `TestUpdateUserData` inkl. Concurrent-Write-Test über Threads), `tests/test_user_management_handler.py`, `tests/test_user_management_atomic_persistence.py` (Monkeypatch-Ziel auf `services.user_data.json.dump` umgestellt, da der tatsächliche Schreibvorgang jetzt dort läuft), `tests/test_user_management_handler_error_handler.py` (Fehler-Injection auf `_update_users` statt `_load_users` umgestellt), `tests/test_control_center_admin_api.py`. Bewusste, dokumentierte Verhaltensänderung: `process_new_navidrome_user()` überschreibt einen zwischen Schritt 1/2 neu angelegten User nicht mehr still, sondern lehnt über `UserAlreadyExistsError` ab (Race zwischen den beiden Telegram-Schritten, zuvor nie getestet). 667 einschlägige Tests grün (`pytest tests/ -k "user or admin or rich_menu_access or permission"`), volle Suite noch ausstehend (Nutzer).

**Quelle:** `docs/audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md` §2.3 B, Backlog 1

<a id="f-214"></a>
### F-214

**ID:** — (Backups: Doppelimplementierung `backup_handler.py` ↔ `services/backup_admin.py`)

**Status:** CLOSED (2026-09-27, PR #333)

**Priorität:** war P3

`handlers/admin/backup_handler.py` delegiert Pfad-/Limit-Konstruktion (`BackupPaths.from_config()`), Archiv-Erstellung (`archive_filter()`, jetzt öffentlich statt `_archive_filter()`), Rotation, Listing und den SEC-006-Path-Traversal-Schutz vollständig an `services/backup_admin.py` — keine eigene tar-/Rotationslogik mehr im Telegram-Handler. Öffentliches/privates Interface unverändert (Attribute, Methodennamen, Rückgabeformen), einzige interne Änderung: `delete_backup()` wirft/fängt jetzt `BackupNotFoundError` statt eigener Existenzprüfung, gleicher Nutzertext. Tests: `test_backup_handler*.py` + `test_backup_admin_service.py` (40), `test_services_layer_boundary.py` (114), CC-Backup-Routen (74), repoweit `-k backup` (68) — alle grün.

**Quelle:** `docs/audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md` §2.3 B, §12, Backlog 2

<a id="f-215"></a>
### F-215

**ID:** — (Logger: verbleibende Datei-I/O im Telegram-Handler)

**Status:** CLOSED (2026-09-27, Client-Consolidation Phase B)

**Priorität:** war P3

`enhanced_logger_menu_handler.py::_load_module_configs()`/`_save_module_configs()` lasen/schrieben `module_logger_config.json` in Teilen weiterhin selbst (CC-LOGGER-L7 hatte nur Toggle/Level migriert). **Fix:** `_atomic_write_json()` in `services/logger_admin.py` zu `atomic_write_json()` (öffentlich) gemacht; `_load_module_configs()` liest jetzt über `read_logger_config()`, `_save_module_configs()` schreibt jetzt atomar über `atomic_write_json()` — identisches Verhalten bei fehlender/korrupter Datei (weiterhin vom äußeren try/except abgefangen), nur ohne eigene, nicht-atomare `json.load`/`json.dump`-Duplikation. `set_module_config()` (nur Testnutzung, kein Produktions-Caller) profitiert automatisch mit. Kein neuer Cross-Process-Lock (anders als `services/user_data.py` aus Phase A) — bewusst nicht ergänzt, da kein hochfrequenter, konkurrierender Schreibpfad für diese Datei vorliegt (kein OPEN-Punkt gefunden, der das verlangt); bei Bedarf eigene, separat zu treffende Entscheidung. Tests: `tests/test_module_logger_startup_apply.py` (FakeConfig um `DATA_DIR` ergänzt, damit `read_logger_config()` denselben gepatchten Pfad wie vorher liest), `tests/test_logger_runtime_snapshot.py` (Monkeypatch-Ziel umbenannt) — alle 343 `-k logger`-Tests grün. Zusätzlich B.2 (Modul-Inventar-Abgleich): 71 im Code real per `get_module_logger()` genutzte Module (u. a. alle 11 `control_center.*`-Module) fehlten in `data/module_logger_config.json` (nur 42/113 erfasst) — Telegram legt fehlende Module lazy über `ensure_module_config_entry()` an, das Control Center darf laut L4-Entscheidung keine unbekannten Module anlegen und konnte sie daher über die Web-UI nie konfigurieren. **Nutzer-Entscheidung (2026-09-27):** Backfill mit `file_handler=False`/`console_handler=False` (sicherer Default, keine neuen Log-Dateien/Handler nach dem nächsten Bot-Neustart) statt `DEFAULT_NEW_MODULE_CONFIG`s `True`/`True` — bewusste Abweichung vom Lazy-Add-Default zugunsten von Verhaltensneutralität; `level=INFO` unverändert (entspricht ohnehin `Config.LOG_LEVEL`-Default, kein beobachtbarer Effekt). `data/module_logger_config.json` ist nicht versioniert (`.gitignore`), daher kein Code-Commit für diesen Teil.

**Quelle:** `services/logger_admin.py::atomic_write_json()`, `handlers/enhanced_logger_menu_handler.py::ModuleLoggerManager`, `data/module_logger_config.json`, Audit §2.3 B, Backlog 3

<a id="f-216"></a>
### F-216

**ID:** — (Duplikat-Check nicht im Control Center)

**Status:** CLOSED (2026-09-27, PR #334)

**Priorität:** war P2

Neuer Job `POST /api/v1/jobs/duplicate-check` (`control_center/routers/jobs.py`, identisches Muster wie `genre-revalidation-preview`, kein `-apply`-Gegenstück) ruft `services/library_repair/duplicate_runner.py::run_duplicate_scan()` auf; neues Ergebnis-Panel auf der Artist-Detailseite (Gruppen, Behalten/Vorschlag-entfernen mit Bitrate, Sicherheitswarnung bei `read_only_intact: false`). Weiterhin read-only — Löschen bleibt CLI-only wie in Telegram. Tests (neu): `test_control_center_duplicate_check_job.py` (10), `test_artist_duplicate_check_ui.py` (10); thematische Suite 326, repoweit `-k duplicate` 463 passed/1 skipped — alle grün.

**Quelle:** `docs/audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md` §2.3 A, §12, Backlog 4a

<a id="f-217"></a>
### F-217

**ID:** — (Duplikat-Verwaltung: Statistik/Cache leeren nicht im Control Center)

**Status:** CLOSED (2026-09-28, Web-Paritäts-Backlog 4b; Sitzungszähler folgen mit E1-Snapshot)

**Priorität:** war P3

Vorher lag die Lösch-Logik (Dateien löschen, Speicher zurücksetzen) direkt im Telegram-Handler `EnhancedDuplicateHandler.execute_clear_cache()` und lief ohne den D.13-Lock (ein gleichzeitig schreibender CC-Prozess hätte gelöschte Einträge zurückschreiben können). **Fix:** neu `services/duplicate/admin.py` (`get_duplicate_cache_stats()`, `clear_duplicate_cache()`) über neue `DuplicateCache.entry_stats()`/`clear()` unter `transaction()`; Telegram delegiert (Text/Ablauf per Characterization-Test unverändert); CC: `GET /api/v1/admin/duplicates/stats`, `POST /api/v1/admin/duplicates/clear` (ADMIN, Same-Origin, `confirm=true`), Karte „Duplikat-Cache“ auf der Admin-Seite. Seit D.13 übernimmt der Bot einen im Web geleerten Cache sofort. **Bewusst nicht enthalten:** Sitzungszähler des `DuplicateDetector` (`total_checks`, Duplikat-Rate …) — nur im Bot-Speicher, kommen mit dem E1-Snapshot (Backlog 5). Tests: `test_duplicate_admin_service.py` (7), `test_control_center_admin_duplicates_api.py` (7), `test_duplicate_handler_telegram.py` (+2 Characterization), `test_control_center_ui.py` (+1).

**Quelle:** `docs/audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md` §15/§16

<a id="f-218"></a>
### F-218

**ID:** — (`handlers/duplicate_handler.py::find_duplicates()`/`clear_duplicate_cache()`, Legacy ohne Aufrufer)

**Status:** OPEN (DEFER, 2026-09-28, dokumentiert in 4b)

**Priorität:** P3

Beide Modul-Funktionen sind nirgends registriert und würden ohne `config` in `context.bot_data` an `EnhancedDuplicateHandler()` ohne Pflicht-Argumente scheitern. Aktiver Pfad sind die `dup:*`-Callbacks. Nach CLAUDE.md §20 nur im Code dokumentiert, nicht entfernt — Entfernen wäre eine eigene Legacy-Cleanup-Entscheidung.

**Quelle:** 4b, Kommentar im Code

<a id="f-219"></a>
### F-219

**ID:** — (Downloads nicht aus dem Control Center startbar)

**Status:** CLOSED (2026-09-28, Client Consolidation D.13 — Cross-Process-Persistenz geschlossen; UI D.11)

**Priorität:** war P2

`POST /api/v1/jobs/download` (+ `GET`/`POST .../cancel`, `AccessLevel.USER`, auf eigenen `initiator` beschränkt) implementiert: CC-lokaler `JobRegistry`-Job (wie `repair_safe_automatic`/`repair_level3`), `_run_download_job()` ruft ausschließlich `YoutubeDownloader`/`DuplicateDetector`/`services/downloader/download_pipeline_core.py` (neu, Telegram-freier Move aus `klassen/download_handler.py`) auf — kein Cross-Prozess-Zugriff auf `ActiveDownloadRegistry`, kein neuer Persistenzpfad (`DownloadHistoryStore` bleibt einzige Quelle). Globale Concurrency-Grenze (`download_slot()`, N-Slot-Datei-Mutex) gilt jetzt auch für den CC-Pfad. Echtes Mid-Flight-Cancel über `_cancel_bridge()`. **CC-Download-UI (D.11) jetzt implementiert:** `control_center/templates/downloads.html` (Start-Formular, Live-Jobstatus/Fortschritt/Ergebnis, Cancel) + neu `control_center/static/pages/downloads.js`, Verlaufstabelle um Metadaten-Checkliste (`genre_ok`/`lyrics_ok`/`cover_ok`/`mb_ok`/`loudness_ok`) und „🔁 Erneut versuchen" (Telegram-Parität) erweitert — keine Backend-/Service-/Schema-Änderung nötig, `tests/test_control_center_ui.py` um 14 Tests erweitert, thematische Regression (`-k "control_center or download"`) 1115 passed. Plan: `plans/control-center-download-ui/`. **Weiterhin explizit ungeprüftes Risiko, nicht als erledigt zu betrachten:** Cross-Process-Schreibzugriff auf `DuplicateCache`/`DownloadHistoryStore` (erstmals gleichzeitig aus Bot- UND CC-Prozess möglich) — bestehende Datei-Persistenz-Semantik übernommen, aber keine dedizierte Race-/Locking-Analyse für den Zwei-Prozess-Fall durchgeführt (anders als `services/user_data.py` in Phase A, dort mit `fcntl.flock`-Zyklus geschlossen). **D.13 (2026-09-28) — Cross-Process-Risiko analysiert, reproduziert und geschlossen:** Befund war deutlich schwerer als ein seltenes Race — `DownloadHistoryStore` und `DuplicateCache` luden ihre Datei nur im Konstruktor und schrieben bei jeder Änderung den kompletten In-Memory-Stand zurück; der Bot hält EINE langlebige Instanz, das CC eine neue pro Job → jeder Telegram-Download (und jeder Duplikat-Lese-Treffer, der `duplicate_count` speichert) überschrieb Verlaufs- und Duplikat-Einträge aller Web-Downloads seit dem Bot-Start (Lost Update ohne echte Gleichzeitigkeit; auch zwischen parallelen CC-Jobs). Abgefedert nur durch Library-Fallback/Datei-Konflikt-Erkennung. **Fix:** Muster aus Phase A (`services/user_data.py`) wiederverwendet — `fcntl.flock`-Helfer nach `utils/file_lock.py::cross_process_lock()` verschoben (`user_data.py` nutzt ihn unverändert per Alias); `DownloadHistoryStore.add_entry()` und alle `DuplicateCache`-Operationen (`add_entry`, `check_url_duplicate`, `check_content_duplicate`, `cleanup_old_entries`) laufen als Lock → Neu laden bei geänderter Datei (inode/mtime_ns/size) → Operation → atomar schreiben; Lesezugriffe laden bei Änderung neu (Bot sieht Web-Downloads sofort); `DuplicateDetector.invalidate_entry()` ändert die Dicts nur noch innerhalb `DuplicateCache.transaction()`. Fehlende Dateien (Telegram „Cache leeren“) → leerer Stand, keine Wiederauferstehung; unlesbare Dateien ersetzen den Speicherstand nie durch „leer“. Duplikat-Logik, Ebenen, Dateiformat und Signaturen unverändert. Regressionstest `tests/test_cross_process_persistence.py` (10 Tests inkl. echter Parallelität über `multiprocessing` spawn + Barrier; ohne Fix 8 failed).

**Quelle:** Audit Backlog 6, `docs/audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md` §11, `docs/audits/CLIENT_CONSOLIDATION_PHASE_D_DOWNLOAD_RUNTIME_2026-09-27.md` §5.5/§5.6/§6

<a id="f-220"></a>
### F-220

**ID:** — (`DuplicateDetector._in_flight` gilt nur pro Instanz/Prozess)

**Status:** OPEN (2026-09-28, Restlücke aus D.13)

**Priorität:** P3

Der In-flight-Schutz gegen parallele Downloads derselben URL/desselben Inhalts ist ein In-Memory-Dict pro `DuplicateDetector` — greift weder zwischen Bot und CC noch zwischen parallelen CC-Jobs (neue Instanz pro Job). Folge nur, wenn dieselbe URL zeitgleich zweimal gestartet wird: beide laden herunter, der zweite wird spätestens über Datei-Konflikt-Erkennung (`renamed_due_to_conflict`) als Duplikat behandelt. Bewusst nicht Teil von D.13 (Persistenz, nicht Laufzeit-Koordination). **Analyse 2026-09-30 (Concurrency-Gate, keine Codeänderung): DEFER.** Schlimmster belegter Effekt ist doppelte Netzwerk-/CPU-Arbeit; `O_EXCL` in `move_to_library()` bestimmt atomar den Gewinner, kein Datenverlust. Der belegte Nebeneffekt des Verlierers (Metadata-Cache-Store überschrieb den Gewinner-Eintrag mit dem Pfad der gelöschten `(1)`-Kopie, doppelte Auto-Learn-Beobachtung) ist mit #407 (Early Exit vor Schritt 19, `tests/test_metadata_processor_conflict_early_exit.py`) behoben; das eigentliche Rest-Risiko (parallele Downloads derselben URL aus Bot und CC) bleibt bestehen. Eskalation nur bei beobachtetem Doppelstart mit Folgeschaden oder nachgewiesener Korruption im gemeinsamen `DOWNLOAD_DIR`.

**Quelle:** D.13, diese Zeile, #407

<a id="f-221"></a>
### F-221

**ID:** — (Control-Center-Prozess ohne Logging-Initialisierung: Web-Download-Logs gehen verloren)

**Status:** CLOSED (2026-09-28, Client Consolidation D.12a)

**Priorität:** war P2

Der CC-Prozess (`uvicorn control_center.app:app`) rief nirgends `setup_enhanced_logging()` auf — Root-Logger ohne Handler (Level WARNING): INFO/DEBUG aller `get_module_logger()`-Logger (`YoutubeDownloader`, `download_utils`, `pipeline_core`, `DuplicateDetector`, `JobRegistry`, `control_center.jobs`) gingen bei Web-Downloads verloren, WARNING+ nur über `logging.lastResort` nach stderr/journald, nie ins Logger-Dashboard. Server-Log 2026-09-28 bestätigt (nur Logger mit eigenem Handler sichtbar: `EnhancedMetadataProcessor`, `yt_utils`, uvicorn). **Fix:** `control_center/app.py::setup_control_center_logging()` im Startup-Event, bestehendes `setup_enhanced_logging()` mit eigener Datei `LOG_DIR/control_center.log` (nicht `bot.log`). Regressionstest `tests/test_control_center_logging_startup.py`.

**Quelle:** diese Zeile, `docs/MusicBot_ENGINEERING_BASELINE_v11.md` §2/§3

<a id="f-222"></a>
### F-222

**ID:** — (`enhanced_metadata_processor.log` wird von zwei Prozessen geschrieben/rotiert)

**Status:** CLOSED (2026-09-29, D.12b.1)

**Priorität:** war P3

`logger.py::setup_module_logging()` bekommt Parameter `propagate` (Default `False` = alte Semantik). Neue Prozess-Rolle `logger.set_process_role()`/`get_process_role()`, Default "bot"; `control_center/app.py::setup_control_center_logging()` setzt "control_center" als erste Aktion im Startup-Event (Reihenfolge geprüft: einzige Produktions-Konstruktion in `services/downloader/download_utils.py:277`, Methoden-Scope, Request-Zeit, nach Startup). Im CC konstruiert der `EnhancedMetadataProcessor` seinen Logger mit `enable_file_handler=False` + `propagate=True` → Root → `control_center.log`. ConsoleHandler bleibt config-gesteuert. Bot unverändert (Config-FileHandler + propagate=False). Live verifiziert 2026-09-29: CC-Download 05:06, `enhanced_metadata_processor.log` mtime unverändert (02:24), Processor-Zeilen in `control_center.log`. Tests: `tests/test_setup_module_logging_propagate.py` (3), `tests/test_enhanced_metadata_processor_cc_propagation.py` (2).

**Quelle:** D.12b.1, D.12-Analyse 2026-09-28

<a id="f-223"></a>
### F-223

**ID:** — (Web-Download ohne Job-Zuordnung/Schritt-Timeline)

**Status:** CLOSED (2026-09-28, Client Consolidation D.12b)

**Priorität:** war P3

`JobRegistry.update_progress()` überschrieb `job.message`, es gab keine Schrittfolge pro Job und keine Log-Korrelation. **Fix:** additives `Job.events` (`services/jobs/models.py::JobEvent`, älteste zuerst, begrenzt auf `JobRegistry.MAX_JOB_EVENTS = 100`), befüllt von `JobRegistry` bei `mark_running`/`update_progress` (nur bei neuer Meldung)/`request_cancel`/`mark_succeeded`/`mark_failed`/`mark_cancelled` — gilt job-kind-agnostisch für alle CC-Jobs; jeder Eintrag zusätzlich als INFO `🧩 [JOB <8 Zeichen>] <Meldung>` in `control_center.log` (Volltextsuche im Log-Dashboard). `JobSchema.events` additiv, Downloads-UI zeigt den Verlauf laufend als Liste und im Ergebnis einklappbar („Verlauf“). `job.message` unverändert (Characterization-Test). **Nachtrag D.12c (2026-09-28):** bei Single-Downloads erscheinen jetzt auch die feinen Metadaten-Schritte (Cache, Künstler, Titel, Genre, Lyrics, Cover, Album & Jahr, ReplayGain, Bibliothek, Tags) als „Metadaten: …“ im Verlauf — über einen task-lokalen Schritt-Melder (`services/jobs/step_context.py`, `contextvars`, nötig wegen Singleton + parallelen Jobs), `EnhancedMetadataProcessor` ruft an seinen bestehenden INFO-Log-Stellen `report_step()` auf (ohne Melder wirkungslos: Telegram-Pfad/`scripts/` unverändert; Melder-Fehler werden geschluckt). Keine Signaturänderung in der P0-Kette. Bei Playlists bewusst weiterhin nur Meilensteine + ein Eintrag pro Track (MAX_JOB_EVENTS). Tests: `tests/test_job_registry.py` (+10), `tests/test_control_center_download_jobs.py` (+1), `tests/test_control_center_ui.py` (+1).

**Quelle:** D.12-Analyse 2026-09-28, diese Zeile **Nachtrag D.12b.2 (2026-09-29):** `[JOB <8 hex>]`-Präfix gilt jetzt auch für die download-internen Log-Zeilen (`YoutubeDownloader`, `pipeline_core`, `download_utils`, `DownloadExecutor` — ~109 Records pro Download). Additiv über `services/jobs/job_context.py` (ContextVar, `bind_job()`), `logger.py::_JobIdFilter` (an den Root-Handlern) + konditionales Rendering im `ColoredFormatter` (Doppel-Präfix-Vermeidung für JobRegistry-Zeilen). `_run_download_job()` als Wrapper um `_run_download_job_impl` (Body unverändert). Reader extrahiert das Token aus der Message (`_JOB_RE`, deckt beide Positionen ab), neues Feld `LogEntry.job_id`, Filter `read_logs(..., job_id=...)` / `?job=<id>`. Kein LoggerAdapter, keine Signaturänderung, kein neues Logging-System, keine Migration alter Logs. Tests: `tests/test_job_context.py`, `tests/test_logger_job_id_filter.py`, `tests/test_logs_reader_job_filter.py`.

<a id="f-224"></a>
### F-224

**ID:** — (Familie im Control Center; Login ohne Telegram)

**Status:** Familie: OPEN (DEFER bestätigt 2026-09-28); Login: CLOSED (2026-09-28, Backlog 9 umgesetzt)

**Priorität:** P3 (Familie) / war P2 (Login)

Familie: Fachlogik in `services/family/*`, keine CC-Route (Nutzerentscheidung 4: zurückgestellt). **Login umgesetzt:** Anmeldung mit Navidrome-Benutzer, auch ohne Telegram-Konto — `services/clients/navidrome_api.py::verify_navidrome_credentials()` (Navidrome `POST /auth/login`, Passwort nie in URL/Log), `services/web_auth.py` (Zuordnung Navidrome-Benutzer → genau ein Eintrag in `user_data.json`, sonst abgewiesen; einheitliches „invalid“ für falsches Passwort und nicht freigeschaltete Konten; Rate-Limit 5 Fehlversuche/15 min pro Benutzername und pro IP, speicherbegrenzt; Rolle höchstens ADMIN), Web-Benutzer ohne Telegram mit **negativer ID** (`services/user_admin.py::create_web_user()`, `POST /api/v1/admin/web-users`, nur Admin, Rolle höchstens admin) — alle bestehenden Stellen mit `int`-Nutzer-ID bleiben unverändert. Session-Cookie trägt zusätzlich `auth`; Cookies ohne dieses Feld gelten als Telegram (bestehende Sessions gültig), unbekannte Werte werden restriktiv behandelt. Betriebsvoraussetzung: nginx muss `X-Forwarded-For` setzen, sonst wirkt das IP-Limit global (`docs/infrastructure/REVERSE_PROXY.md` §2/§4a). Tests: `test_web_auth.py` (19), `test_control_center_navidrome_login.py` (9), `test_control_center_admin_api.py` (+5), UI (+2).

**Quelle:** Audit Backlog 7, 9; `docs/audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md` §18

<a id="f-225"></a>
### F-225

**ID:** — (Control Center ohne Abmelde-Funktion)

**Status:** CLOSED (2026-09-28, Nutzerfund nach Backlog 9)

**Priorität:** war P2

Beim Test des Navidrome-Logins aufgefallen: das CC hatte weder Endpunkt noch Button zum Abmelden (mit Telegram-Login unauffällig, mit Web-Benutzern an fremden Geräten eine echte Lücke). **Fix:** `POST /api/v1/auth/logout` (Same-Origin-Check, idempotent) löscht `cc_session` mit identischem Path/Flags wie beim Setzen (Subpath hinter nginx), Button „Abmelden“ in der Kopfzeile. **Bewusste Einschränkung:** stateless HMAC-Session ohne Server-Speicher — eine vorher kopierte Cookie-Kopie bliebe bis zum Ablauf (7 Tage) gültig; serverseitiges Widerrufen wäre eine eigene Entscheidung (Session-Speicher). Tests: `test_control_center_logout.py` (4, ohne Fix alle rot), UI (+1).

**Quelle:** `docs/infrastructure/REVERSE_PROXY.md` §4a

<a id="f-226"></a>
### F-226

**ID:** — (Control Center: uneinheitliche UI — Listen-/Leer-/Lade-/Fehlerzustände, Status-Farben, `confirm()` vs. Modal, Inline-JS in Library/Artist-Detail, `/metadata`-Stub, Logs/Logger getrennt)

**Status:** IN_PROGRESS (2026-09-29; gestartet 2026-09-28, CC-UI-0; alle Seiten-PRs abgeschlossen)

**Priorität:** P3

Inventur U1–U18 in `docs/audits/CONTROL_CENTER_UI_INVENTORY_2026-09-28.md`. Keine Funktionslücke, nur Darstellung/Wartbarkeit. UI-Standard festgelegt (2026-09-28, `docs/control-center/UI_STANDARD.md`, aus Entwurf D). **CC-UI-1 umgesetzt (2026-09-28):** Icon-Sprite, dunkel als Standard + Umschalter + Türkis, Shell, Helfer `ccIcon`/`ccStatusBadge`/`ccStatusKind`/`ccState`/`ccApi`/`ccConfirm`/`ccToast`/`ccSetTheme` (additiv; U18 erledigt). **Overview erledigt (2026-09-28):** Seitenkopf/Kennzahlen/Karten/Schnellzugriff nach Standard, Tabler-Icons statt Emojis, Verlauf „Zuletzt“ als Tabelle mit deutschen Status-Badges, Health-Balken als Tabler-`progress` mit Farbe nach **Status** statt Score-Schwelle (Nutzerentscheidung; z. B. GOOD 85 vorher gelb, jetzt grün), Handy-Header einzeilig, `.btn-link` auf Türkis (Tabler färbt fest blau). Nebenbei behoben: (a) Karte „Aufmerksamkeit“ blieb bei Fehler von `findings/summary` dauerhaft auf „Lädt…“ (stiller Rückfall) — jetzt Fehlerzustand mit „Erneut versuchen“; (b) `metric-warn`/`metric-critical` hatten keine CSS-Regel, die 70-%/90-%-Warnfarben der Kennzahlen waren nie sichtbar — jetzt `text-warning`/`text-danger` (Schwellen unverändert). Nur von der Overview genutzte Alt-Klassen entfernt (`overview-dominant`, `overview-compact`, `activity-*`, `health-bar*`). Tests: `tests/test_control_center_overview_page.py` (am alten Stand 23 von 26 rot). **Downloads erledigt (2026-09-28):** Kennzahlen/Formular/Karten nach Standard, eigene Icon-Sammlung `_DL_ICON_PATHS` durch Sprite ersetzt, aktiver Job als Karte mit Status-Badge und **Phasen-Schrittfolge** (Prüfung/Download/Metadaten/Abschluss, abgeleitet aus den Job-Meldungen von `routers/jobs.py::_run_download_job()`, dort per Test festgeschrieben), Job-Verlauf (`Job.events`) im **Seitenpanel** statt Liste/`<details>` (Nutzerentscheidung), **„Abbrechen“ nur nach Bestätigung** (`ccConfirm`, vorher ohne Nachfrage; Netzwerkfehler als Toast statt `alert()`), Toast „Download gestartet“, Verlauf als Tabelle mit deutschen Status-Badges und Metadaten-Badges (Handy: Spalte ausgeblendet), „Auffällig“ als `list-group`, Leer-/Ladezustände über `ccState`. Endpunkte, Polling (1 s / 30 s), Rehydrate über `localStorage` und alle Berechnungen unverändert. Nicht mehr genutzte Alt-Klassen entfernt: `attention-*`, `badge-status-*` (CSSOM-geprüft, nur diese 18 Regeln). Tests: `tests/test_control_center_downloads_page.py` (21, am alten Stand alle rot); `test_downloads_js_renders_job_events_escaped` bewusst auf Seitenpanel umgestellt. **Administration erledigt (2026-09-28):** System-Status als Kennzahl-Karten mit Bot-Badge (Fix: Service-Name wurde doppelt escaped), Bereiche „Betrieb“/„Nutzer“ nach Standard, 3× `window.confirm()` durch `ccConfirm` ersetzt (Bot-Neustart, Duplikat-Cache leeren, Backup löschen), **neu: Bestätigung beim Aktivieren des Wartungsmodus** (Nutzerentscheidung; Deaktivieren ohne Nachfrage), Rückmeldungen als Toasts, Backup-Liste als Tabelle mit Sprite-Icon, Duplikat-Statistik/Sitzungszähler/Fehlerstatistik als `datagrid`, Schwere als Status-Badge, Snapshot-Stand als Badge, Nutzerliste als Tabelle (Rollenfarben wie bisher, Emoji entfernt), Nutzer-Statistik im **Seitenpanel** (Nutzerentscheidung). `ccApi` sendet für schreibende Requests zusätzlich `X-Requested-With` wie die bisherigen Admin-Aufrufe. Tests: `tests/test_control_center_admin_page.py` (17, am alten Stand 16 rot); `test_admin_page_has_duplicate_cache_card` bewusst auf `ccConfirm`/`ccApi` umgestellt. **Health erledigt (2026-09-28):** gezielter Umbau, da Tab-/Findings-/Kennzahlen-Struktur bereits Tabler-basiert und durch `tests/test_health_page_layout_a.py` festgeschrieben ist. Alle 14 Browser-Dialoge ersetzt: Akzeptieren/Als repariert markieren über den neuen Helfer `ccPrompt` (**ein** Dialog mit Eingabefeld statt `prompt()` + `confirm()`, Grund Pflicht, Notiz optional — Nutzerentscheidung), Zurücknehmen/SAFE_AUTOMATIC/L3 über `ccConfirm`, **neu: Nachfrage beim Abbrechen der SAFE_AUTOMATIC-Reparatur** (Nutzerentscheidung), Fehler/Erfolg als Toasts statt `alert()`. Einheitliche Job-Anzeige (Status-Badge, Balken, Meldung) für Health-Scan/SAFE_AUTOMATIC/L3, Log-Auszug im Terminal-Stil (`.cc-terminal`) statt Inline-`<pre style>`, Seitenkopf nach Standard, Icons statt Emojis, Platzhalter statt „Lädt…“, laufende Jobs türkis. Tests: `tests/test_control_center_health_page.py` (23, am alten Stand 18 rot); `test_finding_copy_puts_code_message_and_path_on_clipboard` bewusst auf „Kopiert“ ohne ✓ umgestellt. Offen bleibt unverändert der P3-Punkt „Repair-Statistik weist UNRESOLVED nicht separat aus“ (Schema-Änderung). **Logs/Logger erledigt (2026-09-28):** beide Seiten bleiben (U15), gemeinsamer Kopf `_logs_header.html` mit Reitern „Logdateien“ (`/logs`) / „Logger-Einstellungen“ (`/logger`), **nur noch ein Sidebar-Eintrag „Logs“**, aktiv auf beiden Seiten (Nutzerentscheidung; Eintrag „Logger“ entfällt). /logs: Inline-Script nach `static/pages/logs.js` ausgelagert (U1), Log-Zeilen im Terminal-Stil (`.cc-terminal`, Level-Farbe über `cc-t-*`), ERROR/WARNING-Zähler als Status-Badges, Leerzustand über `ccState`. /logger: Logik unverändert, `window.confirm()` vor „Konfiguration anwenden“ durch `ccConfirm` ersetzt (Text inkl. Hinweis auf ungespeicherte Änderungen unverändert), Hinweis-Titel mit Icon statt ⚠/✓/⏳, Toasts nach Speichern/Anwenden, Platzhalter statt „Lädt…“, Refresh-Button in die Runtime-Karte. Tests: `tests/test_control_center_logs_page.py` (neu) + 3 neue in `tests/test_logger_js_config_controls.py` (am alten Stand 13 rot); bewusst angepasst: Sidebar-Test „Logger“ → Erreichbarkeit über Reiter, `NAV_ICONS` ohne `adjustments`, 5 Titel-Asserts ohne Symbol, `test_logs_page_has_filter_and_content_panels` prüft `logs.js`. Ungenutzte Alt-Regeln `.badge-CRITICAL/ERROR/WARNING/SUSPECTED/INFO` bleiben bis zum Library-/Statistics-Schritt stehen. **Statistics erledigt (2026-09-28):** Seitenkopf/Kennzahlen/Karten nach Standard, ~30 Emojis und 6 Inline-SVGs durch Sprite-Icons ersetzt (neu: `dna`, `disc`, `repeat`, `flame`, `clock`, `heart`, `sunrise`, `sunset`, `microphone`), Genre-Emoji-Zuordnung `_getGenreEmoji()` entfällt (Nutzerentscheidung), Laden über `ccApi` + `ccState` (fehlender Navidrome-Benutzer → Leerzustand statt roher Meldung, Serverfehler mit „Erneut versuchen“), Balken türkis. **Music DNA als Blickfang** (Nutzerentscheidung): Hero-Karte direkt unter den Kennzahlen mit Profil-Highlights (Genre, Heavy Rotation, Tageszeit-Spitze, Repeat-Rate), Tageszeit als 4 Kacheln mit Balken. Behoben: Kennzahl „Genres“ zeigte `top_genres_pct.length` (auf `top_n`=5 gekappt, also nie die Genre-Anzahl) — jetzt „Top-Genre“ (Name + Anteil, keine API-Änderung, Nutzerentscheidung); Kennzahlen zeigen ihren Bezug (Plays = gewählter Zeitraum, Songs/Repeat-Rate/Top-Genre = All-Time), vorher nicht erkennbar. Endpunkte, Berechnungen und Zeitraum-Schalter unverändert. Nur von Statistics genutzte Alt-Klassen entfernt (`card-compact*`, `metrics-grid`, `kpi-icon*`, `card-accent*`, `page-header-icon`). Tests: `tests/test_control_center_statistics_page.py` (9, am alten Stand alle rot); `test_statistics_page_has_all_panels` bewusst auf `ccApi` umgestellt. **Library L1 erledigt (2026-09-28):** Library + Artist-Detail in 4 Schritten (Nutzerentscheidung): L1 Verschieben, L2 Library-Übersicht, L3 Artist-Detail nach Standard, L4 Metadaten-Editor modernisieren (Entwurf zuerst). L1: Inline-JS **byte-identisch** nach `static/pages/library.js` (462 Zeilen) und `static/pages/library_artist.js` (1701 Zeilen) verschoben (U1, per Byte-Vergleich gegen den alten Template-Stand geprüft, keine Jinja-Ausdrücke im Skript). `/metadata` leitet per 307 auf `/library` um (U16, Nutzerentscheidung; Stub-Template entfernt, Proxy-Prefix wird übernommen, ungültige Prefixe verwirft `normalize_prefix()` — kein offener Redirect). Bestehende Tests lesen das Skript jetzt aus den JS-Dateien (5 Testdateien: nur Lade-Stelle umgestellt; `tests/test_control_center_ui.py`: 45 Stellen über den Helfer `_page_with_scripts()`, der Seite + eingebundene Seiten-Skripte liefert, also denselben Inhalt wie vorher). Ergebnis unverändert: 388 passed / 8 skipped vor und nach der Verschiebung. Neu: `tests/test_control_center_library_page.py` (8, am alten Stand alle rot). **Library L2 erledigt (2026-09-28):** `/library` als **Metadaten-Werkstatt** (Nutzerentscheidung: „rein Metadaten bearbeiten, aktualisieren“ — modern, so benutzerfreundlich wie möglich). Kopf/Kennzahlen/Karten nach Standard, Emojis und Inline-SVGs durch Sprite ersetzt (neu: `edit`, `filter`, `scan`). **Neu ohne API-Änderung** (nutzt `issue_codes` je Artist aus dem persistenten `artists-overview`-Report): Themen-Filter für die Artist-Liste (Alle / Mit offenen Themen / je vorkommendem Thema mit Anzahl), Spalte „Themen“ (Anzahl offen, Klartext im Tooltip), „Bearbeiten“-Link je Zeile; Klick auf ein Thema in „Aufmerksamkeit“ filtert die Artist-Liste darauf und springt hin. Live-Scan: Tracks/Artists/Alben als Tabellen (statt `row-list`, U2/U17 für diese Seite) mit Bearbeiten-Link (Tracks nur mit `artist_directory`), Mapping-Zusammenfassung als `datagrid`, Button-Gruppe, Zustände über `ccState`/`ccApi`. Seitengröße 15 + „Weitere laden“, Sortierung, Punkt-Anzeige Health (Schwellen 90/70), Scan nur auf Klick unverändert. **Behoben:** (F1) „Findings öffnen“ zeigte auf `/findings` — die Seite gibt es nicht (404), jetzt `/health#findings-content`; (F2) ohne Health-Report (`/health/cached` 404) oder bei Fehler blieben Health- und Aufmerksamkeit-Karte dauerhaft auf „wird geladen …“ — jetzt Leerzustand bzw. Fehler mit „Erneut versuchen“; (F3) der Stale-Hinweis wurde bei jedem Neuladen zusätzlich eingefügt — jetzt fester Platz. Ungenutzte Alt-Regeln `counts-grid`, `empty-note-ok` entfernt; `row-list`/`row-item`/`row-count` bleiben bis L3 (Artist-Detail). Bekannt, nicht Teil von L2: `_issueIcon()` (common.js, auch von Health genutzt) liefert noch Emojis. Tests: 12 neue in `tests/test_control_center_library_page.py` (am alten Stand alle rot); `test_library_page_has_maintenance_quick_access_tile` bewusst auf Sprite-Icon umgestellt. **Library L3a erledigt (2026-09-28):** L3 in zwei Schritte geteilt (Nutzerentscheidung): L3a Seitengerüst, L3b Dialoge + Wartung; der Ablauf im Bereich „Metadaten bearbeiten“ bleibt bis L4 unverändert. L3a: Kopf mit Breadcrumb und Sprite-Icons, Kennzahl-Karten statt `.tiles` (Health-Farbe nach denselben Schwellen 90/70 wie der Punkt in der Library-Liste: grün/gelb/rot — vorher war 70–89 grün), Alben und Tracks als Tabler-`list-group` (Name gekürzt, Anzahl/Score als Badge, Themen-Badge mit Klartext im Tooltip, Stift-Button), Track-Detail als **Tabler-Offcanvas** statt eigenem Drawer (IDs unverändert; Fokus-Falle/Escape/Backdrop übernimmt Tabler, die eigene ~40-Zeilen-Tastaturlogik entfällt; Fokus kehrt nach dem Schließen zur Track-Zeile zurück, nach einer Drawer-Aktion bewusst nicht), Felder als `datagrid`, Themen als Status-Badges, Laden über `ccApi` + `ccState` (unbekannter Artist → Leerzustand mit Zurück-Link). Ungenutzte Alt-Regeln entfernt: `.tiles`/`.tile*`, `.artist-master-detail`, `.track-row-wrap`, `button.select-row`, `.drawer-overlay`, `.track-drawer*`. Tests: `tests/test_control_center_artist_page.py` (10, am alten Stand 9 rot — der 10. prüft die schon bestehende Admin-Schranke); bewusst angepasst: 3 Tests in `test_artist_detail_master_view.py` (Kennzahlen, aktiver Album-Eintrag, Themen-Zähler), 3 in `test_control_center_ui.py` (Track-Zeile, Offcanvas statt Overlay, Tastatur-Semantik über Offcanvas). **Library L3b erledigt (2026-09-28):** alle 10 `confirm()` über `_artistConfirm()` → `ccConfirm`-Modal (erste Zeile des bisherigen Texts = Titel, Rest = Text, Wortlaut unverändert; ohne Tabler-Modal weiterhin der Browser-Dialog), 6 Pflichtfeld-`alert()` → Hinweis direkt am Feld (`is-invalid` + `invalid-feedback`, Nutzerentscheidung; beim Titel wird das tatsächlich fehlende Feld markiert), 2 Fehler-`alert()` beim L3-Job-Start → Toast, Ergebnisse als Tabler-Alerts, Job-Fortschritt mit Badge + Balken, laufende Aktionen mit Spinner, Tag-Vorschau als `list-group` mit Diff unter dem Dateinamen, alle Emojis in Template/JS durch Sprite-Icons ersetzt (auch in den Album-/Track-Auswahllisten), `<summary>` ohne Inline-Style. Ablauf (Tabs, Vorschau → Ausführen) bewusst unverändert bis L4. **Behoben:** (a) Erfolgsmeldung verschwand sofort — siehe eigene CLOSED-Zeile; (b) `.row-count`-Überlauf der Tag-Vorschau (U17) — siehe dortige Zeile. Ungenutzte Alt-Regeln `row-list`/`row-item`/`row-main`/`row-count`/`a.row-item` entfernt. Tests: 9 neue in `tests/test_control_center_artist_page.py` (am L3a-Stand 8 rot, der 9. prüft den schon vorhandenen Browser-Dialog-Rückfall); bewusst angepasst: 4 Asserts `window.confirm(` → `_artistConfirm(` (`test_control_center_ui.py` ×2, Genre-Mapping, Genre-Revalidierung), `ccIcon`-Stub in den isoliert laufenden Harnesses von Duplikat-Check und Genre-Revalidierung. **Library L4 erledigt (2026-09-29):** Metadaten-Editor nach freigegebenem Entwurf `docs/designs/control-center-ui/l4-metadaten-editor.html` — **Seitenpanel** (Tabler-Offcanvas, Handy volle Breite) mit Reitern Artist/Titel/Album/Genre/Duplikate, geöffnet über „Metadaten bearbeiten“ im Seitenkopf (nur Admin), Stift, „Album bearbeiten“ und Track-Detail direkt am passenden Reiter. Karten „Metadaten bearbeiten“ und „Library-Wartung“ entfallen (Nutzerentscheidung): Casing → Reiter Artist, Legacy-Genre + Last.fm-Revalidierung → Reiter Genre, Duplikat-Check → Reiter Duplikate, **L3-Reparatur nur noch auf der Health-Seite** (derselbe Endpunkt `POST /api/v1/jobs/repair-level3`, dort nur bei offenen L3-Befunden). **Vorbelegte Felder** (Artist-Name; Albumname/Albuminterpret aus den häufigsten Tag-Werten des Albums; Titel des gewählten Tracks), **automatische Vorschau** 0,6 s nach der letzten Eingabe (Vorschau-Endpunkte sind read-only: `dry_run=True`, kein Backup, Journal nie geschrieben), veraltete Antworten werden per Laufnummer verworfen, unveränderte Werte lösen keinen Request aus, Übernehmen-Button zeigt die Zahl betroffener Dateien. **Titel direkt in der Trackliste** (ein Track zur Zeit, das Dropdown entfällt). **Album-Reiter mit einem Übernehmen** für Albumname + Albuminterpret: eine Bestätigung mit Alt → Neu je Feld, danach nur die geänderten Felder über die bestehenden zwei Endpunkte nacheinander. Genre-Reiter in Schritten (1 Mapping, 2 Tags schreiben — Vorschau lädt beim Öffnen). Alle Endpunkte unverändert. Tests: 9 neue in `tests/test_control_center_artist_page.py` (am L3-Stand alle rot; u. a. Entprellung, veraltete Vorschau, Album mit einer Bestätigung, Titel-Liste, Admin-Schranke); bewusst angepasst: 14 Tests in `tests/test_control_center_ui.py` (Wartungs-Karte/L3 → Editor-Reiter bzw. Health-Seite, Album-Übernehmen, Titel-Liste) und L3a/L3b-Tests (Drawer-Aktion „Duplikate“ statt „Wartung“, Repair-Tests → `test_l3_repair_is_no_longer_on_the_artist_page`). **Library + Artist-Detail damit abgeschlossen.** **Overview O2 (2026-09-29, Nutzerfreigabe Punkte 1–3):** Schnellzugriff-Text Library „Metadaten prüfen und bearbeiten“, neue Kachel Statistics (4 Kacheln), Karte „Aufmerksamkeit“ mit Link „In der Library bearbeiten“ (`/library?issue=__any`, `library.js` übernimmt den Parameter einmalig in den Problem-Filter), Block „Heute gehört“ in der Library-Karte (`GET /api/v1/statistics/me/timeline`, nur Lesen; 404 → kein Navidrome-Benutzer, Fehler → Hinweis). Tests: 8 neue (am alten Stand rot), bewusst angepasst `test_loads_only_the_known_cheap_endpoints` (+ Timeline). **Navidrome N1 erledigt (2026-09-29, Nutzerfreigabe; Entscheidungen: Player nur auf der Navidrome-Seite, Scrobble in N5, Konto aus der Bot-Konfiguration, Zugriff wie bisher):** Musik-Bereich im Stil von Symfonium nach Ziellayout. Kopf mit Suche, Status-Badge (Online/Offline + Artist-Zahl) und Scan (Ausgabe im Seitenpanel `#navidrome-scan-offcanvas`, Ergebnis als Toast), Pill-Reiter Start/Artists/Alben/Genres/Playlists/Favoriten (eigene Umschaltung, Inhalte laden beim ersten Öffnen), **Startseite mit Regalen** (Zuletzt hinzugefügt, Zufällig für dich mit „Neu mischen“, Deine Artists, Favoriten nur bei favorisierten Alben; jedes Regal lädt unabhängig, Fehler nur im jeweiligen Regal mit „Erneut versuchen“), Cover-Kacheln mit Platzhalter-Icon und runde Artist-Bilder, Raster mit „Mehr laden“ statt Blättern, Genres als Chips, Playlists als `list-group` mit Anlegen/Umbenennen/Löschen über `ccPrompt`/`ccConfirm` + Toasts (statt `prompt()`/`confirm()`/`alert()`), Suche im Kopf (Ergebnisse gruppiert, leeres Feld → zurück zum vorigen Reiter, veraltete Antworten werden verworfen). Alle Lesezugriffe über `ccApi` (behebt nebenbei: `_navFetch` las `body.detail`, der Fehlerhandler liefert aber `{"error": …}` — Fehlermeldungen kamen bisher nur als „HTTP 500“ an). „Zufällig für dich“ ohne neuen Endpunkt: zufällige Songs → deren Alben (max. 8, parallel; fehlschlagende übersprungen). Neue Icons `plus`, `shuffle`, `playlist`, `star`; Artist-Karten-Farben auf Theme-Akzent. **Bewusst unverändert bis N2:** Detailansichten (Artist/Album/Song/Genre/Playlist) im Modal-Stack samt Emojis dort; keine Backend-Änderung. Tests: `tests/test_control_center_navidrome_page.py` (neu). **Navidrome N2 erledigt (2026-09-29, Nutzerfreigabe):** Detailansichten als eigene Seiten per Hash-Routing statt Modal — `#/artist/ID`, `#/album/ID`, `#/song/ID`, `#/genre/NAME`, `#/playlist/ID`, `#/top/ARTIST-ID`. Alle Kacheln/Zeilen/Chips sind echte Links (Browser-Zurück, Neu laden, Link kopieren, Deep-Link ohne Startseiten-Laden funktionieren); „Zurück“-Button führt zur Übersicht des zuletzt genutzten Reiters. Artist: runder Avatar, Alben-Raster, Top-Songs-Link. Album: großes Cover, Artist-Link, Jahr/Songs/Dauer, Trackliste. Song: Cover + Datagrid (Dauer, Genre, Jahr, Play-Count) statt Modal. Playlist-Seite mit Umbenennen/Löschen (nach Löschen zurück zur Playlist-Liste, nach Umbenennen Seite neu geladen). Modal-Stack, Breadcrumb und alle Emojis in navidrome.js/-Template entfernt (Test: Datei emoji-frei). 404 → „Nicht gefunden“, sonst Fehler mit „Erneut versuchen“; veraltete Antworten werden verworfen. Keine Backend-Änderung. Tests: `tests/test_control_center_navidrome_page.py` (34, +11 für N2); bewusst angepasst: Kachel-Asserts (Hash-Link statt `data-id`), Layout-Test (kein Modal). **Navidrome N3 erledigt (2026-09-29, Nutzerfreigabe) — Stream-API, noch ohne Player-UI:** neuer Endpunkt `GET /api/v1/navidrome/stream/{song_id}` (Audio-Proxy wie der Cover-Proxy, gleiche Zugriffsstufe USER über den Router; Session-Cookie ist `samesite=strict`, HttpOnly). Neuer Client-Aufruf `NavidromeAPI.open_stream()` (Subsonic `stream`, `format=raw` = keine Transkodierung, damit Spulen funktioniert). **Sicherheit (CLAUDE.md §12):** Subsonic-Zugangsdaten (u=/p=) bleiben serverseitig — weder in Antwort noch Header noch Log; kein `raise_for_status()` (dessen Meldung enthielte die URL samt Passwort), Verbindungsfehler maskiert und ohne Original-Exception, Fehlerlogs nur mit Song-ID/Status/Exception-Klasse, Upstream-Body wird nie weitergereicht. Nur Standard-Header werden durchgereicht (Content-Type/-Length/-Range; dazu `Accept-Ranges` und `Cache-Control: private, no-cache`). Eingabe-Härtung: Song-ID nur `[A-Za-z0-9_-]{1,64}` (sonst 422), `Range` nur als genau ein Bereich (`bytes=a-b`, `a-`, `-n`; sonst wird die ganze Datei geliefert). Fehlerabbildung: Upstream 404/400 oder Subsonic-Code 70 → 404, 416 → 416, Auth-/Serverfehler/Nicht-Audio → 502 (Subsonic meldet Fehler oft als HTTP 200 + JSON — wird nicht als Audio ausgeliefert). Upstream-Verbindung wird immer geschlossen (auch bei Abbruch/Client-Trennung). Tests: `tests/test_control_center_navidrome_stream.py` (26); zusätzlich Ende-zu-Ende gegen einen lokalen Fake-Navidrome geprüft (1 MiB byte-identisch, Range 206 mit korrektem Content-Range, 404/422, Passwort nie in Antwort/Log). Bekannt/bewusst offen: kein Limit paralleler Streams pro Nutzer, kein `HEAD`. **Navidrome N4 erledigt (2026-09-29, Nutzerfreigabe; Entscheidungen: Warteschlange bleibt über Neuladen erhalten ohne Autoplay, Player für alle Rollen die den Navidrome-Bereich nutzen dürfen):** Player nur auf der Navidrome-Seite (`static/pages/navidrome_player.js`, lädt vor `navidrome.js`), Wiedergabe über den N3-Stream-Endpunkt — der Browser kennt nur das Session-Cookie. Feste Player-Leiste (Desktop: Cover, Titel/Artist-Links, Shuffle, Zurück, Play/Pause, Weiter, Repeat off/alle/ein Titel, Zeitleiste zum Spulen, Lautstärke, Warteschlange; Handy: Mini-Player mit Fortschrittsbalken, Antippen öffnet den Vollbild-Player), Warteschlange als Seitenpanel (springen, entfernen, leeren, Summe), Media Session (Sperrbildschirm/Medientasten: Titel, Artist, Cover, Play/Pause/Vor/Zurück/Spulen). Songzeilen: Klick = ab hier abspielen (Enter/Leertaste bei Fokus), „+“ = ans Ende der Warteschlange, Info-Symbol = Songseite; Detailseiten (Album, Playlist, Genre, Top Songs) mit „Abspielen / Zufällig / Als Nächstes“, Songseite mit „Abspielen / Als Nächstes“; der laufende Titel ist in den Listen markiert. Shuffle mischt die Warteschlange (laufender Titel bleibt vorn) und stellt beim Ausschalten die Originalreihenfolge wieder her; „Als Nächstes“ bleibt in beiden Reihenfolgen konsistent. Fehlerhafte Titel: Toast + automatisch der nächste, scheitern alle hintereinander bleibt der Player stehen (keine Endlosschleife). Persistenz (localStorage `cc-nav-player-v1`): nur Titel-Metadaten/IDs, Position, Shuffle/Repeat, Lautstärke — keine URLs, keine Zugangsdaten; kaputte/manipulierte Einträge (ungültige IDs, falsche Version, Werte außerhalb des Bereichs) werden verworfen oder auf Standard gesetzt; Warteschlange auf 500 Titel begrenzt. Cover: Album-Cover, sonst Album-ID, sonst Song-ID (Navidrome löst rohe IDs auf). Keine Backend-Änderung. Tests: `tests/test_control_center_navidrome_player.py` (28, echte Player-Logik in node mit Fake-Audio/Media-Session/localStorage); zusätzlich im echten Browser gegen einen lokalen Fake-Navidrome mit WAV-Ton geprüft (Wiedergabe läuft, Spulen über Range landet bei 21 s, Weiter, Warteschlange, Neuladen ohne Autoplay; 1400 px und 420 px ohne JS-Fehler/Überlauf). Bekannt/bewusst offen: Warteschlange nicht per Drag umsortierbar; keine Tastenkürzel; Wiedergaben zählen noch nicht in Navidrome/Statistics (Scrobble kommt mit N5); Tabs im Browser teilen keinen Player-Zustand (jeder Tab hat sein eigenes Audio-Element). **Navidrome N5 erledigt (2026-09-29, Nutzerfreigabe) — Favoriten, Scrobble, Zur Playlist hinzufügen (Navidrome-Ausbau damit abgeschlossen):** Neue Endpunkte (alle USER + Origin-Check wie Playlist-CRUD, Song-/Playlist-IDs nur `[A-Za-z0-9_-]{1,64}`, sonst 422): `PUT`/`DELETE /api/v1/navidrome/favorites/{kind}/{item_id}` (kind = song 2026-12-21: neue Music-Intelligence-Ansichten an den Standard angeglichen (`ccKpi`, `ccTags`, `list-group`, `empty`). | album | artist → Subsonic `star`/`unstar`), `POST /api/v1/navidrome/scrobble/{song_id}` (`{submission}`: false = „läuft gerade“, true = gezählte Wiedergabe), `POST /api/v1/navidrome/playlists/{playlist_id}/songs` (`{song_ids}`, 1–500, Subsonic `updatePlaylist` mit mehreren `songIdToAdd`). Subsonic meldet Fehler oft als HTTP 200 + `status=failed`: das wird geprüft (Code 70 → 404, sonst 502), Fehlertext/URL/Zugangsdaten gelangen nie in die Antwort. Antworten haben neu `starred` (Song/Album/Artist/Detailseiten; Subsonic liefert das Feld nur bei Favoriten, Standard `false` — additiv). **Scrobble im Player:** „läuft gerade“ einmal pro Titelstart (auch bei Wiederholung „ein Titel“), gezählte Wiedergabe nach 50 % der Dauer bzw. spätestens nach 4 min tatsächlich gehörter Zeit, Titel unter 30 s zählen nie; gehört wird nur normales Abspielen (Spulen zählt nicht); Fehler beim Scrobble bleiben still (die Wiedergabe soll nie daran scheitern). Einordnung Statistik: der `PlayHistoryPoller` erfasst über `getNowPlaying` (das „läuft gerade“ macht Browser-Wiedergaben für ihn sichtbar), der Play-Count in Navidrome entsteht über die gezählte Wiedergabe. Alle Browser-Wiedergaben laufen über das Navidrome-Konto der Bot-Konfiguration (Entscheidung 3). **Oberfläche:** Stern für Song-, Album- und Artist-Seite sowie für den laufenden Titel in der Player-Leiste (gefüllt, gold, wenn favorisiert; Zustand bleibt in der gespeicherten Warteschlange), „⋯“-Menü je Songzeile (Als Nächstes, Favorit, Zur Playlist hinzufügen…), „Zur Playlist“ für ganze Alben/Playlists/Genres/Top-Listen, Playlist-Auswahl als Dialog mit „Neue Playlist…“ (ohne Tabler-JS Nummernabfrage über `ccPrompt`), Favoriten-Tab und Start-Regal aktualisieren sich nach dem Umschalten; ab 500 Titeln wird gekürzt und darauf hingewiesen. Player-Leiste: Layout-Fehler behoben (Textblock schrumpfte nicht, `min-w-0` gibt es in dieser Tabler-Version nicht → eigene Regel), Lautstärke erst ab `xl`. Tests: `tests/test_control_center_navidrome_actions.py` (16, Backend), `tests/test_control_center_navidrome_player.py` (46, davon 18 neu für N5); zusätzlich Ende-zu-Ende im Browser gegen einen lokalen Fake-Navidrome, der alle Aufrufe mitschrieb (star Album/Song, updatePlaylist, scrobble false → true nach ~21 s, Zugangsdaten nur serverseitig, Passwort nirgends im Server-Log). Bekannt/bewusst offen: Zustand von Favoriten in der Player-Leiste kann veralten, wenn derselbe Titel anderswo (anderer Tab/Navidrome-App) geändert wird; „Zur Playlist“ fügt nur hinzu (kein Entfernen/Umsortieren, kein Erkennen von Duplikaten); `time` beim Scrobble setzt Navidrome selbst (Zeitpunkt der Meldung).

**Quelle:** `docs/audits/CONTROL_CENTER_UI_INVENTORY_2026-09-28.md`, `docs/control-center/UI_STANDARD.md` **Offen (2026-09-29):** manueller Browser-/Subpath-Durchlauf (nginx `/controlcenter/`) und Cleanup alter CSS-Klassen.

<a id="f-227"></a>
### F-227

**ID:** — (`control_center/static/common.css`: `//* …` (Z. 52) und `}* …` (Z. 118) — Regeln `#current-user` und `#navidrome-status` vom Browser verworfen)

**Status:** CLOSED (2026-09-28, CC-UI-1)

**Priorität:** war P3

Seit der Tabler-Migration `a82e998` (2026-09-22) begannen zwei Abschnittskommentare mit `//*` bzw. `}*` statt `/*`. Der Browser verwarf dadurch die jeweils folgende Regel komplett (im Chromium-CSSOM nachgewiesen: beide Selektoren fehlten, alle übrigen vorhanden). Fix: gültige Kommentare. Sichtbare Wirkung: Benutzeranzeige im Header und Navidrome-Statuszeile wieder grau/klein wie ursprünglich gedacht. Regressionstests: `tests/test_control_center_ui_shell.py::test_common_css_has_no_broken_comment_openers`, `::test_previously_dropped_rules_are_standalone_rules`.

**Quelle:** `control_center/static/common.css`

<a id="f-228"></a>
### F-228

**ID:** — (Mobile Navigation: Menü-Schalter `#sidebar-toggle` außerhalb des Bildschirms)

**Status:** CLOSED (2026-09-28, Fix direkt nach CC-UI-1)

**Priorität:** war P2

Bei 420 px liegt `#sidebar-toggle` bei x = −156 px (Chromium, Downloads-Seite): der Schalter sitzt innerhalb von `<aside id="sidebar">`, das `common.css` auf dem Handy per `transform: translateX(-100%)` aus dem Bild schiebt — damit ist die Navigation auf dem Handy nicht erreichbar. Am Stand vor CC-UI-1 identisch (Gegenprobe), also nicht dadurch verursacht. Bewusst nicht in CC-UI-1 behoben (Scope: nur additiv). **Fix:** Schalter in den Header verlegt (`d-md-none`, Icon `i-menu`, `aria-expanded` startet mit `false` und folgt dem Zustand), Hintergrund als echtes Element `#sidebar-backdrop` statt `body::after` — Schließen jetzt per Schalter, Tipp auf den Hintergrund, Escape oder Link (`common.js::_setSidebarOpen()`). Desktop unverändert. Browser (Chromium, 420 px): Schalter bei x = 8 px sichtbar, Menü öffnet/schließt, Navigation erreichbar. Regressionstests: `tests/test_control_center_ui_shell.py::test_mobile_menu_toggle_lives_in_header_not_in_sidebar`, `::test_mobile_backdrop_is_a_real_element_not_body_pseudo`, `::test_mobile_menu_opens_and_closes_with_aria_state` (am ungefixten Stand 11 rot).

**Quelle:** `control_center/templates/_base.html`, `control_center/static/common.css` (Mobile-Sidebar), `control_center/static/common.js::_initSidebarToggle()`

<a id="f-229"></a>
### F-229

**ID:** — (`control_center/static/pages/admin.js::pollBackupJob()`, Backup aus dem Control Center meldet nie Erfolg)

**Status:** CLOSED (2026-09-28, CC-UI Administration)

**Priorität:** war P2

Beim Umbau der Administration gefunden: `pollBackupJob()` verglich `job.status` mit `"succeeded"`/`"failed"`/`"cancelled"`, die API liefert aber `JobStatus.value` in Großbuchstaben (`services/jobs/models.py`, `control_center/schemas/jobs.py`). Folge: jedes Backup lief 60 × 1 s weiter und endete mit „Zeitüberschreitung beim Warten auf das Backup.“ — auch bei Erfolg (Backup war erstellt) und bei Fehler (echte Meldung ging verloren); die Liste wurde nicht neu geladen. Nur Anzeige betroffen, Backup selbst korrekt. Am alten Stand reproduziert (60 Abfragen, Zeitüberschreitung). Fix: Vergleich auf `SUCCEEDED`/`FAILED`/`CANCELLED`; Erfolg lädt die Liste neu und zeigt einen Toast, Fehler die echte Meldung. Regressionstests: `tests/test_control_center_admin_page.py::test_backup_job_succeeded_is_recognised_and_list_reloads`, `::test_backup_job_failed_shows_real_error`.

**Quelle:** `control_center/static/pages/admin.js`

<a id="f-230"></a>
### F-230

**ID:** — (`control_center/templates/logs.html`, /logs: ERROR-/CRITICAL-Level farblos)

**Status:** CLOSED (2026-09-28, CC-UI Logs/Logger)

**Priorität:** war P3

Eigene Regression aus PR #356 (CC-UI Downloads): beim Entfernen der `badge-status-*`-Regeln blieb im /logs-Inline-Script der zusammengesetzte Klassenname `badge-${…}` (ERROR/CRITICAL → `status-failed`) unentdeckt, die Level-Badges waren danach farblos (reine Darstellung). Behoben durch die Umstellung auf `static/pages/logs.js`: Level-Farbe über die Terminal-Klassen `cc-t-*`, Zähler als `ccStatusBadge`. Regressionstests `test_logs_js_has_no_composed_badge_class`, `test_render_logs_terminal_style_with_colored_levels` in `tests/test_control_center_logs_page.py`. Lehre: bei CSS-Aufräumen auch nach zusammengesetzten Klassennamen suchen.

**Quelle:** `tests/test_control_center_logs_page.py`

<a id="f-231"></a>
### F-231

**ID:** — (`control_center/static/pages/library_artist.js`, Artist-Detail: Erfolgsmeldung nach „Ausführen“ sofort wieder weg)

**Status:** CLOSED (2026-09-28, CC-UI Library L3b)

**Priorität:** war P2

Beim Testen von L3b gefunden und am alten Stand reproduziert: alle 7 Ausführen-Aktionen (Artist/Titel/Album/Albuminterpret bearbeiten, Genre setzen, Artist-Casing, Legacy-Genre) schrieben die Erfolgsmeldung und riefen danach `load…Preview()` auf — das leert als erstes das Ergebnisfeld, die Meldung war also nie sichtbar (Fehlermeldungen waren nicht betroffen, dort wird nicht neu geladen). Fix: erst Vorschau neu laden, dann Ergebnis setzen (Muster wie beim Genre-Mapping-Speichern), zusätzlich Toast „Änderungen geschrieben“. Regressionstest `test_execute_success_and_error_render_as_alerts`.

**Quelle:** `tests/test_control_center_artist_page.py`

<a id="f-232"></a>
### F-232

**ID:** — (`control_center/static/pages/logger.js::_loggerComputeModuleDiff()`, Logger: deaktivierte Module zeigen dauerhaft „Abweichung“)

**Status:** CLOSED (2026-09-29, Logger-Umbau)

**Priorität:** war P3

Auf dem Nutzer-Screenshot zeigte jedes Modul „Abweichung“. Ursache: der Bot setzt bei `enabled=false` nur `logger.disabled=True` und bricht ab (`handlers/enhanced_logger_menu_handler.py::_apply_module_config()`), Level/Handler werden nie angewendet — die Seite verglich sie trotzdem mit dem Runtime-Snapshot, die Abweichung war durch „Konfiguration anwenden“ nie auflösbar. Fix: für deaktivierte Module zählt nur an/aus. Am alten Stand reproduziert; Regressionstests `test_disabled_module_that_is_disabled_at_runtime_is_not_a_deviation`, `test_disabled_module_still_active_at_runtime_reports_only_the_enabled_change`. Zugleich Logger-Seite umgebaut (Nutzerfreigabe): Runtime in einer Karte, Anwenden-Leiste mit Zahl der echten Abweichungen (Button bleibt wie bisher immer aktiv — Neustart schreibt den Snapshot neu), Modulliste über volle Breite mit Schnellfiltern Alle/Abweichungen/Eigene Datei/Aktiv, „aus“ neutral grau statt rotem „disabled“, Modul-Details als Seitenpanel. Endpunkte/Neustart-Logik unverändert. Tests: 5 neue, `test_module_list_marks_disabled_module` bewusst auf „aus“ umgestellt.

**Quelle:** `tests/test_logger_js_config_controls.py`

<a id="f-233"></a>
### F-233

**ID:** — (Metadaten-Editor Artist-Detail: **Feature-Artists** nicht bearbeitbar)

**Status:** CLOSED (2026-09-29, Metadaten-Editor Schritt 3, PR #376)

**Priorität:** war P3

Im Editor (`library_artist.js`, Reiter Artist/Titel) lässt sich nur der Artist-Name als Ganzes setzen (`artist-rename`, schreibt ©ART/ARTISTS) — Feature-Artists (z. B. „feat. X“) können nicht gezielt hinzugefügt, entfernt oder korrigiert werden. Es gibt dafür weder Executor noch Endpunkt (`services/library_repair/executor.py` kennt nur `apply_artist_rename`/`apply_artist_casing`). Vorab zu klären: Tag-Ziel (ARTISTS-Liste vs. ©ART-String vs. Titel-Suffix), Zusammenspiel mit `services/metadata/artist_processor.py` und `mapping/auto_learned_featured_artists.json`, Scope (Track vs. Album). Umsetzung als eigener Schritt: Characterization → Executor mit dry_run/Backup wie die bestehenden → Endpunkt → Reiter im Editor.

**Quelle:** `control_center/static/pages/library_artist.js`, `services/library_repair/executor.py` **Nachtrag 2026-09-29 (Umsetzung):** Feature-Artists-Editor als dritter Block im Track-Bereich des L4-Metadaten-Editors. Tag-Ziel (D1): `©ART = [Haupt-Artist] + Features`, plus `ARTISTS`-Freeform identisch; `ARTISTS` wird geloescht, wenn Features leer. Backend: `services/library_repair/executor.py::apply_feature_artists_edit`, `maintenance_service.py::_validate_feature_artists` (Trim, max. 10, max. 200 Zeichen, kein `;`, kein „feat./ft./featuring“, case-insensitiv dedupliziert, leere Liste = alle entfernen), `current_feature_artists`, `preview_/execute_feature_artists_edit`. Router: `GET /feature-artists-edit/current` + `POST /preview` (Liste ⇒ POST) + `POST /execute`. D5: kein Auto-Learn. Tests: `TestFeatureArtistsEditFlow` (11) + 4 API-Tests + 1 JS-Test.

<a id="f-234"></a>
### F-234

**ID:** — (Metadaten-Editor Artist-Detail: **Tracknummer und Jahr** nicht bearbeitbar)

**Status:** CLOSED (2026-09-29, Metadaten-Editor Schritt 1+2, PR #374+#375)

**Priorität:** war P3

Der Editor bearbeitet Artist, Titel, Album, Albuminterpret und Genre — Tracknummer (trkn) und Jahr (©day) werden im Track-Detail nur angezeigt. Kein Executor/Endpunkt vorhanden (`maintenance_service.py` bietet preview/execute nur für Casing, Legacy-Genre, Set-Genre, Artist-Rename, Titel, Album, Albuminterpret). Health kennt die Themen bereits (`META_YEAR_MISSING`, `META_YEAR_INVALID`, `META_TRACK_NUMBER_MISSING`, `ALBUM_TRACK_GAP`). Denkbar: Jahr pro Album, Tracknummer pro Track bzw. als Album-Nummerierung; gleiches Muster wie Titel/Album (Vorschau read-only, Ausführen mit Backup, eine Bestätigung).

**Quelle:** `control_center/static/pages/library_artist.js`, `services/library_repair/maintenance_service.py` **Nachtrag 2026-09-29 (Jahr):** Jahr-Editor im L4-Metadaten-Editor implementiert — Reiter „Album“, drittes Feld neben Albumname/Albuminterpret, **ein** Übernehmen für alle drei Felder. Backend: `services/library_repair/executor.py::apply_year_edit` (Album-Scope, Atom `©day`), `maintenance_service.py::preview_/`execute_year_edit` mit `_validate_year` (4-stellig, `_YEAR_MIN`=1900 … aktuelles Jahr+1), Router `GET/POST /api/v1/admin/maintenance/year-edit/…`. Sicherheitsmodell wie Album-Edit (Backup, Sibling-Tmp, Fingerprint-Isolation, Audio-Essenz-Prüfung). D2: Volldaten wie „2024-05-17“ werden auf „2024“ gekürzt. D4: Dateiname bleibt unverändert (nur Tags). Tests: `TestYearEditFlow` (11) + 3 API-Tests. **Tracknummer weiterhin ausstehend.** **Nachtrag 2026-09-29 (Tracknummer):** Tracknummer-Editor im L4-Metadaten-Editor implementiert — im selben Track-Block wie der Titel, mit Hinweiszeile „Belegt im Album: …“. Backend: `services/library_repair/executor.py::apply_track_number_edit` (Ein-Track-Scope, Atom `trkn`, vorhandene Gesamtzahl bleibt erhalten), `maintenance_service.py::preview_/execute_track_number_edit` mit `_validate_track_number` (1..999), Router `GET/POST /api/v1/admin/maintenance/track-number-edit/…`. Sicherheitsmodell wie Titel-Edit (Backup, Sibling-Tmp, Fingerprint-Isolation, Audio-Essenz-Prüfung, `_WROTE_TO_DISK`-Journal). Ein „Übernehmen“ im Track-Block schreibt Titel und Tracknummer in einer Bestätigung nacheinander. D3: v1 einzeln (Album-Raster v1.1). D4: Dateiname bleibt unverändert. Tests: `TestTrackNumberEditFlow` (12) + 3 API-Tests + 1 JS-Test. **Feature-Artists: siehe Zeile 530 (eigener Eintrag).**

<a id="f-235"></a>
### F-235

**ID:** — (Control Center: **Mapping-Dateien** — die fünf bearbeitbaren Typen)

**Status:** CLOSED (2026-09-30, Mapping-Administration M1–M5, UI 5.0–5.4, B1–B4; Freigabe-Gates G3/G4/G6 beim Nutzer)

**Priorität:** war P3

Channel-Genre, Genre-Aliase, Genre-Overrides, Genre-Filter und Special-Channels sind im Control Center unter `/mappings` bearbeitbar: Vorschau/Diff, Etag, Allowlist, ADMIN, Backup vor jedem Schreiben mit Restore, atomarer Write mit Datei-Lock, Anzeige „gespeichert vs. vom Bot angewendet“, optionaler YAML-Editor mit strenger Prüfung. Plan und Abgleich: `docs/audits/MAPPING_COMPLETION_PLAN_2026-09-30.md`; Regeln: `docs/GENRE_SYSTEM.md` §3.1. Der Rest des ursprünglichen Ziels „alle Mappings“ steht in den folgenden Zeilen.

**Quelle:** `services/mapping_admin.py`, `control_center/routers/mapping_*.py`, `control_center/static/pages/mappings*.js`

<a id="f-236"></a>
### F-236

**ID:** — (Control Center: `genre_hierarchy.yaml` nicht bearbeitbar, M6)

**Status:** CLOSED (2026-09-30, Mapping Phase 2 / M6)

**Priorität:** war P3

Baum-Editor im Control Center: Ganzzustands-API mit Etag, Preview (hinzugefügt/entfernt/verschoben, betroffene Unterelemente, Prioritätswirkung), Validierung (unbekannter Parent, Selbstbezug, Zyklus, Duplikate, Kinderschutz beim Entfernen), zeilenweiser Writer mit Rundlauf-Check (Kommentare bleiben), Backup/Restore, Runtime-Status. Kein Umbenennen, kein YAML-Rohtext-Editor.

**Quelle:** `services/mapping_hierarchy.py`, `tests/test_mapping_hierarchy_service.py`, `tests/test_mapping_hierarchy_runtime_parity.py`, `tests/test_control_center_mapping_hierarchy_api.py`, `tests/test_control_center_mappings_tree_editor.py`

<a id="f-237"></a>
### F-237

**ID:** — (Control Center: `genre_rules.yaml` nicht bearbeitbar, M7)

**Status:** DEFER / ARCHITECTURE DECISION (2026-09-30)

**Priorität:** P3

Bewusst kein Editor und keine Aktivierung: Datei ist Runtime-tot (kein `GENRE_RULES`), `keyword_rules` nur teilweise durch Aliase abgedeckt (Aussage „1:1 redundant“ war zu grob), `artist_rules` nach `artist_genre.yaml` migriert, `title_rules` bewusst inaktiv. Ein Editor setzt zuerst eine Architekturentscheidung zur Regel-Engine voraus (Priorität, Übersteuerung, Regex-/ReDoS-Schutz). Kein Bug.

**Quelle:** `tests/test_genre_rules_characterization.py`, `docs/GENRE_SYSTEM.md` §3.2

<a id="f-238"></a>
### F-238

**ID:** — (Control Center: `known_artists.yaml`, `case_preserve.yaml`, `artist_overrides.json` nicht bearbeitbar)

**Status:** CLOSED (2026-12-18)

**Priorität:** war P3

Auto-Learned-Dateien: seit #413 unter Maintenance › Auto Learn. Die drei manuellen Dateien: seit 2026-12-18 unter Maintenance › Mapping Checks (`services/artist_mapping_admin.py`, `routers/artist_mapping.py`; Etag, Lock, Backup nach `data/mapping_backups`). Ursprüngliche Zeile (2026-09-30, DEFER):

**Quelle:** `mapping/`

<a id="f-239"></a>
### F-239

**ID:** — (Control Center: `known_artists.yaml`, `case_preserve.yaml`, `artist_overrides.json`, Auto-Learned-JSON nicht bearbeitbar)

**Status:** historisch (2026-09-30)

**Priorität:** P3

Hybrid- und Auto-Learned-Dateien werden auch vom Bot geschrieben; der Cross-Process-Schreibkonflikt (R1) ist durch B2 (Datei-Lock) geschlossen, offen bleibt der Hybrid-Konflikt (R3, manuelle vs. gelernte Einträge) und ein Lese-Endpunkt für Auto-Learned-Daten. Entscheidung vor Umsetzung nötig.

**Quelle:** `mapping/`

<a id="f-240"></a>
### F-240

**ID:** — (Mapping-Administration: kein Löschen von Einträgen bei Channel-Genre, Aliasen, Overrides)

**Status:** OPEN (2026-09-30)

**Priorität:** P3

Die API kennt für key-basierte Typen nur Anlegen/Ändern (`PUT ?key=`), keinen DELETE; die UI zeigt bewusst keine Löschen-Schaltfläche. Entfernen geht über den YAML-Editor oder bei Filtern/Special-Channels über die Listen.

**Quelle:** `services/mapping_admin.py`

<a id="f-241"></a>
### F-241

**ID:** — (Mapping-Administration: keine Server-Paginierung der Listen)

**Status:** OPEN (akzeptiert, 2026-09-30)

**Priorität:** P3

Die Listen-Endpunkte liefern den kompletten Bestand (386 Aliase, 600 Filter); Suche und Paging laufen clientseitig. Ein paginierter Endpunkt wäre erst bei deutlich größeren Beständen nötig.

**Quelle:** `control_center/routers/mapping_admin.py`

<a id="f-242"></a>
### F-242

**ID:** — (`utils/filenamefixer.py::load_special_channels_merged()` / `FilenameFixerTool._do_init()`, Kategorie-Priorität der Spezialkanäle zufällig)

**Status:** CLOSED (2026-09-30, Mapping-Administration M5, Regression `tests/test_special_channels_merge_order.py`)

**Priorität:** war P2

Beim Abgleich von M5 gegen die Runtime gefunden: beide Stellen mergten `special_channel.yaml` und `Config.SPECIAL_CHANNELS` über `set(yaml) \| set(config)`; die Kategorie-Reihenfolge — laut Datei die Priorität (Podcast → Compilations → Playlist), die erste passende Kategorie gewinnt — hing dadurch vom Hash-Seed des Prozesses ab (reproduziert mit `PYTHONHASHSEED=1..6`). In den echten Daten (25 Einträge) gab es keine Namensüberschneidung zwischen Kategorien, der Fehler war latent. Fix: gemeinsamer Helfer `_merge_special_channels()` behält die YAML-Reihenfolge, Config-only-Kategorien folgen. Rest-Punkt (Stand B3: in der UI als Hinweis am Status von `special-channels` sichtbar): `bot_reload_required` bleibt bei `special-channels` bewusst konservativ, obwohl `load_special_channels_merged()` die Datei je Aufruf neu liest und nur der `FilenameFixerTool`-Singleton sie einmalig lädt.

**Quelle:** `utils/filenamefixer.py`, `tests/test_special_channels_merge_order.py`

<a id="f-243"></a>
### F-243

**ID:** — (Mapping-Administration M5, `plan_special_channels_update()`, reine Umordnung der Kategorien wurde nie geschrieben)

**Status:** CLOSED (2026-09-30, Mapping-Plan B1, Regression `test_mapping_admin_special_channels_service.py`/`…_api.py`)

**Priorität:** war P2

Beim Restore-Test von B1 gefunden: die Änderungs-Bewertung verglich nur hinzugefügte/entfernte Kategorien und Kanäle; eine reine Umordnung (= Prioritätsänderung, die zentrale M5-Funktion) galt als `unchanged`, PUT schrieb nichts. Der vorhandene Test `test_plan_reorder_categories_is_change` akzeptierte `update` **oder** `unchanged` und hat den Fehler verdeckt. Fix: Reihenfolge der gemeinsamen Kategorien wird verglichen, `change=update` und neues Feld `order_change` in Plan/Preview/Save.

**Quelle:** `services/mapping_admin.py`, `control_center/schemas/mapping_admin.py`

<a id="f-244"></a>
### F-244

**ID:** — (`control_center/static/pages/mappings_editor.js`, Datei hatte ~710 Zeilen)

**Status:** CLOSED (2026-09-30, Mapping-Plan 5.4)

**Priorität:** war P3

Aufgeteilt in Kern (`mappings_editor.js`, Registry für Modi) und drei Modus-Dateien (`…_lists.js`, `…_yaml.js`, `…_versions.js`), jede unter 400 Zeilen; ein Test hält die Grenze von 700 Zeilen. Verhalten unverändert (alle Editor-Tests grün, acht Mutationen erkannt).

**Quelle:** `control_center/static/pages/mappings_editor*.js`

<a id="f-245"></a>
### F-245

**ID:** — (Mapping-Administration `genre_overrides.yaml`, Override-Key mit Großbuchstaben wirkt zur Laufzeit nicht)

**Status:** CLOSED (2026-12-23, hinfällig: Override-Schicht abgeschafft)

**Priorität:** war P3

Mit der Entfernung der gesamten Genre-Override-Schicht (siehe nächste Zeile) gibt es weder die Datei noch die Admin-Funktion noch die Laufzeit-Suche; der Befund hat sich erledigt.

**Quelle:** Entfernung 2026-12-23

<a id="f-246"></a>
### F-246

**ID:** — (`AccessLevel`/`permissions` im Paket `handlers/menu/` statt `services/`)

**Status:** CLOSED (2026-09-27, PR #335)

**Priorität:** war P3

`AccessLevel`, `is_admin_or_owner()`, `get_user_access_level()` waren Telegram-frei, lagen aber in `handlers/menu/models.py`/`handlers/menu/permissions.py` und wurden von 12+ CC-Routern importiert. **Fix:** neu `services/access_control.py` als kanonische Implementierung (unverändert verschoben); `handlers/menu/models.py`/`handlers/menu/permissions.py` re-exportieren von dort für die 14+ bestehenden Telegram-seitigen Importstellen; 18 `control_center/`-Dateien (`dependencies.py` + 17 Router) importieren jetzt direkt aus `services/access_control.py` — kein Import aus `handlers/` mehr für diesen Zweck. `CLAUDE.md` §4 korrigiert (die dort dokumentierte Ausnahme für `control_center/` ist entfallen). Identitätscheck bestätigt keine Verhaltensänderung; Tests: Characterization + Auth + Layer-Boundary (195), thematisch `-k "menu or control_center"` (1519) — alle grün.

**Quelle:** `docs/audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md` §2.3 D, §12, Backlog 8

<a id="f-247"></a>
### F-247

**ID:** — (Testsuite: 95 vorbestehende Fehlschläge der thematischen Auswahl `-k "auto_learn or genre or enhanced_metadata or manual_genre or mapping or library_repair or control_center_metadata or discogs"`)

**Status:** OPEN (2026-12-19, klassifiziert, nicht behoben)

**Priorität:** P2

Gegen eine saubere Baseline (HEAD ohne die Discogs-Änderungen) verglichen: keiner geht auf die Discogs-Arbeit zurück. Gruppen: ~80 Control-Center-UI-Tests (Node-Harness, z. B. `test_control_center_mappings_editor`, `…_tree_editor`, `test_artist_genre_revalidation_ui`), 6 Tests gegen echte, nicht versionierte `mapping/`-Dateien (Spezifitäts-Paare 93 statt 75, `case_preserve` ohne `lea`, Channel-Fuzzy), 5 Library-Repair-Snapshots (22 statt 19 Codes). Weitere 192 Fehlschläge in `test_control_center_*_page`/`_ui_shell` bestehen identisch auf der Baseline (Icon-Test: `alert-triangle`, `device-floppy` fehlen im Sprite). Vollsuite-Zahl steht aus (Nutzer).

**Quelle:** `docs/music-pipeline/DISCOGS_INTEGRATION.md` 9.5, Baseline v14

<a id="f-248"></a>
### F-248

**ID:** — (`MusicBrainzClient`, HTTP 503 / Drosselung durch MusicBrainz)

**Status:** OPEN (DEFER, 2026-12-19)

**Priorität:** P3

Retries sind auf höchstens 12 s begrenzt (`MUSICBRAINZ_MAX_RETRIES`, `MUSICBRAINZ_RETRY_DELAY`), die Drosselung selbst bleibt (live: 2 von 6 Anfragen erfolgreich, unabhängig von Client-Kennung und Suchbegriff). Bei anhaltenden 503 gehen MB-IDs/Cover-Quellen eher verloren. Nächster Schritt falls häufig: Circuit-Breaker (nach 503 einige Minuten MusicBrainz überspringen). Der Eingriff nutzt die private Funktion `musicbrainzngs.musicbrainz._safe_read`; `tests/test_musicbrainz_retry_policy.py` schlägt bei einem Bibliothekswechsel an.

**Quelle:** `docs/music-pipeline/DISCOGS_INTEGRATION.md` 9.5

<a id="f-249"></a>
### F-249

**ID:** — (`services/library_repair/executor.py::apply_release_id_unify()`, Reiter „Album-Konsistenz“)

**Status:** OPEN (DEFER, 2026-12-19)

**Priorität:** P3

Die Vereinheitlichung von `ALBUM_RELEASE_ID_INCONSISTENT` schreibt bewusst nur das Release-ID-Atom (Auftrag: keine anderen Felder). `MusicBrainz Release Group Id` bleibt unverändert und kann danach nicht zur gewählten Release-ID passen. Nächster Schritt nur bei Bedarf: Release-Group-ID aus der gewählten Release ableiten (braucht eine MusicBrainz-Abfrage, bisher ausgeschlossen).

**Quelle:** `docs/library/LIBRARY_REPAIR.md` (Album-Konsistenz)

<a id="f-250"></a>
### F-250

**ID:** — (`LastFMClient`, API ohne Pro-Abo)

**Status:** OPEN (Entscheidung beim Nutzer, 2026-12-19)

**Priorität:** P2

`getTopTags`/`getInfo` liefern 403 „Pro Required“. Der Last.fm-Schritt der Genre-Kette liefert keine Tags; der Client fragt nach einem Fehler 24 h nicht mehr an. Entscheidung offen: Pro-Abo abschließen oder den toten Fallback entfernen. Browser-Scraping der Tag-Seiten ist bewusst ausgeschlossen (Bot-Prüfung, Nutzungsbedingungen).

**Quelle:** `docs/GENRE_SYSTEM.md`

<a id="f-251"></a>
### F-251

**ID:** — (`EnhancedMetadataProcessor`, Discogs-Aufruf im Download synchron)

**Status:** OPEN (2026-12-19)

**Priorität:** P3

Die Discogs-Auflösung blockiert den Download bei Master-Weg etwa 7–15 s (höchstens 31 Aufrufe, Limit 60/min). Auslagerung in einen Hintergrund-Task nicht umgesetzt.

**Quelle:** `docs/music-pipeline/DISCOGS_INTEGRATION.md` 9

<a id="f-252"></a>
### F-252

**ID:** — (Discogs: eigenständiger Client `services/clients/discogs_client.py`)

**Status:** OPEN (2026-12-19)

**Priorität:** P3

Der Resolver ruft die Discogs-API selbst auf (HTTP in `services/metadata/`), entgegen der Schichtregel „externe Integrationsadapter nach `services/clients/`“. Nicht verschoben, weil ohne Characterization kein Umbau (CLAUDE.md §3.A).

**Quelle:** `docs/music-pipeline/DISCOGS_INTEGRATION.md` 9

<a id="f-253"></a>
### F-253

**ID:** — (Discogs Artist im Control Center: Auto-Learn-Einträge nicht bearbeitbar)

**Status:** OPEN (akzeptiert, 2026-12-19)

**Priorität:** P3

Die manuelle Übernahme von Evidenz-Genres wirkt nur auf vorhandene `artist_genre.yaml`-Einträge; Artists nur in `auto_learned_genre.json` (z. B. Ariana Grande) werden vom Bot automatisch ergänzt, aber nicht über die Seite. Es wird nie ein neuer Eintrag angelegt (Primary folgt nicht aus der Evidenz).

**Quelle:** `docs/control-center/AUTO_LEARN.md` 4a

<a id="f-254"></a>
### F-254

**ID:** — (`config.py`, Konfigurationsblock für MusicBrainz mit einer personenbezogenen Angabe im Klartext)

**Status:** CLOSED (2026-12-24)

**Priorität:** P3

Der Block `MUSICBRAINZ_CONFIG` enthält eine private Adresse; der Client verwendet sie nicht (er setzt eine Platzhalter-Kennung), sie steht aber im versionierten Code. Entfernen oder über eine Umgebungsvariable setzen. Nicht ohne Freigabe geändert.

**Abschluss 2026-12-24:** Block am 2026-12-24 entfernt; er hatte keinen Verbraucher. Die Angabe steht weiterhin in der Git-Historie.

**Quelle:** `config.py`

<a id="f-255"></a>
### F-255

**ID:** — (`META_TRACK_NUMBER_MISSING`, eigenständige Singles ohne `trkn`/`TRCK`)

**Status:** CLOSED (2026-12-19)

**Priorität:** P3

Standalone-Singles bekamen keine Tracknummer (`determine_track_number()` liefert dort `None`, `TagWriter` überspringt `trkn` bei falsy-Werten). Fix: `EnhancedMetadataProcessor.process_single_track()` setzt bei `playlist_metadata is None` ohne Nummer `track_number = 1` (Spezialkanäle/Podcasts ausgenommen, Playlists und Dateiname unverändert). Backfill: `META_TRACK_NUMBER_MISSING` ist `SAFE_AUTOMATIC`/`TRACK_NUMBER_FIX`, **Opt-in** nur per `--issue META_TRACK_NUMBER_MISSING`; der Executor schreibt `trkn=(1,0)` nur bei OPEN + `album_context=False` und ohne vorhandenes `trkn`. Echter Lauf 2026-12-19: 163 Dateien repariert, übersprungen 5 (`album_context=True`, Compilations/Highontracks) + 59 (ACCEPTED). Die 5 Album-Kontext-Findings bleiben bewusst OPEN (Nummer dort nicht ableitbar, manuell über den Tracknummer-Editor). Der Report wird erst beim nächsten manuellen Health-Scan aktualisiert.

**Quelle:** `services/metadata/enhanced_metadata_processor.py`, `services/library_repair/executor.py::_backfill_scope_reason`, `services/library_repair/tag_repairs.py::repair_track_number`, `docs/library/LIBRARY_REPAIR.md`, `tests/test_enhanced_metadata_processor_single_track_number.py`

<a id="f-256"></a>
### F-256

**ID:** — (BPM Analyzer, externe Referenz „Beatport“)

**Status:** OPEN (DEFER, 2026-12-20)

**Priorität:** P3

Die offizielle Beatport-API erfordert eine Genehmigung, private Hobbyprojekte werden derzeit nicht zugelassen. Daher gibt es keine automatische Suche, nur den manuellen CSV-Import; `BeatportApiProvider` ist ein deaktivierter Platzhalter ohne Netzwerkzugriff. Nächster Entscheidungspunkt: Genehmigung der API oder ein anderer erlaubter Datenweg.

**Quelle:** `docs/music-intelligence/BPM_ANALYZER.md` (Abschnitt „Referenz-Abgleich“), `services/bpm/reference_provider.py`

<a id="f-257"></a>
### F-257

**ID:** — (Music Intelligence: Smart Playlists, Discovery, Artist-Profil, Rückblick)

**Status:** CLOSED (2026-12-21, Vollsuite durch Nutzer ausstehend)

**Priorität:** —

Audit `docs/audits/MUSIC_INTELLIGENCE_AUDIT_2026-12-21.md`, Doku `docs/MUSIC_INTELLIGENCE.md`. F6/F7 laut Audit ohne Änderung.

**Quelle:** Audit 2026-12-21

<a id="f-258"></a>
### F-258

**ID:** — (Music Intelligence: Regeln von Smart Playlists werden nicht gespeichert, keine automatische Aktualisierung)

**Status:** OPEN (DEFER, 2026-12-21)

**Priorität:** P3

Aktualisieren = Vorlage erneut ausführen und Playlist ersetzen. Gespeicherte Regeln bräuchten eine neue Datei unter `data/`; `.nsp` würde in die produktive Library schreiben.

**Quelle:** Audit 2026-12-21

<a id="f-259"></a>
### F-259

**ID:** — (Library-Artist „Type Beat“ erscheint in Navidrome als eigener Artist)

**Status:** OPEN (2026-12-21, Datenqualität)

**Priorität:** P3

Taucht bei „ähnliche Artists“ zu 01099 an erster Stelle auf; vermutlich kein echter Künstlername. Nicht untersucht, keine Musikdatei geändert.

**Quelle:** Verifikation 2026-12-21

<a id="f-260"></a>
### F-260

**ID:** — (Artist-Mapping: 9 Library-Artists ohne Eintrag in `artist_genre.yaml`, 10 Einträge ohne Library-Tracks)

**Status:** OPEN (Hinweis, 2026-12-21)

**Priorität:** P3

Discovery fällt bei fehlendem Eintrag auf die Genre-Tags der Tracks zurück und kennzeichnet das. Mapping bewusst nicht geändert.

**Quelle:** Audit 2026-12-21

<a id="f-261"></a>
### F-261

**ID:** — (`control_center/templates/library_artist_detail.html`: `div#md-editor` wird nicht geschlossen)

**Status:** OPEN (2026-12-21, vorbestehend)

**Priorität:** P3

Der Browser schließt es implizit; ans Ende des Inhaltsblocks angehängte Elemente landen dadurch im Offcanvas. Umgangen (neue Karte steht vor dem Editor, Test prüft das), Template-Struktur nicht geändert.

**Quelle:** Sichtprüfung 2026-12-21

<a id="f-262"></a>
### F-262

**ID:** — (Vollsuite 2026-12-23: 35 Fehler in Mapping-/Genre-Tests)

**Status:** CLOSED (2026-12-23)

**Priorität:** P2

Tests an die überarbeitete `mapping/genre_aliases.yaml` angepasst, `genre_overrides.yaml` aus den Real-Datei-Tests entfernt (Bot-Laufzeit las sie nie; `mapping_admin.py` und `scripts/check_genre_consistency.py` kennen sie noch). Doppelte `dancepop`-Zeilen (127, 320) mit Nutzerfreigabe aus der Live-Datei gelöscht (Wert identisch, Datei ist git-ignoriert). Zehn Artists aus `artist_overrides.json` als Library-Artists in die Whitelist aufgenommen, Key-Zahl 60. Offen bleibt nur der bekannte Fall Afro-Hip.

**Quelle:** Vollsuite 2026-12-23, gezielte Läufe 339 passed

<a id="f-263"></a>
### F-263

**ID:** — (Genre-Override-Schicht: `utils/genre_map.py`, `services/mapping_admin.py`, `services/mapping_yaml.py`, Router/Schemas, Mappings-UI, `scripts/check_genre_consistency.py`)

**Status:** CLOSED (2026-12-23, Option B auf Nutzerauftrag umgesetzt)

**Priorität:** P3

`genre_overrides.yaml` ist abgeschafft; die Einträge stehen in `genre_aliases.yaml`/`genre_hierarchy.yaml`. Entfernt: Laden und Vorrang-Lookup im `GenreMapper` (Korrektur: die Bot-Laufzeit las die Datei bis dahin doch, entgegen der früheren Annahme im selben Findings-Eintrag), Admin-Deskriptor `genre-overrides` samt Parser/Plan/Save/Etag/Shims, API-Zweige und Schemas, Mappings-Kachel und Editor-Zweig, Feld `overrides` der Mapping-Zusammenfassung (`MappingSummaryResponse`, `library.js`), Override-Zweige im Konsistenz-Skript. Unverändert: `artist_overrides.json`, `manual_genre_override` (Auto-Learn). Tests: zwei Override-Testdateien ersetzt durch `tests/test_genre_overrides_removed.py`.

**Quelle:** Auftrag 2026-12-23

<a id="f-264"></a>
### F-264

**ID:** DOC-01

**Status:** OPEN

**Priorität:** P3

**Kategorie:** Technische Auffälligkeit · **Bereich:** Telegram

`/status` steht im Telegram-Befehlsmenü, es gibt aber keinen `CommandHandler` dafür.

**Quelle:** `bot.py`, `handlers/menu/rich_menu_handler.py`

<a id="f-265"></a>
### F-265

**ID:** DOC-02

**Status:** CLOSED (2026-12-24)

**Priorität:** P2

**Kategorie:** Technische Auffälligkeit · **Bereich:** Konfiguration

Eine persönliche Kontaktangabe steht fest im versionierten Code, statt aus der Umgebung zu kommen.

**Abschluss 2026-12-24:** Block am 2026-12-24 entfernt; er hatte keinen Verbraucher. Die Angabe steht weiterhin in der Git-Historie.

**Quelle:** `config.py`

<a id="f-266"></a>
### F-266

**ID:** DOC-03

**Status:** OPEN

**Priorität:** P3

**Kategorie:** Technische Auffälligkeit · **Bereich:** Konfiguration

Rund 70 Konfigurationsschlüssel (inkl. wirkungsloser Feature-Flags) ohne gefundenen Verbraucher (kategorisierte Liste in `CONFIGURATION.md`), darunter Metadaten-Cache-TTL, Genre-Schwellen, Retry-Zahl und Cover-Grenzen.

**Quelle:** `config.py`

<a id="f-267"></a>
### F-267

**ID:** DOC-04

**Status:** OPEN

**Priorität:** P3

**Kategorie:** Technische Auffälligkeit · **Bereich:** Logging

Kommentar nennt 10 MB Log-Rotation, konfiguriert sind 2 MB.

**Quelle:** `logger.py`

<a id="f-268"></a>
### F-268

**ID:** DOC-05

**Status:** OPEN

**Priorität:** P3

**Kategorie:** Widersprüchliche Information · **Bereich:** Artist-Identität

Modul-Docstring nennt die Prioritätskette ohne die Stufe `case_preserve`; `resolve()` wertet sie vor `known_artist` aus.

**Quelle:** `services/metadata/artist_identity_resolver.py`

<a id="f-269"></a>
### F-269

**ID:** DOC-06

**Status:** OPEN

**Priorität:** P3

**Kategorie:** Technische Auffälligkeit · **Bereich:** Control Center

`POST /api/v1/admin/debug-log` hat als einziger angemeldeter Schreib-Endpunkt keine Same-Origin-Prüfung (ADMIN-Pflicht und `SameSite=strict` gelten).

**Quelle:** `control_center/routers/admin_runtime.py`

<a id="f-270"></a>
### F-270

**ID:** DOC-07

**Status:** OPEN

**Priorität:** P3

**Kategorie:** Unklarer Implementierungszustand · **Bereich:** Artist-Identität

Die Identitätsstufe `musicbrainz_mbid` ist vorgesehen, `_resolve_mbid` aber nicht implementiert.

**Quelle:** `services/metadata/artist_identity_resolver.py`

<a id="f-271"></a>
### F-271

**ID:** DOC-08

**Status:** CLOSED (2026-12-23)

**Priorität:** P3

**Kategorie:** Dokumentationslücke · **Bereich:** Telegram

Detaildokumentation für Error-Handler und Test-System-Menü fehlte. Ergänzt in `docs/telegram/ERROR_HANDLING_AND_TEST_MENU.md`.

**Quelle:** `docs/TELEGRAM_BOT.md`

<a id="f-272"></a>
### F-272

**ID:** DOC-09

**Status:** CLOSED (2026-12-23)

**Priorität:** P3

**Kategorie:** Veraltete Dokumentation · **Bereich:** Telegram

Menü-Dokument mischte Ist-Stand und Phasenprotokolle. Neu als Ist-Referenz geschrieben; alter Text liegt in `docs/archive/MusicBot_TELEGRAM_MENU_SYSTEM_PHASE_HISTORY.md`.

**Quelle:** `docs/telegram/MENU_SYSTEM.md`

<a id="f-273"></a>
### F-273

**ID:** DOC-10

**Status:** OPEN

**Priorität:** P3

**Kategorie:** Nicht verifizierbare Aussage · **Bereich:** Dokumentation

Ursprünglich waren längere Bestandsdokumente nicht Aussage für Aussage nachgeprüft. Stand nach der Abschlussprüfung 2026-12-23: Die wesentlichen aktuellen Dokumente sind gelesen, gegen den Code geprüft und korrigiert. Offen bleiben Konfigurations-Defaults aus `config.py` (nicht gelesen), die Schlüssel untypisierter API-Antworten sowie ältere Protokollteile in `MusicBot_STATUS_MENU_CLOSURE.md`, `MusicBot_NAVIDROME_MENU_ARCHITECTURE.md` (§5–§7) und `MusicBot_DUPLICATE_RESOLUTION_ARCHITECTURE.md`. Siehe `DOCUMENTATION_FINAL_VERIFICATION_2026-12-23.md`.

**Quelle:** `docs/`

<a id="f-274"></a>
### F-274

**ID:** DOC-11

**Status:** OPEN

**Priorität:** P3

**Kategorie:** Unklarer Implementierungszustand · **Bereich:** Metadaten-Cache

`MetadataCache.cleanup()` hat im laufenden Bot keinen gefundenen automatischen Aufrufer; Einträge haben kein Ablaufdatum.

**Quelle:** `utils/metadata_cache.py`, `services/metadata/enhanced_metadata_processor.py`

<a id="f-275"></a>
### F-275

**ID:** DOC-12

**Status:** OPEN

**Priorität:** P3

**Kategorie:** UI-Standard-Abweichung · **Bereich:** Control Center

`window.confirm()` wird beim Cover- und Lyrics-Einbetten noch direkt genutzt statt `ccConfirm()`.

**Quelle:** `control_center/static/pages/library_artist_cover.js`, `library_artist_lyrics.js`

<a id="f-276"></a>
### F-276

**ID:** DOC-13

**Status:** OPEN

**Priorität:** P3

**Kategorie:** Technische Auffälligkeit · **Bereich:** Telegram

Das Test-System-Menü erwartet `tests/unit`, `tests/integration` und `tests/performance`; keines existiert, die Menüpunkte melden immer „Keine Tests gefunden“.

**Quelle:** `docs/telegram/ERROR_HANDLING_AND_TEST_MENU.md`

<a id="f-277"></a>
### F-277

**ID:** DOC-14

**Status:** OPEN

**Priorität:** P3

**Kategorie:** Technische Auffälligkeit · **Bereich:** Telegram

Hilfe und Dialoge bieten `/cancel` an, der Text-Handler filtert Befehle aber aus und es gibt keinen `CommandHandler`; nur „cancel“/„abbrechen“ wirken (Code-Analyse; am 2026-12-23 mit dem echten `python-telegram-bot`-Filter nachgestellt: `/cancel` erreicht den Text-Handler nicht. Nicht live geprüft). Der Test `test_cancel_command_clears_state` ruft `handle_text_message()` direkt auf und umgeht den Filter.

**Quelle:** `handlers/menu/rich_menu_handler.py`, `handlers/menu/content/messages.py`, `handlers/library_maintenance_handler.py`

<a id="f-278"></a>
### F-278

**ID:** DOC-15

**Status:** CLOSED (2026-12-24, akzeptiertes Risiko)

**Priorität:** P2

**Kategorie:** Technische Auffälligkeit · **Bereich:** Library

`scripts/library_repair.py --allow-delete` löscht ohne `--dry-run` wirklich (nach Backup), auch ohne `--apply` und ohne Rückfrage: `_run_duplicate_resolution()` ergänzt dann die Execute-Flags. Alle anderen Modi planen ohne `--apply` nur, und die Hilfe beschreibt `--dry-run` als Default. Das Verhalten ist durch `tests/test_library_repair_cli_duplicate.py::test_allow_delete_execute_passes_confirm_flag` festgeschrieben (Test gelesen, nicht ausgeführt). Kein Code geändert; die Dokumentation warnt davor.

**Entscheidung 2026-12-24:** Das Verhalten bleibt so. Das Risiko ist akzeptiert, die Warnung in `LIBRARY_REPAIR.md` bleibt bestehen.

**Quelle:** `scripts/library_repair.py`, `docs/library/LIBRARY_REPAIR.md` §6d

<a id="f-279"></a>
### F-279

**ID:** DOC-16

**Status:** CLOSED (2026-12-24)

**Priorität:** P3

**Kategorie:** Dokumentation · **Bereich:** Dokumentation

17 relative Links in `docs/archive/MusicBot_PHASE3_MUSIC_QUALITY_LIBRARY_INTELLIGENCE.md`, `docs/archive/MusicBot_ENGINEERING_BASELINE_v9.md` und `docs/archive/arch/MusicBot_ARCH-031_Library_Repair_Telegram_Integration_Characterization.md` waren noch relativ zu `docs/` geschrieben und zeigten ins Leere. Vier Textpfade (zwei im Findings-Index, je einer in `services/library_repair/repair_service.py` und `tests/test_menu_definitions.py`) nannten nicht vorhandene Dateien. Die Abschlussprüfung vom 2026-12-23 hatte die Links nicht erfasst.

**Abschluss 2026-12-24:** Beim Umzug der Dokumentation in Themenordner korrigiert; in den historischen Dokumenten wurden nur Linkziele geändert.

**Quelle:** `docs/INDEX.md` (Umzugstabelle)

## Früherer Vorspann und Änderungsverlauf

Lebendes, fortlaufend gepflegtes Register aller aktuell **offenen/
zurückgestellten** Findings — die einzige Stelle, die man befragen muss,
um zu wissen „ist Finding X offen oder geschlossen, und wo steht die
Begründung", ohne durch mehrere Baseline-Dokumente blättern zu müssen.

**Geltungsbereich:** nur offene/zurückgestellte Punkte (bewusste
Design-Entscheidung, siehe Diskussion 2026-09-02 — kein rückwirkendes
Backfill der kompletten Projekthistorie). Ein Fund kommt hierher, sobald
er entdeckt und zurückgestellt wird; er wird hier auf `CLOSED`
umgestellt (nicht gelöscht) und mit Schließungs-Referenz versehen, sobald
er behoben wird — für die volle historische Begründung bleibt die
verlinkte Quelle (Baseline-Abschnitt, Audit-Dokument, PR) maßgeblich,
dieser Index selbst bleibt bewusst kurz.

**Pflegeregel (Definition of Done, CLAUDE.md Abschnitt 22):** jede
Änderung, die einen hier gelisteten Punkt schließt, einen neuen offenen
Punkt erzeugt, oder eine bestehende Priorität/Einschätzung ändert,
aktualisiert die entsprechende Zeile in diesem Dokument im selben PR.
Die Tech-Debt-Tabelle in jeder `MusicBot_ENGINEERING_BASELINE_vN.md`
bleibt davon unberührt ein eingefrorener Schnappschuss zum jeweiligen
Freeze-Zeitpunkt (wird nach dem Freeze nicht mehr editiert) — dieser
Index ist ab sofort die einzige Stelle für den *aktuellen* Stand.

**Baseline-Freeze:** 2026-09-02 (Baseline v8 — eingefrorener Schnappschuss,
Tech-Debt-Tabelle dort unverändert, siehe z. B. `docs/archive/MusicBot_ENGINEERING_BASELINE_v8.md`);
2026-09-07 (Baseline v9, ebenfalls eingefroren, siehe
`docs/archive/MusicBot_ENGINEERING_BASELINE_v9.md`). Aktuell eingefrorener
Referenzpunkt: `docs/engineering/MusicBot_ENGINEERING_BASELINE_v14.md` (Freeze
2026-12-23, 8930 passed; Vorgänger v13, Freeze 2026-09-30, 7217 passed, jetzt unter `docs/archive/`; Vorgänger v12, Freeze 2026-09-29, 6576 passed, jetzt unter `docs/archive/`; Vorgänger v10, Freeze 2026-09-14, 4250 passed,
jetzt unter `docs/archive/`). Eine DRAFT-v15 existiert seit 2026-12-23
(`docs/engineering/MusicBot_ENGINEERING_BASELINE_v15.md`) — dieser Index bleibt die einzige Stelle
für den aktuellen Finding-Stand.
**Aktueller Finding-Stand (dieses Dokument):** 2026-12-23 (v14-Freeze: Vollsuite 8930 passed / 0 failed; neu CLOSED Mapping-/Genre-Tests an überarbeitete `genre_aliases.yaml` angepasst, Genre-Override-Schicht entfernt, Log-Secret-Check Genius/Cover/Last.fm ohne Fund; neu OPEN P3 keine; `party schlager` → `Party-Schlager` und Alias-Hierarchie-Meldungen `partyschlager`/`street rap` vom Nutzer bestätigt; DRAFT-v15 angelegt).
Davor 2026-12-21 (Music Intelligence: neu direkt CLOSED Smart Playlists/Discovery/Artist-Profil/Rückblick, neu OPEN vier P3-Punkte).
Davor 2026-12-19 (Health-Reiter „Album-Konsistenz“ im Control Center: neu OPEN (DEFER) P3 „Release-Group-ID bleibt bei der Release-ID-Vereinheitlichung unverändert“; Vorlauf: Health-Reiter „Musicbrainz“ im Control Center: neu OPEN (DEFER) P3 „MusicBrainz-503 wird als ‚Kein Ergebnis‘ gemeldet“; Vorlauf: Tracknummer 1 für eigenständige Single-Downloads + Backfill: neu direkt CLOSED „`META_TRACK_NUMBER_MISSING`, eigenständige Singles“, 163 Dateien repariert; die 5 Album-Kontext-Findings bleiben OPEN). Davor 2026-12-18 (Mapping Checks › Verwaltung von `artist_overrides.json`, `known_artists.yaml`, `case_preserve.yaml` im Control Center: Zeile „Control Center: … nicht bearbeitbar“ CLOSED, Bot-Writer von `known_artists`/`case_preserve` unter `cross_process_lock` (CLOSED), neu OPEN P3: Wirkung erst nach Bot-Neustart, Restore-UI fehlt, Bot lernt manuell gelöschte `known_artists`-Einträge ggf. neu; siehe `docs/control-center/MAPPINGS.md` Abschnitt 12). Davor 2026-12-18 (Auto Learn im Control Center: Featured Artists und Artist Aliases verwaltbar, Learn Genre nach Maintenance › Auto Learn verschoben; Pipeline-Writer für Aliase/Featured unter `cross_process_lock` (neu CLOSED: Lost-Update-Lücke CC↔Bot), neu OPEN P3: Alias-Änderungen wirken erst nach Bot-Neustart, Learn-Genre-Backup noch unter `mapping/backups/`; siehe `docs/control-center/AUTO_LEARN.md`).
Davor 2026-12-18 (Nachtrag nach 50 Commits seit dem v13-Freeze, siehe `docs/engineering/MusicBot_ENGINEERING_BASELINE_v14.md`: neu OPEN (akzeptiert) P3 „`mapping/` nicht unter Versionskontrolle“; neu CLOSED „playCount-Poller verlor Plays“ (`8bd36fc`); weitere Features dieses Zeitraums (Lyrics-Repair, Cover, Artist-Identität, Mapping-Prüfungen) ohne offenen Befund, nur in der Baseline v14 beschrieben).
Davor 2026-09-30 (Statistik-Poller-Ausfall und Dateikonflikt-Nebenwirkung: neu direkt CLOSED „`PlayHistoryPoller`-Task starb still“ (#408) und „Verlierer eines Dateikonflikts schrieb Cache und Auto-Learn“ (#407); neu OPEN P3/DEFER: Poller-Tracker/Event-Loop, CC-Seiten laden nur einmal, ungeklärte Bot-Log-Stille; Zeile D.13 `_in_flight` bleibt OPEN (Analyse 2026-09-30: DEFER); AR-4 und AR-6 mit Gate-Entscheidung DEFER fixiert).
Davor 2026-09-30 (Mapping-Administration abgeschlossen bis auf die Nutzer-Gates G3/G4/G6: Zeile „Mapping-Dateien“ für die fünf bearbeitbaren Typen CLOSED; neue Zeilen für M6/M7, Hybrid-/Auto-Learned-Dateien, fehlendes Löschen und fehlende Server-Paginierung; direkt CLOSED: „Kategorie-Priorität der Spezialkanäle zufällig“ (P2), „Umordnen der Kategorien wurde nie geschrieben“ (P2), „`mappings_editor.js` ~710 Zeilen“ (P3); Baseline-DRAFT `docs/archive/MusicBot_ENGINEERING_BASELINE_v13.md`).
Davor 2026-09-30 (Mapping-Administration M1–M5: Zeile „Mapping-Dateien“ mit Stand fortgeschrieben; neu direkt CLOSED: „Kategorie-Priorität der Spezialkanäle zufällig“ (P2); Kommentar-Regeln in `docs/GENRE_SYSTEM.md` §3.1).
Davor 2026-09-29 (Baseline-v12-Freeze: Sammelzeile „Client Consolidation D.12b.1/D.12b.2 + Metadaten-Editor Schritt 1–3 + Navidrome-Ausbau N1–N5 + CC-UI-Abschluss“ — 25 offene Punkte, alle P2/P3, kein offener P0/P1; Schnappschuss in `docs/MusicBot_ENGINEERING_BASELINE_v12.md` §4).
Davor 2026-09-29 (Logs-Doku-Drift — `control_center/routers/logs.py` und `static/pages/logs.js` auf den Stand mit `?job=<id8>` gebracht; `services/logs/reader.py` war bereits korrekt).
Davor 2026-09-29 (TestUiRendering an die aktuelle UI-Struktur angepasst (#377) — 10 vorbestehende rote Tests in `test_repair_result_semantics.py` repariert: `[artist_detail]`-Variante entfaellt, Node-Harness um `_jobResultHtml`/`ccStatusBadge`/`ccToast` erweitert).
Davor 2026-09-29 (Metadaten-Editor abgeschlossen — Jahr (#374), Tracknummer (#375), Feature-Artists (#376) gemergt; FINDINGS-Zeilen 530/531 auf CLOSED).
Davor 2026-09-29 (CC-UI Navidrome N5 — Favoriten, Scrobble, Zur Playlist hinzufügen; Zeile „Control Center: uneinheitliche UI“ fortgeschrieben — Navidrome-Ausbau N1–N5 abgeschlossen).
Davor 2026-09-29 (CC-UI Navidrome N4 — Player-Leiste, Warteschlange, Media Session; Zeile „Control Center: uneinheitliche UI“ fortgeschrieben; N5 folgt).
Davor 2026-09-29 (CC-UI Navidrome N3 — Stream-API `GET /api/v1/navidrome/stream/{song_id}` (Range-fähig, Zugangsdaten nur serverseitig); Zeile „Control Center: uneinheitliche UI“ fortgeschrieben; N4–N5 folgen).
Davor 2026-09-29 (CC-UI Navidrome N2 — Detailseiten per Hash-Routing statt Modal; Zeile „Control Center: uneinheitliche UI“ fortgeschrieben; N3–N5 folgen).
Davor 2026-09-29 (CC-UI Navidrome N1 — Musik-Bereich: Kopf/Reiter/Startseite mit Regalen/Raster/Suche; Zeile „Control Center: uneinheitliche UI“ fortgeschrieben; N2–N5 folgen).
Davor 2026-09-29 (CC-UI Overview O2 — Schnellzugriff mit Statistics, Library-Link mit Problem-Filter, „Heute gehört“ in der Library-Karte: Zeile „Control Center: uneinheitliche UI“ fortgeschrieben).
Davor 2026-09-29 (Logger-Seite umgebaut; neu direkt CLOSED: „Logger: deaktivierte Module zeigen dauerhaft ‚Abweichung‘“ (P3)).
Davor 2026-09-29 (Nutzerwunsch: 3 offene Feature-Punkte für den Metadaten-Editor nachgetragen — Feature-Artists, Tracknummer/Jahr, Mapping-Dateien im Control Center).
Davor 2026-09-29 (CC-UI Library L4 — Metadaten-Editor als Seitenpanel, Karte „Library-Wartung“ aufgelöst, L3-Reparatur nur noch auf Health; Library + Artist-Detail damit abgeschlossen).
Davor 2026-09-28 (CC-UI Library L3b — Dialoge/Wartung nach Standard; `.row-count`-Überlauf der Tag-Vorschau CLOSED; neu direkt CLOSED: „Artist-Detail: Erfolgsmeldung nach Ausführen sofort wieder weg“ (P2)).
Davor 2026-09-28 (CC-UI Library L3a — Artist-Detail-Seitengerüst, Track-Detail als Offcanvas; `.row-count`-Überlauf im Album-/Track-Bereich behoben).
Davor 2026-09-28 (CC-UI Library L2 — Library-Übersicht als Metadaten-Werkstatt; 3 Fehler behoben: Findings-Link 404, Health-Karten hängen ohne Report, Stale-Hinweis stapelt sich).
Davor 2026-09-28 (CC-UI Library L1 — JS ausgelagert, `/metadata` → Weiterleitung: Zeile „Control Center: uneinheitliche UI“ fortgeschrieben).
Davor 2026-09-28 (CC-UI Statistics nach Standard: Zeile „Control Center: uneinheitliche UI“ fortgeschrieben, darin Kennzahl „Genres“ korrigiert).
Davor 2026-09-28 (CC-UI Logs/Logger nach Standard: Zeile „Control Center: uneinheitliche UI“ fortgeschrieben; neu direkt CLOSED: „/logs: ERROR-/CRITICAL-Level farblos“ (P3, eigene Regression aus PR #356)).
Davor 2026-09-28 (CC-UI Health nach Standard: Zeile „Control Center: uneinheitliche UI“ fortgeschrieben).
Davor 2026-09-28 (CC-UI Administration nach Standard; neu direkt CLOSED: „Backup aus dem Control Center meldet nie Erfolg“ (P2); Zeile „Control Center: uneinheitliche UI“ fortgeschrieben).
Davor 2026-09-28 (CC-UI Downloads nach Standard: Zeile „Control Center: uneinheitliche UI“ fortgeschrieben).
Davor 2026-09-28 (CC-UI Overview nach Standard: Zeile „Control Center: uneinheitliche UI“ fortgeschrieben — Overview erledigt, dabei zwei Overview-Fehler behoben, siehe dort).
Davor 2026-09-28 (Mobile Navigation: Menü-Schalter im Header, Zeile CLOSED).
Davor 2026-09-28 (CC-UI-1 — Shell/Theme/Helfer: neu „`common.css`: zwei Regeln durch kaputte Kommentare verworfen“ direkt CLOSED; neu OPEN P2 „Mobile Navigation: Menü-Schalter außerhalb des Bildschirms“).
Davor 2026-09-28 (CC-UI-Standard festgelegt: `docs/control-center/UI_STANDARD.md`, Zeile „Control Center: uneinheitliche UI“ bleibt OPEN bis zu den Seiten-PRs).
Davor 2026-09-28 (CC-UI-0 — Control-Center-UI-Inventur, reine Analyse: neue Zeile „Control Center: uneinheitliche UI“ OPEN P3, Details `docs/audits/CONTROL_CENTER_UI_INVENTORY_2026-09-28.md`).
Davor 2026-09-28 (Baseline-v11-Freeze: Sammelzeile „Web-Parität / Telegram als Client“ CLOSED, 27 offene Punkte — alle P2/P3 bzw. unpriorisiert, kein offener P0/P1; Schnappschuss in `docs/MusicBot_ENGINEERING_BASELINE_v11.md` §4).
Davor 2026-09-28 (Abmelden im Control Center — Nutzerfund nach Backlog 9, CLOSED).
Davor 2026-09-28 (Web-Paritäts-Backlog 9 — Login mit Navidrome-Benutzer, auch ohne Telegram-Bindung: Login-Teil der Zeile „Familie im Control Center; Login ohne Telegram“ CLOSED, Familie bleibt DEFER).
Davor 2026-09-28 (Web-Paritäts-Backlog 5 / Entscheidung 1 = E1 — Bot-Runtime-Snapshot read-only im Control Center: Zeile „CC-AC-10D, Error-Administration ohne Web-API“ CLOSED).
Davor 2026-09-28 (Web-Paritäts-Backlog 4b — Duplikat-Cache-Verwaltung im Control Center: Zeile „Duplikat-Verwaltung“ CLOSED; neu DEFER P3: Legacy-Funktionen in `duplicate_handler.py` ohne Aufrufer).
Davor 2026-09-28 (Web-Parität: alle fünf Nutzerentscheidungen getroffen, siehe `docs/audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md` §15 — kein Code-Change).
Davor 2026-09-28 (Client Consolidation D.13 — Cross-Process-Persistenz für Download-Verlauf und Duplikat-Cache: „Downloads nicht aus dem Control Center startbar“ CLOSED; neu OPEN P3: `_in_flight` nur pro Prozess).
Davor 2026-09-28 (Client Consolidation D.12c — feine Metadaten-Schritte im Job-Verlauf bei Single-Downloads, Nachtrag in der D.12b-Zeile, kein neuer offener Punkt).
Davor 2026-09-28 (Client Consolidation D.12b — Schritt-Verlauf pro Job: „Web-Download ohne Job-Zuordnung/Schritt-Timeline“ CLOSED).
Davor 2026-09-28 (Client Consolidation D.12a — CC-Prozess-Logging: neue Zeile „Control-Center-Prozess ohne Logging-Initialisierung“ direkt CLOSED; neu OPEN: „`enhanced_metadata_processor.log` wird von zwei Prozessen rotiert“ und „Web-Download ohne Job-Zuordnung/Timeline“ (D.12b)).
Davor 2026-09-27 (Backlog-Abarbeitung
nach `docs/audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md` §5, drei
weitere Punkte geschlossen: **Backups** (PR #333) — `handlers/admin/backup_handler.py`
delegiert Archiv-Erstellung/Rotation/SEC-006-Pfadauflösung vollständig an
`services/backup_admin.py`, keine eigene tar-/Rotationslogik mehr im
Telegram-Handler; **Duplikat-Check im CC** (PR #334) — neuer Job
`POST /api/v1/jobs/duplicate-check` (Muster wie `genre-revalidation-preview`)
+ Ergebnis-Panel auf der Artist-Detailseite, weiterhin read-only, Löschen
bleibt CLI-only; **`AccessLevel`/`permissions` nach `services/` verschoben**
(PR #335) — neu `services/access_control.py` als kanonische Implementierung,
`handlers/menu/models.py`/`handlers/menu/permissions.py` re-exportieren nur
noch, 18 `control_center/`-Dateien importieren direkt aus `services/`, `CLAUDE.md`
§4 entsprechend korrigiert. Details siehe Audit-Dokument Abschnitt 12. Die
Zeilen „Backups: Doppelimplementierung", „Duplikat-Check nicht im Control
Center" und „`AccessLevel`/`permissions` im Paket `handlers/menu/`" sind
dadurch CLOSED. Verbleibend offen: Duplikat-Verwaltung/-Cache (4b),
Error-Verwaltung, Downloads-UI, Familie im Web, Login ohne Telegram,
Test-System sowie alle fünf Nutzerentscheidungen aus dem Audit.
Davor 2026-09-27 (Client Consolidation Phase D — CC-Job-Verdrahtung für Downloads implementiert: neuer `AccessLevel.USER`-Router `POST /api/v1/jobs/download` + `GET`/`POST .../cancel` (auf den eigenen `initiator` beschränkt), `_run_download_job()` ruft ausschließlich die bereits Telegram-freien `YoutubeDownloader`/`DuplicateDetector`/`services/downloader/download_pipeline_core.py` (neu, Move aus `klassen/download_handler.py`, siehe PR #331) auf, `download_slot()`-Concurrency-Grenze (PR #329/#330) gilt jetzt auch für den CC-Pfad, echtes Mid-Flight-Cancel über `_cancel_bridge()`. Vollständig dokumentiert in `docs/audits/CLIENT_CONSOLIDATION_PHASE_D_DOWNLOAD_RUNTIME_2026-09-27.md` (auch Phasen A–C zusammengefasst). Zeile „Downloads nicht aus dem Control Center startbar" dadurch von ARCHITEKTUR ENTSCHIEDEN auf CC JOB-VERDRAHTUNG IMPLEMENTIERT, UI OFFEN gehoben — **explizit nicht abgeschlossen:** CC-Download-UI (Dashboard/Downloads → Download starten → Jobstatus → Fortschritt/Ergebnis → Cancel) fehlt noch, und der Cross-Process-Schreibzugriff auf `DuplicateCache`/`DownloadHistoryStore` (erstmals aus Bot- UND CC-Prozess gleichzeitig möglich) wurde **nicht** dediziert auf Races/Locking geprüft — offenes Risiko, siehe Audit-Dokument Abschnitt 5.6. Die übrigen drei offenen Doppelimplementierungen (Backups, Duplikat-Cache, Error-Verwaltung) sowie die restlichen Nutzerentscheidungen aus dem Audit bleiben unverändert offen.
Davor 2026-09-28 (Client Consolidation Phase D — reine Architekturphase, kein Code-Change: Nutzerentscheidung „Downloads aus dem Web: ja" getroffen, Architektur (CC-lokaler `JobRegistry`-Job statt Cross-Prozess-Zugriff auf `ActiveDownloadRegistry`) und globale Download-Concurrency über beide Prozesse (N-Slot-Datei-Mutex, Erweiterung des `acquire_repair_lock()`-Musters, verwaiste Slots nur Diagnose/kein Auto-Release) entschieden — Nachtrag `docs/audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md` §11. Zeile „Downloads nicht aus dem Control Center startbar" dadurch von DECISION PENDING auf ARCHITEKTUR ENTSCHIEDEN (Implementierung ausstehend, eigene Folgephase) gehoben. Die übrigen drei offenen Doppelimplementierungen (Backups, Duplikat-Cache, Error-Verwaltung) sowie die restlichen Nutzerentscheidungen aus dem Audit bleiben unverändert offen.
Davor 2026-09-28 (Client Consolidation Phase C abgeschlossen — Web-Parity-Matrix gegen den aktuellen Code neu verifiziert: `docs/audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md` §9. Zwei der sechs unter „Doppelimplementierung“ geführten Punkte sind jetzt geschlossen: **Benutzerverwaltung** (Phase A, PR #326) und **Logger-Datei-I/O** (Phase B, PR #327). Die vier verbleibenden (Backups, Duplikat-Cache, Error-Verwaltung, Downloads) sowie alle fünf Nutzerentscheidungen aus dem Audit bleiben unverändert offen — Gesamtstatus weiterhin DECISION PENDING.
Davor 2026-09-27 (client_consolidation.txt
Phase B — Logger-Reste bereinigt: `Logger: verbleibende Datei-I/O im
Telegram-Handler` CLOSED, `_load_module_configs()`/`_save_module_configs()`
auf den zentralen, atomaren `services/logger_admin.py`-Pfad umgestellt;
zusätzlich 71 im Code aktive, aber in `data/module_logger_config.json`
fehlende Module nachgetragen (B.2), Findings 435/436 gegen aktuellen Code
erneut verifiziert — unverändert offen/DEFER). Davor: Findings-Closure +
Dokumentations-Konsistenz-Audit: alle 32 zu diesem Zeitpunkt offenen Zeilen
einzeln gegen den Code geprüft — geschlossen: atomare Persistenz Lyrics/
Play-History, Repair-Ergebnissemantik (SAFE_AUTOMATIC-Anzeige, Exit-Code,
CC-Job-Ergebnis), Logger-Cleanup-Verdrahtung, tote `logger_search_module`-
Route, ADR-0001/0002-Status, `resolve_duplicates.py`-Kommentar,
`setup_module_logging()` (bereits durch L7.1 behoben, Zeile war stehen
geblieben); neu: `compute_repair_statistics()` ohne `UNRESOLVED`; Status-
Vokabular vereinheitlicht (siehe „Format einer Zeile"); die nach dem
Format-Abschnitt hängenden CC-LOGGER-Zeilen in die Tabelle zurückgeholt.
Vorheriger Stand 2026-09-22, zuletzt
aktualisiert: CC-AC-10D — Diagnostics & Monitoring API, deutlich
kleiner als geplant: Logger-Konfiguration UND Error-Administration
komplett aus dem Slice zurückgestellt (neuer eigener OPEN-Punkt unten,
s. u.) — beide hängen an Daten, die nur im Prozessspeicher des
Bot-Prozesses existieren (Control Center läuft als separater Prozess,
CLAUDE.md §4); Logger-Konfigurationsänderungen würden zusätzlich erst
nach einem Bot-Neustart wirken (`ModuleLoggerManager` lädt
`data/module_logger_config.json` nur einmal beim Start). Umgesetzt:
nur `GET /api/v1/admin/system/status` (reine Host-Ressourcenmetriken +
echter systemd-Check, `services/system_status.py`, bewusst OHNE
Bot-eigene Laufzeitzähler). Details:
`docs/audits/CC-AC-10D_DIAGNOSTICS_MONITORING_API_2026-09-22.md`. Davor:
CC-AC-10C — Bot & Operations API (Backup + Bot-Neustart +
Wartungsmodus + Navidrome-Scan) — schließt CC-AC-10A-Lücken #7–#12.
Neuer Application-Layer `services/backup_admin.py` (Backup, wegen
Telegram-Kopplung von `BackupHandler`); Wartungsmodus/Neustart/
Navidrome-Scan riefen bereits Telegram-freie Bausteine
(`services/bot_maintenance.py`, `utils/bot_restart_trigger.py`,
`utils/navidrome_scan_trigger.py`) direkt auf, ohne neue Application-
Layer-Datei. Schließt den CC-AC-10A-Bot-Neustart-Entscheidungspunkt
(s. u.). Details:
`docs/audits/CC-AC-10C_BOT_OPERATIONS_API_2026-09-22.md`. Davor:
CC-AC-10B — User Management API, schließt die
CC-AC-10A-Lücke #2–#6 (User anlegen/Navidrome bearbeiten/Rolle ändern/
Berechtigungen ändern/löschen jetzt vollständig als Web-API verfügbar,
inkl. SEC-005-Owner-Guard-Parität und CSRF-Schutz) — Telegram-Seite
(`UserManagementHandler`) bewusst unverändert, Migration darauf ist
CC-AC-10G. Neuer Application-Layer `services/user_admin.py`. Kein neuer
offener Punkt, keine der beiden CC-AC-10A-Fragen betroffen. Details:
`docs/audits/CC-AC-10B_USER_MANAGEMENT_API_2026-09-22.md`. Davor:
CC-AC-10A — Admin Inventory + Architecture Contract, reine
Analyse, keine Code-Änderung — im Rahmen der freigegebenen `CC-AC-10.md`-
Master-Prompt ("Vollständige Administration API Integration", Ziel:
volle Read/Write-Parität statt Read-only). 26 Admin-Funktionen über 7
Bereiche inventarisiert; 12/26 haben bereits einen Web-Endpunkt (10/26
volle Write/Execute) — Kernbefund: die Library-Administration-Domäne
wurde seit dem 15.09.-Capability-Matrix-Stand still auf nahezu volle
Web-Parität gebracht (Job-Registry + CSRF-geschützte Preview/Execute-
Router), während User Management/Backup/Bot-Neustart/Wartungsmodus/
Navidrome-Scan-Trigger/Logger-/Error-Administration unverändert 100%
Telegram-only sind. Zwei neue OPEN-Punkte unten (Bot-Neustart-
Web-Exposition-Widerspruch zur alten Matrix, Logger-Endpunkt-
Granularität). Details: `docs/audits/CC-AC-10A_ADMIN_INVENTORY_ARCHITECTURE_CONTRACT_2026-09-22.md`.
Davor: CC-AC-6, Containment-Härtung (PR #287) — schließt den in
PR #283 (CC-AC-3 Adversarial Review, 3 Runden) entdeckten P1-Fund
`artist_targets()` fehlender Containment-Check bei den vier
vor-PR#283-bestehenden Maintenance-Endpunkten inkl. der zusätzlich
gehärteten `title-edit`-`rel_path`-Bindung; ein eigener Adversarial-
Review von PR #287 selbst (2 Runden) fand und fixte dabei eine
Symlink-Erosion im neuen `title-edit`-Pfad sowie eine Telegram-Handler-
Regression, und legte einen neuen, bewusst zurückgestellten P3-Fund in
`album_targets()` offen (vorbestehend seit CC-AC-3, s. u.). **Analyse-Korrektur (2026-09-21):** der "Artists"-Button in `library.html` ist NICHT redundant — die ursprüngliche CC-AC-5-Analyse war hier unvollständig (Live-Scan vs. gecachter Report sind unterschiedliche Datenquellen). Kein Code-Change, nur die Bewertung wird korrigiert. Siehe die
letzten drei Zeilen der Tabelle unten. Davor: Library Genre Management v2 — Telegram-Genre-Verwaltung
(manuelle Eingabe, `--only-if-missing`, Fehlende-Genres-Einstieg) +
Controlled Genre Revalidation (neue Funktion, Subprozess-Pfad,
bestehende Auto-Learn-Overturn-Regel unverändert wiederverwendet, kein
Einfluss auf den Download-Pfad). Schließt ARCH-031-Follow-ups F1/F3/F4;
F2 (`tags_fingerprint()` rückwirkend für `apply_level1()`) bleibt bewusst
OPEN/DEFER. Zusatzfund: `GenreMapper.reload()` ignoriert das
konfigurierte `mapping_dir` der Instanz (OPEN/DEFER, keine
Produktionsauswirkung reproduziert). Details:
`docs/library/LIBRARY_REPAIR.md` §14, `docs/GENRE_SYSTEM.md` §6/§7. Davor:
ARCH-030 — Error Handler F7 Closure — letztes verbleibendes Finding aus
dem ARCH-026-Audit (F7, `FamilyChatHandler`/`FamilyChallengeHandler`/
`BotRestartHandler`) CLOSED. Dabei ein bisher unentdeckter echter
Monitoring-Gap gefunden: `FamilyChatHandler.process_pending_message()`s
Broadcast-`except`-Block wird über `RichMenuHandler.handle_text_message()`
aufgerufen, das anders als `handle_callback()` keinen zentralen Catch-All
hat — fehlgeschlagene Zustellungen erreichten dadurch nie eine
`EnhancedErrorHandler`-Instanz (strukturell identisch zum in ARCH-028
behobenen Scheduler-Broadcast-Fall). Fix: `FamilyChatHandler` erhält
`error_handler`-Injection, meldet fehlgeschlagene Zustellungen jetzt
zentral. `FamilyChallengeHandler`/`BotRestartHandler` haben 0 lokale
`except`-Blöcke — dokumentierter Verzicht statt Codeänderung. Damit sind
**alle 12 Findings F1–F12 aus ARCH-026 geschlossen**. Siehe
`docs/archive/arch/MusicBot_ARCH-030_Error_Handler_F7_Closure.md`. Davor:
ARCH-029 — Error Handler F8-F12 Closure — die verbleibenden, in ARCH-028
bewusst zurückgestellten Findings F8/F9/F10/F11/F12 aus dem ARCH-026-Audit
CLOSED: doppelte DebugTracker-Session-Lifecycle-Aufrufe (F8) durch
alleinige Besitzer-Zuordnung (`handle_exception(manage_session=...)`)
behoben, inkl. eines beim Testen entdeckten Zusatzfunds im
fire-and-forget-Zweig von `handle_sync_exceptions()`; toter
`handle_error()`-Kompat-Wrapper (F9) und `export_debug_session()`/externe
DebugTracker-API (F10) entfernt; `OSError`-vs-`network`-Kategorisierung
(F11) durch spezifitätsbasierte statt dict-reihenfolge-basierte Auswahl
final korrigiert (`ConnectionError`/`TimeoutError` → `network`);
Production-Logging (F12) loggt personenbezogene Nutzerdaten
(Klarname/Username/Nachrichtentext) nur noch im Debug-Modus, Production
beschränkt sich auf `user_id`/`message_id`. Keine Änderung an der
ARCH-027/028-Architektur. Siehe
`docs/archive/arch/MusicBot_ARCH-029_Error_Handler_F8_F12_Closure.md`. Davor:
ARCH-028 — Error Handler Closure — F4/F5/F6 aus dem ARCH-026-Audit sowie ein
zusätzlicher, bei der Verifikation entdeckter Integrationsfund im
`FamilyChallengeScheduler` (inkl. eines Live-Bugs, `'property' object has no
attribute 'split'`) CLOSED. Download-Pipeline, die 4 zuvor ungenutzten
Injections und die Decorator-Bugs sind behoben; der Scheduler erhält jetzt
`config`+`error_handler` injiziert. F7/F8/F9/F10/F11/F12 aus ARCH-026
unverändert offen/außerhalb Scope (keine davon war Teil dieses Auftrags).
Siehe `docs/archive/arch/MusicBot_ARCH-028_Error_Handler_Closure.md`. Davor:
ARCH-027 — Error Handler Consolidation — F1/F2/F3 aus dem ARCH-026-Audit
CLOSED: `RichMenuHandler` erhält die von `bot.py` erzeugte, PTB-registrierte
`EnhancedErrorHandler`-Instanz jetzt per Constructor Injection statt eine
eigene zweite zu erzeugen; Admin-Statistiken/-Reports/-Reset (`/error_stats`
u. a., `erradmin:*`) zeigen dadurch den tatsächlichen Fehlerzustand. F4–F12
aus ARCH-026 unverändert offen/außerhalb Scope. Siehe
`docs/archive/arch/MusicBot_ARCH-027_Error_Handler_Consolidation.md`. Davor:
ARCH-026 — Enhanced Error Handler Integration & Coverage Audit — 10 neue
OPEN-Findings F1–F8/F11/F12 aufgenommen, Kernbefund: zwei unabhängige
`EnhancedErrorHandler`-Instanzen (bot.py vs. `RichMenuHandler`, nie
synchronisiert, F1) mit Monitoring-Blindspot (F2) und unbegrenzt
wachsendem `recovery_attempts` (F3) bei der praktisch relevanteren
Instanz; die P0-Domäne Download hat gar keine Integration (F4). Reines
Audit, keine Code-Änderung in dieser Phase. Siehe
`docs/archive/arch/MusicBot_ARCH-026_Error_Handler_Integration_Audit.md`. Davor:
ARCH-021-Menu-Subsystem (Models/Permissions/Session-Extraktion, P-2/P-3/P-4,
PR #203) — 4 bewusst zurückgestellte Legacy-Findings aus der Charakterisierung
neu als OPEN (DEFER) aufgenommen (`max_sessions` ohne Durchsetzung,
`MenuSession.state`/`.data`/`.message_id` ungenutzt/write-only), siehe
`docs/archive/arch/MusicBot_ARCH-021_Menu_Architecture_Migration.md`. Davor:
TGPERM-001 CLOSED — Full-Project-Architecture-Audit vom 2026-09-12
(`docs/audits/FULL_PROJECT_ARCHITECTURE_AUDIT_2026-09-12.md`) fand einen
Telegram-Permission-Bypass: 7 Logger-Menüpunkte und die 3 Test-System-
Menüpunkte trugen `access_level=AccessLevel.ADMIN`, liefen aber über den
ungegateten generischen `menu:`-Fallback in `RichMenuSystem.handle_callback()`,
weil ihr automatisch generiertes `callback_data` keinen der gegateten
Präfixe traf — jeder Bot-Nutzer konnte dadurch u. a. das globale Log-Level
ändern oder einen bis zu 900s-Testlauf auslösen. Noch am selben Tag
behoben: die 7 Logger-Items routen jetzt über explizites `callback_data`
in den bereits vorhandenen, gegateten `logger_`-Präfixpfad; die drei
Test-System-Items erhielten einen eigenen `_is_admin()`-Check in
`TestMenuHandler._execute_test_run()`. Neuer Registry-weiter Sweep-Test
schützt gegen dieselbe Fehlerklasse bei zukünftigen Admin-Menüpunkten.
Details siehe Tabelle unten. Davor:
Family Hub (Phase F1–F5) umgesetzt — private Familienstruktur (explizit
konfiguriert, keine erfundenen IDs), Familien-Statistik (wiederverwendet die
bestehende Play-History-Infrastruktur unverändert), bot-interner Familien-Chat,
tägliche Familien-Musik-Challenge mit Scheduler (nach dem bestehenden
`PlayHistoryPoller`-Muster). Von den 5 im Master-Prompt skizzierten
Challenge-Typen wurden nur 3 zuverlässig aus Play-History-Daten umsetzbare
implementiert — „Rate den Song" (bräuchte Audio-/Lyrics-Snippets) und
„Playlist für Stimmung erstellen" (keine automatisch prüfbare Antwort) sind
neue OPEN (DEFER)-Zeilen unten. Vollständige Doku:
`docs/telegram/MENU_SYSTEM.md` Abschnitt 6. Davor:
Telegram-UI für ⚪ akzeptierte Findings + Unaccept CLOSED — direkt im Anschluss
an die Library Closure Phase (nach CLI-Test des Nutzers gegen die echte
Registry): `handlers/library_health_review_handler.py` +
`rich_menu_system.py`-Dispatcher um `review:accepted`/`acccode`/`accshow`/
`unaccept` erweitert; „⚪ Akzeptierte Findings"-Einstieg in der Übersicht →
Liste nach Code → Detail → „↩️ Reaktivieren". +19 Tests. Davor:
Library Closure Phase CLOSED — 7 Lücken aus der Read-only-Analyse in 7 PRs
geschlossen: ID-basierte Review-CLI (`--accept`/`--unaccept`/`--accepted`/
`--show`/`--summary`, additiv), `unaccept_finding`/`get_accepted_findings`/
`get_review_summary`/`ReviewSummary`-Core-API in `findings.py`, Report-Tri-State
🔴 Offen / 🟢 Repariert / ⚪ Akzeptiert, Per-Repair-Verification je Datei
(`_verify_issue_resolved()` → `UNRESOLVED` statt `SUCCESS`, wenn der Befund nach
der Reparatur bleibt), Coverage-Matrix (`disposition_for_code()` +
`test_library_repair_disposition_matrix.py`). „Akzeptiert" == bestehendes
`FALSE_POSITIVE` (Nutzerentscheidung, kein neuer Status). 674 thematische Tests
grün. Siehe `docs/audits/LIBRARY_CLOSURE_AUDIT_2026-09-09.md` +
`docs/audits/LIBRARY_CLOSURE_COVERAGE_MATRIX_2026-09-09.md`. Davor:
Finding I aus dem Test-Bot-Re-Download 2026-09-09 CLOSED — Live-/TV-Session-Marker
mit „ @ " klebte am Songtitel („Remedy @ Deluxe Music Session") → Titel-/Album-Tag
+ Dateiname; `_clean_title_suffixes()` schneidet ein Titelende-`" @ <Rest>"` jetzt
ab (PR #198). Davor:
Finding E Folge-Fund CLOSED — Aufnahme nur auf Compilations/DJ-Mixen: deren Datum
war trotzdem das Ergebnis-Jahr (Fritz Kalkbrenner „Sky and Sand" → 2018 statt
2009/2010); jetzt kein `release_date` → Fallback auf YouTube-/Upload-Jahr (PR #197).
Davor:
Finding E aus der Download-Pipeline-Log-Analyse 2026-09-09 CLOSED — MusicBrainz-
`release-list` unsortiert, `release_list[0]` war oft eine Compilation/DJ-Mix →
falsches Album + Jahr (Akon „Smack That" → 2009 statt 2006). Neuer
`_select_primary_release()`: Compilations zurückstellen, dann früheste
Veröffentlichung (PR #196). Davor:
Finding G aus der Download-Pipeline-Log-Analyse 2026-09-09 CLOSED — MusicBrainz-
`TimeoutError` lief in den generischen `except Exception`-Zweig („💥 Unerwarteter
Fehler" + Stacktrace auf ERROR); jetzt eigener `except asyncio.TimeoutError` auf
WARNING ohne exc_info (Last.fm-Fallback ist der Normalfall) (PR #195). Davor:
Fritz & Paul Kalkbrenner aus dem Download-Pipeline-Testlauf 2026-09-09 CLOSED —
gemeinsamer Nachname: der Parser-Split „Fritz & Paul Kalkbrenner" → primär „Fritz"
(andere, reale Band) → falsches Genre/falscher Ordner. Gezielter Kollab-Override
+ EMP-Schritt-6a-Interception auf dem ungesplitteten Roh-String (PR #194). Davor:
Download-Pipeline-Optimierung K1/H1/H2/H3/M1 (PR #188–#192) — Schritt 15b vom
Loudness-Re-Encode auf verlustfreien ReplayGain-Tag (schließt das DEFER-Finding
„Schritt 15b LUFS-Ziel verifizieren"), yt-dlp-/MB-Detail-Doppelabrufe gecacht,
Cover-Quellen parallel, Resolver-Refresh bedingt. Details siehe
`docs/MusicBot_ENGINEERING_BASELINE_v10.md` §3. Davor:
Finding H aus dem Download-Pipeline-Testlauf 2026-09-09 CLOSED — Last.fm-User-Tags
(„Laut Mitsing"/„Radio") wurden zu Genres, `prioritize_genres()` verlangt jetzt
ein erkennbares Genre (PR #187). Davor:
Finding B aus dem Download-Pipeline-Testlauf 2026-09-09 CLOSED — Fuzzy-Channel-
Match-Schwelle 75→90, verhindert falsche `channel_fuzzy`-Genres (PR #185). Davor:
Findings F + C aus dem Download-Pipeline-Testlauf 2026-09-09 CLOSED — deutscher
Video-Marker klebte am Feature-Namen (PR #182), 8-Zeichen-All-Caps-Kanalname
„MARTERIA" wurde als Akronym gelernt (PR #183). Davor:
Finding A aus dem Download-Pipeline-Testlauf 2026-09-09 CLOSED — Feature-Artists
aus einem `feat.`/`ft.` im Titel gingen komplett verloren, Fix PR #180. Davor:
Doku-Nachzug PR #178 — vier in PR #177 als „chore" mitgelaufene Änderungen
nachdokumentiert (deutsche „(MIT Artist)"-Feature-Credits, `FILENAME_TITLE_MISMATCH`-
Normalisierung, L2 `requested_issue`-Durchreichung inkl. eines dort gefundenen
Execute-Pfad-Bugs, manuelle Mapping-Ergänzungen). Davor:
F-08 (toter Artist-/AutoLearn-Code) CLOSED — Cleanup durchgeführt, siehe
`docs/audits/ARTIST_IDENTITY_RESOLUTION_MIGRATION_2026-09-08.md`. Davor:
INV-01 als akzeptiertes Risiko CLOSED, analog zum DUP-05-Präzedenzfall,
siehe `docs/audits/SERVICES_ARCHITECTURE_AUDIT_2026-09-01.md` §22
(Entscheidung 2026-09-08). Davor: Artist-Identity-Resolution-Migration
Phase A–F — F-01…F-06 CLOSED, F-07 DEFERRED, siehe
`docs/audits/ARTIST_IDENTITY_RESOLUTION_MIGRATION_2026-09-08.md`. Davor:
Library Repair Production Audit P1–P3 CLOSED, siehe
`docs/audits/LIBRARY_REPAIR_P1_P2_P3_CLOSURE_AUDIT_2026-09-08.md`).

---
