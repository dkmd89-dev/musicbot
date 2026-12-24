# MusicBot – Discogs-Integration

**Dokumentstatus:** CURRENT  
**Implementierungsstand:** Artist-ID-Auflösung (Release- und Master-Suche), Genre-Evidenz, automatische und manuelle Secondary-Genres, Control-Center-Verwaltung implementiert  
**Zugehörige Stände:** `5363619` (Grundlage); die Erweiterungen 9.2–9.6 kamen mit PR #415 und sind auf `main`

## 1. Zweck

Discogs wird als zusätzliche externe Quelle zur eindeutigen Identifizierung von Musikkünstlern integriert.

Ziel ist der Aufbau einer persistenten Discogs-Artist-ID-Datenbank. Diese IDs sollen langfristig als eindeutige Grundlage für die Discogs-Metadaten- und Genre-Ermittlung dienen.

Discogs ist eine eigenständige Identitätsdimension.

**Wichtige Trennung:**
- MusicBrainz verwendet eigene MBIDs.
- Discogs verwendet eigene numerische Artist-IDs.
- Discogs-IDs dürfen niemals in MusicBrainz-ID-Felder geschrieben werden.
- Manuelle Genre-Zuordnungen werden durch die Discogs-Identität nicht überschrieben.

## 2. Architektur und Komponenten

### 2.1 DiscogsArtistIdResolver

Datei: `services/metadata/discogs_artist_id_resolver.py`

Verantwortlichkeiten:
- Suche nach passenden Discogs-Releases anhand von Künstler und Tracktitel.
- Auswertung tatsächlicher Track-Credits.
- Unterscheidung zwischen Hauptkünstlern und Featured Artists.
- Überprüfung der gefundenen Discogs-Artist-Profile.
- Entscheidung über confirmed, ambiguous oder unresolved.
- Wiederverwendung bereits verifizierter Artist-IDs.

Der Resolver verwendet aktuell direkt `requests.Session` für die Discogs-HTTP-API.

Ein separater Adapter unter `services/clients/discogs_client.py` existiert derzeit noch nicht.

### 2.2 DiscogsArtistIdStore

Datei: `services/metadata/discogs_artist_id_store.py`

Verantwortlichkeiten:
- Persistente Speicherung der Discogs-Artist-IDs.
- Normalisierung der Künstlernamen.
- Strikte Trennung nach Künstlerrolle.
- Atomare Schreibvorgänge.
- Dateisperren zur Vermeidung konkurrierender Schreibzugriffe.
- Schutz vor dem Überschreiben einer beschädigten JSON-Datenbank.
- Lese- und Verwaltungszugriffe für das Control Center unter derselben Sperre: `read_snapshot()` (Daten + Etag), `get_by_key()`, `delete_entry()` (Etag-geprüft, mit Backup-Callback vor dem Schreiben).

Speicherort:

`mapping/discogs_artist_ids.json`

Die Datenbank wird zur Laufzeit verwaltet und soll nicht von Hand bearbeitet werden. Einzelne Einträge lassen sich im Control Center einsehen und verwerfen (9.6).

### 2.3 EnhancedMetadataProcessor

Datei: `services/metadata/enhanced_metadata_processor.py`

Der Resolver wird unabhängig vom Genre-Mapping aufgerufen.

Bei regulären Downloads werden folgende Informationen übergeben:

- Hauptkünstler (`main`)
- Featured Artists (`featured`)
- Bereinigter Tracktitel

Auch bei Cache-Treffern wird eine Discogs-Auflösung durchgeführt.

### 2.4 Genre-Evidenz und Secondary-Genres

| Datei | Aufgabe |
|---|---|
| `services/metadata/discogs_genre_candidates.py` | Reine Logik: Kandidaten aus der Evidenz wählen (`select_candidates`), neue Secondary-Genres bestimmen (`pick_new_secondary_genres`), Sammelbegriffe (`DISCOGS_UMBRELLA_GENRES`) |
| `services/metadata/discogs_genre_secondary.py` | `DiscogsGenreSecondaryUpdater`: schreibt die automatische Ergänzung (9.4) in `artist_genre.yaml` oder `auto_learned_genre.json` |
| `services/discogs_ids_admin.py` | Verwaltung für das Control Center (9.6): Auflistung, Verwerfen, manuelle Übernahme |

## 3. Ablauf der Artist-ID-Auflösung

