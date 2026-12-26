# MusicBot — Genre-System

Das Genre-System bestimmt für jeden Track ein primäres und bis zu fünf
sekundäre Genres (die Discogs-Ergänzung, Abschnitt 3.2, kann einen Mapping-Eintrag
auf bis zu acht erweitern), aus mehreren Quellen mit fester Priorität, und lernt
dabei selbstständig aus wiederkehrenden Beobachtungen dazu. Dieses
Dokument beschreibt Datenfluss, Dateien und bekannte Grenzen — das
tatsächliche Verhalten steht in den referenzierten Tests, nicht hier in
Prosa dupliziert (CLAUDE.md Abschnitt 6/7).

---

## 1. Zweck

Drei zusammenwirkende Komponenten unter `services/metadata/`:

- **`genre_processor.py::GenreProcessor`** — die eigentliche
  Fallback-Kette (Abschnitt 2), rein synchron außer den externen
  API-Aufrufen.
- **`auto_learn.py::AutoLearnManager`** — beobachtet Downloads und
  schreibt zunehmend vertrauenswürdige Genre-/Artist-Zuordnungen in die
  Auto-Learn-Dateien (Abschnitt 3/4).
- **`utils/genre_map.py::GenreMapper`** — lädt und mergt alle
  Mapping-Dateien (manuell + auto-gelernt) zu einer einzigen
  `artist_map`/`channel_map`, gegen die `GenreProcessor` nachschlägt.

## 2. Architektur/Datenfluss

Fallback-Reihenfolge in `GenreProcessor.determine_genre_with_fallbacks()`. Der
erste Schritt mit Ergebnis gewinnt:

```text
Track (artist_name, track_metadata, channel_name, feat_artists)
    ↓
1. Exakten Artist-Eintrag nachschlagen (manuell oder gelernt)
    ↓
2. MusicBrainz abfragen (immer, sofern ein Such-Titel vorliegt) → Genre und IDs
    ↓
3. Manueller Eintrag      artist_genre.yaml          source="artist_exact_manual"
4. Gelernter Eintrag      auto_learned_genre.json    source="artist_exact_learned"
5. MusicBrainz-Genre
6. Exakter Kanal-Treffer  channel_genre.yaml         source="channel_exact"
7. Lokale Fallbacks       GenreMapper.determine_genre() (Roh-Genre, Artist, Kanal)
8. Last.fm                Tags → prioritize_genres()
9. Feature-Artist-Inferenz aus bekannten Genres der Feature-Artists
```

MusicBrainz-IDs aus Schritt 2 werden an das Ergebnis jeder Stufe angehängt. Gibt
es nur IDs und kein Genre (auch nicht aus 6–9), wird das ID-Ergebnis
zurückgegeben. Manuelle und gelernte Einträge setzen `auto_learn_disabled=True`.
Ein MusicBrainz-Genre geht also den Kanal- und den lokalen Fallbacks **vor**.

**Last.fm-Status (Stand 2026-12-19):** Die Last.fm-API beantwortet `artist.getTopTags`,
`track.getTopTags` und `artist.getInfo` mit HTTP 403 „Pro Required“ (Fehler 33), solange der
Key-Eigentümer kein Pro-Abo hat (live geprüft). Der Last.fm-Schritt (8) liefert deshalb keine Tags. Der
`LastFMClient` meldet das einmal als Warnung, fragt danach 24 Stunden lang nicht mehr an
(`PRO_BLOCK_SECONDS`, prozessweit, Neustart prüft neu) und liefert unverändert leere Tags; die
Quellen bleiben MusicBrainz, Discogs und die Mappings. Die öffentlichen Tag-Seiten von last.fm
sind mit einer JavaScript-Bot-Prüfung („Client Challenge“) geschützt. Ein Browser-Scraping wurde
bewusst nicht gebaut (Nutzungsbedingungen, Umgehung des Schutzes). Tests: `tests/test_lastfm_pro_block.py`.

**MusicBrainz-Genres nach Stimmen:** Abgefragt werden der Reihe nach kuratierte
Artist-Genres, Artist-Tags, Release-Gruppen-Genres und Release-Gruppen-Tags; die erste
verwertbare Quelle gewinnt. `prioritize_by_votes()` wählt daraus das Genre mit den meisten
Stimmen, bei Gleichstand das tiefere in der Hierarchie. Nebengenres brauchen mindestens
20 % der Stimmen des Hauptgenres. `musicbrainzngs` verwirft die kuratierten Genres; der
eigene Parser `parse_with_genres()` im MusicBrainz-Client ergänzt sie.

**Ähnliche Artist-Namen** (Schritt 7) übernehmen ein Genre nur bei Tippfehlern: ab
6 Zeichen und 90 % Übereinstimmung des ganzen Namens. Aus Gast-Artists oder dem Kanal
abgeleitete Genres stehen in der Datei, werden aber nicht für den Artist gelernt.

