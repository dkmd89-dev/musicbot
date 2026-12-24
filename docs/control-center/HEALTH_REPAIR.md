# Control Center — Health & Repair

[Hauptdokumentation](../CONTROL_CENTER.md) · [API-Referenz](API_REFERENCE.md) · [Index](../INDEX.md)

## Zweck
`/health`: Health-Score und -Verlauf, offene und akzeptierte Findings, Reparaturpläne,
Reparatur-Jobs, Historie und Album-Konsistenz.

Fachlogik: [Library Health](../library/LIBRARY_HEALTH.md) und
[Library Repair](../library/LIBRARY_REPAIR.md). Diese Seite beschreibt nur die Web-Anbindung.

## Implementierung
`templates/health.html`, `static/pages/health.js`, `health_album.js`;
`routers/health.py`, `findings.py`, `repair.py`, `jobs.py`.

## Aktionen
| Aktion | Route (Präfix `/api/v1`) |
|---|---|
| Health-Scan | `POST jobs/health-scan` |
| Findings akzeptieren / prüfen / zurücknehmen | `POST library/findings/{id}/accept\|review\|unaccept` |
| Sichere Reparaturen | `POST jobs/repair-safe-automatic` |
| MusicBrainz-IDs, Cover, Metadaten | `POST jobs/repair-level3`, `repair-cover`, `repair-metadata` |
| Album-Cover / Release-ID vereinheitlichen | `POST jobs/repair-album-cover`, `repair-album-release-id` |
| Pläne und Historie | `GET library/repair-plan…`, `library/repairs/history\|statistics` |

Alle Aktionen: ADMIN. `GET library/health/cached` und `score-history`: USER.
Reparaturläufe sind durch einen gemeinsamen Repair-Lock gegen Parallelität mit
Bot und CLI geschützt (`services/library_repair/run_tracking.py`).

## Berechtigungen und Fehlerverhalten
Health-Report und Score-Verlauf: USER. Findings, Pläne und Reparaturen: ADMIN.

- `404 LIBRARY_REPORT_MISSING`: noch kein Health-Report gespeichert.
- `404 FINDING_NOT_FOUND`, `409 ALREADY_OPEN`, `422 REASON_REQUIRED`/`INVALID_REVIEW_STATUS`, `500 FINDINGS_REGISTRY_INVALID`: Findings.
- `422 CONFIRMATION_REQUIRED`, `REPORT_SCANNED_AT_REQUIRED`, `ALBUM_FIELD_REQUIRED`: Reparatur-Job ohne nötige Angaben.
- `500 …_PLAN_FAILED`: Reparaturplan konnte nicht erstellt werden.

Allgemeines Verhalten bei `401`/`403` und Netzwerkfehlern:
[Control Center](../CONTROL_CENTER.md#fehlerverhalten).

## Tests
`tests/test_control_center_health_*.py`, `…_findings_api.py`, `…_repair_api.py`,
`…_repair_history_api.py`, `…_album_page.py`
