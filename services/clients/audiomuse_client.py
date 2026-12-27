# services/clients/audiomuse_client.py
# -*- coding: utf-8 -*-
"""
Adapter für AudioMuse-AI: klanglich ähnliche Titel zu einem Titel und Titel,
deren Klang zu einem Text passt.

Nur Netzwerk: Anmeldung, Abruf und Prüfung der Antwort. Ob ein gelieferter Titel
in der Library steht und ob er gezeigt wird, entscheidet der Aufrufer.

Es gibt genau drei erreichbare Pfade: POST /auth, GET /api/similar_tracks und
POST /api/clap/search. Der letzte sucht nur und ändert in AudioMuse nichts.
Der API-Token von AudioMuse wird bewusst nicht unterstützt: Er hat immer
Administratorrechte, ein eigenes Konto mit der Rolle "user" genügt.

Fehlermeldungen nennen weder Adresse noch Zugangsdaten noch Antwortinhalte.
"""

from __future__ import annotations

import ipaddress
import json
import math
import threading
import time
from dataclasses import dataclass
from typing import Callable, List, Optional
from urllib.parse import urlsplit

import requests

from config import get_config
from logger import get_module_logger

CONNECT_TIMEOUT, READ_TIMEOUT = 1.0, 3.0
# Nach einer Pause lädt AudioMuse für die Textsuche erst das Sprachmodell.
TEXT_READ_TIMEOUT = 10.0
MAX_HITS = 500
_MAX_BYTES = 2 * 1024 * 1024
_RETRY_PAUSE = 0.3
_RETRY_STATUS = frozenset({502, 503, 504})
# So lange wird nach abgelehnten Zugangsdaten nicht erneut angemeldet.
LOGIN_PAUSE = 600.0
_SESSION_COOKIE = "audiomuse_jwt"

_logger = get_module_logger("audiomuse_client")