`prioritize_genres()` gilt für Quellen ohne Stimmenzahl. Es verarbeitet eine
Tag-Liste zu `(primary, secondary[:5])`:
Tags werden normalisiert, gegen `GENRE_PRIORITY` (aus
`genre_hierarchy.yaml` berechnet) gewichtet, und nur Tags mit einem
tatsächlichen Treffer in der Hierarchie fließen ins Ergebnis ein — ein
unbekanntes Last.fm-Tag wird stillschweigend übergangen, nicht als
Fehler behandelt.

`normalize_genre_name()` löst einen Tag in dieser Reihenfolge auf; die
erste zutreffende Regel gilt:

1. exakter Alias aus `genre_aliases.yaml`
2. eigenes Genre in `genre_hierarchy.yaml`: bleibt erhalten (`Indie Pop`
   wird nicht zu `Indie`), in der Schreibweise der Datei (`NDW`, `UK Drill`)
3. längster Alias, der als ganzes Wort vorkommt (`some hip hop music` →
   `Hip Hop`)
4. sonst nur Großschreibung

## 3. Mapping-Dateien im Überblick

| Datei | Format | Pflege | Gelesen von | Geschrieben von |
|---|---|---|---|---|
| `artist_genre.yaml` | YAML | manuell | `GenreMapper` | Control Center (Genre-Mapping je Artist), Telegram/CLI („Mapping speichern“) über `save_manual_genre_mapping()`; Discogs-Ergänzung von Secondary; Learn-Genre-Übernahme (nur Neuanlage) |
| `channel_genre.yaml` | YAML | manuell | `GenreMapper` | Control Center (Mapping-Administration) |
| `genre_hierarchy.yaml` | YAML | manuell | `GenreProcessor` (`GENRE_PRIORITY`), `GenreMapper` | Control Center (Mapping-Administration, Baum-Editor, zeilenweise) |
| `genre_aliases.yaml` | YAML | manuell | `GenreProcessor` (`normalize_genre_name()`) | Control Center (Mapping-Administration) |
| `genre_filters.yaml` | YAML | manuell | `GenreProcessor` (`IGNORE_SECONDARY`) | Control Center (Mapping-Administration) |
| `genre_rules.yaml` | YAML | **Runtime-tot** (kein Root-Key `GENRE_RULES`, `GenreMapper.rules == []`) | `GenreMapper` (lädt nichts) | — (bewusst nicht bearbeitbar, siehe §3.2) |
| `known_artists.yaml` | YAML | Hybrid: auto (bestätigte Identität) + manuell | `ArtistIdentityResolver`, `AutoLearnManager` | `AutoLearnManager`, Control Center (Artist-Identität › known_artists) |
| `artist_overrides.json` | JSON | manuell | `ArtistNormalizer`, `ArtistIdentityResolver` | Control Center (Artist-Identität › artist_overrides) |
| `case_preserve.yaml` | YAML | Hybrid: manuell + Bot-Ergänzung | `ArtistNormalizer` | `ArtistNormalizer`, Control Center (Artist-Identität › case_preserve) |
| `auto_learned_genre.json` | **JSON** | auto | `GenreMapper` (Merge in `artist_map`) | `AutoLearnManager` |
| `auto_learned_artist_aliases.json` | **JSON** | auto | `ArtistNormalizer` | `AutoLearnManager`, `ArtistNormalizer` |
| `learning_candidates.json` | **JSON** | auto | `AutoLearnManager`, `ArtistNormalizer` (unbestätigte Aliase, Artists, Schreibweisen; ohne Wirkung) | `utils/learning_candidates.py` |
| `auto_learned_featured_artists.json` | **JSON** | auto | `AutoLearnManager` (nur intern) | `AutoLearnManager` |

**Endgültige Genre-Architektur (Stand 2026-12-23):** `genre_overrides.yaml`
wurde bewusst abgeschafft; es existiert keine eigene Genre-Override-Schicht
mehr (weder in `GenreMapper` noch in der Mapping-Administration oder der
Control-Center-API). Die früher dort gepflegten Einträge stehen in
`genre_aliases.yaml` und `genre_hierarchy.yaml`; eine übrig gebliebene Datei
wird nicht mehr gelesen.

| Datei | Aufgabe |
|---|---|
| `genre_aliases.yaml` | Schreibweisen und Synonyme normalisieren |
| `genre_hierarchy.yaml` | Subgenres den übergeordneten Genres zuordnen |
| `genre_filters.yaml` | Genre-Filterregeln (`IGNORE_SECONDARY`) |
| `artist_overrides.json` | Künstlerbezogene Overrides (Namens-Normalisierung), weiterhin aktiv |

