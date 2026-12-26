# MusicBot – Mapping-Prüfungen und Artist-Genres-Verwaltung im Control Center

[Hauptdokumentation](../CONTROL_CENTER.md) · [API-Referenz](API_REFERENCE.md) · [Index](../INDEX.md)

**Dokumenttyp:** CURRENT  
**Bereich:** MusicBot Control Center  
**Stand:** 24.12.2026  
**Betroffene Komponenten:** `control_center/`, `services/`, `artist_genre.yaml`, `auto_learned_genre.json`

---

## 1. Zweck und Überblick

Das MusicBot Control Center wurde um zwei eigenständige Verwaltungsbereiche für die Mapping- und Genre-Daten erweitert:

1. **Mapping Checks** – zentrale Prüfungs- und Kontrolloberfläche für Mapping-Dateien sowie die kontrollierte Bearbeitung automatisch gelernter Genre-Zuordnungen.
2. **Artist-Genres** – eigenständige Verwaltungsoberfläche für die manuelle Künstler-Genre-Zuordnung in `artist_genre.yaml`.

Beide Bereiche verfolgen unterschiedliche Aufgaben und greifen auf unterschiedliche Datenquellen zu.

| Bereich | Datenquelle | Hauptaufgabe |
|---|---|---|
| Mapping Checks | YAML- und JSON-Mapping-Dateien | Syntax-, Daten- und Konsistenzprüfungen |
| Learn Genre (jetzt unter Auto Learn) | `auto_learned_genre.json` | Automatisch erkannte Genre-Zuordnungen prüfen und bearbeiten |
| Artist-Genres | `artist_genre.yaml` | Manuelle Artist-Genre-Zuordnungen verwalten |

Die Trennung ist bewusst gewählt:

- Manuelle Genre-Zuordnungen bleiben die maßgebliche, geschützte Vorgabe.
- Automatisch gelernte Genre-Zuordnungen werden separat verwaltet.
- Prüfungen dürfen Mapping-Dateien nicht unkontrolliert verändern.
- Schreiboperationen müssen gegen parallele Änderungen und Datenverlust abgesichert sein.

Beide Verwaltungsbereiche sind in die bestehende FastAPI-, Jinja2- und Tabler-Struktur integriert. Es wurde kein zusätzliches JavaScript-Framework eingeführt.

---

# 2. Zentrale Mapping-Prüfungsseite

## 2.1 Zugriff und Navigation

Die zentrale Prüfungsseite ist unter folgender Control-Center-Route erreichbar:

`/controlcenter/mapping-checks`

Sie besitzt einen eigenen Eintrag in der linken Seitenleiste und eine eigenständige Seitenstruktur.

Die Oberfläche besteht aus drei Prüfbereichen:

1. YAML-Prüfung
2. JSON-Prüfung
3. Konsistenzprüfung

Jeder Prüfbereich ist ein Reiter mit eigener Adresse: `?tab=yaml` (Standard), `?tab=json`, `?tab=consistency`.

Die Pflege der manuellen Artist-Mappings (`artist_overrides`, `known_artists`, `case_preserve`) liegt seit 2026-12-24 unter **Artist-Identität** (Abschnitt 12).

Learn Genre ist seit der Auto-Learn-Erweiterung nicht mehr Teil dieser Seite, sondern
liegt unter **Maintenance › Auto Learn › Learn Genre** (`/auto-learn/learn-genre`).
Die Learn-Genre-Endpunkte unter `/api/v1/admin/mapping-checks/learn-genre` und der
Service bleiben unverändert. Siehe `docs/control-center/AUTO_LEARN.md`.

Die Ergebnisse werden innerhalb derselben Seite dargestellt. Über die Schaltfläche „Prüfung starten“ können die Prüfergebnisse erneut geladen werden.

Die Seite ist für Benutzer mit ADMIN-Berechtigung vorgesehen.

## 2.2 YAML-Prüfung

Die YAML-Prüfung untersucht die YAML-Dateien im konfigurierten Mapping-Verzeichnis.

Sie erkennt insbesondere:

- Fehlerhafte YAML-Syntax
- Nicht lesbare oder ungültige Mapping-Dateien
- Fehlerpositionen innerhalb einer Datei
- Zeilen- und Spaltenangaben
- Den betroffenen Quelltext, soweit verfügbar

Die Ergebnisse werden übersichtlich dargestellt.

Kennzahlen:

- Anzahl geprüfter Dateien
- Anzahl valider Dateien
- Anzahl fehlerhafter Dateien

Damit können fehlerhafte YAML-Dateien erkannt werden, bevor sie an anderer Stelle zu Problemen führen.

**Wichtig:** Die Prüfung arbeitet lesend. Sie korrigiert oder überschreibt keine Mapping-Dateien.

## 2.3 JSON-Prüfung

Die JSON-Prüfung untersucht die JSON-Dateien im Mapping-Verzeichnis.

Sie prüft die syntaktische Gültigkeit und stellt Fehler mit möglichst genauer Position dar.

Angezeigt werden:

- Dateiname
- Prüfstatus
- Fehlerposition
- Fehlermeldung
- Betroffene Quelltextzeile, sofern vorhanden

Auch hier gilt: Die Prüfung verändert keine Quelldateien.

### Von der Fehlerstelle zur Korrektur (YAML und JSON)

Jede fehlerhafte Datei nennt ihre Wege zur Korrektur (`repair` im Prüfergebnis, `control_center/routers/mapping_checks.py`):

| Datei | Wege |
|---|---|
| `channel_genre.yaml`, `genre_aliases.yaml`, `genre_filters.yaml`, `special_channel.yaml` | „Im Editor korrigieren“ (YAML-Editor, Cursor auf der Fehlerzeile) und „Version wiederherstellen“ |
| `genre_hierarchy.yaml` | nur „Version wiederherstellen“ (kein Rohtext-Editor) |
| alle übrigen YAML- und JSON-Dateien | Hinweis: auf dem Server korrigieren |

Die Links führen auf `/mappings?type=…&open=yaml&line=…` bzw. `&open=versions`; sie öffnen nur das Panel und schreiben nichts.

**Wiederherstellen bei fehlerhafter Datei:** Lässt sich die aktuelle Datei nicht auswerten, entfällt der fachliche Vergleich (`current_unreadable`), und der ETag hängt an den Bytes der Datei. Sperre, Sicherung des fehlerhaften Stands und atomares Schreiben bleiben unverändert. Eine Datei, die nicht als UTF-8 lesbar ist, wird nicht überschrieben (`MappingUnavailableError`), weil sie sich nicht sichern lässt.

## 2.4 Konsistenzprüfung

Die Konsistenzprüfung untersucht Beziehungen und mögliche Widersprüche zwischen unterschiedlichen Mapping-Dateien.

Sie ist keine reine Syntaxprüfung. Eine Datei kann syntaktisch korrekt sein und trotzdem widersprüchliche oder auffällige Einträge enthalten.

Aktuell umfasst die Prüfung 18 Bereiche. Die letzten zehn (`services/mapping_check_genres.py`) prüfen Genre-Dateien und Genre-Verweise der Artists:

| Prüfbereich | Aufgabe |
|---|---|
| `case_preserve_vs_overrides` | Erkennt widersprüchliche Künstlernamen zwischen `case_preserve.yaml` und `artist_overrides.json`. |
| `genre_filters_duplicates` | Erkennt doppelte Einträge in `genre_filters.yaml`. |
| `featured_artists_bad_names` | Erkennt auffällige oder fehlerhafte Featured-Artist-Namen. |
| `featured_artists_status` | Prüft die Plausibilität von Status und Beobachtungsanzahl. |
| `auto_learned_vs_manual` | Erkennt Genre-Abweichungen zwischen bestätigten bzw. gelernten Einträgen und manuellen Vorgaben. |
| `auto_learned_observed_with_manual` | Erkennt OBSERVED-Einträge, für die bereits eine manuelle Genre-Zuordnung existiert. |
| `featured_artists_self_reference` | Erkennt Selbstreferenzen bei Featured Artists. |
| `case_preserve_solo_group_mapping` | Erkennt mögliche Solo-zu-Gruppen-Zuordnungen in `case_preserve.yaml`. |
| `mapping_duplicate_keys` | Doppelte YAML-Schlüssel; YAML behält stillschweigend nur den letzten Wert. |
| `genre_hierarchy_structure` | Fehlende Eltern, Selbstbezug, Zyklen, Dopplungen nur in der Schreibweise. |
| `genre_alias_target` | Alias-Ziel fehlt in der Hierarchie oder ist anders geschrieben; Ketten, Zyklen, widersprüchliche Ziele. |
| `genre_alias_shadows_genre` | Der Alias ist selbst ein Genre der Hierarchie und wird beim Normalisieren ersetzt. |
| `channel_genre_unknown` | Kanal-Genre ist weder Genre noch Alias (Warnung) oder nur ein Alias (Hinweis). |
| `genre_filter_child_genre` | Gefiltertes Secondary-Genre ist ein Untergenre der Hierarchie (Hinweis; gefilterte Wurzel-Genres sind üblich und werden nicht gemeldet). |
| `special_channels_conflict` | Kanal in mehreren Kategorien (Warnung), doppelt oder leere Kategorie (Hinweis). |
| `artist_genre_reference` | Manuelle Zuordnung ohne Primary-Genre (Fehler), mit einem Genre, das weder Genre noch Alias ist, oder mit einem doppelten Genre (Warnung). |
| `artist_genre_duplicate` | Artist steht in unterschiedlicher Schreibung mehrfach in `artist_genre.yaml` (Fehler). |
| `learned_genre_orphan` | Verwaister gelernter Eintrag: kein Primary-Genre, Genre weder in der Hierarchie noch als Alias, unbekannter Lernstatus oder ungültige Struktur. Fehlt der Artist nur in Navidrome, gilt der Eintrag nicht als verwaist. |

