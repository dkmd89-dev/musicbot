# MusicBot — Control Center

[Index](INDEX.md) · Status: **CURRENT**

## Zweck

Das Control Center ist die Web-Oberfläche von MusicBot: ein FastAPI-Dienst, der als
**eigener Prozess neben `bot.py`** läuft und dieselben `services/`-Funktionen nutzt
wie der Telegram-Bot. Es enthält keine eigene Fachlogik.

## Architektur

```text
Browser (Jinja2-Seite + Vanilla JS, Tabler 1.5.1 lokal)
   ↓ /api/v1/…
control_center/app.py        App-Factory, Router, Fehlerformat, Static Files
control_center/routers/      dünne Orchestrierung
control_center/schemas/      Pydantic-Request-/Response-Modelle
control_center/dependencies.py  Login, Session, Rollen, Same-Origin
   ↓
services/  →  utils/, services/clients/
```

| Verzeichnis | Inhalt |
|---|---|
| `control_center/templates/` | Seiten; `_base.html` = Shell und Navigation, `_icons.html` = SVG-Sprite |
| `control_center/static/` | `common.js`, `common.css`, `pages/<seite>.js`, `vendor/tabler/`; ausgeliefert über `static_files.py` mit `Cache-Control: no-cache`, damit Browser nach einem Update keine alten Dateien verwenden |
| `control_center/root_path.py` | Betrieb unter einem Subpath (`X-Forwarded-Prefix`) |
| `control_center/_library_scan.py` | frischer Library-Health-Scan für Health-, Repair- und Metadata-Router |

## Start und Betrieb

```bash
python3 -m uvicorn control_center.app:app --host 127.0.0.1 --port 8420
```

Produktiv als systemd-Unit `control-center.service` (siehe
[Infrastruktur](INFRASTRUCTURE.md)), von außen über nginx
([Reverse Proxy](infrastructure/REVERSE_PROXY.md)). Eigene Logdatei
`control_center.log`, damit nicht zwei Prozesse `bot.log` rotieren.

## Authentifizierung und Berechtigungen

| Punkt | Verhalten |
|---|---|
| Login | Telegram-Login-Widget (HMAC-Prüfung, max. 24 h alt) oder Navidrome-Benutzer (nur vom Admin freigeschaltet, höchstens `ADMIN`) |
| Session | signiertes Cookie `cc_session`, 7 Tage, `HttpOnly`, `Secure`, `SameSite=strict`; kein serverseitiger Session-Speicher |
| Signaturschlüssel | aus `BOT_TOKEN` abgeleitet — eine Token-Rotation beendet alle Sessions |
| Rollen | `PUBLIC < USER < MODERATOR < ADMIN < OWNER`, serverseitig je Router geprüft |
| Login-Schutz | höchstens 5 Fehlversuche je Benutzer und je IP in 15 Minuten (`429`) |
| Entwicklung | `CONTROL_CENTER_DEV_AUTH_BYPASS=true` behandelt jede Anfrage als Owner — nie in erreichbaren Umgebungen |

Einschränkung: Abmelden löscht nur das Cookie im Browser; eine vorher kopierte
Cookie-Kopie bleibt bis zum Ablauf gültig.

## Seiten

Die HTML-Routen (`routers/ui.py`) sind ohne Anmeldung abrufbar und enthalten keine
Nutzdaten; die Daten kommen über die geschützte API.

