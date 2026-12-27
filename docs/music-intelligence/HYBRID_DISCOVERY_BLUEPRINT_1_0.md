# Hybrid Discovery — Blueprint 1.0

[Music Intelligence](../MUSIC_INTELLIGENCE.md) · [Discovery 2.0](DISCOVERY_2_0.md) · [Index](../INDEX.md)

**Status:** abgeschlossen, H1 bis H6 umgesetzt (2026-12-27).
**Geprüfter Stand:** MusicBot `main` `c25ec61`, AudioMuse-AI 3.8.3 (Quellcode der laufenden Installation).

Kennzeichnung der Aussagen:

| Zeichen | Bedeutung |
|---|---|
| **[Code]** | im Quellcode gelesen |
| **[Messung]** | am 2026-12-27 nur lesend an der echten Library gemessen (1.409 Titel) |
| **[Annahme]** | Startwert oder Schätzung, in der genannten Phase zu prüfen |

## 1. Executive Summary

Hybrid Discovery ergänzt die „Ähnlichen Titel“ auf Discover um den Klang. MusicBot vergleicht bisher Genre, Tempo
und Künstler. AudioMuse-AI vergleicht die Aufnahmen selbst und findet damit auch Titel ohne gemeinsames Genre.

| Entscheidung | Kurzfassung |
|---|---|
| Einstieg | Der vorhandene Endpunkt `similar-tracks` bekommt den Parameter `strategy`. Ohne ihn bleibt alles wie heute. |
| Zusammenführung | Über Ränge (RRF), nie über Rohwerte |
| Radius Similarity | Liefert eine Reihenfolge, kein Relevanzsignal. Eigener Modus, nicht Teil von RRF. |
| Hoheit | Angezeigt wird nur, was im Katalog von MusicBot steht. Ausschlüsse und Playlists bleiben bei MusicBot. |
| Ausfall | Ohne AudioMuse kommt die lokale Liste, als solche gekennzeichnet |
| Umfang | Ein Client, zwei neue Service-Module, additive Schemafelder. Keine neue Datenbank, keine neue Abhängigkeit. |

**Drei Befunde, die den Entwurf prägen:**

1. **Der API-Token von AudioMuse hat immer Admin-Rechte** und es gibt nur einen **[Code]**. Empfohlen ist deshalb ein
   eigenes AudioMuse-Benutzerkonto mit der Rolle `user` (Abschnitt 5.2).
2. **Mit `k = 60` gewinnt fast jede Übereinstimmung**, und die klanglich nächsten Titel rutschen nach hinten. Seit
   2026-12-27 gilt deshalb `k = 20` (Abschnitte 6.4 und 6.6).
3. **Die Radius-Antwort enthält keine Übergangsabstände**, nur den Abstand zum Ausgangstitel **[Code]**. Fällt ein Titel
   heraus, kann MusicBot den Klangübergang an dieser Stelle nicht neu berechnen (Abschnitt 7.2).

## 2. Ist-Architektur

### 2.1 Vorhandene Bausteine

| Baustein | Heute | Rolle in Hybrid Discovery |
|---|---|---|
| `services/music_intelligence/catalog.py` | alle Titel aus Navidrome, 120 s zwischengespeichert | maßgeblicher Bestand, unverändert |
| `services/music_intelligence/track_picks.py` | `similar_tracks()`: 60 % Genre, 25 % Tempo, 15 % Künstler | Quelle A, Rangliste wird zugänglich gemacht |
| `services/music_intelligence/discovery.py` | Künstlerprofile, Ähnlichkeit, `Dismissed` | unverändert |
| `services/music_intelligence/play_matching.py` | `PlayMatcher`, `song_name()` | Zuordnung der Kandidaten, Versionen, Dubletten |
| `services/music_intelligence/discovery_state.py` | Status und Verlauf je Nutzer | Ausschlüsse und Verlauf, unverändert |
| `control_center/routers/music_intelligence.py` | `GET /similar-tracks` | bekommt `strategy` |
| `control_center/schemas/music_intelligence.py` | `SimilarTracksResponse`, `TrackSuggestion` | additive Felder |
| `discover_player.js` | lädt und zeigt ähnliche Titel im Detailpanel, Player | bekommt die Auswahl der Strategie |
| `discover_selection.js`, `smart_playlists.js` | Auswahl, Vorschau, Speichern | unverändert |

### 2.2 Verhalten der lokalen Empfehlung

- Voraussetzung ist ein gemeinsames, nicht sehr verbreitetes Genre oder ein gemeinsamer Künstler **[Code]**.
- Abgelehntes und Titel mit ein oder zwei Sternen entfallen **[Code]**.
- Höchstens zwei Titel je Künstler, jedes Stück einmal, höchstens 30 Treffer je Anfrage **[Code]**.
- Aus dem Discovery-Verlauf wirkt nur „Nicht interessiert“. Angesehenes und Entdecktes wird angezeigt, ändert die
  Reihenfolge aber nicht **[Code]**.
- Die Gewichte 60/25/15 gelten nur hier. „Für dich“ rechnet anders (45/25/20/10) und ist nicht Teil dieses Vorhabens.

### 2.3 Messwerte der lokalen Seite [Messung]

| Messwert | Ergebnis |
|---|---|
| Katalog laden (ohne Zwischenspeicher) | 0,45 s |
| `similar_tracks()` je Titel | 45 bis 60 ms |
| Treffer bei Limit 30 (40 zufällige Titel) | im Median 30, mindestens 3 |
| Treffer bei Limit 100 | im Median 63: Die Grenze von zwei Titeln je Künstler kürzt die Liste |
| Titel mit mehreren Künstlern | 422 |
| Stücke mit mehreren Versionen | 12 |
| Gleicher Künstler und Titel in mehreren Dateien | 1 |

Die lokale Liste ist also schon ausgedünnt, wenn sie ankommt. Für die Zusammenführung braucht es die Rangliste **vor**
dieser Auswahl (Abschnitt 6.2).

### 2.4 Hinweis zu H0

Das H0-Audit liegt nicht im Repository. Der Bestand wurde deshalb für dieses Dokument erneut am Code geprüft.

## 3. Zielarchitektur

```text
control_center/routers/music_intelligence.py      nur Aufruf und Antwort
        │
        ├── strategy fehlt / local ──► track_picks.similar_tracks()            wie heute
        │
        └── similarity | flow | hybrid
                 │
                 ├── services/music_intelligence/track_picks.py   lokale Rangliste (Quelle A)
                 ├── services/music_intelligence/audio_similarity.py   NEU
                 │        Ausfallpause, Zuordnung zum Katalog
                 │        └── services/clients/audiomuse_client.py     NEU
                 │                 nur HTTP: Anmeldung, Abruf, Prüfung der Antwort
                 └── services/music_intelligence/hybrid.py             NEU
                          rein: Ausschlüsse, RRF, Vielfalt, Reihenfolge
```

| Modul | Verantwortung | Ausdrücklich nicht |
|---|---|---|
| `audiomuse_client.py` | HTTP, Anmeldung, Zeitgrenzen, Validierung | Katalog, Ränge, Nutzer |
| `audio_similarity.py` | Ausfallpause, Matching-Status | Gewichtung, Nutzerdaten |
| `similar_strategies.py` | Strategie ausführen, Rückfall, Gründe und Herkunft | HTTP, Rechenregeln |
| `hybrid.py` | rechnen, ohne I/O und ohne Uhrzeit | Netzwerk, Dateien |
| Router | Parameter prüfen, Daten laden, Antwort | Fachlogik |

