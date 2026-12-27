# BPM Analyzer (Control Center › Music Intelligence)

**Status:** CURRENT · **Seite:** `/bpm-analyzer` · **API:** `/api/v1/music-intelligence/bpm`

Der BPM Analyzer ermittelt das Tempo der M4A-Dateien der Bibliothek, zeigt die Ergebnisse
mit Zuverlässigkeitsbewertung und schreibt sie **nur nach ausdrücklicher Freigabe** in das
MP4-Atom `tmpo`. Er ist bewusst **kein** Health-Reiter: Health prüft technische
Bibliotheksqualität, der BPM Analyzer ist eine musikalische Analyse. Die Schreib-Sicherheit
kommt trotzdem aus der vorhandenen Library-Repair-Architektur (siehe `LIBRARY_REPAIR.md`).

## 1. Datenfluss

```text
Scan      POST /scan      liest nur das Tag tmpo (kein Audio-Decoding)   -> data/bpm_scan.json
Analyse   POST /analyze   Subprozess scripts/bpm_analyze.py (read-only)  -> data/bpm_analysis_cache.json
Vorschau  GET  /preview   bewertet Cache + Scan neu, schreibt nichts
Apply     POST /apply     Freigabe -> scripts/library_repair.py --bpm-only (Lock, Backup, Journal)
```

Scan, Analyse und Vorschau schreiben **nie** in die Bibliothek. Eine Analyse gibt nichts frei.
Geschrieben wird ausschließlich durch `services/library_repair/bpm_executor.py`, aufgerufen
über den Repair-Subprozess.

| Schicht | Datei |
|---|---|
| Engine (Essentia, lazy) | `services/bpm/engine.py` |
| Cache (Identität + Hash) | `services/bpm/cache.py` |
| Scanner / Track-Schnappschuss | `services/bpm/scanner.py` |
| Bewertung, Übersicht, Vorschau | `services/bpm/service.py` |
| Feinmessung und weite Suche (7.7) | `services/bpm/fine_tempo.py` |
| Empfehlung (7.6), nächster Schritt (7.4) | `services/bpm/recommendation.py`, `services/bpm/next_steps.py` |
| Tag-Prüfung, Prüfvermerke, ungenaue Tags (13) | `services/bpm/tag_audit.py`, `tag_verdict.py`, `tag_reviews.py`, `tag_precision.py`, `tempo_stability.py` |
| Analyse-Subprozess-Steuerung | `services/bpm/runner.py`, `scripts/bpm_analyze.py` |
| Domänenregeln (rein) | `services/library_repair/bpm_repairs.py` |
| Schreib-Executor | `services/library_repair/bpm_executor.py` |
| Apply-Orchestrierung | `services/library_repair/bpm_service.py` |
| Verlauf und Rückgängig (7.3) | `services/library_repair/bpm_undo.py` |
| Router / Schemas | `control_center/routers/bpm.py`, `bpm_tag_audit.py`, gleichnamige Dateien in `control_center/schemas/` |
| Seite | `templates/bpm_analyzer.html`, `static/pages/bpm_analyzer.js`, je Funktion eine Datei `static/pages/bpm_*.js` (in den Abschnitten 7, 12 und 13 genannt) |
| Referenz-Abgleich (Abschnitt 12) | `services/bpm/reference_*.py`, `control_center/routers/bpm_reference.py`, `schemas/bpm_reference.py`, `static/pages/bpm_reference.js` |

Der Executor liegt in einem eigenen Modul, weil `executor.py` bereits über 3000 Zeilen hat.
Er verwendet dessen Bausteine (`safety_check`, `_sha256`, `_audio_essence_md5`,
`_tag_fingerprint`, `ExecOutcome`), `RepairJournal`, den gemeinsamen Repair-Lock und das
Backup-Verzeichnis außerhalb der Bibliothek — es gibt keine parallele Reparaturarchitektur.

## 2. Engine und Begründung

**Essentia 2.1-beta6-dev** (`RhythmExtractor2013(method="multifeature")` plus `PercivalBpmEstimator`),
gepinnt als `essentia==2.1b6.dev1438`.

| Kriterium | Essentia | librosa |
|---|---|---|
| M4A/AAC | liest nativ | nicht direkt; braucht ffmpeg-Umweg |
| Zusätzliche Pakete | nur `six` | numba, llvmlite, scipy, scikit-learn, soundfile |
| Confidence | eingebaut (Beat-Zuverlässigkeit) | nicht eingebaut |
| Zwei unabhängige Schätzer | ja (Half-/Double-Erkennung) | nein |

Gemessen am Dev-Rechner (Python 3.14.4, 7,7 GB RAM): 3,5–11,5 s je Track, maximal ca. 440 MB RSS.
Der `pip freeze`-Vergleich vor/nach der Installation ergab **nur** `+essentia`, `+six==1.17.0`;
`pip check` ohne Befund.

**Lizenz/Reifegrad:** Essentia ist AGPL-3.0 und das Wheel ein Pre-Release. Für das private
Projekt unkritisch, hier ausdrücklich festgehalten. Essentia wird lazy importiert: ohne
Installation meldet `engine_available()` `False`, das Control Center bleibt lauffähig, Scan und
Vorschau funktionieren, `POST /analyze` antwortet 503.

## 3. Issue-Kategorien und Entscheidungslogik

| Code | Bedeutung | Aktion |
|---|---|---|
| `BPM_MISSING` | kein `tmpo` | bei sicherem Ergebnis `SET_BPM` (Sammelfreigabe möglich) |
| `BPM_INVALID` | `tmpo` vorhanden, aber 0, außerhalb 30–300 o. Ä. | wie `BPM_MISSING` |
| `BPM_ANALYSIS_FAILED` | Datei nicht analysierbar | keine Aktion |
| `BPM_DISAGREEMENT` | gültiger Wert, Analyse weicht deutlich ab | `OVERRIDE_REVIEW`, nur einzeln |

Schwellwerte (`bpm_repairs.py`): plausibel 40–250, `MIN_CONFIDENCE` 1,5, `MAX_BEAT_CV` 0,08,
Schätzer einig bei ≤ 4 %, 2:1-Verhältnis (Half-/Double-Time) mit 6 % Toleranz,
Konsistenz Bestand↔Analyse `max(2 BPM, 3 %)`. **Es wird nie automatisch halbiert oder
verdoppelt**: bei 2:1 werden beide Kandidaten angeboten (`REVIEW_REQUIRED`), der Benutzer wählt.

### 3.1 Segmentqualitaet vor der Sammelfreigabe

Nur Tracks ohne gueltigen BPM-Tag, deren Gesamtanalyse `OK` ergibt, erhalten zusaetzlich
eine read-only Segmentpruefung: 60-Sekunden-Fenster mit 30-Sekunden-Schritt, maximal die
ersten sechs Minuten. Bewertet wird PRIMARY/PERCIVAL je Segment. Die Segmentpruefung hat
eine eigene Cache-Revision; die Full-Track-Revision bleibt unveraendert. Eine aktuelle
Full-Track-Analyse wird wiederverwendet, wenn nur das Segmentergebnis fehlt, veraltet oder
fehlgeschlagen ist.

| Status | Bedeutung | Freigabe |
|---|---|---|
| `STABLE` | mindestens 3 gueltige Segmente in einer Gruppe innerhalb 3 % | Sammelfreigabe |
| `STABLE_WITH_OUTLIERS` | Hauptgruppe mindestens 80 %, einzelne Ausreisser | einzeln |
| `MULTI_CLUSTER` | mindestens zwei Gruppen mit je mindestens 2 Segmenten | einzeln |
| `UNSTABLE` | keine stabile Gruppe | einzeln |
| `INSUFFICIENT` / `FAILED` | zu wenige Segmente oder Analysefehler | einzeln |

Die ueberlappenden Fenster sind korrelierte Beobachtungen und keine Ground Truth.
Ein Kandidat kann weiterhin einzeln bestaetigt werden. Gueltige vorhandene Tags werden
nicht durch diese Zusatzpruefung bewertet. `FAILED` wird bei einem spaeteren Analyselauf
erneut versucht. Der bestaetigte Beatport-Referenzpfad bleibt eigenstaendig und wird nicht
durch den Segmentstatus blockiert; seine bisherigen Referenz-, Scan- und SHA-256-Pruefungen
bleiben aktiv.

## 4. M4A-Schreibverfahren und Verifikation

`tmpo` ist ein ganzzahliges 16-Bit-Atom; Dezimalwerte werden gerundet (172,3 → 172).
Ablauf je Datei (`apply_bpm_write`):

1. `safety_check` (Pfad innerhalb der Bibliothek, keine Symlinks, `.m4a`)
2. SHA-256 gegen den Stand der Analyse (TOCTOU) — in `_check_one` und erneut in `_do_write` direkt vor dem Backup
3. Compare-and-Swap auf `tmpo` (Bestandswert muss dem erwarteten entsprechen)
4. Überschreibschutz (gültiger Wert nur mit `overwrite_confirmed`)
5. Backup außerhalb der Bibliothek (`.library_repair_backups`), danach SHA-256-Vergleich Backup ↔ Original
6. Schreiben in ein Temp-Geschwister, dort Verifikation: neues `tmpo`, Fingerprint **aller anderen** Atome unverändert, Audio-Essenz-MD5 unverändert, `ffprobe` fehlerfrei
7. unmittelbar vor dem Austausch erneut SHA-256 des Originals; bei Abweichung Abbruch ohne Änderung. Dann atomarer `replace`, Nachprüfung am Original, bei Abweichung Rollback aus dem Backup

