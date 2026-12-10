#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Manuelles Einbetten von Cover-Art in MusicBot-Audiodateien.

Beispiele:
  # Vorschau fuer einen Track (Standard: DRY-RUN)
  python scripts/embed_cover.py --track "/library/Artist/Album/01 - Titel.m4a" --cover "/tmp/cover.jpg"

  # Track tatsaechlich aendern
  python scripts/embed_cover.py --track "/library/Artist/Album/01 - Titel.m4a" --cover "/tmp/cover.jpg" --apply

  # Dasselbe Cover in alle unterstuetzten Dateien eines Album-Ordners einbetten
  python scripts/embed_cover.py --album-dir "/library/Artist/Album" --cover "/tmp/cover.jpg" --apply

Sicherheitsmodell:
- DRY-RUN ist Default; Schreiben nur mit --apply.
- Ziel muss innerhalb der konfigurierten Library liegen.
- Nur MP4/M4A-Container, kein Audio-Re-Encoding.
- Vorher/Nachher-Audio-Essenz wird via FFmpeg verglichen; bei Abweichung
  wird die Originaldatei nicht ersetzt.
- Vor dem atomaren Replace wird ein Backup ausserhalb der Library angelegt.
- Es werden ausschliesslich Cover-Atome (covr) ersetzt.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

SUPPORTED_EXTENSIONS = frozenset({".m4a", ".mp4", ".m4v"})


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _audio_essence_md5(path: Path, timeout: int = 180) -> str:
    """Hash des dekodierten Audio-Streams; Tags/Container bleiben aussen vor."""
    result = subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-i", str(path),
            "-map", "0:a", "-f", "md5", "-",
        ],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=True,
        stdin=subprocess.DEVNULL,
    )
    value = (result.stdout or result.stderr).strip()
    if not value.startswith("MD5="):
        raise RuntimeError(f"Unerwartete FFmpeg-MD5-Ausgabe: {value[:160]!r}")
    return value


def _validate_cover(cover_path: Path):
    from PIL import Image
    from mutagen.mp4 import MP4Cover

    if cover_path.is_symlink() or not cover_path.is_file():
        raise ValueError(f"Cover ist keine regulaere Datei: {cover_path}")

    with Image.open(cover_path) as image:
        image.verify()
        image_format = (image.format or "").upper()

    if image_format == "JPEG":
        image_format_tag = MP4Cover.FORMAT_JPEG
    elif image_format == "PNG":
        image_format_tag = MP4Cover.FORMAT_PNG
    else:
        raise ValueError(
            f"Nicht unterstuetztes Cover-Format {image_format!r}; erlaubt: JPEG, PNG."
        )

    data = cover_path.read_bytes()
    if not data:
        raise ValueError("Cover-Datei ist leer.")
    return data, image_format_tag


def _safe_target(path: Path, library_root: Path):
    if path.is_symlink():
        return None, "Symlink-Ziel wird nicht bearbeitet."
    try:
        resolved = path.resolve(strict=True)
        root = library_root.resolve(strict=True)
    except OSError as exc:
        return None, f"Pfad nicht aufloesbar: {exc}"

    if root != resolved and root not in resolved.parents:
        return None, f"Ziel liegt ausserhalb der Library: {resolved}"
    if not resolved.is_file():
        return None, "Ziel ist keine regulaere Datei."
    if resolved.suffix.lower() not in SUPPORTED_EXTENSIONS:
        return None, f"Nicht unterstuetztes Format: {resolved.suffix}"
    if resolved.stat().st_size <= 0:
        return None, "Audiodatei ist leer."
    return resolved, None


def _backup_path(source: Path, library_root: Path, backup_root: Path) -> Path:
    relative = source.relative_to(library_root)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    candidate = backup_root / stamp / relative
    if candidate.exists():
        candidate = candidate.with_name(
            f"{candidate.stem}_{time.time_ns()}{candidate.suffix}"
        )
    return candidate


