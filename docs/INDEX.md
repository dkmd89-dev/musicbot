# docs/ – Index

Einstiegspunkt für die Dokumentation. Die drei wichtigsten Quellen:

- **[README](../README.md)** – Was ist MusicBot?
- **[Engineering Baseline v15](engineering/MusicBot_ENGINEERING_BASELINE_v15.md)** – Wie war der eingefrorene technische Zustand?
- **[Findings-Index](FINDINGS_INDEX.md)** – Was ist gerade offen, was ist geschlossen?

**Ablageregeln:**

- Direkt in `docs/` liegen nur dieser Index, der Findings-Index und je ein Hauptdokument pro Hauptfunktion.
- Details liegen im Ordner des Themas, höchstens einer je Hauptfunktion. Ein Ordner lohnt sich ab zwei Dokumenten.
- Neue Dateinamen tragen kein `MusicBot_` und wiederholen den Ordnernamen nicht. Audits tragen ein Datum im Namen.
- Abgeschlossenes liegt unter `archive/`, datierte Prüfungen und Entscheidungen unter `audits/`.
- Vorlage für neue Detaildokumente: [DOCUMENTATION_TEMPLATE](engineering/DOCUMENTATION_TEMPLATE.md)

**Status-Legende:** **CURRENT** = aktuell gültig, statischer Inhalt · **LIVING** = aktuell gültig, fortlaufend aktualisiert · **BASELINE** = bewusst eingefrorener technischer Referenzpunkt zu einem Freeze-Zeitpunkt · **HISTORICAL** = abgeschlossenes Entscheidungs-/Analyseprotokoll, nicht mehr verändert · **SUPERSEDED** = durch neuere Version abgelöst · **REMOVED** = Funktion entfernt, Dokument als historische Referenz erhalten.

**Ist Finding X gerade offen oder geschlossen?** → [`FINDINGS_INDEX.md`](FINDINGS_INDEX.md) ist die einzige lebende Quelle, Begründungen stehen in den [Details](audits/FINDINGS_DETAILS_2026-12-23.md). Baselines und Audits zeigen den Zustand zu ihrem jeweiligen Zeitpunkt, nicht den heutigen Status.

---

## Hauptfunktionen

Status: CURRENT, soweit nicht anders vermerkt.

| Hauptdokument | Details |
|---|---|
| **[Control Center](CONTROL_CENTER.md)** | [Overview](control-center/OVERVIEW.md) · [Downloads](control-center/DOWNLOADS.md) · [Library](control-center/LIBRARY.md) · [Artist-Detail](control-center/LIBRARY_ARTIST.md) · [Navidrome](control-center/NAVIDROME.md) · [Statistics](control-center/STATISTICS.md) · [Health & Repair](control-center/HEALTH_REPAIR.md) · [Mappings](control-center/MAPPINGS.md) · [Ausbauplan Mapping-Oberfläche](control-center/MAPPING_UI_PLAN.md) (Entwurf) · [Auto Learn](control-center/AUTO_LEARN.md) · [Logs](control-center/LOGS.md) · [Administration](control-center/ADMINISTRATION.md) · [UI-Standard](control-center/UI_STANDARD.md) (normativ) · [API-Referenz](control-center/API_REFERENCE.md) · [API-Antworten](control-center/API_RESPONSES.md) |
| **[Telegram-Bot](TELEGRAM_BOT.md)** | [Menü-System](telegram/MENU_SYSTEM.md) · [Navidrome-Menü](telegram/NAVIDROME_MENU.md) · [Status-Menü](telegram/STATUS_MENU.md) · [Fehlerbehandlung & Test-System](telegram/ERROR_HANDLING_AND_TEST_MENU.md) |
| **[Music Pipeline](MUSIC_PIPELINE.md)** | [Download](music-pipeline/DOWNLOAD.md) · [Metadaten](music-pipeline/METADATA.md) · [Artist & Titel](music-pipeline/ARTIST_TITLE.md) · [Duplikate](music-pipeline/DUPLICATE_DETECTION.md) · [Cover, Lyrics, Audio](music-pipeline/COVER_LYRICS_AUDIO.md) · [Discogs](music-pipeline/DISCOGS_INTEGRATION.md) |
| **[Library-Pflege](LIBRARY_MANAGEMENT.md)** | [Health](library/LIBRARY_HEALTH.md) · [Repair](library/LIBRARY_REPAIR.md) · Regelbasis der Duplikat-Bereinigung: [Audit 2026-09-01](audits/DUPLICATE_RESOLUTION_ARCHITECTURE_2026-09-01.md) |
| **[Genre-System](GENRE_SYSTEM.md)** | [Discogs](music-pipeline/DISCOGS_INTEGRATION.md) · [Mappings im Control Center](control-center/MAPPINGS.md) · [Auto Learn](control-center/AUTO_LEARN.md) |
| **[Music Intelligence](MUSIC_INTELLIGENCE.md)** | [Discovery 2.0](music-intelligence/DISCOVERY_2_0.md) · [Discovery 3.0: Funktionsmatrix](music-intelligence/DISCOVERY_3_0_FUNKTIONSMATRIX.md) · [Hybrid Discovery Blueprint](music-intelligence/HYBRID_DISCOVERY_BLUEPRINT_1_0.md) · [BPM Analyzer](music-intelligence/BPM_ANALYZER.md) · [BPM-Konsistenztest](music-intelligence/BPM_CONSISTENCY_CHECK.md) |
| **[Infrastruktur](INFRASTRUCTURE.md)** | [Konfiguration](infrastructure/CONFIGURATION.md) · [Reverse Proxy](infrastructure/REVERSE_PROXY.md) |

