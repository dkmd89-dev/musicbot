# Control Center — Logs und Logger

[Hauptdokumentation](../CONTROL_CENTER.md) · [API-Referenz](../API_REFERENCE.md) · [Index](../INDEX.md)

## Zweck
`/logs` zeigt Logzeilen aus `Config.LOG_DIR`; `/logger` verwaltet Log-Dateien und die
Logger-Konfiguration.

## Implementierung
| Teil | Datei |
|---|---|
| Log-Ansicht | `routers/logs.py`, `services/logs/reader.py`, `static/pages/logs.js` |
| Logger-Verwaltung | `routers/logger.py`, `services/logger_admin.py`, `static/pages/logger.js` |

## API (ADMIN)
| Methode & Route | Zweck |
|---|---|
| `GET /api/v1/logs` | Zeilen filtern, u. a. nach Job-ID |
| `GET /api/v1/admin/logger/files`, `/files/stats`, `/files/{name}` | Log-Dateien |
| `GET`, `PATCH /api/v1/admin/logger/config` | persistierte Konfiguration |
| `GET /api/v1/admin/logger/runtime-status` | Stand des laufenden Bots |
| `POST /api/v1/admin/logger/apply` | Konfiguration anwenden (höchstens alle 60 s) |

## Grenzen
Bot und Web-Dienst sind getrennte Prozesse: Konfigurationsänderungen wirken im Bot
erst nach dem Anwenden. Entwurfsgeschichte: `docs/audits/CC-LOGGER-*`.

## Berechtigungen und Fehlerverhalten
Alle Routen: ADMIN.

- `409 LOGGER_APPLY_BLOCKED`/`LOGGER_CONFIG_MISSING`: Konfiguration kann nicht angewendet werden.
- `429 LOGGER_APPLY_RATE_LIMITED`: Anwenden zu kurz hintereinander.

Allgemeines Verhalten bei `401`/`403` und Netzwerkfehlern:
[Control Center](../CONTROL_CENTER.md#fehlerverhalten).

## Tests
`tests/test_control_center_logs_api.py`, `…_logs_page.py`, `…_logger_api.py`,
`…_logging_startup.py`
