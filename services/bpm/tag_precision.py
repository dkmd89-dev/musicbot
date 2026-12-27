# services/bpm/tag_precision.py
# -*- coding: utf-8 -*-
"""
BPM Analyzer - ungenaue gueltige Tags anhand der Feinmessung (strikt lesend).

Findet Tags, die auf der richtigen Tempoebene liegen, aber um wenige BPM danebenliegen. Halb-/
Doppeltempo wird hier nie geaendert, dafuer ist die Tag-Pruefung da. Vorgeschlagen wird nur ein
Wert, fuer den `fine_tempo.exact_bpm` alle Belege hat, und nie fuer einen als richtig
vermerkten Tag.

Nachgeprueft an 45 solchen Tags (2026-12-26): Das Raster des Feinwerts passte immer besser zum
Track als das des Tags, bei 44 in jedem Drittel. Das galt auch fuer alle 18 Tags, die genau der
Referenz entsprachen; eine Referenz blockiert die Korrektur deshalb nicht, sie wird nur genannt.
"""

from __future__ import annotations

from typing import Callable, Optional

from services.bpm import cache as bcache
from services.bpm import fine_tempo, scanner, tag_reviews
from services.bpm import reference_matcher as rmatch
from services.bpm import reference_provider as rprov
from services.bpm import reference_service as rsvc
from services.bpm import reference_store as rstore
from services.bpm import service as bsvc
from services.library_repair import bpm_repairs as bpm

SOURCE = "tag_precision"  # Herkunft des Schreibauftrags, steht im Journal
_ROUNDING = 0.5           # so weit darf eine ganze Zahl vom Messwert weg sein


def precise_value(track: dict, entry: Optional[dict], review: Optional[dict]) -> Optional[int]:
    """Genauer Wert auf der Tempoebene des Tags oder None, wenn nichts zu korrigieren ist."""
    tag = track.get("existing_bpm")
    if track["existing_state"] != bpm.EXISTING_VALID or not tag or (review or {}).get("bpm") == tag:
        return None
    # Bewusst nur die strenge Feinmessung: Ein gueltiger Tag wird nie wegen der weiten Suche geaendert.
    row = bsvc.build_row(track, entry)
    exact = fine_tempo.exact_bpm(entry.get("fine")) if row["analysis"] else None
    if exact is None:
        return None
    value = fine_tempo.on_level_of(exact, tag)
    # Liegt der Messwert genau zwischen zwei ganzen Zahlen (82,5), sind beide gleich richtig.
    if value is None or any(abs(exact * k - tag) <= _ROUNDING for k in (0.25, 0.5, 1, 2)):
        return None
    return value


def build_tag_precision(scan: Optional[dict], cache: dict, reviews: dict, store: dict) -> dict:
    if scan is None:
        return {"scanned": False, "scan_id": None, "measurable": 0, "rows": []}
    entries = rprov.active_entries(store)
    index = rmatch.ReferenceIndex(entries)
    measurable, rows = 0, []
    for track in scan["tracks"]:
        entry = cache.get(track["rel"])
        measurable += bsvc.needs_precision(track, entry)
        value = precise_value(track, entry, reviews.get(track["rel"]))
        if value is None:
            continue
        ref = rsvc.reference_row(track, entry, store, index, entries)["reference"]
        rows.append({"track_id": track["id"], "rel": track["rel"], "artist": track.get("artist"),
                     "title": track.get("title"), "album": track.get("album"), "tag_bpm": track["existing_bpm"],
                     "exact_bpm": value, "reference_bpm": ref["bpm"] if ref else None})
    rows.sort(key=lambda r: (-abs(r["exact_bpm"] - r["tag_bpm"]), r["rel"]))
    return {"scanned": True, "scan_id": scan.get("scan_id"), "measurable": measurable, "rows": rows}


def current_tag_precision() -> dict:
    return build_tag_precision(scanner.load_scan(bsvc.scan_path()), bcache.load_cache(bsvc.cache_path()),
                               tag_reviews.load_reviews(), rstore.load_store())


def count_work(scan: Optional[dict], cache: dict) -> tuple:
    """(ungenaue Tags, noch zu messende Tags) fuer die Aufgabenliste, ohne den Referenzabgleich."""
    reviews = tag_reviews.load_reviews()
    tracks = [(t, cache.get(t["rel"])) for t in (scan or {}).get("tracks", [])]
    return (sum(precise_value(t, e, reviews.get(t["rel"])) is not None for t, e in tracks),
            sum(bsvc.needs_precision(t, e) for t, e in tracks))


def correction_checker() -> Callable[[dict, Optional[dict]], Optional[int]]:
    """Der Schreibpfad rechnet jeden Track damit neu und uebernimmt nichts vom Client."""
    reviews = tag_reviews.load_reviews()
    return lambda track, entry: precise_value(track, entry, reviews.get(track["rel"]))