## Engineering

| Dokument | Status | Kurzthema |
|---|---|---|
| [CLAUDE.md](../CLAUDE.md) | CURRENT | Arbeitsregeln, Schichtgrenzen |
| [Testen](engineering/TESTING.md) | CURRENT | Testaufruf, Aufbau, Regeln |
| [Baseline v16](engineering/MusicBot_ENGINEERING_BASELINE_v16.md) | **BASELINE — DRAFT 2026-12-24** | Zwischenstand nach dem v15-Freeze, nicht eingefroren |
| [Baseline v15](engineering/MusicBot_ENGINEERING_BASELINE_v15.md) | **BASELINE — FROZEN 2026-12-24, Freeze-Gate APPROVED** | Aktueller eingefrorener Referenzpunkt (27 Commits seit v14). Vollsuite: 9243 passed / 1 skipped / 1 failed, Fund behoben, Nachlauf 2513 passed |

---

## Audits (`docs/audits/`)

Audits dokumentieren den Zustand zu ihrem Erstellungszeitpunkt. Für den laufenden Finding-Stand ist **immer** `FINDINGS_INDEX.md` maßgeblich — nicht der älteste oder auffälligste Status-Begriff in einem Audit.

### Control Center
- [audits/GENRE_ANALYSIS_2026-12-24.md](audits/GENRE_ANALYSIS_2026-12-24.md) — Genre-Verwaltung: Abhängigkeiten, read-only Analyse der Navidrome-Genres, Konzept für Empfehlungen und Alias-Löschen (Phase 0/1).
- [audits/ARTIST_GENRE_WORKFLOW_ANALYSIS_2026-12-25.md](audits/ARTIST_GENRE_WORKFLOW_ANALYSIS_2026-12-25.md) — Artist- und Genre-Workflow: Ursachen falscher Genres und Namen, Datenbestand, Fix-Pakete
- [audits/MAPPING_ADMIN_CHARACTERIZATION_AND_PROPOSAL_2026-09-29.md](audits/MAPPING_ADMIN_CHARACTERIZATION_AND_PROPOSAL_2026-09-29.md) — Mapping-Administration: Inventur, Persistenz-/Reload-Befund, Architekturvorschlag (M1).
- [audits/MAPPING_COMPLETION_PLAN_2026-09-30.md](audits/MAPPING_COMPLETION_PLAN_2026-09-30.md) — Abschlussplan der Mapping-Administration (Schritte 5.0–5.4, B1–B4, Gates G1–G6, Abgleich mit UI-Standard).
- [audits/CONTROL_CENTER_ARCHITECTURE_2026-09-15.md](audits/CONTROL_CENTER_ARCHITECTURE_2026-09-15.md) — Architekturvorschlag `control_center/` (FastAPI), API-Design, Auth-Flow, Deployment.
- [audits/CONTROL_CENTER_ARCHITECTURE_AUDIT_2026-09-15.md](audits/CONTROL_CENTER_ARCHITECTURE_AUDIT_2026-09-15.md) — Phase-0-Snapshot (bestehende Architektur, Reuse-Kandidaten, Roadmap).
- [audits/CONTROL_CENTER_CAPABILITY_MATRIX_2026-09-15.md](audits/CONTROL_CENTER_CAPABILITY_MATRIX_2026-09-15.md) — CLI/Telegram/Service/Web-Status-Mapping.
- [audits/CONTROL_CENTER_UI_INVENTORY_2026-09-28.md](audits/CONTROL_CENTER_UI_INVENTORY_2026-09-28.md) — CC-UI-0-Snapshot (Seiten-Matrix, U1–U18, offene Entscheidungen).
- [designs/control-center-ui/](designs/control-center-ui/) — Layout-Mockups A/B/C (DRAFT, statische HTML-Mockups, keine Produktionsdateien).

