# services/library_repair/bpm_executor.py
# -*- coding: utf-8 -*-
"""
BPM-Schreib-Executor: setzt EXAKT das MP4-Atom `tmpo` einer M4A-Datei.

Liegt als eigenes Modul neben executor.py (das bereits >3000 Zeilen hat),
nutzt aber dieselbe Sicherheits-Infrastruktur und dasselbe Muster wie
`apply_release_id_unify()`/`_do_release_id_write()`:

    safety_check -> SHA-256 gegen Analysestand (TOCTOU) -> Compare-and-Swap
    auf den vorhandenen tmpo-Wert -> Backup AUSSERHALB der Library ->
    Schreiben auf temp-Sibling -> Verifikation (tmpo, alle uebrigen Atome
    unveraendert, Audio-Essenz-MD5 identisch, ffprobe) -> atomarer replace
    -> Nachpruefung der Zieldatei -> bei jedem Fehler Rollback aus dem Backup.

Es gibt KEINE Audio-Rekodierung: mutagen veraendert nur das Metadaten-Atom.

Schutz vorhandener Werte: ein gueltiger tmpo-Wert wird nur ueberschrieben,
wenn der Aufrufer `overwrite_confirmed` setzt UND der Wert in der Datei noch
dem Stand der Analyse entspricht. Die Benutzerentscheidung (`decision`)
landet vollstaendig im Journal (`after.decision`).

Rueckgaengig (`undo`): derselbe Weg setzt tmpo auf den frueheren Wert zurueck
oder entfernt das Atom (`new_bpm` None), wenn es vor dem Schreiben fehlte. Das
Backup von damals wird NICHT zurueckkopiert, weil spaetere Aenderungen an anderen
Tags sonst verloren gingen.

Das Journal wird nach JEDER Datei geschrieben, damit ein abgebrochener Lauf
nachvollziehbar bleibt.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from services.library_repair import bpm_repairs as bpm
from services.library_repair.executor import (
    ExecOutcome,
    _audio_essence_md5,
    _sha256,
    _tag_fingerprint,
    safety_check,
)
from services.library_repair.journal import JournalEntry, RepairJournal

ACTION = "BPM_WRITE"
_ATOM = "tmpo"


class BpmReadError(Exception):
    """Datei ist nicht als MP4 lesbar."""


@dataclass
class BpmWriteItem:
    rel: str                     # Pfad relativ zur Library
    analysis_sha256: str         # SHA-256 der Datei zum Zeitpunkt der Analyse
    expected_existing: dict      # {"state": ..., "value": ...} laut Analyse
    new_bpm: Optional[int]       # None (Atom entfernen) nur mit undo
    issue_code: str
    overwrite_confirmed: bool = False
    decision: dict = field(default_factory=dict)
    undo: bool = False           # frueheren, protokollierten Zustand wiederherstellen


def read_existing_bpm(path: Path) -> bpm.ExistingBpm:
    """Liest tmpo, rein lesend."""
    from mutagen.mp4 import MP4

    try:
        tags = MP4(path).tags
    except Exception as e:  # noqa: BLE001
        raise BpmReadError(f"{path.name}: {e!r}") from e
    return bpm.classify_existing(None if tags is None else tags.get(_ATOM))


def _atom_value(value: Optional[int]) -> list:
    return [] if value is None else [int(value)]


def _write_tmpo_copy(src: Path, value: Optional[int]) -> Path:
    """Kopiert `src` neben sich und setzt NUR tmpo auf der Kopie (None entfernt es)."""
    from mutagen.mp4 import MP4

    tmp = src.with_name(f".{src.stem}.repairtmp_{int(time.time() * 1000)}{src.suffix}")
    shutil.copy2(src, tmp)
    try:
        audio = MP4(tmp)
        if audio.tags is None:
            audio.add_tags()
        if value is None:
            audio.tags.pop(_ATOM, None)
        else:
            audio.tags[_ATOM] = _atom_value(value)
        audio.save()
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    return tmp


def _ffprobe_ok(path: Path) -> bool:
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and bool(r.stdout.strip())


def _valid_new_value(value) -> bool:
    return (
        isinstance(value, int) and not isinstance(value, bool)
        and bpm.BPM_MIN <= value <= bpm.BPM_MAX
    )


def _record(journal: RepairJournal, oc: ExecOutcome, dry_run: bool, **hashes) -> None:
    journal.record(JournalEntry(
        timestamp=RepairJournal.now(), file=oc.file, issue_code=oc.issue_code,
        action=oc.action, status=oc.status, before=oc.before, after=oc.after,
        error=oc.reason, backup_path=oc.backup_path, dry_run=dry_run, **hashes,
    ))
    journal.flush()


def _verify_candidate(tmp: Path, path: Path, value: Optional[int], audio_before: str, others_before: dict) -> None:
    from mutagen.mp4 import MP4

    got = list((MP4(tmp).tags or {}).get(_ATOM, []))
    if got != _atom_value(value):
        raise RuntimeError(f"Verifikation tmpo: {got} != {_atom_value(value)}")
    if _tag_fingerprint(tmp, _ATOM) != others_before:
        raise RuntimeError("Andere Metadatenfelder haetten sich veraendert")
    after = _audio_essence_md5(tmp)
    if after != audio_before or after.startswith("ERROR"):
        raise RuntimeError(f"Audio-Essenz veraendert ({audio_before} -> {after})")
    if not _ffprobe_ok(tmp):
        raise RuntimeError("ffprobe kann die Datei nicht mehr lesen")


class _StateChanged(Exception):
    """Die Datei entspricht nicht (mehr) dem analysierten Stand; nichts wurde geaendert."""


def _do_write(path: Path, item: BpmWriteItem, backup_dir: Path, oc: ExecOutcome) -> dict:
    """Schreibt tmpo mit Backup/Verifikation/Rollback. Gibt die Hashes fuer
    das Journal zurueck."""
    sha_before = _sha256(path)
    audio_before = _audio_essence_md5(path)
    others_before = _tag_fingerprint(path, _ATOM)
    backup = Path(backup_dir) / f"{item.rel}.{int(time.time() * 1000)}.bak"
    tmp: Optional[Path] = None
    replaced = False
    try:
        # Der Stand, den wir sichern und aendern, muss exakt der analysierte sein.
        # Die Vorpruefung in _check_one liegt zeitlich davor; diese Pruefung
        # gilt dem Zustand direkt vor dem Backup.
        if sha_before != item.analysis_sha256:
            raise _StateChanged("Datei seit der Analyse veraendert (SHA-256 weicht ab)")
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backup)
        if _sha256(backup) != sha_before:
            raise _StateChanged("Backup weicht von der Originaldatei ab (SHA-256) - abgebrochen")
        tmp = _write_tmpo_copy(path, item.new_bpm)
        _verify_candidate(tmp, path, item.new_bpm, audio_before, others_before)
        # Letzte Pruefung unmittelbar vor dem Austausch: haette sich das Original
        # seit Backup und Kopie veraendert, wuerde der Austausch diese Aenderung
        # still ueberschreiben.
        if _sha256(path) != sha_before:
            raise _StateChanged("Datei wurde vor dem Austausch veraendert (SHA-256) - abgebrochen")
        tmp.replace(path)
        replaced, tmp = True, None
        # Nachpruefung der echten Zieldatei
        live = read_existing_bpm(path)
        wanted = bpm.classify_existing(_atom_value(item.new_bpm))
        if live != wanted or _tag_fingerprint(path, _ATOM) != others_before:
            raise RuntimeError("Nachpruefung der Zieldatei fehlgeschlagen")
        oc.status, oc.backup_path = "SUCCESS", str(backup)
    except Exception as e:  # noqa: BLE001
        oc.status = "FAILED"
        oc.reason = str(e) if isinstance(e, _StateChanged) else repr(e)
        if replaced:
            try:
                shutil.copy2(backup, path)  # Rollback der bereits ersetzten Datei
            except OSError as err:
                oc.reason += f" | ROLLBACK FEHLGESCHLAGEN: {err!r} (Backup: {backup})"
                oc.backup_path = str(backup)
        if tmp is not None:
            tmp.unlink(missing_ok=True)
        if "ROLLBACK FEHLGESCHLAGEN" not in oc.reason:
            backup.unlink(missing_ok=True)
    return {
        "sha256_before": sha_before,
        "sha256_after": _sha256(path),
        "audio_sha256_before": audio_before,
        "audio_sha256_after": _audio_essence_md5(path) if oc.status == "SUCCESS" else audio_before,
    }


def _check_one(path: Path, library_root: Path, item: BpmWriteItem, oc: ExecOutcome) -> Optional[bpm.ExistingBpm]:
    """Alle Vorpruefungen. Setzt bei Ablehnung Status/Grund und gibt None zurueck."""
    if not (_valid_new_value(item.new_bpm) or (item.undo and item.new_bpm is None)):
        oc.status, oc.reason = "SKIPPED", f"Ungueltiger BPM-Wert {item.new_bpm!r}"
        return None
    reason = safety_check(path, library_root)
    if reason:
        oc.status, oc.reason = "SKIPPED", f"Safety: {reason}"
        return None
    if _sha256(path) != item.analysis_sha256:
        oc.status = "FAILED"
        oc.reason = "Datei seit der Analyse veraendert (SHA-256 weicht ab)"
        return None
    try:
        live = read_existing_bpm(path)
    except BpmReadError as e:
        oc.status, oc.reason = "FAILED", f"Tag-Lesen: {e}"
        return None
    expected = item.expected_existing or {}
    if live.state != expected.get("state") or live.value != expected.get("value"):
        oc.status = "FAILED"
        oc.reason = f"tmpo seit der Analyse veraendert (jetzt {live.state}/{live.value})"
        return None
    oc.before = {"bpm": live.value, "state": live.state}
    if live.state == bpm.EXISTING_VALID:
        if live.value == item.new_bpm:
            oc.status, oc.reason = "SKIPPED", "BPM bereits gesetzt"
            return None
        if not item.overwrite_confirmed or not (item.undo or item.issue_code == bpm.CODE_DISAGREEMENT):
            oc.status = "SKIPPED"
            oc.reason = "Gueltiger BPM-Wert ohne ausdrueckliche Einzelbestaetigung - nicht ueberschrieben"
            return None
    return live


def apply_bpm_write(
    items: list,
    library_root: Path,
    journal: RepairJournal,
    *,
    dry_run: bool = True,
    backup_dir: Optional[Path] = None,
) -> list:
    library_root = Path(library_root)
    backup_dir = Path(backup_dir) if backup_dir else library_root.parent / ".library_repair_backups"
    outcomes: list = []
    for item in items:
        path = library_root / item.rel
        oc = ExecOutcome(
            file=item.rel, issue_code=item.issue_code, action=ACTION, status="SKIPPED",
        )
        hashes: dict = {}
        if _check_one(path, library_root, item, oc) is not None:
            oc.after = {"bpm": item.new_bpm}
            if dry_run:
                oc.status = "DRY_RUN"
            else:
                hashes = _do_write(path, item, backup_dir, oc)
        if item.decision:
            oc.after = {**oc.after, "decision": item.decision}
        outcomes.append(oc)
        _record(journal, oc, dry_run, **hashes)
    return outcomes
