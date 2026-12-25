# services/metadata/genre_processor.py
# -*- coding: utf-8 -*-
"""
GenreProcessor v2.1 – Vereinheitlichte Genre-Pipeline

Änderungen gegenüber v2.0:
  ✅ Alle Rückgabepfade liefern ausschließlich GenreResult (nie GenreMapping)
  ✅ Kein object.__setattr__() mehr auf Singleton-GenreMapping-Objekten
  ✅ _mapping_to_result() konvertiert GenreMapping sauber zu GenreResult
  ✅ mb_ids, auto_learn_disabled als echte Felder in GenreResult (kein dynamisches Draufpappen)
  ✅ Kein Risiko mehr, den globalen GenreMapper-Cache durch Mutation zu beschädigen

Genre-Pipeline (determine_genre_with_fallbacks):
  1. Manuelles Genre  – artist_genre.yaml (exakter Key-Match, höchste Priorität)
  2. Lokales Genre    – channel_map / auto_learned / fuzzy / raw_genre / Hierarchie
  3. MusicBrainz      – IMMER aufgerufen für MB-IDs
  4. Last.fm          – nur wenn noch kein Genre
  5. Feature-Inference – Genre aus bekannten Feature-Artists ableiten

Priorisierung basiert auf genre_hierarchy.yaml:
  - Je höher die Tiefe (1, 2, 3...), desto spezifischer das Genre
  - Subgenres werden ihren Eltern vorgezogen
"""

import re
import os
from pathlib import Path
from typing import Dict, List, Any, Optional, Set, Tuple, TYPE_CHECKING

from logger import get_module_logger

if TYPE_CHECKING:
    from utils.genre_map import GenreMapper