```text
Download
   |
   v
EnhancedMetadataProcessor
   |
   v
Artist- und Titelermittlung
   |
   +-------------------------+
   |                         |
   v                         v
Hauptkünstler           Featured Artists
role=main               role=featured
   |                         |
   +------------+------------+
                |
                v
       DiscogsArtistIdResolver
                |
                v
       Suche nach Releases
       mit Künstler + Track
                |
                v
       Release-Details laden
                |
                v
       Track-Credits prüfen
                |
                v
       Artist-Profil prüfen
                |
                v
       Eindeutigkeit bewerten
                |
        +-------+-------+
        |       |       |
        v       v       v
    confirmed ambiguous unresolved
        |
        v
  DiscogsArtistIdStore
```

## 4. Identitätsprüfung

Eine Artist-ID darf nicht allein aufgrund eines ähnlichen Künstlernamens bestätigt werden.

Die Bestätigung basiert auf:

1. Passendem Künstlernamen.
2. Passendem Tracktitel.
3. Tatsächlichem Künstler-Credit im Release.
4. Passender Künstlerrolle.
5. Überprüfung des Discogs-Artist-Profils einschließlich Name und Namensvarianten.

Die Track-Credits sind die entscheidende Evidenz.

### Hauptkünstler

Die Hauptkünstler-Auflösung berücksichtigt die primären Track-Credits.

### Featured Artists

Featured Artists werden separat behandelt.

Berücksichtigt werden:
- explizite Featuring-Verknüpfungen in den Track-Credits;
- `extraartists` mit einer ausdrücklich ausgewiesenen Featuring-Rolle.

Produzenten, Remixer und andere zusätzliche Credits dürfen nicht automatisch als Featured Artists übernommen werden.

Zweitplatzierte Hauptkünstler dürfen ebenfalls nicht ohne entsprechende Featuring-Evidenz als Features klassifiziert werden.

## 5. Suchbegrenzungen und Sicherheit

Aktuelle Grenzen des Resolvers:

| Parameter | Wert |
|---|---:|
| Ergebnisse pro Suchseite | 100 |
| Maximale Suchseiten | 3 |
| Maximale Release-Detailabfragen | 25 |
| Maximale Master je Suche (Master-Weg) | 15 |
| Cooldown für wiederholte `unresolved`-Suchen | 24 h |
| Timeout | 5 / 15 Sekunden |

Eine unvollständige Suche darf nicht automatisch zu einer bestätigten Artist-ID führen. Ist die Release-Suche unvollständig, folgt der Master-Weg (siehe 9.3); nur wenn auch dieser vollständig ist, kann bestätigt werden.

Wenn die Sicherheitsgrenzen eine vollständige Auswertung verhindern, wird `search_incomplete` zurückgegeben.

Bereits gefundene Kandidaten bleiben als Evidenz erhalten, werden aber nicht automatisch bestätigt.

## 6. Status und Speicherung

Mögliche Zustände:

| Status | Bedeutung |
|---|---|
| `confirmed` | Artist-ID eindeutig und durch Track-Credit belegt |
| `ambiguous` | Mehrere mögliche Identitäten |
| `unresolved` | Keine ausreichende Evidenz oder Suche unvollständig |

Nur Einträge mit `status=confirmed` und `evidence_type=track_credit` dürfen als verifizierte Identität wiederverwendet werden.

Bestätigte Hauptkünstler-Einträge enthalten zusätzlich `search_source` (`release` oder `master`) und `genre_evidence` (siehe 9.3). Featured-Einträge enthalten keine Genre-Evidenz.

Die Rollen werden separat gespeichert:

```text
main:ariana grande
featured:ariana grande
```

Dadurch kann eine bestätigte Hauptkünstler-ID nicht versehentlich als Featured-Artist-ID verwendet werden.

## 7. Cache-Verhalten

Bei regulären Downloads werden die ermittelten Haupt- und Featured Artists aus der normalen Artist-Pipeline übernommen.

Bei Cache-Treffern:
- Hauptkünstler und Tracktitel stammen aus dem Metadata-Cache.
- Der aktuelle YouTube-Titel wird erneut geparst.
- Ausschließlich explizite `featuring`-Angaben werden zusätzlich aufgelöst.
- Doppelte Namen und der Hauptkünstler werden herausgefiltert.

Es erfolgt keine unsichere Kollaborationszuordnung im Cache-Pfad.

## 8. Konfiguration und Zugangsdaten

Erforderliche Umgebungsvariablen:

