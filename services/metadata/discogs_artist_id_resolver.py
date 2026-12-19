"""Konservative Discogs Artist-ID-Auflösung anhand konkreter Track-Credits."""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from logger import get_module_logger

from .discogs_artist_id_store import DiscogsArtistIdStore, normalize_artist_key

class DiscogsArtistIdResolver:
    BASE_URL = "https://api.discogs.com"
    USER_AGENT = "MusicBot/1.0 (Discogs track identity resolver)"
    TIMEOUT = (5, 15)

    # Begrenzung pro Artist-Auflösung:
    # maximal 3 Suchanfragen + 25 Release-Details + 1 Artist-Profil.
    PER_PAGE = 100
    MAX_SEARCH_PAGES = 3
    MAX_RELEASE_DETAILS = 25

    # Master-Weg für Künstler mit sehr vielen Pressungen: Pro Werk gibt es
    # einen Master, dessen Haupt-Release stellvertretend geprüft wird.
    # Kosten: 1 Suche + je Master 2 Abfragen (Master, Haupt-Release); bei 15 also höchstens 31 Aufrufe (Discogs-Limit: 60/min). Live-Fund: ein Künstler mit vielen Singles, Alben und Live-Alben des Tracks hat 12 Master.
    MAX_MASTERS = 15

    # Ein erneuter Suchlauf für dieselbe Kombination aus Artist, Rolle und
    # Track bringt kurzfristig kein anderes Ergebnis, kostet aber bis zu
    # 26 API-Aufrufe (Discogs-Limit: 60/min).
    COOLDOWN = timedelta(hours=24)
    COOLDOWN_REASONS = ("search_incomplete", "no_matching_track_credit")

    # Discogs-Pseudo-Artist für Sampler; deren Tags sagen nichts über den Stil
    # eines einzelnen Künstlers aus.
    VARIOUS_ARTIST_ID = 194

    def __init__(
        self,
        mapping_dir,
        consumer_key: str | None = None,
        consumer_secret: str | None = None,
        logger: logging.Logger | None = None,
        session=None,
    ):
        self.store = DiscogsArtistIdStore(mapping_dir)
        self.consumer_key = consumer_key or os.getenv("DISCOGS_CONSUMER_KEY")
        self.consumer_secret = consumer_secret or os.getenv("DISCOGS_CONSUMER_SECRET")
        self.logger = logger or get_module_logger("DiscogsArtistIdResolver")
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": self.USER_AGENT})

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _norm(value: str) -> str:
        value = str(value or "").casefold()
        value = re.sub(r"\s+", " ", value)
        return value.strip()

    def _redact(self, text: Any) -> str:
        """Entfernt Zugangsdaten aus Texten, bevor sie geloggt werden.

        requests nimmt die komplette URL (inkl. key/secret als Query) in die
        Fehlermeldung einer HTTPError auf. Deshalb werden sowohl die konkreten
        Werte als auch generische key=/secret=-Parameter maskiert.
        """
        redacted = str(text)
        for secret in (self.consumer_key, self.consumer_secret):
            if secret:
                redacted = redacted.replace(secret, "***")
        return re.sub(
            r"(?i)\b(key|secret|token)=[^&\s]+", r"\1=***", redacted
        )

    def _log_result(
        self, artist_name: str, track_title: str, role: str, entry: dict[str, Any]
    ) -> dict[str, Any]:
        """Protokolliert das Ergebnis einer Auflösung und reicht es durch."""
        status = entry.get("status")
        details = [f"Status={status}"]
        if entry.get("discogs_artist_id"):
            details.append(f"Discogs-ID={entry['discogs_artist_id']}")
        if entry.get("reason"):
            details.append(f"Grund={entry['reason']}")
        candidates = entry.get("candidates")
        if candidates:
            details.append(f"Kandidaten={len(candidates)}")
        # Erwartbare Ausgänge (bestätigt / keine Evidenz / Suchgrenze) sind
        # Info; mehrdeutige oder unbekannte Ergebnisse verdienen Aufmerksamkeit.
        expected = status == "confirmed" or entry.get("reason") in (
            "no_matching_track_credit", "search_incomplete",
        )
        emit = self.logger.info if expected else self.logger.warning
        emit(
            "[DISCOGS] %s '%s' - '%s': %s",
            role, artist_name, track_title, ", ".join(details),
        )
        return entry

    def _auth_params(self) -> dict[str, str]:
        if self.consumer_key and self.consumer_secret:
            return {"key": self.consumer_key, "secret": self.consumer_secret}
        return {}

    def _get_json(self, url: str, params=None) -> dict[str, Any]:
        response = self.session.get(
            url, params=params or {}, timeout=self.TIMEOUT
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Ungültige Discogs-API-Antwort.")
        return payload

    def _search_releases(
        self, artist_name: str, track_title: str
    ) -> tuple[list[int], bool]:
        """
        Sucht Releases über alle zulässigen Seiten.

        Rückgabe:
            (release_ids, complete)

        complete=False bedeutet, dass die Suche wegen einer
        Sicherheitsgrenze nicht vollständig ausgewertet werden konnte.
        In diesem Fall darf resolve() keine ID bestätigen.
        """
        release_ids: list[int] = []
        seen_ids: set[int] = set()
        complete = True
        total_pages = 1

        for page in range(1, self.MAX_SEARCH_PAGES + 1):
            payload = self._get_json(
                f"{self.BASE_URL}/database/search",
                {
                    "type": "release",
                    "artist": artist_name,
                    "track": track_title,
                    "per_page": self.PER_PAGE,
                    "page": page,
                    **self._auth_params(),
                },
            )

            results = payload.get("results", [])
            if not isinstance(results, list):
                raise ValueError("Ungültige Discogs-Release-Ergebnisliste.")

            pagination = payload.get("pagination", {})
            if isinstance(pagination, dict):
                try:
                    total_pages = max(1, int(pagination.get("pages", 1)))
                except (TypeError, ValueError):
                    complete = False
                    break
            else:
                complete = False
                break

            for item in results:
                if not isinstance(item, dict):
                    continue

                release_id = item.get("id")
                if (
                    item.get("type") != "release"
                    or not isinstance(release_id, int)
                    or isinstance(release_id, bool)
                    or release_id <= 0
                    or release_id in seen_ids
                ):
                    continue

                seen_ids.add(release_id)
                release_ids.append(release_id)

                if len(release_ids) > self.MAX_RELEASE_DETAILS:
                    complete = False
                    break

            if not complete:
                break

            if page >= total_pages:
                break

            if page >= self.MAX_SEARCH_PAGES:
                complete = False
                break

            if not results:
                # Eine angekündigte Folgeseite ohne Ergebnisse ist
                # kein sicher abgeschlossener Suchlauf.
                complete = False
                break

        if total_pages > self.MAX_SEARCH_PAGES:
            complete = False

        return release_ids[:self.MAX_RELEASE_DETAILS], complete

    def _search_master_release_ids(
        self, artist_name: str, track_title: str
    ) -> tuple[list[int], bool]:
        """
        Ermittelt Haupt-Releases der Master-Einträge zu Artist und Track.

        Rückgabe:
            (release_ids, complete)

        complete=True nur, wenn mindestens ein Master existiert, die
        Master-Liste vollständig auf einer Seite liegt (höchstens
        MAX_MASTERS) und jeder Master ein Haupt-Release nennt. Jede
        Abweichung, auch ein API-Fehler, liefert complete=False; der
        Aufrufer fällt dann auf das bisherige Verhalten zurück.
        """
        try:
            payload = self._get_json(
                f"{self.BASE_URL}/database/search",
                {
                    "type": "master",
                    "artist": artist_name,
                    "track": track_title,
                    "per_page": self.PER_PAGE,
                    "page": 1,
                    **self._auth_params(),
                },
            )
            results = payload.get("results", [])
            pagination = payload.get("pagination", {})
            if not isinstance(results, list) or not isinstance(pagination, dict):
                return [], False
            if int(pagination.get("pages", 1)) > 1:
                return [], False

            master_ids: list[int] = []
            for item in results:
                master_id = item.get("id") if isinstance(item, dict) else None
                if (
                    isinstance(item, dict)
                    and item.get("type") == "master"
                    and isinstance(master_id, int)
                    and not isinstance(master_id, bool)
                    and master_id > 0
                    and master_id not in master_ids
                ):
                    master_ids.append(master_id)

            if not master_ids or len(master_ids) > self.MAX_MASTERS:
                return [], False

            release_ids: list[int] = []
            for master_id in master_ids:
                master = self._get_json(
                    f"{self.BASE_URL}/masters/{master_id}",
                    self._auth_params(),
                )
                main_release = master.get("main_release")
                if (
                    not isinstance(main_release, int)
                    or isinstance(main_release, bool)
                    or main_release <= 0
                ):
                    return [], False
                if main_release not in release_ids:
                    release_ids.append(main_release)
            return release_ids, True
        except Exception as exc:
            self.logger.warning(
                "[DISCOGS] Master-Suche für '%s - %s' nicht möglich: %s",
                artist_name, track_title, self._redact(exc),
            )
            return [], False

    def _is_compilation(self, release: dict[str, Any]) -> bool:
        formats = release.get("formats", [])
        if isinstance(formats, list):
            for fmt in formats:
                descriptions = fmt.get("descriptions", []) if isinstance(fmt, dict) else []
                if isinstance(descriptions, list) and any(
                    self._norm(item) == "compilation" for item in descriptions
                ):
                    return True
        release_artists = release.get("artists", [])
        if isinstance(release_artists, list):
            return any(
                isinstance(item, dict) and item.get("id") == self.VARIOUS_ARTIST_ID
                for item in release_artists
            )
        return False

    def _genre_evidence(
        self, artist_id: int, matched: list[tuple[int, dict[str, Any]]]
    ) -> dict[str, Any]:
        """
        Sammelt Discogs-Genres/-Styles der Releases, auf denen der Artist
        als Hauptkünstler des Tracks gecreditet ist.

        Reine Evidenz für die spätere Genre-Auswertung: Sampler werden nicht
        gezählt, Master-Tags sind kein Artist-Tag. Die bestehende
        Genre-Pipeline liest diese Daten nicht.
        """
        genres: dict[str, int] = {}
        styles: dict[str, int] = {}
        release_count = 0
        excluded = 0
        seen_releases: set[Any] = set()

        for matched_id, release in matched:
            release_key = release.get("id")
            if matched_id != artist_id or release_key in seen_releases:
                continue
            seen_releases.add(release_key)
            if self._is_compilation(release):
                excluded += 1
                continue
            release_count += 1
            for field, counter in (("genres", genres), ("styles", styles)):
                values = release.get(field, [])
                if isinstance(values, list):
                    for value in {str(item).strip() for item in values}:
                        if value:
                            counter[value] = counter.get(value, 0) + 1

        return {
            "source": "release_tags",
            "release_count": release_count,
            "excluded_compilations": excluded,
            "genres": genres,
            "styles": styles,
        }

    def _is_in_cooldown(self, existing: dict[str, Any] | None, track_title: str) -> bool:
        if not existing or existing.get("status") != "unresolved":
            return False
        if existing.get("reason") not in self.COOLDOWN_REASONS:
            return False
        if self._norm(existing.get("track_title", "")) != self._norm(track_title):
            return False
        try:
            checked = datetime.fromisoformat(str(existing.get("last_checked")))
        except ValueError:
            return False
        if checked.tzinfo is None:
            checked = checked.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) - checked < self.COOLDOWN

    def _get_release(self, release_id: int):
        return self._get_json(
            f"{self.BASE_URL}/releases/{release_id}",
            self._auth_params(),
        )

    def _get_profile(self, artist_id: int):
        return self._get_json(
            f"{self.BASE_URL}/artists/{artist_id}",
            self._auth_params(),
        )

    def _track_credit_ids(
        self, release: dict[str, Any], track_title: str, role: str
    ) -> list[dict[str, Any]]:
        tracklist = release.get("tracklist", [])
        if not isinstance(tracklist, list):
            return []

        def is_featuring_label(value: Any) -> bool:
            # Discogs verwendet u. a. "Featuring", "Feat." und "feat".
            words = re.sub(r"[^a-z]+", " ", str(value or "").casefold()).split()
            return any(word in {"feat", "featuring"} for word in words)

        matches = []
        wanted_title = self._norm(track_title)

        for track in tracklist:
            if not isinstance(track, dict):
                continue
            if self._norm(track.get("title", "")) != wanted_title:
                continue

            artists = track.get("artists", [])
            extraartists = track.get("extraartists", [])
            if not isinstance(artists, list):
                artists = []
            if not isinstance(extraartists, list):
                extraartists = []

            # Ohne eigene Track-Artists gilt in Discogs das Release-Credit
            # für den Track. Nur für Hauptkünstler: Features brauchen immer
            # eine ausdrückliche Featuring-Angabe.
            if role == "main" and not artists:
                release_artists = release.get("artists", [])
                if isinstance(release_artists, list):
                    artists = release_artists

            # In Discogs kann ein Feature direkt in der Artist-Liste
            # stehen: Das "join"-Feld des vorherigen Künstlers markiert
            # dann den nachfolgenden Künstler als Featuring.
            joined_feature_indexes = set()
            for index in range(1, len(artists)):
                previous = artists[index - 1]
                if isinstance(previous, dict) and is_featuring_label(
                    previous.get("join")
                ):
                    joined_feature_indexes.add(index)

            if role == "main":
                credits = [
                    credit
                    for index, credit in enumerate(artists)
                    if index not in joined_feature_indexes
                ]
            else:
                # Zusätzliche Credits zählen nur bei ausdrücklich
                # ausgewiesener Featuring-Rolle.
                credits = [
                    artists[index]
                    for index in sorted(joined_feature_indexes)
                ]
                credits.extend(
                    credit
                    for credit in extraartists
                    if isinstance(credit, dict)
                    and is_featuring_label(credit.get("role"))
                )

            for credit in credits:
                if not isinstance(credit, dict):
                    continue

                artist_id = credit.get("id")
                name = str(credit.get("name", "")).strip()
                if (
                    not isinstance(artist_id, int)
                    or isinstance(artist_id, bool)
                    or artist_id <= 0
                    or not name
                ):
                    continue

                matches.append({
                    "id": artist_id,
                    "name": name,
                    "release_id": release.get("id"),
                    "release_title": release.get("title", ""),
                    "track_title": track.get("title", ""),
                    "role": role,
                })

        return matches

    def resolve(
        self,
        artist_name: str,
        track_title: str = "",
        role: str = "main",
    ) -> dict[str, Any]:
        """Löst einen Artist nur mit passendem Track-Credit auf."""

        artist_name = str(artist_name or "").strip()
        track_title = str(track_title or "").strip()
        if not artist_name:
            return {"status": "unresolved", "reason": "empty_name"}
        if not track_title:
            return {
                "status": "unresolved",
                "artist_name": artist_name,
                "reason": "missing_track_title",
            }
        if role not in ("main", "featured"):
            raise ValueError("role muss 'main' oder 'featured' sein.")

        existing = self.store.get(artist_name, role=role)

        # Nur Einträge mit Track-Credit-Nachweis gelten als vertrauenswürdig.
        if (
            existing
            and existing.get("status") == "confirmed"
            and existing.get("evidence_type") == "track_credit"
        ):
            self.logger.info(
                "[DISCOGS] %s '%s': bestätigte ID aus Store wiederverwendet "
                "(Discogs-ID=%s)",
                role, artist_name, existing.get("discogs_artist_id"),
            )
            return existing

        if not self.consumer_key or not self.consumer_secret:
            self.logger.warning(
                "[DISCOGS] %s '%s' - '%s': keine Auflösung, "
                "missing_credentials (DISCOGS_CONSUMER_KEY/-SECRET nicht gesetzt)",
                role, artist_name, track_title,
            )
            return {
                "status": "unresolved",
                "artist_name": artist_name,
                "reason": "missing_credentials",
            }

        if self._is_in_cooldown(existing, track_title):
            self.logger.info(
                "[DISCOGS] %s '%s' - '%s': Cooldown aktiv (%s, zuletzt geprüft %s) "
                "- keine erneute Suche",
                role, artist_name, track_title,
                existing.get("reason"), existing.get("last_checked"),
            )
            return existing

        self.logger.info(
            "[DISCOGS] %s '%s' - '%s': starte Track-Credit-Auflösung",
            role, artist_name, track_title,
        )

        try:
            release_ids, search_complete = self._search_releases(
                artist_name, track_title
            )
            search_source = "release"

            if not search_complete:
                master_release_ids, master_complete = (
                    self._search_master_release_ids(artist_name, track_title)
                )
                if master_complete:
                    self.logger.info(
                        "[DISCOGS] %s '%s' - '%s': Release-Suche unvollständig, "
                        "Master-Suche vollständig (%d Haupt-Release(s))",
                        role, artist_name, track_title, len(master_release_ids),
                    )
                    release_ids = master_release_ids
                    search_complete = True
                    search_source = "master"

            candidates: dict[int, dict[str, Any]] = {}
            matched: list[tuple[int, dict[str, Any]]] = []

            for release_id in release_ids:
                release = self._get_release(release_id)
                for credit in self._track_credit_ids(
                    release, track_title, role
                ):
                    if self._norm(credit["name"]) == self._norm(artist_name):
                        candidates[credit["id"]] = credit
                        matched.append((credit["id"], release))

            if not search_complete:
                entry = {
                    "artist_name": artist_name,
                    "status": "unresolved",
                    "discogs_artist_id": None,
                    "candidates": list(candidates.values()),
                    "reason": "search_incomplete",
                    "track_title": track_title,
                    "last_checked": self._now(),
                }
                self.store.upsert(artist_name, entry, role=role)
                return self._log_result(artist_name, track_title, role, entry)

            if not candidates:
                entry = {
                    "artist_name": artist_name,
                    "status": "unresolved",
                    "discogs_artist_id": None,
                    "candidates": [],
                    "reason": "no_matching_track_credit",
                    "track_title": track_title,
                    "last_checked": self._now(),
                }
                self.store.upsert(artist_name, entry, role=role)
                return self._log_result(artist_name, track_title, role, entry)

            if len(candidates) > 1:
                entry = {
                    "artist_name": artist_name,
                    "status": "ambiguous",
                    "discogs_artist_id": None,
                    "candidates": list(candidates.values()),
                    "track_title": track_title,
                    "last_checked": self._now(),
                }
                self.store.upsert(artist_name, entry, role=role)
                return self._log_result(artist_name, track_title, role, entry)

            artist_id, evidence = next(iter(candidates.items()))
            profile = self._get_profile(artist_id)
            profile_names = [str(profile.get("name", ""))]
            variations = profile.get("namevariations", [])
            if isinstance(variations, list):
                profile_names.extend(str(item) for item in variations)

            if not any(
                self._norm(name) == self._norm(artist_name)
                for name in profile_names
            ):
                entry = {
                    "artist_name": artist_name,
                    "status": "unresolved",
                    "discogs_artist_id": None,
                    "candidates": [evidence],
                    "reason": "profile_name_mismatch",
                    "track_title": track_title,
                    "last_checked": self._now(),
                }
                self.store.upsert(artist_name, entry, role=role)
                return self._log_result(artist_name, track_title, role, entry)

            entry = {
                "artist_name": artist_name,
                "discogs_artist_id": artist_id,
                "discogs_artist_name": profile.get("name", ""),
                "status": "confirmed",
                "evidence_type": "track_credit",
                "evidence": evidence,
                "track_title": track_title,
                "credit_role": role,
                "search_source": search_source,
                "last_checked": self._now(),
            }
            if role == "main":
                entry["genre_evidence"] = self._genre_evidence(artist_id, matched)
            self.store.upsert(artist_name, entry, role=role)
            return self._log_result(artist_name, track_title, role, entry)

        except Exception as exc:
            safe_error = self._redact(exc)
            self.logger.warning(
                "[DISCOGS] %s '%s' - '%s': api_error: %s",
                role, artist_name, track_title, safe_error,
            )
            return {
                "artist_name": artist_name,
                "status": "unresolved",
                "discogs_artist_id": None,
                "reason": "api_error",
                "error": safe_error,
            }
