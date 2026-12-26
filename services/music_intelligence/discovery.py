# services/music_intelligence/discovery.py
# -*- coding: utf-8 -*-
"""
Nachvollziehbare Empfehlungen aus lokalen Daten - ohne externe API.

Reine Funktionen auf dem Katalog und den Play-Zahlen. Jede Empfehlung trägt
ihre Belege (`reasons`); nichts wird über einen Artist behauptet, was nicht in
der Library, im Genre-Mapping oder im Verlauf steht.

Ähnlichkeit zweier Artists = gemeinsame Genres (seltene zählen mehr, "Hip Hop"
bei fast allen kaum), Nähe des mittleren Tempos und gemeinsame Tracks. Genres,
die sehr viele Artists haben, stellen für sich allein keine Ähnlichkeit her.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from statistics import median
from typing import Dict, FrozenSet, List, Optional, Sequence, Tuple

from services.music_intelligence.catalog import Catalog, Track, link_history
from services.music_intelligence.play_matching import LinkedHistory, song_name

# Ab so vielen eigenen Tracks gilt ein Artist als "schon in der Library".
ESTABLISHED_TRACKS = 3
FAVORITE_COUNT = 10
# "Früher oft gehört, lange nicht mehr": Mindest-Plays und Abstand in Tagen.
LONG_UNPLAYED_DAYS = 30
# Wählbare Zeiträume in Tagen.
PERIODS = (7, 30, 90)
LONG_UNPLAYED_TRACK_PLAYS = 5
LONG_UNPLAYED_ARTIST_PLAYS = 10

_GENRE_WEIGHT, _BPM_WEIGHT, _COLLAB_WEIGHT = 0.7, 0.15, 0.15
_BPM_SPREAD = 40.0
_MIN_GENRE_OVERLAP = 0.15
# Mehr als jeder dritte Artist hat das Genre: Es unterscheidet nichts. In einer
# kleinen Library sagt die Häufigkeit dagegen noch nichts aus.
_BROAD_SHARE, _BROAD_MIN_ARTISTS = 1 / 3, 10
# So viele Artists lassen sich gemeinsam als Ausgangspunkt wählen.
MAX_GROUP = 5


@dataclass(frozen=True)
class Dismissed:
    """Vom Nutzer abgelehnt: Artists samt ihrer Tracks und einzelne Stücke in jeder Version."""

    artists: FrozenSet[str] = frozenset()
    songs: FrozenSet[Tuple[str, str]] = frozenset()

    def artist(self, name: str) -> bool:
        return name.casefold() in self.artists

    def track(self, track: Track) -> bool:
        name = song_name(track.primary_artist, track.title)
        return self.artist(track.primary_artist) or (name.song if name else track.key) in self.songs


NOTHING_DISMISSED = Dismissed()


@dataclass
class ArtistProfile:
    name: str
    own_tracks: List[Track] = field(default_factory=list)
    all_tracks: List[Track] = field(default_factory=list)
    genres: Tuple[str, ...] = ()
    genre_source: str = "tracks"  # "mapping" (artist_genre.yaml) oder "tracks"
    description: str = ""
    bpm: Optional[int] = None
    plays: int = 0
    collaborators: Counter = field(default_factory=Counter)


def build_profiles(catalog: Catalog, plays: Counter) -> Dict[str, ArtistProfile]:
    """Ein Profil je Artist (Schlüssel casefold), auch für reine Mitwirkende."""
    profiles: Dict[str, ArtistProfile] = {}
    for track in catalog.tracks:
        names = {a.casefold(): a for a in track.artists}
        primary = track.primary_artist.casefold()
        for key, name in names.items():
            profile = profiles.setdefault(key, ArtistProfile(name=name))
            profile.all_tracks.append(track)
            profile.plays += plays[track.key]
            if key == primary:
                profile.own_tracks.append(track)
            profile.collaborators.update(other for other in names if other != key)

    for key, profile in profiles.items():
        mapped = catalog.artist_genres.get(key)
        if mapped and mapped.all:
            profile.genres, profile.genre_source = mapped.all, "mapping"
            profile.description = mapped.description
        else:
            counts = Counter(g for t in profile.all_tracks for g in t.genres)
            profile.genres = tuple(g for g, _ in counts.most_common(5))
        tempos = [t.bpm for t in (profile.own_tracks or profile.all_tracks) if t.bpm]
        profile.bpm = round(median(tempos)) if tempos else None
    return profiles


def genre_weights(profiles: Dict[str, ArtistProfile]) -> Dict[str, float]:
    frequency = Counter(g for p in profiles.values() if p.own_tracks for g in set(p.genres))
    total = sum(1 for p in profiles.values() if p.own_tracks)
    return {g: math.log((total + 1) / count) for g, count in frequency.items()}


def broad_genres(profiles: Dict[str, ArtistProfile]) -> FrozenSet[str]:
    """Genres, die so verbreitet sind, dass sie allein nichts verbinden ("Hip Hop")."""
    own = [p for p in profiles.values() if p.own_tracks]
    if len(own) < _BROAD_MIN_ARTISTS:
        return frozenset()
    frequency = Counter(g for p in own for g in set(p.genres))
    return frozenset(g for g, count in frequency.items() if count > len(own) * _BROAD_SHARE)


def similarity(
    a: ArtistProfile, b: ArtistProfile, weights: Dict[str, float], broad: FrozenSet[str] = frozenset(),
) -> Tuple[float, List[str]]:
    """(Wert 0..1, Begründungen). 0, wenn weder Genres noch Tracks verbinden oder
    nur Genres aus `broad` übereinstimmen."""
    shared = set(a.genres) & set(b.genres)
    union = set(a.genres) | set(b.genres)
    default = max(weights.values(), default=1.0)
    union_weight = sum(weights.get(g, default) for g in union)
    overlap = sum(weights.get(g, default) for g in shared) / union_weight if union_weight else 0.0
    together = a.collaborators[b.name.casefold()]
    if not together and (overlap < _MIN_GENRE_OVERLAP or shared <= broad):
        return 0.0, []

    reasons = []
    if shared:
        ranked = sorted(shared, key=lambda g: (-weights.get(g, default), g))
        reasons.append("Gemeinsame Genres: " + ", ".join(ranked[:4]))
    score = _GENRE_WEIGHT * overlap
    if a.bpm and b.bpm:
        closeness = max(0.0, 1 - abs(a.bpm - b.bpm) / _BPM_SPREAD)
        score += _BPM_WEIGHT * closeness
        if closeness >= 0.75:
            reasons.append(f"Ähnliches Tempo ({b.bpm} zu {a.bpm} BPM im Mittel)")
    if together:
        score += _COLLAB_WEIGHT
        label = "gemeinsamer Track" if together == 1 else "gemeinsame Tracks"
        reasons.append(f"{together} {label} mit {a.name}")
    return score, reasons


def _artist_entry(profile: ArtistProfile, score: float, reasons: List[str]) -> dict:
    return {
        "name": profile.name,
        "score": round(score, 3),
        "reasons": reasons,
        "own_tracks": len(profile.own_tracks),
        "appearances": len(profile.all_tracks),
        "plays": profile.plays,
        "genres": list(profile.genres),
        "genre_source": profile.genre_source,
        "bpm": profile.bpm,
    }


def similar_artists(
    profiles: Dict[str, ArtistProfile], name: str, limit: int = 10, *, dismissed: Dismissed = NOTHING_DISMISSED,
) -> List[dict]:
    """Ähnliche Artists mit eigenen Tracks in der Library."""
    base = profiles.get(name.casefold())
    if base is None:
        return []
    weights, broad = genre_weights(profiles), broad_genres(profiles)
    scored = []
    for key, profile in profiles.items():
        if key == name.casefold() or not profile.own_tracks or dismissed.artist(profile.name):
            continue
        score, reasons = similarity(base, profile, weights, broad)
        if score > 0:
            entry = _artist_entry(profile, score, reasons)
            entry["shared_genres"] = len(set(base.genres) & set(profile.genres))
            scored.append(entry)
    scored.sort(key=lambda e: (-e["score"], e["name"].casefold()))
    return scored[:limit]


def similar_to_group(
    profiles: Dict[str, ArtistProfile], names: Sequence[str], limit: int = 10, *,
    dismissed: Dismissed = NOTHING_DISMISSED,
) -> List[dict]:
    """Artists, die zu mehreren gewählten zugleich passen.

    Ein Treffer muss zu mindestens zweien passen, sonst wäre er nur ein Vorschlag
    zu einem einzelnen. Der Wert ist das Mittel über alle gewählten."""
    chosen = {n.casefold(): profiles[n.casefold()] for n in names if n.casefold() in profiles}
    weights, broad = genre_weights(profiles), broad_genres(profiles)
    default = max(weights.values(), default=1.0)
    scored = []
    for key, profile in profiles.items():
        if key in chosen or not profile.own_tracks or dismissed.artist(profile.name):
            continue
        rated = [(base, similarity(base, profile, weights, broad)[0]) for base in chosen.values()]
        matches = [base for base, value in rated if value > 0]
        if len(matches) < 2:
            continue
        reasons = [f"Passt zu {len(matches)} von {len(chosen)} gewählten Künstlern"]
        for base in matches:
            shared = sorted(set(base.genres) & set(profile.genres), key=lambda g: (-weights.get(g, default), g))
            together = base.collaborators[key]
            links = [", ".join(shared[:3])] if shared else []
            if together:
                links.append("1 gemeinsamer Track" if together == 1 else f"{together} gemeinsame Tracks")
            reasons.append(f"Mit {base.name}: {'; '.join(links)}")
        entry = _artist_entry(profile, sum(value for _, value in rated) / len(chosen), reasons)
        entry["matched_artists"] = len(matches)
        scored.append(entry)
    scored.sort(key=lambda e: (-e["score"], e["name"].casefold()))
    return scored[:limit]


def favorite_artists(profiles: Dict[str, ArtistProfile], limit: int = FAVORITE_COUNT) -> List[ArtistProfile]:
    heard = [p for p in profiles.values() if p.own_tracks and p.plays > 0]
    return sorted(heard, key=lambda p: (-p.plays, p.name.casefold()))[:limit]


def recommend_new_artists(
    profiles: Dict[str, ArtistProfile], plays: Counter, limit: int = 20, *, dismissed: Dismissed = NOTHING_DISMISSED,
) -> List[dict]:
    """Artists, die nur als Mitwirkende vorkommen oder kaum eigene Tracks haben."""
    favorites = {p.name.casefold() for p in favorite_artists(profiles)}
    result = []
    for key, profile in profiles.items():
        if len(profile.own_tracks) >= ESTABLISHED_TRACKS or dismissed.artist(profile.name):
            continue
        guest = [t for t in profile.all_tracks if t.primary_artist.casefold() != key]
        heard = sum(plays[t.key] for t in guest)
        hosts = Counter(t.primary_artist for t in guest)
        with_favorites = [h for h in hosts if h.casefold() in favorites]
        # Ein einzelner, nie gehörter Gastauftritt ist kein Signal.
        if not guest or (len(guest) < 2 and heard == 0):
            continue
        score = sum(1 + math.log1p(plays[t.key]) for t in guest) + 2 * len(with_favorites)
        example = max(guest, key=lambda t: plays[t.key])
        label = "Track" if len(guest) == 1 else "Tracks"
        reasons = [f"Auf {len(guest)} {label} deiner Library dabei, z. B. „{example.title}“ "
                   f"von {example.primary_artist}"]
        if with_favorites:
            reasons.append("Gast auf Tracks deiner meistgehörten Artists: " + ", ".join(sorted(with_favorites)[:4]))
        if heard:
            reasons.append(f"Du hast diese Tracks {heard}-mal gehört")
        entry = _artist_entry(profile, score, reasons)
        if profile.genre_source == "tracks":
            entry["genre_source"] = "shared_tracks"
        entry["sample_tracks"] = [
            f"{t.primary_artist} – {t.title}"
            for t in sorted(guest, key=lambda t: -plays[t.key])[:3]
        ]
        result.append(entry)
    result.sort(key=lambda e: (-e["score"], e["name"].casefold()))
    return result[:limit]


def rediscover_artists(
    profiles: Dict[str, ArtistProfile], plays: Counter, limit: int = 12, *, dismissed: Dismissed = NOTHING_DISMISSED,
) -> List[dict]:
    """Artists aus der Library, die zu den Favoriten passen, aber kaum gehört sind."""
    favorites = favorite_artists(profiles)
    if not favorites:
        return []
    favorite_keys = {p.name.casefold() for p in favorites}
    weights, broad = genre_weights(profiles), broad_genres(profiles)
    result = []
    for key, profile in profiles.items():
        if key in favorite_keys or len(profile.own_tracks) < ESTABLISHED_TRACKS or dismissed.artist(profile.name):
            continue
        unheard = [t for t in profile.own_tracks if not plays[t.key]]
        share = len(unheard) / len(profile.own_tracks)
        if share < 0.5:
            continue
        matches = [(similarity(fav, profile, weights, broad), fav) for fav in favorites]
        (score, reasons), closest = max(matches, key=lambda m: m[0][0])
        if score <= 0:
            continue
        entry = _artist_entry(profile, score * share, [
            f"Passt zu {closest.name} (einer deiner meistgehörten Artists)",
            *reasons,
            f"{len(unheard)} von {len(profile.own_tracks)} Tracks noch nicht gehört",
        ])
        entry["unheard_tracks"] = len(unheard)
        entry["sample_tracks"] = [f"{profile.name} – {t.title}" for t in unheard[:3]]
        result.append(entry)
    result.sort(key=lambda e: (-e["score"], e["name"].casefold()))
    return result[:limit]


def period(history: Sequence[Tuple[datetime, dict]], days: int) -> Tuple[Optional[datetime], Optional[datetime]]:
    """(Beginn, Ende) der letzten `days` Tage bis zum letzten aufgezeichneten Play.

    Nicht bis heute: Fällt die Aufzeichnung aus, wären sonst alle Zeiträume leer
    und alles gälte als vergessen."""
    if not history:
        return None, None
    end = max(when for when, _ in history)
    return end - timedelta(days=days), end


def long_unplayed(
    catalog: Catalog,
    history: Sequence[Tuple[datetime, dict]],
    limit: int = 20,
    *,
    days: int = LONG_UNPLAYED_DAYS,
    linked: Optional[LinkedHistory] = None,
    dismissed: Dismissed = NOTHING_DISMISSED,
) -> List[dict]:
    """Artists und Tracks der Library, die früher oft liefen und seither nicht mehr.

    Zählt nur datierte Plays aus dem Verlauf; Navidromes Zähler kennt kein
    Datum je Play. `days` ist der Abstand zum letzten aufgezeichneten Play.
    """
    limit_date, _ = period(history, days)
    if limit_date is None:
        return []
    in_library = {}
    for track in catalog.tracks:
        in_library.setdefault(track.key, track)

    counts: Counter = Counter()
    last: Dict[tuple, datetime] = {}
    names: Dict[str, str] = {}
    for when, track in (linked or link_history(catalog, history)).plays:
        artist = track.primary_artist.casefold()
        names.setdefault(artist, track.primary_artist)
        for key in (("artist", artist), ("track", track.key)):
            counts[key] += 1
            last[key] = max(when, last.get(key, when))

    def forgotten(kind: str, minimum: int) -> list:
        found = [k for k, n in counts.items() if k[0] == kind and n >= minimum and last[k] < limit_date]
        return sorted(found, key=lambda k: (-counts[k], str(k[1])))

    artists = forgotten("artist", LONG_UNPLAYED_ARTIST_PLAYS)
    listed = {key for _, key in artists} | dismissed.artists
    artists = [item for item in artists if item[1] not in dismissed.artists]
    result = []
    for item in artists + forgotten("track", LONG_UNPLAYED_TRACK_PLAYS):
        kind, key = item
        track = in_library[key] if kind == "track" else None
        artist = track.primary_artist if track else names[key]
        # Tracks eines bereits genannten Artists wären eine Wiederholung.
        if track and (artist.casefold() in listed or dismissed.track(track)):
            continue
        result.append({
            "kind": kind,
            "name": track.title if track else artist,
            "artist": artist,
            "cover_id": track.id if track else None,
            "bpm": track.bpm if track else None,
            "plays": counts[item],
            "last_played": last[item].date().isoformat(),
        })
    return result[:limit]


def discover(
    catalog: Catalog,
    plays: Counter,
    history: Sequence[Tuple[datetime, dict]] = (),
    *,
    days: int = LONG_UNPLAYED_DAYS,
    linked: Optional[LinkedHistory] = None,
    dismissed: Dismissed = NOTHING_DISMISSED,
) -> dict:
    profiles = build_profiles(catalog, plays)
    return {
        "favorites": [_artist_entry(p, 0.0, []) for p in favorite_artists(profiles)],
        "new_artists": recommend_new_artists(profiles, plays, dismissed=dismissed),
        "rediscover": rediscover_artists(profiles, plays, dismissed=dismissed),
        "long_unplayed": long_unplayed(catalog, history, days=days, linked=linked, dismissed=dismissed),
        "artists": sorted((p.name for p in profiles.values() if p.own_tracks), key=str.casefold),
    }
