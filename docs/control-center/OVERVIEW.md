# Control Center — Overview

[Hauptdokumentation](../CONTROL_CENTER.md) · [API-Referenz](../API_REFERENCE.md) · [Index](../INDEX.md)

## Zweck
Startseite (`/`): Zustand von Library und System auf einen Blick, mit Sprüngen in die
Fachseiten.

## Implementierung
| Teil | Datei |
|---|---|
| Seite | `control_center/templates/overview.html` |
| Skripte | `static/pages/overview.js`, `static/pages/overview_library.js` |

## Datenquellen
| Endpunkt | Anzeige | Mindestrolle |
|---|---|---|
| `GET /api/v1/library/health/cached` | Health-Score aus dem letzten Report (kein Scan) | USER |
| `GET /api/v1/library/findings/summary` | offene Findings | ADMIN |
| `GET /api/v1/library/repair-plan` | Reparaturvorschau | ADMIN |
| `GET /api/v1/downloads/history` | letzte Downloads | ADMIN |
| `GET /api/v1/admin/system/status` | Host-Ressourcen, Bot-Dienst | ADMIN |
| `GET /api/v1/navidrome/status` | Navidrome erreichbar | USER |
| `GET /api/v1/statistics/me/timeline` | „Heute gehört“ | USER |
| `GET /api/v1/music-intelligence/library-summary` | Library-Kennzahlen | USER |

## Verhalten
Kacheln, für die die Rolle nicht reicht, bekommen `403`; die Seite ist damit für
Nicht-Admins nur teilweise gefüllt. `GET /api/v1/library/repair-plan` startet einen
frischen Library-Scan und kann entsprechend lange dauern.

## Tests
`tests/test_control_center_overview_page.py`
