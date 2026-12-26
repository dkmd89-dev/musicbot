# services/bpm/reference_worksheet.py
# -*- coding: utf-8 -*-
"""
Arbeitsliste fuer die manuelle Beatport-Recherche unsicherer BPM-Tracks.

Reine Aufbereitung von Scan und Analyse-Cache: es wird keine Audiodatei geoeffnet,
nichts in der Bibliothek geschrieben und kein Netzwerk angesprochen. Die
Beatport-Links sind reine Suchlinks fuer die Recherche von Hand; die Liste ruft
sie nie ab. Die Spalten `beatport_*` bleiben leer und werden vom Benutzer
ausgefuellt. Anschliessend importiert der vorhandene Referenz-Importer
(services/bpm/reference_csv.py, Arbeitsblatt-Modus) die Datei.

Ausgewaehlt werden Tracks mit aktueller Analyse, deren Ergebnis unsicher ist
(LOW_CONFIDENCE, HALF_DOUBLE_AMBIGUOUS, IMPLAUSIBLE). Die Zuordnung laeuft ueber
den stabilen Bibliothekspfad (`track_path`), nie nur ueber den Titel.
"""

from __future__ import annotations

import csv
import io
from typing import Optional
from urllib.parse import quote_plus

from services.bpm import reference_text as rt
from services.bpm import service as bsvc
from services.library_repair import bpm_repairs as bpm

DEFAULT_FILENAME = "beatport_reference_review.csv"
SEARCH_URL = "https://www.beatport.com/search/tracks?q="
DELIMITER = ";"
OPEN_STATES = (bpm.EXISTING_MISSING, bpm.EXISTING_INVALID)
UNCERTAIN_STATUSES = (bpm.STATUS_LOW_CONFIDENCE, bpm.STATUS_HALF_DOUBLE, bpm.STATUS_IMPLAUSIBLE)

COLUMNS = (
    "track_path", "artist", "title", "version", "isrc", "duration",
    "existing_bpm", "essentia_bpm", "percival_bpm", "confidence", "beat_spread",
    "beatport_search_url", "beatport_bpm", "beatport_version", "beatport_release", "beatport_isrc",
    "match_status", "review_status",
    "analysis_status", "half_double", "candidates", "track_id",
)

MATCH_NO_REFERENCE = "NO_REFERENCE"
MATCH_VERSION_CHECK = "VERSION_CHECK"
MATCH_DUPLICATE_KEY = "DUPLICATE_KEY"
REVIEW_OPEN = "OPEN"

# 2:1 mit 12 % Toleranz, wie die Half-/Double-Erkennung in bpm_repairs.
_RATIO_TOLERANCE = 2.0 * bpm.HALF_DOUBLE_TOLERANCE


def _num(value, digits: int) -> str:
    """Dezimalkomma, damit deutsche Tabellenkalkulationen die Zahl nicht als Datum lesen."""
    try:
        return f"{float(value):.{digits}f}".replace(".", ",")
    except (TypeError, ValueError):
        return ""


def _duration(seconds) -> str:
    try:
        total = int(round(float(seconds)))
    except (TypeError, ValueError):
        return ""
    return f"{total // 60}:{total % 60:02d}"


def _guard(text: str) -> str:
    """Schuetzt Textzellen vor Formel-Injektion in Tabellenkalkulationen. Der Importer
    entfernt den Apostroph wieder (reference_csv._unguard)."""
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def _half_double(row: dict) -> bool:
    a = row["analysis"]
    if a["status"] == bpm.STATUS_HALF_DOUBLE:
        return True
    values = [v for v in (a.get("raw_bpm"), a.get("secondary_bpm"), row.get("existing_bpm")) if v]
    for i, x in enumerate(values):
        for y in values[i + 1:]:
            if abs(max(x, y) / min(x, y) - 2.0) <= _RATIO_TOLERANCE:
                return True
    return False


def _search_url(artist: str, base_title: str, version: str) -> str:
    query = " ".join(p for p in (artist, base_title, version) if p)
    return SEARCH_URL + quote_plus(query)


