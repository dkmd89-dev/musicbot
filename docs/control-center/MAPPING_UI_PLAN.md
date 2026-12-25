# Ausbauplan Mapping-Oberfläche

Stand 2026-12-25, **mit dem Betreiber abgestimmt**. Ziel: alle Mapping-Seiten des Control Centers folgen
einem gemeinsamen Arbeitsablauf. Grundlage ist der Entwurf des Betreibers für die Genre-Analyse
(`musicbot_genre_an_alysis_enterprise_prototype.html`).

**Ausgeschlossen:** der Reiter Genre-Analyse. Er bleibt unverändert.

## 1. Bewertung der Vorlage

Als Muster übernehmen, mit Kürzungen.

| Übernehmen | Grund |
|---|---|
| Hinweis „nächster Schritt“ | sagt, womit man anfängt |
| Offen / Alle / Entschieden | trennt Arbeit von Bestand |
| Gruppen nach Dringlichkeit | Konflikte stehen oben |
| Seitenpanel: Fakten, Verwendung, Abhängigkeiten | Folgen vor der Änderung sichtbar |
| Vorschau, Begründung, Rückgängig, Protokoll | nachvollziehbare Änderungen |

| Zurückgestellt | Begründung |
|---|---|
| Sammelaktionen | Werden in diesem Ausbauplan nicht neu gebaut. Erneute Bewertung bei konkretem Bedarf. |

| Anpassen | Grund |
|---|---|
| Jede Zahl nur einmal | „4 Konflikte“ steht in Hinweis, Typ-Filter, Aufgaben-Knopf und Gruppenkopf |
| Höchstens zwei Bedienzeilen über der Liste | erste Zeile beginnt bei 1400 × 900 erst bei ca. 700 px, bei 420 px gar nicht auf dem ersten Bildschirm |
| Typ-Filter nicht abschneiden | bei 1400 px bereits verdeckt |
| Rollenauswahl weglassen | Mapping-Seiten sind nur für ADMIN |

Zwei Ausprägungen desselben Gerüsts:

- **Prüfliste** (etwas ist zu entscheiden): Konsistenzprüfung, Auto Learn.
- **Verwaltungsliste** (nachschlagen und pflegen): Genre-Mappings, Artist-Genres, Artist-Identität.

## 2. Ist-Stand

`static/pages/mapping_list.js` (`ccList`) trägt bereits Artist-Genres, Artist-Identität, Auto Learn,
Konsistenzprüfung und Genre-Analyse. Gruppen, Typ-Filter, Sortierung, Seitengröße, „/“-Suche,
Sammelauswahl und Rückgängig sind dort vorhanden, genutzt werden sie nur von der Genre-Analyse.
Genre-Mappings hat eigene Skripte (`mappings*.js`).

| Lücke | Betrifft | Braucht Backend |
|---|---|---|
| Änderungsprotokoll fehlt | Artist-Genres, Artist-Identität, Auto Learn, Whitelist | ja |
| Neustart-Status | nur die fünf Genre-Dateien werden verfolgt | ja, für die übrigen Dateien |
| Verwendungsnachweis | Genre-Mappings, Artist-Genres | nein |
| Suche über alle Mapping-Typen | Genre-Mappings | nein |

## 3. Phasen

Jede Phase ist ein eigener PR und wird einzeln gemergt.

| Phase | Inhalt | Backend | Größe | Fertig, wenn |
|---|---|---|---|---|
| 0 | Mapping Management 2.0 committen und mergen | – | klein | Vollsuite grün, PR gemergt |
| 1 | Konsistenzprüfung als Pilot der Prüfliste: nächster Schritt, Gruppen nach Schweregrad, Offen/Bestätigt, Sortierung, „/“ | nein | klein | Betreiber nimmt das Muster ab |
| 2 | Genre-Mappings: Suche über alle Typen und „Verwendet in“ | nein | mittel | ein Genre ist mit allen Verwendungsstellen auffindbar; kein neuer Schreibweg |
| 3 | Gemeinsames Änderungsprotokoll für alle Mapping-Schreibwege, Begründung bei Löschungen, „Protokoll“ auf jeder Seite | ja | mittel | jeder Schreibweg erzeugt genau einen Eintrag (Test je Endpunkt) |
| 4 | Auto Learn (Übersicht und vier Listen): Gruppen, Sortierung, Panel mit Verwendung | nein | mittel | gleiche Bedienung wie Phase 1, auch bei langen Listen |
| 5 | Artist-Genres und Artist-Identität als Verwaltungsliste: Sortierung, „Verwendet in“, Konflikte zuerst | nein | mittel | A–Z-Leiste und die bestehende Sammelprüfung (samt ihrem Speichern) bleiben erhalten |
| 6 | Genre-Mappings einschließlich Genre-Hierarchie: Sortierung und übriger Seitenumbau | nein | groß | YAML, Versionen, Filter- und Kanal-Editoren funktional unverändert |
| 7 | Neustart-Status für die übrigen Mapping-Dateien | ja | mittel | Hinweis auf jeder schreibenden Seite |
| 8 | YAML-/JSON-Prüfung: Fehlerstelle anzeigen, Sprung zur Bearbeitung | offen, wird zuerst untersucht | klein | fehlerhafte Datei führt zur Korrektur |

Der Pilot hat nur wenige Befunde: Er belegt Aufbau und Bedienung, lange Listen erst Phase 4.

„Genre testen“ (Weg eines Tags durch Alias, Hierarchie und Filter) ist ein möglicher Nachtrag nach
Phase 8 und braucht einen lesenden Endpunkt, der die Laufzeitlogik nutzt.

## 4. Regeln für jede Phase

1. `ccList` nur additiv erweitern; die Tests der Genre-Analyse bleiben unverändert grün.
2. Keine Fachlogik im JavaScript, keine neuen Frameworks ([UI-Standard](UI_STANDARD.md)).
3. ADMIN, Same-Origin, ETag, Sperre und Backup bei jedem neuen Schreibweg.
4. Gezielte Tests, Browser-Prüfung bei 420 px und 1400 px, hell und dunkel. Vollsuite führt der Betreiber aus.
5. Dokumente nach `CLAUDE.md` §30.

Nicht Teil des Plans: neue Sammelaktionen (vorhandene bleiben), zusätzliche Rollen, Freigabeschritte, Änderungssätze über mehrere Dateien.

## 5. Offene Entscheidungen

| Frage | Empfehlung |
|---|---|
| Sollen CONFIRMED-Einträge löschbar sein? | ja, mit Begründung |
| Begründung bei jeder Änderung oder nur beim Löschen? | nur beim Löschen |