Es wird nie rekodiert. Das Journal wird nach jeder Datei geschrieben.

## 5. Sicherheitsmechanismen

| Mechanismus | Wirkung |
|---|---|
| Gemeinsamer Repair-Lock | parallele Reparaturen ausgeschlossen; `409 REPAIR_ALREADY_RUNNING` |
| Scan-ID | veralteter Scan → `409 BPM_SCAN_CHANGED`; Datei seit Scan verändert → ablehnen |
| Cache-Identität | Schnellcheck Größe/mtime_ns/Engine/Revision; erfolgreicher Eintrag ohne SHA-256 nie aktuell; Inhalt per SHA-256 geprüft bei Cache-Wiederverwendung, nach der Analyse (Abweichung → Ergebnis verworfen) und bei der Freigabe (Abweichung → „Analyse veraltet“). Die Vorschau nutzt nur den Schnellcheck. Nach einem erfolgreichen Schreiben stellt der Apply-Service den Eintrag des geschriebenen Tracks auf die neue Datei um (Größe, mtime, SHA-256), aber nur wenn der Eintrag genau den analysierten Hash trägt; das Audio bleibt laut Audio-Essence-Prüfung unverändert, die Analyse bleibt gültig |
| Serverseitige Validierung | Wert muss in `allowed_new_values` für den Track liegen; max. 500 Items |
| Einzelbestätigung | unsichere Ergebnisse und Abweichungen nie im Stapel |
| Überschreiben | `individually_confirmed` **und** `overwrite_confirmed` je Track; mehrere Tracks pro Anfrage nur aus der Tag-Prüfung (13.3, 13.4), sonst genau einer; im UI zwei unabhängige Schritte (Checkbox im Panel, danach Bestätigungsdialog unmittelbar vor dem Job-Start); Sammelfreigabe überschreibt nie. Ausnahmen: klare Fälle (13.3), ungenaue Tags (13.4) und Rückgängig (7.3), deren Werte der Server selbst bestimmt |
| Freigabe in zwei Schritten (UI) | jeder Schreibweg läuft über das gemeinsame Freigabe-Panel (`bpm_release.js`, Abschnitt 7.1); die Serverprüfungen gelten unabhängig davon |
| Journal | alter/neuer Wert, Analyse, Benutzerentscheidung (`after.decision`) |
| CSRF / Rolle | `verify_same_origin`, `AccessLevel.ADMIN` |
| Abbruch | SIGTERM; Analyse schreibt nichts, Teilergebnisse bleiben im Cache |
| RAM | max. 4 Worker (Standard 2), 700 MB je Worker, höchstens 60 % des freien RAM, Worker-Recycling nach 25 Tracks |

## 6. API (ADMIN; POST mit Same-Origin-Prüfung)

| Methode | Pfad | Zweck |
|---|---|---|
| GET | `/overview` | Kennzahlen, Engine, laufende Analyse |
| GET | `/next-steps` | offene Aufgaben in empfohlener Reihenfolge (7.4) |
| GET | `/preview` | Zeilen und Gruppen (`ready`, `review`, `disagreement`, `failed`) |
| GET | `/history` | BPM-Schreibläufe, neueste zuerst (`undo_of` nennt den zurückgesetzten Lauf) |
| GET | `/history/{repair_id}` | ein Lauf mit Vorher/Nachher je Track, `undoable` und `undo_blocker` (7.3); 404 `BPM_RUN_NOT_FOUND` |
| POST | `/history/{repair_id}/undo` | Job `bpm_apply` (`scan_id`, `track_ids`, `confirmed: true`); setzt den protokollierten früheren Wert zurück (7.3) |
| POST | `/scan` | Job `bpm_scan` |
| POST | `/analyze` | Job `bpm_analyze` (`scope` = `eligible`/`selected`/`stale`/`precision`, `track_ids`, `include_valid`; `precision` siehe 13.4); 409 ohne Scan oder bei laufendem Job, 503 ohne Engine |
| POST | `/apply` | Job `bpm_apply` (`scan_id`, `confirmed: true`, `items`); 422 bei ungültiger Anfrage |
| GET, POST | `/segment-check` | Segmentlauf für unsichere Analysen, `scope` = `tags` (Standard) oder `open` (13.1) |
| GET | `/tag-audit` | Tag-Prüfung, rein lesend (13) |
| GET | `/tag-precision` | ungenaue Tags mit bisherigem und gemessenem Wert, rein lesend (13.4) |
| POST | `/tag-review` | Prüfvermerk „Tag ist richtig“ (13.3) |
| POST | `/tag-review/bulk` | Sammelvermerk (`scan_id`, `track_ids`, `confirmed: true`) nur für plausible Tags und Tags ohne messbaren Takt (13.3) |

### 6.1 Erklärung der Analyse (`analysis.reasons`, `agreement`, `quality`, `levels`)

`GET /preview` ergänzt den Analyse-Block jeder Zeile um vier **rein darstellende** Felder. Sie werden von
`bpm_repairs.explain_analysis()` aus denselben Rohwerten und denselben Grenzwerten berechnet wie `classify_analysis()`.
`status`, `candidates`, `bpm`, `allowed_new_values`, der Aktionsplan, der Schreibpfad, das Journal und der Cache bleiben
unverändert; die Erklärung wird nirgends zur Entscheidung herangezogen. Alte Clients ignorieren die Felder.

| Feld | Inhalt |
|---|---|
| `reasons` | **Alle** zutreffenden Gründe als `{code, value, limit}`, in der Reihenfolge der Statuspriorität (der erste entspricht dem Status). Leer genau dann, wenn der Status `OK` ist. Codes: `IMPLAUSIBLE_VALUE`, `HALF_DOUBLE`, `ESTIMATORS_DISAGREE`, `LOW_CONFIDENCE`, `UNSTABLE_PULSE`. |
| `agreement` | Verhältnis von Primary (Schätzer A) und Secondary (Schätzer B): `state` (`AGREE`, `HALF_DOUBLE`, `DISAGREE`, `UNKNOWN`), `ratio`, `difference_bpm`, `difference_pct`, `tolerance_pct` (4). |
| `quality` | `confidence` und `beat_cv` getrennt, je `value`, `limit` (1,5 bzw. 0,08) und `ok` (`null` = nicht gemessen). |
| `levels` | Nur bei 2:1: `high` und `low` mit ganzzahligem `bpm`, `raw` und `source` (`primary`/`secondary`). Entspricht den `candidates`. `null` sonst. |

Beispiel: Confidence 0,3 und Beat-CV 0,2 bei 160/80 BPM ergibt den Status `HALF_DOUBLE_AMBIGUOUS` (wie bisher) und
zusätzlich die Gründe `HALF_DOUBLE`, `LOW_CONFIDENCE`, `UNSTABLE_PULSE`. Sie erscheinen in den
Track-Details (Abschnitt 7.1) und im Freigabe-Panel als kurze Liste, mit beiden Tempoebenen und getrennten
Angaben zu Confidence und Beat-CV. Die Darstellung bietet keine neue Aktion; die Einzelbestätigung bleibt unverändert.
Fehlgeschlagene Analysen tragen die Felder nicht.

Die Endpunkte des Referenz-Abgleichs stehen in Abschnitt 12.

Abbrechen: `POST /api/v1/jobs/{id}/cancel` (nur Analyse). Der Apply-Job ist atomar und nicht abbrechbar.

## 7. Nutzung

1. **Übersicht:** nennt den nächsten Schritt und führt mit einem Knopf dorthin (7.4). „Automatisch vorbereiten“ erledigt Scan, Analyse, Vormerken und fehlende Messungen vorhandener Tags in einem Durchgang (7.7).
2. **Scan & Analyse:** Bibliothek scannen, danach analysieren (alle geeigneten, einzelne oder nur veraltete), Fortschritt im Seitenkopf.
3. **Vorschau & Freigabe:** „Bereit zur Freigabe“ per Auswahl → Freigabe-Panel. Unsichere Tracks: Kandidat je Track antippen, am Ende alle gemeinsam prüfen und schreiben (7.5). Abweichungen: „Überschreiben …“. Ein Klick auf den Titel öffnet die Track-Details.
4. **Tag-Prüfung:** unsichere vorhandene Tags beurteilen (13), ungenaue Tags messen und gesammelt korrigieren (13.4).
5. **Verlauf:** Schreibläufe; „Ansehen“ zeigt Vorher/Nachher je Track und macht einen Lauf rückgängig (7.3).

### 7.1 Track-Details und Freigabe in zwei Schritten

**Track-Details** (`bpm_track_details.js`, `bpm_track_summary.js`): Der Titel eines Tracks öffnet in jedem Reiter dasselbe
Seitenpanel. Oben stehen Tempo, Einschätzung und die Entscheidung, der empfohlene Knopf gefüllt; darunter die Messungen als
kurze Liste (passt, widerspricht, ohne Aussage) mit einem Feld je Abschnitt des Titels. Alle Messwerte (Kennzahlen,
Tempoebenen, Analyse-Kandidaten, Segmentanalyse, Herkunft) stehen aufklappbar unter „Messdetails“. „N BPM ist richtig“ öffnet
danach gleich den nächsten Titel; „Voriger“ führt zurück, dort lässt sich der Vermerk entfernen. Das Panel führt nur
zusammen, was `/preview`, `/reference/tracks` und `/tag-audit` liefern, und lädt nur die fehlende Quelle nach. Es bewertet
nichts selbst und bietet dieselben Aktionen unter denselben Bedingungen wie die Reiter. Fehlende Angaben stehen als solche
da: Die Tempo-Stabilität (13.2) gibt es nur für gültige Tags mit unsicherer Analyse, einen Referenz-Abgleich nur für offene
Tracks und für die Tag-Prüfung. Die Confidence ist eine Zahl auf der Essentia-Skala 0 bis 5,3, keine Prozentangabe.