- [audits/MUSIC_INTELLIGENCE_AUDIT_2026-12-21.md](audits/MUSIC_INTELLIGENCE_AUDIT_2026-12-21.md) — Audit der acht Funktionsbereiche und Roadmap.

### Library Health & Repair
- [audits/PHASE2_LIBRARY_REPAIR_CLOSURE_AUDIT_2026-09-04.md](audits/PHASE2_LIBRARY_REPAIR_CLOSURE_AUDIT_2026-09-04.md) — Phase-2-Closure (E1–E4-Evidenzstandard, Verdikt 🟡 CONDITIONALLY APPROVED, inzwischen vollständig erfüllt).
- [audits/LIBRARY_REPAIR_P1_P2_P3_CLOSURE_AUDIT_2026-09-08.md](audits/LIBRARY_REPAIR_P1_P2_P3_CLOSURE_AUDIT_2026-09-08.md) — P1–P3-Closure (Verdikt 🟢 APPROVED).
- [audits/ARCH-031_032_LIBRARY_MAINTENANCE_CONSOLIDATION_CLOSURE_2026-09-14.md](audits/ARCH-031_032_LIBRARY_MAINTENANCE_CONSOLIDATION_CLOSURE_2026-09-14.md) — Abschlussbericht ARCH-031/032, Verdikt 🟢 CLOSED.
- [audits/LIBRARY_CLOSURE_COVERAGE_MATRIX_2026-09-09.md](audits/LIBRARY_CLOSURE_COVERAGE_MATRIX_2026-09-09.md) — Health-Code → Disposition → Executor → Verifikation für alle 53 Codes.
- [audits/LIBRARY_CLOSURE_AUDIT_2026-09-09.md](audits/LIBRARY_CLOSURE_AUDIT_2026-09-09.md) — Library-Closure-Phase (7 Lücken in 7 PRs geschlossen).
- [audits/CC-LIB-FINAL_PHASE_C_SERVICE_LAYER_AUDIT_2026-09-27.md](audits/CC-LIB-FINAL_PHASE_C_SERVICE_LAYER_AUDIT_2026-09-27.md) — Service-Layer-Funktionsmatrix aller Library-/Metadata-Aktionen.

