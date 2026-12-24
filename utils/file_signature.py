# utils/file_signature.py
# -*- coding: utf-8 -*-
"""Cache-Schluessel aus Dateizustaenden."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Tuple


def file_signature(paths: Iterable[Path]) -> Tuple[Any, ...]:
    """Aendert sich, sobald sich Zeit, Groesse oder Inode einer Datei aendert oder sie verschwindet.

    @example file_signature([Path("mapping/genre_aliases.yaml")])
    """
    result = []
    for path in paths:
        try:
            stat = Path(path).stat()
            result.append((str(path), stat.st_mtime_ns, stat.st_size, stat.st_ino))
        except OSError:
            result.append((str(path), None))
    return tuple(result)