„Voriger“ und „Nächster“ blättern durch die Liste, aus der das Panel geöffnet wurde, in deren Filter und Reihenfolge und
über alle Seiten. Beginnt eine Freigabe in den Track-Details, bietet die Vorschau „Danach den nächsten Track öffnen“ an; die
Wahl gilt bis zum Neuladen der Seite. Der nächste Track öffnet sich erst, wenn der Schreibauftrag angenommen ist. Bis dieser
fertig ist, bleiben die Werte gesperrt; nicht geschriebene Tracks nennt eine Warnung.

| Taste | Wirkung |
|---|---|
| `/` | Suche des offenen Reiters |
| `N` / `V` | nächster / voriger Track (nur in den Track-Details) |
| `1`–`9` | Vorschau für den ersten bis neunten angebotenen Wert (nur in den Track-Details) |

In Eingabefeldern, im Freigabe-Panel und im Bestätigungsdialog wirken die Kürzel nicht. Geschrieben wird nie per Kürzel.

**Freigabe** (`bpm_release.js`), gleich für Sammelfreigabe, unsichere Werte, Überschreiben, Referenzwerte (12.8),
Tag-Prüfung (13.3) und Rückgängig (7.3):

| Schritt | Inhalt |
|---|---|
| 1. Vorschau | jeder Track mit bisherigem und neuem Wert; bei Referenzwerten, vorgemerkten Werten und klaren Fällen einzeln abwählbar; Pflicht-Häkchen bei unsicheren Werten und beim einzelnen Überschreiben |
| 2. Bestätigung | eigener Dialog unmittelbar vor dem Absenden; „Zurück“ führt wieder zur Vorschau |

Vor Schritt 2 wird nichts gesendet. „Zurück“ in der Vorschau führt zu den Track-Details, wenn die Freigabe dort begann.

### 7.2 Filter und Sortierung der Vorschau

`bpm_preview_filters.js` grenzt nur die Anzeige ein; Status, Kandidaten und Freigaberegeln kommen unverändert vom Server.

| Steuerung | Verhalten |
|---|---|
| Suche | Künstler, Titel, Album, Pfad |
| Abschnitt (Knöpfe mit Anzahl) | Bereit, Unsicher, Abweichung, Fehlgeschlagen, Nicht analysiert |
| Grund | Codes aus `analysis.reasons` (6.1) und „Segmente nicht stabil“; zeigt nur vorkommende Gründe |
| Sortierung | Reihenfolge des Servers, Künstler, Confidence, BPM von Schätzer A; fehlende Werte stehen immer am Ende |

Die Sammelfreigabe umfasst nur Tracks, die Suche und Filter gerade zeigen. Ausgewählte, aber ausgeblendete Tracks nennt die Karte.
Die Confidence steht als Zahl mit Balken (Skala 0 bis 5,3, Strich = Schwelle).

### 7.3 Verlauf: Vorher/Nachher und Rückgängig

Quelle ist das vorhandene Repair-Journal (`services/library_repair/bpm_undo.py`, Oberfläche `bpm_history.js`), es gibt keinen
zweiten Speicher. Lauf und Journal-Einträge gehören über das Zeitfenster des Laufs zusammen; der gemeinsame Repair-Lock
schließt parallele Läufe aus.

**Rückgängig** ist selbst ein normaler Schreiblauf: gleicher Lock, Subprozess, Backup, Verifikation und Journal. Es setzt nur
`tmpo` auf den früheren Wert oder entfernt das Atom, wenn es vorher fehlte. Das Backup von damals wird **nicht**
zurückkopiert, weil spätere Änderungen an anderen Tags sonst verloren gingen. Die Analyse bleibt gültig, der Track erscheint
wieder in der Vorschau.

Ein Track lässt sich nur zurücksetzen, wenn alles zutrifft; sonst nennt der Verlauf den Grund:

| Bedingung | Sonst |
|---|---|
| in diesem Lauf erfolgreich geschrieben | „In diesem Lauf nicht geschrieben“ |
| seither kein weiterer protokollierter BPM-Schreibvorgang | „Später erneut geschrieben“ oder „Bereits rückgängig gemacht“ |
| früherer Zustand bekannt (Wert oder kein Tag) | ein ungültiger früherer Wert steht nicht im Journal |
| Datei im aktuellen Scan und seither unverändert | verschoben, gelöscht oder „bitte neu scannen“ |
| Tag trägt noch den damals geschriebenen Wert | „Der Tag wurde inzwischen anders gesetzt“ |

Der Client nennt nur Track-IDs, nie Werte. Der Server prüft beim Schreiben erneut, der Executor je Datei noch einmal (SHA-256,
vorhandener Wert). Höchstens 500 Tracks je Durchgang. Im Journal steht `decision.source = "undo"` mit `undo_of`. Ein
Rückgängig-Lauf lässt sich nicht selbst zurücksetzen; der Wert wird bei Bedarf neu freigegeben. Während Scan oder Analyse ist
Rückgängig gesperrt.

### 7.4 Nächster Schritt

`services/bpm/next_steps.py` zählt offene Aufgaben aus Scan, Analyse-Cache und Tag-Prüfung; `bpm_overview.js` zeigt die erste
groß, die übrigen unter „Danach“. Aufgaben ohne Arbeit entfallen. Es wird nichts bewertet oder geschrieben.

| Reihenfolge | Code | Ziel |
|---|---|---|
| 1 | `SCAN` (nur ohne Scan) | Scan & Analyse |
| 2 | `ANALYSE_OPEN`: ohne BPM und ohne aktuelle Analyse | Scan & Analyse |
| 3 | `MEASURE_TAGS`: vorhandenen Tags fehlt eine Messung (13.4) | Tag-Prüfung |
| 4 | `RELEASE_READY`: zur Sammelfreigabe bereit | Vorschau, „Bereit“ |
| 5 | `TAG_CONFLICTS`: Referenz widerspricht dem Tag | Tag-Prüfung, „Widerspruch zur Referenz“ |
| 6 | `DISAGREEMENTS`: sichere Analyse widerspricht dem Tag | Vorschau, „Abweichung“ |
| 7 | `TAG_PRECISION`: Tag liegt wenige BPM neben der Feinmessung | Tag-Prüfung, „Genauigkeit der Tags“ |
| 8 | `TAG_CHANGE`: ein anderer Wert ist wahrscheinlicher | Tag-Prüfung, „Anderes Tempo empfohlen“ |
| 9 | `CONFIRM_PLAUSIBLE`: Takt passt, gemeinsam vermerkbar | Tag-Prüfung, „Plausibel“ |
| 10 | `STALE_ANALYSES`: Analyse passt nicht mehr zur Datei | Scan & Analyse |
| 11 | `REVIEW_OPEN`: ohne BPM, Einzelentscheidung | Vorschau, „Unsicher“ |
| 12 | `TAG_REVIEW`: Tags ohne ausreichende Belege | Tag-Prüfung, „Selbst entscheiden“ |

Zähler am Reiter: offene Tracks (Vorschau) und Widersprüche (Tag-Prüfung). Der offene Reiter steht in der Adresse
(`#bpm-tab-…`) und bleibt beim Neuladen erhalten.

### 7.5 Werte vormerken und gemeinsam schreiben

`bpm_collect.js`: Ein Klick auf einen Kandidaten in „Unsicher“ oder in den Track-Details merkt ihn nur vor. Derselbe Wert noch
einmal hebt die Vormerkung auf, ein anderer ersetzt sie. Die Leiste am unteren Rand nennt die Anzahl; „Prüfen und schreiben …“
öffnet das Freigabe-Panel (7.1) mit **allen** vorgemerkten Tracks, auch solchen, die ein Filter gerade ausblendet.

- Gesendet wird ein gemeinsamer `POST /apply`, je Track mit `individually_confirmed: true`, weil jeder Wert einzeln gewählt wurde.
  Der Server prüft jeden Track für sich; abgelehnte Tracks halten die übrigen nicht auf. Der Verlauf zeigt einen Lauf.
- Vormerkungen liegen in `localStorage["cc-bpm-collected"]`, also nur in diesem Browser, und überstehen ein Neuladen.
- Nach jedem Laden fallen geschriebene Tracks heraus. Ist ein Wert nicht mehr wählbar, entfällt er mit einer Meldung.
  Abgewählte und nicht geschriebene Tracks bleiben vorgemerkt.
- Vorhandene gültige Werte („Abweichung“) lassen sich nicht vormerken; Überschreiben bleibt dort einzeln. Die Tag-Prüfung hat eine eigene Vormerkung (13.3).

### 7.6 Empfehlung bei mehreren möglichen Werten

`services/bpm/recommendation.py` ergänzt `GET /preview` je offenem unsicheren Track um `recommendation`. Sie ist eine reine
Entscheidungshilfe: Kandidaten, Verdikt, Sammelfreigabe und Schreibprüfung bleiben unverändert, nichts wird vorausgewählt.