`services/clients/audiomuse_client.py` entspricht der Konvention für Netzwerkadapter (`CLAUDE.md` §4 und §17).

### Trennung der Modi

| Modus | Auswahl | Reihenfolge | Künstlergrenze |
|---|---|---|---|
| `local` (Standard) | lokale Regeln | lokaler Wert | 2, wie heute |
| `similarity` | RRF aus lokal und AudioMuse Standard | RRF | keine zusätzliche |
| `flow` | Radius-Lauf | Lauf mit kleiner Anpassung (Abschnitt 7) | macht AudioMuse, danach Prüfung auf direkte Wiederholung |
| `hybrid` | RRF aus lokal und AudioMuse Standard | RRF nach Künstlerauswahl, Flow-Schritt vorbereitet und aus | 2 |

`similarity` und `hybrid` unterscheiden sich in Version 1.0 nur durch die Künstlergrenze. Ob das zwei Einträge in der
Oberfläche rechtfertigt, hat die Messung in H6 entschieden (O-4: alle Arten bleiben).

## 4. Datenfluss

```text
Browser: GET /similar-tracks?track=<ID>&limit=30&strategy=hybrid
   │
   ▼
Router ── Rolle USER prüfen, Katalog, Verlauf, Merkliste laden
   │
   ├─► Quelle A: lokale Rangliste (höchstens 100)
   │
   ├─► Quelle B: AudioMuse (radius_similarity=false, n=100) ─► prüfen
   │
   ▼
Zuordnung zum Katalog:  exact | matched | ambiguous | unmatched
   │                                   └────────────┴──► nur gezählt, nie angezeigt
   ▼
Ausschlüsse: Ausgangstitel und seine Versionen, „Nicht interessiert“, schlechte Bewertung
   ▼
Dubletten je Quelle entfernen ─► Ränge neu zählen ─► RRF ─► Künstlergrenze ─► limit
   ▼
Antwort mit Herkunft, wahren Gründen und Zustand der Quellen
```

Nutzerbezogenes (Ablehnungen, Bewertungen, Plays) wird bei jeder Anfrage frisch angewendet. Eine Ablehnung gilt sofort.

## 5. AudioMuse-Integration

### 5.1 Vertrag von `GET /api/similar_tracks` [Code, 3.8.3]

| Parameter | Verhalten | MusicBot sendet |
|---|---|---|
| `item_id` | ID des Medienservers; AudioMuse übersetzt sie selbst in seine interne ID und zurück | Navidrome-ID |
| `n` | Standard 50, keine Obergrenze im Endpunkt | 100 (Standard), 60 (Radius) |
| `radius_similarity` | **fehlt der Parameter, gilt die Servereinstellung, ab Werk `true`**; im API-Kommentar von AudioMuse nicht beschrieben | immer ausdrücklich |
| `eliminate_duplicates` | begrenzt Titel je Künstler (ab Werk an, höchstens 3) | `false` für Standard, `true` für Radius |
| `mood_similarity` | filtert nach Stimmung, ab Werk aus | `false` |
| `title` und `artist` | Alternative zur ID | nicht verwendet |

Alle Schalter werden gesendet, damit eine Änderung in AudioMuse das Ergebnis nicht unbemerkt verschiebt.

**Antwort:** ein JSON-Array. Verwendet werden `item_id`, `title`, `author`, `album`, `distance`. Weitere Felder
(`mood_vector`, `other_features`, `top_genre`, `top_mood`, `album_artist`) werden verworfen. Eine Dauer fehlt.

**Weitere Eigenschaften:**

- `distance` ist in beiden Modi der Abstand zum Ausgangstitel, ab Werk Kosinus-Abstand. Kleiner heißt ähnlicher.
- Titel mit gleichem Namen und Künstler sowie fast identische Aufnahmen filtert AudioMuse schon selbst.
- Ergebnisse hält AudioMuse 300 s vor.
- Es läuft mit einem Prozess und vier Threads. MusicBot fragt deshalb nie mit mehr als zwei Anfragen zugleich.
- Ist die ID-Übersetzung gestört, können interne IDs (`fp_…`) in der Antwort stehen. Sie finden im Katalog keine
  Entsprechung und werden dann über den Namen zugeordnet oder verworfen.

| Antwort | Bedeutung | Reaktion |
|---|---|---|
| 200, Array | Treffer | verwenden |
| 401 | nicht angemeldet oder Sitzung abgelaufen | einmal neu anmelden, dann Rückfall |
| 403 | Rolle reicht nicht | Rückfall, Konfigurationsfehler protokollieren |
| 404 | Titel nicht im Index oder keine Treffer | Rückfall `not_analyzed`, keine Störung |
| 400 | Anfrage ungültig | Rückfall, Programmfehler protokollieren |
| 5xx | Index leer, Datenbank- oder Suchfehler | Rückfall, Ausfallpause |
| 3xx | Einrichtung oder Anmeldeseite | nie folgen, als Fehler werten |

Ohne Anmeldung antwortet `/api/health` mit 200 und `/api/similar_tracks` mit 401 **[Messung]**.

**Messung am echten AudioMuse** (2026-12-27, vom Betreiber ausgeführt, 50 zufällige Titel, Konto mit Rolle `user`):

| Messwert | Ergebnis |
|---|---|
| Anmeldung und Abfrage mit Rolle `user` | funktionieren |
| Ausgangstitel analysiert | 44 von 50; laut Betreiber zu diesem Zeitpunkt rund 1.200 von 1.409, ein Durchlauf für den Rest war gestartet |
| Gelieferte IDs im Katalog | 1.112 von 1.120 (99,3 %) |
| Unbekannte IDs | 8; die fünf angezeigten Titel stehen unter neuer ID im Katalog (Dateien vom 24. und 25.12.) und werden über Künstler und Titel gefunden |
| Bekannte ID, anderer Titel | 8; die fünf angezeigten sind dasselbe Stück mit anderem Titelzusatz („feat.“, „extended version“) |
| Antwortzeit Standard (`n=100`) | Median 62 ms, höchstens 90 ms |
| Antwortzeit Radius (`n=60`) | Median 107 ms, höchstens 124 ms |

**Nachmessung mit dem Client aus H1** (50 zufällige Titel): 50 von 50 analysiert; von 1.299 gelieferten Titeln 1.291 über
die ID und 7 über Künstler und Titel zugeordnet, einer nicht im Katalog. Median 59 ms (Standard) und 100 ms (Radius),
höchstens 162 ms.

Bei bekannter ID gilt deshalb immer der Katalog, auch wenn AudioMuse einen anderen Titel nennt.

### 5.2 Anmeldung

| | A: eigenes Konto, Rolle `user` (**empfohlen**) | B: `API_TOKEN` |
|---|---|---|
| Rechte | kein Zugriff auf Einrichtung, Analyse, Sicherung, Migration, Plugins | immer Administrator |
| Anzahl | beliebig viele Konten | genau einer für alle Programme |
| Widerruf | Konto löschen, sonst nichts betroffen | trifft jedes andere Programm mit |
| Ablauf | `POST /auth` mit Kopfzeile `X-Requested-With: XMLHttpRequest`, danach Cookie für 8 Stunden | Kopfzeile `Authorization: Bearer …` |
| Aufwand | Sitzung halten, bei 401 einmal erneuern | gering |

