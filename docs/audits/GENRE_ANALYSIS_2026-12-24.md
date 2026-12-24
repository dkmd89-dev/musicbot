# Genre-Verwaltung: Bestandsaufnahme und read-only Analyse (Phase 0 und 1)

**Dokumenttyp:** AUDIT (Momentaufnahme)
**Stand:** 24.12.2026
**Auftrag:** `prompts/auftrag.md`, Arbeits-Checkpoint nach Phase 1
**Umfang:** nur Analyse. Kein Produktivcode, keine Mapping-Datei und keine Datenbank geändert
(Prüfsummen aller Dateien unter `mapping/` und der beiden Whitelists vor und nach dem Lauf identisch).

Gemessen mit den Produktionsklassen (`GenreProcessor`, `GenreMapper`,
`mapping_check_consistency.analyze`) und der Navidrome-DB im Modus `mode=ro` + `PRAGMA query_only`.
Logger gestubbt, keine Testsuite ausgeführt (es wurde kein Code geändert).

---

## 1. Ergebnis in Zahlen

| Kennzahl | Wert |
|---|---|
| Tracks (nicht `missing`) / ohne Genre | 1202 / 0 |
| Verschiedene Genre-Tags in Navidrome | 106 |
| davon exakt in der Hierarchie | 83 |
| davon nur über exakten Alias abgedeckt | 21 |
| davon ohne jede Zuordnung | 2 (`Alternative` 17 Tracks, `Indie Poprock` 1 Track) |
| Hierarchie | 258 Genres, 22 Wurzeln |
| Hierarchie-Genres ohne Track | 175, davon nur 5 ohne jede Referenz |
| Aliase / verschiedene Ziele | 452 / 244, kein Ziel fehlt in der Hierarchie |
| Aliase, die auf den eigenen Namen zeigen | 239 |
| Genre-Filter | 585 |
| Artist-Genres manuell / gelernt | 110 / 39 (13 CONFIRMED, 8 LEARNED, 18 OBSERVED) |
| Mapping-Checks offen / bestätigt | 5 / 5 |

Die 5 ungenutzten Genres ohne Referenz: `Freestyle Rap`, `Melodic Drill`, `Chillwave`, `Piano House`,
`Orchester`. „Unbenutzt“ heißt nicht „entfernbar“: die übrigen 170 sind Alias-Ziel, Eltern oder in
einem Mapping referenziert, und jede Hierarchie-Zeile wirkt auf künftige externe Tags.

---

## 2. Wichtige Befunde

### B1: Die Laufzeit schreibt 11 Hierarchie-Genres in ein anderes Genre um

`GenreProcessor.normalize_genre_name()` sucht ohne exakten Alias nach einem Alias als ganzem Wort.
Damit gewinnt ein allgemeinerer Alias über ein vorhandenes, tieferes Genre:

| Genre (Tiefe) | wird zu (Tiefe) | Tracks heute |
|---|---|---|
| Indie Pop (1) | Indie (0) | 228 |
| Alternative Rap (1) | Hip Hop (0) | 6 |
| Deutsch Pop (1) | Pop (0) | 3 |
| Eurodance (2) | Dance (1) | 3 |
| Indie Dark Pop (1) | Dark Pop (1) | 1 |
| Freestyle Rap, UK Garage, Melancholic Pop (1) | Hip Hop, Electronic, Pop (0) | 0 |
| Melodic Drill, Chill House, Piano House (2) | Drill, House, House (1) | 0 |

Nachgestellt: `prioritize_genres(["indie pop"])` liefert `("Indie", [])`. Betroffen ist der Pfad für
externe Tags (MusicBrainz, Last.fm), nicht manuelle Artist-Mappings. Das widerspricht der
Hierarchie-Invariante. Die Mapping-Checks melden davon nur 3 (exakter Alias auf Genre-Namen), die
Teilwort-Fälle nicht. **Nicht behoben** (Verhaltensänderung, eigene Entscheidung).

### B2: Ein Alias ändert keine vorhandenen Tags

22 Alias-Keys stehen heute als Tag in der Bibliothek (322 verschiedene Tracks), allen voran
`Deutschpop` 192, `Alternative R&B` 46, `Elektropop` 43, `Mainstream Pop` 38. Ein Alias wirkt nur auf
künftige Verarbeitung. Für diese Fälle ist die richtige Empfehlung nicht „Alias anlegen“, sondern
„Alias existiert, Tags veraltet“. Das Nachziehen der Tags ist eine Library-Aktion und nicht Teil
des Auftrags.