### Artist-Identity / P0-/P1-Audits
- [audits/P0_MAPPING_BASELINE_2026-09-02.md](audits/P0_MAPPING_BASELINE_2026-09-02.md) — P0-A (`artist_genre.yaml`-Baseline).
- [audits/P0_GENRE_CHARACTERIZATION_2026-09-02.md](audits/P0_GENRE_CHARACTERIZATION_2026-09-02.md) — P0-C (`genre_processor.py`).
- [audits/P0_ARTIST_PROCESSOR_AUDIT_2026-09-02.md](audits/P0_ARTIST_PROCESSOR_AUDIT_2026-09-02.md) — P0-D (`artist_processor.py`).
- [audits/P0_DUPLICATE_DETECTOR_AUDIT_2026-09-02.md](audits/P0_DUPLICATE_DETECTOR_AUDIT_2026-09-02.md) — P0-E (`detector.py`).
- [audits/P0_DUPLICATE_CACHE_AUDIT_2026-09-02.md](audits/P0_DUPLICATE_CACHE_AUDIT_2026-09-02.md) — P0-F (`cache.py`).
- [audits/P0_METADATA_DUPLICATE_GESAMTAUDIT_2026-09-02.md](audits/P0_METADATA_DUPLICATE_GESAMTAUDIT_2026-09-02.md) — Gesamtaudit über P0-A–F.
- [audits/P1_DUPLICATE_DETECTOR_ARTIST_NORMALIZER_WIRING_2026-09-02.md](audits/P1_DUPLICATE_DETECTOR_ARTIST_NORMALIZER_WIRING_2026-09-02.md) — P1 (Ursache P0-E).
- [audits/ARTIST_IDENTITY_RESOLUTION_MIGRATION_2026-09-08.md](audits/ARTIST_IDENTITY_RESOLUTION_MIGRATION_2026-09-08.md) — Artist-Identity-Resolution-Migration (Phase A–F).
- [audits/FULL_PROJECT_ARCHITECTURE_AUDIT_2026-09-12.md](audits/FULL_PROJECT_ARCHITECTURE_AUDIT_2026-09-12.md) — Vollprojekt-Audit, P1-Fund TGPERM-001 (am selben Tag behoben).

### Technical Debt / Services
- [audits/MAIN_CODEBASE_HEALTH_CHECK_2026-09-03.md](audits/MAIN_CODEBASE_HEALTH_CHECK_2026-09-03.md) — Aufräum-/Konsistenz-Check `main/`.
- [audits/HANDLER_METHOD_LEVEL_SWEEP_2026-09-03.md](audits/HANDLER_METHOD_LEVEL_SWEEP_2026-09-03.md) — Funktions-/Methoden-Sweep der Handler/Adapter.
- [audits/TECHNICAL_DEBT_CLEANUP_2026-09-01.md](audits/TECHNICAL_DEBT_CLEANUP_2026-09-01.md) — Behebung P2/P3-Findings aus v6 + `MusicBot_ARCHITECTURE_EVOLUTION.md`.
- [audits/SERVICES_ARCHITECTURE_AUDIT_2026-09-01.md](audits/SERVICES_ARCHITECTURE_AUDIT_2026-09-01.md) — `services/`-Architektur-Audit.
- [audits/DL_RETRY_CLASSIFICATION_2026-09-01.md](audits/DL_RETRY_CLASSIFICATION_2026-09-01.md) — DL-03/DL-05 Fehlerklassifikation.
- [audits/ENHANCED_METADATA_PROCESSOR_PROCESS_SINGLE_TRACK_2026-09-01.md](audits/ENHANCED_METADATA_PROCESSOR_PROCESS_SINGLE_TRACK_2026-09-01.md) — Characterization `process_single_track()`.
- [audits/SERVICES_TELEGRAM_COUPLING_2026-09-01.md](audits/SERVICES_TELEGRAM_COUPLING_2026-09-01.md) — Telegram-Kopplungs-Audit `services/`.
- [audits/MUSICBRAINZ_RETRIES_DECISION_AUDIT_2026-09-01.md](audits/MUSICBRAINZ_RETRIES_DECISION_AUDIT_2026-09-01.md) — AE-04 Fachentscheidung.


### Weitere Audits

