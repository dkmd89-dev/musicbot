# control_center/schemas/statistics.py
# -*- coding: utf-8 -*-
"""
Response-Schema für GET /api/v1/statistics/me.

Dünnes Mapping über services/statistik/statistics_calculator.py::
StatisticsCalculator.generate_stats() hinweg — reduziert bewusst auf
total_plays/top_artists/top_songs für die erste Dashboard-Ansicht (die
detaillierteren Varianten top_songs_detailed/top_artists_split dienen
anderen, hier nicht benötigten Darstellungszwecken, siehe dortiger
Docstring). `period_start`/`period_end` sind im Quell-Dict echte
datetime-Objekte — hier explizit auf ISO-Strings gemappt statt sich auf
Pydantics automatische datetime-Serialisierung zu verlassen (konsistent
zum expliziten Mapping-Stil in schemas/health.py).

`has_data=False` bildet generate_stats() == None ab (Quell-Funktion:
"kein Verlauf für diesen Navidrome-Nutzer existiert überhaupt" — ein
legitimer Empty-State, kein Fehler, siehe Master-Prompt Regel 45).

GenreStatsResponse/MusicDnaResponse (Nachtrag) mappen analog über
generate_genre_stats()/generate_music_dna() — beide All-Time (kein
Kalenderzeitraum, anders als generate_stats()), daher kein `period`-Feld.
`has_data=False` bildet dort ebenfalls "keinerlei Verlaufsdaten" ab; ein
bereits vorhandener Verlauf ohne (auswertbare) Genre-Angaben liefert
stattdessen `has_data=True` mit leeren Listen (identische Quell-Semantik,
siehe StatisticsCalculator.generate_genre_stats()-Docstring).
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class TopEntry(BaseModel):
    label: str
    count: int


class ActivityBucket(BaseModel):
    """Ein Tag (week/month) oder Monat (year); None = liegt in der Zukunft."""

    label: str
    plays: Optional[int] = None
    listening_seconds: Optional[int] = None
    # Für so viele Plays ist die Dauer bekannt; nur sie zählen zur Hörzeit.
    plays_with_duration: Optional[int] = None


class StatisticsResponse(BaseModel):
    has_data: bool
    navidrome_username: str
    period: Optional[str] = None
    period_start: Optional[str] = None
    period_end: Optional[str] = None
    total_plays: Optional[int] = None
    top_artists: list[TopEntry] = []
    top_songs: list[TopEntry] = []
    # Kombinierte Angaben ("A • B") sind hier auf die einzelnen Artists verteilt.
    top_artists_split: list[TopEntry] = []
    activity: list[ActivityBucket] = []


def stats_to_response(navidrome_username: str, stats: Optional[dict]) -> StatisticsResponse:
    """Reines Mapping, keine Fachlogik — identisches Prinzip wie
    schemas/health.py::report_to_health_response()."""
    if stats is None:
        return StatisticsResponse(has_data=False, navidrome_username=navidrome_username)

    period_start = stats.get("period_start")
    period_end = stats.get("period_end")
    return StatisticsResponse(
        has_data=True,
        navidrome_username=navidrome_username,
        period=stats.get("period"),
        period_start=period_start.isoformat() if period_start else None,
        period_end=period_end.isoformat() if period_end else None,
        total_plays=stats.get("total_plays"),
        top_artists=[
            TopEntry(label=label, count=count)
            for label, count in stats.get("top_artists", [])
        ],
        top_songs=[
            TopEntry(label=label, count=count)
            for label, count in stats.get("top_songs", [])
        ],
        top_artists_split=[
            TopEntry(label=label, count=count)
            for label, count in stats.get("top_artists_split", [])
        ],
        activity=[ActivityBucket(**bucket) for bucket in stats.get("activity", [])],
    )


class GenreStatsResponse(BaseModel):
    has_data: bool
    navidrome_username: str
    total_plays_with_genre: Optional[int] = None
    top_genres: list[TopEntry] = []


def genre_stats_to_response(navidrome_username: str, stats: Optional[dict]) -> GenreStatsResponse:
    """Reines Mapping über StatistikService.generate_genre_stats() hinweg."""
    if stats is None:
        return GenreStatsResponse(has_data=False, navidrome_username=navidrome_username)

    return GenreStatsResponse(
        has_data=True,
        navidrome_username=navidrome_username,
        total_plays_with_genre=stats.get("total_plays_with_genre"),
        top_genres=[
            TopEntry(label=genre, count=count)
            for genre, count in stats.get("top_genres", [])
        ],
    )


class PctEntry(BaseModel):
    label: str
    pct: float


class TimeOfDayPct(BaseModel):
    morgens: float
    nachmittags: float
    abends: float
    nachts: float


class TimelineTrack(BaseModel):
    title: str
    artist: str
    album: str = ""
    played_at: str
    cover_id: Optional[str] = None


class TimelineResponse(BaseModel):
    has_data: bool
    navidrome_username: Optional[str] = None
    period_start: Optional[str] = None
    period_end: Optional[str] = None
    track_count: Optional[int] = None
    listening_seconds: Optional[int] = None
    top_artist: Optional[TopEntry] = None
    top_album: Optional[TopEntry] = None
    top_genre: Optional[TopEntry] = None
    most_replayed_track: Optional[TopEntry] = None
    new_track_count: Optional[int] = None
    recent_tracks: list[TimelineTrack] = []


def timeline_to_response(stats: Optional[dict]) -> TimelineResponse:
    """Reines Mapping über StatistikService.generate_timeline_stats() hinweg."""
    if stats is None:
        return TimelineResponse(
            has_data=False,
            navidrome_username=None,
        )

    today = stats.get("today") or {}

    def _entry(value):
        if not value:
            return None
        label, count = value
        return TopEntry(label=label, count=count)

    period_start = today.get("period_start")
    period_end = today.get("period_end")

    return TimelineResponse(
        has_data=True,
        navidrome_username=stats.get("navidrome_username"),
        period_start=period_start.isoformat() if period_start else None,
        period_end=period_end.isoformat() if period_end else None,
        track_count=today.get("track_count"),
        listening_seconds=today.get("listening_seconds"),
        top_artist=_entry(today.get("top_artist")),
        top_album=_entry(today.get("top_album")),
        top_genre=_entry(today.get("top_genre")),
        most_replayed_track=_entry(today.get("most_replayed_track")),
        new_track_count=today.get("new_track_count"),
        # Heutige Plays: die Song-ID ist aktuell und dient direkt als Cover-ID.
        recent_tracks=[
            TimelineTrack(
                title=t["title"], artist=t["artist"], album=t["album"],
                played_at=t["played_at"].isoformat(), cover_id=t["id"],
            )
            for t in today.get("recent_tracks", [])
        ],
    )


class MusicDnaResponse(BaseModel):
    has_data: bool
    navidrome_username: str
    total_plays: Optional[int] = None
    unique_songs: Optional[int] = None
    top_genres_pct: list[PctEntry] = []
    top_artists_pct: list[PctEntry] = []
    time_of_day_pct: Optional[TimeOfDayPct] = None
    repeat_rate_pct: Optional[float] = None


def music_dna_to_response(navidrome_username: str, stats: Optional[dict]) -> MusicDnaResponse:
    """Reines Mapping über StatistikService.generate_music_dna() hinweg."""
    if stats is None:
        return MusicDnaResponse(has_data=False, navidrome_username=navidrome_username)

    time_of_day = stats.get("time_of_day_pct") or {}
    return MusicDnaResponse(
        has_data=True,
        navidrome_username=navidrome_username,
        total_plays=stats.get("total_plays"),
        unique_songs=stats.get("unique_songs"),
        top_genres_pct=[
            PctEntry(label=genre, pct=pct)
            for genre, pct in stats.get("top_genres_pct", [])
        ],
        top_artists_pct=[
            PctEntry(label=artist, pct=pct)
            for artist, pct in stats.get("top_artists_pct", [])
        ],
        time_of_day_pct=TimeOfDayPct(
            morgens=time_of_day.get("morgens", 0.0),
            nachmittags=time_of_day.get("nachmittags", 0.0),
            abends=time_of_day.get("abends", 0.0),
            nachts=time_of_day.get("nachts", 0.0),
        ),
        repeat_rate_pct=stats.get("repeat_rate_pct"),
    )


class NamedCount(BaseModel):
    name: str
    count: int


class RankedTitle(BaseModel):
    title: str
    artist: str
    count: int
    cover_id: Optional[str] = None


class TimeOfDayCount(BaseModel):
    morgens: int = 0
    nachmittags: int = 0
    abends: int = 0
    nachts: int = 0


class RecapPrevious(BaseModel):
    total_plays: int
    listening_seconds: int
    plays_with_duration: int = 0
    total_artists: int
    total_albums: int


class RecapMonth(BaseModel):
    month: int
    name: str
    plays: int
    listening_seconds: int = 0
    plays_with_duration: int = 0
    top_artists: list[NamedCount]
    top_genres: list[NamedCount]
    plays_with_genre: int
    new_artists: int
    median_bpm: Optional[int] = None


class RecapResponse(BaseModel):
    """Alle Zahlen stammen aus StatisticsCalculator.generate_recap()."""

    has_data: bool
    year: Optional[int] = None
    month: Optional[int] = None
    total_plays: int = 0
    listening_seconds: int = 0
    plays_with_duration: int = 0
    total_songs: int = 0
    total_artists: int = 0
    total_albums: int = 0
    top_artists: list[NamedCount] = []
    top_tracks: list[RankedTitle] = []
    top_albums: list[RankedTitle] = []
    top_genres: list[NamedCount] = []
    plays_with_genre: int = 0
    bpm_distribution: list[NamedCount] = []
    plays_with_bpm: int = 0
    median_bpm: Optional[int] = None
    new_artists: list[str] = []
    new_artist_count: int = 0
    new_artists_reliable: bool = False
    previous_total_plays: Optional[int] = None
    # None, wenn die Vorperiode nicht vollständig aufgezeichnet ist.
    previous: Optional[RecapPrevious] = None
    time_of_day: TimeOfDayCount = TimeOfDayCount()
    months: list[RecapMonth] = []
    available_years: list[int] = []
    first_entry: Optional[str] = None
    missing_months: list[str] = []


def _named(pairs) -> list[NamedCount]:
    return [NamedCount(name=name, count=count) for name, count in pairs]


def recap_to_response(recap: Optional[dict], covers=None) -> RecapResponse:
    """`covers` ist ein CoverIndex oder None (Katalog nicht erreichbar)."""
    if recap is None:
        return RecapResponse(has_data=False)
    simple = {
        key: recap[key] for key in (
            "year", "month", "total_plays", "listening_seconds", "plays_with_duration", "total_songs",
            "total_artists", "total_albums", "plays_with_genre", "plays_with_bpm",
            "median_bpm", "new_artists", "new_artist_count", "new_artists_reliable",
            "previous_total_plays", "previous", "time_of_day", "available_years",
        )
    }
    return RecapResponse(
        has_data=True,
        **simple,
        top_artists=_named(recap["top_artists"]),
        top_tracks=[
            RankedTitle(title=t, artist=a, count=n, cover_id=covers.track(a, t) if covers else None)
            for t, a, n in recap["top_tracks"]
        ],
        top_albums=[
            RankedTitle(title=t, artist=a, count=n, cover_id=covers.album(a, t) if covers else None)
            for t, a, n in recap["top_albums"]
        ],
        top_genres=_named(recap["top_genres"]),
        bpm_distribution=_named(recap["bpm_distribution"]),
        months=[
            RecapMonth(
                **{**m, "top_artists": _named(m["top_artists"]), "top_genres": _named(m["top_genres"])}
            )
            for m in recap["months"]
        ],
        first_entry=recap["coverage"]["first_entry"].isoformat(),
        missing_months=recap["coverage"]["missing_months"],
    )