Die drei JSON-Dateien wurden in ARCH-022 von YAML migriert — sie werden
nie von Hand editiert, YAML brachte dort keinen Vorteil (siehe
`docs/FINDINGS_INDEX.md`, ARCH-022-Eintrag). Alle übrigen
Mapping-Dateien bleiben bewusst YAML.

`auto_learned_artist_aliases.json` und `auto_learned_featured_artists.json`
waren bis ARCH-022 eine einzige Datei (`auto_learned_artists.yaml`) mit
zwei Top-Level-Keys — inzwischen physisch getrennt, da beide Namespaces
komplett unabhängig sind (`ArtistNormalizer` liest nur den
`auto_learned`-Key, nie `featured_artists`).

## 3.1 Mapping-Administration im Control Center

`channel_genre.yaml`, `genre_aliases.yaml`,
`genre_filters.yaml` und `special_channel.yaml` sind im Control Center
bearbeitbar (ADMIN, `/api/v1/admin/mappings/{mapping_id}`, Service
`services/mapping_admin.py`). Jede Änderung läuft über Vorschau → Etag-geprüftes
Speichern; der Client übergibt nur eine `mapping_id` aus einer Allowlist, nie
einen Dateipfad. Der laufende Bot lädt die Dateien beim Start — die API meldet
deshalb `bot_reload_required`.

**Kommentarverlust:** Das Speichern schreibt die Datei über `yaml.safe_dump`
neu, Kommentarzeilen gehen dabei verloren (die API meldet das als
`comment_warning`). Ausnahme `genre_filters.yaml`: Kommentare bleiben erhalten
(siehe unten). **Vor jedem Schreiben wird die bisherige Datei unverändert
(mit Kommentaren) als Version unter `<DATA_DIR>/mapping_backups/<mapping_id>/`
abgelegt (letzte 20 je Mapping); ein Restore schreibt eine Version unverändert
zurück, ist Etag-geschützt und legt selbst wieder eine Version an.**

**Kategorien der Genre-Filter:** Die Kommentar-Überschriften der Form `# 1. Name`
gliedern die Liste. `services/genre_filter_categories.py` liest sie und schreibt die
Datei so zurück, dass Überschriften und übrige Kommentare erhalten bleiben; die Werte
stehen danach nach Kategorie geordnet (ohne Kategorie zuerst). Für den Bot bleibt
`IGNORE_SECONDARY` eine flache Liste. Kategorien werden nur im YAML-Editor angelegt
oder umbenannt. `comment_warning` erscheint nur noch, wenn die Datei nicht als
Block-Liste unter dem Root-Key aufgebaut ist.

**YAML-Editor (Rohtext, für Fortgeschrittene):** Knopf „YAML“ je Mapping-Typ. Der Text
wird unverändert geschrieben, **Kommentare bleiben erhalten**. Der Server prüft vorher
streng: ein Dokument, keine Anker/Aliase (Alias-Bombe), keine Tags (kein `!!python/…`),
keine Merge-Keys, keine doppelten Keys, Tiefe ≤ 6, ≤ 512 KB, keine Steuerzeichen; genau
der Root-Key der Datei und keine weiteren Top-Level-Keys; Keys und Werte müssen Text
sein (`5`, `yes`, `2020` sind in YAML Zahl/Bool und werden abgelehnt); danach greifen
dieselben fachlichen Regeln wie im normalen Editor. Etag ist der Datei-Hash, vor dem
Schreiben entsteht eine Version.

**Gespeichert ≠ angewendet:** Der Bot lädt die Mapping-Dateien beim Start und hat
keinen Reload-Pfad. Er meldet deshalb im Laufzeit-Snapshot
(`bot_runtime_snapshot.json`, Abschnitt `mapping_files`) die beim Start gesehenen
SHA-256 der fünf bearbeitbaren Dateien; `GET /api/v1/admin/mappings/status`
vergleicht sie mit dem aktuellen Datei-Stand. Zustände: `applied` (gleicher
Inhalt), `pending_restart` (gespeichert, Neustart nötig), `unknown` (kein
Snapshot oder älterer Bot ohne Abschnitt), `unavailable` (Datei fehlt). Läuft der
Bot nicht (veralteter Snapshot), zeigt die UI „Bot läuft nicht“ statt eines
grünen „Angewendet“. Stellt ein Restore dieselben Bytes wie beim Botstart
wieder her, gilt die Datei wieder als angewendet. `special_channel.yaml` wird
von Teilen der Prüfung je Aufruf neu gelesen; der Bot-Start ist der einzige
garantierte Zeitpunkt. Deshalb stehen die Regeln, die bisher nur in Kommentaren
standen, hier:

