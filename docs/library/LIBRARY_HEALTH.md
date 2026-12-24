# MusicBot — Music Library Health Scanner

`scripts/library_health_check.py` analysiert die konfigurierte Music-Library
**vollständig read-only** und erzeugt einen strukturierten Health-Report
(JSON + human-readable Text + Markdown-Zusammenfassung), abgeglichen mit
einer persistenten Findings-Review-Registry (Abschnitt 1a).

> Frage, die der Scanner beantwortet: *„Wie gesund ist meine Musikbibliothek
> und welche Dateien/Alben/Artists brauchen Aufmerksamkeit?"*

Der Scanner ist **ausschließlich diagnostisch**. Er repariert nichts, er
schlägt keine Auflösung vor, er fasst keine Library-Datei schreibend an.

Status: **Phase 1 vollständig** (PR 1 Discovery + Per-Datei-Analyse, PR 2
Group-Analyse, PR 3 deterministischer Health-Score). `scan.pending_analyses`
ist jetzt `[]`.

---

## 1. Nutzung

```bash
# gegen die konfigurierte Produktions-Library (config.Config.LIBRARY_DIR)
python scripts/library_health_check.py

# gegen eine beliebige Library-Wurzel
python scripts/library_health_check.py --library /pfad/zur/library

# Report-Ziele explizit
python scripts/library_health_check.py \
    --json  /pfad/report.json \
    --output /pfad/report.txt \
    --summary /pfad/summary.md

python scripts/library_health_check.py --verbose        # Pro-Datei-DEBUG-Log
python scripts/library_health_check.py --fail-on-error   # Exit 1 bei ERROR/CRITICAL
python scripts/library_health_check.py --measure-loudness  # + LUFS-Messung (langsam)
```

`--measure-loudness` misst zusätzlich die integrierte Lautheit jeder Datei
per FFmpeg-loudnorm-**Analyse** (`-f null -`, kein Re-Encode, kein
Output-File — weiterhin vollständig read-only) und meldet
`LOUDNESS_OFF_TARGET`. Dekodiert dafür jede Datei komplett → deutlich
langsamer (Größenordnung Minuten für einige hundert Dateien).

**Default-Report-Pfade:** `<BASE_DIR>/cache/data/library_health_report.json`,
`…/library_health_report.txt`, `…/library_health_summary.md` und
`…/library_health_findings.json` (alle vier außerhalb der Library, `cache/`
ist git-ignoriert).

**Markdown-Zusammenfassung (`--summary`):** dritter, menschlich gut
lesbarer Output neben JSON/Text — für schnellen Überblick ohne den
kompletten Text-Report lesen zu müssen (Score, Gesamtbild, alle
CRITICAL/ERROR-Befunde im Detail, WARNINGs nach Issue-Code gruppiert,
Verdachtsfälle/Confidence-Befunde separat ausgewiesen, INFO-Codes als
aggregierte Tabelle, Top-5-Genres, priorisierte Handlungsempfehlung).
Wird von `render_summary_markdown(report: dict)` in
`services/library_health/report.py` **rein aus dem bereits fertigen
Report-Dict gerendert** — keine eigene Scan-Logik, keine zusätzlichen
Library-Zugriffe, identische Read-only-Garantie wie JSON/Text-Report
(siehe Abschnitt 2). Enthält niemals hartkodierte Library-Daten — jede
Zahl/jeder Name kommt ausschließlich aus dem übergebenen Report, daher bei
jeder Library automatisch korrekt (siehe `tests/test_library_health_report.py`,
Testklassen `TestRenderSummaryMarkdown*`).

`--max-issues` begrenzt die Zahl der Issues im Text-Report (Standard 200; das
JSON enthält immer alle).

Es gibt **keine** Mutations-Optionen. `--fix` / `--repair` / `--delete` /
`--execute` / `--apply` werden mit Fehler und Exit-Code 2 abgelehnt.

### Exit-Codes

| Code | Bedeutung |
|---|---|
| 0 | Scan abgeschlossen (Findings sind kein Fehler) |
| 1 | nur mit `--fail-on-error`: ERROR-/CRITICAL-Issues gefunden |
| 2 | ungültige Argumente / Library nicht gefunden / Mutations-Flag |
| 3 | schwerer Fehler während des Scans |

---

## 1a. Findings-Review-System (persistent, `services/library_health/findings.py`)

Ein **Finding** ist ein konkreter, wiedererkennbarer Befund eines Scans
(z. B. "ALBUM_TRACK_GAP bei 2Pac / 1997 - R U Still Down") — nicht zu
verwechseln mit einem Issue-Code allein, der pro Scan beliebig oft mit
unterschiedlicher Identität auftreten kann.

**Lifecycle-Status:**

| Status | Closure-Vokabular | Bedeutung |
|---|---|---|
| `OPEN` | 🔴 **Offen** | aktuell offen, noch nicht abschließend bewertet |
| `RESOLVED` | 🟢 **Repariert** | der Nutzer hat die Behebung bestätigt (z. B. Cover ergänzt); von `repair_service` auch nach verifizierter SAFE_AUTOMATIC-Reparatur gesetzt |
| `FALSE_POSITIVE` | ⚪ **Akzeptiert** | bewusst akzeptiert — technisch weiterhin ein wahres Finding, aber für diese Library kein zu behebendes Problem. `library_health` löscht es nie (die technische Wahrheit bleibt erhalten) |
| `RESOLVED_BY_SCAN` | — | technischer Zwischenzustand: der Scanner erkennt das Finding nicht mehr, aber niemand hat das je bestätigt — zählt NICHT als "offen", ist aber auch kein bestätigtes `RESOLVED` |