- [audits/DOCUMENTATION_FINAL_VERIFICATION_2026-12-23.md](audits/DOCUMENTATION_FINAL_VERIFICATION_2026-12-23.md) — Abschlussprüfung der Dokumentation (PARTIALLY COMPLETED, DOC-10 offen)
- [audits/DOCUMENTATION_MODERNIZATION_REPORT_2026-12-23.md](audits/DOCUMENTATION_MODERNIZATION_REPORT_2026-12-23.md) — Abschlussbericht der Doku-Neuordnung
- [audits/ARTIST_RESOLUTION_ARCHITECTURE_GATE_2026-09-30.md](audits/ARTIST_RESOLUTION_ARCHITECTURE_GATE_2026-09-30.md)
- [audits/CC-AC-10A_ADMIN_INVENTORY_ARCHITECTURE_CONTRACT_2026-09-22.md](audits/CC-AC-10A_ADMIN_INVENTORY_ARCHITECTURE_CONTRACT_2026-09-22.md)
- [audits/CC-AC-10B_USER_MANAGEMENT_API_2026-09-22.md](audits/CC-AC-10B_USER_MANAGEMENT_API_2026-09-22.md)
- [audits/CC-AC-10C_BOT_OPERATIONS_API_2026-09-22.md](audits/CC-AC-10C_BOT_OPERATIONS_API_2026-09-22.md)
- [audits/CC-AC-10D_DIAGNOSTICS_MONITORING_API_2026-09-22.md](audits/CC-AC-10D_DIAGNOSTICS_MONITORING_API_2026-09-22.md)
- [audits/CC-LOGGER-L3_RUNTIME_CONTROL_ARCHITECTURE_DECISION_2026-09-23.md](audits/CC-LOGGER-L3_RUNTIME_CONTROL_ARCHITECTURE_DECISION_2026-09-23.md)
- [audits/CC-LOGGER-L4_STARTUP_CONFIG_API_2026-09-23.md](audits/CC-LOGGER-L4_STARTUP_CONFIG_API_2026-09-23.md)
- [audits/CC-LOGGER-L5_RUNTIME_SNAPSHOT_CONTROLLED_APPLY_2026-09-23.md](audits/CC-LOGGER-L5_RUNTIME_SNAPSHOT_CONTROLLED_APPLY_2026-09-23.md)
- [audits/CC-LOGGER-L6.1_FILE_HANDLER_CONTROL_2026-09-27.md](audits/CC-LOGGER-L6.1_FILE_HANDLER_CONTROL_2026-09-27.md)
- [audits/CC-LOGGER-L6.2_LEVEL_CONTROL_2026-09-27.md](audits/CC-LOGGER-L6.2_LEVEL_CONTROL_2026-09-27.md)
- [audits/CC-LOGGER-L6_LOGGER_UI_2026-09-23.md](audits/CC-LOGGER-L6_LOGGER_UI_2026-09-23.md)
- [audits/CC-LOGGER-L7.1_SETUP_MODULE_LOGGING_CONFIG_2026-09-27.md](audits/CC-LOGGER-L7.1_SETUP_MODULE_LOGGING_CONFIG_2026-09-27.md)
- [audits/CC-LOGGER-L7_TELEGRAM_MIGRATION_2026-09-26.md](audits/CC-LOGGER-L7_TELEGRAM_MIGRATION_2026-09-26.md)
- [audits/CC_LOGGER_L2_READ_API_2026-09-23.md](audits/CC_LOGGER_L2_READ_API_2026-09-23.md)
- [audits/CLIENT_CONSOLIDATION_PHASE_D_DOWNLOAD_RUNTIME_2026-09-27.md](audits/CLIENT_CONSOLIDATION_PHASE_D_DOWNLOAD_RUNTIME_2026-09-27.md)
- [audits/DUPLICATE_RESOLUTION_ARCHITECTURE_2026-09-01.md](audits/DUPLICATE_RESOLUTION_ARCHITECTURE_2026-09-01.md) — Entscheidungsregeln der Duplikat-Bereinigung (historischer Stand mit Nachträgen, Regelbasis für `services/duplicate/`)
- [audits/DUP05_IN_FLIGHT_RACE_FIX_2026-09-02.md](audits/DUP05_IN_FLIGHT_RACE_FIX_2026-09-02.md)
- [audits/ERROR_ADMINISTRATION_ARCHITECTURE_ANALYSIS_2026-09-27.md](audits/ERROR_ADMINISTRATION_ARCHITECTURE_ANALYSIS_2026-09-27.md)
- [audits/NAVIDROME_MENU_HANDLER_REFACTORING_MIGRATION_PLAN_2026-09-13.md](audits/NAVIDROME_MENU_HANDLER_REFACTORING_MIGRATION_PLAN_2026-09-13.md)
- [audits/PARSE_MODE_AUDIT_2026-09-13.md](audits/PARSE_MODE_AUDIT_2026-09-13.md)
- [audits/SECURITY_SECRETS_IN_LOGS_SWEEP_2026-09-02.md](audits/SECURITY_SECRETS_IN_LOGS_SWEEP_2026-09-02.md)
- [audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md](audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md)

