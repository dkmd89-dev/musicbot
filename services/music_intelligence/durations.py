# services/music_intelligence/durations.py
# -*- coding: utf-8 -*-
"""
Songdauer für Verlaufseinträge, die ohne Dauer aufgezeichnet wurden.

Die Dauer wird beim Auswerten aus dem Navidrome-Katalog ergänzt, der Verlauf
selbst bleibt unverändert. Ohne eindeutigen Treffer gibt es keinen Wert - eine
ausgewiesene Lücke ist besser als eine geratene Hörzeit.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

from services.music_intelligence.catalog import Catalog, track_key

# Versionen desselben Songs dürfen so weit auseinanderliegen (Sekunden) und
# gelten trotzdem als gleich lang; darüber ist der Treffer mehrdeutig.
_TOLERANCE_SECONDS = 5


class DurationIndex:
    """Nachschlagen über Song-ID, sonst über Artist und Titel."""

    def __init__(self, catalog: Catalog):
        self._by_id: Dict[str, int] = {}
        self._by_key: Dict[Tuple[str, str], List[Tuple[str, int]]] = defaultdict(list)
        for track in catalog.tracks:
            if track.duration > 0:
                self._by_id[track.id] = track.duration
                self._by_key[track.key].append((track.album.strip().casefold(), track.duration))

    def lookup(self, track: Dict[str, Any]) -> Optional[int]:
        """`track` ist ein Eintrag aus dem Wiedergabeverlauf."""
        found = self._by_id.get(str(track.get("id") or ""))
        if found:
            return found
        versions = self._by_key.get(track_key(track.get("artist"), track.get("title")))
        if not versions:
            return None
        album = str(track.get("album") or "").strip().casefold()
        durations = [d for a, d in versions if a == album] or [d for _, d in versions]
        return durations[0] if max(durations) - min(durations) <= _TOLERANCE_SECONDS else None
