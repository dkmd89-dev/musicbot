# MusicBot – Mapping-Prüfungen und Artist-Genres-Verwaltung im Control Center

**Dokumenttyp:** CURRENT  
**Bereich:** MusicBot Control Center  
**Stand:** 18.12.2026  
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

Learn Genre ist seit der Auto-Learn-Erweiterung nicht mehr Teil dieser Seite, sondern
liegt unter **Maintenance › Auto Learn › Learn Genre** (`/auto-learn/learn-genre`).
Die Learn-Genre-Endpunkte unter `/api/v1/admin/mapping-checks/learn-genre` und der
Service bleiben unverändert. Siehe `docs/CONTROL_CENTER_AUTO_LEARN.md`.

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

## 2.4 Konsistenzprüfung

Die Konsistenzprüfung untersucht Beziehungen und mögliche Widersprüche zwischen unterschiedlichen Mapping-Dateien.

Sie ist keine reine Syntaxprüfung. Eine Datei kann syntaktisch korrekt sein und trotzdem widersprüchliche oder auffällige Einträge enthalten.

Aktuell umfasst die Prüfung acht Bereiche:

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

### Ergebnisdarstellung

Die Oberfläche zeigt:

- Gesamtzahl der gefundenen Befunde
- Anzahl offener Befunde
- Anzahl bestätigter Befunde
- Anzahl der Whitelist-Einträge
- Anzahl fehlerhafter Prüfbereiche

Jeder Befund enthält Informationen zum Prüfbereich, zum betroffenen Eintrag, zur Auffälligkeit und – sofern verfügbar – zur Quelldatei.

Fehler eines einzelnen Prüfbereichs verhindern nicht automatisch die Ausführung der übrigen Prüfungen.

### Bestätigen und Zurücknehmen

Ein erkannter Befund kann über die Oberfläche bestätigt werden.

Eine Bestätigung bedeutet, dass die Auffälligkeit bekannt ist und bewusst akzeptiert wird.

Die Bestätigung wird in folgender Datei gespeichert:

`consistency_whitelist.json`

Eine bereits vorhandene Bestätigung kann wieder zurückgenommen werden.

Dabei gelten folgende Regeln:

- Bestätigungen verändern ausschließlich die Konsistenz-Whitelist.
- Die eigentlichen Mapping-Dateien bleiben unverändert.
- Bestätigungen sind keine automatische Reparatur.
- Ein zurückgenommener Befund erscheint bei der nächsten Prüfung wieder als offen, sofern die Auffälligkeit weiterhin besteht.

---

# 3. Learn Genre – automatische Genre-Zuordnungen

## 3.1 Datenquelle und Abgrenzung

Der Bereich Learn Genre verwaltet automatisch beobachtete und gelernte Genre-Zuordnungen.

Die Datenquelle ist:

`auto_learned_genre.json`

Die manuelle Datei `artist_genre.yaml` wird durch Learn Genre nicht bearbeitet.

Diese Trennung ist eine zentrale Datenintegritätsregel.

## 3.2 OBSERVED und LEARNED

Learn Genre zeigt zwei Statusstufen an:

| Status | Bedeutung | Bearbeitbarkeit |
|---|---|---|
| OBSERVED | Genre-Zuordnung wurde automatisch beobachtet, besitzt aber noch nicht den Status LEARNED. | Bearbeitbar und hochstufbar |
| LEARNED | Genre-Zuordnung wurde ausdrücklich übernommen. | Weiterhin bearbeitbar |

Bereits hochgestufte Artists verschwinden nicht aus der Learn-Genre-Ansicht.

Sie bleiben sichtbar und können nachträglich korrigiert werden.

Die OBSERVED-Kennzahl zählt ausschließlich OBSERVED-Einträge. LEARNED-Einträge werden separat berücksichtigt und verfälschen diese Kennzahl nicht.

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

- Ungespeicherte Änderungen blockieren die Hochstufung.
- Der Benutzer muss zunächst speichern.
- Ein Neuladen verwirft Entwürfe erst, wenn das Neuladen erfolgreich abgeschlossen wurde.
- Bei fehlgeschlagenem Neuladen bleiben die bisherigen Entwürfe erhalten.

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

---

# 4. Eigenständige Artist-Genres-Verwaltung

## 4.1 Zugriff und Navigation

Die Artist-Genres-Verwaltung besitzt einen eigenen Eintrag in der linken Seitenleiste.

Die Seite ist erreichbar unter:

`/controlcenter/artist-genres`

Sie ist unabhängig von der zentralen Mapping-Prüfungsseite.

Die Oberfläche dient der direkten Verwaltung der manuellen Künstler-Genre-Zuordnungen aus:

`artist_genre.yaml`

## 4.2 Übersicht aller Artists

Beim Öffnen der Seite wird die vollständige Liste der manuellen Artist-Genre-Zuordnungen über die API geladen.

Die Liste zeigt:

- Artist
- Primäres Genre
- Sekundäre Genres
- Beschreibung
- Verfügbare Aktionen

Die Reihenfolge der Einträge aus der YAML-Datei bleibt bei der Anzeige erhalten.

Zusätzlich gibt es eine Suchfunktion.

Die Suche berücksichtigt:

- Künstlernamen
- Primäre Genres
- Sekundäre Genres
- Beschreibungen

Die Liste kann über die Schaltfläche „Aktualisieren“ erneut geladen werden.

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

Sekundäre Genres können einzeln zeilenweise eingegeben werden.