---

## Architekturentscheidungen, Entwürfe und Diagramme

**ADRs** (`docs/adr/`, alle zur Library-Repair, umgesetzt):
[0001 Maintenance-Actions](adr/0001-library-maintenance-actions-not-finding-driven.md) ·
[0002 Script-Boilerplate](adr/0002-consolidate-repair-script-boilerplate.md) ·
[0003 Bestätigung je Artist](adr/0003-telegram-level2-level3-per-artist-confirmation.md) ·
[0004 Run-Tracking](adr/0004-shared-run-tracking-module.md)

**Entwürfe:** [UI-Entwürfe](designs/control-center-ui/README.md) (statische HTML-Mockups, keine Produktionsdateien) ·
[Telegram-Repair-Integration](designs/library-repair-telegram-integration-overview.md) (SUPERSEDED)

**Diagramme** (PlantUML, Planungsstand vom September 2026, nicht der heutige Code):
[Container](diagrams/c4-container-library-repair-telegram.puml) ·
[Kontext](diagrams/c4-context-library-repair-telegram.puml) ·
[Level 2/3 je Artist](diagrams/seq-level2-level3-telegram-per-artist.puml) ·
[Maintenance-Action](diagrams/seq-library-maintenance-action.puml)

---

## Archiv (`docs/archive/`)

Alles hier ist abgeschlossen und nicht als aktueller Zustand zu lesen. Einzelne Dokumente nennen sich im Kopf noch LIVING oder CURRENT (z. B. `arch/MusicBot_ARCH-021_Menu_Architecture_Migration.md` und `MusicBot_TELEGRAM_MENU_SYSTEM_PHASE_HISTORY.md`); das gab den damaligen Stand wieder.

### Abgelöste Baselines

| Baseline | Freeze | Vollsuite |
|---|---|---|
| [v14](archive/MusicBot_ENGINEERING_BASELINE_v14.md) | 2026-12-23 | 8930 passed |
| [v13](archive/MusicBot_ENGINEERING_BASELINE_v13.md) | 2026-09-30 | 7217 passed |
| [v12](archive/MusicBot_ENGINEERING_BASELINE_v12.md) | 2026-09-29 | 6576 passed |
| [v11](archive/MusicBot_ENGINEERING_BASELINE_v11.md) | 2026-09-28 | 6160 passed |
| [v10](archive/MusicBot_ENGINEERING_BASELINE_v10.md) | 2026-09-14 | 4250 passed |
| [v9](archive/MusicBot_ENGINEERING_BASELINE_v9.md) | 2026-09-07 | 2580 passed |
| [v8](archive/MusicBot_ENGINEERING_BASELINE_v8.md) | 2026-09-02 | 1698 passed |
| [v7](archive/MusicBot_ENGINEERING_BASELINE_v7.md) | 2026-09-01 | 1673 passed |
| [v6](archive/MusicBot_ENGINEERING_BASELINE_v6.md) | 2026-09-01 | 1634 passed |
| [v5](archive/MusicBot_ENGINEERING_BASELINE_v5.md) | 2026-08-26 | 1123 passed |
| [v4](archive/MusicBot_ENGINEERING_BASELINE_v4.md) | 2026-08-26 | 1107 passed |
| [v3](archive/MusicBot_ENGINEERING_BASELINE_v3.md) | 2026-08-25 | 1063 passed |
| [v2](archive/MusicBot_ENGINEERING_BASELINE_v2.md) | 2026-08-25 | – |
| [v1](archive/MusicBot_ENGINEERING_BASELINE.md) | – | – |

### Architektur

