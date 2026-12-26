# services/clients/musicbrainz_client.py
# -*- coding: utf-8 -*-
"""
MusicBrainzClient – liefert Metadaten (Genre, IDs, Album, Jahr) via MusicBrainz API.

ÄNDERUNGEN v2:
  - GenreMapper und ArtistNormalizer werden nicht mehr selbst instanziiert.
    Stattdessen werden die Singleton-Getter get_genre_mapper() und
    get_artist_normalizer() verwendet → kein doppeltes Laden von YAMLs/Library.
  - parse_search_terms(): ParseResult ist ein Dataclass-Objekt, kein Dict.
    Zugriff auf .artist_string und .title jetzt als Attribute (war vorher
    .get("artist_string") → AttributeError bei jedem " - "-Titel).
  - fetch_metadata() gibt jetzt immer recording_id, artist_id, release_id,
    release_group_id und isrc zurück (waren schon drin, bleiben unverändert).
    GenreProcessor liest diese Felder und hängt sie an GenreResult.mb_ids,
    damit enhanced_metadata_processor den zweiten MB-Aufruf überspringen kann.

ARCH-012 Phase 3B: die client-seitige Genre-Verdichtung per
GenreMapper.determine_genre() wurde entfernt (Phase 3A hatte belegt, dass
sie bei Multi-Tag-Ergebnissen keinen sauberen Einzelgenre-Namen liefert,
sondern den kompletten, title-gecasten Tag-String). fetch_metadata()
liefert seither nur noch die rohen release-group-Tags ("tags") - die
fachliche Priorisierung liegt jetzt ausschließlich in
services/metadata/genre_processor.py::_fetch_genre_from_musicbrainz()
über die bestehende prioritize_genres()-Logik (analog zum Last.fm-Pfad).
Siehe docs/archive/arch/MusicBot_ARCH-012_Genre_Logic_Characterization.md, Abschnitt
"Phase 3B".
"""

import asyncio
import os
import re
import time
import xml.etree.ElementTree as ElementTree
import musicbrainzngs
from musicbrainzngs import musicbrainz as _musicbrainz_api
from cachetools import TTLCache
from collections import Counter
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional, Dict, Any, Sequence

from config import Config
import async_timeout
from logger import get_module_logger
from utils.feature_artists import guests_from_recordings
from utils.protected_artist_names import comparable

# Suchanfragen und Wiederholungen gehören in dieselbe Datei wie der Client
# (logs/musicbrainzclient.log), sonst ist ein Ausfall nicht von "kein Treffer"
# zu unterscheiden.
request_logger = get_module_logger("MusicBrainzClient")

_musicbrainz_result_cache = TTLCache(maxsize=200, ttl=3600)


_MB_XML = "{http://musicbrainz.org/ns/mmd-2.0#}"


def parse_with_genres(response: bytes) -> dict:
    """Standard-Parser von musicbrainzngs, ergänzt um die kuratierten Genres.

    musicbrainzngs kennt `genre-list` nicht und verwirft sie. Bei einem einzelnen
    Artist oder einer Release-Gruppe kommt sie hier in derselben Form wie
    `tag-list` hinzu, z. B. `[{"name": "pop rock", "count": "9"}]`.
    """
    result = _musicbrainz_api.mb_parser_xml(response)
    for entity_type in ("artist", "release-group"):
        if not isinstance(result.get(entity_type), dict):
            continue
        genres = ElementTree.fromstring(response).findall(
            f"{_MB_XML}{entity_type}/{_MB_XML}genre-list/{_MB_XML}genre"
        )
        result[entity_type]["genre-list"] = [
            {
                "name": genre.findtext(f"{_MB_XML}name", ""),
                "count": genre.get("count", "0"),
            }
            for genre in genres
        ]
    return result


musicbrainzngs.set_parser(parse_with_genres)


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


# Titel-Zusätze, die eine eigene Fassung bezeichnen (ein Remaster ist keine).
_OTHER_VERSION = re.compile(
    r"\b(?:remix|mix|live|acoustic|akustik|version|edit|sped up|slowed|"
    r"cover|instrumental)\b",
    re.IGNORECASE,
)


async def cached_musicbrainz_search(query: str, search_type: str) -> dict:
    """Sucht bei MusicBrainz; `{}` heißt fehlgeschlagen, nicht "kein Treffer"."""
    context_str = f"MusicBrainzCache:{search_type}"
    if query in _musicbrainz_result_cache:
        request_logger.debug(f"[{context_str}] 🎯 Aus dem Cache: '{query}'")
        return _musicbrainz_result_cache[query]

    if search_type == "recording":
        search = musicbrainzngs.search_recordings
    elif search_type == "release":
        search = musicbrainzngs.search_releases
    elif search_type == "release-group":
        search = musicbrainzngs.search_release_groups
    else:
        request_logger.error(f"[{context_str}] ❌ Ungültiger Suchtyp: {search_type}")
        return {}

    request_logger.debug(f"[{context_str}] 🔎 Suche: '{query}'")
    started = time.monotonic()
    try:
        result = await asyncio.to_thread(search, query=query, limit=10)
    except musicbrainzngs.NetworkError as e:
        request_logger.error(
            f"[{context_str}] 📡 Server nicht erreichbar nach "
            f"{time.monotonic() - started:.1f}s: {e} – Suche '{query}'"
        )
        return {}
    except Exception as e:
        request_logger.error(
            f"[{context_str}] ❌ Fehler nach {time.monotonic() - started:.1f}s: "
            f"{e} – Suche '{query}'",
            exc_info=True,
        )
        return {}

    hits = len(result.get(f"{search_type}-list", []))
    request_logger.debug(
        f"[{context_str}] {'✅' if hits else '📭'} {hits} Treffer in "
        f"{time.monotonic() - started:.1f}s: '{query}'"
    )
    _musicbrainz_result_cache[query] = result
    return result


