# services/music_intelligence/discovery_state.py
# -*- coding: utf-8 -*-
"""
Was ein Nutzer mit Empfehlungen gemacht hat: vorgemerkt, abgelehnt, entdeckt.

Eine Datei je Nutzer mit zwei getrennten Teilen: der aktuelle Status je
Empfehlung und ein Verlauf der Ereignisse. Wiedergaben stehen hier nie, dafür
bleibt allein der Hörverlauf zuständig.

Schlüssel einer Empfehlung ist Artist und Titel, nicht die Navidrome-ID: Diese
ändert sich, sobald eine Datei neu angelegt wird.
"""

from __future__ import annotations

import json
import shutil
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple, TypeVar

from logger import get_module_logger
from services.music_intelligence.catalog import Catalog, Track
from services.music_intelligence.discovery import Dismissed
from services.music_intelligence.play_matching import song_name
from utils.atomic_file import atomic_write_text
from utils.file_lock import cross_process_lock

SCHEMA_VERSION = 1
CONTENT_TYPES = ("track", "artist", "release")
# "in_playlist" setzt nur der Server nach dem Speichern einer Playlist.
STATUSES = ("later", "not_interested", "discovered", "in_playlist")
# Passive Ereignisse zählen je Empfehlung und Tag einmal.
PASSIVE_EVENTS = ("shown", "viewed")
EVENTS = (*PASSIVE_EVENTS, *STATUSES, "reopened")
# Anzeigen fallen täglich an und verdrängen keine Entscheidungen des Nutzers.
MAX_SHOWN_EVENTS, MAX_OTHER_EVENTS = 2000, 2000
# So lange kommt ein Tagesvorschlag nicht erneut in den Banner.
DAILY_PAUSE_DAYS = 14

_logger = get_module_logger("music_intelligence.discovery_state")
_T = TypeVar("_T")


class DiscoveryStateError(RuntimeError):
    """Die Statusdatei lässt sich nicht gefahrlos lesen oder schreiben."""


@dataclass(frozen=True)
class Content:
    """Ein Track oder Artist der Library oder eine Veröffentlichung, auf die sich ein Status bezieht."""

    content_type: str
    content_id: str  # Navidrome-ID des Tracks, Name des Artists oder MusicBrainz-ID
    name: str
    artist: str
    recommendation_id: str


def _track_id(track: Track) -> str:
    return "track:" + "\t".join(track.key)


def _artist_id(name: str) -> str:
    return "artist:" + name.strip().casefold()


def release_content(release_id: str, title: str, artist: str) -> Content:
    return Content("release", release_id, title, artist, f"release:{release_id}")


def marked_releases(state: dict) -> List[Content]:
    """Gemerkte Veröffentlichungen, auch wenn sie nicht mehr zu den neuen zählen."""
    return [release_content(key.partition(":")[2], item["name"], item["artist"])
            for key, item in state["recommendations"].items() if item["content_type"] == "release"]


class ContentIndex:
    """Findet Inhalte im Katalog, nach Angabe des Browsers oder nach Schlüssel.

    `releases`: Veröffentlichungen, die der Katalog nicht kennen kann."""

    def __init__(self, catalog: Catalog, releases: Iterable[Content] = ()):
        self._tracks: Dict[str, Track] = {t.id: t for t in catalog.tracks}
        self._by_key: Dict[str, Content] = {c.recommendation_id: c for c in releases}
        self.track_ids: Dict[str, List[str]] = {}
        for track in catalog.tracks:
            key = _track_id(track)
            self.track_ids.setdefault(key, []).append(track.id)
            self._by_key.setdefault(key, Content("track", track.id, track.title, track.primary_artist, key))
            for name in track.artists:
                key = _artist_id(name)
                self._by_key.setdefault(key, Content("artist", name, name, name, key))

    def resolve(self, content_type: str, content_id: str) -> Optional[Content]:
        if content_type == "artist":
            return self._by_key.get(_artist_id(content_id))
        if content_type == "release":
            return self._by_key.get(f"release:{content_id}")
        track = self._tracks.get(content_id)
        return self._by_key[_track_id(track)] if track else None

    def track(self, track_id: str) -> Optional[Track]:
        return self._tracks.get(track_id)

    def by_key(self, recommendation_id: str) -> Optional[Content]:
        return self._by_key.get(recommendation_id)