| Reihenfolge | Bedingung | Empfehlung | Anzeige | Gemessen |
|---|---|---|---|---|
| 1 | eindeutige oder bestätigte Referenz, höchstens 4 % neben genau einem Kandidaten | dieser Kandidat | Empfohlen | – |
| 1 | Referenz passt nicht eindeutig zu einem Kandidaten | keine, mit Warnung | Keine Empfehlung | – |
| 2 | Feinmessung eindeutig, unter 120 BPM | gemessener Wert | Empfohlen | 75 von 78 |
| 2 | Verhältnis 1:2, langsamer Wert ab 84 | langsamer | Empfohlen | 21 von 21 |
| 2 | Verhältnis 1:2, langsamer Wert 83 | langsamer | Eher | 13 von 15 |
| 2 | Verhältnis 1:2, darunter, Segmente für den schnellen | schneller | Empfohlen | 92 von 107 |
| 2 | Verhältnis 1:2, 80–82, Segmente für den langsamen | keine | Keine Empfehlung | 5 von 9 |
| 2 | Verhältnis 1:2, sonst | schneller | Eher | 80 von 110 |
| 3 | Schätzer uneinig, Segmente für den höheren Wert | höherer | Eher | 7 von 7 (kleine Zahl) |
| 3 | Schätzer uneinig, sonst | keine | Keine Empfehlung | 19 von 33 |

„Segmente für einen Wert“: mindestens 5 Messungen höchstens 3 % daneben und mindestens doppelt so viele wie für den anderen.

**Herkunft:** Vergleich mit den importierten Referenzwerten am 2026-12-26 (171 Tracks mit Verhältnis 1:2, 40 mit uneinigen
Schätzern). Die Grenze bei 83 ergab sich in fünffacher Kreuzprüfung mit getrennten Künstlern jedes Mal gleich, 138 von 168 richtig.
Die Quoten der einzelnen Stufen stammen aus denselben Daten und sind daher eher optimistisch. Die Regeln bilden die Zählweise
dieser Referenzquelle ab, keine musikalische Wahrheit. Bei deutlich mehr Referenzen neu messen.

Bei nur einem Kandidaten gibt es eine Empfehlung oder Warnung nur aus einer Referenz. `reference_step` nennt den nächsten
Schritt: `CONFIRM` zeigt in den Track-Details unter „Entscheidung“ den Knopf „Referenz … bestätigen“, `WRITE` heißt, dass der
bestätigte Referenzwert geschrieben werden kann (12.8).

### 7.7 Feinmessung und automatische Vorbereitung

`services/bpm/fine_tempo.py` sucht im Umkreis von 4 % um beide Schätzwerte das Tempo, dessen Raster über den ganzen Track am
besten zu den Anschlägen passt. Die normale Analyse misst es nur für offene Tracks (gültige Tags nur auf Wunsch, 13.4) und legt die Rohwerte im Cache unter `fine` ab; fehlen
sie, holt eine normale Analyse nur diesen Teil nach. `exact_bpm` gilt nur, wenn alle vier Belege stimmen: deutliche Spitze, ganze
Zahl (±0,06), beide Trackhälften gleich, beide Schätzer gleich (bis auf Halb/Doppelt).

- `build_row` ersetzt damit die gerundeten Schätzwerte durch den genauen Wert auf derselben Tempoebene; ab 120 BPM stehen beide
  Ebenen zur Wahl. Aktion, Sammelfreigabe und Schreibprüfung bleiben gleich, gültige Tags bleiben unberührt.
- Eine Referenz wählt dann nur noch die Tempoebene; geschrieben wird der gemessene Wert.
- Blindtest gegen 388 Referenzen (2026-12-26, höchstens 2 BPM Abstand): sichere Empfehlungen 190 statt 52, davon 172 richtig
  (91 %), auf die ganze Zahl genau 146 (77 %, vorher 62 %). Deshalb wird weiterhin nichts ohne Bestätigung geschrieben.

**Weite Suche:** Führt die Feinmessung bei einem offenen Track zu keinem genauen Wert, meist weil sich die Schätzer widersprechen,
sucht `measure_wide` ohne Schätzwert von 60 bis 180 BPM (Cache: `fine.wide`). `wide_bpm` gilt nur bei deutlicher Spitze, 1,5-fachem
Vorsprung vor jedem anderen Puls und gleichen Trackhälften. Geprüft an 388 Referenzen: gleiches Ergebnis in allen 311 Fällen mit
genauem Wert, bei den übrigen 77 Tracks 44 zusätzliche Werte, davon 42 richtig. Der Wert ergänzt die Auswahl; die Schätzwerte
bleiben wählbar. Sichere Vorschläge ändert die weite Suche nie. Für gültige Tags mit unsicherer Analyse läuft sie mit der Messung aus
13.4 und fließt nur in das Urteil der Tag-Prüfung (13) ein, nicht in die Sammelkorrektur ungenauer Tags.

**Automatisch vorbereiten** (Übersicht, `bpm_autopilot.js`) führt Scan, Analyse und Segmentprüfung nacheinander aus, holt
danach fehlende Messungen und Segmente vorhandener Tags nach, merkt alle
sicheren Werte vor (7.5) und öffnet das Freigabe-Panel. Eigene Vormerkungen bleiben. Scheitert ein Schritt oder wird die Seite
geschlossen, endet der Ablauf ohne Schreiben. In der Vorschau merken zwei Knöpfe nur die sicheren oder alle Empfehlungen vor.

CLI (intern vom Control Center genutzt): `scripts/library_repair.py --bpm-only --bpm-snapshot <datei> --library <wurzel> --apply|--dry-run`.

## 8. Kalibrierung (read-only, 12 Scratchpad-Kopien echter Tracks)

9 von 12 Tracks eindeutig; zwei mit 2:1-Verhältnis (161,9 vs. 80,1 und 137,6 vs. 68,9 → `HALF_DOUBLE_AMBIGUOUS`);
drei unter den Schwellwerten (`LOW_CONFIDENCE`). Synthetische Click-Tracks 87 und 120 BPM → `OK`;
170 BPM → Essentia 172,3 / Percival 84,7 → `HALF_DOUBLE_AMBIGUOUS` (gewollt vorsichtig).
Die Originale wurden nur gelesen. Die Stichprobe ist klein; die Schwellwerte sind Startwerte.

## 9. Grenzen

- `tmpo` ist ganzzahlig; nur `.m4a` (kein MP3/FLAC); analysiert werden die ersten 6 Minuten.
- Polyrhythmen/Tempowechsel liefern oft „uneinig“ und landen in der manuellen Prüfung.
- Essentia: AGPL-3.0, Pre-Release-Wheel.
- Der Apply-Job ist nicht abbrechbar.

## 10. Manueller Integrationstest: Navidrome

Automatisch geprüft werden nur `mutagen` (Roundtrip) und `ffprobe`. Die Erkennung durch Navidrome ist **nicht**
automatisiert getestet und wird nicht behauptet. Manuell:

1. Eine Test-Kopie (nicht die Produktivbibliothek) in einen Navidrome-Testordner legen, `tmpo` mit dem Analyzer schreiben.
2. Navidrome-Scan auslösen (voll).
3. In der Navidrome-UI bzw. per Subsonic-API `getSong` prüfen, ob `bpm` dem geschriebenen Wert entspricht.
4. Ergebnis hier eintragen (Navidrome-Version, Datum, Ergebnis).

## 11. Tests

`tests/test_bpm_repairs.py`, `test_bpm_executor.py` (echte M4A), `test_bpm_analysis.py`, `test_bpm_runner.py`
(echter Subprozess), `test_bpm_apply_service.py`, `test_control_center_bpm_api.py`, `test_control_center_bpm_page.py`, `test_bpm_recommendation.py` (Empfehlungsregeln), `test_bpm_fine_tempo.py` (Feinmessung, automatische Vorbereitung), `test_bpm_tag_precision.py` (ungenaue Tags), `test_bpm_collect.py` (Vormerken, gemeinsamer Auftrag), `test_bpm_next_steps.py` (Aufgabenreihenfolge, Sammelvermerk, offene Segmente, Arbeitsliste), `test_bpm_undo.py` (Verlauf und Rückgängig, echte M4A und echte CLI), `test_bpm_track_details.py` (Track-Details, Blättern, Tastenkürzel, Filter, Freigabe in zwei Schritten), `test_bpm_review_fixes.py` (Cache-Hash, Executor-TOCTOU, doppelte Bestätigung),
`test_bpm_consistency_check.py` (zweites Verfahren, siehe `BPM_CONSISTENCY_CHECK.md`). Referenz-Abgleich:
`test_bpm_reference_text_csv.py`, `test_bpm_reference_matching.py`, `test_bpm_reference_service.py`,
`test_control_center_bpm_reference_api.py`, `test_control_center_bpm_reference_page.py`.

## 12. Referenz-Abgleich (externe BPM-Werte, z. B. Beatport)

**Zweck:** Die offenen Tracks (BPM fehlt oder ungültig) lassen sich mit externen Referenzwerten vergleichen, die der
Benutzer selbst als CSV bereitstellt. Die Referenz ist **eine zusätzliche Information, keine Ground Truth**. Sie
überstimmt weder Essentia noch das Zweitverfahren und ändert keine Schwellenwerte und keine Analyse-Entscheidung. Ein
Referenzwert wird nur geschrieben, wenn der Benutzer die Zuordnung bestätigt hat (Abschnitt 12.8), und zwar ausschließlich
über den bestehenden Executor nach serverseitiger Prüfung. Oberfläche: Reiter
„Referenz-Abgleich“ in `/bpm-analyzer` (keine eigene Seite).