> **Vokabular (Library-Closure-Phase):** der Report und die CLI zeigen
> 🔴 Offen / 🟢 Repariert / ⚪ Akzeptiert. „Akzeptiert" ist bewusst
> derselbe Lifecycle-Status wie `FALSE_POSITIVE` (kein neuer Status,
> Entscheidung 2026-09-09) — ein akzeptiertes Finding bleibt in der
> Registry, verschwindet aber aus der normalen OPEN-Anzeige und kann
> jederzeit wieder aktiviert werden.

**Review-CLI (kategoriebasiert, interaktiv — Default):**

```bash
python scripts/library_health_review.py
python scripts/library_health_review.py --registry /pfad/findings.json --reviewer "robin"
```

Offene Findings werden zunächst nach `issue_code` **gruppiert** (eine
Kategorie = ein Issue-Code), absteigend nach Severity-Stufe
(`CRITICAL > ERROR > WARNING > SUSPECTED/CONFIDENCE > INFO` — SUSPECTED
ist keine echte Severity, sondern eine reine Anzeige-Stufe für Findings
mit gesetztem `confidence`-Feld, z. B. `DUPLICATE_SUSPECTED`). Pro
Kategorie stehen drei Aktionen bereit:

```text
[Y] Kategorie einzeln bearbeiten   -> Einzelreview jedes offenen Findings
[F] Kategorie -> FALSE_POSITIVE    -> Batch-Aktion, verlangt Bestätigung
[S] Kategorie überspringen         -> keine Änderung, nächste Kategorie
```

Innerhalb der Einzelbearbeitung (`Y`) wie zuvor
`[R]esolve` / `[F]alse Positive` / `[S]kip` / `[Q]uit` (mit optionaler
Notiz bei R/F, `Q` beendet den GESAMTEN Review sofort). Jede Entscheidung
wird sofort atomar gespeichert — ein Abbruch mitten in der Sitzung
verliert keine bereits getroffenen Bewertungen. Die Batch-Aktion (`F`)
ändert ausschließlich die AKTUELL offenen Findings der gewählten
Kategorie über eine einzige Persistenzoperation
(`services.library_health.findings.batch_review_category()` +
ein `save()`), nicht eine Einzeloperation pro Finding — auch bei
mehreren hundert Findings in einer Kategorie.

**Review-CLI (nicht-interaktiv, gezielt — Library-Closure-Phase):** je
genau eine Direktaktion pro Aufruf; ohne eines dieser Flags läuft der
interaktive Modus oben.

```bash
python scripts/library_health_review.py --summary                 # 🔴 Offen / 🟢 Repariert / ⚪ Akzeptiert
python scripts/library_health_review.py --accepted [ISSUE_CODE]    # akzeptierte Findings auflisten (opt. gefiltert; „stale" markiert)
python scripts/library_health_review.py --show <finding-id>        # ein Finding + volle Review-Historie
python scripts/library_health_review.py --accept <finding-id> --reason "<Grund>"   # ⚪ akzeptieren
python scripts/library_health_review.py --unaccept <finding-id>    # Acceptance zurücknehmen → wieder 🔴 Offen
```

Exit-Codes: `0` ok · `1` unbekannte Finding-ID bzw. `--unaccept` auf einem
bereits offenen Finding · `2` `--accept` ohne `--reason` / mehr als eine
Direktaktion. `--unaccept` ist die einzige Möglichkeit, ein akzeptiertes
Finding manuell zu reaktivieren — der Scan-Merge lässt ein `FALSE_POSITIVE`
bei Wiedererkennung bewusst unangetastet.

**Programmatische API (`services/library_health/findings.py`, gleiche
Quelle für CLI und Telegram-Handler):**

| Funktion | Zweck |
|---|---|
| `accept_finding(registry, id, *, reason, reviewed_by=None)` | Finding akzeptieren (Pflicht-Grund) |
| `unaccept_finding(registry, id, *, reviewed_by=None)` | Acceptance/Review zurücknehmen → `OPEN` |
| `get_accepted_findings(registry, *, issue_code=None)` | akzeptierte Findings, deterministisch sortiert; `present_in_latest_scan == False` = stale |
| `get_review_summary(registry) -> ReviewSummary` | `open` / `repaired` / `accepted` / `accepted_stale` / `resolved_by_scan` / `total` + `to_dict()` |

Der Aufrufer speichert nach einer Änderung explizit (`registry.save()`).

**Telegram (`🔎 Library Health Review`, `Hauptmenü → Administration →
Bibliothek & Navidrome`):** dieselbe Kategorie-Gruppierung und dieselbe
`FindingsRegistry`-API wie die CLI
(`handlers/library_health_review_handler.py`) — Severity-Auswahl →
Kategorie-Auswahl → Einzelreview/Batch-False-Positive, mit expliziter
Bestätigung vor jeder Batch-Aktion. Vor jeder tatsächlichen
Statusänderung wird das Finding erneut geladen und validiert (noch
vorhanden, noch `OPEN`) — ein veralteter Button (z. B. nach einem
parallelen Review durch einen zweiten Admin) löst keine Änderung aus,
sondern eine "🔄 Aktualisieren"-Aufforderung. Öffnen des Menüs ändert
niemals einen Status. Es wird ausschließlich die Findings-Registry
geschrieben — nie eine Datei der Music Library.

