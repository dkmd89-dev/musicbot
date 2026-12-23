# MusicBot — Smart Library Repair (Phase 2)

> **CC-LIB-FINAL (2026-09-27):** Level 2 (`METADATA_REPROCESSING`, volle
> Metadaten-Neuverarbeitung ueber `track_reprocessor.process_file()`) und
> das isolierte Test-Werkzeug `scripts/reprocess_artist_metadata.py`
> wurden ersatzlos entfernt — beide haetten manuell gesetzte Artist-/
> Titel-/Album-/Genre-Tags durch eine automatische Neuableitung
> ueberschreiben koennen. Die betroffenen Health-Issue-Codes sind jetzt
> `MANUAL_REVIEW` und werden ueber die kontextbezogenen Metadata-Edit-
> Aktionen des Control Centers (Artist/Titel/Album/Albuminterpret/Genre
> bearbeiten, `services/library_repair/maintenance_service.py`) behoben.
> Abschnitte, die `METADATA_REPROCESSING`/L2 als aktuell ausfuehrbare
> Faehigkeit beschreiben (§3/§4/§6a/§12), sind historische Dokumentation
> des vor CC-LIB-FINAL bestehenden Verhaltens. Level 3 (`EXTERNAL_METADATA`,
> nur MusicBrainz-IDs/ISRC nachtragen) bleibt unveraendert bestehen.

Leitet aus den Findings des [Library Health Scanners](LIBRARY_HEALTH.md)
konkrete, sichere, nachvollziehbare Reparaturaktionen ab.

```text
LIBRARY → Health Scanner → Health Report → Repair Planner
                                              │
                                       ┌──────┴──────┐
                                     SAFE FIX   MANUAL REVIEW
                                       │
                                  Repair Executor   ← alle 8 Executoren implementiert, gegen Produktion gelaufen
                                       │
                                  Verification Scan
                                       │
                                  Before / After Report
```

**Status** — alle Executors mit Per-Datei-Backup (außerhalb der Library),
Append-Only-Journal, Before/After, **Audio-Essenz-Verifikation** und
Verification-Scan; alle bereits gegen die Produktions-Library gelaufen.

> **Merge-Historie:** PR #145 hat per Squash nur Repair Planner + Level-1-
> Tag-Fixes auf `main` gebracht. Level-1-Renames, Cover, ALBUM_COVER_INCONSISTENT
> und Level 3 kamen per **PR #146** nach (dieselben Commits, die bereits gegen
> Produktion liefen — `main` war vorübergehend hinter dem realen Library-Stand).

| Executor | Zustand | Produktionslauf |
|---|---|---|
| Repair Planner | ✅ read-only | — |
| **Level 1 — Tag-Fixes** | ✅ | 12/12 SUCCESS |
| **Level 1 — Renames** | ✅ | 7/7 SUCCESS (`FILENAME_TITLE_MISMATCH 14→7`) |
| **Cover** (`CoverProcessor`, only-if-better) | ✅ | makko-Album 6× 300→3000px |
| **`ALBUM_COVER_INCONSISTENT`** (offline, best-existing) | ✅ | 198 SUCCESS, `19→0`, Health 97.9→98.0 |
| **Level 3 — MusicBrainz-IDs / ISRC** | ✅ | DRY-RUN 01099: 6 Nachträge; Prod-Lauf: 0 sichere Treffer (MB-Abdeckung für Deutschrap/2Pac-Bootlegs gering) |
| **Level 2 — volle Neuverarbeitung** | ❌ entfernt (CC-LIB-FINAL, 2026-09-27) | historisch: makko 19/19 SUCCESS (`META_TITLE_NOT_CLEAN 19→0`); Cover-Nebeneffekt via Album-Cover-Executor 4/4 |
| **Loudness** (`apply_replaygain`, verlustfreier RG-Tag) | ✅ | 133/133 SUCCESS (99 SET + 34 CLEAR), `LOUDNESS_OFF_TARGET 133→0`, Health 98.0 |
| **Duplicate** (`resolve_duplicates.py`, andockt) | ✅ | Prod-Scan: 388 Dateien, 2 Gruppen, 0 auto-resolvable (beide korrekt MANUAL_REVIEW) |

---

## 1. Nutzung

```bash
python scripts/library_repair.py                      # frischer read-only Scan → Plan
python scripts/library_repair.py --report r.json      # Plan aus vorhandenem Health-Report
python scripts/library_repair.py --json plan.json     # Plan als JSON

# gezielt (Prompt Abschnitt 19)
python scripts/library_repair.py --artist 01099
python scripts/library_repair.py --issue LOUDNESS_OFF_TARGET
python scripts/library_repair.py --severity ERROR
python scripts/library_repair.py --level SAFE_AUTOMATIC

# Level-1-Tag-Fixes ausführen
python scripts/library_repair.py --level SAFE_AUTOMATIC --apply --dry-run   # Before/After-Vorschau
python scripts/library_repair.py --level SAFE_AUTOMATIC --apply             # tatsächlich + Verification-Scan

# Opt-in: Tracknummer-Backfill für eigenständige Singles (nie im Default-Lauf)
python scripts/library_repair.py --issue META_TRACK_NUMBER_MISSING --apply --dry-run --report data/library_health_report.json
python scripts/library_repair.py --issue META_TRACK_NUMBER_MISSING --apply --report data/library_health_report.json
# Der Health-Report wird dabei nicht aktualisiert; die Findings bleiben bis zum nächsten manuellen Scan OPEN.

# Level LYRICS (extern, requires_approval, kein Auto-Trigger)
python scripts/library_repair.py --level LYRICS                     # DRY-RUN
python scripts/library_repair.py --level LYRICS --artist 01099 --apply
python scripts/library_repair.py --issue LYRICS_MISSING --apply
```

**DRY-RUN ist Standard.** Ohne `--apply` erzeugt das Script nur einen Plan —
es verändert nichts, verschiebt nichts, löscht nichts, ruft keinen externen
Dienst. Der Health-Scan (`--report` weggelassen) ist selbst vollständig
read-only.

Mit `--apply` führt der **Level-1-Executor** die deterministischen Tag-Fixes
(`L1_TAG_CODES`) **und** die Dateinamen-Renames (`L1_RENAME_CODES`:
`FILENAME_TITLE_MISMATCH`, `FILENAME_SUSPICIOUS`) aus — alle anderen
Kandidaten werden übersprungen. `--apply --dry-run` zeigt die konkreten
Before/After-Werte, ohne zu schreiben. `--allow-delete --artist <X>` ist ein
eigener, von `--apply` unabhängiger Pfad für Duplicate-Auflösung (§6d).

Ein `--apply`-Lauf mit mindestens einem echten `SUCCESS`-Outcome löst danach
automatisch einen Navidrome-Scan aus (`--no-navidrome-scan` unterdrückt das,
siehe §8).

---

## 2. Architektur

`services/library_repair/` (Muster wie `services/library_health/` /
`services/duplicate/`):

```text
models.py      RepairLevel / RepairAction / RepairSpec / RepairCandidate / RepairPlan
planner.py     plan_repairs(report_dict) -> RepairPlan  (reine Funktion, kein I/O)
               + REGISTRY: genau ein Repair-Mapping pro Health-Issue-Code
               + filter_plan(plan, artist=/issue_code=/severity=/level=)
report.py      render_plan_text(plan)
tag_repairs.py    Level-1-Tag-Reparatur-Funktionen (pure): (alte Werte) -> (neue) | None
rename_repairs.py Level-1-Dateinamen-Funktionen (pure): (Name + Kontext) -> neuer Name | None
lyrics_repairs.py Level-LYRICS-Domain (rein): plan_lyrics_write() —
                 Platzhalter-Erkennung, Titel-Match, Duration-Plausibilitaet,
                 only-if-better; nutzt title_is_trustworthy() aus
                 external_metadata wieder
journal.py       RepairJournal — Append-Only JSONL, Before/After + Rollback-Info
executor.py      apply_level1() / apply_level1_rename() / apply_cover_repairs() /
                 apply_replaygain() / apply_set_genre() /
                 apply_external_metadata() / apply_fetch_lyrics(lyrics_lookup)
                 -> [ExecOutcome]
                 safety_check(path, library_root) -> Ablehnungsgrund | None
                 (Duplicate-Auflösung läuft NICHT über executor.py, sondern über
                 den eigenständigen Andock-Pfad `--allow-delete` → §6d)
```

`scripts/library_repair.py` — dünner CLI-Wrapper (CLI → Health-Report →
Plan → Ausgabe), keine Fachlogik.

**Kein neuer Reparatur-Code in diesem Layer** (Prompt Abschnitt 21): jeder
Registry-Eintrag benennt die *bestehende* Komponente, die die Reparatur
später ausführt.

---

## 3. Repair-Levels (Prompt Abschnitt 6–11)

| Level | Bedeutung | Ausführende Komponente | Freigabe | Extern | Destruktiv |
|---|---|---|---|---|---|
| `SAFE_AUTOMATIC` | Ergebnis deterministisch aus vorhandenen Daten | `TagWriter` (atomar) + `split_main_and_featuring` + `sanitize_filename` | nein (nur `--apply`) | nein | nein |
| ~~`METADATA_REPROCESSING`~~ | **entfernt (CC-LIB-FINAL, 2026-09-27)** — siehe Hinweis oben | — | — | — | — |
| `EXTERNAL_METADATA` | fehlende MB-IDs / ISRC | `MusicBrainzClient` | ja | ja | nein |
| `COVER` | fehlendes / schlechtes / uneinheitliches Cover | `CoverProcessor` | ja | ja | nein |
| `LOUDNESS` | gemessene Lautheit > 2 dB neben −16 LUFS (`LOUDNESS_OFF_TARGET`) | `replaygain_repairs` — verlustfreier `replaygain_track_gain`-Tag | ja | ja | nein (Audio byte-identisch) |
| `LYRICS` | fehlende / leere / Platzhalter-Lyrics | `GeniusClient` (vierstufige Fallback-Kette inkl. `LyricsCache`) | ja (`requires_approval`) | ja (`requires_external`) | nein (setzt ausschliesslich `©lyr`) |
| `DUPLICATE` | echte Duplikate | `scripts/resolve_duplicates.py` + `services/duplicate/*` (angedockt, Backup-vor-Delete) | ja | nein | **ja** |
| `MANUAL_REVIEW` | kein sicherer automatischer Pfad | — | — | — | — |
| `NOT_REPAIRABLE` | legitime Beobachtung, nichts zu tun | — | — | — | — |

### Was NICHT automatisch repariert wird

- **Struktur:** Artist-/Album-Verzeichnisse umbenennen, Dateien verschieben,
  Ordner zusammenführen → immer `MANUAL_REVIEW` (Prompt Abschnitt 7/14).
- **Fehlende Tracks / doppelte Tracknummern / uneinheitliches Album-Jahr**
  → `MANUAL_REVIEW` (korrekter Wert ist nicht eindeutig).
- **`DUPLICATE_SUSPECTED`** (Remix/Live möglich) → immer `MANUAL_REVIEW`.
- **`AUDIO_*`** (korrupt / kein Stream / niedrige Bitrate / sehr kurz)
  → `MANUAL_REVIEW` (Neu-Download ist Nutzerentscheidung).
- **Format-Konvertierung** (`FILENAME_EXTENSION_UNEXPECTED`) → `MANUAL_REVIEW`.
- `LYRICS_*` (MISSING/EMPTY/INVALID) → **nicht** `MANUAL_REVIEW`, sondern
  eigenes Level `LYRICS` (§6e) — nur explizit ausloesbar, kein
  automatischer Trigger. Platzhalter-Erkennung (`[Instrumental]`, `…`,
  leere Strings) laeuft in der Domain (§6e).

`tests/test_library_repair_planner.py` verifiziert, dass jeder
Health-Issue-Code genau ein Mapping hat und kein Mapping veraltet ist.

---

## 4. Issue-Code → Repair-Mapping (Auszug)

| Health-Issue | Level | Aktion |
|---|---|---|
| `GENRE_DELIMITER_INCONSISTENT` | SAFE_AUTOMATIC | `' / '` → `'; '` im Genre-Tag |
| `MULTI_ARTIST_SUSPICIOUS` / `_INCONSISTENT` / `_DUPLICATE` | SAFE_AUTOMATIC | Multi-Artist-Tag korrekt splitten / angleichen |
| `META_ALBUM_ARTIST_MISSING` | SAFE_AUTOMATIC | Album-Artist = Haupt-Artist |
| `ALBUM_ARTIST_INCONSISTENT` | SAFE_AUTOMATIC | Album-Artist aller Tracks vereinheitlichen |
| `META_TRACK_NUMBER_MISSING` | SAFE_AUTOMATIC *(**Opt-in**, nur mit `--issue META_TRACK_NUMBER_MISSING`)* | `trkn` = `(1, 0)` — nur OPEN-Findings mit `album_context=False` (eigenständige Singles) und ohne vorhandenes `trkn`. Album-Kontext, ACCEPTED/RESOLVED und unklarer Kontext werden übersprungen („album context – nicht Teil dieses Backfills“ bzw. „Finding nicht OPEN“); vorhandene Nummern werden nie überschrieben. Neue Singles erhalten die 1 bereits beim Download (`EnhancedMetadataProcessor`) |
| `FILENAME_TITLE_MISMATCH` / `FILENAME_SUSPICIOUS` | SAFE_AUTOMATIC | Dateiname im selben Verzeichnis neu bilden |
| `META_ARTIST_MISSING` / `_TITLE_MISSING` / `_ALBUM_MISSING` / `META_TITLE_NOT_CLEAN` / `GENRE_INVALID` / `META_GENRE_MISSING` / `GENRE_EMPTY` | MANUAL_REVIEW *(vor CC-LIB-FINAL: METADATA_REPROCESSING)* | Kein automatischer Fix mehr — im Control Center über Artist/Titel/Album/Genre bearbeiten manuell setzen |
| `LYRICS_MISSING` / `_EMPTY` / `_INVALID` | **`LYRICS`** *(requires_external=True, requires_approval=True, is_destructive=False; vorher NOT_REPAIRABLE)* | Genius-Suche via `GeniusClient` (Fallback-Kette inkl. `LyricsCache`), `©lyr`-Tag nur bei better-Match setzen — siehe §6e |
| `META_MB_*_MISSING` / `META_ISRC_MISSING` | EXTERNAL_METADATA | MusicBrainz-Match (nur bei Eindeutigkeit) |
| `META_YEAR_MISSING` | MANUAL_REVIEW | keine Jahr-Fetch-Implementierung vorhanden (Production-Audit 2026-09-08: vorher fälschlich `EXTERNAL_METADATA` ohne Executor) |
| `ALBUM_RELEASE_ID_INCONSISTENT` | MANUAL_REVIEW | mehrere Release-IDs im Album — welche kanonisch ist, manuell entscheiden (würde bestehende Werte überschreiben müssen statt nur fehlende zu ergänzen; Production-Audit 2026-09-08: vorher fälschlich `EXTERNAL_METADATA` ohne Executor); Planner-Einstufung unverändert — ausführbar nur benutzergeführt im Control-Center-Reiter „Album-Konsistenz“ (`--album-consistency-only`) |
| `ARTWORK_MISSING` / `_INVALID` / `_LOW_RESOLUTION` / `_NON_SQUARE` / `ALBUM_COVER_INCONSISTENT` | COVER | `CoverProcessor` — nur ersetzen bei eindeutig besserem Cover |
| `LOUDNESS_OFF_TARGET` | LOUDNESS | `replaygain_track_gain`-/`_peak`-Tag schreiben (Ziel −16 LUFS, **Audio byte-identisch**), Backup + Rollback |
| `LOUDNESS_TAG_MISSING` | NOT_REPAIRABLE | Legacy-ReplayGain-Tag; aktuelle Pipeline schreibt ihn bewusst nicht |
| `LOUDNESS_TAG_INVALID` / `_PARTIAL` | MANUAL_REVIEW | kaputter/unvollständiger Legacy-Tag — manuell prüfen |
| `DUPLICATE_EXACT` / `DUPLICATE_RECORDING` | DUPLICATE | `library_repair.py --allow-delete --artist <X>` → `resolve_duplicates.py` (Backup-vor-Delete, TOCTOU-Revalidierung) |

---

## 5. Level-1-Executor (implementiert)

`--apply` führt aus:
- **Tag-Fixes** (`GENRE_DELIMITER_INCONSISTENT`, `MULTI_ARTIST_*`,
  `META_ALBUM_ARTIST_MISSING`, `ALBUM_ARTIST_INCONSISTENT`)
