# MusicBot Engineering Baseline v14

> **Status: 🟢 FROZEN (2026-12-23) — Freeze-Gate APPROVED.**
>
> Eingefrorener technischer Referenzpunkt nach dem v13-Freeze
> (2026-09-30, `main` = `8d5e75d`). Erfasst die 127 Commits bis `7555674`
> (2026-12-23). Die Vorgängerin `docs/archive/MusicBot_ENGINEERING_BASELINE_v13.md`
> bleibt unverändert. Der laufende Stand aller offenen/zurückgestellten
> Punkte bleibt `docs/FINDINGS_INDEX.md`; Nachträge gehören in
> `docs/MusicBot_ENGINEERING_BASELINE_v15.md` (DRAFT).

---

## 1. Metadaten

| Feld | Wert |
|---|---|
| Baseline | v14 (FROZEN, 2026-12-23) |
| Vorgänger | `docs/archive/MusicBot_ENGINEERING_BASELINE_v13.md` (FROZEN 2026-09-30, 7217 passed / 1 skipped / 11 subtests passed / 0 failed) |
| Stand `main` | `7555674` (2026-12-23); 127 Commits seit `8d5e75d` |
| Letzte Full-Suite-Zahl | **8930 passed, 0 failed, 1 skipped, 11 subtests passed** (2026-12-23, 20:21 min, nach Entfernung der Genre-Override-Schicht; Lauf mit ausdrücklicher Freigabe des Nutzers). Zuvor am selben Tag 8943 passed (nach #431–#433): 26 reine Override-Tests entfallen, 12 neue Tests kommen hinzu. Vorgänger v13: 7217 passed |
| Geänderte Testdateien seit v13 | 20 Dateien bis 2026-12-18; seit 2026-12-19 zusätzlich neu `test_discogs_resolver_logging.py`, `test_discogs_master_search.py`, `test_discogs_genre_secondary.py`, `test_discogs_ids_admin_service.py`, `test_lastfm_pro_block.py`, `test_musicbrainz_retry_policy.py`; erweitert `test_discogs_artist_id_resolver.py`, `test_control_center_auto_learn_api.py`, `test_control_center_auto_learn_ui.py`. Alt: 20 Dateien unter `tests/` (u. a. `test_play_history_poller.py`, `test_musicbrainz_client.py`, neu `test_statistics_runtime_diagnosis.py`); gezielte Läufe pro Änderung, keine Full-Suite durch Claude |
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
| **Control Center: Mapping Checks › Verwaltung** | #414 (2026-12-18) | Neue Unterseiten `artist_overrides`, `known_artists`, `case_preserve` unter Mapping Checks (`services/artist_mapping_admin.py`, `routers/artist_mapping.py`, `mapping_check_admin.html`, `artist_mapping_common.js`; Etag, Lock, Backup nach `data/mapping_backups`, Roundtrip byte-identisch). Bot-Writer von `known_artists`/`case_preserve` jetzt unter `cross_process_lock`. Doku: `docs/CONTROL_CENTER_MAPPING_MANAGEMENT.md` Abschnitt 12 |
| **Metadata: Discogs-Integration** | `5363619` + PR 2026-12-19 | Artist-ID-Auflösung über Track-Credits (`DiscogsArtistIdResolver`, `discogs_artist_ids.json`); sichtbare `[DISCOGS]`-Logzeilen über `get_module_logger`; **Master-Suche** als Rückfall bei unvollständiger Release-Suche (`MAX_MASTERS = 15`, Live-Fund Unheilig: 12 Master), Release-Level-Credit nur für `main`, 24-h-Cooldown für `unresolved`; **Genre-Evidenz** (Genres/Styles je Release, Compilations ausgeschlossen). Doku: `docs/DISCOGS_INTEGRATION.md` |
| **Metadata: Secondary-Genres aus Discogs** | PR 2026-12-19 | Genre/Style mit mindestens 2 Releases wird automatisch als Secondary ergänzt: bevorzugt in `artist_genre.yaml` (gemeinsamer Schreibweg mit Etag/Backup), sonst `auto_learned_genre.json` (`discogs_secondary`-Historie, `AutoLearnManager.add_discogs_secondary_sync`). Ignorier-Liste und Discogs-Sammelbegriffe gelten, nur anhängen, nie anlegen. **Dokumentierte Ausnahme** von der Invariante „Auto-Learn ändert keine manuellen Vorgaben“. Logzeilen `[DISCOGS-GENRE]` |
| **Control Center: Auto Learn › Discogs Artist** | PR 2026-12-19 | Neue Unterseite `/auto-learn/discogs-artists`: Auflistung mit Filtern, Eintrag verwerfen, Evidenz-Genres von Hand als Secondary in `artist_genre.yaml` übernehmen (`services/discogs_ids_admin.py`, `routers/auto_learn.py`, `auto_learn_discogs.js`). Doku: `docs/CONTROL_CENTER_AUTO_LEARN.md` 4a |
| **MusicBrainz: Retry-Begrenzung** | PR 2026-12-19 | Live: MusicBrainz drosselt zeitweise mit HTTP 503; `musicbrainzngs` wiederholte bis zu 8-mal (56 s Blockade je Aufruf). Jetzt `MUSICBRAINZ_MAX_RETRIES = 4`, `MUSICBRAINZ_RETRY_DELAY = 2.0` (höchstens 12 s) über `configure_musicbrainz_retries()` (umhüllt die interne `_safe_read`) |
| **Last.fm: Pro-Sperre** | PR 2026-12-19 | Live geprüft: `getTopTags`/`getInfo` liefern 403 „Pro Required“. Der `LastFMClient` merkt den Fehler 24 h prozessweit und fragt nicht mehr an (eine Warnung statt eine je Download). Browser-Scraping bewusst nicht gebaut (Bot-Prüfung „Client Challenge“, Nutzungsbedingungen). Doku: `docs/GENRE_SYSTEM.md` |
| **Repository: `mapping/` nicht mehr versioniert** | `9e646f7` (2026-12-06), `.gitignore` | Die 15 Dateien unter `mapping/` sind aus dem Git-Tracking entfernt. **Entscheidung des Nutzers 2026-12-18: bleibt in `.gitignore`.** Konsequenzen siehe Abschnitt 3 |
| **Music Intelligence** | PR 2026-12-23 | Gemeinsamer Lese-Katalog, Smart Playlists, Discovery, Artist-Profil, Library-Kennzahlen, Rückblick (`services/music_intelligence/`, `StatisticsCalculator.generate_recap`, `routers/music_intelligence.py`). UI nach `CONTROL_CENTER_UI_STANDARD.md` (`ccKpi`, `ccTags`, Chips, Deep-Links). Gespeichert und im Live-Betrieb geprüft (Smart Playlist mit 38 Songs, 2026-12-23). Doku: `docs/MUSIC_INTELLIGENCE.md`, Audit `docs/audits/MUSIC_INTELLIGENCE_AUDIT_2026-12-21.md`. |
| **Genre-Override-Schicht abgeschafft** | PR 2026-12-23 | `genre_overrides.yaml` entfällt vollständig: `GenreMapper` lädt/wertet sie nicht mehr aus, Admin-Funktion `genre-overrides` (Service, API, Schemas, Mappings-UI, Konsistenz-Skript) entfernt, Feld `overrides` der Mapping-Zusammenfassung entfällt. Bestand: `genre_aliases.yaml`, `genre_hierarchy.yaml`, `genre_filters.yaml`; `artist_overrides.json` bleibt aktiv. Doku: `docs/GENRE_SYSTEM.md` §3 |

---

### Vollsuite-Lauf 2026-12-23 (nach #431)

8914 passed, 35 failed, 1 skipped, 11 subtests (20:33 min). Alle 35 Fehler liegen in Mapping-/Genre-Tests (`test_mapping_yaml_integrity`, `test_mapping_yaml_service`, `test_mapping_additions_2026_09_08`, `test_genre_*_characterization`, `test_genre_processor`, `test_artist_overrides_orphan_cleanup`, `test_control_center_mapping_hierarchy_api`). Ursache laut Befund: Die Tests lesen die nicht versionierten Live-Dateien unter `mapping/` (`genre_overrides.yaml` fehlt, `genre_aliases.yaml` am selben Tag geändert, Duplikat-Schlüssel-Prüfung schlägt an). Kein Zusammenhang mit Music Intelligence; Tests danach an die neue `genre_aliases.yaml` angepasst; `dancepop`-Duplikate in der Live-Datei bereinigt, Whitelist für `artist_overrides.json` auf 60 Keys erweitert; alle 35 Fälle behoben. **Wiederholung der Vollsuite: 8943 passed, 0 failed.** Siehe `docs/FINDINGS_INDEX.md`.

---

## 3. Technical Debt (Schnappschuss, Stand 2026-12-18)

Maßgeblich bleibt `docs/FINDINGS_INDEX.md`. Neu seit v13:

| Punkt | Prio | Anmerkung |
|---|---|---|
| `mapping/` nicht unter Versionskontrolle (bewusst) | P3 (akzeptiert) | Fachlogik (CLAUDE.md §10) ohne Git-Historie; einziges Sicherungsnetz sind `<DATA_DIR>/mapping_backups/` (Control-Center-Writes, letzte 20) und `mapping/backups/`. 98 Testdateien referenzieren `mapping/`; in einem frischen Checkout fehlen die Dateien, solche Tests sind dort nicht reproduzierbar |
| Statistik-Poller: Tracker-Wachstum, `getSong` blockiert Event-Loop | P3 DEFER | unverändert offen; `8bd36fc` hat nur den Verlust von Plays behoben, nicht neu auf diese Punkte geprüft |
| Neue Punkte aus der Discogs-Arbeit (2026-12-19) | siehe Findings-Index | 95 vorbestehende Fehlschläge der thematischen Testauswahl (klassifiziert), MusicBrainz-Drosselung, Last.fm-Pro, synchroner Discogs-Aufruf |
| Findings-Index bis 2026-12-18 nicht fortgeschrieben | erledigt mit diesem Nachtrag | Neue Zeilen für Mapping-Untracking und `8bd36fc`; die übrigen Features dieses Zeitraums sind nur hier und in den Fachdokus beschrieben |

Unverändert aus v13: AR-4, AR-5, AR-6, `Afro-Hip` (HIER-1), Review-Punkte zu #400, Mapping-Admin-Lücken (kein DELETE, keine Server-Paginierung, `genre_rules` Runtime-tot).

---

## 4. Security-Hinweise

**Gefunden und behoben (2026-12-19, P0):** `requests` setzt die vollständige URL samt `key`/`secret` in die Meldung eines `HTTPError`; der Discogs-Resolver hätte beides in Log und Rückgabewert geschrieben. Reproduziert per Test, behoben durch Maskierung (`_redact`), Regression `tests/test_discogs_resolver_logging.py`. Sonst kein neuer dokumentierter Datensicherheits-Vorfall in diesem Zeitraum bekannt. **Log-Secret-Check Genius/Cover/Last.fm (2026-12-23, durch Codeprüfung, kein neuer Fund):**

| Pfad | Befund | Absicherung |
|---|---|---|
| Cover (Fanart.tv) | Key geht als `params={"api_key": …}` in die URL; requests/urllib3 betten sie in Fehlertexte ein | `_scrub_credentials` in `services/metadata/cover_processor.py`, Test `tests/test_cover_processor_credential_scrubbing.py` |
| Last.fm | pylast sendet `api_key` per POST-Body (nicht in der URL, `_download_response`); `NetworkError` enthält nur die httpx-Ausnahme; `__repr__` von `LastFMNetwork` legte Secrets offen | `__repr__` redigiert beim Import, Test `tests/test_lastfm_client_network_repr_scrubbing.py` |
| Genius | Token nur im `authorization`-Header (lyricsgenius `_make_request`, `Bearer`), nie in URL oder Parametern; HTML-Scraping nutzt keinen Token; Logzeilen nennen nur den Namen `GENIUS_ACCESS_TOKEN`, nie den Wert | Codeprüfung; ein Test existiert nicht, da die Bibliothek den Token nicht in Fehlertexte schreibt |
| Repo-weit | Suche nach `logger.*(token|api_key|secret|password)` in `services/ utils/ handlers/ klassen/ control_center/` ohne Maskierung/Hinweiswort: keine Treffer | – |

Die drei Absicherungstests laufen grün (23 passed zusammen mit den Genius-Tests).

---

## 5. Freeze-Voraussetzungen (erfüllt)

- [x] Vollsuite `python3 -m pytest tests/ -q`: 8930 passed / 0 failed (2026-12-23), Zahlen in Abschnitt 1 eingetragen
- [x] Genre-Override-Schicht entfernt (2026-12-23, siehe `docs/FINDINGS_INDEX.md`)
- [x] BPM-Arbeit des Nutzers abgeschlossen (Arbeitsverzeichnis sauber, PR #429/#430 und #436 gemergt)
- [x] Log-Secret-Check für Genius-/Cover-/Last.fm-Pfade (2026-12-23, kein Fund, siehe Abschnitt 4; Discogs-Pfad ebenfalls erledigt)
- [x] Konsistenz-Skript `scripts/check_genre_consistency.py`: Offen 0 (zwei Alias-Hierarchie-Meldungen vom Nutzer bestätigt)
- [x] Freeze-Gate-Audit (Abschnitt 6) → 🟢 APPROVED
- [x] Referenzen in `README.md`, `docs/INDEX.md`, `CLAUDE.md` §30, `docs/FINDINGS_INDEX.md` auf v14 umgestellt, v13 nach `docs/archive/`

---

## 6. Architecture Freeze

```
🟢 ARCHITECTURE FREEZE — APPROVED (2026-12-23)
```

**Freeze-Gate-Audit (2026-12-23, Stand `main` = `7555674`):**

| Kriterium | Ergebnis |
|---|---|
| Offene P0/P1-Findings | **0** (maschinell gegen `docs/FINDINGS_INDEX.md` geprüft: 265 Tabellenzeilen, keine mit Status OPEN/IN_PROGRESS und Priorität P0/P1) |
| Vollständige Testsuite | **8930 passed, 1 skipped, 11 subtests passed, 0 failed** (20:21 min), von Claude mit ausdrücklicher Nutzerfreigabe auf dem Baum von `7555674` ausgeführt. Danach nur noch: `mapping/genre_aliases.yaml` (git-ignoriert, Nutzerentscheidung) `party schlager` → `Party-Schlager` und die zwei dadurch betroffenen Characterization-Tests (Paarzahl 170 → 171, Regel-Abdeckung 16 → 15); Nachlauf Mapping-/Genre-Tests 349 passed. Diese Nachläufe sind kein Volllauf |
| Bekannte Regressionen | keine — die 35 roten Mapping-/Genre-Tests des Laufs vom 2026-12-23 (Vorlauf 8914 passed) lagen an geänderten Live-Dateien unter `mapping/`, nicht an Code; die Tests sind angepasst |
| Schichtgrenzen-Verletzungen | keine — `tests/test_services_layer_boundary.py` im grünen Volllauf enthalten |
| Produktions-Datensicherheit | **PASS** — ein Fund seit v13 (Discogs: `requests`-HTTPError trug Key/Secret in Log und Rückgabewert, 2026-12-19), noch am selben Tag mit Maskierung und Regressionstest behoben; Log-Secret-Check Genius/Cover/Last.fm ohne Fund; keine Mapping-Datei durch Claude ohne Nutzerfreigabe geändert |

**Bewusst offen (kein Freeze-Blocker):** `Afro-Hip` (kanonischer Wert ohne Self-Alias,
normalisiert zu `Afro-hip`, durch Characterization-Tests festgehalten, P3);
AR-4 (`known_artists.yaml` Hybrid), AR-5 (`GenreMapper.reload()`), AR-6 (Candidate/Accept/Reject)
sind DEFER; P3: `div#md-editor` in `library_artist_detail.html` nicht geschlossen;
Last.fm-Scraping bewusst nicht gebaut; `createPlaylist` gegen das echte Navidrome nur
mit Fake getestet, Live-Speichern vom Nutzer am 2026-12-23 bestätigt (38 Songs).

---

## Freeze-Checkliste (v14-Freeze, 2026-12-23)

- [x] Freeze-Gate-Audit → 🟢 APPROVED (alle Kriterien PASS)
- [x] Abschnitte 1–6 als Schnappschuss befüllt
- [x] „Baseline Frozen (2026-12-23)"-Footer gesetzt, DRAFT-Kopf entfernt
- [x] Referenzen umgestellt: `README.md`, `docs/INDEX.md`, `docs/FINDINGS_INDEX.md`, `CLAUDE.md`
- [x] `docs/MusicBot_ENGINEERING_BASELINE_v13.md` → `docs/archive/`
- [x] `docs/MusicBot_ENGINEERING_BASELINE_v15.md` als DRAFT angelegt

---

## Baseline Frozen (2026-12-23)

**Diese Datei ist damit abgeschlossen.** Neue Findings, Nachträge oder
technische Schulden gehören ab jetzt in `MusicBot_ENGINEERING_BASELINE_v15.md`.
Der laufende Finding-Stand steht ausschließlich in `docs/FINDINGS_INDEX.md`.