| Route | Bereich | Dokumentation |
|---|---|---|
| `/` | Übersicht | [Overview](control-center/OVERVIEW.md) |
| `/downloads` | Downloads | [Downloads](control-center/DOWNLOADS.md) |
| `/library` (`/metadata` leitet dorthin um) | Library | [Library](control-center/LIBRARY.md) |
| `/library/{artist}` | Artist-Detail | [Artist](control-center/LIBRARY_ARTIST.md) |
| `/statistics` | Statistiken | [Statistics](control-center/STATISTICS.md) |
| `/navidrome` | Musik-Bereich | [Navidrome](control-center/NAVIDROME.md) |
| `/bpm-analyzer`, `/discover` (`/discovery` und `/smart-playlists` leiten dorthin um) | Music Intelligence | [Music Intelligence](MUSIC_INTELLIGENCE.md), [BPM Analyzer](music-intelligence/BPM_ANALYZER.md) |
| `/health` | Health und Reparatur | [Health & Repair](control-center/HEALTH_REPAIR.md) |
| `/mappings`, `/artist-genres` | Genre-Verwaltung | [Mappings](control-center/MAPPINGS.md) |
| `/artist-identity/…` (`/mapping-checks/artist-overrides`, `…/known-artists`, `…/case-preserve` leiten dorthin um) | Artist-Identität | [Mappings](control-center/MAPPINGS.md), Abschnitt 12 |
| `/mapping-checks` | Mapping Checks (inkl. Genre-Analyse, `?tab=genres`) | [Mappings](control-center/MAPPINGS.md), Abschnitt 2 |
| `/auto-learn/…` (inkl. `/auto-learn/overview`) | Auto Learn | [Auto Learn](control-center/AUTO_LEARN.md) |
| `/logs`, `/logger` | Logs und Logger | [Logs](control-center/LOGS.md) |
| `/admin` | Administration | [Administration](control-center/ADMINISTRATION.md) |

## Jobs

Lang laufende Aktionen (Downloads, Scans, Reparaturen) sind **Jobs**:
`services/jobs/job_registry.py`, Status `PENDING → RUNNING → SUCCEEDED | FAILED |
CANCELLED`, höchstens 100 Ereignisse je Job. Die Seiten fragen
`GET /api/v1/jobs/{id}` ab. Die Registry liegt im Speicher des Web-Prozesses —
nach einem Neustart ist die Job-Liste leer.

## Übergreifende Regeln

- UI: [`UI_STANDARD.md`](control-center/UI_STANDARD.md) (normativ).
- API: [`API_REFERENCE.md`](control-center/API_REFERENCE.md).
- Alle URLs im Frontend über `apiUrl()`/`base_path` (Subpath-Betrieb).
- Bot und Control Center teilen Dateien; gemeinsam beschriebene Dateien werden mit
  `utils/file_lock.py::cross_process_lock` geschützt.
- Mapping-Änderungen wirken im Bot erst nach dessen Neustart.

## Fehlerverhalten
Gemeinsame Helfer in `control_center/static/common.js`; einzelne Seiten können
Meldungen selbst darstellen.

| Fall | Anzeige |
|---|---|
| `401` | Login-Ansicht |
| `403` | „Keine Berechtigung (Rolle reicht nicht).“ im betroffenen Bereich |
| `404` | Meldung der API im betroffenen Bereich (`_loadInto`) |
| `5xx`, Netzwerk | Fehlermeldung, je nach Aufrufer mit „Erneut versuchen“ |

Fehlercodes je Route: [API-Referenz](control-center/API_REFERENCE.md).

## Zugehörige Dokumentationen

| Dokumentation | Inhalt |
|---|---|
| [Overview](control-center/OVERVIEW.md) | Startseite |
| [Downloads](control-center/DOWNLOADS.md) | Download starten, Job-Verlauf |
| [Library](control-center/LIBRARY.md) | Metadaten-Werkstatt |
| [Artist](control-center/LIBRARY_ARTIST.md) | Artist-Detail und Metadaten-Editor |
| [Navidrome](control-center/NAVIDROME.md) | Musik hören, suchen, Playlists |
| [Statistics](control-center/STATISTICS.md) | Hörstatistiken |
| [Health & Repair](control-center/HEALTH_REPAIR.md) | Findings und Reparatur-Jobs |
| [Mappings](control-center/MAPPINGS.md) | Mapping-Prüfungen und -Verwaltung |
| [Auto Learn](control-center/AUTO_LEARN.md) | Gelernte Daten verwalten |
| [Logs](control-center/LOGS.md) | Log-Ansicht und Logger-Verwaltung |
| [Administration](control-center/ADMINISTRATION.md) | Nutzer, Backup, Wartung, Neustart |
| [Reverse Proxy](infrastructure/REVERSE_PROXY.md) | nginx und Subpath |
| [UI-Standard](control-center/UI_STANDARD.md) | verbindliche UI-Regeln |
| [API-Referenz](control-center/API_REFERENCE.md) | alle Endpunkte |
| [Template](engineering/DOCUMENTATION_TEMPLATE.md) | Vorlage für neue Detaildokumente |

Historie: [Architekturvorschlag](audits/CONTROL_CENTER_ARCHITECTURE_2026-09-15.md).
