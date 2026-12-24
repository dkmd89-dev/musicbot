# Control Center — Statistics

[Hauptdokumentation](../CONTROL_CENTER.md) · [API-Referenz](API_REFERENCE.md) · [Index](../INDEX.md)

## Zweck
`/statistics`: eigene Hörstatistiken, Genres, Music DNA, Timeline und Rückblick.

Die Seite hat zwei Reiter mit eigenem Filter im Seitenkopf:

- **Übersicht** (Woche, Monat, Jahr): Kennzahlen, Music DNA, Höraktivität
  (Plays oder Hörzeit), Top Artists, Top Genres und die heutige Timeline. Der
  Zeitraum gilt für Plays, Höraktivität und Top Artists; alles andere ist
  All-Time und so beschriftet.
- **Rückblick** (Jahr, Monat; lädt beim ersten Öffnen) mit drei Sub-Tabs aus
  einer gemeinsamen Abfrage:
  - *Zusammenfassung*: Kennzahlen, Nummer 1 je Kategorie, Bestenlisten, Genres
  - *Musikprofil*: Music DNA, Tageszeit, Heavy Rotation, BPM, neu entdeckte Artists
  - *Entwicklung*: Verlauf je Monat, Top des Monats, BPM-Median, Jahresvergleich,
    Tabelle. Zeigt immer das ganze Jahr, auch wenn ein Monat gewählt ist.

### Regeln für die Anzeige
- Artists sind überall aufgeteilt: „A • B“ zählt für A und für B.
- Genre-Anteile beziehen sich auf Plays **mit Genre-Angabe**. Ein Song hat oft
  mehrere Genres, die Summe liegt über 100 %. Deshalb Balken und ein Ring für
  das Top-Genre, kein Tortendiagramm.
- Veränderungen und Jahresvergleich erscheinen nur, wenn die Vorperiode
  vollständig aufgezeichnet ist.
- Monate ohne Aufzeichnung bleiben im Diagramm eine Lücke.
- Verlaufseinträge aus der Anfangszeit haben keine Songdauer. Sie wird beim
  Auswerten aus dem Navidrome-Katalog ergänzt (`DurationIndex`,
  `services/music_intelligence/durations.py`): über die Song-ID, sonst über Artist
  und Titel. Der Verlauf bleibt unverändert. Mehrdeutige und fehlende Treffer
  bleiben ohne Dauer.
- Die Hörzeit nennt, für wie viele Plays sie gilt (`plays_with_duration`), sobald
  Dauern fehlen. Monate ganz ohne Dauer bleiben eine Lücke. Mit der Vorperiode
  wird die Hörzeit nur verglichen, wenn beide vollständig sind.
- Uhrzeiten sind der Moment, in dem der Poller den Play erkannt hat, nicht der
  sekundengenaue Start.

### Layout
Bento-Raster aus kompakten Karten (`card-sm`, einzeiliger Kopf). Ab `xl` stehen
Karten nebeneinander, darunter meist einspaltig. Übersicht und Musikprofil haben
unterhalb von `xl` eine mitlaufende Leiste mit Sprungmarken (`.cc-st-jump`).
Jede Angabe steht nur einmal ausführlich: Genre-Balken in der Übersicht unter
„Top Genres“, im Rückblick in der Music DNA und den Lieblingsgenres.

### Bilder
Der Verlauf kennt Artist, Titel und Album nur als Text. `CoverIndex`
(`services/music_intelligence/covers.py`) ordnet sie dem Navidrome-Katalog zu;
abgerufen werden die Bilder über den Cover-Proxy. Alben brauchen einen Treffer
für Artist **und** Album. Ohne Treffer oder ohne Navidrome bleibt das Icon stehen.

## Datenfluss
`PlayHistoryPoller` (läuft **im Bot-Prozess**) fragt Navidrome-`playCount` ab und
schreibt den Verlauf je Navidrome-Benutzer; `StatisticsCalculator` wertet ihn aus.
Ohne laufenden Bot entstehen keine neuen Daten. Der Verlauf bleibt vollständig
erhalten, alte Einträge werden nicht automatisch gelöscht.

## API
| Methode & Route | Zweck | Mindestrolle |
|---|---|---|
| `GET /api/v1/statistics/me` | Top-Listen, Höraktivität | USER |
| `GET /api/v1/statistics/me/genres`, `/music-dna`, `/timeline`, `/recap` | Auswertungen | USER |
| `GET /api/v1/music-intelligence/artist-covers` | Artist-Bilder zuordnen | USER |
| `GET /api/v1/statistics/{navidrome_username}` | fremde Statistik | ADMIN |

Der eigene Navidrome-Benutzer kommt aus `data/user_data.json`
(`services/user_data.py::get_navidrome_user()`); ohne Zuordnung gibt es keine Daten.

## Implementierung
`routers/statistics.py`, `services/statistik_service.py`, `services/statistik/`,
`static/pages/statistics_widgets.js` (gemeinsame Ranglisten, Ring, SVG-Diagramme),
`statistics.js` (Übersicht), `statistics_recap.js` (Laden, Zusammenfassung),
`statistics_recap_details.js` (Musikprofil, Entwicklung).

## Berechtigungen und Fehlerverhalten
Eigene Statistik: USER. Fremde Statistik: ADMIN.

- `404 NAVIDROME_USER_NOT_CONFIGURED`: dem Konto ist kein Navidrome-Benutzer zugeordnet.

Allgemeines Verhalten bei `401`/`403` und Netzwerkfehlern:
[Control Center](../CONTROL_CENTER.md#fehlerverhalten).

## Tests
`tests/test_control_center_statistics_api.py`, `…_statistics_page.py`,
`tests/test_control_center_music_intelligence.py` (Reiter „Rückblick“),
`tests/test_statistics_dashboard_data.py`, `tests/test_play_history_poller.py`
