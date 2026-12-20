# services/bpm/scanner.py
# -*- coding: utf-8 -*-
"""
Library-Scan fuer den BPM Analyzer: liest NUR den tmpo-Wert und ein paar
Anzeige-Tags jeder .m4a-Datei (mutagen, kein Audio-Dekodieren, kein Schreiben).

Ignoriert versteckte Ordner/Dateien (u. a. Backup- und temp-Dateien) und
Symlinks. Das Ergebnis ist ein Schnappschuss; die Track-ID ist ein stabiler
Hash des relativen Pfads.
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from services.bpm import reference_text as rt
from services.library_repair import bpm_repairs as bpm
from services.library_repair.run_tracking import write_json_atomic

STATE_UNREADABLE = "UNREADABLE"
SUFFIX = ".m4a"


def track_id_for(rel: str) -> str:
    return hashlib.sha1(rel.encode("utf-8")).hexdigest()[:16]


def _first(tags, *keys) -> Optional[str]:
    for k in keys:
        v = tags.get(k) if tags is not None else None
        if v:
            return str(v[0])
    return None


def _isrc(tags) -> Optional[str]:
    """ISRC aus dem Freiform-Atom (nur lesen); ungueltige Werte werden ignoriert."""
    if tags is None:
        return None
    raw = tags.get("----:com.apple.iTunes:ISRC")
    if not raw:
        return None
    first = raw[0]
    text = bytes(first).decode("utf-8", "ignore") if isinstance(first, (bytes, bytearray)) else str(first)
    return rt.norm_isrc(text)


def _duration(mp4) -> Optional[float]:
    length = getattr(getattr(mp4, "info", None), "length", None)
    return round(float(length), 2) if length else None


def _iter_files(root: Path):
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            if name.startswith(".") or not name.lower().endswith(SUFFIX):
                continue
            p = Path(dirpath) / name
            if not p.is_symlink():
                yield p


def _read_track(root: Path, path: Path) -> dict:
    from mutagen.mp4 import MP4

    rel = path.relative_to(root).as_posix()
    st = path.stat()
    rec = {
        "id": track_id_for(rel), "rel": rel, "size": st.st_size, "mtime_ns": st.st_mtime_ns,
        "artist": None, "title": None, "album": None, "isrc": None, "duration": None,
        "existing_state": STATE_UNREADABLE, "existing_bpm": None, "read_error": None,
    }
    try:
        mp4 = MP4(path)
        tags = mp4.tags
    except Exception as e:  # noqa: BLE001
        rec["read_error"] = str(e)[:200]
        return rec
    existing = bpm.classify_existing(None if tags is None else tags.get("tmpo"))
    rec.update(
        artist=_first(tags, "\xa9ART", "aART"), title=_first(tags, "\xa9nam"),
        album=_first(tags, "\xa9alb"), existing_state=existing.state, existing_bpm=existing.value,
        isrc=_isrc(tags), duration=_duration(mp4),
    )
    return rec


def _counts(tracks: list) -> dict:
    return {
        "total": len(tracks),
        "valid": sum(t["existing_state"] == bpm.EXISTING_VALID for t in tracks),
        "missing": sum(t["existing_state"] == bpm.EXISTING_MISSING for t in tracks),
        "invalid": sum(t["existing_state"] == bpm.EXISTING_INVALID for t in tracks),
        "unreadable": sum(t["existing_state"] == STATE_UNREADABLE for t in tracks),
    }


def refresh_tracks(scan: dict, root: Path, rels: list) -> dict:
    """Liest einzelne Tracks erneut (rein lesend), z. B. nach einem Schreibvorgang,
    damit Scan-Schnappschuss und Dateistand uebereinstimmen."""
    root = Path(root)
    wanted = set(rels)
    for i, t in enumerate(scan["tracks"]):
        if t["rel"] in wanted:
            try:
                scan["tracks"][i] = _read_track(root, root / t["rel"])
            except OSError:
                pass
    scan["counts"] = _counts(scan["tracks"])
    return scan


def scan_library(root: Path, *, progress: Optional[Callable[[int, int], None]] = None) -> dict:
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(f"Library nicht gefunden: {root}")
    files = list(_iter_files(root))
    total = len(files)
    tracks = []
    for i, path in enumerate(files, 1):
        try:
            tracks.append(_read_track(root, path))
        except OSError:
            pass  # Datei waehrend des Scans verschwunden
        if progress and (i % 50 == 0 or i == total):
            progress(i, total)
    counts = _counts(tracks)
    return {
        "scan_id": str(uuid.uuid4()),
        "scanned_at": datetime.now(timezone.utc).isoformat(),
        "library_root": str(root),
        "tracks": tracks,
        "counts": counts,
    }


def save_scan(path: Path, scan: dict) -> None:
    write_json_atomic(Path(path), scan)


def load_scan(path: Path) -> Optional[dict]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("tracks"), list) else None
