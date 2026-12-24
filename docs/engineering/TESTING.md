# MusicBot — Testen

[Index](../INDEX.md) · Status: **CURRENT** · Verbindliche Regeln: `CLAUDE.md` §6–§9

## Ausführen
```bash
pip install -r requirements-dev.txt     # pytest selbst muss vorhanden sein
python3 -m pytest tests/test_<thema>.py -q
python3 -m pytest tests/ -q             # Vollsuite, rund 20 Minuten
```

Reihenfolge je Änderung: gezielte Tests → Regressionstests → thematische Gruppe.
Die **Vollsuite führt der Nutzer aus**.

## Stand
Letzte Full-Suite-Zahl und Freeze-Stand: aktuelle
[Engineering Baseline](MusicBot_ENGINEERING_BASELINE_v14.md).

## Aufbau
| Muster | Bereich |
|---|---|
| `tests/test_control_center_*.py` | Web-API und Seiten |
| `tests/test_*_characterization.py` | dokumentiertes Ist-Verhalten |
| `tests/test_services_layer_boundary.py` | `services/` ohne Telegram-Bezug |
| `tests/conftest.py` | leitet Library- und Mapping-Pfade auf temporäre Verzeichnisse um |

## Regeln
- Produktionsklassen importieren, nicht nachbauen.
- Externe Dienste (MusicBrainz, Genius, Last.fm, Navidrome, Telegram) faken.
- Fehler zuerst reproduzieren, dann beheben, Regressionstest behalten.

## Bekannte Einschränkung
Ein Teil der Tests liest Dateien unter `mapping/`. Diese sind nicht versioniert;
in einem frischen Checkout sind solche Tests nicht reproduzierbar.
