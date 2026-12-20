# BPM Analyzer (Control Center › Music Intelligence)

**Status:** CURRENT (implementiert, noch nicht committet) · **Seite:** `/bpm-analyzer` · **API:** `/api/v1/music-intelligence/bpm`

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
| Analyse-Subprozess-Steuerung | `services/bpm/runner.py`, `scripts/bpm_analyze.py` |
| Domänenregeln (rein) | `services/library_repair/bpm_repairs.py` |
| Schreib-Executor | `services/library_repair/bpm_executor.py` |
| Apply-Orchestrierung | `services/library_repair/bpm_service.py` |
| Router / Schemas | `control_center/routers/bpm.py`, `control_center/schemas/bpm.py` |
| Seite | `templates/bpm_analyzer.html`, `static/pages/bpm_analyzer.js` |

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
| Überschreiben | nur genau ein Track pro Anfrage, `individually_confirmed` **und** `overwrite_confirmed`; im UI zwei unabhängige Schritte (Checkbox im Panel, danach Bestätigungsdialog unmittelbar vor dem Job-Start); Sammelfreigabe überschreibt nie |
| Journal | alter/neuer Wert, Analyse, Benutzerentscheidung (`after.decision`) |
| CSRF / Rolle | `verify_same_origin`, `AccessLevel.ADMIN` |
| Abbruch | SIGTERM; Analyse schreibt nichts, Teilergebnisse bleiben im Cache |
| RAM | max. 4 Worker (Standard 2), 700 MB je Worker, höchstens 60 % des freien RAM, Worker-Recycling nach 25 Tracks |

## 6. API (ADMIN; POST mit Same-Origin-Prüfung)

| Methode | Pfad | Zweck |
|---|---|---|
| GET | `/overview` | Kennzahlen, Engine, laufende Analyse |
| GET | `/preview` | Zeilen und Gruppen (`ready`, `review`, `disagreement`, `failed`) |
| GET | `/history` | BPM-Schreibläufe aus dem Repair-Journal |
| POST | `/scan` | Job `bpm_scan` |
| POST | `/analyze` | Job `bpm_analyze` (`scope` = `eligible`/`selected`, `track_ids`, `include_valid`); 409 ohne Scan oder bei laufendem Job, 503 ohne Engine |
| POST | `/apply` | Job `bpm_apply` (`scan_id`, `confirmed: true`, `items`); 422 bei ungültiger Anfrage |

Abbrechen: `POST /api/v1/jobs/{id}/cancel` (nur Analyse). Der Apply-Job ist atomar und nicht abbrechbar.

## 7. Nutzung

1. **Bibliothek scannen** → Übersicht zeigt fehlende/ungültige Werte.
2. **BPM analysieren** (alle geeigneten oder einzelne Tracks), Fortschritt im Seitenkopf.
3. **Vorschau & Freigabe:** „Bereit zur Freigabe“ per Auswahl → Freigabe-Panel mit Vorschau → „BPM schreiben“. Unsichere Tracks: Kandidat wählen + Bestätigung. Abweichungen: „Überschreiben …“ mit altem/neuem Wert und Begründung.
4. **Verlauf:** Schreibläufe.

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
(echter Subprozess), `test_bpm_apply_service.py`, `test_control_center_bpm_api.py`, `test_control_center_bpm_page.py`, `test_bpm_review_fixes.py` (Cache-Hash, Executor-TOCTOU, doppelte Bestätigung).
