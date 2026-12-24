# services/music_intelligence/covers.py
# -*- coding: utf-8 -*-
"""
Cover-IDs zu Namen aus dem Wiedergabeverlauf.

Der Verlauf kennt Artist, Titel und Album als Text; seine Song-IDs sind nach
Verschieben oder Neu-Taggen oft veraltet. Der Katalog liefert die aktuellen
IDs. Navidrome akzeptiert Artist- und Song-IDs direkt als Cover-ID, abgerufen
werden die Bilder über den bestehenden Cover-Proxy des Control Centers.

Ohne eindeutigen Treffer gibt es keine ID (`None`) - ein fehlendes Bild ist
besser als ein falsches.
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple

from services.music_intelligence.catalog import Catalog, track_key

# Trenner in Navidromes displayArtist, siehe Track.artist.
_ARTIST_SEPARATOR = " • "


class CoverIndex:
    """Nachschlagetabellen über einen Katalog, Schlüssel jeweils casefold."""

    def __init__(self, catalog: Catalog):
        self.artists: Dict[str, str] = {}
        self._tracks: Dict[Tuple[str, str], str] = {}
        self._albums: Dict[Tuple[str, str], str] = {}
        for track in catalog.tracks:
            for name, artist_id in zip(track.artists, track.artist_ids):
                if artist_id:
                    self.artists.setdefault(name.casefold(), artist_id)
            self._tracks.setdefault(track.key, track.id)
            if track.album:
                for name in (track.artist, track.album_artist, *track.artists):
                    if name:
                        self._albums.setdefault(track_key(name, track.album), track.id)

    def track(self, artist: str, title: str) -> Optional[str]:
        return self._tracks.get(track_key(artist, title))

    def album(self, artist: str, album: str) -> Optional[str]:
        """Album nur zusammen mit einem beteiligten Artist: gleichnamige Alben
        verschiedener Artists dürfen nicht vermischt werden."""
        for name in (artist, *artist.split(_ARTIST_SEPARATOR)):
            found = self._albums.get(track_key(name, album))
            if found:
                return found
        return None
