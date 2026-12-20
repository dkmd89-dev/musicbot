#!/usr/bin/env python3
# scripts/bpm_reference_worksheet.py
# -*- coding: utf-8 -*-
"""
Erzeugt data/beatport_reference_review.csv: die Arbeitsliste der unsicheren BPM-Tracks
fuer die manuelle Beatport-Recherche (siehe services/bpm/reference_worksheet.py).

Liest nur data/bpm_scan.json und data/bpm_analysis_cache.json. Es oeffnet keine
Audiodatei, schreibt nichts in die Bibliothek und ruft kein Netzwerk auf. Die Datei
wird atomar ersetzt; eine bereits ausgefuellte Datei wird ohne --force nicht ueberschrieben.

Aufruf (aus dem Repo-Root):

    python3 scripts/bpm_reference_worksheet.py [--out PFAD] [--force]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.bpm import cache as bcache  # noqa: E402
from services.bpm import reference_worksheet as ws  # noqa: E402
from services.bpm import service as bsvc  # noqa: E402


def _has_user_input(path: Path) -> bool:
    """True, wenn in der vorhandenen Datei bereits beatport_bpm-Werte stehen."""
    from services.bpm import reference_csv as rcsv

    try:
        parsed = rcsv.parse_csv(path.read_text(encoding="utf-8"))
    except OSError:
        return False
    return parsed.worksheet and bool(parsed.valid_rows or parsed.invalid_rows)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=None, help="Zieldatei (Standard: data/beatport_reference_review.csv)")
    parser.add_argument("--force", action="store_true", help="auch eine bereits ausgefuellte Datei ersetzen")
    args = parser.parse_args(argv)

    try:
        scan = json.loads(bsvc.scan_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print("Kein Scan vorhanden. Bitte zuerst im BPM Analyzer die Bibliothek scannen.", file=sys.stderr)
        return 2
    cache = bcache.load_cache(bsvc.cache_path())
    text, summary = ws.build_csv_text(scan, cache)

    out = args.out or bsvc.scan_path().parent / ws.DEFAULT_FILENAME
    if out.exists() and not args.force and _has_user_input(out):
        print(f"{out} enthaelt bereits eingetragene Werte. Mit --force ersetzen.", file=sys.stderr)
        return 3
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    os.replace(tmp, out)

    print(f"Scan {scan.get('scan_id')} vom {scan.get('scanned_at')}")
    for key, value in summary.items():
        print(f"{key:24} {value}")
    print(f"Datei: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