| Datei | Regel (früher nur als YAML-Kommentar) |
|---|---|
| `special_channel.yaml` | Die **Reihenfolge der Kategorien ist die Priorität**: Podcast → Compilations → Playlist. Steht ein Kanalname in mehreren Kategorien, gewinnt die frühere. Kategorien, die nur in `Config.SPECIAL_CHANNELS` stehen, kommen danach. Ziel-Pfade: Podcast `PODCAST_DIR/<Kanal>/<Episodentitel>.m4a`, Compilations `library/Compilations/<Kanal>/<Künstler> - <Titel>.m4a`, Playlist `library/Playlist/<Name>/<Künstler> - <Titel>.m4a` (nur, wenn der Name in keiner anderen Kategorie steht). Die Runtime merged die YAML weiterhin mit `Config.SPECIAL_CHANNELS`; die Administration verwaltet nur die YAML-Quelle. |
| `genre_aliases.yaml` | Keys werden zur Laufzeit lowercased (`GenreProcessor`, `GenreMapper`); Groß-/Kleinschreibung des Keys ist damit ohne Wirkung, die des Zielwerts (`canonical`) bleibt erhalten. |
| `genre_filters.yaml` | Liste `IGNORE_SECONDARY`: Tags werden mit `lower().strip()` gegen die Liste geprüft, Einträge müssen also kleingeschrieben sein. Ein Filter gilt nur für **Sekundär**-Genres; erkennbare Genres wie `pop`/`rock`/`indie` dienen als Notnagel, wenn sonst nur Nicht-Genre-Tags übrig bleiben. Die Gruppierung der Datei (Übergenres, Länder, Künstler-Beschreibungen, Zeitangaben, Produktion, Stimmung, Plattform, Nicht-Genre-Tags, Künstlernamen, MusicBrainz/Last.fm-Tags) bilden die Kategorien im Control Center; der Bot liest eine flache Liste. |


**Genre-Analyse und Alias-Entfernung (2026-12-24):** `services/genre_analysis.py` bewertet die Navidrome-Genre-Tags gegen die Mappings (nur lesend, deterministisch), `services/genre_resolution.py` löst Namen mit der unveränderten Produktionslogik aus dem aktuellen Dateistand auf, `services/genre_alias_removal.py` entfernt einzelne Aliase mit Vorschau, `services/genre_solutions.py` beschreibt je Befund die Lösungen, `services/genre_merge.py` führt ein Genre mit seinem Alias-Ziel zusammen, `services/genre_decisions.py` leitet daraus die empfohlene Option des Entscheidungsdialogs ab, `services/genre_candidates.py` sucht ähnlich benannte Genres (reiner Namensvergleich, nicht Teil der Laufzeit). Bedienung, Statuswerte und Schutzkonzept: [Mappings](control-center/MAPPINGS.md), Abschnitte 2.5 und 2.6.

### 3.2 Genre-Hierarchie und Genre-Regeln (M6/M7)

**`genre_hierarchy.yaml` (M6, `genre-hierarchy`).** Flache Map `Kind: Eltern|null` unter `GENRE_HIERARCHY`.
Die Tiefe im Baum ist die Genre-Priorität (`GENRE_PRIORITY`): ein Parent-Wechsel verschiebt die Priorität des
ganzen Unterbaums. Der Eltern-Name muss exakt (Groß-/Kleinschreibung) einem Key entsprechen.
Das Control Center verwaltet den Baum als Ganzes (`services/mapping_hierarchy.py`, `GET/POST preview/PUT`
mit Etag unter `/api/v1/admin/mappings/genre-hierarchy`): Der Client sendet den Endzustand, geprüft wird der Endbaum
(unbekannter Parent, Selbstbezug, Zyklus, doppelte/ungültige Namen, leere Hierarchie → 422, Datei unverändert).
Ein Genre mit Unterelementen lässt sich nicht entfernen (Kinder hätten sonst einen unbekannten Parent). Die Vorschau zeigt
hinzugefügt/entfernt/verschoben, die betroffenen Unterelemente und die Prioritätsänderung (Tiefe alt → neu).
Geschrieben wird **zeilenweise**: nur betroffene Zeilen ändern sich, Kommentare und Reihenfolge bleiben; ein Rundlauf-Check
verhindert jedes Schreiben, das nicht exakt dem Zielbaum entspricht. Kein Umbenennen (Aliase/Artist-Mappings verweisen
auf die Namen), kein YAML-Rohtext-Editor für diese Datei. Backup/Restore und Runtime-Status („gespeichert“ vs. „angewendet“)
gelten wie bei den anderen Typen; der Bot lädt die Datei nur beim Start (Neustart nötig).

`Afro-Hip` (Eltern-Genre `Afro`) ist gewollt: Der Alias `afro trap` zeigt darauf (Entscheidung 2026-12-25, HIER-1).

