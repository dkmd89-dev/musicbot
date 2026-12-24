# MusicBot Engineering Baseline v15

> **Status: 🟢 FROZEN (2026-12-24) — Freeze-Gate APPROVED.**
>
> Eingefrorener technischer Referenzpunkt nach dem v14-Freeze (2026-12-23,
> `main` = `7555674`). Die Vorgängerin
> `docs/archive/MusicBot_ENGINEERING_BASELINE_v14.md` bleibt unverändert. Der
> laufende Stand aller offenen/zurückgestellten Punkte bleibt
> `docs/FINDINGS_INDEX.md`; Nachträge gehören in
> `docs/engineering/MusicBot_ENGINEERING_BASELINE_v16.md` (DRAFT).

---

## 1. Metadaten

| Feld | Wert |
|---|---|
| Baseline | v15 (FROZEN, 2026-12-24) |
| Vorgänger | `docs/archive/MusicBot_ENGINEERING_BASELINE_v14.md` (FROZEN 2026-12-23, 8930 passed / 1 skipped / 11 subtests passed / 0 failed) |
| Stand `main` | `00d9a83` (2026-12-24) plus die Zählzahl in `test_genre_specificity_characterization.py` aus dem Freeze-PR; 27 Commits seit `7555674` |
| Letzte Full-Suite-Zahl | **9243 passed, 1 skipped, 11 subtests passed, 1 failed** (2026-12-24, `00d9a83`, drei Teile nacheinander, ca. 20 min, von Claude auf Anweisung des Nutzers). Der Fund ist behoben, Nachlauf der Mapping-/Genre-Tests: 2513 passed (Abschnitt 5) |
| Geänderte Testdateien seit v14 | 63, davon 7 neu |
| ARCH-Phasen | keine eigene ARCH-Nummer; Feature- und Fix-Arbeit am Control Center |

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
| **Alias-Hinweise übernehmen** | PR #463 (2026-12-24) | Alias-Hinweise in Artist-Genres einzeln oder gesammelt übernehmen; neuer Service `services/artist_genre_bulk.py` und zwei additive Endpunkte (eine Sicherung, ein Schreibvorgang). Geprüft mit 1112 Tests der betroffenen Funktionen und dem Volllauf zum Freeze. |

---

## 3. Technical Debt (Schnappschuss, Stand 2026-12-24)

Maßgeblich bleibt `docs/FINDINGS_INDEX.md`. Seit v14 neu oder verändert, alle P3:

| Punkt | Anmerkung |
|---|---|
| Mapping Checks | 5 offene Befunde (vorher 8): Aliase `melancholic pop`, `eurodance`, `uk garage` verdecken gleichnamige Genres; `Nu-Disco` in zwei Kanälen. Nutzerentscheidung |
| Mapping-Tests hängen an Live-Dateien | `mapping/` ist git-ignoriert; Änderungen im Control Center verschieben die Zählzahl der Spezifitäts-Paare (heute 171 → 173) |
| Testreihenfolge | `test_album_consistency.py` vor `test_control_center_repair_api.py` lässt dort zwei Tests scheitern |
| Seitenleiste 768–991 px | fest eingeblendet, DEFER |

Unverändert aus v14: AR-4, AR-5, AR-6, `Afro-Hip`, Statistik-Poller, Mapping-Admin-Lücken.

---

## 4. Security- und Datensicherheits-Hinweise

| Punkt | Befund |
|---|---|
| Stilles Überschreiben in Artist-Genres (ETag aus der Vorschau) | gefunden und behoben (PR #457) |
| Neue Schreibwege | Alias-Sammelspeichern: ADMIN, Same-Origin, ETag je Artist, eine Sicherung, atomar (PR #463) |
| Log-Secret-Check | seit v14 nicht erneut durchgeführt; kein neuer Fund bekannt |
| `POST /api/v1/admin/debug-log` ohne Same-Origin-Prüfung | offen (DOC-06, P3) |

---

## 5. Architecture Freeze

```
🟢 ARCHITECTURE FREEZE — APPROVED (2026-12-24)
```

| Kriterium | Ergebnis |
|---|---|
| Offene P0/P1-Findings | **0** (maschinell gegen `docs/FINDINGS_INDEX.md` geprüft, 289 Tabellenzeilen) |
| Vollständige Testsuite | 9243 passed, 1 skipped, 11 subtests passed, **1 failed**. Ursache: Die Live-Datei `genre_aliases.yaml` wurde im Control Center geändert (`soul`: `R&B` → `Soul`), dadurch 173 statt 171 Spezifitäts-Paare (`blue-eyed soul`, `pop soul`); beide lösen auf den spezifischen Wert auf. Zählzahl nachgezogen; Nachlauf aller Mapping-/Genre-Tests 2513 passed bei unveränderten Mappings. Kein zweiter Volllauf |
| Mappings während des Volllaufs | einmal durch den Nutzer geändert (`genre_hierarchy.yaml`, 12:43); durch den Nachlauf abgedeckt |
| Genre-Konsistenz | `scripts/check_genre_consistency.py`: Offen 0 |
| Bekannte Regressionen | keine |
| Schichtgrenzen-Verletzungen | keine (`tests/test_services_layer_boundary.py` im Volllauf grün) |
| Produktions-Datensicherheit | **PASS** (Abschnitt 4); keine Mapping-Datei durch Claude geändert |

---

## Nach dem Freeze (Betrieb)

Control Center und Bot neu starten: Genre-Änderungen wirken im Bot erst danach.

---

## Baseline Frozen (2026-12-24)

**Diese Datei ist damit abgeschlossen.** Nachträge gehören in
`MusicBot_ENGINEERING_BASELINE_v16.md`, der laufende Finding-Stand in `docs/FINDINGS_INDEX.md`.

## Zugehörige Dokumentationen

[Dokumentations-Index](../INDEX.md) · [Findings-Index](../FINDINGS_INDEX.md)