Die Übersicht zeigt zusätzlich einen **⚪ Akzeptierte Findings**-Einstieg
(nur wenn welche vorhanden sind) → Liste nach Issue-Code → einzelnes
akzeptiertes Finding mit Grund + Scan-Status → **↩️ Reaktivieren**
(`unaccept_finding()` → `OPEN`, mit derselben Stale-Revalidierung). Rein
lesend bis zum expliziten „Reaktivieren"-Tap. „Stale" akzeptierte
Findings (vom Scanner nicht mehr erkannt) sind mit ⚠️ markiert.

**Persistenz:** `<BASE_DIR>/cache/data/library_health_findings.json`
(Default, override via `--findings-registry` bzw. `--registry`), außerhalb
der Library. Bei kaputtem JSON/unerwartetem Schema bricht der Zugriff
**laut** mit `FindingsRegistryError` ab statt die Datei still zu
überschreiben — die Review-Historie ist nicht neu generierbar und wird
deshalb nie stillschweigend verworfen.

**Stabile Finding-ID:** deterministischer SHA-256 über normalisierte
Identitätsfelder (Issue-Code, Scope, Artist/Titel bzw. Artist/Album je nach
Scope), NICHT über Reihenfolge/Zeitstempel/Health-Score/Pfad allein — eine
reine Umbenennung durch eine spätere Reparatur ändert die Identität eines
Datei-Findings mit vorhandenem Artist+Titel nicht (Details:
`generate_finding_id()`-Docstring).

**Reopening:** verschwindet ein `RESOLVED`- oder `RESOLVED_BY_SCAN`-Finding
nicht dauerhaft, sondern taucht bei einem späteren Scan mit identischer
Finding-ID erneut auf, wird es automatisch wieder auf `OPEN` gesetzt
(Regression) — ein `FALSE_POSITIVE`-Finding dagegen bleibt bei
Wiedererkennung bewusst `FALSE_POSITIVE` (identischer, bereits akzeptierter
Sachverhalt). Ändert sich die fachliche Identität wirklich (z. B. Album
umbenannt in einer Weise, die Artist+Album/Titel betrifft), entsteht ein
neues, eigenständiges Finding.