Jeder Befund hat einen Schweregrad: **Fehler** (`error`), **Warnung** (`warning`) oder **Hinweis** (`info`). Die Regeln ändern nichts an den Dateien und schlagen keine automatische Korrektur vor.

### Ergebnisdarstellung

Jeder Befund liefert zusätzlich `state` (`open`, `confirmed`, `manual_priority`, `deferred`, `ignored`) und `guidance` mit der Handlungsempfehlung (`services/mapping_check_guidance.py`): Was ist los (die Meldung), warum relevant, betroffene Quellen, Auswirkungen, was tun, mögliche Aktion. Ein bestätigter Widerspruch zwischen Auto Learn und manuellem Mapping heißt „Durch manuelle Priorität übersteuert“. Die Zeile bietet „Handlungsempfehlung“ und bei Artist-Befunden „Artist-Details“ (3.10).

Oben steht der **nächste Schritt**: der dringlichste offene Befund mit dem Weg, ihn zu klären („Entscheiden“). Ist nichts offen, steht dort „Keine offenen Befunde“.

Zwei Filterebenen mit Anzahl: zuerst Alle / Offen (voreingestellt) / Entschieden, darin Fehler / Warnungen / Hinweise. Die Befunde stehen in Gruppen nach Schweregrad, sortierbar nach Status, Prüfbereich oder Eintrag; „/“ springt in die Suche. Ein Direktlink mit `?q=` sucht in allen Befunden. Die Zahl der Whitelist-Einträge steht unter der Liste, fehlerhafte Prüfbereiche erscheinen als Hinweis darüber.

Jeder Befund enthält Informationen zum Prüfbereich, zum betroffenen Eintrag, zur Auffälligkeit und – sofern verfügbar – zur Quelldatei.

Innerhalb einer Gruppe stehen offene Befunde zuerst. Zusätzlich lässt sich nach Prüfbereich filtern. „Eintrag öffnen“ führt zum betroffenen Eintrag in der passenden Verwaltung (Feld `link`).

Fehler eines einzelnen Prüfbereichs verhindern nicht automatisch die Ausführung der übrigen Prüfungen.

### Entscheidungsdialog (alle Bereiche)

„Entscheiden“ öffnet überall denselben Dialog im Seitenpanel (`static/pages/decision_dialog.js`): YAML-, JSON- und Konsistenzprüfung, Genre-Analyse, Auto Learn (Übersicht, Learn Genre, Featured Artists), Artist-Identität, Artist-Genres und Artist-Details. YAML- und JSON-Prüfung listen dafür unter der Dateitabelle auch die offenen inhaltlichen Befunde zu ihren Dateien.

Empfehlung, Optionen, Vorher/Nachher und Begründungspflicht berechnet das Backend (`services/decision_contract.py`, `mapping_decisions.py`, `genre_decisions.py`) und liefert sie als `decision_dialog`. Die empfohlene Option ist vorausgewählt und wird nie automatisch ausgeführt.

| Befund | Empfehlung | Sicherheit |
|---|---|---|
| Auto Learn weicht vom manuellen Mapping ab | Manuelles Mapping behalten (Whitelist) | Regel |
| Artist-Genre: doppelt eingetragen | Dopplung entfernen | Regel |
| Artist-Genre: Schreibvariante eines Genres | ersetzen; steht das Genre schon im Eintrag, entfernen | Regel |
| Artist-Genre: Secondary steht im Genre-Filter | entfernen; ähnlich benannte Genres als Alternative | Regel |
| Artist-Genre: genau ein Genre enthält den Namen (`Garage` → `UK Garage`) | ersetzen | Anhaltspunkt |
| Artist-Genre: mehrere oder keine Kandidaten | im Editor korrigieren; Kandidaten als Alternative | Regel |
| Ungültiger Genre-Verweis (Alias, Kanal) | Verweis korrigieren, mögliche Genres werden genannt | Regel |
| Verwaister gelernter Eintrag | löschen und neu lernen lassen (Backup) | Regel; ist der Datensatz nicht sicher löschbar: Zurückstellen |
| Hierarchie-Fehler (Zyklus, ungültiger Parent) | Parent-Zuordnung korrigieren oder entfernen | Regel |
| Widersprüchliche oder doppelte Artist-Einträge | manuell entscheiden, nichts zusammenführen | keine |
| Genre mit Regeltreffer | Als Alias zuordnen bzw. einordnen | Regel ab Konfidenz 0,9, sonst Anhaltspunkt |
| Genre-Tag steht im Genre-Filter und ist nirgends zugeordnet | Ignorieren | Regel |
| Genre-Tag steht im Genre-Filter, ist aber direkt zugeordnet | Zurückstellen, zuerst die Zuordnung klären | Anhaltspunkt |
| Genre ohne Regeltreffer | Zurückstellen; ähnlich benannte Genres nur als Alternative | Fallback |
| Ungenutztes Genre | Zurückstellen; Löschen nur, wenn nichts darauf verweist | Fallback |
| Syntaxfehler | YAML-Editor, sonst Version wiederherstellen, sonst Hinweis auf den Server | Regel / keine |

- **Begründung Pflicht** bei destruktiven Optionen, bei „Ignorieren“ und wenn ein Befund entgegen einer Regel ohne Korrektur geschlossen wird. „Zurückstellen“ bleibt frei. Der Service prüft das selbst (422), auch für `consistency/confirm` und `genre-analysis/decision`.
- **Änderungsschutz:** Vor dem Schreiben entsteht der Befund neu aus den Dateien. Weicht der ETag der Quelldateien ab oder besteht der Befund nicht mehr, wird nichts geschrieben (409). Der Dialog zeigt den aktuellen Stand, behält die Eingabe und verlangt eine neue Bestätigung.
- **Getrennte Schreibwege:** Behalten, Zurückstellen und Ignorieren ändern nur die Whitelist. „Löschen“ ändert nur `auto_learned_genre.json`, „Secondary-Genre entfernen“ und „… durch … ersetzen“ nur den einen Verweis in `artist_genre.yaml`. Alle übrigen Korrekturen öffnen den vorhandenen Editor oder die Vorschau der Genre-Analyse.

### Bestätigen und Zurücknehmen

Ein erkannter Befund kann über den Entscheidungsdialog bestätigt werden.

Eine Bestätigung bedeutet, dass die Auffälligkeit bekannt ist und bewusst akzeptiert wird.

Die Bestätigung wird in folgender Datei gespeichert:

`consistency_whitelist.json`

Eine bereits vorhandene Bestätigung kann wieder zurückgenommen werden.

Dabei gelten folgende Regeln:

- Bestätigungen verändern ausschließlich die Konsistenz-Whitelist.
- Die Whitelist gilt gemeinsam für Control Center, `scripts/check_genre_consistency.py` und `scripts/check_mapping_consistency.py` (seit 2026-12-25). Der Genre-Check speichert Bestätigungen unter dem Namen der entsprechenden Regel im Control Center, z. B. `genre_alias_shadows_genre`. Nur `rule_orphan_genre` hat dort kein Gegenstück und behält den eigenen Namen.
- Alle Schreibwege laufen über `services/mapping_check_actions.py` (Sperre, Sicherung unter `data/backups/`, atomarer Write). Eine beschädigte Datei bricht mit einer Meldung ab und wird nicht überschrieben.
- `--whitelist-clear` entfernt nur Bestätigungen der Regeln des jeweiligen Skripts, auch solche aus dem Control Center. Entscheidungen der Genre-Analyse bleiben erhalten.
- Die eigentlichen Mapping-Dateien bleiben unverändert.
- Bestätigungen sind keine automatische Reparatur.
- Ein zurückgenommener Befund erscheint bei der nächsten Prüfung wieder als offen, sofern die Auffälligkeit weiterhin besteht.

---

## 2.5 Genre-Analyse (`/mapping-checks?tab=genres`)

Vergleicht die Genre-Tags aus Navidrome mit Aliasen, Hierarchie, Filtern und Artist-/Channel-Zuordnungen. Die Analyse ändert nichts. Voraussetzung ist `NAVIDROME_DB_PATH`; die Datenbank wird nur lesend geöffnet. Fehlt sie, zeigt der Reiter statt Kennzahlen und Filtern den Grund und „Erneut versuchen“.

| Status | Bedeutung | Empfehlung (Konfidenz) |
|---|---|---|
| Konflikt | ein exakter Alias schreibt ein Hierarchie-Genre um, oder es ist als Untergenre gefiltert | manuell prüfen (0) |
| Zugeordnet | steht in der Hierarchie oder hat einen exakten Alias | nichts zu tun (1,0); bei Alias „Mapping wirkt, Tag ist alt“ (Kennzeichen „Alter Tag“, 1,0) |
| Schreibvariante | gleich einem Hierarchie-Genre bis auf Leer-/Satzzeichen | Alias (0,95) |
| Mögliches Subgenre | Name endet auf ein Hierarchie-Genre | Untergenre (0,6) |
| Möglicher Alias | ein Alias trifft als ganzes Wort | Alias (0,5) |
| Ohne Zuordnung | keine Regel trifft | manuell prüfen (0) |
| Ungenutzt | Hierarchie-Genre ohne Track | entfernen (0,7), aber „behalten“ bei Wurzel, Untergenres, Alias-Ziel oder Zuordnung |