- **Renames** (`FILENAME_TITLE_MISMATCH`, `FILENAME_SUSPICIOUS`) — nur im
  selben Verzeichnis, ersetzt **nur den Titel-Teil** und lässt den
  vorhandenen `NN - ` / `YYYY - `-Präfix unverändert (keine geratene
  Ordner-Konvention — realer Finalaudit-Fehler: `2025 - …` wäre sonst zu
  `01 - …` geworden). Nur wenn der Titel-Teil den Titel-Tag als Präfix
  enthält und sich nur durch abschließenden Zusatz (`prod./feat./(…)`)
  unterscheidet — schützt vor Tag-Tippfehlern; nicht-triviale Abweichung
  → `SKIPPED`. Zielname atomar per `O_EXCL` beansprucht (TOCTOU),
  Byte-Inhalt vorher==nachher verifiziert, kein Content-Backup
  (Rename ändert keine Bytes; Rollback = zurück-benennen via Journal).

Ablauf pro Tag-Fix-Datei (Prompt Abschnitt 13–17):

1. **Safety-Prüfung** (`safety_check`): kein Symlink, Pfad real innerhalb der
   Library, reguläre `.m4a`-Datei, nicht leer. Bei Verletzung → `SKIPPED`.
2. Betroffene Atome lesen → Reparaturwert via `tag_repairs.*` berechnen.
   Nicht eindeutig / nichts zu tun → `SKIPPED`.
3. `--dry-run`: Before/After ins Journal, kein Schreibvorgang.
4. Echter Lauf: SHA-256 + **Audio-Essenz-MD5** (`ffmpeg -map 0:a -f md5`)
   der Datei, dann **Backup** nach `<library>/../.library_repair_backups/…`
   (außerhalb der Library — stört weder Scan noch Navidrome).
5. Auf einer **temporären Sibling-Kopie** taggen; verifizieren, dass genau
   die Ziel-Atome den erwarteten Wert haben **und die Audio-Essenz
   byte-identisch** ist; erst dann atomar per `Path.replace()` übernehmen.
   Schlägt die Verifikation fehl → Backup zurückspielen, `FAILED`.
6. **Journal** (`library_repair_journal.jsonl`, Append-Only): Zeit, Datei,
   Issue, Aktion, Status, Before/After, SHA-256 + Audio-MD5 vorher/nachher,
   Backup-Pfad. Rollback = Backup-Datei zurückkopieren.
7. **Verification-Scan** nach der Gruppe: Library erneut scannen, Health
   vorher/nachher, Ziel-Issue-Codes müssen sinken, **keine neuen oder
   gestiegenen Issue-Codes** (sonst Exit 1 — ein Repair darf nichts
   verstecken, Prompt Abschnitt 16).

**Erster Produktionslauf (2026-09-04):** 12 Kandidaten (3× Genre-Delimiter,
9× Multi-Artist-Split), 12/12 `SUCCESS`, Audio byte-identisch, Health
97.9 → 97.9 (waren INFO), `GENRE_DELIMITER_INCONSISTENT 3→0`,
`MULTI_ARTIST_INCONSISTENT 9→0`, keine neuen Issues. Backups unter
`/mnt/musik_bilder/.library_repair_backups/`.

### Per-Repair-Verification je Datei (Library-Closure-Phase, 2026-09-09)

Zusätzlich zum aggregierten Verification-Scan (Schritt 7) prüft der
Executor nach **jedem echten `SUCCESS`** die betroffene Datei einzeln
erneut (`_verify_issue_resolved()` → frische
`services/library_health`-Einzeldatei-Analyse). Ist der auslösende
Issue-Code danach weiterhin da → `ExecOutcome.status = "UNRESOLVED"` statt
`SUCCESS` (im Journal ebenso). Rein additiv: `SUCCESS` wird nur
herabgestuft, nie etwas hochgestuft; ein strukturell unmöglicher Recheck
lässt `SUCCESS` unangetastet.

- Beteiligt: `apply_level1` (Tag), `apply_level1_rename`,
  `apply_cover_repairs`, `apply_external_metadata` — jeweils file-scope-Codes.
- **Nicht** beteiligt (im Code begründet): album-scope
  (`ALBUM_ARTIST_INCONSISTENT`, `ALBUM_COVER_INCONSISTENT` → Gruppen-Analyse
  des aggregierten Scans), `LOUDNESS_OFF_TARGET` (RG-Tag bringt die
  effektive Lautheit per Konstruktion aufs Ziel; Atom-/Audio-Verifikation
  deckt den Rest; LUFS-Ebene = `--measure-loudness`-Scan), `apply_level2`
  (hat die feinere `_l2_issue_resolved()`-Zielfeldbindung).
- `UNRESOLVED` zählt wie `SUCCESS` als „auf der Platte geändert" (Navidrome-
  Auto-Scan, `touched`-Set), aber **nie** als behoben —
  `repair_service.execute_safe_automatic_repair()` markiert ein solches
  Finding über sein eigenes Rescan-Gate weiterhin **nicht** als `RESOLVED`.

Die vollständige Code→Disposition→Executor→Verifikations-Abdeckung:
[`docs/audits/LIBRARY_CLOSURE_COVERAGE_MATRIX_2026-09-09.md`](audits/LIBRARY_CLOSURE_COVERAGE_MATRIX_2026-09-09.md)
(maschinell gepinnt in `tests/test_library_repair_disposition_matrix.py`).

## 5a. Cover-Executor (implementiert)

`--level COVER` bzw. `--issue ARTWORK_*` (NIE im Default-`--apply` — Cover
ist extern/Netzwerk und langsam): `apply_cover_repairs()` für
`ARTWORK_MISSING` / `ARTWORK_INVALID` / `ARTWORK_LOW_RESOLUTION` /
`ARTWORK_NON_SQUARE`.

- Die Cover-Suche (`CoverProcessor.get_cover_art()`) wird **immer**
  ausgeführt, auch bei vorhandenem Cover (bestehende Projektregel).
- `cover_repairs.decide_cover_action()` (rein) entscheidet only-if-better
  (Prompt Abschnitt 9): Kandidat muss ≥ 400 px, quadratisch (5 %-Toleranz)
  sein; bei `LOW_RESOLUTION` mind. +200 px Kantenzuwachs; bei `NON_SQUARE`
  quadratisch **und** kein Auflösungsverlust. Sonst `SKIPPED` — **das
  vorhandene Cover wird nie durch ein gleich gutes/schlechteres ersetzt.**
- Schreibvorgang wie beim Tag-Executor: Backup außerhalb der Library →
  `covr`-Atom auf temp-Sibling → verifizieren (Cover-SHA + Audio-Essenz
  byte-identisch) → atomarer `replace`, sonst Rollback.
- **Album-Cache:** alle Tracks eines Album-Ordners bekommen dasselbe Cover
  (eine Suche pro Album) — verhindert, dass ein per-Track-Repair eine
  `ALBUM_COVER_INCONSISTENT` erst erzeugt. Singles werden per Track gesucht.
- `ALBUM_COVER_INCONSISTENT` (Vereinheitlichung eines bereits uneinheitlichen
  Albums) ist **nicht** dabei — folgt separat.

### Nur ARTWORK_*: `--cover-artwork-only` (Control-Center-Cover-Reiter)

`--level COVER --cover-artwork-only [--issue ARTWORK_*] --apply` führt
**ausschließlich** `apply_cover_repairs()` aus:

- kein `apply_album_cover_unify()` (auch nicht über `--level COVER`),
- **kein Verification-Scan** am Ende (Exit 0 nach dem Lauf; die
  Per-Datei-Verifikation des Executors bleibt aktiv),
- `--cover-artwork-only` ist nur zusammen mit `--level COVER` gültig, ein
  `--issue` dazu muss einer der vier `ARTWORK_*`-Codes sein (sonst Exit 2).

Bisherige Aufrufe (`--level COVER`, `--issue ARTWORK_* --apply`) verhalten
sich unverändert (inkl. Album-Unify bzw. Verification-Scan). Das Default-
`--apply` führt weiterhin keine Cover-Reparatur aus.

| Variante | CLI-Aufruf (Control Center, immer mit `--report <Snapshot>`) |
|---|---|
| A — alle vier Typen | `--report <snapshot> --level COVER --cover-artwork-only --apply` |
| B — ein Typ | `--report <snapshot> --level COVER --cover-artwork-only --issue ARTWORK_<TYP> --apply` |

Die Einzelaktion ergänzt gegenüber einem bloßen `--issue … --apply`
bewusst `--level COVER --cover-artwork-only`, damit auch dort kein
Verification-Scan läuft.

**Control Center (Health › Reiter „Cover“):**
`GET /api/v1/library/repair-plan/cover` (Vorschau, `load_cached_report()`,
kein Scan; nur offene Findings laut Report **und** aktueller Findings-
Registry; Artist/Titel kommen aus dem `files`-Abschnitt des Reports, sonst
aus Pfad/Dateiname, weil `ARTWORK_*`-Issues kein artist/title tragen) und
`POST /api/v1/jobs/repair-cover` (Job `repair_cover`, ADMIN, Same-Origin,
Body `{report_scanned_at, issue_code?}`).
`services/library_repair/repair_service.py::execute_cover_repair()`:
gemeinsamer Repair-Lock → gespeicherten Report laden → `report_scanned_at`
gegen die Vorschau prüfen (sonst Abbruch „Vorschau neu laden“) → nur offene
`ARTWORK_*`-Kandidaten als temporärer Report-Snapshot →
`doctor_runner.run_cover_repair()` (Subprozess) → Journal-Fenster →
`append_run_record` → Snapshot löschen, Lock freigeben. Weder vor noch nach
dem Lauf ein Health-Scan; die Findings-Registry wird nicht auf RESOLVED
gesetzt — Report und Findings aktualisieren sich erst beim nächsten manuell
gestarteten Health-Scan. Der Lauf ist ein atomarer Subprozess und nicht
abbrechbar (kein Abbrechen-Button). Nach echten Änderungen löst die
bestehende Navidrome-Auto-Scan-Automatik (§8) weiterhin aus.

### Nur META_MB_*/ISRC: `--metadata-repair-only` (Control-Center-Reiter „Musicbrainz“)

Ausführbar sind `META_MB_RECORDING_MISSING`, `META_MB_RELEASE_MISSING` und
`META_ISRC_MISSING` (`HANDLED_ISSUE_CODES` in `external_metadata.py`).
`META_TRACK_NUMBER_MISSING` gehört **nicht** dazu (Opt-in per `--issue`, Exit 2
im neuen Modus; das Finding bleibt in der Findings-Ansicht).

`--level METADATA_REPAIR --metadata-repair-only --apply` bzw.
`--metadata-repair-only --issue <CODE> --apply` führt **ausschließlich**
`apply_external_metadata()` aus:

- `--report <Snapshot>` und `--apply` (oder `--dry-run`) sind Pflicht,
  `--level METADATA_REPAIR` gilt nur mit dem Flag,
- harte Beschränkung auf die drei Codes, keine SAFE_AUTOMATIC-, Cover-,
  Lyrics-, Loudness- oder Duplicate-Reparatur,
- **kein Verification-Scan** (Exit 0 nach dem Lauf; die Per-Datei-
  Verifikation des Executors bleibt aktiv),
- Einzelaktion: `only_codes` in `apply_external_metadata()`/`plan_id_writes()`
  schreibt nur das ID-Feld des gewählten Codes (Recording-ID, Release-ID bzw.
  ISRC). Die Gesamtaktion schreibt wie bisher alle fehlenden Felder
  (inkl. `artist_id`/`release_group_id`), mit **einer** Suche pro Datei.

`--level EXTERNAL_METADATA` und `--issue META_… --apply` ohne das Flag
bleiben unverändert (mit Verification-Scan, alle Felder).

| Variante | CLI-Aufruf (Control Center, immer mit `--report <Snapshot>`) |
|---|---|
| A — alle drei Typen | `--report <snapshot> --level METADATA_REPAIR --metadata-repair-only --apply` |
| B — ein Typ | `--report <snapshot> --metadata-repair-only --issue META_<TYP> --apply` |

**Control Center (Health › Reiter „Musicbrainz“):**
`GET /api/v1/library/repair-plan/metadata` (Vorschau, `load_cached_report()`,
kein Scan, nur offene Findings der drei Codes) und
`POST /api/v1/jobs/repair-metadata` (Job `repair_metadata`, ADMIN,
Same-Origin, Body `{report_scanned_at, issue_code?}`).
`repair_service.py::execute_metadata_repair()` folgt `execute_cover_repair()`
(Lock, `report_scanned_at`-Prüfung, Snapshot nur mit offenen Kandidaten,
`doctor_runner.run_metadata_repair()` als Subprozess mit 3-h-Timeout,
Journal-Fenster, `append_run_record` mit Level `METADATA`). Die
Cover-Fehlerklassen `CoverReportMissingError`/`CoverReportChangedError` werden
wiederverwendet. Kein Health-Scan vor oder nach dem Lauf, keine Registry-
Änderung, kein Abbrechen-Button; Findings und Report aktualisieren sich erst
beim nächsten manuellen Health-Scan. Nach echten Änderungen läuft weiterhin
der Navidrome-Scan (§8).

**Einschränkungen:**
- Journal und Zähler gelten pro Datei, nicht pro Finding.
- Der Lauf macht eine MusicBrainz-Suche pro Datei (ca. 1 s bei normalem
  Betrieb). Antwortet MusicBrainz mit HTTP 503, meldet der Client „Kein
  Ergebnis“; die Datei wird `SKIPPED` und bleibt unverändert, ist aber von
  „kein Treffer“ nicht zu unterscheiden. Ein Wiederholungslauf ist
  idempotent. Beobachtet beim Trockenlauf am 2026-12-19: ca. 3 statt ca. 60
  Dateien pro Minute.
- Die CLI auf dem vollen Report (ohne Snapshot des Control Centers) nimmt auch
  akzeptierte Findings mit; der Control-Center-Pfad nur offene.

### Album-Konsistenz: `--album-consistency-only` (Control-Center-Reiter „Album-Konsistenz“)

Der Reiter bearbeitet **ausschließlich** zwei Album-Findings, jeweils für ein
einzelnes, vom Benutzer gewähltes und bestätigtes Album:

| Finding | Zuständig | Executor |
|---|---|---|
| `ALBUM_COVER_INCONSISTENT` | Bereich „Album-Cover vereinheitlichen“ | `apply_album_cover_unify()` (unverändert, kein zweiter Cover-Writer) |
| `ALBUM_RELEASE_ID_INCONSISTENT` | Bereich „MusicBrainz Release-ID vereinheitlichen“ | `apply_release_id_unify()` (neu) |

**Abgrenzung:** Der Reiter „Cover“ bleibt unverändert zuständig für
`ARTWORK_MISSING`, `ARTWORK_INVALID`, `ARTWORK_LOW_RESOLUTION` und
`ARTWORK_NON_SQUARE`. Der Album-Reiter löst nie eine `ARTWORK_*`-Reparatur,
einen anderen Cover-Modus oder eine Metadaten-Reparatur aus.

**CLI** (immer mit `--report <Snapshot>` und `--apply`/`--dry-run`, `--issue`
Pflicht, kein `--level`, kein `--cover-artwork-only`/`--metadata-repair-only`):

| Variante | Aufruf |
|---|---|
| Cover | `--report <snapshot> --album-consistency-only --issue ALBUM_COVER_INCONSISTENT --apply` |
| Release-ID | `--report <snapshot> --album-consistency-only --issue ALBUM_RELEASE_ID_INCONSISTENT --release-id <MBID> --apply` |

Die CLI beschränkt den Plan hart auf den gewählten Code und beendet sich ohne
Verification-Scan (Exit 0). `ALBUM_RELEASE_ID_INCONSISTENT` bleibt im Planner
`MANUAL_REVIEW`; ohne `--album-consistency-only` führt die CLI es nie aus. Die
Ausführung ist allein durch die bewusste Auswahl und Bestätigung im Control
Center autorisiert.

**Ablauf Cover-Vereinheitlichung:** Vorschau (`GET
/api/v1/library/repair-plan/album-cover`) zeigt Artist, Album, Tracks, erkannte
Abmessungen, das Zielcover (größtes quadratisches, dekodierbares Cover im Album;
nie herunterskaliert) und je Track „wird angepasst / Zielcover / unverändert“.
Dafür werden die Cover-Maße der Album-Tracks nur gelesen (kein Scan). Start:
`POST /api/v1/jobs/repair-album-cover` mit `{report_scanned_at, album_id,
target_sha256, confirmed}`.

**Benutzergeführte Auswahl der Release-ID:** Vorschau (`GET
/api/v1/library/repair-plan/album-release-id`) zeigt je Album die aktuelle
Release-ID jedes Tracks, die Gruppierung nach ID mit Anzahl und Tracks ohne ID.
Es gibt keine Vorauswahl und keine Mehrheitsentscheidung; die UI bietet nur
IDs an, die bei Tracks dieses Albums gefunden wurden (keine freie Eingabe,
keine MusicBrainz-Abfrage). Start: `POST
/api/v1/jobs/repair-album-release-id` mit `{report_scanned_at, album_id,
release_id, confirmed}`. Alle Tracks des Albums — auch Tracks ohne ID —
erhalten die gewählte ID; andere Alben und andere Felder bleiben unberührt.