### B3: Zwei Normalisierungen

`GenreMapper.normalize_genre_name()` (nur exakter Alias, sonst Title Case; genutzt von Library
Health) und `GenreProcessor.normalize_genre_name()` (zusätzlich Teilwort) weichen bei 5 der 106 Tags
ab: `Indie Pop`, `Alternative Rap`, `Deutsch Pop`, `Indie Dark Pop`, `Indie Poprock`.

### B4: Wirkung einer Alias-Entfernung ist oft nicht „unaufgelöst“

Jeden der 452 Aliase einzeln simuliert weggelassen (Processor-Normalisierung):

| Wirkung auf die Schreibweise | Aliase |
|---|---|
| löst auf ein **anderes** Genre der Hierarchie auf | 203 |
| unverändert (Title Case oder Teilwort ergibt dasselbe) | 151 |
| bleibt unaufgelöst | 92 |
| nur Schreibweise ändert sich | 6 |

Beispiele: `german pop` wird dann `Pop` statt `Deutscher Pop`, `pop-rock` wird `Rock`. Die Vorschau
in Phase 3 muss deshalb das **neue** Ergebnis anzeigen. 17 Alias-Keys stehen zugleich im Genre-Filter
(u. a. `rap`, `hip hop`, `pop`, `rock`); dort greift der Filter in `prioritize_genres()` vor dem Alias.

### B5: Zwei Whitelists

| Datei | Geschrieben von | Inhalt |
|---|---|---|
| `data/consistency_whitelist.json` | Control Center (`mapping_check_actions.py`) | 9 Bestätigungen |
| `data/genre_consistency_whitelist.json` | CLI `scripts/check_genre_consistency.py` | 8 Bestätigungen (`routing_hierarchy_conflict`) |

Das Control Center kennt die zweite nicht. Die Empfehlungen sollten sie lesend berücksichtigen
(`alias:partyschlager`, `alias:street rap`; die `override:`-Einträge sind hinfällig).

---

## 3. Abweichungen zwischen Auftrag und Repo-Stand

| Auftrag | Tatsächlich |
|---|---|
| `genre-overrides.yaml` / Genre-Overrides | abgeschafft (2026-12-23); nur `genre_overrides.yaml.blak` |
| Filter kollidieren mit Untergenres (soul, funk, acoustic) | 12 Überschneidungen, alle Wurzel-Genres (gewollt); 0 Untergenres |
| Hierarchie ca. 254 Genres | 258 |
| Beispiel `rap music` → `Hip Hop` | dieser Alias existiert nicht |
| Navidrome-Zugriff vorhanden | nur Subsonic-API; kein DB-Pfad in `config.py` |
| `case_preserve.yaml` als Genre-Quelle | nur Artist-Schreibweisen, kein Genre-Bezug |
| Alias-Endpunkt | Anlegen/Ändern vorhanden, **kein DELETE** (offener Findings-Punkt) |

---

## 4. Verifizierte Quellen und Abhängigkeiten

Navidrome: `/mnt/musik_bilder/Navidrome/data/navidrome.db` (WAL). Genres stehen in
`media_file.tags → $.genre[].value`; die Spalte `media_file.genre` ist leer. Artists:
`media_file.album_artist` / `media_file_artists`. Aggregation über alle Genres: ca. 16 ms.
Unter `/mnt/4tb/Navidrome` und `/mnt/backup` liegen alte Kopien, die nicht verwendet werden dürfen.

