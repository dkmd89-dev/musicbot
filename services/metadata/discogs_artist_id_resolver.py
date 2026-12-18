"""Konservative Discogs Artist-ID-Auflösung anhand konkreter Track-Credits."""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timezone
from typing import Any

import requests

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
        self.logger = logger or logging.getLogger(__name__)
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
            return existing

        if not self.consumer_key or not self.consumer_secret:
            return {
                "status": "unresolved",
                "artist_name": artist_name,
                "reason": "missing_credentials",
            }

        try:
            release_ids, search_complete = self._search_releases(
                artist_name, track_title
            )
            candidates: dict[int, dict[str, Any]] = {}

            for release_id in release_ids:
                release = self._get_release(release_id)
                for credit in self._track_credit_ids(
                    release, track_title, role
                ):
                    if self._norm(credit["name"]) == self._norm(artist_name):
                        candidates[credit["id"]] = credit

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
                return entry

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
                return entry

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
                return entry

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
                return entry

            entry = {
                "artist_name": artist_name,
                "discogs_artist_id": artist_id,
                "discogs_artist_name": profile.get("name", ""),
                "status": "confirmed",
                "evidence_type": "track_credit",
                "evidence": evidence,
                "track_title": track_title,
                "credit_role": role,
                "last_checked": self._now(),
            }
            self.store.upsert(artist_name, entry, role=role)
            return entry

        except Exception as exc:
            self.logger.warning(
                "Discogs-Track-Auflösung für '%s - %s' fehlgeschlagen: %s",
                artist_name, track_title, exc,
            )
            return {
                "artist_name": artist_name,
                "status": "unresolved",
                "discogs_artist_id": None,
                "reason": "api_error",
                "error": str(exc),
            }
