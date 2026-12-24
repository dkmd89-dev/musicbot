# utils/navidrome_db.py
# -*- coding: utf-8 -*-
"""Liest die Genre-Verwendung aus der Navidrome-Datenbank, ausschliesslich lesend.

Die Datei gehoert Navidrome. Sie wird mit `mode=ro` und `query_only` geoeffnet;
`immutable=1` waere falsch, weil Navidrome waehrenddessen schreiben darf.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

_TOP_ARTISTS = 10
_SAMPLE_TRACKS = 10
_BUSY_TIMEOUT_SECONDS = 2.0

# Genres stehen als JSON in media_file.tags; die Spalte media_file.genre bleibt leer.
_QUERY = """
SELECT m.id, m.album_id, COALESCE(NULLIF(m.album_artist, ''), m.artist),
       json_extract(g.value, '$.value'), g.key, m.title
FROM media_file m, json_each(m.tags, '$.genre') g
WHERE m.missing = 0
"""


class NavidromeDbUnavailable(Exception):
    """Die Datenbank ist nicht konfiguriert, fehlt oder ist nicht lesbar."""


@dataclass(frozen=True)
class GenreUsage:
    name: str  # Schreibweise wie im Tag
    tracks: int
    albums: int
    artists: int
    primary_tracks: int  # Tracks, bei denen dieses Genre an erster Stelle steht
    top_artists: Tuple[Tuple[str, int], ...] = ()
    sample_tracks: Tuple[str, ...] = ()  # "Artist – Titel", alphabetisch


def read_genre_usage(db_path: str | Path) -> List[GenreUsage]:
    """Aggregiert alle Genre-Tags vorhandener Dateien.

    @example read_genre_usage("/data/navidrome.db")[0].tracks
    """
    if not str(db_path or "").strip():
        raise NavidromeDbUnavailable("NAVIDROME_DB_PATH ist nicht gesetzt.")
    path = Path(db_path)
    try:
        if not path.is_file():
            raise NavidromeDbUnavailable("Die unter NAVIDROME_DB_PATH angegebene Datei fehlt.")
        uri = f"{path.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=_BUSY_TIMEOUT_SECONDS)) as db:
            db.execute("PRAGMA query_only = 1")
            rows = db.execute(_QUERY).fetchall()
    except (sqlite3.Error, OSError) as exc:
        raise NavidromeDbUnavailable(
            f"Die Navidrome-Datenbank ist nicht lesbar ({type(exc).__name__}).") from exc
    return _aggregate(rows)


def _aggregate(rows: list) -> List[GenreUsage]:
    tracks: dict[str, set] = {}
    albums: dict[str, set] = {}
    artists: dict[str, dict] = {}
    primary: Counter = Counter()
    titles: dict[str, set] = {}
    for track_id, album_id, artist, genre, position, title in rows:
        if not isinstance(genre, str) or not genre.strip():
            continue
        tracks.setdefault(genre, set()).add(track_id)
        albums.setdefault(genre, set()).add(album_id)
        artists.setdefault(genre, {}).setdefault(artist or "", set()).add(track_id)
        titles.setdefault(genre, set()).add(f"{artist or '?'} – {title or '?'}")
        if position == 0:
            primary[genre] += 1
    result = []
    for genre, ids in tracks.items():
        counts = sorted(((name, len(t)) for name, t in artists[genre].items()), key=lambda i: (-i[1], i[0]))
        result.append(GenreUsage(genre, len(ids), len(albums[genre]), len(counts), primary[genre],
                                 tuple(counts[:_TOP_ARTISTS]),
                                 tuple(sorted(titles[genre], key=str.casefold)[:_SAMPLE_TRACKS])))
    return sorted(result, key=lambda u: (-u.tracks, u.name.casefold()))