Die Beschreibung ist optional und kann auch leer bleiben.

Vor dem Speichern wird eine Vorschau der geplanten Änderung angefordert.

Falls die Vorschau Hinweise enthält, kann der Benutzer die Änderung bewusst bestätigen oder abbrechen.

Bereits vorhandene Artists werden nicht versehentlich als neue Einträge angelegt.

## 4.4 Bestehende Artists bearbeiten

Über die Aktion „Bearbeiten“ wird der ausgewählte Artist geladen.

Anschließend können folgende Werte geändert werden:

- Primary Genre
- Secondary Genres
- Beschreibung

Der bestehende Artist-Key bleibt beim Bearbeiten unverändert.

Das ist wichtig, damit die vorhandene Zuordnung nicht versehentlich unter einem abweichenden Namen neu angelegt wird.

Auch die Beschreibung kann vollständig geändert oder geleert werden.

## 4.5 Artists entfernen

Über die Aktion „Löschen“ kann eine manuelle Artist-Genre-Zuordnung entfernt werden.

Vor dem Löschvorgang wird eine Bestätigung angefordert.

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
| GET | `/learn-genre` | OBSERVED- und LEARNED-Einträge laden |
| PUT | `/learn-genre/{artist}` | Genre eines OBSERVED- oder LEARNED-Eintrags bearbeiten |
| POST | `/learn-genre/{artist}/promote` | OBSERVED auf LEARNED hochstufen |
| POST | `/consistency/confirm` | Konsistenzbefund bestätigen |
| POST | `/consistency/unconfirm` | Bestätigung zurücknehmen |

Schreibende Aktionen verwenden Same-Origin-Prüfungen und ETag- bzw. Datenkonfliktkontrollen.

Die Router-Funktionen sind auf ADMIN-Zugriff beschränkt.

## 5.2 Artist-Genres

Die Artist-Genres-API verwendet die vorhandenen Genre-Mapping-Routen und ergänzt sie um eine Gesamtliste und eine Löschfunktion.

| Methode | Endpunkt | Funktion |
|---|---|---|
| GET | `/api/v1/library/artists/genre-mappings` | Alle manuellen Artist-Genre-Zuordnungen laden |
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
| `artist_genre.yaml` | Artist-Genres | Manuelle Verwaltung |
| `auto_learned_genre.json` | Learn Genre / Auto-Learn | Automatische Beobachtung und kontrollierte Bearbeitung |
| `consistency_whitelist.json` | Mapping Checks | Bestätigungen von Konsistenzbefunden |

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

Learn Genre bearbeitet ausschließlich `auto_learned_genre.json`.

Artist-Genres bearbeitet ausschließlich die manuelle `artist_genre.yaml`.

Diese Trennung verhindert, dass automatisch erkannte Genre-Informationen unbemerkt die bewusst gepflegten manuellen Zuordnungen ersetzen.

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

Die Learn-Genre-Erweiterung wurde mit 88 gezielten Tests validiert. Ein manueller Test im laufenden Control Center war ebenfalls erfolgreich.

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

Die gezielte Genre-Regression wurde mit **78 bestandenen Tests und 0 Fehlern** abgeschlossen.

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
- `services/metadata/auto_learn.py`

## Artist-Genres

- `control_center/routers/ui.py`
- `control_center/routers/metadata_actions.py`
- `control_center/schemas/genre_mapping.py`
- `control_center/templates/artist_genres.html`
- `control_center/static/pages/artist_genres.js`
- `control_center/templates/_base.html`
- `services/library_repair/genre.py`

## Zugehörige Tests

- `tests/test_control_center_mapping_checks_api.py`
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

---

# 11. Architekturregeln für zukünftige Erweiterungen

Die folgenden Regeln gelten für weitere Arbeiten an diesen Bereichen:

1. `artist_genre.yaml` bleibt die manuell gepflegte Genre-Quelle.
2. `auto_learned_genre.json` bleibt von manuellen Artist-Genre-Vorgaben getrennt.
3. Learn Genre darf keine Einträge in `artist_genre.yaml` verändern.
4. Mapping-Prüfungen bleiben grundsätzlich lesend.
5. Bestätigungen von Konsistenzbefunden verändern ausschließlich die Whitelist.
6. Schreiboperationen müssen ETag- und Konfliktschutz verwenden.
7. Backups müssen vor tatsächlichen Änderungen erstellt werden.
8. Fehler beim Backup dürfen nicht zu einem ungesicherten Schreibvorgang führen.
9. Schreibvorgänge müssen atomar und gegen parallele Prozesse abgesichert sein.
10. Die Oberfläche darf keinen erfolgreichen Schreib- oder Reload-Zustand vortäuschen.
11. Änderungen an Mapping-Dateien dürfen nicht als automatische Aktualisierung bereits vorhandener Musikdateien dargestellt werden.
12. Neue Control-Center-Seiten müssen den verbindlichen UI-Standard unter `docs/CONTROL_CENTER_UI_STANDARD.md` einhalten.

---

**Ergebnis:** Das Control Center besitzt nun eine zentrale Oberfläche zur Prüfung und kontrollierten Bearbeitung automatisch gelernter Mapping-Daten sowie eine separate, vollständige Verwaltungsoberfläche für manuelle Artist-Genre-Zuordnungen. Die Datenquellen bleiben klar getrennt und Änderungen sind durch Validierung, Backups, Sperren und ETag-Prüfungen abgesichert.
