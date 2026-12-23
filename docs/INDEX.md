# docs/ – Index

Einstiegspunkt für die Dokumentation. Drei Ebenen:

- **README.md** – Was ist MusicBot? (für Menschen)
- **`docs/MusicBot_ENGINEERING_BASELINE_v14.md`** – Wie war der eingefrorene technische Zustand? (für Wartung/Entwicklung)
- **`docs/FINDINGS_INDEX.md`** – Was ist gerade offen, was ist geschlossen? (lebendes Register)

**Regel:** Im direkten `docs/`-Root liegen **CURRENT**-, **LIVING**- und **BASELINE**-Dokumente. Historische Dokumente (Baselines, ARCH-Protokolle, abgeschlossene Phasen) liegen unter `docs/archive/`, `docs/archive/arch/` oder `docs/archive/post-arch/`.

**Begründete Ausnahmen im Root:** [METADATA_REPROCESSING.md](METADATA_REPROCESSING.md) (**REMOVED**) und [MusicBot_ARCHITECTURE_EVOLUTION.md](MusicBot_ARCHITECTURE_EVOLUTION.md) (**HISTORICAL**) bleiben dort, weil Code-Kommentare, Tests, Baselines und Audits ihre Pfade nennen. Beide tragen die Kennzeichnung im Dokument selbst.

**Status-Legende:** **CURRENT** = aktuell gültig, statischer Inhalt · **LIVING** = aktuell gültig, fortlaufend aktualisiert · **BASELINE** = bewusst eingefrorener technischer Referenzpunkt zu einem Freeze-Zeitpunkt · **HISTORICAL** = abgeschlossenes Entscheidungs-/Analyseprotokoll, nicht mehr verändert · **SUPERSEDED** = durch neuere Version abgelöst · **REMOVED** = Funktion entfernt, Dokument als historische Referenz erhalten.

**Ist Finding X gerade offen oder geschlossen?** → [`FINDINGS_INDEX.md`](FINDINGS_INDEX.md) — **die einzige lebende Quelle** für den aktuellen Finding-Stand (Status `OPEN`, `DEFER`, `ACCEPTED RISK`, `CLOSED` sowie sonstige laufende Zustände). Historische Baselines und Audits dokumentieren den Zustand zu ihrem jeweiligen Analyse-/Freeze-Zeitpunkt — sie definieren **nicht** den heutigen Status. Die Tech-Debt-Tabelle in jeder Baseline bleibt ein eingefrorener Schnappschuss zum Freeze-Zeitpunkt.

---

## Navigation

Status: CURRENT, soweit nicht anders vermerkt. **H** = Hauptdokumentation.

