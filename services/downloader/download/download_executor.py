# services/downloader/download/download_executor.py
# -*- coding: utf-8 -*-
"""
DownloadExecutor – reine yt-dlp-Download-Logik.

Verantwortlichkeit (Single Responsibility):
  - yt-dlp-Optionen zusammenstellen (`build_ydl_opts`)
  - Metadaten-Extraktion (mit/ohne Download) via yt-dlp (`extract_info`)
  - Einzel-Track-Download innerhalb einer Playlist mit einfacher
    Retry-Logik (`download_single_track`)
  - Datei-Suche nach Download (`find_downloaded_file`)

NICHT Verantwortlich für:
  - Haupt-Retry-Logik (bleibt in `enhanced_download_with_retry()`)
  - Metadaten-Anreicherung, Caching, Channel-Routing, Jahr-Bestimmung

Dependency Injection:
  - Keine externen Abhängigkeiten außer `yt_dlp`.
  - Eigene Logger-Instanz via `get_module_logger`.

Log-Marker bleiben unverändert: [YDL-OPTS], [DL], [FILE].
"""

import asyncio
import time
from pathlib import Path
from typing import Any, Dict, Optional

import yt_dlp

from logger import get_module_logger
from services.downloader.download_artifact_cleanup import (
    cleanup_single_download_artifact,
)
from services.downloader.errors import DownloadCancelledError

# PERF (Download-Pipeline-Optimierung 2026-09-09, H1): pro Download extrahiert
# yt-dlp die Metadaten ZWEIMAL mit download=False - einmal in der
# Duplicate-Vorab-Probe (klassen/download_handler.py::
# _probe_artist_title_for_duplicate_check), einmal im eigentlichen
# Download-Pfad (download_utils.py) - je ein voller Netzwerk-Roundtrip
# (~3-4 s im Log). Prozessweiter Kurzzeit-Cache (nur download=False), damit
# der zweite Aufruf denselben `info`-Dict wiederverwendet. Kein Cache für
# download=True (das lädt tatsächlich). Kein Import von cachetools nötig -
# ein simples dict mit Zeitstempel-Ablauf.
_EXTRACT_INFO_TTL = 120.0
_EXTRACT_INFO_MAX = 8
_extract_info_cache: Dict[str, tuple] = {}  # url -> (timestamp, info)


def _cache_get(url: str) -> Optional[Dict[str, Any]]:
    entry = _extract_info_cache.get(url)
    if entry is None:
        return None
    ts, info = entry
    if time.monotonic() - ts > _EXTRACT_INFO_TTL:
        _extract_info_cache.pop(url, None)
        return None
    return info


def _cache_put(url: str, info: Dict[str, Any]) -> None:
    if len(_extract_info_cache) >= _EXTRACT_INFO_MAX:
        # ältesten Eintrag verwerfen
        oldest = min(_extract_info_cache, key=lambda k: _extract_info_cache[k][0])
        _extract_info_cache.pop(oldest, None)
    _extract_info_cache[url] = (time.monotonic(), info)