**Sicherheitsmechanismen (alle serverseitig):** ADMIN und Same-Origin;
`confirmed` muss `true` sein (sonst 422, kein Job); `album_id` (Finding-ID)
muss zu einem offenen Finding des richtigen Codes im gespeicherten Report
gehören (Report-Status und aktuelle Findings-Registry); `report_scanned_at`
muss zur Vorschau passen; die Release-ID muss das MusicBrainz-ID-Format haben
und bei einem Track dieses Albums im Report stehen (Executor und CLI prüfen
nochmals); die live gelesenen Release-IDs müssen dem Report entsprechen bzw.
das Zielcover muss dem SHA der Vorschau entsprechen (sonst „Vorschau
aktualisieren“); im Executor gilt zusätzlich Compare-and-Swap pro Track.
Gemeinsamer Repair-Lock, Snapshot nur mit dem gewählten Album, Subprozess
(`doctor_runner.run_album_consistency_repair()`, Timeout 30 min), Run-Record
mit Level `ALBUM_CONSISTENCY`. Das Job-Ergebnis enthält Status, Fehler und
before/after pro Track.

**Backup und Rollback (Release-ID):** Backup der Originaldatei außerhalb der
Library, Schreiben nur des Atoms `MusicBrainz Release Id` auf eine temp-Kopie,
Verifikation (Atom, Hash aller übrigen Atome, Audio-Essenz-MD5 identisch),
atomarer `replace`, bei jedem Fehler Rollback aus dem Backup; Journal mit
SHA-256 vor/nach. Das Cover nutzt die bestehenden Mechanismen von
`apply_album_cover_unify()` (Cover-SHA + Audio-Essenz, Rollback).

**Health-Report und Scan:** Der Reiter liest nur den gespeicherten Report
(`load_cached_report()`), lädt erst beim ersten Öffnen und startet nie einen
Health-Scan (weder beim Öffnen, Auswählen, Starten noch nach dem Lauf). Ein
veralteter Report wird gekennzeichnet, aber nicht erneuert; fehlt er, zeigt der
Reiter einen Hinweis auf den manuellen Health-Scan. Findings werden nicht als
behoben markiert; das passiert erst durch einen späteren manuellen Scan. Nach
echten Änderungen läuft weiterhin der Navidrome-Scan (§8). Kein
Abbrechen-Button (atomarer Subprozess).

**Einschränkungen:**
- Die Release-Group-ID wird nicht angepasst; nach der Vereinheitlichung können
  Release-ID und Release-Group-ID nicht zusammenpassen.
- Pro Lauf genau ein Album; bei mehreren Alben wird jedes einzeln gewählt und
  bestätigt.
- Die Cover-Vorschau liest Dateien (nur lesend); das Zielcover wird erst im
  Executor endgültig festgelegt und bei Abweichung zur Vorschau abgelehnt.
- Compilations werden vom Scanner bei `ALBUM_RELEASE_ID_INCONSISTENT` nicht
  gemeldet und erscheinen deshalb nicht im Reiter.

**Produktionsläufe (2026-09-04):**
- `--issue ARTWORK_MISSING`: 5/5 `SKIPPED` — `CoverProcessor` fand kein Cover
  (2Pac-Bonus/Visualizer, makko-Remix, alle ohne MB-IDs). Kein Overwrite.
- `--artist makko --issue ARTWORK_LOW_RESOLUTION --apply`: **6/6 `SUCCESS`** —
  `makko/2020 - Poesie gemischt mit Bier/` alle 6 Tracks 300×300 → **3000×3000**
  (Apple Music, dasselbe Cover via Album-Cache). Audio byte-identisch,
  Verification-Scan grün (`ARTWORK_LOW_RESOLUTION 19→13`, keine neuen Issues).
- Die übrigen 13 `LOW_RESOLUTION` (2Pac / Toobrokeforfiji): `SKIPPED` —
  `CoverProcessor` fand nur ≤300px, kein Downgrade.

## 6. Noch offen (Phase 2)

Keine offenen Executoren mehr — Phase 2 ist mit §6d (Duplicate) komplett.

## 6a. Level-2-Executor — volle Neuverarbeitung (CC-LIB-FINAL: entfernt)

> **Entfernt am 2026-09-27 (CC-LIB-FINAL).** `apply_level2()`
> (`services/library_repair/executor.py`), `L2_CODES`,
> `services/metadata/track_reprocessor.py`,
> `services/metadata/reprocessing_runner.py` und
> `scripts/reprocess_artist_metadata.py` existieren nicht mehr. Grund:
> die volle Neuverarbeitung lief automatisch ueber die Pipeline und
> konnte dabei manuell gesetzte Artist-/Titel-/Album-/Genre-Tags
> ueberschreiben — nicht vereinbar mit der Zielarchitektur, in der
> manuelle Metadaten-Aenderungen dauerhaft erhalten bleiben. Sieben der
> zehn betroffenen Issue-Codes (`META_ARTIST_MISSING`, `META_TITLE_MISSING`,
> `META_TITLE_NOT_CLEAN`, `META_ALBUM_MISSING`, `META_GENRE_MISSING`,
> `GENRE_EMPTY`, `GENRE_INVALID`) sind seitdem `MANUAL_REVIEW` (§3/§4) und
> werden ueber die Control-Center-Metadata-Edit-Aktionen (§11/§15/§16)
> behoben. Die restlichen drei (`LYRICS_MISSING`, `LYRICS_EMPTY`,
> `LYRICS_INVALID`) sind mit **Level LYRICS (§6e)** aus dem
> NOT_REPAIRABLE-Zustand herausgeloest und jetzt repairbar
> (`requires_external=True`, `requires_approval=True`,
> `is_destructive=False`). Die fruehere Nutzer-Entscheidung 2026-09-27
> (Web-Parity-Audit §7/8 — `MANUAL_REVIEW` nur mit Behebungs-Aktion im
> Control Center) wird durch dieses Feature nicht verletzt: die Behebung
> laeuft ueber den etablierten Finding-Flow §10/§12 mit eigener Preview
> und Bestaetigung, nicht ueber einen Lyrics-Editor im
> Metadata-Workspace. Kein Lyrics-Editor wird gebaut — die Lyrics stammen
> ausschliesslich aus dem vorhandenen GeniusClient (vierstufige
> Fallback-Kette inkl. LyricsCache, keine neue Lyrics-Quelle). Die
> urspruengliche, ausfuehrliche Beschreibung dieses Abschnitts (Betrieb,
> Produktionslaeufe, `requested_issue`-Hint) bleibt in der Git-Historie
> dieser Datei nachvollziehbar.

## 6b. Loudness-Executor — verlustfreier ReplayGain-Tag (implementiert)

`--level LOUDNESS` bzw. `--issue LOUDNESS_OFF_TARGET` (nie im
Default-`--apply`): `apply_replaygain(measure_fn)`.

Setzt `LOUDNESS_OFF_TARGET` aus dem Health-Report voraus, d. h. der Report
muss mit `library_health_check.py --measure-loudness` erzeugt worden sein.

**Nutzer-Entscheidung 2026-09-04: kein Re-Encode.** Die Download-Pipeline
normalisiert frische Downloads bereits per FFmpeg-loudnorm (Schritt 15b,
`enhanced_metadata_processor.py`) und läuft konstant. Für den Altbestand
reicht ein **verlustfreier** ReplayGain-Tag — ein RG-fähiger Player
(Navidrome) bringt die Datei damit auf die Ziel-Lautheit, das Audio bleibt
**byte-identisch**. Der vollständige Re-Encode-Executor wurde bewusst nicht
gebaut; `scripts/normalize_test_library_loudness.py` bleibt test-only.

- **`replaygain_repairs.compute_replaygain(existing_gain_db=…)`** (rein) →
  `(SET, {atome})` / `(CLEAR, None)` / `(None, None)`:
  - `----:com.apple.iTunes:replaygain_track_gain` = `"{−16 − gemessen:.2f} dB"`
  - `----:com.apple.iTunes:replaygain_track_peak` = linearer Peak aus dem
    True Peak (`10^(dBTP/20)`)
  - **CLEAR** entfernt vorhandene RG-Atome, wenn die Datei bereits auf Ziel
    liegt, aber einen abweichenden Gain-Tag trägt (real: 34 Badchieff-/
    2Pac-Dateien mit einem RG-Tag aus einer früheren Quelle, der einen
    RG-Player auf ~−20 LUFS herunterregeln würde).
  - `(None, None)`, wenn keine Messung vorliegt oder der aktuelle Zustand
    (Datei-LUFS + evtl. Tag) bereits ≤ 2 dB neben −16 LUFS liegt.
- **Referenz = −16 LUFS**, NICHT die RG-2.0-Norm −18: so klingen die
  getaggten Altbestände in Navidrome genauso laut wie die frisch
  heruntergeladenen (ungetaggten) Dateien, die Navidrome auf Dateilautstärke
  (−16) spielt. Im Code + `_analyze_loudness_measurement` begründet.
- Sicherheitsmodell wie L1: `safety_check`, Backup außerhalb der Library,
  Schreiben auf temp-Sibling → Verifikation (Ziel-Atome gesetzt **und**
  Audio-Essenz-MD5 byte-identisch) → atomarer `replace`, Rollback bei Fehler,
  Journal. Verification-Scan läuft danach **mit** `--measure-loudness`.
- Der Health-Check `LOUDNESS_OFF_TARGET` berücksichtigt einen vorhandenen
  RG-Tag (`effective = gemessen + gain`) → nach `apply_replaygain` sinkt der
  Code sauber, Verification-Scan bleibt grün.
- DRY-RUN: nur Messung + berechneter Gain, kein Schreibvorgang.

**Realer Bestand 2026-09-04 (`--measure-loudness`):** 99/388 Dateien (26 %)
off-target, 97 zu laut (Median +5,2 dB, bis +7,9 dB; einige clippend mit
True Peak > 0 dBFS), fast ausschließlich der makko-Katalog (89) + Levin Liam
(8) + 2Pac (2). Produktionslauf ist ein eigener Freigabe-Schritt.

> **Folge-Analyse (nach dieser Phase):** `enhanced_metadata_processor.py`
> Schritt 15b — prüfen, ob die Loudness-Normalisierung der Download-Pipeline
> tatsächlich auf −16 LUFS schreibt (LUFS-Einstellungen /
> `AudioEnhancer.get_target_lufs`).

## 6d. Duplicate — `--allow-delete` (implementiert, dockt an)

`--allow-delete --artist <Name> [--dry-run]` — **kein eigener Lösch-Code**:
`library_repair.py` dockt als Subprozess an das bereits gehärtete
`scripts/resolve_duplicates.py` an (Klassifikation/Resolution-Matrix/
Zwei-Stufen-Execute-Sicherheit dort unverändert, siehe
`docs/MusicBot_DUPLICATE_RESOLUTION_ARCHITECTURE.md`). Läuft **unabhängig**
vom Health-Report/Planner — `resolve_duplicates.py` führt seine eigene
Duplicate-Erkennung (normalisierter Artist+Titel, Album-vs-Single-Priorität
über die Pfadstruktur) durch, nicht die des Health-Scanners.

- **Erfordert `--artist`** — nie der gesamte Library-Root (spiegelt
  `resolve_duplicates.py`s eigene `--confirm-production-execute`-Zusatzsperre,
  die zwingend einen konkreten Unterordner verlangt).
- `--dry-run` (Default) → reiner Scan-Subprozess (`resolve_duplicates.py
  --path <root>/<Artist>`, read-only, kein `--execute`).
- Ohne `--dry-run` → `--execute --confirm-production-execute`: **echte
  Löschung** der revalidierten REMOVE-Kandidaten (Fingerprint-/TOCTOU-
  Pre-Delete-Revalidierung, Gruppen-Atomarität — siehe Architektur-Dokument).

**Neu — Backup-vor-Delete** (`services/duplicate/execution.py::
execute_group(backup_fn=…)`, optionaler DI-Parameter wie
`validate_file_within_root`/`build_candidate_from_path`): jede Datei wird
UNMITTELBAR vor `unlink()` nach `--backup-dir` (Default
`<root>/../.library_repair_backups`, identische Konvention zum übrigen
`library_repair`) kopiert; schlägt das Backup fehl, wird **nicht** gelöscht
(`FAILED` statt Delete ohne Sicherungskopie). Ohne `backup_fn` (Aufrufer, die
den Parameter nicht setzen) bleibt das Verhalten exakt wie zuvor — die
frühere, bewusste Architekturentscheidung „kein Rollback-Versprechen"
(Auftrag Abschnitt 17 des Architektur-Dokuments) gilt dort unverändert.
Audit-Log (`/tmp/musicbot_test/duplicate_execution_audit_log.jsonl`) trägt
jetzt zusätzlich `backup_path`.

**Read-only Dry-Run gegen Produktion (2026-09-04, `--path
/mnt/musik_bilder/library`, ohne Code-Änderung — bereits vorher production-
dry-run-fähig):** 388 Dateien gescannt, **2 Duplicate-Gruppen**, **0
auto-resolvable**, beide korrekt `MANUAL_REVIEW`:
- 2Pac „Changes" — Album-Version (2009 Immortal) vs. Single (2011), Δ11,3s
  Laufzeit → vermutlich unterschiedlicher Edit, kein MusicBrainz-Match.