| Kategorie | Dokumente |
|---|---|
| 1. Projektgrundlagen | [README](../README.md) · [CLAUDE.md](../CLAUDE.md) (Arbeitsregeln, Schichtgrenzen) |
| 2. Architektur und Standards | [UI-Standard](CONTROL_CENTER_UI_STANDARD.md) (normativ) · [Architektur-Evolution](MusicBot_ARCHITECTURE_EVOLUTION.md) (HISTORICAL) · [Doku-Template](control-center/_TEMPLATE.md) |
| 3. Control Center | **H** [Control Center](CONTROL_CENTER.md) · [Overview](control-center/OVERVIEW.md) · [Downloads](control-center/DOWNLOADS.md) · [Library](control-center/LIBRARY.md) · [Artist-Detail](control-center/LIBRARY_ARTIST.md) · [Navidrome](control-center/NAVIDROME.md) · [Statistics](control-center/STATISTICS.md) · [Health & Repair](control-center/HEALTH_REPAIR.md) · [Mappings](control-center/MAPPINGS.md) · [Auto Learn](control-center/AUTO_LEARN.md) · [Logs](control-center/LOGS.md) · [Administration](control-center/ADMINISTRATION.md) · [Reverse Proxy](CONTROL_CENTER_REVERSE_PROXY.md) |
| 4. Telegram-Bot | **H** [Telegram-Bot](TELEGRAM_BOT.md) · [Menü-System](MusicBot_TELEGRAM_MENU_SYSTEM.md) · [Navidrome-Menü](MusicBot_NAVIDROME_MENU_ARCHITECTURE.md) · [Status-Menü](MusicBot_STATUS_MENU_CLOSURE.md) · [Fehlerbehandlung & Test-System](telegram/ERROR_HANDLING_AND_TEST_MENU.md) |
| 5. Music Pipeline | **H** [Music Pipeline](MUSIC_PIPELINE.md) · [Download](music-pipeline/DOWNLOAD.md) · [Metadaten](music-pipeline/METADATA.md) · [Artist & Titel](music-pipeline/ARTIST_TITLE.md) · [Duplikate](music-pipeline/DUPLICATE_DETECTION.md) · [Cover, Lyrics, Audio](music-pipeline/COVER_LYRICS_AUDIO.md) |
| 5a. Library-Pflege | **H** [Library-Pflege](LIBRARY_MANAGEMENT.md) · [Health](LIBRARY_HEALTH.md) · [Repair](LIBRARY_REPAIR.md) · [Duplikat-Bereinigung](MusicBot_DUPLICATE_RESOLUTION_ARCHITECTURE.md) (Audit 2026-09-01, historischer Stand mit Nachträgen) · [Metadata Reprocessing](METADATA_REPROCESSING.md) (REMOVED) |
| 6. Genre-System | **H** [Genre-System](GENRE_SYSTEM.md) · [Discogs](DISCOGS_INTEGRATION.md) |
| 7. Music Intelligence | **H** [Music Intelligence](MUSIC_INTELLIGENCE.md) · [BPM Analyzer](BPM_ANALYZER.md) · [BPM-Konsistenztest](BPM_CONSISTENCY_CHECK.md) |
| 8. Infrastruktur und Deployment | **H** [Infrastruktur](INFRASTRUCTURE.md) |
| 9. API und Konfiguration | [API-Referenz](API_REFERENCE.md) · [API-Antworten](API_RESPONSES.md) · [Konfiguration](CONFIGURATION.md) |
| 10. Testing | [Testen](TESTING.md) |
| 11. Findings | [FINDINGS_INDEX](FINDINGS_INDEX.md) (LIVING) · [Detailbegründungen](audits/FINDINGS_DETAILS_2026-12-23.md) |

**Umzüge 2026-12-23** (ältere Baselines und Audits nennen noch die alten Pfade):
`docs/CONTROL_CENTER_AUTO_LEARN.md` → [control-center/AUTO_LEARN.md](control-center/AUTO_LEARN.md),
`docs/CONTROL_CENTER_MAPPING_MANAGEMENT.md` → [control-center/MAPPINGS.md](control-center/MAPPINGS.md).

---

## Aktueller eingefrorener Referenzzustand

| Datei | Status | Kurzthema |
|---|---|---|
| [MusicBot_ENGINEERING_BASELINE_v15.md](MusicBot_ENGINEERING_BASELINE_v15.md) | **BASELINE — DRAFT 2026-12-23** | Zwischenstand nach dem v14-Freeze: bisher nur Dokumentationsänderungen. Nicht eingefroren. |
| [MusicBot_ENGINEERING_BASELINE_v14.md](MusicBot_ENGINEERING_BASELINE_v14.md) | **BASELINE — FROZEN 2026-12-23, Freeze-Gate APPROVED** | Eingefrorener technischer Referenzpunkt nach v14-Freeze (127 Commits seit v13): Statistik-Poller, Lyrics-/Cover-Repair, Artist-Identität, Mapping-Werkzeuge (Auto Learn, Verwaltung), Discogs-Integration, Music Intelligence (Smart Playlists, Discovery, Artist-Profil, Rückblick), BPM Analyzer, Entfernung der Genre-Override-Schicht. Vollsuite: 8930 passed / 1 skipped / 11 subtests passed / 0 failed. |
| [archive/MusicBot_ENGINEERING_BASELINE_v13.md](archive/MusicBot_ENGINEERING_BASELINE_v13.md) | **BASELINE — FROZEN 2026-09-30, Freeze-Gate APPROVED** | Eingefrorener technischer Referenzpunkt nach v13-Freeze. Umfasst: Mapping-Administration im Control Center (M1–M7, UI 5.0–5.4, Backup/Restore, Runtime-Status, YAML-Editor, Genre-Hierarchie-Editor), Artist Resolution Phase A/B (AR-1/AR-2/AR-3 CLOSED, AR-5/AR-6 DEFER, AR-4 offene Architekturentscheidung), HIER-1. Vollsuite: 7217 passed / 1 skipped / 11 subtests passed / 0 failed. Der laufende Finding-Stand steht ausschließlich in `FINDINGS_INDEX.md`. |
| [archive/MusicBot_ENGINEERING_BASELINE_v12.md](archive/MusicBot_ENGINEERING_BASELINE_v12.md) | BASELINE — FROZEN 2026-09-29 (archiviert) | Vorgänger von v13. Vollsuite (Freeze-Stand): 6576 passed / 1 skipped / 11 subtests passed / 0 failed. |

