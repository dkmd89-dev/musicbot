# Control Center — Statistics

[Hauptdokumentation](../CONTROL_CENTER.md) · [API-Referenz](API_REFERENCE.md) · [Index](../INDEX.md)

## Zweck
`/statistics`: eigene Hörstatistiken, Genres, Music DNA, Timeline und Rückblick.

Die Seite hat zwei Reiter: **Übersicht** (mit Zeitraum-Auswahl) und **Rückblick**
(eigene Filter Jahr/Monat, lädt beim ersten Öffnen).

Der Rückblick zeigt Kennzahlen mit Vergleich zur Vorperiode, die Nummer 1 je
Kategorie, eine Bestenliste (Reiter Artists, Tracks, Alben), Genres,
BPM-Verteilung, neu entdeckte Artists und die Entwicklung je Monat. Alle Werte
kommen aus `/recap`; nur die prozentuale Veränderung rechnet der Browser.

## Datenfluss
`PlayHistoryPoller` (läuft **im Bot-Prozess**) fragt Navidrome-`playCount` ab und
schreibt den Verlauf je Navidrome-Benutzer; `StatisticsCalculator` wertet ihn aus.
Ohne laufenden Bot entstehen keine neuen Daten. Der Verlauf bleibt vollständig
erhalten, alte Einträge werden nicht automatisch gelöscht.

## API
| Methode & Route | Zweck | Mindestrolle |
|---|---|---|
| `GET /api/v1/statistics/me` | Top-Listen | USER |
| `GET /api/v1/statistics/me/genres`, `/music-dna`, `/timeline`, `/recap` | Auswertungen | USER |
| `GET /api/v1/statistics/{navidrome_username}` | fremde Statistik | ADMIN |

Der eigene Navidrome-Benutzer kommt aus `data/user_data.json`
(`services/user_data.py::get_navidrome_user()`); ohne Zuordnung gibt es keine Daten.

## Implementierung
`routers/statistics.py`, `services/statistik_service.py`, `services/statistik/`,
`static/pages/statistics.js`, `statistics_recap.js`.

## Berechtigungen und Fehlerverhalten
Eigene Statistik: USER. Fremde Statistik: ADMIN.

- `404 NAVIDROME_USER_NOT_CONFIGURED`: dem Konto ist kein Navidrome-Benutzer zugeordnet.

Allgemeines Verhalten bei `401`/`403` und Netzwerkfehlern:
[Control Center](../CONTROL_CENTER.md#fehlerverhalten).

## Tests
`tests/test_control_center_statistics_api.py`, `…_statistics_page.py`,
`tests/test_control_center_music_intelligence.py` (Reiter „Rückblick“),
`tests/test_play_history_poller.py`