**`genre_rules.yaml` (M7, Entscheidung: kein Editor).** Die Datei enthält `keyword_rules`, `artist_rules`, `title_rules`,
der Loader erwartet aber `GENRE_RULES: [{pattern, replacement}]` — die Regel-Engine ist Runtime-tot.
`keyword_rules` ist nur teilweise durch `genre_aliases.yaml` abgedeckt (9 von 13 Keywords mit gleichem Ziel; `deutschpop`,
`german pop`, `neue deutsche welle` haben andere Ziele, `german rock` fehlt) und hat eine andere Semantik (Keyword-Enthaltensein);
`artist_rules` ist nach `artist_genre.yaml` migriert; `title_rules` ist bewusst nicht aktiv (Einzelwort-Titel wie „liebe“ → Pop
wären fehleranfällig). Eine Aktivierung wäre eine Fach-/Architekturänderung (Priorität, Übersteuerung bestehender Quellen)
und kein UI-Fix. Charakterisiert in `tests/test_genre_rules_characterization.py`.

**Discogs-Ergänzung (Secondary):** Bestätigt Discogs einen Hauptkünstler, werden Genres/Styles, die Discogs mindestens 2× taggt, als Secondary in den bestehenden Eintrag aufgenommen (`artist_genre.yaml` vorrangig, sonst `auto_learned_genre.json` mit dem Zusatzfeld `discogs_secondary`). Primary und Fallback-Kette bleiben unverändert. Details: `DISCOGS_INTEGRATION.md`, Abschnitt 9.4.

## 4. Auto-Learn-Konfidenz-Stufen

Eine einzige, für Genre- **und** Feature-Artist-Beobachtungen
gemeinsam genutzte Funktion (`services/metadata/auto_learn.py::_confidence_tier()`):

```text
1 Beobachtung                        → OBSERVED
_LEARNED_THRESHOLD (2) .. <4         → LEARNED
_CONFIRMED_THRESHOLD (4)+            → CONFIRMED
```

`GenreMapper` merged beim Laden nur Einträge ab `LEARNED` in die aktive
`artist_map` (`utils/genre_map.py`, "AUTOLEARN-GENRE-TRUST") —
eine einzelne `OBSERVED`-Beobachtung beeinflusst noch keine künftige
Genre-Bestimmung. Primary/Secondary werden — solange kein Lock aktiv ist
(4.a) — bei jeder neuen Beobachtung per Mehrheitsvotum über die letzten
10 Beobachtungen neu abgeleitet (`_aggregate_genre_observations()`,
`auto_learn.py`) — explizit **kein** "last value wins".

Channel-Alias-Learning (`auto_learned_artist_aliases.json`) hat dagegen
**kein** Konfidenzkonzept: ein Alias wird beim ersten Mal geschrieben
und danach nie erneut bewertet.

### 4.a Lock-in-Mechanismus (seit 2026-09-03)

