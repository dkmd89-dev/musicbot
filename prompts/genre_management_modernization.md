MusicBot – Genre-Verwaltung modernisieren

mappings.html · artist_genres.html · mappings.js

Projekt: "dkmd89-dev/musicbot"
Bereich: Control Center → Genre-Verwaltung
Priorität: Hoch
Arbeitsweise: Analyse → Designkonzept → Freigabe → Umsetzung → Qualitätssicherung
Verbindliche Regel: Keine Änderungen vor ausdrücklicher Freigabe.

---

1. Auftrag und Zielsetzung

Modernisiere die beiden Verwaltungsbereiche:

- "control_center/templates/mappings.html"
- "control_center/templates/artist_genres.html"
- "control_center/static/pages/mappings.js"

Ziel ist eine professionelle, moderne und konsistente Genre-Verwaltung innerhalb des MusicBot Control Centers.

Die beiden Seiten sollen sich wie zusammengehörige Bestandteile eines professionellen Verwaltungsbereichs anfühlen.

Dabei müssen ihre unterschiedlichen fachlichen Aufgaben erhalten bleiben:

Genre-Mappings

- Verwaltung der verschiedenen Mapping-Typen.
- Alias- und Zuordnungsverwaltung.
- Genre-Hierarchie.
- Runtime-Informationen.
- Mapping-Editor und Versionsverwaltung.

Artist-Genres

- Manuelle Artist-Genre-Zuordnungen.
- Primary- und Secondary-Genres.
- Beschreibung und Quelleninformationen.
- Status, Warnungen und Konflikte.
- Artists ohne manuelle Zuordnung.
- Anlegen, Bearbeiten und Löschen.

Es geht um eine vollständige Optimierung der Benutzeroberfläche und Bedienbarkeit, nicht um eine Neuentwicklung der bestehenden Mapping-Architektur.

2. Verbindliche Projektgrundlagen

Vor Beginn vollständig lesen und berücksichtigen:

1. "CLAUDE.md"
2. "docs/MusicBot_ENGINEERING_BASELINE_v13.md"
3. "docs/control-center/UI_STANDARD.md"
4. "docs/control-center/MAPPINGS.md"
5. "docs/INDEX.md"
6. "docs/FINDINGS_INDEX.md"

Zusätzlich die tatsächlich verwendeten gemeinsamen Komponenten und Styles untersuchen.

Insbesondere:

- "control_center/templates/_area_header.html"
- "control_center/templates/_list_panel.html"
- "control_center/static/pages/mapping_list.js"
- "control_center/static/common.js"
- Zugehörige CSS-Dateien.
- Bestehende Navigation und Layout-Komponenten.

Keine Annahmen über nicht untersuchte Funktionen treffen.

3. PHASE 1 – Vollständige Bestandsanalyse

Nur lesen und analysieren. Keine Dateien verändern.

3.1 HTML-Analyse

Untersuche beide Templates vollständig.

Prüfe:

- Seitenaufbau und Container.
- Header und Beschreibung.
- Navigationsstruktur.
- Karten und Informationsbereiche.
- Tabellen und Listen.
- Filter- und Suchbereiche.
- Aktionsbuttons.
- Modals und Offcanvas-Panels.
- Statusanzeigen.
- Responsive-Klassen.
- Accessibility und semantische HTML-Struktur.
- Wiederverwendbare Komponenten.

Identifiziere redundante, inkonsistente oder unnötig komplexe Strukturen.

3.2 JavaScript-Analyse

Untersuche "mappings.js" vollständig.

Prüfe:

- Initialisierung.
- API-Aufrufe.
- Event-Handler.
- Such- und Filterlogik.
- Pagination.
- Mapping-Typ-Wechsel.
- Editor-Initialisierung.
- Vorschau und Speichern.
- Versionsverwaltung.
- Runtime-Status.
- Fehlerbehandlung.
- Ladezustände.
- Erfolgsmeldungen.
- Eventuelle doppelte Logik.

Prüfe besonders, ob die Oberfläche den tatsächlichen Backend-Zustand korrekt wiedergibt.

Keine Fake-Erfolgsmeldungen und keine simulierten API-Funktionen.

3.3 Abhängigkeiten

Untersuche, welche Funktionen und Komponenten von den drei Dateien abhängen.

Besonders wichtig:

- "mapping_list.js"
- "artist_genres.js"
- Gemeinsame Listenkomponenten.
- Gemeinsame Seitenheader.
- Gemeinsame Seitenpanels.
- API-Routen.
- Bestehende Tests.

Dokumentiere, welche Änderungen ausschließlich lokal möglich sind und welche gemeinsame Komponenten beeinflussen würden.

4. PHASE 2 – Design- und UX-Konzept

Erstelle auf Grundlage des bestehenden MusicBot-Designs einen konkreten Modernisierungsvorschlag.

Keine vollständige Neuentwicklung des Designs.

4.1 Gemeinsames Erscheinungsbild

Beide Seiten müssen erhalten:

- Einheitliche Seitenüberschriften.
- Einheitliche Navigationsreiter.
- Konsistente Abstände.
- Einheitliche Typografie.
- Einheitliche Statusfarben.
- Konsistente Buttons und Icons.
- Einheitliche Tabellenstruktur.
- Einheitliche Seitenpanels.

Bestehende Tabler-Version und Vanilla-JavaScript-Architektur beibehalten.

Keine Einführung eines neuen JavaScript-Frameworks.

4.2 Genre-Mappings optimieren

Die Seite soll eine klare Informationshierarchie erhalten.

Vorgeschlagener Aufbau:

1. Seitenheader mit Navigation.
2. Mapping-Typ-Auswahl.
3. Kompakte Status- und Bestandsinformationen.
4. Such- und Filterleiste.
5. Mapping-Tabelle beziehungsweise Hierarchieansicht.
6. Kontextbezogene Aktionen.
7. Editor im Seitenpanel.

Die fünf Mapping-Typen müssen weiterhin vollständig erreichbar sein.

Die jeweilige Auswahl muss visuell eindeutig erkennbar sein.

Die Statusinformationen dürfen nicht unnötig viel Platz beanspruchen.

Suche und Filter sollen schnell erreichbar sein.

Tabellen sollen möglichst viele relevante Einträge auf einen Blick darstellen.

4.3 Artist-Genres optimieren

Vorgeschlagener Aufbau:

1. Seitenheader mit Navigation.
2. Kompakte Bestands- und Statusübersicht.
3. Suchfeld.
4. Status- und Genre-Filter.
5. Alphabetische Navigation.
6. Artist-Tabelle.
7. Bearbeitungsaktionen.
8. Seitenpanel für Details und Bearbeitung.

Die wichtigsten Informationen sollen unmittelbar erkennbar sein:

- Artist.
- Primary-Genre.
- Secondary-Genres.
- Status.
- Warnungen und Konflikte.
- Beschreibung.
- Aktionen.

Die Tabelle darf nicht mit unnötigen Informationen überladen werden.

Sekundäre Informationen können sinnvoll im Seitenpanel untergebracht werden.

Warnungen und Konflikte müssen weiterhin gut sichtbar bleiben.

4.4 Einheitliches Seitenpanel

Prüfe, wie weit beide Bereiche dieselbe Panel-Struktur verwenden können.

Gemeinsame Eigenschaften:

- Klarer Titel.
- Artist beziehungsweise Mapping eindeutig identifiziert.
- Gruppierte Informationen.
- Verständliche Eingabefelder.
- Validierung direkt am Feld.
- Status- und Fehlermeldungen.
- Klar erkennbare Aktionen.
- Responsive Darstellung.

Die unterschiedlichen fachlichen Formulare bleiben getrennt.

4.5 Responsive Design

Prüfe mindestens folgende Ansichten:

- Desktop: 1920 × 1080.
- Laptop: 1366 × 768.
- Tablet: 768 px Breite.
- Smartphone: 420 px Breite.

Besonders beachten:

- Keine horizontal überlaufenden Tabellen.
- Keine abgeschnittenen Aktionsbuttons.
- Keine unnötig hohen Header.
- Gute Bedienbarkeit der Filter.
- Sinnvolle Umbrüche.
- Lesbare Seitenpanels.

5. PHASE 3 – Technische Qualitätsanforderungen

Die folgenden Regeln sind verbindlich.

5.1 Datenintegrität

Die bestehende Datenarchitektur darf nicht verändert werden.

Insbesondere:

- "artist_genre.yaml" bleibt die manuelle Genre-Quelle.
- "auto_learned_genre.json" bleibt davon getrennt.
- Keine automatische Übernahme gelernter Genres.
- Keine Änderungen an der Genre-Auflösung.
- Keine Änderungen an der Lernpipeline.
- Keine Änderungen an MusicBrainz- oder Last.fm-Verarbeitung.

5.2 API und Backend

Keine unnötigen API-Änderungen.

Bestehende Endpunkte und Berechtigungen müssen erhalten bleiben.

ETag-Schutz, Same-Origin-Prüfungen und Validierung dürfen nicht umgangen werden.

Keine Erfolgsmeldung, wenn der Backend-Schreibvorgang fehlgeschlagen ist.

Keine simulierten Daten oder Fake-Statusanzeigen.

5.3 Schreiboperationen

Erhalten bleiben:

- Backup vor Änderungen.
- Atomare Schreibvorgänge.
- Prozessübergreifende Sperren.
- ETag-Konfliktschutz.
- Validierung.
- Fehlerbehandlung.

Ein reines UI-Redesign darf diese Sicherheitsmechanismen nicht verändern.

5.4 Performance

Prüfe:

- Unnötige DOM-Neuerstellungen.
- Doppelte Event-Handler.
- Unnötige API-Aufrufe.
- Große Tabellen.
- Ineffiziente Filter.
- Doppelte Datenverarbeitung.

Keine Performance-Optimierung auf Kosten bestehender Funktionen.

6. PHASE 4 – Analysebericht und Freigabe

Nach Abschluss der Analyse einen ausführlichen Bericht erstellen.

Der Bericht muss enthalten:

1. Aktueller Zustand beider Seiten.
2. Erkannte UX-Probleme.
3. Technische Schwachstellen.
4. Konkrete Designverbesserungen.
5. Vorgeschlagene Seitenstruktur.
6. Betroffene Dateien.
7. Risiken und Abhängigkeiten.
8. Notwendige Tests.
9. Erwartete Verbesserungen.
10. Empfohlene Umsetzungsreihenfolge.

Zusätzlich eine Tabelle:

Bereich| Ist-Zustand| Soll-Zustand| Priorität
Navigation| Analyse| Vorschlag| P1
Header| Analyse| Vorschlag| P1
Mapping-Auswahl| Analyse| Vorschlag| P1
Tabellen| Analyse| Vorschlag| P1
Filter| Analyse| Vorschlag| P1
Seitenpanel| Analyse| Vorschlag| P2
Responsive| Analyse| Vorschlag| P1
Accessibility| Analyse| Vorschlag| P2

WICHTIG:

Nach dem Bericht vollständig stoppen.

Keine Dateien bearbeiten.

Keine Commits erstellen.

Keine Umsetzung beginnen.

Auf meine ausdrückliche Freigabe warten.

7. PHASE 5 – Umsetzung nach gesonderter Freigabe

Erst nach meiner Freigabe beginnen.

Die Umsetzung erfolgt in kleinen, nachvollziehbaren Schritten.

Reihenfolge:

1. Gemeinsame Designgrundlagen prüfen und erforderliche Anpassungen abstimmen.
2. "mappings.html" modernisieren.
3. "artist_genres.html" modernisieren.
4. "mappings.js" an die neue Darstellung anpassen.
5. Erforderliche gemeinsame Komponenten nur bei nachgewiesenem Bedarf anpassen.
6. Regressionstests ausführen.
7. Responsive Darstellung überprüfen.
8. Abschlussprüfung durchführen.

Keine unnötigen Änderungen an anderen Verwaltungsbereichen.

8. PHASE 6 – Qualitätssicherung

Vor Abschluss mindestens folgende Tests berücksichtigen:

- "tests/test_control_center_mapping_list_pages.py"
- "tests/test_control_center_mappings_ui.py"
- "tests/test_control_center_mappings_page.py"
- "tests/test_control_center_subpath_ui.py"
- "tests/test_control_center_ui.py"

Falls Testdateien anders heißen, die tatsächlichen vorhandenen Tests ermitteln.

Zusätzlich:

- JavaScript-Syntaxprüfung.
- Python-Tests der betroffenen Bereiche.
- "git diff --check".
- Prüfung der Template- und Script-Einbindungen.
- Dark- und Light-Theme.
- Responsive Ansichten.
- Suche und Filter.
- Mapping-Typ-Wechsel.
- Seitenpanel öffnen und schließen.
- Bearbeiten und Speichern.
- Fehler- und Konfliktfälle.
- Subpath "/controlcenter".

Alle bestehenden Funktionen müssen weiterhin funktionieren.

Keine Tests löschen oder abschwächen, nur um ein grünes Testergebnis zu erhalten.

9. PHASE 7 – Abschlussbericht

Nach erfolgreicher Umsetzung einen vollständigen Bericht liefern.

Enthalten sein müssen:

- Umgesetzte Verbesserungen.
- Geänderte Dateien.
- Begründung jeder zusätzlichen Dateiänderung.
- Neue oder angepasste Funktionen.
- Testergebnisse mit exakten Zahlen.
- Nicht bestandene Tests und deren Ursachen.
- Verbleibende Risiken.
- Git-Diff-Zusammenfassung.
- Empfehlung für den nächsten Schritt.

Keine Commits oder Pushes ohne gesonderte Freigabe.

---

10. Arbeitsregeln

Diese Regeln gelten für den gesamten Auftrag:

1. Bestehende Architektur verstehen, bevor Änderungen vorgenommen werden.
2. Keine Funktionen entfernen, nur weil sie optisch störend sind.
3. Keine Backend-Logik neu implementieren.
4. Keine unnötigen Abhängigkeiten hinzufügen.
5. Keine neue JavaScript-Architektur einführen.
6. Keine redundanten Komponenten erzeugen.
7. Bestehende gemeinsame Komponenten bevorzugen.
8. Änderungen nachvollziehbar und wartbar halten.
9. Tests müssen tatsächliches Verhalten absichern.
10. Keine unvollständigen oder nur optisch funktionierenden Lösungen abliefern.
11. Keine Änderungen außerhalb des freigegebenen Umfangs.
12. Bei unerwarteten Architekturproblemen anhalten und Rücksprache halten.

Wichtigste Vorgabe:

Die Genre-Verwaltung soll nach der Modernisierung wie ein professionelles, zusammenhängendes Verwaltungsmodul wirken. Sie muss optisch klarer, schneller bedienbar und responsiver werden, ohne die bereits vorhandene Funktionalität, Datenintegrität und technische Sicherheit zu beeinträchtigen.

Jetzt ausschließlich PHASE 1 bis PHASE 4 durchführen. Danach auf meine Freigabe warten.