Ohne die Kopfzeile `X-Requested-With` beantwortet AudioMuse eine falsche Anmeldung mit HTTP 200 und einer HTML-Seite
**[Code]**. Der Client muss sie senden und zusätzlich prüfen, dass das Cookie gesetzt wurde.

Auch ein Konto mit Rolle `user` darf mehr als lesen. Der Client kennt deshalb nur zwei fest eingetragene Pfade:
`POST /auth` und `GET /api/similar_tracks`; seit §21 zusätzlich `POST /api/clap/search`.

Der Token des Navidrome-Plugins wird weder gelesen noch mitbenutzt. MusicBot greift nicht auf die Datenbanken von
Navidrome oder AudioMuse zu, um an Zugangsdaten zu kommen.

### 5.3 Client

```python
@dataclass(frozen=True)
class SimilarHit:
    item_id: str
    title: str
    artist: str
    album: str
    distance: float

class AudioMuseError(RuntimeError):
    reason: str   # "config" | "unreachable" | "timeout" | "auth" | "bad_response" | "server_error"

class TrackNotAnalyzed(AudioMuseError): ...

class AudioMuseClient:
    @classmethod
    def from_config(cls) -> Optional["AudioMuseClient"]: ...   # None ohne Einrichtung
    def similar(self, track_id: str, n: int) -> list[SimilarHit]: ...
    def radius(self, track_id: str, n: int) -> list[SimilarHit]: ...
```

| Punkt | Festlegung |
|---|---|
| Bibliothek | `requests`, schon vorhanden |
| Zeitgrenzen | 1 s Verbindung, 3 s Antwort; gemessen höchstens 0,13 s, Reserve für das Laden des Index und laufende Analysen |
| Wiederholung | eine, nur bei Verbindungsfehler, 502, 503, 504, nach 0,3 s; nie nach Zeitüberschreitung oder 4xx |
| Weiterleitungen | ausgeschaltet |
| Umgebung | Proxy-Einstellungen und `.netrc` werden nicht beachtet |
| Anmeldung | erst nach einer Antwort 401; nach abgelehnten Zugangsdaten zehn Minuten kein neuer Versuch |
| Größe | höchstens 2 MB und 500 Einträge |
| Prüfung | Array; Zeile braucht `item_id`, `title`, `author` und eine endliche, nicht negative `distance`; ungültige Zeilen entfallen und werden gezählt; sind alle ungültig, gilt `bad_response` |
| Reihenfolge | Standard: nach `distance`, dann `item_id` sortieren. Radius: **nie** sortieren |
| Meldungen | eigene Texte, keine URL, kein Antwortinhalt, `from None` wie in `navidrome_api.py` |

### 5.4 Konfiguration

| Variable | Zweck | Ohne Wert |
|---|---|---|
| `AUDIOMUSE_URL` | Adresse, etwa `http://127.0.0.1:8000` | Funktion aus |
| `AUDIOMUSE_USER` | eigenes Konto | Funktion aus |
| `AUDIOMUSE_PASSWORD` | **geheim** | Funktion aus |

Ein gesonderter Schalter ist unnötig. Ohne vollständige Angaben gibt es keine Anfrage, keinen Fehler im Log und keine
Strategieauswahl in der Oberfläche.

## 6. RRF-Ranking

### 6.1 Formel

```text
RRF(track) = Σ  weight(source) / (k + rank(source, track))
```

Fehlt ein Titel in einer Quelle, ist ihr Beitrag 0. Ränge beginnen bei 1.

### 6.2 Schritte

1. **Lokale Rangliste** vor der Künstlerauswahl holen. Dafür wird der bewertende Teil von `similar_tracks()` als
   `rank_similar()` herausgelöst; `similar_tracks()` ruft ihn auf und liefert dasselbe wie heute.
2. **AudioMuse-Liste** zuordnen (Abschnitt 8).
3. **Ausschlüsse** auf beide Listen anwenden.
4. **Dubletten** je Liste entfernen, der beste Rang bleibt.
5. **Ränge neu zählen**, ohne Lücken. Ein Titel verliert so nicht, weil vor ihm etwas Unbrauchbares stand.
6. Listen auf 100 kürzen, RRF rechnen.
7. Sortieren nach Wert, dann bestem Einzelrang, dann `Track.key`. Das Ergebnis ist damit immer gleich.
8. Künstlergrenze (nur `hybrid`), dann `limit`.

### 6.3 Einstellungen

| Einstellung | Startwert | Grund |
|---|---|---|
| `k` | 20 | Entscheidung des Betreibers anhand echter Listen, vorher 60 (Vorgabe) |
| Gewicht lokal / AudioMuse | 1,0 / 1,0 | kein Beleg für eine Bevorzugung |
| Kandidaten je Quelle | 100 | Verhältnis zur Library, siehe Abschnitt 18 |
| Titel je Künstler (`hybrid`) | 2 | wie `SIMILAR_PER_ARTIST` |

Sie stehen in einer unveränderlichen Klasse `FusionSettings` mit Prüfung (`k > 0`, Gewichte ≥ 0, mindestens eines > 0).
Umgebungsvariablen dafür gibt es nicht. Ob sie nötig sind, zeigt der Vergleich in H6. Über die API sind die Werte nicht
änderbar.

### 6.4 Wirkung von `k`

| Titel | lokal | AudioMuse | `k = 60` | `k = 20` |
|---|---|---|---|---|
| X | 1 | – | 0,0164 | **0,0476** |
| Y | 30 | 40 | **0,0211** | 0,0367 |

Bei gleichen Gewichten zieht ein Titel, der in beiden Listen auf demselben Rang steht, mit einem ersten Platz in nur
einer Liste gleich: bei `k = 60` auf Rang 62, bei `k = 20` auf Rang 22, bei `k = 10` auf Rang 12. Mit `k = 60` und Listen
bis 100 stünden Übereinstimmungen also meist vorn, und einzelne sehr gute Klangtreffer rutschten nach hinten.

### 6.5 Warum Ränge

| | Rangfusion (**gewählt**) | Rohwerte addieren |
|---|---|---|
| Vergleichbarkeit | braucht keine | lokaler Wert (höher ist besser) und Kosinus-Abstand (kleiner ist besser) haben keine gemeinsame Skala |
| Ausreißer | wirkungslos | verschieben alles |
| Nachteil | der Abstand zwischen zwei Rängen geht verloren: Platz 1 kann knapp oder deutlich vorn liegen | – |
| Nachteil | schwache Listen zählen so viel wie starke, etwa bei Titeln mit nur 3 lokalen Treffern | – |

Gegenmaßnahme zum zweiten Nachteil: Herkunft und Zahl der Kandidaten stehen in der Antwort und in der Auswertung von H6.

### 6.6 Messung nach H2

60 zufällige Ausgangstitel mit echten Antworten von AudioMuse, `k = 60`, gleiche Gewichte, höchstens zwei Titel je Künstler:

| Messwert (Median je 12 Plätze) | Ergebnis |
|---|---|
| belegte Plätze | 12, auch im schlechtesten Fall |
| in beiden Listen genannt | 5,5 |
| anders als die heutige Liste | 10,5 |

**Vergleich `k = 60` und `k = 20`** (60 andere Ausgangstitel, `hybrid`, Mittelwert je 12 Plätze):

| Messwert | `k = 60` | `k = 20` |
|---|---|---|
| unter den zehn klanglich nächsten | 6,2 | 7,4 |
| davon auf den ersten fünf Plätzen | 2,8 | 3,5 |
| in beiden Listen genannt | 5,5 | 3,6 |
| nur nach Genre und Tempo genannt | 0,6 | 0,9 |

Im Median bleiben 10,5 der 12 Titel gleich, vor allem die Reihenfolge ändert sich.

Hybrid verändert die Empfehlungen also stark. Ob sie besser sind, sagt diese Zahl nicht, das zeigt nur das Hören.

## 7. Radius-Flow

### 7.1 Was AudioMuse tut [Code]

1. Es holt rund viermal so viele Kandidaten wie verlangt und sortiert sie nach Abstand zum Ausgangstitel.
2. Es teilt sie in Gruppen zu 50, von nah nach fern.
3. In jeder Gruppe wählt es Schritt für Schritt den nächsten Titel mit dem kleinsten Wert aus
   `0,7 × Abstand zum vorigen Titel + 0,3 × Abstand zum Ausgangstitel`.
4. Mit `eliminate_duplicates=true` steht je Künstler höchstens ein Titel in einer Gruppe.

Die Reihenfolge ist also das eigentliche Ergebnis. Der Lauf beginnt in der nächsten Gruppe und geht erst weiter, wenn sie
nichts mehr hergibt. Wie weit eine Liste vom Ausgangstitel wegführt, hängt deshalb von `n` und den Künstlern darin ab.

### 7.2 Ablauf in MusicBot

1. Radius-Liste mit `n = 60` holen, Reihenfolge behalten.
2. Zuordnen, Ausschlüsse und Dubletten entfernen. Die übrigen Titel behalten ihre Folge.
3. Höchstens drei Titel mit demselben Künstler, auch als Gast. Der Ausgangstitel zählt mit, weil die Playlist mit ihm beginnt.
4. Auf `limit` kürzen. Damit steht die Auswahl fest.
5. **Tempo glätten** (seit H6): Dieselben Titel kommen in die Folge mit der kleinsten Summe der Temposprünge. Kein Titel
   rückt um mehr als zwei Plätze, so bleibt der Klangverlauf erkennbar. Fehlt ein Tempo, zählt der Übergang wie 20 BPM.

**Grenze:** Entfällt ein Titel, waren seine Nachbarn nicht füreinander gewählt. Weil Übergangsabstände fehlen, lässt sich
das nicht ausgleichen. Deshalb werden 60 statt 30 geholt, und die Oberfläche behauptet einen Klangübergang nur, wo beide
Titel im Lauf direkt aufeinander folgten.

**Messung nach H2** (60 zufällige Ausgangstitel, echte Antworten): Im Median folgen unter den ersten zwölf Titeln nur drei
so aufeinander, wie AudioMuse sie gesetzt hat.

**Messung in H6** (51 feste Ausgangstitel, Mittelwerte je Liste):

| Verfahren | Sprung in BPM | größter Sprung | Sprünge ab 40 BPM | Verschiebung in Plätzen |
|---|---|---|---|---|
| Folge von AudioMuse | 26,8 | 66 | 3,6 | 0 |
| früherer Entwurf: Tempo, Genre und Künstler, Fenster 3 | 19,2 | 62 | 2,0 | 1,2 |
| **nur Tempo, höchstens zwei Plätze** | **16,4** | **52** | **1,4** | **0,9** |

Das gewählte Verfahren hat die kleinsten größten Sprünge und verändert die Folge am wenigsten.

### 7.3 Warum Radius nicht in RRF einfließt

| | Getrennt (**gewählt**) | Als dritte RRF-Quelle |
|---|---|---|
| Bedeutung des Rangs | Platz im Verlauf | würde als Relevanz gelesen, was er nicht ist |
| Doppelzählung | keine | Standard und Radius beruhen auf denselben Klangdaten, AudioMuse zählte faktisch doppelt |
| Nachteil | Titel, die nur Radius findet, erscheinen nicht in `hybrid` | – |
| Nachteil | ein weiterer Weg im Code | – |

### 7.4 Flow-Schritt in `hybrid`

Er würde die fertige Auswahl nach Übergängen ordnen. Die Reihenfolge wäre dann keine Rangliste mehr, die
Begründung „Platz 1“ also falsch. Er bleibt deshalb aus.

## 8. Candidate Matching

Zugeordnet wird mit dem vorhandenen `PlayMatcher`, denn die Aufgabe ist dieselbe: ein fremder Eintrag mit ID, Künstler,
Titel und Album soll auf einen Track der Library zeigen. Er bekommt eine Methode, die zusätzlich die Stufe nennt;
`match()` bleibt unverändert.

| Stufe | Regel | Status |
|---|---|---|
| 1 | Navidrome-ID steht im Katalog | `exact` |
| 2 | Künstler und Titel stimmen in Kleinschreibung überein | `matched` |
| 3 | gleicher Hauptkünstler, Basistitel und **gleiche Version** | `matched`, wenn genau einer passt |
| 4 | mehrere passen | `ambiguous` |
| 5 | keiner passt | `unmatched` |

| Fall | Verhalten |
|---|---|
| Featuring | „Song (feat. X)“ und „Song“ sind derselbe Titel; Gäste im Künstlerfeld zählen nicht |
| Remix, Live, Akustik | andere Version, wird nicht mit dem Original gleichgesetzt |
| Album- und Single-Fassung | bei gleichem Künstler und Titel gilt der erste im Katalog; bei Namensgleichheit in Stufe 3 bleibt es `ambiguous`, weil AudioMuse keine Dauer liefert |
| „Intro“, „Outro“ | nur über die ID; Stufe 2 und 3 gelten hier nicht, der Name sagt zu wenig |
| Komma und „&“ | trennen keine Künstler („Earth, Wind & Fire“) |

`ambiguous` und `unmatched` werden gezählt und protokolliert, aber nie angezeigt und nie für Playlists freigegeben. Die
Freigabe hängt nicht an der Oberfläche: `/playlists/save` prüft jede ID gegen den Katalog.

**Messung:** Ordnet man alle 1.409 Titel nur über Künstler, Titel und Album zu, sind 1.408 richtig; einer trifft eine
zweite Datei desselben Titels. Es gibt keine falsche und keine unklare Zuordnung **[Messung]**. Das prüft die Regeln an
eigenen Schreibweisen, nicht an denen von AudioMuse. An den
Antworten von AudioMuse griff Stufe 1 in 99,3 % der Fälle; der Rest sind überwiegend veraltete IDs, für die Stufe 2
gebraucht wird (Abschnitt 5.1).

## 9. Dublettenstrategie

