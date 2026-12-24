# MusicBot — Metadata Reprocessing Tool

> **ENTFERNT (CC-LIB-FINAL, 2026-09-27).** Dieses Tool
> (`scripts/reprocess_artist_metadata.py`) sowie der zugehörige
> Repair-Level 2 (`METADATA_REPROCESSING`, `services/library_repair/
> executor.py::apply_level2()`), `services/metadata/track_reprocessor.py`,
> `services/metadata/reprocessing_runner.py` und das Telegram-Menü
> „🔧 Reprocessing" existieren im aktuellen Code nicht mehr. Grund: die
> volle Neuverarbeitung lief automatisch über die Pipeline und konnte
> dabei manuell gesetzte Artist-/Titel-/Album-/Genre-Tags überschreiben —
> nicht vereinbar mit der Zielarchitektur, in der manuelle
> Metadaten-Änderungen dauerhaft erhalten bleiben (siehe
> `docs/LIBRARY_REPAIR.md` §6a). Dieses Dokument bleibt unverändert als
> historische Referenz auf das entfernte Sicherheitsmodell/CLI erhalten.

`scripts/reprocess_artist_metadata.py` ist das offizielle, wiederverwendbare
Werkzeug, um bestehende, bereits in der Produktions-Library vorhandene
Audiodateien eines Artists erneut durch die aktuelle MusicBot-Metadata-
Pipeline laufen zu lassen — vollständig isoliert von der Produktion.

Technische Referenz und erster, vollständig durchgeführter Validierungslauf:
[`docs/archive/METADATA_REPROCESSING_TEST_CHAPO102.md`](archive/METADATA_REPROCESSING_TEST_CHAPO102.md).

---

## 1. Zweck

Bestehende Library-Dateien altern: Genre-Mapping-Regeln, Cover-Quellen,
MusicBrainz-Daten und die Tag-Schreiblogik selbst entwickeln sich weiter
(siehe TAG-01, META-11, MB-01). Dieses Tool erlaubt es, bereits
heruntergeladene Tracks gezielt gegen den *aktuellen* Stand dieser Pipeline
zu validieren und zu aktualisieren, ohne sie neu herunterzuladen und ohne
die Produktions-Library direkt anzufassen.

> **Kern ausgelagert (2026-09-04):** Die eigentliche Pro-Datei-Pipeline-
> Orchestrierung (`process_file()` + `snapshot()` + alle Helfer) liegt jetzt
> in `services/metadata/track_reprocessor.py` — **verhaltensgleich**, dieses
> Script re-importiert sie in seinen Namespace (die importlib-geladenen
> Tests laufen unverändert). Grund: der Library-Repair-Executor
> (`services/library_repair/executor.py::apply_level2`) nutzt denselben Kern
> in-process mit der echten `config.Config` (Nutzer-Entscheidung „Option 2a",
> `docs/LIBRARY_REPAIR.md` §6a). Dieses Script behält seine
> `ALLOWED_ROOT = /tmp/musicbot_test`-Path-Safety, den `ReprocessLogger` und
> die Post-Run-Snapshots; das Telegram-Aufrufmodell (§2a, nur Subprozess)
> ist unberührt.

## 2. Sicherheitsmodell

```text
Produktions-Library (/mnt/musik_bilder/library)   → READ-ONLY, niemals beschrieben
Test-Input   (/tmp/musicbot_test/metadaten/<ARTIST>) → einzig erlaubter Input
Test-Output  (dieselbe Stelle, in-place aktualisiert) → einzig erlaubter Output
Test-Ziel nach manueller Pruefung (/tmp/musicbot_test/libary/<ARTIST>)
    → NIEMALS automatisch, ausschliesslich manueller Transfer nach Freigabe
```

Erzwungen durch `validate_input_path()`:

- Input muss existieren, ein Verzeichnis sein und real (`.resolve(strict=True)`,
  loest Symlinks vollstaendig auf) unterhalb von `--metadaten-root`
  (Standard `/tmp/musicbot_test/metadaten`) liegen.
- Input darf nicht die Wurzel selbst sein (ein konkretes Artist-Verzeichnis
  ist Pflicht).
- Ein expliziter, eigener Guard verweigert jeden Pfad, der (auch über einen
  Symlink) auf die Produktionsbibliothek zeigt.
