# services/clients/navidrome_api.py

import hashlib
import re
import asyncio
import logging
from typing import Any, Dict, List
from urllib.parse import quote
import subprocess
from pathlib import Path
import requests
from requests.exceptions import HTTPError, ConnectionError
from config import Config
from logger import (
    log_handler_error,
    log_handler_info,
    log_handler_debug,
    log_handler_warning,
    get_module_logger,
)

from config import get_config
from functools import lru_cache

# ===== LOGGER AUF ERROR SETZEN (nur Fehler protokollieren) =====
_navidrome_logger = get_module_logger("NavidromeAPI")
_navidrome_logger.logger.setLevel(logging.ERROR)


@lru_cache(maxsize=1)
def _get_navidrome_config():
    """Cached Config-Instanz für Navidrome-Zugriffe"""
    return get_config()


_CREDENTIAL_QUERY_PARAM_RE = re.compile(r"([?&][up]=)[^&\s]*")


def _scrub_credentials(text: str) -> str:
    """
    Entfernt u=/p=-Query-Parameter (Subsonic-Auth) aus einem String.

    requests.Response.raise_for_status() sowie die von requests/urllib3
    ausgeloesten Connection-/Request-Exceptions formatieren ihre
    Fehlermeldung u.a. als "... for url: <response.url>" bzw. betten die
    vollstaendige Request-URL in ihre eigene str()-Repraesentation ein.
    Da full_params (u/p im Klartext) als params= an requests.get()
    uebergeben wird, landet das Navidrome-Passwort dadurch unmaskiert im
    Exception-String - unabhaengig von der bereits vorhandenen
    Maskierung der Erfolgsfall-Logzeile weiter oben.
    """
    if not text:
        return text
    return _CREDENTIAL_QUERY_PARAM_RE.sub(r"\1***", text)


# Navidrome liefert für Künstler ohne Bild dieses eingebaute Standardbild aus, in
# jeder Größe Byte für Byte gleich und ohne Kennzeichnung in der Antwort. Ändert
# eine neue Navidrome-Version das Bild, erscheint es wieder wie ein echtes.
_ARTIST_PLACEHOLDER_SHA256 = "521259c652af6d43cb124876106258d93b6b6f7fbe7ad2c73e8345875afe4dcf"


def is_artist_placeholder(image: bytes) -> bool:
    """Ob das Bild nur Navidromes Standardbild für Künstler ohne Foto ist."""
    return hashlib.sha256(image).hexdigest() == _ARTIST_PLACEHOLDER_SHA256


