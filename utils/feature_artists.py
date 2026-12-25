"""
Gast-Artists aus den Quellen neben dem Videotitel.

YouTube Music nennt Gaeste nicht im Songtitel, sondern in einer eigenen
Artist-Liste; MusicBrainz fuehrt sie im Song-Eintrag. Dieses Modul prueft beide
Angaben gegen den Hauptartist und fuehrt sie zusammen.
"""

import re
from typing import Any, Dict, Iterable, List, Optional

from utils.protected_artist_names import comparable, keyboard_form

_SEPARATOR = re.compile(r"\s*[,&/+;]\s*|\s+(?:x|and|und)\s+", re.IGNORECASE)
_GUEST_NOTE = re.compile(r"\s*[(\[]?\s*\b(?:feat|ft|featuring)\b.*$", re.IGNORECASE)


def _keys(name: str) -> set:
    """Vergleichsformen eines Namens samt seiner Teile ("Miksu & Macloud")."""
    return {comparable(part) for part in [name, *_SEPARATOR.split(name)]} - {""}


def guests_from_artist_list(artists: Any, main_artist: str) -> List[str]:
    """
    Gaeste aus der Artist-Liste von YouTube Music.

    Leer, wenn der Hauptartist nicht in der Liste steht: Dann beschreibt sie
    vermutlich einen anderen Song.

    @example guests_from_artist_list(["BHZ", "Ion Miles"], "ION MILES")  # ["BHZ"]
    """
    if not isinstance(artists, (list, tuple)):
        return []
    names = [a.strip() for a in artists if isinstance(a, str) and a.strip()]
    main = _keys(main_artist or "")
    guests = [name for name in names if comparable(name) not in main]
    return guests if len(guests) < len(names) else []


def guests_from_recordings(
    recordings: Iterable[Dict[str, Any]], title: str, main_artist: str
) -> List[str]:
    """
    Gaeste, die MusicBrainz am Song nennt.

    Es zaehlen nur Aufnahmen mit genau diesem Titel und dem Hauptartist. Gibt es
    davon mehrere (Solo- und Gastversion), muss jede den Gast nennen.

    @example guests_from_recordings(result["recording-list"], "ZOOM CALL", "Whitey")
    """
    wanted, main = comparable(_GUEST_NOTE.sub("", title or "")), _keys(main_artist or "")
    if not wanted or not main:
        return []
    found: Optional[Dict[str, str]] = None
    for recording in recordings or []:
        if comparable(_GUEST_NOTE.sub("", recording.get("title") or "")) != wanted:
            continue
        credited, has_main = {}, False
        for credit in recording.get("artist-credit") or []:
            # Zwischen den Artists stehen reine Texte wie " & ".
            if not isinstance(credit, dict):
                continue
            official = (credit.get("artist") or {}).get("name") or ""
            name = keyboard_form(credit.get("name") or official)
            if {comparable(name), comparable(official)} & main:
                has_main = True
            elif comparable(name):
                credited[comparable(name)] = name
        if has_main:
            found = (
                credited
                if found is None
                else {key: name for key, name in found.items() if key in credited}
            )
    return list((found or {}).values())


def merge_guests(
    main_artist: str, known: Iterable[str], additional: Iterable[str]
) -> List[str]:
    """
    Ergaenzt ``known`` um neue Namen; bereits genannte und der Hauptartist entfallen.

    Ein Duo entfaellt auch, wenn beide Teile schon einzeln genannt sind.

    @example merge_guests("t-low", ["Miksu"], ["Sira", "MIKSU"])  # ["Miksu", "Sira"]
    """
    merged = list(known)
    seen = _keys(main_artist or "").union(*(_keys(name) for name in merged))
    for name in additional:
        parts = {comparable(p) for p in _SEPARATOR.split(name)} - {""}
        if not parts or comparable(name) in seen or parts <= seen:
            continue
        merged.append(name)
        seen |= _keys(name)
    return merged
