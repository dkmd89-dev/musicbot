# services/metadata/enhanced_metadata_processor.py
# -*- coding: utf-8 -*-

import re
import asyncio
import requests
from pathlib import Path
from typing import Dict, List, Any, Optional, Callable, Tuple

from logger import get_module_logger, get_process_role, setup_module_logging
from config import Config
from services.logger_admin import read_logger_config

from utils.artist_map import ArtistNormalizer, ArtistConfig
from utils.genre_map import GenreMapper
from utils.youtube_parser import parse_youtube_title
from utils.learning_candidates import observing
from utils.feature_artists import guests_from_artist_list, merge_guests
from utils.title_cleanup import strip_quality_marker
from utils.protected_artist_names import (
    add_track_names,
    comparable,
    names_from_credits,
    names_from_track,
    names_in_text,
    protecting,
)
from utils.filenamefixer import (
    FilenameFixerTool,
    get_special_category,
    get_special_channel_info,
    load_special_channels_merged,
)
from services.clients.genius_client import GeniusClient
from utils.metadata_cache import MetadataCache
from utils.singleton import SingletonMixin

from .models import (
    MetadataResult,
    EnhancedProcessingStats,
    split_main_and_featuring,
)
from .cache import MetadataCacheHandler
from .artist_processor import ArtistProcessor
from .artist_identity_resolver import ArtistIdentityResolver
from .discogs_artist_id_resolver import DiscogsArtistIdResolver
from .discogs_genre_candidates import tidy_genre_name
from .discogs_genre_secondary import DiscogsGenreSecondaryUpdater
from services.mapping_backups import default_backup_dir
from .title_cleaner import TitleCleaner
from .genre_processor import GenreProcessor
from .album_processor import AlbumProcessor
from .lyrics_processor import LyricsProcessor
from .cover_processor import CoverProcessor
from .auto_learn import AutoLearnManager
from .tag_writer import TagWriter
from services.jobs.step_context import report_step
from services.downloader.download_artifact_cleanup import (
    cleanup_single_download_artifact,
)

# ═══════════════════════════════════════════════════════════════════════════════
# Hauptklasse
# ═══════════════════════════════════════════════════════════════════════════════