### 12.1 Beatport-Anbindung: was möglich ist und was nicht

| Punkt | Stand |
|---|---|
| Offizielle Beatport-API | **nicht genutzt.** Sie erfordert eine vorherige Genehmigung, private Hobbyprojekte werden laut Integrationsprogramm derzeit nicht zugelassen (Angabe des Auftraggebers, hier nicht geprüft). |
| Automatische Suche, Scraping, Umgehen von Anmeldung oder Rate Limits, inoffizielle Client-IDs | **nicht vorhanden und nicht vorgesehen.** Es gibt keinen Netzwerkzugriff im Referenz-Code (ein Test sperrt `socket.connect`). |
| Manueller CSV-Import | **aktiv.** Der Benutzer exportiert oder erstellt die Daten selbst; die Quelle wird als „Beatport (manueller CSV-Import)“ gekennzeichnet. |
| Spätere API | Platzhalter `BeatportApiProvider` (`reference_provider.py`): deaktiviert, wirft nur `ProviderUnavailableError`, kennt keine Zugangsdaten und lässt sich nicht per Konfiguration einschalten. Eine genehmigte Anbindung implementiert `ReferenceProvider`, schreibt in denselben Referenzspeicher und ersetzt nur diesen Platzhalter. Matching, Vergleich, Analyse und Executor bleiben unverändert. |

Die Zulässigkeit einer API- oder Web-Nutzung wurde nicht eigenständig bewertet. Vor jeder Anbindung ist die Genehmigung
bzw. die aktuelle Nutzungsbedingung von Beatport zu klären (offener Punkt in `FINDINGS_INDEX.md`).

### 12.2 Datenfluss und Speicher

```text
CSV (Browser liest den Text)  ->  POST /reference/import/preview   prüft, speichert nichts
                              ->  POST /reference/import/commit    nach Bestätigung, atomar -> data/bpm_reference.json
Scan + Analyse-Cache + Referenzspeicher  ->  GET /reference/tracks   Zuordnung + Vergleich je offenem Track (read-only)
Treffer bestätigen/ablehnen   ->  POST /reference/link             nur Referenzspeicher
```

`data/bpm_reference.json` ist von Scan, Cache und Journal getrennt (`entries`, `decisions`, `imports`). Es wird nie in die
Bibliothek geschrieben. Der CSV-Inhalt kommt als JSON-Text (kein Datei-Upload, keine neue Abhängigkeit); die Originaldatei
wird nie verändert. Import, Zuordnung und Sammelbestätigung brauchen den Repair-Lock nicht, weil sie keine Bibliotheksdatei
berühren; sie laufen daher auch während eines Analyse- oder Reparaturlaufs. Nur `POST /reference/apply` startet den
Schreib-Job (und unterliegt damit dem Lock).

Gespeichert wird je Eintrag: Artist, Titel, Version/Mix, Remixer, BPM, Label, Release, Veröffentlichungsdatum, ISRC,
Laufzeit, Quelle (`source`, `source_name`), Track-URL (nur `https` auf `beatport.com`), Importdatum, Import-ID und der
Verlauf ersetzter Werte. Zuordnungsqualität und Bestätigungsstatus stehen in `decisions` bzw. in der Ansicht.
Nichts wird erfunden: fehlt ein Feld in der CSV, bleibt es leer.

### 12.3 CSV-Format

Kopfzeile Pflicht, Trennzeichen Komma, Semikolon oder Tab, UTF-8 (BOM erlaubt), höchstens 5 Mio. Zeichen und 20 000 Zeilen.
Spaltennamen werden ohne Beachtung der Groß-/Kleinschreibung erkannt (englische Beatport- und deutsche Namen).

**Arbeitsliste für unsichere Tracks:** siehe 12.3a. Zeilen mit leerer `bpm`-Spalte werden bei einer gewöhnlichen CSV als
ungültig gemeldet und nicht übernommen, eine teilweise ausgefüllte Liste ist daher zulässig.

| Feld | Pflicht | Erkannte Spaltennamen (Auszug) |
|---|---|---|
| `artist` | ja | Artist, Artists, Künstler, Interpret |
| `title` | ja | Title, Track, Track Name, Titel |
| `bpm` | ja | BPM, Tempo (Komma als Dezimaltrenner erlaubt, 40–250) |
| `version` | nein | Mix Name, Mix, Version |
| `remixers`, `label`, `release` | nein | Remixers, Label, Release, Album |
| `release_date` | nein | Release Date (JJJJ oder JJJJ-MM-TT) |
| `isrc` | nein | ISRC (12 Zeichen, Bindestriche erlaubt) |
| `duration` | nein | Length, Duration, Laufzeit (`3:45`, `1:02:03` oder Sekunden) |
| `url` | nein | Track URL, URL, Link (nur `https://…beatport.com/…`) |

Validierung pro Zeile: Fehlen von Artist, Titel oder BPM sowie ein unplausibler BPM-Wert (`nan`, außerhalb 40–250) machen die
Zeile **ungültig**; sie wird mit Zeilennummer und Grund gelistet und nicht importiert. Ein ungültiges Datum, eine
ungültige ISRC, eine unlesbare Laufzeit oder eine fremde URL erzeugen nur einen **Hinweis**, das Feld wird verworfen.
Doppelte Zeilen (gleicher Eintrag, gleicher Wert) werden einmal übernommen; gleiche Einträge mit **verschiedenen** Werten
in einer Datei werden beide nicht importiert. Gegen den Bestand gilt: gleicher Wert = „bereits vorhanden“, anderer Wert
= Konflikt. Standard ist **Behalten**; „Ersetzen“ ist eine eigene Wahl mit zusätzlicher Bestätigung, der alte Wert bleibt im
Verlauf des Eintrags. Ein erneuter Import desselben Inhalts schreibt nichts. Ein abgebrochener oder fehlgeschlagener
Import ändert den Bestand nicht (atomares Schreiben) und kann wiederholt werden; der Import ist kein Job und hat deshalb
keinen halb fertigen Zustand. Beim Commit wird der SHA-256 der geprüften Vorschau verglichen (`409
REFERENCE_CONTENT_CHANGED`).

### 12.3a Arbeitsliste `data/beatport_reference_review.csv` (Arbeitsblatt-Modus)

`python3 scripts/bpm_reference_worksheet.py [--out PFAD] [--force]` erzeugt die Liste aus dem aktuellen Scan
(`data/bpm_scan.json`) und dem Analyse-Cache. Sie enthält alle Tracks mit **aktueller** Analyse und unsicherem Ergebnis
(`LOW_CONFIDENCE`, `HALF_DOUBLE_AMBIGUOUS`, `IMPLAUSIBLE`). Das Script öffnet keine Audiodatei, schreibt nichts in die
Bibliothek, ruft kein Netzwerk auf und ersetzt die Datei atomar. Eine bereits ausgefüllte Datei wird ohne `--force` nicht
überschrieben (Exit 3). Die Datei liegt unter `data/` (nicht versioniert), UTF-8 mit BOM, Semikolon, CRLF, Dezimalkomma.

| Spalten | Inhalt |
|---|---|
| `track_path`, `track_id` | stabiler Bibliothekspfad und Scan-ID (Zuordnung nie nur über den Titel) |
| `artist`, `title`, `version`, `isrc`, `duration` | aus dem Scan; `title` ohne Versionsklammer, `version` getrennt (z. B. „Radio Edit“); Laufzeit `m:ss` |
| `existing_bpm`, `essentia_bpm`, `percival_bpm`, `confidence`, `beat_spread` | vorhandener Tag und Analysewerte |
| `analysis_status`, `half_double`, `candidates` | Analysestatus, `ja` bei 2:1-Verdacht (Schätzer untereinander oder gegen den vorhandenen Wert), Kandidaten (`a\|b`) |
| `beatport_search_url` | reiner Suchlink für die Recherche von Hand; wird nie abgerufen |
| `beatport_bpm`, `beatport_version`, `beatport_release`, `beatport_isrc` | **leer, vom Benutzer auszufüllen** |
| `match_status` | `NO_REFERENCE` (Referenz fehlt), `VERSION_CHECK` (Titel trägt eine Version: `beatport_version` bewusst eintragen), `DUPLICATE_KEY` (gleicher Artist, Titel und Version mehrfach in der Liste, nie eindeutig) |
| `review_status` | `OPEN`; wird nirgends automatisch geändert |

Textzellen, die mit `=`, `+`, `-` oder `@` beginnen, erhalten einen Schutz-Apostroph gegen Formel-Injektion; der Importer
entfernt ihn wieder.

**Import (gleicher Reiter „Referenz-Abgleich“, kein zweiter Importer):** Enthält die Kopfzeile `beatport_bpm`, erkennt
`reference_csv.py` den Arbeitsblatt-Modus (`worksheet: true` in der Vorschau):

- Referenzwerte stammen **nur** aus `beatport_bpm`, `beatport_version`, `beatport_release`, `beatport_isrc`. Die Spalten
  `isrc` und `duration` der Bibliothek werden nie als Referenz gelesen (sonst stimmte jeder Track mit sich selbst überein).