- makko „Nachts wach" — zwei Tracks im selben `2022 - Nachts wach (Remix
  EP)`-Ordner (Track 02 + 04) → `album_context_risk: HIGH`, vermutlich
  Original + Remix, keine echten Duplikate.

Ein echter `--execute`-Produktionslauf ist damit aktuell nicht angezeigt —
die Library enthält keine sicher automatisch auflösbaren Duplikate.

## 6e. Lyrics-Executor — Genius-Suche (Level LYRICS, implementiert)

`--level LYRICS` bzw. `--issue LYRICS_MISSING` / `_EMPTY` / `_INVALID`
(nie im Default-`--apply`; `requires_external=True`,
`requires_approval=True`, `is_destructive=False`):
`apply_fetch_lyrics(lyrics_lookup)`.

Setzt fehlende / leere / Platzhalter-Lyrics als `©lyr`-Tag (Atom-Name
deckungsgleich zu `services/metadata/tag_writer.py`). Bestehende Lyrics
werden NIE ueberschrieben — only-if-better ist hier strikt: ein nicht
leerer `©lyr`-Inhalt gilt als vorhanden und bleibt unangetastet.

### Domain (`services/library_repair/lyrics_repairs.py`, neu)

Reine Funktion `plan_lyrics_write(existing_lyrics, artist, title,
duration_seconds, genius_result)` → Entscheidung, kein I/O:

- Platzhalter-Erkennung: leere Strings, Whitespace, `[Instrumental]`,
  `…`, generische Fueller → gelten als "fehlt" (behebbar).
- Titel-Match: Genius-Titel muss zum Datei-Titel passen — Substring
  ODER >= 60 % Token-Overlap (identische Schwelle wie
  `external_metadata.plan_id_writes()`, §7).
- Duration-Plausibilitaet: `|Genius-Duration − Datei-Duration| <= 10 s`,
  sonst `SKIPPED` (verhindert das Taggen eines Live-/Remix-Textes).
- `title_is_trustworthy()` aus `external_metadata` wird unveraendert
  wiederverwendet — unsauber geparste Titel loesen gar keine
  Genius-Suche aus.
- Rueckgabe: `("SET", {"©lyr": text})` / `(None, None)`.

### Executor (`apply_fetch_lyrics` in `services/library_repair/executor.py`)

Identisches Sicherheitsmodell wie `apply_set_genre()` und
`apply_external_metadata()`:

- `safety_check(path, library_root)`
- Backup ausserhalb der Library (`.library_repair_backups/`, identische
  Konvention)
- Schreiben auf temp-Sibling
- Verifikation: (a) Ziel-Atom `©lyr` = erwarteter Text, (b) Audio-Essenz-
  MD5 byte-identisch, (c) `tags_fingerprint()` zeigt als Diff
  ausschliesslich `©lyr` — strenger als das reine Atom/Audio-Muster
- atomarer `Path.replace()`, Rollback bei Fehler
- Journal: `issue_code = LYRICS_MISSING` (auch fuer die `_EMPTY`/
  `_INVALID`-Varianten), Before/After, SHA-256 + Audio-MD5
  vorher/nachher, Backup-Pfad — identisches Format wie
  `apply_set_genre()`

Bewusste Architektur-Entscheidung — `lyrics_lookup` ist synchron:
der asynchrone Genius-Aufruf passiert im CLI-Layer, nicht im Executor.
Damit laeuft kein `asyncio.run()` im Executor (Event-Loop-Schutz) —
dieselbe Begruendung wie bei der Subprozess-Entscheidung fuer L3
(§7/§12: `EnhancedMetadataProcessor`-Singleton wird nicht aus einem
fremden Thread heraus verwendet). Der Executor bleibt vollstaendig
synchron und event-loop-frei.

### CLI (`scripts/library_repair.py`)

- `--level LYRICS` bzw. `--issue LYRICS_*` waehlt den Executor.
- Der CLI-Layer ruft `GeniusClient` asynchron VORAB ab und baut ein
  Dict `(artist, title) -> Genius-Ergebnis`; dieses wird als synchrone
  `lyrics_lookup`-Callable an `apply_fetch_lyrics()` uebergeben.
- DRY-RUN bleibt Default; `--apply` erforderlich (identisch zum Rest des
  Scripts).
- Kein automatischer Trigger: Lyrics werden ausschliesslich explizit
  ausgeloest — weder der Navidrome-Auto-Scan (§8) noch der Telegram-
  `SAFE_AUTOMATIC`-Flow (§9/§10) rufen dieses Level auf. Der Telegram-
  Pro-Artist-Flow (§12) bietet es ebenfalls nicht an; Zugang nur via
  CLI.

### Models/Planner

- `RepairLevel.LYRICS` neu
- `RepairAction.LYRICS_FETCH` neu
- `LYRICS_MISSING`/`_EMPTY`/`_INVALID`: `NOT_REPAIRABLE` -> `LYRICS`
  (`requires_external=True`, `requires_approval=True`,
  `is_destructive=False`)
- `tests/test_library_repair_planner.py`: Mapping-Test ergaenzt

### Offen / nicht Teil dieses Features

- Kein Lyrics-Editor im Control Center / Metadata-Workspace (die
  fruehere Web-Parity-Bedingung bleibt: manuelle Lyrics-Bearbeitung ist
  weiterhin nicht vorgesehen).
- Kein Telegram-Button, kein automatischer Trigger, kein Hintergrund-
  Batch — ausschliesslich explizit via CLI.


## 7. Level-3 — MusicBrainz-IDs / ISRC nachtragen (implementiert)

`--level EXTERNAL_METADATA` bzw. `--issue META_MB_RECORDING_MISSING` /
`META_MB_RELEASE_MISSING` / `META_ISRC_MISSING` (extern/rate-limited — nie
im Default-`--apply`): `apply_external_metadata(mb_lookup)`.

- Ein Kandidat pro Datei (die 3 Issue-Codes betreffen oft dieselbe Datei).
- `mb_lookup(artist, title)` = `MusicBrainzClient.fetch_metadata()`. Die
  **Eindeutigkeit** des Matches prüft der Client selbst
  (`Config.MUSICBRAINZ_MIN_SIMILARITY` / `MIN_ARTIST_SIMILARITY`, MB-01) —
  kein sicherer Treffer → leeres Ergebnis → `SKIPPED`.
- Zusätzliche Leitplanken in `external_metadata.plan_id_writes()` (rein):
  - **`title_is_trustworthy()`** — unsaubere/geparste Titel (Produzenten-
    Credit, dateinamens-illegale Zeichen, absurde Länge) → gar keine
    externe Suche (der Nutzerwunsch „nur korrekt geparste Dateien").
  - MB-Titel muss zum Datei-Titel passen (Substring oder ≥ 60 % Token-Overlap).
  - Formatvalidierung: MBID muss UUID sein, ISRC dem ISRC-Muster entsprechen.
  - **Nur FEHLENDE** Felder werden ergänzt — vorhandene IDs nie überschrieben.
- Schreibvorgang: Backup → freeform-Atome auf temp-Sibling → Verifikation
  (Atome + Audio-Essenz byte-identisch) → atomarer `replace`, sonst Rollback.
- Atom-Namen deckungsgleich zu `services/metadata/tag_writer.py`.

## 8. Navidrome-Scan-Automation (Phase 3, P1.2, implementiert)

Nach einem `--apply`-Lauf löst `scripts/library_repair.py` automatisch
`NavidromeScanTrigger.run_scan()` aus (`utils/navidrome_scan_trigger.py`,
derselbe Subprozess-Pfad wie der manuelle „🔄 Scan"-Button im
Telegram-Menü) — **aber nur, wenn tatsächlich etwas geändert wurde.**

**Änderungs-Erkennung:** wiederverwendet exakt den bereits vorhandenen,
ungefilterten `tally = Counter(o.status for o in outcomes)`-Wert (Ausgabe
der `N success · M would-change · ...`-Zeile) — `tally.get("SUCCESS", 0) > 0`.
Keine neue/eigene Definition von „es gab eine Änderung"; `DRY_RUN` zählt
nicht als Änderung, ein Lauf ohne ausführbare Kandidaten (`"Keine
ausfuehrbaren Reparaturen..."`) erreicht diesen Codepfad gar nicht erst.

**Steuerung:**
- `--dry-run` (mit oder ohne `--apply`): nie ein Scan.
- `--no-navidrome-scan`: unterdrückt den Auto-Scan explizit, auch bei
  echten `SUCCESS`-Outcomes (z. B. für Testläufe gegen eine isolierte
  Test-Library ohne Seiteneffekt auf die echte Navidrome-Instanz).
- Ein fehlschlagender/nicht konfigurierter Scanversuch wird geloggt und
  ausgegeben, ändert aber **nie** den Exit-Code des Repair-Laufs — der
  Repair-Erfolg selbst ist davon unabhängig.

`--allow-delete` (Duplicate-Auflösung, §6d) ist ein eigener, unabhängiger
CLI-Pfad und **nicht** an diese Automatik angeschlossen.

## 9. MusicBot Doctor — Telegram-Integration (Phase 3, P1.3, implementiert)

Macht Health-Scan (`docs/LIBRARY_HEALTH.md`) und den `SAFE_AUTOMATIC`-Level
dieses Dokuments über einen Admin-only Telegram-Menüpunkt
(„🩺 MusicBot Doctor" unter „⚙️ Administration") nutzbar, statt nur per CLI.

```text
handlers/library_doctor_handler.py       Telegram-Handler (Admin-Gating,
                                          Nachrichten-Formatierung)
services/library_repair/doctor_runner.py reine Subprozess-Orchestrierung
                                          (kein Telegram-Import)
```

Ruft `scripts/library_health_check.py` bzw. `scripts/library_repair.py
--level SAFE_AUTOMATIC --apply` ausschließlich als eigenständige
Subprozesse auf (`asyncio.create_subprocess_exec`) — importiert sie nie,
dasselbe Prinzip wie der fruehere, in CC-LIB-FINAL entfernte
Reprocessing-Subprozess-Aufruf. Jeder Lauf läuft als
Hintergrund-Task (`asyncio.create_task`), damit ein mehrminütiger Scan
nicht die gesamte Telegram-Application blockiert (die läuft ohne
`concurrent_updates=True`).

**Ablauf:** Scan-Button → Health-Zusammenfassung (Tracks/Albums/Artists/
Health-Score/häufigste Issues) + „🔧 SAFE_AUTOMATIC anwenden"-Button →
Bestätigung → Apply-Lauf → Ergebnis.

Die Zusammenfassung trennt Issues nach Score-Relevanz statt sie als rohe
Issue-Codes aufzulisten: ein „⚠️ Wirkt sich auf den Score aus"-Block
(WARNING/ERROR/CRITICAL) und ein separater „ℹ️ Nur Beobachtung, kein
Mangel"-Block (INFO — beeinflusst den Score laut `LIBRARY_HEALTH.md` §4
nicht). Labels kommen aus der Beschreibung in
`services/library_health/issues.py::REGISTRY` (Single Source of Truth,
dieselbe Quelle wie der Health-Score selbst), gekürzt auf den ersten
Satz/110 Zeichen für die Chat-Anzeige (`_short_issue_label()`), plus
Prozentanteil an der Library bei datei-bezogenen Codes.

**Bewusst nur `SAFE_AUTOMATIC` über diesen Weg erreichbar** — alle
externen/destruktiven Level (`COVER`/`EXTERNAL_METADATA`/
`LOUDNESS`/`DUPLICATE`) sind über diesen Weg nicht erreichbar, exakt
dieselbe Grenze wie beim Default-`--apply` auf der Kommandozeile (§3).
Profitiert automatisch von der Navidrome-Auto-Scan-Automatik aus §8, da
beide denselben `scripts/library_repair.py`-Subprozess aufrufen.

**Berechtigung:** Admin-Level (`Config.OWNER_USER_ID`/`ADMIN_USER_IDS`),
eigener Check sowohl im Handler als auch im Callback-Dispatcher
(Defense-in-Depth gegen manuell konstruierte `callback_data`, SEC-003-Muster).

**DRY-RUN gegen Produktion (`--artist 01099`):** 6 would-change (Recording-/
Release-ID für die Weihnachtslied-Singles), 10 `SKIPPED` (MB kein sicherer
Match für die Album-Tracks). Kein Raten.

**Report-Persistenz (Phase 3, Doctor-Report-Persistence, implementiert):**
`doctor_runner.py::run_health_scan()` übergibt dem Subprozess denselben
`--json`-Pfad, den auch die CLI selbst standardmäßig verwendet und den
`handlers/mugge_statistik_handler.py::handle_library_overview()` bereits
liest: `Config.DATA_DIR / "library_health_report.json"`. Kein zweiter
Report-Mechanismus — Telegram bekommt weiterhin nur die gekürzte
Zusammenfassung, die vollständige JSON-Datei bleibt danach unter diesem
Pfad für Statistics-Ansicht/forensische Auswertung erhalten (vorher wurde
sie in ein sich selbst löschendes Temp-Verzeichnis geschrieben und ging
nach jedem Lauf verloren). Der gesamte Ablauf (START → SCAN → REPORT →
SAVE → SUMMARY) wird unter dem Log-Präfix `🏥 [DOCTOR]` in `bot.log`
protokolliert — u. a. „Health-Scan gestartet", „Health-Scan abgeschlossen",
„Report gespeichert: <Pfad>", „Score: X | Files: Y | Issues: Z". Bei einem
Fehler (Exit-Code ≠ 0, Timeout, fehlende/kaputte JSON-Datei) wird
ausschließlich der jeweilige Fehler geloggt, nie eine der Erfolgsmeldungen.

---

## 10. Repair MusicBot — Telegram-Integration (implementiert)

**Abgrenzung der drei Verantwortlichkeiten** (bewusst getrennt gehalten,
siehe auch `docs/LIBRARY_HEALTH.md` §1a):

```text
Library Health           = erkennt und bewertet Probleme
                            (Detect → Analyze → Score → Report → Findings)
Library Health Review    = beurteilt Findings
                            (OPEN → RESOLVED / FALSE_POSITIVE, nie Repair)
Repair MusicBot           = führt zulässige Reparaturen aus
                            (Plan → Preview → Confirm → Execute → Verify → Resolve)
```

`services/library_repair/repair_service.py` orchestriert dabei
ausschließlich BEREITS BESTEHENDE Komponenten — keine zweite Repair-
Engine, kein zweiter Safety-/Rollback-Mechanismus:

```text
Findings (services/library_health/findings.py, nur OPEN)
   ↓
plan_repairs() / filter_plan()      (services/library_repair/planner.py,
                                      unverändert)
   ↓
Repair Plan → SAFE_AUTOMATIC-Kandidaten (get_safe_automatic_candidates())
   ↓
Preview (build_preview(), rein lesend)
   ↓
[Telegram: explizite Bestätigung "JA, REPARIEREN"]
   ↓
run_safe_automatic_repair()          (services/library_repair/doctor_runner.py,
                                       identischer Subprozess-Pfad wie
                                       MusicBot Doctor §9 - apply_level1 +
                                       apply_level1_rename, Backup +
                                       Verification + Rollback bereits
                                       darin enthalten)
   ↓
Verification: erneuter run_health_scan()
   ↓
Finding → RESOLVED   NUR für tatsächlich nicht mehr erkannte Findings
                      (niemals automatisch FALSE_POSITIVE)
   ↓
Repair History (library_repair_runs.json + bestehendes Journal)
```

**Sicherheitsgrenze, erweitert seit ARCH-033:** ohne Vorschau-Umweg
direkt ausführbar bleibt nur `SAFE_AUTOMATIC` (verlustfrei, kein
Netzwerk, kein Re-Encode). `EXTERNAL_METADATA` (L3) ist seit ARCH-033
zusätzlich über Telegram erreichbar, aber ausschließlich pro Artist mit
eigener Vorschau und
eigener Bestätigung (siehe §12) — nie als globaler Batch wie
SAFE_AUTOMATIC. `COVER`/`LOUDNESS`/`DUPLICATE` werden im Plan/in den
Reparaturvorschlägen weiterhin nur angezeigt (🟡 REVIEW, zur
Transparenz) und sind in Telegram nicht ausführbar (`COVER` für die vier
`ARTWORK_*`-Codes ist im Control Center verfügbar, siehe §5a). Repair MusicBot ist keine Ausweitung
der ursprünglichen SAFE_AUTOMATIC-only-Grenze auf beliebige Level,
sondern eine gezielt erweiterte, aber weiterhin klar begrenzte
Oberfläche für bereits etablierte Ausführungspfade.

**Stale-Plan-Schutz:** `execute_safe_automatic_repair()` baut IMMER
unmittelbar vor der Ausführung einen komplett frischen Plan (neuer
Health-Scan) — ein an anderer Stelle (z. B. in der Preview) zuvor
erzeugter Plan wird nie wiederverwendet und kann daher strukturell nicht
veraltet sein.

**Concurrency-Schutz:** eine atomare Lock-Datei
(`<DATA_DIR>/library_repair.lock`, `O_CREAT|O_EXCL`) verhindert, dass ein
zweiter Telegram-Tap oder ein parallel von der Kommandozeile gestarteter
`scripts/library_repair.py --apply`-Lauf gleichzeitig dieselbe Library
verändert — zuvor gab es dafür keinen Schutz.

**Repair History:** das bestehende Journal
(`<DATA_DIR>/library_repair_journal.jsonl`, siehe §5) bleibt die einzige
Quelle für Datei-Fakten. Da es keine Lauf-Gruppierung kennt (welche
Einträge zu einem Telegram-Tap gehören), ergänzt ein kleiner
Zusatzindex (`<DATA_DIR>/library_repair_runs.json`) genau diese fehlende
Gruppierung per Byte-Offset-Fenster in das Journal — ohne dessen Inhalt
zu duplizieren. Repair-Statistiken werden ausschließlich aus diesem
Index berechnet (keine hartkodierten Werte).

**Navigation:** `Hauptmenü → Administration → Bibliothek & Navidrome →
🛠️ Repair MusicBot` — Startseite (Reparaturen analysieren, Offene
Reparaturen, Reparaturvorschläge, Reparaturhistorie, Repair-Statistik),
danach Reparaturvorschläge → Preview → explizite Bestätigung → Ausführung
→ Ergebnis. Öffnen des Menüs oder der Reparaturvorschläge startet
niemals automatisch eine Reparatur. Berechtigung (Admin) wird am
tatsächlichen Ausführungs-Handler erneut geprüft, nicht nur beim
Navigieren.

**Tests:**

| Datei | Deckt ab |
|---|---|
| `tests/test_repair_service.py` | Plan-Filterung auf OPEN-Findings, SAFE_AUTOMATIC-Auswahl, read-only Preview, Concurrency-Lock, Execute (SUCCESS/FAILED/SKIPPED), Verification-gate für RESOLVED, niemals FALSE_POSITIVE, stale-Plan-Schutz, Journal-Fenster-Lesen, History/Statistik, Unicode |
| `tests/test_repair_musicbot_handler.py` | Telegram-Repair-Handler (Start/Analyze/Proposals/Preview/Confirm/Execute/History/Statistik), Berechtigungs-Re-Check bei Execute, kein Auto-Start |
| `tests/test_rich_menu_repair.py` | Menüpunkt-Registrierung + Admin-Gating/Dispatch-Ebene für `repair:*` |
| `tests/test_repair_integration.py` | Vollständiger End-to-End-Fluss (Scan → Finding → Plan → Preview → Executor → Verification → Resolve → Re-Scan) mit dem echten `apply_level1()`-Executor gegen eine isolierte Test-Library |
| `tests/test_review_repair_readonly_safety.py` | Repair-Preview gegen eine isolierte Test-Library, SHA-256-Vergleich vorher==nachher |

---

## 11. Library-Maintenance-Actions (ARCH-032, implementiert)

**Zweite, eigenständige Flow-Kategorie neben dem Finding-getriebenen
Repair-Flow (§10) — bewusst NICHT Health-Finding-getrieben (ADR-0001):**

```text
Finding Repair (§10)                Library-Maintenance-Actions (§11)
    Health-Scan                         Artist wählen
       ↓                                    ↓
    Findings                            Aktion wählen
       ↓                                    ↓
    Plan → Preview → Confirm            Preview (dry_run=True, derselbe
       ↓                                Executor-Pfad wie Execute)
    Executor → Verification                 ↓
       ↓                                Confirm
    Finding RESOLVED                        ↓
                                         Executor → Ergebnis
                                         (KEIN Finding, KEIN Re-Scan)
```

