# services/bpm/reference_csv.py
# -*- coding: utf-8 -*-
"""
Validierung eines vom Benutzer bereitgestellten Referenz-CSV (z. B. Beatport-Export).

Reine Funktion auf Text: es wird keine Datei gelesen oder veraendert und kein
Netzwerk angesprochen. Jede Zeile wird einzeln bewertet; ungueltige Zeilen
werden mit Zeilennummer und Grund ausgewiesen, der Rest bleibt nutzbar.

Pflichtspalten:  artist, title, bpm
Optionale Spalten: version (mix), remixers, label, release, release_date,
                   isrc, duration (length), url
Kopfzeilen werden ohne Beachtung von Gross-/Kleinschreibung erkannt; englische
Beatport-Namen (Artists, Mix Name, Track URL, Length ...) und deutsche Namen
werden auf diese Felder abgebildet. Trennzeichen: Komma, Semikolon oder Tab.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date
from typing import Optional
from urllib.parse import urlparse

from services.bpm import reference_text as rt
from services.library_repair import bpm_repairs

SOURCE_ID = "beatport_csv_manual"
SOURCE_NAME = "Beatport (manueller CSV-Import)"

MAX_CONTENT_CHARS = 5_000_000
MAX_ROWS = 20_000
REQUIRED = ("artist", "title", "bpm")
ALLOWED_URL_HOST = "beatport.com"

_ALIASES = {
    "artist": ("artist", "artists", "kuenstler", "kunstler", "kuenstlername", "interpret"),
    "title": ("title", "track", "track name", "track title", "titel"),
    "version": ("version", "mix", "mix name", "mixname", "mix title"),
    "remixers": ("remixer", "remixers"),
    "bpm": ("bpm", "tempo"),
    "label": ("label",),
    "release": ("release", "release name", "album", "veroeffentlichung"),
    "release_date": ("release date", "date", "released", "veroeffentlichungsdatum", "publish date"),
    "isrc": ("isrc",),
    "duration": ("length", "duration", "laufzeit", "dauer", "time"),
    "url": ("url", "track url", "link", "beatport url", "beatport link"),
}
_HEADER_TO_FIELD = {rt.norm_text(alias): field_ for field_, aliases in _ALIASES.items() for alias in aliases}


@dataclass
class ParsedRow:
    line: int
    entry: Optional[dict] = None
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


@dataclass
class ParseResult:
    rows: list = field(default_factory=list)
    file_errors: list = field(default_factory=list)
    delimiter: Optional[str] = None
    columns: dict = field(default_factory=dict)

    @property
    def valid_rows(self) -> list:
        return [r for r in self.rows if r.entry is not None]

    @property
    def invalid_rows(self) -> list:
        return [r for r in self.rows if r.entry is None]


def _detect_delimiter(header_line: str) -> str:
    counts = {d: header_line.count(d) for d in (",", ";", "\t")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] else ","


def _parse_bpm(raw: str) -> tuple:
    """(Wert, Fehler). Komma als Dezimaltrenner ist erlaubt."""
    text = rt.clean(raw, 20)
    if not text:
        return None, "BPM fehlt"
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        return None, f"BPM '{text}' ist keine Zahl"
    if value != value or value in (float("inf"), float("-inf")):
        return None, "BPM ist keine endliche Zahl"
    if not (bpm_repairs.PLAUSIBLE_MIN <= value <= bpm_repairs.PLAUSIBLE_MAX):
        return None, (f"BPM {value:g} liegt ausserhalb von "
                      f"{bpm_repairs.PLAUSIBLE_MIN:.0f}-{bpm_repairs.PLAUSIBLE_MAX:.0f}")
    return round(value, 2), None


def _parse_date(raw: str) -> tuple:
    text = rt.clean(raw, 20)
    if not text:
        return None, None
    try:
        if len(text) == 4 and text.isdigit():
            return text, None
        return date.fromisoformat(text[:10]).isoformat(), None
    except ValueError:
        return None, f"Veroeffentlichungsdatum '{text}' unlesbar (erwartet JJJJ oder JJJJ-MM-TT), ignoriert"


def _parse_url(raw: str) -> tuple:
    """Nur https-Links auf beatport.com werden uebernommen."""
    text = rt.clean(raw, 500)
    if not text:
        return None, None
    try:
        parsed = urlparse(text)
    except ValueError:
        return None, "Track-URL unlesbar, ignoriert"
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "https" and (host == ALLOWED_URL_HOST or host.endswith("." + ALLOWED_URL_HOST)):
        return text, None
    return None, "Track-URL ist kein https-Link auf beatport.com, ignoriert"


def _build_entry(raw: dict) -> tuple:
    errors, warnings = [], []
    artist = rt.clean(raw.get("artist"))
    title = rt.clean(raw.get("title"))
    if not artist:
        errors.append("Artist fehlt")
    if not title:
        errors.append("Titel fehlt")
    bpm, bpm_err = _parse_bpm(raw.get("bpm", ""))
    if bpm_err:
        errors.append(bpm_err)
    if errors:
        return None, errors, warnings

    isrc_raw = rt.clean(raw.get("isrc"), 30)
    isrc = rt.norm_isrc(isrc_raw)
    if isrc_raw and not isrc:
        warnings.append(f"ISRC '{isrc_raw}' ist ungueltig, ignoriert")
    release_date, w = _parse_date(raw.get("release_date", ""))
    if w:
        warnings.append(w)
    url, w = _parse_url(raw.get("url", ""))
    if w:
        warnings.append(w)
    duration_raw = rt.clean(raw.get("duration"), 20)
    duration = rt.parse_duration(duration_raw)
    if duration_raw and duration is None:
        warnings.append(f"Laufzeit '{duration_raw}' unlesbar, ignoriert")

    mix = rt.clean(raw.get("version"))
    base_title, version = rt.title_key(title, mix)
    entry = {
        "artist": artist, "title": title,
        "version": mix or version,
        "remixers": rt.clean(raw.get("remixers")),
        "bpm": bpm,
        "label": rt.clean(raw.get("label")),
        "release": rt.clean(raw.get("release")),
        "release_date": release_date,
        "isrc": isrc,
        "duration": duration,
        "url": url,
        "source": SOURCE_ID,
        "source_name": SOURCE_NAME,
        "_base_title": base_title,
        "_version_norm": version,
    }
    return entry, errors, warnings


def parse_csv(text: str) -> ParseResult:
    result = ParseResult()
    if not isinstance(text, str) or not text.strip():
        result.file_errors.append("Die Datei ist leer.")
        return result
    if len(text) > MAX_CONTENT_CHARS:
        result.file_errors.append(f"Die Datei ist zu gross (mehr als {MAX_CONTENT_CHARS:,} Zeichen).".replace(",", "."))
        return result
    if "\x00" in text:
        result.file_errors.append("Die Datei enthaelt Binaerdaten und ist keine CSV-Textdatei.")
        return result
    text = text.lstrip("\ufeff")
    first_line = text.splitlines()[0] if text.splitlines() else ""
    result.delimiter = _detect_delimiter(first_line)
    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=result.delimiter)
        header = next(reader, None)
        if not header:
            result.file_errors.append("Kopfzeile fehlt.")
            return result
        columns = {}
        for idx, name in enumerate(header):
            f = _HEADER_TO_FIELD.get(rt.norm_text(name))
            if f and f not in columns:
                columns[f] = idx
        result.columns = columns
        missing = [f for f in REQUIRED if f not in columns]
        if missing:
            result.file_errors.append("Pflichtspalte(n) fehlen: " + ", ".join(missing))
            return result
        for line_no, cells in enumerate(reader, start=2):
            if not any(c.strip() for c in cells):
                continue
            if len(result.rows) >= MAX_ROWS:
                result.file_errors.append(f"Mehr als {MAX_ROWS} Zeilen. Bitte die Datei teilen.")
                result.rows = []
                return result
            raw = {f: (cells[i] if i < len(cells) else "") for f, i in columns.items()}
            entry, errors, warnings = _build_entry(raw)
            result.rows.append(ParsedRow(line=line_no, entry=entry, errors=errors, warnings=warnings))
    except csv.Error as exc:
        result.file_errors.append(f"CSV nicht lesbar: {exc}")
        result.rows = []
    return result
