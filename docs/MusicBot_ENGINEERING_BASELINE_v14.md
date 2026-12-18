# MusicBot Engineering Baseline v14

> **Status: 🟡 DRAFT (angelegt 2026-12-18) — nicht eingefroren.**
>
> Zwischenstand nach dem v13-Freeze (2026-09-30, `main` = `8d5e75d`).
> Erfasst die 50 Commits bis `af52feb` (2026-12-18). Die eingefrorene
> `docs/MusicBot_ENGINEERING_BASELINE_v13.md` bleibt unverändert.
> Der laufende Stand aller offenen/zurückgestellten Punkte bleibt
> `docs/FINDINGS_INDEX.md`.

---

## 1. Metadaten

| Feld | Wert |
|---|---|
| Baseline | v14 (DRAFT, 2026-12-18) |
| Vorgänger | `docs/MusicBot_ENGINEERING_BASELINE_v13.md` (FROZEN 2026-09-30, 7217 passed / 1 skipped / 11 subtests passed / 0 failed) |
| Stand `main` | `af52feb` (2026-12-18); 50 Commits seit `8d5e75d` |
| Letzte Full-Suite-Zahl | **ausstehend.** Seit dem v13-Lauf wurde keine Vollsuite gemeldet; die Zahl 7217 gilt nicht für diesen Stand. Der Lauf bleibt dem Nutzer vorbehalten (CLAUDE.md §8.A). Nach Meldung hier eintragen |
| Geänderte Testdateien seit v13 | 20 Dateien unter `tests/` (u. a. `test_play_history_poller.py`, `test_musicbrainz_client.py`, neu `test_statistics_runtime_diagnosis.py`); gezielte Läufe pro Änderung, keine Full-Suite durch Claude |
| ARCH-Phasen | keine eigene ARCH-Nummer; Feature- und Fix-Arbeit im Rahmen des Control Centers und der Metadata-Pipeline |

---

## 2. Recent Major Changes (seit v13-Freeze, 2026-09-30)

| Bereich | Referenz | Inhalt |
|---|---|---|
| **Statistik-Poller** | #407, #408, `8bd36fc` (2026-12-06) | Poller-Absturz und Dateikonflikt-Early-Exit (im Index CLOSED). `8bd36fc`: persistente `baselines` je Song (ohne TTL), Init-Record bei Erst-Sichtung (Cap `MAX_INIT_RECORDS=3`), negative Deltas ohne History-Eintrag, `.bak` des State-Files, automatische Migration alter State-Dateien |
| **Control Center: Library** | #410, #411 | Veralteten Library-Report erkennen, Refresh-Endpunkt und Button „Report aktualisieren“ |
| **Control Center: Cover** | `390af83`, `3ad352d`, `4e1f762` | Manuelles Einbetten, direkter Zugang im Artist-Profil, automatische Cover-Suche über die Bot-Engine |
| **Library Repair: Lyrics** | `2ce1dd7`, `2c7304e`, `804de3c`, `45a30bd`, `6b1d4a5` | Neues Level LYRICS (Genius) in `services/library_repair`, Artist-Lyrics-Suche mit sicherer Reparatur im Control Center, Navigation aus Lyrics-Findings, gecachter Health-Report gegen Timeout. Doku: `docs/LIBRARY_REPAIR.md`, `docs/LIBRARY_HEALTH.md` |
| **Metadata: Artist-Identität** | `72b288b`, `0ef8b3f`, `61a7f29`, `eceba67` | `case_preserve` ist autoritative Stufe vor `known_artists` im `ArtistIdentityResolver`; [6a]/[6b]-Logging; reines Casing wird nicht mehr in `known_artists` persistiert; Auto-Learn-Tests gegen echte Mapping-Änderungen isoliert |
| **Metadata: Pipeline** | `c7b3f66`, `d97c50d`, `9e646f7` | Vollständige Schritt-Logs 1–20; MusicBrainz-IDs aus `fetch_metadata()` im Album-Processor durchgereicht; „Titel - Artist“-Swap bei bekanntem Artist rechts |
| **Parser** | `7ea1311` | `utils/youtube_parser.py`: Pipe-Feature-Erkennung, FEAT.-Klammer-Reihenfolge korrigiert |
| **Genre-Quellen** | `348dbbb`, `9ecb82d`/`df3f4e8`, `88ae4d2`, `4abd4d5` | Vier-Quellen-Priorität als Characterization-Test; MusicBrainz-Genre-Fetch über `_mb_request`; Last.fm „Pro Required“ (`WSError`) sichtbar; Test-Korrektur `hamburger schule` → `Hamburger Schule` (Erwartung war falsch, Code unverändert) |
| **Mapping-Werkzeuge** | `d23ed1f`, `f0a2d89`, `983a82e`, `f092796` | Skripte für YAML-/JSON-Syntax-Check und Genre-YAML-Konsistenz-Check (mit interaktiver Genre-Resolution) |
| **Control Center: Mapping** | `23a1ffd`, `d092f7d`, `9d98bcb` | Mapping-Prüfungen und Learn-Genre integriert (OBSERVED/LEARNED vollständig bearbeitbar), Artist-Genres-Verwaltung. Doku: `docs/CONTROL_CENTER_MAPPING_MANAGEMENT.md` |
| **Control Center: Frontend** | `d245a3f` | globales Frontend-Debug-Logging (`ccDebug`) |
| **Control Center: Auto Learn** | #413 (2026-12-18) | Neue Maintenance-Gruppe Auto Learn mit Learn Genre (verschoben aus Mapping Checks, API unverändert), Featured Artists und Artist Aliases (`services/auto_learn_admin.py`, `routers/auto_learn.py`; Etag, Lock, Backup nach `data/mapping_backups`). Pipeline: `cross_process_lock` für Alias-/Featured-Writer, `manual_confidence_floor` für Featured. Doku: `docs/CONTROL_CENTER_AUTO_LEARN.md` |
| **Control Center: Mapping Checks › Verwaltung** | 2026-12-18 (Branch ausstehend) | Neue Unterseiten `artist_overrides`, `known_artists`, `case_preserve` unter Mapping Checks (`services/artist_mapping_admin.py`, `routers/artist_mapping.py`, `mapping_check_admin.html`, `artist_mapping_common.js`; Etag, Lock, Backup nach `data/mapping_backups`, Roundtrip byte-identisch). Bot-Writer von `known_artists`/`case_preserve` jetzt unter `cross_process_lock`. Doku: `docs/CONTROL_CENTER_MAPPING_MANAGEMENT.md` Abschnitt 12 |
| **Repository: `mapping/` nicht mehr versioniert** | `9e646f7` (2026-12-06), `.gitignore` | Die 15 Dateien unter `mapping/` sind aus dem Git-Tracking entfernt. **Entscheidung des Nutzers 2026-12-18: bleibt in `.gitignore`.** Konsequenzen siehe Abschnitt 3 |