Drei Aktionen, jede löst eines der drei ehemals eigenständigen
Wartungsskripte ab (Commit `6037abf`, entfernt in ARCH-032):

| Aktion | ersetzt | Was passiert |
|---|---|---|
| `artist-casing` | `scripts/fix_artist_casing.py` | ©ART/ARTISTS-Casing gegen `mapping/artist_overrides.json`/`case_preserve.yaml` normalisieren (reine Casing-Mappings, keine Namens-Erweiterung) |
| `legacy-genre-cleanup` | `scripts/remove_legacy_genre_atom.py` | Legacy-Freeform-Atom `----:com.apple.iTunes:GENRE` entfernen, NUR wenn `©gen` bereits vorhanden ist |
| `set-genre` | `scripts/set_genre.py` | `©gen` setzen (manuell oder aus `mapping/artist_genre.yaml`), entfernt Legacy-Atom als Nebeneffekt |

**Warum kein Health-Finding:** alle drei Aktionen sind gezielte
Nutzeraktionen, keine Reparatur eines vom Health-Scanner erkannten
Defekts — `services/library_health/` (P0, read-only) bleibt vollständig
unangetastet, kein neuer Issue-Code (ARCH-031 B.1, siehe
`docs/adr/0001-library-maintenance-actions-not-finding-driven.md`).

### 11.1 Architektur

```text
services/library_repair/
    artist.py               Domain (rein): load_casing_map(), normalize_values()
    genre.py                Domain (rein): genre_from_mapping(),
                             normalize_genre_input(), decide_legacy_genre_removal()
    executor.py              + apply_artist_casing() / apply_legacy_genre_cleanup() /
                             apply_set_genre() / tags_fingerprint() — nutzt
                             dieselbe Safety-/Backup-/Verify-Infrastruktur
                             wie apply_level1() (safety_check, _sha256,
                             _audio_essence_md5, _read_atoms/_write_atoms/
                             _delete_atoms)
    run_tracking.py         Lock/Journal-Fenster/Run-Index/History/
                             Statistik — GETEILT mit dem Finding-Flow
                             (ADR-0004), EIN Journal/Lock für beide Flows
    maintenance_service.py  Orchestrierung: preview_*()/execute_*()
    library_artists.py      list_library_artist_dirs()/resolve_artist_by_index()
                             — index-basierte Artist-Auswahl (ARCH-031 B.8)

handlers/
    library_maintenance_handler.py  Telegram ("🧹 Library-Wartung"),
                                     Callback-Präfix libmaint: (bewusst
                                     NICHT maint: — bereits durch den
                                     Bot-Wartungsmodus belegt)

scripts/
    library_repair.py       + --maintenance-action {artist-casing,
                             legacy-genre-cleanup,set-genre} — zentraler
                             CLI-Einstiegspunkt statt drei separater Scripts
```

**Containment (CC-AC-6, 2026-09-21):** `maintenance_service.py::
_resolve_within(base_path, candidate, *, must_exist=True)` ist der
gemeinsame Helper für alle Control-Center-Endpunkte dieses Abschnitts —
positive `Path.resolve()`-Containment-Prüfung statt Blacklist, liefert
`None` statt zu werfen. `artist_targets()`/`album_targets()` nutzen ihn
zur Auflösung von `artist`/`album`; `title-edit`s `rel_path` (root-
relativ, wie `artist_targets()`s Rückgabeformat) wird zusätzlich über
`_title_edit_targets()` gegen das aufgelöste Artist-Verzeichnis
geprüft, damit ein fremder Artist-Präfix nicht akzeptiert wird. Bei
Verletzung jeweils leere Zielmenge, siehe `docs/FINDINGS_INDEX.md`
(vormals P1, jetzt CLOSED).

**Verifikation:** `tags_fingerprint()` (SHA-256 über alle Nicht-Ziel-Atome)
beweist zusätzlich zu Ziel-Atom-Werten und Audio-Essenz-MD5, dass NUR die
beabsichtigten Atome verändert wurden — strenger als das bisherige
L1-Muster. Bewusst NICHT rückwirkend auf `apply_level1()` angewendet
(Regressionsrisiko, ARCH-031 Follow-up).

### 11.2 CLI

```bash
python scripts/library_repair.py --maintenance-action artist-casing --artist X [--apply]
python scripts/library_repair.py --maintenance-action legacy-genre-cleanup --artist X [--apply]
python scripts/library_repair.py --maintenance-action set-genre --artist X --genre "A; B" [--apply]
python scripts/library_repair.py --maintenance-action set-genre --artist X --from-mapping [--apply]
python scripts/library_repair.py --maintenance-action set-genre --artist X --from-mapping \
    --only-if-missing --apply
python scripts/library_repair.py --maintenance-action artist-casing --all [--apply]   # ganze Library
python scripts/library_repair.py --maintenance-action artist-casing --path <Datei/Verzeichnis>
```

Dry-Run ist Standard (identisch zum Rest dieses Scripts), `--apply`
erforderlich für echtes Schreiben. `--update-manual-mapping` (nur mit
`set-genre --artist --genre`) trägt den Wert zusätzlich in
`mapping/artist_genre.yaml` ein — bleibt CLI-only, kein Telegram-Trigger
(ARCH-031 A.4). `--path`/`--all`/`--update-manual-mapping`/
`--only-if-missing` sind CLI-only, `--artist` funktioniert CLI + Telegram.

**Breaking Change:** die drei alten Scripts existieren nicht mehr:

```text
scripts/fix_artist_casing.py --artist X
    → scripts/library_repair.py --maintenance-action artist-casing --artist X

scripts/remove_legacy_genre_atom.py --artist X
    → scripts/library_repair.py --maintenance-action legacy-genre-cleanup --artist X

scripts/set_genre.py --artist X --genre "Y"
    → scripts/library_repair.py --maintenance-action set-genre --artist X --genre "Y"
```

Repository-weites Removal-Audit (ARCH-032) fand keine funktionalen
Aufrufer (kein CI/Cron/Shell-Skript) — kein dokumentierter
Produktionslauf der drei Scripts existierte (ARCH-031 E).

### 11.3 Telegram

`Hauptmenü → Administration → Bibliothek & Navidrome → 🧹 Library-Wartung`:

```text
Artist wählen (index-basierter Picker, ARCH-031 B.8-Muster)
   ↓
Aktion wählen (🎤 Artist Casing / 🧹 Legacy Genre / 🎼 Genre setzen)
   ↓
Preview (read-only, ruft denselben Executor-Pfad mit dry_run=True auf)
   ↓
explizite Bestätigung ("✅ JA, AUSFÜHREN")
   ↓
Execute (Lock-Status vorab geprüft, Doppelklick-Schutz) → Ergebnis
```

`set-genre` erreicht man aus der Aktions-Auswahl über den Zwischenschritt
„🎭 Genre-Verwaltung" (`libmaint:genremenu:<idx>`) — dort inzwischen
sowohl mit Mapping- als auch mit manueller Freitext-Eingabe nutzbar
(siehe §14, Library Genre Management v2, löst die hier ursprünglich
dokumentierte `--from-mapping`-only-Einschränkung ab). Öffnen des
Menüs/der Artist-Liste/der Aktions-Auswahl startet niemals automatisch
eine Aktion. Berechtigung (Admin) wird am tatsächlichen
Ausführungs-Handler erneut geprüft (Defense-in-Depth, identisches
Muster wie `repair:`/`doctor:`/`review:`).

**Gemeinsame Infrastruktur mit dem Finding-Flow (ADR-0004):** ein
gemeinsamer Lock (`library_repair.lock`), ein gemeinsames Journal
(`library_repair_journal.jsonl`), ein gemeinsamer Run-Index
(`library_repair_runs.json`, Run-Records tragen `"kind":
"repair"|"maintenance"`) — ein Maintenance-Lauf und ein Finding-Repair-
Lauf können sich nicht überlappen.

**Tests:**

| Datei | Deckt ab |
|---|---|
| `tests/test_library_repair_artist.py` / `_genre.py` | Domain-Funktionen (rein), Cross-Consistency-Test genre.py vs. GenreMapper |
| `tests/test_library_repair_executor.py` (Maintenance-Klassen) | Safety/Backup/Rollback/Audio-Essenz/Target-Non-Target für alle drei `apply_*()`, `tags_fingerprint()` |
| `tests/test_library_repair_run_tracking.py` | Extraktions-Regressionstest (Lock/Journal-Fenster/Run-Index/Statistik/`kind`-Feld) |
| `tests/test_library_repair_maintenance_service.py` | Preview read-only, Execute, Partial Success, Lock-Sharing mit Repair-Flow |
| `tests/test_library_repair_library_artists.py` | Artist-Listing, Index-Auflösung, Anti-Injection |
| `tests/test_library_repair_cli_maintenance.py` | CLI `--maintenance-action` End-to-End gegen isolierte Test-Library |
| `tests/test_library_maintenance_handler.py` | Telegram-Handler (Start/Artist-Liste/Aktions-Auswahl/Preview/Confirm/Execute), kein Auto-Start, Doppelklick-Schutz |
| `tests/test_rich_menu_library_maintenance.py` | Menüpunkt-Registrierung + Admin-Gating/Dispatch-Ebene für `libmaint:*` |

### 11.4 Offene Follow-ups (ARCH-031, bewusst nicht Teil von ARCH-032)

Drei der vier ursprünglich hier gelisteten Punkte sind mit Library Genre
Management v2 (§14, Chat-Charakterisierung 2026-09-15) geschlossen:

- ~~`GENRE_EMPTY`/`META_GENRE_MISSING` künftig über den leichteren
  `set-genre --from-mapping`-Pfad statt voller `METADATA_REPROCESSING`?~~
  **CLOSED (§14, damals):** Planner-Routing selbst blieb zum
  Entscheidungszeitpunkt bewusst unverändert (`METADATA_REPROCESSING`,
  seit CC-LIB-FINAL `MANUAL_REVIEW`) — zusätzlich dazu fand der neue
  Telegram-Einstieg „🧹 Fehlende Genres" (`libmaint:missing`) betroffene
  Artists read-only über den bestehenden Health-Scan/Planner und führt
  in den leichteren `set-genre`-Flow (§14.1), ohne den Finding-Status
  selbst zu berühren.
- `tags_fingerprint()` rückwirkend auch für `apply_level1()`? **weiterhin
  DEFERRED** — Regressionsrisiko gegen 55 bestehende Executor-Tests,
  bewusst nicht Teil von Library Genre Management v2.
- ~~`--update-manual-mapping` als künftige, review-pflichtige
  Telegram-Admin-Funktion?~~ **CLOSED (§14):** Kernlogik nach
  `services/library_repair/genre.py::save_manual_genre_mapping()`
  extrahiert (CLI-Wrapper bleibt verhaltensgleich), im Telegram-`gs:*`-
  Flow als „Mapping speichern?"-Schritt nach expliziter Preview/
  Bestätigung nutzbar — kein direkter Dateisystemzugriff aus dem
  Handler (CLAUDE.md §4).
- ~~`--only-if-missing` als Telegram-Option?~~ **CLOSED (§14):** als
  Modus-Wahl im `gs:*`-Flow (`libmaint:gs:mode:onlymissing`), im
  „Fehlende Genres"-Flow als empfohlener Default markiert.

---

## 12. Telegram Level-3-Reparatur (Pro-Artist, ARCH-033, implementiert)

> **CC-LIB-FINAL (2026-09-27):** dieser Abschnitt beschrieb urspruenglich
> Level 2 UND Level 3 gemeinsam (`l23rep:*`-Callback-Praefix, historisch
> beibehalten). Level 2 (`METADATA_REPROCESSING`) ist entfernt (§6a) —
> `execute_level2_repair()`/`run_level2_repair()` existieren nicht mehr,
> der Telegram-Flow bietet pro Artist ausschliesslich noch L3 an. Die
> ausfuehrliche L2-spezifische Beschreibung (Subprozess-Begruendung,
> `requested_issue`-Nebeneffekte, Auto-Learn-Hinweis) bleibt in der
> Git-Historie dieser Datei nachvollziehbar.

**Erweitert §10 (Repair MusicBot) um ein weiteres, tatsächlich
ausführbares Level** — bewusst NICHT als globale Batch-Aktion wie
SAFE_AUTOMATIC, sondern ausschließlich pro Artist mit eigener Vorschau
und eigener Bestätigung (`docs/adr/0003-telegram-level2-level3-per-artist-confirmation.md`):

```text
Findings (wie §10, nur OPEN)
   ↓
plan_repairs() / group_candidates_by_artist()   (services/library_repair/planner.py)
   ↓
Artist-Liste (L3-Kandidatenzahl je Artist, index-basiert, paginiert,
              pro Telegram-Session gecacht — kein Health-Scan bei jedem
              Button-Tap)
   ↓
Artist wählen → L3 (einziges verbleibendes Level je Kandidatenzahl)
   ↓
Preview (read-only, filter_plan(artist=, level=) + build_preview(),
         Warnhinweis: MusicBrainz-Aufruf, Netzwerk-/Rate-Limit-Fehler
         je Datei sichtbar statt still übersprungen)
   ↓
[Telegram: explizite Bestätigung "✅ Jetzt ausführen"]
   ↓
execute_level3_repair()   (services/library_repair/repair_service.py)
   ↓
run_level3_repair()       (services/library_repair/doctor_runner.py, Subprozess:
                           scripts/library_repair.py --artist X --level
                           EXTERNAL_METADATA --apply)
   ↓
Verification: erneuter run_health_scan() (nur wenn mind. 1 Erfolg)
   ↓
Finding → RESOLVED   NUR für tatsächlich nicht mehr erkannte Findings
   ↓
Repair History (dasselbe library_repair_runs.json wie §10/§11, "kind": "repair")
```

**Bewusste Abweichung von der ursprünglichen Implementierungsvorgabe
(Subprozess statt in-process, nutzerbestätigt):** der ursprüngliche
Auftrag sah vor, `apply_external_metadata()` in-process über
`asyncio.to_thread()` aufzurufen. `EnhancedMetadataProcessor`
(`SingletonMixin`) wird jedoch bereits beim Bot-Start
(`handlers/menu/rich_menu_handler.py`) für die Live-Download-Pipeline
konstruiert — ein `asyncio.to_thread()`-Aufruf hätte denselben Singleton
gleichzeitig aus einem separaten OS-Thread heraus verwendet, während der
Event-Loop des Bots (potenziell während eines laufenden Downloads durch
dieselbe Instanz) weiterläuft. `execute_level3_repair()` läuft deshalb
identisch zu `execute_safe_automatic_repair()` als Subprozess
(`doctor_runner.run_level3_repair()`) — `apply_external_metadata()`
selbst bleibt dabei unverändert.

**Bewusst NIE global:** anders als bei SAFE_AUTOMATIC gibt es für L3
keinen "alle Artists auf einmal"-Button — jede Ausführung ist an genau
einen zuvor über den Index-Picker gewählten Artist gebunden (ADR-0003).

**Navigation:** `🛠️ Repair MusicBot → Reparaturvorschläge` zeigt einen
zusätzlichen Button „🛠️ L3-Reparaturen (nach Artist)“, sobald der
aktuelle Plan L3-Kandidaten enthält (zusätzlich zum bestehenden
SAFE-Preview-Button, nicht anstelle). Callback-Präfix `l23rep:` — der
Name ist historisch (vor CC-LIB-FINAL gab es L2 UND L3), lebt weiterhin
auf demselben `RepairMusicBotHandler` wie `repair:*` (kein eigener
Handler, da L3 wie SAFE_AUTOMATIC Findings-getrieben ist, ADR-0001).
Öffnen des Menüs, der Artist-Liste oder der Aktions-Auswahl startet
niemals automatisch eine Reparatur. Berechtigung (Admin) wird am
tatsächlichen Ausführungs-Handler erneut geprüft.

**COVER/LOUDNESS/DUPLICATE sind nicht Teil dieses Telegram-Flows** (COVER
läuft separat im Control Center, §5a; LOUDNESS/DUPLICATE bleiben CLI-only) — ARCH-033 deckt
ausdrücklich nur L2/L3 ab (Scope-Option A), L2 ist seit CC-LIB-FINAL
entfernt. Ein Erweiterungspunkt für künftige, eigene ARCH-Phasen
(ARCH-034/035) ist in `handlers/repair_musicbot_handler.py` neben den
`_L23REP_*`-Dicts dokumentiert (Phase 4, reine Vorbereitung, kein
aktiver Code).

Level `LYRICS` (§6e) ist bewusst **nicht** Teil dieses Telegram-Flows —
es bleibt CLI-only, bis eine eigene Entscheidung über einen Pro-Artist-
Lyrics-Schritt getroffen wird (kein automatischer Trigger, kein globaler
Batch). Die `l23rep:`-Callbacks decken weiterhin ausschließlich L3 ab.