- [Architektur-Evolution](archive/MusicBot_ARCHITECTURE_EVOLUTION.md) (HISTORICAL) — Herleitung der Invarianten INV-01/INV-02 und der AE-Punkte, in Code und Tests zitiert.
- [archive/arch/](archive/arch/) — ARCH-001 bis ARCH-031 (Migrationsprotokolle, Charakterisierungen). Aktueller Stand der Library-Maintenance: [Library Repair](library/LIBRARY_REPAIR.md) §11/§12.
- [archive/post-arch/](archive/post-arch/) — POST-ARCH-009 bis POST-ARCH-018 (Revalidierungs-Audits).
- [Final Architecture Closure](archive/MusicBot_FINAL_ARCHITECTURE_CLOSURE.md), [AE-12 Design-Audit](archive/MusicBot_AE12_DESIGN_SAFETY_AUDIT.md), [AE-12 Closure](archive/AE-12_Closure_Audit.md) — Freeze-Gate-Prüfung und AE-12.
- [Services-Zielarchitektur](archive/MusicBot_SERVICES_Zielarchitektur_Audit.md), [Post-Services-Audit](archive/POST-SERVICES_PROJECT-WIDE_ARCHITECTURE_AUDIT.md), [Reverse-Engineered-Dokumentation](archive/musicbot_REVERSE_ENGINEERED_DOCUMENTATION.md)

### Phasen und Einzelfunde

- **Download-Pipeline-Stabilität:** [Überblick](archive/MusicBot_DOWNLOAD_PIPELINE_STABILITY_PHASE.md), dazu `archive/MusicBot_DOWNLOAD_PIPELINE_STABILITY_PHASE0_AUDIT.md` bis `…PHASE2N_RES01_AUDIT.md`. Der dort noch akzeptierte Punkt (Hard-Cancel während FFmpeg-Postprocessing) steht im [Findings-Index](FINDINGS_INDEX.md).
- **Metadata-Quality:** `archive/MusicBot_METADATA_QUALITY_PHASE0_AUDIT.md` bis `…PHASE4_META11_AUDIT.md` (META-01 bis META-04, META-11).
- **Phase 3 bis 5:** [Music Quality & Library Intelligence](archive/MusicBot_PHASE3_MUSIC_QUALITY_LIBRARY_INTELLIGENCE.md) · [Failure-Path-Audit](archive/MusicBot_PHASE4_FAILURE_PATH_AUDIT.md) · [Performance-Baseline](archive/MusicBot_PHASE5_PERFORMANCE_BASELINE.md)
- **Telegram-Menü:** [Phasenprotokolle](archive/MusicBot_TELEGRAM_MENU_SYSTEM_PHASE_HISTORY.md)
- **Metadata Reprocessing (REMOVED):** [Werkzeug](archive/METADATA_REPROCESSING.md) · [Test CHAPO102](archive/METADATA_REPROCESSING_TEST_CHAPO102.md) · [Test Nina Chuba](archive/METADATA_REPROCESSING_TEST_NINA_CHUBA.md)
- **Nach Baselines:** [Triage vor v3](archive/MusicBot_POST_BASELINE_TRIAGE.md) · [Risiko-Audit nach v4](archive/MusicBot_POST_BASELINE_v4_HEALTH_RISK_AUDIT.md)
- **Einzelfunde:** [MB-01](archive/MusicBot_MB01_ARTIST_MISMATCH_AUDIT.md) · [TAG-01](archive/MusicBot_TAG01_MULTI_ARTIST_TAG_AUDIT.md) · [TESTENV-01](archive/MusicBot_TESTENV01_ISOLATION_AUDIT.md) · [FINDING-4](archive/MusicBot_FINDING_4_FORENSIC_AUDIT.md)

Code-Kommentare und Test-Docstrings zitieren viele Pfade unter `archive/` und `audits/`. Beim Verschieben müssen sie mitgezogen werden.

`docs/prompts/` enthält historische Auftragstexte. Der Ordner ist git-ignoriert und nur lokal vorhanden.

---

## Umzugstabelle

Historische Dokumente nennen weiterhin die alten Pfade. Ihr Text bleibt unverändert, hier steht der heutige Ort.