- Path Traversal (`..`) wird durch `.resolve()` aufgeloest und faellt damit
  automatisch unter die obigen Grenzpruefungen.
- Jede einzelne gefundene Datei wird zusaetzlich per
  `validate_file_within_root()` erneut geprueft (Symlink-Schutz auf
  Dateiebene) — eine verdaechtige Datei wird uebersprungen und protokolliert,
  bricht aber nicht den gesamten Lauf ab.

Das Tool importiert ausschliesslich `config_test.Config` (isolierte
Testkonfiguration, siehe TESTENV-01), niemals `config.Config`. Ein Assert
beim Start verifiziert `Config.BASE_DIR == "/tmp/musicbot_test"`.

### 2a. Aufrufmodell: nur eigenstaendiger Subprozess (verbindlich)

`EnhancedMetadataProcessor`, `ArtistNormalizer` und `GenreMapper` (alle drei
von `SingletonMixin`, `utils/singleton.py`) sind prozessweite Singletons -
"First Mover gewinnt", jede spaetere Konstruktion mit anderen Args wird
stillschweigend ignoriert. Als eigenstaendiger CLI-Subprozess ist das
harmlos: jeder Lauf bekommt einen frischen Python-Prozess, der
`config_test.Config`-Assert oben gewinnt garantiert als First Mover.

**Dieses Tool darf deshalb niemals in-process aus einem bereits laufenden
Bot-Prozess heraus aufgerufen werden** (z. B. `await reprocess_artist_
metadata.main()` direkt in einem Telegram-Handler) - der Bot haette diese
Klassen zu diesem Zeitpunkt laengst mit der echten `config.Config`
konstruiert, und das Skript wuerde trotz importiertem `config_test.Config`
unbemerkt die produktive Instanz zurueckbekommen (Schreibzugriff auf echte
`mapping/auto_learned_*.json` statt der isolierten Testumgebung;
`processor.aclose()`/`processor.cleanup()` am Skriptende wuerden zusaetzlich
Ressourcen der noch laufenden Produktivinstanz abreissen). Die Telegram-
Menue-Integration (`services/metadata/reprocessing_runner.py::
run_reprocessing()`, siehe `docs/MusicBot_TELEGRAM_MENU_SYSTEM.md`
Abschnitt 5) startet dieses Tool deshalb ausschliesslich als
eigenstaendigen Subprozess (`asyncio.create_subprocess_exec`), genau wie
die CLI-Nutzung - nicht in-process importieren/aufrufen.

Als zusaetzliches, aktives Sicherheitsnetz (nicht als Ersatz fuer die
Subprozess-Regel oben) prueft `assert_processor_singletons_are_fresh()` in
`main()` unmittelbar vor der `EnhancedMetadataProcessor`-Konstruktion, ob
eine dieser drei Klassen in diesem Prozess bereits initialisiert wurde, und
bricht andernfalls sofort mit `SingletonSafetyError` ab, bevor irgendeine
Datei angefasst wird.

`sys.exit(1)` wird nur noch im CLI-Entry-Point (`if __name__ ==
"__main__"`) verwendet - `main()` selbst wirft bei ungueltigem `--input`
regulaer `PathSafetyError` (nicht mehr `sys.exit()`/`SystemExit`, das auch
von einem `except Exception` in einem kuenftigen in-process-Aufrufer nicht
gefangen wuerde und den gesamten Bot-Prozess beenden koennte).

## 3. CLI

```bash
python scripts/reprocess_artist_metadata.py --input /tmp/musicbot_test/metadaten/ARTIST
```

Optionen:

| Flag | Bedeutung | Standard |
|---|---|---|
| `--input` (Pflicht) | Vollstaendiger Pfad zum Artist-Testverzeichnis | — |
| `--dry-run` | Nur analysieren, keine Datei veraendern | aus |
| `--metadaten-root` | Erlaubte Wurzel fuer `--input` | `/tmp/musicbot_test/metadaten` |
| `--production-root` | Nur-lesend fuer den automatischen Post-Run-Safety-Check | `/mnt/musik_bilder/library` |
| `--no-production-check` | Production-Protection-Vergleich auslassen | aus |

## 4. Dry-Run

