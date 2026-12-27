# services/bpm/next_steps.py
# -*- coding: utf-8 -*-
"""
Offene Aufgaben des BPM Analyzers in empfohlener Reihenfolge.

Zaehlt nur, was Scan, Analyse-Cache und Tag-Pruefung bereits hergeben, und entscheidet
nichts ueber einzelne Tracks. Der erste Eintrag ist der naechste Schritt. Rein lesend.
"""

from __future__ import annotations

from typing import Optional

from services.bpm import tag_audit, tag_verdict

SCAN = "SCAN"                              # noch kein Scan
ANALYSE_OPEN = "ANALYSE_OPEN"              # ohne BPM und ohne aktuelle Analyse
MEASURE_TAGS = "MEASURE_TAGS"              # vorhandene Tags, denen eine Messung fehlt
RELEASE_READY = "RELEASE_READY"            # Sammelfreigabe moeglich
TAG_CONFLICTS = "TAG_CONFLICTS"            # Referenz widerspricht dem Tag
DISAGREEMENTS = "DISAGREEMENTS"            # sichere Analyse widerspricht dem Tag
TAG_PRECISION = "TAG_PRECISION"            # Tag liegt wenige BPM neben der Feinmessung
TAG_CHANGE = "TAG_CHANGE"                  # ein anderer Wert ist wahrscheinlicher
CONFIRM_PLAUSIBLE = "CONFIRM_PLAUSIBLE"    # Takt passt, gesammelt als richtig vermerkbar
STALE_ANALYSES = "STALE_ANALYSES"          # Datei seit der Analyse geaendert
REVIEW_OPEN = "REVIEW_OPEN"                # ohne BPM, Einzelentscheidung noetig
TAG_REVIEW = "TAG_REVIEW"                  # uebrige unsichere Tags


def build_next_steps(overview: dict, groups: Optional[dict], audit: dict, imprecise: int = 0,
                     measurable: int = 0) -> dict:
    """`overview` aus build_overview, `groups` aus build_preview, `audit` aus build_tag_audit,
    `imprecise` und `measurable` aus tag_precision.count_work.

    Liefert {"steps": [{"code", "count"}], "open_conflicts", "open_reviews"}; Schritte ohne Arbeit entfallen."""
    if not overview["scanned"]:
        return {"steps": [{"code": SCAN, "count": 0}], "open_conflicts": 0, "open_reviews": 0}
    groups = groups or {}
    unreviewed = [r for r in audit["rows"] if r["open"]]
    conflicts = sum(r["audit_level"] == tag_audit.LEVEL_REFERENCE_CONFLICT for r in unreviewed)
    changes = sum(r["verdict"]["state"] == tag_verdict.CHANGE and r["audit_level"] != tag_audit.LEVEL_REFERENCE_CONFLICT
                  for r in unreviewed)
    plausible = sum(r["verdict"]["state"] == tag_verdict.PLAUSIBLE for r in unreviewed)
    counts = (
        (ANALYSE_OPEN, overview["pending"]),
        (MEASURE_TAGS, measurable),
        (RELEASE_READY, groups.get("ready", 0)),
        (TAG_CONFLICTS, conflicts),
        (DISAGREEMENTS, overview["disagreements"]),
        (TAG_PRECISION, imprecise),
        (TAG_CHANGE, changes),
        (CONFIRM_PLAUSIBLE, plausible),
        (STALE_ANALYSES, overview["stale"]),
        (REVIEW_OPEN, groups.get("review", 0)),
        (TAG_REVIEW, len(unreviewed) - conflicts - changes - plausible),
    )
    return {"steps": [{"code": code, "count": n} for code, n in counts if n > 0],
            "open_conflicts": conflicts, "open_reviews": len(unreviewed)}
