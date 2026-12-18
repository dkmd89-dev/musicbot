# -*- coding: utf-8 -*-
"""Auto-Learn-Pipeline und Control Center teilen sich Featured-/Alias-Datei.

- Beide Pipeline-Writer halten den prozessuebergreifenden Datei-Lock
  (derselbe wie services/auto_learn_admin.py im Control-Center-Prozess).
- Ein manuell gesetzter `manual_confidence_floor` wird von der Pipeline nie
  unterschritten; ohne Floor bleibt das Verhalten unveraendert.
- Mapping Checks meldet manuell hochgestufte Eintraege nicht als Inkonsistenz.
"""
from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path

import pytest

from services import mapping_check_consistency as consistency
from services.metadata.auto_learn import AutoLearnManager, _apply_manual_floor
from tests.test_auto_learned_genre_cross_process_lock import _manager
from utils.file_lock import cross_process_lock


def _write_featured(mapping_dir: Path, entry: dict, name: str = "Noah") -> Path:
    path = mapping_dir / "auto_learned_featured_artists.json"
    path.write_text(json.dumps({"featured_artists": {name: entry}}), encoding="utf-8")
    return path


def _run_blocked_by_foreign_lock(path: Path, action) -> tuple[bool, list]:
    done, started, errors = threading.Event(), threading.Event(), []

    def target():
        started.set()
        try:
            action()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            done.set()

    with cross_process_lock(path):
        thread = threading.Thread(target=target)
        thread.start()
        assert started.wait(5)
        finished_while_locked = done.wait(0.5)
    assert done.wait(5)
    thread.join(5)
    return finished_while_locked, errors


def test_featured_writer_waits_for_foreign_lock(tmp_path):
    mapping = tmp_path / "mapping"
    mapping.mkdir()
    manager = _manager(mapping)
    path = mapping / "auto_learned_featured_artists.json"
    blocked, errors = _run_blocked_by_foreign_lock(
        path, lambda: manager._write_featured_observation_sync(path, "Noah", "Gustav", "Track"))
    assert not errors and not blocked
    assert json.loads(path.read_text())["featured_artists"]["Noah"]["observations"] == 1


def test_alias_writer_waits_for_foreign_lock(tmp_path):
    mapping = tmp_path / "mapping"
    mapping.mkdir()
    manager = _manager(mapping)
    path = mapping / "auto_learned_artist_aliases.json"
    blocked, errors = _run_blocked_by_foreign_lock(
        path, lambda: manager._write_alias_sync(path, "casperofficial", "CASPER"))
    assert not errors and not blocked
    assert json.loads(path.read_text())["auto_learned"] == {"casperofficial": "CASPER"}


def test_no_lost_update_for_featured_when_other_process_edits_while_waiting(tmp_path):
    """Das Control Center aendert die Datei unter dem Lock; der wartende Bot-Writer
    liest danach den NEUEN Stand und haengt an."""
    mapping = tmp_path / "mapping"
    mapping.mkdir()
    manager = _manager(mapping)
    path = _write_featured(mapping, {"canonical": "Noah", "observations": 1, "primary_artists": ["A"],
                                     "role": "featured_artist", "sources": ["metadata"], "status": "OBSERVED"})
    done, started = threading.Event(), threading.Event()

    def target():
        started.set()
        manager._write_featured_observation_sync(path, "Noah", "B", "T")
        done.set()

    with cross_process_lock(path):
        thread = threading.Thread(target=target)
        thread.start()
        assert started.wait(5)
        assert not done.wait(0.5)
        data = json.loads(path.read_text())
        data["featured_artists"]["Noah"]["primary_artists"] = ["Manuell"]
        path.write_text(json.dumps(data), encoding="utf-8")
    assert done.wait(5)
    thread.join(5)
    entry = json.loads(path.read_text())["featured_artists"]["Noah"]
    assert entry["observations"] == 2 and entry["primary_artists"] == ["Manuell", "B"]


# ── manual_confidence_floor ─────────────────────────────────────────────────


@pytest.mark.parametrize("status,floor,expected", [
    ("OBSERVED", "LEARNED", "LEARNED"),
    ("LEARNED", "LEARNED", "LEARNED"),
    ("CONFIRMED", "LEARNED", "CONFIRMED"),   # nie herabstufen
    ("OBSERVED", "", "OBSERVED"),            # ohne Floor unveraendert
    ("OBSERVED", "unsinn", "OBSERVED"),      # unbekannter Floor wird ignoriert
])
def test_apply_manual_floor(status, floor, expected):
    entry = {"manual_confidence_floor": floor} if floor else {}
    assert _apply_manual_floor(status, entry) == expected


def test_pipeline_keeps_manual_floor_and_still_counts_observations(tmp_path):
    mapping = tmp_path / "mapping"
    mapping.mkdir()
    manager = _manager(mapping)
    path = _write_featured(mapping, {"canonical": "Noah", "observations": 0, "primary_artists": [],
                                     "role": "featured_artist", "sources": ["metadata"], "status": "LEARNED",
                                     "manual_confidence_floor": "LEARNED"})
    manager._write_featured_observation_sync(path, "Noah", "Gustav", "T")
    entry = json.loads(path.read_text())["featured_artists"]["Noah"]
    assert entry["observations"] == 1 and entry["status"] == "LEARNED"
    assert entry["manual_confidence_floor"] == "LEARNED"


def test_pipeline_without_floor_is_unchanged(tmp_path):
    mapping = tmp_path / "mapping"
    mapping.mkdir()
    manager = _manager(mapping)
    path = mapping / "auto_learned_featured_artists.json"
    manager._write_featured_observation_sync(path, "Noah", "Gustav", "T")
    assert json.loads(path.read_text())["featured_artists"]["Noah"]["status"] == "OBSERVED"
    manager._write_featured_observation_sync(path, "Noah", "Gustav", "T")
    assert json.loads(path.read_text())["featured_artists"]["Noah"]["status"] == "LEARNED"


def test_preview_respects_floor(tmp_path):
    mapping = tmp_path / "mapping"
    mapping.mkdir()
    manager = _manager(mapping)
    _write_featured(mapping, {"canonical": "Noah", "observations": 0, "primary_artists": [],
                              "role": "featured_artist", "sources": ["metadata"], "status": "LEARNED",
                              "manual_confidence_floor": "LEARNED"})
    decision = manager.preview_featured_artists("Gustav", ["Noah"], "T")[0]
    assert decision["predicted_confidence"] == "LEARNED"


# ── Mapping Checks ──────────────────────────────────────────────────────────


def _status_findings(mapping: Path):
    return [f for f in consistency._check_featured_artists_status(mapping)]


def test_status_check_ignores_manually_promoted_entries(tmp_path):
    base = {"canonical": "Noah", "observations": 1, "primary_artists": [], "role": "featured_artist",
            "sources": ["metadata"], "status": "LEARNED"}
    _write_featured(tmp_path, {**base, "manual_confidence_floor": "LEARNED"})
    assert _status_findings(tmp_path) == []


def test_status_check_still_flags_unexplained_status(tmp_path):
    _write_featured(tmp_path, {"canonical": "Noah", "observations": 1, "primary_artists": [],
                               "role": "featured_artist", "sources": ["metadata"], "status": "LEARNED"})
    assert len(_status_findings(tmp_path)) == 1