```bash
python scripts/reprocess_artist_metadata.py --input .../ARTIST --dry-run
```

Fuehrt die komplette Analyse durch (Artist-Normalisierung, Title-Cleaning,
Genre-/MusicBrainz-Anreicherung, Lyrics-Suche, Cover-Suche, geplanter
Rename) und protokolliert das Ergebnis — schreibt aber **keinen** Tag,
**kein** Cover, benennt **keine** Datei um und ruft **keine**
Audioverarbeitung auf. Nach einem Dry-Run ist die Datei byteidentisch zum
Ausgangszustand (mtime, Audio-Essenz-Hash unveraendert).

## 5. Metadata-Pipeline

Fuer jede vorhandene `.m4a`-Datei wird ausschliesslich bestehende
Produktionslogik wiederverwendet — dieselben Klassen, die
`EnhancedMetadataProcessor._do_init()` fuer den Download-Workflow
verdrahtet:

```text
Bestehende Datei
    ↓ mutagen (Read)
BEFORE SNAPSHOT
    ↓
ArtistNormalizer.normalize()           (Artist/Feature-Artists)
TitleCleaner.light_title_cleanup()     (Titel-Idempotenz-Check)
GenreProcessor.determine_genre_with_fallbacks()  (Genre + MusicBrainz-IDs)
LyricsProcessor.fetch_lyrics_with_fallback()     (Lyrics, immer neu)
CoverProcessor.get_cover_art()                   (Cover, immer neu)
    ↓
TagWriter.write_tags()                 (echter, atomarer Produktions-Writer)
    ↓ mutagen (Read, neu von Platte)
AFTER SNAPSHOT
```

**Bewusst NICHT verwendet:**
`EnhancedMetadataProcessor.process_single_track()` bzw.
`FilenameFixerTool.move_to_library()` — beide sind untrennbar mit dem
Download-Workflow verzahnt (Zielpfad-Neuberechnung aus dem frisch
normalisierten Artist-Namen, unconditional
`AudioEnhancer.normalize_loudness()`-Aufruf). Beides ist fuer Reprocessing
bestehender, bereits korrekt einsortierter Dateien nicht sicher, siehe
Abschnitt 7.

Album/Jahr werden **nicht** ueber `AlbumProcessor.determine_album_info()`
neu bestimmt (diese Methode ist fuer Download-Zeit-Metadaten aus
Playlist/yt-dlp gebaut und faellt bei fehlenden Kandidaten auf das aktuelle
Kalenderjahr zurueck) — die bereits vorhandenen Album-/Jahr-Tags werden als
Vertrauensbasis uebernommen, aber nicht mehr ungeprueft. Die Album-Regel
unterscheidet sich seit 2026-09-03 zwischen Singles- und Album-Tracks
(`is_singles`, anhand des Parent-Ordnernamens bestimmt, siehe Abschnitt 9):

- **Singles-Ordner:** das Album ist per Definition IMMER identisch zum
  bereits bereinigten Titel (`clean_title`) — ein Nutzer-Fund 2026-09-03
  (Artist "Möwe", ueber die Telegram-Reprocessing-Integration
  reproduziert) zeigte, dass ein vorhandenes, davon abweichendes
  Album-Tag sonst stehen bleibt, obwohl eine Einzelveroeffentlichung
  fachlich kein eigenstaendiges Album hat. Ein vorhandenes Album-Tag wird
  fuer Singles deshalb NICHT mehr gelesen/bereinigt, sondern immer durch
  `clean_title` ersetzt.
- **Album-Ordner (mit Tracknummer):** ein vorhandenes Album-Tag bleibt
  weiterhin massgeblich und durchlaeuft dieselbe Bereinigung wie der Titel
  (`TitleCleaner.light_title_cleanup()`, ohne Artist-Praefix-Entfernung) —
  Nutzer-Fund 2026-09-02 (Artist "makko"): reale Bestandsdateien haben so
  gut wie immer bereits ein Album-Tag (meist eine 1:1-Kopie des
  urspruenglich dirty Titels, z. B. `'"Bequem"'`), das ohne diese
  Bereinigung fuer immer dirty geblieben waere. Fehlt ein Album-Tag
  komplett, fungiert der bereinigte Titel als Fallback.

