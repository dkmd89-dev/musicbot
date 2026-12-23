# Control Center — Health & Repair

[Hauptdokumentation](../CONTROL_CENTER.md) · [API-Referenz](../API_REFERENCE.md) · [Index](../INDEX.md)

## Zweck
`/health`: Health-Score und -Verlauf, offene und akzeptierte Findings, Reparaturpläne,
Reparatur-Jobs, Historie und Album-Konsistenz.

Fachlogik: [Library Health](../LIBRARY_HEALTH.md) und
[Library Repair](../LIBRARY_REPAIR.md). Diese Seite beschreibt nur die Web-Anbindung.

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

## Tests
`tests/test_control_center_health_*.py`, `…_findings_api.py`, `…_repair_api.py`,
`…_repair_history_api.py`, `…_album_page.py`