```dotenv
DISCOGS_CONSUMER_KEY=
DISCOGS_CONSUMER_SECRET=
```

Die Zugangsdaten liegen ausschließlich in der lokalen `.env`-Datei.

Beim systemd-Betrieb muss der Dienst die Datei laden:

```ini
EnvironmentFile=/mnt/128ssd/musicbot/.env
```

Die Datei ist mit restriktiven Berechtigungen zu schützen:

```bash
chmod 600 /mnt/128ssd/musicbot/.env
```

Zugangsdaten dürfen niemals in Git eingecheckt oder in Logs ausgegeben werden.

## 9. Aktuelle Grenzen und offene Erweiterungen

Folgende Punkte sind noch nicht umgesetzt:

1. Eigenständiger API-Client unter `services/clients/discogs_client.py`.
2. ~~Protokollierung der Resolver-Ergebnisse~~ — erledigt (siehe 9.2). Offen bleibt nur die Protokollierung einzelner API-Aufrufe.
3. ~~Optimierung der Release-Suche bei Künstlern mit sehr vielen Veröffentlichungen~~ — erledigt (siehe 9.3).
4. Verwendung bestätigter Discogs-Artist-IDs für eine vollständige Discogs-Diskografie-Auswertung (statt Stichprobe aus dem ersten Treffer-Track).
5. ~~Integration der Discogs-Genre-Evidenz~~ — teilweise erledigt: Secondary-Genres werden ergänzt (siehe 9.4). Primary und Genre-Fallback-Kette bleiben unberührt.

6. Der Download wartet auf den Discogs-Aufruf (er läuft per `asyncio.to_thread`, blockiert also nicht den Event-Loop; bei Master-Weg etwa 7 bis 15 s, höchstens 31 API-Aufrufe); eine Auslagerung in einen Hintergrund-Task ist nicht umgesetzt.
7. Auto-Learn-Einträge (`auto_learned_genre.json`) lassen sich im Control Center nicht über die Discogs-Seite bearbeiten (9.6); das geschieht nur automatisch durch den Bot (9.4).

**Wichtig:** Die Integration baut die Artist-ID-Datenbank auf und ergänzt daraus Secondary-Genres (9.4). Die Genre-Ermittlung selbst (Primary, Fallback-Kette) nutzt Discogs nicht.

### 9.1 Live-Beobachtung (2026-12-19)

Download „Ariana Grande – 7 rings": Der Resolver lief (Store wurde geschrieben), im Bot-Log erschien jedoch keine Discogs-Zeile (Punkt 2). Das Ergebnis war `unresolved` / `search_incomplete` mit einem Kandidaten (ID 3310737). Bei Tracks mit sehr vielen Releases greift die Grenze von 25 Release-Details bzw. 3 Suchseiten regelmäßig (Punkt 3).

### 9.2 Logging (2026-12-19)

Der Resolver nutzt `get_module_logger("DiscogsArtistIdResolver")` (Projekt-Konvention); ein von außen übergebener Logger hat weiterhin Vorrang. Log-Zeilen tragen das Präfix `[DISCOGS]`:

| Ereignis | Level |
|---|---|
| Start der Track-Credit-Auflösung | info |
| bestätigte ID aus dem Store wiederverwendet | info |
| Ergebnis `confirmed`, `no_matching_track_credit`, `search_incomplete` | info |
| Ergebnis `ambiguous`, `profile_name_mismatch`, `api_error` | warning |
| `missing_credentials` | warning |

**Secret-Schutz:** `requests` übernimmt die komplette URL (inkl. `key`/`secret` als Query-Parameter) in die Fehlermeldung einer `HTTPError`. Der Resolver maskiert deshalb Zugangsdaten (`_redact`) im Log und im Rückgabefeld `error`. Vor dieser Änderung gelangten Key und Secret bei jedem HTTP-Fehler in Log und Rückgabewert. Regressionstest: `tests/test_discogs_resolver_logging.py`.

### 9.3 Suche bei Künstlern mit vielen Releases (2026-12-19)

**Problem:** Bei Hits liefert die Release-Suche weit mehr als 25 Treffer (z. B. „7 rings": 57, „Side To Side": 99 Pressungen/Compilations). Die Suche war dadurch immer `search_incomplete`, die ID wurde nie bestätigt, und jeder Download wiederholte bis zu 26 API-Aufrufe.