| Alter Pfad | Neuer Pfad | Umzug |
|---|---|---|
| `docs/API_REFERENCE.md` | [control-center/API_REFERENCE.md](control-center/API_REFERENCE.md) | 2026-12-24 |
| `docs/API_RESPONSES.md` | [control-center/API_RESPONSES.md](control-center/API_RESPONSES.md) | 2026-12-24 |
| `docs/BPM_ANALYZER.md` | [music-intelligence/BPM_ANALYZER.md](music-intelligence/BPM_ANALYZER.md) | 2026-12-24 |
| `docs/BPM_CONSISTENCY_CHECK.md` | [music-intelligence/BPM_CONSISTENCY_CHECK.md](music-intelligence/BPM_CONSISTENCY_CHECK.md) | 2026-12-24 |
| `docs/CONFIGURATION.md` | [infrastructure/CONFIGURATION.md](infrastructure/CONFIGURATION.md) | 2026-12-24 |
| `docs/CONTROL_CENTER_REVERSE_PROXY.md` | [infrastructure/REVERSE_PROXY.md](infrastructure/REVERSE_PROXY.md) | 2026-12-24 |
| `docs/control-center/_TEMPLATE.md` | [engineering/DOCUMENTATION_TEMPLATE.md](engineering/DOCUMENTATION_TEMPLATE.md) | 2026-12-24 |
| `docs/CONTROL_CENTER_UI_STANDARD.md` | [control-center/UI_STANDARD.md](control-center/UI_STANDARD.md) | 2026-12-24 |
| `docs/DISCOGS_INTEGRATION.md` | [music-pipeline/DISCOGS_INTEGRATION.md](music-pipeline/DISCOGS_INTEGRATION.md) | 2026-12-24 |
| `docs/LIBRARY_HEALTH.md` | [library/LIBRARY_HEALTH.md](library/LIBRARY_HEALTH.md) | 2026-12-24 |
| `docs/LIBRARY_REPAIR.md` | [library/LIBRARY_REPAIR.md](library/LIBRARY_REPAIR.md) | 2026-12-24 |
| `docs/METADATA_REPROCESSING.md` | [archive/METADATA_REPROCESSING.md](archive/METADATA_REPROCESSING.md) | 2026-12-24 |
| `docs/MusicBot_ARCHITECTURE_EVOLUTION.md` | [archive/MusicBot_ARCHITECTURE_EVOLUTION.md](archive/MusicBot_ARCHITECTURE_EVOLUTION.md) | 2026-12-24 |
| `docs/MusicBot_DUPLICATE_RESOLUTION_ARCHITECTURE.md` | [audits/DUPLICATE_RESOLUTION_ARCHITECTURE_2026-09-01.md](audits/DUPLICATE_RESOLUTION_ARCHITECTURE_2026-09-01.md) | 2026-12-24 |
| `docs/MusicBot_ENGINEERING_BASELINE_v14.md` | [archive/MusicBot_ENGINEERING_BASELINE_v14.md](archive/MusicBot_ENGINEERING_BASELINE_v14.md) | 2026-12-24 |
| `docs/MusicBot_ENGINEERING_BASELINE_v15.md` | [engineering/MusicBot_ENGINEERING_BASELINE_v15.md](engineering/MusicBot_ENGINEERING_BASELINE_v15.md) | 2026-12-24 |
| `docs/MusicBot_NAVIDROME_MENU_ARCHITECTURE.md` | [telegram/NAVIDROME_MENU.md](telegram/NAVIDROME_MENU.md) | 2026-12-24 |
| `docs/MusicBot_STATUS_MENU_CLOSURE.md` | [telegram/STATUS_MENU.md](telegram/STATUS_MENU.md) | 2026-12-24 |
| `docs/MusicBot_TELEGRAM_MENU_SYSTEM.md` | [telegram/MENU_SYSTEM.md](telegram/MENU_SYSTEM.md) | 2026-12-24 |
| `docs/TESTING.md` | [engineering/TESTING.md](engineering/TESTING.md) | 2026-12-24 |
| `docs/CONTROL_CENTER_AUTO_LEARN.md` | [control-center/AUTO_LEARN.md](control-center/AUTO_LEARN.md) | 2026-12-23 |
| `docs/CONTROL_CENTER_MAPPING_MANAGEMENT.md` | [control-center/MAPPINGS.md](control-center/MAPPINGS.md) | 2026-12-23 |
