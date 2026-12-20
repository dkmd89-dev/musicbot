# services/bpm/reference_matcher.py
# -*- coding: utf-8 -*-
"""
Zuordnung von Bibliothekstracks zu externen Referenzeintraegen (rein, ohne I/O).

Stufen in fester Reihenfolge; die erste Stufe mit mindestens einem Treffer
entscheidet:

  1. ISRC_EXACT                    exakt gleiche ISRC
  2. ARTIST_TITLE_VERSION          Artist + Basistitel + identische Version
  3. ARTIST_TITLE_RELEASE_DURATION Artist + Basistitel + Release + Laufzeit (+-2 s)
  4. FUZZY_SUGGESTION              unscharfe Textaehnlichkeit - nur Vorschlag

Ein einzelner Treffer der Stufen 1-3 ist UNIQUE (weiterhin unbestaetigt), mehrere
sind AMBIGUOUS und gelten nie als eindeutig. Stufe 4 liefert nur SUGGESTION: ein
Vorschlag fliesst erst nach manueller Bestaetigung in einen Vergleich ein.
Versionen (Remix, Radio Edit, Live ...) werden nie stillschweigend gleichgesetzt.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Optional

from services.bpm import reference_text as rt

Q_ISRC = "ISRC_EXACT"
Q_VERSION = "ARTIST_TITLE_VERSION"
Q_RELEASE = "ARTIST_TITLE_RELEASE_DURATION"
Q_FUZZY = "FUZZY_SUGGESTION"
Q_MANUAL = "MANUAL"

S_NONE = "NONE"
S_UNIQUE = "UNIQUE"
S_AMBIGUOUS = "AMBIGUOUS"
S_SUGGESTION = "SUGGESTION"
S_CONFIRMED = "CONFIRMED"

DURATION_TOLERANCE_S = 2.0
FUZZY_MIN_RATIO = 0.85
MAX_SUGGESTIONS = 5
_MIN_TOKEN_LEN = 3
# Woerter, die in mehr Eintraegen vorkommen, taugen nicht zur Vorauswahl (wirken wie
# Stoppwoerter); aus den restlichen bleiben die aehnlichsten fuer den teuren Textvergleich.
MAX_POSTING = 300
MAX_POOL = 60


@dataclass
class Candidate:
    ref_id: str
    quality: str
    note: str = ""
    artist_match: Optional[str] = None


@dataclass
class MatchResult:
    status: str = S_NONE
    quality: Optional[str] = None
    candidates: list = field(default_factory=list)


class ReferenceIndex:
    """Suchindex ueber alle Referenzeintraege (einmal je Anfrage aufgebaut)."""

    def __init__(self, entries: dict):
        self.entries = entries
        self.by_isrc: dict = {}
        self.by_title: dict = {}
        self.by_token: dict = {}
        self.artists: dict = {}
        self.titles: dict = {}
        for ref_id, e in entries.items():
            artists = rt.artist_set(e.get("artist"))
            base, version = e.get("_base_title"), e.get("_version_norm")
            if base is None or version is None:
                base, version = rt.title_key(e.get("title"), e.get("version"))
            self.artists[ref_id] = artists
            self.titles[ref_id] = (base, version)
            if e.get("isrc"):
                self.by_isrc.setdefault(e["isrc"], []).append(ref_id)
            self.by_title.setdefault(base, []).append(ref_id)
            for tok in self._tokens(" ".join(artists) + " " + base):
                self.by_token.setdefault(tok, set()).add(ref_id)

    @staticmethod
    def _tokens(text: str) -> set:
        return {t for t in text.split() if len(t) >= _MIN_TOKEN_LEN}


def _track_keys(track: dict) -> tuple:
    base, version = rt.title_key(track.get("title"))
    return rt.artist_set(track.get("artist")), base, version


def _durations_close(a: Optional[float], b: Optional[float]) -> bool:
    return a is not None and b is not None and abs(float(a) - float(b)) <= DURATION_TOLERANCE_S


def match_track(track: dict, index: ReferenceIndex, *, exclude: frozenset = frozenset()) -> MatchResult:
    """`track`: artist, title, album, isrc (optional), duration (Sekunden, optional).
    `exclude`: bereits abgelehnte ref_ids."""
    isrc = rt.norm_isrc(track.get("isrc"))
    if isrc:
        hits = [r for r in index.by_isrc.get(isrc, []) if r not in exclude]
        if hits:
            return _decide(hits, Q_ISRC)

    artists, base, version = _track_keys(track)
    if not base or not artists:
        return MatchResult()

    same_title = [r for r in index.by_title.get(base, []) if r not in exclude]
    artist_ok = {r: rt.artist_relation(artists, index.artists[r]) for r in same_title}
    same_artist = [r for r in same_title if artist_ok[r]]

    stage2 = [r for r in same_artist if index.titles[r][1] == version]
    if stage2:
        return _decide(stage2, Q_VERSION, artist_ok)

    album = rt.norm_text(track.get("album"))
    stage3 = [
        r for r in same_artist
        if album and rt.norm_text(index.entries[r].get("release")) == album
        and _durations_close(track.get("duration"), index.entries[r].get("duration"))
    ]
    if stage3:
        return _decide(stage3, Q_RELEASE, artist_ok)

    suggestions = _suggest(track, index, artists, base, version, exclude)
    if suggestions:
        return MatchResult(S_SUGGESTION, Q_FUZZY, suggestions)
    return MatchResult()


def _decide(refs: list, quality: str, artist_ok: Optional[dict] = None) -> MatchResult:
    refs = sorted(set(refs))
    cands = [Candidate(r, quality, artist_match=(artist_ok or {}).get(r)) for r in refs]
    if len(cands) == 1:
        return MatchResult(S_UNIQUE, quality, cands)
    return MatchResult(S_AMBIGUOUS, quality, cands)


def _suggest(track: dict, index: ReferenceIndex, artists: frozenset, base: str, version: str,
             exclude: frozenset) -> list:
    weights: dict = {}
    for tok in ReferenceIndex._tokens(" ".join(artists) + " " + base):
        posting = index.by_token.get(tok, ())
        if len(posting) > MAX_POSTING:
            continue
        for ref_id in posting:
            weights[ref_id] = weights.get(ref_id, 0.0) + 1.0 / len(posting)
    for ref_id in exclude:
        weights.pop(ref_id, None)
    pool = [r for r, _ in sorted(weights.items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_POOL]]
    mine = f"{' '.join(sorted(artists))} {base}".strip()
    scored = []
    for ref_id in pool:
        theirs = f"{' '.join(sorted(index.artists[ref_id]))} {index.titles[ref_id][0]}".strip()
        sm = SequenceMatcher(None, mine, theirs)
        if sm.real_quick_ratio() < FUZZY_MIN_RATIO or sm.quick_ratio() < FUZZY_MIN_RATIO:
            continue
        ratio = sm.ratio()
        if ratio >= FUZZY_MIN_RATIO:
            scored.append((ratio, ref_id))
    scored.sort(key=lambda s: (-s[0], s[1]))
    out = []
    for ratio, ref_id in scored[:MAX_SUGGESTIONS]:
        ref_base, ref_version = index.titles[ref_id]
        if rt.artist_relation(artists, index.artists[ref_id]) and ref_base == base and ref_version != version:
            note = f"andere Version ({ref_version or 'Original'} statt {version or 'Original'})"
        elif not rt.artist_relation(artists, index.artists[ref_id]):
            note = "anderer Artist"
        else:
            note = f"Textaehnlichkeit {ratio:.0%}"
        out.append(Candidate(ref_id, Q_FUZZY, note))
    return out
