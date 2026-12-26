# MusicBot – Auto Learn im Control Center

[Hauptdokumentation](../CONTROL_CENTER.md) · [API-Referenz](API_REFERENCE.md) · [Index](../INDEX.md)

**Betroffene Komponenten:** `control_center/routers/auto_learn.py`, `services/auto_learn_admin.py`,
`services/learn_genre_actions.py`, `services/metadata/auto_learn.py`, `static/pages/auto_learn_*.js`

Auto Learn ist der **Verwaltungs- und Korrekturbereich** für die drei automatisch erlernten Mapping-Dateien.
Mapping Checks bleibt der **Prüfbereich** (Syntax, Konsistenz) und wird nicht mit Auto Learn zusammengelegt.

## 1. Navigation

```text
Maintenance
├── Health
├── Genre-Verwaltung    /mappings, /artist-genres
├── Artist-Identität    /artist-identity/{artist-overrides,known-artists,case-preserve}
├── Auto Learn
│   ├── Übersicht        /auto-learn/overview
│   ├── Learn Genre      /auto-learn/learn-genre
│   ├── Featured Artists /auto-learn/featured-artists
│   ├── Artist Aliases   /auto-learn/artist-aliases
│   └── Discogs Artist   /auto-learn/discogs-artists
└── Mapping Checks      /mapping-checks?tab={yaml,json,consistency}
```

`/auto-learn` leitet auf Learn Genre weiter. Eine Template-Datei (`auto_learn.html`) rendert alle
Unterseiten; jede lädt ihr eigenes Modul. Die Sidebar zeigt je Bereich einen Eintrag,
die Unterseiten sind Reiter im Seitenkopf.

Alle fünf Listen (`mapping_list.js`) sind Prüflisten wie die Konsistenzprüfung: Suche („/“ springt hinein),
Filterknöpfe mit Anzahl, einklappbare Gruppen nach Dringlichkeit, Sortierung und wählbare Seitengröße (25/50/100).

| Unterseite | Gruppen (oben zuerst) | Sortierung | Nächster Schritt |
|---|---|---|---|
| Übersicht | Konflikt offen, Zu prüfen, Gelernt, Abgeschlossen (eingeklappt) | Artist, Beobachtungen | offener Konflikt, sonst meistbeobachteter OBSERVED-Eintrag |
| Learn Genre | Zu prüfen, Gelernt | Artist, Beobachtungen | meistbeobachteter OBSERVED-Eintrag |
| Featured Artists | Zu prüfen, Gelernt, Abgeschlossen (eingeklappt) | Artist, Beobachtungen | meistbeobachteter OBSERVED-Eintrag |
| Artist Aliases | Mit Hinweis, Ohne Hinweis | Alias, Ziel | erster Alias mit Hinweis |
| Discogs Artist | Mehrdeutig, Ungeklärt, Bestätigt (eingeklappt) | Artist, Zuletzt geprüft | – (nichts zu entscheiden) |

Learn Genre und Featured Artists öffnen mit dem Filter „Zu prüfen“; „Alle“ zeigt den ganzen Bestand. Eingeklappte
Gruppen öffnen sich bei Suche und Filter. Bearbeitet, verworfen und gelöscht wird im Seitenpanel. Die Panels von
Learn Genre, Featured Artists, Artist Aliases und Discogs Artist zeigen unter „Verwendung“ die wirksame
Artist-Zuordnung und die Fundstellen in den Artist-Mappings (`GET …/mapping-checks/artist-profile`, nur lesend).
Die Featured-Artist- und die Discogs-Datei gehören nicht zu diesen Fundstellen.

**Übersicht** (`auto_learn_overview.js`, nur lesend): alle gelernten Genres einschließlich CONFIRMED,
Filter nach Lernstufe und die festen Schwellenwerte. Die Spalte „Manuell“ zeigt Abweichungen vom
manuellen Primary-Genre („Konflikt offen“, „Abweichung“ bei OBSERVED, „Übersteuert“ nach Bestätigung);
der Filter „Konflikt offen“ sammelt die unentschiedenen Fälle. Bearbeiten und Löschen laufen über die
Artist-Details ([Mappings](MAPPINGS.md), 3.10). Einen Learn-Genre-Eintrag löschen: auch im
Bearbeiten-Panel von Learn Genre, mit Pflicht-Begründung ([Mappings](MAPPINGS.md), 3.9).

Hat ein Artist einen offenen Befund (Konflikt, verwaister Eintrag, auffälliger Featured Artist), bietet die Zeile in
Übersicht, Learn Genre und Featured Artists „Entscheiden“ mit dem gemeinsamen Entscheidungsdialog
([Mappings](MAPPINGS.md), 2.4).

## 2. Dateien und Zuständigkeiten

