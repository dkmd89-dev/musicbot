# Control Center — Navidrome

[Hauptdokumentation](../CONTROL_CENTER.md) · [API-Referenz](API_REFERENCE.md) · [Index](../INDEX.md)

## Zweck
`/navidrome`: Musik-Bereich mit Regalen, Suche, Detailseiten (Hash-Routing),
Favoriten, Playlists und Player.

## Implementierung
| Teil | Datei |
|---|---|
| Seite | `templates/navidrome.html`, `static/pages/navidrome.js` |
| Player | `templates/_player.html`, `static/pages/navidrome_player.js`; auch auf `/discover` eingebunden, die Warteschlange ist dieselbe |
| Router | `routers/navidrome.py` |
| Client | `services/clients/navidrome_api.py` |

## Funktionsumfang
Status und Scan (Scan nur ADMIN); Artists, Alben, Genres, Songs; Suche, Zufall,
Neuzugänge; Favoriten; Scrobble; Playlists anlegen, umbenennen, löschen, Songs
hinzufügen; Cover und Audio-Stream (Range-fähig) als Proxy. Vollständige Routen:
[API-Referenz](API_REFERENCE.md).

## Sicherheit
Die Navidrome-Zugangsdaten bleiben serverseitig. Alle Nutzer arbeiten mit dem einen
konfigurierten Navidrome-Konto (`NAVIDROME_USER`) — Favoriten und Playlists sind
damit gemeinsam. Mindestrolle: USER.

## Berechtigungen und Fehlerverhalten
Lesen, Favoriten, Playlists, Stream: USER. Scan auslösen: ADMIN.

- `422 NAVIDROME_SCAN_CONFIG_ERROR`, `504 NAVIDROME_SCAN_TIMEOUT`: Scan.
- Weitere Fehler der Navidrome-Anfrage werden mit Status aus dem Router durchgereicht.

Allgemeines Verhalten bei `401`/`403` und Netzwerkfehlern:
[Control Center](../CONTROL_CENTER.md#fehlerverhalten).

## Tests
`tests/test_control_center_navidrome_*.py`

Telegram-Gegenstück: [Navidrome-Menü](../telegram/NAVIDROME_MENU.md).