Widerspricht eine weitere Quelle (Filter, Artist-/Channel-Zuordnung), sinkt die Konfidenz um 0,3. Die Konfidenz beschreibt die Sicherheit der Regel, nicht die fachliche Richtigkeit.

- **Nächster Schritt:** Über der Liste steht der offene Befund mit den meisten Tracks samt Ursache und Knopf „… prüfen“: Konflikte zuerst, danach Einordnungen. Ungenutzte Genres stehen stattdessen in der Sammelleiste. Darunter folgen vier Kennzahlen (Genres, Offen, Konflikte, Ungenutzt).
- **Was ist zu tun?** nennt je offenem Befund die Aufgabe und den Grund, sonst nur den Grund. Beide Texte kommen aus dem Backend (`guidance.todo`, `guidance.summary`).
- **Zeilenknöpfe:** Offene Befunde bieten „Entscheiden“ (Entscheidungsdialog, 2.4). Gibt es genau einen Vorschlag, steht er zusätzlich als Symbol in der Zeile (Alias, Subgenre, Entfernen); das Auge öffnet die Details mit den Lösungskarten.
- **Nichts offen:** Ist unter „Offen“ alles erledigt, sagt die Liste das und führt zu „Alle Genres ansehen“.
- **Konfliktursache:** Statt „Konflikt“ zeigt das Badge „Laufzeit-Konflikt“ (ein exakter Alias schreibt externe Tags um) und/oder „Filter-Konflikt“ (Untergenre steht im Genre-Filter), Feld `conflict_kinds`. Trägt kein Track das Genre, kommt „Ungenutzt“ hinzu.
- **Seitenpanel:** Oben stehen Badges, Verwendung, Ursache und „Was passiert heute?“, darunter je Lösung eine Karte mit Schritten, Folge und Hinweisen. Die empfohlene Karte ist hervorgehoben; eine gesperrte nennt den Grund und hat keinen Knopf. Danach folgen „Nichts ändern“, Links zu den Regeln und eingeklappt Verwendung, Abhängigkeiten und technische Details. Ohne Vorschlag führt „Selbst eine Regel anlegen“ zu Aliasen und Hierarchie.
- **Vorschau und Übernehmen** (`genre_solutions.js`): Aus Zeile und Karte gilt derselbe Ablauf. Zuerst wird die Analyse neu geladen; bietet sie die Lösung nicht mehr so an, wird nichts geschrieben. Dann zeigt der Dialog geänderte Regeln vorher/nachher, betroffene Artist-Zuordnungen und Schritte. Eine Änderung zwischen Vorschau und Speichern lehnt das Backend ab (409), das Panel zeigt den neuen Stand.

  | Lösung | Endpunkt | Rückgängig |
  |---|---|---|
  | Zusammenführen | `POST …/genre-analysis/merge` | `POST …/genre-analysis/merge/undo` |
  | Als eigenes Genre behalten | `DELETE …/mappings/genre-aliases` | Version der Genre-Aliase |
  | Verwenden | `PUT …/mappings/genre-filters` | Version der Genre-Filter |
  | Ausfiltern, Als Subgenre einordnen | `PUT …/mappings/genre-hierarchy` | Version der Hierarchie |
  | Als Alias anlegen | `PUT …/mappings/genre-aliases` | Version der Genre-Aliase |
  | Entfernen | `POST …/genre-analysis/remove-genres` | Version der Hierarchie |

- **Gesammelt entfernen:** Ab zwei offenen Befunden „Aus der Hierarchie entfernen“ steht über der Liste „N ungenutzte Genres … · Gesammelt prüfen“, und die betroffenen Zeilen haben ein Auswahlfeld. Tabelle und Seitenpanel teilen sich die Auswahl; vorausgewählt ist nichts, nach einem Änderungskonflikt beginnt sie leer. Einzeln wie gesammelt prüft `services/genre_bulk_removal.py`, dass die Analyse das Entfernen jedes Genres jetzt noch vorschlägt und keine Entscheidung dazu besteht. Passt eines nicht, ist der Baum inzwischen geändert oder Navidrome nicht lesbar, wird nichts geschrieben. Sonst: eine Version, ein atomarer Schreibvorgang, ein Protokolleintrag mit allen Namen, ein „Rückgängig“.
- **Anleitung je Befund** (`guidance`, `services/genre_solutions.py`): Ursache, heutiges Verhalten und Lösungen mit Schritten, Folge und Regeln vorher/nachher. Bei einem Laufzeit-Konflikt sind das „zusammenführen“ und „als eigenes Genre behalten“, bei einem Filter-Konflikt „verwenden“ und „ausfiltern“. „Empfohlen“ ist nur ein Hinweis: Beim Laufzeit-Konflikt ist es das Genre mit mehr Tracks und manuellen Artist-Zuordnungen zusammen. `blocked` nennt, warum eine Lösung andere Regeln beschädigen würde (Untergenres, andere Aliase, Ziel nicht in der Hierarchie).
- **Zusammenführen** (`services/genre_merge.py`): Artist-Zuordnungen übernimmt der Bot wörtlich, der Alias wirkt dort nicht. Deshalb wechseln die manuellen Zuordnungen zum Zielgenre, und das Genre verlässt die Hierarchie. Ablauf: `GET …/genre-analysis/merge-preview` liefert Änderungen und ETag, `POST …/merge` schreibt mit Pflicht-Begründung, `POST …/merge/undo` nimmt beides zurück. Zuerst werden die Artists geschrieben; scheitert danach die Hierarchie, werden sie zurückgesetzt. Gelernte und Channel-Zuordnungen bleiben unverändert. Zurücknehmen geht nur, solange Hierarchie und betroffene Artists seitdem gleich geblieben sind; Änderungen an anderen Artists bleiben erhalten.
- **Eigenständig behalten** (Ablehnen der Empfehlung, `reason=rejected`; bei Konflikten heißt es „So lassen“) **/ Ignorieren / Zurückstellen** speichert `check`, `key`, `reason` in `data/consistency_whitelist.json`; „Wieder öffnen“ entfernt den Eintrag. Bereits bestätigte Konsistenzbefunde (im Control Center oder auf der Kommandozeile, gemeinsame Whitelist) werden bei Konflikten nicht erneut gemeldet.
- Direktlinks aus „Genre-Aliase“ und „Genre-Hierarchie“ setzen den Bereichsfilter (`&topic=alias|hierarchy`). Zurück führen die Links im Seitenpanel: `?type=genre-aliases&q=<Genre>` bzw. `?type=genre-hierarchy&focus=<Genre>` (Pfad aufgeklappt, Eintrag hervorgehoben).
- **Abschnitte:** „Konflikte – zuerst klären“, „Entscheidungen – bitte einordnen“ (alle übrigen offenen Befunde, auch „Aus der Hierarchie entfernen“) und „Info“ (kein Handlungsbedarf). Alle lassen sich einklappen. „Info“ startet unter „Alle“ eingeklappt und öffnet sich, sobald Suche, Typ, Bereich oder „Entschieden“ die Liste eingrenzt.
- **Filter in zwei Ebenen:** Auswahl (Offen, Alle, Entschieden) und Typ (Konflikte, Entscheidungen, Alte Tags, Ungenutzt). Die Zahlen am Typ gelten innerhalb der Auswahl; gibt es Treffer nur außerhalb, bietet die leere Liste „In allen anzeigen“ an. „Offen“, „Alle“, „Entscheidungen“, „Alte Tags“ und „Ungenutzt“ erklären ihre Zählbasis per Tooltip.
- **Sortierung** je Abschnitt nach Tracks (voreingestellt) oder Name; 25, 50 oder 100 Einträge pro Seite. Geblättert wird im Browser, die API liefert alle Zeilen.
- **Neustart-Banner:** Hat der laufende Bot gespeicherte Mapping-Dateien noch nicht geladen, nennt ein Banner sie und bietet „Bot neu starten“ mit Bestätigung an. Grundlage ist `GET /api/v1/admin/mappings/status` (siehe unten); der Neustart läuft über `POST /api/v1/admin/system/restart`. Als erfolgt gilt er erst, wenn der Bot eine neue Startzeit meldet; nach zwei Minuten ohne Meldung erscheint „Neustart nicht bestätigt“. Läuft der Bot nicht oder ist sein Stand unbekannt, sagt das der Hinweis.
  - **Wo:** Genre-Analyse, Artist-Genres, Artist-Identität, Auto Learn und die Artist-Detailseite (Genre-Zuordnung). Genre-Mappings zeigt den Status je Typ im Listenbereich.
  - **Dateien:** die fünf Genre-Dateien sowie `artist_genre.yaml`, `artist_overrides.json`, `known_artists.yaml`, `case_preserve.yaml`, `auto_learned_genre.json`, `auto_learned_artist_aliases.json`. Featured Artists und Discogs-IDs liest der Bot je Zugriff; sie brauchen keinen Neustart.
  - **Vom Bot selbst beschrieben** (`known_artists`, `case_preserve`, gelernte Genres und Aliase): „Neustart nötig“ nur, wenn seit dem Bot-Start eine Änderung aus dem Control Center im Protokoll (2.8) steht. Sonst Zustand `changed_outside`: eine leise Hinweiszeile auf der Seite der Datei, ohne Knopf. Das gilt auch für Änderungen von Hand oder per Telegram an diesen vier Dateien.
  - **Nach dem Update:** Ein noch laufender älterer Bot meldet die neuen Dateien nicht; ihr Zustand ist bis zum nächsten Neustart `unknown`.
  - Neu geladen wird nach jedem schreibenden `ccApi`-Aufruf (Ereignis `cc:written`), auf der Artist-Detailseite zusätzlich nach dem Speichern, und über „Neu laden“.