Reines Mehrheitsvotum über nur die letzten 10 Beobachtungen berechnet
`primary` bei *jeder* neuen Beobachtung neu — bei Artists mit vielen
Tracks und wechselnden Last.fm-Tags (Live-Fund: „Toobrokeforfiji") führt
das nie zu einem stabilen, artist-weiten Genre-Mapping. Zusätzlich zum
Mehrheitsvotum gilt seit dieser Phase eine Lock-in-Regel
(`_compute_genre_lock_decision()`/`_derive_genre_primary_secondary()`,
`services/metadata/auto_learn.py`):

```text
Vorlock-Phase (kein Genre hat 3 Beobachtungen erreicht):
    Verhalten unveraendert - reines Mehrheitsvotum wie oben.

Lock aktiv (ein Genre erreicht _GENRE_LOCK_THRESHOLD=3 Beobachtungen):
    primary bleibt dauerhaft dieser Wert, unabhaengig von neuen,
    abweichenden Beobachtungen.

Overturn (Herausforderer erreicht/uebersteigt
_GENRE_LOCK_OVERTURN_MULTIPLIER=3 mal die LIVE Beobachtungszahl des
aktuell gelockten Werts):
    Lock wechselt auf den Herausforderer.
```

Ein durch den Lock abgelehnter/überstimmter Wert erscheint **explizit**
in `secondary` (nicht nur implizit über das neue, ungedeckelte
`genre_counts`-Feld) — Nutzerentscheidung, damit der abgelehnte Wert
sichtbar bleibt statt zu verschwinden.

Zwei neue, additive Felder je Auto-Learn-Genre-Eintrag:

| Feld | Kappung | Zweck |
|---|---|---|
| `observation_log` | letzte 10 (`_MAX_OBSERVATION_LOG`) | Rohhistorie für das Mehrheitsvotum in der Vorlock-Phase |
| `genre_counts` | **ungekappt** | vollständige Beobachtungszahl je Genre — bleibt auch dann korrekt, wenn `observation_log` die auslösende Beobachtung längst herausgekappt hat |

Beispiel (Deutschrap/Pop, aus dem Pflicht-Testpaar): 3x „Deutschrap"
(Lock), danach 8x „Pop" — `observation_log` (Cap 10) enthält davon nur
noch 2x „Deutschrap" + 8x „Pop", `genre_counts` zeigt trotzdem korrekt
`{"Deutschrap": 3, "Pop": 8}`. Da 8 < 3×3=9, bleibt „Deutschrap"
gelockt; erst eine 9. „Pop"-Beobachtung überholt.

`_parse_genre_mappings()` (`utils/genre_map.py`) liest weiterhin nur
`primary`/`secondary`/`description` — `locked_primary`/`genre_counts`
sind für bestehende Konsumenten transparent, keine Breaking Change.

## 5. Bekannte Schutzmechanismen

| Mechanismus | Zweck | Verifizierender Test |
|---|---|---|
| Manuelles Mapping hat immer Vorrang | `artist_genre.yaml`-Eintrag blockiert Auto-Learn dauerhaft | `tests/test_auto_learn_genre_confidence_audit.py::TestManualMappingAddedAfterGenreAutoLearn` |
| `_is_artist_known()`-Gate | verhindert Neu-Lernen für bereits bekannte Artists | `tests/test_auto_learn_featured_artists_and_genre_aggregation.py` |
| Feature-Artist erbt nie ein Genre | verhindert falsche Genre-Übertragung von Primary auf Feature | `tests/test_auto_learn_genre_confidence_audit.py::TestNoahRegression` |
| Mehrheitsvotum statt "last value wins" | ein einzelner Ausreißer überschreibt nicht sofort | `tests/test_auto_learn_genre_confidence_audit.py::TestControlledObservationAggregation` |
| `OBSERVED` wird nicht aktiv genutzt | ein einzelner Last.fm-Treffer verfälscht nicht sofort dauerhaft | `tests/test_auto_learn_genre_confidence_audit.py::TestConfidenceTransitionControlled::test_only_learned_and_above_is_used_for_resolution` |
| Atomares Schreiben (tmp+replace) | keine korrupte Datei bei Absturz mitten im Schreiben | `tests/test_auto_learn_invariant_fix.py::TestAtomicWrite`, `tests/test_artist_normalizer.py::TestSaveAutoLearnedEntryAtomicWrite` |
| Namespace-Trennung (ARCH-022) | Channel-Alias- und Feature-Artist-Schreibpfade beeinflussen sich nie gegenseitig | `tests/test_auto_learn_featured_artists_and_genre_aggregation.py::TestAutoLearnedArtistsNamespaceSeparation` |
| Lock-in ab 3 Beobachtungen (4.a) | ein einzelnes Genre bleibt artist-weit stabil statt bei jeder Beobachtung neu bewertet zu werden | `tests/test_auto_learn_genre_lock_in.py` |
| Genre-Learning unabhängig vom Namens-Override | `artist_overrides.json` (Artist-**Namens**-Normalisierung) blockiert seit 2026-09-03 nicht mehr das Genre-Lernen — beide Mechanismen sind unabhängig | `tests/test_auto_learn_genre_learning_independent_of_name_override.py` |

## 6. Revalidierung von CONFIRMED-Einträgen

**Nutzer-Entscheidung (ARCH-022):** kein automatisches Revalidieren im
Download-Pfad. Sobald ein Genre-Eintrag `LEARNED` wird, überspringt
der gelernte Eintrag in der Fallback-Kette (Abschnitt 2) Last.fm für
diesen Artist endgültig — auch wenn Last.fm inzwischen mehr/andere
Tags liefern würde. Live verifiziert am Artist „Toobrokeforfiji": 8
reale Last.fm-Tags, aus denen der heutige `prioritize_genres()`-Code
bereits `secondary=[Hip Hop]` ableiten würde, wurden nie übernommen,
weil der Eintrag bereits `LEARNED`/`CONFIRMED` war.

Charakterisiert (bewusst nicht gefixt, siehe Abschnitt 7) in
`tests/test_genre_processor_revalidation_gap.py`. Wer einen konkreten
Artist neu bewerten lassen möchte, hat zwei gezielte, beide weiterhin
rein Opt-in/manuell ausgelöste Optionen — die ARCH-022-Entscheidung
(kein automatisches Revalidieren im Download-Pfad) bleibt in beiden
Fällen unangetastet:

- ~~`scripts/reprocess_artist_metadata.py` (siehe
  `docs/archive/METADATA_REPROCESSING.md`) — volle Metadaten-Neuverarbeitung
  eines Artists (nicht nur Genre)~~ **entfernt (CC-LIB-FINAL,
  2026-09-27)** — hätte manuell gesetzte Genre-/Artist-/Titel-/Album-Tags
  überschreiben können.
- **Controlled Genre Revalidation** (Library Genre Management v2, Chat-
  Charakterisierung 2026-09-15, siehe `docs/library/LIBRARY_REPAIR.md` §14.3) —
  gezielt NUR für Genre, mit eigenem Dry-Run/Preview/Confirm/Execute und
  optionaler Telegram-Integration (`libmaint:gr:*`):
  `services/library_repair/genre_revalidation.py::run_genre_revalidation()`
  fragt Last.fm erneut ab und wendet die **identische, unveränderte**
  `_compute_genre_lock_decision()`-Overturn-Regel (Abschnitt 4.a: ein
  Challenger überstimmt einen Lock nur bei `challenger_count >= 3 ×
  locked_count`) über `auto_learn.preview_genre_learning()` an — keine
  eigene, parallele Entscheidungslogik. Manuelle Mappings
  (`artist_genre.yaml`) sind dabei absolut geschützt: ein Treffer dort
  blockiert jede weitere Aktion, bevor Last.fm überhaupt befragt wird.
  Läuft als Subprozess (`scripts/revalidate_genre.py`), nicht in-process
  (Singleton-Risiko, siehe `docs/library/LIBRARY_REPAIR.md` §14.3).

## 7. Bekannte Grenzen

Aus dem Docstring von `_confidence_tier()`
(`services/metadata/auto_learn.py`, "WICHTIGE EINSCHRÄNKUNG"):
Confidence-Gating schützt nur vor einer *einzelnen* fehlerhaften
Beobachtung — nicht davor, dass eine externe Quelle *konsistent*
denselben falschen Wert liefert (z. B. bei einer Namenskollision mit
einem gleichnamigen, anderen Künstler). Für einen echten
Identitätsabgleich wäre ein MusicBrainz-ID-basierter Vergleich nötig —
nicht Teil dieser Implementierung.

**Migrations-Backfill-Lücke (4.a):** ein Alt-Eintrag, der vor Einführung
des Lock-in geschrieben wurde, hat kein `genre_counts`-Feld —
`_derive_genre_primary_secondary()` rekonstruiert es beim ersten
Zugriff danach aus `observation_log[:-1]` (bis zu 9 der ursprünglich
tatsächlich beobachteten Werte, da `observation_log` bereits vorher auf
10 gekappt war). Bei einem Alt-Artist mit mehr als 10 echten historischen
Beobachtungen ist dieser Backfill unvollständig — die davor gekappten
Beobachtungen sind nicht mehr rekonstruierbar. Bewusst kein rückwirkender
Neuaufbau aus `observation_log`-Historie älterer Backups.

`observations`/`confidence` (Konfidenz-Stufen, Abschnitt 4) basieren
weiterhin auf der Länge des gekappten `observation_log`, nicht auf
`sum(genre_counts.values())` — ein Artist mit lange gelocktem Genre und
vielen Beobachtungen zeigt also weiterhin höchstens `CONFIRMED`, nicht
eine noch höhere, an die tatsächliche (ggf. weit über 10 liegende)
Gesamtzahl gekoppelte Stufe. Bewusst nicht umgestellt — außerhalb des
Scopes dieser Phase.

**`GenreMapper.reload()` ignoriert das konfigurierte `mapping_dir` der
Instanz (entdeckt bei der Implementierung von Library Genre Management
v2, siehe `docs/FINDINGS_INDEX.md`):** `reload()`
(`utils/genre_map.py`) ruft intern `self._find_mapping_dir("mapping")`
mit einem hartkodierten String statt dem tatsächlich bei der Konstruktion
übergebenen `mapping_dir` — ein `reload()`-Aufruf auf einer mit einem
abweichenden `mapping_dir` konstruierten Instanz kann dadurch
unbemerkt Daten aus einem völlig anderen Verzeichnis nachladen. Im
Produktionsbetrieb (ein einziges, konstantes `mapping/`-Verzeichnis über
die gesamte Prozesslaufzeit) folgenlos; bei isolierten Tests mit
abweichendem `mapping_dir` kann `reload()` versehentlich echte
Produktionsdaten laden. Bewusst nicht gefixt (außerhalb des Scopes
dieser Phase) — `genre_revalidation.py::_build_dependencies()` ruft
`reload()` deshalb bewusst nicht auf.

## 8. Testverfahren

Relevante Testdateien (echte Produktionsklassen, keine Nachbauten —
CLAUDE.md Abschnitt 7):

- `tests/test_genre_hierarchy_precedence.py` — Vorrang der Hierarchie vor
  Teilwort-Aliasen, auch gegen die echten Mapping-Dateien.
- `tests/test_genre_processor.py` — `normalize_genre_name()`,
  `prioritize_genres()`, die volle Fallback-Kette (Schritte 1–5
  einzeln, inkl. Cap-Verhalten mit echten und ausschließlich unbekannten
  Tags).
- `tests/test_genre_processor_revalidation_gap.py` — der in Abschnitt 6
  beschriebene, bewusst beibehaltene Revalidierungs-Bug.
- `tests/test_auto_learn.py`, `tests/test_auto_learn_genre_confidence_audit.py`,
  `tests/test_auto_learn_featured_artists_and_genre_aggregation.py`,
  `tests/test_auto_learn_invariant_fix.py` — Konfidenz-Eskalation,
  Mehrheitsvotum, NOAH-Regression, Concurrency/Atomarität,
  Namespace-Trennung.
- `tests/test_auto_learn_genre_lock_in.py` — Lock-in-Regel (4.a):
  isolierte Lock-Entscheidung inkl. Grenzfälle, Pflicht-Testpaar für die
  `observation_log`-Kappung, Legacy-Backfill, Dry-Run/Live-Konsistenz.
- `tests/test_auto_learn_genre_learning_independent_of_name_override.py` —
  beweist (Pre-Fix-Diskriminierung), dass ein Artist-Namens-Override
  allein das Genre-Lernen nicht mehr blockiert.
- `tests/test_artist_normalizer.py::TestSaveAutoLearnedEntryAtomicWrite` —
  atomares Schreiben in `auto_learned_artist_aliases.json`.
- `tests/test_artist_overrides_orphan_cleanup.py`,
  `tests/test_artist_overrides_makko_case_preserve.py`,
  `tests/test_artist_overrides_miksu_macloud_duo.py`,
  `tests/test_artist_overrides_t_low_case_preserve.py` —
  Daten-Integritätstests gegen die echte `mapping/artist_overrides.json`
  (Whitelist-Bereinigung + gezielt geschützte Normalisierungs-Fixes).
- `tests/test_mapping_yaml_integrity.py` — Duplicate-Key-Schutz für
  *alle* `mapping/*.yaml`- und `mapping/*.json`-Dateien, format-agnostisch.

```bash
python3 -m pytest tests/test_genre_processor*.py tests/test_auto_learn*.py tests/test_artist_normalizer.py tests/test_artist_overrides*.py tests/test_mapping_yaml_integrity.py -q
```

## 9. Migrationshistorie

**ARCH-022** (2026-09-03): Charakterisierung des Revalidierungs-Bugs
(Abschnitt 6), Namespace-Trennung von `auto_learned_artists.yaml` in
zwei Dateien, atomarer Schreibfix in `ArtistNormalizer`, YAML→JSON-
Migration der drei Auto-Learn-Dateien, Reset der fehlerhaften/
unvollständigen Bestandsdaten (32 Genre-Einträge, 16 Artist-Aliase —
alle Migrations-Artefakte aus der Zeit vor Einführung des
Konfidenz-Gatings, siehe `docs/FINDINGS_INDEX.md`). Auslöser: Live-Fund
beim Artist „Toobrokeforfiji" (Last.fm liefert heute mehr Tags als der
alte, eingefrorene Bestandseintrag je hatte).

