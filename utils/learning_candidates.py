"""Kandidaten für automatisch gelernte Artist-Daten.

Ein Alias, ein bekannter Artist oder eine Schreibweise wird erst übernommen,
wenn mehrere verschiedene Songs dasselbe belegen. Bis dahin steht die Angabe in
`learning_candidates.json` im Mapping-Verzeichnis und hat keine Wirkung.
"""

from __future__ import annotations

import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Iterator

from logger import get_module_logger
from utils.atomic_file import atomic_write_text
from utils.file_lock import cross_process_lock

logger = get_module_logger("LearningCandidates")

FILE_NAME = "learning_candidates.json"
REQUIRED_SONGS = 2
# Begrenzt die Datei; der am längsten nicht mehr gesehene Kandidat fällt weg.
MAX_CANDIDATES = 500

_BRACKETS = re.compile(r"\([^)]*\)|\[[^\]]*\]")
_current_song: ContextVar[str] = ContextVar("learning_song", default="")


def _song_key(title: str) -> str:
    """Vergleichsform eines Titels, z. B. „Toto - Africa (HD)“ → „toto africa“."""
    text = _BRACKETS.sub(" ", title or "") or title or ""
    return " ".join(re.findall(r"\w+", text.casefold()))


@contextmanager
def observing(title: str) -> Iterator[None]:
    """Belege innerhalb des Blocks gehören zum Song `title`.

    Außerhalb eines Songs ist nichts belegt, dort wird nichts gelernt.
    """
    token = _current_song.set(_song_key(title))
    try:
        yield
    finally:
        _current_song.reset(token)


def _load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError:
        # Nur Zwischenstände: Ein Neuanfang kostet höchstens eine Bestätigung.
        logger.warning(f"⚠️ {path.name} ist beschädigt und wird neu begonnen")
        return {}
    return data if isinstance(data, dict) else {}


def _key(kind: str, name: str) -> str:
    return f"{kind}:{name.strip().casefold()}"


def confirm(mapping_dir: Path, kind: str, name: str, value: str) -> bool:
    """Zählt den aktuellen Song als Beleg für `name → value`.

    Liefert True, sobald `REQUIRED_SONGS` verschiedene Songs denselben Wert
    belegen; der Kandidat ist damit erledigt. Ein abweichender Wert beginnt neu.

    Example:
        with observing("Eminem - Without Me"):
            confirm(mapping_dir, "alias", "EminemMusic", "Eminem")
    """
    song = _current_song.get()
    if not song:
        return False
    path = Path(mapping_dir) / FILE_NAME
    with cross_process_lock(path):
        data = _load(path)
        key = _key(kind, name)
        entry = data.pop(key, None)
        known = isinstance(entry, dict) and entry.get("value") == value
        songs = list(entry.get("songs") or []) if known else []
        if song not in songs:
            songs.append(song)
        confirmed = len(songs) >= REQUIRED_SONGS
        if not confirmed:
            data[key] = {"value": value, "songs": songs}
            for oldest in list(data)[:-MAX_CANDIDATES]:
                del data[oldest]
        atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    logger.debug(
        f"🧠 {kind} '{name}' → '{value}': {len(songs)}/{REQUIRED_SONGS} Songs"
    )
    return confirmed


def is_pending(mapping_dir: Path, value: str) -> bool:
    """True, wenn ein Alias oder bekannter Artist für `value` auf Bestätigung wartet."""
    target = value.strip().casefold()
    return any(
        key.startswith(("alias:", "known_artist:"))
        and isinstance(entry, dict)
        and str(entry.get("value", "")).casefold() == target
        for key, entry in _load(Path(mapping_dir) / FILE_NAME).items()
    )
