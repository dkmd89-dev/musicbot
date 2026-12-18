"""Reine YAML-Syntaxprüfung für Mapping-Dateien."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class YamlCheckResult:
    path: Path
    ok: bool
    size: int = 0
    summary: str = ""
    error: str = ""
    line: int | None = None
    column: int | None = None
    source_line: str = ""


def _summary(data: Any) -> str:
    if isinstance(data, dict):
        keys = list(data.keys())[:5]
        more = f" (+{len(data) - 5} weitere)" if len(data) > 5 else ""
        return f"{len(data)} Top-Level-Keys: {keys}{more}"
    if isinstance(data, list):
        return f"{len(data)} Listeneinträge"
    return type(data).__name__


def check_file(path: Path) -> YamlCheckResult:
    path = Path(path)
    if not path.exists():
        return YamlCheckResult(path=path, ok=False, error="Datei existiert nicht")

    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return YamlCheckResult(
            path=path, ok=False, error=f"Lesefehler: {exc}"
        )

    try:
        data = yaml.safe_load(content)
        return YamlCheckResult(
            path=path,
            ok=True,
            size=len(content),
            summary=_summary(data),
        )
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        if mark is None:
            return YamlCheckResult(
                path=path, ok=False, error=f"YAML kaputt: {exc}"
            )
        line = mark.line + 1
        column = mark.column + 1
        lines = content.splitlines()
        source_line = lines[line - 1] if 1 <= line <= len(lines) else ""
        return YamlCheckResult(
            path=path,
            ok=False,
            error=getattr(exc, "problem", None) or str(exc),
            line=line,
            column=column,
            source_line=source_line,
        )
    except Exception as exc:
        return YamlCheckResult(
            path=path, ok=False, error=f"Unerwarteter Fehler: {exc}"
        )


def find_files(mapping_dir: Path) -> list[Path]:
    mapping_dir = Path(mapping_dir)
    return sorted(
        list(mapping_dir.glob("*.yaml")) + list(mapping_dir.glob("*.yml"))
    )