class EnhancedMetadataProcessor(SingletonMixin):
    """
    Orchestriert die erweiterte Metadatenverarbeitung.
    Alle Einzelverantwortlichkeiten sind in Sub-Prozessoren ausgelagert.
    """

    def _do_init(
        self,
        config=None,
        logger_factory: Optional[Callable] = None,
        genius_logger=None,
        cache_logger=None,
    ):
        self.config = config or self._get_default_config()
        self.logger_factory = logger_factory or get_module_logger

        log_file_path = (
            Path(getattr(self.config, "LOG_DIR", "logs"))
            / "enhanced_metadata_processor.log"
        )
        # CC-LOGGER-L7.1: Level/File-Handler/Console-Handler kommen aus
        # der persistenten Logger-Config. Fallback-Werte (DEBUG/True/True)
        # sind identisch zum bisherigen harten Aufruf fuer den Fall, dass
        # das Modul nicht in der Config steht oder die Config nicht
        # lesbar ist.
        try:
            _logger_cfg = read_logger_config(self.config).get(
                "EnhancedMetadataProcessor", {}
            )
        except Exception:
            _logger_cfg = {}
        # D.12b.1: Im CC-Prozess keinen eigenen FileHandler auf
        # enhanced_metadata_processor.log anlegen - sonst rotieren
        # Bot- und CC-Prozess dieselbe Datei (Race). Stattdessen
        # propagate zum Root -> control_center.log. ConsoleHandler
        # bleibt config-gesteuert (doppelte journald-Zeilen sind
        # kosmetisch, kein Datenproblem).
        _is_cc = get_process_role() == "control_center"
        self.logger = setup_module_logging(
            "EnhancedMetadataProcessor",
            log_file=str(log_file_path),
            level=_logger_cfg.get("level", "DEBUG"),
            enable_file_handler=(
                False if _is_cc else _logger_cfg.get("file_handler", True)
            ),
            enable_console_handler=_logger_cfg.get("console_handler", True),
            propagate=_is_cc,
            use_colors=True,
            use_emojis=True,
        )

        self.genius_logger = genius_logger or self.logger_factory("GeniusClient")
        self.cache_logger = cache_logger or self.logger_factory("MetadataCache")

        self.logger.info("Initialisiere Enhanced Metadata Processor...")

        # ── Sub-Prozessoren ──────────────────────────────────────────────────
        # ISOLATION-001: mapping_dir fehlte hier komplett. ArtistNormalizer.
        # _save_case_preserve_entry() faellt bei fehlendem
        # ArtistConfig.mapping_dir auf den relativen Pfad "mapping" zurueck
        # (utils/artist_map.py: "self.config.mapping_dir or Path('mapping')")
        # - je nach Arbeitsverzeichnis des Bot-Prozesses landete das in der
        # ECHTEN Produktions-mapping/case_preserve.yaml statt in
        # Config.GENRE_MAPPING_DIR, obwohl config_test.Config eine isolierte
        # Test-Umgebung vorgibt. Live reproduziert: ein Testdownload mit
        # Channel-Name "SQP" (All-Caps, <=8 Zeichen, case_preserve.yaml
        # Rule 2 in _standard_normalization()) schrieb "sqp: SQP" in die
        # echte mapping/case_preserve.yaml. Betraf ausschliesslich das
        # case_preserve-Auto-Save (der einzige aktiv erreichbare der vier
        # "self.config.mapping_dir"-Aufrufer in artist_map.py - die
        # aequivalenten Alias-Lernpfade dort sind unbenutzter toter Code,
        # der produktive Alias-Lernpfad laeuft ueber AutoLearnManager, das
        # korrekt Config.GENRE_MAPPING_DIR verwendet).
        artist_config = ArtistConfig(
            library_dir=getattr(self.config, "LIBRARY_DIR", "library"),
            override_file=getattr(
                self.config, "ARTIST_OVERRIDE_FILE", "./artist_overrides.json"
            ),
            mapping_dir=getattr(self.config, "GENRE_MAPPING_DIR", None),
        )
        self.artist_normalizer = ArtistNormalizer(artist_config)
        self.artist_processor = ArtistProcessor(
            artist_normalizer=self.artist_normalizer,
            logger=self.logger_factory("ArtistProcessor"),
        )
        # ARCH Artist-Identity (Phase B): dedizierte Identitäts-Auflösung
        # NACH der Kandidatenwahl. ArtistProcessor waehlt/bereinigt den
        # Kandidaten, ArtistNormalizer normalisiert den String, der Resolver
        # bestimmt die kanonische Identitaet + Quelle + known-Flag aus
        # artist_overrides.json > known_artists.yaml > auto_learned_artist_
        # aliases.json > Library. Siehe services/metadata/
        # artist_identity_resolver.py.
        self.artist_identity_resolver = ArtistIdentityResolver(
            artist_normalizer=self.artist_normalizer,
            mapping_dir=getattr(self.config, "GENRE_MAPPING_DIR", None),
            logger=self.logger_factory("ArtistIdentityResolver"),
        )

        # Discogs-Identität ist eine eigenständige ID-Dimension.
        # Sie wird niemals mit MusicBrainz artist_id vermischt.
        self.discogs_artist_id_resolver = DiscogsArtistIdResolver(
            mapping_dir=getattr(self.config, "GENRE_MAPPING_DIR", "mapping"),
            consumer_key=getattr(
                self.config, "DISCOGS_CONSUMER_KEY", None
            ),
            consumer_secret=getattr(
                self.config, "DISCOGS_CONSUMER_SECRET", None
            ),
            logger=self.logger_factory("DiscogsArtistIdResolver"),
        )

        self.genre_mapper = GenreMapper(
            mapping_dir=getattr(self.config, "GENRE_MAPPING_DIR", "mapping")
        )
        self.genre_processor = GenreProcessor(
            config=self.config,
            genre_mapper=self.genre_mapper,
            logger=self.logger_factory("GenreProcessor"),
        )

        self.genius_client = GeniusClient(logger=self.genius_logger)
        self.lyrics_processor = LyricsProcessor(
            genius_client=self.genius_client,
            logger=self.logger_factory("LyricsProcessor"),
        )

        # Cover-Processor mit Fanart.tv API-Key aus Config
        _fanart_key = getattr(self.config, "FANART_API_KEY", None) or ""
        self.cover_processor = CoverProcessor(
            fanart_api_key=_fanart_key or None,
            logger=self.logger_factory("CoverProcessor"),
        )

        self.metadata_cache_obj = MetadataCache(
            cache_dir=getattr(self.config, "METADATA_CACHE_DIR", "metadata_cache")
        )
        self.cache_handler = MetadataCacheHandler(
            self.metadata_cache_obj, self.cache_logger
        )

        self.title_cleaner = TitleCleaner(logger=self.logger_factory("TitleCleaner"))
        self.album_processor = AlbumProcessor(
            logger=self.logger_factory("AlbumProcessor"),
        )

        self.auto_learn_manager = AutoLearnManager(
            config=self.config,
            artist_normalizer=self.artist_normalizer,
            genre_mapper=self.genre_mapper,
            logger=self.logger_factory("AutoLearnManager"),
            # ARCH Artist-Identity Phase E (Schritt 11): Feature-Artist-
            # Kanonikalisierung + Known-Check laufen über den Resolver
            # (Override/Alias/known_artists/Library), nicht mehr nur über die
            # reine String-Normalisierung + _is_artist_known()-Dateiscan.
            artist_identity_resolver=self.artist_identity_resolver,
        )

        # Discogs-Genre-Evidenz ergänzt nur Secondary-Genres bestehender
        # Mapping-Einträge (manuell: artist_genre.yaml, sonst Auto-Learn).
        _data_dir = getattr(self.config, "DATA_DIR", None)
        self.discogs_genre_updater = DiscogsGenreSecondaryUpdater(
            mapping_dir=getattr(self.config, "GENRE_MAPPING_DIR", "mapping"),
            normalize_genre=tidy_genre_name,
            ignore_secondary=self.genre_processor.IGNORE_SECONDARY,
            auto_learn_manager=self.auto_learn_manager,
            genre_mapper=self.genre_mapper,
            backup_dir=(
                default_backup_dir(self.config) if _data_dir is not None else None
            ),
            logger=self.logger_factory("DiscogsGenreSecondary"),
        )

        self.tag_writer = TagWriter(
            logger=self.logger_factory("TagWriter"),
            artist_normalizer=self.artist_normalizer,
        )

        self.processing_stats = EnhancedProcessingStats()
        self.processed_titles: set = set()

        # Lazy MB/LFM Clients (initialisiert beim ersten Genre-Aufruf)
        self._mb_client = None
        self._lfm_client = None

        self.logger.info("✅ Enhanced Metadata Processor erfolgreich initialisiert")

    # ─────────────────────────────────────────────────────────────────────────
    # Öffentliche Statistik-API
    # ─────────────────────────────────────────────────────────────────────────

    def get_processing_statistics(self) -> Dict[str, Any]:
        stats = {
            "total_processed": self.processing_stats.total_processed,
            "successful_normalizations": self.processing_stats.successful_normalizations,
            "successful_genre_mappings": self.processing_stats.successful_genre_mappings,
            "dominant_artist_used": self.processing_stats.dominant_artist_used,
            "youtube_parser_used": self.processing_stats.youtube_parser_used,
            "lyrics_found": self.processing_stats.lyrics_found,
            "cover_art_found": self.processing_stats.cover_art_found,
            "duplicate_tracks": self.processing_stats.duplicate_tracks,
            "cache_hits": self.processing_stats.cache_hits,
            "cache_misses": self.processing_stats.cache_misses,
            "title_cleaned_by_artist_map": self.processing_stats.title_cleaned_by_artist_map,
            "artist_map_parsing_fallback": self.processing_stats.artist_map_parsing_fallback,
        }
        total = max(self.processing_stats.total_processed, 1)
        cache_total = max(stats["cache_hits"] + stats["cache_misses"], 1)
        stats.update(
            {
                "normalization_rate": (stats["successful_normalizations"] / total)
                * 100,
                "genre_mapping_rate": (stats["successful_genre_mappings"] / total)
                * 100,
                "lyrics_success_rate": (stats["lyrics_found"] / total) * 100,
                "cover_art_found_rate": (stats["cover_art_found"] / total) * 100,
                "youtube_parser_rate": (stats["youtube_parser_used"] / total) * 100,
                "cache_hit_rate": (stats["cache_hits"] / cache_total) * 100,
            }
        )
        return stats

    def reset_statistics(self):
        self.processing_stats = EnhancedProcessingStats()
        self.processed_titles.clear()
        self.logger.info("📊 Verarbeitungsstatistiken zurückgesetzt")

    def cleanup(self):
        if hasattr(self, "metadata_cache_obj"):
            self.metadata_cache_obj.cleanup()
        if hasattr(self, "genius_client"):
            self.genius_client.close()
        self.logger.info("🧹 Enhanced Metadata Processor cleanup abgeschlossen")

    async def aclose(self) -> None:
        """
        Async-fähiger Cleanup für Komponenten, die asynchrone Ressourcen
        halten (aktuell: GeniusClient/aiohttp-Session). Ergänzt cleanup(),
        ersetzt es nicht - ruft es selbst NICHT auf (identisches Verhalten
        zum vorher in bot.py lebenden Code, der ebenfalls unabhängig von
        cleanup() lief).
        """
        genius = getattr(self, "genius_client", None)
        if not genius:
            return
        try:
            if hasattr(genius, "async_close") and asyncio.iscoroutinefunction(
                genius.async_close
            ):
                await genius.async_close()
                self.logger.debug("✅ GeniusClient async_close() aufgerufen")
            elif hasattr(genius, "_session"):
                session = genius._session
                if session and not session.closed:
                    await session.close()
                    self.logger.debug("✅ GeniusClient._session direkt geschlossen")
            if hasattr(genius, "close"):
                genius.close()
        except Exception as e:
            self.logger.debug(f"ℹ️ Async-Cleanup von GeniusClient: {e}")

    def invalidate_cache_entry(self, artist: str, title: str) -> None:
        """Invalidiert einen einzelnen Cache-Eintrag."""
        self.cache_handler.invalidate(artist, title)

    # ─────────────────────────────────────────────────────────────────────────
    # Artist/Titel-Swap ("Titel - Artist"-Schreibweise)
    # ─────────────────────────────────────────────────────────────────────────
    _TRAILING_BRACKET_RE = re.compile(r"\s*[\(\[][^\(\)\[\]]*[\)\]]\s*$")

    @classmethod
    def _split_trailing_brackets(cls, text: str) -> Tuple[str, str]:
        """Trennt angehängte Klammerzusätze ab: 'X (extended version)' →
        ('X', '(extended version)')."""
        core = (text or "").strip()
        suffix_parts: List[str] = []
        while True:
            m = cls._TRAILING_BRACKET_RE.search(core)
            if not m or m.start() == 0:
                break
            suffix_parts.insert(0, m.group(0).strip())
            core = core[: m.start()].strip()
        return core, " ".join(suffix_parts)

    def _swap_artist_title_if_known_artist_in_title(
        self, youtube_parsed: Dict[str, Any]
    ) -> bool:
        """Korrigiert die Schreibweise "Titel - Artist" (Live-Fund 2026-11-21:
        "Cumbia del olvido - Nicola Cruz (extended version)").

        Der YouTube-Parser ist zustandslos und liest immer "Artist - Titel".
        Steht hinten aber ein MANUELL bekannter Artist (artist_override /
        known_artist) und vorne ein NICHT bekannter Name (library_identity /
        parser), werden Artist und Titel getauscht.

        Bewusst konservativ (falscher Swap schadet mehr als ein verpasster):
          * nur Einzel-Artist links, keine Features, nichts bei Kollabs
          * rechte Seite (ohne Klammerzusatz) mindestens 2 Wörter
          * links darf KEIN override/known_artist/auto_learned_alias sein

        Gibt True zurück, wenn getauscht wurde (youtube_parsed wird in-place
        geändert), sonst False. Fehler führen nie zum Abbruch.
        """
        try:
            all_artists = youtube_parsed.get("all_artists") or []
            left = (youtube_parsed.get("artist") or "").strip()
            song_title = (youtube_parsed.get("song_title") or "").strip()
            if len(all_artists) != 1 or not left or not song_title:
                return False
            if youtube_parsed.get("featuring"):
                return False

            right_core, right_suffix = self._split_trailing_brackets(song_title)
            if not right_core or len(right_core.split()) < 2:
                return False
            if right_core.casefold() == left.casefold():
                return False

            # Eine der beiden Seiten ist ein Songtitel: nur nachschlagen, nichts lernen.
            right_ident = self.artist_identity_resolver.resolve(right_core, learn=False)
            if right_ident.source not in ("artist_override", "known_artist"):
                return False
            left_ident = self.artist_identity_resolver.resolve(left, learn=False)
            if left_ident.source in (
                "artist_override",
                "known_artist",
                "auto_learned_alias",
            ):
                return False

            new_title = f"{left} {right_suffix}".strip()
            youtube_parsed["artist"] = right_core
            youtube_parsed["all_artists"] = [right_core]
            youtube_parsed["raw_artist_string"] = right_core
            youtube_parsed["song_title"] = new_title
            self.logger.info(
                f"🔀 6️⃣pre Artist/Titel getauscht: '{left}' | '{song_title}' → "
                f"Artist '{right_core}' (Quelle: {right_ident.source}), "
                f"Titel '{new_title}'"
            )
            return True
        except Exception as e:
            self.logger.debug(f"Artist/Titel-Swap-Prüfung fehlgeschlagen: {e}")
            return False

    # ─────────────────────────────────────────────────────────────────────────
    # Hauptverarbeitung
    # ─────────────────────────────────────────────────────────────────────────
    async def _apply_discogs_genres(self, artist_name: str, resolution) -> None:
        """Überträgt Discogs-Genre-Evidenz des Hauptkünstlers als Secondary.

        Fehler dürfen den Download nie beeinträchtigen. Fehlt der Updater
        (isolierte Tests), passiert nichts.
        """
        updater = getattr(self, "discogs_genre_updater", None)
        if updater is None:
            return
        try:
            await asyncio.to_thread(updater.apply, artist_name, resolution)
        except Exception as exc:
            self.logger.warning(
                "Discogs-Genre-Update für '%s' fehlgeschlagen: %s", artist_name, exc
            )

    async def process_single_track(
        self,
        track_metadata,
        filename_fixer,
        playlist_metadata=None,
        dominant_artist=None,
    ):
        """Hauptmethode für Track-Verarbeitung"""
        data = track_metadata or {}
        names = names_from_track(
            data.get("channel") or data.get("uploader"),
            data.get("title"),
            data.get("artists"),
        )
        names.update(
            names_in_text(
                data.get("title"),
                getattr(self.artist_normalizer, "library_artists", None),
            )
        )
        names = self._prefer_known_spelling(names)
        with protecting(names), observing(data.get("title") or ""):
            return await self._process_single_track(
                track_metadata, filename_fixer, playlist_metadata, dominant_artist
            )

    async def _process_single_track(
        self,
        track_metadata,
        filename_fixer,
        playlist_metadata=None,
        dominant_artist=None,
    ):
        if track_metadata is None:
            self.logger.error("❌ track_metadata ist None!")
            return MetadataResult(
                success=False,
                title="Fehler",
                artist="Unbekannt",
                error="track_metadata is None",
            )

        self.logger.info("🚀 1️⃣ Starte erweiterte Track-Metadatenverarbeitung...")

        # ARCH-005 (Temp-Cleanup) Strategie C: vor Schritt 14 gebunden, damit
        # der except-Block unten immer einen definierten Wert sieht (auch
        # wenn der Fehler VOR Schritt 14 auftrat, wo original_path erst
        # gesetzt wird).
        original_path: Optional[Path] = None
        # DL-01: analog original_path vorab gebunden, damit der
        # CancelledError-Zweig unten sie immer sicher referenzieren kann,
        # auch wenn die Cancellation vor move_to_library() (Schritt 16)
        # eintraf.
        library_path: Optional[Path] = None

        try:
            self.processing_stats.total_processed += 1

            # ── 2. Cache-Check ───────────────────────────────────────────────
            self.logger.info("💾 2️⃣ Prüfe Metadaten-Cache...")
            report_step("Cache prüfen…")
            cache_result = self.cache_handler.check(track_metadata, dominant_artist)
            if cache_result:
                self.processing_stats.cache_hits += 1
                self.logger.info(f"💾✅ Cache-Treffer für: {cache_result.title}")
                report_step("Aus Cache übernommen")
                # Auch Cache-Treffer zählen als Download-Auflösung.
                try:
                    cached_artist = str(cache_result.artist or "").strip()
                    cached_title = str(cache_result.title or "").strip()
                    if cached_artist and cached_title:
                        cached_resolution = await asyncio.to_thread(
                            self.discogs_artist_id_resolver.resolve,
                            cached_artist,
                            cached_title,
                            "main",
                        )
                        await self._apply_discogs_genres(
                            cached_artist, cached_resolution
                        )
                except Exception as discogs_exc:
                    self.logger.warning(
                        "Discogs-ID-Auflösung beim Cache-Treffer fehlgeschlagen: %s",
                        discogs_exc,
                    )

                # Discogs-Featured-Cache: explizite Features auch bei Cache-Treffern
                # Der Cache enthält keine eigene Featured-Artist-Liste.
                # Deshalb werden ausschließlich explizite Features aus dem
                # aktuellen YouTube-Titel verwendet. Keine Kollaborations-
                # oder Namensheuristiken an dieser Stelle.
                try:
                    raw_cache_title = track_metadata.get("title")
                    cached_track_title = str(
                        cache_result.title or ""
                    ).strip()
                    cached_main_artist = str(
                        cache_result.artist or ""
                    ).strip()

                    if (
                        isinstance(raw_cache_title, str)
                        and raw_cache_title.strip()
                        and cached_track_title
                    ):
                        parsed_cache_title = parse_youtube_title(
                            raw_cache_title.strip()
                        )

                        feature_names = (
                            parsed_cache_title.get("featuring", [])
                            if isinstance(parsed_cache_title, dict)
                            else []
                        )

                        if not isinstance(feature_names, (list, tuple)):
                            feature_names = []

                        def _discogs_artist_key(value):
                            return " ".join(str(value).casefold().split())

                        seen_feature_keys = set()
                        main_artist_key = _discogs_artist_key(
                            cached_main_artist
                        )
                        if main_artist_key:
                            seen_feature_keys.add(main_artist_key)

                        for feature_name in feature_names:
                            if not isinstance(feature_name, str):
                                continue

                            feature_name = feature_name.strip()
                            feature_key = _discogs_artist_key(feature_name)

                            if not feature_name or not feature_key:
                                continue
                            if feature_key in seen_feature_keys:
                                continue

                            seen_feature_keys.add(feature_key)

                            try:
                                await asyncio.to_thread(
                                    self.discogs_artist_id_resolver.resolve,
                                    feature_name,
                                    cached_track_title,
                                    "featured",
                                )
                            except Exception as feature_exc:
                                self.logger.warning(
                                    "Discogs-ID-Auflösung für Featured Artist "
                                    "'%s' beim Cache-Treffer fehlgeschlagen: %s",
                                    feature_name,
                                    feature_exc,
                                )

                except Exception as feature_parse_exc:
                    self.logger.warning(
                        "Discogs-Featured-Artist-Ermittlung beim Cache-Treffer "
                        "fehlgeschlagen: %s",
                        feature_parse_exc,
                    )

                # P2-Fund (docs/FINDINGS_INDEX.md, "Metadata-Cache-Hit +
                # Duplicate-Cache leer"): bei einem Cache-Hit wird
                # move_to_library() (Schritt 16) gar nicht erst erreicht -
                # eine zu DIESEM Aufruf ggf. bereits frisch heruntergeladene
                # Rohdatei (typischerweise nach Leeren der Duplicate-Caches,
                # wodurch ein an sich schon vorhandener Track erneut
                # heruntergeladen wird) blieb dadurch bisher bis zum
                # naechsten 24h-Start-Sweep
                # (download_artifact_cleanup.cleanup_download_artifacts)
                # verwaist in Config.DOWNLOAD_DIR liegen. Cleanup sofort statt
                # erst beim naechsten Bot-Neustart; No-op, falls kein
                # filepath vorhanden ist oder es (regulaerer Fall) bereits
                # ausserhalb von DOWNLOAD_DIR liegt.
                cleanup_single_download_artifact(
                    (
                        Path(track_metadata.get("filepath"))
                        if track_metadata.get("filepath")
                        else None
                    ),
                    getattr(self.config, "DOWNLOAD_DIR", None),
                    self.logger,
                )
                return cache_result
            self.processing_stats.cache_misses += 1
            self.logger.info("💾❌ Kein Cache-Treffer. Starte volle Verarbeitung.")

            # ── 3. Basis-Daten ───────────────────────────────────────────────
            self.logger.debug("📋 3️⃣ Extrahiere Basis-Daten...")
            raw_title = track_metadata.get("title", "Unbekannter Titel")
            raw_artist = track_metadata.get("artist") or track_metadata.get("uploader")
            video_id = track_metadata.get("id")
            channel_name = (
                track_metadata.get("channel") or track_metadata.get("uploader") or ""
            )
            _channel_for_special_detection = (
                track_metadata.get("playlist_channel") or channel_name
            )
            try:
                # Ein Kanalname ist kein belegter Artist: nur nachschlagen.
                _normalized_channel = self.artist_normalizer.normalize(
                    _channel_for_special_detection, learn=False
                )
                if _normalized_channel and _normalized_channel.lower() not in (
                    "unknown",
                    "unbekannt",
                    "",
                ):
                    _channel_for_special_detection = _normalized_channel
            except Exception as _norm_err:
                self.logger.debug(
                    f"⚠️ Channel-Normalisierung fehlgeschlagen: {_norm_err}"
                )

            _PODCAST_CHANNELS = {"backstage boxengasse", "sky sport formel 1"}
            _is_podcast_channel = (
                channel_name.strip().lower() in _PODCAST_CHANNELS
                or _channel_for_special_detection.strip().lower() in _PODCAST_CHANNELS
            )

            _musicbrainz_answered = False
            if not _is_podcast_channel:
                _musicbrainz_answered = await self._protect_official_names(
                    raw_title, raw_artist
                )

            # ── 4. YouTube-Titel parsen ──────────────────────────────────────
            self.logger.debug("📺 4️⃣ Parse YouTube-Titel...")
            if _is_podcast_channel:
                youtube_parsed: Dict[str, Any] = {}
                youtube_parser_used = False
                parsed_by_artist_map = False
            else:
                youtube_parsed = parse_youtube_title(raw_title)
                youtube_parser_used = bool(
                    youtube_parsed.get("artist") or youtube_parsed.get("song_title")
                )
            if youtube_parser_used:
                self.processing_stats.youtube_parser_used += 1

            # ── 5. Artist-Map Fallback ───────────────────────────────────────
            self.logger.debug("🎯 5️⃣ Prüfe Artist-Map Fallback-Parsing...")
            parsed_by_artist_map = False
            if not _is_podcast_channel and (
                not youtube_parser_used or not youtube_parsed.get("song_title")
            ):
                if hasattr(self.artist_normalizer, "parse_youtube_title"):
                    artist_map_result = self.artist_normalizer.parse_youtube_title(
                        raw_title
                    )
                    if (
                        artist_map_result
                        and artist_map_result.get("title")
                        and artist_map_result.get("title") != raw_title
                    ):
                        youtube_parsed = {
                            "artist": artist_map_result.get("main_artist"),
                            "song_title": artist_map_result.get("title"),
                            "original_title": raw_title,
                        }
                        parsed_by_artist_map = True
                        self.processing_stats.artist_map_parsing_fallback += 1
                        self.logger.info(
                            f"🎯✅ Artist-Map Fallback: '{raw_title}' → "
                            f"Artist: '{artist_map_result.get('main_artist')}', "
                            f"Titel: '{artist_map_result.get('title')}'"
                        )

            # ── 5.5 Spezialkanal Pre-Check ───────────────────────────────────
            _special_channels_cfg = load_special_channels_merged(self.config)
            _channel_info = get_special_channel_info(
                _channel_for_special_detection, _special_channels_cfg
            )
            _is_special_channel_pre = bool(_channel_info)
            _pre_category = _channel_info[0] if _channel_info else None
            _canonical_channel_name = (
                _channel_info[1] if _channel_info else channel_name
            )

            if _is_special_channel_pre and dominant_artist:
                self.logger.info(
                    f"⭐ Spezialkanal erkannt – dominant_artist '{dominant_artist}' "
                    f"wird NICHT als Track-Künstler übernommen"
                )
                _effective_dominant = None
            else:
                _effective_dominant = dominant_artist

            # ── 5.6 Raw-Artist Bereinigung ───────────────────────────────────
            _effective_raw_artist = raw_artist
            _yt_has_artist = bool(
                youtube_parsed.get("artist") or youtube_parsed.get("all_artists")
            )

            if _yt_has_artist and raw_artist:
                _raw_l = raw_artist.strip().lower()
                _chan_l = _channel_for_special_detection.strip().lower()
                _uploader_l = (track_metadata.get("uploader") or "").strip().lower()
                _channel_l = channel_name.strip().lower() if channel_name else ""

                # raw_artist == Kanal-/Uploader-Name → kein echter Künstler-Tag
                if (
                    _raw_l == _chan_l
                    or (_chan_l and _raw_l in _chan_l)
                    or _raw_l == _uploader_l
                    or _raw_l == _channel_l
                ):
                    _effective_raw_artist = None
                    self.logger.debug(
                        f"🎤 [5.6] raw_artist '{raw_artist}' == uploader/channel "
                        f"→ ignoriert (YT-Parser liefert "
                        f"'{youtube_parsed.get('artist')}')"
                    )

            # ── 6. Artist-Bestimmung ─────────────────────────────────────────
            self.logger.info("🎤 6️⃣ Bestimme finalen Künstler...")
            report_step("Künstler bestimmen…")
            if not _is_podcast_channel and youtube_parsed.get("all_artists"):
                _original_all = youtube_parsed.get("all_artists", [])
                _cleaned_all = []
                for a in _original_all:
                    main, feats = split_main_and_featuring(a)
                    if main and main not in _cleaned_all:
                        _cleaned_all.append(main)
                    for f in feats:
                        if f and f not in _cleaned_all:
                            _cleaned_all.append(f)
                if _cleaned_all != _original_all:
                    youtube_parsed["all_artists"] = _cleaned_all

            if not _is_podcast_channel and youtube_parsed.get("artist"):
                _raw_parsed_artist = youtube_parsed.get("artist")
                _cleaned_main, _cleaned_feat = split_main_and_featuring(
                    _raw_parsed_artist
                )
                if _cleaned_feat:
                    youtube_parsed["artist"] = _cleaned_main
                    for f in _cleaned_feat:
                        if f not in youtube_parsed.get("all_artists", []):
                            youtube_parsed.setdefault("all_artists", []).append(f)

            _all_parsed_artists = youtube_parsed.get("all_artists", [])
            _first_artist = None
            if not _is_podcast_channel and _all_parsed_artists:
                _first_artist = _all_parsed_artists[0].strip()

            # ── 6pre. "Titel - Artist"-Swap (nur bei bekanntem Artist rechts) ─
            if not _is_podcast_channel and _first_artist:
                if self._swap_artist_title_if_known_artist_in_title(
                    youtube_parsed
                ):
                    _all_parsed_artists = youtube_parsed.get("all_artists", [])
                    _first_artist = _all_parsed_artists[0].strip()

            # ── 6a. Kollaborations-Override auf dem UNGESPLITTETEN Roh-String ──
            # Der YouTube-Parser zerlegt Mehrfach-Künstler ("A & B", "A x B",
            # "A / B", …) in all_artists. Bei Kollaborationen mit gemeinsamem
            # Nachnamen ("Fritz & Paul Kalkbrenner") entsteht dabei ein
            # abgeschnittener Primär-Künstler ("Fritz" statt "Fritz
            # Kalkbrenner") – ein anderer, realer Künstler (australische Band
            # "Fritz"), der zu falschem Genre und falschem Library-Ordner
            # führt (Download-Pipeline-Testlauf 2026-09-09). Ein generischer
            # Split-Heuristik-Ansatz ist NICHT sicher (Macklemore & Ryan
            # Lewis, Jay-Z & Kanye West, Tyler & Kali Uchis sind echte
            # Doppel-Primär-Acts). Deshalb: der VOLLE ungesplittete Roh-String
            # (youtube_parsed["raw_artist_string"]) wird gegen die
            # Override-Stufe des ArtistIdentityResolver geprüft. Greift dort
            # ein manueller mapping/artist_overrides.json-Eintrag UND ist der
            # Override eine Erweiterung des abgeschnittenen ersten Künstlers
            # ("fritz kalkbrenner" beginnt mit "fritz "), wird all_artists[0]
            # durch den Override ersetzt – der Zweit-Künstler bleibt als
            # Feature/Zweit-Artist erhalten (all_artists-Rest-Zweig, Schritt 6).
            # Geprüft werden zwei Formen: der rohe Artist-String des Parsers
            # (raw_artist_string – Separator je nach Parser-Pfad teils schon
            # normalisiert) UND die stabile Komma-Form ", ".join(all_artists),
            # die für jede Ausgangs-Schreibweise ("&"/"x"/"/"/"und") identisch
            # ist.
            if (
                not _is_podcast_channel
                and _first_artist
                and len(_all_parsed_artists) > 1
            ):
                _collab_forms = [
                    youtube_parsed.get("raw_artist_string"),
                    ", ".join(a.strip() for a in _all_parsed_artists if a.strip()),
                ]
                for _raw_collab in _collab_forms:
                    if not _raw_collab:
                        continue
                    _collab_ident = self.artist_identity_resolver.resolve(
                        _raw_collab
                    )
                    if _collab_ident.source != "artist_override":
                        continue
                    _ov = (_collab_ident.canonical or "").strip()
                    if _ov and _ov.lower().startswith(
                        _first_artist.lower() + " "
                    ):
                        self.logger.info(
                            f"🎤 6️⃣a Kollab-Override: '{_raw_collab}' → "
                            f"Primär-Künstler '{_first_artist}' → '{_ov}' "
                            f"(artist_overrides.json)"
                        )
                        _all_parsed_artists = [_ov] + _all_parsed_artists[1:]
                        youtube_parsed["all_artists"] = _all_parsed_artists
                        _first_artist = _ov
                        break

            _raw_artist_for_determination = (
                _first_artist or youtube_parsed.get("artist")
            )
            final_artist, _candidate_source, feat_artists_from_determination = (
                self.artist_processor.determine_best_artist(
                    raw_artist=_effective_raw_artist,
                    parsed_artist=_first_artist or youtube_parsed.get("artist"),
                    dominant_artist=_effective_dominant,
                    channel_name=channel_name,
                )
            )
            if _raw_artist_for_determination != final_artist:
                self.logger.info(
                    f"🎤 [6a] Artist-Bereinigung: "
                    f"'{_raw_artist_for_determination}' → '{final_artist}' "
                    f"(Rohquelle: {_candidate_source})"
                )

            # ── 6b. Artist-Identity-Auflösung (ARCH Artist-Identity, Phase B) ─
            # determine_best_artist() hat den Kandidaten gewaehlt, bereinigt
            # und string-normalisiert; _candidate_source ist die ROHNAMEN-
            # Herkunft (youtube_parsed / playlist_dominant / raw_metadata /
            # channel_fallback / fallback). Der ArtistIdentityResolver leitet
            # daraus die kanonische IDENTITAET ab und liefert die tatsaechliche
            # Entscheidungsquelle (artist_override / known_artist /
            # auto_learned_alias / library_identity / parser) plus known-Flag.
            #
            # Finding F-02: vorher wurde artist_source hier bedingungslos mit
            # "first_artist_from_title" ueberschrieben - dadurch war nicht
            # erkennbar, ob ein Mapping gegriffen hat. Diese Ueberschreibung
            # entfaellt ersatzlos.
            if _candidate_source == "playlist_dominant":
                self.processing_stats.dominant_artist_used += 1

            if _is_podcast_channel or _candidate_source == "fallback":
                # Podcast bzw. kein gueltiger Kandidat: keine Identity-
                # Aufloesung, Rohwert unveraendert. known=False -> Artist-
                # AutoLearn-Gate bleibt zu (Podcast/Fallback lernen ohnehin
                # nie).
                artist_source = _candidate_source
                artist_known = False
            else:
                _pre_resolve_artist = final_artist
                _identity = self.artist_identity_resolver.resolve(
                    final_artist,
                    ctx={
                        "channel": channel_name,
                        "uploader": track_metadata.get("uploader", ""),
                        # Phase F: MBID hier (Schritt 6) noch nicht ermittelt.
                        "artist_mbid": None,
                    },
                )
                final_artist = _identity.canonical or final_artist
                artist_source = _identity.source
                artist_known = _identity.known
                if _pre_resolve_artist != final_artist:
                    self.logger.info(
                        f"🎤 [6b] Artist-Identity: "
                        f"'{_pre_resolve_artist}' → '{final_artist}' "
                        f"(Quelle: {artist_source}, bekannt: {artist_known})"
                    )

            self.logger.info(
                f"🎤✅ Finaler Künstler: '{final_artist}' "
                f"(Quelle: {artist_source}, bekannt: {artist_known})"
            )
            if artist_known or _candidate_source == "playlist_dominant":
                self.processing_stats.successful_normalizations += 1

            # Feature-Split (ARTIST-001-Fix: Haupt-/Feature-Trennung kommt
            # jetzt bereits korrekt aus determine_best_artist() - VOR der
            # Normalisierung ermittelt, statt hier ein zweites Mal auf dem
            # bereits normalisierten (und dadurch ggf. abgeflachten)
            # final_artist-String zu raten.)
            if not _is_podcast_channel:
                feat_artists_raw = feat_artists_from_determination
                if feat_artists_raw:
                    feat_artists = list(
                        dict.fromkeys(
                            fa_clean.strip()
                            for fa in feat_artists_raw
                            for fa_clean, _ in [split_main_and_featuring(fa)]
                            if fa_clean
                            and fa_clean.strip().lower() != final_artist.strip().lower()
                        )
                    )
                else:
                    feat_artists = []
            else:
                feat_artists = []

            if (
                _all_parsed_artists
                and not feat_artists
                and len(_all_parsed_artists) > 1
            ):
                _remaining = list(
                    dict.fromkeys(
                        a_clean.strip()
                        for a in _all_parsed_artists
                        if a.strip().lower() != final_artist.strip().lower()
                        for a_clean, _ in [split_main_and_featuring(a)]
                        if a_clean
                        and a_clean.strip().lower() != final_artist.strip().lower()
                    )
                )
                if _remaining:
                    feat_artists = _remaining

            # Feature-Artists, die der YouTube-Parser aus einem
            # "feat."/"ft."/"featuring" IM TITEL extrahiert hat, stehen in
            # youtube_parsed["featuring"] - eine eigene Liste, die weder
            # determine_best_artist() (sieht nur den Artist-Teil) noch der
            # all_artists-Rest-Zweig oben abdeckt. Ohne diese Zusammenfuehrung
            # ging z. B. "Akon - Smack That ft. Eminem" -> Eminem komplett aus
            # den Tags verloren (Download-Pipeline-Testlauf 2026-09-09,
            # Finding A). Dedupe case-insensitiv gegen die bereits ermittelten
            # feat_artists und gegen final_artist.
            if not _is_podcast_channel and youtube_parsed.get("featuring"):
                _title_feats = list(
                    dict.fromkeys(
                        fa_clean.strip()
                        for fa in youtube_parsed["featuring"]
                        for fa_clean, _ in [split_main_and_featuring(fa)]
                        if fa_clean
                        and fa_clean.strip().lower() != final_artist.strip().lower()
                    )
                )
                _seen = {f.strip().lower() for f in feat_artists}
                feat_artists = feat_artists + [
                    f for f in _title_feats if f.strip().lower() not in _seen
                ]

            # ── 7. Titel-Bereinigung ─────────────────────────────────────────
            self.logger.info(f"🎵 7️⃣ Bestimme finalen Titel...")
            report_step("Titel bestimmen…")
            if _is_podcast_channel:
                clean_title = raw_title.strip()
            else:
                parsed_song_title = youtube_parsed.get("song_title")
                if parsed_song_title and len(parsed_song_title.strip()) >= 3:
                    clean_title = self.title_cleaner.light_title_cleanup(
                        parsed_song_title.strip(), final_artist
                    )
                else:
                    clean_title = self.title_cleaner.light_title_cleanup(
                        raw_title, final_artist
                    )

            if not _is_podcast_channel:
                feat_artists = await self._complete_feature_artists(
                    final_artist,
                    clean_title,
                    feat_artists,
                    track_metadata.get("artists"),
                    ask_musicbrainz=_musicbrainz_answered,
                )

            # Discogs-IDs unabhängig vom Genre-Mapping aufbauen.
            # Hauptkünstler und Featured Artists werden getrennt geprüft.
            try:
                discogs_targets = [(final_artist, "main")]
                discogs_targets.extend((name, "featured") for name in feat_artists)
                for discogs_name, discogs_role in discogs_targets:
                    if not isinstance(discogs_name, str) or not discogs_name.strip():
                        continue
                    try:
                        discogs_resolution = await asyncio.to_thread(
                            self.discogs_artist_id_resolver.resolve,
                            discogs_name.strip(),
                            clean_title,
                            discogs_role,
                        )
                        if discogs_role == "main":
                            await self._apply_discogs_genres(
                                discogs_name.strip(), discogs_resolution
                            )
                    except Exception as discogs_exc:
                        self.logger.warning(
                            "Discogs-ID-Auflösung für '%s' fehlgeschlagen: %s",
                            discogs_name,
                            discogs_exc,
                        )
            except Exception as discogs_exc:
                self.logger.warning("Discogs-ID-Auflösung fehlgeschlagen: %s", discogs_exc)

            # Live-Fund 2026-09-02 (Nutzer-Report): search_title_for_genre
            # wurde bisher NEU aus den ROHEN Quellen
            # (youtube_parsed.get("song_title")/raw_title) berechnet - ein
            # separater Pfad, der von light_title_cleanup() (inkl. dessen
            # Produzenten-Credit-/Anfuehrungszeichen-Bereinigung) nie
            # profitierte. clean_title (oben, Schritt 7) ist bereits der
            # tatsaechlich final geschriebene, vollstaendig bereinigte
            # Titel - Lyrics/Cover verwenden ihn bereits korrekt (siehe
            # Schritt 10/11b unten), MusicBrainz (Genre- UND
            # Album-Suche) aber bisher nicht, was real zu einer erfolglosen
            # MusicBrainz-Suche mit z.B. '"ADLIBS" prod. Safecall777' statt
            # 'ADLIBS' fuehrte. build_search_title() macht auf clean_title
            # weiterhin seine eigene, zusaetzliche Versions-/Remaster-
            # Bereinigung fuer die Suchanfrage - keine doppelte/abweichende
            # Bereinigungslogik, nur ein saubererer Ausgangspunkt.
            search_title_for_genre = self.title_cleaner.build_search_title(
                parsed_title=clean_title,
                original_title=clean_title,
                final_artist=final_artist,
            )

            # ── 8. Duplikat-Erkennung ────────────────────────────────────────
            title_key = f"{final_artist}|{clean_title}".lower()
            is_duplicate = title_key in self.processed_titles
            if is_duplicate:
                self.processing_stats.duplicate_tracks += 1
                self.logger.warning(
                    f"🔄 8️⃣ Duplikat erkannt: {final_artist} - {clean_title}"
                )
            else:
                self.logger.info(
                    f"🔄 8️⃣ Kein Duplikat: {final_artist} - {clean_title}"
                )
            self.processed_titles.add(title_key)

            # ── 9. Genre ─────────────────────────────────────────────────────────────
            self.logger.info("🏷️ 9️⃣ Bestimme Genre...")
            report_step("Genre bestimmen…")
            genres_result = await self._determine_genre_with_stats(
                track_metadata=track_metadata,
                artist_name=final_artist,
                channel_name=channel_name,
                canonical_channel_name=_canonical_channel_name,
                is_special_channel=_is_special_channel_pre,
                feat_artists=feat_artists,
                clean_title=search_title_for_genre,
            )

            # ── 9b. MBIDs aus Genre-Pipeline übernehmen ─────────────────────────────
            _mb_ids_from_genre = getattr(genres_result, "mb_ids", None) or {}

            if _mb_ids_from_genre:
                _id_mapping = {
                    "recording_id": "musicbrainz_recording_id",
                    "release_id": "musicbrainz_release_id",
                    "release_group_id": "musicbrainz_release_group_id",
                    "artist_id": "musicbrainz_artist_id",
                    "isrc": "isrc",
                }
                _ids_written = []
                for src_key, dst_key in _id_mapping.items():
                    val = _mb_ids_from_genre.get(src_key)
                    if val and not track_metadata.get(dst_key):
                        track_metadata[dst_key] = val
                        _ids_written.append(src_key)
                if _ids_written:
                    self.logger.info(
                        f"🔖 [MB-IDs] Aus Genre-Pipeline übernommen: {_ids_written}"
                    )

            # ── 10. Lyrics ───────────────────────────────────────────────────
            self.logger.info("📜 1️⃣0️⃣ Suche nach Lyrics...")
            report_step("Lyrics suchen…")
            lyrics, lyrics_source = (
                await self.lyrics_processor.fetch_lyrics_with_fallback(
                    artist=final_artist,
                    title=clean_title,
                    fallback_artists=feat_artists or [],
                )
            )
            if lyrics:
                self.processing_stats.lyrics_found += 1

            # ── 11a. MB-IDs vorab holen (für Cover) ──────────────────────────

            _mb_album_prefetch: Optional[Dict[str, Any]] = None
            _ids_already_known = False  # Default; wird ggf. unten überschrieben
            if not _is_special_channel_pre:
                _ids_already_known = bool(
                    track_metadata.get("musicbrainz_recording_id")
                    or track_metadata.get("musicbrainz_release_id")
                    or track_metadata.get("musicbrainz_release_group_id")
                )
                if _ids_already_known:
                    # IDs kamen aus der Genre-Pipeline → MB-Call überspringen
                    self.logger.info(
                        "🔖 1️⃣1️⃣a MB-IDs bereits aus Genre-Pipeline vorhanden "
                        "→ überspringe zweiten MusicBrainz-Aufruf"
                    )

                else:
                    self.logger.debug(
                        "🔖 1️⃣1️⃣a Hole MB-IDs vorab (noch keine IDs bekannt)..."
                    )
                    _mb_album_prefetch = (
                        await self.album_processor.fetch_album_from_musicbrainz(
                            artist=final_artist,
                            title=search_title_for_genre,
                        )
                    )

                    if _mb_album_prefetch:

                        def _pick(*keys):
                            for k in keys:
                                v = _mb_album_prefetch.get(k)
                                if v:
                                    return v
                            return None

                        _rec_id = _pick(
                            "recording_id", "mbid", "musicbrainz_recording_id"
                        )
                        _art_id = _pick("artist_id", "musicbrainz_artist_id")
                        _rel_id = _pick("release_id", "musicbrainz_release_id")
                        _rg_id = _pick(
                            "release_group_id", "musicbrainz_release_group_id"
                        )
                        _isrc = _pick("isrc")

                        track_metadata["musicbrainz_recording_id"] = _rec_id
                        track_metadata["musicbrainz_artist_id"] = _art_id
                        track_metadata["musicbrainz_release_id"] = _rel_id
                        track_metadata["musicbrainz_release_group_id"] = _rg_id
                        track_metadata["isrc"] = _isrc

                        _filled = sum(
                            1 for x in [_rec_id, _art_id, _rel_id, _rg_id] if x
                        )
                        self.logger.info(
                            f"🔖 1️⃣1️⃣a {_filled}/4 MB-IDs in track_metadata geschrieben "
                            f"(rg={(_rg_id or '')[:8] or '–'} artist={(_art_id or '')[:8] or '–'})"
                        )
                        if _rg_id:
                            self.logger.info(
                                f"🎨 Release-Group ID für Fanart.tv Album: {_rg_id[:8]}..."
                            )
                        if _art_id:
                            self.logger.info(
                                f"🎤 Artist ID für Fanart.tv Artist: {_art_id[:8]}..."
                            )

            # ── 11b. Cover-Art ───────────────────────────────────────────────
            self.logger.info("🖼️ 1️⃣1️⃣b Lade Cover-Art...")
            report_step("Cover laden…")
            cover_art = track_metadata.get("cover_art")
            cover_source = None

            if cover_art:
                self.processing_stats.cover_art_found += 1
                cover_source = "embedded"
            else:

                def _get_mb_id(tm_key: str, prefetch_key: str) -> Optional[str]:
                    return track_metadata.get(tm_key) or (
                        _mb_album_prefetch.get(prefetch_key)
                        if _mb_album_prefetch
                        else None
                    )

                _cover_release_id = _get_mb_id("musicbrainz_release_id", "release_id")
                _cover_release_group_id = _get_mb_id(
                    "musicbrainz_release_group_id", "release_group_id"
                )
                _cover_artist_mbid = _get_mb_id("musicbrainz_artist_id", "artist_id")

                _mb_id_count = sum(
                    1
                    for x in [
                        _cover_release_id,
                        _cover_release_group_id,
                        _cover_artist_mbid,
                    ]
                    if x
                )
                if _mb_id_count:
                    self.logger.info(
                        f"🔖 [COVER] {_mb_id_count}/3 MB-IDs für Cover verfügbar "
                        f"(release={(_cover_release_id or '')[:8] or '–'} "
                        f"rg={(_cover_release_group_id or '')[:8] or '–'})"
                    )
                else:
                    self.logger.debug("🔖 [COVER] Keine MB-IDs → nur YouTube/API-Suche")

                # FINDING-1 (Post-Baseline-Triage, COVER-BLOCKING): get_cover_art()
                # ist eine synchrone Methode, die pro Track bis zu 6 Quellen
                # sequenziell mit je timeout=8s abfragt (worst case ~48s). Ohne
                # asyncio.to_thread() blockierte dieser Aufruf den gesamten
                # Event-Loop fuer alle Telegram-Nutzer, bei jedem Track -
                # strukturell identisch zum bereits behobenen yt-dlp-Blocking-Fund
                # (siehe download_executor.py::extract_info_async()).
                cover_art, cover_source = await asyncio.to_thread(
                    self.cover_processor.get_cover_art,
                    video_id=video_id,
                    release_id=_cover_release_id,
                    release_group_mbid=_cover_release_group_id,
                    artist_mbid=_cover_artist_mbid,
                    artist_name=final_artist,
                    track_title=clean_title,
                )
                if cover_art:
                    self.processing_stats.cover_art_found += 1
                    self.logger.info(
                        f"🖼️✅ Cover-Art geladen: {clean_title} (Quelle: {cover_source})"
                    )

            # ── 12. Album/Jahr ───────────────────────────────────────────────
            self.logger.info("💿 1️⃣2️⃣ Bestimme Album & Jahr...")
            report_step("Album & Jahr bestimmen…")
            album_info = self.album_processor.determine_album_info(
                track_metadata=track_metadata,
                playlist_metadata=playlist_metadata,
                final_artist=final_artist,
            )

            # ── 13. Track-Nummer ─────────────────────────────────────────────
            track_number = self.album_processor.determine_track_number(
                track_metadata=track_metadata,
                playlist_metadata=playlist_metadata,
            )
            self.logger.info(
                f"🔢 1️⃣3️⃣ Track-Nummer: {track_number if track_number else '—'}"
            )

            # ── 14. Dateipfad-Prüfung ────────────────────────────────────────
            source_filepath_str = track_metadata.get("filepath")
            if not source_filepath_str:
                raise ValueError(
                    "❌ Kritischer Schlüssel 'filepath' fehlt in den Metadaten."
                )
            original_path = Path(source_filepath_str)
            if not original_path.exists():
                raise FileNotFoundError(
                    f"❌ Quelldatei nicht gefunden: {original_path}"
                )
            try:
                self.logger.debug(
                    f"📁 1️⃣4️⃣ Quelldatei geprüft: {original_path.name} "
                    f"({original_path.stat().st_size // 1024} KB)"
                )
            except OSError:
                pass

            is_single_download = playlist_metadata is None

            # Eigenständige Singles ohne ermittelte Tracknummer bekommen "1",
            # damit trkn/TRCK nicht fehlen. Spezialkanäle/Podcasts bleiben
            # bewusst ausgenommen (bisherige Metadatenlogik unverändert).
            if (
                is_single_download
                and not _is_special_channel_pre
                and not track_number
            ):
                track_number = 1
                self.logger.info(
                    "🔢 Eigenständiger Single-Download: fehlende Tracknummer wird auf 1 gesetzt."
                )

            # ── 15. Spezialkanal-Logik ───────────────────────────────────────
            is_special_channel = _is_special_channel_pre
            category = _pre_category
            artist_for_filename = final_artist
            artist_for_metadata = final_artist

            if is_special_channel:
                album_info["album_artist"] = _canonical_channel_name
                album_info["album"] = _canonical_channel_name
                if category and category.lower() == "podcast":
                    _playlist_name = (
                        track_metadata.get("playlist_name")
                        or track_metadata.get("playlist_album")
                        or _canonical_channel_name
                    )
                    artist_for_filename = _canonical_channel_name
                    artist_for_metadata = _canonical_channel_name
                    final_artist = _canonical_channel_name
                    album_info["album_artist"] = _canonical_channel_name
                    album_info["album"] = _playlist_name

            elif is_single_download:

                _mb_album = _mb_album_prefetch
                if _mb_album is None and _ids_already_known:

                    _mb_album = (
                        await self.album_processor.fetch_album_from_musicbrainz(
                            artist=final_artist,
                            title=search_title_for_genre,
                        )
                        if not track_metadata.get("album")
                        else None
                    )
                if _mb_album and _mb_album.get("album"):
                    album_info["album"] = _mb_album["album"]
                    self.logger.info(f"💿 MusicBrainz Album: {_mb_album['album']!r}")

                # Das Datum des Aufnahmen-Treffers kann von einer Live- oder
                # Sampler-Fassung stammen und zählt deshalb nicht.
                try:
                    album_info["year"] = (
                        await self.album_processor.resolve_single_year(
                            final_artist, clean_title, album_info.get("year")
                        )
                    )
                except Exception as e:
                    self.logger.debug(f"💿 Jahresermittlung fehlgeschlagen: {e}")
                self.logger.info(f"📅 Erscheinungsjahr: {album_info.get('year')}")

                single_album_template = getattr(
                    self.config, "SINGLE_ALBUM_TEMPLATE", "{title} - Single"
                )
                album_info["album"] = single_album_template.format(
                    title=clean_title,
                    artist=final_artist,
                    year=album_info.get("year") or "",
                )
                album_info["album_artist"] = final_artist
                self.logger.info(f"🎯 [SINGLE-MODE] Album: {album_info['album']!r}")

            self.logger.info(
                f"⭐ 1️⃣5️⃣ Spezialkanal: "
                f"{'JA' if is_special_channel else 'nein'} "
                f"(Kategorie: {category or '—'}, "
                f"Artist fürs Tagging: '{artist_for_metadata}')"
            )

            # --- 15b. Loudness → verlustfreier ReplayGain-Tag ───────────────
            # PERF (Download-Pipeline-Optimierung 2026-09-09): früher lief hier
            # AudioEnhancer.normalize_loudness() — zwei volle FFmpeg-Passes mit
            # `-c:a aac -b:a 192k`, d.h. ein kompletter verlustbehafteter
            # AAC→AAC-Re-Encode pro Track (~22 s im Log, ~49 % der gesamten
            # Pipeline, gemessen). Ersetzt durch einen EBU-R128-Scan, der einen
            # ReplayGain-2.0-Tag schreibt (rsgain ~1,5 s, Fallback FFmpeg-
            # Analyse ~9 s) — der Audio-Stream bleibt byte-identisch, Navidrome
            # bringt die Datei über den RG-Tag auf Ziel-Lautheit. Deckt sich
            # mit der Nutzer-Entscheidung 2026-09-04 für den Repair-Pfad
            # (docs/library/LIBRARY_REPAIR.md §6b) und schließt das offene DEFER-
            # Finding "Schritt 15b LUFS-Ziel verifizieren".
            self.logger.info("🔊 1️⃣5️⃣b ReplayGain-Analyse + Tag (kein Re-Encode)...")
            report_step("ReplayGain-Analyse…")
            _loudness_ok = False
            try:
                from utils.audio_enhancer import AudioEnhancer
                from services.metadata.loudness_replaygain import apply_replaygain_tags

                _content_type = (
                    "podcast"
                    if (category and category.lower() == "podcast")
                    else "music"
                )
                _target_lufs = AudioEnhancer.get_target_lufs(_content_type)

                # asyncio.to_thread: der Scan ist ein blockierender
                # subprocess.run() (FINDING-1/7-Muster) - nie direkt im
                # Event-Loop-Thread.
                _loudness_ok, _rg_gain = await asyncio.to_thread(
                    apply_replaygain_tags,
                    str(original_path),
                    _target_lufs,
                )
                if _loudness_ok:
                    self.logger.info(
                        f"🔊✅ ReplayGain gesetzt (Ziel {_target_lufs} LUFS, "
                        f"{_content_type}, gain={_rg_gain if _rg_gain is not None else '?'} dB): "
                        f"{original_path.name}"
                    )
                else:
                    self.logger.warning(
                        f"🔊⚠️ ReplayGain-Analyse fehlgeschlagen (nicht kritisch): "
                        f"{original_path.name}"
                    )
            except ImportError:
                self.logger.debug(
                    "🔊 ReplayGain-Modul nicht verfügbar – Schritt übersprungen"
                )
            except Exception as _loud_err:
                self.logger.warning(
                    f"🔊⚠️ ReplayGain-Analyse Fehler (nicht kritisch): {_loud_err}"
                )

            # ── 16. Datei verschieben ────────────────────────────────────────
            # PERF (Download-Pipeline-Optimierung 2026-09-09, M1): merken, ob
            # der Zielordner des Artists schon existierte - Schritt 19d frischt
            # den ArtistIdentityResolver (Library-Disk-Scan + 3 YAML-Reloads)
            # nur noch auf, wenn dieser Download tatsaechlich etwas an den
            # Identitaetsquellen geaendert hat (neuer Ordner ODER AutoLearn-
            # Schreibvorgang), statt pauschal bei jedem known=False-Track (bei
            # Playlists pro Track ein voller Disk-Walk).
            _artist_dir_existed_before_move = False
            try:
                _lib_root = Path(getattr(self.config, "LIBRARY_DIR", "library"))
                _artist_dir_existed_before_move = (
                    any(
                        p.is_dir()
                        and p.name.strip().lower()
                        == artist_for_filename.strip().lower()
                        for p in _lib_root.iterdir()
                    )
                    if _lib_root.is_dir()
                    else False
                )
            except Exception:  # noqa: BLE001
                _artist_dir_existed_before_move = False

            self.logger.info("📂 1️⃣6️⃣ Verschiebe Datei in die Bibliothek...")
            report_step("In Bibliothek verschieben…")
            library_path, renamed_due_to_conflict = filename_fixer.move_to_library(
                source_path=original_path,
                artist=artist_for_filename,
                album=album_info.get("album"),
                title=clean_title,
                year=album_info.get("year"),
                track_number=track_number,
                is_single=is_single_download,
                uploader=_canonical_channel_name,
            )

            # ── 17. Metadaten schreiben ──────────────────────────────────────
            self.logger.info("📝 1️⃣7️⃣ Schreibe Metadaten-Tags...")
            report_step("Tags schreiben…")
            try:
                # AE-12 (docs/archive/MusicBot_AE12_DESIGN_SAFETY_AUDIT.md): write_tags()
                # lief bisher synchron direkt im Event-Loop-Thread. Seit dem
                # AE-11-Fix (Copy+Tag+Replace statt In-Place-Save) real gegen
                # 10-100MB-Dateien gemessen: 0 von 0 moeglichen Heartbeat-Ticks
                # bei jeder getesteten Groesse, mit Laufzeiten bis 1,6s unter
                # realer I/O-Last (Podcast-Klasse-Dateien) - der gesamte Bot war
                # waehrenddessen fuer ALLE Telegram-Nutzer eingefroren. Kein
                # Lock noetig (anders als beim strukturell verwandten AE-10):
                # TagWriter haelt keinen globalen mutierbaren Zustand (kein
                # Analogon zu matplotlib.pyplot), deterministisch mit 5
                # gleichzeitigen Threads auf unterschiedlichen Dateien
                # verifiziert (siehe Audit-Dokument, Abschnitt 7D).
                await asyncio.to_thread(
                    self.tag_writer.write_tags,
                    target_path=library_path,
                    artist=artist_for_metadata,
                    album_info=album_info,
                    title=clean_title,
                    track_number=track_number,
                    genres_result=genres_result,
                    lyrics=lyrics,
                    cover_art=cover_art,
                    feat_artists=feat_artists,
                    mb_ids={
                        "recording_id": track_metadata.get("musicbrainz_recording_id"),
                        "artist_id": track_metadata.get("musicbrainz_artist_id"),
                        "release_id": track_metadata.get("musicbrainz_release_id"),
                        "release_group_id": track_metadata.get(
                            "musicbrainz_release_group_id"
                        ),
                        "isrc": track_metadata.get("isrc"),
                    },
                )
            except Exception as tag_err:
                # FINDING-2 (Post-Baseline-Triage, PARTIAL-FAILURE-LIBRARY):
                # move_to_library() (Schritt 16) lief bereits erfolgreich -
                # ohne diesen Cleanup wuerde eine unvollstaendig/falsch
                # getaggte Datei dauerhaft in der Library liegen bleiben
                # (kein Artist/Album/Genre/Lyrics/Cover), waehrend der
                # Download dem Nutzer als fehlgeschlagen gemeldet wird.
                # cleanup_single_download_artifact() im aeusseren except
                # deckt das NICHT ab (No-op, sobald original_path nicht mehr
                # existiert - siehe dortiger Kommentar). Entfernt die
                # inkonsistente Datei gezielt hier, am Ort des Fehlers, und
                # reicht die Exception unveraendert an den aeusseren
                # except-Block weiter (identisches Fehlerverhalten/
                # MetadataResult wie zuvor).
                self.logger.error(
                    f"💥 Tag-Schreibfehler nach Bibliotheks-Move — entferne "
                    f"unvollständig getaggte Datei: {library_path} ({tag_err})"
                )
                try:
                    if library_path and Path(library_path).exists():
                        Path(library_path).unlink()
                        self.logger.info(
                            f"🧹 Inkonsistente Library-Datei entfernt: {library_path}"
                        )
                except OSError as cleanup_err:
                    self.logger.error(
                        f"❌ Konnte inkonsistente Library-Datei nicht entfernen: "
                        f"{cleanup_err}"
                    )
                raise

            # ── 18. Ergebnis erstellen ───────────────────────────────────────
            result = MetadataResult(
                success=True,
                title=clean_title,
                artist=artist_for_metadata,
                album=album_info.get("album"),
                album_artist=album_info.get("album_artist"),
                year=album_info.get("year"),
                track_number=track_number,
                lyrics=lyrics,
                lyrics_source=lyrics_source,
                cover_art=cover_art,
                cover_embedded=bool(cover_art),
                loudness_normalized=_loudness_ok,
                genres=(
                    {
                        "primary": genres_result.primary,
                        "secondary": genres_result.secondary,
                    }
                    if genres_result and genres_result.primary
                    else None
                ),
                genre_source=genres_result.source if genres_result else None,
                filepath=original_path,
                library_path=library_path,
                renamed_due_to_conflict=renamed_due_to_conflict,
                url=track_metadata.get("webpage_url"),
                original_metadata=track_metadata,
                artist_source=artist_source,
                artist_known=artist_known,
                title_cleaned=clean_title != raw_title,
                is_duplicate=is_duplicate,
                from_cache=False,
                # MusicBrainz IDs – aus track_metadata übernehmen (wurden in
                # Schritt 9b und/oder 11a befüllt)
                mb_recording_id=track_metadata.get("musicbrainz_recording_id"),
                mb_artist_id=track_metadata.get("musicbrainz_artist_id"),
                mb_release_id=track_metadata.get("musicbrainz_release_id"),
                mb_release_group_id=track_metadata.get("musicbrainz_release_group_id"),
                mb_isrc=track_metadata.get("isrc"),
            )
            _mb_count = sum(
                1
                for f in [
                    result.mb_recording_id,
                    result.mb_artist_id,
                    result.mb_release_id,
                    result.mb_release_group_id,
                ]
                if f
            )
            if _mb_count:
                self.logger.info(
                    f"🔖 MetadataResult enthält {_mb_count}/4 MusicBrainz-IDs "
                    f"(recording={( result.mb_recording_id or '')[:8] or '–'})"
                )
            self.logger.info(
                f"📦 1️⃣8️⃣ MetadataResult: success={result.success}, "
                f"artist='{result.artist}', title='{result.title}', "
                f"mb_ids={_mb_count}/4, "
                f"genres={'ja' if result.genres else 'nein'}"
            )

            # ── 18b. Dateikonflikt: unterlegener Lauf endet hier ─────────────
            # move_to_library() hat den Zielnamen bereits an einen anderen
            # Lauf verloren (" (N)"-Suffix). Der Aufrufer loescht diese Kopie
            # und meldet ein Duplikat - der Gewinner persistiert Cache und
            # Auto-Learn selbst. Ein Cache-Store haette dessen Eintrag mit dem
            # Pfad der geloeschten Kopie ueberschrieben, Auto-Learn haette
            # denselben Track doppelt gezaehlt.
            if renamed_due_to_conflict:
                self.logger.warning(
                    f"⚠️ Dateikonflikt beim Verschieben ('{artist_for_metadata}' - "
                    f"'{clean_title}') — überspringe Cache-Store und Auto-Learn"
                )
                return result

            # ── 19. Cache speichern ──────────────────────────────────────────
            self.cache_handler.store(result, dominant_artist, cover_source=cover_source)
            self.logger.info(
                f"💾 1️⃣9️⃣ Metadaten-Cache gespeichert für "
                f"'{artist_for_metadata}' - '{clean_title}'"
            )

            # ── 19b. Auto-Learning ───────────────────────────────────────────
            if genres_result and genres_result.primary:
                genre_source = getattr(genres_result, "source", "unknown")
                auto_learn_disabled = getattr(
                    genres_result, "auto_learn_disabled", False
                )
                if (
                    genre_source not in ("none", "unknown")
                    and not auto_learn_disabled
                    # AUTOLEARN-GENRE-AGG: vorher _is_genre_already_learned()
                    # (blockierte JEDEN weiteren Aufruf sobald irgendein
                    # Auto-Learn-Eintrag existierte - "last value wins for-
                    # ever"). Jetzt nur noch der manuelle Block, damit
                    # learn_genre() ueber mehrere Tracks/Laeufe hinweg
                    # weiter aggregieren kann (Auto-Learn-Auftrag
                    # Abschnitt 11/12/13/14).
                    and not self.auto_learn_manager._is_genre_manually_defined(
                        final_artist
                    )
                ):
                    genre_info = self.auto_learn_manager.create_genre_info_from_result(
                        genres_result
                    )
                    try:
                        await self.auto_learn_manager.learn_genre(
                            canonical_name=final_artist,
                            genre_result=genre_info,
                            raw_name=(
                                track_metadata.get("uploader")
                                or track_metadata.get("artist")
                                or final_artist
                            ),
                        )
                    except Exception as _learn_err:
                        self.logger.warning(
                            f"⚠️ Genre-Learning fehlgeschlagen: {_learn_err}"
                        )

            # Zusatzfilter für Artist-AutoLearn auf _candidate_source (die
            # Rohnamen-Herkunft aus determine_best_artist()): nur titel-/
            # rohmetadaten-basierte Kandidaten lernen, NIE "channel_fallback"
            # (bei einem Repost-/Compilation-Kanal waere das kein echter
            # Kuenstlername). ARCH Artist-Identity Phase E: das frühere
            # "first_artist_from_title" (nur ein EMP-internes Relabel von
            # "youtube_parsed") entfällt - der ArtistIdentityResolver liefert
            # die echte Quelle, das known-Flag ist das primäre Gate.
            # M1: sammelt, ob AutoLearn in diesem Track wirklich etwas
            # persistiert hat (Alias/known_artist bzw. Feature-Artist) -
            # Steuer-Input für den bedingten Resolver-Refresh in Schritt 19d.
            _autolearn_wrote = False
            _learn_sources = {
                "youtube_parsed",
                "raw_metadata",
            }
            # AUTOLEARN-001: _is_podcast_channel prueft nur eine hartcodierte
            # 2-Kanal-Liste. download_utils.py hatte zusaetzlich einen externen,
            # redundanten learn_artist()-Aufruf mit einer breiteren Pruefung
            # ueber die vollstaendige special_channel.yaml-Konfiguration
            # (get_special_category/load_special_channels_merged) - dieser
            # externe Aufruf verhinderte fuer SEINEN eigenen zweiten Versuch
            # das Lernen bei Sonderkanaelen ausserhalb der 2 hartcodierten
            # Namen, liess die Luecke im internen Aufruf hier aber bestehen.
            # Erweitert die Ausschlussmenge (nur zusaetzlich einschraenkend,
            # nie lockernd) um dieselbe breite Pruefung.
            #
            # process_single_track()-Characterization-Audit (docs/audits/
            # ENHANCED_METADATA_PROCESSOR_PROCESS_SINGLE_TRACK_2026-09-01.md):
            # _special_channels_cfg wurde bei Schritt 5.5 bereits mit
            # identischem self.config berechnet (self.config wird innerhalb
            # dieser Methode nirgends neu zugewiesen) - vorher rief diese
            # Stelle load_special_channels_merged(self.config) ein zweites
            # Mal auf und las damit mapping/special_channel.yaml ein zweites
            # Mal unnoetig von der Platte (kein Caching in
            # load_special_channels_from_yaml()). Jetzt: Wiederverwendung
            # des bereits berechneten Ergebnisses.
            _is_special_channel_for_learning = _is_podcast_channel or bool(
                get_special_category(
                    _channel_for_special_detection,
                    _special_channels_cfg,
                )
            )
            # ARCH Artist-Identity (Phase B, Schritt 10/12): das Gate ist jetzt
            # das known-Flag des ArtistIdentityResolvers, NICHT mehr die
            # Rohnamen-Quelle. Bekannte Identitaet (artist_override /
            # known_artist / auto_learned_alias / library_identity) -> KEIN
            # Artist-AutoLearn. Nur bei known=False (der Resolver hat lediglich
            # den Parser-Kandidaten uebernommen) darf AutoLearn eine neue
            # Beziehung lernen. _candidate_source bleibt als zusaetzlicher
            # Filter (nur titel-/rohmetadaten-basierte Kandidaten, nie
            # channel_fallback) und wird an learn_artist() als source
            # durchgereicht (ALLOWED_ARTIST_SOURCES).
            _awaits_confirmation = (
                artist_source == "library_identity"
                and self.auto_learn_manager.has_candidate(artist_for_metadata)
            )
            if (
                (not artist_known or _awaits_confirmation)
                and _candidate_source in _learn_sources
                and not _is_special_channel_for_learning
            ):
                try:
                    # raw_name kommt ueber ArtistProcessor.raw_name_for_learning()
                    # - prueft uploader UND track_metadata['artist'] gegen den
                    # bestimmten Artist (beide koennen vom Kanalnamen
                    # kontaminiert sein, wenn yt-dlp kein echtes Artist-Tag
                    # liefert; Live-Fund GermanHype, siehe
                    # raw_name_for_learning()-Docstring).
                    _learn_raw_name = self.artist_processor.raw_name_for_learning(
                        track_metadata, artist_for_metadata
                    )
                    if _learn_raw_name:
                        _autolearn_wrote = bool(
                            await self.auto_learn_manager.learn_artist(
                                raw_name=_learn_raw_name,
                                canonical_name=artist_for_metadata,
                                source=_candidate_source,
                                channel_name=track_metadata.get("channel", "")
                                or track_metadata.get("uploader", ""),
                            )
                        )
                    else:
                        # Kein roher Name aehnelt dem bestimmten Artist -> kein
                        # Alias lernbar, KEIN Kanalname-als-Alias. Die Identitaet
                        # wird hier NICHT mehr registriert (Finding F-04): ab
                        # Phase B sind ArtistIdentityResolver + known_artists.yaml
                        # allein fuer Identitaets-Auflösung/-Registrierung
                        # zustaendig.
                        self.logger.debug(
                            f"🧠 [AUTO-LEARN] Kein Alias lernbar: weder "
                            f"uploader={track_metadata.get('uploader')!r} noch "
                            f"artist_field={track_metadata.get('artist')!r} "
                            f"aehneln dem bestimmten Artist "
                            f"{artist_for_metadata!r} - kein Artist-Learning."
                        )
                except Exception as _learn_err:
                    self.logger.warning(
                        f"⚠️ Artist-Learning fehlgeschlagen: {_learn_err}"
                    )

            # ── 19c. Feature-Artist-Beobachtung (Auto-Learn-Auftrag) ─────────
            # Primary-/Feature-Trennung kommt bereits fertig aus Schritt 6
            # (feat_artists, TAG-01-Multi-Artist-Logik) - hier keine eigene
            # Parsing-Logik, nur Beobachtung/Aggregation. Gleiche Kanal-/
            # Podcast-Schutzschicht wie beim Artist-Alias-Learning oben;
            # zusaetzlich kein Lernen bei unsicher bestimmtem Primary-Artist
            # (artist_source == "fallback").
            if (
                feat_artists
                and artist_source != "fallback"
                and not _is_special_channel_for_learning
            ):
                try:
                    _feat_decisions = (
                        await self.auto_learn_manager.observe_featured_artists(
                            primary_artist=artist_for_metadata,
                            feat_artists=feat_artists,
                            track_context=f"{artist_for_metadata} - {clean_title}",
                        )
                    )
                    if any(
                        (d or {}).get("decision") in ("LEARNED", "UPDATED")
                        for d in (_feat_decisions or [])
                    ):
                        _autolearn_wrote = True
                except Exception as _learn_err:
                    self.logger.warning(
                        f"⚠️ Feature-Artist-Beobachtung fehlgeschlagen: {_learn_err}"
                    )

            # ── 19d. Identity-Index auffrischen (ARCH Artist-Identity Phase C)
            # War die Identitaet unbekannt (known=False), kann dieser Download
            # gerade einen neuen Library-Ordner erzeugt und/oder AutoLearn in
            # known_artists.yaml / auto_learned_artist_aliases.json geschrieben
            # haben. Den Resolver einmalig neu laden, damit ein Folge-Track
            # derselben Session (z.B. Playlist) den Artist als bekannt erkennt.
            #
            # PERF/M1 (2026-09-09): refresh() = Library-Disk-Walk +
            # 3 YAML-Reloads. Vorher pauschal bei JEDEM known=False-Track (bei
            # Playlists pro Track). Jetzt nur, wenn dieser Track tatsaechlich
            # etwas an den Identitaetsquellen geaendert hat: ein NEUER
            # Artist-Ordner (Schritt 16) ODER ein AutoLearn-Schreibvorgang
            # (Schritt 19b/19c). Aendert sich nichts, wuerde ein Reload nur
            # denselben Zustand neu einlesen.
            _needs_resolver_refresh = not artist_known and (
                not _artist_dir_existed_before_move or _autolearn_wrote
            )
            if _needs_resolver_refresh:
                try:
                    self.artist_identity_resolver.refresh()
                except Exception as _idr_err:
                    self.logger.debug(
                        f"ArtistIdentityResolver.refresh() fehlgeschlagen: {_idr_err}"
                    )

            # --- 20. Abschluss ---
            self.logger.info(
                f"🎉 2️⃣0️⃣ Track erfolgreich verarbeitet: '{artist_for_metadata}' - '{clean_title}'"
            )
            return result

        except asyncio.CancelledError:
            # DL-01 (docs/archive/MusicBot_DOWNLOAD_PIPELINE_STABILITY_PHASE2D_DL01_AUDIT.md):
            # CancelledError erbt seit Python 3.8 von BaseException, wird vom
            # except Exception unten nicht gefangen. Spiegelt das bereits
            # geprüfte tag_err-Lösch-Idiom (siehe oben) für den Fall, dass
            # move_to_library() bereits gelaufen ist.
            if library_path is not None:
                self.logger.warning(
                    f"⚠️ Cancellation nach Bibliotheks-Move erkannt — entferne "
                    f"unvollständige/nicht registrierte Datei: {library_path}"
                )
                try:
                    if Path(library_path).exists():
                        Path(library_path).unlink()
                        self.logger.info(
                            f"🧹 Datei nach Cancellation entfernt: {library_path}"
                        )
                except OSError as cleanup_err:
                    self.logger.error(
                        f"❌ Konnte Datei nach Cancellation nicht entfernen: "
                        f"{cleanup_err}"
                    )
            raise

        except Exception as e:
            self.logger.error(
                f"💥 Fehler bei Metadatenverarbeitung: {e}", exc_info=True
            )
            # ARCH-005 (Temp-Cleanup) Strategie C: raeumt die konkret
            # gescheiterte Download-Datei gezielt auf, statt sie fuer immer
            # in Config.DOWNLOAD_DIR liegen zu lassen (vorher: kein
            # einziger Cleanup-Aufruf in der gesamten Pipeline). No-op,
            # falls original_path None ist, bereits verschoben wurde
            # (move_to_library() lief schon) oder ausserhalb DOWNLOAD_DIR
            # liegt.
            cleanup_single_download_artifact(
                original_path, getattr(self.config, "DOWNLOAD_DIR", None), self.logger
            )
            return MetadataResult(
                success=False,
                title=track_metadata.get("title", "Fehler"),
                artist="Unbekannt",
                error=str(e),
            )

    # ─────────────────────────────────────────────────────────────────────────
    # Genre-Bestimmung mit Statistik (delegiert an GenreProcessor)
    # ─────────────────────────────────────────────────────────────────────────

    def _musicbrainz(self):
        """MusicBrainz-Client, erst bei Bedarf erzeugt."""
        if self._mb_client is None:
            from services.clients.musicbrainz_client import MusicBrainzClient

            self._mb_client = MusicBrainzClient()
        return self._mb_client

    def _prefer_known_spelling(self, names: Dict[str, str]) -> Dict[str, str]:
        """
        Ersetzt Schreibweisen durch die eigener Einträge und Library-Ordner.

        Geschützte Namen gelten bis zum Zielordner. Ohne diesen Schritt trüge
        der Ordner die MusicBrainz-Schreibweise, das Tag aber die eigene. Ein
        Eintrag, der auf einen anderen Namen zeigt, ändert hier nichts.
        """
        preferred: Dict[str, str] = {}
        for key, name in names.items():
            identity = self.artist_identity_resolver.resolve(name, learn=False)
            same_name = comparable(identity.canonical) == comparable(name)
            preferred[key] = identity.canonical if identity.known and same_name else name
        return preferred

    async def _protect_official_names(
        self, raw_title: str, raw_artist: Optional[str]
    ) -> bool:
        """
        Übernimmt die offizielle Schreibweise der Artists aus MusicBrainz.

        Läuft vor dem Zerlegen des Titels, damit "Simon & Garfunkel" ein Artist
        bleibt. Eigene Einträge und vorhandene Library-Ordner haben Vorrang.
        Ohne Treffer bleibt es bei den Regeln des Parsers. Liefert, ob
        MusicBrainz den Song gefunden hat.
        """
        try:
            parsed = parse_youtube_title(raw_title)
            artist = parsed.get("raw_artist_string") or parsed.get("artist")
            song_is_clean = artist or parsed.get("featuring")
            song = (
                parsed.get("song_title")
                if song_is_clean
                else strip_quality_marker(raw_title)
            )
            artist = artist or self.artist_processor.clean_artist_before_normalization(
                raw_artist, preserve_records=True
            )
            credits = await self._musicbrainz().fetch_artist_credits(song, artist)
            names = names_from_credits(
                [
                    artist,
                    *(parsed.get("all_artists") or []),
                    *(parsed.get("featuring") or []),
                ],
                credits,
            )
        except Exception as e:
            self.logger.debug(f"🎤 Offizielle Artist-Namen nicht verfügbar: {e}")
            return False
        names = self._prefer_known_spelling(names)
        if names:
            self.logger.info(f"🎤 Offizielle Artist-Namen: {sorted(set(names.values()))}")
            add_track_names(names)
        return bool(credits)

    async def _complete_feature_artists(
        self,
        main_artist: str,
        title: str,
        found: List[str],
        listed_artists: Any,
        *,
        ask_musicbrainz: bool,
    ) -> List[str]:
        """
        Ergänzt Gäste aus der Artist-Liste von YouTube Music und aus MusicBrainz.

        ``found`` sind die Gäste aus dem Videotitel; sie bleiben vorn und
        unverändert. Der Hauptartist wird nie geändert. ``ask_musicbrainz`` ist
        aus, wenn dort schon die erste Suche leer blieb: Das spart bei einem
        Ausfall die zweite Wartezeit.
        """
        additional = guests_from_artist_list(listed_artists, main_artist)
        if ask_musicbrainz:
            try:
                additional += await self._musicbrainz().fetch_guest_artists(
                    title, main_artist
                )
            except Exception as e:
                self.logger.debug(f"🤝 Gäste aus MusicBrainz nicht verfügbar: {e}")
        if not additional:
            return found

        spelling = self._prefer_known_spelling({name: name for name in additional})
        guests = merge_guests(main_artist, found, spelling.values())
        added = guests[len(found):]
        if added:
            self.logger.info(f"🤝 Gast-Artists ergänzt: {added}")
            # Das Tag-Schreiben normalisiert Namen; ergänzte bleiben, wie sie sind.
            # Teile des Hauptartists nicht schützen: "PAUL" änderte "Sean Paul".
            add_track_names(
                {n.lower(): n for n in added if n.lower() not in main_artist.lower()}
            )
        return guests

    async def _determine_genre_with_stats(
        self,
        track_metadata: Dict[str, Any],
        artist_name: str,
        channel_name: str,
        canonical_channel_name=None,
        is_special_channel: bool = False,
        feat_artists=None,
        clean_title: str = None,
    ):
        # Lazy-Init MB/LFM Clients
        self._musicbrainz()

        if self._lfm_client is None:
            from services.clients.lastfm_client import LastFMClient

            self._lfm_client = LastFMClient()

        result = await self.genre_processor.determine_genre_with_fallbacks(
            track_metadata=track_metadata,
            artist_name=artist_name,
            channel_name=channel_name,
            canonical_channel_name=canonical_channel_name,
            is_special_channel=is_special_channel,
            feat_artists=feat_artists,
            clean_title=clean_title,
            mb_client=self._mb_client,
            lfm_client=self._lfm_client,
        )

        if result and (
            result.primary or (hasattr(result, "secondary") and result.secondary)
        ):
            self.processing_stats.successful_genre_mappings += 1

        return result

    async def _fetch_album_info_from_musicbrainz(
        self, artist: str, title: str
    ) -> Optional[Dict[str, Any]]:
        """Delegiert an AlbumProcessor."""
        return await self.album_processor.fetch_album_from_musicbrainz(artist, title)

    # ─────────────────────────────────────────────────────────────────────────
    # Config-Hilfsmethode
    # ─────────────────────────────────────────────────────────────────────────

    def _get_default_config(self):
        class DefaultConfig:
            LIBRARY_DIR = Path("./music_library")
            ARTIST_OVERRIDE_FILE = Path("./artist_overrides.json")
            GENRE_MAPPING_DIR = "mapping"
            METADATA_CACHE_DIR = "metadata_cache"
            ENHANCED_METADATA_PROCESSING = True
            FANART_API_KEY = ""

        return DefaultConfig()
