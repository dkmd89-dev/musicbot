# -*- coding: utf-8 -*-
"""
Kategorien der Genre-Filter-Datei.

`genre_filters.yaml` bleibt für den Bot eine flache Liste. Die Gliederung steht nur
in Kommentar-Überschriften der Form "# 1. Name". Dieses Modul liest sie und schreibt
die Liste so zurück, dass Überschriften und übrige Kommentare erhalten bleiben.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional

import yaml

_HEADING = re.compile(r"^\s*#\s*\d+\.\s+(.+?)\s*$")
_DIVIDER = re.compile(r"^\s*(#\s*=+\s*)?$")


@dataclass
class Category:
    name: str
    lines: List[str] = field(default_factory=list)  # Überschrift samt Notizen, wie in der Datei


@dataclass
class Layout:
    preamble: List[str]                 # alles bis einschließlich der Zeile mit dem Root-Key
    notes: List[str]                    # Kommentare vor der ersten Überschrift
    categories: List[Category]
    item_categories: List[Optional[int]]  # je Listeneintrag der Datei die Kategorie


def parse(text: str, root_key: str, item_count: int) -> Optional[Layout]:
    """Zerlegt die Datei. `None`, wenn sie nicht als Block-Liste unter `root_key`
    aufgebaut ist; dann lassen sich Kommentare nicht zuverlässig erhalten.

    @example parse("IGNORE_SECONDARY:\\n  # 1. Länder\\n  - usa\\n", "IGNORE_SECONDARY", 1)
    """
    lines = text.splitlines()
    root = re.compile(rf"^{re.escape(root_key)}:\s*(#.*)?$")
    start = next((i for i, line in enumerate(lines) if root.match(line)), None)
    if start is None:
        return None

    layout = Layout(preamble=lines[: start + 1], notes=[], categories=[], item_categories=[])
    pending: List[str] = []  # Leer- und Trennzeilen, die zur nächsten Überschrift gehören können
    current: Optional[List[str]] = None

    def flush() -> None:
        target = current if current is not None else layout.notes
        target.extend(pending)
        pending.clear()

    for line in lines[start + 1:]:
        stripped = line.lstrip()
        if stripped == "-" or stripped.startswith("- "):
            flush()
            layout.item_categories.append(len(layout.categories) - 1 if layout.categories else None)
            continue
        heading = _HEADING.match(line)
        if heading:
            current = pending + [line]
            pending = []
            layout.categories.append(Category(name=heading.group(1), lines=current))
        elif _DIVIDER.match(line):
            pending.append(line)
        elif stripped.startswith("#"):
            flush()
            (current if current is not None else layout.notes).append(line)
        # Sonst: Fortsetzungszeile eines langen Werts, sie wird neu geschrieben.
    flush()

    return layout if len(layout.item_categories) == item_count else None


def render(layout: Layout, values: List[str], assignment: List[Optional[int]]) -> str:
    """Setzt die Datei neu zusammen; `values` und `assignment` sind gleich lang und
    bereits nach Kategorie geordnet (ohne Kategorie zuerst)."""
    def items(index: Optional[int]) -> List[str]:
        return [
            "  " + yaml.safe_dump([value], allow_unicode=True, width=10**6).rstrip("\n")
            for value, category in zip(values, assignment) if category == index
        ]

    lines = layout.preamble + layout.notes + items(None)
    for index, category in enumerate(layout.categories):
        lines += category.lines + items(index)
    return "\n".join(lines).rstrip("\n") + "\n"
