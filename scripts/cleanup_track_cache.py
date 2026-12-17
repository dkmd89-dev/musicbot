#!/usr/bin/env python3
"""
cleanup_track_cache.py — Interaktive Cache-Bereinigung fuer musicbot.

Start:   python3 cleanup_track_cache.py
         (dann Titel eingeben, Enter)

Beenden: 'q' oder Ctrl+C
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

CACHE_DIR = Path(os.environ.get("CACHE_DIR", "/mnt/128ssd/musicbot/cache"))
BACKUP_DIR = Path(os.environ.get("BACKUP_DIR", "/mnt/128ssd/musicbot/backups"))

IDX_CONTENT = CACHE_DIR / "duplicate_cache/content_duplicates.json"
IDX_URL     = CACHE_DIR / "duplicate_cache/url_duplicates.json"
IDX_VIDEOID = CACHE_DIR / "metadata_cache/video_id_index.json"
IDX_DLHIST  = CACHE_DIR / "download_history/download_history.json"

HASH_DIRS = [CACHE_DIR / "metadata_cache", CACHE_DIR / "lyrics_cache"]
COVERS_DIR = CACHE_DIR / "covers"


def load_json(p: Path) -> Any:
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(p: Path, data: Any) -> None:
    tmp = p.with_name(p.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    tmp.replace(p)


def _get_str(entry: dict, *keys: str) -> str | None:
    for k in keys:
        v = entry.get(k)
        if isinstance(v, str):
            return v
    return None


def entry_matches(entry: Any, title: str) -> bool:
    """Exakter Titel-Match (case-insensitive)."""
    if not isinstance(entry, dict):
        return False
    t = _get_str(entry, "title", "track_title", "song_title", "video_title")
    if t is None:
        return False
    return t.strip().lower() == title.strip().lower()


def json_references_track(obj: Any, title: str) -> bool:
    """True, wenn ein String-Leaf exakt == title (ci)."""
    tl = title.strip().lower()

    def walk(node: Any) -> bool:
        if isinstance(node, str):
            return node.strip().lower() == tl
        if isinstance(node, dict):
            return any(walk(v) for v in node.values())
        if isinstance(node, list):
            return any(walk(v) for v in node)
        return False

    return walk(obj)


class Plan:
    def __init__(self):
        self.content_hashes: set[str] = set()
        self.index_removals: dict[Path, list[str]] = {}
        self.hash_files: list[Path] = []
        self.cover_files: list[Path] = []
        self.dlhistory_edits: list[tuple[str, int | None]] = []

    def total(self) -> int:
        return (
            sum(len(v) for v in self.index_removals.values())
            + len(self.hash_files)
            + len(self.cover_files)
            + len(self.dlhistory_edits)
        )


def plan_cleanup(title: str) -> Plan:
    plan = Plan()

    if IDX_CONTENT.is_file():
        data = load_json(IDX_CONTENT)
        if isinstance(data, dict):
            for k, v in data.items():
                if entry_matches(v, title):
                    plan.content_hashes.add(k)
                    plan.index_removals.setdefault(IDX_CONTENT, []).append(k)

    if IDX_URL.is_file():
        data = load_json(IDX_URL)
        if isinstance(data, dict):
            for k, v in data.items():
                if entry_matches(v, title):
                    plan.index_removals.setdefault(IDX_URL, []).append(k)

    if IDX_VIDEOID.is_file():
        data = load_json(IDX_VIDEOID)
        if isinstance(data, dict):
            for k, v in data.items():
                if entry_matches(v, title):
                    plan.index_removals.setdefault(IDX_VIDEOID, []).append(k)

    for d in HASH_DIRS:
        if not d.is_dir():
            continue
        for h in plan.content_hashes:
            p = d / f"{h}.json"
            if p.is_file():
                plan.hash_files.append(p)

    if COVERS_DIR.is_dir():
        for p in COVERS_DIR.glob("*.json"):
            try:
                data = load_json(p)
            except Exception:
                continue
            if json_references_track(data, title):
                plan.cover_files.append(p)

    if IDX_DLHIST.is_file():
        data = load_json(IDX_DLHIST)
        if isinstance(data, dict):
            for k, v in data.items():
                if isinstance(v, list):
                    for i, item in enumerate(v):
                        if entry_matches(item, title):
                            plan.dlhistory_edits.append((k, i))
                elif entry_matches(v, title):
                    plan.dlhistory_edits.append((k, None))
        elif isinstance(data, list):
            for i, v in enumerate(data):
                if entry_matches(v, title):
                    plan.dlhistory_edits.append(("", i))

    return plan


def apply_plan(plan: Plan) -> None:
    for f, keys in plan.index_removals.items():
        data = load_json(f)
        if not isinstance(data, dict):
            continue
        for k in keys:
            data.pop(k, None)
        save_json(f, data)

    for p in plan.hash_files + plan.cover_files:
        p.unlink()

    if plan.dlhistory_edits and IDX_DLHIST.is_file():
        data = load_json(IDX_DLHIST)
        by_key: dict[str, list[int]] = {}
        remove_keys: list[str] = []
        for k, i in plan.dlhistory_edits:
            if i is None:
                remove_keys.append(k)
            else:
                by_key.setdefault(k, []).append(i)
        if isinstance(data, dict):
            for k, idxs in by_key.items():
                arr = data.get(k)
                if isinstance(arr, list):
                    for i in sorted(idxs, reverse=True):
                        try:
                            del arr[i]
                        except IndexError:
                            pass
                    if not arr:
                        data.pop(k, None)
            for k in remove_keys:
                data.pop(k, None)
        elif isinstance(data, list):
            for i in sorted({i for _, i in plan.dlhistory_edits if i is not None}, reverse=True):
                try:
                    del data[i]
                except IndexError:
                    pass
        save_json(IDX_DLHIST, data)


def report(plan: Plan, title: str) -> None:
    if plan.total() == 0:
        print(f"❌ Keine Cache-Eintraege fuer: {title}\n")
        return

    cd = {}
    if IDX_CONTENT.is_file():
        try:
            cd = load_json(IDX_CONTENT)
        except Exception:
            pass

    print(f"\n🔍 Gefunden: {plan.total()} Eintrag/Eintraege\n")

    if plan.content_hashes:
        # Warnung bei mehreren unterschiedlichen Artists
        artists = set()
        for h in plan.content_hashes:
            e = cd.get(h, {})
            artists.add(e.get("artist", "?"))

        print("Track-Zuordnung:")
        for h in sorted(plan.content_hashes):
            e = cd.get(h, {})
            a = e.get("artist", "?")
            t = e.get("title", "?")
            fp = e.get("file_path", "")
            print(f"  • {a} — {t}")
            if fp:
                print(f"    {fp}")
        if len(artists) > 1:
            print(f"\n⚠️  WARNUNG: {len(artists)} verschiedene Artists matchen diesen Titel!")
            print(f"   Artists: {', '.join(sorted(artists))}")
            print("   Bitte genau pruefen.\n")
        print()

    for f, keys in plan.index_removals.items():
        print(f"Index {f.relative_to(CACHE_DIR)}: {len(keys)} Eintrag/Eintraege")
        for k in keys[:5]:
            print(f"  -> {k}")
        if len(keys) > 5:
            print(f"  ... und {len(keys) - 5} weitere")
        print()

    if plan.hash_files:
        print(f"Metadata/Lyrics: {len(plan.hash_files)} Datei(en)")
        for p in plan.hash_files:
            print(f"  -> {p.relative_to(CACHE_DIR)}")
        print()

    if plan.cover_files:
        print(f"Covers: {len(plan.cover_files)} Datei(en)")
        for p in plan.cover_files:
            print(f"  -> {p.relative_to(CACHE_DIR)}")
        print()

    if plan.dlhistory_edits:
        print(f"Download-History: {len(plan.dlhistory_edits)} Eintrag/Eintraege")
        for k, i in plan.dlhistory_edits[:10]:
            loc = f"{k}[{i}]" if i is not None else k
            print(f"  -> {loc}")
        if len(plan.dlhistory_edits) > 10:
            print(f"  ... und {len(plan.dlhistory_edits) - 10} weitere")
        print()


def verify(title: str, backup: Path | None) -> bool:
    ok = True
    for f in [IDX_CONTENT, IDX_URL, IDX_VIDEOID, IDX_DLHIST]:
        if not f.is_file():
            continue
        try:
            data = load_json(f)
        except Exception as e:
            print(f"❌ JSON invalid: {f.relative_to(CACHE_DIR)}: {e}")
            ok = False
            continue

        def _iter(obj):
            if isinstance(obj, dict):
                for v in obj.values():
                    if isinstance(v, list):
                        yield from v
                    else:
                        yield v
            elif isinstance(obj, list):
                yield from obj

        if any(entry_matches(v, title) for v in _iter(data)):
            print(f"⚠️  Noch Treffer in: {f.relative_to(CACHE_DIR)}")
            ok = False

    if not ok and backup:
        print(f"Restore: cp -a {backup}/. {CACHE_DIR}/")
    return ok


def interactive_loop() -> int:
    print("🎵 Musicbot Cache Cleanup")
    print(f"Cache: {CACHE_DIR}")
    print("Beenden: 'q' oder Ctrl+C\n")

    while True:
        try:
            title = input("Titel eingeben: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nTschuess.")
            return 0

        if not title:
            continue
        if title.lower() in ("q", "quit", "exit", "beenden"):
            print("Tschuess.")
            return 0

        try:
            plan = plan_cleanup(title)
        except Exception as e:
            print(f"❌ Fehler bei der Suche: {e}\n")
            continue

        report(plan, title)

        if plan.total() == 0:
            continue

        try:
            ans = input("Anwenden? [j/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nAbgebrochen.\n")
            continue

        if ans not in ("j", "ja", "y", "yes"):
            print("Abgebrochen — nichts geaendert.\n")
            continue

        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        # Alte Backups entfernen (nur 1 behalten)
        for old in BACKUP_DIR.glob("cache.bak.*"):
            try:
                shutil.rmtree(old) if old.is_dir() else old.unlink()
                print(f"🗑  Altes Backup entfernt: {old.name}")
            except Exception as e:
                print(f"⚠️  Konnte altes Backup nicht entfernen: {old}: {e}")

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = BACKUP_DIR / f"cache.bak.{ts}"
        print(f"\n📦 Backup → {backup}")
        try:
            shutil.copytree(CACHE_DIR, backup, symlinks=True)
        except Exception as e:
            print(f"❌ Backup fehlgeschlagen: {e}")
            print("Abgebrochen.\n")
            continue

        try:
            apply_plan(plan)
        except Exception as e:
            print(f"❌ Fehler beim Loeschen: {e}")
            print(f"Restore: cp -a {backup}/. {CACHE_DIR}/")
            continue

        print("\n🔎 Verifikation …")
        ok = verify(title, backup)
        if ok:
            print(f"\n✅ Fertig. {plan.total()} Eintraege entfernt.\n")
        else:
            print(f"\n⚠️  Mit Warnungen beendet. Backup: {backup}\n")


def main() -> int:
    if not CACHE_DIR.is_dir():
        print(f"❌ Cache-Verzeichnis nicht gefunden: {CACHE_DIR}", file=sys.stderr)
        return 1
    try:
        interactive_loop()
    except KeyboardInterrupt:
        print("\nTschuess.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