**Ergebnis-Zusammenfassung (`_format_l23_result()`, Fix ARCH-033-F1,
2026-09-21):** `LevelRepairResult` trägt neben `affected_files` (ALLE
Journal-Einträge mit `file`-Feld — auch nur berührte, nicht zwingend
geänderte Dateien, unverändert seit ARCH-033, weiterer Konsument
`control_center/routers/jobs.py`) additiv `changed_files` — nur Dateien,
die tatsächlich auf die Platte geschrieben wurden: Status `SUCCESS`/
`UNRESOLVED` **oder** jeder andere Status mit
`sha256_before != sha256_after` (defensiver Vergleich, urspruenglich fuer
einen L2-Randfall eingefuehrt — `apply_external_metadata()` kennt einen
`SKIPPED`-mit-Aenderung-Fall selbst nicht, `SKIPPED` schreibt dort nie).
Die Telegram-Anzeige nutzt `changed_files` für „Geänderte Dateien" sowie
eine vierte Summary-Zeile „Überprüfen: {unresolved}" (nur wenn > 0); die
Emoji-/Header-Logik ist eine flache Priorität
`failed → unresolved → success → skipped → leer`
(❌/🟠/✅/🟡/⚪, `failed > 0` dominiert immer). Ein Subprozess-Absturz vor
dem ersten Journal-Write (Exit-Code ≠ 0, keine Journal-Einträge) wird
seitdem ebenfalls als Fehler erkannt statt als leerer Lauf angezeigt.

**Einheitliche Ergebnissemantik (Findings #4/#5/#6, 2026-09-27):** Seit
diesem Fix gilt dieselbe Semantik für SAFE_AUTOMATIC (§9/§10) und L3 in
allen Schichten; die Einzelhelfer liegen in
`services/library_repair/repair_service.py` und werden von
`execute_safe_automatic_repair()` UND `_execute_level_repair()` geteilt:

- `_changed_files(entries)` — „geändert" (Definition oben; `UNRESOLVED`
  zählt mit, weil die Datei geschrieben wurde — identisch zu
  `scripts/library_repair.py::wrote_to_disk` für den Navidrome-Scan).
  `affected_files` bleibt als „berührt" erhalten, ist aber in keiner
  Anzeige mehr die „geändert"-Quelle. `RepairRunResult` trägt jetzt
  ebenfalls `changed_files`, beide Result-Typen zusätzlich `exit_code`;
  der Run-Record enthält additiv `changed_files`.
- `_process_error_message()` — Absturz vor dem ersten Journal-Write
  (Exit-Code ≠ 0, keine Einträge) → Fehler, jetzt auch für SAFE_AUTOMATIC
  (vorher still `SKIPPED`).
- `_overall_status()` — Prozess-Exit-Code + Journal-Einträge
  (+ Per-Eintrag-Verifikation, die sich bereits als `UNRESOLVED`
  niederschlägt) ergeben den Gesamtstatus:

| Gesamtstatus | Bedingung |
|---|---|
| `FAILED` | Timeout/Start-/Absturzfehler; ODER nur `FAILED` ohne `SUCCESS`; ODER Exit-Code ≠ 0 ohne geschriebene Datei |
| `UNRESOLVED` (neu als Run-Status, `run_tracking.STATUS_UNRESOLVED`) | Exit-Code ≠ 0 trotz geschriebener Einträge (`scripts/library_repair.py` liefert 1 bei Verification-Regression — neue/gestiegene Issue-Codes — oder bei Abbruch mitten im Lauf); ODER nur `UNRESOLVED`-Einträge ohne `SUCCESS` |
| `SUCCESS` | ≥ 1 `SUCCESS` bei Exit-Code 0 (einzelne `FAILED`/`UNRESOLVED`/`SKIPPED` bleiben als Partial-Success in den Zählern sichtbar) |
| `SKIPPED` | nichts geschrieben, nichts fehlgeschlagen |

Ein vorhandenes Journal bedeutet damit nicht mehr automatisch Erfolg
(Finding #5). Präsentation: Telegram (`_format_result()` und
`_format_l23_result()` über den gemeinsamen `_result_headline()`, plus
Exit-Code-Hinweis via `_exit_code_warning()`), Control-Center-Job-Ergebnis
(`_run_level_repair_job()`: zusätzlich `unresolved`, `changed_files`,
`exit_code`; `UNRESOLVED`/`SKIPPED` = Job `SUCCEEDED`, nur `FAILED` = Job
`FAILED`) und UI (`health.js`/`library_artist_detail.html`:
`_repairOutcomeText()`/`_repairCountsText()`, gelber `dot-warn` statt
grünem Punkt für nicht-`SUCCESS`; Repair-History-Badge `status-warn` für
`UNRESOLVED`/`SKIPPED` statt rot) leiten Emoji/Text aus denselben
Rohdaten ab. Der CC-Job `repair_safe_automatic` nutzt weiterhin direkt
`doctor_runner.run_safe_automatic_repair()` ohne Zähler (Exit-Code ≠ 0 →
Job `FAILED`) — unverändert. Offene Nachfolge: die aggregierte
Repair-Statistik (`compute_repair_statistics()`) weist `UNRESOLVED` nicht
separat aus (`docs/FINDINGS_INDEX.md`).

**Tests:**

| Datei | Deckt ab |
|---|---|
| `tests/test_library_repair_planner.py` | `group_candidates_by_artist()` — L3 gezählt, andere Level ignoriert (auch die frueheren L2-Codes, seit CC-LIB-FINAL MANUAL_REVIEW), Sortierung (Gesamtzahl absteigend, dann alphabetisch), Determinismus, Pfad-Präfix-Fallback |
| `tests/test_doctor_runner.py` | `run_level3_repair()` — Subprozess-Aufruf, Timeout, Fehlerfälle; `run_level2_repair` existiert nicht mehr (Regressionstest) |
| `tests/test_repair_service_level23.py` | `execute_level3_repair()` — Stale-Plan-Schutz, Verification-Gate, Lock-Sharing mit §10/§11, Run-Record `kind: "repair"`, `changed_files` vs. `affected_files`, Absturz ohne Journal-Einträge; `execute_level2_repair` existiert nicht mehr (Regressionstest) |
| `tests/test_repair_result_semantics.py` | Findings #4/#5/#6 — Fälle A–F (`_overall_status()`, `_changed_files()`, echte Orchestrierung SAFE_AUTOMATIC + L3, Telegram `_format_result()`/`_format_l23_result()` gleiche Emoji-Semantik, CC-Job-Ergebnis, `health.js`/`library_artist_detail.html` per node real ausgeführt) |
| `tests/test_repair_handler_level23.py` | Telegram-Sub-Flow (Start/Artist-Liste inkl. Pagination-Cache/Aktions-Auswahl/Preview/Confirm/Execute), Admin-Re-Check je Schritt, Index-basierte Artist-Auswahl (kein Rohname in `callback_data`), kein Auto-Start, Lock-Konflikt-Anzeige, Teilerfolg-Anzeige, `_format_l23_result()`-Summary-Zeilen/Emoji-Priorität, kein L2-Ausführungspfad mehr |

---

## 13. Duplikat-Check — höher-bitratige Duplikate (Chat-Charakterisierung 2026-09-15)

**Herkunft der Idee:** Nutzer-Vorschlag „wenn `DuplicateDetector` ein
höher-bitratiges Duplikat findet, automatisch das schlechtere ersetzen
statt nur zu melden". Im Chat bewusst auf **Erkennung + Vorschlag, KEINE
automatische Ausführung** reduziert — „automatisch ersetzen" hätte als
einzige vollautomatische, destruktive Library-Mutation im gesamten
Projekt die überall sonst etablierte Sicherheitsphilosophie durchbrochen
(jede andere Mutation: Plan → Preview → explizite Bestätigung → Execute,
nie automatisch). Zusätzlicher Befund während der Charakterisierung:
`DuplicateDetector` (`services/duplicate/detector.py`, Live-Download-
Dublettenprüfung) hat **kein** Bitrate-/Qualitäts-Feld — die bereits
bestehende, tatsächlich bitrate-vergleichende Engine ist eine völlig
andere, bereits vorhandene Komponente:
`scripts/resolve_duplicates.py`/`services/duplicate/{classification,
resolution,execution}.py`
(`docs/MusicBot_DUPLICATE_RESOLUTION_ARCHITECTURE.md`) — inkl. eigenem
Safety-Gate (Dauer-/MusicBrainz-/ISRC-Konsistenz, Album-Context-Risiko).
Diese Phase baut **keine neue Erkennung**, sondern macht die bereits
gehärtete Engine über Telegram sichtbar.

### 13.1 Umfang

Nur **read-only Dry-Run-Scan pro Artist** über Telegram
(`services/library_repair/duplicate_runner.py::run_duplicate_scan()` →
Subprozess `scripts/resolve_duplicates.py --path <Config.LIBRARY_DIR>/<Artist>`,
kein `--execute`). Zeigt pro gefundener Duplikat-Gruppe: welche Version
behalten werden sollte (`keep`) und welche als Lösch-Vorschlag markiert
ist (`remove_proposal`), inkl. Bitrate-Vergleich — oder bei
`MANUAL_REVIEW`/`KEEP_BOTH` den Grund. **Kein Execute/Delete über
Telegram** — das tatsächliche Löschen bleibt CLI-only:

```bash
scripts/library_repair.py --allow-delete --artist <Name> --apply
```

(dockt bereits an dasselbe `resolve_duplicates.py` an, siehe §6d.)

### 13.2 Architektur-Falle, während der Charakterisierung entdeckt

`scripts/resolve_duplicates.py` kennt zwei komplett verschiedene
Scan-Roots:

```text
--artist <Name>   löst IMMER gegen ALLOWED_ROOT auf
                  (/tmp/musicbot_test/library, reine Testbibliothek) -
                  NIEMALS gegen die Produktionslibrary, unabhängig von
                  --execute.
--path <Pfad>     ist der einzige Weg, die echte Produktionslibrary
                  (Config.LIBRARY_DIR, dort als "Read-Only-Produktions-
                  Root" registriert) zu adressieren.
```

`duplicate_runner.py::run_duplicate_scan()` ruft deshalb **immer**
`--path <Config.LIBRARY_DIR>/<Artist>`, nie `--artist` — ein leicht zu
übersehender Stolperstein für jeden künftigen Aufrufer dieses Skripts.

**Zusätzlich entdeckter Dokumentations-Widerspruch (noch offen, nicht
Teil dieser Phase):** der Datei-Kopf-Kommentar von
`scripts/resolve_duplicates.py` (`ALLOWED_READONLY_ROOTS`-Definition)
behauptet „es gibt keinen Codepfad, der Mutation gegen einen
ALLOWED_READONLY_ROOTS-Eintrag zulässt" — `validate_scan_root()` selbst
erlaubt das aber sehr wohl, sofern `--execute --confirm-production-execute`
UND ein konkretes Unterverzeichnis (z. B. `--path .../EinArtist`)
angegeben werden (vermutlich ein bei „Freigabe Schritt 3" nachgezogenes
Feature, dessen Kopf-Kommentar seither nicht aktualisiert wurde). Reine
Doku-Korrektur, siehe `docs/FINDINGS_INDEX.md`.

### 13.3 Telegram

`Hauptmenü → Administration → Bibliothek & Navidrome → 🔁 Duplikat-Check`:

```text
Artist wählen (index-basierter Picker, wie bei Library-Wartung)
   ↓
Scan läuft (Hintergrund-Task, Subprozess, geteilter Repair-Lock — ADR-0004)
   ↓
Ergebnis: pro Gruppe Keep/Remove-Vorschlag + Bitrate, oder Manual-Review-Grund
   ↓
Hinweis auf den CLI-Befehl für das tatsächliche Löschen
```

Öffnen des Menüs oder der Artist-Liste löst niemals einen Scan aus - nur
die explizite Artist-Auswahl. Berechtigung (Admin) wird am tatsächlichen
Scan-Auslöser (`handle_pick_artist()`) erneut geprüft (Defense-in-Depth,
identisches Muster wie `doctor:`/`repair:`/`libmaint:`).

**Geteilter Lock (ADR-0004-Prinzip):** `run_duplicate_scan()` nutzt
denselben globalen Repair-Lock wie Finding-Repair/Library-Wartung/L2/L3 -
nicht weil der Dry-Run selbst die Library verändert (tut er nicht),
sondern weil `REPORT_JSON_PATH` eine einzige, feste Datei ist (kein
`Config.DATA_DIR`-Bezug) und zwei gleichzeitige Scans sich sonst
gegenseitig die Report-Datei überschreiben könnten.

### 13.4 Tests

| Datei | Deckt ab |
|---|---|
| `tests/test_duplicate_runner.py` | `run_duplicate_scan()` — `--path` statt `--artist`, nie `--execute`, Report-Parsing, Exit-Code-3-Safety-Violation, Lock-Sharing/-Release, Timeout/Start-Fehler (17 Tests) |
| `tests/test_duplicate_check_handler.py` | Telegram-Handler (Start/Artist-Liste/Pick/Ergebnis-Formatierung), Admin-Re-Check je Schritt, Index-basierte Artist-Auswahl, kein Auto-Start, Lock-Konflikt-Anzeige, Safety-Violation-Anzeige, nie ein Delete-Button (20 Tests) |
| `tests/test_menu_actions_library.py` | Dispatcher-Routing `dupcheck:*` (Admin-Gate, Start/Artists/Pick, unbekannter Callback) |

---

## 14. Library Genre Management v2 (Chat-Charakterisierung 2026-09-15)

**Herkunft:** Nutzerauftrag „🎭 Genre-Verwaltung" — erweitert das
bestehende `set-genre` (§11) um manuelle Telegram-Freitext-Eingabe,
`--only-if-missing` als Telegram-Option, einen leichteren Einstieg für
offene `GENRE_EMPTY`/`META_GENRE_MISSING`-Befunde und eine neue,
eigenständige Funktion: **kontrollierte Genre-Revalidierung**
(Last.fm erneut befragen, bestehende Auto-Learn-Overturn-Regel
unverändert wiederverwendet, NIEMALS der automatische Download-Pfad).
Schließt drei der vier in §11.4 offen gelisteten ARCH-031-Follow-ups;
`tags_fingerprint()` rückwirkend auf `apply_level1()` (der vierte Punkt)
bleibt bewusst außerhalb des Scopes.

### 14.1 ✏️ Genre setzen — erweiterter `gs:*`-Flow

Ersetzt den in §11.3 ursprünglich dokumentierten `--from-mapping`-only-
Telegram-Zugang durch einen mehrstufigen, aber weiterhin komplett
Preview→Bestätigung→Execute-basierten Flow (`handlers/
library_maintenance_handler.py`, Callback-Unterpräfix `libmaint:gs:`):

```text
🎭 Genre-Verwaltung (libmaint:genremenu:<idx>)
   ↓
Quelle: 📚 Aus Mapping | ✏️ Manuell eingeben (libmaint:gs:mapping / gs:manual)
   ↓ (bei manuell: Freitext-Eingabe über das bestehende
   ↓  context.user_data["libmaint_awaiting_genre_text"]-Muster,
   ↓  identisch zu Family-Chat/-Challenge — KEIN neuer
   ↓  ConversationHandler, siehe handle_text_message())
Modus: Überschreiben erlaubt | Nur wenn Genre fehlt (libmaint:gs:mode:*)
   ↓ (nur bei manuell)
Mapping speichern? Ja/Nein (libmaint:gs:save:*)
   ↓
Preview (read-only, preview_set_genre()) → explizite Bestätigung
   ↓
Execute (execute_set_genre(), Lock-Status vorab geprüft) → Ergebnis
   ↓ (nur wenn "Mapping speichern" gewählt UND success_count > 0)
save_manual_genre_mapping() → mapping/artist_genre.yaml
```

**Manuelle Eingabe-Validierung**
(`_validate_manual_genre_input()`): leer/nur Whitespace, Zeilenumbrüche,
> 200 Zeichen werden mit einer Fehlermeldung abgelehnt, die Sitzung
bleibt dabei im `awaiting`-Zustand (erneuter Versuch möglich, `/cancel`
bricht ab). Die normalisierte Eingabe läuft durch die bestehende zentrale
Normalisierung (`services/library_repair/genre.py::
normalize_genre_input()`, Trenner `;`/`,`/`/` → `"; "`) — **keine neue,
parallele Normalisierung**.

