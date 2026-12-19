# services/library_repair/executor.py
# -*- coding: utf-8 -*-
"""
Repair Executor — Level 1 (SAFE_AUTOMATIC), Tag-Reparaturen.

Prompt Abschnitt 13/14/15/17: DRY-RUN ist Default; jede Änderung durchläuft
eine Safety-Prüfung; jede Änderung wird mit Before/After + Backup + Journal
dokumentiert; die Audio-Essenz wird vor/nach verglichen (ein Tag-Schreib-
vorgang darf den Ton nicht verändern).

Nur die vier deterministischen, verlustfreien Tag-Fixes:

  GENRE_DELIMITER_INCONSISTENT   ©gen:  ' / ' -> '; '
  MULTI_ARTIST_SUSPICIOUS        ©ART + ARTISTS-Freeform kanonisch splitten
  MULTI_ARTIST_INCONSISTENT      ©ART an gesplittete ARTISTS-Liste angleichen
  MULTI_ARTIST_DUPLICATE         doppelten Namen entfernen
  META_ALBUM_ARTIST_MISSING      aART = Haupt-Artist
  ALBUM_ARTIST_INCONSISTENT      aART aller Tracks = Verzeichnis-Artist

KEIN Rename (separater L1-Schritt), KEIN externer Dienst, KEIN Re-Encoding.
Der eigentliche Schreibvorgang: auf einer temporären Sibling-Kopie taggen,
erst bei erfolgreicher Verifikation atomar per Path.replace() übernehmen —
dasselbe Muster wie services/metadata/tag_writer.py.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from . import (
    cover_repairs,
    external_metadata,
    rename_repairs,
    replaygain_repairs,
    tag_repairs,
)
from . import artist as artist_domain
from . import genre as genre_domain
from .journal import JournalEntry, RepairJournal
from .models import RepairCandidate

_ARTISTS_FREEFORM_ATOM = "----:com.apple.iTunes:ARTISTS"
_SUPPORTED = (".m4a", ".mp4", ".m4v")


def _blank(v) -> bool:
    return v is None or not str(v).strip()


# Welche Issue-Codes dieser Executor bearbeitet (Rest wird übersprungen).
L1_TAG_CODES = frozenset(
    {
        "GENRE_DELIMITER_INCONSISTENT",
        "MULTI_ARTIST_SUSPICIOUS",
        "MULTI_ARTIST_INCONSISTENT",
        "MULTI_ARTIST_DUPLICATE",
        "META_ALBUM_ARTIST_MISSING",
        "ALBUM_ARTIST_INCONSISTENT",
        "META_TRACK_NUMBER_MISSING",
    }
)

# Level-1-Codes, die NUR bei ausdruecklichem --issue <CODE> laufen, nie im
# Default-Lauf (--level SAFE_AUTOMATIC / MusicBot Doctor).
L1_OPT_IN_TAG_CODES = frozenset({"META_TRACK_NUMBER_MISSING"})

L1_RENAME_CODES = frozenset(
    {
        "FILENAME_TITLE_MISMATCH",
        "FILENAME_SUSPICIOUS",
    }
)

# Library-Maintenance-Actions (ARCH-032 Phase 2): KEIN Health-Issue-Code,
# NICHT Teil von services.library_health.issues.ALL_CODES — diese drei
# Aktionen sind Command-getrieben (Artist waehlen -> Aktion ausfuehren),
# nicht Finding-getrieben (ARCH-031 B.1/ADR-0001). Die Strings dienen
# ausschliesslich als ExecOutcome.issue_code/Journal-Label.
MAINTENANCE_ACTION_CODES = frozenset(
    {
        "ARTIST_CASING",
        "LEGACY_GENRE_ATOM_PRESENT",
        "SET_GENRE",
        "ARTIST_MANUAL_RENAME",
        "TITLE_MANUAL_EDIT",
        "ALBUM_MANUAL_EDIT",
        "ALBUM_ARTIST_MANUAL_EDIT",
        "YEAR_MANUAL_EDIT",
        "TRACK_NUMBER_MANUAL_EDIT",
        "FEATURE_ARTISTS_MANUAL_EDIT",
    }
)


@dataclass
class ExecOutcome:
    file: str
    issue_code: str
    action: str
    status: str  # SUCCESS | FAILED | SKIPPED | DRY_RUN
    before: dict = field(default_factory=dict)
    after: dict = field(default_factory=dict)
    reason: Optional[str] = None
    backup_path: Optional[str] = None
    artist: Optional[str] = None
    album: Optional[str] = None


# ─────────────────────────────────────────────────────────────────────────
# Safety (Prompt Abschnitt 14)
# ─────────────────────────────────────────────────────────────────────────


def safety_check(path: Path, library_root: Path) -> Optional[str]:
    """Gibt einen Ablehnungsgrund zurück oder None, wenn die Datei sicher
    bearbeitet werden darf."""
    try:
        if path.is_symlink():
            return "Symlink"
        resolved = path.resolve(strict=True)
    except OSError as e:
        return f"nicht auflösbar ({e})"
    root = library_root.resolve()
    if root != resolved and root not in resolved.parents:
        return f"außerhalb der Library ({resolved})"
    if not resolved.is_file():
        return "kein reguläres File"
    if resolved.suffix.lower() not in _SUPPORTED:
        return f"nicht unterstütztes Format ({resolved.suffix})"
    try:
        if resolved.stat().st_size == 0:
            return "leere Datei"
    except OSError as e:
        return f"stat fehlgeschlagen ({e})"
    return None


# ─────────────────────────────────────────────────────────────────────────
# Hashes
# ─────────────────────────────────────────────────────────────────────────


def _sha256(path: Path) -> Optional[str]:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _audio_essence_md5(path: Path) -> str:
    """Hasht NUR den dekodierten Audio-Stream (kein Container/Tags) —
    verbindlicher Beweis, dass der Tag-Schreibvorgang den Ton nicht
    verändert hat."""
    try:
        r = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a", "-f", "md5", "-"],
            capture_output=True,
            text=True,
            timeout=120,
            check=True,
        )
        return (r.stdout or r.stderr).strip()
    except Exception as e:  # noqa: BLE001
        return f"ERROR: {e}"


# ─────────────────────────────────────────────────────────────────────────
# Tag-Lesen/-Schreiben (nur die betroffenen Atome)
# ─────────────────────────────────────────────────────────────────────────


def _read_atoms(path: Path) -> dict:
    from mutagen.mp4 import MP4

    tags = MP4(path).tags or {}

    def _txt(values):
        return [
            v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)
            for v in (values or [])
        ]

    return {
        "genre": _txt(tags.get("©gen")),
        "artist": _txt(tags.get("©ART")),
        "album_artist": _txt(tags.get("aART")),
        "artists_freeform": _txt(tags.get(_ARTISTS_FREEFORM_ATOM)),
        "track_number": list(tags.get("trkn") or []),
    }


def _compute_repair(
    code: str, cur: dict, directory_artist: Optional[str]
) -> Optional[dict]:
    """Neue Atom-Werte oder None (nichts zu tun / nicht eindeutig)."""
    if code == "GENRE_DELIMITER_INCONSISTENT":
        raw = cur["genre"][0] if cur["genre"] else None
        new = tag_repairs.repair_genre_delimiter(raw)
        return {"genre": [new]} if new is not None else None

    if code in (
        "MULTI_ARTIST_SUSPICIOUS",
        "MULTI_ARTIST_INCONSISTENT",
        "MULTI_ARTIST_DUPLICATE",
    ):
        res = tag_repairs.repair_multi_artist(cur["artist"], cur["artists_freeform"])
        if res is None:
            return None
        new_primary, new_freeform = res
        return {"artist": new_primary, "artists_freeform": new_freeform}

    if code in ("META_ALBUM_ARTIST_MISSING", "ALBUM_ARTIST_INCONSISTENT"):
        cur_aa = cur["album_artist"][0] if cur["album_artist"] else None
        new_aa = tag_repairs.repair_album_artist(
            cur_aa, cur["artist"], directory_artist=directory_artist
        )
        return {"album_artist": [new_aa]} if new_aa is not None else None

    if code == "META_TRACK_NUMBER_MISSING":
        new_trkn = tag_repairs.repair_track_number(cur["track_number"])
        return {"track_number": new_trkn} if new_trkn is not None else None

    return None


def _write_atoms(src: Path, new_atoms: dict) -> Path:
    """Auf einer temporären Sibling-Kopie schreiben, Pfad zurückgeben
    (noch NICHT übernommen)."""
    from mutagen.mp4 import MP4, MP4FreeForm

    tmp = src.with_name(f".{src.stem}.repairtmp_{int(time.time() * 1000)}{src.suffix}")
    shutil.copy2(src, tmp)
    audio = MP4(tmp)
    if "genre" in new_atoms:
        audio["©gen"] = list(new_atoms["genre"])
    if "artist" in new_atoms:
        audio["©ART"] = list(new_atoms["artist"])
    if "artists_freeform" in new_atoms:
        vals = new_atoms["artists_freeform"]
        if vals:
            audio[_ARTISTS_FREEFORM_ATOM] = [
                MP4FreeForm(v.encode("utf-8")) for v in vals
            ]
        elif _ARTISTS_FREEFORM_ATOM in audio:
            del audio[_ARTISTS_FREEFORM_ATOM]
    if "album_artist" in new_atoms:
        audio["aART"] = list(new_atoms["album_artist"])
    if "track_number" in new_atoms:
        audio["trkn"] = list(new_atoms["track_number"])
    audio.save()
    return tmp


# ─────────────────────────────────────────────────────────────────────────
# Orchestrierung
# ─────────────────────────────────────────────────────────────────────────


def _directory_artist(rel_path: str) -> Optional[str]:
    parts = Path(rel_path).parts
    return parts[0] if len(parts) >= 2 else None


def _backfill_scope_reason(c: RepairCandidate) -> Optional[str]:
    """Scope-Schutz fuer den Tracknummer-Backfill: nur OPEN-Findings mit
    ausdruecklich `album_context=False`. Alles andere (Album-Kontext,
    akzeptiert/resolved, unklar) wird uebersprungen. Andere Codes: None."""
    if c.issue_code != "META_TRACK_NUMBER_MISSING":
        return None
    if c.finding_status not in (None, "OPEN"):
        return f"Finding nicht OPEN ({c.finding_status}) – nicht Teil dieses Backfills"
    if c.album_context is not False:
        if c.album_context is True:
            return "album context – nicht Teil dieses Backfills"
        return "album context unklar – nicht Teil dieses Backfills"
    return None


def apply_level1(
    candidates: list[RepairCandidate],
    library_root: Path,
    journal: RepairJournal,
    *,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
) -> list[ExecOutcome]:
    """`backup_dir` (Default: `<library_root>/../.library_repair_backups`)
    liegt bewusst AUSSERHALB der Library — die Rollback-Kopien sollen weder
    einen erneuten Scan noch Navidrome stoeren."""
    library_root = Path(library_root)
    if backup_dir is None:
        backup_dir = library_root.parent / ".library_repair_backups"
    backup_dir = Path(backup_dir)
    outcomes: list[ExecOutcome] = []
    # deterministisch: nach Pfad
    todo = sorted(
        (c for c in candidates if c.issue_code in L1_TAG_CODES and c.path),
        key=lambda c: (c.path, c.issue_code),
    )

    for c in todo:
        path = library_root / c.path
        oc = ExecOutcome(
            file=c.path,
            issue_code=c.issue_code,
            action=c.action.value,
            status="SKIPPED",
        )

        scope_reason = _backfill_scope_reason(c)
        if scope_reason:
            oc.reason = scope_reason
            outcomes.append(oc)
            journal.record(_je(c, oc, dry_run))
            continue

        reason = safety_check(path, library_root)
        if reason:
            oc.reason = f"Safety: {reason}"
            outcomes.append(oc)
            journal.record(_je(c, oc, dry_run))
            continue

        try:
            cur = _read_atoms(path)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"Tag-Lesen: {e!r}"
            outcomes.append(oc)
            journal.record(_je(c, oc, dry_run))
            continue

        new_atoms = _compute_repair(c.issue_code, cur, _directory_artist(c.path))
        if not new_atoms:
            oc.reason = "nichts zu tun / nicht eindeutig"
            outcomes.append(oc)
            journal.record(_je(c, oc, dry_run))
            continue

        oc.before = {k: cur[k] for k in new_atoms}
        oc.after = dict(new_atoms)

        if dry_run:
            oc.status = "DRY_RUN"
            outcomes.append(oc)
            journal.record(_je(c, oc, dry_run))
            continue

        # ── echter Schreibvorgang ────────────────────────────────────────
        sha_before = _sha256(path)
        audio_before = _audio_essence_md5(path)
        backup = backup_dir / f"{c.path}.{int(time.time() * 1000)}.bak"
        tmp = None
        try:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            tmp = _write_atoms(path, new_atoms)
            # Verifikation VOR der Übernahme
            verify = _read_atoms(tmp)
            for k, want in new_atoms.items():
                if verify.get(k) != list(want):
                    raise RuntimeError(
                        f"Verifikation fehlgeschlagen ({k}: {verify.get(k)} != {want})"
                    )
            audio_tmp = _audio_essence_md5(tmp)
            if audio_tmp != audio_before or audio_tmp.startswith("ERROR"):
                raise RuntimeError(
                    f"Audio-Essenz verändert ({audio_before} -> {audio_tmp})"
                )
            tmp.replace(path)
            tmp = None
            oc.status = "SUCCESS"
            oc.backup_path = str(backup)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", repr(e)
            # Wiederherstellen
            try:
                if backup.exists():
                    backup.replace(path)
            except OSError:
                pass
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
        finally:
            if oc.status == "FAILED":
                try:
                    Path(backup).unlink(missing_ok=True)
                except OSError:
                    pass

        _verify_issue_resolved(oc, path, library_root)

        je = _je(c, oc, dry_run)
        je.sha256_before = sha_before
        je.sha256_after = _sha256(path)
        je.audio_sha256_before = audio_before
        je.audio_sha256_after = (
            _audio_essence_md5(path) if oc.status in _WROTE_TO_DISK else audio_before
        )
        je.backup_path = oc.backup_path
        journal.record(je)
        outcomes.append(oc)

    return outcomes


# ─────────────────────────────────────────────────────────────────────────
# Level 1 — Rename (nur im selben Verzeichnis, Prompt Abschnitt 7/14)
# ─────────────────────────────────────────────────────────────────────────


def _plan_new_name(code: str, path: Path, library_root: Path) -> Optional[str]:
    from services.library_health.discovery import build_file_record
    from services.library_health.tag_reader import read_tags

    rec = build_file_record(path, library_root)
    if code == "FILENAME_SUSPICIOUS":
        return rename_repairs.repair_suspicious_filename(
            rec.filename_stem, rec.extension
        )

    tags = read_tags(path)
    return rename_repairs.repair_filename_title_mismatch(
        stem=rec.filename_stem,
        extension=rec.extension,
        title=tags.title,
        year=tags.year,
        track_number=tags.track_number,
        is_singles=rec.is_singles,
        library_section=rec.library_section.value,
    )


def apply_level1_rename(
    candidates: list[RepairCandidate],
    library_root: Path,
    journal: RepairJournal,
    *,
    dry_run: bool = True,
) -> list[ExecOutcome]:
    library_root = Path(library_root)
    outcomes: list[ExecOutcome] = []
    todo = sorted(
        (c for c in candidates if c.issue_code in L1_RENAME_CODES and c.path),
        key=lambda c: (c.path, c.issue_code),
    )
    for c in todo:
        path = library_root / c.path
        oc = ExecOutcome(
            file=c.path,
            issue_code=c.issue_code,
            action=c.action.value,
            status="SKIPPED",
        )

        reason = safety_check(path, library_root)
        if reason:
            oc.reason = f"Safety: {reason}"
            outcomes.append(oc)
            journal.record(_je(c, oc, dry_run))
            continue

        try:
            new_name = _plan_new_name(c.issue_code, path, library_root)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"Namensberechnung: {e!r}"
            outcomes.append(oc)
            journal.record(_je(c, oc, dry_run))
            continue

        # Production-Audit 2026-09-08: Invariante "kein
        # Verzeichniswechsel" (Vergleich rename_target.parent != path.parent).

        if not new_name or "/" in new_name or "\\" in new_name:
            oc.reason = "kein sicherer neuer Name / nicht eindeutig"
            outcomes.append(oc)
            journal.record(_je(c, oc, dry_run))
            continue

        target = path.with_name(new_name)
        if target == path:
            oc.reason = "Name bereits korrekt"
            outcomes.append(oc)
            journal.record(_je(c, oc, dry_run))
            continue
        if target.exists():
            oc.reason = f"Zielname existiert bereits: {new_name}"
            outcomes.append(oc)
            journal.record(_je(c, oc, dry_run))
            continue

        rel_target = str(target.relative_to(library_root))
        oc.before = {"path": c.path}
        oc.after = {"path": rel_target}

        if dry_run:
            oc.status = "DRY_RUN"
            outcomes.append(oc)
            journal.record(_je(c, oc, dry_run))
            continue

        sha_before = _sha256(path)
        claim_fd = None
        try:
            # Zielnamen atomar auf OS-Ebene beanspruchen (TOCTOU, auch
            # prozessuebergreifend) — dasselbe Muster wie
            # utils/filenamefixer.py::move_to_library().
            claim_fd = os.open(str(target), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(claim_fd)
            claim_fd = None
            os.replace(str(path), str(target))
            # Verifikation
            from mutagen.mp4 import MP4

            MP4(target)  # muss lesbar bleiben
            if _sha256(target) != sha_before:
                raise RuntimeError("Byte-Inhalt nach Rename verändert")
            oc.status = "SUCCESS"
        except FileExistsError:
            oc.reason = f"Zielname wurde parallel belegt: {new_name}"
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", repr(e)
            if not path.exists() and target.exists():
                try:
                    os.replace(str(target), str(path))
                except OSError:
                    pass
            else:
                try:
                    target.unlink(missing_ok=True)
                except OSError:
                    pass

        renamed_ok = oc.status == "SUCCESS"
        if renamed_ok:
            _verify_issue_resolved(oc, target, library_root)

        je = _je(c, oc, dry_run)
        je.sha256_before = sha_before
        je.sha256_after = _sha256(target if renamed_ok else path)
        journal.record(je)
        outcomes.append(oc)

    return outcomes


# ─────────────────────────────────────────────────────────────────────────
# Maintenance Actions (ARCH-032 Phase 2, ARCH-031 B.3/B.4) — Artist-Casing-
# Korrektur, Legacy-Genre-Bereinigung, gezieltes Genre-Setzen. Command-
# getrieben (kein Health-Finding, kein RepairCandidate) — `targets` sind
# vom Aufrufer (maintenance_service.py) bereits ermittelte relative
# Pfade innerhalb der Library (Artist-Scope). Nutzen dieselbe Safety-/
# Backup-/Verify-/Atomic-Replace-Infrastruktur wie apply_level1() oben
# (safety_check, _sha256, _audio_essence_md5, _read_atoms, _write_atoms,
# _delete_atoms, _je_named) — keine Duplikation (ARCH-031 B.3/ADR-0002).
#
# Trennlinie Domain/Executor (ARCH-031 Auftrag §6.1.1): der Executor
# importiert artist.py/genre.py direkt (wie apply_level1() bereits
# tag_repairs.py importiert) und ruft ihre reinen Funktionen mit den vom
# Aufrufer übergebenen Daten auf (casing_map bzw. bereits bestimmter
# target_genre) — es gibt keine per-Funktionsparameter injizierte
# Domain-Callback-Funktion, der Executor selbst enthaelt keine
# Casing-/Genre-Regeln.
# ─────────────────────────────────────────────────────────────────────────


def _full_tags(path: Path) -> dict:
    from mutagen.mp4 import MP4

    return dict(MP4(path).tags or {})


def tags_fingerprint(tags: dict, exclude: set) -> str:
    """Stabiler SHA-256 ueber alle Atome ausser `exclude` — Beweis, dass
    eine Maintenance-Action NUR die Ziel-Atome veraendert hat (ARCH-031
    B.4). Extrahiert aus scripts/fix_artist_casing.py /
    scripts/set_genre.py, verhaltensgleich. Bewusst NICHT rueckwirkend
    fuer apply_level1() verwendet (ARCH-031 Follow-up, Regressionsrisiko
    gegen bestehende Tests)."""
    h = hashlib.sha256()
    for k in sorted(tags.keys()):
        if k in exclude:
            continue
        h.update(k.encode("utf-8"))
        h.update(b"\x01")
        v = tags[k]
        items = v if isinstance(v, list) else [v]
        for item in items:
            if isinstance(item, bytes):
                h.update(item)
            elif isinstance(item, str):
                h.update(item.encode("utf-8"))
            else:
                h.update(str(item).encode("utf-8"))
            h.update(b"\x00")
        h.update(b"\x02")
    return h.hexdigest()


def _write_genre_atom(src: Path, genre_value: str) -> Path:
    """Setzt ©gen und entfernt das Legacy-Freeform-Atom als Nebeneffekt
    (identisch zu scripts/set_genre.py::set_one())."""
    from mutagen.mp4 import MP4

    tmp = src.with_name(f".{src.stem}.repairtmp_{int(time.time() * 1000)}{src.suffix}")
    shutil.copy2(src, tmp)
    audio = MP4(tmp)
    audio["\xa9gen"] = [genre_value]
    if audio.tags is not None:
        audio.tags.pop(genre_domain.LEGACY_GENRE_ATOM, None)
    audio.save()
    return tmp


def apply_artist_casing(
    targets: list[str],
    library_root: Path,
    journal: RepairJournal,
    *,
    casing_map: dict,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
) -> list[ExecOutcome]:
    """Maintenance Action: Casing von ©ART/ARTISTS gegen `casing_map`
    (artist.load_casing_map()) normalisieren. `targets`: relative Pfade
    (str) innerhalb der Library, vom Aufrufer ermittelt (Artist-Scope-
    Auswahl, kein Verzeichnisname-ist-Wahrheit-Risiko: die tatsaechliche
    Aenderung ist ausschliesslich tag-wert-getrieben, ARCH-031 B.8)."""
    library_root = Path(library_root)
    if backup_dir is None:
        backup_dir = library_root.parent / ".library_repair_backups"
    backup_dir = Path(backup_dir)
    outcomes: list[ExecOutcome] = []

    for rel in sorted(set(targets)):
        path = library_root / rel
        oc = ExecOutcome(
            file=rel, issue_code="ARTIST_CASING", action="ARTIST_CASING_NORMALIZE",
            status="SKIPPED",
        )

        reason = safety_check(path, library_root)
        if reason:
            oc.reason = f"Safety: {reason}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        try:
            cur = _read_atoms(path)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"Tag-Lesen: {e!r}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        art_after, art_changes = artist_domain.normalize_values(cur["artist"], casing_map)
        artists_after, artists_changes = artist_domain.normalize_values(
            cur["artists_freeform"], casing_map
        )

        if not art_changes and not artists_changes:
            oc.reason = "nichts zu tun / bereits korrekt"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        oc.before = {"artist": cur["artist"], "artists_freeform": cur["artists_freeform"]}
        oc.after = {"artist": art_after, "artists_freeform": artists_after}

        if dry_run:
            oc.status = "DRY_RUN"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        # ── echter Schreibvorgang ────────────────────────────────────────
        sha_before = _sha256(path)
        audio_before = _audio_essence_md5(path)
        exclude = {"\xa9ART", _ARTISTS_FREEFORM_ATOM}
        others_before = tags_fingerprint(_full_tags(path), exclude)
        backup = backup_dir / f"{rel}.{int(time.time() * 1000)}.bak"
        tmp = None
        try:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            tmp = _write_atoms(
                path, {"artist": art_after, "artists_freeform": artists_after}
            )
            verify = _read_atoms(tmp)
            if verify["artist"] != art_after or verify["artists_freeform"] != artists_after:
                raise RuntimeError("Verifikation fehlgeschlagen (Ziel-Atome)")
            others_after = tags_fingerprint(_full_tags(tmp), exclude)
            if others_after != others_before:
                raise RuntimeError("Andere Atome wurden veraendert (Fingerprint-Diff)")
            audio_tmp = _audio_essence_md5(tmp)
            if audio_tmp != audio_before or audio_tmp.startswith("ERROR"):
                raise RuntimeError(f"Audio-Essenz veraendert ({audio_before} -> {audio_tmp})")
            tmp.replace(path)
            tmp = None
            oc.status = "SUCCESS"
            oc.backup_path = str(backup)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", repr(e)
            try:
                if backup.exists():
                    backup.replace(path)
            except OSError:
                pass
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
        finally:
            if oc.status == "FAILED":
                try:
                    Path(backup).unlink(missing_ok=True)
                except OSError:
                    pass

        je = _je_named(rel, oc, dry_run)
        je.sha256_before = sha_before
        je.sha256_after = _sha256(path)
        je.audio_sha256_before = audio_before
        je.audio_sha256_after = (
            _audio_essence_md5(path) if oc.status in _WROTE_TO_DISK else audio_before
        )
        je.backup_path = oc.backup_path
        journal.record(je)
        outcomes.append(oc)

    return outcomes


def apply_legacy_genre_cleanup(
    targets: list[str],
    library_root: Path,
    journal: RepairJournal,
    *,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
) -> list[ExecOutcome]:
    """Maintenance Action: Legacy-Freeform-Atom
    '----:com.apple.iTunes:GENRE' entfernen, WENN das kanonische '©gen'
    vorhanden ist (genre.decide_legacy_genre_removal(), rein). Extrahiert
    aus scripts/remove_legacy_genre_atom.py."""
    library_root = Path(library_root)
    if backup_dir is None:
        backup_dir = library_root.parent / ".library_repair_backups"
    backup_dir = Path(backup_dir)
    outcomes: list[ExecOutcome] = []

    for rel in sorted(set(targets)):
        path = library_root / rel
        oc = ExecOutcome(
            file=rel, issue_code="LEGACY_GENRE_ATOM_PRESENT",
            action="LEGACY_GENRE_ATOM_REMOVE", status="SKIPPED",
        )

        reason = safety_check(path, library_root)
        if reason:
            oc.reason = f"Safety: {reason}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        try:
            tags = _full_tags(path)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"Tag-Lesen: {e!r}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        decision = genre_domain.decide_legacy_genre_removal(
            tags.get(genre_domain.LEGACY_GENRE_ATOM),
            tags.get(genre_domain.CANONICAL_GENRE_ATOM),
        )
        if not decision.should_remove:
            oc.reason = decision.reason
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        oc.before = {
            "legacy_genre": decision.legacy_text,
            "canonical_genre": decision.canonical_text,
        }
        oc.after = {"legacy_genre": None, "canonical_genre": decision.canonical_text}

        if dry_run:
            oc.status = "DRY_RUN"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        # ── echter Schreibvorgang ────────────────────────────────────────
        sha_before = _sha256(path)
        audio_before = _audio_essence_md5(path)
        exclude = {genre_domain.LEGACY_GENRE_ATOM}
        others_before = tags_fingerprint(tags, exclude)
        backup = backup_dir / f"{rel}.{int(time.time() * 1000)}.bak"
        tmp = None
        try:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            tmp = _delete_atoms(path, [genre_domain.LEGACY_GENRE_ATOM])
            verify_tags = _full_tags(tmp)
            if verify_tags.get(genre_domain.LEGACY_GENRE_ATOM) is not None:
                raise RuntimeError("Legacy-Atom noch vorhanden")
            others_after = tags_fingerprint(verify_tags, exclude)
            if others_after != others_before:
                raise RuntimeError(
                    "Andere Atome wurden veraendert (Fingerprint-Diff, inkl. ©gen)"
                )
            audio_tmp = _audio_essence_md5(tmp)
            if audio_tmp != audio_before or audio_tmp.startswith("ERROR"):
                raise RuntimeError(f"Audio-Essenz veraendert ({audio_before} -> {audio_tmp})")
            tmp.replace(path)
            tmp = None
            oc.status = "SUCCESS"
            oc.backup_path = str(backup)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", repr(e)
            try:
                if backup.exists():
                    backup.replace(path)
            except OSError:
                pass
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
        finally:
            if oc.status == "FAILED":
                try:
                    Path(backup).unlink(missing_ok=True)
                except OSError:
                    pass

        je = _je_named(rel, oc, dry_run)
        je.sha256_before = sha_before
        je.sha256_after = _sha256(path)
        je.audio_sha256_before = audio_before
        je.audio_sha256_after = (
            _audio_essence_md5(path) if oc.status in _WROTE_TO_DISK else audio_before
        )
        je.backup_path = oc.backup_path
        journal.record(je)
        outcomes.append(oc)

    return outcomes


def apply_set_genre(
    targets: list[str],
    library_root: Path,
    journal: RepairJournal,
    *,
    target_genre: str,
    only_if_missing: bool = False,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
) -> list[ExecOutcome]:
    """Maintenance Action: ©gen auf `target_genre` setzen. `target_genre`
    ist ein bereits bestimmter Zielwert (Mapping-Lookup vs. manueller
    Wert ist Orchestrierungs-/CLI-Entscheidung, nicht Aufgabe des
    Executors — ARCH-031 Auftrag §6.4). Entfernt als Nebeneffekt das
    Legacy-Freeform-Atom (identisch zu scripts/set_genre.py::set_one()).
    `only_if_missing`: nur schreiben, wenn noch kein Genre-Tag existiert
    (Datei-lokaler Skip-Check, keine Domain-Regel)."""
    library_root = Path(library_root)
    if backup_dir is None:
        backup_dir = library_root.parent / ".library_repair_backups"
    backup_dir = Path(backup_dir)
    outcomes: list[ExecOutcome] = []

    for rel in sorted(set(targets)):
        path = library_root / rel
        oc = ExecOutcome(
            file=rel, issue_code="SET_GENRE", action="SET_GENRE", status="SKIPPED",
        )

        reason = safety_check(path, library_root)
        if reason:
            oc.reason = f"Safety: {reason}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        try:
            tags = _full_tags(path)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"Tag-Lesen: {e!r}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        cur_genre_raw = tags.get(genre_domain.CANONICAL_GENRE_ATOM)
        cur_genre = (cur_genre_raw[0] if cur_genre_raw else "") or ""
        cur_legacy = tags.get(genre_domain.LEGACY_GENRE_ATOM)

        if only_if_missing and cur_genre:
            oc.reason = f"Genre existiert bereits ({cur_genre!r})"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        if cur_genre == target_genre and not cur_legacy:
            oc.reason = "bereits korrekt"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        oc.before = {"genre": cur_genre, "legacy_present": bool(cur_legacy)}
        oc.after = {"genre": target_genre, "legacy_present": False}

        if dry_run:
            oc.status = "DRY_RUN"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        # ── echter Schreibvorgang ────────────────────────────────────────
        sha_before = _sha256(path)
        audio_before = _audio_essence_md5(path)
        exclude = {genre_domain.CANONICAL_GENRE_ATOM, genre_domain.LEGACY_GENRE_ATOM}
        others_before = tags_fingerprint(tags, exclude)
        backup = backup_dir / f"{rel}.{int(time.time() * 1000)}.bak"
        tmp = None
        try:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            tmp = _write_genre_atom(path, target_genre)
            verify_tags = _full_tags(tmp)
            v_genre = verify_tags.get(genre_domain.CANONICAL_GENRE_ATOM)
            v_genre_str = (v_genre[0] if v_genre else "") or ""
            if v_genre_str != target_genre:
                raise RuntimeError(f"©gen falsch: {v_genre_str!r} != {target_genre!r}")
            if verify_tags.get(genre_domain.LEGACY_GENRE_ATOM) is not None:
                raise RuntimeError("Legacy-Atom wieder aufgetaucht")
            others_after = tags_fingerprint(verify_tags, exclude)
            if others_after != others_before:
                raise RuntimeError("Andere Atome wurden veraendert (Fingerprint-Diff)")
            audio_tmp = _audio_essence_md5(tmp)
            if audio_tmp != audio_before or audio_tmp.startswith("ERROR"):
                raise RuntimeError(f"Audio-Essenz veraendert ({audio_before} -> {audio_tmp})")
            tmp.replace(path)
            tmp = None
            oc.status = "SUCCESS"
            oc.backup_path = str(backup)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", repr(e)
            try:
                if backup.exists():
                    backup.replace(path)
            except OSError:
                pass
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
        finally:
            if oc.status == "FAILED":
                try:
                    Path(backup).unlink(missing_ok=True)
                except OSError:
                    pass

        je = _je_named(rel, oc, dry_run)
        je.sha256_before = sha_before
        je.sha256_after = _sha256(path)
        je.audio_sha256_before = audio_before
        je.audio_sha256_after = (
            _audio_essence_md5(path) if oc.status in _WROTE_TO_DISK else audio_before
        )
        je.backup_path = oc.backup_path
        journal.record(je)
        outcomes.append(oc)

    return outcomes


# ─────────────────────────────────────────────────────────────────────────
# Manual Metadata Editing v1 — Artist Rename + Title Edit
# (ARCH-032-Folgeauftrag "Manual Metadata Editing v1"): explizite
# Nutzer-Zielwerte, KEINE Casing-Korrektur/Normalisierung/Reprocessing.
# Wiederverwendet dieselbe Safety-/Backup-/Verify-Infrastruktur wie die
# uebrigen Maintenance-Actions oben (safety_check, _sha256,
# _audio_essence_md5, tags_fingerprint, _je_named) - eigene issue_code/
# action-Labels halten Journal/History getrennt von echten
# Casing-/Genre-Fixes (Auftrag Abschnitt 3/6/9).
# ─────────────────────────────────────────────────────────────────────────


def read_current_title(path: Path) -> str:
    """Liest den aktuellen ©nam-Wert einer Datei (rein lesend) - fuer die
    Eingabe-/Preview-Anzeige des Manual Title Editing (Auftrag Abschnitt 8),
    kein Schreibzugriff."""
    tags = _full_tags(path)
    raw = tags.get("\xa9nam")
    if not raw:
        return ""
    v = raw[0]
    return v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)


def _write_title_atom(src: Path, title_value: str) -> Path:
    """Setzt NUR ©nam (identisches Sibling-Tmp-Muster wie
    _write_genre_atom())."""
    from mutagen.mp4 import MP4

    tmp = src.with_name(f".{src.stem}.repairtmp_{int(time.time() * 1000)}{src.suffix}")
    shutil.copy2(src, tmp)
    audio = MP4(tmp)
    audio["\xa9nam"] = [title_value]
    audio.save()
    return tmp


def apply_artist_rename(
    targets: list[str],
    library_root: Path,
    journal: RepairJournal,
    *,
    old_artist: str,
    new_artist: str,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
) -> list[ExecOutcome]:
    """Manual Artist Editing (Auftrag Abschnitt 5-7): expliziter
    Nutzer-Zielwert fuer ©ART/ARTISTS-Freeform - KEIN Casing-Mapping, KEINE
    Normalisierung/Identity-Resolution (Auftrag Abschnitt 6). Nutzt
    artist_domain.normalize_values() 1:1 wieder (dieselbe Multi-Artist-
    Tag-Semantik wie apply_artist_casing(), Auftrag Abschnitt 15) - nur
    mit einer Single-Entry-Map (artist_domain.build_manual_rename_map())
    statt der aus mapping/ geladenen Casing-Map. Dadurch aendert sich pro
    Datei NUR dann etwas, wenn der tatsaechliche Tag-Wert `old_artist`
    (casefold) entspricht - tag-wert-getrieben, nicht
    verzeichnisname-getrieben (identisches Prinzip wie ARCH-031 B.8)."""
    library_root = Path(library_root)
    if backup_dir is None:
        backup_dir = library_root.parent / ".library_repair_backups"
    backup_dir = Path(backup_dir)
    rename_map = artist_domain.build_manual_rename_map(old_artist, new_artist)
    outcomes: list[ExecOutcome] = []

    for rel in sorted(set(targets)):
        path = library_root / rel
        oc = ExecOutcome(
            file=rel, issue_code="ARTIST_MANUAL_RENAME",
            action="ARTIST_MANUAL_RENAME", status="SKIPPED",
        )

        reason = safety_check(path, library_root)
        if reason:
            oc.reason = f"Safety: {reason}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        try:
            cur = _read_atoms(path)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"Tag-Lesen: {e!r}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        art_after, art_changes = artist_domain.normalize_values(cur["artist"], rename_map)
        artists_after, artists_changes = artist_domain.normalize_values(
            cur["artists_freeform"], rename_map
        )

        if not art_changes and not artists_changes:
            oc.reason = "Artist-Tag entspricht nicht dem gewaehlten Ausgangswert"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        oc.before = {"artist": cur["artist"], "artists_freeform": cur["artists_freeform"]}
        oc.after = {"artist": art_after, "artists_freeform": artists_after}

        if dry_run:
            oc.status = "DRY_RUN"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        # ── echter Schreibvorgang (identisch zu apply_artist_casing) ────
        sha_before = _sha256(path)
        audio_before = _audio_essence_md5(path)
        exclude = {"\xa9ART", _ARTISTS_FREEFORM_ATOM}
        others_before = tags_fingerprint(_full_tags(path), exclude)
        backup = backup_dir / f"{rel}.{int(time.time() * 1000)}.bak"
        tmp = None
        try:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            tmp = _write_atoms(
                path, {"artist": art_after, "artists_freeform": artists_after}
            )
            verify = _read_atoms(tmp)
            if verify["artist"] != art_after or verify["artists_freeform"] != artists_after:
                raise RuntimeError("Verifikation fehlgeschlagen (Ziel-Atome)")
            others_after = tags_fingerprint(_full_tags(tmp), exclude)
            if others_after != others_before:
                raise RuntimeError("Andere Atome wurden veraendert (Fingerprint-Diff)")
            audio_tmp = _audio_essence_md5(tmp)
            if audio_tmp != audio_before or audio_tmp.startswith("ERROR"):
                raise RuntimeError(f"Audio-Essenz veraendert ({audio_before} -> {audio_tmp})")
            tmp.replace(path)
            tmp = None
            oc.status = "SUCCESS"
            oc.backup_path = str(backup)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", repr(e)
            try:
                if backup.exists():
                    backup.replace(path)
            except OSError:
                pass
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
        finally:
            if oc.status == "FAILED":
                try:
                    Path(backup).unlink(missing_ok=True)
                except OSError:
                    pass

        je = _je_named(rel, oc, dry_run)
        je.sha256_before = sha_before
        je.sha256_after = _sha256(path)
        je.audio_sha256_before = audio_before
        je.audio_sha256_after = (
            _audio_essence_md5(path) if oc.status in _WROTE_TO_DISK else audio_before
        )
        je.backup_path = oc.backup_path
        journal.record(je)
        outcomes.append(oc)

    return outcomes


def apply_title_edit(
    targets: list[str],
    library_root: Path,
    journal: RepairJournal,
    *,
    new_title: str,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
) -> list[ExecOutcome]:
    """Manual Title Editing (Auftrag Abschnitt 8/9): setzt ©nam auf einen
    expliziten Nutzer-Zielwert - KEIN TitleCleaner/keine automatische
    Neuableitung (Auftrag Abschnitt 9). `targets` enthaelt in der Praxis
    IMMER genau eine Datei (Title-Edit ist track-spezifisch, Auftrag
    Abschnitt 8) - Listen-Signatur nur fuer Konsistenz mit den uebrigen
    apply_*()-Funktionen dieses Moduls."""
    library_root = Path(library_root)
    if backup_dir is None:
        backup_dir = library_root.parent / ".library_repair_backups"
    backup_dir = Path(backup_dir)
    outcomes: list[ExecOutcome] = []

    for rel in sorted(set(targets)):
        path = library_root / rel
        oc = ExecOutcome(
            file=rel, issue_code="TITLE_MANUAL_EDIT",
            action="TITLE_MANUAL_EDIT", status="SKIPPED",
        )

        reason = safety_check(path, library_root)
        if reason:
            oc.reason = f"Safety: {reason}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        try:
            tags = _full_tags(path)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"Tag-Lesen: {e!r}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        cur_title_raw = tags.get("\xa9nam")
        cur_title = cur_title_raw[0] if cur_title_raw else ""
        cur_title = cur_title.decode("utf-8", "replace") if isinstance(cur_title, bytes) else str(cur_title)

        if cur_title == new_title:
            oc.reason = "bereits korrekt"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        oc.before = {"title": cur_title}
        oc.after = {"title": new_title}

        if dry_run:
            oc.status = "DRY_RUN"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        # ── echter Schreibvorgang ────────────────────────────────────────
        sha_before = _sha256(path)
        audio_before = _audio_essence_md5(path)
        exclude = {"\xa9nam"}
        others_before = tags_fingerprint(tags, exclude)
        backup = backup_dir / f"{rel}.{int(time.time() * 1000)}.bak"
        tmp = None
        try:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            tmp = _write_title_atom(path, new_title)
            verify_tags = _full_tags(tmp)
            v_title_raw = verify_tags.get("\xa9nam")
            v_title = v_title_raw[0] if v_title_raw else ""
            v_title = v_title.decode("utf-8", "replace") if isinstance(v_title, bytes) else str(v_title)
            if v_title != new_title:
                raise RuntimeError(f"©nam falsch: {v_title!r} != {new_title!r}")
            others_after = tags_fingerprint(verify_tags, exclude)
            if others_after != others_before:
                raise RuntimeError("Andere Atome wurden veraendert (Fingerprint-Diff)")
            audio_tmp = _audio_essence_md5(tmp)
            if audio_tmp != audio_before or audio_tmp.startswith("ERROR"):
                raise RuntimeError(f"Audio-Essenz veraendert ({audio_before} -> {audio_tmp})")
            tmp.replace(path)
            tmp = None
            oc.status = "SUCCESS"
            oc.backup_path = str(backup)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", repr(e)
            try:
                if backup.exists():
                    backup.replace(path)
            except OSError:
                pass
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
        finally:
            if oc.status == "FAILED":
                try:
                    Path(backup).unlink(missing_ok=True)
                except OSError:
                    pass

        je = _je_named(rel, oc, dry_run)
        je.sha256_before = sha_before
        je.sha256_after = _sha256(path)
        je.audio_sha256_before = audio_before
        je.audio_sha256_after = (
            _audio_essence_md5(path) if oc.status in _WROTE_TO_DISK else audio_before
        )
        je.backup_path = oc.backup_path
        journal.record(je)
        outcomes.append(oc)

    return outcomes


# ─────────────────────────────────────────────────────────────────────────
# Manual Metadata Editing v2 — Album Edit + Album Artist Edit
# (ARCH-032-Folgeauftrag "Manual Metadata Editing v2"): explizite
# Nutzer-Zielwerte fuer ©alb/aART ueber einen bereits server-seitig
# aufgeloesten, VERZEICHNIS-basierten Album-Scope (siehe
# maintenance_service.py::album_targets() /
# library_artists.py::list_artist_albums() — identische Konvention wie
# services/library_health/discovery.py / group_analysis.py's
# (artist_directory, album_directory)-Gruppierung, Auftrag §7/§22/§23).
#
# Bewusst UNBEDINGT pro Datei (nicht tag-wert-gefiltert wie
# apply_artist_rename()): der ausgewaehlte Album-Ordner IST der Scope —
# alle Dateien darin gehoeren per Library-Konvention zu diesem Album-
# Kontext, auch wenn ihr aktueller ©alb-Wert bereits inkonsistent ist
# (genau das zu vereinheitlichen ist der Zweck von Album Editing, Auftrag
# §23). Identisches Verhalten wie apply_set_genre(): jede Datei wird
# individuell verglichen und nur bei Abweichung geschrieben (Idempotenz-
# Skip), keine zusaetzliche Tag-Wert-Filterung des Scopes.
# ─────────────────────────────────────────────────────────────────────────


def read_current_year(path: Path) -> str:
    """Liest den aktuellen ©day-Wert EINER Datei (repraesentativ fuer die
    Preview-/Eingabe-Anzeige, rein lesend). Pipeline-Konvention ist eine
    4-stellige Jahreszahl ("2024"); Altdaten koennen ein Volldatum
    ("2024-05-17") enthalten - das UI schneidet fuer die Vorbelegung auf
    die ersten 4 Zeichen, geschrieben wird immer das vierstellige Jahr
    (Entscheidung D2). Identisches Prinzip wie read_current_album()."""
    tags = _full_tags(path)
    raw = tags.get("\xa9day")
    if not raw:
        return ""
    v = raw[0]
    return v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)


def read_current_album(path: Path) -> str:
    """Liest den aktuellen ©alb-Wert EINER Datei (repraesentativ fuer die
    Preview-/Eingabe-Anzeige, rein lesend, Auftrag §8) - der Album-Scope
    kann bereits inkonsistente ©alb-Werte enthalten (§23); die eigentliche
    Datei-fuer-Datei-Entscheidung beim Schreiben trifft
    apply_album_edit() unabhaengig davon erneut pro Datei."""
    tags = _full_tags(path)
    raw = tags.get("\xa9alb")
    if not raw:
        return ""
    v = raw[0]
    return v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)


def read_current_album_artist(path: Path) -> str:
    """Liest den aktuellen aART-Wert EINER Datei (repraesentativ, rein
    lesend, Auftrag §10) - identisches Prinzip wie read_current_album()."""
    tags = _full_tags(path)
    raw = tags.get("aART")
    if not raw:
        return ""
    v = raw[0]
    return v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)


def _write_year_atom(src: Path, year_value: str) -> Path:
    """Setzt NUR ©day (identisches Sibling-Tmp-Muster wie
    _write_album_atom())."""
    from mutagen.mp4 import MP4

    tmp = src.with_name(f".{src.stem}.repairtmp_{int(time.time() * 1000)}{src.suffix}")
    shutil.copy2(src, tmp)
    audio = MP4(tmp)
    audio["\xa9day"] = [year_value]
    audio.save()
    return tmp


def _write_album_atom(src: Path, album_value: str) -> Path:
    """Setzt NUR ©alb (identisches Sibling-Tmp-Muster wie
    _write_title_atom())."""
    from mutagen.mp4 import MP4

    tmp = src.with_name(f".{src.stem}.repairtmp_{int(time.time() * 1000)}{src.suffix}")
    shutil.copy2(src, tmp)
    audio = MP4(tmp)
    audio["\xa9alb"] = [album_value]
    audio.save()
    return tmp


def _write_album_artist_atom(src: Path, album_artist_value: str) -> Path:
    """Setzt NUR aART - Auftrag §11: ©ART/©alb/©nam/©gen/©day duerfen
    hierdurch niemals veraendert werden."""
    from mutagen.mp4 import MP4

    tmp = src.with_name(f".{src.stem}.repairtmp_{int(time.time() * 1000)}{src.suffix}")
    shutil.copy2(src, tmp)
    audio = MP4(tmp)
    audio["aART"] = [album_artist_value]
    audio.save()
    return tmp


def apply_year_edit(
    targets: list[str],
    library_root: Path,
    journal: RepairJournal,
    *,
    new_year: str,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
) -> list[ExecOutcome]:
    """Manual Year Editing: setzt ©day auf einen expliziten Nutzer-Zielwert
    (4-stelliges Jahr) fuer ALLE Dateien im Album-Scope - identisches
    Sicherheits-/Verifikationsmuster wie apply_album_edit(). Album-Scope
    wegen Health-Regel ALBUM_YEAR_INCONSISTENT."""
    library_root = Path(library_root)
    if backup_dir is None:
        backup_dir = library_root.parent / ".library_repair_backups"
    backup_dir = Path(backup_dir)
    outcomes: list[ExecOutcome] = []

    for rel in sorted(set(targets)):
        path = library_root / rel
        oc = ExecOutcome(
            file=rel, issue_code="YEAR_MANUAL_EDIT", action="YEAR_MANUAL_EDIT",
            status="SKIPPED",
        )

        reason = safety_check(path, library_root)
        if reason:
            oc.reason = f"Safety: {reason}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        try:
            tags = _full_tags(path)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"Tag-Lesen: {e!r}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        cur_raw = tags.get("\xa9day")
        cur_year = cur_raw[0] if cur_raw else ""
        cur_year = (
            cur_year.decode("utf-8", "replace") if isinstance(cur_year, bytes) else str(cur_year)
        )

        if cur_year == new_year:
            oc.reason = "bereits korrekt"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        oc.before = {"year": cur_year}
        oc.after = {"year": new_year}

        if dry_run:
            oc.status = "DRY_RUN"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        audio_before = _audio_essence_md5(path)
        exclude = {"\xa9day"}
        others_before = tags_fingerprint(tags, exclude)
        backup = backup_dir / f"{rel}.{int(time.time() * 1000)}.bak"
        tmp = None
        try:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            tmp = _write_year_atom(path, new_year)
            verify_tags = _full_tags(tmp)
            v_raw = verify_tags.get("\xa9day")
            v_year = v_raw[0] if v_raw else ""
            v_year = (
                v_year.decode("utf-8", "replace") if isinstance(v_year, bytes) else str(v_year)
            )
            if v_year != new_year:
                raise RuntimeError(f"©day falsch: {v_year!r} != {new_year!r}")
            others_after = tags_fingerprint(verify_tags, exclude)
            if others_after != others_before:
                raise RuntimeError("Andere Atome wurden veraendert (Fingerprint-Diff)")
            audio_tmp = _audio_essence_md5(tmp)
            if audio_tmp != audio_before or audio_tmp.startswith("ERROR"):
                raise RuntimeError(f"Audio-Essenz veraendert ({audio_before} -> {audio_tmp})")
            tmp.replace(path)
            tmp = None
            oc.status = "SUCCESS"
            oc.backup_path = str(backup)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", repr(e)
            try:
                if backup.exists():
                    backup.replace(path)
            except OSError:
                pass
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
        outcomes.append(oc)

    return outcomes


def read_current_track_number(path: Path) -> Optional[int]:
    """Liest die aktuelle Tracknummer EINER Datei (repraesentativ fuer die
    Preview-/Eingabe-Anzeige, rein lesend) - None, wenn kein trkn-Atom
    vorhanden ist. MP4-Atom: [(track_number, total_tracks)]."""
    tags = _full_tags(path)
    trkn = tags.get("trkn")
    if not trkn or not trkn[0]:
        return None
    return int(trkn[0][0])


def read_current_track_total(path: Path) -> int:
    """Liest die aktuelle Gesamtzahl der Tracks im trkn-Atom (zweiter
    Wert) - 0, wenn nicht vorhanden (mutagen-Standard bei Neuanlage)."""
    tags = _full_tags(path)
    trkn = tags.get("trkn")
    if not trkn or not trkn[0]:
        return 0
    try:
        return int(trkn[0][1])
    except (IndexError, TypeError, ValueError):
        return 0


def _write_track_number_atom(src: Path, number: int, total: int) -> Path:
    """Setzt NUR trkn (identisches Sibling-Tmp-Muster wie
    _write_album_atom()). mutagen-Atomformat: [(track, total)]."""
    from mutagen.mp4 import MP4

    tmp = src.with_name(f".{src.stem}.repairtmp_{int(time.time() * 1000)}{src.suffix}")
    shutil.copy2(src, tmp)
    audio = MP4(tmp)
    audio["trkn"] = [(int(number), int(total))]
    audio.save()
    return tmp


def apply_track_number_edit(
    targets: list[str],
    library_root: Path,
    journal: RepairJournal,
    *,
    new_track_number: int,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
) -> list[ExecOutcome]:
    """Manual Track Number Editing: setzt trkn auf eine explizite
    Nutzer-Zahl (1..999). `targets` enthaelt in der Praxis IMMER genau
    eine Datei (Ein-Track-Scope wie Titel). Die vorhandene Gesamtzahl
    bleibt erhalten, wenn sie gesetzt war (mutagen-Konvention)."""
    library_root = Path(library_root)
    if backup_dir is None:
        backup_dir = library_root.parent / ".library_repair_backups"
    backup_dir = Path(backup_dir)
    outcomes: list[ExecOutcome] = []

    for rel in sorted(set(targets)):
        path = library_root / rel
        oc = ExecOutcome(
            file=rel, issue_code="TRACK_NUMBER_MANUAL_EDIT",
            action="TRACK_NUMBER_MANUAL_EDIT", status="SKIPPED",
        )

        reason = safety_check(path, library_root)
        if reason:
            oc.reason = f"Safety: {reason}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        try:
            tags = _full_tags(path)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"Tag-Lesen: {e!r}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        cur_number = read_current_track_number(path)
        cur_total = read_current_track_total(path)

        if cur_number == new_track_number:
            oc.reason = "bereits korrekt"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        oc.before = {"track_number": cur_number}
        oc.after = {"track_number": new_track_number}

        if dry_run:
            oc.status = "DRY_RUN"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        sha_before = _sha256(path)
        audio_before = _audio_essence_md5(path)
        exclude = {"trkn"}
        others_before = tags_fingerprint(tags, exclude)
        backup = backup_dir / f"{rel}.{int(time.time() * 1000)}.bak"
        tmp = None
        try:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            tmp = _write_track_number_atom(path, new_track_number, cur_total)
            verify_number = read_current_track_number(tmp)
            if verify_number != new_track_number:
                raise RuntimeError(f"trkn falsch: {verify_number!r} != {new_track_number!r}")
            verify_total = read_current_track_total(tmp)
            if verify_total != cur_total:
                raise RuntimeError(f"trkn total veraendert: {verify_total!r} != {cur_total!r}")
            verify_tags = _full_tags(tmp)
            others_after = tags_fingerprint(verify_tags, exclude)
            if others_after != others_before:
                raise RuntimeError("Andere Atome wurden veraendert (Fingerprint-Diff)")
            audio_tmp = _audio_essence_md5(tmp)
            if audio_tmp != audio_before or audio_tmp.startswith("ERROR"):
                raise RuntimeError(f"Audio-Essenz veraendert ({audio_before} -> {audio_tmp})")
            tmp.replace(path)
            tmp = None
            oc.status = "SUCCESS"
            oc.backup_path = str(backup)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", repr(e)
            try:
                if backup.exists():
                    backup.replace(path)
            except OSError:
                pass
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
        finally:
            if oc.status == "FAILED":
                try:
                    Path(backup).unlink(missing_ok=True)
                except OSError:
                    pass

        je = _je_named(rel, oc, dry_run)
        je.sha256_before = sha_before
        je.sha256_after = _sha256(path)
        je.audio_sha256_before = audio_before
        je.audio_sha256_after = (
            _audio_essence_md5(path) if oc.status in _WROTE_TO_DISK else audio_before
        )
        je.backup_path = oc.backup_path
        journal.record(je)
        outcomes.append(oc)

    return outcomes


def read_current_feature_artists(path: Path) -> list[str]:
    """Liest die aktuellen Feature-Artists EINER Datei (repraesentativ fuer
    die Vorbelegung, rein lesend). Reihenfolge: erst ©ART[1:] wenn >1
    Eintrag, sonst ARTISTS[1:] wenn >1 Eintrag, sonst leer. Der Haupt-
    Artist ist immer der erste Eintrag von ©ART und wird vom Editor nie
    veraendert."""
    cur = _read_atoms(path)
    if len(cur["artist"]) > 1:
        return list(cur["artist"][1:])
    if len(cur["artists_freeform"]) > 1:
        return list(cur["artists_freeform"][1:])
    return []


def apply_feature_artists_edit(
    targets: list[str],
    library_root: Path,
    journal: RepairJournal,
    *,
    new_feature_artists: list[str],
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
) -> list[ExecOutcome]:
    """Manual Feature-Artists Editing: setzt ©ART auf
    [Haupt-Artist] + new_feature_artists und ARTISTS-Freeform auf
    dieselbe Liste (geloescht, wenn die Feature-Liste leer ist).
    Haupt-Artist (= ©ART[0] der Datei) wird NIE veraendert.
    `targets` enthaelt in der Praxis IMMER genau eine Datei
    (Ein-Track-Scope wie Titel/Tracknummer)."""
    library_root = Path(library_root)
    if backup_dir is None:
        backup_dir = library_root.parent / ".library_repair_backups"
    backup_dir = Path(backup_dir)
    outcomes: list[ExecOutcome] = []

    # Case-insensitives Dedup gegen den Aufrufer-Haupt-Artist passiert hier
    # NICHT (der kommt aus der Datei), aber gegen bereits vorhandene
    # Eintraege der Nutzer-Liste schon - siehe _validate_feature_artists
    # in maintenance_service.py, die schon dedupliziert hat.
    normalized_feats = list(new_feature_artists)

    for rel in sorted(set(targets)):
        path = library_root / rel
        oc = ExecOutcome(
            file=rel, issue_code="FEATURE_ARTISTS_MANUAL_EDIT",
            action="FEATURE_ARTISTS_MANUAL_EDIT", status="SKIPPED",
        )

        reason = safety_check(path, library_root)
        if reason:
            oc.reason = f"Safety: {reason}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        try:
            cur = _read_atoms(path)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"Tag-Lesen: {e!r}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        if not cur["artist"]:
            oc.reason = "Kein ©ART-Tag - Haupt-Artist unbekannt"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        main = cur["artist"][0]
        # Features nochmal case-insensitiv gegen Haupt-Artist dedupen
        # (Defense-in-Depth: der Service validiert schon, aber hier
        # schuetzen wir uns gegen direkte Executor-Aufrufe in Tests).
        feats: list[str] = []
        seen = {main.casefold()}
        for f in normalized_feats:
            k = f.casefold()
            if k in seen:
                continue
            seen.add(k)
            feats.append(f)

        art_after = [main] + feats
        artists_after = list(art_after) if feats else []

        if art_after == cur["artist"] and artists_after == cur["artists_freeform"]:
            oc.reason = "bereits korrekt"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        oc.before = {"artist": cur["artist"], "artists_freeform": cur["artists_freeform"]}
        oc.after = {"artist": art_after, "artists_freeform": artists_after}

        if dry_run:
            oc.status = "DRY_RUN"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        sha_before = _sha256(path)
        audio_before = _audio_essence_md5(path)
        exclude = {"\xa9ART", _ARTISTS_FREEFORM_ATOM}
        others_before = tags_fingerprint(_full_tags(path), exclude)
        backup = backup_dir / f"{rel}.{int(time.time() * 1000)}.bak"
        tmp = None
        try:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            tmp = _write_atoms(
                path, {"artist": art_after, "artists_freeform": artists_after}
            )
            verify = _read_atoms(tmp)
            if verify["artist"] != art_after or verify["artists_freeform"] != artists_after:
                raise RuntimeError("Verifikation fehlgeschlagen (Ziel-Atome)")
            others_after = tags_fingerprint(_full_tags(tmp), exclude)
            if others_after != others_before:
                raise RuntimeError("Andere Atome wurden veraendert (Fingerprint-Diff)")
            audio_tmp = _audio_essence_md5(tmp)
            if audio_tmp != audio_before or audio_tmp.startswith("ERROR"):
                raise RuntimeError(f"Audio-Essenz veraendert ({audio_before} -> {audio_tmp})")
            tmp.replace(path)
            tmp = None
            oc.status = "SUCCESS"
            oc.backup_path = str(backup)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", repr(e)
            try:
                if backup.exists():
                    backup.replace(path)
            except OSError:
                pass
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
        finally:
            if oc.status == "FAILED":
                try:
                    Path(backup).unlink(missing_ok=True)
                except OSError:
                    pass

        je = _je_named(rel, oc, dry_run)
        je.sha256_before = sha_before
        je.sha256_after = _sha256(path)
        je.audio_sha256_before = audio_before
        je.audio_sha256_after = (
            _audio_essence_md5(path) if oc.status in _WROTE_TO_DISK else audio_before
        )
        je.backup_path = oc.backup_path
        journal.record(je)
        outcomes.append(oc)

    return outcomes


def apply_album_edit(
    targets: list[str],
    library_root: Path,
    journal: RepairJournal,
    *,
    new_album: str,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
) -> list[ExecOutcome]:
    """Manual Album Editing (Auftrag Abschnitt 6-9): setzt ©alb auf einen
    expliziten Nutzer-Zielwert fuer ALLE Dateien im bereits server-seitig
    aufgeloesten Album-Scope (unbedingt, siehe Modul-Kommentar oben) -
    identisches Sicherheits-/Verifikationsmuster wie apply_set_genre()."""
    library_root = Path(library_root)
    if backup_dir is None:
        backup_dir = library_root.parent / ".library_repair_backups"
    backup_dir = Path(backup_dir)
    outcomes: list[ExecOutcome] = []

    for rel in sorted(set(targets)):
        path = library_root / rel
        oc = ExecOutcome(
            file=rel, issue_code="ALBUM_MANUAL_EDIT", action="ALBUM_MANUAL_EDIT",
            status="SKIPPED",
        )

        reason = safety_check(path, library_root)
        if reason:
            oc.reason = f"Safety: {reason}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        try:
            tags = _full_tags(path)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"Tag-Lesen: {e!r}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        cur_raw = tags.get("\xa9alb")
        cur_album = cur_raw[0] if cur_raw else ""
        cur_album = (
            cur_album.decode("utf-8", "replace") if isinstance(cur_album, bytes) else str(cur_album)
        )

        if cur_album == new_album:
            oc.reason = "bereits korrekt"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        oc.before = {"album": cur_album}
        oc.after = {"album": new_album}

        if dry_run:
            oc.status = "DRY_RUN"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        # ── echter Schreibvorgang ────────────────────────────────────────
        sha_before = _sha256(path)
        audio_before = _audio_essence_md5(path)
        exclude = {"\xa9alb"}
        others_before = tags_fingerprint(tags, exclude)
        backup = backup_dir / f"{rel}.{int(time.time() * 1000)}.bak"
        tmp = None
        try:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            tmp = _write_album_atom(path, new_album)
            verify_tags = _full_tags(tmp)
            v_raw = verify_tags.get("\xa9alb")
            v_album = v_raw[0] if v_raw else ""
            v_album = (
                v_album.decode("utf-8", "replace") if isinstance(v_album, bytes) else str(v_album)
            )
            if v_album != new_album:
                raise RuntimeError(f"©alb falsch: {v_album!r} != {new_album!r}")
            others_after = tags_fingerprint(verify_tags, exclude)
            if others_after != others_before:
                raise RuntimeError("Andere Atome wurden veraendert (Fingerprint-Diff)")
            audio_tmp = _audio_essence_md5(tmp)
            if audio_tmp != audio_before or audio_tmp.startswith("ERROR"):
                raise RuntimeError(f"Audio-Essenz veraendert ({audio_before} -> {audio_tmp})")
            tmp.replace(path)
            tmp = None
            oc.status = "SUCCESS"
            oc.backup_path = str(backup)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", repr(e)
            try:
                if backup.exists():
                    backup.replace(path)
            except OSError:
                pass
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
        finally:
            if oc.status == "FAILED":
                try:
                    Path(backup).unlink(missing_ok=True)
                except OSError:
                    pass

        je = _je_named(rel, oc, dry_run)
        je.sha256_before = sha_before
        je.sha256_after = _sha256(path)
        je.audio_sha256_before = audio_before
        je.audio_sha256_after = (
            _audio_essence_md5(path) if oc.status in _WROTE_TO_DISK else audio_before
        )
        je.backup_path = oc.backup_path
        journal.record(je)
        outcomes.append(oc)

    return outcomes


def apply_album_artist_edit(
    targets: list[str],
    library_root: Path,
    journal: RepairJournal,
    *,
    new_album_artist: str,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
) -> list[ExecOutcome]:
    """Manual Album Artist Editing (Auftrag Abschnitt 10-13): setzt
    ausschliesslich aART auf einen expliziten Nutzer-Zielwert fuer ALLE
    Dateien im Album-Scope - ©ART/©alb/©nam/©gen/©day bleiben garantiert
    unveraendert (Fingerprint-Diff-Pruefung erzwingt das). Identisches
    Muster wie apply_album_edit()/apply_set_genre()."""
    library_root = Path(library_root)
    if backup_dir is None:
        backup_dir = library_root.parent / ".library_repair_backups"
    backup_dir = Path(backup_dir)
    outcomes: list[ExecOutcome] = []

    for rel in sorted(set(targets)):
        path = library_root / rel
        oc = ExecOutcome(
            file=rel, issue_code="ALBUM_ARTIST_MANUAL_EDIT", action="ALBUM_ARTIST_MANUAL_EDIT",
            status="SKIPPED",
        )

        reason = safety_check(path, library_root)
        if reason:
            oc.reason = f"Safety: {reason}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        try:
            tags = _full_tags(path)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"Tag-Lesen: {e!r}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        cur_raw = tags.get("aART")
        cur_aa = cur_raw[0] if cur_raw else ""
        cur_aa = cur_aa.decode("utf-8", "replace") if isinstance(cur_aa, bytes) else str(cur_aa)

        if cur_aa == new_album_artist:
            oc.reason = "bereits korrekt"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        oc.before = {"album_artist": cur_aa}
        oc.after = {"album_artist": new_album_artist}

        if dry_run:
            oc.status = "DRY_RUN"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        # ── echter Schreibvorgang ────────────────────────────────────────
        sha_before = _sha256(path)
        audio_before = _audio_essence_md5(path)
        exclude = {"aART"}
        others_before = tags_fingerprint(tags, exclude)
        backup = backup_dir / f"{rel}.{int(time.time() * 1000)}.bak"
        tmp = None
        try:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            tmp = _write_album_artist_atom(path, new_album_artist)
            verify_tags = _full_tags(tmp)
            v_raw = verify_tags.get("aART")
            v_aa = v_raw[0] if v_raw else ""
            v_aa = v_aa.decode("utf-8", "replace") if isinstance(v_aa, bytes) else str(v_aa)
            if v_aa != new_album_artist:
                raise RuntimeError(f"aART falsch: {v_aa!r} != {new_album_artist!r}")
            others_after = tags_fingerprint(verify_tags, exclude)
            if others_after != others_before:
                raise RuntimeError("Andere Atome wurden veraendert (Fingerprint-Diff)")
            audio_tmp = _audio_essence_md5(tmp)
            if audio_tmp != audio_before or audio_tmp.startswith("ERROR"):
                raise RuntimeError(f"Audio-Essenz veraendert ({audio_before} -> {audio_tmp})")
            tmp.replace(path)
            tmp = None
            oc.status = "SUCCESS"
            oc.backup_path = str(backup)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", repr(e)
            try:
                if backup.exists():
                    backup.replace(path)
            except OSError:
                pass
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
        finally:
            if oc.status == "FAILED":
                try:
                    Path(backup).unlink(missing_ok=True)
                except OSError:
                    pass

        je = _je_named(rel, oc, dry_run)
        je.sha256_before = sha_before
        je.sha256_after = _sha256(path)
        je.audio_sha256_before = audio_before
        je.audio_sha256_after = (
            _audio_essence_md5(path) if oc.status in _WROTE_TO_DISK else audio_before
        )
        je.backup_path = oc.backup_path
        journal.record(je)
        outcomes.append(oc)

    return outcomes


# ─────────────────────────────────────────────────────────────────────────
# Cover — externe Suche (CoverProcessor) + only-if-better (Prompt Abschnitt 9)
# ─────────────────────────────────────────────────────────────────────────

COVER_ISSUE_CODES = cover_repairs.HANDLED_ISSUE_CODES


def _image_dims(raw: bytes) -> tuple[Optional[int], Optional[int], Optional[str]]:
    try:
        from io import BytesIO

        from PIL import Image

        with Image.open(BytesIO(raw)) as img:
            return img.width, img.height, (img.format or "").upper()
    except Exception:  # noqa: BLE001
        return None, None, None


def _embed_cover(src: Path, raw: bytes, fmt: str) -> Path:
    """covr-Atom auf einer temporaeren Sibling-Kopie setzen."""
    from mutagen.mp4 import MP4, MP4Cover

    image_format = MP4Cover.FORMAT_PNG if fmt == "PNG" else MP4Cover.FORMAT_JPEG
    tmp = src.with_name(f".{src.stem}.repairtmp_{int(time.time() * 1000)}{src.suffix}")
    shutil.copy2(src, tmp)
    audio = MP4(tmp)
    audio["covr"] = [MP4Cover(raw, imageformat=image_format)]
    audio.save()
    return tmp


def apply_cover_repairs(
    candidates: list[RepairCandidate],
    library_root: Path,
    journal: RepairJournal,
    cover_fetcher,
    *,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
) -> list[ExecOutcome]:
    """`cover_fetcher(ctx: dict) -> (bytes | None, source | None)` — der
    Aufrufer injiziert den echten CoverProcessor. `ctx` enthaelt artist/
    title/album/mb_recording_id/mb_release_id/mb_artist_id/isrc."""
    from services.library_health.tag_reader import read_artwork, read_tags

    library_root = Path(library_root)
    if backup_dir is None:
        backup_dir = library_root.parent / ".library_repair_backups"
    backup_dir = Path(backup_dir)
    outcomes: list[ExecOutcome] = []
    todo = sorted(
        (c for c in candidates if c.issue_code in COVER_ISSUE_CODES and c.path),
        key=lambda c: (c.path, c.issue_code),
    )
    # Album-Cache: alle Tracks EINES Album-Ordners bekommen dasselbe Cover
    # (verhindert, dass ein per-Track-Repair eine ALBUM_COVER_INCONSISTENT
    # erst erzeugt). Key = (Artist-Ordner, Album-Ordner); Singles nicht gecacht.
    album_cover_cache: dict[tuple, tuple] = {}

    for c in todo:
        path = library_root / c.path
        oc = ExecOutcome(
            file=c.path,
            issue_code=c.issue_code,
            action=c.action.value,
            status="SKIPPED",
        )

        reason = safety_check(path, library_root)
        if reason:
            oc.reason = f"Safety: {reason}"
            outcomes.append(oc)
            journal.record(_je(c, oc, dry_run))
            continue

        try:
            art = read_artwork(path)
            tags = read_tags(path)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"Lesen: {e!r}"
            outcomes.append(oc)
            journal.record(_je(c, oc, dry_run))
            continue

        ctx = {
            "artist": tags.artist,
            "title": tags.title,
            "album": tags.album,
            "mb_recording_id": tags.mb_recording_id,
            "mb_release_id": tags.mb_release_id,
            "mb_artist_id": tags.mb_artist_id,
            "mb_release_group_id": tags.mb_release_group_id,
            "isrc": tags.isrc,
        }
        parts = Path(c.path).parts
        album_key = (
            (parts[0], parts[1])
            if len(parts) >= 3 and parts[1].lower() != "singles"
            else None
        )
        try:
            if album_key is not None and album_key in album_cover_cache:
                new_raw, source = album_cover_cache[album_key]
            else:
                new_raw, source = cover_fetcher(ctx)
                if album_key is not None:
                    album_cover_cache[album_key] = (new_raw, source)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"Cover-Suche: {e!r}"
            outcomes.append(oc)
            journal.record(_je(c, oc, dry_run))
            continue

        cand_w = cand_h = None
        cand_fmt = "JPEG"
        if new_raw:
            cand_w, cand_h, cand_fmt = _image_dims(new_raw)

        action, why = cover_repairs.decide_cover_action(
            c.issue_code,
            current_present=art.present,
            current_state=art.state.value,
            current_w=art.width,
            current_h=art.height,
            candidate_w=cand_w,
            candidate_h=cand_h,
        )
        oc.before = {
            "cover": f"{art.width}x{art.height}" if art.present else "MISSING",
            "sha256": art.sha256,
        }
        oc.after = {
            "cover": f"{cand_w}x{cand_h}" if action != "SKIP" else None,
            "source": source,
            "decision": action,
        }

        if action == cover_repairs.SKIP:
            oc.reason = why
            outcomes.append(oc)
            journal.record(_je(c, oc, dry_run))
            continue

        if dry_run:
            oc.status = "DRY_RUN"
            outcomes.append(oc)
            journal.record(_je(c, oc, dry_run))
            continue

        sha_before = _sha256(path)
        audio_before = _audio_essence_md5(path)
        backup = backup_dir / f"{c.path}.{int(time.time() * 1000)}.bak"
        tmp = None
        try:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            tmp = _embed_cover(path, new_raw, cand_fmt or "JPEG")
            verify = read_artwork(tmp)
            if (
                not verify.present
                or verify.sha256 != hashlib.sha256(new_raw).hexdigest()
            ):
                raise RuntimeError("Cover-Verifikation fehlgeschlagen")
            audio_tmp = _audio_essence_md5(tmp)
            if audio_tmp != audio_before or audio_tmp.startswith("ERROR"):
                raise RuntimeError(
                    f"Audio-Essenz veraendert ({audio_before} -> {audio_tmp})"
                )
            tmp.replace(path)
            tmp = None
            oc.status = "SUCCESS"
            oc.backup_path = str(backup)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", repr(e)
            try:
                if Path(backup).exists():
                    Path(backup).replace(path)
            except OSError:
                pass
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
            try:
                Path(backup).unlink(missing_ok=True)
            except OSError:
                pass

        _verify_issue_resolved(oc, path, library_root)

        je = _je(c, oc, dry_run)
        je.sha256_before, je.sha256_after = sha_before, _sha256(path)
        je.audio_sha256_before = audio_before
        je.audio_sha256_after = (
            _audio_essence_md5(path) if oc.status in _WROTE_TO_DISK else audio_before
        )
        je.backup_path = oc.backup_path
        journal.record(je)
        outcomes.append(oc)

    return outcomes


ALBUM_COVER_CODES = cover_repairs.ALBUM_ISSUE_CODES


def _cover_raw(path: Path) -> tuple[Optional[bytes], str]:
    from services.library_health.tag_reader import _extract_mp4_cover

    try:
        raw, mime = _extract_mp4_cover(path)
    except Exception:  # noqa: BLE001
        return None, "JPEG"
    return raw, ("PNG" if (mime or "").endswith("png") else "JPEG")


def apply_album_cover_unify(
    candidates: list[RepairCandidate],
    library_root: Path,
    journal: RepairJournal,
    *,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
) -> list[ExecOutcome]:
    """ALBUM_COVER_INCONSISTENT: alle Tracks eines Albums auf das BESTE
    bereits vorhandene Cover vereinheitlichen (groesste quadratische,
    dekodierbare Bilddatei im Album) — offline, deterministisch, nie
    herunterskaliert. Findet sich kein brauchbares Cover -> SKIP."""
    from services.library_health.tag_reader import read_artwork

    library_root = Path(library_root)
    if backup_dir is None:
        backup_dir = library_root.parent / ".library_repair_backups"
    backup_dir = Path(backup_dir)
    outcomes: list[ExecOutcome] = []

    for c in sorted(
        (c for c in candidates if c.issue_code in ALBUM_COVER_CODES),
        key=lambda c: (c.artist or "", c.album or ""),
    ):
        rels = sorted(set(c.related_files or []))
        if len(rels) < 2:
            continue
        arts: list[dict] = []
        for rel in rels:
            p = library_root / rel
            if safety_check(p, library_root):
                arts.append(
                    {"rel": rel, "path": p, "present": False, "decodable": False}
                )
                continue
            a = read_artwork(p)
            arts.append(
                {
                    "rel": rel,
                    "path": p,
                    "present": a.present,
                    "decodable": a.state.value in ("PRESENT",),
                    "w": a.width,
                    "h": a.height,
                    "sha256": a.sha256,
                }
            )

        best_idx = cover_repairs.pick_album_cover(arts)
        if best_idx is None:
            outcomes.append(
                ExecOutcome(
                    file=f"{c.artist}/{c.album}",
                    issue_code=c.issue_code,
                    action=c.action.value,
                    status="SKIPPED",
                    reason="kein brauchbares (quadratisches, dekodierbares) Cover im Album",
                )
            )
            journal.record(_je(c, outcomes[-1], dry_run))
            continue

        best = arts[best_idx]
        best_raw, best_fmt = _cover_raw(best["path"])
        if not best_raw:
            outcomes.append(
                ExecOutcome(
                    file=f"{c.artist}/{c.album}",
                    issue_code=c.issue_code,
                    action=c.action.value,
                    status="SKIPPED",
                    reason="Album-Cover nicht lesbar",
                )
            )
            journal.record(_je(c, outcomes[-1], dry_run))
            continue

        for tr in arts:
            if tr["rel"] == best["rel"]:
                continue
            oc = ExecOutcome(
                file=tr["rel"],
                issue_code=c.issue_code,
                action=c.action.value,
                status="SKIPPED",
                artist=c.artist,
                album=c.album,
            )
            if not tr.get("decodable") and tr.get("present"):
                oc.reason = "Track-Cover nicht dekodierbar — manuell"
                outcomes.append(oc)
                journal.record(_je_named(tr["rel"], oc, dry_run))
                continue
            action, why = cover_repairs.should_unify_track(
                tr,
                {"w": best.get("w"), "h": best.get("h"), "sha256": best.get("sha256")},
            )
            oc.before = {
                "cover": (
                    f"{tr.get('w')}x{tr.get('h')}" if tr.get("present") else "MISSING"
                ),
                "sha256": tr.get("sha256"),
            }
            oc.after = {
                "cover": f"{best.get('w')}x{best.get('h')}",
                "decision": action,
                "source": f"album:{best['rel']}",
            }
            if action == cover_repairs.SKIP:
                oc.reason = why
                outcomes.append(oc)
                journal.record(_je_named(tr["rel"], oc, dry_run))
                continue
            if dry_run:
                oc.status = "DRY_RUN"
                outcomes.append(oc)
                journal.record(_je_named(tr["rel"], oc, dry_run))
                continue
            _do_cover_write(
                tr["path"], tr["rel"], best_raw, best_fmt, backup_dir, oc, journal, c
            )
            outcomes.append(oc)

    return outcomes


def _do_cover_write(path, rel, raw, fmt, backup_dir, oc, journal, cand):
    sha_before = _sha256(path)
    audio_before = _audio_essence_md5(path)
    from services.library_health.tag_reader import read_artwork

    backup = Path(backup_dir) / f"{rel}.{int(time.time() * 1000)}.bak"
    tmp = None
    try:
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backup)
        tmp = _embed_cover(path, raw, fmt)
        v = read_artwork(tmp)
        if not v.present or v.sha256 != hashlib.sha256(raw).hexdigest():
            raise RuntimeError("Cover-Verifikation fehlgeschlagen")
        at = _audio_essence_md5(tmp)
        if at != audio_before or at.startswith("ERROR"):
            raise RuntimeError(f"Audio-Essenz veraendert ({audio_before} -> {at})")
        tmp.replace(path)
        tmp = None
        oc.status = "SUCCESS"
        oc.backup_path = str(backup)
    except Exception as e:  # noqa: BLE001
        oc.status, oc.reason = "FAILED", repr(e)
        try:
            if Path(backup).exists():
                Path(backup).replace(path)
        except OSError:
            pass
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            Path(backup).unlink(missing_ok=True)
        except OSError:
            pass
    je = _je_named(rel, oc, False)
    je.sha256_before, je.sha256_after = sha_before, _sha256(path)
    je.audio_sha256_before = audio_before
    je.audio_sha256_after = (
        _audio_essence_md5(path) if oc.status == "SUCCESS" else audio_before
    )
    je.backup_path = oc.backup_path
    journal.record(je)


EXTERNAL_MB_CODES = external_metadata.HANDLED_ISSUE_CODES


def _write_freeform_atoms(src: Path, atoms: dict[str, list[str]]) -> Path:
    from mutagen.mp4 import MP4, MP4FreeForm

    tmp = src.with_name(f".{src.stem}.repairtmp_{int(time.time() * 1000)}{src.suffix}")
    shutil.copy2(src, tmp)
    audio = MP4(tmp)
    for name, values in atoms.items():
        audio[name] = [MP4FreeForm(str(v).encode("utf-8")) for v in values]
    audio.save()
    return tmp


RELEASE_ID_CODES = frozenset({"ALBUM_RELEASE_ID_INCONSISTENT"})
_RELEASE_ATOM = external_metadata.ATOM["release_id"]


def _norm_release_id(value) -> str:
    return str(value).strip().lower() if value else ""


def _tag_fingerprint(path: Path, skip: str) -> dict[str, str]:
    """Hash je MP4-Atom ausser `skip` — belegt, dass ein Schreibvorgang nur
    das gewuenschte Feld geaendert hat."""
    from mutagen.mp4 import MP4

    tags = MP4(path).tags or {}
    return {
        k: hashlib.sha256(repr(list(v)).encode("utf-8", "replace")).hexdigest()
        for k, v in tags.items()
        if k != skip
    }


def _do_release_id_write(path, rel, value, backup_dir, oc, journal) -> None:
    """Schreibt genau das Release-ID-Atom: Backup ausserhalb der Library,
    temp-Sibling, Verifikation (Atom, alle anderen Atome unveraendert,
    Audio-Essenz identisch), atomarer replace, Rollback bei Fehler."""
    from mutagen.mp4 import MP4

    sha_before = _sha256(path)
    audio_before = _audio_essence_md5(path)
    others_before = _tag_fingerprint(path, _RELEASE_ATOM)
    backup = Path(backup_dir) / f"{rel}.{int(time.time() * 1000)}.bak"
    tmp = None
    try:
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backup)
        tmp = _write_freeform_atoms(path, {_RELEASE_ATOM: [value]})
        got = [
            x.decode("utf-8", "replace") if isinstance(x, bytes) else str(x)
            for x in (MP4(tmp).tags or {}).get(_RELEASE_ATOM, [])
        ]
        if got != [value]:
            raise RuntimeError(f"Verifikation Release-ID: {got} != {[value]}")
        if _tag_fingerprint(tmp, _RELEASE_ATOM) != others_before:
            raise RuntimeError("Andere Metadatenfelder haetten sich veraendert")
        at = _audio_essence_md5(tmp)
        if at != audio_before or at.startswith("ERROR"):
            raise RuntimeError(f"Audio-Essenz veraendert ({audio_before} -> {at})")
        tmp.replace(path)
        tmp = None
        oc.status = "SUCCESS"
        oc.backup_path = str(backup)
    except Exception as e:  # noqa: BLE001
        oc.status, oc.reason = "FAILED", repr(e)
        try:
            if backup.exists():
                backup.replace(path)
        except OSError:
            pass
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            backup.unlink(missing_ok=True)
        except OSError:
            pass
    je = _je_named(rel, oc, False)
    je.sha256_before, je.sha256_after = sha_before, _sha256(path)
    je.audio_sha256_before = audio_before
    je.audio_sha256_after = (
        _audio_essence_md5(path) if oc.status == "SUCCESS" else audio_before
    )
    je.backup_path = oc.backup_path
    journal.record(je)


def apply_release_id_unify(
    candidates: list[RepairCandidate],
    library_root: Path,
    journal: RepairJournal,
    release_id: str,
    expected_ids: dict,
    *,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
) -> list[ExecOutcome]:
    """ALBUM_RELEASE_ID_INCONSISTENT: alle Tracks EINES Albums bekommen die
    vom Benutzer gewaehlte, bereits im Album vorhandene MusicBrainz Release-ID.

    Es gibt keine automatische Auswahl: `release_id` muss zu den im Album
    gefundenen IDs gehoeren (`expected_ids`: relativer Pfad -> ID laut
    Vorschau/Report), sonst wird nichts geschrieben. Pro Track gilt
    Compare-and-Swap: nur wenn die aktuelle ID noch dem Stand der Vorschau
    entspricht, wird geschrieben (Datei zwischenzeitlich geaendert -> FAILED).
    Es wird ausschliesslich das Release-ID-Atom geschrieben."""
    from services.library_health.tag_reader import read_tags

    library_root = Path(library_root)
    if backup_dir is None:
        backup_dir = library_root.parent / ".library_repair_backups"
    backup_dir = Path(backup_dir)
    outcomes: list[ExecOutcome] = []
    target = _norm_release_id(release_id)

    for c in sorted(
        (c for c in candidates if c.issue_code in RELEASE_ID_CODES),
        key=lambda c: (c.artist or "", c.album or ""),
    ):
        rels = sorted(set(c.related_files or []))
        album_oc = ExecOutcome(
            file=f"{c.artist}/{c.album}", issue_code=c.issue_code,
            action="RELEASE_ID_UNIFY", status="FAILED",
            artist=c.artist, album=c.album,
        )
        known = {
            _norm_release_id(expected_ids.get(r)): str(expected_ids[r]).strip()
            for r in rels
            if _norm_release_id(expected_ids.get(r))
        }
        if len(rels) < 2:
            album_oc.status, album_oc.reason = "SKIPPED", "weniger als zwei Tracks"
        elif not external_metadata._MBID_RE.match(release_id or ""):
            album_oc.reason = "Release-ID ist keine gueltige MusicBrainz-ID"
        elif target not in known:
            album_oc.reason = "Release-ID gehoert nicht zu den im Album gefundenen IDs"
        else:
            album_oc = None
        if album_oc is not None:
            outcomes.append(album_oc)
            journal.record(_je(c, album_oc, dry_run))
            continue

        value = known[target]
        for rel in rels:
            path = library_root / rel
            oc = ExecOutcome(
                file=rel, issue_code=c.issue_code, action="RELEASE_ID_UNIFY",
                status="SKIPPED", artist=c.artist, album=c.album,
            )
            reason = safety_check(path, library_root)
            if reason:
                oc.reason = f"Safety: {reason}"
                outcomes.append(oc)
                journal.record(_je_named(rel, oc, dry_run))
                continue
            try:
                tags = read_tags(path)
            except Exception as e:  # noqa: BLE001
                oc.status, oc.reason = "FAILED", f"Tag-Lesen: {e!r}"
                outcomes.append(oc)
                journal.record(_je_named(rel, oc, dry_run))
                continue
            live = _norm_release_id(tags.mb_release_id)
            if rel not in expected_ids or live != _norm_release_id(expected_ids[rel]):
                oc.status = "FAILED"
                oc.reason = (
                    "Datei seit der Vorschau veraendert "
                    f"(Release-ID jetzt {tags.mb_release_id!r})"
                )
                outcomes.append(oc)
                journal.record(_je_named(rel, oc, dry_run))
                continue
            oc.before = {"mb_release_id": tags.mb_release_id}
            if live == target:
                oc.reason = "hat bereits die gewaehlte Release-ID"
                outcomes.append(oc)
                journal.record(_je_named(rel, oc, dry_run))
                continue
            oc.after = {"mb_release_id": value}
            if dry_run:
                oc.status = "DRY_RUN"
                outcomes.append(oc)
                journal.record(_je_named(rel, oc, dry_run))
                continue
            _do_release_id_write(path, rel, value, backup_dir, oc, journal)
            outcomes.append(oc)

    return outcomes


def _delete_atoms(src: Path, atom_names) -> Path:
    """Entfernt die genannten MP4-Atome auf einer temp-Sibling-Kopie."""
    from mutagen.mp4 import MP4

    tmp = src.with_name(f".{src.stem}.repairtmp_{int(time.time() * 1000)}{src.suffix}")
    shutil.copy2(src, tmp)
    audio = MP4(tmp)
    if audio.tags is not None:
        for name in atom_names:
            audio.tags.pop(name, None)
    audio.save()
    return tmp


def apply_external_metadata(
    candidates: list[RepairCandidate],
    library_root: Path,
    journal: RepairJournal,
    mb_lookup,
    *,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
    only_codes: Optional[frozenset] = None,
) -> list[ExecOutcome]:
    """Fehlende MusicBrainz Recording-/Artist-/Release-/Release-Group-IDs und
    ISRC nachtragen. `mb_lookup(artist, title) -> dict` (leer = kein
    eindeutiger Match). Ergaenzt NUR fehlende Felder, ueberschreibt nie.

    `only_codes` (None = alle drei Codes, bisheriges Verhalten): verarbeitet
    nur Kandidaten dieser Issue-Codes und schreibt nur deren ID-Felder."""
    from services.library_health.tag_reader import read_tags

    library_root = Path(library_root)
    if backup_dir is None:
        backup_dir = library_root.parent / ".library_repair_backups"
    backup_dir = Path(backup_dir)
    outcomes: list[ExecOutcome] = []

    # ein Kandidat pro Datei (die 3 Issue-Codes betreffen oft dieselbe Datei)
    by_path: dict[str, RepairCandidate] = {}
    for c in candidates:
        if c.issue_code in EXTERNAL_MB_CODES and c.path:
            if only_codes is not None and c.issue_code not in only_codes:
                continue
            by_path.setdefault(c.path, c)

    for rel, c in sorted(by_path.items()):
        path = library_root / rel
        oc = ExecOutcome(
            file=rel,
            issue_code=c.issue_code,
            action="EXTERNAL_ID_LOOKUP",
            status="SKIPPED",
        )

        reason = safety_check(path, library_root)
        if reason:
            oc.reason = f"Safety: {reason}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        try:
            tags = read_tags(path)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"Tag-Lesen: {e!r}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        if _blank(tags.artist) or _blank(tags.title):
            oc.reason = "Artist/Titel fehlt — keine externe Suche"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue
        if not external_metadata.title_is_trustworthy(tags.title):
            oc.reason = (
                f"Titel {tags.title!r} zu unsauber fuer eine externe ID-Zuordnung"
            )
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        try:
            mb = mb_lookup(tags.artist, tags.title) or {}
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"MusicBrainz-Suche: {e!r}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        current = {
            "recording_id": tags.mb_recording_id,
            "artist_id": tags.mb_artist_id,
            "release_id": tags.mb_release_id,
            "release_group_id": tags.mb_release_group_id,
            "isrc": tags.isrc,
        }
        writes = external_metadata.plan_id_writes(
            current, mb, file_title=tags.title, only_codes=only_codes,
        )
        if not writes:
            oc.reason = "kein eindeutiger MusicBrainz-Match / keine neuen IDs"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        oc.before = {
            "mb_recording_id": tags.mb_recording_id,
            "mb_release_id": tags.mb_release_id,
            "isrc": tags.isrc,
        }
        oc.after = {
            "added": {k.split(":")[-1]: v[0] for k, v in writes.items()},
            "mb_match": f"{mb.get('artist')} - {mb.get('title')}",
        }

        if dry_run:
            oc.status = "DRY_RUN"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        sha_before = _sha256(path)
        audio_before = _audio_essence_md5(path)
        backup = backup_dir / f"{rel}.{int(time.time() * 1000)}.bak"
        tmp = None
        try:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            tmp = _write_freeform_atoms(path, writes)
            from mutagen.mp4 import MP4

            v = MP4(tmp).tags or {}
            for name, values in writes.items():
                got = [
                    x.decode("utf-8", "replace") if isinstance(x, bytes) else str(x)
                    for x in v.get(name, [])
                ]
                if got != list(values):
                    raise RuntimeError(f"Verifikation {name}: {got} != {values}")
            at = _audio_essence_md5(tmp)
            if at != audio_before or at.startswith("ERROR"):
                raise RuntimeError(f"Audio-Essenz veraendert ({audio_before} -> {at})")
            tmp.replace(path)
            tmp = None
            oc.status = "SUCCESS"
            oc.backup_path = str(backup)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", repr(e)
            try:
                if Path(backup).exists():
                    Path(backup).replace(path)
            except OSError:
                pass
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
            try:
                Path(backup).unlink(missing_ok=True)
            except OSError:
                pass

        _verify_issue_resolved(oc, path, library_root)

        je = _je_named(rel, oc, dry_run)
        je.sha256_before, je.sha256_after = sha_before, _sha256(path)
        je.audio_sha256_before = audio_before
        je.audio_sha256_after = (
            _audio_essence_md5(path) if oc.status in _WROTE_TO_DISK else audio_before
        )
        je.backup_path = oc.backup_path
        journal.record(je)
        outcomes.append(oc)

    return outcomes


# ─────────────────────────────────────────────────────────────────────────
# Level 2 (METADATA_REPROCESSING) wurde in CC-LIB-FINAL ersatzlos entfernt:
# apply_level2()/L2_CODES liefen die volle Metadaten-Pipeline erneut ueber
# Bestandsdateien und haetten manuelle Tag-Aenderungen ueberschreiben
# koennen. Manuelle Aenderungen laufen ausschliesslich ueber die
# apply_*-Funktionen oben (Artist/Titel/Album/Albuminterpret/Genre) via
# maintenance_service.py.
# ─────────────────────────────────────────────────────────────────────────


# ────────────────────────────────────────────────────────────────────────
# Level LOUDNESS — verlustfreier ReplayGain-Tag (kein Re-Encode)
# ────────────────────────────────────────────────────────────────────────

LOUDNESS_ISSUE_CODES = replaygain_repairs.HANDLED_ISSUE_CODES


def apply_replaygain(
    candidates: list[RepairCandidate],
    library_root: Path,
    journal: RepairJournal,
    measure_fn,
    *,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
) -> list[ExecOutcome]:
    """LOUDNESS_OFF_TARGET beheben, indem ein `replaygain_track_gain`- +
    `replaygain_track_peak`-Freeform-Atom geschrieben wird — das Audio bleibt
    **byte-identisch**. Ein ReplayGain-fähiger Player (Navidrome) bringt die
    Datei damit auf die MusicBot-Ziel-Lautheit (−16 LUFS), ohne verlust-
    behaftetes Re-Encode.

    `measure_fn(path) -> (integrated_lufs | None, true_peak_dbtp | None)` —
    der Aufrufer kapselt EINE `tag_reader.measure_loudness`. Der Gain-Wert
    ergibt sich aus `Ziel − gemessen` (Referenz bewusst −16, nicht die
    RG-2.0-Norm −18: so klingen getaggte Altbestände in Navidrome genauso
    laut wie die frisch heruntergeladenen ungetaggten Dateien).

    Sicherheitsmodell wie L1: `safety_check`, Backup ausserhalb der Library,
    Schreiben auf temp-Sibling + Verifikation (Ziel-Atome gesetzt **und**
    Audio-Essenz-MD5 byte-identisch) + atomarer replace, Rollback bei Fehler,
    Journal, Verification-Scan.
    """
    from mutagen.mp4 import MP4

    from services.library_health.tag_reader import read_tags

    library_root = Path(library_root)
    if backup_dir is None:
        backup_dir = library_root.parent / ".library_repair_backups"
    backup_dir = Path(backup_dir)
    outcomes: list[ExecOutcome] = []

    by_path: dict[str, RepairCandidate] = {}
    for c in candidates:
        if c.issue_code in LOUDNESS_ISSUE_CODES and c.path:
            by_path.setdefault(c.path, c)

    for rel, c in sorted(by_path.items()):
        path = library_root / rel
        oc = ExecOutcome(
            file=rel,
            issue_code=c.issue_code,
            action="LOUDNESS_NORMALIZE",
            status="SKIPPED",
        )

        reason = safety_check(path, library_root)
        if reason:
            oc.reason = f"Safety: {reason}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        try:
            lufs, tp = measure_fn(path)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", f"LUFS-Messung: {e!r}"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        existing_gain = replaygain_repairs.parse_gain_db(
            (read_tags(path).replaygain or {}).get("replaygain_track_gain")
        )
        act, writes = replaygain_repairs.compute_replaygain(
            lufs, tp, existing_gain_db=existing_gain
        )
        oc.before = {
            "integrated_lufs": round(lufs, 2) if lufs is not None else None,
            "replaygain_track_gain": existing_gain,
        }
        if act is None:
            oc.reason = (
                f"bereits auf Ziel ({lufs:.1f} LUFS, RG-Tag {existing_gain})"
                if lufs is not None
                else "keine LUFS-Messung"
            )
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        if act == replaygain_repairs.CLEAR:
            oc.after = {
                "replaygain": "entfernt (Datei liegt auf Ziel, Tag war irreführend)"
            }
        else:
            oc.after = {
                "replaygain_track_gain": writes[replaygain_repairs.GAIN_ATOM][0],
                "replaygain_track_peak": writes[replaygain_repairs.PEAK_ATOM][0],
                "target_lufs": replaygain_repairs.TARGET_LUFS,
            }

        if dry_run:
            oc.status = "DRY_RUN"
            outcomes.append(oc)
            journal.record(_je_named(rel, oc, dry_run))
            continue

        sha_before = _sha256(path)
        audio_before = _audio_essence_md5(path)
        backup = backup_dir / f"{rel}.{int(time.time() * 1000)}.bak"
        tmp = None
        try:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
            if act == replaygain_repairs.CLEAR:
                tmp = _delete_atoms(path, replaygain_repairs._RG_ATOMS_ALL)
                leftover = [
                    n
                    for n in replaygain_repairs._RG_ATOMS_ALL
                    if n in (MP4(tmp).tags or {})
                ]
                if leftover:
                    raise RuntimeError(f"RG-Atome nach CLEAR noch da: {leftover}")
            else:
                tmp = _write_freeform_atoms(path, writes)
                v = MP4(tmp).tags or {}
                for name, values in writes.items():
                    got = [
                        x.decode("utf-8", "replace") if isinstance(x, bytes) else str(x)
                        for x in v.get(name, [])
                    ]
                    if got != list(values):
                        raise RuntimeError(f"Verifikation {name}: {got} != {values}")
            at = _audio_essence_md5(tmp)
            if at != audio_before or at.startswith("ERROR"):
                raise RuntimeError(f"Audio-Essenz veraendert ({audio_before} -> {at})")
            tmp.replace(path)
            tmp = None
            oc.status = "SUCCESS"
            oc.backup_path = str(backup)
        except Exception as e:  # noqa: BLE001
            oc.status, oc.reason = "FAILED", repr(e)
            try:
                if Path(backup).exists():
                    Path(backup).replace(path)
            except OSError:
                pass
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
            try:
                Path(backup).unlink(missing_ok=True)
            except OSError:
                pass
            oc.backup_path = None

        # LOUDNESS_OFF_TARGET ist bewusst NICHT Teil der Per-Datei-Recheck
        # (_verify_issue_resolved): der geschriebene RG-Tag bringt die
        # effektive Lautheit per Konstruktion (compute_replaygain:
        # target_gain = target - measured) exakt auf das Ziel, und die
        # Atom-Werte + Audio-Essenz sind oben bereits verifiziert. Die
        # LUFS-Ebene prueft der aggregierte Verification-Scan mit
        # --measure-loudness.
        je = _je_named(rel, oc, dry_run)
        je.sha256_before, je.sha256_after = sha_before, _sha256(path)
        je.audio_sha256_before = audio_before
        je.audio_sha256_after = (
            _audio_essence_md5(path) if oc.status in _WROTE_TO_DISK else audio_before
        )
        je.backup_path = oc.backup_path
        journal.record(je)
        outcomes.append(oc)

    return outcomes


# ─────────────────────────────────────────────────────────────────────────
# Post-Repair-Verification je Datei (Library-Closure-Phase, Auftrag §9/§16)
#
# Nach einem echten SUCCESS denselben Health-Check NUR fuer diese eine Datei
# erneut fahren. Ist der ausloesende Issue-Code weiterhin da -> Status
# UNRESOLVED statt SUCCESS. Rein additiv: SUCCESS wird ausschliesslich
# herabgestuft, nie etwas hochgestuft, und ein strukturell nicht moeglicher
# Recheck laesst SUCCESS unangetastet (kein falscher UNRESOLVED).
#
# NUR file-scope-Codes, die sich aus einer reinen Einzeldatei-Analyse
# eindeutig verifizieren lassen:
#   - Album-scope (ALBUM_ARTIST_INCONSISTENT, ALBUM_COVER_INCONSISTENT)
#     braucht die Gruppen-Analyse -> aggregierter Verification-Scan.
#   - LOUDNESS_OFF_TARGET: der RG-Tag bringt die effektive Lautheit per
#     Konstruktion aufs Ziel, die Atom-/Audio-Verifikation im Executor
#     deckt den Rest; die LUFS-Ebene prueft der --measure-loudness-Scan.
# ─────────────────────────────────────────────────────────────────────────

STATUS_UNRESOLVED = "UNRESOLVED"
_WROTE_TO_DISK = frozenset({"SUCCESS", STATUS_UNRESOLVED})
_ALBUM_SCOPE_AUTO_CODES = frozenset(
    {"ALBUM_ARTIST_INCONSISTENT", "ALBUM_COVER_INCONSISTENT"}
)

_verify_ctx_cache: dict = {}


def _verify_context():
    """(genre_validator, title_cleaner) — einmal pro Prozess gebaut
    (GenreMapper-Konstruktion nicht pro Datei), identische read-only
    Bausteine wie der Scanner (services/library_health/scanner.py)."""
    if "built" not in _verify_ctx_cache:
        genre_dir = None
        try:
            from config import Config

            genre_dir = Config().GENRE_MAPPING_DIR
        except Exception:  # noqa: BLE001
            genre_dir = None
        try:
            from services.library_health.scanner import (
                _build_genre_validator,
                _build_title_cleaner,
            )

            _verify_ctx_cache["genre"] = _build_genre_validator(genre_dir, None)
            _verify_ctx_cache["title"] = _build_title_cleaner(None)
        except Exception:  # noqa: BLE001
            _verify_ctx_cache["genre"] = None
            _verify_ctx_cache["title"] = None
        _verify_ctx_cache["built"] = True
    return _verify_ctx_cache["genre"], _verify_ctx_cache["title"]


def _file_scope_verifiable_codes() -> frozenset:
    return (
        L1_TAG_CODES | L1_RENAME_CODES | COVER_ISSUE_CODES | EXTERNAL_MB_CODES
    ) - _ALBUM_SCOPE_AUTO_CODES


def _single_file_issue_codes(path: Path, library_root: Path) -> Optional[set]:
    """Frische Einzeldatei-Health-Analyse -> Menge der Issue-Codes, oder
    None, wenn der Recheck strukturell nicht moeglich war."""
    try:
        from services.library_health.discovery import build_file_record
        from services.library_health.file_analysis import analyze_file
        from services.library_health.scanner import _read_all

        record = build_file_record(Path(path), Path(library_root))
        genre_validator, title_cleaner = _verify_context()
        tags, stream, artwork, _loudness = _read_all(Path(path), with_loudness=False)
        fh = analyze_file(
            record,
            tags,
            stream,
            artwork,
            genre_validator=genre_validator,
            title_cleaner=title_cleaner,
        )
        return {i.code for i in fh.issues}
    except Exception:  # noqa: BLE001
        return None


def _verify_issue_resolved(oc: ExecOutcome, path, library_root) -> None:
    if oc.status != "SUCCESS" or oc.issue_code not in _file_scope_verifiable_codes():
        return
    codes = _single_file_issue_codes(Path(path), Path(library_root))
    if codes is None:
        return
    if oc.issue_code in codes:
        oc.status = STATUS_UNRESOLVED
        note = "Verification: Befund nach der Reparatur weiterhin erkannt"
        oc.reason = f"{oc.reason}; {note}" if oc.reason else note


def _je_named(rel: str, oc: ExecOutcome, dry_run: bool) -> JournalEntry:
    return JournalEntry(
        timestamp=RepairJournal.now(),
        file=rel,
        issue_code=oc.issue_code,
        action=oc.action,
        status=oc.status,
        before=oc.before,
        after=oc.after,
        error=oc.reason,
        backup_path=oc.backup_path,
        dry_run=dry_run,
    )


def _je(c: RepairCandidate, oc: ExecOutcome, dry_run: bool) -> JournalEntry:
    return JournalEntry(
        timestamp=RepairJournal.now(),
        file=oc.file,
        issue_code=oc.issue_code,
        action=oc.action,
        status=oc.status,
        before=oc.before,
        after=oc.after,
        error=oc.reason,
        backup_path=oc.backup_path,
        dry_run=dry_run,
    )