**Health Score bleibt unberührt:** Review/Acknowledge verändert
ausschließlich die Findings-Registry, niemals `report["health"]["score"]`.
Score und Findings-Status beantworten bewusst unterschiedliche Fragen ("wie
gesund ist die Library tatsächlich?" vs. "welche Befunde wurden bereits
geprüft?") und dürfen nicht vermischt werden.

**Zukunftssicherheit:** sowohl die CLI als auch der Telegram-Handler
rufen dieselbe zentrale `FindingsRegistry`-/Review-Service-API auf
(`group_open_findings_by_category()`, `batch_review_category()`,
`review_finding()`) — keiner der beiden Aufrufer manipuliert die JSON-
Datei direkt.

---

## 2. Read-only-Garantie (Prompt Abschnitt 2/33)

| Schutz | Umsetzung |
|---|---|
| Kein Schreib-Import | `services/library_health/` importiert **keinen** Schreib-Pfad — kein `TagWriter`, `FilenameFixerTool`, `AudioEnhancer`, `EnhancedMetadataProcessor`, `services/duplicate/execution.py`. `tests/test_library_health_readonly_safety.py::test_scanner_import_graph_has_no_writer_modules` prüft das in einem frischen Interpreter. |
| Kein `ArtistNormalizer` | `ArtistNormalizer` scannt bei erster Konstruktion `LIBRARY_DIR` und **schreibt** neu gefundene Artists in `mapping/artist_overrides.json` (siehe `tests/conftest.py`). Der Scanner nutzt deshalb — wie `scripts/resolve_duplicates.py` — nur den simplen Suffix-Strip-Fallback aus `services/duplicate/classification.py`. |
| `GenreMapper` nur lesend | nur `validate_genre()` wird aufgerufen (reiner `open(…, "r")`-Pfad), niemals `auto_learn`. Als CLI-Subprozess ist das SingletonMixin-Verhalten unkritisch (First Mover, frischer Prozess). |
| Reine Reader | `mutagen.MP4(path)` ohne `.save()`, `ffprobe` (kein Output-File), `PIL.Image.open(BytesIO(...))`. |
| Symlinks | Discovery folgt keinem Symlink (Datei oder Zwischenverzeichnis). |
| Technischer Nachweis | `test_run_scan_does_not_mutate_library` / `test_cli_subprocess_does_not_mutate_library`: SHA256 + `mtime_ns` + Größe + relative Pfade **vorher == nachher**, inkl. einer bewusst defekten Datei. |
| Findings-Registry/-Review | `services/library_health/findings.py` schreibt ausschließlich die Registry-Datei außerhalb der Library (kein Rename/Move/Delete/Tag-/Cover-Schreiben/Re-Encode) — `test_real_review_action_does_not_touch_library_files` weist das auch für einen echten Review-Vorgang technisch nach. |

Level `LYRICS` (docs/library/LIBRARY_REPAIR.md §6e) berührt den Scanner nicht:
die Genius-Suche und das `©lyr`-Schreiben laufen ausschließlich im
Repair-Layer (`services/library_repair/`), der Scanner liest weiterhin
nur. `tests/test_library_health_readonly_safety.py` bleibt unverändert
grün.

---

## 3. Architektur

Spiegelt das etablierte Muster `services/duplicate/` ↔ `scripts/resolve_duplicates.py`:

```text
services/library_health/
    models.py         Enums + Datencontainer (AnalysisState, Severity, Issue, FileRecord, FileHealth)
    issues.py         stabiles Issue-Code-Register (Default-Severity + Scope + Beschreibung)
    discovery.py      rekursives Auffinden + Pfad-/Struktur-Fakten (nutzt classification.classify_by_path)
    tag_reader.py     read-only I/O-Adapter: Tags (m4a/mp3), ffprobe-Stream, eingebettetes Artwork
    file_analysis.py  reine Funktion (FileRecord, TagData, StreamData, ArtworkData) -> FileHealth
    group_analysis.py reine Funktion (list[FileHealth], file_sha256) -> list[Issue]  (Album/Artist/Duplicate)
    scoring.py        reine Funktion (list[FileHealth], group_issues) -> Health-Section (file/album/artist/library-Score)
    report.py         stabile, versionierte JSON-Struktur + Text-Report (deterministisch sortiert)
    scanner.py        Orchestrierung DISCOVERY -> READ -> ANALYSE -> GROUP-ANALYSE -> SCORING -> REPORT

scripts/library_health_check.py   dünner CLI-Wrapper (CLI -> Config -> Scanner -> Report), keine Fachlogik
```

`file_analysis.py` ist frei von I/O und von einem `GenreMapper`-Import
(Validator wird als Callable injiziert) → vollständig deterministisch und
ohne Fixtures unit-testbar.

### Wiederverwendete bestehende Bausteine

| Zweck | Quelle | Art |
|---|---|---|
| Single/Album-Erkennung am Pfad | `services/duplicate/classification.classify_by_path()` | REUSE |
| Formate | `config.Config.SUPPORTED_FORMATS` / `AUDIO_FORMAT` | REUSE |
| Library-Schema | `utils/filenamefixer.py::build_final_path()` (nur als Referenz gelesen) | REFERENCE |
| MP4-Atom-Namen | deckungsgleich zu `services/metadata/tag_writer.py` (dokumentiert nachgebildet, nicht importiert) | MIRROR |
| Genre-Konvention | `utils/genre_map.GenreMapper.validate_genre()` | REUSE (read-only) |
| Duplicate-Identität | `services/duplicate/classification.py` (`build_candidate`, `group_candidates_by_identity`, MB-ID-/ISRC-Vergleich, `has_album_context_risk`) — dieselbe Normalisierung wie `DuplicateDetector`, inkl. DUP-03 (Remix/Live/Version nicht zusammengeworfen) | REUSE (Domain) |
| Logger | `logger.get_module_logger("library_health")` | REUSE |
| Pillow | bereits Projekt-Dependency (`CoverProcessor`) | REUSE |

`resolution.py` / `execution.py` (KEEP/REMOVE-Entscheidung, Löschung)
werden **nicht** importiert — der Scanner erkennt Duplicate-Kandidaten und
löst sie nie auf (Prompt Abschnitt 17).

---

## 4. Analyse-Dimensionen & Zustände (PR 1)

Pro Datei wird je Dimension ein `AnalysisState` bestimmt — **strikt getrennt**
(Prompt Abschnitt 9): `PRESENT` / `MISSING` / `INVALID` / `PARTIAL` /
`NOT_ANALYZABLE`. *Nicht analysierbar ≠ nicht vorhanden.*

| Dimension | Prüft |
|---|---|
| `metadata` | Artist, Titel, Album, Album-Artist, Jahr (+ Plausibilität), Tracknummer (Kontext!), MB-Recording-/Release-ID, ISRC |
| `genre` | vorhanden / leer / Separator-Konvention (`"; "` vs. `" / "`) / vom `GenreMapper` erkannt |
| `artwork` | eingebettet? dekodierbar? Auflösung ≥ 400 px Kante (`ARTWORK_MIN_EDGE_PX`)? Seitenverhältnis ≤ 5 % von 1:1 (`ARTWORK_SQUARE_TOLERANCE`)? |
| `lyrics` | vorhanden / leer / Platzhalter-Text |
| `audio` | ffprobe: Stream vorhanden? Codec/Bitrate/Dauer, Korruptions-Marker |
| `loudness` | ReplayGain-/Loudness-**Tag**-Existenz/-Format (immer); **zusätzlich** integrierte Lautheit per FFmpeg-loudnorm-Analyse **nur bei `--measure-loudness`** (`LOUDNESS_OFF_TARGET`, read-only, kein Output-File) |
| Struktur/Dateiname | in erwarteter `<Artist>/(Singles\|Jahr - Album)/`-Hierarchie? Dateiname-Stamm ↔ Titel-Tag, verdächtige Zeichen, Endung |
| Multi-Artist | `';'` im Einzelwert, `feat.` im `©ART` statt separatem `ARTISTS`, Duplikate, `©ART` ↔ `ARTISTS`-Freeform ↔ Album-Artist |

### Group-Analyse (PR 2, `group_analysis.py`)

| Ebene | Prüft |
|---|---|
| **Album** (`<Artist>/<Jahr - Album>/`, ≥ 2 Tracks) | Tracknummern-Lücke, doppelte Tracknummer (pro Disc), abweichende Album-/Album-Artist-/Jahr-/Genre-/Release-ID-Tags, Cover mit abweichenden **Abmessungen** |
| **Artist** | Verzeichnisname ↔ dominanter Artist-Tag; mehrere Verzeichnisse, die auf denselben normalisierten Namen abbilden (Schreibvarianten) |
| **Duplicate** | `DUPLICATE_EXACT` (SHA-256 byte-identisch, Größen-Vorfilter), `DUPLICATE_RECORDING` (gleiche MB Recording ID / ISRC), `DUPLICATE_SUSPECTED` (gleicher normalisierter Artist+Titel — Remix/Live/Version bleiben getrennt). Ein Kandidat wird nur in der stärksten Kategorie gemeldet. |

**Compilation-Erkennung** (`_is_compilation_like`): Ordnername matcht `best of / hits / collection / …`, **oder** Album-Artist = „Various Artists", **oder** ≥ 4 Tracks mit je eigener MB-Release-ID. Bei Compilations wird `ALBUM_RELEASE_ID_INCONSISTENT` **nicht** gemeldet und `ALBUM_TRACK_GAP` auf `INFO` herabgestuft (kuratierte Auswahl ist dort der Normalfall).

`ALBUM_COVER_INCONSISTENT` zählt nur **Abmessungs**-Unterschiede — reine Hash-Unterschiede bei gleicher Größe entstehen bereits durch den per-Track-Cover-Abruf und sind kein Signal. `DUPLICATE_SUSPECTED` ist `INFO`/Observation und trägt `details.album_context_risk`. `ALBUM_DUPLICATE_TRACK_NUMBER` ist `ERROR`.

### Wichtig: Observation ≠ Defect (Prompt Abschnitt 22)

Fehlende **optionale** Felder sind `INFO`, kein Qualitätsmangel:

- `LOUDNESS_TAG_MISSING` → **INFO** (die aktuelle Pipeline schreibt bewusst
  keinen ReplayGain-Tag — sie normalisiert die Lautheit vor dem Taggen per
  FFmpeg-loudnorm ohne Nachweis-Tag).
- `LOUDNESS_OFF_TARGET` → **INFO** (**nur bei `--measure-loudness`**). Die
  gemessene integrierte Lautheit weicht — **auch nach Anwendung eines evtl.
  vorhandenen `replaygain_track_gain`** — > 2 dB von −16 LUFS ab. Setzt
  damit einen ReplayGain-fähigen Player voraus (Navidrome). Ein echter
  Playback-Defekt (Track springt beim Shuffle in der Lautstärke); der Fix
  (`--level LOUDNESS`) schreibt **verlustfrei** einen RG-Tag → wie
  `LOUDNESS_TAG_MISSING` Beobachtung, INFO. `details.effective_lufs` /
  `replaygain_track_gain_db`, wenn ein Tag vorhanden ist. Realer Bestand
  2026-09-04: 99/388 (26 %) betroffen, 97 zu laut (Median +5,2 dB, bis
  +7,9 dB; einige mit True Peak > 0 dBFS = clippend), praktisch der gesamte
  makko-Katalog + Levin Liam + 2Pac.
- `META_MB_*_MISSING`, `META_ISRC_MISSING`, `LYRICS_MISSING` → **INFO**.
  `LYRICS_MISSING`/`_EMPTY`/`_INVALID` sind seit Level `LYRICS`
  (docs/library/LIBRARY_REPAIR.md §6e) reparierbar (Genius-Suche, `©lyr`-Tag) —
  die Severity bleibt INFO, weil fehlende Lyrics kein Playback-Defekt
  sind; die Reparatur ist explizit auslösbar, nicht Teil von
  SAFE_AUTOMATIC.
- `META_TRACK_NUMBER_MISSING` → **INFO** bei einer Single, **WARNING** nur im
  Album-Kontext.
- Album-Artist ≠ Artist wird bei Compilation/Playlist **nicht** gemeldet.

**Nach dem Phase-1-Finalaudit (2026-09-04, kalibriert am realen 388-Datei-Bestand)
zusätzlich auf `INFO` herabgestuft:**

- `GENRE_INVALID` → **INFO** — ein Genre-String außerhalb der Projekt-Konvention
  (auch nach `GenreMapper.normalize_genre_name`, z. B. „Alternative Hip Hop",
  „Indie-Pop") ist Tag-Hygiene, kein Qualitätsdefekt; das Genre zeigt sich im
  Player weiterhin. Der Wert ist **korrekt** als nicht-konventionskonform
  erkannt (kein False Positive) — nur die Severity war unverhältnismäßig
  (85 Fälle aus 3 Genre-Strings).
- `ARTWORK_LOW_RESOLUTION` → **INFO**, Schwelle 500 → **400 px** (450–500 px
  Cover wirken noch akzeptabel).
- `AUDIO_VERY_SHORT` → **INFO**, Schwelle 30 → **20 s**, zusätzlich unterdrückt
  bei Titel/Dateiname mit `intro|outro|skit|interlude|…` (der Scanner kann
  Skit ≠ abgeschnittene Datei nicht sicher unterscheiden — Observation, keine
  automatische Aktion).
- `ARTWORK_NON_SQUARE`: 5 %-Toleranz auf `|w−h| / max(w,h)` (1416×1407 = 0,6 %
  ist praktisch quadratisch; echte Fälle: 602×542 = 10 %, 16:9-Stills = 44 %).

**`META_TITLE_NOT_CLEAN` → `WARNING`** (bewusst **nicht** `INFO` wie
`GENRE_INVALID`): der Titel-Tag enthält Reste, die die reale Download-Pipeline
entfernt hätte — umschließende Anführungszeichen (`"Ausreden"`), Produzenten-
Credit (`"ADLIBS" prod. Safecall777`), hängende Klammer (`… (Dir.`),
Marketing-Suffix (`… (Official Video)`), Artist-Präfix. Anders als ein
nicht-konventionelles Genre ist das **falsche Daten im Tag**, nicht nur
Nicht-Konformität: es zeigt sich im Player, im Dateinamen und blockiert die
externe MusicBrainz-Zuordnung (`META_MB_*`). Erkannt **read-only** über
dieselbe Funktion, die die Pipeline nutzt (`utils/title_cleanup.py::
light_title_cleanup`, ausgelagert aus `TitleCleaner`, damit der Scanner
`services/metadata/` nicht in den Import-Graph zieht) — weicht das Ergebnis
vom Ist-Titel ab, ist der Ist-Titel „nicht sauber". Behebung manuell über
„Titel bearbeiten“ (Level 2 `METADATA_REPROCESSING` wurde am 2026-09-27 entfernt). Realer Bestand 2026-09-04: 19 Fälle
(alle echt), Score-Effekt 98,0 → 97,8 — proportional, nicht dominierend.

---

## 5. Issue-Codes

Stabile, maschinenlesbare Codes; zentral registriert in
`services/library_health/issues.py` (Default-Severity + Scope + Beschreibung).
`tests/test_library_health_issues.py` verifiziert, dass jeder vom Analyzer
erzeugte Code registriert ist und kein registrierter Code tot ist.

`INFO` / `WARNING` / `ERROR` / `CRITICAL` — `INFO` beeinflusst später den
Health-Score **nicht** (PR 3).

**Datei-Ebene:** `META_NOT_ANALYZABLE`, `META_ARTIST_MISSING`,
`META_TITLE_MISSING`, `META_TITLE_NOT_CLEAN`, `META_ALBUM_MISSING`, `META_ALBUM_ARTIST_MISSING`,
`META_YEAR_MISSING`, `META_YEAR_INVALID`, `META_GENRE_MISSING`,
`META_TRACK_NUMBER_MISSING`, `META_MB_RECORDING_MISSING`,
`META_MB_RELEASE_MISSING`, `META_ISRC_MISSING`, `ARTWORK_MISSING`,
`ARTWORK_INVALID`, `ARTWORK_LOW_RESOLUTION`, `ARTWORK_NON_SQUARE`,
`LYRICS_MISSING`, `LYRICS_EMPTY`, `LYRICS_INVALID`, `AUDIO_NOT_ANALYZABLE`,
`AUDIO_NO_STREAM`, `AUDIO_CORRUPT`, `AUDIO_LOW_BITRATE`, `AUDIO_VERY_SHORT`,
`LOUDNESS_TAG_MISSING`, `LOUDNESS_TAG_INVALID`, `LOUDNESS_TAG_PARTIAL`,
`LOUDNESS_OFF_TARGET`,
`STRUCTURE_INVALID_PATH`, `STRUCTURE_FILE_OUTSIDE_HIERARCHY`,
`FILENAME_TITLE_MISMATCH`, `FILENAME_SUSPICIOUS`,
`FILENAME_EXTENSION_UNEXPECTED`, `MULTI_ARTIST_SUSPICIOUS`,
`MULTI_ARTIST_INCONSISTENT`, `MULTI_ARTIST_DUPLICATE`, `GENRE_EMPTY`,
`GENRE_INVALID`, `GENRE_DELIMITER_INCONSISTENT`.

*(`LYRICS_*` sind seit Level `LYRICS` in docs/library/LIBRARY_REPAIR.md §6e
reparierbar — Scanner und Severity unverändert, nur das Planner-Mapping
hat sich geändert.)*

**Album-Ebene:** `ALBUM_TRACK_GAP`, `ALBUM_DUPLICATE_TRACK_NUMBER`,
`ALBUM_NAME_INCONSISTENT`, `ALBUM_ARTIST_INCONSISTENT`,
`ALBUM_YEAR_INCONSISTENT`, `ALBUM_GENRE_INCONSISTENT`,
`ALBUM_RELEASE_ID_INCONSISTENT`, `ALBUM_COVER_INCONSISTENT`.

**Artist-Ebene:** `ARTIST_DIR_TAG_MISMATCH`, `ARTIST_NAME_VARIANTS`.

**Library-Ebene:** `DUPLICATE_EXACT`, `DUPLICATE_RECORDING`, `DUPLICATE_SUSPECTED`.

---

## 5a. Health-Score (PR 3, `scoring.py`)

**Deterministisch, reproduzierbar, dokumentiert** — dieselbe Library im
selben Zustand ergibt denselben Score. Keine versteckten/dynamischen
Gewichte (Prompt Abschnitt 23).

Jeder Score startet bei 100 und wird um eine **feste Strafe pro Issue**
reduziert, ausschließlich nach dessen Severity:

| Severity | Strafe |
|---|---|
| `CRITICAL` | −40 |
| `ERROR` | −15 |
| `WARNING` | −4 |
| `INFO` | **0** (Beobachtung, kein Defekt) |

```text
file_health_score    = clamp(100 − Σ Strafe(Datei-Issues))
album_health_score   = clamp(Ø file_health_score der Album-Tracks − Σ Strafe(Album-Issues))
artist_health_score  = clamp(Ø file_health_score der Artist-Dateien − Σ Strafe(Artist-Issues))
library_health_score = clamp(Ø aller file_health_scores − min(15, 0.5 · Σ Strafe(Library-Issues)))
clamp(x) = auf [0, 100] begrenzt, 1 Nachkommastelle
```

Der Library-Issue-Abzug (Duplicate-Gruppen) ist bei −15 gedeckelt — viele
`SUSPECTED`-Kandidaten (INFO, Strafe 0) oder einige `EXACT`-Dubletten sollen
die Library nicht auf 0 ziehen (Aufräum-Kandidaten, kein Totalschaden).

Status-Bänder (nur Darstellung): `≥ 90 EXCELLENT` · `≥ 75 GOOD` · `≥ 50 FAIR` · `≥ 25 POOR` · `< 25 CRITICAL`.
Die exakte Gewichts-Tabelle steht zusätzlich im Report unter `health.weights`.

## 6. JSON-Report-Schema (`schema_version` 1.0)

```jsonc
{
  "schema_version": "1.0",
  "scanner_version": "1.0",
  "scan":   { "started_at": "...", "completed_at": "...", "duration_seconds": 0,
              "pending_analyses": [] },
  "library":{ "root": "...", "files": 0, "artists": 0, "albums": 0 },
  "health": { "score": 0.0, "status": "EXCELLENT|GOOD|FAIR|POOR|CRITICAL",
              "weights": { "severity_penalty": {...}, "library_issue_factor": 0.5,
                           "library_issue_max_deduction": 15.0, "status_bands": {...} } },
  "statistics": {
     "total_files": 0, "total_artists": 0, "total_albums": 0,
     "healthy_files": 0, "files_with_warnings": 0, "files_with_errors": 0,
     "files_not_analyzable": 0,
     "missing_metadata": 0, "missing_artwork": 0, "missing_lyrics": 0,
     "missing_loudness": 0, "structure_problems": 0, "audio_problems": 0,
     "duplicate_groups": 0,
     "duplicate_groups_by_kind": { "exact": 0, "recording": 0, "suspected": 0 },
     "album_inconsistencies": 0, "artist_inconsistencies": 0,
     "issues_by_code": { "...": 0 }, "issues_by_severity": { "...": 0 },
     "genre_distribution": { "...": 0 }
  },
  "issues": [ { "issue_code": "...", "severity": "...", "scope": "file|album|artist|library",
               "path": "...", "artist": "...", "album": "...", "title": "...",
               "message": "...", "details": {}, "confidence": null,
               "related_files": [] } ],
  "artists": [ { "artist": "...", "file_count": 0, "album_count": 0,
                 "health_score": 0.0, "issue_codes": [...] } ],
  "albums":  [ { "artist": "...", "album": "...", "file_count": 0,
                 "health_score": 0.0, "issue_codes": [...] } ],
  "files":   [ { "relative_path": "...", "states": {...}, "issue_codes": [...],
                 "file_health_score": 0.0, "artist": "...", "album": "...", "...": "..." } ]
}
```

**Determinismus (Prompt Abschnitt 35):** Dateien nach `relative_path`,
Issues nach (Severity absteigend, Code, Pfad). Nur die Zeitstempel variieren.

`statistics.genre_distribution` zählt Genres über alle Dateien, aufgeteilt
per Mehrfach-Genre-Konvention (`_split_genres()` in `file_analysis.py`,
dieselbe Separator-Erkennung wie bei `GENRE_DELIMITER_INCONSISTENT`) — ein
Track mit `"Pop; Rock"` zählt für beide Genres. Leere/fehlende Genre-Werte
fließen nicht ein. Grundlage für die Library-Statistics-Ansicht (Phase 3, P1.1).

---

## 7. Bekannte Grenzen (bewusst)

- **Kein Deep-Audio-Decode** im Standardlauf — `AUDIO_CORRUPT` wird nur bei
  eindeutigen ffprobe-Fehlermarkern gemeldet (Performance, Prompt Abschnitt 27).
- **SHA-256** wird nur für Dateien mit **identischer Größe** berechnet
  (byte-identische Dateien haben zwingend dieselbe Größe — vollständiger,
  billiger Vorfilter, Prompt Abschnitt 27).
- **Kein Navidrome-Abgleich** — nicht Teil dieser Phase (Prompt Abschnitt 30).
- Nur `.m4a/.mp4` (voll) und `.mp3` (best-effort); `.ogg/.opus` werden
  gefunden, aber ohne Tag-/Artwork-Detailanalyse (die Produktions-Pipeline
  schreibt ausschließlich `.m4a`).
- **Compilation-Erkennung** ist heuristisch: unbenannte Bootleg-/Posthum-
  Compilations ohne „Best Of"/„Hits" im Ordnernamen, ohne „Various Artists"
  und ohne die MB-Release-ID-Signatur bleiben `ALBUM_TRACK_GAP` = `WARNING`
  (real beobachtet: 2Pac „Immortal", „One Nation", „2Pac Pac Is Back").
- `ALBUM_TRACK_GAP` bei echten Studio-Alben kann auch schlicht „noch nicht
  alle Tracks heruntergeladen" bedeuten — der Scanner unterscheidet das nicht.

---

## 8. Tests

| Datei | Deckt ab |
|---|---|
| `tests/test_library_health_discovery.py` | Formate, Sortierung, Section/Single/Album, Symlink-Skip |
| `tests/test_library_health_tag_reader.py` | echte m4a: Tags/Artwork/ffprobe, defekte Datei |
| `tests/test_library_health_file_analysis.py` | jede Dimension als pure Unit (synthetische Eingaben) |
| `tests/test_library_health_group_analysis.py` | Album-Gap/Dublette/Disc, Artist-Varianten, Duplicate EXACT/RECORDING/SUSPECTED, DUP-03 (Remix ≠ Duplikat) |
| `tests/test_library_health_scoring.py` | feste Gewichts-Tabelle, INFO ohne Wirkung, Clamp, Determinismus, Album-/Artist-/Library-Aggregation, Deckelung, Status-Bänder |
| `tests/test_library_health_issues.py` | Register-Vollständigkeit/-Stabilität |
| `tests/test_library_health_report.py` | Schema, Sortierung, Determinismus, Statistik-Buckets, `render_summary_markdown()` (Grundstruktur, ERROR/WARNING/INFO-Darstellung, Confidence-Trennung, Top-5-Genres, leerer Report, Determinismus, keine Hardcodes, Findings-Statusabschnitte + Rückwärtskompatibilität ohne Findings) |
| `tests/test_library_health_findings.py` | Finding-ID (stabil/reihenfolgeunabhängig/Unicode), Lifecycle (OPEN/RESOLVED/FALSE_POSITIVE/RESOLVED_BY_SCAN), Merge über mehrere Scans (Reopen, FALSE_POSITIVE-Stabilität, Identitätswechsel), Persistenz/Korruptions-Recovery, Score-Unabhängigkeit, Determinismus, Kategorie-Gruppierung (Severity-Reihenfolge inkl. SUSPECTED) + Batch-Review |
| `tests/test_library_health_review_cli.py` | Kategoriebasierte Review-CLI (Y/F/S je Kategorie, Einzelreview R/F/S/Q, Batch-Bestätigung positiv/negativ, große Kategorien, Mixed-Status, Summary, Unicode, Wiederholung) |
| `tests/test_library_health_review_handler.py` | Telegram-Review-Handler (Severity-/Kategorie-Auswahl, Einzelreview, Batch-False-Positive, Stale-Callback-Absicherung, korrupte Registry) |
| `tests/test_rich_menu_review.py` | Menüpunkt-Registrierung + Admin-Gating/Dispatch-Ebene für `review:*` |
| `tests/test_library_health_readonly_safety.py` | **SHA256/mtime/size/Pfade vorher==nachher**, CLI-Subprozess (inkl. Findings-Registry), Import-Graph, abgelehnte Mutations-Flags, echter Review-Vorgang ohne Library-Mutation |
| `tests/test_review_repair_readonly_safety.py` | Vollständige Review-Session + Repair-Preview gegen eine isolierte Test-Library, SHA-256-Vergleich vorher==nachher (Struktur/Metadaten/Audio/Cover in einem Wert) |
| `tests/test_library_health_score_history.py` | Health-Score-Verlauf: Append/Read, Reihenfolge, `limit`, korrupte/leere Zeilen, `None`-Score (Abschnitt 9) |

---

## 9. Health-Score-Verlauf (Chat-Charakterisierung 2026-09-15)

Bisher wurde bei jedem Scan ausschließlich `library_health_report.json`
überschrieben — ein reiner Snapshot, keine Historie. Seit dieser Phase
schreibt `scripts/library_health_check.py` zusätzlich (fünfte, rein
additive Ausgabedatei) einen Verlaufs-Eintrag an
`library_health_score_history.jsonl` (append-only JSONL,
`{"timestamp", "score", "status", "total_issues", "total_files"}` pro
Zeile) — siehe `services/library_health/score_history.py`.

**Architektur-Entscheidung:** `append_score_history()` wird bewusst NICHT
von `services/library_health/scanner.py` selbst aufgerufen, sondern nur
vom CLI-Skript nach dem JSON-Write — der reine, lesende Scan-Kern bleibt
dadurch frei von jeglichem Schreibzugriff (siehe
`tests/test_library_health_readonly_safety.py::
test_scanner_import_graph_has_no_writer_modules()`, unverändert grün).
`doctor_runner.run_health_scan()` startet genau dieses Skript als
Subprozess — jeder Telegram-Scan (MusicBot Doctor, Reparaturvorschläge,
Verification-Rescans nach einer Reparatur) landet dadurch automatisch
mit im Verlauf, ohne einen zweiten Aufrufer zu benötigen.

**Telegram-Anzeige:** `handlers/library_doctor_handler.py` zeigt nach
jedem Scan einen neuen Button „📈 Score-Verlauf" — rein lesend (kein
neuer Scan), zeigt die letzten 15 Einträge mit Trendpfeil (🔼/🔽/▪️)
gegenüber dem jeweils vorherigen Scan sowie die Gesamtveränderung seit
dem ältesten angezeigten Scan.

**Bewusste Grenze:** da es aktuell keinen periodischen/automatischen
Health-Scan gibt (nur manuell über Telegram, Control Center oder CLI ausgelöst), hat der
Verlauf nur so viele Punkte, wie tatsächlich gescannt wurde — kein
festes Zeitintervall. Ein periodischer Auto-Scan wäre eine eigene,
spätere Entscheidung.

**CLI:** `--score-history <Pfad>` überschreibt den Default
(`<BASE_DIR>/cache/data/library_health_score_history.jsonl`) — genutzt
von `tests/test_library_health_readonly_safety.py`, um reale
Produktionsdaten während Tests nicht zu berühren.

**Tests:** `tests/test_library_health_score_history.py` (10 Tests),
`tests/test_library_doctor_handler.py::TestHandleScoreHistory`/
`TestFormatScoreHistory` (8 Tests: Admin-Gate, Trendpfeile, Delta-Vorzeichen,
Reihenfolge neueste-zuerst).

---

## 10. Duplikat-Check — höher-bitratige Duplikate (Chat-Charakterisierung 2026-09-15)

Siehe `docs/library/LIBRARY_REPAIR.md` §13 für die vollständige Beschreibung —
nutzt die bereits bestehende, gehärtete Klassifikations-/Resolution-
Engine aus `scripts/resolve_duplicates.py`
(`docs/audits/DUPLICATE_RESOLUTION_ARCHITECTURE_2026-09-01.md`), NICHT den
Health-Scanner selbst. Der Health-Scanner meldet Duplikate weiterhin nur
als `DUPLICATE_EXACT`/`DUPLICATE_RECORDING`/`DUPLICATE_SUSPECTED`-Issues
(Abschnitt 5) — unverändert.

## Zugehörige Dokumentationen

[Library-Pflege](../LIBRARY_MANAGEMENT.md) · [Library Repair](LIBRARY_REPAIR.md) · [Index](../INDEX.md)