def _embed_one(
    source: Path,
    cover_bytes: bytes,
    cover_format,
    library_root: Path,
    backup_root: Path,
    *,
    apply: bool,
):
    from mutagen.mp4 import MP4, MP4Cover

    target, reason = _safe_target(source, library_root)
    if reason:
        return "SKIPPED", reason
    assert target is not None

    try:
        audio = MP4(target)
        current = (audio.tags or {}).get("covr", [])
        current_hash = hashlib.sha256(bytes(current[0])).hexdigest() if current else None
        new_hash = hashlib.sha256(cover_bytes).hexdigest()
        if current_hash == new_hash:
            return "UNCHANGED", "Dieses Cover ist bereits eingebettet."

        if not apply:
            state = "ersetzen" if current else "einbetten"
            return "DRY_RUN", f"Cover wuerde {state}: {target}"

        audio_before = _audio_essence_md5(target)
        temp = target.with_name(
            f".{target.stem}.cover_tmp_{time.time_ns()}{target.suffix}"
        )
        try:
            shutil.copy2(target, temp)
            edited = MP4(temp)
            if edited.tags is None:
                edited.add_tags()
            edited["covr"] = [MP4Cover(cover_bytes, imageformat=cover_format)]
            edited.save()

            audio_after = _audio_essence_md5(temp)
            if audio_after != audio_before:
                raise RuntimeError(
                    "Audio-Essenz hat sich veraendert; Original bleibt unangetastet."
                )

            check = MP4(temp)
            written = (check.tags or {}).get("covr", [])
            if not written or hashlib.sha256(bytes(written[0])).hexdigest() != new_hash:
                raise RuntimeError("Cover-Verifikation fehlgeschlagen.")

            backup = _backup_path(target, library_root, backup_root)
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup)
            if _sha256(backup) != _sha256(target):
                raise RuntimeError(f"Backup-Pruefung fehlgeschlagen: {backup}")

            temp.replace(target)
            return "SUCCESS", f"Cover eingebettet; Backup: {backup}"
        finally:
            temp.unlink(missing_ok=True)
    except Exception as exc:  # noqa: BLE001
        return "FAILED", f"{type(exc).__name__}: {exc}"


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Cover manuell in einen Track oder Album-Ordner einbetten."
    )
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--track", help="Einzelne Audiodatei innerhalb der Library.")
    scope.add_argument("--album-dir", help="Album-Ordner; Suche nur direkt in diesem Ordner.")
    parser.add_argument("--cover", required=True, help="Quelldatei (JPEG oder PNG).")
    parser.add_argument(
        "--library", default=None,
        help="Library-Wurzel (Default: config.Config.LIBRARY_DIR).",
    )
    parser.add_argument(
        "--backup-dir", default=None,
        help="Backup-Ziel ausserhalb der Library (Default: <library-parent>/.manual_cover_backups).",
    )
    parser.add_argument(
        "--apply", action="store_true",
        help="Aenderungen schreiben. Ohne dieses Flag nur Vorschau (DRY-RUN).",
    )
    args = parser.parse_args(argv)

    try:
        from config import Config

        library_root = Path(args.library) if args.library else Path(Config.LIBRARY_DIR)
        library_root = library_root.resolve(strict=True)
        if not library_root.is_dir():
            raise NotADirectoryError(f"Library ist kein Verzeichnis: {library_root}")

        cover_path = Path(args.cover).expanduser()
        cover_bytes, cover_format = _validate_cover(cover_path)
        backup_root = (
            Path(args.backup_dir).expanduser()
            if args.backup_dir
            else library_root.parent / ".manual_cover_backups"
        )
        backup_root = backup_root.resolve()
        if backup_root == library_root or library_root in backup_root.parents:
            raise ValueError("Backup-Verzeichnis muss ausserhalb der Library liegen.")

        if args.track:
            candidates = [Path(args.track).expanduser()]
        else:
            album_dir = Path(args.album_dir).expanduser()
            if album_dir.is_symlink():
                raise ValueError("Album-Ordner darf kein Symlink sein.")
            album_dir = album_dir.resolve(strict=True)
            if album_dir != library_root and library_root not in album_dir.parents:
                raise ValueError("Album-Ordner liegt ausserhalb der Library.")
            if not album_dir.is_dir():
                raise NotADirectoryError(f"Album-Ordner nicht gefunden: {album_dir}")
            candidates = sorted(
                p for p in album_dir.iterdir()
                if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
            )

        if not candidates:
            print("Keine unterstuetzten Audiodateien gefunden.")
            return 1

        print(f"Modus: {'APPLY' if args.apply else 'DRY-RUN'}")
        print(f"Library: {library_root}")
        print(f"Cover: {cover_path} ({len(cover_bytes)} Bytes)")
        print(f"Zieldateien: {len(candidates)}")
        print("-" * 72)

        counts: dict[str, int] = {}
        for candidate in candidates:
            status, detail = _embed_one(
                candidate, cover_bytes, cover_format, library_root, backup_root,
                apply=args.apply,
            )
            counts[status] = counts.get(status, 0) + 1
            print(f"[{status}] {candidate}: {detail}")

        print("-" * 72)
        print(" | ".join(f"{key}: {value}" for key, value in sorted(counts.items())))
        if counts.get("FAILED") or counts.get("SKIPPED"):
            return 2
        return 0
    except KeyboardInterrupt:
        print("\nAbgebrochen.", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"FEHLER: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