class _LoggingOpener:
    """Protokolliert jeden HTTP-Versuch, den musicbrainzngs intern wiederholt."""

    def __init__(self, opener):
        self._opener = opener
        self.attempts = 0

    def open(self, req, *args):
        self.attempts += 1
        started = time.monotonic()
        try:
            return self._opener.open(req, *args)
        except Exception as e:
            request_logger.warning(
                f"⚠️ [MB-HTTP] Versuch {self.attempts} fehlgeschlagen nach "
                f"{time.monotonic() - started:.1f}s: {e} – {req.get_full_url()}"
            )
            raise


def configure_musicbrainz_retries() -> None:
    """Begrenzt die Retries von musicbrainzngs auf die Werte aus der Config.

    musicbrainzngs wiederholt Anfragen bei 5xx/Timeouts standardmäßig 8-mal mit
    wachsender Pause (insgesamt 56 s) und hat dafür keine öffentliche Einstellung.
    Während der Wartezeit blockiert der Download; die Metadatenquelle ist aber
    optional (Last.fm-Fallback). Deshalb wird die interne Lese-Funktion einmalig
    mit kleineren Werten umhüllt. Mehrfaches Aufrufen stapelt keine Hüllen.
    """
    reader = musicbrainzngs.musicbrainz._safe_read
    original = getattr(reader, "_musicbot_original", reader)

    def limited(opener, req, body=None):
        logged = _LoggingOpener(opener)
        started = time.monotonic()
        try:
            response = original(
                logged,
                req,
                body,
                max_retries=Config.MUSICBRAINZ_MAX_RETRIES,
                retry_delay_delta=Config.MUSICBRAINZ_RETRY_DELAY,
            )
        except Exception:
            request_logger.warning(
                f"❌ [MB-HTTP] Aufgegeben nach {logged.attempts} Versuch(en) und "
                f"{time.monotonic() - started:.1f}s – {req.get_full_url()}"
            )
            raise
        if logged.attempts > 1:
            request_logger.info(
                f"🔁 [MB-HTTP] Erfolg erst im Versuch {logged.attempts} nach "
                f"{time.monotonic() - started:.1f}s – {req.get_full_url()}"
            )
        return response

    limited._musicbot_original = original
    musicbrainzngs.musicbrainz._safe_read = limited


class MusicBrainzUnavailable(RuntimeError):
    """MusicBrainz hat eine Anfrage auch nach Wiederholungen nicht beantwortet."""


def identify_to_musicbrainz() -> None:
    """Kennung und Wiederholungen einstellen; ohne Kennung lehnt musicbrainzngs Anfragen ab."""
    # MusicBrainz verlangt einen erreichbaren Kontakt. Er steht in .env und
    # nicht im Code, weil das Repository öffentlich ist.
    musicbrainzngs.set_useragent(
        "yt_music_bot",
        "1.0",
        os.getenv("MUSICBRAINZ_CONTACT") or "support@example.com",
    )
    configure_musicbrainz_retries()


def search_new_release_groups(artist_ids: Sequence[str], since: date, until: date) -> list:
    """Release-Gruppen mehrerer Künstler in einem Zeitraum, höchstens 100.

    Eine Anfrage für viele Künstler, weil MusicBrainz nur etwa eine je Sekunde
    erlaubt. Wirft `MusicBrainzUnavailable`, wenn keine Antwort kommt.
    """
    identify_to_musicbrainz()
    query = (
        f"arid:({' OR '.join(artist_ids)}) "
        f"AND firstreleasedate:[{since.isoformat()} TO {until.isoformat()}]"
    )
    try:
        result = musicbrainzngs.search_release_groups(query=query, limit=100)
    except musicbrainzngs.MusicBrainzError as err:
        raise MusicBrainzUnavailable("MusicBrainz antwortet gerade nicht") from err
    return result.get("release-group-list", [])


def _get_artist_normalizer():
    """
    Lazy-Getter für den ArtistNormalizer.

    Verwendet get_artist_normalizer() aus utils.artist_map wenn vorhanden
    (Singleton-Pattern analog zu get_genre_mapper). Fällt andernfalls auf
    eine eigene Instanz zurück, damit der Client auch standalone funktioniert.
    """
    try:
        from utils.artist_map import get_artist_normalizer

        return get_artist_normalizer()
    except (ImportError, AttributeError):
        # Fallback: eigene Instanz (wie bisher) wenn kein Singleton exportiert
        from utils.artist_map import ArtistNormalizer, ArtistConfig

        _cfg = ArtistConfig(
            library_dir=Path(Config.LIBRARY_DIR),
            override_file=Path(Config.ARTIST_OVERRIDE_FILE),
        )
        return ArtistNormalizer(_cfg)