| Ebene | Schlüssel | Wirkung |
|---|---|---|
| gleiche Datei mehrfach in einer Quelle | Track-ID | bester Rang bleibt |
| gleicher Titel aus zwei Quellen | Track-ID nach der Zuordnung | ein Eintrag, Beiträge addiert, Herkunft beide |
| gleicher Titel, andere Datei | `Track.key` | ein Eintrag |
| gleiches Stück, andere Version | `song_name().song` | ein Eintrag, wie heute in `_pick()` |
| Versionen des Ausgangstitels | `song_name().song` | entfallen |

Die erste passende Version bleibt, also die mit dem besseren Wert. In `flow` bleibt die im Lauf frühere.

## 10. Discovery-Status

| Status | Verhalten in allen neuen Modi | Änderung nötig |
|---|---|---|
| `not_interested` | entfällt, bei Titeln in jeder Version, bei Künstlern samt allen Titeln | keine, `dismissed()` wird übergeben |
| `later`, `discovered`, `in_playlist` | bleiben sichtbar, mit dem vorhandenen Badge | keine |
| `shown`, `viewed` | werden wie bisher über `/discovery/events` festgehalten | keine |

- Der Ausschluss passiert im Server vor der Rangzählung, für jede Quelle. Es gibt keinen Weg an ihm vorbei.
- Es entsteht keine zweite Verlaufsdatei. Welche Strategie einen Titel gezeigt hat, wird nicht gespeichert. Dafür
  müsste das Dateiformat wachsen, und ältere Fassungen hielten die Einträge für beschädigt.
- `in_playlist` setzt weiterhin nur der Server nach dem Speichern.

## 11. API-Vertrag

### Anfrage

`GET /api/v1/music-intelligence/similar-tracks?track=<ID>&limit=30&strategy=hybrid`

| Parameter | Werte | Standard |
|---|---|---|
| `track` | 1 bis 100 Zeichen, unverändert | Pflicht |
| `limit` | 1 bis 30, unverändert | 12 |
| `strategy` | `local`, `similarity`, `flow`, `hybrid` | `local` |

`local` ergänzt die drei vorgeschlagenen Werte. Ohne ihn ließe sich das heutige Verhalten nicht benennen, und ein
Rückfall wäre in der Antwort nicht eindeutig.

### Fehler

| Fall | Antwort |
|---|---|
| unbekannte Strategie oder `limit` außerhalb | 422 |
| Titel nicht im Katalog | 404 `TRACK_NOT_FOUND`, wie heute |
| Navidrome nicht erreichbar | 502 `NAVIDROME_REQUEST_FAILED`, wie heute |
| AudioMuse gestört, nicht eingerichtet oder Titel nicht analysiert | **200** mit lokaler Liste und `fallback_reason` |

### Verträglichkeit

- Ohne `strategy` bleiben Auswahl, Reihenfolge und alle vorhandenen Felder gleich. Neu sind nur zusätzliche Felder.
- Einziger Aufrufer im Repository ist `discover_player.js`.
- Rolle bleibt `USER`. Es ist weiterhin ein lesender Aufruf, ohne Änderung an MusicBot-Daten oder Musikdateien.
- Der Endpunkt bleibt synchron und läuft damit im Threadpool, wie die übrigen mit Netzwerkzugriff.

## 12. Datenmodelle

### Antwort (additiv)

```python
Strategy = Literal["local", "similarity", "flow", "hybrid"]

class SimilarSource(BaseModel):
    name: Literal["local", "audiomuse"]
    status: Literal["ok", "not_configured", "not_analyzed", "unavailable"]
    candidates: int = 0      # geliefert
    matched: int = 0         # eindeutig zugeordnet (exact oder matched)
    ambiguous: int = 0
    unmatched: int = 0

class SimilarTracksResponse(BaseModel):
    track: TrackSuggestion
    tracks: list[SimilarTrack]
    requested: Strategy = "local"
    strategy: Strategy = "local"             # tatsächlich angewendet
    fallback_reason: Optional[Literal["not_configured", "not_analyzed", "unavailable"]] = None
    strategies: list[Strategy] = ["local"]   # derzeit wählbar
    sources: list[SimilarSource] = []

class SimilarTrack(TrackSuggestion):         # vorhandene Felder unverändert
    sources: list[Literal["local", "audiomuse"]] = []
    match: Optional[Literal["exact", "matched"]] = None   # nur mit AudioMuse
```

### Intern

`Candidate` (zugeordneter Treffer mit Platz in der Antwort von AudioMuse) steht in `audio_similarity.py`, `FusedTrack`
(Wert und Rang je Quelle) in `hybrid.py`.

RRF-Wert und `distance` stehen nicht in der Antwort. Sie wären ohne Erklärung nur Zahlen und verleiten zur Anzeige.

## 13. Frontend

Alles bleibt im Bereich „Ähnliche Titel“ des vorhandenen Detailpanels. Keine neue Navigation, kein zweiter Player.

| Element | Umsetzung |
|---|---|
| Strategieauswahl | ein Auswahlfeld über der Liste; Tasten in einer Reihe wären bei 320 px zu breit |
| Bezeichnungen | „Genre und Tempo“ (`local`), „Mit Klang“ (`similarity`), „Mit Klang, mehr Künstler“ (`hybrid`), „Klangverlauf“ (`flow`); darunter je eine erklärende Zeile. „Ähnlicher Klang“ wäre falsch, denn auch `similarity` mischt Genre und Tempo ein |
| Nicht eingerichtet | die Auswahl fehlt, das Panel sieht aus wie heute |
| Herkunft | „Klang“ in der Detailzeile, wenn AudioMuse den Titel nennt; die gemeinsamen Genres und das Tempo stehen daneben. Kein Badge, denn Badges zeigen nur den Status |
| Gründe | im Detailpanel des Titels, wie heute |
| Rückfall | eine Zeile über der Liste, etwa „Der Klangvergleich ist gerade nicht erreichbar. Gezeigt wird die Auswahl nach Genre und Tempo.“ Nach einem Ausfall fragt das nächste Öffnen erneut |
| Auswahl | vorhandene Menüpunkte und „Als Playlist“ |

**Gründe, die gezeigt werden dürfen:**

| Grund | Voraussetzung |
|---|---|
| vorhandene lokale Gründe | Titel wurde lokal bewertet |
| „Klingt ähnlich, Platz 4 von 97“ | Rang der bereinigten AudioMuse-Liste |
| „Folgt im Klangverlauf direkt auf …“ | beide standen im Lauf direkt hintereinander und tun es noch |
| „Teil des Klangverlaufs ab …“ | Titel aus dem Lauf, dessen Vorgänger entfallen ist |

Prozentwerte oder „Übereinstimmung“ gibt es nicht, weil keine Quelle so etwas liefert.

**Technik:** `_dpSimilarRequests` merkt sich Antworten je Titel und Strategie. Die gewählte Strategie gilt für die geöffnete Seite. Bestehende Zustände (Laden, leer, Fehler), Verwerfen
veralteter Antworten und 44-px-Flächen gelten weiter.

Vor der Umsetzung gelten der Skill `musicbot-control-center-ui` und `docs/control-center/UI_STANDARD.md`.

## 14. Playlist-Workflow

Der Schreibweg ändert sich nicht:

1. Empfehlungen ansehen.
2. Titel einzeln oder als Reihe auswählen (`discover_selection.js`).
3. In der Vorschau von Smart Playlists prüfen und abwählen.
4. Ziel wählen, `/playlists/plan` zeigt Neues und schon Enthaltenes.
5. Rückfrage bestätigen.
6. `/playlists/save` schreibt nach Navidrome und vermerkt `in_playlist`.