---

## 3. Technical Debt (Schnappschuss, Stand 2026-12-18)

Maßgeblich bleibt `docs/FINDINGS_INDEX.md`. Neu seit v13:

| Punkt | Prio | Anmerkung |
|---|---|---|
| `mapping/` nicht unter Versionskontrolle (bewusst) | P3 (akzeptiert) | Fachlogik (CLAUDE.md §10) ohne Git-Historie; einziges Sicherungsnetz sind `<DATA_DIR>/mapping_backups/` (Control-Center-Writes, letzte 20) und `mapping/backups/`. 98 Testdateien referenzieren `mapping/`; in einem frischen Checkout fehlen die Dateien, solche Tests sind dort nicht reproduzierbar |
| Statistik-Poller: Tracker-Wachstum, `getSong` blockiert Event-Loop | P3 DEFER | unverändert offen; `8bd36fc` hat nur den Verlust von Plays behoben, nicht neu auf diese Punkte geprüft |
| Findings-Index bis 2026-12-18 nicht fortgeschrieben | erledigt mit diesem Nachtrag | Neue Zeilen für Mapping-Untracking und `8bd36fc`; die übrigen Features dieses Zeitraums sind nur hier und in den Fachdokus beschrieben |

Unverändert aus v13: AR-4, AR-5, AR-6, `Afro-Hip` (HIER-1), Review-Punkte zu #400, Mapping-Admin-Lücken (kein DELETE, keine Server-Paginierung, `genre_rules` Runtime-tot).

---

## 4. Security-Hinweise

Kein neuer dokumentierter Datensicherheits-Vorfall in diesem Zeitraum bekannt. Ein erneuter Log-Secret-Check für die neuen Pfade (Genius-Lyrics, Cover-Suche, Last.fm-Fehlermeldung) ist **nicht** Teil dieses Nachtrags und steht aus.

---

## 5. Offen vor einem Freeze

- [ ] Vollsuite `python3 -m pytest tests/ -q` durch den Nutzer; Zahlen in Abschnitt 1 eintragen
- [ ] Log-Secret-Check für Genius-/Cover-/Last.fm-Pfade
- [ ] Freeze-Gate-Audit (Abschnitt 6 nach v13-Vorbild) und Statuswechsel auf FROZEN
- [ ] Referenzen in `README.md`, `docs/INDEX.md`, `CLAUDE.md` §30 auf v14 umstellen, v13 nach `docs/archive/`