| Datei unter `mapping/` | Schema | Liest | Schreibt | Pflege | Wirkung auf Genre |
|---|---|---|---|---|---|
| `artist_genre.yaml` | `ARTIST_GENRE_MAP: {artist: {primary, secondary, description}}` | GenreMapper, Artist-Genres-Übersicht | `services/library_repair/genre.py` (CC, Telegram, CLI), Discogs-Secondary, Learn-Genre-Übernahme | manuell | höchste Priorität |
| `auto_learned_genre.json` | wie oben + `confidence`, `genre_counts`, `locked_primary` | GenreMapper (ab LEARNED), CC Auto Learn | AutoLearnManager, `learn_genre_actions.py`, Revalidierung | auto | nach manuell |
| `genre_aliases.yaml` | `GENRE_ALIASES: {alias: ziel}` | GenreProcessor, GenreMapper, mapping_admin, Checks, Übersicht | `mapping_admin.py` / `mapping_yaml.py` / Restore | manuell | Normalisierung |
| `genre_hierarchy.yaml` | `GENRE_HIERARCHY: {genre: parent\|null}` | GenreProcessor (Priorität), GenreMapper, Checks | `mapping_hierarchy.py` | manuell | Tiefe = Priorität |
| `genre_filters.yaml` | `IGNORE_SECONDARY: [..]` | GenreProcessor, Checks | `mapping_admin.py` + `genre_filter_categories.py` | manuell | verwirft Tags in `prioritize_genres()` |
| `channel_genre.yaml` | `CHANNEL_GENRE_MAP: {kanal: {..}}` | GenreMapper, Checks | `mapping_admin.py` | manuell | Kanal-Fallback |
| `special_channel.yaml` | `SPECIAL_CHANNELS: {kategorie: [kanäle]}` | Pipeline (Pfade, Kanal-Vorrang), Checks | `mapping_admin.py` | manuell | nur indirekt |
| `genre_rules.yaml` | ohne `GENRE_RULES` | lädt 0 Regeln | niemand | — | keine; **nicht verändern** |
| `known_artists.yaml`, `artist_overrides.json`, `case_preserve.yaml`, `auto_learned_artist_aliases.json`, `auto_learned_featured_artists.json`, `discogs_artist_ids.json` | Artist-Identität | Identity Resolver, AutoLearn | Bot und CC | gemischt | keine auf Genre-Namen; für diesen Auftrag **nur lesen** |

`mapping/` ist nicht versioniert (`.gitignore`). Sicherung nur über `data/mapping_backups/<id>/`.

**API:** `/api/v1/admin/mappings/{id}` (GET, `preview`, PUT mit Etag), `…/{id}/entry`, `…/{id}/backups`,
`…/{id}/yaml`, `…/mappings/status`; `/api/v1/admin/mapping-checks/{yaml,json,consistency,all}`,
`…/consistency/{confirm,unconfirm}`, `…/learn-genre*`; `/api/v1/library/artists/genre-mappings` und
`…/{artist}/genre-mapping`. Alle Mapping-Dateien wirken erst nach Bot-Neustart
(`mapping_runtime_state.py`).

---

## 5. Konzept: gemeinsame Genre-Datenbasis

```text
navidrome.db (ro) ──> utils/navidrome_db.py              Aggregation je Genre, gecacht
mapping/*, Whitelists ──> services/genre_analysis.py     reine Funktionen, keine Writes
                                   │
             ┌─────────────────────┼────────────────────┐
        Empfehlungen          Alias-Löschvorschau    Kennzahlen
```

| Punkt | Festlegung |
|---|---|
| DB-Pfad | neue Einstellung `NAVIDROME_DB_PATH` (Umgebungsvariable); fehlt sie, meldet die Analyse „nicht verfügbar“ |
| Zugriff | `mode=ro`, `PRAGMA query_only`, kurzer Timeout; nie `immutable=1` |
| Cache | Signatur aus `mtime`/Größe/Inode von DB, WAL, Mappings, Whitelists (Muster wie `artist_genre_overview._signature`) |
| Normalisierung | `GenreProcessor` je Berechnung neu erzeugen; **nicht** das `GenreMapper`-Singleton (es sieht Änderungen erst nach Neustart) |
| Ort der DB-Klasse | `utils/`: lokaler Dateizugriff ohne Netzwerk (`CLAUDE.md` §4) |

### Ergebnis je Genre

`original`, `normalized` (beide Normalisierungen), `tracks`, `albums`, `artists`, `as_primary`,
`alias`, `hierarchy` (Elternteil, Tiefe), `filtered`, `artist_refs` (manuell/gelernt getrennt),
`channel_refs`, `status`, `flags`, `recommendation`, `confidence`, `reasons`, `sources`,
`side_effects`.

### Status (ein Hauptstatus, erste zutreffende Regel)