**Mapping speichern** (löst das ARCH-031-Follow-up „`--update-manual-
mapping` als Telegram-Funktion" — §11.4): die bisher CLI-only
`_update_manual_genre_mapping()`-Logik aus `scripts/library_repair.py`
wurde nach `services/library_repair/genre.py::
save_manual_genre_mapping()` extrahiert (atomarer Schreibvorgang,
Tmp+Replace, case-insensitiver Key, bestehendes `description`-Feld
bleibt erhalten) — der CLI-Wrapper ruft dieselbe Funktion auf
(verhaltensgleich, durch die bestehende CLI-Testsuite abgesichert). Der
Handler selbst greift **niemals** direkt auf das Dateisystem zu
(CLAUDE.md §4) — er ruft ausschließlich diese eine Service-Funktion.
Gilt nur bei manueller Quelle (bei „Aus Mapping" wäre das Mapping mit
sich selbst identisch).

### 14.2 🧹 Fehlende Genres (löst ARCH-031-Follow-up F1, §11.4)

`libmaint:missing` führt **keinen eigenen Scan** aus, sondern
liest den bestehenden, read-only Health-Scan/Planner erneut
(`services/library_repair/repair_service.py::build_repair_plan()` +
`planner.py::filter_plan(issue_code=...)`, zweimal aufgerufen für
`GENRE_EMPTY` und `META_GENRE_MISSING`, Artists dedupliziert und
alphabetisch sortiert) und zeigt eine index-basierte Artist-Liste. Die
Auswahl eines Artists führt direkt in §14.1s `gs:*`-Flow, mit
„🆕 Nur wenn Genre fehlt" dort als **empfohlener** (nicht erzwungener)
Default markiert. Der Planner selbst — inkl. der Entscheidung, dass
diese beiden Issue-Codes weiterhin nach `RepairLevel.METADATA_
REPROCESSING` routen — bleibt bewusst unverändert; dieser Flow ist ein
**zusätzlicher**, leichterer Einstiegspunkt, kein Ersatz.

### 14.3 🔄 Genre revalidieren

**Neue Funktion**, kein Ersatz für Auto-Learning: prüft für einen
einzelnen Artist erneut gegen Last.fm, ob das aktuell gelockte Genre
noch Bestand haben sollte, und wendet — nur nach expliziter Telegram-
Bestätigung — exakt dieselbe, bereits bestehende Auto-Learn-Overturn-
Regel an wie der normale Lern-Loop.

```text
services/library_repair/genre_revalidation.py
    run_genre_revalidation(artist, apply=False|True)
    — baut EIGENE, frische GenreMapper/ArtistNormalizer/GenreProcessor/
      AutoLearnManager-Instanzen (NICHT die Bot-Singletons, siehe unten),
      fragt genre_processor._fetch_genre_from_lastfm() ab, vergleicht
      gegen auto_learn.preview_genre_learning() — UNVERÄNDERTE
      Entscheidungsfunktion, keine eigene Overturn-Logik.
    — Manuelle Mappings (artist_genre.yaml) sind ABSOLUT geschützt:
      wird zuerst geprüft, blockiert bei Treffer jede weitere Aktion
      (OUTCOME_BLOCKED_MANUAL) — Revalidierung überschreibt niemals
      artist_genre.yaml.
    — Nur bei apply=True UND outcome == OVERTURN_ALLOWED wird tatsächlich
      geschrieben (auto_learn.learn_genre(), identischer Pfad wie der
      normale Lern-Loop) — jeder andere Outcome (SAME_GENRE,
      OVERTURN_REJECTED, NO_CANDIDATE, BLOCKED_MANUAL) ist ein
      vollständiger No-Op, auch kein stiller Zähler-Increment.

scripts/revalidate_genre.py
    CLI-Wrapper (echtes config.Config, wie --update-manual-mapping) —
    --artist (required), --dry-run (Default), --apply,
    --json <Pfad> (Ergebnis als JSON, atomar geschrieben).
    --fix/--repair/--force/--execute werden explizit mit Exit-Code 2
    abgelehnt (Verwechslungsschutz mit anderen Scripts dieses Projekts).

services/library_repair/genre_revalidation_runner.py
    run_genre_revalidation_subprocess(artist, apply=False|True)
    — läuft die CLI IMMER als Subprozess (asyncio, Timeout), NIE
      in-process. Grund: GenreMapper/ArtistNormalizer sind SingletonMixin
      — ein in-process-Aufruf würde dieselben, beim Bot-Start für die
      Live-Download-Pipeline konstruierten Instanzen treffen (identisches
      Risiko/identische Lösung wie ARCH-033 L2/L3, siehe
      repair_musicbot_handler.py-Docstring). Der normale Download-Pfad
      (GenreProcessor.determine_genre_with_fallbacks()) bleibt davon
      vollständig unberührt — kein automatischer Trigger irgendwo.
    — wrappt den GESAMTEN Subprozess-Aufruf im geteilten Repair-Lock
      (ADR-0004-Prinzip, identisch zu duplicate_runner.py) — Grund:
      REPORT_JSON_PATH ist eine feste Datei unter Config.DATA_DIR, zwei
      gleichzeitige Taps würden sich sonst überschreiben.
```

Telegram (`libmaint:gr:*`, identisches Preview→Bestätigung→Execute-Muster
wie §14.1):

```text
🔄 Genre revalidieren (libmaint:gr:preview)
   ↓
Subprozess-Vorschau: aktuelles Genre, ermitteltes Kandidaten-Genre,
Quelle, Learning-Status, Entscheidung (dry_run — keine Mutation)
   ↓ (NUR bei outcome == OVERTURN_ALLOWED — bei SAME_GENRE/
   ↓  OVERTURN_REJECTED/NO_CANDIDATE/BLOCKED_MANUAL gibt es KEINEN
   ↓  "Änderung anwenden"-Button)
explizite Bestätigung ("✅ Änderung anwenden", libmaint:gr:confirm)
   ↓
Execute (libmaint:gr:execute, Lock-Status vorab geprüft) → Ergebnis
```

**Bekannter, vorbestehender Fund während der Implementierung entdeckt
(nicht durch diese Phase verursacht, siehe `docs/FINDINGS_INDEX.md`):**
`GenreMapper.reload()` lädt über einen hartkodierten String
(`self._find_mapping_dir("mapping")`) statt über das tatsächlich
konfigurierte `mapping_dir` der Instanz — `_build_dependencies()` in
`genre_revalidation.py` ruft `.reload()` deshalb bewusst NICHT auf
(jeder Subprozess erhält ohnehin frische Singleton-Instanzen über den
normalen `_do_init()`-Pfad, der das korrekt konfigurierte `mapping_dir`
respektiert).

### 14.4 Tests

| Datei | Deckt ab |
|---|---|
| `tests/test_library_repair_genre.py` | `save_manual_genre_mapping()` — fehlende Datei, Dry-Run, Neuanlage, case-insensitiver Key, unverändert/kein Schreiben, `description`-Erhalt, Update, Isolation zwischen Artists (8 neue Tests, 30 gesamt in der Datei) |
| `tests/test_genre_revalidation.py` | `run_genre_revalidation()` — Manueller-Mapping-Schutz, No-Candidate, Same-Genre, Overturn-Rejected, Overturn-Allowed, aktuelles Genre in der Anzeige, Run-Tracking (14 Tests) |
| `tests/test_genre_revalidation_runner.py` | `run_genre_revalidation_subprocess()` — Kommando-Aufbau (`--artist`/`--json`/`--apply`), Erfolg/Fehler-Parsing, Lock-Acquire/-Release (9 Tests) |
| `tests/test_library_maintenance_genre_management.py` | Telegram-Handler-Ebene: `genremenu`/`missing`/`missingpick`, kompletter `gs:*`-Zustandsautomat inkl. Freitext-Validierung, `gr:*` für alle fünf Outcomes, kein Auto-Start an jedem Zwischenschritt, Lock-Konflikt-Anzeige (58 Tests) |
| `tests/test_rich_menu_library_maintenance.py` (`TestGenreManagementDispatchRouting`) | Dispatcher-Routing für alle neuen `libmaint:genremenu/missing/missingpick/gs:*/gr:*`-Callback-Muster (Admin-Gate, korrekte Handler-Methode, korrekt durchgereichte Argumente, unbekannte Sub-Callbacks, Regressionstest für den behobenen `set-genre`-KeyError) |

**Bewusst nicht umgesetzt (Auftrag §24.E, „nur wenn trivial"):** Genre-
Analyse/Explainability (z. B. „warum wurde dieses Genre gewählt") wurde
geprüft und als **nicht trivial** eingestuft — würde eine neue
Präsentationsschicht über die interne Entscheidungslogik von
`GenreProcessor`/`AutoLearnManager` benötigen (mehrstufige Fallback-Kette,
siehe `docs/GENRE_SYSTEM.md`), die aktuell nirgends strukturiert
exponiert ist. Bewusst als offener, unpriorisierter Punkt dokumentiert
statt erzwungen umgesetzt.

---

## 15. Manual Metadata Editing v1 (Chat-Charakterisierung 2026-09-20)

**Herkunft:** Nutzerauftrag „Manual Metadata Editing v1" — erweitert die
Library-Wartung-Aktions-Auswahl um „📝 Metadaten bearbeiten" mit zwei
neuen, expliziten Bearbeitungsfunktionen (🎤 Artist bearbeiten, 🎵 Titel
bearbeiten) und macht die bestehende Genre-Verwaltung (§14) zusätzlich
darunter erreichbar (Verweis, keine Duplizierung).

**Bewusst KEINE neue Schreib-Pipeline** (Auftrag §1/§13): beide neuen
Aktionen laufen über exakt dieselbe Safety-/Backup-/Journal-/
Verifikations-Infrastruktur wie Artist Casing/Legacy Genre/Set Genre
(`executor.py::safety_check()`/`_sha256()`/`_audio_essence_md5()`/
`tags_fingerprint()`, `RepairJournal`, geteilter Lock/Run-Index aus
`run_tracking.py`, ADR-0004).

### 15.1 🎤 Artist bearbeiten

Explizite, vom Nutzer eingegebene Zielwerte für ©ART/ARTISTS-Freeform —
**KEINE** Artist-Casing-Korrektur, Normalisierung oder Identity-Resolution
(Auftrag §6). Scope ist Artist-weit (identische Zielmenge wie Artist
Casing, `maintenance_service.py::artist_targets()`), die tatsächliche
Änderung bleibt **tag-wert-getrieben** (ARCH-031 B.8):
`executor.py::apply_artist_rename()` wendet
`artist_domain.build_manual_rename_map(alter_wert, neuer_wert)` +
`artist_domain.normalize_values()` **unverändert wieder** (dieselbe
Multi-Artist-Tag-Semantik wie `apply_artist_casing()`) — eine Datei ändert
sich nur, wenn ihr tatsächlicher Tag-Wert (casefold) dem gewählten
Ausgangswert entspricht. Eigene `issue_code`/`action`-Labels
(`ARTIST_MANUAL_RENAME`) halten Journal/History getrennt von echten
Casing-Fixes.

```text
🎤 Artist bearbeiten (libmaint:meta:artist:<idx>)
   ↓
Freitext-Eingabe (neuer Artist-Name, context.user_data-Muster wie
Genre setzen, libmaint_awaiting_artist_text)
   ↓
Preview (read-only, preview_artist_rename() — identischer Wert wie
der Ausgangs-Artist ⇒ 0 Änderungen ⇒ eigene Rückmeldung, keine
künstliche Reparatur, Auftrag §14)
   ↓
explizite Bestätigung (libmaint:meta:artist:confirm)
   ↓
Execute (execute_artist_rename(), Lock-Status vorab geprüft) → Ergebnis
```

### 15.2 🎵 Titel bearbeiten

**Immer track-spezifisch** (Auftrag §8) — eigener, index-basierter
Track-Picker (`libmaint:meta:title:<idx>` → `libmaint:meta:title:pick:
<idx>:<track_idx>`, `maintenance_service.py::resolve_track_by_index()`,
identische Zielmenge/Anti-Injection-Muster wie
`library_artists.py::resolve_artist_by_index()` — kein Rohpfad in
`callback_data`). `executor.py::apply_title_edit()` schreibt **nur**
©nam — **kein automatischer TitleCleaner** (Auftrag §8/9): der manuell
eingegebene Zielwert wird unverändert übernommen, die automatische
Title-Cleanup-/Reprocessing-Pipeline (frueher `META_TITLE_NOT_CLEAN` →
`METADATA_REPROCESSING`, §6a) existiert seit CC-LIB-FINAL nicht mehr —
es gibt daher keine zweite Stelle mehr, die einen manuell gesetzten
Titel spaeter automatisch ueberschreiben koennte.

```text
🎵 Titel bearbeiten (libmaint:meta:title:<idx>)
   ↓
Track wählen (index-basiert, libmaint:meta:title:pick:<idx>:<track_idx>)
   ↓
Freitext-Eingabe (neuer Titel, libmaint_awaiting_title_text)
   ↓
Preview (read-only, preview_title_edit())
   ↓
explizite Bestätigung (libmaint:meta:title:confirm)
   ↓
Execute (execute_title_edit(), Lock-Status vorab geprüft) → Ergebnis
```

### 15.3 🎭 Genre-Verwaltung

Keine zweite Genre-Schreib-/Preview-/Confirmation-/Mapping-Logik: der
Button unter „📝 Metadaten bearbeiten" (`libmaint:meta:<idx>` →
„🎭 Genre-Verwaltung") führt in denselben, bereits bestehenden
`genremenu:*`-Flow (§14.1) wie der weiterhin unveränderte direkte Button
auf dem Aktions-Auswahl-Bildschirm — beide Zugänge bleiben nebeneinander
erreichbar.

### 15.4 Validierung

Format-Validierung (leer/Whitespace-only/Zeilenumbrüche/max. 200 Zeichen)
in `handlers/library_maintenance_handler.py::_validate_manual_meta_input()`
(Retry-freundlich, identisches Prinzip wie
`_validate_manual_genre_input()`), zusätzlich Defense-in-Depth in
`maintenance_service.py::_validate_manual_value()` (wirft
`MaintenanceServiceError`). Identischer alter/neuer Wert erzeugt **keine**
künstliche Reparatur — die Preview zeigt stattdessen „Der neue Wert
entspricht bereits dem aktuellen Wert." (0 tatsächlich geänderte
Dateien laut Executor-Diff, kein Sonderfall im Domain-Code nötig).

### 15.5 Tests

| Datei | Deckt ab |
|---|---|
| `tests/test_library_repair_artist.py` | `build_manual_rename_map()` — Single-Entry-Map, Zusammenspiel mit `normalize_values()` (voller Rename vs. identischer Wert) |
| `tests/test_library_repair_executor.py` (`TestApplyArtistRename`/`TestApplyTitleEdit`/`TestReadCurrentTitle`) | Dry-Run/Success/Skipped (tag-wert-getrieben bzw. bereits korrekt)/Safety/Audio-Essenz/Fingerprint/Journal/Rollback, kein automatischer TitleCleaner |
| `tests/test_library_repair_maintenance_service.py` | `resolve_track_by_index()`, `current_title()`, `_validate_manual_value()`, Preview/Execute für beide Flows, Lock-Sharing mit dem übrigen Repair-/Maintenance-Flow |
| `tests/test_library_maintenance_metadata_edit.py` | Telegram-Handler-Ebene: `meta`-Menü, kompletter Artist-/Titel-Zustandsautomat inkl. Freitext-Validierung, Track-Picker (Index-basiert, kein Rohpfad), kein Auto-Start an jedem Zwischenschritt, Lock-Konflikt-Anzeige |
| `tests/test_rich_menu_library_maintenance.py` (`TestMetadataEditDispatchRouting`) | Dispatcher-Routing für alle `libmaint:meta:*`-Callback-Muster (Admin-Gate, korrekte Handler-Methode, korrekt durchgereichte Argumente, unbekannte Sub-Callbacks) |

---

## 16. Manual Metadata Editing v2 — Album + Album Artist (2026-09-20)

**Herkunft:** Folgeauftrag zu §15 — erweitert „📝 Metadaten bearbeiten" um
💿 Album bearbeiten und 👤 Albuminterpret bearbeiten. Baut vollständig auf
§15s Architektur auf (Handler → Service → Executor, Preview → explizite
Bestätigung → Execute, dieselbe Backup-/Journal-/Audio-Essenz-/
Fingerprint-Infrastruktur) — **keine neue Schreib-Pipeline**.

### 16.1 Album-Scope — verzeichnisbasiert, nicht ©alb-tag-basiert

Der Album-Kontext wird **exakt wie im bestehenden Health-Scanner**
bestimmt (`services/library_health/discovery.py::
_classify_section_and_dirs()` / `group_analysis.py`s
`(artist_directory, album_directory)`-Gruppierung, wiederverwendet statt
neu erfunden): jedes direkte Unterverzeichnis eines Artist-Ordners AUSSER
„Singles" (case-insensitiv) ist ein Mehr-Track-Album-Kontext
(`library_artists.py::list_artist_albums()`/`resolve_album_by_index()`,
identisches Index-Picker-Muster wie die Artist-Auswahl).
`maintenance_service.py::album_targets()` listet die `.m4a`-Dateien genau
dieses Verzeichnisses (identisches Muster wie `artist_targets()`, eine
Ebene tiefer).

**Singles (Nutzer-Fund 2026-09-20, nachträglich ergänzt):** ursprünglich
wurde der komplette „Singles"-Ordner ausgeschlossen — Artists ohne
eigene Album-Ordner (z. B. reine Single-Künstler wie „Apache 207")
hatten dadurch überhaupt keinen editierbaren Album-Kontext. Fix: jede
einzelne Datei direkt unter „Singles/" wird jetzt als **eigener,
exakt EIN Track umfassender** Kontext gelistet
(Rückgabewert `"Singles/<Dateiname>"` — am „/" von echten
Mehr-Track-Album-Verzeichnisnamen unterscheidbar, die nie einen „/"
enthalten können). Der Singles-**Ordner** selbst bleibt weiterhin KEIN
wählbarer Bulk-Kontext — Auftrag §24 „keine globale Änderung aller
Singles eines Artists als ein Album" gilt unverändert, nur jetzt
erfüllt durch Einzelauswahl statt durch Totalausschluss.
`handlers/library_maintenance_handler.py::_album_display_label()`
übersetzt den internen Wert für die Telegram-Anzeige
(„Singles/2019 - Roller.m4a" → „2019 - Roller (Single)"), der an
`preview_*`/`execute_*`/`current_*()` übergebene Rohwert bleibt
unverändert der interne Bezeichner.

Bewusst **nicht** über `©alb == angefragter Wert`: zwei Ordner mit
identischem sichtbaren Albumnamen (z. B. `2024 - Album X` vs.
`2025 - Album X`) bleiben unabhängige, getrennt bearbeitbare Scopes; ein
Ordner mit bereits inkonsistenten `©alb`-Werten bleibt vollständig im
Scope — genau diese Vereinheitlichung ist der Zweck von Album Editing.

### 16.2 💿 Album bearbeiten / 👤 Albuminterpret bearbeiten

`executor.py::apply_album_edit()`/`apply_album_artist_edit()` schreiben
**unbedingt pro Datei** im (bereits server-seitig aufgelösten) Scope —
anders als `apply_artist_rename()` (tag-wert-gefiltert, Artist-weiter
Scope kann mehrere Album-Kontexte enthalten) gibt es innerhalb eines
Album-Ordners keine analoge „gehört nicht dazu"-Mehrdeutigkeit; jede
Datei im Ordner wird individuell verglichen und nur bei Abweichung
geschrieben (Idempotenz-Skip, identisches Prinzip wie
`apply_set_genre()`).

`apply_album_edit()` setzt ausschließlich `©alb`. `apply_album_artist_edit()`
setzt ausschließlich `aART` — `©ART`/`©alb`/`©nam`/`©gen`/`©day` bleiben
garantiert unverändert (Fingerprint-Diff-Prüfung erzwingt das, identisches
Prinzip wie bei `apply_title_edit()`). Keine automatische Synchronisierung
zwischen Artist/Album-Artist/Album (Auftrag §12) — jede der vier manuellen
Operationen (Artist/Titel/Album/Albuminterpret) bleibt unabhängig.

```text
💿 Album bearbeiten (libmaint:meta:album:<idx>)
   ↓
Album wählen (index-basiert, libmaint:meta:album:pick:<idx>:<album_idx>)
   ↓
Freitext-Eingabe (neuer Albumname, libmaint_awaiting_album_text)
   ↓
Preview (read-only, preview_album_edit())
   ↓
explizite Bestätigung (libmaint:meta:album:confirm)
   ↓
Execute (execute_album_edit()) → Ergebnis

👤 Albuminterpret bearbeiten (libmaint:meta:albumartist:<idx>)
   ↓ (identischer Album-Picker wie oben, eigene Callback-Route)
Album wählen (libmaint:meta:albumartist:pick:<idx>:<album_idx>)
   ↓
Freitext-Eingabe (neuer Albuminterpret, libmaint_awaiting_albumartist_text)
   ↓
Preview (read-only, preview_album_artist_edit())
   ↓
explizite Bestätigung (libmaint:meta:albumartist:confirm)
   ↓
Execute (execute_album_artist_edit()) → Ergebnis
```

### 16.3 State Cleanup (Review-Fund aus v1)

Beim Review von v1 fiel auf, dass jeder Flow-Einstiegspunkt bisher nur
sein **eigenes** `awaiting_*_text`-Flag setzte, ohne die Flags/temporären
Werte der jeweils anderen Flows zu löschen — ein abgebrochener Artist-
Edit konnte so sein Flag an einen später gestarteten Titel-Edit
„vererben". Mit v2 (vier statt zwei Flows) wurde das behoben:
`LibraryMaintenanceHandler._reset_meta_edit_state()` löscht an JEDEM
neuen Flow-Einstiegspunkt (Artist/Titel/Album/Albuminterpret) alle vier
`awaiting_*_text`-Flags sowie die temporären Anzeige-/Zielwerte, bevor
der jeweilige Flow sein eigenes Flag setzt — rückwirkend auch für die
bestehenden v1-Flows angewendet (Auftrag v2 §27, keine funktionale
Änderung an Artist-/Titel-Editing selbst, nur an der Flag-Hygiene).

Zusätzlich wurde die `changed_count == 0`-Meldung beim Artist-Rename
präzisiert: da dieser Flow tag-wert-gefiltert ist, konnte „keine
Änderung" zuvor fälschlich pauschal als „bereits korrekt" dargestellt
werden, obwohl der eigentliche Grund „kein Datei-Tag entspricht dem
gewählten Ausgangswert" sein kann — die Meldung deckt jetzt beide Fälle
ehrlich ab, zusätzlich getrennt vom Fall „Dateien nicht mehr
verfügbar" (Safety-Skip), identisch zum bereits bestehenden Muster bei
Titel-/Album-/Albuminterpret-Editing.

### 16.4 Tests

| Datei | Deckt ab |
|---|---|
| `tests/test_library_repair_library_artists.py` | `list_artist_albums()`/`resolve_album_by_index()` — Sortierung, Singles werden individuell (nicht als Bulk-Ordner) gelistet, gleicher Albumname in unterschiedlichen Verzeichnissen bleibt getrennt, versteckte/symlink-Verzeichnisse/-Dateien ausgeschlossen |
| `tests/test_library_repair_executor.py` (`TestApplyAlbumEdit`/`TestApplyAlbumArtistEdit`/`TestReadCurrentAlbumAndAlbumArtist`) | Dry-Run/Success/Skipped/Safety/Audio-Essenz/Fingerprint/Journal/Rollback, inkonsistente `©alb`-Werte im Ordner werden alle vereinheitlicht, `©ART` bleibt bei Album-Artist-Edit garantiert unverändert |
| `tests/test_library_repair_maintenance_service.py` | `album_targets()` (inkl. Scope-Trennung gleicher Albumnamen), `current_album()`/`current_album_artist()`, `_resolve_within_library()` (Pfad-Containment-Härtung), Preview/Execute für beide Flows |
| `tests/test_library_maintenance_metadata_edit.py` | Vollständiger Album-/Albuminterpret-Zustandsautomat (Picker/Eingabe/Preview/Confirm/Execute), `TestCrossFlowStateReset` (Regressionstest für den v1-Review-Fund) |
| `tests/test_rich_menu_library_maintenance.py` (`TestAlbumMetadataEditDispatchRouting`) | Dispatcher-Routing für `libmaint:meta:album:*`/`libmaint:meta:albumartist:*` |

---

## 17. Genre-Mapping im Control Center bearbeiten (Primary + Secondary)

**Herkunft:** Nutzerauftrag 2026-09-27 („falsches Genre entfernen, richtiges setzen — Primary UND Secondary"). Die Fachlogik lag bereits in `services/library_repair/genre.py`, nur die Control-Center-Anbindung fehlte (Ziel: Web unabhängig von Telegram, Telegram nur noch Client derselben `services/`).

**Zwei getrennte Schritte auf der Artist-Seite (🎭 Genre-Verwaltung):**

1. **Mapping bearbeiten** — Primary (Eingabefeld) und Secondary (Chips, hinzufügen/entfernen) eines Artists in `mapping/artist_genre.yaml`. „Änderung prüfen" zeigt eine Vorschau (entfernt/neu/Primary-Wechsel, Warnung bei einem Genre, das sonst nirgends im Mapping steht), „Mapping speichern" schreibt nach Bestätigung. Kein Löschen eines Mappings (bewusst nicht Teil des Auftrags).
2. **Tags aus dem Mapping setzen** — unverändert der bestehende `genre-preview`/`set-genre`-Flow. Nach dem Speichern lädt die UI dessen Vorschau automatisch, damit sichtbar wird, was „Genre setzen" jetzt ändern würde.

**API (dünne Wrapper, ADMIN, Schreibendes mit `verify_same_origin`):**
`GET /api/v1/library/artists/{artist}/genre-mapping` (Eintrag + Etag + bekannte Genres), `POST …/genre-mapping/preview` (schreibt nichts), `PUT …/genre-mapping` (Schreiben; Body enthält `etag`; veralteter Stand → HTTP 409 `GENRE_MAPPING_CHANGED`, ungültige Eingabe → 422 `GENRE_INPUT_INVALID`, Datei fehlt → 503).

**Service (`genre.py`):** `get_genre_mapping()`, `plan_manual_genre_mapping()` (reine Vorschau), `apply_manual_genre_mapping()` (Check-and-Write unter Lock), `normalize_genre_fields()` (Whitespace, Duplikate casefold, kein `;`, keine Steuerzeichen, max. 100 Zeichen / 20 Secondary), `known_genres()`. Geschrieben wird weiterhin ausschließlich über `save_manual_genre_mapping()` (atomar, andere Einträge und deren Reihenfolge bleiben unverändert; der YAML-Round-Trip der Produktionsdatei ist byte-identisch, ein Edit ändert also nur die Zeilen des einen Eintrags).

**Bugfix im gemeinsamen Writer (betrifft auch Telegram/CLI):** `save_manual_genre_mapping()` schrieb immer `artist.lower()`. Die Produktionsdatei enthält 9 Keys mit Großschreibung („Dua Lipa", „Billie Eilish", …) — dort entstand ein **zweiter, kleingeschriebener Key**: `genre_from_mapping()` (erster casefold-Treffer → alter Eintrag) und `GenreMapper` (lowercased Keys → neuer Eintrag) lösten unterschiedlich auf, die Korrektur blieb wirkungslos bzw. inkonsistent. Jetzt wird ein bestehender Eintrag unter seinem **tatsächlichen Key** aktualisiert; neue Einträge bekommen den lowercase-Key wie bisher. Neuer optionaler Parameter `default_description` (nur für neue Einträge; das Control Center setzt „Manuell gesetzt via Control Center").

**Wichtig — Wirkung:** `GenreMapper` lädt `artist_genre.yaml` beim Bot-Start in den Speicher; `reload()` wird produktiv nirgends aufgerufen (siehe FINDINGS_INDEX, `GenreMapper.reload()`). Für **neue Downloads** wirkt eine Mapping-Änderung daher erst nach einem **Bot-Neustart** (bei Telegram unverändert). Die API meldet das ehrlich (`bot_reload_required`), die UI weist darauf hin. Bereits getaggte Dateien ändern sich nur über „Genre setzen". `mapping/artist_genre.yaml` ist git-getrackt: eine Änderung über das Control Center macht den Working Tree dirty und ist wie jede Mapping-Änderung (CLAUDE.md §10) zu committen.

**Tests:** `tests/test_genre_mapping_edit.py` (Service inkl. Regression gemischte Schreibweise, Etag/Konflikt, Lock, Cross-Consistency gegen eine Kopie der echten `mapping/` mit `GenreMapper`), `tests/test_control_center_genre_mapping_api.py` (API, Auth, CSRF, 409/422/503), `tests/test_artist_genre_mapping_ui.py` (Markup + Render-/Zustandsfunktionen per node).

---

## 18. Genre revalidieren im Control Center (Job)

**Herkunft:** Nutzerauftrag 2026-09-27 (Web unabhängig von Telegram). Die Fachlogik (`genre_revalidation.py`, `genre_revalidation_runner.py`, `scripts/revalidate_genre.py`) existierte bereits; im Control Center fehlte nur die Anbindung (Hinweis „nur in Telegram" auf der Artist-Seite).

**Was eine Revalidierung tut — und was nicht:** Sie fragt Last.fm für EINEN Artist erneut ab und wendet die bestehende Overturn-Regel des Auto-Learnings an. Sie verändert **keine Audio-Datei** und **nicht** `artist_genre.yaml`; sie schreibt höchstens eine Beobachtung in `mapping/auto_learned_genre.json` (gelerntes Genre für künftige Downloads, vom Bot beim Start geladen → wirksam nach Bot-Neustart). Artists mit manuellem Mapping sind IMMER blockiert (`BLOCKED_MANUAL`); dort gilt der Mapping-Editor (§17).

**API (ADMIN, CSRF, wie die L2/L3-Jobs):** `POST /api/v1/jobs/genre-revalidation-preview` (read-only) und `POST /api/v1/jobs/genre-revalidation-apply`, Body `{"artist": "…"}`. Zwei Job-Typen statt eines synchronen Requests, weil der Lauf Last.fm aufruft und bis zu 60 s dauern darf (Reverse-Proxy-Timeout). Das Job-Ergebnis ist das `RevalidationResult` des Skripts plus `mode`, `exit_code`, `bot_reload_required` (nur bei tatsächlicher Mutation). Der Artist-Name wird als Kommandozeilenargument weitergereicht und deshalb abgelehnt, wenn er mit `-` beginnt, Steuerzeichen enthält oder länger als 200 Zeichen ist (422 `ARTIST_INVALID`). Kein Abbrechen (ein einzelner atomarer Lauf, wie bei L2/L3).

**UI (Artist-Seite → Metadaten bearbeiten → 🔄 Genre revalidieren):** „Last.fm prüfen (Vorschau)" zeigt Aktuell/Kandidat/Lernstatus/Begründung. „Änderung übernehmen" ist nur nach einer Vorschau aktiv, die `OVERTURN_ALLOWED` ohne Last.fm-Fehler meldet, und fragt vorher nach (Last.fm wird erneut abgefragt, geschrieben wird nur, wenn die Regel dann noch erfüllt ist).

**Bugfix (betrifft auch Telegram):** Der Runner hält den globalen Repair-Lock für den gesamten Lauf und startet dann das Skript. Bei `--apply` nahm das Skript (`run_genre_revalidation`) denselben Lock ein zweites Mal → `RepairAlreadyRunningError`, Exit-Code 3, keine Ergebnisdatei: **jede Anwendung über den Runner scheiterte** (Telegram und damit auch eine CC-Anbindung); nur die Vorschau und der direkte CLI-Aufruf funktionierten (die Repair-History enthielt entsprechend nur `cli`-Läufe). Fix: `run_genre_revalidation(..., lock_held_by_caller=True)` / Skript-Flag `--lock-held-by-caller` — der Runner setzt es immer, der direkte CLI-Aufruf behält seinen eigenen Lock. Neu außerdem `--triggered-by` / `run_genre_revalidation_subprocess(triggered_by=…)`: das CC schreibt `control_center:<user_id>` in den History-Eintrag statt `cli` (Telegram-Aufrufer unverändert → weiterhin `cli`).

**Tests:** `tests/test_genre_revalidation_lock_chain.py` (echte Kette Runner → Skript-`main()` → `run_genre_revalidation()`, nur Last.fm/Pfade ersetzt; am ungefixten Stand 3 rot), `tests/test_control_center_genre_revalidation_jobs.py` (Endpunkte, Fehlerpfade, Validierung, Auth/CSRF), `tests/test_artist_genre_revalidation_ui.py` (Markup + Render-/Zustandsfunktionen per node). Der Test `test_artist_detail_page_genre_revalidation_…` in `test_control_center_ui.py` wurde bewusst von „Hinweis, kein Endpunkt" auf „verdrahtet" umgestellt.

---

## 19. BPM schreiben (`--bpm-only`, Music Intelligence)

Der BPM Analyzer (`BPM_ANALYZER.md`) nutzt die Repair-Infrastruktur, ohne einen weiteren Level einzuführen: `scripts/library_repair.py --bpm-only --bpm-snapshot <datei> --library <wurzel> (--apply|--dry-run) [--lock-held-by-caller]`. Der Modus verträgt keine Filter oder weiteren Modi (`parser.error`, Exit 2). Der Executor `services/library_repair/bpm_executor.py` setzt ausschließlich das Atom `tmpo` und verwendet `safety_check`, SHA-256-TOCTOU-Prüfung, Compare-and-Swap auf den Bestandswert, Backup außerhalb der Bibliothek, Audio-Essenz-/Tag-Fingerprint-Prüfung, `ffprobe`, atomaren Austausch, Rollback und das Repair-Journal (Level `BPM`, Entscheidung in `after.decision`). Der Lauf hält den gemeinsamen Repair-Lock; ein zweiter Lauf scheitert mit `RepairAlreadyRunningError` (im Control Center 409). Gültige Bestandswerte werden nur mit ausdrücklicher Einzelbestätigung überschrieben.

## Zugehörige Dokumentationen

[Library-Pflege](LIBRARY_MANAGEMENT.md) · [Library Health](LIBRARY_HEALTH.md) · [Index](INDEX.md)
