# services/music_intelligence/releases.py
# -*- coding: utf-8 -*-
"""
Neue Veröffentlichungen der Künstler aus der Library, Quelle MusicBrainz.

`refresh()` fragt gesammelt nach allen Künstlern mit MusicBrainz-Kennung und legt
das Ergebnis ab. `new_releases()` ist rein (keine I/O) und wertet das Abgelegte
für einen Nutzer aus. Geladen oder in die Library übernommen wird hier nichts.

Eine Kennung kann in den Tags falsch sein. Deshalb zählt eine Veröffentlichung
nur, wenn auch der Künstlername bei MusicBrainz zum Namen in der Library passt.
"""

from __future__ import annotations

import json
import threading
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, Collection, Dict, List, Optional, Sequence

from logger import get_module_logger
from services.music_intelligence.catalog import Catalog
from services.music_intelligence.discovery import LONG_UNPLAYED_ARTIST_PLAYS, Dismissed, build_profiles
from services.music_intelligence.play_matching import song_name
from utils.atomic_file import atomic_write_text
from utils.protected_artist_names import comparable

SCHEMA_VERSION = 1
LOOKBACK_DAYS = 180
# Angekündigtes erscheint mit, aber keine Platzhalter in ferner Zukunft.
LOOKAHEAD_DAYS = 365
# Künstler je Anfrage: MusicBrainz erlaubt nur wenige Anfragen und liefert höchstens 100 Treffer.
ARTISTS_PER_REQUEST = 25
MAX_AGE = timedelta(hours=24)
# Mindestabstand zweier Prüfungen, auch nach einem Fehlschlag oder auf Wunsch.
MIN_PAUSE = timedelta(minutes=10)

KINDS = {"album": "album", "ep": "ep", "single": "single"}
# Zusammenstellungen und Gesprochenes sind keine neue Musik.
_SKIPPED_TYPES = frozenset({
    "compilation", "dj-mix", "demo", "interview", "audiobook", "audio drama", "spokenword", "field recording"})
_NOTES = {"live": "Live", "remix": "Remix"}

_logger = get_module_logger("music_intelligence.releases")
_refreshing = threading.Lock()

# (Künstler-Kennungen, von, bis) -> Release-Gruppen wie von musicbrainzngs geliefert
Search = Callable[[Sequence[str], date, date], List[dict]]


class ReleasesError(RuntimeError):
    """Die Veröffentlichungen ließen sich nicht abrufen oder ablegen."""


@dataclass(frozen=True)
class Release:
    id: str
    title: str
    kind: str  # album | ep | single
    note: str  # "Live", "Remix" oder leer
    date: str  # JJJJ-MM-TT
    credit: str  # Künstlerangabe der Veröffentlichung
    artists: tuple  # beteiligte Künstler, wie sie in der Library heißen


@dataclass(frozen=True)
class Snapshot:
    """Letzter abgelegter Stand. `checked_at`: letzte Antwort von MusicBrainz,
    `tried_at`: letzter Versuch, `round_at`: letzte Prüfung aller Künstler,
    `pending`: Kennungen, die MusicBrainz seitdem noch nicht beantwortet hat."""

    releases: tuple = ()
    checked_at: Optional[datetime] = None
    tried_at: Optional[datetime] = None
    round_at: Optional[datetime] = None
    pending: tuple = ()
    artists_total: int = 0
    artists_known: int = 0

    @property
    def complete(self) -> bool:
        return not self.pending

    def round_due(self, now: datetime) -> bool:
        return self.round_at is None or now - self.round_at >= MAX_AGE

    def stale(self, now: datetime) -> bool:
        """Neu prüfen? Nach einem Teilerfolg schon früher, aber nie pausenlos."""
        return self.may_check(now) and (bool(self.pending) or self.round_due(now))

    def may_check(self, now: datetime) -> bool:
        return self.tried_at is None or not timedelta(0) <= now - self.tried_at < MIN_PAUSE


def fetch_artist_ids(api) -> Dict[str, str]:
    """{Name: MusicBrainz-Kennung oder ""} aller Künstler in Navidrome."""
    try:
        response = (api.make_request("getArtists", {}) or {}).get("subsonic-response") or {}
    except RuntimeError as err:
        raise ReleasesError("Navidrome ist nicht erreichbar") from err
    if response.get("status") != "ok":
        raise ReleasesError("Navidrome hat die Künstler nicht geliefert")
    index = (response.get("artists") or {}).get("index") or []
    return {a["name"]: str(a.get("musicBrainzId") or "") for group in index for a in group.get("artist") or [] if a.get("name")}


