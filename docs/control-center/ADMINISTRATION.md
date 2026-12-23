# Control Center — Administration

[Hauptdokumentation](../CONTROL_CENTER.md) · [API-Referenz](../API_REFERENCE.md) · [Index](../INDEX.md)

## Zweck
`/admin`: Nutzer und Rollen, Backups, Wartungsmodus, Bot-Neustart, System-Status,
Laufzeit-Snapshot und Duplikat-Cache. Mindestrolle: ADMIN.

## Funktionsumfang
| Funktion | Route (Präfix `/api/v1/admin`) | Service |
|---|---|---|
| Nutzer anlegen, Rolle, Rechte, Navidrome-Zuordnung, löschen | `users…`, `web-users` | `services/user_admin.py`, `user_data.py` |
| Backups (Bot, Library) | `backups` | `services/backup_admin.py` |
| Wartungsmodus | `maintenance` | `services/bot_maintenance.py` |
| Bot-Neustart | `system/restart` | `utils/bot_restart_trigger.py` (systemd) |
| System-Status | `system/status` | `services/system_status.py` |
| Laufzeit-Snapshot (Fehler, Duplikat-Zähler), read-only | `runtime-snapshot` | `services/bot_runtime_snapshot.py` |
| Duplikat-Cache: Statistik, leeren | `duplicates/…` | `services/duplicate/admin.py` |

## Sicherheit
- `OWNER` kann nicht per Web vergeben werden (`403 OWNER_PROMOTION_DENIED`).
- Schreibende Aktionen prüfen den Origin.
- Fehlerstatistik zurücksetzen geht nur über Telegram.

## Implementierung
`templates/admin.html`, `static/pages/admin.js`; `routers/admin.py`,
`admin_operations.py`, `admin_runtime.py`, `admin_duplicates.py`.

## Berechtigungen und Fehlerverhalten
Alle Routen: ADMIN.

- `403 OWNER_PROMOTION_DENIED`: Rolle `OWNER` sollte per Web vergeben werden.
- `404 USER_NOT_FOUND`, `409 USER_ALREADY_EXISTS`, `422 USER_VALIDATION_ERROR`, `500 USER_DATA_WRITE_FAILED`: Nutzerverwaltung.
- `404 BACKUP_NOT_FOUND`, `422 INVALID_BACKUP_FILENAME`/`INVALID_BACKUP_TYPE`: Backups.
- `422 CONFIRMATION_REQUIRED`: Duplikat-Cache ohne Bestätigung geleert.

Allgemeines Verhalten bei `401`/`403` und Netzwerkfehlern:
[Control Center](../CONTROL_CENTER.md#fehlerverhalten).

## Tests
`tests/test_control_center_admin_*.py`, `…_runtime_snapshot_api.py`
