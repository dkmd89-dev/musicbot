# -*- coding: utf-8 -*-
"""Regression: Tests duerfen nie in das echte data/-Verzeichnis schreiben.

Anlass: tests/test_library_repair_navidrome_automation.py rief scripts/library_repair.py::main()
ohne Config.DATA_DIR-Patch auf; das Journal landete in data/library_repair_journal.jsonl.
Die Tests hier lesen die echten Dateien nur und schreiben nie hinein."""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from config import Config
from services.library_repair import run_tracking as rt
from services.library_repair.journal import JournalEntry, RepairJournal

REPO_ROOT = Path(__file__).resolve().parent.parent
REAL_DATA = REPO_ROOT / "data"
REAL_JOURNAL = REAL_DATA / "library_repair_journal.jsonl"
MARKER = "ISOLATION-REGRESSION-MARKER-6f1c"


def _real_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""


def test_data_dir_is_not_the_real_production_directory():
    d = Path(Config.DATA_DIR).resolve()
    assert d != REAL_DATA.resolve() and REAL_DATA.resolve() not in d.parents


def test_data_dir_is_unique_per_test_and_empty_at_start():
    d = Path(Config.DATA_DIR)
    assert d.is_dir() and not any(d.iterdir())
    (d / "marker.txt").write_text("x", encoding="utf-8")


def test_previous_test_left_nothing_behind():
    # Laeuft nach dem Vorgaenger-Test: jeder Test bekommt ein frisches Verzeichnis.
    assert not (Path(Config.DATA_DIR) / "marker.txt").exists()


def test_journal_path_and_write_land_in_the_temp_directory():
    path = rt.journal_path()
    assert path.parent == Path(Config.DATA_DIR) and REAL_DATA.resolve() not in path.resolve().parents
    journal = RepairJournal(path)
    journal.record(JournalEntry(timestamp=journal.now(), file=MARKER, issue_code="ISOLATION_TEST",
                                action="NONE", status="SUCCESS"))
    journal.flush()
    assert MARKER in path.read_text(encoding="utf-8")
    assert MARKER not in _real_text(REAL_JOURNAL)


def test_explicit_test_patch_still_wins(monkeypatch, tmp_path):
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path / "own")
    assert rt.journal_path().parent == tmp_path / "own"


def test_cli_main_without_own_patch_does_not_touch_the_real_journal(tmp_path):
    """Nachstellung des Lecks: CLI-Lauf ohne eigenen DATA_DIR-Patch (nur Planung, kein Apply)."""
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg nicht auf PATH")
    spec = importlib.util.spec_from_file_location("isolation_cli", REPO_ROOT / "scripts" / "library_repair.py")
    lr = importlib.util.module_from_spec(spec)
    sys.modules["isolation_cli"] = lr
    spec.loader.exec_module(lr)

    lib = tmp_path / "library" / "A" / "Singles" / "2020 - T.m4a"
    lib.parent.mkdir(parents=True)
    subprocess.run(["ffmpeg", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:a", "aac", "-b:a", "192k",
                    str(lib), "-y", "-loglevel", "error"], check=True)
    from mutagen.mp4 import MP4

    a = MP4(lib)
    a["\xa9nam"], a["\xa9ART"], a["\xa9alb"], a["aART"], a["\xa9gen"] = ["T"], ["A"], ["Al"], ["A"], ["Pop / Rock"]
    a.save()

    before = (REAL_JOURNAL.stat().st_size, _real_text(REAL_JOURNAL).count("\n")) if REAL_JOURNAL.exists() else None
    code = lr.main(["--library", str(tmp_path / "library"), "--level", "SAFE_AUTOMATIC", "--apply",
                    "--no-navidrome-scan"])
    after = (REAL_JOURNAL.stat().st_size, _real_text(REAL_JOURNAL).count("\n")) if REAL_JOURNAL.exists() else None
    assert code == 0
    assert (Path(Config.DATA_DIR) / "library_repair_journal.jsonl").exists()
    entries = [json.loads(x) for x in (Path(Config.DATA_DIR) / "library_repair_journal.jsonl").read_text(encoding="utf-8").splitlines()]
    assert any(e["file"].endswith("2020 - T.m4a") for e in entries)
    assert before == after