**Master-Weg:** Ist die Release-Suche unvollständig, sucht der Resolver `type=master` mit Artist und Track (typisch 3–4 Master statt 50–100 Releases) und prüft je Master das Haupt-Release (`main_release`). Die Track-Credit-Prüfung und die Profil-Prüfung sind unverändert. Der Master-Weg gilt nur als vollständig, wenn

- mindestens ein Master existiert,
- die Master-Liste auf einer Seite liegt und höchstens `MAX_MASTERS` (15) enthält,
- jeder Master ein Haupt-Release nennt und
- kein API-Fehler auftrat.

Andernfalls (inkl. Fehler) gilt das bisherige Verhalten: Release-Details bis zur Grenze, Ergebnis `search_incomplete`. Mehrdeutigkeit (verschiedene IDs) bleibt `ambiguous`. Aufwand: 1 Suche + 2 Abfragen je Master + Profil, im Live-Test 9 statt ~26 Aufrufen.

**Release-Level-Credit (Evidenz-Erweiterung):** Hat ein Track im Release keine eigenen `artists`, gilt nach Discogs-Konvention das Release-Credit. Das gilt nur für `role=main` und berücksichtigt ein „feat."-`join` im Release-Credit. Featured Artists brauchen weiterhin eine ausdrückliche Featuring-Angabe am Track. Master-Haupt-Releases (Singles) haben fast immer leere Track-`artists`; ohne diese Regel fände der Master-Weg kein Credit.

**Cooldown:** Ein `unresolved`-Eintrag mit Grund `search_incomplete` oder `no_matching_track_credit` wird für denselben (normalisierten) Track und dieselbe Rolle 24 h nicht erneut gesucht. `api_error` unterliegt keinem Cooldown. Ein anderer Track desselben Artists wird sofort neu gesucht.

**Genre-Evidenz (nur Sammlung):** Bei bestätigten Hauptkünstlern speichert der Store `genre_evidence`:

```json
{"source": "release_tags", "release_count": 1, "excluded_compilations": 0,
 "genres": {"Pop": 1}, "styles": {"Trap": 1}}
```

Gezählt werden Genres/Styles der geprüften Releases, auf denen der bestätigte Artist als Hauptkünstler gecreditet ist. Compilations (Format-Beschreibung „Compilation" oder Release-Artist „Various", ID 194) werden nicht gezählt. Master-Tags werden nicht verwendet, Gast-/Feature-Credits liefern keine Evidenz. Die Daten werden **nicht** von der Genre-Pipeline gelesen (Stand dieses Abschnitts; die Secondary-Ergänzung folgte in 9.4; manuelle Mappings haben Vorrang). Ein bestätigter Eintrag wird wiederverwendet und nicht um weitere Tracks ergänzt.

### 9.4 Secondary-Genres aus Discogs-Evidenz (2026-12-19)

Bestätigt Discogs einen Hauptkünstler (`status=confirmed`, `credit_role=main`) und liegt `genre_evidence` vor, ergänzt `DiscogsGenreSecondaryUpdater` (`services/metadata/discogs_genre_secondary.py`) dessen **Secondary-Genres** im bestehenden Mapping. Aufruf im `EnhancedMetadataProcessor` nach jeder Hauptkünstler-Auflösung, auch bei Cache-Treffern; der Aufruf ist idempotent.

| Regel | Verhalten |
|---|---|
| Schwelle | Ein Genre oder Style braucht mindestens 2 Discogs-Releases (`MIN_OBSERVATIONS`). Genres und Styles zählen gleich; steht ein Name in beiden, gilt das Maximum, nicht die Summe. |
| Namen | Unverändert bis auf Leerraum (`tidy_genre_name`). Die Alias-Normalisierung der Genre-Pipeline wird bewusst nicht angewendet, weil sie Styles auf Oberbegriffe abbildet (`Trap`, `Cloud Rap` → `Hip Hop`). |
| Ignorier-Liste | `IGNORE_SECONDARY` (`genre_filters.yaml`) gilt: zu unspezifische Namen (z. B. `Pop`, `Hip Hop`, `Electronic`, `Rock`) werden nicht ergänzt. Geprüft wird der Discogs-Name. |
| Discogs-Sammelbegriffe | `Folk, World, & Country`, `Funk / Soul`, `Stage & Screen`, `Non-Music`, `Children's`, `Brass & Military` sind Top-Level-Kategorien von Discogs und werden nie ergänzt (`DISCOGS_UMBRELLA_GENRES` in `discogs_genre_candidates.py`). Anlass: Vance Joy hätte `Folk, World, & Country` als Secondary erhalten. |
| Nur neue Genres | Nicht ergänzt wird, was als Primary oder Secondary schon steht (ohne Groß-/Kleinschreibung) oder in der Discogs-Historie `discogs_secondary` steht. |
| Begrenzung | Höchstens 3 Ergänzungen je Lauf, höchstens 8 Secondary-Genres insgesamt. Ist die Liste schon voll, wird nichts ergänzt. |
| Nur ergänzen | Primary bleibt unverändert, es werden nie Einträge angelegt oder Genres entfernt. Ohne bestehenden Eintrag passiert nichts. |
| Quelle | Nur `main` mit bestätigter ID. Featured-Artists und `unresolved`/`ambiguous` ändern nichts. |

