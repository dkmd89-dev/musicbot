"""Persistente, prozesssichere Zuordnung von Künstlern zu Discogs-IDs."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator


_LOCK = threading.RLock()


def normalize_artist_key(name: str) -> str:
    return " ".join(str(name or "").strip().casefold().split())


class DiscogsArtistIdStore:
    """Speichert bestätigte und ungeklärte Discogs-Künstleridentitäten."""

    def __init__(self, mapping_dir: Path | str):
        self.mapping_dir = Path(mapping_dir)
        self.path = self.mapping_dir / "discogs_artist_ids.json"

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_name(f".{self.path.name}.lock")

        with _LOCK, lock_path.open("a+", encoding="utf-8") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"version": 1, "artists": {}}

        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(
                f"Discogs-ID-Datenbank kann nicht gelesen werden: {exc}"
            ) from exc

        if not isinstance(data, dict) or not isinstance(
            data.get("artists"), dict
        ):
            raise ValueError("Ungültiges Format der Discogs-ID-Datenbank.")

        return data

    @staticmethod
    def _key(artist_name: str, role: str | None = None) -> str:
        key = normalize_artist_key(artist_name)
        if not key:
            return ""
        if role is None:
            return key
        if role not in {"main", "featured"}:
            raise ValueError("role muss 'main' oder 'featured' sein.")
        return f"{role}:{key}"

    def get(
        self,
        artist_name: str,
        role: str | None = None,
    ) -> dict[str, Any] | None:
        key = self._key(artist_name, role)
        if not key:
            return None

        with self._locked():
            entry = self._load()["artists"].get(key)
            return dict(entry) if isinstance(entry, dict) else None

    def get_by_key(self, key: str) -> dict[str, Any] | None:
        """Eintrag über den vollständigen Schlüssel (``main:<name>``/``featured:<name>``)."""
        with self._locked():
            entry = self._load()["artists"].get(key)
            return dict(entry) if isinstance(entry, dict) else None

    def upsert(
        self,
        artist_name: str,
        entry: dict[str, Any],
        role: str | None = None,
    ) -> None:
        key = self._key(artist_name, role)
        if not key:
            raise ValueError("Künstlername darf nicht leer sein.")

        if entry.get("status") not in {
            "confirmed", "ambiguous", "unresolved"
        }:
            raise ValueError("Ungültiger Discogs-Identitätsstatus.")

        if entry.get("status") == "confirmed":
            artist_id = entry.get("discogs_artist_id")
            if not isinstance(artist_id, int) or artist_id <= 0:
                raise ValueError("Bestätigte Discogs-ID ist ungültig.")

        with self._locked():
            data = self._load()
            data["version"] = 1
            data["artists"][key] = dict(entry)
            self._atomic_write(data)

    def read_snapshot(self) -> tuple[dict[str, Any], str]:
        """Liefert (Daten, Etag) konsistent unter der Store-Sperre.

        Der Etag ist der SHA-256 der Rohbytes; fehlt die Datei, ist es der
        Hash der leeren Bytefolge. Für die Verwaltung im Control Center.
        """
        with self._locked():
            raw = self.path.read_bytes() if self.path.exists() else b""
            return self._load(), hashlib.sha256(raw).hexdigest()

    def delete_entry(
        self,
        key: str,
        expected_etag: str,
        before_write: Callable[[Path], Any] | None = None,
    ) -> str | None:
        """Entfernt genau einen Eintrag, wenn die Datei seit dem Laden unverändert ist.

        Gibt den neuen Etag zurück. ``None`` bedeutet: Etag veraltet oder
        Eintrag nicht vorhanden (``KeyError`` für Letzteres), es wurde nichts
        geschrieben. ``before_write`` (Backup) läuft unter der Sperre; wirft es,
        bleibt die Datei unverändert.
        """
        with self._locked():
            raw = self.path.read_bytes() if self.path.exists() else b""
            if hashlib.sha256(raw).hexdigest() != expected_etag:
                return None
            data = self._load()
            if key not in data["artists"]:
                raise KeyError(key)
            if before_write is not None:
                before_write(self.path)
            del data["artists"][key]
            self._atomic_write(data)
            return hashlib.sha256(self.path.read_bytes()).hexdigest()

    def _atomic_write(self, data: dict[str, Any]) -> None:
        payload = json.dumps(
            data, indent=2, ensure_ascii=False
        ) + "\n"

        old_mode = (
            self.path.stat().st_mode & 0o777
            if self.path.exists()
            else 0o600
        )

        fd, temp_name = tempfile.mkstemp(
            prefix=f".{self.path.name}.",
            suffix=".tmp",
            dir=str(self.path.parent),
        )

        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())

            os.chmod(temp_name, old_mode)
            os.replace(temp_name, self.path)

            dir_fd = os.open(self.path.parent, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)

        except Exception:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