| Unterseite | Datei | Service | API |
|---|---|---|---|
| Learn Genre | `auto_learned_genre.json` | `learn_genre_actions.py` | `/api/v1/admin/mapping-checks/learn-genre…` (unverändert) |
| Featured Artists | `auto_learned_featured_artists.json` | `auto_learn_admin.py` | `/api/v1/admin/auto-learn/featured-artists` |
| Artist Aliases | `auto_learned_artist_aliases.json` | `auto_learn_admin.py` | `/api/v1/admin/auto-learn/artist-aliases` |
| Discogs Artist | `discogs_artist_ids.json` | `discogs_ids_admin.py` (über `DiscogsArtistIdStore`) | `/api/v1/admin/auto-learn/discogs-artists` |

Die drei Dateien bleiben getrennt und werden nie zusammengeführt. Nach `artist_genre.yaml` gelangt nur
etwas durch eine ausdrückliche Aktion: „Übernehmen“ bei Learn Genre (neuer Eintrag, siehe
[Mappings](MAPPINGS.md), 3.8) oder die Secondary-Übernahme bei Discogs Artist (4a).

### Schemas (aus den echten Dateien)

- **Learn Genre:** `{"ARTIST_GENRE_MAP": {Artist: {confidence, primary, secondary, genre_counts, observations, observation_log, …}}}`
- **Featured Artists:** `{"featured_artists": {Name: {canonical, role, status, observations, primary_artists[], sources[], last_observed_track}}}`;
  Status `OBSERVED` / `LEARNED` / `CONFIRMED`, abgeleitet aus der Beobachtungszahl (1 / 2–3 / ≥4).
- **Artist Aliases:** `{"auto_learned": {RawName: Canonical}}` (flach, ohne Status).

## 3. Featured Artists

Wie bei Learn Genre werden `OBSERVED` und `LEARNED` bearbeitet; `CONFIRMED` wird angezeigt, aber nicht verändert (bei Learn Genre lässt es sich löschen). Jedes Löschen verlangt eine Begründung und steht im [Änderungsprotokoll](MAPPINGS.md), 2.8.

| Aktion | Wirkung |
|---|---|
| Speichern | Name (`canonical`, inkl. Umbenennen mit Kollisionsprüfung) und `primary_artists` (max. 10) ändern. Beobachtungen, Status und Quellen bleiben. |
| Als gelernt (OBSERVED → LEARNED) | setzt `status` und `manual_confidence_floor` = `LEARNED` (plus `manual_confidence` mit `updated_at`/`updated_by`). Es werden keine Beobachtungen erfunden. Die Pipeline stuft den Status danach nicht unter den Floor zurück. |
| Verwerfen | entfernt den Eintrag; bei erneutem Auftreten beginnt die Pipeline wieder bei OBSERVED. |

Featured Artists werden nur beobachtet. Außer den Mapping Checks liest sie kein Laufzeitpfad. Die
Konsistenzprüfung `featured_artists_status` meldet manuell hochgestufte Einträge (Floor gleich Status) nicht.

## 4. Artist Aliases

Anlegen, Ziel ändern, Löschen. Das Backend lehnt ab:

- Alias gleich Ziel (`self_alias`; der Resolver ignoriert solche Einträge ohnehin),
- Alias-Ketten (Ziel ist selbst ein Alias, oder der Alias ist Ziel eines anderen),
- doppelte Aliase (case-insensitiv),
- Namen, für die eine manuelle Zuordnung existiert (`artist_overrides.json`, `known_artists.yaml`) — sie hat Vorrang und wird nie überschrieben.

Bestehende Auffälligkeiten werden als Warnung angezeigt. Die manuellen Dateien werden nur gelesen.

Der Bot trägt einen Alias erst ein, wenn zwei verschiedene Songs ihn belegen. Bis dahin steht er in
`mapping/learning_candidates.json`; diese Kandidaten zeigt die Oberfläche nicht an.

**Wichtig:** Aliase wirken zur Laufzeit auf die Artist-Erkennung (Resolver, Tier 3). Sie werden beim
Bot-Start geladen, Änderungen gelten also erst **nach einem Bot-Neustart**. Die Oberfläche weist darauf hin
(Neustart-Banner, siehe [Mappings](MAPPINGS.md)).

## 4a. Discogs Artist

Zeigt `discogs_artist_ids.json` (vom `DiscogsArtistIdResolver` befüllt, siehe `docs/music-pipeline/DISCOGS_INTEGRATION.md`):
Status (bestätigt, ungeklärt, mehrdeutig), Rolle (Main/Featured), Discogs-ID mit Link, Suchweg (Release/Master),
Ablehnungsgrund und die Genre-Evidenz (Genres/Styles mit Release-Anzahl). Filter nach Status und Rolle, Suche nach Namen.