**Zielreihenfolge:**

1. `artist_genre.yaml` (manuell), falls der Artist dort steht. Das manuelle Mapping hat Vorrang und blockiert Auto-Learn. Geschrieben wird nur über den gemeinsamen Schreibweg (`apply_manual_genre_mapping`: Etag-Prüfung, Backup in `artist-genre`, Datei-Lock, atomar). Ohne Backup-Verzeichnis wird nicht geschrieben. Beschreibungen und Reihenfolge der Einträge bleiben erhalten; bei Einträgen ohne Beschreibung wird „Secondary-Genres ergänzt via Discogs-Genre-Evidenz" gesetzt.
2. Sonst `auto_learned_genre.json`, falls der Artist dort steht (`AutoLearnManager.add_discogs_secondary_sync`, gleiche Locks wie die Beobachtungs-Schreibwege). Jedes ergänzte Genre wird zusätzlich in `discogs_secondary` vermerkt (Historie).
   - Ohne manuelle Override-Liste bleiben die Ergänzungen bei jeder neuen Beobachtung erhalten: `_apply_manual_genre_controls` hängt die Historie an das abgeleitete Secondary an (Dry-Run und Schreibpfad identisch).
   - Mit manueller Override-Secondary-Liste wird das Genre in diese Liste geschrieben. Die Liste bleibt maßgeblich: Entfernt der Nutzer ein Genre, kommt es nicht zurück, weil es in der Historie steht.

**Wirksamkeit:** `artist_genre.yaml` wird vom Bot beim Start gelesen; eine Ergänzung wirkt im laufenden Bot erst nach einem Neustart (siehe `control-center/MAPPINGS.md`, Abschnitt 7). Bereits getaggte Dateien werden nicht neu geschrieben. Die Genre-Evidenz ist eine Stichprobe (bis zu 25 Releases des ersten Treffer-Tracks).

**Ausnahme von der Invariante „Automatisches Lernen ändert keine manuellen Vorgaben":** Diese Funktion darf in `artist_genre.yaml` ausschließlich Secondary-Genres anhängen (siehe oben). Jede Ergänzung ist über das Backup und die Logzeile `[DISCOGS-GENRE]` nachvollziehbar.

Tests: `tests/test_discogs_genre_secondary.py`.

### 9.5 Nachträge (2026-12-19)

| Punkt | Befund | Maßnahme |
|---|---|---|
| Unheilig `search_incomplete` | Live-Probe: „Geboren um zu leben“ hat 12 Master (Singles, Alben, Live-Alben, Best-Ofs); `MAX_MASTERS = 8` ließ die Suche dauerhaft unvollständig. | `MAX_MASTERS = 15` (höchstens 31 Aufrufe). Live: confirmed, ID 120865, 27 Aufrufe. Test `test_twelve_masters_of_a_prolific_artist_are_still_resolved`. |
| Sammelbegriffe | Siehe Tabelle zu 9.4. | Filter in `select_candidates`. |
| MusicBrainz-Timeout 60 s | Live: MusicBrainz antwortet zeitweise mit HTTP 503 (Drosselung, 2 von 6 Anfragen erfolgreich, unabhängig vom User-Agent und vom Suchbegriff). `musicbrainzngs` wiederholt dann bis zu 8-mal mit wachsender Pause (56 s). | `MUSICBRAINZ_MAX_RETRIES = 4`, `MUSICBRAINZ_RETRY_DELAY = 2.0` (höchstens 12 s) über `configure_musicbrainz_retries()`. |

### 9.6 Control Center: Discogs Artist (2026-12-19)

Maintenance › Auto Learn › **Discogs Artist** (`/auto-learn/discogs-artists`) zeigt `discogs_artist_ids.json` und bietet zwei Schreiboperationen. Details und API: `docs/control-center/AUTO_LEARN.md`, Abschnitt 4a.