- Artist und Titel stammen aus der Bibliothek, `track_path` bleibt als `library_rel` am Eintrag.
- Die Version der Referenz ist ausschließlich `beatport_version`; leer heißt „Original Mix“. Eine Version im
  Bibliothekstitel wird nicht übernommen: ein „Radio Edit“-Track ohne eingetragene Beatport-Version wird deshalb nicht
  stillschweigend zugeordnet.
- Zeilen ohne `beatport_bpm` zählen als „noch nicht ausgefüllt“ (Vorschau: `unfilled`), nicht als Fehler.
- Auch hier gilt: Treffer sind erst nach manueller Bestätigung gültig, mehrere Treffer sind nie eindeutig, die BPM-Schreibregel
  aus 12.8 bleibt unverändert (offene Tracks, bestätigt, `MATCH`/`SMALL_DEVIATION`). Tracks mit vorhandenem gültigem Wert
  werden nie überschrieben.

**Download im Reiter:** Solange offene Tracks keine Referenz haben, erklärt der Reiter die drei Schritte und bietet die Liste als
`bpm_offene_tracks.csv` an (`GET /reference/worksheet`). Sie hat dieselben Spalten, enthält aber nur Tracks ohne gültigen
BPM-Wert, die nicht zur Sammelfreigabe bereitstehen, auch solche mit sicherem Ergebnis und instabilen Segmenten. Auf dem
Server entsteht keine Datei.

### 12.4 Matching (`reference_matcher.py`)

Die erste Stufe mit mindestens einem Treffer entscheidet.

| Stufe | Qualität | Bedingung | Ergebnis |
|---|---|---|---|
| 1 | `ISRC_EXACT` | gleiche ISRC (Track-ISRC aus dem Scan) | ein Treffer = `UNIQUE` |
| 2 | `ARTIST_TITLE_VERSION` | Artist + Basistitel + identische Version | ein Treffer = `UNIQUE` |
| 3 | `ARTIST_TITLE_RELEASE_DURATION` | Artist + Basistitel + Release + Laufzeit (±2 s) | ein Treffer = `UNIQUE` |
| 4 | `FUZZY_SUGGESTION` | Textähnlichkeit ≥ 85 % | nur `SUGGESTION` |

Mehrere Treffer einer Stufe sind immer `AMBIGUOUS` und gelten nie als eindeutig. Auch `UNIQUE` heißt nur „genau ein
Kandidat“ und bleibt **unbestätigt**, bis der Benutzer bestätigt. Vorschläge fließen erst nach Bestätigung in den
Vergleich ein. Versionen werden nie gleichgesetzt: Radio Edit, Extended Mix, Remix, Live und Remaster sind verschiedene
Aufnahmen (nur „Original Mix“ = keine Version). Featured Artists (`feat.`, `&`, `,`, `x`) und Schreibvarianten
(Akzente, Satzzeichen, Apostroph) werden normalisiert; ein Artist, der nur Teilmenge ist, gilt als `partial`. Gleichnamige
Titel anderer Artists passen nicht. Die Laufzeit stammt aus dem Scan, ersatzweise aus dem Analyse-Cache.

**Sammelbestätigung:** Der Knopf „N Übereinstimmungen bestätigen“ im Reiter bestätigt alle Tracks, die genau einen
Kandidaten haben, noch nicht bestätigt sind und deren Referenz-BPM zu Essentia oder Percival passt (`MATCH`). Mehrdeutige
Treffer, Vorschläge, Abweichungen und Halb-/Doppeltempo bleiben ausgeschlossen. Der Knopf zählt unabhängig von Suche und
Filter, vor dem Speichern erscheint eine Bestätigung, und der Server prüft jeden Eintrag erneut gegen den aktuellen Stand.
Bestätigt wird nur im Referenzspeicher; es wird kein BPM-Wert in die Bibliothek geschrieben. Eine Einzelentscheidung lässt sich
mit „Zurücknehmen“ widerrufen.

### 12.5 BPM-Vergleich (`reference_compare.py`)

Maßgeblich ist Essentia (ersatzweise Percival); Percival und das Zweitverfahren werden je Schätzer mit angezeigt. Das
Zweitverfahren stammt aus `data/bpm_consistency_result.json` (Konsistenztest, siehe `BPM_CONSISTENCY_CHECK.md`) und
liegt nur für die dort untersuchten Tracks vor.

| Ergebnis | Bedingung |
|---|---|
| `MATCH` | Abweichung ≤ max(1 BPM, 1 %) |
| `SMALL_DEVIATION` | ≤ 4 % (wie `AGREE_TOLERANCE`) |
| `HALF_DOUBLE` | Verhältnis 2:1 (Toleranz wie in `classify_analysis`); nur Hinweis, **keine** Korrektur |
| `OTHER_DEVIATION` | sonst |
| `NOT_COMPARABLE` | kein vergleichbarer Schätzwert (z. B. Analyse fehlt oder veraltet) |
| `AMBIGUOUS_REFERENCE` | mehrere mögliche Treffer, der Referenzwert wird nicht verwendet |
| `NO_REFERENCE` | kein Treffer oder nur Vorschlag |

### 12.6 API (ADMIN; POST mit Same-Origin-Prüfung), Präfix `/api/v1/music-intelligence/bpm/reference`

| Methode | Pfad | Zweck |
|---|---|---|
| GET | `/overview` | Provider und Status, Zähler, Quellen, letzte Importe |
| GET | `/tracks` | offene Tracks mit Zuordnung, Referenz, Vergleich und Filterklasse |
| POST | `/import/preview` | CSV prüfen, nichts speichern |
| POST | `/import/commit` | geprüfte CSV übernehmen (`confirmed: true`, `content_sha256`, `conflict_policy` `skip`/`replace`) |
| POST | `/link` | `confirm`/`reject`/`clear` für einen Track und Treffer (nur Referenzspeicher) |
| POST | `/link/bulk` | Sammelbestätigung (`items: [{track_id, ref_id}]`, `confirmed: true`): bestätigt nur eindeutige, unbestätigte Treffer mit Vergleich `MATCH`; jeder Eintrag wird serverseitig neu geprüft, Rest wird mit Grund gemeldet; ein atomarer Schreibvorgang, höchstens 5000 Einträge |
| POST | `/apply` | Schreibt die Referenz-BPM aller bestätigten Zuordnungen mit Übereinstimmung oder geringer Abweichung (`scan_id`, `track_ids`, `confirmed: true`). Der Server berechnet neu, was in Frage kommt (höchstens 500 je Durchgang, Rest als `remaining`), und startet denselben Job wie `POST /bpm/apply` (Repair-Lock, `409`, Backup, Journal, SHA-256, Audio-Essence). `422 REFERENCE_APPLY_EMPTY`, `409 BPM_SCAN_CHANGED` |

Fehlercodes: `CONFIRMATION_REQUIRED` 422, `REFERENCE_CSV_INVALID` 422, `REFERENCE_CONTENT_CHANGED` 409,
`REFERENCE_LINK_NOT_FOUND` 404, `REFERENCE_BULK_INVALID` 422, `BPM_SCAN_REQUIRED` 409, `REFERENCE_STORE_WRITE_FAILED` 500.

### 12.7 Grenzen

- Der Scan liest zusätzlich `isrc` und `duration` (nur lesend). Ein älterer Scan enthält sie nicht; für den ISRC-Abgleich ist
  ein neuer Scan nötig (die Oberfläche weist darauf hin).
- Das Matching ist textbasiert. Titel mit ungewöhnlichen Klammern oder Versionsnamen können als Vorschlag statt als
  Treffer enden; das ist gewollt vorsichtig.
- Referenzwerte (insbesondere Beatport, ganzzahlig und Tanzmusik-orientiert) können selbst falsch oder auf einer anderen
  metrischen Ebene (Halb-/Doppeltempo) liegen. Sie sind ein Hinweis für die manuelle Einzelprüfung.
- Die Rechte an den importierten Daten liegen beim Benutzer, der sie bereitstellt.
- Der Import prüft nicht, wie die Daten beschafft wurden. Daten aus automatisierten Abfragen der Beatport-Website (Scraping, übernommene Browser-Cookies) sind ausdrücklich nicht vorgesehen und gehören nicht in den Import.

### 12.8 Bestätigte Referenzwerte schreiben

Der Knopf „N bestätigte Werte schreiben“ schreibt die **ganze BPM der bestätigten Referenz** (kaufmännisch gerundet, z. B.
128,4 → 128) für alle Tracks, bei denen **alles** zutrifft:

| Bedingung | Prüfung |
|---|---|
| Zuordnung vom Benutzer bestätigt | Status `CONFIRMED` (ein eindeutiger, aber unbestätigter Treffer genügt nicht) |
| Vergleich `MATCH` oder `SMALL_DEVIATION` | Referenz höchstens 4 % von den eigenen Schätzern entfernt. Halb-/Doppeltempo, `OTHER_DEVIATION` und nicht vergleichbare Tracks sind ausgeschlossen |
| Track ist offen | nur BPM fehlt oder ungültig; ein vorhandener gültiger Wert wird nie überschrieben |
| Wertebereich | 40–250 |
| Aktuelle Analyse und unveränderte Datei | prüft der Executor unabhängig erneut (SHA-256, TOCTOU); Abgelehntes erscheint im Job-Ergebnis |

