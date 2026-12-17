#!/usr/bin/env python3
"""
JSON-Syntax-Check fuer Dateien im mapping/-Verzeichnis.

Verwendung:
    python scripts/check_mapping_json.py artist_overrides.json
    python scripts/check_mapping_json.py               # alle *.json checken
"""

import json
import sys
from pathlib import Path

MAPPING_DIR = Path("/mnt/128ssd/musicbot/mapping")


def check_file(path: Path) -> bool:
    if not path.exists():
        print(f"❌ {path} — Datei existiert nicht")
        return False

    try:
        content = path.read_text(encoding="utf-8")
    except Exception as e:
        print(f"❌ {path.name} — Lesefehler: {e}")
        return False

    try:
        json.loads(content)
        print(f"✅ {path.name} — JSON valide ({len(content):,} bytes)")
        return True
    except json.JSONDecodeError as e:
        print(f"❌ {path.name} — JSON kaputt:")
        print(f"   Zeile {e.lineno}, Spalte {e.colno}: {e.msg}")
        lines = content.splitlines()
        if 1 <= e.lineno <= len(lines):
            bad = lines[e.lineno - 1]
            print()
            print(f"   {e.lineno:>3} | {bad}")
            print(f"       | {' ' * (e.colno - 1)}^")
        return False


def main() -> int:
    if len(sys.argv) < 2:
        files = sorted(MAPPING_DIR.glob("*.json"))
        if not files:
            print(f"❌ Keine .json-Dateien in {MAPPING_DIR}")
            return 1
        print(f"🔍 Pruefe {len(files)} JSON-Dateien in {MAPPING_DIR}\n")
        results = [check_file(f) for f in files]
        print()
        ok = sum(results)
        print(f"Ergebnis: {ok}/{len(results)} JSON-Dateien valide")
        return 0 if all(results) else 1

    target = Path(sys.argv[1])
    if not target.is_absolute():
        target = MAPPING_DIR / target
    return 0 if check_file(target) else 1


if __name__ == "__main__":
    sys.exit(main())