class DownloadExecutor:
    """
    Kapselt alle direkten yt-dlp-Aufrufe: Optionen-Aufbau, Info-Extraktion,
    Einzel-Track-Download (mit einfacher Retry-Logik) und Datei-Suche.
    """

    def __init__(self, logger=None, logger_factory=None):
        self.logger = logger or (logger_factory or get_module_logger)(
            "DownloadExecutor"
        )

    # ─────────────────────────────────────────────────────────────────────────
    # yt-dlp OPTIONEN
    # ─────────────────────────────────────────────────────────────────────────

    def build_ydl_opts(self, config) -> Dict[str, Any]:
        """
        Baut yt-dlp-Optionen zusammen und loggt jede relevante Einstellung.
        """
        opts = {
            "format": "bestaudio[ext=m4a]/bestaudio/best",
            "outtmpl": str(
                getattr(config, "DOWNLOAD_DIR", Path("/tmp"))
                / "%(title)s [%(id)s].%(ext)s"
            ),
            "writeinfojson": True,
            "writethumbnail": False,
            "embedsubtitles": False,
            "writesubtitles": False,
            "ignoreerrors": False,
            "source_address": "0.0.0.0",
            "http_headers": {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            },
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": getattr(config, "AUDIO_FORMAT", "m4a"),
                    "preferredquality": str(getattr(config, "AUDIO_QUALITY", "192")),
                }
            ],
            "postprocessor_args": ["-threads", "4"],
        }

        max_duration = getattr(config, "MAX_DURATION", None)
        if max_duration:
            opts["match_filter"] = self._build_duration_match_filter(
                config, max_duration
            )
            self.logger.debug(
                f"⏱️ [YDL-OPTS] Dauer-Filter aktiv: max. {max_duration}s "
                f"(Podcast-Kanäle ausgenommen)"
            )

        # ARCH-003, P-9: Pfad aus der bereits injizierten Config statt
        # hartkodiertem, CWD-relativem Pfad - Config.COOKIES_FILE existierte
        # bereits (BASE_DIR/cookies.txt), wurde hier bisher nicht genutzt.
        cookie_file = Path(getattr(config, "COOKIES_FILE", "cookies.txt"))
        if cookie_file.exists():
            opts["cookiefile"] = str(cookie_file)
            self.logger.info(f"🍪 [YDL-OPTS] Cookie-Datei gefunden: {cookie_file}")
        else:
            self.logger.debug("🍪 [YDL-OPTS] Keine cookies.txt – Download ohne Cookies")

        self.logger.info(
            f"⚙️ [YDL-OPTS] yt-dlp Konfiguration:\n"
            f"   Format   : {opts['format']}\n"
            f"   Codec    : {opts['postprocessors'][0]['preferredcodec']}\n"
            f"   Qualität : {opts['postprocessors'][0]['preferredquality']}kbps\n"
            f"   Ausgabe  : {opts['outtmpl']}\n"
            f"   Cookies  : {'✅ ' + str(cookie_file) if 'cookiefile' in opts else '❌ keine'}"
        )
        return opts

    def _build_duration_match_filter(self, config, max_duration: int):
        """
        Baut einen yt-dlp `match_filter`-Callback, der Videos über
        `max_duration` Sekunden ablehnt - AUSSER der Kanal ist als Podcast
        im Spezialkanal-Mapping hinterlegt (Podcasts sind typischerweise
        deutlich länger als Musik-Tracks und sollen nicht limitiert werden).

        Vorher wurde `Config.MAX_DURATION` nur in der inzwischen entfernten,
        ungenutzten `Config.YTDL_BASE_OPTIONS`-Property unter dem Key
        "max_duration" gesetzt - das war kein echter yt-dlp-Options-Key UND
        `YTDL_BASE_OPTIONS` selbst hatte keinerlei Aufrufer im Repo (AE-05,
        docs/archive/MusicBot_ARCHITECTURE_EVOLUTION.md, entfernt). Die tatsächlich
        verwendeten Optionen kommen ausschließlich aus dieser Methode
        (`build_ydl_opts`), die `max_duration` bisher gar nicht kannte - das
        Limit war also komplett wirkungslos.

        Podcast-Erkennung nutzt dieselbe Quelle wie FilenameFixerTool
        (`load_special_channels_merged`/`get_special_channel_info`), damit
        das Verhalten konsistent mit der restlichen Pipeline bleibt.
        """
        from utils.filenamefixer import (
            get_special_channel_info,
            load_special_channels_merged,
        )

        special_channels = load_special_channels_merged(config)

        def _duration_filter(info_dict, *, incomplete=False):
            duration = info_dict.get("duration")
            if not duration or duration <= max_duration:
                return None

            channel_name = info_dict.get("uploader") or info_dict.get("channel") or ""
            channel_info = get_special_channel_info(channel_name, special_channels)
            if channel_info and channel_info[0].lower() == "podcast":
                return None

            return (
                f"Video zu lang ({duration}s > {max_duration}s MAX_DURATION) "
                f"und kein erkannter Podcast-Kanal"
            )

        return _duration_filter

    # ─────────────────────────────────────────────────────────────────────────
    # INFO-EXTRAKTION (für Haupt-Retry-Loop & Single-Download)
    # ─────────────────────────────────────────────────────────────────────────

    def extract_info(
        self, url: str, ydl_opts: Dict[str, Any], download: bool = False
    ) -> Optional[Dict[str, Any]]:
        """
        Führt `yt_dlp.YoutubeDL(...).extract_info(url, download=...)` aus.

        Wirft Exceptions unverändert weiter – die Haupt-Retry-Logik
        (inkl. Backoff & Fehlerklassifikation) bleibt in
        `enhanced_download_with_retry()`.

        ACHTUNG: Diese Methode ist synchron/blockierend (yt-dlp macht
        eigene, blockierende Netzwerk-Calls). Aus async-Kontext IMMER
        `extract_info_async()` verwenden, niemals diese Methode direkt
        aufrufen - siehe dort.
        """
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            return ydl.extract_info(url, download=download)

    async def extract_info_async(
        self,
        url: str,
        ydl_opts: Dict[str, Any],
        download: bool = False,
        *,
        use_cache: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """
        Async-Wrapper um extract_info(): fuehrt den blockierenden yt-dlp-
        Aufruf in einem Executor-Thread aus (asyncio.run_in_executor),
        damit der asyncio-Event-Loop waehrend Metadaten-Extraktion/Download
        NICHT blockiert wird.

        Vorher wurde extract_info() direkt aus async-Funktionen aufgerufen -
        das blockierte den kompletten Event-Loop fuer die gesamte Dauer
        jedes Downloads, wodurch der Bot fuer ALLE Nutzer (nicht nur den
        gerade downloadenden) unresponsive wurde, bis der Aufruf fertig war.

        `use_cache=True` (nur bei download=False sinnvoll, H1): das Ergebnis
        wird ~120 s prozessweit unter der exakten URL zwischengespeichert -
        die Duplicate-Vorab-Probe und der eigentliche Download teilen sich
        dann EINEN yt-dlp-Roundtrip. Aufrufer mit abweichenden `ydl_opts`
        (z. B. Mix-URL + `noplaylist`) setzen `use_cache=False`.
        """
        if use_cache and not download:
            cached = _cache_get(url)
            if cached is not None:
                self.logger.debug(f"🎯 [DL] extract_info aus Cache: {url[:80]}")
                return cached

        loop = asyncio.get_running_loop()
        info = await loop.run_in_executor(
            None, lambda: self.extract_info(url, ydl_opts, download)
        )
        if use_cache and not download and info is not None:
            _cache_put(url, info)
        return info

    # ─────────────────────────────────────────────────────────────────────────
    # EINZEL-TRACK-DOWNLOAD (Playlist-Kontext, mit einfacher Retry-Logik)
    # ─────────────────────────────────────────────────────────────────────────

    async def download_single_track(
        self,
        track_info: Dict[str, Any],
        ydl_opts: Dict[str, Any],
        track_idx: int,
        download_dir: Path,
        max_retries: int = 1,
        retry_backoff_seconds: float = 2.0,
    ) -> Optional[str]:
        """
        Lädt einen einzelnen Track via yt-dlp herunter.

        Einfache (nicht-Haupt-)Retry-Logik: bei `max_retries > 1` wird
        der Download bis zu `max_retries`-mal versucht, mit linearem
        Backoff (`retry_backoff_seconds * versuch`). Standardmäßig
        (`max_retries=1`) entspricht das Verhalten exakt der bisherigen
        Implementierung (kein Retry).

        Loggt: URL, Ziel-Template, Versuch, Ergebnis-Pfad.
        Gibt den Dateipfad zurück oder None bei endgültigem Fehlschlag.
        """
        track_url = track_info.get("webpage_url") or track_info.get("url")
        if not track_url:
            self.logger.warning(
                f"⚠️ [DL] Track {track_idx:02d}: Keine URL gefunden\n"
                f"   track_info-Keys: {list(track_info.keys())}"
            )
            return None

        track_ydl_opts = ydl_opts.copy()
        outtmpl = str(
            download_dir
            / f"Track_{track_idx:02d}_{track_info.get('id', 'temp')}.%(ext)s"
        )
        track_ydl_opts["outtmpl"] = outtmpl

        last_error: Optional[Exception] = None

        for attempt in range(1, max_retries + 1):
            attempt_label = (
                f" (Versuch {attempt}/{max_retries})" if max_retries > 1 else ""
            )
            self.logger.info(
                f"⬇️  [DL] Track {track_idx:02d}: Starte Download{attempt_label}\n"
                f"   URL      : {track_url[:80]}\n"
                f"   Template : {outtmpl}"
            )

            # DL-06 (docs/archive/MusicBot_DOWNLOAD_PIPELINE_STABILITY_PHASE2G_DL06_AUDIT.md):
            # analog zu DL-02 (_process_single_download() in download_utils.py) -
            # schlaegt yt-dlp/FFmpeg WAEHREND extract_info() fehl, wird
            # download_info unten nie zugewiesen; find_downloaded_file() ist in
            # diesem Fall nicht anwendbar (beide Strategien brauchen dieses
            # Dict). Ein progress_hooks-Callback liefert den tatsaechlichen
            # Rohdatei-Pfad bereits VOR dem Postprocessing-Schritt. Pro Versuch
            # NEU gebunden (innerhalb der Schleife, nicht davor) - anders als
            # bei DL-02 gibt es hier eine echte Retry-Schleife; ohne Neubindung
            # koennte ein Cleanup faelschlich den Pfad eines fruaeheren
            # Versuchs treffen (Retry-Isolation).
            raw_downloaded_path: Optional[str] = None

            def _capture_raw_downloaded_path(status: Dict[str, Any]) -> None:
                nonlocal raw_downloaded_path
                # P2-Fund (docs/FINDINGS_INDEX.md, "Hard-Cancel waehrend
                # laufendem Download - .part-Datei bleibt liegen"): vorher
                # nur bei status=="finished" erfasst - ein Abbruch (Hard-
                # Cancel oder jeder andere Fehler) WAEHREND des eigentlichen
                # Downloads (status=="downloading", der weitaus groesste
                # Teil der Downloaddauer) liess raw_downloaded_path dadurch
                # auf None stehen, obwohl yt-dlp zu diesem Zeitpunkt bereits
                # real eine ".part"-Datei auf der Platte hat
                # (status["tmpfilename"], siehe yt_dlp/downloader/http.py::
                # temp_name() - Standard-Suffix ".part" fuer die noch
                # laufende Datei). Der Cleanup unten (except-Zweige) griff
                # dadurch faktisch nie, wenn der Fehler waehrend statt nach
                # dem Download auftrat - und der 24h-Start-Sweep
                # (download_artifact_cleanup.py::cleanup_download_artifacts())
                # beruehrt .part-Dateien bewusst NIE (siehe dortiger
                # Docstring). Jetzt: bei jedem Hook-Aufruf die aktuell
                # tatsaechlich vorhandene Datei merken - tmpfilename waehrend
                # des Downloads (die echte, physische ".part"-Datei),
                # filename bei "finished" (tmpfilename existiert dort nicht
                # mehr, yt-dlp hat bereits umbenannt).
                candidate = status.get("tmpfilename") or status.get("filename")
                if candidate:
                    raw_downloaded_path = candidate

            hooked_track_ydl_opts = {
                **track_ydl_opts,
                "progress_hooks": [
                    *track_ydl_opts.get("progress_hooks", []),
                    _capture_raw_downloaded_path,
                ],
            }

            try:

                def _do_download() -> Optional[Dict[str, Any]]:
                    with yt_dlp.YoutubeDL(hooked_track_ydl_opts) as ydl:
                        return ydl.extract_info(track_url, download=True)

                # run_in_executor statt direktem Aufruf - blockiert sonst
                # den Event-Loop fuer die gesamte Download-Dauer (siehe
                # extract_info_async()-Docstring).
                download_info = await asyncio.get_running_loop().run_in_executor(
                    None, _do_download
                )

                downloaded_file = self.find_downloaded_file(
                    download_info, track_ydl_opts
                )

                if not downloaded_file or not Path(downloaded_file).exists():
                    raise FileNotFoundError(
                        f"Datei nach Download nicht auffindbar (Track {track_idx:02d})"
                    )

                size_kb = Path(downloaded_file).stat().st_size // 1024
                self.logger.info(
                    f"✅ [DL] Track {track_idx:02d}: Download erfolgreich\n"
                    f"   Datei : {Path(downloaded_file).name}\n"
                    f"   Größe : {size_kb} KB"
                )
                return downloaded_file

            except DownloadCancelledError:
                # Download-Control-Center 2026-09-02: ein Nutzer-Abbruch
                # (progress_hooks-Hook, siehe download_utils.py::
                # _make_cancel_check_hook()) darf NICHT wie ein normaler
                # Download-Fehler erneut versucht werden - sofort
                # weiterreichen, ohne die Retry-Schleife unten zu
                # durchlaufen. Der Aufrufer (_process_playlist_download())
                # faengt diesen Typ separat ab und bricht die gesamte
                # Playlist-Schleife ab statt zum naechsten Track zu gehen.
                if raw_downloaded_path:
                    cleanup_single_download_artifact(
                        Path(raw_downloaded_path), download_dir, self.logger
                    )
                self.logger.info(
                    f"🛑 [DL] Track {track_idx:02d}: Abgebrochen (Nutzeranfrage)"
                )
                raise

            except asyncio.CancelledError:
                # P2-Fund (docs/FINDINGS_INDEX.md, "Verwaiste Teildatei bei
                # Task-Cancellation"): eine ECHTE Task-Cancellation (z.B.
                # Bot-Shutdown waehrend eines laufenden Downloads -
                # asyncio.run() bricht beim Beenden alle noch offenen Tasks
                # ab) ist NICHT dasselbe wie ein Nutzer-Hard-Cancel
                # (DownloadCancelledError, siehe Zweig oben) und wurde
                # bisher komplett unbehandelt durchgereicht: CancelledError
                # erbt seit Python 3.8 von BaseException statt Exception -
                # "except Exception" unten faengt sie nicht ab, das Cleanup
                # darunter griff in diesem Fall nie. Analoge Bereinigung wie
                # beim Nutzer-Abbruch (dank des tmpfilename-Fixes oben ist
                # raw_downloaded_path auch waehrend eines laufenden
                # Downloads bereits zuverlaessig gesetzt), aber ohne
                # "Nutzeranfrage" zu behaupten - es ist keine.
                if raw_downloaded_path:
                    cleanup_single_download_artifact(
                        Path(raw_downloaded_path), download_dir, self.logger
                    )
                self.logger.info(
                    f"🛑 [DL] Track {track_idx:02d}: Abgebrochen (Task-Cancellation)"
                )
                raise

            except Exception as e:
                last_error = e
                if raw_downloaded_path:
                    cleanup_single_download_artifact(
                        Path(raw_downloaded_path), download_dir, self.logger
                    )
                if attempt < max_retries:
                    wait = retry_backoff_seconds * attempt
                    self.logger.warning(
                        f"⚠️ [DL] Track {track_idx:02d}: Download-Fehler (Versuch {attempt}/{max_retries})\n"
                        f"   Typ    : {type(e).__name__}\n"
                        f"   Fehler : {e}\n"
                        f"   → Warte {wait:.0f}s, dann erneuter Versuch"
                    )
                    await asyncio.sleep(wait)
                else:
                    self.logger.error(
                        f"💥 [DL] Track {track_idx:02d}: Download-Fehler\n"
                        f"   Typ    : {type(e).__name__}\n"
                        f"   Fehler : {e}"
                    )

        return None

    # ─────────────────────────────────────────────────────────────────────────
    # DATEI-SUCHE NACH DOWNLOAD
    # ─────────────────────────────────────────────────────────────────────────

    def find_downloaded_file(
        self,
        download_info: Dict[str, Any],
        ydl_opts: Dict[str, Any],
    ) -> Optional[str]:
        """
        Findet die heruntergeladene Datei über 2 Strategien:
          1. download_info["requested_downloads"][0]["filepath"]  (direkter yt-dlp-Pfad)
          2. Template-Rekonstruktion aus ydl_opts["outtmpl"]

        Loggt welche Strategie erfolgreich war.
        """
        # Strategie 1: requested_downloads
        try:
            filepath = download_info.get("requested_downloads", [{}])[0].get("filepath")
            if filepath and Path(filepath).exists():
                self.logger.debug(
                    f"📂 [FILE] Strategie 1 erfolgreich (requested_downloads):\n"
                    f"   {filepath}"
                )
                return filepath
            elif filepath:
                self.logger.debug(
                    f"📂 [FILE] Strategie 1: Pfad gefunden, aber Datei fehlt: {filepath}"
                )
        except (IndexError, AttributeError):
            pass

        # Strategie 2: Template-Rekonstruktion
        outtmpl = ydl_opts.get("outtmpl", "")
        if outtmpl:
            potential = (
                outtmpl.replace("%(ext)s", download_info.get("ext", "m4a"))
                .replace("%(id)s", download_info.get("id", ""))
                .replace("%(title)s", download_info.get("title", ""))
            )
            if Path(potential).exists():
                self.logger.debug(
                    f"📂 [FILE] Strategie 2 erfolgreich (Template-Rekonstruktion):\n"
                    f"   {potential}"
                )
                return potential
            else:
                self.logger.debug(
                    f"📂 [FILE] Strategie 2: Rekonstruierter Pfad existiert nicht:\n"
                    f"   Template  : {outtmpl}\n"
                    f"   Ergebnis  : {potential}"
                )

        self.logger.warning(
            f"⚠️ [FILE] Datei nicht gefunden – beide Strategien fehlgeschlagen\n"
            f"   Titel   : {download_info.get('title', '?')}\n"
            f"   ext     : {download_info.get('ext', '?')}\n"
            f"   id      : {download_info.get('id', '?')}"
        )
        return None