---

## Aktuelle Audits (`docs/audits/`)

Audits dokumentieren den Zustand zu ihrem Erstellungszeitpunkt. Für den laufenden Finding-Stand ist **immer** `FINDINGS_INDEX.md` maßgeblich — nicht der älteste oder auffälligste Status-Begriff in einem Audit.

### Control Center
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

---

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
- [audits/DUP05_IN_FLIGHT_RACE_FIX_2026-09-02.md](audits/DUP05_IN_FLIGHT_RACE_FIX_2026-09-02.md)
- [audits/ERROR_ADMINISTRATION_ARCHITECTURE_ANALYSIS_2026-09-27.md](audits/ERROR_ADMINISTRATION_ARCHITECTURE_ANALYSIS_2026-09-27.md)
- [audits/NAVIDROME_MENU_HANDLER_REFACTORING_MIGRATION_PLAN_2026-09-13.md](audits/NAVIDROME_MENU_HANDLER_REFACTORING_MIGRATION_PLAN_2026-09-13.md)
- [audits/PARSE_MODE_AUDIT_2026-09-13.md](audits/PARSE_MODE_AUDIT_2026-09-13.md)
- [audits/SECURITY_SECRETS_IN_LOGS_SWEEP_2026-09-02.md](audits/SECURITY_SECRETS_IN_LOGS_SWEEP_2026-09-02.md)
- [audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md](audits/WEB_PARITY_TELEGRAM_CLIENT_AUDIT_2026-09-27.md)

### Entwürfe und Diagramme

Der Telegram-Repair-Entwurf (SUPERSEDED) und die vier PlantUML-Diagramme zeigen den **Planungsstand** vom September 2026, nicht den heutigen Code.

- [designs/library-repair-telegram-integration-overview.md](designs/library-repair-telegram-integration-overview.md)
- [designs/control-center-ui/README.md](designs/control-center-ui/README.md)
- [diagrams/c4-container-library-repair-telegram.puml](diagrams/c4-container-library-repair-telegram.puml)
- [diagrams/c4-context-library-repair-telegram.puml](diagrams/c4-context-library-repair-telegram.puml)
- [diagrams/seq-level2-level3-telegram-per-artist.puml](diagrams/seq-level2-level3-telegram-per-artist.puml)
- [diagrams/seq-library-maintenance-action.puml](diagrams/seq-library-maintenance-action.puml)

---

## Historische Baselines (ausschließlich in `docs/archive/`)

Alle vor-v14-Baselines sind eingefroren und abgelöst. Sie liegen unter `docs/archive/` und sind **nicht** als aktueller Zustandsbericht zu lesen — maßgeblich sind `MusicBot_ENGINEERING_BASELINE_v14.md` und für Findings `FINDINGS_INDEX.md`.

