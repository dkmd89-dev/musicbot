#!/usr/bin/env python3
# scripts/bpm_analyze.py
# -*- coding: utf-8 -*-
"""
BPM-Analyse als eigenstaendiger Subprozess (read-only).

Aufruf (durch services/bpm/runner.py, manuell moeglich):

    python scripts/bpm_analyze.py --manifest m.json --cache cache.json \
        --progress progress.json [--workers 2]

Das Manifest nennt die zu analysierenden Tracks (`rel`, `size`, `mtime_ns`
laut Library-Scan). Ergebnis: Rohwerte im Analyse-Cache. Dieses Script
VERAENDERT NIE eine Audiodatei, verschiebt oder benennt nichts um.

Laeuft als Subprozess, weil die Analyse CPU- und RAM-intensiv ist
(ca. 3-10 s und bis ca. 450 MB je Track) und den Event-Loop des Control
Centers sonst blockieren wuerde. Die Parallelitaet ist begrenzt
(MAX_WORKERS) und richtet sich nach dem freien Arbeitsspeicher. Worker-
Prozesse werden regelmaessig neu gestartet (max_tasks_per_child), damit der
RAM-Verbrauch bei tausenden Tracks nicht waechst.

Abbruch (SIGTERM/SIGINT): laufende Tracks werden fertig, nichts Neues wird
gestartet, der bisherige Stand wird gesichert (Fortschritt: state=cancelled).
Exit-Codes: 0 = Lauf beendet oder abgebrochen (einzelne fehlgeschlagene
Tracks sind Daten, kein Fehler), 2 = Engine/Manifest nicht nutzbar.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing
import signal
import sys
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.bpm import cache as bcache  # noqa: E402
from services.bpm import engine  # noqa: E402
from services.bpm.fine_tempo import FINE_REVISION, needs_wide  # noqa: E402
from services.library_repair import bpm_repairs as bpm  # noqa: E402
from services.library_repair.executor import safety_check  # noqa: E402
from services.library_repair.run_tracking import write_json_atomic  # noqa: E402

MAX_WORKERS = 4
BYTES_PER_WORKER = 700 * 1024 * 1024  # Spitze ca. 450 MB plus Reserve
MEMORY_SHARE = 0.6                    # hoechstens 60 % des freien RAM einplanen
TASKS_PER_CHILD = 25
FLUSH_EVERY_RESULTS = 10
FLUSH_EVERY_SECONDS = 3.0
MAX_POOL_RESTARTS = 3


def choose_workers(requested: int, available_bytes: int) -> int:
    by_memory = int(available_bytes * MEMORY_SHARE // BYTES_PER_WORKER)
    return max(1, min(int(requested), MAX_WORKERS, max(1, by_memory)))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _failed_entry(track: dict, error: str) -> dict:
    return {"rel": track["rel"], "size": track.get("size"), "mtime_ns": track.get("mtime_ns"),
            "sha256": None, "engine": engine.engine_id(), "revision": engine.ANALYSIS_REVISION,
            "analysed_at": _now(), "ok": False, "raw": None, "error": error}


# Verdikte, bei denen ein bereits gueltiger BPM-Tag eine Segmentanalyse bekommt, ein offener
# Track nur im ausdruecklich gestarteten Segmentlauf.
# OK, IMPLAUSIBLE und FAILED bleiben bewusst ausgeschlossen.
_SEGMENT_VERDICTS_FOR_VALID_TAG = (bpm.STATUS_LOW_CONFIDENCE, bpm.STATUS_HALF_DOUBLE)


def _wants_segment_quality(existing_state, verdict_status: str, requested: bool = False) -> bool:
    """Gemeinsame Entscheidung fuer Worker und Cache-Vorpruefung.

    Fehlender/ungueltiger Tag: Segmentanalyse bei sicherem Verdikt (OK), bei unsicherem
    nur auf Anforderung (`requested`, Segmentlauf fuer offene Tracks).
    Gueltiger Tag: nur bei LOW_CONFIDENCE oder HALF_DOUBLE_AMBIGUOUS.
    Das Ergebnis ist reine Diagnose und schreibt nie einen Tag.
    """
    if existing_state in (bpm.EXISTING_MISSING, bpm.EXISTING_INVALID):
        return verdict_status == bpm.STATUS_OK or (requested and verdict_status in _SEGMENT_VERDICTS_FOR_VALID_TAG)
    if existing_state == bpm.EXISTING_VALID:
        return verdict_status in _SEGMENT_VERDICTS_FOR_VALID_TAG
    return False


def _wants_fine_tempo(track: dict) -> bool:
    """Offene Tracks immer, gueltige Tags nur im ausdruecklich gestarteten Lauf (`fine_check`)."""
    return _is_open(track) or bool(track.get("fine_check"))


def _is_open(track: dict) -> bool:
    return track.get("existing_state") in (bpm.EXISTING_MISSING, bpm.EXISTING_INVALID)


def _fine_is_complete(fine, track: dict) -> bool:
    """Ohne genauen Wert fehlt je nach Track noch die Suche im ganzen Bereich."""
    if (fine or {}).get("revision") != FINE_REVISION:
        return False
    return not (_wants_wide(track) and needs_wide(fine))


def _wants_wide(track: dict) -> bool:
    """Offene Tracks immer, gueltige Tags nur bei unsicherer Analyse (`wide_check` setzt der Aufrufer)."""
    return _is_open(track) or bool(track.get("wide_check"))


def _fine_tempo(path: Path, raw: engine.RawAnalysis, wide: bool = False) -> dict:
    """Ein Fehler hier verwirft die Analyse nicht; ohne Feinwert gilt der gerundete Schaetzwert."""
    try:
        return engine.measure_fine_tempo(path, raw.primary, raw.secondary, wide)
    except Exception as e:  # noqa: BLE001
        return {"revision": FINE_REVISION, "bpm": None, "error": f"Feinmessung fehlgeschlagen: {str(e)[:160]}"}


def _analyze_task(root: str, track: dict) -> dict:
    """Laeuft im Worker-Prozess. Wirft nie: jeder Fehler wird ein Cache-Eintrag."""
    rel = track["rel"]
    path = Path(root) / rel
    try:
        reason = safety_check(path, Path(root))
        if reason:
            return _failed_entry(track, f"Safety: {reason}")
        st = path.stat()
        if st.st_size != track.get("size") or st.st_mtime_ns != track.get("mtime_ns"):
            return _failed_entry(track, "Datei seit dem Scan veraendert - bitte neu scannen")
        digest = _sha256(path)
        cached = track.get("_cached_entry")
        # Reuse a current full-track result; only redo it if its content hash differs.
        reused = bool(cached and cached.get("raw") and cached.get("sha256") == digest)
        if reused:
            raw = engine.RawAnalysis(**cached["raw"])
        else:
            raw = engine.analyze_file(path)

        fine = (cached or {}).get("fine") if reused else None
        if _wants_fine_tempo(track) and not _fine_is_complete(fine, track):
            fine = _fine_tempo(path, raw, wide=_wants_wide(track))

        segment_quality = _kept_segment_quality(cached) if reused else None
        verdict = bpm.classify_analysis(raw.primary, raw.confidence, raw.secondary, raw.beat_cv)
        if segment_quality is None and _wants_segment_quality(
                track.get("existing_state"), verdict.status, bool(track.get("segment_check"))):
            try:
                segment_quality = engine.analyze_segments(path)
            except Exception as e:
                segment_quality = {
                    "revision": engine.SEGMENT_ANALYSIS_REVISION, "status": "FAILED",
                    "segment_count": 0, "ratios": [], "clusters": [],
                    "reason": f"Segmentanalyse fehlgeschlagen: {str(e)[:160]}",
                }
        st2 = path.stat()
        # Nach der Analyse Inhalt erneut pruefen: mtime allein erkennt kein
        # Ueberschreiben mit zurueckgesetztem Zeitstempel. Bei Abweichung wird das
        # Ergebnis verworfen, nie gecacht.
        if (st2.st_size, st2.st_mtime_ns) != (st.st_size, st.st_mtime_ns) or _sha256(path) != digest:
            return _failed_entry(track, "Datei waehrend der Analyse veraendert")
        return {"rel": rel, "size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": digest,
                "engine": engine.engine_id(), "revision": engine.ANALYSIS_REVISION,
                "analysed_at": cached["analysed_at"] if reused and cached.get("analysed_at") else _now(),
                "ok": True, "raw": raw.to_dict(),
                "segment_quality": segment_quality, "fine": fine, "error": None}
    except engine.AnalysisError as e:
        return _failed_entry(track, str(e))
    except Exception as e:  # noqa: BLE001
        return _failed_entry(track, f"Unerwarteter Fehler: {e!r}"[:300])


def _kept_segment_quality(cached: dict):
    """Bereits gemessene Segmente bleiben, wenn nur die Feinmessung nachgeholt wird."""
    q = cached.get("segment_quality") or {}
    usable = q.get("revision") == engine.SEGMENT_ANALYSIS_REVISION and q.get("status") != "FAILED" and "segments" in q
    return q if usable else None


def _needs_fine_tempo(entry: dict, track: dict) -> bool:
    return _wants_fine_tempo(track) and not _fine_is_complete(entry.get("fine"), track)


def _needs_segment_quality(entry: dict, track: dict) -> bool:
    raw = entry.get("raw") or {}
    verdict = bpm.classify_analysis(raw.get("primary"), raw.get("confidence"),
                                    raw.get("secondary"), raw.get("beat_cv"))
    if not _wants_segment_quality(track.get("existing_state"), verdict.status, bool(track.get("segment_check"))):
        return False
    q = entry.get("segment_quality") or {}
    # Retry FAILED on later runs; also process missing or obsolete segment revisions
    # and results that were stored without the per-segment values.
    return (q.get("revision") != engine.SEGMENT_ANALYSIS_REVISION or q.get("status") == "FAILED"
            or "segments" not in q)


class _Run:
    def __init__(self, args, tracks, root):
        self.args, self.root = args, root
        self.cache = bcache.load_cache(Path(args.cache))
        self.stop = False
        self.state = {"state": "running", "total": len(tracks), "done": 0, "cached": 0, "ok": 0,
                      "failed": 0, "workers": 0, "started_at": _now(), "updated_at": _now(),
                      "message": "Analyse laeuft", "pid": None}
        self.pending_tracks = []
        for t in tracks:
            e = self.cache.get(t["rel"])
            current = bool(
                e and e.get("ok") and bcache.entry_is_current(
                    e, size=t.get("size"), mtime_ns=t.get("mtime_ns"),
                    engine_id=engine.engine_id(), revision=engine.ANALYSIS_REVISION,
                ) and bcache.entry_hash_matches(e, self.root / t["rel"])
            )
            if current and not _needs_segment_quality(e, t) and not _needs_fine_tempo(e, t):
                self.state["cached"] += 1
                self.state["done"] += 1
            elif current:
                # Carry the validated cache entry into the worker: only the missing part is measured.
                self.pending_tracks.append({**t, "_cached_entry": e})
            else:
                self.pending_tracks.append(t)
        self._dirty, self._last_flush = 0, time.monotonic()

    def flush(self, force: bool = False) -> None:
        if not force and self._dirty < FLUSH_EVERY_RESULTS and time.monotonic() - self._last_flush < FLUSH_EVERY_SECONDS:
            return
        if self._dirty:
            bcache.save_cache(Path(self.args.cache), self.cache)
        self.state["updated_at"] = _now()
        write_json_atomic(Path(self.args.progress), self.state)
        self._dirty, self._last_flush = 0, time.monotonic()

    def record(self, entry: dict) -> None:
        self.cache[entry["rel"]] = entry
        self.state["done"] += 1
        self.state["ok" if entry["ok"] else "failed"] += 1
        self._dirty += 1
        self.flush()

    def execute(self, workers: int) -> None:
        self.state["workers"] = workers
        queue = list(self.pending_tracks)
        restarts = 0
        ctx = multiprocessing.get_context("spawn")
        while queue and not self.stop:
            pool = ProcessPoolExecutor(max_workers=workers, mp_context=ctx, max_tasks_per_child=TASKS_PER_CHILD)
            futures: dict = {}
            broken = False
            try:
                while (queue or futures) and not self.stop:
                    while queue and len(futures) < workers * 2 and not broken:
                        t = queue.pop(0)
                        futures[pool.submit(_analyze_task, str(self.root), t)] = t
                    if not futures:
                        break
                    done, _ = wait(futures, timeout=1.0, return_when=FIRST_COMPLETED)
                    for fut in done:
                        t = futures.pop(fut)
                        try:
                            self.record(fut.result())
                        except BrokenProcessPool:
                            self.record(_failed_entry(t, "Worker-Prozess abgestuerzt (evtl. zu wenig RAM)"))
                            broken = True
                    if broken:
                        break
                    self.flush()
                # Nach Stop: bereits laufende Tracks noch einsammeln
                for fut, t in list(futures.items()):
                    if self.stop and not fut.cancel():
                        try:
                            self.record(fut.result())
                        except Exception:  # noqa: BLE001
                            pass
            finally:
                pool.shutdown(wait=True, cancel_futures=True)
            if broken:
                restarts += 1
                queue = [t for t in futures.values() if t["rel"] not in self.cache] + queue
                if restarts > MAX_POOL_RESTARTS:
                    self.state["message"] = "Abbruch: Worker stuerzen wiederholt ab"
                    return


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="bpm_analyze.py", description="BPM-Analyse (read-only).")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--cache", required=True)
    ap.add_argument("--progress", required=True)
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args(argv)

    def fail(msg: str) -> int:
        write_json_atomic(Path(args.progress), {"state": "failed", "message": msg, "updated_at": _now(),
                                                "total": 0, "done": 0, "cached": 0, "ok": 0, "failed": 0})
        print(f"ERROR: {msg}", file=sys.stderr)
        return 2

    if not engine.engine_available():
        return fail("BPM-Engine (Essentia) ist nicht installiert")
    try:
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        root = Path(manifest["library_root"])
        tracks = list(manifest["tracks"])
    except (OSError, ValueError, KeyError, TypeError) as e:
        return fail(f"Manifest nicht lesbar: {e!r}")

    try:
        import psutil

        available = psutil.virtual_memory().available
    except Exception:  # noqa: BLE001
        available = 4 * 1024**3
    workers = choose_workers(args.workers, available)

    run = _Run(args, tracks, root)
    run.state["pid"] = __import__("os").getpid()

    def _stop(_sig, _frame):
        run.stop = True

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    run.flush(force=True)
    run.execute(workers)
    run.state["state"] = "cancelled" if run.stop else "finished"
    run.state["message"] = "Analyse abgebrochen" if run.stop else run.state["message"].replace("laeuft", "abgeschlossen")
    run.flush(force=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
