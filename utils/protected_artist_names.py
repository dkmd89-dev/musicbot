"""
Artist-Namen, die ein Trennzeichen enthalten und trotzdem EIN Artist sind
("Earth, Wind & Fire", "AC/DC", "Darryl & Don Ellis").

Zwei Quellen:

- ``artist_overrides.json``: Zielwerte mit Trennzeichen (Pflege im Control
  Center). Ein Schluessel zaehlt mit, wenn er sich nur durch Kommas vom Wert
  unterscheidet; andere Schreibweisen ("miksu/macloud") werden weiter getrennt.
- der laufende Track (``protecting``): Kanalname und Titel nennen denselben
  Namen, oder ein "- Topic"-Kanal traegt ihn.

Alle Stellen, die Artist-Strings trennen, gehen ueber ``split_protected``.
"""

import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Callable, Dict, Iterable, Iterator, List, Optional

_SEPARATOR = re.compile(r"[,&/+;]|\s(?:x|and|und)\s", re.IGNORECASE)
_CHANNEL_SUFFIX = re.compile(r"(?:\s+-\s+topic|\s*vevo|\s+official)$", re.IGNORECASE)
_TITLE_DASH = re.compile(r"\s+[-–—]\s+")

_DEFAULT_OVERRIDE_FILE = (
    Path(__file__).resolve().parent.parent / "mapping" / "artist_overrides.json"
)
_override_file = _DEFAULT_OVERRIDE_FILE
_override_cache: tuple = (None, {})
_track_names: ContextVar[Dict[str, str]] = ContextVar("track_names", default={})


def set_override_file(path: Optional[Path]) -> None:
    """Setzt die Override-Datei; ``None`` stellt den Standard wieder her."""
    global _override_file, _override_cache
    _override_file = Path(path) if path else _DEFAULT_OVERRIDE_FILE
    _override_cache = (None, {})


def _from_overrides() -> Dict[str, str]:
    global _override_cache
    try:
        stamp = _override_file.stat().st_mtime_ns
        if _override_cache[0] != stamp:
            data = json.loads(_override_file.read_text(encoding="utf-8"))
            names: Dict[str, str] = {}
            for key, value in data.items():
                if not isinstance(value, str) or not _SEPARATOR.search(value):
                    continue
                names[value.lower()] = value
                if key.lower().replace(",", "") == value.lower().replace(",", ""):
                    names[key.lower()] = value
            _override_cache = (stamp, names)
    except (OSError, ValueError, AttributeError):
        return {}
    return _override_cache[1]


def _all_names() -> Dict[str, str]:
    return {**_track_names.get(), **_from_overrides()}


def canonical(name: Optional[str]) -> Optional[str]:
    """
    Kanonische Schreibweise, wenn ``name`` als Ganzes geschuetzt ist.

    @example canonical("AC/DC - Topic")  # "AC/DC", sofern geschuetzt
    """
    if not name:
        return None
    names = _all_names()
    text = name.strip()
    return names.get(text.lower()) or names.get(
        _CHANNEL_SUFFIX.sub("", text).strip().lower()
    )


def split_protected(text: str, splitter: Callable[[str], List[str]]) -> List[str]:
    """
    Wendet ``splitter`` auf ``text`` an, ohne geschuetzte Namen zu zerlegen.

    @example split_protected("AC/DC, Sia", lambda s: s.split(", "))
    """
    kept: List[str] = []
    for name, spelling in sorted(_all_names().items(), key=lambda i: -len(i[0])):
        pattern = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.IGNORECASE)
        if pattern.search(text):
            text = pattern.sub(f"\ue000{len(kept)}\ue001", text)
            kept.append(spelling)

    def restore(part: str) -> str:
        return re.sub("\ue000(\\d+)\ue001", lambda m: kept[int(m.group(1))], part)

    return [restore(part) for part in splitter(text)]


def _plain(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


def names_from_track(
    channel: Optional[str],
    title: Optional[str],
    artists: Optional[Iterable[str]] = None,
) -> Dict[str, str]:
    """
    Namen, die der Track selbst als unteilbar ausweist.

    @example names_from_track("AC/DC", "AC/DC - Thunderstruck")
    """
    channel = (channel or "").strip()
    if not channel:
        return {}
    base = _CHANNEL_SUFFIX.sub("", channel).strip()
    found: Dict[str, str] = {}

    head = _TITLE_DASH.split(title or "", maxsplit=1)
    if len(head) == 2 and _SEPARATOR.search(head[0]):
        name = head[0].strip()
        if _plain(name) == _plain(base):
            found[name.lower()] = name
            found[base.lower()] = name

    is_topic = channel.lower().endswith("- topic")
    if is_topic and len(list(artists or [])) <= 1 and _SEPARATOR.search(base):
        found[base.lower()] = base
    return found


@contextmanager
def protecting(names: Dict[str, str]) -> Iterator[None]:
    """Schuetzt ``names`` zusaetzlich fuer die Dauer des Blocks."""
    token = _track_names.set({**_track_names.get(), **names})
    try:
        yield
    finally:
        _track_names.reset(token)