class NavidromeAPI:
    """
    Kapselt alle Interaktionen mit der Subsonic-API von Navidrome:
    Authentifizierung, URL-Erstellung, asynchrone API-Anfragen.

    ARCH-009 Phase 8: reiner externer Integrationsadapter, verschoben nach
    services/clients/ (aus api/navidrome_api.py, 1:1 übernommen). Enthält
    ausschließlich echte Navidrome-Subsonic-API-Kommunikation - keine
    Telegram-Präsentation (seit ARCH-009 Phase 5), keine fachliche
    Orchestrierung (liegt in den Consumern), keine lokale Subprocess-/
    Docker-Steuerung. `execute_scan()` ist bewusst NICHT Teil dieser
    Klasse - bleibt als eigenständiger Rest in `api/navidrome_api.py`
    (delegiert an `NavidromeScanTrigger`, keine echte API-Kommunikation,
    siehe docs/archive/arch/MusicBot_ARCH-009_Phase8_Zielverschiebung_ServicesClients_Analyse.md).

    ARCH-009 Phase 7: instanziierbar mit injizierbarer Config (DI) statt
    einer rein statischen Klasse. `NavidromeAPI()` ohne Argumente verhält
    sich unverändert wie zuvor (nutzt dieselbe globale Config-Singleton-
    Instanz über `_get_navidrome_config()`). `_auth_params` wird in
    `__init__()` gebaut (pro Instanz) statt beim Modul-Import als
    Klassenattribut - die zurückgegebenen Werte sind identisch, da
    `NAVIDROME_USER`/`NAVIDROME_PASS` `@property`s auf `Config` sind, die
    live aus der Umgebung lesen.

    `NAVIDROME_REQUEST_TIMEOUT` und `Config.mask_sensitive()` bleiben
    bewusst an die globale `Config`-Klasse gebunden (nicht an
    `self.config`) - unverändert seit vor der Phase-7-Migration, da für
    die DI-Umstellung nur `_auth_params`/`NAVIDROME_URL` tatsächlich
    instanzspezifisch werden mussten.
    """

    def __init__(self, config=None):
        self.config = config or _get_navidrome_config()
        self._auth_params = {
            "u": self.config.NAVIDROME_USER,
            "p": self.config.NAVIDROME_PASS,
            "v": "1.16.1",
            "c": "telegram-bot",
            "f": "json",
        }

    def _build_url(self, endpoint: str) -> str:
        log_handler_debug(
            f"Erstelle URL für Endpunkt: {endpoint}", context="NavidromeAPI"
        )
        url = self.config.NAVIDROME_URL
        if not url:
            raise ValueError("NAVIDROME_URL ist nicht konfiguriert!")
        return f"{url.rstrip('/')}/rest/{quote(endpoint)}.view"

    def make_request(self, endpoint, params=None):
        """Führt eine HTTP-Anfrage an die Navidrome API aus."""
        url = self._build_url(endpoint)
        full_params = {**self._auth_params, **(params or {})}

        safe_params = {
            **full_params,
            "u": Config.mask_sensitive(full_params.get("u", "")),
            "p": Config.mask_sensitive(full_params.get("p", "")),
        }
        log_handler_info(
            f"Sende Anfrage an URL: {url}, mit Params: {safe_params}",
            context="NavidromeAPI",
        )

        try:
            response = requests.get(
                url,
                params=full_params,
                timeout=getattr(Config, "NAVIDROME_REQUEST_TIMEOUT", 15),
            )
            response.raise_for_status()

            log_handler_debug(
                f"Antwort erhalten, Status: {response.status_code}, Inhalt (gekürzt): {str(response.json())[:200]}...",
                context="NavidromeAPI",
            )
            return response.json()
        except HTTPError as http_err:
            safe_msg = _scrub_credentials(str(http_err))
            log_handler_error(
                f"Fehler bei HTTP-Anfrage an Navidrome API ({endpoint}): "
                f"{safe_msg} für URL: {url}",
                context="NavidromeAPI",
            )
            # Weder das Original-Objekt weiterreichen (raise http_err) noch
            # exc_info=True/`from http_err` verwenden: requests haengt die
            # vollstaendige Request-URL (inkl. Klartext-Passwort aus
            # full_params) sowohl in die Exception-Message als auch in jede
            # daraus formatierte Traceback-/Chaining-Ausgabe ein - `from
            # None` verhindert, dass ein spaeteres exc_info=True beim
            # Aufrufer das Original-Objekt (und damit das Passwort) doch
            # noch ausgibt. Kein Aufrufer unterscheidet nach Exception-Typ
            # (repo-weit geprueft), daher ist RuntimeError unkritisch.
            raise RuntimeError(safe_msg) from None
        except ConnectionError as conn_err:
            safe_msg = _scrub_credentials(str(conn_err))
            log_handler_error(
                f"Verbindungsfehler zur Navidrome API ({endpoint}): {safe_msg}",
                context="NavidromeAPI",
            )
            raise RuntimeError(safe_msg) from None
        except Exception as err:
            safe_msg = _scrub_credentials(str(err))
            log_handler_error(
                safe_msg,
                context=f"NavidromeAPI (unerwarteter Fehler bei Anfrage an {endpoint})",
            )
            # exc_info=True bewusst entfernt: haette hier denselben Effekt
            # wie oben beschrieben (Traceback des Original-`err` haengt
            # dessen unmaskierte str()-Repraesentation an, auch wenn die
            # geloggte `msg` selbst bereits sicher ist).
            raise RuntimeError(safe_msg) from None

    async def check_connection(self) -> bool:
        """Überprüft, ob die Navidrome API erreichbar ist."""
        log_handler_info(
            "Überprüfe Verbindung zur Navidrome API.", context="NavidromeAPI"
        )
        try:
            response = await asyncio.to_thread(self.make_request, "ping")
            is_ok = response.get("subsonic-response", {}).get("status") == "ok"
            log_handler_info(f"Verbindung 'ok': {is_ok}", context="NavidromeAPI")
            return is_ok
        except Exception as e:
            log_handler_error(
                e,
                context="NavidromeAPI (Verbindungstest fehlgeschlagen)",
                exc_info=True,
            )
            return False

    async def get_artists(self) -> List[Dict[str, Any]]:
        """Ruft eine Liste aller Künstler ab."""
        log_handler_info("Rufe alle Künstler ab.", context="NavidromeAPI")
        response = await asyncio.to_thread(self.make_request, "getArtists")
        artists = []
        if (
            "subsonic-response" in response
            and "artists" in response["subsonic-response"]
            and "index" in response["subsonic-response"]["artists"]
        ):
            for index_entry in response["subsonic-response"]["artists"]["index"]:
                if "artist" in index_entry:
                    artists.extend(index_entry["artist"])
        log_handler_info(f"{len(artists)} Künstler gefunden.", context="NavidromeAPI")
        return artists

    # ======================================================================
    # KORREKTUR: get_now_playing gibt jetzt eine LISTE aller aktiven
    # Wiedergaben zurück, nicht nur die erste.
    # KEINE INFO-LOGS MEHR – NUR FEHLER WERDEN PROTOKOLLIERT
    # ======================================================================
    async def get_now_playing(self) -> List[Dict[str, Any]]:
        """
        Ruft ALLE aktuell spielenden Titel und die zugehörigen Nutzer ab.
        Gibt eine Liste von Wiedergabe-Wörterbüchern zurück.
        """
        # KEINE log_handler_info mehr – still, wenn keine aktiven Plays
        response = await asyncio.to_thread(self.make_request, "getNowPlaying")

        all_playing_data = []

        if (
            "subsonic-response" in response
            and "nowPlaying" in response["subsonic-response"]
        ):
            entries = response["subsonic-response"]["nowPlaying"].get("entry", [])

            # Subsonic gibt bei nur einem Eintrag ein Objekt statt einer Liste zurück
            if not isinstance(entries, list):
                entries = [entries]

            for entry in entries:
                song_info = entry.get("song", entry)
                user = entry.get("username", "Unbekannter Nutzer")

                if isinstance(song_info, dict):
                    now_playing_data = {
                        "song": {
                            "title": song_info.get("title", "N/A"),
                            "artist": song_info.get("artist", "N/A"),
                            "album": song_info.get("album", "N/A"),
                            "duration": entry.get("duration"),
                            "id": song_info.get("id", "N/A"),
                            # NAV-F8: rohe Subsonic-Genre-Felder unveraendert
                            # durchgereicht (reiner Integrationsadapter, keine
                            # Interpretation hier) - "genre" (einzelner
                            # String, z.B. "Hip Hop") UND "genres"
                            # (strukturierte Liste, z.B.
                            # [{"name": "Hip Hop"}, {"name": "Deutschrap"}]),
                            # je nach Navidrome-Version/-Konfiguration
                            # vorhanden oder nicht. Vorher wurden beide
                            # Felder hier stillschweigend verworfen, wodurch
                            # PlayHistoryPoller nie eine Chance hatte, sie zu
                            # erfassen.
                            "genre": song_info.get("genre", ""),
                            "genres": song_info.get("genres", []),
                        },
                        "user": user,
                        "player": entry.get("playerName", "N/A"),
                    }
                    all_playing_data.append(now_playing_data)

        # Auch hier KEINE Meldung mehr, wenn keine Daten vorhanden
        return all_playing_data

    async def search(self, query: str, song_count: Optional[int] = None) -> Dict[str, Any]:
        """Führt eine Suche durch. Ohne `song_count` liefert Navidrome höchstens 20 Songs."""
        log_handler_info(f"Suche nach: {query}", context="NavidromeAPI")
        params: Dict[str, Any] = {"query": query}
        if song_count is not None:
            params["songCount"] = song_count
        response = await asyncio.to_thread(self.make_request, "search3", params)
        return response.get("subsonic-response", {}).get("searchResult3", {})

    def fetch_cover_art(self, cover_id: str, size: int = 300) -> "tuple[bytes, str]":
        """Holt Cover-Art-Bytes direkt von Navidrome (Subsonic getCoverArt).

        Nutzt denselben Auth-/URL-Pfad wie make_request(), liefert aber
        den rohen Response-Body (Bytes) statt JSON - Cover sind Binaerdaten.
        Rueckgabe: (bytes, content_type).
        """
        url = self._build_url("getCoverArt")
        full_params = {**self._auth_params, "id": cover_id, "size": size}
        response = requests.get(
            url,
            params=full_params,
            timeout=getattr(Config, "NAVIDROME_REQUEST_TIMEOUT", 15),
        )
        response.raise_for_status()
        return response.content, response.headers.get("Content-Type", "image/jpeg")

    def open_stream(self, song_id: str, range_header: "str | None" = None) -> "requests.Response":
        """Öffnet den Audio-Stream eines Songs (Subsonic stream, format=raw).

        Liefert die noch nicht gelesene requests.Response (stream=True), damit
        der Aufrufer die Bytes stückweise weiterreichen kann (Control-Center-
        Player). format=raw = keine Transkodierung, damit Range-Anfragen
        (Spulen) funktionieren. range_header wird unverändert an Navidrome
        weitergegeben.

        Der Aufrufer MUSS die Response schließen und prüft status_code selbst -
        bewusst kein raise_for_status(): dessen Fehlermeldung enthielte die
        Request-URL samt u=/p= (Klartext-Passwort, siehe _scrub_credentials).
        Verbindungsfehler werden maskiert und ohne Original-Exception als
        RuntimeError geworfen.
        """
        url = self._build_url("stream")
        params = {**self._auth_params, "id": song_id, "format": "raw"}
        headers = {"Range": range_header} if range_header else {}
        try:
            return requests.get(
                url,
                params=params,
                headers=headers,
                stream=True,
                timeout=getattr(Config, "NAVIDROME_REQUEST_TIMEOUT", 15),
            )
        except Exception as err:  # noqa: BLE001 - Netzwerk/Timeout -> maskiert weiterreichen
            raise RuntimeError(_scrub_credentials(str(err))) from None