- `docs/archive/MusicBot_ENGINEERING_BASELINE_v12.md` — Freeze 2026-09-29, 6576 passed.
- `docs/archive/MusicBot_ENGINEERING_BASELINE_v11.md` — Freeze 2026-09-28, 6160 passed.
- `docs/archive/MusicBot_ENGINEERING_BASELINE_v10.md` — Freeze 2026-09-14, 4250 passed.
- `docs/archive/MusicBot_ENGINEERING_BASELINE_v9.md` — Freeze 2026-09-07, 2580 passed.
- `docs/archive/MusicBot_ENGINEERING_BASELINE_v8.md` — Freeze 2026-09-02, 1698 passed.
- `docs/archive/MusicBot_ENGINEERING_BASELINE_v7.md` — Freeze 2026-09-01, 1673 passed.
- `docs/archive/MusicBot_ENGINEERING_BASELINE_v6.md` — Freeze 2026-09-01, 1634 passed.
- `docs/archive/MusicBot_ENGINEERING_BASELINE_v5.md` — Freeze 2026-08-26, 1123 passed.
- `docs/archive/MusicBot_ENGINEERING_BASELINE_v4.md` — Freeze 2026-08-26.
- `docs/archive/MusicBot_ENGINEERING_BASELINE_v3.md` — Freeze 2026-08-25.
- `docs/archive/MusicBot_ENGINEERING_BASELINE_v2.md` — Freeze 2026-08-25.
- `docs/archive/MusicBot_ENGINEERING_BASELINE.md` — v1.

Begleitende historische Analyseartefakte:
- `docs/archive/MusicBot_POST_BASELINE_v4_HEALTH_RISK_AUDIT.md` — read-only Audit nach v4 (Herleitung v5).
- `docs/archive/MusicBot_FINAL_ARCHITECTURE_CLOSURE.md` — Freeze-Gate-Audit (initial BLOCKED, nach AE-12-Schließung APPROVED).
- `docs/archive/MusicBot_AE12_DESIGN_SAFETY_AUDIT.md`, `docs/archive/AE-12_Closure_Audit.md` — Design-/Safety-Audit und Closure-Matrix für AE-12.
- `docs/archive/MusicBot_PHASE5_PERFORMANCE_BASELINE.md` — Performance-Charakterisierung nach v3/Phase-4.
- `docs/archive/MusicBot_POST_BASELINE_TRIAGE.md` — Triage vor v3.

---

## Historische Architekturphasen

- **`docs/archive/arch/`** — ARCH-001 bis ARCH-031 (Migrationsprotokolle, Charakterisierungen, Analysepapiere). Einzelauflistung entfällt; die Dateien liegen vollständig erhalten im Verzeichnis. Für die **aktuell gültige** Zielarchitektur der Library-Repair-/Maintenance-Telegram-Integration (ARCH-031/032/033) siehe stattdessen:
  - [docs/LIBRARY_REPAIR.md](LIBRARY_REPAIR.md) §11/§12 — Maintenance-Consolidation + Level-2/3-Repair.
  - `docs/adr/` — Architektur-Entscheidungen Library Repair:
    [0001-library-maintenance-actions-not-finding-driven.md](adr/0001-library-maintenance-actions-not-finding-driven.md),
    [0002-consolidate-repair-script-boilerplate.md](adr/0002-consolidate-repair-script-boilerplate.md),
    [0003-telegram-level2-level3-per-artist-confirmation.md](adr/0003-telegram-level2-level3-per-artist-confirmation.md),
    [0004-shared-run-tracking-module.md](adr/0004-shared-run-tracking-module.md).
  - [docs/audits/ARCH-031_032_LIBRARY_MAINTENANCE_CONSOLIDATION_CLOSURE_2026-09-14.md](audits/ARCH-031_032_LIBRARY_MAINTENANCE_CONSOLIDATION_CLOSURE_2026-09-14.md) — Abschlussbericht.
  - [docs/FINDINGS_INDEX.md](FINDINGS_INDEX.md) — lebender Stand (z. B. ARCH-034/035 noch offen).

  Einzelne ARCH-Phasen (021/023/024/025/026–030) werden in den aktuellen technischen Referenzen nur noch indirekt erwähnt; ihre **aktuellen** Ergebnisse sind in den Modulen `handlers/menu/*` und `handlers/enhanced_error_handler.py` (Code) sowie in `MusicBot_TELEGRAM_MENU_SYSTEM.md` (Verhalten) dokumentiert.

