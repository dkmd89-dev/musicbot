# services/bpm/runner.py
# -*- coding: utf-8 -*-
"""
Startet scripts/bpm_analyze.py als Subprozess und meldet den Fortschritt.

Die Analyse schreibt keine Audiodatei. Abbrechen (cancel_event) sendet SIGTERM:
das Script beendet laufende Tracks, sichert den Cache und meldet
state=cancelled. Ein Abbruch loest nie einen Schreibvorgang aus - Schreiben
passiert ausschliesslich ueber den separaten, ausdruecklich bestaetigten
Apply-Weg.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from services.bpm import service as bsvc
from services.library_repair.run_tracking import data_dir

SCRIPT = Path(__file__).resolve().parent.parent.parent / "scripts" / "bpm_analyze.py"
TERMINATE_GRACE_SECONDS = 90.0


@dataclass
class AnalysisRunResult:
    exit_code: Optional[int]
    progress: dict = field(default_factory=dict)
    error: Optional[str] = None
    stderr_tail: str = ""


def read_progress() -> Optional[dict]:
    try:
        return json.loads(bsvc.progress_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


async def run_analysis(
    tracks: list,
    library_root: Path,
    *,
    workers: int = 2,
    on_progress: Optional[Callable[[dict], None]] = None,
    cancel_event: Optional[asyncio.Event] = None,
    poll_seconds: float = 2.0,
) -> AnalysisRunResult:
    manifest_fd, manifest_name = tempfile.mkstemp(prefix="bpm_manifest_", suffix=".json", dir=str(data_dir()))
    manifest = Path(manifest_name)
    try:
        with os.fdopen(manifest_fd, "w", encoding="utf-8") as f:
            json.dump({"library_root": str(library_root),
                       "tracks": [{"rel": t["rel"], "size": t["size"], "mtime_ns": t["mtime_ns"],
                                  "existing_state": t.get("existing_state"),
                                  "segment_check": bool(t.get("segment_check")),
                                  "fine_check": bool(t.get("fine_check")),
                                  "wide_check": bool(t.get("wide_check"))} for t in tracks]}, f)
        bsvc.progress_path().unlink(missing_ok=True)
        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable, str(SCRIPT), "--manifest", str(manifest),
                "--cache", str(bsvc.cache_path()), "--progress", str(bsvc.progress_path()),
                "--workers", str(workers),
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
            )
        except OSError as e:
            return AnalysisRunResult(None, error=f"Analyse-Prozess konnte nicht gestartet werden: {e}")

        terminated = False
        waiter = asyncio.create_task(proc.wait())
        while not waiter.done():
            await asyncio.wait({waiter}, timeout=poll_seconds)
            progress = read_progress()
            if progress and on_progress:
                on_progress(progress)
            if cancel_event is not None and cancel_event.is_set() and not terminated:
                terminated = True
                proc.terminate()
                try:
                    await asyncio.wait_for(asyncio.shield(waiter), TERMINATE_GRACE_SECONDS)
                except asyncio.TimeoutError:
                    proc.kill()
        stderr = (await proc.stderr.read()).decode("utf-8", "replace")[-2000:]
        final = read_progress() or {}
        if on_progress and final:
            on_progress(final)
        error = None
        if proc.returncode != 0:
            error = final.get("message") or f"Analyse-Prozess endete mit Exit-Code {proc.returncode}"
        return AnalysisRunResult(proc.returncode, final, error, stderr)
    finally:
        manifest.unlink(missing_ok=True)
