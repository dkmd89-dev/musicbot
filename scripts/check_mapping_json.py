#!/usr/bin/env python3
"""JSON-Syntax-Check für Dateien im mapping/-Verzeichnis.

Verwendung:
    python scripts/check_mapping_json.py artist_overrides.json
    python scripts/check_mapping_json.py
"""

import sys
from pathlib import Path

from config import Config
from services.mapping_check_json import check_file, find_files


MAPPING_DIR = Path(Config.GENRE_MAPPING_DIR)


def _print_result(result) -> None:
    if result.ok:
        print(
            f"✅ {result.path.name} — JSON valide "
            f"({result.size:,} bytes)"
        )
        return

    if result.line is not None:
        print(f"❌ {result.path.name} — JSON kaputt:")
        print(
            f"   Zeile {result.line}, Spalte {result.column}: "
            f"{result.error}"
        )
        if result.source_line:
            print()
            print(f"   {result.line:>3} | {result.source_line}")
            print(f"       | {' ' * (result.column - 1)}^")
        return

    print(f"❌ {result.path} — {result.error}")


def main() -> int:
    if len(sys.argv) < 2:
        files = find_files(MAPPING_DIR)
        if not files:
            print(f"❌ Keine .json-Dateien in {MAPPING_DIR}")
            return 1

        print(f"🔍 Prüfe {len(files)} JSON-Dateien in {MAPPING_DIR}\n")
        results = [check_file(path) for path in files]
        for result in results:
            _print_result(result)
        print()
        ok = sum(result.ok for result in results)
        print(f"Ergebnis: {ok}/{len(results)} JSON-Dateien valide")
        return 0 if all(result.ok for result in results) else 1

    target = Path(sys.argv[1])
    if not target.is_absolute():
        target = MAPPING_DIR / target
    result = check_file(target)
    _print_result(result)
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