| Rang | Status | Regel | Heute (verwendete Genres) |
|---|---|---|---|
| 1 | `CONFLICT` | Hierarchie-Genre wird umgeschrieben; Alias verdeckt Genre; Untergenre im Filter; widersprüchliche Ziele | 5 |
| 2 | `MAPPED` | in der Hierarchie, Normalisierung unverändert | 78 |
| 2 | `MAPPED` + Flag `STALE_TAG` | exakter Alias vorhanden, Tag noch alte Schreibweise | 21 |
| 3 | `POSSIBLE_DUPLICATE` | ohne Zuordnung, gleich nach Entfernen von Leer-/Satzzeichen | 0 |
| 4 | `POSSIBLE_ALIAS` | ohne Zuordnung, Teilwort-Treffer eines Alias | 1 (`Indie Poprock`) |
| 5 | `POSSIBLE_SUBGENRE` | ohne Zuordnung, letztes Wort ist ein Genre der Hierarchie | 0 |
| 6 | `UNMAPPED` | keine Regel trifft | 1 (`Alternative`) |
| — | `UNUSED` | Genre der Hierarchie ohne Track | 175 |

Schreibvarianten unter **abgedeckten** Tags sind ein zusätzliches Flag `VARIANT`: `Hip-Hop`/`Hip Hop`,
`Synth Pop`/`Synthpop`, `Pop-Rock`/`Pop Rock`, `Dance Pop`/`Dance-Pop`,
`Party-Schlager`/`Partyschlager`, `Deutschpop`/`Deutsch Pop`.

### Empfehlung und Konfidenz

Die Konfidenz beschreibt nur die Sicherheit der Regel, nicht die fachliche Richtigkeit.

| Fall | Empfehlung | Konfidenz |
|---|---|---|
| exakter Alias, Tag veraltet | keine Mapping-Änderung, Hinweis „Tags veraltet“ | 1.0 |
| genau ein Genre nach Zeichenbereinigung | Alias anlegen | 0.95 |
| Teilwort-Treffer | Alias anlegen (prüfen) | 0.5 |
| letztes Wort ist Genre | Subgenre anlegen | 0.6 |
| 0 Tracks, Blatt, keine Referenz | Entfernen prüfen | 0.7 |
| Quellen widersprechen sich | jeweilige Empfehlung | −0.3 |
| nichts davon | `MANUAL_REVIEW` | keine |

Nie empfohlen: ein tieferes Genre durch ein flacheres ersetzen; Entfernen mit Kindern, Alias-,
Mapping- oder Kanal-Referenz.

---

## 6. Integrationspunkte

| Funktion | Vorschlag |
|---|---|
| Empfehlungen | neuer Reiter in **Mapping Checks** (`?tab=genres`), Detail im Seitenpanel. Kein neuer Menüpunkt |
| Bestätigen/Ignorieren | `consistency_whitelist.json` über `mapping_check_actions.py`; dafür neue Prüftypen in `CHECK_LABELS`. `add_confirmation` prüft gegen `analyze()`, braucht also den Navidrome-Stand als Eingabe |
| Ändern | Alias über `apply_mapping_update`, Subgenre/Entfernen über `apply_hierarchy_update` (Etag, Backup, atomar) |
| Alias löschen | **Mappings › Genre-Aliase** (`mappings.js`, `mappings_editor.js`); `DELETE /api/v1/admin/mappings/genre-aliases?key=&etag=` in `mapping_admin.py` nach dem Muster von `apply_mapping_update` |
| Löschvorschau | neues Normalisierungsergebnis, betroffene Tracks, Filter-Überschneidung, Referenzen in Artist-/Kanal-Mappings |

Referenzen allein blockieren die Löschung nicht: der Name bleibt in den Mappings stehen und wird nur
nicht mehr normalisiert. Vorschlag: ausdrückliche zweite Bestätigung statt Sperre.

---

## 7. Risiken und offene Entscheidungen

| # | Punkt | Empfehlung |
|---|---|---|
| E1 | B1 (Umschreiben tieferer Genres) beheben? | getrennt, vorher Characterization-Test; nicht in Phase 2–4 mitziehen |
| E2 | Status für veraltete Tags | Flag `STALE_TAG` statt neuem Status |
| E3 | Ort der Empfehlungen | Reiter in Mapping Checks |
| E4 | „Ablehnen“ und „Ignorieren“ | ein Mechanismus (Whitelist); zwei Begriffe ohne Unterschied vermeiden |
| E5 | Navidrome-Quelle | SQLite read-only; die Subsonic-API liefert keine Artists je Genre |

Risiken: Mehrere Tests lesen die echten Mapping-Dateien; das Löschen eines Alias in der UI kann sie
rot werden lassen. `safe_dump` verliert Kommentare (`genre_aliases.yaml` hat derzeit keine).
