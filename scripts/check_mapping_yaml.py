#!/usr/bin/env python3
"""
YAML-Syntax-Check fuer Dateien im mapping/-Verzeichnis.

Verwendung:
    python scripts/check_mapping_yaml.py genre_hierarchy.yaml
    python scripts/check_mapping_yaml.py               # alle *.yaml / *.yml
"""

import sys
from pathlib import Path

import yaml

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
        data = yaml.safe_load(content)
        size = len(content)
        # Grobe Struktur-Info: Top-Level-Keys, damit man sieht, was drin ist
        if isinstance(data, dict):
            keys = list(data.keys())[:5]
            more = f" (+{len(data) - 5} weitere)" if len(data) > 5 else ""
            summary = f"{len(data)} Top-Level-Keys: {keys}{more}"
        elif isinstance(data, list):
            summary = f"{len(data)} Listeneinträge"
        else:
            summary = type(data).__name__
        print(f"✅ {path.name} — YAML valide ({size:,} bytes, {summary})")
        return True
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        print(f"❌ {path.name} — YAML kaputt:")
        if mark is not None:
            line = mark.line + 1  # PyYAML ist 0-basiert
            col = mark.column + 1
            print(f"   Zeile {line}, Spalte {col}: {e.problem or e}")
            lines = content.splitlines()
            if 1 <= line <= len(lines):
                bad = lines[line - 1]
                print()
                print(f"   {line:>3} | {bad}")
                print(f"       | {' ' * (col - 1)}^")
        else:
            print(f"   {e}")
        return False
    except Exception as e:
        print(f"❌ {path.name} — Unerwarteter Fehler: {e}")
        return False


def main() -> int:
    if len(sys.argv) < 2:
        files = sorted(
            list(MAPPING_DIR.glob("*.yaml")) + list(MAPPING_DIR.glob("*.yml"))
        )
        if not files:
            print(f"❌ Keine .yaml/.yml-Dateien in {MAPPING_DIR}")
            return 1
        print(f"🔍 Pruefe {len(files)} YAML-Dateien in {MAPPING_DIR}\n")
        results = [check_file(f) for f in files]
        print()
        ok = sum(results)
        print(f"Ergebnis: {ok}/{len(results)} YAML-Dateien valide")
        return 0 if all(results) else 1

    target = Path(sys.argv[1])
    if not target.is_absolute():
        target = MAPPING_DIR / target
    return 0 if check_file(target) else 1


if __name__ == "__main__":
    sys.exit(main())