**Zweite Schreibregel:** Die normale Freigabe erlaubt nur Werte, die ein Analyse-Kandidat sind. Aufträge mit Herkunft
`reference_match` dürfen stattdessen genau den Referenzwert des Tracks schreiben. Das prüft der Server unabhängig vom Client
(`bpm_service._check_reference_item`, `reference_service.reference_write_checker`): bestätigte Zuordnung, Vergleich,
offener Track und Wert müssen zum aktuellen Stand des Referenzspeichers passen. Ein manipulierter Client kann über
`POST /bpm/apply` keinen anderen Wert, keinen unbestätigten Track und keinen Track mit gültigem BPM-Wert einschleusen.

Das gilt auch für Tracks mit unsicherer Analyse (Confidence unter 1,5 oder Halb-/Doppeltempo-Verdacht der Schätzer). Die
Bestätigung der Zuordnung durch den Benutzer ersetzt die Einzelbestätigung (im Journal `individually_confirmed: true`,
zusätzlich `decision.source = "reference_match"`). Vor dem Schreiben zeigt das Freigabe-Panel (7.1) jeden Track mit neuem Wert, einzeln abwählbar; der
Fortschritt erscheint im Job-Bereich oben auf der Seite, danach lädt der Reiter neu. Bei mehr als 500 Tracks läuft das
Schreiben in mehreren Durchgängen.

Hinweis zur Genauigkeit: Referenzwerte (insbesondere Beatport) sind ganzzahlig und können selbst von der tatsächlichen
Geschwindigkeit abweichen. Der geschriebene Wert ist die Referenz, nicht die Messung.

## 13. Tag-Prüfung (gültige, aber unsichere BPM-Tags)

Die Vorschau (Abschnitt 6) zeigt nur, was sich jetzt ändern lässt. Ein gültiger Tag mit unsicherer Analyse erzeugt dort
bewusst keinen Vorschlag („vorhandener Wert bleibt unverändert“); die Vorschau ist deshalb leer, sobald jeder Track einen
gültigen Tag hat. Der Reiter **Tag-Prüfung** beantwortet die andere Frage: Wie belastbar ist ein solcher Tag?

`GET /api/v1/music-intelligence/bpm/tag-audit` (ADMIN, **nur GET**; `services/bpm/tag_audit.py`). Geprüft werden alle Tracks mit
gültigem Tag und **aktueller**, unsicherer Analyse (`LOW_CONFIDENCE`, `HALF_DOUBLE_AMBIGUOUS`, `IMPLAUSIBLE`). Sichere
Analysen, fehlgeschlagene und veraltete Analysen sowie Tracks ohne gültigen Tag gehören nicht dazu.

| Information je Track | Quelle |
|---|---|
| Tag gegen Essentia und Percival (`MATCH`, `SMALL_DEVIATION`, `HALF_DOUBLE`, `OTHER_DEVIATION`) | Scan, Analyse-Cache, `reference_compare.pair_relation` |
| Gründe, Schätzer-Einigkeit, Tempoebenen | `bpm_repairs.explain_analysis` (Abschnitt 6.1) |
| Referenz und Beziehung des Tags zu ihr | Referenzspeicher, dieselbe Zuordnungsregel wie im Referenz-Abgleich (`reference_service.reference_row`) |
| Herkunft des Tags | Repair-Journal: `JOURNAL` (Tag entspricht dem protokollierten Schreibvorgang, mit Quelle `reference_match` und Einzelbestätigung), `JOURNAL_CHANGED`, `UNJOURNALED` (kein Schreibvorgang protokolliert) |

**Urteil** (`services/bpm/tag_verdict.py`, Feld `verdict`): wertet alle Belege und ordnet die Liste. Eine eindeutige oder bestätigte
Referenz geht vor, sonst zählen der Takt (Feinmessung, weite Suche oder zwei Schätzer mit demselben Takt) und die übliche
Tempoebene nach 7.6.

| Urteil | Filter | Bedeutung | Folge |
|---|---|---|---|
| `CONFIRMED` | Automatisch bestätigt | Tag entspricht der Referenz oder der sicheren Empfehlung | gilt als erledigt; gespeichert wird nichts |
| `PLAUSIBLE` | Plausibel | Takt passt, Zählweise (halb oder doppelt) weniger sicher | gemeinsam als richtig vermerkbar (13.3) |
| `CHANGE` | Anderes Tempo empfohlen | andere Zählweise wahrscheinlicher, wenige BPM daneben oder anderer Takt gemessen | Vorschlag; Schreiben nur nach Bestätigung |
| `OPEN` | Selbst entscheiden | Messungen uneinig, kein fester Takt messbar (`NO_BEAT`) oder unpassende Referenz | anhören oder Referenz suchen; ohne messbaren Takt gemeinsam behalten (13.3) |

Blindtest (2026-12-27) an 378 unsicher analysierten Tracks mit Referenz, ohne Blick auf den Tag, höchstens 2 BPM Abstand: sichere
Empfehlungen 169 von 185 richtig (91 %), mittlere 106 von 137 (77 %), der Takt selbst 329 von 338 (97 %). Rund jeder zwölfte
automatisch bestätigte Tag kann also falsch gezählt sein; er bleibt unter „Automatisch bestätigt“ einsehbar und änderbar.
Die Referenzquelle bestimmt dabei, was als richtige Zählweise gilt. Im Bestand sank die Zahl offener Tags von 329 auf 192.

**Weite Suche** (7.7): Widersprechen sich die Schätzer, entscheidet die Suche im ganzen Tempobereich. An 75 Tracks mit Referenz, aber ohne
genauen Messwert, lieferte sie 46 eindeutige Ergebnisse, 45 davon mit dem richtigen Takt; dafür genügt hier eine Spitze ab 5,0 statt 8,0.
Trifft der Messwert den Tag nicht, wird der genaue Wert vorgeschlagen (`IMPRECISE`, `OTHER_PULSE`), aber **nie** für die Sammelübernahme:
Einen ganz anderen Takt nannte sie bei den Vergleichstiteln nur einmal, und dort widersprach die Referenz.

**Prüfstufen** (Feld `audit_level`) vergleichen den Tag nur mit Referenz und groben Schätzern. Die Oberfläche nutzt davon nur
`REFERENCE_CONFLICT` als eigenen Filter; über den richtigen Wert sagen sie nichts:

| Stufe | Priorität | Bedingung |
|---|---|---|
| `REFERENCE_CONFLICT` | hoch | eindeutige oder bestätigte Referenz, Tag steht dazu im Halb-/Doppeltempo oder weicht anders ab |
| `TAG_OFF_ANALYSIS` | mittel | keine stützende Referenz, Tag liegt bei keinem der beiden Schätzer |
| `LEVEL_UNCLEAR` | mittel | Schätzer im Verhältnis 2:1, keine stützende Referenz; `tag_level` nennt die Ebene des Tags (`HIGH`/`LOW`) |
| `REFERENCE_SUPPORTED` | niedrig | eindeutige oder bestätigte Referenz stimmt mit dem Tag überein |
| `WEAK_QUALITY` | niedrig | mindestens ein Schätzer stützt den Tag, die Analyse selbst ist aber unsicher |

Regeln: Eine **abgelehnte**, **mehrdeutige** oder nur vorgeschlagene Referenz wird nie verwendet (die Zahl abgelehnter Treffer
liefert `reference.rejected`). Eine Referenz mit anderer Version passt nicht. Referenzwerte sind keine Ground Truth; sie können
selbst auf einer anderen metrischen Ebene liegen.

Die Prüfansicht selbst liest nur und ändert weder Analyse noch Schwellenwerte. Aktionen im Reiter sind davon getrennt:

| Aktion | Schreibt |
|---|---|
| Segmentlauf (13.1), Tags genau messen (13.4) | nur den Analyse-Cache |
| Prüfvermerk, einzeln oder gesammelt (13.3) | nur `data/bpm_tag_reviews.json` |
| Vorgemerkte Werte und klare Fälle (13.3), ungenaue Tags (13.4) | das Tag `tmpo`, erst nach Vorschau und Bestätigung, mit Backup und Journal |

### 13.1 Segmentlauf für unsichere Analysen

Der Button „Unsichere BPM-Tags segmentweise prüfen“ im Reiter Tag-Prüfung (`bpm_segment_start.js`) startet die
Segmentanalyse. Er ergänzt ausschließlich den Analyse-Cache; Tags und
Audiodateien bleiben unverändert, eine Apply-Freigabe entsteht daraus nicht.

Derselbe Lauf steht mit `scope: "open"` für unsichere Tracks **ohne** gültigen BPM-Wert im Reiter „Vorschau & Freigabe“ bereit.
Eine normale Analyse misst deren Segmente weiterhin nicht. Das Ergebnis erscheint in den Track-Details; die Sammelfreigabe
bleibt für unsichere Verdikte auch bei stabilen Segmenten ausgeschlossen.

- `GET /api/v1/music-intelligence/bpm/segment-check`: Anzahl und Statusverteilung (Schnellcheck, rein lesend).
- `POST /api/v1/music-intelligence/bpm/segment-check` (`scan_id`, `expected_count`, `confirmed`): wählt serverseitig gültige Tags mit
  aktuellem Cache (inklusive SHA-256), Verdikt `LOW_CONFIDENCE` oder `HALF_DOUBLE_AMBIGUOUS` und ohne aktuelle,
  erfolgreiche Segmentbewertung. Läuft als normaler Analyse-Job (`bpm_analyze`), abbrechbar.