- Die Obergrenze von 200 Titeln gilt in Browser und Server.
- `hybrid.py` und `audio_similarity.py` bekommen keinen Zugriff auf Playlist-Funktionen.
- Bei `flow` ist die Reihenfolge der Nutzen. Auswahl und Vorschau hängen Titel in Klickfolge an; „Als Playlist“ übernimmt
  die Folge der Reihe und setzt den Ausgangstitel davor, denn dort beginnt der Verlauf. In der Vorschau lässt er sich
  abwählen. Bei den anderen Strategien und bei einem Rückfall bleibt er weg.
- Am echten System bestätigt (2026-12-27): Eine gespeicherte Playlist hatte in Navidrome genau die Folge des Verlaufs.

## 15. Fehler und Rückfall

| Störung | Verhalten | Protokoll |
|---|---|---|
| nicht eingerichtet | lokale Liste, `not_configured` | nichts |
| Verbindung scheitert | eine Wiederholung, dann lokal, `unavailable` | Warnung mit Grund |
| Zeitüberschreitung | sofort lokal, `unavailable` | Warnung mit Dauer |
| 401 | einmal neu anmelden, sonst lokal; danach 10 Minuten keine Anmeldung | Fehler „Anmeldung abgelehnt“ |
| 404 | lokal, `not_analyzed` | Info |
| ungültige Antwort | lokal, `unavailable` | Fehler mit Zahl ungültiger Zeilen |
| alle Kandidaten unklar | lokal, `unavailable` | Warnung mit den Zahlen je Status |

- **Ausfallpause:** Nach einer Störung fragt MusicBot 60 s nicht erneut. Sonst wartete jeder Klick auf die Zeitgrenze.
- **Rückfall heißt lokal:** Auch `flow` liefert dann die normale lokale Liste, `strategy` nennt `local`. Einen Klangverlauf
  aus Tempo und Genre nachzubauen und so zu nennen wäre eine Täuschung.
- **Nur eine Quelle leer:** Hat die lokale Seite keine Treffer, AudioMuse aber schon, ist das kein Rückfall, sondern ein
  normales Ergebnis mit einer Quelle.

## 16. Sicherheit

| Thema | Regel |
|---|---|
| Zugangsdaten | nur in `.env`, eigenes Konto mit kleinster Rolle; nie in Log, Fehlermeldung, Antwort oder Browser |
| Sitzung | Cookie nur im Speicher des Prozesses |
| Adresse | nur aus der Konfiguration, nie aus einer Anfrage; nur `http` und `https`; Weiterleitungen aus |
| Eingaben | `track` muss im Katalog stehen, bevor AudioMuse gefragt wird; Übergabe als kodierter Parameter |
| Fremde Texte | Titel und Namen von AudioMuse dienen nur der Zuordnung; angezeigt werden die des Katalogs |
| Logs | Track-ID, Modus, Dauer, Zahlen; keine Kopfzeilen, keine Antworten; `repr()` des Clients ohne Geheimnisse |
| Transport | AudioMuse lauscht nur auf `127.0.0.1` **[Messung]**, unverschlüsselt ist dort vertretbar; bei einer anderen Maschine verlangt der Client `https` |
| Lizenz | AudioMuse steht unter AGPL-3.0. MusicBot spricht nur per HTTP mit ihm und übernimmt keinen Code |

Nicht nötig für den Betrieb und nicht vorgesehen: Zugriff auf den Docker-Dienst, auf PostgreSQL oder auf Navidromes SQLite.

## 17. Teststrategie

Alle Tests laufen ohne AudioMuse, mit gespeicherten und bereinigten Beispielantworten. Uhrzeit und Wartezeiten werden
übergeben, nicht abgewartet.

| Bereich | Datei | Fälle |
|---|---|---|
| Client | `tests/test_audiomuse_client.py` | 200; 401 mit und ohne erfolgreiche Neuanmeldung; 403; 404; 500; Zeitüberschreitung; Verbindungsfehler mit genau einer Wiederholung; 3xx nicht gefolgt; kein JSON; Objekt statt Array; leeres Array; fehlende Felder; `NaN` und negative Abstände; doppelte Einträge; zu viele Einträge; Anmeldeseite mit HTTP 200; Standard sortiert, Radius nicht; alle Schalter gesendet; Geheimnisse weder in Log noch Ausnahme noch `repr()` |
| Zuordnung | `tests/test_music_intelligence_audio_similarity.py` | ID; Name; Featuring; Remix; Live; „Intro“; mehrdeutig; unbekannt; interne `fp_`-ID; Ausfallpause |
| Rechnen | `tests/test_music_intelligence_hybrid.py` | RRF gegen von Hand gerechnete Werte; Gewichte; Gewicht 0; fehlende Quelle; identische Kandidaten; ungleiche Längen; Dubletten; Versionen; Ausschlüsse vor der Rangzählung; Gleichstand immer gleich; Künstlergrenze; ungültige Einstellungen; Radius nie nach Abstand sortiert; Fenster rückt höchstens zwei Plätze vor, zweimal Übergangene kommen dran; fehlendes Tempo |
| Bestand | `tests/test_music_intelligence_track_picks.py` | vor dem Herauslösen: Ergebnis von `similar_tracks()` an einem festen Katalog festhalten, danach unverändert |
| API | `tests/test_control_center_music_intelligence.py` | jede Strategie; ungültige 422; ohne Parameter gleich wie bisher; Rolle; Rückfall mit 200 und Grund; lokale Liste bei jeder Störung; kein Playlist-Schreibzugriff |
| Oberfläche | `tests/test_control_center_discover_page.py` | Auswahl nur bei mehreren Strategien; Wechsel lädt neu, Rückkehr nicht; Herkunft; Rückfallhinweis; maskierte Texte; Auswahl und Reihe „Als Playlist“ |
| Browser | manuell je Phase | 1440, 390, 320 px; Tastatur; keine JavaScript-Fehler |

Zusätzlich prüft `scripts/audiomuse_check.py` von Hand und nur lesend das echte AudioMuse. Es gehört nicht zur Testsuite.

## 18. Performance

| Punkt | Festlegung |
|---|---|
| Anfragen je Klick | eine an AudioMuse (`similarity` und `hybrid`: Standard, `flow`: Radius) |
| Beim Laden von Discover | keine; erst beim Öffnen ähnlicher Titel mit gewählter Strategie |
| Zwischenspeicher | keiner in MusicBot, siehe unten |
| Browser | Antworten je Titel und Strategie bis zum Neuladen oder bis zu einer Statusänderung |
| Zusatzaufwand lokal | Rangfusion über höchstens 200 Einträge, vernachlässigbar gegenüber 45 bis 60 ms Bewertung |

**Ungültig werden:** Die Zuordnung läuft bei jeder Anfrage gegen den aktuellen Katalog. Gelöschte Titel verschwinden daher
nach spätestens 120 s.

**Größere Libraries:** Die lokale Bewertung wächst mit der Zahl der Titel; bei 15.000 wären es grob 0,5 s **[Annahme]**.
Dann würde es sich lohnen, Künstlerprofile mit dem Katalog zwischenzuspeichern. Heute ist das unnötig. Bei 1.409 Titeln
decken 100 Kandidaten schon 7 % der Library ab, mehr würde die Rangliste nur verwässern.