def _is_time(value: object) -> bool:
    try:
        return bool(datetime.fromisoformat(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False


def _valid_item(item: object) -> bool:
    return (isinstance(item, dict) and item.get("status") in STATUSES and item.get("content_type") in CONTENT_TYPES
            and isinstance(item.get("name"), str) and isinstance(item.get("artist"), str)
            and _is_time(item.get("updated_at")))


def _valid_event(event: object) -> bool:
    return (isinstance(event, dict) and event.get("event_type") in EVENTS
            and isinstance(event.get("recommendation_id"), str) and _is_time(event.get("timestamp")))


def _valid_daily(pick: object) -> bool:
    return (isinstance(pick, dict) and isinstance(pick.get("recommendation_id"), str)
            and isinstance(pick.get("entry"), dict) and _is_time(pick.get("date")))


class DiscoveryStateStore:
    """Liest und schreibt die Datei eines Nutzers. Schreiben läuft vollständig
    unter der Dateisperre, sonst gingen parallele Änderungen verloren."""

    def __init__(self, directory: Path, user_id: int):
        self._user_id = int(user_id)
        self.path = Path(directory) / f"{self._user_id}.json"

    def _empty(self) -> dict:
        return {"schema_version": SCHEMA_VERSION, "user_id": str(self._user_id),
                "recommendations": {}, "events": [], "daily": []}

    def _load(self) -> Tuple[dict, bool]:
        """(Zustand, beschädigt?). Unlesbare Teile entfallen, der Rest bleibt."""
        try:
            content = self.path.read_bytes()
        except FileNotFoundError:
            return self._empty(), False
        except OSError as err:
            raise DiscoveryStateError("Merkliste ist nicht lesbar") from err
        try:
            raw = json.loads(content.decode("utf-8"))
        except ValueError:  # auch ungültiges UTF-8
            return self._empty(), True
        if not isinstance(raw, dict):
            return self._empty(), True
        version = raw.get("schema_version")
        if isinstance(version, int) and version > SCHEMA_VERSION:
            raise DiscoveryStateError("Merkliste stammt aus einer neueren Version")
        items, events, daily = raw.get("recommendations"), raw.get("events"), raw.get("daily", [])
        damaged = version != SCHEMA_VERSION or not isinstance(items, dict)
        state = self._empty()
        if isinstance(items, dict):
            state["recommendations"] = {k: v for k, v in items.items() if _valid_item(v)}
            damaged |= len(state["recommendations"]) != len(items)
        for name, values, valid in (("events", events, _valid_event), ("daily", daily, _valid_daily)):
            if not isinstance(values, list):
                damaged = True
                continue
            state[name] = [v for v in values if valid(v)]
            damaged |= len(state[name]) != len(values)
        return state, damaged

    def read(self) -> Tuple[dict, bool]:
        """(Zustand, vollständig?). Wirft nie: Empfehlungen gibt es auch ohne Merkliste."""
        try:
            state, damaged = self._load()
        except DiscoveryStateError as err:
            _logger.error(f"❌ Discovery-Status von User {self._user_id}: {err}")
            return self._empty(), False
        if damaged:
            _logger.warning(f"⚠️ Discovery-Status von User {self._user_id} ist beschädigt")
        return state, not damaged

    def update(self, change: Callable[[dict], _T]) -> _T:
        """Wendet `change` auf den aktuellen Zustand an und speichert, falls er sich
        ändert. Eine beschädigte Datei wird vorher unverändert beiseitegelegt."""
        try:
            with cross_process_lock(self.path):
                state, damaged = self._load()
                before = json.dumps(state, sort_keys=True)
                result = change(state)
                if json.dumps(state, sort_keys=True) == before:
                    return result
                if damaged:
                    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                    backup = f"{self.path.name}.corrupt-{stamp}-{uuid.uuid4().hex[:6]}"
                    shutil.copy2(self.path, self.path.with_name(backup))
                state["events"] = _trim(state["events"])
                atomic_write_text(self.path, json.dumps(state, ensure_ascii=False, indent=1))
                return result
        except OSError as err:
            _logger.error(f"❌ Discovery-Status von User {self._user_id} nicht gespeichert: {type(err).__name__}")
            raise DiscoveryStateError("Merkliste konnte nicht gespeichert werden") from err


def _trim(events: List[dict]) -> List[dict]:
    """Älteste Ereignisse entfallen, Anzeigen und Entscheidungen getrennt begrenzt."""
    counts = Counter(e["event_type"] == "shown" for e in events)
    drop = {True: counts[True] - MAX_SHOWN_EVENTS, False: counts[False] - MAX_OTHER_EVENTS}
    kept = []
    for event in events:
        shown = event["event_type"] == "shown"
        if drop[shown] > 0:
            drop[shown] -= 1
        else:
            kept.append(event)
    return kept


def _add_event(state: dict, recommendation_id: str, event_type: str, now: datetime) -> None:
    state["events"].append({
        "event_id": uuid.uuid4().hex, "recommendation_id": recommendation_id,
        "event_type": event_type, "timestamp": now.isoformat(timespec="seconds"),
    })


def _set(state: dict, content: Content, status: str, now: datetime) -> None:
    state["recommendations"][content.recommendation_id] = {
        "status": status, "updated_at": now.isoformat(timespec="seconds"),
        "content_type": content.content_type, "content_id": content.content_id,
        "name": content.name, "artist": content.artist,
    }


def set_status(state: dict, content: Content, status: Optional[str], now: datetime) -> None:
    """`status=None` öffnet die Empfehlung wieder. Gleicher Status: keine Änderung."""
    current = state["recommendations"].get(content.recommendation_id)
    if (current["status"] if current else None) == status:
        return
    if status is None:
        del state["recommendations"][content.recommendation_id]
    else:
        _set(state, content, status, now)
    _add_event(state, content.recommendation_id, status or "reopened", now)


def record_events(state: dict, contents: Iterable[Content], event_type: str, now: datetime) -> int:
    """Hält fest, was heute angezeigt oder angesehen wurde. Liefert die Zahl neuer Ereignisse."""
    today = now.date().isoformat()
    known = {e["recommendation_id"] for e in state["events"]
             if e["event_type"] == event_type and e["timestamp"][:10] == today}
    added = 0
    for content in contents:
        if content.recommendation_id not in known:
            known.add(content.recommendation_id)
            _add_event(state, content.recommendation_id, event_type, now)
            added += 1
    return added


def record_playlist(state: dict, contents: Iterable[Content], now: datetime) -> int:
    """Vermerkt Empfehlungen, die der Nutzer in eine Playlist gespeichert hat.

    Tracks, die nie empfohlen wurden, gehören nicht hierher. Ein selbst
    gesetzter Status bleibt stehen: Eine Playlist aus 50 Titeln ist keine
    Aussage über jeden einzelnen."""
    seen = {e["recommendation_id"] for e in state["events"]} | set(state["recommendations"])
    added = 0
    for content in {c.recommendation_id: c for c in contents}.values():
        if content.recommendation_id not in seen:
            continue
        if content.recommendation_id not in state["recommendations"]:
            _set(state, content, "in_playlist", now)
        _add_event(state, content.recommendation_id, "in_playlist", now)
        added += 1
    return added


def dismissed(state: dict) -> Dismissed:
    """Was der Nutzer nicht mehr vorgeschlagen bekommen möchte."""
    artists, songs = set(), set()
    for key, item in state["recommendations"].items():
        if item["status"] != "not_interested" or item["content_type"] == "release":
            continue
        value = key.partition(":")[2]
        if item["content_type"] == "artist":
            artists.add(value)
        else:
            name = song_name(item["artist"], item["name"])
            songs.add(name.song if name else tuple(value.split("\t")))
    return Dismissed(frozenset(artists), frozenset(songs))


def pick_daily(state: dict, for_you: List[dict], index: ContentIndex, today: date) -> Optional[dict]:
    """Tagesvorschlag für den Banner: der beste Treffer aus "Für dich", der in den
    letzten zwei Wochen nicht dran war.

    Der Vorschlag wird samt Gründen festgehalten. So bleibt er den Tag über
    gleich, auch wenn der Track inzwischen lief oder der Zeitraum wechselt."""
    refused = {key for key, item in state["recommendations"].items() if item["status"] == "not_interested"}

    def usable(key: str) -> bool:
        content = index.by_key(key)
        return content is not None and key not in refused and _artist_id(content.artist) not in refused

    now = today.isoformat()
    for pick in state["daily"]:
        if pick["date"] == now and usable(pick["recommendation_id"]):
            return {**pick["entry"], "id": index.by_key(pick["recommendation_id"]).content_id}

    since = (today - timedelta(days=DAILY_PAUSE_DAYS)).isoformat()
    recent = [p for p in state["daily"] if since < p["date"] < now]
    last = {p["recommendation_id"]: p["date"] for p in recent}
    choices = [(entry, content.recommendation_id) for entry in for_you
               if (content := index.resolve("track", entry["id"])) and usable(content.recommendation_id)]
    if not choices:
        return None
    # min() nimmt den ersten Kleinsten: noch nicht gezeigte in Empfehlungsreihenfolge,
    # sind alle schon gezeigt, den am längsten zurückliegenden.
    entry, key = min(choices, key=lambda c: last.get(c[1], ""))
    state["daily"] = [*recent, {"date": now, "recommendation_id": key, "entry": entry}]
    return entry