- **`docs/archive/post-arch/`** — POST-ARCH-009 bis POST-ARCH-018 (Revalidierungs-Audits).

---

## Historische Phasen (in `docs/archive/`)

- [archive/MusicBot_TELEGRAM_MENU_SYSTEM_PHASE_HISTORY.md](archive/MusicBot_TELEGRAM_MENU_SYSTEM_PHASE_HISTORY.md) — Phasenprotokolle des Menü-Systems (Download-Center, Family Hub, Statistik-UX, Reprocessing).

- `docs/archive/MusicBot_DOWNLOAD_PIPELINE_STABILITY_PHASE.md` — Umbrella-Phase (Download-Pipeline- und Duplicate-Detection-Stabilität). Der einzige dort noch als akzeptiertes Risiko offene Punkt (Hard-Cancel während FFmpeg-Postprocessing, P3) steht in [FINDINGS_INDEX.md](FINDINGS_INDEX.md).
- `docs/archive/MusicBot_PHASE3_MUSIC_QUALITY_LIBRARY_INTELLIGENCE.md` — Phase 3 (Library Statistics, Navidrome-Scan-Automation, MusicBot Doctor, Import-History-Checkliste, Bad-Download-Detector Stufe A; Abgleich gegen externen „Musicbot.md"-Ideenkatalog).
- `docs/archive/MusicBot_DOWNLOAD_PIPELINE_STABILITY_PHASE0_AUDIT.md` … `...PHASE2N_RES01_AUDIT.md` — Audits der Download-Pipeline-Stabilitätsphase, in Code-Kommentaren referenziert.
- `docs/archive/MusicBot_METADATA_QUALITY_PHASE0_AUDIT.md` … `...PHASE4_META11_AUDIT.md` — Metadata-Quality-Phase (META-01–META-04, META-11).
- `docs/archive/MusicBot_MB01_ARTIST_MISMATCH_AUDIT.md`, `docs/archive/MusicBot_TAG01_MULTI_ARTIST_TAG_AUDIT.md`, `docs/archive/MusicBot_TESTENV01_ISOLATION_AUDIT.md` — Einzelfund-Audits.
- `docs/archive/MusicBot_SERVICES_Zielarchitektur_Audit.md`, `docs/archive/POST-SERVICES_PROJECT-WIDE_ARCHITECTURE_AUDIT.md`, `docs/archive/musicbot_REVERSE_ENGINEERED_DOCUMENTATION.md`, `docs/archive/MusicBot_PHASE4_FAILURE_PATH_AUDIT.md`, `docs/archive/MusicBot_FINDING_4_FORENSIC_AUDIT.md` — Sonstiges.
- `docs/archive/METADATA_REPROCESSING_TEST_CHAPO102.md`, `docs/archive/METADATA_REPROCESSING_TEST_NINA_CHUBA.md` — Validierungsprotokolle Metadata-Reprocessing-Tool.
- `docs/prompts/Claude-Code-Production-Prompt v2.md` — historischer, phasenspezifischer Produktionsprompt für den Library Health Scanner (Phase 1). Kein aktueller/genereller Arbeitsauftrag.

---

## Zur Traceability in Code-/Test-Kommentaren referenzierte Dateien

Die Pfade der Download-Pipeline-Stability-, Metadata-Quality- und Einzelfund-Audits werden aus Code-Kommentaren und Testdatei-Docstrings zitiert (z. B. `# DL-01 (docs/archive/MusicBot_..._AUDIT.md): ...`). Beim Verschieben nach `docs/archive/` wurden alle betroffenen Referenzen in Code-Kommentaren, Test-Docstrings und Cross-References zwischen den Dokumenten selbst mit umgezogen.