- **Begründung:** Entscheidungen und Übernahmen fragen eine Begründung ab. Pflicht ist sie bei jeder Lösung, die eine Regel entfernt (`destructive`); auch die API verlangt sie dann (422).
- **Rückgängig:** Nach einer Entscheidung oder Übernahme bietet der Toast etwa 10 Sekunden lang „Rückgängig“ an. Entscheidungen werden wieder geöffnet; bei Mappings wird die Version vor dem Speichern wiederhergestellt (`backup_version_id` und `new_etag` aus der Antwort), beim Zusammenführen beide Dateien gemeinsam. Wurden die Einträge des Mappings inzwischen geändert, lehnt das Backend ab (409) und nichts wird überschrieben. Reine Kommentaränderungen erkennt das ETag nicht; der ersetzte Stand bleibt als Version erhalten. Ohne geschriebene Änderung fehlt der Knopf. Später geht es weiter über „Wieder öffnen“ bzw. die Versionen des Mappings.
- **Protokoll:** „Protokoll“ zeigt aus dem gemeinsamen Protokoll (2.8) die Entscheidungen der Genre-Analyse und die Änderungen an Genre-Aliasen, Genre-Hierarchie und Genre-Filtern. „Zurückgenommen“ markiert Entscheidungen, die später wieder geöffnet wurden.
- **Tastatur:** „/“ springt in die Suche, Esc schließt zuerst den Dialog, dann das Seitenpanel. Der Fokus kehrt zum auslösenden Knopf zurück, nach dem Speichern zur Liste.

## 2.6 Einzelnen Genre-Alias entfernen

In „Genre-Aliase“ hat jede Zeile eine Entfernen-Aktion. Vorher zeigt der Bestätigungsdialog, wohin die Schreibweise danach auflöst (gleich, nur andere Schreibweise, anderes Genre, unaufgelöst), die Wirkung auf neue Downloads, betroffene Navidrome-Tracks und Zuordnungen sowie Filter-Überschneidungen. Bei solchen Abhängigkeiten verlangt auch das Backend die ausdrückliche Bestätigung (`acknowledged=true`). Geschrieben wird mit Lock, ETag, Backup und atomarem Write; Zielgenre, andere Aliase, Auto-Learn und Navidrome-Tags bleiben unverändert. Die Begründung ist Pflicht (Dialog und API, Body `reason`) und steht im Protokoll. Wirksam erst nach Bot-Neustart. Verglichen wird wie zur Laufzeit ohne Groß-/Kleinschreibung (`ß` und `ss` sind verschiedene Aliase).

---

## 2.7 Suche über alle Mapping-Typen (`/mappings`)

Das Feld „In allen Mappings suchen“ im Seitenkopf (Taste „/“) findet ab zwei Zeichen Genre- und Kanalnamen und zeigt je Name, wo er **verwendet** wird:

| Quelle | Fundstellen |
|---|---|
| Genre-Hierarchie | Elternteil, Unterelemente |
| Genre-Aliase | Alias, Zielgenre |
| Genre-Filter, Spezialkanäle | Eintrag bzw. Kategorie |
| Channel-Genre | Kanal, Primär- und Sekundärgenre |
| Artist-Genres, Auto Learn | Primär- und Sekundärgenre je Artist |
| Genre-Analyse | Anzahl Tracks in Navidrome |

„Öffnen“ führt zum Eintrag. Die Suche liest nur (`mappings_search.js`, vorhandene `GET`-Endpunkte) und vergleicht Namen ausschließlich ohne Groß-/Kleinschreibung; was ein Tag zur Laufzeit wird, bestimmt das Backend. Ist eine Quelle nicht lesbar, nennt ein Hinweis sie und kennzeichnet die Liste als unvollständig. Angezeigt werden höchstens 50 Namen.

**„Verwendung“** zeigt dieselben Fundstellen dort, wo geändert wird: im Bearbeiten-Panel eines vorhandenen Alias- oder Channel-Eintrags (nur lesend, ohne Sprungziele, zum gespeicherten Stand) und im Genre-Baum als Knopf je Genre, der die Suche mit diesem Namen öffnet.

**Sortierung** je Typ, nur die Anzeige (die Datei bleibt unverändert, auch beim Speichern):

| Typ | Voreingestellt | Außerdem |
|---|---|---|
| Channel-Genre | Kanal | Primärgenre |
| Genre-Aliase | Alias | Zielgenre |
| Genre-Filter | Dateireihenfolge | Name |
| Genre-Hierarchie | Name | Unterelemente (je Ebene) |

Spezialkanäle haben keine Sortierung: Die Reihenfolge der Kategorien ist ihre Priorität.

## 2.8 Änderungsprotokoll und Begründungen

Jeder Schreibweg der Mapping-Seiten erzeugt genau einen Eintrag in `data/genre_audit.jsonl` (`services/genre_audit.py`): Zeit, Nutzer-ID, Rolle, Bereich, Aktion, Gegenstand, Details, Begründung. Vorgänge ohne Änderung und abgelehnte Anfragen stehen nicht darin. Erfasst sind Genre-Mappings (auch YAML-Editor und Versions-Wiederherstellung), Artist-Genres, Artist-Identität, Auto Learn, Whitelist-Bestätigungen und die Genre-Analyse. Änderungen außerhalb des Control Centers (Bot, Telegram, Skripte, Texteditor) stehen nicht darin. Die Datei wird nur ergänzt; ist sie nicht schreibbar, gilt die Änderung trotzdem und der Fehler steht im Log.

- **„Protokoll“** steht im Kopf von Genre-Mappings, Artist-Genres, Artist-Identität, Auto Learn (jeweils die Bereiche der Seite) und Konsistenzprüfung (alle Bereiche). Lesend über `GET /api/v1/admin/mapping-audit?area=…` (ADMIN). Die Genre-Analyse behält ihr eigenes Panel mit ihren Bereichen.
- **Begründung beim Löschen** ist Pflicht, in der Oberfläche und in der API (höchstens 1000 Zeichen, beim Auto-Learn-Eintrag 500): alle `DELETE`-Endpunkte für Mapping-Einträge sowie Speichern in Genre-Filter, Genre-Hierarchie und Spezialkanälen, das Einträge entfernt (`422 MAPPING_REASON_REQUIRED`). YAML-Editor und Versions-Wiederherstellung verlangen keine; sie werden mit den geänderten Namen protokolliert.


# 3. Learn Genre – automatische Genre-Zuordnungen

## 3.1 Datenquelle und Abgrenzung

Der Bereich Learn Genre verwaltet automatisch beobachtete und gelernte Genre-Zuordnungen.

Die Datenquelle ist:

`auto_learned_genre.json`

Beim Bearbeiten und Hochstufen wird die manuelle Datei `artist_genre.yaml` nicht verändert.
Einzige Ausnahme ist die ausdrückliche Aktion **„Übernehmen“** (Abschnitt 3.8): Sie legt dort
einen neuen Eintrag an.

Diese Trennung ist eine zentrale Datenintegritätsregel.

## 3.2 OBSERVED und LEARNED

Learn Genre zeigt zwei Statusstufen an:

| Status | Bedeutung | Bearbeitbarkeit |
|---|---|---|
| OBSERVED | Genre-Zuordnung wurde automatisch beobachtet, besitzt aber noch nicht den Status LEARNED. | Bearbeitbar und hochstufbar |
| LEARNED | Genre-Zuordnung wurde ausdrücklich übernommen. | Weiterhin bearbeitbar |

Bereits hochgestufte Artists verschwinden nicht aus der Learn-Genre-Ansicht.

Sie bleiben sichtbar und können nachträglich korrigiert werden.

OBSERVED-Einträge stehen oben, sind gelb markiert und haben den Knopf „Als gelernt“ (setzt LEARNED). Die Filterknöpfe „Zu prüfen“ (OBSERVED) und „Gelernt“ (LEARNED) zählen getrennt; CONFIRMED wird nur unter der Liste gezählt.

## 3.3 Angezeigte Informationen

Die Ansicht stellt die verfügbaren Informationen eines Artist-Eintrags dar:

- Künstlername
- Primäres Genre
- Sekundäre Genres
- Genre-Beobachtungen und Häufigkeiten
- Verwendete Quellen
- Beobachtungshistorie
- Aktueller Vertrauensstatus

Damit lässt sich nachvollziehen, wie eine automatische Genre-Zuordnung entstanden ist.

## 3.4 Genres bearbeiten

OBSERVED- und LEARNED-Einträge können über die Oberfläche bearbeitet werden.

Dabei können das primäre und die sekundären Genres angepasst werden.

Die Änderungen werden in `auto_learned_genre.json` gespeichert.

Wesentliche Regeln:

- Manuelle Genre-Vorgaben in `artist_genre.yaml` werden nicht überschrieben.
- Der bestehende LEARNED-Status bleibt bei späteren Beobachtungen erhalten.
- Die Beobachtungshistorie bleibt erhalten.
- Die Bearbeitung erfolgt kontrolliert über den Learn-Genre-Service.
- Ungültige oder doppelte Genre-Angaben werden abgewiesen.

## 3.5 OBSERVED auf LEARNED hochstufen

Ein OBSERVED-Eintrag kann ausdrücklich auf LEARNED hochgestuft werden.

Die Hochstufung ist ausschließlich für OBSERVED-Einträge vorgesehen.

Bereits als LEARNED markierte Artists erhalten keine erneute Hochstufungsaktion.

Vor der Hochstufung muss sichergestellt sein, dass keine ungespeicherten Genre-Änderungen vorliegen.

