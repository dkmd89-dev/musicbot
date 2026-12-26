# services/bpm/tag_reviews.py
# -*- coding: utf-8 -*-
"""
Vom Benutzer als richtig bestaetigte BPM-Tags (Tag-Pruefung).

Eine Bestaetigung ist eine Notiz: sie aendert weder Audiodatei noch Analyse. Sie
gilt nur, solange der Tag den bestaetigten Wert traegt.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from services.library_repair.run_tracking import data_dir, now_iso, write_json_atomic

FILENAME = "bpm_tag_reviews.json"
VERSION = 1
# Lesen, Aendern und Schreiben gehoeren zusammen: Einzel- und Sammelvermerk laufen in verschiedenen Threads.
_lock = threading.Lock()


def reviews_path() -> Path:
    return data_dir() / FILENAME


def load_reviews() -> dict:
    """rel -> {bpm, reviewed_at, user}; leer, wenn die Datei fehlt oder unbrauchbar ist."""
    try:
        data = json.loads(reviews_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("version") != VERSION:
        return {}
    reviews = data.get("reviews")
    return reviews if isinstance(reviews, dict) else {}


def set_review(rel: str, bpm: int, user: str, reviewed: bool) -> None:
    with _lock:
        reviews = load_reviews()
        if reviewed:
            reviews[rel] = {"bpm": bpm, "reviewed_at": now_iso(), "user": user}
        else:
            reviews.pop(rel, None)
        write_json_atomic(reviews_path(), {"version": VERSION, "reviews": reviews})


def add_reviews(tags: dict, user: str) -> None:
    """Vermerkt mehrere Tags (rel -> BPM) in einem Schreibvorgang als richtig."""
    if not tags:
        return
    at = now_iso()
    with _lock:
        reviews = load_reviews()
        reviews.update({rel: {"bpm": bpm, "reviewed_at": at, "user": user} for rel, bpm in tags.items()})
        write_json_atomic(reviews_path(), {"version": VERSION, "reviews": reviews})