# ─────────────────────────────────────────────────────────────────────────
# Control-Center-Login mit Navidrome-Benutzer (Web-Paritäts-Backlog 9,
# 2026-09-28). Bewusst NICHT über make_request()/Subsonic u=/p=: dort steht
# das Passwort als Query-Parameter in der URL. Navidromes eigener
# Login-Endpunkt POST /auth/login nimmt die Zugangsdaten im JSON-Body.
# Das Passwort erscheint nie in einer URL, einem Log oder einer Exception.
# ─────────────────────────────────────────────────────────────────────────

CREDENTIALS_OK = "ok"
CREDENTIALS_INVALID = "invalid"
CREDENTIALS_UNAVAILABLE = "unavailable"


def verify_navidrome_credentials(username: str, password: str, *, config=None) -> str:
    """Prüft Navidrome-Zugangsdaten über POST {NAVIDROME_URL}/auth/login.

    Rückgabe: CREDENTIALS_OK (200), CREDENTIALS_INVALID (401/403) oder
    CREDENTIALS_UNAVAILABLE (nicht konfiguriert, nicht erreichbar, Timeout,
    sonstiger Status). Wirft nie - weder Benutzername noch Passwort werden
    geloggt, Exceptions werden ohne Original-Objekt behandelt."""
    config = config or _get_navidrome_config()
    base_url = getattr(config, "NAVIDROME_URL", "") or ""
    if not base_url:
        log_handler_warning("Navidrome-Login nicht möglich: NAVIDROME_URL fehlt.", context="NavidromeAPI")
        return CREDENTIALS_UNAVAILABLE
    try:
        response = requests.post(
            f"{base_url.rstrip('/')}/auth/login",
            json={"username": username, "password": password},
            timeout=getattr(Config, "NAVIDROME_REQUEST_TIMEOUT", 15),
        )
    except Exception as err:  # noqa: BLE001 - Netzwerk/Timeout -> unavailable
        log_handler_error(
            f"Navidrome-Login nicht erreichbar ({type(err).__name__}).", context="NavidromeAPI"
        )
        return CREDENTIALS_UNAVAILABLE
    if response.status_code == 200:
        return CREDENTIALS_OK
    if response.status_code in (401, 403):
        return CREDENTIALS_INVALID
    log_handler_error(
        f"Navidrome-Login: unerwarteter Status {response.status_code}.", context="NavidromeAPI"
    )
    return CREDENTIALS_UNAVAILABLE