Dadurch wird verhindert, dass ein Artist mit einem anderen Datenstand hochgestuft wird als dem, den der Benutzer tatsächlich bearbeitet hat.

## 3.6 Umgang mit ungespeicherten Änderungen

Die Oberfläche schützt vor unbeabsichtigtem Verlust von Bearbeitungen.

Es gelten folgende Regeln:

- Bearbeitet wird im Seitenpanel; hochstufen und übernehmen lässt sich ein Eintrag nur aus der Liste, also nie mit offenem Entwurf.
- Schließen des Panels oder Verlassen der Seite mit ungespeicherten Eingaben fragt nach.
- Bei fehlgeschlagenem Speichern bleibt die Eingabe im Panel stehen.
- Bei einem Änderungskonflikt wird nichts überschrieben: Die Seite lädt neu und zeigt im Panel den aktuellen Stand mit Hinweis.

## 3.7 Schutz vor parallelen Änderungen

Die Bearbeitung von Learn Genre verwendet einen ETag auf Basis des Inhalts von `auto_learned_genre.json`.

Vor dem Schreiben wird geprüft, ob die Datei seit dem Laden verändert wurde.

Bei einem Konflikt wird die Änderung abgelehnt. Der Benutzer muss die aktuellen Daten neu laden.

Zusätzlich werden folgende Schutzmechanismen verwendet:

- Prozessübergreifende Dateisperren
- Backup vor Änderungen
- Atomare Schreibvorgänge
- Validierung der Eingaben
- Kontrollierte Fehlerbehandlung

Damit wird verhindert, dass parallele Änderungen unbemerkt überschrieben werden.

## 3.8 In Artist-Genres übernehmen

Ein OBSERVED- oder LEARNED-Eintrag kann nach Bestätigung in `artist_genre.yaml` übernommen
werden (`POST …/learn-genre/{artist}/transfer`, ADMIN, Same-Origin, ETag).

- **Nur Anlegen:** Existiert der Artist dort schon, wird nichts geändert (`409 ARTIST_ALREADY_EXISTS`).
- Übernommen werden Primary und Secondary; die Beschreibung lautet „Übernommen aus Learn Genre (<Status>)“.
- `auto_learned_genre.json` wird nur gelesen; Eintrag und Historie bleiben erhalten.
- Vor dem Schreiben entsteht eine Kopie unter `mapping/backups/`; ohne Backup wird nichts geschrieben.
- Die Datei wird per `yaml.safe_dump` neu geschrieben; Kommentarzeilen bleiben dabei nicht erhalten.

---

## 3.9 Auto-Learn-Eintrag löschen

`DELETE …/learn-genre/{artist}` (ADMIN, Same-Origin) entfernt einen Eintrag (auch CONFIRMED)
samt Beobachtungen, Lernverlauf und manuellen Korrekturen aus `auto_learned_genre.json`.

- Body: `expected_etag` und `reason` (Pflicht, höchstens 500 Zeichen). Die Begründung steht im Control-Center-Log und im Protokoll (2.8).
- Vor dem Schreiben entsteht eine Kopie unter `mapping/backups/`; ohne Backup wird nichts gelöscht.
- `artist_genre.yaml` bleibt unverändert. Ohne manuelles Mapping beginnt Auto Learn beim nächsten Download wieder bei OBSERVED.
- CONFIRMED-Einträge lassen sich nur löschen, nicht bearbeiten; der Knopf steht in den Artist-Details (3.10), die Learn-Genre-Liste zeigt sie nicht.
- Der laufende Bot übernimmt die Löschung nach einem Neustart.
- Wiederherstellen: Es gibt keine Oberfläche dafür; die Sicherung wird von Hand zurückkopiert.

Drei Vorgänge sind zu unterscheiden:

| Vorgang | Schreibt | Datensatz |
|---|---|---|
| Befund bestätigen („Manuelles Mapping behalten“) | `consistency_whitelist.json` | bleibt |
| Manuelles Mapping bearbeiten oder Auto Learn bearbeiten | die jeweilige Datei | geändert |
| Eintrag löschen | `auto_learned_genre.json` | entfernt |

Die Bestätigung gilt für Prüfbereich und Artist, nicht für bestimmte Genres: Ändert sich ein Genre
später erneut, bleibt der Befund bestätigt, bis die Bestätigung zurückgenommen wird.

## 3.10 Artist-Details

Ein gemeinsames Seitenpanel (`static/pages/artist_detail.js`, `services/artist_mapping_profile.py`)
zeigt je Artist die wirksame Zuordnung, die offenen und bestätigten Befunde mit Empfehlung, das
manuelle Mapping, den Auto-Learn-Eintrag mit Lernverlauf sowie Schreibweisen und Herkunft. Darin
lassen sich beide Zuordnungen bearbeiten, der Auto-Learn-Eintrag hochstufen oder löschen und Befunde
bestätigen. Geschrieben wird ausschließlich über die vorhandenen Endpunkte mit deren ETags.

Gibt es manuelles Mapping und Auto-Learn-Eintrag, stehen beide oben nebeneinander (auf dem Handy
untereinander): Die wirksame Seite ist markiert, darunter liegen „Manuelles Mapping behalten“ und,
räumlich abgesetzt, „Auto Learn löschen“. Die Handlungsempfehlung ist ab `md` zweispaltig.

Geöffnet wird es über „Artist-Details“ in Artist-Genres, Artist-Identität, Auto Learn (Übersicht und
Learn Genre) und Konsistenzprüfung, oder per Direktlink `?artist=<Name>` auf diesen Seiten.

---

# 4. Eigenständige Artist-Genres-Verwaltung

## 4.1 Zugriff und Navigation

Artist-Genres ist der zweite Reiter der **Genre-Verwaltung**; der erste, **Genre-Mappings** (`/mappings`), enthält die Editoren der Genre-Dateien.

Die Seite ist erreichbar unter:

`/controlcenter/artist-genres`

Sie ist unabhängig von der zentralen Mapping-Prüfungsseite.

Die Oberfläche dient der direkten Verwaltung der manuellen Künstler-Genre-Zuordnungen aus:

`artist_genre.yaml`

## 4.2 Übersicht aller Artists

Beim Öffnen der Seite wird die vollständige Liste der manuellen Artist-Genre-Zuordnungen über die API geladen.

Jede Zeile zeigt:

- Artist (Schreibweise aus Known Artists, Overrides, Case Preserve oder Auto Learn, sonst der gespeicherte Schlüssel)
- Primary-Genre
- Secondary-Genres, höchstens zwei, der Rest als „+N“; jede Bezeichnung nur einmal
- Beschreibung aus `artist_genre.yaml`, auf zwei Zeilen gekürzt und in der Zeile aufklappbar. Fehlt sie oder steht dort nur der Platzhalter „Manuell gesetzt via …“, erscheint „Keine Beschreibung“.
- Status

| Status | Bedeutung |
|---|---|
| OK | kein Hinweis |
| Hinweis | Beschreibung fehlt, Genre ist nur ein Alias oder es gibt keine manuelle Zuordnung |
| Warnung | Genre weder in der Hierarchie noch als Alias bekannt, Genre doppelt eingetragen oder offener Widerspruch |
| Fehler | Primary-Genre fehlt oder Artist mehrfach eingetragen |
| Konflikt | wie Warnung oder Fehler, wenn sich Quellen widersprechen oder der Artist doppelt vorkommt |

Den Status berechnet `services/artist_genre_overview.py` nur lesend. Widersprüche kommen aus der Konsistenzprüfung (`auto_learned_vs_manual`, `auto_learned_observed_with_manual`, `case_preserve_vs_overrides`); in der Whitelist bestätigte Befunde zählen nicht. Ist eine Nebenquelle nicht lesbar, bleibt die Liste nutzbar und nennt die Datei.

Filterknöpfe: Alle, Manuelle Zuordnung (voreingestellt), OK, Warnungen (mit Fehlern), Konflikte, Hinweise, Beschreibung fehlt, Primary fehlt; ein Tooltip erklärt jeden Knopf. Zusätzlich lässt sich nach Primary-Genre filtern. „Alle“ und „Primary fehlt“ enthalten auch Artists aus `known_artists.yaml` und `auto_learned_genre.json` ohne Eintrag in `artist_genre.yaml`. Gelernte Genres stehen bei ihnen nur im Panel unter „Verwendung“; übernommen wird nichts.

Die Suche berücksichtigt Namen, Schreibweisen, Genres und Beschreibungen. Sortiert wird nach Artist (voreingestellt, Konflikte als „Zu klären“ zuerst, sonst alphabetisch mit Sprungleiste A–Z), nach Primary-Genre oder nach Status; bei den letzten beiden entfällt die Sprungleiste. „/“ springt in die Suche, die Liste zeigt bis 500 Einträge ohne Blättern. Die Reihenfolge in der YAML-Datei ändert sich dadurch nicht. „Neu laden“ holt den aktuellen Stand.

Hat ein Eintrag Hinweise, ist der Status ein Knopf: Die Texte klappen unter der Zeile auf (seit 2026-12-24, vorher nur Tooltip). Konflikte sind rot markiert. Unter `lg` ist die Filterleiste flach (A–Z neben dem Primary-Filter, Filterknöpfe wischbar); auf dem Tablet stehen die Genres links und die Beschreibung rechts. Fehlende Pflichtfelder werden im Panel direkt am Feld gemeldet. Schlägt „Konsistenz prüfen“ fehl, bleibt das Panel offen.