class MusicBrainzClient:
    def __init__(self, logger: Optional[Any] = None):
        """
        Initialisiert den MusicBrainzClient.

        Args:
            logger: Optionale Logger-Instanz. Wird keine übergeben, wird eine
                    neue Instanz über `get_module_logger` erstellt.
        """
        self.logger = logger or get_module_logger("MusicBrainzClient")

        identify_to_musicbrainz()

        # Singleton-Referenz statt eigener Instanz
        self.artist_normalizer = _get_artist_normalizer()

        self.logger.info(
            "✨ MusicBrainzClient initialisiert (ArtistNormalizer via Singleton)."
        )

    async def _fetch_release_group_id(self, release_id: str) -> Optional[str]:
        """Holt die Release-Group ID über eine separate API-Abfrage"""
        try:
            if not release_id:
                return None

            self.logger.debug(
                f"🔍 Hole Release-Group ID für Release: {release_id[:8]}..."
            )
            release_data = await asyncio.to_thread(
                musicbrainzngs.get_release_by_id,
                release_id,
                includes=["release-groups"],
            )

            if "release" in release_data and "release-group" in release_data["release"]:
                release_group_id = release_data["release"]["release-group"]["id"]
                self.logger.info(
                    f"🎨 Release-Group ID gefunden: {release_group_id[:8]}..."
                )
                return release_group_id
        except Exception as e:
            self.logger.debug(f"⚠️ Fehler beim Holen der Release-Group ID: {e}")
        return None

    @staticmethod
    def _release_is_compilation(release: dict) -> bool:
        """True, wenn das Release (bzw. seine Release-Group) eine Compilation
        oder ein DJ-Mix ist - solche Veröffentlichungen tragen bei
        Katalog-Metadaten (Album/Jahr) fast nie das gewünschte Original."""
        rg = release.get("release-group", {}) or {}
        secondary = {
            str(s).strip().lower() for s in (rg.get("secondary-type-list") or [])
        }
        if "compilation" in secondary or "dj-mix" in secondary:
            return True
        rg_type = str(rg.get("type") or rg.get("primary-type") or "").strip().lower()
        return rg_type == "compilation"

    def _select_primary_release(self, release_list: list) -> dict:
        """Finding E (Download-Pipeline-Log-Analyse 2026-09-09): MusicBrainz
        liefert die release-list einer Aufnahme UNSORTIERT. `release_list[0]`
        war real regelmäßig eine Compilation / ein DJ-Mix ("Bravo Hits 00's"
        2021, "Casino Royale, Volume 2" 2007) statt der Original-
        Veröffentlichung ("Smack That" Single, 2006) → falsches Album UND
        falsches Jahr (Akon „Smack That" → 2009 statt 2006, Avicii „Levels"
        → 2022).

        Auswahl: Compilations/DJ-Mixe zurückstellen; unter den verbleibenden
        (bzw. der ganzen Liste, falls es nur Compilations gibt) die früheste
        datierte Veröffentlichung. ISO-Datumsstrings sortieren lexikografisch
        korrekt; undatierte Releases landen hinten."""
        if not release_list:
            return {}

        def _date_key(rel: dict) -> str:
            rg = rel.get("release-group", {}) or {}
            return (
                rel.get("date")
                or rg.get("first-release-date")
                or "9999-99-99"
            )

        non_comp = [
            r for r in release_list if not self._release_is_compilation(r)
        ]
        pool = non_comp or list(release_list)
        return min(pool, key=_date_key)

    def _extract_track_number(self, match: dict, release_list: list) -> Optional[int]:
        """
        Ermittelt die echte Position dieses Recordings innerhalb seines Mediums.

        BUG-001-Fix: vorher wurde faelschlich first_release["medium-track-count"]
        verwendet - laut musicbrainzngs-Quellcode (mbxml.py) ist das die
        GESAMTANZAHL der Tracks auf dem Medium, nicht die Position des
        gefundenen Recordings. Jeder Track desselben Albums haette denselben
        falschen Wert erhalten.

        _source_track_number kommt aus _extract_recordings_from_releases()
        (Release-Fallback-Pfad, dort bereits aus dem echten Track-Objekt
        bekannt, first_release wird dort durch _source_release ohne
        medium-list ersetzt). Fuer den regulaeren Recording-Such-Pfad wird
        release_list durchsucht - MusicBrainz liefert dort pro Release nur
        den Medium-/Track-Eintrag, der zu GENAU diesem Recording gehoert.
        """
        raw = match.get("_source_track_number")
        if raw is None:
            for release in release_list:
                for medium in release.get("medium-list", []):
                    for track in medium.get("track-list", []):
                        raw = track.get("number") or track.get("position")
                        if raw:
                            break
                    if raw:
                        break
                if raw:
                    break
        if raw is None:
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None

    async def fetch_original_year(self, title: str, artist: str) -> Optional[int]:
        """
        Jahr des ersten Erscheinens laut Release-Gruppe (Single, EP, Album).

        Die Aufnahmen-Suche liefert bei Klassikern oft nur Sampler und
        Live-Fassungen; Release-Gruppen führen das Datum der Erstausgabe.
        Remixe und andere Fassungen bekommen kein Originaljahr.

        @example await client.fetch_original_year("September", "Earth, Wind & Fire")
        """
        if not title or not artist or _OTHER_VERSION.search(title):
            return None

        def plain(text: str) -> str:
            return "".join(c for c in str(text).casefold() if c.isalnum())

        quoted_title, quoted_artist = (s.replace('"', " ") for s in (title, artist))
        result = await cached_musicbrainz_search(
            f'releasegroup:"{quoted_title}" AND artist:"{quoted_artist}"',
            "release-group",
        )

        years = []
        for group in result.get("release-group-list", []):
            kind = str(group.get("primary-type") or group.get("type") or "").lower()
            date = str(group.get("first-release-date") or "")
            if (
                kind in ("single", "ep", "album", "other")
                and not group.get("secondary-type-list")
                and plain(group.get("title")) == plain(title)
                and plain(group.get("artist-credit-phrase")) == plain(artist)
                and date[:4].isdigit()
            ):
                years.append(int(date[:4]))
        return min(years, default=None)

    async def fetch_artist_credits(self, title: str, artist: str) -> list:
        """
        Beteiligte Artists eines Songs als Paare `(am Song genannt, offiziell)`.

        Ein Eintrag je Artist: Bands wie "Simon & Garfunkel" sind einer, "MoTrip
        & LARY" zwei. Der häufigste Eintrag steht vorn; leer ohne Treffer oder
        bei Ausfall.

        @example await client.fetch_artist_credits("So What", "P!nk")
        """
        pairs = Counter()
        for recording in await self._find_recordings(title, artist):
            for credit in recording.get("artist-credit", []):
                # Zwischen den Artists stehen reine Texte wie " & ".
                if isinstance(credit, dict):
                    official = (credit.get("artist") or {}).get("name") or ""
                    pairs[(credit.get("name") or official, official)] += 1
        return [pair for pair, _ in pairs.most_common()]

    async def fetch_guest_artists(self, title: str, artist: str) -> list:
        """
        Gast-Artists, die MusicBrainz am Song neben `artist` nennt.

        @example await client.fetch_guest_artists("ZOOM CALL", "Whitey En Vogue")
        """
        return guests_from_recordings(
            await self._find_recordings(title, artist), title, artist
        )

    async def _find_recordings(self, title: str, artist: str) -> list:
        """Aufnahmen zu Titel und Artist; leer ohne Treffer oder bei Ausfall."""
        if not title or not artist:
            return []
        quoted_title, quoted_artist = (s.replace('"', " ") for s in (title, artist))
        try:
            async with async_timeout.timeout(Config.MUSICBRAINZ_TIMEOUT):
                result = await cached_musicbrainz_search(
                    f'recording:"{quoted_title}" AND artist:"{quoted_artist}"',
                    "recording",
                )
        except asyncio.TimeoutError:
            self.logger.warning(f"⏱️ Artist-Namen für '{artist}' nicht rechtzeitig geladen")
            return []

        if not result:
            self.logger.warning(
                f"🚫 Schreibweise von '{artist}' nicht geprüft: MusicBrainz antwortet nicht"
            )
        return result.get("recording-list", [])

    def parse_search_terms(self, title: str, artist: str) -> tuple[str, str]:
        """
        Optimiert Suchtitel und -artist für MusicBrainz.

        BUG FIX: parse_youtube_title() gibt ein ParseResult-Objekt zurück,
        kein Dict. Zugriff war vorher über .get("artist_string") / .get("title")
        → AttributeError. Jetzt: Attributzugriff auf ParseResult.artist_string
        und ParseResult.title.
        """
        context_str = f"MusicBrainzParser:{artist} - {title}"
        if " - " in title:
            self.logger.debug(
                f"[{context_str}] 🔍 Prüfe ob Titel YouTube-Format hat: '{title}'"
            )
            parsed_result = self.artist_normalizer.parse_youtube_title(title)
            # ParseResult ist ein Dataclass → Attributzugriff, kein Dict
            artist_string = getattr(parsed_result, "artist_string", None)
            parsed_title = getattr(parsed_result, "title", None)
            if artist_string and parsed_title:
                self.logger.info(
                    f"[{context_str}] 🎯 YouTube-Titel umgeparst: '{title}' "
                    f"→ Artist: '{artist_string}', Title: '{parsed_title}'"
                )
                return parsed_title, artist_string

        normalized_artist = self.artist_normalizer.normalize(artist)
        if normalized_artist != artist and normalized_artist != "Unknown":
            self.logger.debug(
                f"[{context_str}] 🧹 Artist normalisiert: '{artist}' → '{normalized_artist}'"
            )
            return title, normalized_artist
        return title, artist

    async def fetch_metadata(self, title: str, artist: str) -> dict:
        original_context = f"MusicBrainzClient:{artist} - {title}"
        self.logger.debug(
            f"[{original_context}] 📥 fetch_metadata(): artist='{artist}', title='{title}'"
        )
        try:
            async with async_timeout.timeout(Config.MUSICBRAINZ_TIMEOUT):
                clean_title, clean_artist = self.parse_search_terms(title, artist)
                context_str = f"MusicBrainzClient:{clean_artist} - {clean_title}"
                if clean_title != title or clean_artist != artist:
                    self.logger.info(
                        f"[{context_str}] 🔄 Suchbegriffe optimiert: "
                        f"'{artist}' - '{title}' → '{clean_artist}' - '{clean_title}'"
                    )

                query_combined = (
                    f'recording:"{clean_title}" AND artist:"{clean_artist}"'
                )
                result_combined = await cached_musicbrainz_search(
                    query_combined, "recording"
                )
                recordings = result_combined.get("recording-list", [])
                # Eine leere Antwort ({}) ist eine fehlgeschlagene Suche.
                failed_searches = int(result_combined == {})

                if not recordings:
                    self.logger.debug(
                        f"[{context_str}] ❓ Keine Ergebnisse, Fallback auf Titelsuche."
                    )
                    query_title = f'recording:"{clean_title}"'
                    result_title = await cached_musicbrainz_search(
                        query_title, "recording"
                    )
                    recordings = result_title.get("recording-list", [])
                    failed_searches += int(result_title == {})

                    if not recordings:
                        self.logger.debug(
                            f"[{context_str}] ❓ Keine Aufnahme-Ergebnisse, "
                            "Fallback auf Release-Suche."
                        )
                        query_release = (
                            f'release:"{clean_title}" AND artist:"{clean_artist}"'
                        )
                        result_release = await cached_musicbrainz_search(
                            query_release, "release"
                        )
                        releases = result_release.get("release-list", [])
                        failed_searches += int(result_release == {})
                        if releases:
                            self.logger.debug(
                                f"[{context_str}] 🔁 {len(releases)} Releases gefunden."
                            )
                            recordings = await self._extract_recordings_from_releases(
                                releases, clean_title, clean_artist
                            )

                if recordings:
                    best = self._get_best_match(recordings, clean_title, clean_artist)
                    if best:
                        self.logger.info(
                            f"[{context_str}] ✅ MusicBrainz Match: "
                            f"'{best.get('artist-credit-phrase')}' - '{best.get('title')}'"
                        )
                        return await self._build_metadata(best, artist)

                if failed_searches:
                    self.logger.warning(
                        f"[{context_str}] 🚫 Keine Daten für '{clean_artist}' – "
                        f"'{clean_title}': {failed_searches} Suche(n) fehlgeschlagen, "
                        "Ergebnis unbekannt"
                    )
                else:
                    self.logger.warning(
                        f"[{context_str}] 📭 Kein Ergebnis für '{clean_artist}' – "
                        f"'{clean_title}'"
                    )
                return {}

        except asyncio.TimeoutError:
            # Finding G (Download-Pipeline-Testlauf 2026-09-09): das
            # async_timeout.timeout(Config.MUSICBRAINZ_TIMEOUT) oben feuert bei
            # langsamen MB-Antworten (v. a. bei Playlists mit dem 1-req/s-Limit)
            # regelmäßig - MusicBrainz ist eine optionale Anreicherungsquelle,
            # der Aufrufer (genre_processor / album_processor) fällt sauber auf
            # Last.fm zurück. Das ist KEIN unerwarteter Fehler: WARNING ohne
            # Stacktrace statt ERROR + exc_info (das blähte die Logs bei jedem
            # größeren Download mit vollen Tracebacks auf).
            self.logger.warning(
                f"[{original_context}] ⏱️ MusicBrainz-Timeout nach "
                f"{Config.MUSICBRAINZ_TIMEOUT}s – Fallback auf Last.fm"
            )
        except Exception as e:
            self.logger.error(
                f"[{original_context}] 💥 Unerwarteter Fehler: {e}", exc_info=True
            )
        return {}

    async def _extract_recordings_from_releases(
        self, releases: list, target_title: str, target_artist: str
    ) -> list:
        context_str = "MusicBrainzReleaseExtraction"
        recordings = []
        top_releases = releases[:3]
        for release in top_releases:
            release_id = release.get("id")
            if not release_id:
                continue
            try:
                self.logger.debug(
                    f"[{context_str}] 🔍 Untersuche Release: "
                    f"'{release.get('title')}' (ID: {release_id})"
                )
                release_data = await asyncio.to_thread(
                    musicbrainzngs.get_release_by_id,
                    release_id,
                    includes=["recordings", "artist-credits"],
                )
                release_info = release_data.get("release", {})
                medium_list = release_info.get("medium-list", [])
                for medium in medium_list:
                    track_list = medium.get("track-list", [])
                    for track in track_list:
                        recording = track.get("recording", {})
                        if recording:
                            recording["_source_release"] = {
                                "id": release_id,
                                "title": release.get("title"),
                                "artist-credit-phrase": release.get(
                                    "artist-credit-phrase"
                                ),
                            }
                            recording["_source_track_number"] = track.get(
                                "number"
                            ) or track.get("position")
                            recordings.append(recording)
            except Exception as e:
                self.logger.warning(
                    f"[{context_str}] ⚠️ Fehler bei Release {release_id}: {e}"
                )
                continue
        self.logger.info(
            f"[{context_str}] 📊 {len(recordings)} Recordings aus "
            f"{len(top_releases)} Releases extrahiert"
        )
        return recordings

    @staticmethod
    def studio_first(recordings: list, title: str) -> list:
        """
        Stellt Aufnahmen ans Ende, die nur auf Live- oder Sende-Mitschnitten
        erschienen sind. Bei gleicher Ähnlichkeit gewinnt der erste Kandidat.
        Verlangt der Titel eine andere Fassung, bleibt die Reihenfolge.
        """
        if _OTHER_VERSION.search(title or ""):
            return recordings

        def live_only(recording: dict) -> bool:
            releases = recording.get("release-list") or []

            def is_live(release: dict) -> bool:
                group = release.get("release-group") or {}
                kinds = [group.get("type"), group.get("primary-type")]
                kinds += group.get("secondary-type-list") or []
                return bool({str(k).lower() for k in kinds} & {"live", "broadcast"})

            return bool(releases) and all(is_live(r) for r in releases)

        return sorted(recordings, key=live_only)

    def _get_best_match(self, recordings, clean_title: str, clean_artist: str):
        best_score = 0
        best_match = None
        min_score_threshold = Config.MUSICBRAINZ_MIN_SIMILARITY
        min_artist_similarity = Config.MUSICBRAINZ_MIN_ARTIST_SIMILARITY
        for r in self.studio_first(recordings, clean_title):
            rec_title = r.get("title", "")
            rec_artist_phrase = r.get("artist-credit-phrase", "")
            title_sim = similarity(clean_title, rec_title)
            artist_sim = similarity(clean_artist, rec_artist_phrase)

            normalized_artist_match = False
            if hasattr(self, "artist_normalizer"):
                # Nur ein Vergleich: Die Suchtreffer enthalten fremde Namen,
                # die nicht in case_preserve.yaml gehören.
                normalized_rec_artist = self.artist_normalizer.normalize(
                    rec_artist_phrase, learn=False
                )
                normalized_clean_artist = self.artist_normalizer.normalize(
                    clean_artist, learn=False
                )
                normalized_artist_match = (
                    normalized_rec_artist == normalized_clean_artist
                    and normalized_rec_artist != "Unknown"
                )

            # MB-01: ein (nahezu) perfekter Titeltreffer allein konnte die
            # Gesamtschwelle bisher im Alleingang ueberwinden, selbst bei
            # einem komplett unverwandten Kuenstler (real reproduziert:
            # "Yearboox" vs. "sweetbox" - siehe Config.MUSICBRAINZ_MIN_ARTIST_SIMILARITY-
            # Kommentar). Kandidaten mit zu geringer Artist-Aehnlichkeit
            # werden verworfen, AUSSER die kanonisierten Namen stimmen
            # exakt ueberein (staerkeres Signal als reine Rohstring-
            # Aehnlichkeit, z.B. bei stark abweichenden Schreibweisen).
            if artist_sim < min_artist_similarity and not normalized_artist_match:
                continue

            score = (
                title_sim * Config.MUSICBRAINZ_TITLE_WEIGHT
                + artist_sim * Config.MUSICBRAINZ_ARTIST_WEIGHT
            )
            if clean_artist.lower() == rec_artist_phrase.lower():
                score += 0.1
            if normalized_artist_match:
                score += 0.05
            if score > best_score:
                best_score = score
                best_match = r
        if best_match and best_score >= min_score_threshold:
            # Characterization fuer eine moegliche kuenftige Artist-Korrektur
            # bei hochsicheren Matches (siehe docs/FINDINGS_INDEX.md/Diskussion
            # 2026-09-02, Live-Fund "makko & The Chainsmokers" vs. "The
            # Chainsmokers"): reine Log-Erweiterung, KEINE Verhaltensaenderung.
            # clean_artist/pipeline_artist ist der bereits von der Pipeline
            # bestimmte final_artist (Suchparameter dieser Methode) - bisher
            # ging der eigentliche artist-credit-phrase der Aufnahme nach der
            # Score-Berechnung verloren (_build_metadata() gibt "artist" als
            # blossen Echo von original_artist zurueck, nie den MB-eigenen
            # Wert). Damit lassen sich reale Diskrepanz-Faelle + Scores
            # sammeln, bevor eine Korrektur-Schwelle kalibriert wird.
            best_artist_phrase = best_match.get("artist-credit-phrase", "")
            artist_match_note = (
                "identisch"
                if best_artist_phrase.strip().lower() == clean_artist.strip().lower()
                else f"WEICHT AB von Pipeline-Artist '{clean_artist}'"
            )
            self.logger.info(
                f"[MusicBrainzMatch] ✅ Bestes Match mit Score {best_score:.2f} "
                f"(über Schwelle {min_score_threshold:.2f}) — "
                f"MB-Artist-Credit: '{best_artist_phrase}' ({artist_match_note})"
            )
            return best_match
        return None

    async def _fetch_genre_entity_data(
        self, entity_type: str, entity_id: str
    ) -> dict:
        """
        Holt Genres und Community-Tags getrennt direkt über den
        MusicBrainz-Transport.

        _mb_request umgeht hier ausschließlich die Include-Validierung
        von musicbrainzngs. User-Agent, XML-Parser und der interne,
        thread-sichere Rate-Limiter bleiben erhalten.
        """
        if entity_type not in ("artist", "release-group") or not entity_id:
            return {}

        cache_key = f"genre_entity:{entity_type}:{entity_id}"

        if cache_key in _musicbrainz_result_cache:
            return _musicbrainz_result_cache[cache_key]

        try:
            response = await asyncio.to_thread(
                _musicbrainz_api._mb_request,
                f"{entity_type}/{entity_id}",
                args={"inc": "genres tags"},
            )

            entity = response.get(entity_type, {})

            result = {
                "genres": list(entity.get("genre-list", []) or []),
                "tags": list(entity.get("tag-list", []) or []),
            }

            _musicbrainz_result_cache[cache_key] = result

            self.logger.debug(
                f"MusicBrainz {entity_type} Genre-Daten geladen "
                f"({entity_id[:8]}): "
                f"{len(result['genres'])} Genres, "
                f"{len(result['tags'])} Tags"
            )

            return result

        except Exception as exc:
            self.logger.warning(
                f"MusicBrainz {entity_type} Genre-Abfrage fehlgeschlagen "
                f"({entity_id[:8]}): {exc}"
            )
            return {}

    @staticmethod
    def _extract_exact_credit_artist_id(
        artist_credits: list, requested_artist: str
    ) -> Optional[str]:
        """
        Liefert eine Artist-MBID nur bei eindeutigem exaktem Namensmatch.

        Wichtig: Bei Credits wie 'makko, Miksu / Macloud' wird nicht
        automatisch die MBID eines beliebigen Credit-Mitglieds verwendet.
        Die bestehende artist_id-Auswahl für andere Metadaten bleibt davon
        unberührt.
        """
        target = comparable(requested_artist)
        if not target:
            return None

        matches = []
        for credit in artist_credits or []:
            if not isinstance(credit, dict):
                continue
            artist = credit.get("artist") or {}
            artist_id = artist.get("id")
            if comparable(artist.get("name")) == target and artist_id:
                matches.append(artist_id)

        unique_matches = list(dict.fromkeys(matches))
        return unique_matches[0] if len(unique_matches) == 1 else None

    async def _build_metadata(self, match: dict, original_artist: str) -> dict:
        context_str = f"MusicBrainzBuild:{original_artist} - {match.get('title')}"
        recording_mbid = match.get("id")
        recording_detail = {}
        if recording_mbid:
            # PERF (Download-Pipeline-Optimierung 2026-09-09, H2): fetch_metadata()
            # wird pro Track ~2x aufgerufen (GenreProcessor + AlbumProcessor). Die
            # SUCHE ist über cached_musicbrainz_search() gecacht, der teure
            # get_recording_by_id()-Detail-Call (eigener HTTP-Roundtrip inkl.
            # includes) lief aber jedes Mal — ~1 s + MB rate-limitet auf 1 req/s
            # (bei Playlists der Flaschenhals + Ursache der TimeoutError-Häufung).
            # Ergebnis unter demselben Modul-TTLCache ablegen (Key ist eine
            # UUID → kein Kollisionsrisiko mit den Query-Keys der Suche).
            _detail_key = f"recording_detail:{recording_mbid}"
            if _detail_key in _musicbrainz_result_cache:
                recording_detail = _musicbrainz_result_cache[_detail_key]
                self.logger.debug(
                    f"[{context_str}] 🎯 Recording-Details aus Cache: {recording_mbid}"
                )
            else:
                try:
                    self.logger.debug(
                        f"[{context_str}] 🔍 Lade Recording-Details: {recording_mbid}"
                    )
                    recording_detail = await asyncio.to_thread(
                        musicbrainzngs.get_recording_by_id,
                        recording_mbid,
                        includes=["artists", "releases", "isrcs"],
                    )
                    _musicbrainz_result_cache[_detail_key] = recording_detail
                except Exception as e:
                    self.logger.warning(
                        f"[{context_str}] ⚠️ Konnte Recording-Details nicht laden: {e}"
                    )

        recording_info = recording_detail.get("recording", match)

        isrc = None
        isrc_list = recording_info.get("isrc-list", [])
        if isrc_list:
            isrc = isrc_list[0]

        # BUG-002-Fix: get_recording_by_id() unterstuetzt fuer die Entity
        # "recording" keinen "release-groups"-Include (MusicBrainz-API-
        # Limitierung, siehe VALID_INCLUDES['recording'] in musicbrainzngs) -
        # sein release-list enthaelt daher NIE release-group-Daten (Titel/Tags).
        # match's release-list (aus search_recordings) hat diese Daten bereits
        # vorliegen. Vorher wurde sie hier durch die aermere Detail-Antwort
        # ueberschrieben -> mb_tags war dadurch in der Praxis IMMER leer, der
        # komplette "MusicBrainz-Tags -> Genre"-Pfad faktisch tot.
        release_list = match.get("release-list") or recording_info.get(
            "release-list", []
        )
        first_release = self._select_primary_release(release_list)

        source_release = match.get("_source_release")
        if source_release:
            first_release = {
                "id": source_release.get("id"),
                "title": source_release.get("title"),
                "artist-credit-phrase": source_release.get("artist-credit-phrase"),
            }

        release_id = first_release.get("id")
        release_group = first_release.get("release-group", {})
        release_group_id = release_group.get("id") if release_group else None
        if not release_group_id and release_id:
            release_group_id = await self._fetch_release_group_id(release_id)

        # Genre-Datenquellen getrennt laden. Die bestehende artist_id
        # bleibt unverändert; für Genres gilt ein strikter Credit-Namensmatch.
        artist_credits = recording_info.get(
            "artist-credit", match.get("artist-credit", [])
        )
        genre_artist_id = self._extract_exact_credit_artist_id(
            artist_credits, original_artist
        )

        artist_genre_data = (
            await self._fetch_genre_entity_data("artist", genre_artist_id)
            if genre_artist_id
            else {}
        )
        release_group_genre_data = (
            await self._fetch_genre_entity_data(
                "release-group", release_group_id
            )
            if release_group_id
            else {}
        )

        # Finding E, Folge-Fund (Download-Pipeline-Testlauf 2026-09-09,
        # Fritz Kalkbrenner – „Sky and Sand"): existiert die gewählte
        # Aufnahme in MusicBrainz AUSSCHLIESSLICH auf Compilations / DJ-Mixen
        # (kein einziges Single-/Album-Release), ist deren Datum als
        # Original-Erscheinungsjahr wertlos – real: eine 2018er
        # DJ-Mix-Compilation als „ältestes" Release, obwohl der Song von
        # 2009/2010 ist. Ein aus `_build_metadata()` selbst produziertes,
        # verlässlicheres Signal gibt es dann nicht. Statt ein irreführendes
        # Jahr weiterzureichen: kein `release_date` → die Pipeline
        # (`AlbumProcessor.determine_album_info`) fällt auf das
        # YouTube-/Upload-Jahr zurück.
        _comp_only_source = bool(first_release) and self._release_is_compilation(
            first_release
        )
        _release_level_date = None
        if not _comp_only_source:
            _release_level_date = release_group.get(
                "first-release-date"
            ) or first_release.get("date")

        release_date = (
            match.get("first-release-date")
            or recording_info.get("first-release-date")
            or _release_level_date
        )
        release_year = (
            release_date[:4] if release_date and len(release_date) >= 4 else None
        )

        mb_tags = [t["name"] for t in release_group.get("tags", [])]

        # ID des gesuchten Artists; nur wenn er nicht eindeutig genannt ist, die
        # des zuerst genannten.
        artist_id = genre_artist_id
        if not artist_id:
            for credit in artist_credits:
                if isinstance(credit, dict) and "artist" in credit:
                    artist_id = credit["artist"].get("id")
                    break

        album_artist = first_release.get("artist-credit-phrase")

        # ARCH-012 Phase 3B: keine Client-seitige Genre-Verdichtung mehr -
        # "tags" (mb_tags, s.u.) sind die rohen release-group-Tags und die
        # alleinige Grundlage fuer die Genre-Priorisierung in
        # genre_processor.py::_fetch_genre_from_musicbrainz(). "genre"
        # bleibt als Schluessel erhalten (unveraenderte Rueckgabestruktur),
        # liefert aber nur noch den Platzhalter, der zuvor bereits der
        # Fallback-Wert bei fehlenden Tags war.
        genre_value = "unknown"

        self.logger.info(
            f"[{context_str}] 🔖 MB-IDs: "
            f"recording={recording_mbid}, "
            f"artist={artist_id}, "
            f"release={release_id}, "
            f"release_group={release_group_id}, "
            f"isrc={isrc}"
        )

        return {
            "title": match.get("title"),
            "artist": original_artist,
            "album": release_group.get("title") or first_release.get("title"),
            "track_number": self._extract_track_number(match, release_list),
            "release_date": release_date,
            "year": release_year,
            "album_artist": album_artist,
            "tags": mb_tags,
            "artist_genre_id": genre_artist_id,
            "artist_genres": artist_genre_data.get("genres", []),
            "artist_community_tags": artist_genre_data.get("tags", []),
            "release_group_genres": release_group_genre_data.get("genres", []),
            "release_group_community_tags": release_group_genre_data.get("tags", []),
            "genre": genre_value,
            # MBIDs – werden von GenreProcessor in GenreResult.mb_ids geschrieben
            # und von enhanced_metadata_processor in track_metadata übernommen
            "mbid": recording_mbid,
            "recording_id": recording_mbid,
            "artist_id": artist_id,
            "release_id": release_id,
            "release_group_id": release_group_id,
            "isrc": isrc,
        }
