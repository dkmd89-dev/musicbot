# Control Center — Library

[Hauptdokumentation](../CONTROL_CENTER.md) · [API-Referenz](API_REFERENCE.md) · [Index](../INDEX.md)

## Zweck
`/library`: Einstieg in die Metadaten-Arbeit — Artists mit ihren Problemen,
Health-Kennzahlen, Suche und Sprung ins [Artist-Detail](LIBRARY_ARTIST.md).

## Implementierung
| Teil | Datei |
|---|---|
| Seite | `templates/library.html`, `static/pages/library.js` |
| Router | `routers/library_overview.py`, `routers/metadata.py`, `routers/health.py` |
| Datenquelle | der zuletzt gespeicherte Health-Report ([Library Health](../library/LIBRARY_HEALTH.md)) |

## API
| Methode & Route | Zweck |
|---|---|
| `GET /api/v1/library/artists-overview` | Artists mit Kennzahlen aus dem Report |
| `POST /api/v1/library/report/refresh` | Report neu erzeugen |
| `GET /api/v1/library/health/cached`, `…/score-history` | Score und Verlauf |
| `GET /api/v1/library/mapping-summary` | Mapping-Kennzahlen |
| `GET /api/v1/library/tracks`, `/artists`, `/albums` | Metadata-Browser mit **frischem** Scan |

## Verhalten und Grenzen
- Die Übersicht liest den gespeicherten Report; ist er veraltet, zeigt die Seite
  einen Hinweis und den Button „Report aktualisieren“.
- `tracks`, `artists` und `albums` scannen die Library neu und sind langsam;
  `library.js` ruft sie nur im Metadata-Browser der Seite auf.

## Berechtigungen und Fehlerverhalten
Übersicht, Metadata-Browser, Mapping-Kennzahlen und Report-Aktualisierung: ADMIN. Health-Score und -Verlauf: USER.

- `404 LIBRARY_REPORT_MISSING`: noch kein Health-Report gespeichert.
- `409 REPORT_REFRESH_RUNNING`: es läuft bereits eine Aktualisierung.
- `502 REPORT_REFRESH_FAILED`: Aktualisierung fehlgeschlagen.

Allgemeines Verhalten bei `401`/`403` und Netzwerkfehlern:
[Control Center](../CONTROL_CENTER.md#fehlerverhalten).

## Tests
`tests/test_control_center_library_page.py`, `…_library_overview.py`,
`…_metadata_api.py`