**Genre-Mappings (Reiter eins):** Die fünf Typen stehen als Tab-Leiste mit Anzahl (Pfeiltasten, Pos1/Ende); ein Symbol zeigt nur einen Runtime-Stand, der nicht „Angewendet“ ist, den Wortlaut nennt die Statuszeile. Unter 576 px ist die Leiste wischbar. Backend-Hinweise bleiben auch bei leerer Liste oder leerer Suche sichtbar. Der Editor fragt vor dem Schließen mit ungespeicherten Eingaben „Änderungen verwerfen?“.

**Genre-Filter (Regel-Manager):** Kategorien links (unter `lg` als Auswahl), je Wert ein Prüfstatus („Gültig“, „Root-Genre“, „Untergenre von …“), Suche, 25 Werte je Seite. Anlegen (mit Hinweis bei Duplikat oder Hierarchie-Genre), Entfernen und Verschieben werden nur vorgemerkt; „Prüfen und speichern“ zeigt die Vorschau und schreibt nach Bestätigung mit ETag. Hat sich die Datei inzwischen geändert, wird neu geladen und die Vormerkungen gelten für den neuen Stand. Vormerkungen überstehen den Wechsel des Typs, nicht das Neuladen der Seite (der Browser fragt nach). Kategorien stammen aus den Überschriften der Datei.

**Alias-Hinweise übernehmen:** Bei „… ist nur eine andere Bezeichnung für …“ steht unter der Zeile und im Panel „Übernehmen“, bei mehreren zusätzlich „Alle … übernehmen“ (je Artist). Der Name wird ersetzt, Doppelte und das Primary-Genre fallen aus den Secondary-Genres. Gespeichert wird erst nach Vorschau und Bestätigung, mit dem ETag der Liste.

**Alias-Hinweise gesammelt:** Über der Liste steht „N Alias-Hinweise bei M Artists · Gesammelt prüfen“. Die Ansicht gruppiert nach Regel (Alt → Neu, aufklappbar je Artist) oder nach Artist, mit Suche und Filter „Schreibweise“ / „Anderer Name“. Vorausgewählt sind nur reine Schreibweisen. Das Ergebnis kommt aus der Vorschau des Backends. Gespeichert wird in `services/artist_genre_bulk.py` mit ETag-Prüfung je Artist, **einer** Sicherung und **einem** atomaren Schreibvorgang: Ist ein Eintrag veraltet, wird nichts geschrieben. Beschreibungen bleiben unverändert.

Das Seitenpanel hat die Reiter „Details“ (Status mit Hinweisen, Beschreibung, Genres) und „Verwendung“ (Herkunft mit Link zur jeweiligen Verwaltung, erkannte Schreibweisen). „Konsistenz prüfen“ berechnet den Status des gespeicherten Stands neu.

## 4.3 Neue Artists hinzufügen

Über „Artist hinzufügen“ kann eine neue manuelle Genre-Zuordnung erstellt werden.

Folgende Angaben stehen zur Verfügung:

| Feld | Beschreibung |
|---|---|
| Artist | Name des Künstlers |
| Primary Genre | Primäres Genre |
| Secondary Genres | Eine oder mehrere sekundäre Genre-Angaben |
| Beschreibung | Freie Beschreibung des Künstlers bzw. der Genre-Zuordnung |

Artist und Primary Genre sind Pflichtfelder.

Sekundäre Genres werden einzeln hinzugefügt und als entfernbare Chips angezeigt.

Die Beschreibung ist optional und kann auch leer bleiben.

Vor dem Speichern wird eine Vorschau der geplanten Änderung angefordert.

Vor jedem Speichern fasst ein Dialog die Änderung zusammen und nennt Hinweise der Vorschau, etwa ein Genre, das weder Hierarchie noch Aliase kennen. Erst nach der Bestätigung wird geschrieben.

Bereits vorhandene Artists werden nicht versehentlich als neue Einträge angelegt.

## 4.4 Bestehende Artists bearbeiten

Über die Aktion „Bearbeiten“ wird der ausgewählte Artist geladen.

Die Bearbeitung öffnet sich im Seitenpanel. Gespeichert wird mit dem ETag vom Öffnen: Hat sich die Datei seitdem geändert, wird nichts überschrieben (bis 2026-12-24 kam der ETag aus der Vorschau, eine Änderung während der Bearbeitung ging dadurch verloren).

Folgende Werte können geändert werden:

- Primary Genre
- Secondary Genres
- Beschreibung

Der bestehende Artist-Key bleibt beim Bearbeiten unverändert.

Das ist wichtig, damit die vorhandene Zuordnung nicht versehentlich unter einem abweichenden Namen neu angelegt wird.

Auch die Beschreibung kann vollständig geändert oder geleert werden.

Ein Eintrag ohne Primary-Genre erscheint mit Status „Fehler“ und lässt sich vervollständigen (bis 2026-12-24 war dann die ganze Liste nicht abrufbar).

## 4.5 Artists entfernen

Über „Löschen“ im Seitenpanel kann eine manuelle Artist-Genre-Zuordnung entfernt werden.

Vor dem Löschvorgang werden Bestätigung und Begründung angefordert (2.8).

Der Löschvorgang betrifft ausschließlich den ausgewählten Eintrag.

Alle übrigen Artist-Zuordnungen bleiben erhalten.

Das Backend prüft vor dem Löschen den aktuellen ETag und erstellt ein Backup der bisherigen YAML-Datei.

Nach erfolgreichem Löschen meldet die API ausdrücklich, dass für die Übernahme durch den laufenden Bot ein Neustart erforderlich ist.

## 4.6 Beschreibungen

Die Beschreibung ist ein eigenständiges Feld innerhalb eines Artist-Eintrags.

Sie kann:

- Beim Anlegen eines Artists erstellt werden.
- Beim Bearbeiten eines Artists geändert werden.
- Vollständig entfernt bzw. geleert werden.

Die maximale Länge beträgt 1.000 Zeichen.

Die Beschreibung wird direkt in `artist_genre.yaml` gespeichert.

Sie ist Bestandteil des ETag-Schutzes. Eine Änderung der Beschreibung wird somit genauso als Änderung des Eintrags erkannt wie eine Änderung der Genres.

---

# 5. Backend- und API-Struktur

## 5.1 Mapping Checks

Die zentrale Mapping-Prüfungs-API verwendet den Prefix:

`/api/v1/admin/mapping-checks`

| Methode | Endpunkt | Funktion |
|---|---|---|
| GET | `/yaml` | YAML-Dateien prüfen |
| GET | `/json` | JSON-Dateien prüfen |
| GET | `/consistency` | Konsistenzprüfung ausführen |
| GET | `/all` | YAML-, JSON- und Konsistenzprüfung zusammenführen |
| GET | `/artist-profile?artist=` | Gesamtbild eines Artists (3.10) |
| GET | `/learn-genre` | OBSERVED- und LEARNED-Einträge laden (`include_confirmed=true`: auch CONFIRMED) |
| DELETE | `/learn-genre/{artist}` | Eintrag löschen, auch CONFIRMED (3.9) |
| PUT | `/learn-genre/{artist}` | Genre eines OBSERVED- oder LEARNED-Eintrags bearbeiten |
| POST | `/learn-genre/{artist}/promote` | OBSERVED auf LEARNED hochstufen |
| POST | `/learn-genre/{artist}/transfer` | Neuen Eintrag in `artist_genre.yaml` anlegen (3.8) |
| POST | `/consistency/confirm` | Konsistenzbefund bestätigen |
| POST | `/consistency/unconfirm` | Bestätigung zurücknehmen |

Schreibende Aktionen verwenden Same-Origin-Prüfungen und ETag- bzw. Datenkonfliktkontrollen.

Die Router-Funktionen sind auf ADMIN-Zugriff beschränkt.

## 5.2 Artist-Genres

Die Artist-Genres-API verwendet die vorhandenen Genre-Mapping-Routen und ergänzt sie um eine Gesamtliste und eine Löschfunktion.

| Methode | Endpunkt | Funktion |
|---|---|---|
| GET | `/api/v1/library/artists/genre-mappings` | Alle manuellen Artist-Genre-Zuordnungen mit Status, Hinweisen und Herkunft laden; dazu bekannte Artists ohne Zuordnung (`unmapped`) |
| GET | `/api/v1/library/artists/{artist}/genre-mapping` | Einzelnen Artist laden |
| POST | `/api/v1/library/artists/{artist}/genre-mapping/preview` | Änderung vorab prüfen |
| PUT | `/api/v1/library/artists/{artist}/genre-mapping` | Artist anlegen oder bearbeiten |
| DELETE | `/api/v1/library/artists/{artist}/genre-mapping` | Artist-Zuordnung entfernen |

Die API verwendet strukturierte Pydantic-Schemas für Einträge, Vorschauen, Listen und Löschantworten.

Fehler werden mit passenden HTTP-Statuscodes zurückgegeben, unter anderem:

- `400` – ungültige Eingabe
- `401` – fehlende Authentifizierung
- `403` – fehlende Same-Origin-Berechtigung
- `404` – Artist nicht gefunden
- `409` – ETag-Konflikt
- `503` – Mapping oder Backup nicht verfügbar

---

# 6. Datenintegrität und Sicherheitskonzept

Die beiden Verwaltungsbereiche schreiben unterschiedliche Dateien. Die Trennung muss auch bei zukünftigen Erweiterungen erhalten bleiben.

## 6.1 Geschützte Datenquellen

| Datei | Verantwortlicher Bereich | Schreibverhalten |
|---|---|---|
| `artist_genre.yaml` | Artist-Genres | Manuelle Verwaltung; Learn Genre legt nur auf ausdrückliche Übernahme neue Einträge an |
| `auto_learned_genre.json` | Learn Genre / Auto-Learn | Automatische Beobachtung und kontrollierte Bearbeitung |
| `consistency_whitelist.json` | Mapping Checks, Genre-Analyse, `scripts/check_*_consistency.py` | Bestätigungen von Konsistenzbefunden und Entscheidungen der Genre-Analyse |

