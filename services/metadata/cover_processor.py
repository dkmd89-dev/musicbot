# services/metadata/cover_processor.py
# -*- coding: utf-8 -*-
"""
Moderner Multi-Source Cover Processor mit:
  - Score-basiertem Ranking (optimierte Gewichtung)
  - Nutzung aller verfügbaren MB-IDs
  - Paralleler Download mit Early Exit
  - Lokaler Cache mit Metadaten und Duplikaterkennung
  - Intelligenter Qualitätsbewertung
  - Apple Music 5000x5000 Support
  - Cover Art Archive Originale
  - Fanart.tv mit Priorisierung
  - AUSFÜHRLICHE DEBUG-LOGS
  - NEU: 6-Schritt Pipeline-Logging für vollständige Nachvollziehbarkeit
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional, Tuple, Dict, Any
from enum import IntEnum

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from logger import get_module_logger

try:
    from PIL import Image as PILImage

    _PIL_AVAILABLE = True
except ImportError:
    _PIL_AVAILABLE = False


# ─────────────────────────────────────────────────────────────────────────────
# Konstanten
# ─────────────────────────────────────────────────────────────────────────────


class ScoreThreshold(IntEnum):
    EXCELLENT = 115  # Score-Schwelle für "gutes Cover" (weiter suchen nach Besserem)
    GOOD = 100  # Score-Schwelle für Niedrigprio-Quellen überspringen
    # Score UND Mindestauflösung erforderlich für sofortigen Abbruch.
    # BUG-003-Fix: _calculate_score() deckelt den Score auf max. 150
    # (min(150, ...)) - der vorherige Wert 170 war strukturell unerreichbar,
    # die Early-Exit-Optimierung griff dadurch nie. 140 wird von den vier
    # zuverlässigsten Quellen (coverartarchive/fanart_album/apple_music/
    # deezer) bereits bei der ohnehin geforderten Mindestauflösung
    # (≥1400px, quadratisch) erreicht, von schwächeren Quellen
    # (fanart_artist/youtube) nur bei deutlich höherer Auflösung.
    EARLY_EXIT = 140


# Mindestauflösung für den Early Exit (kürzere Seite muss ≥ diesen Wert haben)
_EARLY_EXIT_MIN_DIM = 1400

# P1-Fund (Post-Baseline-v4 Health & Risk Audit): der Fanart.tv-API-Key wird
# als params={"api_key": ...} an session.get() uebergeben. requests/urllib3
# betten bei Connection-/Timeout-Fehlern die vollstaendige Request-URL
# (inkl. Query-String) in die eigene str()-Repraesentation der Exception ein
# - ohne Scrubbing wuerde der Key bei LOG_LEVEL=DEBUG im Klartext geloggt.
# Gleiches Muster bereits behoben in services/clients/navidrome_api.py
# (_scrub_credentials fuer u=/p=).
_CREDENTIAL_QUERY_PARAM_RE = re.compile(r"([?&]api_key=)[^&\s]*", re.IGNORECASE)


def _scrub_credentials(text: str) -> str:
    """Entfernt den api_key-Query-Parameter (Fanart.tv) aus einem String."""
    if not text:
        return text
    return _CREDENTIAL_QUERY_PARAM_RE.sub(r"\1***", text)


_BASE_SCORES = {
    "coverartarchive": 120,
    "fanart_album": 118,
    "apple_music": 105,
    "deezer": 100,
    "fanart_artist": 90,
    "youtube_max": 55,
    "youtube_sd": 45,
    "youtube_hq": 35,
    "youtube_mq": 25,
}

_FANART_IMAGE_TYPES = [
    "albumcover",
    "hdmusiclogo",
    "cdart",
    "musicbanner",
    "artistthumb",
]
_YT_VARIANTS = [
    ("maxresdefault", 1280, 720),
    ("sddefault", 640, 480),
    ("hqdefault", 480, 360),
    ("mqdefault", 320, 180),
]
_APPLE_RESOLUTIONS = ["5000x5000bb", "3000x3000bb", "1500x1500bb", "100x100bb"]

_FANART_BASE = "https://webservice.fanart.tv/v3/music"
_CAA_BASE = "https://coverartarchive.org/release"
_APPLE_SEARCH = "https://itunes.apple.com/search"
_DEEZER_SEARCH = "https://api.deezer.com/search"

_MIN_IMAGE_BYTES = 5000
_MAX_WORKERS = 6
_TARGET_SIZE = 1200
_CACHE_DIR = os.path.join("cache", "covers")
_IMAGE_HASH_CACHE = {}

_SEPARATOR = "─" * 65


# ─────────────────────────────────────────────────────────────────────────────
# Datenklassen
# ─────────────────────────────────────────────────────────────────────────────


@dataclass
class CoverCandidate:
    source: str
    data: bytes
    width: int = 0
    height: int = 0
    file_size_kb: int = 0
    resolution_score: int = 0
    size_score: int = 0
    quality_score: int = 0
    jpeg_quality: int = 0
    color_count: int = 0
    sharpness: float = 0.0
    is_square: bool = False
    total_score: int = 0
    image_hash: str = ""

    @property
    def resolution_label(self) -> str:
        if self.width and self.height:
            return f"{self.width}×{self.height}"
        return f"{self.file_size_kb} KB"

    @property
    def size_label(self) -> str:
        return f"{self.file_size_kb} KB"


def _cover_sort_key(c: "CoverCandidate") -> tuple:
    """Einheitlicher Sortier-Schlüssel für Kandidaten-Vergleiche.

    Reihenfolge der Kriterien (alle absteigend):
      1. total_score    – Score aus Gewichtung (durch Cap bei 150 begrenzt)
      2. Pixel-Anzahl   – Auflösung als Tiebreaker (Cap-unabhängig)
      3. Dateigröße KB  – Heuristik für Kompressions-Qualität

    Warum Pixel als Tiebreaker: bei Score-Gleichstand (Cap bei 150)
    ist die Auflösung das einzige objektive Qualitätsmaß. Ohne diesen
    Tiebreaker entschied die Completion-Reihenfolge aus
    `as_completed()` – d.h. der schnellste Netzwerk-Roundtrip gewann,
    nicht das beste Bild (Fix 2026-09).
    """
    return (
        c.total_score,
        (c.width or 0) * (c.height or 0),
        c.file_size_kb or 0,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Haupt-Klasse
# ─────────────────────────────────────────────────────────────────────────────


class CoverProcessor:
    def __init__(
        self,
        fanart_api_key: Optional[str] = None,
        logger=None,
        cache_enabled: bool = True,
    ):
        self.fanart_api_key = fanart_api_key
        self.logger = logger or get_module_logger("CoverProcessor")
        self.cache_enabled = cache_enabled
        self.session = self._build_session()

        if self.cache_enabled:
            os.makedirs(_CACHE_DIR, exist_ok=True)

        self.logger.info(
            "🖼️ [COVER] ✅ Multi-Source Cover Processor initialisiert (Pipeline-Logging aktiv)"
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Öffentliche API
    # ─────────────────────────────────────────────────────────────────────────

    def get_cover_art(
        self,
        video_id: Optional[str] = None,
        release_id: Optional[str] = None,
        release_group_mbid: Optional[str] = None,
        artist_mbid: Optional[str] = None,
        artist_name: Optional[str] = None,
        track_title: Optional[str] = None,
        recording_id: Optional[str] = None,
        isrc: Optional[str] = None,
    ) -> Tuple[Optional[bytes], Optional[str]]:
        """
        Hauptmethode: Sucht das beste Cover über alle verfügbaren Quellen.
        Gibt (cover_bytes, source_name) zurück, oder (None, None) bei Misserfolg.

        NEU: Strukturiertes 6-Schritt Pipeline-Logging:
          📥 Schritt 1: Eingabeparameter
          🔍 Schritt 2: Quellen-Suche (einzeln mit Erfolg/Fehler)
          📊 Schritt 3: Score-Berechnung je Quelle
          🏆 Schritt 4: Ranking aller Treffer
          🖼️ Schritt 5: Gewinner-Auswahl mit Begründung
          💾 Schritt 6: Einbettungsbestätigung
        """

        # ── Schritt 1: Eingabeparameter ────────────────────────────────────
        self._log_step_1_inputs(
            video_id=video_id,
            release_id=release_id,
            release_group_mbid=release_group_mbid,
            artist_mbid=artist_mbid,
            artist_name=artist_name,
            track_title=track_title,
            recording_id=recording_id,
            isrc=isrc,
        )

        # ── Task-Liste aufbauen ────────────────────────────────────────────
        tasks = self._build_priority_task_list(
            video_id,
            release_id,
            release_group_mbid,
            artist_mbid,
            artist_name,
            track_title,
        )
        tasks.sort(key=lambda x: x[2], reverse=True)
        self.logger.debug(
            f"🖼️ [COVER] 📋 {len(tasks)} Tasks erstellt "
            f"(Prioritäten: {[t[2] for t in tasks]})"
        )

        # ── Schritt 2 & 3: Quellen-Suche mit Score-Logging ────────────────
        candidates: List[CoverCandidate] = []
        source_results: List[Dict[str, Any]] = []  # NEU: für Pipeline-Log
        best_score = 0

        self.logger.info(
            f"\n🖼️ [COVER] 🔍 SCHRITT 2: Quellen-Suche ({len(tasks)} Quellen)\n"
            f"{_SEPARATOR}"
        )

        def _early_exit_met() -> bool:
            if not candidates:
                return False
            b = max(candidates, key=lambda c: c.total_score)
            return (
                b.total_score >= ScoreThreshold.EARLY_EXIT
                and b.width >= _EARLY_EXIT_MIN_DIM
                and b.height >= _EARLY_EXIT_MIN_DIM
            )

        def _run_source(fn, label):
            """Eine Quelle abrufen + scoren + protokollieren. Rückgabe:
            CoverCandidate | None (auch bei Exception → None)."""
            try:
                cand = fn()
            except Exception as exc:  # noqa: BLE001
                self.logger.info(f"🖼️ [COVER] ❌ [{label:<22}] Fehler: {exc}")
                source_results.append(
                    {
                        "label": label,
                        "status": "error",
                        "error": str(exc),
                        "score": None,
                    }
                )
                return None
            if not cand:
                self.logger.info(f"🖼️ [COVER] ❌ [{label:<22}] Kein Bild gefunden")
                source_results.append(
                    {"label": label, "status": "no_result", "score": None}
                )
                return None
            self._log_step_3_score(label, cand)
            source_results.append(
                {
                    "label": label,
                    "status": "success",
                    "score": cand.total_score,
                    "resolution": cand.resolution_label,
                    "size_kb": cand.file_size_kb,
                }
            )
            return cand

        # PERF (Download-Pipeline-Optimierung 2026-09-09, H3): die
        # Quellen-Suche lief bisher streng SEQUENZIELL - die erste Quelle
        # (Cover Art Archive, Prio 100) allein brauchte ~6 s im Log, dann
        # Early Exit. Die "Primär-Tier"-Quellen (Prio ≥ 50: CAA, Fanart
        # Album, Apple, Deezer, Fanart Artist) sind voneinander unabhängige
        # Netzwerk-Roundtrips → parallel abrufen, danach EINMAL Early-Exit
        # prüfen. Die YouTube-Thumbnail-Fallbacks (Prio 30) laufen nur, wenn
        # kein "gutes" Cover herauskam - dann sequenziell (billig, lokale
        # yt-Thumbs), mit Early-Exit pro Schritt wie bisher.
        primary = [t for t in tasks if t[2] >= 50]
        fallback = [t for t in tasks if t[2] < 50]

        for _, label, priority in primary:
            self.logger.info(
                f"🖼️ [COVER] 🔍 [{label:<22}] Suche läuft... (Priorität {priority})"
            )
        if len(primary) > 1:
            with ThreadPoolExecutor(max_workers=len(primary)) as pool:
                futures = {
                    pool.submit(_run_source, fn, label): label
                    for fn, label, _ in primary
                }
                for fut in as_completed(futures):
                    cand = fut.result()
                    if cand:
                        candidates.append(cand)
                        best_score = max(best_score, cand.total_score)
        elif primary:
            cand = _run_source(primary[0][0], primary[0][1])
            if cand:
                candidates.append(cand)
                best_score = max(best_score, cand.total_score)

        if _early_exit_met() or (best_score >= ScoreThreshold.GOOD and fallback):
            _b = max(candidates, key=_cover_sort_key)
            # Fix 2026-09: Meldung unterschied je nachdem, welcher der beiden
            # Zweige tatsächlich gegriffen hat. Vorher stand immer "Early Exit"
            # da, auch wenn nur der GOOD-Fallback-Abbruch aktiv war.
            if _early_exit_met():
                _reason = (
                    f"Early Exit (Score ≥ {ScoreThreshold.EARLY_EXIT} "
                    f"& ≥{_EARLY_EXIT_MIN_DIM}px)"
                )
            else:
                _reason = f"Gute Qualität (Score ≥ {ScoreThreshold.GOOD})"
            self.logger.info(
                f"🖼️ [COVER] ⏹️ {_reason} – Score {_b.total_score} "
                f"bei {_b.width}×{_b.height} px – überspringe {len(fallback)} "
                f"Fallback-Quelle(n)"
            )
            for _, remaining_label, _ in fallback:
                source_results.append(
                    {
                        "label": remaining_label,
                        "status": "skipped_early_exit",
                        "score": None,
                    }
                )
        else:
            for fn, label, priority in fallback:
                if _early_exit_met():
                    source_results.append(
                        {"label": label, "status": "skipped_early_exit", "score": None}
                    )
                    continue
                self.logger.info(
                    f"🖼️ [COVER] 🔍 [{label:<22}] Suche läuft... (Priorität {priority})"
                )
                cand = _run_source(fn, label)
                if cand:
                    candidates.append(cand)
                    best_score = max(best_score, cand.total_score)

        # ── Schritt 4: Ranking ─────────────────────────────────────────────
        self._log_step_4_ranking(candidates)

        if not candidates:
            self.logger.warning(
                f"\n🖼️ [COVER] ❌ SCHRITT 5: KEIN COVER GEFUNDEN\n"
                f"{_SEPARATOR}\n"
                f"   Getestete Quellen: {len(source_results)}\n"
                f"   Erfolgreiche: 0\n"
                f"   → Einbettung nicht möglich\n"
                f"{_SEPARATOR}"
            )
            return None, None

        # ── Schritt 5: Gewinner auswählen ──────────────────────────────────
        # Tiebreaker (Fix 2026-09): Bei Score-Gleichstand (Cap bei 150)
        # entschied bisher die Completion-Reihenfolge aus as_completed() –
        # d.h. der schnellste Netzwerk-Roundtrip gewann, nicht das beste
        # Bild. _cover_sort_key sortiert nach (Score, Pixel, KB).
        best = max(candidates, key=_cover_sort_key)
        self._log_step_5_winner(best, candidates)

        if self.cache_enabled and artist_name and track_title:
            self._cache_best_cover(artist_name, track_title, best)

        # ── Schritt 6: Einbettungsbestätigung ─────────────────────────────
        self._log_step_6_embed(best)

        return best.data, best.source

    # ─────────────────────────────────────────────────────────────────────────
    # NEU: Pipeline-Logging Methoden (Schritte 1–6)
    # ─────────────────────────────────────────────────────────────────────────

    def _log_step_1_inputs(
        self,
        video_id: Optional[str],
        release_id: Optional[str],
        release_group_mbid: Optional[str],
        artist_mbid: Optional[str],
        artist_name: Optional[str],
        track_title: Optional[str],
        recording_id: Optional[str],
        isrc: Optional[str],
    ) -> None:
        """📥 Schritt 1: Alle Eingabeparameter strukturiert ausgeben."""
        lines = [
            f"\n🖼️ [COVER] 📥 SCHRITT 1: Eingabeparameter",
            _SEPARATOR,
            f"   🎤 Artist         : {artist_name or '—'}",
            f"   🎵 Track-Titel    : {track_title or '—'}",
            "",
            f"   🆔 MusicBrainz IDs:",
            f"      recording_id   : {recording_id or '—'}",
            f"      release_id     : {release_id or '—'}",
            f"      release_group  : {release_group_mbid or '—'}",
            f"      artist_mbid    : {artist_mbid or '—'}",
            f"      isrc           : {isrc or '—'}",
            "",
            f"   🎬 YouTube video_id: {video_id or '—'}",
        ]

        # Verfügbarkeits-Zusammenfassung
        available_ids = sum(
            [
                bool(recording_id),
                bool(release_id),
                bool(release_group_mbid),
                bool(artist_mbid),
                bool(isrc),
            ]
        )
        lines.append(f"   📊 MB-IDs verfügbar: {available_ids}/5")

        if available_ids == 0:
            lines.append("   ⚠️  Keine MusicBrainz-IDs → nur YouTube/API-Suche möglich")
        elif available_ids >= 3:
            lines.append(
                f"   ✅ Gute ID-Abdeckung → hochwertige Quellen verfügbar "
                f"(Early Exit erst ab Score ≥{ScoreThreshold.EARLY_EXIT} & ≥{_EARLY_EXIT_MIN_DIM}px)"
            )

        lines.append(_SEPARATOR)
        self.logger.info("\n".join(lines))

    def _log_step_3_score(self, label: str, candidate: CoverCandidate) -> None:
        """📊 Schritt 3: Score-Berechnung für eine einzelne Quelle ausgeben."""
        base_score = _BASE_SCORES.get(candidate.source, 50)

        # Aufschlüsselung berechnen
        max_dim = (
            max(candidate.width, candidate.height)
            if candidate.width and candidate.height
            else 0
        )
        res_bonus = 0
        if max_dim >= 5000:
            res_bonus = 55
        elif max_dim >= 4000:
            res_bonus = 50
        elif max_dim >= 3000:
            res_bonus = 45
        elif max_dim >= 2000:
            res_bonus = 35
        elif max_dim >= 1400:
            res_bonus = 25
        elif max_dim >= 1000:
            res_bonus = 15
        elif max_dim >= 500:
            res_bonus = 5

        size_kb = candidate.file_size_kb
        size_bonus = 0
        if size_kb > 1000:
            size_bonus = 25
        elif size_kb > 500:
            size_bonus = 20
        elif size_kb > 250:
            size_bonus = 15
        elif size_kb > 100:
            size_bonus = 10
        elif size_kb > 50:
            size_bonus = 5

        quality_bonus = 0
        if candidate.jpeg_quality >= 95:
            quality_bonus = 15
        elif candidate.jpeg_quality >= 85:
            quality_bonus = 10
        elif candidate.jpeg_quality >= 75:
            quality_bonus = 5

        # Fix 2026-09: Diese beiden Boni fließen in _calculate_score() ein,
        # wurden im Log aber bisher verschwiegen → die gezeigten Komponenten
        # ergaben eine andere Summe als "Gesamt-Score".
        color_bonus = 0
        if candidate.color_count > 100000:
            color_bonus = 10
        elif candidate.color_count > 50000:
            color_bonus = 5

        sharp_bonus = 5 if candidate.sharpness > 0.5 else 0

        square_bonus = 15 if candidate.is_square else 0
        yt_penalty = -10 if "youtube" in candidate.source else 0

        # Roh-Score vor Cap, um die Deckelung sichtbar zu machen.
        raw_score = (
            base_score
            + res_bonus
            + size_bonus
            + quality_bonus
            + color_bonus
            + sharp_bonus
            + square_bonus
            + yt_penalty
        )
        cap_deduction = candidate.total_score - raw_score  # ≤ 0, wenn gecappt

        lines = [
            f"🖼️ [COVER] 📊 SCHRITT 3: Score-Berechnung [{label}]",
            f"   Basis-Score      : {base_score:>4}  (Quelle: {candidate.source})",
            f"   Auflösung-Bonus  : {res_bonus:>+4}  ({candidate.resolution_label})",
            f"   Dateigröße-Bonus : {size_bonus:>+4}  ({size_kb} KB)",
            f"   Qualitäts-Bonus  : {quality_bonus:>+4}  (JPEG ~{candidate.jpeg_quality}%)",
            f"   Farben-Bonus     : {color_bonus:>+4}  ({candidate.color_count} Farben)",
            f"   Schärfe-Bonus    : {sharp_bonus:>+4}  (Schärfe {candidate.sharpness:.3f})",
            f"   Quadrat-Bonus    : {square_bonus:>+4}  ({'ja' if candidate.is_square else 'nein'})",
            f"   YT-Abzug         : {yt_penalty:>+4}",
            f"   {'─' * 36}",
            f"   Roh-Score        : {raw_score:>4}",
        ]
        if cap_deduction < 0:
            lines.append(f"   Cap-Abzug        : {cap_deduction:>+4}  (Cap bei 150)")
        lines.append(f"   Gesamt-Score     : {candidate.total_score:>4}")
        self.logger.debug("\n".join(lines))

    def _log_step_4_ranking(self, candidates: List[CoverCandidate]) -> None:
        """🏆 Schritt 4: Ranking aller gefundenen Cover ausgeben."""
        if not candidates:
            self.logger.info(
                f"\n🖼️ [COVER] 🏆 SCHRITT 4: Ranking\n"
                f"{_SEPARATOR}\n"
                f"   Keine Kandidaten gefunden\n"
                f"{_SEPARATOR}"
            )
            return

        sorted_candidates = sorted(candidates, key=_cover_sort_key, reverse=True)
        lines = [
            f"\n🖼️ [COVER] 🏆 SCHRITT 4: Ranking ({len(sorted_candidates)} Kandidaten)",
            _SEPARATOR,
            f"  {'#':<3} {'Quelle':<22} {'Auflösung':<14} {'Größe':<10} {'Score':>6}",
            f"  {'─'*3} {'─'*22} {'─'*14} {'─'*10} {'─'*6}",
        ]
        for i, c in enumerate(sorted_candidates, 1):
            winner_marker = "🏆" if i == 1 else "  "
            lines.append(
                f"  {winner_marker} {i:<2} {c.source:<22} {c.resolution_label:<14} "
                f"{c.size_label:<10} {c.total_score:>6}"
            )
        lines.append(_SEPARATOR)
        self.logger.info("\n".join(lines))

    def _log_step_5_winner(
        self, best: CoverCandidate, all_candidates: List[CoverCandidate]
    ) -> None:
        """🖼️ Schritt 5: Gewinner-Auswahl mit Begründung."""
        runner_up = sorted(all_candidates, key=_cover_sort_key, reverse=True)

        lines = [
            f"\n🖼️ [COVER] 🖼️  SCHRITT 5: Gewinner-Auswahl",
            _SEPARATOR,
            f"   🏆 Gewählt        : {best.source}",
            f"   📐 Auflösung      : {best.resolution_label}",
            f"   📦 Dateigröße     : {best.file_size_kb} KB ({len(best.data):,} bytes)",
            f"   🔢 Gesamt-Score   : {best.total_score}",
            f"   🟦 Quadratisch    : {'ja' if best.is_square else 'nein'}",
            f"   🖌️  JPEG-Qualität  : ~{best.jpeg_quality}%",
            f"   🎨 Farben         : {best.color_count}",
            f"   🔍 Schärfe        : {best.sharpness:.3f}",
        ]

        # Begründung
        early_exit_reached = (
            best.total_score >= ScoreThreshold.EARLY_EXIT
            and best.width >= _EARLY_EXIT_MIN_DIM
            and best.height >= _EARLY_EXIT_MIN_DIM
        )
        if early_exit_reached:
            lines.append(
                f"   ✅ Begründung     : Early-Exit-Qualität "
                f"(Score ≥ {ScoreThreshold.EARLY_EXIT} & {best.width}×{best.height} ≥ {_EARLY_EXIT_MIN_DIM}px)"
            )
        elif best.total_score >= ScoreThreshold.EXCELLENT:
            lines.append(
                f"   ✅ Begründung     : Exzellente Qualität (Score ≥ {ScoreThreshold.EXCELLENT}) "
                f"– alle Quellen durchsucht"
            )
        elif best.total_score >= ScoreThreshold.GOOD:
            lines.append(
                f"   ✅ Begründung     : Gute Qualität (Score ≥ {ScoreThreshold.GOOD})"
            )
        else:
            lines.append(
                f"   ⚠️  Begründung     : Bestes verfügbares Cover (Score {best.total_score})"
            )

        if len(runner_up) > 1:
            second = runner_up[1]
            diff = best.total_score - second.total_score
            lines.append(
                f"   📊 Vorsprung      : +{diff} vor '{second.source}' (Score {second.total_score})"
            )

        lines.append(_SEPARATOR)
        self.logger.info("\n".join(lines))

    def _log_step_6_embed(self, best: CoverCandidate) -> None:
        """💾 Schritt 6: Einbettungsbestätigung."""
        lines = [
            f"\n🖼️ [COVER] 💾 SCHRITT 6: Einbettung",
            _SEPARATOR,
            f"   Quelle           : {best.source}",
            f"   Datengröße       : {len(best.data):,} bytes ({best.file_size_kb} KB)",
            f"   Auflösung        : {best.resolution_label}",
            f"   Image-Hash (MD5) : {best.image_hash[:16]}...",
            f"   ✅ Cover-Art bereit zur Einbettung in Audio-Datei",
            _SEPARATOR,
        ]
        self.logger.info("\n".join(lines))

    # ─────────────────────────────────────────────────────────────────────────
    # Task-Liste mit Prioritäten
    # ─────────────────────────────────────────────────────────────────────────

    def _build_priority_task_list(
        self,
        video_id,
        release_id,
        release_group_mbid,
        artist_mbid,
        artist_name,
        track_title,
    ) -> list:
        tasks = []

        # 1. Cover Art Archive (benötigt release_id)
        if release_id:
            self.logger.debug(f"🖼️ [COVER] ✅ Aktiviere CAA (release_id={release_id})")
            tasks.append(
                (
                    lambda rid=release_id: self._fetch_coverartarchive(rid),
                    "Cover Art Archive",
                    100,
                )
            )
        else:
            self.logger.debug("🖼️ [COVER] ⚠️ CAA übersprungen: keine release_id")

        # 2. Fanart.tv Album (benötigt release_group_mbid + API-Key)
        if self.fanart_api_key and release_group_mbid:
            self.logger.debug(
                f"🖼️ [COVER] ✅ Aktiviere Fanart.tv Album (release_group_mbid={release_group_mbid})"
            )
            tasks.append(
                (
                    lambda rg=release_group_mbid: self._fetch_fanart_album(rg),
                    "Fanart.tv Album",
                    99,
                )
            )
        else:
            reason = (
                "kein API-Key"
                if not self.fanart_api_key
                else "keine release_group_mbid"
            )
            self.logger.debug(f"🖼️ [COVER] ⚠️ Fanart.tv Album übersprungen: {reason}")

        # 3. Apple Music (benötigt artist_name + track_title)
        if artist_name and track_title:
            self.logger.debug(
                f"🖼️ [COVER] ✅ Aktiviere Apple Music (artist={artist_name}, title={track_title})"
            )
            tasks.append(
                (
                    lambda a=artist_name, t=track_title: self._fetch_apple_music(a, t),
                    "Apple Music",
                    90,
                )
            )
        else:
            self.logger.debug(
                f"🖼️ [COVER] ⚠️ Apple Music übersprungen: fehlende artist/title"
            )

        # 4. Deezer (benötigt artist_name + track_title)
        if artist_name and track_title:
            self.logger.debug(f"🖼️ [COVER] ✅ Aktiviere Deezer")
            tasks.append(
                (
                    lambda a=artist_name, t=track_title: self._fetch_deezer(a, t),
                    "Deezer",
                    85,
                )
            )
        else:
            self.logger.debug(
                "🖼️ [COVER] ⚠️ Deezer übersprungen: fehlende artist/title"
            )

        # 5. Fanart.tv Artist (benötigt artist_mbid + API-Key)
        if self.fanart_api_key and artist_mbid:
            self.logger.debug(
                f"🖼️ [COVER] ✅ Aktiviere Fanart.tv Artist (artist_mbid={artist_mbid})"
            )
            tasks.append(
                (
                    lambda am=artist_mbid: self._fetch_fanart_artist(am),
                    "Fanart.tv Artist",
                    80,
                )
            )
        else:
            reason = "kein API-Key" if not self.fanart_api_key else "keine artist_mbid"
            self.logger.debug(f"🖼️ [COVER] ⚠️ Fanart.tv Artist übersprungen: {reason}")

        # 7. YouTube (niedrigste Priorität, aber immer verfügbar, wenn video_id existiert)
        if video_id:
            self.logger.debug(
                f"🖼️ [COVER] ✅ Aktiviere YouTube Fallback (video_id={video_id})"
            )
            for variant, w, h in _YT_VARIANTS:
                tasks.append(
                    (
                        lambda vid=video_id, var=variant: self._fetch_youtube(vid, var),
                        f"YouTube {variant}",
                        30,
                    )
                )
        else:
            self.logger.debug("🖼️ [COVER] ⚠️ YouTube übersprungen: keine video_id")

        return tasks

    # ─────────────────────────────────────────────────────────────────────────
    # Scoring System
    # ─────────────────────────────────────────────────────────────────────────

    def _calculate_score(
        self,
        source: str,
        width: int,
        height: int,
        file_size: int,
        jpeg_quality: int = 0,
        color_count: int = 0,
        sharpness: float = 0.0,
        is_square: bool = True,
    ) -> int:
        score = _BASE_SCORES.get(source, 50)
        max_dim = max(width, height)
        if max_dim >= 5000:
            score += 55
        elif max_dim >= 4000:
            score += 50
        elif max_dim >= 3000:
            score += 45
        elif max_dim >= 2000:
            score += 35
        elif max_dim >= 1400:
            score += 25
        elif max_dim >= 1000:
            score += 15
        elif max_dim >= 500:
            score += 5

        size_kb = file_size / 1024
        if size_kb > 1000:
            score += 25
        elif size_kb > 500:
            score += 20
        elif size_kb > 250:
            score += 15
        elif size_kb > 100:
            score += 10
        elif size_kb > 50:
            score += 5

        if jpeg_quality >= 95:
            score += 15
        elif jpeg_quality >= 85:
            score += 10
        elif jpeg_quality >= 75:
            score += 5

        if color_count > 100000:
            score += 10
        elif color_count > 50000:
            score += 5
        if sharpness > 0.5:
            score += 5
        if is_square:
            score += 15
        if "youtube" in source:
            score -= 10

        return min(150, max(0, score))

    def _analyze_image_quality(self, data: bytes):
        width, height, sharpness, jpeg_quality, color_count = 0, 0, 0.0, 0, 0
        if _PIL_AVAILABLE:
            try:
                img = PILImage.open(io.BytesIO(data))
                width, height = img.size
                if img.mode != "RGB":
                    img = img.convert("RGB")
                colors = img.getcolors(maxcolors=256)
                color_count = len(colors) if colors else 256
                import numpy as np

                img_array = np.array(img)
                gray = np.dot(img_array[..., :3], [0.2989, 0.5870, 0.1140])
                laplacian = np.abs(np.gradient(np.gradient(gray)))
                sharpness = float(np.mean(laplacian))
                pixels = width * height
                if pixels > 0:
                    bytes_per_pixel = len(data) / pixels
                    if bytes_per_pixel > 0.5:
                        jpeg_quality = 95
                    elif bytes_per_pixel > 0.3:
                        jpeg_quality = 85
                    elif bytes_per_pixel > 0.15:
                        jpeg_quality = 75
                    else:
                        jpeg_quality = 60
            except Exception as e:
                self.logger.debug(f"🖼️ [QUALITY] Analyse fehlgeschlagen: {e}")
        return width, height, sharpness, jpeg_quality, color_count

    def _validate_and_score(self, source: str, data: bytes) -> Optional[CoverCandidate]:
        if len(data) < _MIN_IMAGE_BYTES:
            self.logger.debug(
                f"🖼️ [SCORE] {source} zu klein ({len(data)} bytes) – ignoriert"
            )
            return None
        w, h, sharp, jpeg, colors = self._analyze_image_quality(data)
        # _analyze_image_quality() faengt Parse-Fehler ab und liefert dann
        # w=h=0 zurueck. Die alte Bedingung "w > 0 and (...)" ignorierte
        # diesen Fall komplett, statt ihn abzulehnen - ein Nicht-Bild-Blob
        # >= _MIN_IMAGE_BYTES (z.B. eine mit HTTP 200 zurueckgegebene
        # HTML-Fehlerseite) rutschte so durch und konnte als Cover-Art in
        # die Audiodatei eingebettet werden.
        if w <= 0 or h <= 0:
            self.logger.debug(
                f"🖼️ [SCORE] {source} kein gültiges Bild (Analyse fehlgeschlagen) – ignoriert"
            )
            return None
        if w < 100 or h < 100:
            self.logger.debug(
                f"🖼️ [SCORE] {source} zu kleine Auflösung ({w}×{h}) – ignoriert"
            )
            return None
        is_square = w > 0 and h > 0 and abs(w - h) < (max(w, h) * 0.1)
        file_size_kb = len(data) // 1024
        image_hash = hashlib.md5(data).hexdigest()
        total_score = self._calculate_score(
            source, w, h, len(data), jpeg, colors, sharp, is_square
        )
        self.logger.debug(
            f"🖼️ [SCORE] {source}: {w}×{h}, {file_size_kb}KB, Score {total_score}"
        )
        return CoverCandidate(
            source=source,
            data=data,
            width=w,
            height=h,
            file_size_kb=file_size_kb,
            total_score=total_score,
            is_square=is_square,
            jpeg_quality=jpeg,
            color_count=colors,
            sharpness=sharp,
            image_hash=image_hash,
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Quellen-Implementierungen (mit Debug-Logs)
    # ─────────────────────────────────────────────────────────────────────────

    def _fetch_coverartarchive(self, release_id: str) -> Optional[CoverCandidate]:
        self.logger.debug(f"🖼️ [CAA] Anfrage für release_id={release_id}")
        cache_key = f"caa_{release_id}"
        cached = self._cache_get(cache_key)
        if cached:
            self.logger.debug(f"🖼️ [CAA] Cache-Treffer, Größe={len(cached)} bytes")
            return self._validate_and_score("coverartarchive", cached)

        url = f"{_CAA_BASE}/{release_id}/front"
        try:
            resp = self._get(url)
            if resp and resp.status_code == 200 and resp.content:
                self.logger.debug(f"🖼️ [CAA] Erfolg: {len(resp.content)} bytes")
                self._cache_set(cache_key, resp.content)
                return self._validate_and_score("coverartarchive", resp.content)
            else:
                status = resp.status_code if resp else "None"
                self.logger.debug(f"🖼️ [CAA] Fehlgeschlagen, HTTP {status}")
        except Exception as e:
            self.logger.debug(f"🖼️ [CAA] Exception: {e}")
        return None

    def _fetch_fanart_album(self, release_group_mbid: str) -> Optional[CoverCandidate]:
        self.logger.debug(
            f"🖼️ [FANART] Album-Anfrage: release_group_mbid={release_group_mbid}"
        )
        if not self.fanart_api_key:
            self.logger.debug("🖼️ [FANART] Kein API-Key – überspringe")
            return None
        cache_key = f"fanart_album_{release_group_mbid}"
        cached = self._cache_get(cache_key)
        if cached:
            self.logger.debug(f"🖼️ [FANART] Cache-Treffer, Größe={len(cached)} bytes")
            return self._validate_and_score("fanart_album", cached)

        url = f"{_FANART_BASE}/albums/{release_group_mbid}"
        try:
            resp = self._get(url, params={"api_key": self.fanart_api_key})
            if not resp or resp.status_code != 200:
                self.logger.debug(
                    f"🖼️ [FANART] Kein Album-Cover (HTTP {resp.status_code if resp else 'None'})"
                )
                return None
            data = resp.json()
            for img_type in _FANART_IMAGE_TYPES:
                images = data.get(img_type, [])
                if images:
                    best_img = max(
                        images,
                        key=lambda x: (
                            x.get("url", "").count("fans") if "url" in x else 0
                        ),
                    )
                    img_url = best_img.get("url")
                    if img_url:
                        self.logger.debug(
                            f"🖼️ [FANART] Bild gefunden: {img_type} → {img_url}"
                        )
                        img_data = self._fetch_raw(img_url)
                        if img_data:
                            self._cache_set(cache_key, img_data)
                            return self._validate_and_score("fanart_album", img_data)
            self.logger.debug(f"🖼️ [FANART] Keine passenden Bildtypen in Antwort")
        except Exception as e:
            self.logger.debug(f"🖼️ [FANART] Exception: {e}")
        return None

    def _fetch_fanart_artist(self, artist_mbid: str) -> Optional[CoverCandidate]:
        self.logger.debug(f"🖼️ [FANART] Artist-Anfrage: artist_mbid={artist_mbid}")
        if not self.fanart_api_key:
            return None
        cache_key = f"fanart_artist_{artist_mbid}"
        cached = self._cache_get(cache_key)
        if cached:
            return self._validate_and_score("fanart_artist", cached)
        url = f"{_FANART_BASE}/{artist_mbid}"
        try:
            resp = self._get(url, params={"api_key": self.fanart_api_key})
            if not resp or resp.status_code != 200:
                self.logger.debug(
                    f"🖼️ [FANART] Kein Artist-Bild (HTTP {resp.status_code if resp else 'None'})"
                )
                return None
            data = resp.json()
            for img_type in ("artistthumb", "artistbackground", "hdmusiclogo"):
                images = data.get(img_type, [])
                if images:
                    img_url = images[0].get("url")
                    if img_url:
                        img_data = self._fetch_raw(img_url)
                        if img_data:
                            self._cache_set(cache_key, img_data)
                            return self._validate_and_score("fanart_artist", img_data)
        except Exception as e:
            self.logger.debug(f"🖼️ [FANART] Artist Exception: {e}")
        return None

    def _fetch_apple_music(self, artist: str, title: str) -> Optional[CoverCandidate]:
        self.logger.debug(f"🖼️ [APPLE] Suche: {artist} - {title}")
        cache_key = f"apple_{hashlib.md5(f'{artist}|{title}'.encode()).hexdigest()}"
        cached = self._cache_get(cache_key)
        if cached:
            cand = self._validate_and_score("apple_music", cached)
            if cand and cand.is_square:
                return cand
            self.logger.debug("🖼️ [APPLE] Cache-Treffer nicht quadratisch - neu suchen")
        try:
            # Fix 2026-12:
            #  a) limit=1 lieferte haeufig einen Video-Treffer (16:9), der in
            #     decide_cover_action als "nicht quadratisch" abgelehnt wurde,
            #     obwohl der echte Music-Treffer auf Platz 2 stand.
            #  b) Default-country=US liefert fuer DE-Rap oft 0; DE zuerst.
            #  c) Video-Treffer (artwork-URL enthaelt "Video") ueberspringen.
            #  d) limit=5 statt 1 - mehrere Treffer durchsuchen.
            results = []
            for country in ("DE", "US"):
                resp = self._get(
                    _APPLE_SEARCH,
                    params={
                        "term": f"{artist} {title}",
                        "media": "music",
                        "limit": 5,
                        "country": country,
                    },
                )
                if resp and resp.status_code == 200:
                    results = resp.json().get("results", [])
                    if results:
                        break
            if not results:
                self.logger.debug("🖼️ [APPLE] Keine Ergebnisse in JSON")
                return None
            for result in results:
                artwork_url = result.get("artworkUrl100", "")
                if not artwork_url:
                    continue
                if "Video" in artwork_url:
                    self.logger.debug(
                        f"🖼️ [APPLE] Video-Treffer uebersprungen: "
                        f"{result.get('artistName')} - {result.get('trackName')}"
                    )
                    continue
                for resolution in _APPLE_RESOLUTIONS:
                    test_url = artwork_url.replace("100x100bb", resolution)
                    img_data = self._fetch_raw(test_url)
                    if img_data and len(img_data) > _MIN_IMAGE_BYTES:
                        cand = self._validate_and_score("apple_music", img_data)
                        if cand and cand.is_square:
                            self.logger.debug(
                                f"🖼️ [APPLE] Erfolg: {resolution}, "
                                f"{len(img_data)} bytes, {cand.width}x{cand.height}"
                            )
                            self._cache_set(cache_key, img_data)
                            return cand
            self.logger.debug("🖼️ [APPLE] Keine passende quadratische Auflösung")
        except Exception as e:
            self.logger.debug(f"🖼️ [APPLE] Exception: {e}")
        return None

    def _fetch_deezer(self, artist: str, title: str) -> Optional[CoverCandidate]:
        self.logger.debug(f"🖼️ [DEEZER] Suche: {artist} - {title}")
        cache_key = f"deezer_{hashlib.md5(f'{artist}|{title}'.encode()).hexdigest()}"
        cached = self._cache_get(cache_key)
        if cached:
            return self._validate_and_score("deezer", cached)
        try:
            # Fix 2026-12: Die fruehere Advanced-Syntax artist:"X" track:"Y"
            # liefert bei vielen Deutschrap-Singles 0 Treffer (verifiziert an
            # "makko GX1000": advanced=0, simple=1 mit 1000x1000-Cover).
            # Erst advanced, dann simple als Fallback. limit=3 pro Query, damit
            # ein Treffer ohne Cover nicht die ganze Quelle wertlos macht.
            for q in (f'artist:"{artist}" track:"{title}"', f"{artist} {title}"):
                resp = self._get(_DEEZER_SEARCH, params={"q": q, "limit": 3})
                if not resp or resp.status_code != 200:
                    self.logger.debug(
                        f"🖼️ [DEEZER] Query fehlgeschlagen q={q!r} "
                        f"HTTP {resp.status_code if resp else 'None'}"
                    )
                    continue
                items = resp.json().get("data", [])
                if not items:
                    self.logger.debug(f"🖼️ [DEEZER] Keine Daten q={q!r}")
                    continue
                for item in items:
                    album = item.get("album", {})
                    cover_url = (
                        album.get("cover_xl")
                        or album.get("cover_big")
                        or album.get("cover")
                    )
                    if not cover_url:
                        continue
                    img_data = self._fetch_raw(cover_url)
                    if img_data and len(img_data) > _MIN_IMAGE_BYTES:
                        cand = self._validate_and_score("deezer", img_data)
                        if cand:
                            self.logger.debug(
                                f"🖼️ [DEEZER] Erfolg: {len(img_data)} bytes "
                                f"q={q!r} {cand.width}x{cand.height}"
                            )
                            self._cache_set(cache_key, img_data)
                            return cand
        except Exception as e:
            self.logger.debug(f"🖼️ [DEEZER] Exception: {e}")
        return None

    def _fetch_youtube(self, video_id: str, variant: str) -> Optional[CoverCandidate]:
        self.logger.debug(f"🖼️ [YT] Versuche {variant} für {video_id}")
        cache_key = f"yt_{video_id}_{variant}"
        cached = self._cache_get(cache_key)
        if cached:
            return self._validate_and_score(f"youtube_{variant[:3]}", cached)

        url = f"https://img.youtube.com/vi/{video_id}/{variant}.jpg"
        try:
            resp = self._get(url)
            if resp and resp.status_code == 200 and resp.content:
                size = len(resp.content)
                if variant == "maxresdefault" and size < 10000:
                    self.logger.debug(
                        f"🖼️ [YT] {variant} zu klein ({size} bytes) – Placeholder"
                    )
                    return None
                if size < 5000:
                    self.logger.debug(f"🖼️ [YT] {variant} zu klein ({size} bytes)")
                    return None
                self.logger.debug(f"🖼️ [YT] {variant} erfolgreich: {size} bytes")
                self._cache_set(cache_key, resp.content)
                source = (
                    f"youtube_{variant[:3] if variant != 'maxresdefault' else 'max'}"
                )
                return self._validate_and_score(source, resp.content)
        except Exception as e:
            self.logger.debug(f"🖼️ [YT] {variant} Exception: {e}")
        return None

    # ─────────────────────────────────────────────────────────────────────────
    # Cache, HTTP, Logging (Hilfsmethoden)
    # ─────────────────────────────────────────────────────────────────────────

    def _cache_path(self, key: str, ext: str = "jpg") -> str:
        safe_key = hashlib.md5(key.encode()).hexdigest()
        return os.path.join(_CACHE_DIR, f"{safe_key}.{ext}")

    def _meta_path(self, key: str) -> str:
        safe_key = hashlib.md5(key.encode()).hexdigest()
        return os.path.join(_CACHE_DIR, f"{safe_key}.json")

    def _cache_get(self, key: str) -> Optional[bytes]:
        if not self.cache_enabled:
            return None
        path = self._cache_path(key)
        if os.path.exists(path):
            try:
                with open(path, "rb") as f:
                    return f.read()
            except Exception:
                pass
        return None

    def _cache_set(self, key: str, data: bytes) -> None:
        if not self.cache_enabled:
            return
        path = self._cache_path(key)
        # RES-02 (docs/archive/MusicBot_DOWNLOAD_PIPELINE_STABILITY_PHASE0_AUDIT.md):
        # vorher direktes open(path, "wb") - ein Prozessabbruch/Fehler
        # waehrend f.write() konnte die gecachte Cover-Datei leeren oder
        # korrumpieren. Jetzt: write-tmp + atomarer os.replace(), analog zu
        # DuplicateCache._write_json_atomic()/MetadataCache.store() (dort
        # JSON-spezifisch, hier fuer rohe Bild-Bytes adaptiert).
        tmp_path = f"{path}.tmp_{int(time.time() * 1000)}"
        try:
            with open(tmp_path, "wb") as f:
                f.write(data)
            os.replace(tmp_path, path)
        except Exception as e:
            self.logger.debug(f"🖼️ [CACHE] Schreiben fehlgeschlagen: {e}")
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    def _cache_best_cover(self, artist: str, title: str, best: CoverCandidate) -> None:
        cache_key = f"best_{hashlib.md5(f'{artist}|{title}'.encode()).hexdigest()}"
        meta = {
            "source": best.source,
            "resolution": f"{best.width}×{best.height}",
            "bytes": len(best.data),
            "size_kb": best.file_size_kb,
            "score": best.total_score,
            "artist": artist,
            "title": title,
            "image_hash": best.image_hash,
            "jpeg_quality": best.jpeg_quality,
            "color_count": best.color_count,
            "sharpness": best.sharpness,
            "timestamp": datetime.now().isoformat(),
        }
        meta_path = self._meta_path(cache_key)
        # AE-03 (docs/archive/MusicBot_ARCHITECTURE_EVOLUTION.md): vorher direktes
        # open(meta_path, "w") - ein Prozessabbruch/Fehler waehrend
        # json.dump() konnte die Metadaten-Datei leeren oder korrumpieren.
        # Jetzt: write-tmp + atomarer os.replace(), identisches Muster zu
        # _cache_set() (RES-02) und DuplicateCache._write_json_atomic().
        tmp_path = f"{meta_path}.tmp_{int(time.time() * 1000)}"
        try:
            with open(tmp_path, "w") as f:
                json.dump(meta, f, indent=2)
            os.replace(tmp_path, meta_path)
        except Exception as e:
            self.logger.debug(f"🖼️ [CACHE] Metadaten speichern fehlgeschlagen: {e}")
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    def _build_session(self) -> requests.Session:
        session = requests.Session()
        session.headers.update({"User-Agent": "MusicLibraryBot/2.0"})
        retry = Retry(
            total=2, backoff_factor=0.5, status_forcelist=[429, 500, 502, 503, 504]
        )
        adapter = HTTPAdapter(max_retries=retry)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        return session

    def _get(
        self, url: str, params: Optional[dict] = None
    ) -> Optional[requests.Response]:
        try:
            return self.session.get(url, params=params, timeout=8, allow_redirects=True)
        except requests.RequestException as e:
            self.logger.debug(f"🖼️ [HTTP] ❌ {url[:50]}: {_scrub_credentials(str(e))}")
            return None

    def _fetch_raw(self, url: str) -> Optional[bytes]:
        resp = self._get(url)
        if resp and resp.status_code == 200 and resp.content:
            return resp.content
        return None

    # NEU: _log_available_ids und _log_ranking bleiben als Hilfsmethoden erhalten
    # (werden intern von den neuen Schritt-Methoden aufgerufen oder für Rückwärtskompatibilität)

    def _log_available_ids(
        self, release_id, release_group_mbid, artist_mbid, recording_id, isrc
    ):
        """Legacy-Hilfsmethode – Funktionalität jetzt in _log_step_1_inputs."""
        ids = []
        if release_id:
            ids.append(f"release={release_id[:8]}...")
        if release_group_mbid:
            ids.append(f"release_group={release_group_mbid[:8]}...")
        if artist_mbid:
            ids.append(f"artist={artist_mbid[:8]}...")
        if recording_id:
            ids.append(f"recording={recording_id[:8]}...")
        if isrc:
            ids.append(f"isrc={isrc}")
        if ids:
            self.logger.debug(f"🖼️ [COVER] Verfügbare IDs: {', '.join(ids)}")

    def _log_ranking(self, candidates: List[CoverCandidate]):
        """Legacy-Hilfsmethode – Funktionalität jetzt in _log_step_4_ranking."""
        self._log_step_4_ranking(candidates)