**Genre-Lock-in + Override-Entkopplung** (2026-09-03, Folgephase zu
ARCH-022): Auslöser — derselbe Live-Fund bei „Toobrokeforfiji" zeigte
zwei zusätzliche, unabhängige Probleme: (1) reines Mehrheitsvotum
berechnet `primary` bei *jeder* Beobachtung neu, führt bei vielen Tracks
nie zu einem stabilen artist-weiten Mapping — behoben durch die
Lock-in-Regel (4.a). (2) `learn_genre()` blockierte das Schreiben
vollständig für jeden in `mapping/artist_overrides.json` gelisteten
Artist (Artist-**Namens**-Normalisierung, kein Genre-Bezug) — verifiziert
betraf das 78 von 174 Override-Artists ohne manuelles Genre. Der
Override-Block wurde entfernt (Genre-Learning und Namens-Normalisierung
sind jetzt unabhängig); der separate Feature-Artist-Override-Check
(`_is_artist_known()`/`_compute_featured_artist_decision()`) blieb
unverändert. Zusätzlich wurde `artist_overrides.json` von 174 auf 19
Einträge bereinigt (Whitelist: 12 aktuelle Library-Artists + Werte, die
von den bestehenden Daten-Integritätstests
`test_artist_overrides_t_low_case_preserve.py`/
`test_artist_overrides_miksu_macloud_duo.py` geschützt sind — nicht
strikt auf den Library-Stand reduziert, um bereits live bestätigte
Normalisierungs-Fixes nicht zu verlieren). Siehe
`tests/test_auto_learn_genre_lock_in.py`,
`tests/test_auto_learn_genre_learning_independent_of_name_override.py`,
`tests/test_artist_overrides_orphan_cleanup.py`.

## Zugehörige Dokumentationen

[Music Pipeline](MUSIC_PIPELINE.md) · [Discogs](music-pipeline/DISCOGS_INTEGRATION.md) · [Mappings im Control Center](control-center/MAPPINGS.md) · [Auto Learn](control-center/AUTO_LEARN.md) · [Index](INDEX.md)