Die zentrale Konsistenzprüfung liest die Mapping-Dateien und die Whitelist.

Sie verändert die geprüften Mapping-Dateien nicht automatisch.

## 6.2 ETag-Schutz

ETags verhindern, dass ein Benutzer unbemerkt einen inzwischen veralteten Datenstand überschreibt.

Bei Artist-Genres wird der ETag aus den relevanten Daten des einzelnen Eintrags gebildet. Dazu gehören Artist-Key, Primary, Secondary und Beschreibung.

Bei Learn Genre wird der Dateiinhalt von `auto_learned_genre.json` über einen SHA-256-Hash abgesichert.

Wenn sich die Daten zwischen Laden und Speichern ändern, wird der Schreibvorgang abgelehnt.

## 6.3 Backups

Vor tatsächlichen Änderungen werden Backups angelegt.

Für Artist-Genres liegen die Backups im Mapping-Backup-Bereich für `artist-genre`.

Für Learn Genre werden Backups im Backup-Unterverzeichnis der Auto-Learn-Datei erstellt.

Unveränderte Einträge lösen keine unnötigen Backups aus.

Kann ein erforderliches Backup nicht erstellt werden, wird die eigentliche Änderung verhindert.

## 6.4 Sperren und atomare Schreibvorgänge

Schreiboperationen werden durch Prozess- und Dateisperren geschützt.

Die Sperre umfasst insbesondere die Prüfung des aktuellen Datenstands und die anschließende Änderung.

Die Dateien werden atomar geschrieben, damit bei einem Schreibfehler keine teilweise geschriebene Mapping-Datei zurückbleibt.

## 6.5 Keine automatischen Änderungen an manuellen Vorgaben

Eine zentrale Invariante lautet:

**Automatisches Lernen darf manuelle Genre-Vorgaben nicht überschreiben.**

Learn Genre bearbeitet `auto_learned_genre.json`; in `artist_genre.yaml` legt nur die ausdrückliche Übernahme (3.8) neue Einträge an.

Artist-Genres bearbeitet ausschließlich die manuelle `artist_genre.yaml`.

Diese Trennung verhindert, dass automatisch erkannte Genre-Informationen unbemerkt die bewusst gepflegten manuellen Zuordnungen ersetzen.

**Einzige Ausnahme:** Die Discogs-Integration darf in `artist_genre.yaml` bei bestehenden Einträgen ausschließlich Secondary-Genres anhängen (Schwelle, Filter und Backup siehe `DISCOGS_INTEGRATION.md`, Abschnitt 9.4). Primary, Beschreibung und andere Einträge bleiben unverändert.

---

# 7. Verhalten im laufenden Bot

Das Speichern einer Änderung im Control Center bedeutet nicht automatisch, dass der laufende Bot die neue Datei bereits verwendet.

Die manuelle `artist_genre.yaml` wird vom Bot beim Start eingelesen.

Daraus ergeben sich folgende Regeln:

- Neue manuelle Artist-Zuordnungen werden nach einem Bot-Neustart wirksam.
- Geänderte Genres werden nach einem Bot-Neustart wirksam.
- Gelöschte Artist-Zuordnungen werden nach einem Bot-Neustart nicht mehr verwendet.
- Bereits vorhandene Musikdateien werden durch eine Mapping-Änderung nicht automatisch neu getaggt.

Auch bei Learn Genre muss zwischen dem gespeicherten Zustand der JSON-Datei und dem Verhalten der laufenden Genre-Verarbeitung unterschieden werden.

Die Verwaltungsoberfläche bestätigt daher nur den tatsächlich ausgeführten Speichervorgang und behauptet nicht, dass bereits vorhandene Dateien automatisch aktualisiert wurden.

---

# 8. Qualitätssicherung und Tests

Für beide Verwaltungsbereiche wurden gezielte Regressionstests ergänzt.

## 8.1 Mapping Checks und Learn Genre

Die Tests decken unter anderem ab:

- YAML- und JSON-Prüfungen
- Konsistenzbefunde und Whitelist-Aktionen
- Anzeige von OBSERVED- und LEARNED-Einträgen
- Bearbeitung von Genre-Zuordnungen
- Hochstufung von OBSERVED auf LEARNED
- ETag-Konflikte
- Schutz manueller Genre-Vorgaben
- Erhalt der Beobachtungshistorie
- Backup- und Sperrverhalten
- Frontend- und API-Verhalten

Die Learn-Genre-Erweiterung wurde bei ihrer Einführung (2026-12-18) mit 88 gezielten Tests validiert. Ein manueller Test im laufenden Control Center war ebenfalls erfolgreich.

## 8.2 Artist-Genres

Die Tests decken unter anderem ab:

- Vollständige Liste der manuellen Genre-Zuordnungen
- Erstellen neuer Artists
- Bearbeiten vorhandener Artists
- Ändern und Leeren von Beschreibungen
- Löschen einzelner Artists
- Erhalt aller übrigen YAML-Einträge
- ETag-Konflikte
- Backup-Erstellung vor Änderungen
- Abbruch bei fehlgeschlagenem Backup
- Same-Origin- und Authentifizierungsschutz
- Subpath-Kompatibilität der neuen UI-Seite

Bei der Einführung wurde die gezielte Genre-Regression mit **78 bestandenen Tests und 0 Fehlern** abgeschlossen.

Zusätzlich wurden JavaScript- und Python-Syntaxprüfungen sowie `git diff --check` erfolgreich ausgeführt.

---

# 9. Betroffene Komponenten

## Mapping Checks und Learn Genre

- `control_center/routers/mapping_checks.py`
- `control_center/templates/mapping_checks.html`
- `control_center/static/pages/mapping_checks.js`
- `services/mapping_checks.py`
- `services/mapping_check_actions.py`
- `services/learn_genre_actions.py`
- `services/mapping_check_yaml.py`
- `services/mapping_check_json.py`
- `services/mapping_check_consistency.py`
- `services/mapping_check_genres.py`
- `services/metadata/auto_learn.py`

## Artist-Genres

- `control_center/routers/ui.py`
- `control_center/routers/metadata_actions.py`
- `control_center/schemas/genre_mapping.py`
- `control_center/templates/artist_genres.html`
- `control_center/static/pages/artist_genres.js`
- `control_center/static/pages/mapping_list.js` (gemeinsame Liste und Seitenpanel, auch für Artist-Identität und Auto Learn)
- `control_center/templates/_area_header.html`, `_list_panel.html`
- `control_center/templates/_base.html`
- `services/library_repair/genre.py`
- `services/artist_genre_overview.py` (Status, Hinweise, Herkunft; nur lesend)

## Zugehörige Tests

- `tests/test_control_center_mapping_checks_api.py`
- `tests/test_mapping_check_genres_service.py`
- `tests/test_mapping_decisions.py`, `tests/test_genre_decisions.py`, `tests/test_control_center_decision_dialog.py` (Entscheidungsdialog: Empfehlung, Ausführung, Oberfläche)
- `tests/test_control_center_mapping_list_pages.py` (Verhalten der Listen und Panels)
- `tests/test_learn_genre_actions.py`
- `tests/test_auto_learn_genre_lock_in.py`
- `tests/test_control_center_genre_mapping_api.py`
- `tests/test_genre_mapping_edit.py`
- `tests/test_artist_genre_cross_process_lock.py`
- `tests/test_control_center_ui.py`
- `tests/test_control_center_subpath_ui.py`

---

# 10. Zugehörige Commits

Die Umsetzung ist in mehreren aufeinander aufbauenden Commits erfolgt.