class AudioMuseError(RuntimeError):
    """AudioMuse hat keine brauchbare Antwort geliefert.

    `reason`: "config", "unreachable", "timeout", "auth", "server_error", "bad_response",
    "not_analyzed" oder "search_off"."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


class TrackNotAnalyzed(AudioMuseError):
    """AudioMuse kennt den Titel nicht oder hat nichts Ähnliches. Keine Störung."""

    def __init__(self) -> None:
        super().__init__("not_analyzed", "AudioMuse hat zu diesem Titel nichts")


class TextSearchOff(AudioMuseError):
    """Die Textsuche ist abgeschaltet (DCLAP) oder noch nicht bereit. Der Rest von AudioMuse läuft."""

    def __init__(self) -> None:
        super().__init__("search_off", "AudioMuse bietet die Suche nach Klangbeschreibung gerade nicht an")


@dataclass(frozen=True)
class SimilarHit:
    """Ein Treffer. `distance` ist immer der Abstand zum Ausgangstitel oder Suchtext, kleiner passt besser."""

    item_id: str
    title: str
    artist: str
    album: str
    distance: float


def _checked_url(url: str) -> str:
    """Zugangsdaten gehen unverschlüsselt nur an den eigenen Rechner."""
    try:
        parts = urlsplit(url.strip())
        host = parts.hostname or ""
        parts.port  # wirft bei einer ungültigen Portangabe
    except ValueError:
        raise AudioMuseError("config", "AUDIOMUSE_URL ist ungültig") from None
    if parts.scheme not in ("http", "https") or not host or parts.username or parts.password or parts.query or parts.fragment:
        raise AudioMuseError("config", "AUDIOMUSE_URL ist ungültig")
    if parts.scheme == "http" and not _is_loopback(host):
        raise AudioMuseError("config", "AUDIOMUSE_URL braucht https, wenn AudioMuse auf einem anderen Rechner läuft")
    return url.strip().rstrip("/")


def _is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def _parse_hit(row: object) -> Optional[SimilarHit]:
    if not isinstance(row, dict):
        return None
    texts = [row.get(name) for name in ("item_id", "title", "author")]
    distance = row.get("distance")
    if not all(isinstance(t, str) and t for t in texts):
        return None
    if isinstance(distance, bool) or not isinstance(distance, (int, float)) or not math.isfinite(distance) or distance < 0:
        return None
    album = row.get("album")
    return SimilarHit(texts[0], texts[1], texts[2], album if isinstance(album, str) else "", float(distance))


def parse_hits(payload: object) -> List[SimilarHit]:
    """Gültige Treffer in gelieferter Reihenfolge, jede ID einmal."""
    if not isinstance(payload, list):
        raise AudioMuseError("bad_response", "AudioMuse hat keine Liste geliefert")
    hits: dict = {}
    for row in payload[:MAX_HITS]:
        hit = _parse_hit(row)
        if hit:
            hits.setdefault(hit.item_id, hit)
    if payload and not hits:
        raise AudioMuseError("bad_response", "AudioMuse hat keinen brauchbaren Eintrag geliefert")
    return list(hits.values())


def parse_text_hits(payload: object) -> List[SimilarHit]:
    """Wie `parse_hits`, die Textsuche nennt aber Ähnlichkeit (höchstens 1) statt Abstand."""
    rows = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise AudioMuseError("bad_response", "AudioMuse hat keine Liste geliefert")
    converted = []
    for row in rows[:MAX_HITS]:
        value = row.get("similarity") if isinstance(row, dict) else None
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            converted.append({**row, "distance": max(0.0, 1.0 - value)})
    if rows and not converted:
        raise AudioMuseError("bad_response", "AudioMuse hat keinen brauchbaren Eintrag geliefert")
    return parse_hits(converted)


class AudioMuseClient:
    """Eine Instanz je Prozess genügt, sie hält die Sitzung.

    @example
        client = AudioMuseClient.from_config()
        hits = client.similar("navidrome-id", 100) if client else []
    """

    def __init__(
        self, url: str, user: str, password: str, *,
        clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
    ):
        self._url = _checked_url(url)
        self._user, self._password = user, password
        self._clock, self._sleep = clock, sleep
        self._http = requests.Session()
        # Sonst könnten Proxy-Einstellungen oder eine .netrc der Umgebung mitreden.
        self._http.trust_env = False
        self._login_lock = threading.Lock()
        self._logins = 0
        self._login_blocked_until: Optional[float] = None

    @classmethod
    def from_config(cls) -> Optional["AudioMuseClient"]:
        """None, solange AudioMuse nicht vollständig eingerichtet ist."""
        config = get_config()
        settings = (config.AUDIOMUSE_URL, config.AUDIOMUSE_USER, config.AUDIOMUSE_PASSWORD)
        return cls(*settings) if all(settings) else None

    def similar(self, track_id: str, n: int) -> List[SimilarHit]:
        """Ähnlichste Titel zuerst."""
        return sorted(self._search(track_id, n, radius=False), key=lambda h: (h.distance, h.item_id))

    def radius(self, track_id: str, n: int) -> List[SimilarHit]:
        """Titel als Klangverlauf. Die Reihenfolge ist das Ergebnis und nicht nach Abstand sortiert."""
        return self._search(track_id, n, radius=True)

    def matching_text(self, text: str, n: int) -> List[SimilarHit]:
        """Titel, deren Klang zu `text` passt, passendste zuerst. Verstanden wird vor allem Englisch.

        @example client.matching_text("sad melancholic song", 100)
        """
        if not text.strip():
            raise ValueError("Suchtext fehlt")
        status, body = self._request(
            "POST", "/api/clap/search", read_timeout=TEXT_READ_TIMEOUT,
            json={"query": text.strip(), "limit": max(1, min(n, MAX_HITS))},
        )
        # 400: DCLAP ist aus, 503: noch kein Index, 404: AudioMuse ohne diese Suche.
        if status in (400, 404, 503):
            raise TextSearchOff()
        return sorted(parse_text_hits(self._payload(status, body)), key=lambda h: (h.distance, h.item_id))

    def _search(self, track_id: str, n: int, *, radius: bool) -> List[SimilarHit]:
        if not track_id:
            raise ValueError("Titel-ID fehlt")
        flag = str(radius).lower()
        # Jeder Schalter ausdrücklich: Fehlt einer, gilt die Einstellung des Servers.
        params = {
            "item_id": track_id, "n": max(1, min(n, MAX_HITS)), "radius_similarity": flag,
            "eliminate_duplicates": flag, "mood_similarity": "false",
        }
        status, body = self._request("GET", "/api/similar_tracks", params=params)
        if status == 404:
            raise TrackNotAnalyzed()
        return parse_hits(self._payload(status, body))

    def _request(self, method: str, path: str, **options) -> tuple:
        """Meldet an, wenn AudioMuse es verlangt."""
        logins = self._logins
        status, body = self._try(method, path, **options)
        if status == 401:
            self._login(logins)
            status, body = self._try(method, path, **options)
        return status, body

    @staticmethod
    def _payload(status: int, body: bytes) -> object:
        if status in (401, 403):
            raise AudioMuseError("auth", "AudioMuse verweigert dem Konto den Zugriff")
        if status >= 500:
            raise AudioMuseError("server_error", f"AudioMuse meldet einen Fehler (HTTP {status})")
        if status != 200:
            raise AudioMuseError("bad_response", f"AudioMuse antwortet unerwartet (HTTP {status})")
        try:
            return json.loads(body)
        except (ValueError, RecursionError):
            raise AudioMuseError("bad_response", "AudioMuse hat kein gültiges JSON geliefert") from None

    def _login(self, seen_logins: int) -> None:
        """Meldet an, außer ein anderer Thread hat es seit der abgelehnten Anfrage getan."""
        with self._login_lock:
            if self._logins != seen_logins:
                return
            if self._login_blocked_until is not None and self._clock() < self._login_blocked_until:
                raise AudioMuseError("auth", "AudioMuse hat die Anmeldung abgelehnt")
            self._http.cookies.clear()
            # Ohne diese Kopfzeile beantwortet AudioMuse eine falsche Anmeldung mit HTTP 200.
            status, _ = self._send(
                "POST", "/auth", json={"user": self._user, "password": self._password},
                headers={"X-Requested-With": "XMLHttpRequest"},
            )
            if status >= 500:
                raise AudioMuseError("server_error", f"AudioMuse kann gerade nicht anmelden (HTTP {status})")
            if status != 200 or not self._http.cookies.get(_SESSION_COOKIE):
                self._login_blocked_until = self._clock() + LOGIN_PAUSE
                _logger.error("❌ Anmeldung bei AudioMuse abgelehnt: AUDIOMUSE_USER und AUDIOMUSE_PASSWORD prüfen, und ob AUDIOMUSE_URL direkt zu AudioMuse führt (nicht über einen Proxy mit eigener Anmeldung)")
                raise AudioMuseError("auth", "AudioMuse hat die Anmeldung abgelehnt")
            self._login_blocked_until = None
            self._logins += 1

    def _try(self, method: str, path: str, **options) -> tuple:
        """Eine Wiederholung, wenn die Verbindung scheitert oder der Dienst kurz fehlt.
        Nach einer Zeitüberschreitung nicht: Dann wartete der Nutzer doppelt."""
        try:
            status, body = self._send(method, path, **options)
            if status not in _RETRY_STATUS:
                return status, body
        except AudioMuseError as err:
            if err.reason != "unreachable":
                raise
        self._sleep(_RETRY_PAUSE)
        return self._send(method, path, **options)

    def _send(self, method: str, path: str, *, read_timeout: Optional[float] = None, **options) -> tuple:
        """(HTTP-Status, Inhalt). Weiterleitungen werden nie verfolgt."""
        read_timeout = read_timeout or READ_TIMEOUT
        deadline = self._clock() + CONNECT_TIMEOUT + read_timeout
        try:
            with self._http.request(
                method, self._url + path, timeout=(CONNECT_TIMEOUT, read_timeout),
                allow_redirects=False, stream=True, **options,
            ) as response:
                body = bytearray()
                for chunk in response.iter_content(65536):
                    body += chunk
                    if len(body) > _MAX_BYTES:
                        raise AudioMuseError("bad_response", "Die Antwort von AudioMuse ist zu groß")
                    if self._clock() > deadline:
                        raise AudioMuseError("timeout", "AudioMuse antwortet zu langsam")
                return response.status_code, bytes(body)
        # `from None`: Die ursprüngliche Ausnahme enthält Adresse und Anfrage.
        except requests.exceptions.ReadTimeout:
            raise AudioMuseError("timeout", "AudioMuse antwortet zu langsam") from None
        except requests.exceptions.ConnectionError:
            raise AudioMuseError("unreachable", "AudioMuse ist nicht erreichbar") from None
        except requests.exceptions.RequestException:
            raise AudioMuseError("bad_response", "Die Antwort von AudioMuse ist unvollständig") from None