def _full_date(value: object) -> str:
    """Nur vollständige Daten: "2026" lässt sich nicht einordnen."""
    try:
        return date.fromisoformat(str(value)).isoformat() if len(str(value)) == 10 else ""
    except ValueError:
        return ""


def parse_group(group: dict, names: Dict[str, str]) -> Optional[Release]:
    """Eine Release-Gruppe, wenn sie zu einem Künstler aus `names` (Kennung -> Name) gehört."""
    kind = KINDS.get(str(group.get("primary-type") or "").casefold())
    secondary = {str(t).casefold() for t in group.get("secondary-type-list") or ()}
    released = _full_date(group.get("first-release-date"))
    if not (kind and released and group.get("id") and group.get("title")) or secondary & _SKIPPED_TYPES:
        return None
    artists = []
    for credit in group.get("artist-credit") or ():
        if not isinstance(credit, dict):  # Verbindungstext wie " feat. "
            continue
        artist = credit.get("artist") or {}
        name = names.get(artist.get("id"))
        if name and comparable(name) in {comparable(artist.get("name")), comparable(credit.get("name"))} - {""}:
            artists.append(name)
    if not artists:
        return None
    return Release(
        id=str(group["id"]), title=str(group["title"]), kind=kind,
        note=next((label for key, label in _NOTES.items() if key in secondary), ""),
        date=released, credit=str(group.get("artist-credit-phrase") or artists[0]), artists=tuple(artists),
    )


def _read_time(value: object) -> Optional[datetime]:
    return datetime.fromisoformat(value) if isinstance(value, str) else None