def select_uncertain(scan: dict, cache: dict, open_only: bool = False) -> tuple:
    """(Zeilen, Zaehler). Zeilen: bsvc.build_row je unsicherem Track, ohne doppelte Pfade.

    `open_only`: nur Tracks ohne gueltigen BPM-Wert, die nicht zur Sammelfreigabe bereitstehen,
    auch wenn nur die Segmentpruefung sie zurueckhaelt."""
    rows, seen = [], set()
    counts = {"tracks": 0, "uncertain": 0, "no_current_analysis": 0, "failed": 0, "duplicate_path": 0}
    for track in scan.get("tracks", []):
        counts["tracks"] += 1
        rel = track.get("rel")
        if open_only and track.get("existing_state") not in OPEN_STATES:
            continue
        if rel in seen:
            counts["duplicate_path"] += 1
            continue
        seen.add(rel)
        row = bsvc.build_row(track, cache.get(rel))
        analysis = row.get("analysis")
        if analysis is None:
            counts["no_current_analysis"] += 1
            continue
        if analysis["status"] == bpm.STATUS_FAILED:
            counts["failed"] += 1
        elif analysis["status"] in UNCERTAIN_STATUSES or (open_only and not row["bulk_eligible"]):
            row["_duration"] = track.get("duration")
            row["_isrc"] = rt.norm_isrc(track.get("isrc")) or ""
            rows.append(row)
    counts["uncertain"] = len(rows)
    return rows, counts


def build_worksheet(scan: dict, cache: dict, open_only: bool = False) -> dict:
    """Arbeitsliste samt Zusammenfassung. `rows` sind Dicts mit den Schluesseln aus COLUMNS."""
    selected, counts = select_uncertain(scan, cache, open_only)
    prepared = []
    keys: dict = {}
    for row in selected:
        base, version = rt.split_title_display(row.get("title"))
        key = (tuple(sorted(rt.artist_set(row.get("artist")))), rt.norm_text(base), rt.norm_version(version))
        keys[key] = keys.get(key, 0) + 1
        prepared.append((row, base, version, key))

    out = []
    for row, base, version, key in prepared:
        a = row["analysis"]
        artist = rt.clean(row.get("artist"), 300)
        if keys[key] > 1:
            match = MATCH_DUPLICATE_KEY
        elif version:
            match = MATCH_VERSION_CHECK
        else:
            match = MATCH_NO_REFERENCE
        out.append({
            "track_path": _guard(row["rel"]), "artist": _guard(artist), "title": _guard(base),
            "version": _guard(version), "isrc": row["_isrc"], "duration": _duration(row["_duration"]),
            "existing_bpm": "" if row.get("existing_bpm") is None else str(row["existing_bpm"]),
            "essentia_bpm": _num(a.get("raw_bpm"), 2), "percival_bpm": _num(a.get("secondary_bpm"), 2),
            "confidence": _num(a.get("confidence"), 2), "beat_spread": _num(a.get("beat_cv"), 3),
            "beatport_search_url": _search_url(artist, base, version),
            "beatport_bpm": "", "beatport_version": "", "beatport_release": "", "beatport_isrc": "",
            "match_status": match, "review_status": REVIEW_OPEN,
            "analysis_status": a["status"], "half_double": "ja" if _half_double(row) else "nein",
            "candidates": "|".join(str(c) for c in a.get("candidates") or []),
            "track_id": row["track_id"],
        })
    summary = {
        **counts,
        "complete_metadata": sum(1 for r in out if r["artist"] and r["title"] and r["duration"]),
        "without_isrc": sum(1 for r in out if not r["isrc"]),
        "with_analysis_values": sum(1 for r in out if r["essentia_bpm"]),
        "with_search_link": sum(1 for r in out if r["beatport_search_url"].startswith(SEARCH_URL)),
        "half_double": sum(1 for r in out if r["half_double"] == "ja"),
        "duplicate_keys": sum(1 for r in out if r["match_status"] == MATCH_DUPLICATE_KEY),
        "version_check": sum(1 for r in out if r["match_status"] == MATCH_VERSION_CHECK),
    }
    return {"rows": out, "summary": summary}


def render_csv(rows: list) -> str:
    """CSV mit Semikolon und BOM: oeffnet in Excel und LibreOffice mit Umlauten korrekt."""
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=COLUMNS, delimiter=DELIMITER, lineterminator="\r\n",
                            quoting=csv.QUOTE_MINIMAL)
    writer.writeheader()
    writer.writerows(rows)
    return "\ufeff" + buf.getvalue()


def build_csv_text(scan: Optional[dict], cache: dict, open_only: bool = False) -> tuple:
    """(CSV-Text, Zusammenfassung); ohne Scan eine leere Liste mit nur der Kopfzeile."""
    result = build_worksheet(scan or {"tracks": []}, cache, open_only)
    return render_csv(result["rows"]), result["summary"]
