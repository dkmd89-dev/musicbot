"""Reine JSON-Syntaxprüfung für Mapping-Dateien."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class JsonCheckResult:
    path: Path
    ok: bool
    size: int = 0
    error: str = ""
    line: int | None = None
    column: int | None = None
    source_line: str = ""


def check_file(path: Path) -> JsonCheckResult:
    path = Path(path)
    if not path.exists():
        return JsonCheckResult(path=path, ok=False, error="Datei existiert nicht")

    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return JsonCheckResult(
            path=path, ok=False, error=f"Lesefehler: {exc}"
        )

    try:
        json.loads(content)
        return JsonCheckResult(path=path, ok=True, size=len(content))
    except json.JSONDecodeError as exc:
        lines = content.splitlines()
        source_line = (
            lines[exc.lineno - 1]
            if 1 <= exc.lineno <= len(lines)
            else ""
        )
        return JsonCheckResult(
            path=path,
            ok=False,
            error=exc.msg,
            line=exc.lineno,
            column=exc.colno,
            source_line=source_line,
        )
    except Exception as exc:
        return JsonCheckResult(
            path=path, ok=False, error=f"Unerwarteter Fehler: {exc}"
        )


def find_files(mapping_dir: Path) -> list[Path]:
    return sorted(Path(mapping_dir).glob("*.json"))
