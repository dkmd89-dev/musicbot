# MusicBot Engineering Baseline v16

> **Status: 🟡 DRAFT (angelegt 2026-12-24) — nicht eingefroren.**
>
> Zwischenstand nach dem v15-Freeze. Die eingefrorene
> `docs/engineering/MusicBot_ENGINEERING_BASELINE_v15.md` bleibt unverändert.
> Der laufende Stand aller offenen Punkte bleibt `docs/FINDINGS_INDEX.md`.

---

## 1. Metadaten

| Feld | Wert |
|---|---|
| Baseline | v16 (DRAFT, angelegt 2026-12-24, Stand 2026-12-27) |
| Vorgänger | `docs/engineering/MusicBot_ENGINEERING_BASELINE_v15.md` (FROZEN 2026-12-24) |
| Letzte Full-Suite-Zahl | 10537 passed, 1 skipped, 11 subtests passed, 0 failed (2026-12-27, Stand PR #536, in drei Teilen) |

---

## 2. Recent Major Changes (seit v15-Freeze)

| Bereich | Referenz | Beschreibung |
|---|---|---|
| Library/Control Center | PR #536, [BPM Analyzer](../music-intelligence/BPM_ANALYZER.md) 13.3 | BPM: Werte der Tag-Prüfung vormerken und mit einer Vorschau und Bestätigung gemeinsam schreiben (Serverprüfung, Backup und Journal je Track unverändert); behoben: Tag-Prüfung blieb nach dem Neuladen der Seite leer, kleine Abweichungen hießen „anderer Takt“ |
| Library/Control Center | PR #535, [BPM Analyzer](../music-intelligence/BPM_ANALYZER.md) 7.7/13 | BPM: Suche im ganzen Tempobereich auch für vorhandene Tags mit unsicherer Analyse; Vorschläge für ungenaue Tags und anderen Takt nur einzeln, Tags ohne messbaren Takt gemeinsam behaltbar, Messung Teil von „Automatisch vorbereiten“ |
| Library/Control Center | PR #534, [BPM Analyzer](../music-intelligence/BPM_ANALYZER.md) 13 | BPM: Urteil je unsicherem Tag (bestätigt, plausibel, anderes Tempo empfohlen, offen) aus Referenz, Messung und Segmenten; Track-Details mit Ergebnis und Entscheidung oben, Messwerte eingeklappt |
| Genre/Control Center | PR #466, [Mappings](../control-center/MAPPINGS.md) 2.5/2.6 | Genre-Analyse (nur lesend, neue Variable `NAVIDROME_DB_PATH`) und Entfernen einzelner Genre-Aliase mit Vorschau |
| Control Center | PR #467, [Mappings](../control-center/MAPPINGS.md) 2.5 | Genre-Analyse Schritt 1: Abschnitte, zwei Filterebenen, Sortierung, Seitengröße, „/“ für die Suche (reine Darstellung, `ccList` additiv erweitert) |
| Genre/Control Center | PR #468, [Mappings](../control-center/MAPPINGS.md) 2.5 | Genre-Analyse Schritt 2: Konfliktursachen als Feld `conflict_kinds` und als Badge, Zusammenfassung oben im Seitenpanel |
| Control Center | PR #469, [Mappings](../control-center/MAPPINGS.md) 2.5 | Genre-Analyse Schritt 3: Neustart-Banner aus dem vom Bot gemeldeten Ladestand, Neustart mit Bestätigung und Rückmeldung (keine neue API) |
| Genre/Control Center | PR #470, [Mappings](../control-center/MAPPINGS.md) 2.5 | Genre-Analyse Schritt 4: Protokoll der Genre-Änderungen (`data/genre_audit.jsonl`, nur ergänzend) mit Begründung, gefüllt aus allen Schreibwegen des Control Centers |
| Genre/Control Center | PR #471, [Mappings](../control-center/MAPPINGS.md) 2.5 | Genre-Analyse Schritt 5: „Rückgängig“ im Toast für Entscheidungen und übernommene Mappings; Speichern-Antworten von Genre-Aliasen und -Hierarchie nennen `backup_version_id` |
| Genre/Control Center | PR #472, [Mappings](../control-center/MAPPINGS.md) 2.5 | Genre-Analyse Schritt 6: ungenutzte Genres einzeln oder gesammelt entfernen über einen Endpunkt, der Empfehlung und Begründung selbst prüft und alles oder nichts schreibt |
| Genre/Metadaten | PR #474, [Genre-System](../GENRE_SYSTEM.md) §2 | Genres der Hierarchie werden bei externen Tags nicht mehr durch einen allgemeineren Teilwort-Alias ersetzt (7 Genres betroffen, u. a. Indie Pop); wirkt auf neue Downloads |
| Genre/Metadaten | PR #475, [Genre-System](../GENRE_SYSTEM.md) §2 | Genres aus externen Tags behalten die Schreibweise der Hierarchie (6 Abkürzungen, u. a. NDW, EDM, UK Drill) |
| Genre/Control Center | PR #476, [Mappings](../control-center/MAPPINGS.md) 2.5 | Genre-Analyse mit Anleitung, Schritt 1 (Backend): Feld `guidance` mit Ursache und Lösungen, Zusammenführen eines Genres mit seinem Alias-Ziel samt Rücknahme; Oberfläche folgt |
| Control Center | PR #477, [Mappings](../control-center/MAPPINGS.md) 2.5 | Genre-Analyse mit Anleitung, Schritt 2 und 3 (Oberfläche): nächster Schritt, Aufgabe je Befund, Lösungskarten im Seitenpanel, Vorschau vorher/nachher und „Rückgängig“; Dialoge und Seitenpanel geben den Tastaturfokus zurück |
| Genre/Mapping | PR #478, [Mappings](../control-center/MAPPINGS.md) 2.4 | Eine gemeinsame Whitelist für Control Center und Kommandozeilen-Prüfungen, Schreiben mit Sperre und Sicherung; HIER-1 abgeschlossen (`Afro-Hip` bleibt) |
| Tests | PR #479 | Bekannte Spezifitäts-Paare 174 → 175 nach dem neuen Alias `indie poprock` → `Pop Rock` |
| Artist/Metadaten | PR #480, [Artist & Titel](../music-pipeline/ARTIST_TITLE.md) | Songtitel werden nicht mehr als Artist-Schreibweise in `case_preserve.yaml` gelernt: Nachschlagen beim Titel-Tausch und im Duplikat-Check läuft mit `learn=False`; vorhandene Einträge bleiben unverändert |
| Download | PR #481, [Download](../music-pipeline/DOWNLOAD.md) | Verwaiste Download-Slots (Server-Neustart, Absturz) werden automatisch freigegeben; vorher wartete nach einem Neustart jeder Download endlos |
| Download/Metadaten | PR #482, [Artist & Titel](../music-pipeline/ARTIST_TITLE.md) | „(Musikvideo)“ wird aus Titeln entfernt; MusicBrainz-Suchen und jeder wiederholte HTTP-Versuch stehen in `logs/musicbrainzclient.log`, ein Ausfall ist von „kein Treffer“ unterscheidbar |
| Duplikate | PR #483, [Download](../music-pipeline/DOWNLOAD.md) | Einzel-Downloads erkennen denselben Titel auch als nummerierte Album-Datei und bei „Artist x Gast - Titel“ |
| Artist/Metadaten | PR #484, [Artist & Titel](../music-pipeline/ARTIST_TITLE.md) | MusicBrainz-Suchtreffer werden nur verglichen, nicht mehr als Schreibweise gelernt |
| Konfiguration | PR #483, [Konfiguration](../infrastructure/CONFIGURATION.md) | Neue Variable `MUSICBRAINZ_CONTACT` für die Kennung an MusicBrainz |
| Download | PR #486, [Download](../music-pipeline/DOWNLOAD.md) | Dateien im Download-Ordner tragen die Video-ID; zwei gleichnamige Videos brechen parallel nicht mehr mit „Quelldatei nicht gefunden“ ab |
| Artist/Metadaten | PR #487, [Artist & Titel](../music-pipeline/ARTIST_TITLE.md) | Artists mit Trennzeichen im Namen („Earth, Wind & Fire“, „AC/DC“) werden nicht mehr zerlegt |
| Metadaten | [Metadaten](../music-pipeline/METADATA.md) | Jahr eines Einzel-Downloads kommt aus der MusicBrainz-Release-Gruppe, sonst aus YouTube; Live-Mitschnitte verlieren bei gleicher Ähnlichkeit |
| Genre/Metadaten | PR #490, [Genre-System](../GENRE_SYSTEM.md) §2 | MusicBrainz-Genres werden nach Stimmen gewählt, kuratierte Genres kommen an; keine Genres mehr von ähnlich geschriebenen Artists, abgeleitete Genres werden nicht gelernt |
| Artist/Metadaten | PR #491, [Artist & Titel](../music-pipeline/ARTIST_TITLE.md) | Aliase, bekannte Artists und Schreibweisen werden erst nach zwei verschiedenen Songs gelernt |
| Artist/Metadaten | PR #492, [Artist & Titel](../music-pipeline/ARTIST_TITLE.md) | Offizielle Artist-Namen aus dem MusicBrainz-Eintrag des Songs, Sonderzeichen bleiben erhalten, MusicBrainz-Artist-ID gehört zum Hauptartist |
| Artist/Metadaten | PR #494, [Artist & Titel](../music-pipeline/ARTIST_TITLE.md) | Eigene Einträge und Library-Ordner bestimmen auch den Zielordner; ein Album landet nicht mehr in zwei Ordnern |
| Artist/Metadaten | PR #496, [Artist & Titel](../music-pipeline/ARTIST_TITLE.md) | Gast-Artists kommen auch aus der Artist-Liste von YouTube Music, aus MusicBrainz und aus Titeln ohne Artist; „Stay With Me“ wird nicht mehr zu „Stay“ mit Gast „Me“ |
| Metadaten | [Artist & Titel](../music-pipeline/ARTIST_TITLE.md) | Hinweise auf die Tonqualität („BEST QUALITY“, „(HQ Audio)“) fallen aus Titel und MusicBrainz-Suche weg |
| Music Intelligence | PR #525 bis #530 und #532, [Hybrid Discovery](../music-intelligence/HYBRID_DISCOVERY_BLUEPRINT_1_0.md) H1–H6 | Ähnliche Titel auch nach Klang (AudioMuse-AI, optional): vier Arten zur Auswahl, Klangverlauf mit geglättetem Tempo und höchstens drei Titeln je Künstler, ohne AudioMuse die lokale Liste; Stücke unter 45 Sekunden entfallen |
| Control Center | PR #531, [Discovery 2.0](../music-intelligence/DISCOVERY_2_0.md) | Titelsuche auf Discover; statische Dateien mit `Cache-Control: no-cache`, damit Browser nach Updates keine alten Skripte verwenden |
| Music Intelligence | [Discovery 2.0](../music-intelligence/DISCOVERY_2_0.md) Phase 6 | „Neue Musik“: Veröffentlichungen der eigenen Künstler aus MusicBrainz, die in der Library fehlen, mit Merkliste und zwei Filtern; kein Download |
| Music Intelligence | [Discovery 2.0](../music-intelligence/DISCOVERY_2_0.md) Phase 5 | Empfehlungen, Künstlergruppen und Genres lassen sich als Playlist übernehmen; bestehende Playlists werden ergänzt, Dubletten und zwischenzeitliche Änderungen vor dem Schreiben erkannt |
| Music Intelligence | [Discovery 2.0](../music-intelligence/DISCOVERY_2_0.md) Phase 4 | Discover spielt Titel direkt über den Player der Navidrome-Seite, zeigt ähnliche Titel und sucht Künstler, die zu mehreren gewählten passen; sehr verbreitete Genres verbinden Künstler nicht mehr allein |
| Music Intelligence | [Discovery 2.0](../music-intelligence/DISCOVERY_2_0.md) Phase 3a.1 | „X/Y neu“ heißt jetzt „ungehörte Tracks“, einheitlich „gemeinsame Genres“, Anfangsbuchstabe statt Navidromes Stern-Bild, „Bereits entdeckt“ als Status, „Wiederentdecken“ nur mit Künstlern |
| Music Intelligence | [Discovery 2.0](../music-intelligence/DISCOVERY_2_0.md) Phase 3a, Feinschliff | Offene Abschnitte statt Karten, runde Künstlerbilder, höchstens zwei Textzeilen, Marken mit aktivem Abschnitt; gemeinsame und passende Genres als Zahlenfelder vom Server, Auswahl und Reihenfolge unverändert |
| Music Intelligence | [Discovery 2.0](../music-intelligence/DISCOVERY_2_0.md) Phase 3 | Discover-Startseite mit Tagesvorschlag und Künstlerspalte; „Für später“, „Nicht interessiert“ und „Bereits entdeckt“ dauerhaft je Nutzer, mit Merkliste und Verlauf; kompakte Zeilen statt langer Texte |
| Music Intelligence | [Discovery 2.0](../music-intelligence/DISCOVERY_2_0.md) Phase 1 und 2 | Plays über ID, Titel und Version zugeordnet; „Für dich“ und „Noch nicht gehört“ mit Gründen, Zeitraum 7/30/90 Tage; mobiles Menü bricht auf niedrigen Bildschirmen nicht mehr um (alle Seiten) |
| Library | PR #516, [BPM Analyzer](../music-intelligence/BPM_ANALYZER.md) 7.7 | BPM: Suche im ganzen Tempobereich, wenn sich die Schätzer widersprechen; nur für Tracks ohne gültigen Tag |
| Library/Control Center | PR #515, [BPM Analyzer](../music-intelligence/BPM_ANALYZER.md) 13.4 | BPM: ungenaue vorhandene Tags anhand der Feinmessung gesammelt korrigieren, nach Bestätigung, Tempoebene bleibt |
| Library/Control Center | PR #514, [BPM Analyzer](../music-intelligence/BPM_ANALYZER.md) 7.7 | BPM: Feinmessung für offene Tracks und Vorbereitung mit einem Klick; Schreiben weiter nur nach Bestätigung |
| Library/Control Center | PR #514, [BPM Analyzer](../music-intelligence/BPM_ANALYZER.md) 7.6 | BPM: Empfehlung bei mehreren möglichen Werten, an importierten Referenzen gemessen; reine Anzeige, Schreibprüfung unverändert |
| Control Center | PR #513, [BPM Analyzer](../music-intelligence/BPM_ANALYZER.md) 7.5 | BPM: Werte unsicherer Tracks vormerken und in einem Auftrag schreiben; Serverprüfung je Track unverändert |
| Control Center | PR #512, [BPM Analyzer](../music-intelligence/BPM_ANALYZER.md) 7.4/12.3a/13 | BPM: Übersicht mit nächstem Schritt, „Scan & Analyse“ als ein Reiter, Zähler, Nachanalyse nur veralteter Ergebnisse; Sammelvermerk für Tags, die die Referenz bestätigt; Segmentlauf und CSV-Arbeitsliste für Tracks ohne BPM. Kein neuer Schreibweg in Musikdateien |
| Library/Control Center | PR #511, [BPM Analyzer](../music-intelligence/BPM_ANALYZER.md) 7.3 | BPM-Verlauf mit Vorher/Nachher je Track und Rückgängig ganzer Läufe oder einzelner Tracks (zwei neue Endpunkte, `bpm_undo.py`). Gleicher Schreibweg wie die Freigabe; der Executor darf `tmpo` nur mit ausdrücklichem `undo` entfernen |
| Control Center | PR #510, [BPM Analyzer](../music-intelligence/BPM_ANALYZER.md) 7.1/7.2 | BPM: Vorschau mit Filtern, Sortierung und Confidence-Skala; Blättern in den Track-Details, „Danach den nächsten Track öffnen“ und Tastenkürzel. Abgelehnte Schreibaufträge melden sich als Warnung statt „abgeschlossen“; der Zähler der Sammelfreigabe nennt nur sichtbare Tracks. Schreibregeln und API unverändert |
| Control Center | PR #509, [BPM Analyzer](../music-intelligence/BPM_ANALYZER.md) 7.1 | BPM: Track-Details mit sechs Abschnitten und einheitliche Freigabe (Vorschau, dann Bestätigung) für alle Schreibwege; Schreibregeln und API unverändert. Fix in `ccConfirm` (alle Seiten): Ein OK während der Einblendung ließ den Dialog stehen, ein folgendes „Zurück“ galt als Zustimmung |
| Mapping/Control Center | [Mappings](../control-center/MAPPINGS.md) 3.9/3.10 | Mapping Management 2.0, erster Teil: Auto-Learn-Einträge löschen (ETag, Sperre, Backup, Begründung), gemeinsame Artist-Details, Handlungsempfehlung je Konsistenzbefund, Auto-Learn-Übersicht |
| Mapping/Control Center | [Mappings](../control-center/MAPPINGS.md) 2.4 | Entscheidungsdialog: Genre-Verweise der Artists lassen sich direkt ersetzen; Empfehlung berücksichtigt Dopplung, Schreibvariante, Genre-Filter und ähnlich benannte Genres |
| Mapping/Control Center | [Mappings](../control-center/MAPPINGS.md) 2.4 | Gemeinsamer Entscheidungsdialog für alle Mapping-Befunde: Empfehlung und Begründungspflicht aus dem Backend, Ausführung mit ETag-Prüfung; drei neue Prüfregeln (Genre-Verweise und Dopplungen in Artist-Genres, verwaiste gelernte Einträge). „Bestätigen“ gegen eine Regel und „Ignorieren“ verlangen jetzt eine Begründung |
| Control Center | [Ausbauplan](../control-center/MAPPING_UI_PLAN.md) Phase 8 | YAML-/JSON-Prüfung führt zur Korrektur (Editor an der Fehlerzeile, Versionen); Fix: eine Mapping-Version ließ sich nicht wiederherstellen, solange die aktuelle Datei fehlerhaft war |
| Control Center | [Ausbauplan](../control-center/MAPPING_UI_PLAN.md) Phase 7 | Neustart-Status für Artist-Genres, Artist-Identität und Auto Learn; der Bot meldet deren Hashes beim Start. Bei selbst beschriebenen Dateien Warnung nur nach eigener Änderung (`changed_outside` sonst) |
| Control Center | [Ausbauplan](../control-center/MAPPING_UI_PLAN.md) Phase 6 | Genre-Mappings: Sortierung (Kanäle, Aliase, Filter, Hierarchie), kompakter Listenkopf, globale Suche im Seitenkopf, „Verwendung“ im Editor-Panel und im Genre-Baum (nur Darstellung, keine neuen Schreibwege) |
| Control Center | [Ausbauplan](../control-center/MAPPING_UI_PLAN.md) Phase 5 | Artist-Genres und Artist-Identität als Verwaltungsliste (Sortierung, Konflikte zuerst, „Verwendung“, „/“); Fix: das Artist-Genres-Panel zeigte seit #463 beim Öffnen „[object HTMLButtonElement]“ als Warnung |
| Control Center | [Ausbauplan](../control-center/MAPPING_UI_PLAN.md) Phase 4 | Auto Learn als Prüfliste (Gruppen, Sortierung, „nächster Schritt“, „/“), „Verwendung“ im Panel; Fix: das Discogs-Panel ließ sich seit #461 nicht öffnen |
| Control Center | [Ausbauplan](../control-center/MAPPING_UI_PLAN.md) Phase 3 | Gemeinsames Änderungsprotokoll für alle Mapping-Schreibwege, Pflicht-Begründung beim Löschen, „Protokoll“ auf jeder Mapping-Seite; CONFIRMED-Einträge löschbar |
| Control Center | [Ausbauplan](../control-center/MAPPING_UI_PLAN.md) Phase 2 | Genre-Mappings: Suche über alle Mapping-Typen mit „Verwendet in“ (nur lesend, kein neuer Endpunkt) |
| Control Center | [Ausbauplan](../control-center/MAPPING_UI_PLAN.md) Phase 1 | Konsistenzprüfung als Pilot der Prüfliste: nächster Schritt, zwei Filterebenen, Gruppen nach Schweregrad, Sortierung, „/“ (reine Darstellung). Vollsuite vor Phase 1 (2026-12-25, Stand PR #498): 9733 passed, 1 skipped, 11 subtests passed |

## Zugehörige Dokumentationen

[Dokumentations-Index](../INDEX.md) · [Findings-Index](../FINDINGS_INDEX.md)