| Funktion | Verhalten |
|---|---|
| Anzeige | Status (bestätigt/ungeklärt/mehrdeutig), Rolle, Discogs-ID mit Link, Suchweg (Release/Master), Ablehnungsgrund, Genre-Evidenz (Genres/Styles mit Release-Anzahl). Filter nach Status und Rolle, Suche. |
| Eintrag verwerfen | `DELETE /api/v1/admin/auto-learn/discogs-artists`: entfernt genau einen Eintrag (Etag, Backup `discogs-artist-ids`). Der Künstler wird beim nächsten Download neu aufgelöst. |
| Genres als Secondary übernehmen | `POST …/discogs-artists/secondary-genres`: gewählte Evidenz-Chips werden von Hand als Secondary an einen **vorhandenen** Eintrag in `artist_genre.yaml` angehängt (gleicher Schreibweg wie 9.4, Etag des Mapping-Eintrags, Backup `artist-genre`). Es werden nur Genres zugelassen, die in der Evidenz dieses Künstlers stehen; Sammelbegriffe sind ausgeschlossen. Anders als die automatische Ergänzung (9.4) gilt hier **nicht** die Ignorier-Liste und nicht die 2-Releases-Schwelle: Die Auswahl trifft der Nutzer. Ohne Mapping-Eintrag wird keiner angelegt. |

Der Store bietet dafür `read_snapshot()`, `get_by_key()` und `delete_entry()` unter derselben Prozess-Sperre wie der Bot. Rohdaten der Discogs-Antworten werden nicht ausgeliefert.

Tests: `tests/test_discogs_ids_admin_service.py`, `tests/test_control_center_auto_learn_api.py`, `tests/test_control_center_auto_learn_ui.py`.

## 10. Tests

Zugehörige Tests:

- `tests/test_discogs_artist_id_store.py`
- `tests/test_discogs_artist_id_resolver.py`
- `tests/test_discogs_cache_feature_resolution.py`
- `tests/test_discogs_resolver_logging.py`
- `tests/test_discogs_master_search.py`
- `tests/test_discogs_genre_secondary.py`
- `tests/test_discogs_ids_admin_service.py`
- Control Center: `tests/test_control_center_auto_learn_api.py`, `tests/test_control_center_auto_learn_ui.py`

Testumfang (Stand 2026-12-19; bei dieser Dokumentationsprüfung nicht ausgeführt, nur die Anzahl der Testfunktionen nachgezählt):

| Testbereich | Ergebnis |
|---|---:|
| Store | 5 bestanden |
| Resolver | 14 bestanden |
| Cache-Integration | 3 bestanden |
| Logging / Secret-Schutz | 6 bestanden |
| Master-Weg (inkl. 12 Master), Release-Level-Credit, Genre-Evidenz, Cooldown | 16 bestanden |
| Secondary-Genres aus Discogs-Evidenz (inkl. Sammelbegriffe, Log-Zeilen) | 32 bestanden |
| Control-Center-Verwaltung (Service) | 23 bestanden |
| Gesamt Discogs | 99 bestanden |
| Control-Center-Auto-Learn (API + UI-Vertrag, enthält Discogs-Seite) | 98 bestanden |

## 11. Verbindliche Entwicklungsregeln

Bei allen zukünftigen Änderungen an der Discogs-Integration gilt:

- MusicBrainz und Discogs bleiben unabhängige Identitätssysteme.
- Hauptkünstler und Featured Artists bleiben strikt getrennt.
- Keine automatische Bestätigung mehrdeutiger Treffer.
- Keine Bestätigung allein durch Namensähnlichkeit.
- Unvollständige Suchergebnisse dürfen keine bestätigte Identität erzeugen.
- Manuelle Genre-Mappings haben weiterhin Vorrang.
- Bestehende Download-, Cache- und MusicBrainz-Abläufe dürfen nicht unbeabsichtigt verändert werden.
- Änderungen müssen durch gezielte Regressionstests abgesichert werden.
- Die Dokumentation ist bei jeder relevanten Architektur- oder Verhaltensänderung nachzuführen.

## Zugehörige Dokumentationen

[Genre-System](../GENRE_SYSTEM.md) · [Music Pipeline](../MUSIC_PIPELINE.md) · [Auto Learn](../control-center/AUTO_LEARN.md) · [Index](../INDEX.md)
