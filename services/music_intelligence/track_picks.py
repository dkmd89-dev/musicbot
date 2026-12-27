# services/music_intelligence/track_picks.py
# -*- coding: utf-8 -*-
"""
Track-Empfehlungen aus der eigenen Library: "Für dich", "Noch nicht gehört" und
ähnliche Tracks zu einem bestimmten Track.

Baut auf den Künstlerprofilen und der Ähnlichkeit aus discovery.py auf. Der
Geschmack kommt aus den Plays eines Zeitraums, dazu Herzen und Bewertungen.
Jeder Grund nennt ein Signal, das in die Reihenfolge eingeht, mit der Zahl aus
den Daten.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from statistics import median
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

from services.music_intelligence.catalog import Catalog, Track
from services.music_intelligence.discovery import (
    NOTHING_DISMISSED, ArtistProfile, Dismissed, broad_genres, build_profiles, favorite_artists, genre_weights,
    similarity,
)
from services.music_intelligence.play_matching import HeardSongs, LinkedHistory, song_name

FOR_YOU_LIMIT, FOR_YOU_PER_ARTIST = 18, 2
UNHEARD_LIMIT, UNHEARD_PER_ARTIST = 18, 2
SIMILAR_LIMIT, SIMILAR_PER_ARTIST = 12, 2
SIMILAR_MIN_SECONDS = 45
GENRE_LIMIT = 7

_ARTIST_WEIGHT, _GENRE_WEIGHT, _LIKED_WEIGHT, _BPM_WEIGHT = 0.45, 0.25, 0.2, 0.1
# Ähnlich zu einem gern gehörten Artist zählt weniger als der Artist selbst.
_SIMILAR_FACTOR = 0.7
_LIKED_FULL = 5          # ab so vielen Herzen/guten Bewertungen zählt der Artist voll
_GOOD_RATING, _BAD_RATING = 4, 2
_BPM_SPREAD, _BPM_CLOSE = 40.0, 5
# Ähnliche Tracks: Einzelne Stücke unterscheiden sich im Tempo stärker als Artists im Mittel.
_SIMILAR_GENRE, _SIMILAR_BPM, _SIMILAR_ARTIST = 0.6, 0.25, 0.15
_SIMILAR_BPM_SPREAD = 20.0
# Genres, die mehr als jeder dritte Artist hat ("Hip Hop"), unterscheiden nichts.
_BROAD_GENRE_WEIGHT = math.log(3)
# Anteil an den Plays des Zeitraums, ab dem ein Genre zum Geschmack zählt.
_MIN_GENRE_SHARE = 0.1


def is_liked(track: Track) -> bool:
    return track.starred or track.rating >= _GOOD_RATING


def song_of(track: Track) -> Tuple[str, str]:
    """Schlüssel des Stücks, für alle Versionen gleich."""
    name = song_name(track.primary_artist, track.title)
    return name.song if name else track.key


def is_refused(track: Track, dismissed: Dismissed, use_likes: bool) -> bool:
    """Vom Nutzer abgelehnt oder schlecht bewertet."""
    return dismissed.track(track) or (use_likes and 0 < track.rating <= _BAD_RATING)


def is_short(track: Track) -> bool:
    """Skit, Interlude oder Hörprobe. Eine unbekannte Länge (0) zählt nicht als kurz."""
    return 0 < track.duration < SIMILAR_MIN_SECONDS


@dataclass
class _ArtistSignal:
    score: float = 0.0
    reasons: List[str] = field(default_factory=list)


class Taste:
    """Was im Zeitraum lief, als Vergleichsgrundlage für einzelne Tracks."""

    def __init__(self, catalog: Catalog, recent: Counter, days: int, *, use_likes: bool):
        self._days = days
        self._use_likes = use_likes
        self._profiles = build_profiles(catalog, recent)
        self._weights, self._broad = genre_weights(self._profiles), broad_genres(self._profiles)
        self._favorites = favorite_artists(self._profiles)
        self._most_plays = max((p.plays for p in self._favorites), default=0)
        self._liked = Counter(t.primary_artist.casefold() for t in catalog.tracks if use_likes and is_liked(t))
        self._signals: Dict[str, _ArtistSignal] = {}

        total = sum(recent[t.key] for t in catalog.tracks) or 1
        genres: Counter = Counter()
        tempos: List[int] = []
        for track in catalog.tracks:
            for genre in set(track.genres):
                genres[genre] += recent[track.key]
            if track.bpm:
                tempos.extend([track.bpm] * recent[track.key])
        self._genre_share = {
            g: n / total for g, n in genres.items()
            if n / total >= _MIN_GENRE_SHARE and self._weights.get(g, 0.0) >= _BROAD_GENRE_WEIGHT
        }
        self._bpm: Optional[int] = round(median(tempos)) if tempos else None

    def _artist(self, name: str) -> _ArtistSignal:
        if name not in self._signals:
            self._signals[name] = self._rate_artist(name, self._profiles[name.casefold()])
        return self._signals[name]

    def _rate_artist(self, name: str, profile: ArtistProfile) -> _ArtistSignal:
        own = math.log1p(profile.plays) / math.log1p(self._most_plays) if self._most_plays else 0.0
        near, closest = 0.0, None
        for favorite in self._favorites:
            if favorite is not profile:
                value = similarity(favorite, profile, self._weights, self._broad)[0] * _SIMILAR_FACTOR
                if value > near:
                    near, closest = value, favorite
        if own >= near:
            if not own:
                return _ArtistSignal()
            plays = "1 Play" if profile.plays == 1 else f"{profile.plays} Plays"
            return _ArtistSignal(own, [f"{name}: {plays} in den letzten {self._days} Tagen"])
        shared = sorted(set(closest.genres) & set(profile.genres), key=lambda g: (-self._weights.get(g, 0.0), g))
        detail = f" ({', '.join(shared[:3])})" if shared else ""
        return _ArtistSignal(near, [f"{name} ist ähnlich wie {closest.name}{detail}"])

    def matching_genres(self, track: Track) -> List[str]:
        """Genres des Tracks, die im Zeitraum oft liefen; prägende zuerst."""
        return sorted((g for g in set(track.genres) if g in self._genre_share),
                      key=lambda g: (-self._genre_share[g] * self._weights[g], g))

    def genres(self) -> List[str]:
        """Prägende Genres des Zeitraums, die stärksten zuerst."""
        return sorted(self._genre_share, key=lambda g: (-self._genre_share[g] * self._weights[g], g))

    def rate(self, track: Track) -> Tuple[float, List[str]]:
        """(Wert, Gründe); 0 ohne Bezug zum Artist und ohne Herz oder Bewertung."""
        artist = self._artist(track.primary_artist)
        liked = self._liked[track.primary_artist.casefold()]
        if not artist.score and not liked:
            return 0.0, []
        score, reasons = _ARTIST_WEIGHT * artist.score, list(artist.reasons)

        if self._use_likes and is_liked(track):
            score += _LIKED_WEIGHT
            reasons.append("Von dir mit Herz markiert" if track.starred else f"Von dir mit {track.rating} Sternen bewertet")
        elif liked:
            score += _LIKED_WEIGHT * min(1.0, liked / _LIKED_FULL)
            label = "Track" if liked == 1 else "Tracks"
            reasons.append(f"{liked} {label} von {track.primary_artist} mit Herz oder guter Bewertung")

        shared = self.matching_genres(track)
        if shared:
            score += _GENRE_WEIGHT * sum(self._genre_share[g] for g in shared) / len(shared)
            label = "Genre, das" if len(shared) == 1 else "Genres, die"
            reasons.append(f"{len(shared)} {label} du gerade hörst: {', '.join(shared[:3])}")

        if track.bpm and self._bpm:
            distance = abs(track.bpm - self._bpm)
            score += _BPM_WEIGHT * max(0.0, 1 - distance / _BPM_SPREAD)
            if distance <= _BPM_CLOSE:
                reasons.append(f"Ähnliches Tempo wie zuletzt gehört ({track.bpm} zu {self._bpm} BPM im Mittel)")
        return score, reasons


def describe(track: Track, plays: int, last: Optional[datetime], reasons: List[str]) -> dict:
    """Angaben für die Oberfläche; an die Gründe kommt, wie oft der Track lief."""
    if not plays:
        state = "Noch nie abgespielt"
    elif last:
        state = f"{plays}-mal gehört, zuletzt am {last.day}.{last.month}.{last.year}"
    else:
        state = f"{plays}-mal gehört"
    return {
        "id": track.id, "title": track.title, "artist": track.primary_artist, "year": track.year,
        "bpm": track.bpm, "genres": list(track.genres), "plays": plays, "reasons": [*reasons, state],
        "album": track.album, "duration": track.duration, "starred": track.starred,
    }


def _pick(ranked: Sequence[tuple], limit: int, per_artist: int, taken: set) -> List[tuple]:
    """Beste Treffer; jedes Stück höchstens einmal, je Artist begrenzt."""
    chosen: List[tuple] = []
    artists: Counter = Counter()
    for item in ranked:
        track = item[1]
        song = song_of(track)
        artist = track.primary_artist.casefold()
        if song in taken or artists[artist] >= per_artist:
            continue
        taken.add(song)
        artists[artist] += 1
        chosen.append(item)
        if len(chosen) == limit:
            break
    return chosen


def last_plays(linked: LinkedHistory) -> Dict[tuple, datetime]:
    """Letzte Wiedergabe je `Track.key`."""
    return {t.key: when for when, t in linked.plays}


def recommend_tracks(
    catalog: Catalog,
    plays: Counter,
    linked: LinkedHistory,
    since: Optional[datetime],
    days: int,
    *,
    use_likes: bool = False,
    dismissed: Dismissed = NOTHING_DISMISSED,
) -> dict:
    """`since`: Beginn des Zeitraums, None ohne datierte Plays (dann keine
    Vorschläge). `dismissed`: vom Nutzer abgelehnt, erscheint in keiner Reihe."""
    recent = Counter(t.key for when, t in linked.plays if since and when >= since)
    unique: Dict[tuple, Track] = {}
    for track in catalog.tracks:
        unique.setdefault(track.key, track)
    heard = HeardSongs([t for t in unique.values() if plays[t.key]], linked.missing)
    unheard = {key for key, t in unique.items() if not plays[key] and not heard.includes(t)}
    result = {"for_you": [], "unheard": [], "unheard_total": len(unheard), "genres": []}
    if not recent:
        return result

    taste = Taste(catalog, recent, days, use_likes=use_likes)
    # Gezählt wie der Filter "höchstens 0 Plays" der Playlists, zu denen die Genres führen.
    never = Counter(g for key, t in unique.items() if not plays[key] for g in set(t.genres))
    result["genres"] = [{"name": g, "count": never[g]} for g in taste.genres() if never[g]][:GENRE_LIMIT]
    last = last_plays(linked)
    rated = []
    for key, track in unique.items():
        if recent[key] or (not plays[key] and key not in unheard):
            continue
        if is_refused(track, dismissed, use_likes):
            continue
        score, reasons = taste.rate(track)
        if score > 0:
            rated.append((score, track, reasons))
    rated.sort(key=lambda r: (-r[0], r[1].key))

    taken: set = set()
    for_you = _pick(rated, FOR_YOU_LIMIT, FOR_YOU_PER_ARTIST, taken)
    more = _pick([r for r in rated if r[1].key in unheard], UNHEARD_LIMIT, UNHEARD_PER_ARTIST, taken)
    for name, chosen in (("for_you", for_you), ("unheard", more)):
        result[name] = [
            {**describe(t, plays[t.key], last.get(t.key), reasons), "matching_genres": len(taste.matching_genres(t))}
            for _, t, reasons in chosen
        ]
    return result


class RankedTrack(NamedTuple):
    score: float
    track: Track
    reasons: List[str]
    shared_genres: int


def rank_similar(
    catalog: Catalog,
    plays: Counter,
    base: Track,
    *,
    use_likes: bool = False,
    dismissed: Dismissed = NOTHING_DISMISSED,
) -> List[RankedTrack]:
    """Alle Tracks mit Bezug zu `base`, die ähnlichsten zuerst. Enthält auch `base`
    selbst und mehrere Versionen eines Stücks, die Auswahl trifft der Aufrufer.
    Sehr kurze Stücke fehlen.

    Voraussetzung ist ein gemeinsames Genre, das nicht fast alle haben, oder eine
    Verbindung über den Artist. Tempo allein macht zwei Tracks nicht ähnlich."""
    profiles = build_profiles(catalog, plays)
    weights, broad = genre_weights(profiles), broad_genres(profiles)
    default = max(weights.values(), default=1.0)
    artist = base.primary_artist
    genres = set(base.genres)
    near = {
        key: 1.0 if key == artist.casefold() else similarity(profiles[artist.casefold()], profile, weights, broad)[0]
        for key, profile in profiles.items() if profile.own_tracks
    } if artist else {}

    def weight(names) -> float:
        return sum(weights.get(g, default) for g in names)

    rated = []
    for track in catalog.tracks:
        if is_refused(track, dismissed, use_likes) or (track is not base and is_short(track)):
            continue
        shared = genres & set(track.genres)
        same_artist = track.primary_artist.casefold() == artist.casefold()
        guests = {a.casefold() for a in base.artists} & {a.casefold() for a in track.artists}
        if shared <= broad and not guests:
            continue
        closeness = near.get(track.primary_artist.casefold(), 0.0)
        reasons = []
        score = _SIMILAR_ARTIST * closeness
        if shared:
            score += _SIMILAR_GENRE * weight(shared) / (weight(genres | set(track.genres)) or 1.0)
            ranked = sorted(shared, key=lambda g: (-weights.get(g, default), g))
            label = "gemeinsames Genre" if len(shared) == 1 else "gemeinsame Genres"
            reasons.append(f"{len(shared)} {label}: {', '.join(ranked[:4])}")
        if track.bpm and base.bpm:
            distance = abs(track.bpm - base.bpm)
            score += _SIMILAR_BPM * max(0.0, 1 - distance / _SIMILAR_BPM_SPREAD)
            if distance <= _BPM_CLOSE:
                reasons.append(f"Ähnliches Tempo ({track.bpm} zu {base.bpm} BPM)")
        if same_artist:
            reasons.append(f"Ebenfalls von {artist}")
        elif closeness:
            reasons.append(f"{track.primary_artist} ist ähnlich wie {artist}")
        rated.append(RankedTrack(score, track, reasons, len(shared)))
    return sorted(rated, key=lambda r: (-r.score, r.track.key))


def similar_tracks(
    catalog: Catalog,
    plays: Counter,
    linked: LinkedHistory,
    track_id: str,
    limit: int = SIMILAR_LIMIT,
    *,
    use_likes: bool = False,
    dismissed: Dismissed = NOTHING_DISMISSED,
) -> Optional[dict]:
    """{"track", "tracks"}: der Track selbst und ähnliche; None, wenn er fehlt."""
    base = next((t for t in catalog.tracks if t.id == track_id), None)
    if base is None:
        return None
    ranked = rank_similar(catalog, plays, base, use_likes=use_likes, dismissed=dismissed)
    last = last_plays(linked)
    chosen = _pick(ranked, limit, SIMILAR_PER_ARTIST, {song_of(base)})
    return {
        "track": describe(base, plays[base.key], last.get(base.key), []),
        "tracks": [{**describe(t, plays[t.key], last.get(t.key), reasons), "shared_genres": count}
                   for _, t, reasons, count in chosen],
    }
