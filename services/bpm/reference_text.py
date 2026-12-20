# services/bpm/reference_text.py
# -*- coding: utf-8 -*-
"""
Textnormalisierung fuer den Abgleich externer BPM-Referenzen mit Bibliothekstracks.

Reine Funktionen ohne Dateizugriff. Sie zerlegen Titel in Basistitel, Version
(Remix, Radio Edit, Live ...) und Featured-Artists, normalisieren Kuenstlernamen
und pruefen ISRC und Laufzeit. Die Version wird bewusst getrennt gefuehrt: ein
"Radio Edit" und ein "Extended Mix" sind verschiedene Aufnahmen und duerfen nicht
als dasselbe Stueck gelten.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Optional

ISRC_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{3}\d{7}$")

# Ein Klammerinhalt gilt als Version, wenn er eines dieser Woerter enthaelt.
_VERSION_WORDS = (
    "remix", "mix", "edit", "version", "live", "remaster", "acoustic", "instrumental",
    "vip", "dub", "bootleg", "rework", "flip", "radio", "extended", "original", "reprise",
    "demo", "session", "unplugged", "club",
)
_FEAT_RE = re.compile(r"^(?:feat\.?|ft\.?|featuring|with|prod\.?|mit)\s+(.*)$", re.IGNORECASE)
_GROUP_RE = re.compile(r"\(([^()]*)\)|\[([^\[\]]*)\]")
_TRAILING_VERSION_RE = re.compile(
    r"\s+-\s+([^-]*(?:" + "|".join(_VERSION_WORDS) + r")[^-]*)$", re.IGNORECASE
)
_ARTIST_SPLIT_RE = re.compile(
    r"\s*(?:,|;|&|/|\+|\bx\b|\band\b|\bund\b|\bfeat\.?|\bft\.?|\bfeaturing\b|\bwith\b)\s*",
    re.IGNORECASE,
)
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def clean(value: object, limit: int = 300) -> str:
    """Freitext ohne Steuerzeichen, getrimmt und gekuerzt."""
    if value is None:
        return ""
    return _CONTROL_RE.sub(" ", str(value)).strip()[:limit]


def norm_text(value: object) -> str:
    """Vergleichsform: ohne Akzente, klein, nur Buchstaben/Ziffern, einfache Leerzeichen."""
    s = unicodedata.normalize("NFKD", str(value or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).casefold()
    s = s.replace("$", "s").replace("&", " and ")
    for quote in ("'", "\u2019", "\u2018", "`", "\u00b4"):
        s = s.replace(quote, "")  # Apostroph verbindet ("don't" -> "dont"), er trennt keine Woerter
    s = "".join(c if c.isalnum() else " " for c in s)
    return re.sub(r"\s+", " ", s).strip()


def norm_version(version: object) -> str:
    """Version in Vergleichsform; "Original Mix" und keine Version sind dasselbe."""
    v = norm_text(version)
    return "" if v in ("original mix", "original", "original version") else v


def _split_raw(title: object) -> tuple:
    """(Basistitel im Originaltext, Versions-Teile, Featured) - Grundlage von split_title()."""
    text = clean(title, 500)
    version_parts: list = []
    featured: list = []

    def take(match: re.Match) -> str:
        inner = (match.group(1) if match.group(1) is not None else match.group(2)).strip()
        feat = _FEAT_RE.match(inner)
        if feat:
            featured.append(feat.group(1))
            return ""
        low = inner.casefold()
        if any(w in low for w in _VERSION_WORDS):
            version_parts.append(inner)
            return ""
        return match.group(0)

    base = _GROUP_RE.sub(take, text)
    trailing = _TRAILING_VERSION_RE.search(base)
    if trailing:
        version_parts.append(trailing.group(1))
        base = base[: trailing.start()]
    return base, version_parts, featured


def split_title(title: object) -> tuple:
    """(Basistitel, Version, Featured) aus einem Titel wie 'Song (feat. X) [Radio Edit]'.

    Klammern ohne Versionswort bleiben Teil des Basistitels ('Song (Intro)')."""
    base, version_parts, featured = _split_raw(title)
    return norm_text(base), norm_version(" ".join(version_parts)), featured


def split_title_display(title: object) -> tuple:
    """(Basistitel, Version) im Originaltext, fuer Anzeige und Arbeitslisten."""
    base, version_parts, _ = _split_raw(title)
    return re.sub(r"\s+", " ", base).strip(), " ".join(version_parts).strip()


def title_key(title: object, mix: object = None) -> tuple:
    """(Basistitel, Version); eine eigene Mix-Spalte hat Vorrang vor der Version im Titel."""
    base, version, _ = split_title(title)
    from_column = norm_version(mix)
    return base, (from_column or version)


def artist_set(artist: object) -> frozenset:
    """Normalisierte Einzelkuenstler eines Artist-Strings (Trenner: , ; & / x und feat.)."""
    parts = [norm_text(p) for p in _ARTIST_SPLIT_RE.split(clean(artist, 500))]
    return frozenset(p for p in parts if p)


def artist_relation(a: frozenset, b: frozenset) -> Optional[str]:
    """'exact' (gleiche Menge), 'partial' (eine Menge steckt in der anderen) oder None."""
    if not a or not b:
        return None
    if a == b:
        return "exact"
    if a <= b or b <= a:
        return "partial"
    return None


def norm_isrc(value: object) -> Optional[str]:
    """Gueltige ISRC in Grossschreibung ohne Trenner, sonst None."""
    s = re.sub(r"[\s\-]", "", str(value or "")).upper()
    return s if ISRC_RE.match(s) else None


def parse_duration(value: object) -> Optional[float]:
    """Laufzeit in Sekunden aus '3:45', '1:02:03', '225' oder '225,5'; sonst None."""
    s = clean(value, 20)
    if not s:
        return None
    try:
        if ":" in s:
            parts = [float(p.replace(",", ".")) for p in s.split(":")]
            if len(parts) not in (2, 3) or any(p < 0 for p in parts):
                return None
            secs = 0.0
            for p in parts:
                secs = secs * 60 + p
        else:
            secs = float(s.replace(",", "."))
    except ValueError:
        return None
    return round(secs, 2) if 0 < secs < 24 * 3600 else None