**Kein eigener Zwischenspeicher:** AudioMuse antwortet im Median in 62 ms (Standard) und 107 ms (Radius), merkt sich
Ergebnisse selbst 5 Minuten, und der Browser behält sie je geöffneter Seite. Ein weiterer Speicher brächte für wenige
Nutzer nur zusätzlichen Code. Aus demselben Grund entfallen eine Obergrenze für gleichzeitige Anfragen und das
Zusammenlegen gleicher Anfragen.

## 19. Risiken und offene Fragen

### Risiken

| Nr. | Risiko | Wirkung | Gegenmaßnahme |
|---|---|---|---|
| R-1 | AudioMuse ändert die Schnittstelle; `radius_similarity` ist dort nicht dokumentiert | falsche oder keine Ergebnisse | strenge Prüfung, Prüfskript nach jedem Update, Rückfall |
| R-2 | Admin-Token statt eigenem Konto | Fehler oder Leck betrifft ganz AudioMuse | Variante A |
| R-3 | gute Einzeltreffer rutschen nach hinten | Hybrid wirkt wie die lokale Liste | seit 2026-12-27 `k = 20`; Hörprobe in H6 |
| R-4 | viele Titel noch nicht analysiert | häufige Rückfälle | Grund anzeigen; Stichprobe zuletzt 50 von 50 |
| R-5 | Lücken im Radius-Lauf | holpriger Übergang | 60 statt 30 holen, keine falsche Behauptung |
| R-6 | Klangtreffer ohne Genrebezug wirken unpassend | Vertrauensverlust | Herkunft zeigen, Hörprobe in H6 |
| R-7 | Herauslösen von `rank_similar()` ändert Bestand | andere Empfehlungen | vorher festhaltende Tests |
| R-8 | AudioMuse rechnet auf derselben Maschine (7,3 GB RAM) | langsame Antworten während einer Analyse | Zeitgrenze, Ausfallpause |

### Offene Fragen

| Nr. | Frage | Empfehlung | Bis |
|---|---|---|---|
| O-1 | Eigenes Konto oder Token? | **entschieden:** eigenes Konto mit Rolle `user`, angelegt und erprobt | erledigt |
| O-2 | Liefert AudioMuse wirklich dieselben IDs wie der Katalog? | **ja**, 99,3 % | erledigt |
| O-3 | Wie viele der 1.409 Titel sind analysiert? | in der Nachmessung 50 von 50, über der Schwelle von 80 %; genaue Zahl mit `scripts/audiomuse_check.py --titel 0` | erledigt |
| O-4 | Reichen zwei statt drei Modi in der Oberfläche? | **entschieden:** alle bleiben. Im Median gleichen sich „Mit Klang“ und „Mit Klang, mehr Künstler“ nur in 6 von 12 Titeln; bei „Mit Klang“ stammen im Median 8 von 12 von einem Künstler | erledigt |
| O-5 | Sollen 70 und 140 BPM im Flow als nah gelten? | **entschieden:** nein, wie in Discovery 2.0 | erledigt |
| O-6 | Soll die lokale Liste Standard bleiben? | **entschieden:** ja, bis der Betreiber es ändert; eine Hörprobe ohne Nennung des Modus fand nicht statt | erledigt |
| O-7 | Wie stark darf MusicBot den Klangverlauf umordnen? | **entschieden** vom Betreiber nach dem Hören: Tempo leicht glätten, höchstens zwei Plätze (Abschnitt 7.2) | erledigt |

## 20. Roadmap

Jede Phase ist für sich nutzbar oder unsichtbar, einzeln rückgängig zu machen und wird einzeln freigegeben. Nach jeder
Phase folgen gezielte und thematische Tests; die vollständige Suite führt der Nutzer aus oder gibt sie frei.

### H0 – Architektur-Audit

Abgeschlossen. Der Bestand ist in Abschnitt 2 erneut belegt.

### H1 – AudioMuse Client (umgesetzt 2026-12-27)

| | |
|---|---|
| **Ziel** | AudioMuse sicher abfragen; für Nutzer unsichtbar |
| **Dateien** | neu `services/clients/audiomuse_client.py`, `tests/test_audiomuse_client.py`, `scripts/audiomuse_check.py`; geändert `config.py`, `docs/infrastructure/CONFIGURATION.md` |
| **Änderungen** | Abschnitt 5, drei Variablen |
| **Abhängigkeiten** | Konto in AudioMuse (vorhanden), Zugangsdaten in `.env` |
| **Risiken** | R-1, R-2 |
| **Abnahme** | kein Geheimnis in Log und Ausnahme; ohne Einrichtung keine Anfrage; Anteil analysierter Titel nach dem Durchlauf dokumentiert |
| **Tests** | Zeile „Client“ |

### H2 – Hybrid Ranking Engine (umgesetzt 2026-12-27)

| | |
|---|---|
| **Ziel** | Zuordnung, RRF, Vielfalt und Flow als reine Funktionen |
| **Dateien** | neu `audio_similarity.py`, `hybrid.py` in `services/music_intelligence/` samt Tests; geändert `track_picks.py` (Herauslösen), `play_matching.py` (Stufe nennen) |
| **Änderungen** | Abschnitte 6 bis 9 |
| **Abhängigkeiten** | Datentypen aus H1 |
| **Risiken** | R-3, R-5, R-7 |
| **Abnahme** | `similar_tracks()` liefert an der echten Library dasselbe wie vorher; gleiche Eingabe, gleiche Ausgabe; `hybrid.py` ohne I/O |
| **Tests** | Zeilen „Zuordnung“, „Rechnen“, „Bestand“ |

### H3 – Integration in die Discovery API (umgesetzt 2026-12-27)

| | |
|---|---|
| **Ziel** | `strategy` verfügbar, Rückfall zuverlässig |
| **Dateien** | neu `services/music_intelligence/similar_strategies.py`; geändert `audio_similarity.py`, Router und Schema aus Abschnitt 2.1, API-Tests, `API_REFERENCE.md`, `API_RESPONSES.md` |
| **Änderungen** | Abschnitte 11, 12 und 15 |
| **Abhängigkeiten** | H1, H2 |
| **Risiken** | R-4, R-8 |
| **Abnahme** | ohne Parameter dieselben Titel in derselben Folge; bei jeder Störung 200 mit lokaler Liste; Ablehnung wirkt sofort in allen Modi |
| **Tests** | Zeile „API“ |

### H4 – Frontend (umgesetzt 2026-12-27)

| | |
|---|---|
| **Ziel** | Strategie wählen und Herkunft verstehen |
| **Dateien** | geändert `discover_player.js`, bei Bedarf `discovery_state.js` und `common.css`, Seitentests, `UI_STANDARD.md`, `MUSIC_INTELLIGENCE.md` |
| **Änderungen** | Abschnitt 13 |
| **Abhängigkeiten** | H3 |
| **Risiken** | R-6, Platz auf schmalen Bildschirmen |
| **Abnahme** | ohne AudioMuse unverändertes Panel; kein Überlauf ab 320 px; Tastatur bedienbar; keine erfundenen Werte |
| **Tests** | Zeilen „Oberfläche“ und „Browser“ |

