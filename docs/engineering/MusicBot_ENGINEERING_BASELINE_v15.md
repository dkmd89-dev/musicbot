# MusicBot Engineering Baseline v15

> **Status: 🟡 DRAFT (angelegt 2026-12-23) — nicht eingefroren.**
>
> Zwischenstand nach dem v14-Freeze (2026-12-23, `main` = `7555674`).
> Die eingefrorene `docs/engineering/MusicBot_ENGINEERING_BASELINE_v14.md` bleibt
> unverändert. Der laufende Stand aller offenen/zurückgestellten Punkte
> bleibt `docs/FINDINGS_INDEX.md`.

---

## 1. Metadaten

| Feld | Wert |
|---|---|
| Baseline | v15 (DRAFT, 2026-12-23) |
| Vorgänger | `docs/engineering/MusicBot_ENGINEERING_BASELINE_v14.md` (FROZEN 2026-12-23, 8930 passed / 1 skipped / 11 subtests passed / 0 failed) |
| v14-Freeze-Stand | `7555674` (2026-12-23) |
| Stand `main` | 2026-12-24, nach PR #461 `0434bcb` (Vorgänger PR #460) |
| Commits seit `7555674` | `86145ac` (Freeze-Commit PR #438: Doku und zwei Testdateien), `6eb6ec7` (nur Doku), `0231ad4` (PR #439: Doku und eine Zeile `.gitignore`), `6d04c38` (PR #440: nur Doku), danach Doku (#441 bis #446) und Produktivcode: #447 (Discovery), #448, #449, #452, #453, #455 (Statistics), #456 (Discover), #457 (Verwaltungsbereiche), #458 (Artist-Genres), #459 (Artist-Identität). |
| Letzte Full-Suite-Zahl | 9218 passed, 1 skipped, 11 subtests passed, 0 failed (2026-12-24, Codestand PR #461 `0434bcb`, drei Teile nacheinander). Davor: 9186 passed (2026-12-24, Codestand PR #459 `18ad643`, vom Nutzer freigegebener Lauf in drei parallelen Teilen; der reihenfolgeabhängige Fund zu `test_control_center_repair_api.py` bleibt offen, beide Dateien liefen in getrennten Teilen) |

---

## 2. Recent Major Changes (seit v14-Freeze, 2026-12-23)

| Bereich | Referenz | Beschreibung |
|---|---|---|
| **v14-Freeze und Nacharbeit** | PR #438 (2026-12-23) | v14 FROZEN, v13 nach `docs/archive/`, DRAFT-v15 angelegt. Im selben Zeitraum: Mapping-/Genre-Tests an die neue `genre_aliases.yaml` angepasst (#433), Genre-Override-Schicht entfernt (#437), Log-Secret-Check ohne Fund (#435), Top-Listen im Statistik-Tab zeigen 8 Einträge (#436). Live-Datei (git-ignoriert): `party schlager` → `Party-Schlager`; Konsistenz-Skript meldet 0 offen (zwei Alias-Hierarchie-Meldungen bestätigt) |
| **Dokumentation neu geordnet** | 2026-12-23 | Hauptdokumente je Funktionsbereich, `control-center/`, `music-pipeline/`, API-/Konfigurations-/Test-Doku. Kein Code geändert. Bericht: `docs/audits/DOCUMENTATION_MODERNIZATION_REPORT_2026-12-23.md` |
| **API-Antworten, Rollen, Fehler, UI-Abweichungen** | PR #440 (`6d04c38`) | Nur Markdown: `docs/control-center/API_RESPONSES.md` neu, API-Referenz und Control-Center-Detailseiten ergänzt |
| **Dokumentationsabschluss** | PR #441, #442 (2026-12-24) | Nur Markdown: Korrekturen aus dem Qualitätsaudit, Findings-Register verdichtet, neue Funde DOC-13 bis DOC-15. Abschlussprüfung: `docs/audits/DOCUMENTATION_FINAL_VERIFICATION_2026-12-23.md` |
| **Dokumentation in Themenordner verschoben** | 2026-12-24 | 20 Dokumente aus dem `docs/`-Root in Themenordner verschoben, neue Ordner `library/`, `music-intelligence/`, `infrastructure/`, `engineering/`. Verweise in Code und Tests nachgezogen (Kommentare, Docstrings und drei Bot-Texte, keine Logik). Alte Pfade: Umzugstabelle in `docs/INDEX.md` |
| **Statistics und Discovery modernisiert** | PR #447, #448, #449, #452, #453, #455 (2026-12-24) | Discovery an den UI-Standard angepasst. Wiedergabeverlauf wird nicht mehr automatisch bereinigt (Nutzerentscheidung). Additive API-Felder (Höraktivität, heutige Songs, Vorperiode, Cover). Übersicht neu, Rückblick mit drei Sub-Tabs. Danach kompaktes Bento-Raster für alle Bereiche. Fehlende Songdauern werden beim Auswerten aus dem Katalog ergänzt, die Hörzeit nennt ihre Abdeckung. Details: `docs/control-center/STATISTICS.md` |
| **Discover als gemeinsamer Bereich** | PR #456 (2026-12-24) | Empfehlungen, Smart Playlists und Artist Intelligence als Reiter von `/discover`; alte Adressen leiten mit Parametern weiter. Bilder, Kennzahlen, „Deine Playlists“, Diagramme. Additive API-Felder `long_unplayed` und `genre_distribution`; `rediscover` unverändert, in der Oberfläche „Passt zu deinem Geschmack“. Keine Mapping-Änderung. Details: `docs/MUSIC_INTELLIGENCE.md` |
| **Verwaltungsbereiche und Mapping-Konsistenz** | PR #457 (2026-12-24) | Vier Sidebar-Bereiche ohne Unterpunkte (Genre-Verwaltung, Artist-Identität, Auto Learn, Mapping Checks), Unterseiten als Reiter; alte Adressen leiten weiter. Listen mit Suche, Filterknöpfen statt Kennzahl-Karten und Bearbeiten/Löschen im Seitenpanel; Overrides je Artist gebündelt, Artist-Genres mit A–Z-Sprungleiste, Widersprüche zwischen Overrides und Case Preserve direkt angleichbar. Sieben neue lesende Genre-Regeln mit Schweregrad und Link zum Eintrag; Whitelist-Format unverändert. Behoben: Artist-Genres speicherte mit dem ETag aus der Vorschau (stilles Überschreiben möglich). Additive API-Felder `severity`, `subject`, `link`, `counts`, `peer`, `same_name`. Keine Mapping-Änderung. Details: `docs/control-center/MAPPINGS.md` |
| **Artist-Genres mit Beschreibung und Status** | PR #458 (2026-12-24) | Beschreibung, Secondary-Genres und Status direkt in der Liste, Panel mit Details und Quellen, Speichern nur nach Zusammenfassung. Neuer lesender Service `services/artist_genre_overview.py`; additive API-Felder in `GET …/genre-mappings`. Behoben: ein Eintrag ohne Primary-Genre machte die ganze Liste unbenutzbar; die A–Z-Sprungleiste ließ die Zielzeile unter der Leiste verschwinden. Keine Mapping-Änderung. |
| **Artist-Identität als Zeilenliste** | Branch `feat/artist-identitaet-zeilen` (2026-12-24, noch nicht gemergt) | Artist Overrides, Known Artists und Case Preserve zeigen wie Artist-Genres eine Zeile je Artist mit Schreibungen, Status und Hinweis statt Chip-Blöcken; zu klärende Einträge zuerst, danach Sprungleiste A–Z. Schmal: Buchstaben als Trennzeilen (auch Artist-Genres). Alle Verwaltungslisten: „Filter zurücksetzen“ ohne Treffer. Nur Oberfläche, keine API- oder Mapping-Änderung. |
| **Genre-Verwaltung modernisiert** | PR #461 (2026-12-24) | Mapping-Typen als Tab-Leiste, Verwerfen-Schutz im Editor, Schutz vor veralteten Ladeantworten, sichtbare Backend-Hinweise; Artist-Genres mit aufklappbaren Warnungen, Feldvalidierung, flacher Filterleiste und Tablet-Layout. Genre-Filter als Regel-Manager mit Kategorien aus den Kommentar-Überschriften (`services/genre_filter_categories.py`); Speichern erhält die Kommentare, API nur additiv erweitert. Keine Änderung an Genre-Auflösung oder Mapping-Dateien. |
| **Alias-Hinweise übernehmen** | Branch-PR nach #462 (2026-12-24) | Alias-Hinweise in Artist-Genres einzeln oder gesammelt übernehmen; neuer Service `services/artist_genre_bulk.py` und zwei additive Endpunkte (eine Sicherung, ein Schreibvorgang). Geprüft mit 1112 Tests der betroffenen Funktionen; Vollsuite für diesen Stand noch offen. |

---

## 3. Offen vor einem Freeze

- [x] Vollsuite nach dem Freeze (2026-12-24: 9186 passed, Abschnitt 1); vor dem Freeze-Gate mit dem dann aktuellen Stand wiederholen
- [ ] Control Center und Bot neu starten (Genre-Änderungen wirken erst danach)
- [ ] Freeze-Gate-Audit (Abschnitt 6 nach v14-Vorbild) und Statuswechsel auf FROZEN
- [ ] Referenzen in `README.md`, `docs/INDEX.md`, `CLAUDE.md` §30 auf v15 umstellen, v14 nach `docs/archive/`

## Zugehörige Dokumentationen

[Dokumentations-Index](../INDEX.md) · [Findings-Index](../FINDINGS_INDEX.md)