| Commit | Inhalt |
|---|---|
| `23a1ffd` | Zentrale Mapping-Prüfungsseite mit YAML-, JSON- und Konsistenzprüfungen sowie erster Learn-Genre-Integration |
| `d092f7d` | OBSERVED- und LEARNED-Einträge vollständig bearbeitbar machen; kontrollierte Speicherung und Hochstufung |
| `9d98bcb` | Eigenständige Artist-Genres-Verwaltung mit Anlegen, Bearbeiten, Löschen und Beschreibungsverwaltung |
| `b90fecf` (PR #457) | Vier Verwaltungsbereiche mit Reitern, kompakte Listen, Genre-Konsistenzregeln |
| `6b6b007` (PR #458) | Artist-Genres mit Beschreibung, Status und Quellen |
| PR #459 | Artist-Identität als Zeilenliste, zu klärende Einträge zuerst |

---

# 11. Architekturregeln für zukünftige Erweiterungen

Die folgenden Regeln gelten für weitere Arbeiten an diesen Bereichen:

1. `artist_genre.yaml` bleibt die manuell gepflegte Genre-Quelle.
2. `auto_learned_genre.json` bleibt von manuellen Artist-Genre-Vorgaben getrennt.
3. Learn Genre darf keine bestehenden Einträge in `artist_genre.yaml` verändern (Neuanlage nur über die Übernahme, 3.8).
4. Mapping-Prüfungen bleiben grundsätzlich lesend.
5. Bestätigungen von Konsistenzbefunden verändern ausschließlich die Whitelist.
6. Schreiboperationen müssen ETag- und Konfliktschutz verwenden.
7. Backups müssen vor tatsächlichen Änderungen erstellt werden.
8. Fehler beim Backup dürfen nicht zu einem ungesicherten Schreibvorgang führen.
9. Schreibvorgänge müssen atomar und gegen parallele Prozesse abgesichert sein.
10. Die Oberfläche darf keinen erfolgreichen Schreib- oder Reload-Zustand vortäuschen.
11. Änderungen an Mapping-Dateien dürfen nicht als automatische Aktualisierung bereits vorhandener Musikdateien dargestellt werden.
12. Neue Control-Center-Seiten müssen den verbindlichen UI-Standard unter `docs/control-center/UI_STANDARD.md` einhalten.

---

# 12. Artist-Identität – Verwaltung manueller Artist-Mappings

Stand 2026-12-24. Navigation: **Maintenance › Artist-Identität**, Reiter **Artist Overrides | Known Artists | Case Preserve**.
`/artist-identity` leitet auf den ersten Reiter. Die früheren Adressen `/mapping-checks/{artist-overrides,known-artists,case-preserve}` leiten samt Parametern weiter (307).

## 12.1 Dateien und Schemas

| Unterseite | Route | Datei | Schema | Leser im Bot |
|---|---|---|---|---|
| artist_overrides | `/artist-identity/artist-overrides` | `mapping/artist_overrides.json` | `{rohname: kanonischer Name}`, flach | `ArtistNormalizer`, `ArtistIdentityResolver`, `filenamefixer`, Duplicate-Detector, Library-Repair |
| known_artists | `/artist-identity/known-artists` | `mapping/known_artists.yaml` | `known_artists: [Name, …]` | `ArtistIdentityResolver`, `AutoLearnManager` |
| case_preserve | `/artist-identity/case-preserve` | `mapping/case_preserve.yaml` | `case_preserve: {kleinschreibung: Schreibweise}` | `ArtistNormalizer` (→ Resolver) |

Es gibt keine weiteren Felder oder Override-Typen. Vergleiche laufen normalisiert (klein, NFKD, ohne Akzente) wie in `ArtistNormalizer._normalize_key`.
Der Bot lädt die Dateien beim Start; Änderungen wirken erst nach einem Bot-Neustart (die UI weist darauf hin).

## 12.2 Funktionen

Je Unterseite: Übersicht aller Einträge ohne Blättern, Suche, Filterknöpfe, Anlegen, Bearbeiten (Zielwert und/oder Name), Löschen im Seitenpanel mit Bestätigung, die den exakten Eintrag nennt, Hinweise und „Neu prüfen“ (ruft die bestehende `GET /api/v1/admin/mapping-checks/all` auf und zeigt Syntax und Konsistenzbefunde zur Datei).

- **Darstellung:** wie Artist-Genres eine Zeile je Artist mit Status und Aktionen. Sortiert wird nach Artist (voreingestellt: Konflikte, dann Warnungen als „Zu klären“, danach alphabetisch mit Sprungleiste A–Z), nach Status oder, bei Artist Overrides, nach Anzahl der Schreibungen; die Sprungleiste gilt nur für die Sortierung nach Artist. „/“ springt in die Suche. Bearbeiten-Panel und Schreibungsauswahl zeigen unter „Verwendung“ die wirksame Zuordnung und die Fundstellen in den Artist-Mappings. „Anderer Name“ kennzeichnet Zeilen, die mehr als die Groß-/Kleinschreibung ändern. Artist Overrides und Case Preserve bündeln alle Schreibungen eines Artists (drei sichtbar, der Rest hinter „+N“); ein Klick auf eine Schreibung öffnet sie, „+“ ergänzt eine weitere, der Stift zeigt alle. Gespeichert wird immer eine Schreibung.
- **Status:** OK, Hinweis (`also_override_key`), Warnung (`solo_group`) oder Konflikt (`case_preserve_differs`, `overrides_differs`). Die Filterknöpfe zählen Artists, nicht Schreibungen: Anderer Name, Nur Schreibweise (Feld `same_name`), OK, Konflikte, Solo → Gruppe, Auch Override. Es erscheinen nur Filter, die in der jeweiligen Datei vorkommen können.
- **Duplikate:** normalisierter Vergleich (`2PAC` ≙ `2pac`, `Beyonce` ≙ `Beyoncé`); Anlegen und Umbenennen werden abgelehnt.
- **Löschen/Ändern** identifiziert den Eintrag über den exakten gespeicherten Namen (kein Teiltreffer).
- **Schreibweisen:** Namen und Zielwerte werden nur getrimmt, nie umgeschrieben. Ein `case_preserve`-Schlüssel mit Großbuchstaben wird mit Hinweis abgelehnt, nicht stillschweigend klein geschrieben (der Bot sucht per `name.lower()`).
- **Warnungen (nicht blockierend):** `identity` (Ziel = Name bis auf Schreibweise; kein Hinweis in der Oberfläche, da meist gewollt), `case_preserve_differs` / `overrides_differs` (spiegeln den Konsistenzcheck `case_preserve_vs_overrides`), `solo_group` (spiegelt `case_preserve_solo_group_mapping`), `also_override_key` (known_artists-Name ist auch Override-Schlüssel).

- **Namen mit Trennzeichen:** Ein Zielwert wie „Earth, Wind & Fire“ oder „AC/DC“ in `artist_overrides` wird beim Download nicht in mehrere Artists zerlegt ([Artist & Titel](../music-pipeline/ARTIST_TITLE.md)).
- **Widerspruch direkt angleichen:** Steht derselbe Schlüssel mit anderem Wert in `artist_overrides.json` und `case_preserve.yaml`, bietet der Hinweis in beiden Reitern einen Knopf, der den Eintrag der jeweils anderen Datei im Seitenpanel bearbeitet. Geschrieben wird nur diese andere Datei, mit ihrem eigenen ETag. Den zugehörigen Schlüssel liefert die API je Eintrag im Feld `peer` (sonst `null`).

## 12.3 API

`/api/v1/admin/artist-mapping/{area}` mit `area ∈ {overrides, known-artists, case-preserve}` (alles andere → 404; keine Pfade vom Client):
`GET` (Liste + ETag), `POST` (Anlegen), `PUT ?name=` (Ändern), `DELETE ?name=&expected_etag=`. Namen laufen als Query-Parameter (Namen können `/` enthalten). ADMIN-Pflicht, Schreibzugriffe mit Same-Origin-Prüfung. Fehler: 400 ungültig/Duplikat, 404, 409 ETag-Konflikt, 500 Backup-/Schreibfehler (Datei bleibt unverändert, keine Interna in der Antwort).

## 12.4 Schutzkonzept

- Service: `services/artist_mapping_admin.py` (feste Allowlist der drei Dateien). Etag = SHA-256 der Rohbytes, Thread-Lock + `cross_process_lock`, Backup vor jedem Schreiben (`data/mapping_backups/{artist-overrides,known-artists,case-preserve}/`; Backup-Fehler ⇒ nichts geschrieben), atomarer Write mit fsync.
- **Format:** exakt das der vorhandenen Dateien (Roundtrip byte-identisch, JSON ohne abschließendes Newline, YAML `sort_keys=True` wie die Bot-Writer). Die drei Dateien enthalten keine Kommentare; die Bot-Writer entfernen sie ohnehin.
- **Bot-Writer:** `ArtistNormalizer._save_case_preserve_entry` (jetzt atomar + Lock) und `AutoLearnManager._write_known_artist_sync` (Lock) nutzen denselben Datei-Lock wie das Control Center. `artist_overrides.json` hat keinen Bot-Writer.
- Geschützt, nie geschrieben: `artist_genre.yaml`, `auto_learned_genre.json`, `auto_learned_featured_artists.json`, `auto_learned_artist_aliases.json`, `special_channel.yaml` (Test: Byte-Vergleich).
- Keine Zusammenführung der Dateien, keine Änderung an Artist-Erkennung oder Lernpipeline (außer den beiden Lock-Ergänzungen oben).

## 12.5 Tests

`tests/test_artist_mapping_admin_service.py` (Roundtrip/Characterization, Validierung, Duplikate, ETag, Parallelität, Fremdprozess-Lock, Backup-/Schreibfehler, Schutz fremder Dateien), `tests/test_control_center_artist_mapping_api.py` (Rollen, Origin, 400/404/409/500, Backup-Ort), `tests/test_control_center_artist_mapping_ui.py` (Navigation, Skripte, Sidebar), `tests/test_artist_mapping_bot_writers_lock.py` (Bot-Writer-Lock, gleichzeitige Writer beider Seiten).

## 12.6 Offene Punkte

Siehe `docs/FINDINGS_INDEX.md`: Wirkung erst nach Neustart (P3), kein Restore-UI (P3), Auto-Learn kann manuell gelöschte `known_artists`-Einträge neu lernen (AR-4-Nachtrag).

---

**Ergebnis:** Das Control Center besitzt nun eine zentrale Oberfläche zur Prüfung und kontrollierten Bearbeitung automatisch gelernter Mapping-Daten sowie eine separate, vollständige Verwaltungsoberfläche für manuelle Artist-Genre-Zuordnungen. Die Datenquellen bleiben klar getrennt und Änderungen sind durch Validierung, Backups, Sperren und ETag-Prüfungen abgesichert.

## Berechtigungen und Fehlerverhalten
Alle Mapping-Routen: ADMIN.

- `404 MAPPING_UNKNOWN`/`MAPPING_NO_ENTRIES`, `422 MAPPING_INVALID_INPUT`: Editor.
- `413 MAPPING_YAML_TOO_LARGE`: Rohtext-Editor.
- `404`/`409`/`500 ARTIST_MAPPING_…`: Artist-Mappings.

Allgemeines Verhalten bei `401`/`403` und Netzwerkfehlern:
[Control Center](../CONTROL_CENTER.md#fehlerverhalten).
