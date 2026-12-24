# -*- coding: utf-8 -*-
"""Gemeinsame Testdaten: kleine Mapping-Dateien und eine Navidrome-DB mit Genre-Tags."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import yaml

HIERARCHY = {
    "Pop": None, "Electronic": None, "Hip Hop": None, "Indie": None,
    "Indie Pop": "Pop", "Techno": "Electronic", "Pop Rock": "Pop",
    "Deutscher Pop": "Pop", "Chillwave": "Electronic", "Synthpop": "Pop",
    "Orchester": None,
}
ALIASES = {
    "pop": "Pop", "indie": "Indie", "techno": "Techno", "electronic": "Electronic",
    "hip hop": "Hip Hop", "hiphop": "Hip Hop", "rap music": "Hip Hop",
    "deutschpop": "Deutscher Pop", "german pop": "Deutscher Pop", "poprock": "Pop Rock",
    "indie pop": "Indie",  # exakter Alias auf ein flacheres Genre: Laufzeit-Konflikt
    "deutscher strassenrap": "Hip Hop", "deutscher straßenrap": "Deutscher Pop",
}
FILTERS = ["rock", "pop"]


def write_mappings(mapping_dir: Path, **overrides) -> Path:
    mapping_dir.mkdir(parents=True, exist_ok=True)
    data = {
        "genre_hierarchy.yaml": {"GENRE_HIERARCHY": overrides.get("hierarchy", HIERARCHY)},
        "genre_aliases.yaml": {"GENRE_ALIASES": overrides.get("aliases", ALIASES)},
        "genre_filters.yaml": {"IGNORE_SECONDARY": overrides.get("filters", FILTERS)},
        "artist_genre.yaml": {"ARTIST_GENRE_MAP": overrides.get("artists", {})},
        "channel_genre.yaml": {"CHANNEL_GENRE_MAP": overrides.get("channels", {})},
    }
    for name, content in data.items():
        (mapping_dir / name).write_text(
            yaml.safe_dump(content, allow_unicode=True, sort_keys=False), encoding="utf-8")
    (mapping_dir / "auto_learned_genre.json").write_text(
        json.dumps({"ARTIST_GENRE_MAP": overrides.get("learned", {})}), encoding="utf-8")
    return mapping_dir


def write_navidrome_db(path: Path, tracks) -> Path:
    """`tracks`: (Genres, Artist, Album) oder (Genres, Artist, Album, missing)."""
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE media_file (id TEXT, album_id TEXT, artist TEXT, album_artist TEXT,"
               " missing BOOLEAN, tags JSONB, title TEXT)")
    for index, track in enumerate(tracks):
        genres, artist, album = track[:3]
        tags = json.dumps({"genre": [{"id": g, "value": g} for g in genres]})
        db.execute("INSERT INTO media_file VALUES (?,?,?,?,?,?,?)",
                   (f"t{index}", album, artist, artist, track[3] if len(track) > 3 else 0, tags, f"Titel {index}"))
    db.commit()
    db.close()
    return path