class GenreProcessor:
    """
    Verantwortlich für Genre-Ermittlung, -Priorisierung und -Normalisierung.
    Kapselt alle YAML-basierten Genre-Konfigurationen sowie externe API-Fallbacks.

    Rückgabe-Invariante:
        determine_genre_with_fallbacks() gibt IMMER Optional[GenreResult] zurück.
        Niemals GenreMapping. Niemals ein mutiertes Singleton-Objekt.
    """

    # Anteil der Stimmen des Hauptgenres, ab dem ein Nebengenre zählt. Hält
    # einzelne Fehlstimmen bei Artists mit vielen Stimmen fern.
    MIN_SECONDARY_VOTE_SHARE = 0.2

    def __init__(self, config, genre_mapper: "GenreMapper", logger=None):
        self.config = config
        self.genre_mapper = genre_mapper
        self.logger = logger or get_module_logger("GenreProcessor")

        # Schreibweise je Genre wie in genre_hierarchy.yaml ("ndw" → "NDW");
        # wird zusammen mit den Prioritäten gefüllt.
        self.HIERARCHY_NAMES: Dict[str, str] = {}
        # Hierarchie-basierte Prioritäten (aus genre_hierarchy.yaml berechnet)
        self.GENRE_PRIORITY: Dict[str, int] = (
            self._calculate_genre_priority_from_hierarchy()
        )
        self.IGNORE_SECONDARY: Set[str] = self._load_ignore_secondary_from_yaml()
        self.GENRE_NORMALIZATION: Dict[str, str] = (
            self._load_genre_normalization_from_yaml()
        )

        self.logger.info(
            f"✅ GenreProcessor initialisiert: "
            f"{len(self.GENRE_PRIORITY)} priorisierte Genres (aus Hierarchie), "
            f"{len(self.IGNORE_SECONDARY)} Filter, "
            f"{len(self.GENRE_NORMALIZATION)} Normalisierungen"
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Öffentliche API
    # ─────────────────────────────────────────────────────────────────────────

    async def determine_genre_with_fallbacks(
        self,
        track_metadata: Dict[str, Any],
        artist_name: str,
        channel_name: str,
        canonical_channel_name: Optional[str] = None,
        is_special_channel: bool = False,
        feat_artists: Optional[List[str]] = None,
        clean_title: Optional[str] = None,
        mb_client=None,
        lfm_client=None,
    ):
        """
        Bestimmt Genre mit Fallback auf MusicBrainz und Last.fm.

        Gibt immer Optional[GenreResult] zurück – nie GenreMapping.
        mb_ids werden in GenreResult.mb_ids gespeichert (kein dynamisches Attribut).
        """
        from utils.genre_map import GenreResult

        try:
            effective_channel = canonical_channel_name or channel_name

            self.logger.info("🏷️ determine_genre_with_fallbacks aufgerufen:")
            self.logger.info(f"   artist_name: {artist_name}")
            self.logger.info(f"   clean_title: {clean_title}")
            self.logger.info(f"   feat_artists: {feat_artists}")
            self.logger.info(f"   channel_name: {channel_name}")

            search_title = clean_title or track_metadata.get("title", "")
            if search_title:
                search_title = self._prepare_search_title(search_title)
                self.logger.info(f"🏷️ Such-Titel für APIs: '{search_title}'")

            # ── 1. Manuelles Artist-Mapping ────────────────────────────────
            artist_key = (artist_name or "").strip().lower()
            manual_result: Optional[GenreResult] = None
            learned_result: Optional[GenreResult] = None

            raw_artist_mapping = self.genre_mapper.get_artist_entry(artist_key)

            if raw_artist_mapping and raw_artist_mapping.primary:
                mapping_source = self._manual_or_learned_source(artist_key)

                if mapping_source == "artist_exact_learned":
                    self.logger.info(
                        f"🏷️ Bestätigtes Auto-Learn für '{artist_name}': "
                        f"'{raw_artist_mapping.primary}'"
                    )
                    learned_result = self._mapping_to_result(
                        raw_artist_mapping,
                        source=mapping_source,
                        auto_learn_disabled=True,
                    )
                else:
                    self.logger.info(
                        f"🏷️ Manuelles Genre für '{artist_name}': "
                        f"'{raw_artist_mapping.primary}'"
                    )
                    manual_result = self._mapping_to_result(
                        raw_artist_mapping,
                        source=mapping_source,
                        auto_learn_disabled=True,
                    )

            # ── 2. MusicBrainz – weiterhin für Genre und IDs ────────────────
            _mb_result: Optional[GenreResult] = None
            if search_title and mb_client is not None:
                _mb_result = await self._fetch_genre_from_musicbrainz(
                    artist_name, search_title, mb_client
                )

            _mb_ids: Optional[Dict[str, Any]] = (
                _mb_result.mb_ids if _mb_result else None
            )
            if _mb_ids:
                self.logger.info(
                    f"🏷️ [MB-IDs] Empfangen: "
                    f"recording={(_mb_ids.get('recording_id') or '')[:8] or '–'}"
                )

            # ── 2a. Manuell gewinnt immer ────────────────────────────────────
            if manual_result is not None:
                if _mb_ids:
                    manual_result.mb_ids = _mb_ids
                    self.logger.info(
                        "🏷️ [MB-IDs] An manuelles Genre angehängt"
                    )
                return manual_result

            # ── 2b. Bestätigtes Auto-Learn gewinnt vor MusicBrainz ───────────
            if learned_result is not None:
                if _mb_ids:
                    learned_result.mb_ids = _mb_ids
                    self.logger.info(
                        "🏷️ [MB-IDs] An bestätigtes Auto-Learn angehängt"
                    )
                return learned_result

            # ── 3. MusicBrainz-Genre vor generischen lokalen Fallbacks ───────
            if _mb_result is not None and _mb_result.primary:
                self.logger.info(
                    f"🏷️✅ Genre via MusicBrainz: '{_mb_result.primary}'"
                )
                return _mb_result

            # MB hat möglicherweise nur IDs geliefert.
            _mb_sentinel: Optional[GenreResult] = _mb_result

            # ── 3.5. Lokaler Channel-Exact-Match (Pipeline-Fix 2026-12-11) ──
            if effective_channel:
                ch_key = effective_channel.strip().lower()
                if ch_key in self.genre_mapper.channel_map:
                    ch_mapping = self.genre_mapper.channel_map[ch_key]
                    ch_result = GenreResult(
                        primary=ch_mapping.primary,
                        secondary=ch_mapping.secondary,
                        source="channel_exact",
                        confidence=1.0,
                        matched_key=effective_channel,
                        # Aussage über den Kanal, nicht über den Artist.
                        auto_learn_disabled=True,
                    )
                    if _mb_ids:
                        ch_result.mb_ids = _mb_ids
                    self.logger.info(
                        f"⭐ Channel-Exact (Pipeline): {effective_channel} → {ch_mapping.primary}"
                    )
                    return ch_result

            # ── 4. Generische lokale Fallbacks ───────────────────────────────
            raw_local = self.genre_mapper.determine_genre(
                raw_genre=track_metadata.get("genre"),
                artist_name=artist_name,
                channel_name=effective_channel,
                is_special_channel=is_special_channel,
            )

            if raw_local and raw_local.primary:
                self.logger.info(
                    f"🏷️ Lokales Fallback-Genre: '{raw_local.primary}' "
                    f"(Quelle: {raw_local.source})"
                )
                local_result = GenreResult(
                    primary=raw_local.primary,
                    secondary=list(raw_local.secondary or []),
                    source=raw_local.source,
                    confidence=raw_local.confidence,
                    matched_key=raw_local.matched_key,
                    matched_score=raw_local.matched_score,
                    raw_tags=list(getattr(raw_local, "raw_tags", []) or []),
                    auto_learn_disabled=True,
                )
                if _mb_ids:
                    local_result.mb_ids = _mb_ids
                    self.logger.info(
                        "🏷️ [MB-IDs] An lokales Fallback-Genre angehängt"
                    )
                return local_result

            # ── 5. Last.fm – wird in Patch D entfernt ────────────────────────
            if search_title:
                self.logger.info(
                    f"🏷️ Kein Genre für '{artist_name}' – versuche Last.fm"
                )
                lfm_result = await self._fetch_genre_from_lastfm(
                    artist_name, search_title, lfm_client
                )
                if lfm_result:
                    if _mb_sentinel is not None and _mb_sentinel.mb_ids:
                        lfm_result.mb_ids = _mb_sentinel.mb_ids
                        self.logger.info(
                            "🏷️ [MB-IDs] In Last.fm-Ergebnis übernommen"
                        )
                    self.logger.info(
                        f"🏷️✅ Genre via Last.fm: '{lfm_result.primary}'"
                    )
                    return lfm_result
                elif _mb_sentinel is not None and _mb_sentinel.mb_ids:
                    # Feature-Fallback VOR MB-Sentinel: MusicBrainz lieferte
                    # nur IDs (kein Genre), Last.fm ist gescheitert. Wenn
                    # Feature-Artists bekannt sind, deren Primary-Genre
                    # nutzen (mb_ids bleiben erhalten).
                    if feat_artists:
                        inferred = self._infer_genre_from_feat_artists(
                            feat_artists, mb_ids=_mb_sentinel.mb_ids
                        )
                        if inferred is not None:
                            return inferred
                    self.logger.info(
                        "🏷️ [MB-IDs] Kein Genre von Last.fm – "
                        "gebe MB-Sentinel zurück"
                    )
                    return _mb_sentinel

            # ── 5. Feature-Artist Inference ───────────────────────────────────
            if feat_artists:
                inferred = self._infer_genre_from_feat_artists(
                    feat_artists,
                    mb_ids=(_mb_ids if _mb_ids else None),
                )
                if inferred:
                    return inferred

            return None

        except Exception as e:
            self.logger.warning(f"🏷️❌ Fehler beim Genre-Mapping: {e}", exc_info=True)
            return None

    def prioritize_genres(
        self, tags: List[str], artist_name: Optional[str] = None
    ) -> Tuple[str, List[str]]:
        """
        Bestimmt das Hauptgenre basierend auf Hierarchie-Priorität.

        Priorisierungslogik:
          1. Tags normalisieren und filtern
          2. Priorität aus GENRE_PRIORITY holen (höhere Tiefe = spezifischer)
          3. Absteigend sortieren (höchste Tiefe gewinnt)
          4. Bei Gleichstand alphabetisch
        """
        if not tags:
            return "Unknown", []

        def normalize_for_matching(text: str) -> str:
            t = text.lower().strip()
            replacements = {
                "hip-hop": "hip hop",
                "r&b": "rnb",
                "r'n'b": "rnb",
                "rhythm and blues": "rnb",
                "rhythm & blues": "rnb",
            }
            return replacements.get(t, t)

        # Tags filtern
        valid_tags = []
        # Finding H (Download-Pipeline-Testlauf 2026-09-09): "pop"/"rock"/
        # "indie" stehen bewusst in IGNORE_SECONDARY (zu unspezifisch als
        # Sekundaergenre), sind aber echte Genres. Als Notnagel merken -
        # falls sonst nur Nicht-Genre-Tags uebrig bleiben (Last.fm-User-Tags
        # wie "laut mitsing"/"eingedeutscht"/"radio"), ist das generische
        # Genre besser als ein erfundenes.
        generic_genre_tags: List[str] = []
        for tag in tags:
            if not tag:
                continue
            tag_lower = tag.lower().strip()
            if tag_lower in self.IGNORE_SECONDARY:
                if self._is_recognized_genre(tag_lower):
                    generic_genre_tags.append(tag_lower)
                else:
                    self.logger.debug(f"🏷️ [PRIO] Ignoriere Tag: {tag_lower!r}")
                continue
            if artist_name and tag_lower == artist_name.lower():
                self.logger.debug(
                    f"🏷️ [PRIO] Ignoriere Artist-Name als Tag: {tag_lower!r}"
                )
                continue
            valid_tags.append(normalize_for_matching(tag_lower))

        if not valid_tags:
            if generic_genre_tags:
                return self._fallback_from_generic_genres(generic_genre_tags)
            self.logger.debug("🏷️ [PRIO] Keine validen Tags nach Filterung")
            return "Unknown", []

        self.logger.debug(f"🏷️ [PRIO] Valide Tags: {valid_tags}")

        # Prioritäten sammeln
        tag_priorities = []
        for tag in valid_tags:
            normalized_tag = self.normalize_genre_name(tag).lower()
            priority = self.GENRE_PRIORITY.get(normalized_tag)
            if priority is None:
                priority = self.GENRE_PRIORITY.get(tag)
            if priority is not None:
                tag_priorities.append((normalized_tag, priority))
                self.logger.debug(
                    f"🏷️ [PRIO] Tag '{tag}' → normalisiert '{normalized_tag}' "
                    f"→ Priorität {priority}"
                )
            else:
                self.logger.debug(f"🏷️ [PRIO] Tag '{tag}' nicht in Hierarchie gefunden")

        if not tag_priorities:
            # Finding H: keiner der spezifischen Tags ist in der Genre-
            # Hierarchie. Frueher wurde blind valid_tags[0] als primary
            # genommen - bei Last.fm-User-Tags ("laut mitsing"/"radio")
            # ergab das ein Nicht-Genre im ©gen-Tag. Nur Tags nehmen, die
            # als echtes Genre erkennbar sind (Hierarchie ODER Alias-Treffer).
            recognized = list(
                dict.fromkeys(
                    self.normalize_genre_name(t)
                    for t in valid_tags
                    if self._is_recognized_genre(t)
                )
            )
            if recognized:
                primary = recognized[0]
                secondary = [g for g in recognized[1:6] if g != primary]
                return primary, secondary
            if generic_genre_tags:
                return self._fallback_from_generic_genres(generic_genre_tags)
            self.logger.debug(
                "🏷️ [PRIO] Keine erkennbaren Genres in den Tags → Unknown"
            )
            return "Unknown", []

        # Absteigend sortieren (höhere Priorität = spezifischer = gewinnt)
        tag_priorities.sort(key=lambda x: (-x[1], x[0]))

        best_normalized = tag_priorities[0][0]
        self.logger.debug(f"🏷️ [PRIO] Bestes normalisiertes Genre: {best_normalized}")

        # Korrektur-Map für korrekte Großschreibung
        correction_map = {
            "ruhrpott rap": "Ruhrpott Rap",
            "hamburger schule": "Hamburger Rap",
            "hamburger rap": "Hamburger Rap",
            "berliner rap": "Berliner Rap",
            "kölsch rap": "Kölsch Rap",
            "münchner rap": "Münchner Rap",
            "stuttgarter rap": "Stuttgarter Rap",
            "österreichischer rap": "Österreichischer Rap",
            "schweizer rap": "Schweizer Rap",
            "deutscher street rap": "Deutscher Street Rap",
            "deutscher trap": "Deutscher Trap",
            "deutscher drill": "Deutscher Drill",
        }
        primary = correction_map.get(best_normalized) or self._display_name(best_normalized)

        # Sekundär-Genres
        secondary = []
        seen = {primary.lower()}
        for norm_tag, _ in tag_priorities[1:]:
            if norm_tag not in seen:
                seen.add(norm_tag)
                corrected = correction_map.get(norm_tag) or self._display_name(norm_tag)
                secondary.append(corrected)
            if len(secondary) >= 5:
                break

        self.logger.debug(
            f"🏷️ [PRIO] Ergebnis: primary={primary!r}, secondary={secondary!r}"
        )
        return primary, secondary

    def prioritize_by_votes(
        self, votes: Dict[str, int], artist_name: Optional[str] = None
    ) -> Tuple[str, List[str]]:
        """Bestimmt Haupt- und Nebengenres nach den Stimmen einer Quelle.

        Hauptgenre ist das Genre mit den meisten Stimmen, bei Gleichstand das
        spezifischere (tiefer in der Hierarchie), danach alphabetisch. Zeigen
        mehrere Tags auf dasselbe Genre, zählt der stärkste: dieselben Nutzer
        stimmen oft für alle Schreibweisen.

        Nebengenres brauchen mindestens `MIN_SECONDARY_VOTE_SHARE` der Stimmen
        des Hauptgenres. Allgemeine Genres aus IGNORE_SECONDARY können Haupt-,
        aber nicht Nebengenre sein.

        Example:
            prioritize_by_votes({"pop rock": 9, "rock": 8, "black metal": 1})
            → ("Pop Rock", [])
        """
        strongest: Dict[str, int] = {}
        secondary_allowed: Set[str] = set()
        artist_key = (artist_name or "").strip().lower()
        for tag, count in votes.items():
            tag_lower = tag.lower().strip()
            genre = self.normalize_genre_name(tag_lower).lower()
            if count <= 0 or tag_lower == artist_key or genre not in self.GENRE_PRIORITY:
                continue
            strongest[genre] = max(count, strongest.get(genre, 0))
            if tag_lower not in self.IGNORE_SECONDARY:
                secondary_allowed.add(genre)

        if not strongest:
            return "Unknown", []

        ranked = sorted(
            strongest, key=lambda g: (-strongest[g], -self.GENRE_PRIORITY[g], g)
        )
        primary = ranked[0]
        required = strongest[primary] * self.MIN_SECONDARY_VOTE_SHARE
        secondary = [
            self._display_name(genre)
            for genre in ranked[1:]
            if genre in secondary_allowed and strongest[genre] >= required
        ]
        self.logger.debug(f"🏷️ [STIMMEN] {strongest} → {primary!r}, {secondary!r}")
        return self._display_name(primary), secondary[:5]

    @staticmethod
    def _votes_from_entries(entries) -> Dict[str, int]:
        """Stimmen je Tag; leer, wenn die Quelle keine Stimmen mitliefert."""
        votes: Dict[str, int] = {}
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                continue
            try:
                count = int(entry["count"])
            except (KeyError, TypeError, ValueError):
                continue
            votes[entry["name"].strip()] = count
        return votes

    def _display_name(self, genre_lower: str) -> str:
        """Schreibweise der Hierarchie, sonst jedes Wort mit großem Anfangsbuchstaben."""
        return self.HIERARCHY_NAMES.get(genre_lower, genre_lower.title())

    def _is_recognized_genre(self, tag: str) -> bool:
        """True, wenn `tag` als echtes Genre erkennbar ist - entweder direkt
        in der Genre-Hierarchie (GENRE_PRIORITY) oder von
        normalize_genre_name() ueber einen Alias auf einen anderen String
        abgebildet ("deutschpop" -> "Deutscher Pop"). Ein blosser
        Title-Case-Fallback ("laut mitsing" -> "Laut Mitsing") zaehlt NICHT
        (Finding H)."""
        tl = (tag or "").lower().strip()
        if not tl:
            return False
        normalized = self.normalize_genre_name(tl)
        return normalized.lower() in self.GENRE_PRIORITY or normalized.lower() != tl

    def _fallback_from_generic_genres(
        self, generic_genre_tags: List[str]
    ) -> Tuple[str, List[str]]:
        """Finding H: kein spezifischer Genre-Tag verwertbar, aber Last.fm
        lieferte generische Genres ("pop"/"rock"/"indie"), die oben ueber
        IGNORE_SECONDARY herausgefiltert wurden. Besser ein korrektes
        breites Genre als ein erfundenes ("Laut Mitsing")."""
        ordered = list(
            dict.fromkeys(self.normalize_genre_name(t) for t in generic_genre_tags)
        )
        primary = ordered[0]
        secondary = [g for g in ordered[1:4] if g != primary]
        self.logger.debug(
            f"🏷️ [PRIO] Fallback auf generisches Genre: {primary!r} (aus "
            f"{generic_genre_tags!r})"
        )
        return primary, secondary

    @staticmethod
    def _contains_alias_as_whole_word(text: str, key: str) -> bool:
        """
        Prüft, ob `key` in `text` als eigenständiges Wort/eigenständige
        Wortfolge vorkommt - begrenzt durch Nicht-Alphanumerisches
        (Leerzeichen, Satzzeichen wie "-"/"&"/",") oder Stringanfang/-ende,
        nicht nur als Zeichenfolge innerhalb eines längeren Einzelworts
        (ARCH-013 Phase 5).
        """
        idx = text.find(key)
        while idx != -1:
            before_ok = idx == 0 or not text[idx - 1].isalnum()
            after_idx = idx + len(key)
            after_ok = after_idx == len(text) or not text[after_idx].isalnum()
            if before_ok and after_ok:
                return True
            idx = text.find(key, idx + 1)
        return False

    def normalize_genre_name(self, genre: str) -> str:
        """
        Normalisiert einen Genre-Namen für konsistente Schreibweise.

        Reihenfolge: exakter Alias, eigenes Genre der Hierarchie (bleibt
        erhalten), längster Alias als ganzes Wort, Großschreibung.

        Beispiele:
            "rnb"      → "R&B"
            "hip hop"  → "Hip Hop"
            "neo-soul" → "Neo Soul"
        """
        if not genre:
            return "Unknown"

        genre_lower = genre.lower().strip()

        # Direkter Match in Normalisierungsmap
        if genre_lower in self.GENRE_NORMALIZATION:
            return self.GENRE_NORMALIZATION[genre_lower]

        # Ein Genre mit eigenem Eintrag in der Hierarchie ist bereits
        # eingeordnet: ein allgemeinerer Alias darin ("indie" in "indie pop")
        # wuerde es durch ein flacheres Genre ersetzen. Umschreiben darf es
        # nur ein exakter Alias (oben).
        if genre_lower in self.GENRE_PRIORITY:
            return self._display_name(genre_lower)

        # Teilstring-Match für zusammengesetzte Begriffe - nur an
        # Wortgrenzen (ARCH-013 Phase 5,
        # docs/archive/arch/MusicBot_ARCH-013_Genre_Alias_Decision.md, Abschnitt 5):
        # ein Alias darf treffen, wenn er als eigenstaendiges Wort/eigen-
        # staendige Wortfolge vorkommt (begrenzt durch Leerzeichen,
        # Satzzeichen oder Stringanfang/-ende), aber nicht, wenn er nur als
        # Zeichenfolge innerhalb eines laengeren Einzelworts auftritt (z.B.
        # "pop" in "britpop").
        #
        # ARCH-014 Phase 2 (docs/archive/arch/MusicBot_ARCH-014_Genre_Specificity_Characterization.md):
        # bei MEHREREN gueltigen Wortgrenzen-Treffern gewinnt nicht mehr
        # der erste (Iterationsreihenfolge = YAML-Dateireihenfolge,
        # kein fachlicher Mechanismus), sondern der laengste Alias-Key
        # (Zeichenlaenge) - empirisch fuer alle 55 charakterisierten
        # Kollisionsfaelle als vollstaendig und Wortanzahl-unabhaengig
        # bestaetigt (Bindestrich-/Slash-Komposita wie "k-pop" zaehlen bei
        # str.split() faelschlich als 1 Wort). Bei exakt gleicher Laenge
        # entscheidet die bereits vorhandene Hierarchie-Tiefe
        # (self.GENRE_PRIORITY, aus genre_hierarchy.yaml) als Tie-Breaker -
        # aktuell tritt dieser Fall bei keinem der 55 bekannten Paare auf.
        candidate_keys = [
            key
            for key in self.GENRE_NORMALIZATION
            if self._contains_alias_as_whole_word(genre_lower, key)
        ]
        if candidate_keys:

            def _specificity(key: str):
                value = self.GENRE_NORMALIZATION[key]
                depth = self.GENRE_PRIORITY.get(value.lower(), -1)
                return (len(key), depth)

            best_key = max(candidate_keys, key=_specificity)
            return self.GENRE_NORMALIZATION[best_key]

        # Fallback: Kapitalisierung
        words = genre.split()
        small_words = {
            "and",
            "of",
            "the",
            "a",
            "an",
            "in",
            "to",
            "for",
            "with",
            "on",
            "at",
            "by",
        }
        capitalized = " ".join(
            w if w.lower() in small_words else w.capitalize() for w in words
        )
        return capitalized

    # ─────────────────────────────────────────────────────────────────────────
    # Konvertierungs-Hilfsmethode (neu in v2.1)
    # ─────────────────────────────────────────────────────────────────────────

    def _manual_or_learned_source(self, artist_key: str) -> str:
        """Herkunft eines exakten artist_map-Treffers: "artist_exact_learned" fuer
        aus auto_learned_genre.json gemergte Eintraege, sonst
        "artist_exact_manual" (artist_genre.yaml). Mapper ohne
        learned_artist_keys (Fakes, aeltere Instanzen) gelten als manuell."""
        learned = getattr(self.genre_mapper, "learned_artist_keys", None)
        if isinstance(learned, (set, frozenset)) and artist_key in learned:
            return "artist_exact_learned"
        return "artist_exact_manual"

    def _mapping_to_result(
        self,
        mapping,
        source: str = "unknown",
        confidence: float = 1.0,
        auto_learn_disabled: bool = False,
        mb_ids: Optional[Dict[str, Any]] = None,
    ):
        """
        Konvertiert ein GenreMapping sicher zu einem neuen GenreResult.

        Mutiert das originale mapping-Objekt NICHT – erstellt immer eine Kopie.
        Damit wird verhindert, dass Singleton-Objekte aus dem GenreMapper-Cache
        durch Attributzuweisungen korrumpiert werden.
        """
        from utils.genre_map import GenreResult

        return GenreResult(
            primary=mapping.primary,
            secondary=list(mapping.secondary or []),
            source=source,
            confidence=confidence,
            matched_key=getattr(mapping, "matched_key", None),
            matched_score=getattr(mapping, "matched_score", None),
            raw_tags=[],
            mb_ids=mb_ids,
            auto_learn_disabled=auto_learn_disabled,
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Hierarchie-basierte Priorität
    # ─────────────────────────────────────────────────────────────────────────

    def _calculate_genre_priority_from_hierarchy(self) -> Dict[str, int]:
        """
        Berechnet aus genre_hierarchy.yaml eine Prioritäts-Map.

        Prioritätsregeln:
          - Je spezifischer (tiefer in der Hierarchie), desto höher die Priorität
          - Tiefe 0 = Hauptgenres
          - Tiefe 1 = Subgenres
          - Tiefe 2 = Sub-Subgenres
        """
        try:
            import yaml

            mapping_dir = Path(getattr(self.config, "GENRE_MAPPING_DIR", "mapping"))
            hierarchy_file = mapping_dir / "genre_hierarchy.yaml"

            if not hierarchy_file.exists():
                self.logger.warning(
                    "⚠️ genre_hierarchy.yaml nicht gefunden – verwende Fallback"
                )
                return self._get_fallback_priority()

            with open(hierarchy_file, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}

            hierarchy = data.get("GENRE_HIERARCHY", {})
            genre_depth: Dict[str, int] = {}

            # Children-Map aufbauen (Parent → Liste von Children)
            children_map: Dict[str, List[str]] = {}
            for child, parent in hierarchy.items():
                if parent is None:
                    continue
                if parent not in children_map:
                    children_map[parent] = []
                children_map[parent].append(child)

            def calculate_depth(
                genre: str, current_depth: int = 0, visited: set = None
            ):
                if visited is None:
                    visited = set()
                if genre in visited:
                    return
                visited.add(genre)

                if genre not in genre_depth or current_depth < genre_depth.get(
                    genre, 999
                ):
                    genre_depth[genre] = current_depth

                if genre in children_map:
                    for child in children_map[genre]:
                        calculate_depth(child, current_depth + 1, visited)

            # Top-Level: Alle mit parent == None
            top_level = [genre for genre, parent in hierarchy.items() if parent is None]
            if not top_level:
                top_level = [
                    "Deutschrap",
                    "Hip Hop",
                    "Pop",
                    "Rock",
                    "Electronic",
                    "R&B",
                ]

            self.logger.info(
                f"🏷️ {len(top_level)} Top-Level-Genres in Hierarchie gefunden"
            )

            for top in top_level:
                calculate_depth(top, 0)

            # Stelle sicher, dass alle Keys eine Tiefe haben
            for genre in hierarchy.keys():
                if genre not in genre_depth:
                    parent = hierarchy.get(genre)
                    if parent and parent in genre_depth:
                        genre_depth[genre] = genre_depth[parent] + 1
                    else:
                        genre_depth[genre] = 0

            normalized_priority = {
                genre.lower(): depth for genre, depth in genre_depth.items()
            }

            self.HIERARCHY_NAMES = {genre.lower(): genre for genre in genre_depth}

            self.logger.info(
                f"🏷️ {len(normalized_priority)} Genre-Prioritäten aus "
                f"genre_hierarchy.yaml berechnet "
                f"(Tiefe 0-{max(normalized_priority.values()) if normalized_priority else 0})"
            )

            return normalized_priority

        except Exception as e:
            self.logger.warning(f"⚠️ Fehler beim Berechnen der Genre-Prioritäten: {e}")
            return self._get_fallback_priority()

    def _get_fallback_priority(self) -> Dict[str, int]:
        """Fallback-Prioritäten für den Fall, dass keine Hierarchie-Datei existiert."""
        return {
            "deutschrap": 0,
            "hip hop": 0,
            "pop": 0,
            "rock": 0,
            "electronic": 0,
            "ruhrpott rap": 1,
            "berliner rap": 1,
            "hamburger rap": 1,
            "hamburger schule": 1,
            "kölsch rap": 1,
        }

    # ─────────────────────────────────────────────────────────────────────────
    # Private Hilfsmethoden
    # ─────────────────────────────────────────────────────────────────────────

    def _prepare_search_title(self, title: str) -> str:
        """Bereinigt einen Titel für externe API-Suchen."""
        search_title = title
        if " - " in search_title:
            search_title = search_title.split(" - ", 1)[1].strip()

        cleanup_patterns = [
            (r"\s*\(official\s+music\s+video\)", ""),
            (r"\s*\(official\s+video\)", ""),
            (r"\s*\(music\s+video\)", ""),
            (r"\s*\(official\)", ""),
            (r"\s*\[official\s+music\s+video\]", ""),
            (r"\s*\[official\s+video\]", ""),
            (r"\s*\[music\s+video\]", ""),
            (r"\s*\(lyric\s+video\)", ""),
            (r"\s*\(audio\)", ""),
            (r"\s*\(visualizer\)", ""),
            (r"\s*\(Live\)", ""),
            (r"\s*\(Remastered\)", ""),
            (r"\s*\(Remaster\)", ""),
            (r"\s*\(HD\)", ""),
            (r"\s*\(4K\)", ""),
            (r"\s*\(Explicit\)", ""),
            (r"\s*\(clean version\)", ""),
            (r"\s*\[.*?\]", ""),
            (r"\s*\(.*?\)$", ""),
        ]
        for pattern, replacement in cleanup_patterns:
            search_title = re.sub(
                pattern, replacement, search_title, flags=re.IGNORECASE
            ).strip()

        return re.sub(r"\s+", " ", search_title).strip()

    @staticmethod
    def _filter_musicbrainz_community_tags(tags):
        """
        Entfernt bekannte Nicht-Genre-Community-Tags.

        Exakter Vergleich statt Teilstring-Suche, damit echte Genres wie
        "Deutschrap" und "Deutscher Trap" erhalten bleiben.
        """
        ignored_tags = {
            "german",
            "deutsch",
            "laut.de",
            "offizielle charts",
            "plattentests.de",
            "5+ wochen",
            "2020s",
        }

        return [
            tag
            for tag in tags
            if isinstance(tag, str)
            and tag.strip()
            and tag.strip().casefold() not in ignored_tags
        ]

    async def _fetch_genre_from_musicbrainz(
        self, artist_name: str, search_title: str, mb_client
    ):
        """
        Holt Genre-Daten aus vier getrennten MusicBrainz-Quellen.

        Priorität:
          1. Artist-Genres
          2. Artist-Community-Tags
          3. Release-Group-Genres
          4. Release-Group-Community-Tags

        Jede Quelle wird separat ausgewertet. Die erste Quelle mit einem
        verwertbaren Genre gewinnt. MusicBrainz-IDs bleiben auch dann
        erhalten, wenn keine Quelle ein Genre liefert.
        """
        from utils.genre_map import GenreResult

        if mb_client is None:
            return None

        try:
            self.logger.debug(
                f"🎵 MusicBrainz Suche für: {artist_name} - {search_title}"
            )
            mb_data = await mb_client.fetch_metadata(search_title, artist_name)

            if not mb_data:
                return None

            mb_ids = {
                "recording_id": (
                    mb_data.get("recording_id")
                    or mb_data.get("musicbrainz_recording_id")
                ),
                "release_id": (
                    mb_data.get("release_id")
                    or mb_data.get("musicbrainz_release_id")
                ),
                "release_group_id": (
                    mb_data.get("release_group_id")
                    or mb_data.get("musicbrainz_release_group_id")
                ),
                "artist_id": (
                    mb_data.get("artist_id")
                    or mb_data.get("musicbrainz_artist_id")
                ),
                "isrc": mb_data.get("isrc"),
            }
            has_ids = any(mb_ids.values())

            sources = (
                ("artist_genres", "Artist-Genres"),
                ("artist_community_tags", "Artist-Community-Tags"),
                ("release_group_genres", "Release-Group-Genres"),
                (
                    "release_group_community_tags",
                    "Release-Group-Community-Tags",
                ),
            )

            # Ältere Clients/Test-Fixtures lieferten nur "tags".
            # Nur wenn keines der vier neuen Felder vorhanden ist,
            # werden diese als letzte Quelle weiterverwendet.
            if not any(key in mb_data for key, _ in sources):
                sources = sources[:-1] + (
                    ("tags", "Legacy-Release-Group-Tags"),
                )

            for field, source_label in sources:
                raw_entries = mb_data.get(field) or []
                if not isinstance(raw_entries, (list, tuple)):
                    self.logger.debug(
                        f"🎵 MusicBrainz {source_label}: ungültiges Datenformat"
                    )
                    continue

                tags = []
                for entry in raw_entries:
                    if isinstance(entry, dict):
                        name = entry.get("name")
                    elif isinstance(entry, str):
                        name = entry
                    else:
                        name = None

                    if isinstance(name, str) and name.strip():
                        tags.append(name.strip())

                if field in {
                    "artist_community_tags",
                    "release_group_community_tags",
                    "tags",
                }:
                    tags = self._filter_musicbrainz_community_tags(tags)

                if not tags:
                    continue

                self.logger.info(
                    f"🎵 MusicBrainz {source_label}: "
                    f"{len(tags)} Einträge: {tags[:5]}..."
                )

                votes = self._votes_from_entries(raw_entries)
                if votes:
                    primary_genre, secondary_genres = self.prioritize_by_votes(
                        {tag: votes[tag] for tag in tags if tag in votes},
                        artist_name=artist_name,
                    )
                else:
                    primary_genre, secondary_genres = self.prioritize_genres(
                        tags, artist_name=artist_name
                    )

                if primary_genre and primary_genre != "Unknown":
                    result = GenreResult(
                        primary=primary_genre,
                        secondary=secondary_genres[:5],
                        source="musicbrainz_prioritized",
                        confidence=0.85,
                        raw_tags=tags,
                    )
                    if has_ids:
                        result.mb_ids = mb_ids
                    return result

                self.logger.debug(
                    f"🎵 MusicBrainz {source_label}: "
                    "keine verwertbaren Genres; nächste Quelle wird geprüft"
                )

            # Keine Quelle lieferte ein verwertbares Genre.
            if has_ids:
                return GenreResult(
                    primary="",
                    secondary=[],
                    source="musicbrainz_ids_only",
                    confidence=0.0,
                    mb_ids=mb_ids,
                )

        except Exception as e:
            self.logger.debug(f"🏷️ MusicBrainz Fehler: {e}")

        return None

    async def _fetch_genre_from_lastfm(
        self, artist_name: str, search_title: str, lfm_client
    ):
        """
        Holt Genre von Last.fm.
        Gibt GenreResult zurück.
        """
        from utils.genre_map import GenreResult

        if lfm_client is None:
            return None
        try:
            self.logger.debug(f"🎵 Last.fm Suche für: {artist_name} - {search_title}")
            lfm_data = await lfm_client.fetch_metadata(
                search_title, artist_name, include_genre=True
            )

            if not lfm_data:
                return None

            raw_lfm_genre = lfm_data.get("genre", "")
            tags = lfm_data.get("tags", [])

            if raw_lfm_genre and "," in raw_lfm_genre and not tags:
                tags = [
                    t.strip().lower() for t in raw_lfm_genre.split(",") if t.strip()
                ]

            if not tags:
                return None

            self.logger.info(f"🎵 Last.fm lieferte {len(tags)} Tags: {tags[:5]}...")

            primary_genre, secondary_genres = self.prioritize_genres(
                tags, artist_name=artist_name
            )

            if primary_genre and primary_genre != "Unknown":
                return GenreResult(
                    primary=primary_genre,
                    secondary=secondary_genres[:5],
                    source="lastfm_prioritized",
                    confidence=0.85,
                    raw_tags=tags,
                )

            return None

        except Exception as e:
            self.logger.debug(f"🏷️ Last.fm Fehler: {e}", exc_info=True)
            return None

    def _infer_genre_from_feat_artists(
        self,
        feat_artists: List[str],
        mb_ids: Optional[Dict[str, Any]] = None,
    ):
        """Inferiert Genre aus Feature-Artists.

        Wenn der Primary-Artist keinen Genre hat (z.B. MusicBrainz liefert
        nur IDs, Last.fm scheitert), wird hier das Primary-Genre der
        Feature-Artists genutzt (haeufigstes gewinnt).

        mb_ids: optionale MB-IDs des urspruenglichen Tracks, die an das
        Ergebnis angehaengt werden (bleiben so erhalten).
        """
        from collections import Counter
        from utils.genre_map import GenreResult

        feat_genres: List[str] = []
        feat_entries: List[str] = []
        for feat in feat_artists:
            key = (feat or "").strip().lower()
            if not key:
                continue
            feat_entry = self.genre_mapper.get_artist_entry(key)
            if feat_entry and feat_entry.primary:
                feat_genres.append(feat_entry.primary)
                feat_entries.append(f"{feat}→{feat_entry.primary}")
            else:
                self.logger.debug(
                    f"🏷️ [FEAT] Kein Genre-Eintrag für Feature '{feat}'"
                )

        if not feat_genres:
            self.logger.debug(
                f"🏷️ [FEAT] Keine verwertbaren Feature-Genres aus: {feat_artists}"
            )
            return None

        most_common, count = Counter(feat_genres).most_common(1)[0]
        self.logger.info(
            f"🏷️✅ Genre-Fallback via Feature-Artist: '{most_common}' "
            f"({count}/{len(feat_genres)} Votes) — Details: {feat_entries}"
        )

        return GenreResult(
            primary=most_common,
            secondary=[],
            source="feature_inference",
            confidence=0.7,
            mb_ids=mb_ids,
            # Genre des Gastes, nicht belegt für den Hauptartist.
            auto_learn_disabled=True,
        )

    # ─────────────────────────────────────────────────────────────────────────
    # YAML-Loader
    # ─────────────────────────────────────────────────────────────────────────

    def _load_ignore_secondary_from_yaml(self) -> Set[str]:
        try:
            import yaml

            mapping_dir = Path(getattr(self.config, "GENRE_MAPPING_DIR", "mapping"))
            filter_file = mapping_dir / "genre_filters.yaml"

            if not filter_file.exists():
                return self._get_default_ignore_secondary()

            with open(filter_file, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}

            ignore_set = set(data.get("IGNORE_SECONDARY", []))
            self.logger.info(
                f"🏷️ {len(ignore_set)} zu ignorierende Sekundär-Genres geladen"
            )
            return ignore_set

        except Exception as e:
            self.logger.warning(f"⚠️ Fehler beim Laden der Ignore-Liste: {e}")
            return self._get_default_ignore_secondary()

    def _get_default_ignore_secondary(self) -> Set[str]:
        return {
            "electronic",
            "united states",
            "seen live",
            "female vocalists",
            "male vocalists",
            "indie",
            "alternative",
            "pop",
            "rock",
            "2020s",
            "2010s",
            "2000s",
            "american",
            "british",
            "german",
            "english",
            "instrumental",
            "acoustic",
            "cover",
            "live",
            "remix",
            "explicit",
            "clean",
            "edit",
            "radio edit",
            "extended mix",
            "club mix",
            "dub mix",
            "instrumental version",
            "karaoke",
            "soundtrack",
            "background music",
            "atmospheric",
            "chill",
            "relaxing",
            "calm",
            "upbeat",
            "energetic",
            "catchy",
            "melodic",
            "rhythmic",
        }

    def _load_genre_normalization_from_yaml(self) -> Dict[str, str]:
        try:
            import yaml

            mapping_dir = Path(getattr(self.config, "GENRE_MAPPING_DIR", "mapping"))
            aliases_file = mapping_dir / "genre_aliases.yaml"

            if not aliases_file.exists():
                self.logger.warning("⚠️ genre_aliases.yaml nicht gefunden")
                return self._get_fallback_normalization()

            with open(aliases_file, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}

            aliases = data.get("GENRE_ALIASES", {})
            normalization = {
                alias.lower(): canonical for alias, canonical in aliases.items()
            }
            self.logger.info(
                f"🏷️ {len(normalization)} Genre-Normalisierungen "
                f"aus genre_aliases.yaml geladen"
            )
            return normalization

        except Exception as e:
            self.logger.warning(f"⚠️ Fehler beim Laden der Genre-Normalisierung: {e}")
            return self._get_fallback_normalization()

    def _get_fallback_normalization(self) -> Dict[str, str]:
        return {
            "rnb": "R&B",
            "r&b": "R&B",
            "rhythm and blues": "R&B",
            "hip hop": "Hip Hop",
            "deutschrap": "Deutschrap",
            "neo-soul": "Neo Soul",
        }