- `409`, wenn Scan, Analyse, Schreib-Job oder Repair-Lock aktiv ist, die Scan-ID nicht passt oder die Auswahl des
  Servers nicht der im Dialog bestätigten Anzahl (`expected_count`) entspricht. Nach einem abgebrochenen oder teilweise
  fehlgeschlagenen Lauf zeigt der Button den Rest an und holt ihn nach. Tracks mit veraltetem, fehlendem oder
  fehlgeschlagenem Cache-Eintrag werden ausgeschlossen und mit Anzahl angezeigt.

### 13.2 Segmentdetails, Schätzer-Konsistenz und Tempo-Stabilität

Zwei getrennte Aussagen, die nie zusammengefasst werden:

| Aussage | Frage | Grundlage | Ort |
|---|---|---|---|
| **Schätzer-Konsistenz** (`STABLE` … `FAILED`) | Bleibt das Verhältnis PRIMARY/PERCIVAL über die Segmente gleich? | Verhältnisse, `engine.classify_segment_ratios` (unverändert) | im Cache |
| **Tempo-Stabilität** (`TEMPO_*`) | Schwankt das Tempo selbst über die Laufzeit? | BPM-Werte je Segment, `services/bpm/tempo_stability.py` | beim Lesen berechnet |

`STABLE` heißt also **nicht**, dass das Tempo konstant ist: Verdoppeln beide Schätzer gemeinsam, bleibt das Verhältnis gleich.

**Gespeicherte Einzelwerte** (`segment_quality.segments`): Nummer, Start/Ende, PRIMARY, PERCIVAL, Verhältnis, Confidence,
Beat-CV, Status (`VALID`, `OUT_OF_RANGE`, `ERROR`, `TOO_SHORT`). Gültig ist ein Segment, wenn beide Werte in 40–250 BPM
liegen. Ergebnisse ohne `segments` (frühere Läufe) behalten ihren Status, gelten für den Segmentlauf aber als nachzuholen.

**Tempo-Status**, je Schätzer berechnet; der Track erhält den schlechteren der beiden. Es wird nichts halbiert oder verdoppelt.

| Status | Bedingung |
|---|---|
| `TEMPO_STABLE` | alle gültigen Segmente in einer Gruppe |
| `TEMPO_STABLE_WITH_OUTLIERS` | eine Hauptgruppe mit mindestens 80 %, keine zweite Gruppe mit 2 oder mehr Segmenten |
| `TEMPO_MULTI_CLUSTER` | mindestens zwei Gruppen mit je 2 oder mehr Segmenten |
| `TEMPO_VARIABLE` | sonst |
| `TEMPO_INSUFFICIENT` | keine Einzelwerte, weniger als 3 gültige Segmente oder unter 80 % der Segmente gültig |
| `TEMPO_FAILED` | Segmentanalyse fehlgeschlagen oder jedes Segment mit Fehler |

**Schwellen und ihre Herkunft.** Gruppentoleranz 4 % (`AGREE_TOLERANCE`: so weit dürfen zwei Schätzungen abweichen, um
als dasselbe Tempo zu gelten); Gruppenbezug ist ihr kleinster Wert. Mindestens 3 Segmente und 80 % Hauptgruppe wie bei der
Verhältnis-Klassifizierung. Diese Werte sind aus vorhandenen Regeln übernommen und **nicht** an einem Referenzbestand
kalibriert; die Status sind reine Diagnose.

**Grenzen.** Die Fenster (60 s, Schritt 30 s) überlappen zur Hälfte, benachbarte Werte sind also nicht unabhängig. Kurze
Tempowechsel gehen im Fenster unter; ausgewertet werden höchstens die ersten 6 Minuten. Gruppen oder Schwankungen können
auch von Sprüngen eines Schätzers zwischen halbem und doppeltem Tempo stammen. Keiner der Status ändert Verdikt, Vorschau,
Freigabe oder Tags.

### 13.3 Einzelkorrektur und Prüfvermerk

Je Zeile der Tag-Prüfung (`bpm_tag_correct.js`):

| Aktion | Wirkung |
|---|---|
| „N BPM vormerken“ (nur beim Urteil `CHANGE`; weitere Werte in den Track-Details) | sendet nichts; die Auswahl liegt im Browser. In den Track-Details öffnet sich danach der nächste Titel. |
| „Prüfen und schreiben …“ | ein `POST /apply` für alle vorgemerkten Werte mit `source: "tag_audit"` und je Track `individually_confirmed: true`, nach Vorschau (einzeln abwählbar) und einer Bestätigung (7.1). Schreibt `tmpo` über den Executor (Repair-Lock, Backup, Journal, SHA-256, Audio-Essence). |
| „Tag ist richtig“ / „Markierung entfernen“ | `POST /tag-review`; schreibt nur `data/bpm_tag_reviews.json`. Gilt, solange der Tag diesen Wert trägt. |

Angeboten werden nur die üblichen Tempoebenen des genau gemessenen Takts (ohne Messung die hohe und tiefe Ebene der Schätzer)
und eine eindeutige oder bestätigte ganzzahlige Referenz, jeweils ohne den jetzigen Wert. Der Server berechnet die Werte beim Schreiben selbst neu; andere
Werte lehnt er ab. Im Journal steht der Befund `BPM_DISAGREEMENT` mit der Herkunft
`tag_audit`; korrigierte Tracks gelten als geprüft. Abgewählte oder abgelehnte Tracks bleiben vorgemerkt; bietet der Server einen Wert
nicht mehr an, entfällt die Vormerkung mit einem Hinweis. Während Scan oder Analyse ist das Schreiben gesperrt.

**Sammelvermerk** (`POST /tag-review/bulk`): „Gemeinsam als richtig vermerken …“ listet die Tags mit dem Urteil `PLAUSIBLE` samt
anderer Zählweise, einzeln abwählbar im Panel aus 7.1. Tags, die der Referenz entsprechen, brauchen keinen Vermerk mehr. Der Server rechnet
je Track nach und meldet Übersprungenes. Geschrieben wird nur `data/bpm_tag_reviews.json`, nie eine Musikdatei.

Dieselbe Aktion gibt es für Tags ohne messbaren Takt („Tags gemeinsam behalten …“). Ob ein solcher Tag stimmt, ist nicht belegt; der
Vermerk hält nur fest, dass er so bleiben soll.

**Sammelübernahme der klaren Fälle** (`source: "tag_audit_bulk"`): eine Ausnahme (wie 13.4) von der Regel, dass vorhandene
Werte einzeln gewählt werden. Klar ist ein Fall, wenn der Tag auf dem doppelten Tempo der verwendbaren ganzzahligen
Referenz steht **und** Percival die Referenz bestätigt, oder ohne Referenz, wenn die strenge Feinmessung den Takt belegt **und** die
Empfehlung für die andere Zählweise sicher ist. Als richtig vermerkte Tags zählen nie dazu. „Werte gemeinsam ändern …“ öffnet
die Liste alt → neu im Freigabe-Panel (7.1), einzeln abwählbar; der Server rechnet je Track nach, der Executor legt je Datei Backup
und Journal-Eintrag an. Referenz und Messung sind keine Ground Truth, vorher Stichproben anhören.

### 13.4 Ungenaue Tags korrigieren

`services/bpm/tag_precision.py` findet gültige Tags, die auf der richtigen Tempoebene liegen, aber wenige BPM (höchstens 4 %)
neben der Feinmessung (7.7). Die Karte „Genauigkeit der Tags“ (`bpm_precision.js`) führt durch zwei Schritte:

| Schritt | Aufruf | Wirkung |
|---|---|---|
| Vorhandene Tags genau messen | `POST /analyze` mit `scope: "precision"` | misst gültige Tags mit aktueller Analyse nach, bei unsicherer Analyse ohne genauen Wert auch im ganzen Tempobereich; ergänzt nur den Cache |
| Ungenaue Tags prüfen … | `POST /apply` mit `source: "tag_precision"` | Liste mit Vorher/Nachher, einzeln abwählbar; schreibt nach Bestätigung mit Backup und Journal |

- Vorgeschlagen wird nur mit allen vier Belegen der Feinmessung. Halb- und Doppeltempo wird nie geändert, als richtig vermerkte Tags
  bleiben außen vor. Liegt der Messwert genau zwischen zwei ganzen Zahlen (82,5), gelten beide als richtig.
- Der Server rechnet den Wert je Track neu. Das ist neben den klaren Fällen (13.3) die zweite Ausnahme von der Regel, dass
  vorhandene Werte einzeln gewählt werden. Höchstens 500 Tracks je Freigabe; rückgängig über den Verlauf.
- Messung an der ganzen Bibliothek (2026-12-26): 1304 gültige Tags gemessen, 1081 davon eindeutig, 108 ungenau (62 um 1 BPM, 42 um 2,
  4 um 3 bis 4). Bei 107 von 108 passte der Feinwert in jedem Drittel des Tracks besser als der Tag, bei einem in zwei von dreien.
- Eine frühere Stichprobe enthielt 18 Tags, die genau der Referenz entsprachen; auch dort passte der Feinwert in jedem Drittel besser.
  Eine Referenz wird deshalb genannt, verhindert die Korrektur aber nicht.

## Zugehörige Dokumentationen

[Music Intelligence](../MUSIC_INTELLIGENCE.md) · [BPM-Konsistenztest](BPM_CONSISTENCY_CHECK.md) · [Index](../INDEX.md)
