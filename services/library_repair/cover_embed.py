# services/library_repair/cover_embed.py
# -*- coding: utf-8 -*-
"""Sicheres manuelles Einbetten von JPEG-/PNG-Covern in MP4/M4A-Tracks.

Nur Cover-Atom (covr), kein Audio-Re-Encoding. Dry-run ist Standard.
Vor jedem Schreibvorgang: Backup außerhalb der Library, temporäre
Sibling-Kopie, Cover-Verifikation und dekodierter Audio-Essenz-Vergleich.
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image
from mutagen.mp4 import MP4, MP4Cover

from config import Config
from .executor import safety_check, _audio_essence_md5

SUPPORTED = {".m4a", ".mp4", ".m4v"}
MAX_COVER_BYTES = 15 * 1024 * 1024


class CoverEmbedError(ValueError):
    pass


def _cover_format(data: bytes) -> tuple[str, str]:
    if not data or len(data) > MAX_COVER_BYTES:
        raise CoverEmbedError("Cover fehlt oder überschreitet 15 MB.")
    try:
        import io
        with Image.open(io.BytesIO(data)) as img:
            fmt = (img.format or "").upper()
            img.verify()
    except Exception as exc:
        raise CoverEmbedError("Cover ist kein gültiges JPEG-/PNG-Bild.") from exc
    if fmt == "JPEG":
        return "JPEG", "image/jpeg"
    if fmt == "PNG":
        return "PNG", "image/png"
    raise CoverEmbedError("Nur JPEG und PNG werden unterstützt.")


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=True).relative_to(root.resolve(strict=True))
        return True
    except (OSError, ValueError):
        return False


def resolve_targets(artist: str, target: str, scope: str, library_root: Path | None = None) -> list[Path]:
    """Resolve ausschließlich Ziele innerhalb des gewählten Artist-Verzeichnisses."""
    root = Path(library_root or Config().LIBRARY_DIR).resolve()
    artist_dir = root / artist
    if not artist or Path(artist).name != artist or artist in {".", ".."}:
        raise CoverEmbedError("Ungültiger Artist.")
    if artist_dir.is_symlink() or not artist_dir.is_dir() or not _inside(artist_dir, root):
        raise CoverEmbedError("Artist-Verzeichnis nicht gefunden oder nicht sicher.")

    rel = Path(target)
    if rel.is_absolute() or any(part in {"", ".", ".."} for part in rel.parts):
        raise CoverEmbedError("Ungültiger Zielpfad.")
    # Die bestehende Artist-Übersicht liefert Track relative_path mit
    # Artist-Präfix; Albumoptionen liefern dagegen den Pfad ab Artist-Ordner.
    if rel.parts and rel.parts[0] == artist:
        rel = Path(*rel.parts[1:])
    if not rel.parts:
        raise CoverEmbedError("Leerer Zielpfad.")
    candidate = artist_dir / rel
    if candidate.is_symlink():
        raise CoverEmbedError("Symlinks sind als Cover-Ziel nicht erlaubt.")

    if scope == "track":
        targets = [candidate]
    elif scope == "album":
        # Der Album-Picker liefert den Albumordner; Singles liefern einen
        # relativen Dateipfad und werden als Ein-Track-Album behandelt.
        if candidate.is_file():
            targets = [candidate]
        elif candidate.is_dir():
            targets = sorted(
                p for p in candidate.iterdir()
                if p.is_file() and p.suffix.lower() in SUPPORTED and not p.is_symlink()
            )
        else:
            raise CoverEmbedError("Albumordner oder Single nicht gefunden.")
    else:
        raise CoverEmbedError("Ungültiger Bearbeitungsumfang.")

    if not targets:
        raise CoverEmbedError("Im gewählten Album wurden keine unterstützten Tracks gefunden.")

    for path in targets:
        if path.is_symlink() or not _inside(path, artist_dir):
            raise CoverEmbedError(f"Ziel liegt außerhalb des Artist-Verzeichnisses: {path.name}")
        reason = safety_check(path, root)
        if reason:
            raise CoverEmbedError(f"{path.name}: Safety-Prüfung: {reason}")
        if path.suffix.lower() not in SUPPORTED:
            raise CoverEmbedError(f"{path.name}: nicht unterstütztes Format.")
    return targets


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def preview_cover(artist: str, target: str, scope: str, library_root: Path | None = None) -> dict:
    paths = resolve_targets(artist, target, scope, library_root)
    return {
        "scope": scope,
        "target_count": len(paths),
        "targets": [
            {
                "file": str(p.relative_to(Path(library_root or Config().LIBRARY_DIR).resolve())),
                "has_cover": bool((MP4(p).tags or {}).get("covr")),
                "size": p.stat().st_size,
            }
            for p in paths
        ],
    }


def _write_one(path: Path, cover_data: bytes, fmt: str, backup_root: Path) -> dict:
    audio_before = _audio_essence_md5(path)
    if audio_before.startswith("ERROR"):
        raise CoverEmbedError(f"Audio-Prüfung vor dem Schreiben fehlgeschlagen: {audio_before}")

    library_root = Path(Config().LIBRARY_DIR).resolve()
    rel = path.relative_to(library_root)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = backup_root / stamp / rel
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, backup)

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=f".{path.stem}.cover-", suffix=path.suffix, dir=path.parent, delete=False
        ) as tmp:
            tmp_path = Path(tmp.name)
        shutil.copy2(path, tmp_path)

        audio = MP4(tmp_path)
        if audio.tags is None:
            audio.add_tags()
        image_format = MP4Cover.FORMAT_JPEG if fmt == "JPEG" else MP4Cover.FORMAT_PNG
        audio.tags["covr"] = [MP4Cover(cover_data, imageformat=image_format)]
        audio.save()

        saved = MP4(tmp_path).tags or {}
        covers = saved.get("covr") or []
        if len(covers) != 1 or hashlib.sha256(bytes(covers[0])).digest() != hashlib.sha256(cover_data).digest():
            raise CoverEmbedError("Cover-Verifikation fehlgeschlagen.")

        audio_after = _audio_essence_md5(tmp_path)
        if audio_after.startswith("ERROR") or audio_after != audio_before:
            raise CoverEmbedError("Audio-Essenz hat sich verändert; Original bleibt unangetastet.")

        tmp_path.replace(path)
        tmp_path = None
        return {"file": str(rel), "status": "SUCCESS", "backup": str(backup)}
    except Exception:
        # Original wurde bis zum atomaren Replace nicht verändert.
        raise
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def apply_cover(artist: str, target: str, scope: str, cover_data: bytes,
                library_root: Path | None = None) -> dict:
    fmt, mime = _cover_format(cover_data)
    paths = resolve_targets(artist, target, scope, library_root)
    root = Path(library_root or Config().LIBRARY_DIR).resolve()
    backup_root = root.parent / ".manual_cover_backups"
    outcomes = []
    for path in paths:
        try:
            outcomes.append(_write_one(path, cover_data, fmt, backup_root))
        except Exception as exc:
            outcomes.append({
                "file": str(path.relative_to(root)),
                "status": "FAILED",
                "reason": str(exc),
            })
    return {
        "scope": scope,
        "target_count": len(paths),
        "success_count": sum(o["status"] == "SUCCESS" for o in outcomes),
        "failed_count": sum(o["status"] == "FAILED" for o in outcomes),
        "mime_type": mime,
        "outcomes": outcomes,
    }