**Remix-Zusatz (`strip_remix_suffix()`):** ein abschliessendes
`(...Remix...)`-Klammerpaar wird aus dem TITEL selbst entfernt (nicht nur
aus dem Album-Fallback) — Nutzer-Entscheidung 2026-09-03, reproduziert
ueber die Telegram-Reprocessing-Integration (Artist "Möwe", Track "Blauer
Tag (Robin Schulz Remix)"): ursprünglich (2026-09-02) sollte nur das
Album bereinigt werden, der Titel-Tag unveraendert bleiben. Bewusst
umgekehrt, um dieselbe Regel wie die echte Download-Pipeline zu
verwenden (`utils/youtube_parser.py::parse_youtube_title()` Schritt 7,
`_clean_bracket_content(song_title, preserve_remix=False)`, entfernt den
Remix-Zusatz dort ebenfalls aus dem finalen Titel). Da `clean_title`
sowohl fuer den Titel-Tag als auch fuer den Dateinamen (Abschnitt 9) und
den Singles-Album-Wert verwendet wird, betrifft die Bereinigung
automatisch alle drei — inklusive Umbenennung bestehender Dateien mit
Remix-Zusatz im Namen (bewusste Nutzer-Entscheidung: "konsequent wie die
Download-Pipeline").

## 5a. Fehlerisolierung (Phase 1, 2026-09-02)

Ein fehlerhafter Track darf nicht den gesamten Artist-Lauf abbrechen, sofern
ein isoliertes Weiterarbeiten fachlich möglich ist. `process_file()` liest
den BEFORE-Snapshot (inkl. `mutagen.mp4.MP4(path)`) in einem eigenen
`try`/`except` **vor** der eigentlichen Metadaten-Pipeline — eine
unlesbare/beschädigte `.m4a`-Datei (mutagen wirft z. B.
`MP4StreamInfoError`) wird dadurch als `status: "error"` protokolliert und
übersprungen, die übrigen Dateien des Artists werden trotzdem verarbeitet.
Vor Phase 1 propagierte eine solche Exception ungefangen aus
`process_file()` heraus und brach die gesamte `for`-Schleife in `main()`
ab — alle noch nicht verarbeiteten Dateien blieben dabei unverarbeitet und
ungemeldet.

## 6. Cover-Reprocessing

Die Cover-Suche laeuft fuer **jede** Datei, auch wenn bereits ein Cover
eingebettet ist — es gibt keinen Skip-Pfad. Ergebnis wird als eine von vier
Aktionen protokolliert:

- `ADD` — vorher kein Cover, jetzt eines gefunden
- `REPLACE` — vorhandenes Cover durch ein anderes ersetzt (Ranking lieferte
  einen abweichenden Treffer)
- `KEEP` — Suche lief, identisches Ergebnis wie zuvor zurückerhalten
- `UNAVAILABLE` — keine Quelle lieferte ein Cover

Es wird ausschliesslich die bestehende `CoverProcessor`-Ranking-Logik
verwendet, keine neue Vergleichslogik "altes vs. neues Cover" (die
Produktions-Pipeline kennt dieses Konzept nicht — auch beim normalen
Download wird schlicht das beste gefundene Ergebnis verwendet).

## 7. Audio-Sicherheit (absolut)

`AudioEnhancer` / `normalize_loudness()` wird an keiner Stelle importiert
oder aufgerufen — verifiziert per Test
(`tests/test_reprocess_artist_metadata.py::TestProcessFileEndToEnd::test_no_audio_reencoding_module_never_imports_audio_enhancer`).
Der Audio-Stream wird ausschliesslich lesend behandelt.

Fehlt ReplayGain/Loudness, wird das als `UNRESOLVED` dokumentiert statt
nachcodiert:

```text
ReplayGain/Loudness fehlt. Aktuelle Nachruestung wuerde verlustbehaftetes
Audio-Re-Encoding erfordern (AudioEnhancer.normalize_loudness() ist die
einzige im Repository vorhandene Implementierung). Ausserhalb des sicheren
Reprocessing-Scopes. Keine Audioaenderung durchgefuehrt.
```

Jeder Lauf beweist Audio-Unveraendertheit auf zwei Arten:

1. Container-Stream-Parameter (`ffprobe`): Codec/Sample-Rate/Channels/
   Duration vor/nach identisch (die zusaetzlich gelieferte "format bitrate"
   wird bewusst NICHT als Indikator verwendet — sie verschiebt sich bei
   jeder Cover-/Tag-Groessenaenderung, unabhaengig vom Audio-Stream selbst).
2. Audio-Essenz (`ffmpeg -map 0:a -f md5`, dekodiertes PCM gehasht) vor UND
   nach jedem Tag-Write — vollstaendig im Tool selbst enthalten, keine
   externe Referenzdatei noetig.

## 8. Multi-Artist

Ausschliesslich bestehende Logik: `split_main_and_featuring()`
(`services/metadata/models.py`, identisch zur Produktionslogik in
`EnhancedMetadataProcessor`) trennt zusammengeklebte Legacy-Artist-Strings
(z. B. `"CHAPO102; Gustav"` als ein Tag-Wert, TAG-01-Altlast) in einzelne
Namen auf. Nach dem Schreiben wird `©ART`, das
`----:com.apple.iTunes:ARTISTS`-Freeform-Feld und `album_artist` erneut
direkt von der Platte gelesen und validiert.

## 8a. Genre-Downgrade-Schutz (Phase 1, 2026-09-02)

Eine frische `determine_genre_with_fallbacks()`-Antwort ist normales
Antwortverhalten externer Quellen (MusicBrainz/Last.fm/Mapping) und kann —
ohne dass etwas fehlerhaft ist — diesmal **weniger** Genre-Werte liefern
als bereits im `©gen`-Tag stehen (z. B. aus einem früheren, reichhaltigeren
Lauf). Analog zur bereits bestehenden MB-IDs-Regel unten wird ein bereits
reichhaltigerer bestehender Genre-Tag dadurch nicht ersetzt — der
Genre-Tag-Schreibvorgang wird für diese Datei übersprungen (der bestehende
Wert bleibt exakt erhalten) und als `UNRESOLVED` protokolliert.
`count_existing_genre_entries()` erkennt dabei sowohl den aktuellen
`"; "`-Separator als auch den älteren `" / "`-Separator (siehe Abschnitt 5,
TagWriter-Separator-Wechsel 2026-09) — reale Bestandsdateien der
Produktions-Library können je nach letztem Tagging-Zeitpunkt beides
enthalten. Liefert die frische Bestimmung gleich viele oder mehr Werte,
greift der Schutz nicht — eine echte Verbesserung wird normal geschrieben.

## 8b. Produzenten-Credit-Bereinigung (Phase 1, 2026-09-02)

`strip_producer_credit()` entfernt einen abschliessenden Produzenten-
Credit direkt aus dem TITEL selbst (anders als der Album-Fallback in
Abschnitt 8a, der nur den Album-Wert betrifft) —
`'"ADLIBS" prod. Safecall777'` → `'"ADLIBS"'`. Deckt sowohl die
geklammerte Form (`"(prod. by X)"`) als auch die klammerlose,
trennerlose Form ab. Live-Fund: selbst `utils.youtube_parser.
parse_youtube_title()` (die volle Download-Pipeline) erkennt die
klammerlose Form nicht — ein eigenständiger, bestehender Fund in der
Produktionslogik, der hier bewusst NUR für dieses Reprocessing-Tool
behoben wurde (siehe `docs/FINDINGS_INDEX.md`). Bleibt nach dem Strip
nichts Sinnvolles übrig, wird der Originaltitel unverändert verwendet.

## 9. Title Cleaning / Dateinamen-Sicherheit

Ein Rename findet **ausschliesslich** innerhalb desselben
Parent-Verzeichnisses statt (`path.with_name(...)` — aendert das
Verzeichnis strukturell nie). Vor jedem Rename:

- Ziel existiert bereits und ist eine andere Datei? → **kein Rename**,
  `UNRESOLVED`
- Endung unveraendert? (immer, Endung wird nie neu bestimmt)
- Parent-Verzeichnis unveraendert? (strukturell garantiert, zusaetzlich per
  Assertion abgesichert)

Stem und Endung werden **getrennt** sanitisiert (`sanitize_filename()` nur
auf den Stem angewendet) — eine fruehere Version dieses Tools sanitisierte
Stem+Endung zusammen, wodurch ein durch ein illegales Zeichen (z. B. `?`)
erzeugtes Leerzeichen vor der Endung stehenblieb (`"...GESEHEN .m4a"`,
real aufgetreten und korrigiert, siehe
`docs/archive/METADATA_REPROCESSING_TEST_CHAPO102.md`).

**UNRESOLVED statt automatischer Korrektur:** enthaelt der Title-Tag
Zeichen, die `sanitize_filename()` aus dem Dateinamen entfernen wuerde
(z. B. `?`), wird dies unabhaengig vom tatsaechlichen Rename-Ergebnis als
`UNRESOLVED` protokolliert — die Diskrepanz zwischen Tag-Inhalt und
Dateiname soll einem Menschen auffallen, nicht automatisch "geloest"
werden.

## 10. Logging

Live nachvollziehbar (`tail -f`), jede Zeile wird sofort geflusht:

```text
/tmp/musicbot_test/metadata_reprocessing_<ARTIST>_<TIMESTAMP>.log
```

Struktur pro Datei: `FILE START` → `BEFORE SNAPSHOT` → `METADATA PIPELINE`
(ArtistNormalizer/TitleCleaner/GenreProcessor/MusicBrainz/Multi-Artist/
LyricsProcessor/CoverProcessor) → `TagWriter` → `AFTER SNAPSHOT` →
`CHANGES` → `UNRESOLVED` → `FINAL RESULT`. Emojis dienen ausschliesslich
der Lesbarkeit, alle technischen Werte bleiben eindeutig als Klartext
vorhanden. Es werden nie API-Keys, Tokens, Cookies, Passwoerter oder
Authorization-Header geloggt.

## 11. Unresolved-Klassifizierung

Ein bewusst nicht geaenderter Fall ist **nicht** automatisch `UNCHANGED`.
Wird eine Korrektur unterlassen, weil sie nicht sicher/eindeutig moeglich
ist, zaehlt der Fall als `UNRESOLVED` — unabhaengig davon, ob sonst noch
etwas an der Datei geaendert wurde. Aktuell zwei automatisch erkannte
Faelle (`check_unresolved()`):

1. Fehlendes ReplayGain/Loudness (Abschnitt 7)
2. Title-Tag enthaelt fuer Dateinamen illegale Zeichen (Abschnitt 9)

Weitere `UNRESOLVED`-Gruende koennen situativ waehrend der
Rename-Pruefung entstehen (Kollision, Parent-Mismatch), aus dem
Genre-Downgrade-Schutz (Abschnitt 8a) oder aus einer
Audiointegritaets-Abweichung (sollte nie auftreten, siehe Abschnitt 7 —
ein Treffer hier ist ein hartes Warnsignal, kein normaler Betriebsfall).

## 12. Automatischer Post-Run Safety Check

Nach jedem Lauf (auch Dry-Run) wird automatisch protokolliert:

```text
Production files changed / Production check enabled
Directory structure changes
Files created / deleted
Audio essence changes
Audio stream (codec/rate/channels/duration) changes
Overall: PASS / PASS WITH UNRESOLVED CASES / FAIL
```

Der Production-Vergleich (`--production-root`, Standard `/mnt/musik_bilder/library`)
liest die zum verarbeiteten relativen Pfad korrespondierende
Produktionsdatei rein lesend vor UND nach dem Lauf (mtime, Groesse, SHA256)
und meldet `FAIL`, sobald sich irgendetwas daran aendert. Mit
`--no-production-check` auslassbar (z. B. wenn `--production-root` nicht
gemountet ist).

Dieser Snapshot-Vergleich (inkl. Verzeichnis-/Audio-Essenz-Diff) laeuft
komplett NACH dem eigentlichen Datei-Lauf und ist deshalb in `main()` in
einen eigenen `try/except` eingefasst: crasht der Safety-Check selbst
(z. B. I/O-Fehler beim rein-lesenden Produktionsvergleich), wird das
bereits geschriebene Log trotzdem mit einer klaren Fehlerzeile
abgeschlossen und die Exception normal weitergereicht - statt dass ein
tatsaechlich erfolgreicher, sicherer Lauf wie ein unerklaerter Absturz
aussieht und die Log-Datei unvollstaendig/offen zurueckbleibt.

## 12a. Bekannte Betriebs-Falle: stale isolierte Mapping-Kopie

`config_test.py::_prepare_isolated_mapping_dir()` kopiert `mapping/`
**nur einmalig** nach `Config.GENRE_MAPPING_DIR`
(`/tmp/musicbot_test/mapping`) - existiert das Zielverzeichnis bereits,
wird nichts erneut synchronisiert. Wird die echte `mapping/`-Quelle
NACH diesem ersten Kopiervorgang geändert (z. B. durch einen
Mapping-Audit-Commit), sieht dieses Tool weiterhin den alten Stand, bis
entweder `run_test_bot.py --clean` läuft (löscht die isolierte Kopie, der
nächste Start kopiert frisch) oder die betroffene(n) Datei(en) manuell
nachsynchronisiert werden. Symptom: Genre-/Artist-Normalisierung wirkt
inkonsistent oder ignoriert ein eigentlich vorhandenes Mapping, obwohl
`mapping/` selbst korrekt ist - real aufgetreten und dokumentiert in
`docs/archive/METADATA_REPROCESSING_TEST_NINA_CHUBA.md`, Abschnitt 9.2.

## 13. Workflow

```text
Produktions-Library (READ-ONLY)
        │  manuell kopieren
        ▼
/tmp/musicbot_test/metadaten/ARTIST
        │  reprocess_artist_metadata.py [--dry-run]
        ▼
Metadaten/Cover korrigiert, Safety Check PASS
        │  manuelle Pruefung + separate Freigabe
        ▼
/tmp/musicbot_test/libary/ARTIST   (manueller Transfer, NICHT automatisch)
```

Das Kopieren aus der Produktions-Library UND der finale Transfer nach
`libary/` sind bewusst manuelle, separat freizugebende Schritte — das Tool
fuehrt keinen der beiden automatisch aus.

## 14. Testverfahren

`tests/test_reprocess_artist_metadata.py` deckt ab: gueltiger Input,
Produktionspfad-Ablehnung, Path-Traversal-Ablehnung, Symlink-Sicherheit
(Verzeichnis- und Dateiebene), Dry-Run, keine Audioverarbeitung,
Dateinamens-Parent-Invariante, Kollisionsschutz, Endungs-Invariante,
Multi-Artist-Validierung (echter `TagWriter`), Before/After-Snapshot,
tatsaechliches erneutes Lesen von der Platte, Unresolved-Erkennung,
Verzeichnis-Invariante, Genre-Downgrade-Schutz (Abschnitt 8a, inkl.
Legacy-" / "-Separator), Fehlerisolierung bei beschaedigten Dateien
(Abschnitt 5a), Cover-Suche laeuft auch bei bereits vorhandenem Cover,
MusicBrainz-IDs werden nicht unnoetig ueberschrieben, Album-Fallback ohne
Remix-Zusatz (Abschnitt 5), zeit-gestempelte Log-Datei pro Lauf,
Regressions-Tripwire fuer `DEFAULT_PRODUCTION_ROOT`, vorhandenes Album-Tag
wird ebenfalls bereinigt (Abschnitt 5), sowie Integrationstests gegen
`main()` selbst (CLI-Parsing, Post-Run-Safety-Check-Aggregation, gemischte
Erfolgs-/Fehler-Zusammenfassung), Singleton-Safety-Guard (Abschnitt 2a:
erkennt eine bereits in diesem Prozess konstruierte
`EnhancedMetadataProcessor`/`ArtistNormalizer`/`GenreMapper`-Instanz aktiv),
`PathSafetyError` statt `SystemExit` bei ungueltigem `--input`, sowie
Fehlerisolierung des Post-Run-Safety-Checks selbst (Abschnitt 12: ein
Absturz dort nach erfolgreichem Lauf verschluckt den Fehler nicht und
schliesst das Log trotzdem ab). Externe Adapter (Genre/Lyrics/Cover-API-
Aufrufe) sind gemockt; `TagWriter` und alle Path-Safety-/Snapshot-/
Multi-Artist-Funktionen sind die echten Produktionsimplementierungen.

```bash
python3 -m pytest tests/test_reprocess_artist_metadata.py -q
```

## Zugehörige Dokumentationen

[Library-Pflege](LIBRARY_MANAGEMENT.md) · [Index](INDEX.md)