- **Schreiboperation auf der Discogs-Datei:** Eintrag verwerfen (`DELETE …/discogs-artists?key=…&expected_etag=…`). Der Künstler wird
  beim nächsten Download neu aufgelöst; ungeklärte Einträge würden sonst 24 Stunden Cooldown abwarten.
- Gelesen und geschrieben wird über `DiscogsArtistIdStore` (dieselbe Sperre und dasselbe Format wie im Bot);
  Backup unter `…/discogs-artist-ids/`. Rohdaten der Discogs-Antworten (`evidence`, `candidates`) werden nicht ausgeliefert.
- Der Schlüssel (`main:<name>` / `featured:<name>`) läuft als Query-Parameter, nicht im Pfad.
- **Genres manuell als Secondary übernehmen:** Bei bestätigten Main-Künstlern sind die Evidenz-Chips im Seitenpanel anklickbar, wenn der
  Artist einen Eintrag in `artist_genre.yaml` hat (`POST …/discogs-artists/secondary-genres`, Body `key`, `genres`,
  `expected_etag` = `manual.etag` aus der Auflistung). Grün markierte Chips stehen schon im Mapping; Discogs-Sammelbegriffe
  (`Folk, World, & Country`, `Funk / Soul` …) sind nicht wählbar. Geschrieben wird über `apply_manual_genre_mapping`
  (Etag, Sperre, Backup `…/artist-genre/`): nur Secondary wird angehängt, Primary und Beschreibung bleiben, es wird nie ein
  neuer Eintrag angelegt. Es sind nur Genres zulässig, die in der Evidenz dieses Künstlers stehen (serverseitig geprüft).
  Wirkt im Bot erst nach einem Neustart (Control Center und Bot sind getrennte Prozesse).
- Anzeige und Verwerfen wirken nicht auf `artist_genre.yaml` oder `auto_learned_genre.json`; die automatische Ergänzung von Secondary-Genres macht der Bot
  beim Download (`DISCOGS_INTEGRATION.md`, 9.4).

## 5. Schutzmechanismen

- **Rechte:** ADMIN auf jedem Endpunkt, schreibende Aufrufe zusätzlich Same-Origin.
- **Etag:** SHA-256 der Rohbytes, `409 AUTO_LEARN_CONFLICT` bei Änderung seit dem Laden; ungültiges Format → `422`.
- **Lock:** `utils.file_lock.cross_process_lock` plus Thread-Lock. Die Pipeline-Writer für Aliase und Featured Artists
  halten denselben Lock (`AutoLearnManager._write_alias_sync`, `_write_featured_observation_sync`), damit Bot und
  Control Center keine Beobachtung gegenseitig überschreiben.
- **Backup:** vor jedem Schreiben nach `<DATA_DIR>/mapping_backups/auto-learned-featured-artists/` bzw.
  `…/auto-learned-artist-aliases/` (`mapping_backups.snapshot`, letzte 20). Schlägt das Backup fehl, wird nichts geschrieben
  (`500 AUTO_LEARN_WRITE_FAILED`). Learn Genre behält sein bisheriges Backup unter `mapping/backups/`.
- **Atomar:** `utils.atomic_file.atomic_write_text` (tmp, fsync, replace).
- **Namen als Query-Parameter** (`?name=`), da Artist-Namen `/` enthalten können.
- **Unveränderte Dateien:** `artist_genre.yaml`, `artist_overrides.json`, `known_artists.yaml`, `special_channel.yaml`
  werden von den Featured-Artist- und Alias-Funktionen (`auto_learn_admin.py`) nie geschrieben (Tests prüfen den Hash); für `artist_genre.yaml` gelten die beiden Ausnahmen aus Abschnitt 2. Die manuelle Pflege von `artist_overrides.json`, `known_artists.yaml` und `case_preserve.yaml` liegt unter Artist-Identität (`docs/control-center/MAPPINGS.md`, Abschnitt 12).

## 6. Tests

`test_auto_learn_admin_service.py`, `test_control_center_auto_learn_api.py`, `test_control_center_auto_learn_ui.py`,
`test_auto_learn_manual_floor_and_locks.py`, `test_discogs_ids_admin_service.py`, `test_discogs_artist_id_store.py`; Verhalten der Seiten
(Entwurf, ETag, Konflikt, Bestätigung): `test_control_center_mapping_list_pages.py`.

## Berechtigungen und Fehlerverhalten
Alle Routen: ADMIN.

- `400 AUTO_LEARN_…_INVALID`: ungültige Eingabe.
- `404 AUTO_LEARN_NOT_FOUND`: Eintrag nicht vorhanden.
- `409 AUTO_LEARN_CONFLICT`: Daten wurden inzwischen geändert.
- `500 AUTO_LEARN_WRITE_FAILED`: Schreiben fehlgeschlagen.

Allgemeines Verhalten bei `401`/`403` und Netzwerkfehlern:
[Control Center](../CONTROL_CENTER.md#fehlerverhalten).
