# services/metadata/discogs_genre_secondary.py
# -*- coding: utf-8 -*-
"""
Überträgt belastbare Discogs-Genre-Evidenz als Secondary-Genres in das
bestehende Artist-Genre-Mapping.

Regeln:
- Nur Hauptkünstler mit bestätigter Discogs-ID und gespeicherter Evidenz.
- Ein Genre/Style braucht mindestens zwei Discogs-Releases (siehe
  discogs_genre_candidates).
- Es werden ausschließlich Secondary-Genres ergänzt, nie Primary geändert,
  nie ein Eintrag neu angelegt und nie ein vorhandenes Genre entfernt.
- Ziel ist der bestehende Eintrag des Artists: erst die manuelle
  artist_genre.yaml (sie hat Vorrang und blockiert Auto-Learn), sonst
  auto_learned_genre.json.
- Das manuelle Mapping wird nur über den gemeinsamen Schreibweg mit
  Etag-Prüfung, Backup und Datei-Lock geändert; ohne Backup-Verzeichnis
  wird nichts geschrieben.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from logger import get_module_logger
from services.library_repair.genre import (
    GenreDomainError,
    GenreMappingUnavailableError,
    apply_manual_genre_mapping,
    get_genre_mapping,
)

from .discogs_genre_candidates import (
    MIN_OBSERVATIONS,
    pick_new_secondary_genres,
    select_candidates,
)

MANUAL_TARGET = "artist_genre.yaml"
AUTO_LEARN_TARGET = "auto_learned_genre.json"


class DiscogsGenreSecondaryUpdater:
    """Verbindet Discogs-Evidenz mit manuellem und Auto-Learn-Mapping."""

    def __init__(
        self,
        mapping_dir,
        normalize_genre: Callable[[str], str],
        ignore_secondary: Iterable[str],
        auto_learn_manager: Any = None,
        genre_mapper: Any = None,
        backup_dir: Optional[Path] = None,
        logger=None,
    ):
        self.mapping_dir = Path(mapping_dir)
        self.normalize_genre = normalize_genre
        self.ignore_secondary = ignore_secondary
        self.auto_learn_manager = auto_learn_manager
        self.genre_mapper = genre_mapper
        self.backup_dir = Path(backup_dir) if backup_dir is not None else None
        self.logger = logger or get_module_logger("DiscogsGenreSecondary")

    @staticmethod
    def _result(target: Optional[str], added: List[str], reason: Optional[str] = None):
        return {"target": target, "added": added, "reason": reason}

    def apply(self, artist_name: str, resolution: Any) -> Dict[str, Any]:
        """
        Verarbeitet das Ergebnis von DiscogsArtistIdResolver.resolve() für
        einen Hauptkünstler. Idempotent: ein erneuter Aufruf mit derselben
        Evidenz ergänzt nichts.
        """
        if (
            not isinstance(resolution, dict)
            or resolution.get("status") != "confirmed"
            or resolution.get("credit_role") != "main"
            or not isinstance(resolution.get("genre_evidence"), dict)
        ):
            return self._result(None, [], "no_discogs_evidence")

        candidates = select_candidates(
            resolution["genre_evidence"], self.normalize_genre, self.ignore_secondary
        )
        if not candidates:
            evidence = resolution["genre_evidence"]
            self.logger.info(
                "[DISCOGS-GENRE] '%s': keine Ergänzung - kein Genre/Style mit >= %d "
                "Releases nach Ignorier-Liste (Discogs: Genres=%s, Styles=%s)",
                artist_name, MIN_OBSERVATIONS,
                evidence.get("genres") or {}, evidence.get("styles") or {},
            )
            return self._result(None, [], "no_candidates")

        try:
            return self._apply_candidates(str(artist_name or "").strip(), candidates)
        except Exception as exc:
            self.logger.warning(
                "[DISCOGS-GENRE] '%s': Secondary-Update fehlgeschlagen: %s",
                artist_name, exc,
            )
            return self._result(None, [], "error")

    def _apply_candidates(self, artist_name: str, candidates: List[str]) -> Dict[str, Any]:
        entry, etag = self._manual_entry(artist_name)
        if entry is not None:
            return self._apply_manual(artist_name, entry, etag, candidates)

        if self.auto_learn_manager is None:
            self.logger.info(
                "[DISCOGS-GENRE] '%s': kein Mapping-Eintrag (Kandidaten: %s)",
                artist_name, ", ".join(candidates),
            )
            return self._result(None, [], "no_target")

        added = self.auto_learn_manager.add_discogs_secondary_sync(
            self.mapping_dir / AUTO_LEARN_TARGET, artist_name, candidates
        )
        if added is None:
            self.logger.info(
                "[DISCOGS-GENRE] '%s': kein Mapping-Eintrag (Kandidaten: %s)",
                artist_name, ", ".join(candidates),
            )
            return self._result(None, [], "no_target")
        return self._finish(
            artist_name, AUTO_LEARN_TARGET, added, candidates=candidates
        )

    def _manual_entry(self, artist_name: str):
        try:
            return get_genre_mapping(artist_name, self.mapping_dir)
        except GenreMappingUnavailableError:
            return None, ""
        except GenreDomainError:
            return None, ""

    def _apply_manual(self, artist_name, entry, etag, candidates) -> Dict[str, Any]:
        new = pick_new_secondary_genres(candidates, entry.primary, entry.secondary)
        if not new:
            self._log_nothing_new(artist_name, MANUAL_TARGET, candidates)
            return self._result(MANUAL_TARGET, [], "nothing_new")

        if self.backup_dir is None:
            self.logger.warning(
                "[DISCOGS-GENRE] '%s': kein Backup-Verzeichnis, manuelles Mapping "
                "bleibt unverändert (Vorschlag: %s)",
                artist_name, ", ".join(new),
            )
            return self._result(MANUAL_TARGET, [], "no_backup_dir")

        try:
            apply_manual_genre_mapping(
                entry.key,
                entry.primary,
                entry.secondary + new,
                self.mapping_dir,
                expected_etag=etag,
                backup_dir=self.backup_dir,
                # Gilt nur für Einträge ohne eigene Beschreibung; vorhandene
                # Beschreibungen bleiben unverändert.
                default_description="Secondary-Genres ergänzt via Discogs-Genre-Evidenz",
            )
        except GenreDomainError as exc:
            self.logger.warning(
                "[DISCOGS-GENRE] '%s': manuelles Mapping nicht geändert: %s",
                artist_name, exc,
            )
            return self._result(MANUAL_TARGET, [], "write_refused")
        return self._finish(artist_name, MANUAL_TARGET, new)

    def _log_nothing_new(self, artist_name: str, target: str, candidates: List[str]) -> None:
        self.logger.info(
            "[DISCOGS-GENRE] '%s': keine Ergänzung (%s) - Kandidaten %s stehen schon im "
            "Mapping, in der Discogs-Historie oder das Limit ist erreicht",
            artist_name, target, ", ".join(candidates),
        )

    def _finish(
        self, artist_name: str, target: str, added: List[str],
        candidates: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        if not added and candidates:
            self._log_nothing_new(artist_name, target, candidates)
        if added:
            self.logger.info(
                "[DISCOGS-GENRE] '%s': Secondary ergänzt (%s, Discogs >= 2 Releases): %s",
                artist_name, target, ", ".join(added),
            )
            if self.genre_mapper is not None and hasattr(self.genre_mapper, "clear_caches"):
                self.genre_mapper.clear_caches()
        return self._result(target, added, None if added else "nothing_new")