class ReleaseStore:
    """Abgelegter Stand für alle Nutzer. Er lässt sich jederzeit neu abrufen,
    eine unlesbare Datei gilt deshalb als leer."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def read(self) -> Snapshot:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if raw["schema_version"] != SCHEMA_VERSION:
                return Snapshot()
            return Snapshot(
                releases=tuple(Release(**{**r, "artists": tuple(r["artists"])}) for r in raw["releases"]),
                checked_at=_read_time(raw["checked_at"]), tried_at=_read_time(raw["tried_at"]),
                round_at=_read_time(raw["round_at"]), pending=tuple(raw["pending"]),
                artists_total=int(raw["artists_total"]), artists_known=int(raw["artists_known"]),
            )
        except FileNotFoundError:
            return Snapshot()
        except (OSError, ValueError, KeyError, TypeError) as err:
            _logger.warning(f"⚠️ Abgelegte Veröffentlichungen nicht lesbar: {type(err).__name__}")
            return Snapshot()

    def write(self, snapshot: Snapshot) -> None:
        data = {**asdict(snapshot), "schema_version": SCHEMA_VERSION}
        for key in ("checked_at", "tried_at", "round_at"):
            data[key] = data[key].isoformat(timespec="seconds") if data[key] else None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self.path, json.dumps(data, ensure_ascii=False, indent=1))
        except OSError as err:
            raise ReleasesError("Veröffentlichungen konnten nicht gespeichert werden") from err


def refresh(store: ReleaseStore, artist_ids: Callable[[], Dict[str, str]], search: Search, now: datetime) -> Snapshot:
    """Fragt MusicBrainz und legt das Ergebnis ab.

    Schlägt eine Anfrage fehl, bleibt für deren Künstler der alte Stand, und die
    nächste Prüfung fragt zuerst nur nach ihnen. Sonst kämen die hinteren Künstler
    nie an die Reihe, wenn MusicBrainz länger überlastet ist. Läuft schon
    eine Prüfung oder war gerade eine, wird nur der abgelegte Stand geliefert."""
    if not _refreshing.acquire(blocking=False):
        return store.read()
    try:
        old = store.read()
        if not old.may_check(now):
            return old
        found = artist_ids()
        # Zwei Schreibweisen mit derselben Kennung: Es zählt die erste.
        names: Dict[str, str] = {}
        for name, artist_id in found.items():
            if artist_id:
                names.setdefault(artist_id, name)
        today = now.date()
        since, until = today - timedelta(days=LOOKBACK_DAYS), today + timedelta(days=LOOKAHEAD_DAYS)
        rest = [i for i in old.pending if i in names]
        whole = not rest or old.round_due(now)
        ids, releases, answered = list(names) if whole else rest, {}, set()
        failures = 0
        for start in range(0, len(ids), ARTISTS_PER_REQUEST):
            chunk = ids[start:start + ARTISTS_PER_REQUEST]
            try:
                groups = search(chunk, since, until)
            except ReleasesError:
                failures += 1
                if failures == 2:  # MusicBrainz ist überlastet, weitere Anfragen verschlimmern es
                    break
                continue
            answered.update(chunk)
            for group in groups:
                release = parse_group(group, names)
                if release:
                    releases[release.id] = release
        fresh = {names[i] for i in answered}
        for release in old.releases:
            if release.date >= since.isoformat() and not fresh.intersection(release.artists):
                releases.setdefault(release.id, release)
        snapshot = Snapshot(
            releases=tuple(sorted(releases.values(), key=lambda r: (r.date, r.id), reverse=True)),
            checked_at=now if answered or not names else old.checked_at, tried_at=now,
            round_at=now if whole else old.round_at, pending=tuple(i for i in ids if i not in answered),
            artists_total=len(found), artists_known=len(names),
        )
        store.write(snapshot)
        _logger.info(f"🆕 Veröffentlichungen geprüft: {len(releases)} gefunden, "
                     f"{len(answered)} von {len(ids)} Künstlern beantwortet")
        return snapshot
    finally:
        _refreshing.release()


def _library_names(catalog: Catalog):
    """(Titel, Alben) der Library, jeweils je beteiligtem Künstler."""
    tracks, albums = set(), set()
    for track in catalog.tracks:
        for artist in {track.artist, track.album_artist, *track.artists} - {""}:
            tracks.add(song_name(artist, track.title))
            if track.album:
                albums.add(song_name(artist, track.album))
    return tracks - {None}, albums - {None}


def new_releases(
    snapshot: Snapshot,
    catalog: Catalog,
    plays: Counter,
    *,
    use_likes: bool = False,
    discovered: Collection[str] = (),
    dismissed: Dismissed = Dismissed(),
    refused: Collection[str] = (),
) -> dict:
    """Veröffentlichungen, die in der Library noch fehlen, neueste zuerst.

    `discovered`: vom Nutzer vorgemerkte oder entdeckte Künstler (casefold),
    `refused`: abgelehnte Veröffentlichungen."""
    profiles = build_profiles(catalog, plays)
    tracks, albums = _library_names(catalog)
    liked: Counter = Counter()
    if use_likes:
        for track in catalog.tracks:
            if track.starred or track.rating >= 4:
                liked.update({a.casefold() for a in track.artists})

    entries, seen, in_library = [], set(), 0
    for release in snapshot.releases:
        own = [profiles[a.casefold()] for a in release.artists if a.casefold() in profiles]
        if not own or release.id in refused or any(dismissed.artist(a) for a in release.artists):
            continue
        names = [n for n in (song_name(a, release.title) for a in release.artists) if n]
        # Dieselbe Veröffentlichung steht gelegentlich doppelt bei MusicBrainz.
        key = (release.kind, names[0] if names else release.id)
        if key in seen:
            continue
        seen.add(key)
        # Ein Album fehlt auch dann, wenn ein einzelner Titel gleichen Namens da ist.
        if any(n in albums or (release.kind == "single" and n in tracks) for n in names):
            in_library += 1
            continue
        main = max(own, key=lambda p: p.plays)
        hearts = sum(liked[a.casefold()] for a in release.artists)
        known = [a for a in release.artists if a.casefold() in discovered]
        groups = [name for name, applies in (
            ("favorite", hearts), ("often", main.plays >= LONG_UNPLAYED_ARTIST_PLAYS), ("discovered", known),
        ) if applies]
        reasons = [
            f"{main.name}: {main.plays} {'Play' if main.plays == 1 else 'Plays'}" if main.plays else "",
            f"{hearts} Titel mit Herz oder ab 4 Sternen" if hearts else "",
            f"{known[0]} hast du vorgemerkt oder entdeckt" if known else "",
            f"{len(main.all_tracks)} {'Track' if len(main.all_tracks) == 1 else 'Tracks'} mit {main.name} in deiner Library",
        ]
        entries.append({
            "id": release.id, "title": release.title, "kind": release.kind, "note": release.note,
            "date": release.date, "credit": release.credit, "artist": main.name, "plays": main.plays,
            "groups": groups, "reasons": [r for r in reasons if r],
        })
    return {"releases": entries, "in_library": in_library}

