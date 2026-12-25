# Control Center — Downloads

[Hauptdokumentation](../CONTROL_CENTER.md) · [API-Referenz](API_REFERENCE.md) · [Index](../INDEX.md)

## Zweck
`/downloads`: einen Download starten, laufende Jobs verfolgen und abbrechen, den
gemeinsamen Download-Verlauf sehen.

## Implementierung
| Teil | Datei |
|---|---|
| Seite | `templates/downloads.html`, `static/pages/downloads.js` |
| Router | `routers/jobs.py` (`start_download_job`, `get_own_download_job`, `cancel_own_download_job`), `routers/downloads.py` |
| Pipeline | dieselbe wie Telegram: `services/downloader/download_pipeline_core.py`, siehe [Download](../music-pipeline/DOWNLOAD.md) |
| Verlauf | `services/downloader/download_history.py::DownloadHistoryStore` |

## API
| Methode & Route | Zweck | Mindestrolle |
|---|---|---|
| `POST /api/v1/jobs/download` | Download-Job starten | USER |
| `GET /api/v1/jobs/download/{job_id}` | eigenen Job abfragen | USER |
| `POST /api/v1/jobs/download/{job_id}/cancel` | eigenen Job abbrechen | USER |
| `GET /api/v1/downloads/history` | Verlauf, chat-übergreifend | ADMIN |

## Regeln
- Nur YouTube-Domains.
- Höchstens `MAX_CONCURRENT_DOWNLOADS` (3) gleichzeitig, **prozessübergreifend** mit
  dem Bot (`services/downloader/download_concurrency.py`). Ein nach Absturz oder
  Server-Neustart verwaister Slot wird beim nächsten Download automatisch
  freigegeben; der Slot eines laufenden Prozesses nie.
- Duplikat-Cache und Verlauf sind mit dem Bot geteilt; der „in Bearbeitung“-Schutz
  gilt nur innerhalb eines Prozesses ([Findings](../FINDINGS_INDEX.md)).
- Der Job-Verlauf ist nach einem Neustart des Web-Dienstes leer, der
  Download-Verlauf bleibt.

## Berechtigungen und Fehlerverhalten
Starten, abfragen, abbrechen: USER (nur eigene Jobs). Verlauf: ADMIN.

- `422 URL_NOT_SUPPORTED`: keine unterstützte URL.
- `404 JOB_NOT_FOUND`: Job unbekannt, etwa nach einem Neustart des Web-Dienstes.

Allgemeines Verhalten bei `401`/`403` und Netzwerkfehlern:
[Control Center](../CONTROL_CENTER.md#fehlerverhalten).

## Tests
`tests/test_control_center_download_jobs.py`, `…_downloads_api.py`,
`…_downloads_page.py`