### H5 – Playlist-Integration (umgesetzt 2026-12-27)

| | |
|---|---|
| **Ziel** | Auswahl aus allen Modi über den vorhandenen Weg speichern |
| **Dateien** | geändert `discover_selection.js`, `discover_player.js`, Tests |
| **Änderungen** | Abschnitt 14 |
| **Abhängigkeiten** | H4 |
| **Risiken** | gering |
| **Abnahme** | Flow-Reihenfolge bleibt bis Navidrome erhalten; 200er-Grenze greift; `in_playlist` wird vermerkt; kein neuer Schreibweg |
| **Tests** | Auswahl, Reihe, Grenze, Reihenfolge mit nachgebautem Navidrome |

### H6 – Qualitätssicherung und Optimierung (umgesetzt 2026-12-27)

| | |
|---|---|
| **Ziel** | Nutzen belegen und Startwerte festlegen |
| **Dateien** | `hybrid.py` (nur Werte), dieses Dokument, Findings-Index |
| **Änderungen** | Vergleich an 50 festen Ausgangstiteln: Überschneidung der Modi, Künstlervielfalt, Rückfallquote, Antwortzeiten, `k` 60/20/10; Hörprobe von zehn Listen ohne Nennung des Modus |
| **Abhängigkeiten** | H1 bis H5 |
| **Risiken** | Geschmack eines einzelnen Hörers |
| **Abnahme** | O-4 bis O-6 entschieden und begründet; Antwort im Median unter 500 ms; keine neuen Fehler in der vollständigen Suite |
| **Tests** | Regressionstest für jeden geänderten Startwert |

**Reihenfolge:** H1 bis H6 wie aufgeführt. Die Voraussetzungen sind gemessen: Die IDs passen, genug Titel sind analysiert
und AudioMuse antwortet schnell.

**Ergebnis von H6:** Tempo geglättet, höchstens drei Titel je Künstler im Klangverlauf und keine Stücke unter 45 Sekunden,
jeweils vom Betreiber nach dem Hören entschieden. 41 Ausgangstitel mit allen vier Arten: kein Rückfall, Antwort im Median
47 bis 157 ms. Nicht gemacht: die Hörprobe von zehn Listen ohne Nennung des Modus. Vollständige Suite am Stand
`71189f9`: 10.477 bestanden, 1 übersprungen, kein Fehler.

## 21. Nach Stimmung (2026-12-27)

Titel über eine Stimmung oder eine Beschreibung des Klangs. Es gibt keinen Ausgangstitel und deshalb auch keinen
lokalen Rückfall: Genres und Tempo allein sagen nichts über die Stimmung.

| Teil | Datei |
|---|---|
| Textsuche in AudioMuse | `audiomuse_client.py`, `matching_text()` |
| Störungen und Pause | `audio_similarity.py`, `AudioSource.search()` |
| Stimmungen, BPM-Bereich, Auswahl | `sound_search.py` |
| Deutsche Begriffe und Übersetzung | `sound_terms.py` |
| Endpunkte | `GET …/moods`, `GET …/sound-search` |
| Oberfläche | `discover_moods.js`, Abschnitt `#dc-card-moods` |

### Vertrag von `POST /api/clap/search` [Code, 3.8.3]

Anfrage `{"query", "limit"}`, Antwort `{"results": [{"item_id", "title", "author", "similarity"}]}`. Die Suche ändert
in AudioMuse nichts und ist mit der Rolle `user` erlaubt. 400 heißt DCLAP aus, 503 noch kein Index; beides meldet MusicBot
als `search_off`, ohne den Klangvergleich anzuhalten. Nach einer Pause lädt AudioMuse erst das Modell (gemessen 2,2 s, danach
0,1 bis 0,2 s), deshalb darf diese eine Anfrage 10 s dauern.

### Deutsche Begriffe

AudioMuse versteht Deutsch kaum: „trauriger Hip-Hop mit Frauenstimme“ und „female vocal sad hip-hop“ hatten unter den ersten 30
keinen gemeinsamen Titel. MusicBot übersetzt daher selbst.

- **Antippen:** 18 Begriffe in den Gruppen Stimmung, Stil, Stimme und Klang, je Gruppe höchstens einer.
- **Eintippen:** Bekannte deutsche Wörter werden übersetzt, auch gebeugt. Unbekannte und verneinte („ohne Klavier“) werden
  weggelassen und genannt. Text ohne erkennbares Deutsch geht unverändert an AudioMuse. Ist nichts bekannt, wird nicht
  gesucht (`not_understood`).
- **Kombinieren:** ein gemeinsamer englischer Suchtext, dazu die Stimmung als Prüfung: Jeder Titel muss auch bei der Stimmung
  allein unter den ersten 300 sein. Ohne diese Prüfung ging sie unter.

| Verfahren (Mittel über Kombinationen aus Stimmung und Stil) | Platz in der Stimmung | mit „Frauenstimme“: bekannte Sängerinnen |
|---|---|---|
| nur gemeinsamer Text | 264 | 89 % |
| Ranglisten zusammengeführt | 87 | 55 % |
| gewählt: Text und Prüfung der Stimmung | 99 | 73 % |

In der Library sind 13 % der Titel von diesen Sängerinnen. Die letzte Zeile ist an der fertigen Suche gemessen, also mit höchstens
drei Titeln je Künstler und auch mit Klang-Begriffen; die Werte sind deshalb nur grob vergleichbar. Weggelassen wegen schwacher
Treffer: R&B, House, Autotune, Saxophon, Trompete, Chor, Reggae, Männerstimme und tiefe Stimme.

### Regeln

- **Suchtexte der Stimmungen:** fest hinterlegt und auf Englisch. „ruhige traurige Klavierballade“ erreichte nur 0,19, englische Texte
  meist 0,4 bis 0,55. Gewählt aus je drei Formulierungen an der eigenen Library. Bei Party und Aggressiv hängt das Ergebnis
  stärker an der Formulierung als bei den übrigen.
- **Tempo:** nur aus den eigenen Tags. Von 1.408 Titeln stimmte die Messung von AudioMuse bei 73 % überein (±4 %), 12 % lagen
  um den Faktor 2 daneben, 11 % im Verhältnis 3:2 oder 4:3. Mit BPM-Bereich fallen Titel ohne Tag weg.
- **Stimmungswerte von AudioMuse** werden nicht genutzt: Die sechs Werte liegen eng beieinander, traurig und fröhlich
  steigen sogar gemeinsam (Korrelation 0,76).
- **Auswahl:** höchstens drei Titel je Künstler, eine Fassung je Lied, nichts unter 45 Sekunden, nichts Abgelehntes.
  Betrachtet werden die 300 passendsten Treffer (kombiniert 500), gezeigt bis zu 30.
- **Platz:** Der genannte Platz gilt in der Liste von AudioMuse, also vor Filter und Auswahl.

## Zugehörige Dokumentationen

[Music Intelligence](../MUSIC_INTELLIGENCE.md) · [Discovery 2.0](DISCOVERY_2_0.md) ·
[API-Referenz](../control-center/API_REFERENCE.md) · [UI-Standard](../control-center/UI_STANDARD.md) ·
[Konfiguration](../infrastructure/CONFIGURATION.md) · [Findings-Index](../FINDINGS_INDEX.md)
