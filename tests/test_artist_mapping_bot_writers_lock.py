# -*- coding: utf-8 -*-
"""Bot-Writer von case_preserve.yaml und known_artists.yaml teilen sich den
cross_process_lock mit dem Control Center (services/artist_mapping_admin.py)."""
from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from services import artist_mapping_admin as svc
from utils.file_lock import cross_process_lock

_FORMAT_KW = dict(allow_unicode=True, default_flow_style=False, sort_keys=True)


def _normalizer(mapping_dir: Path):
    from utils.artist_map import ArtistNormalizer

    obj = ArtistNormalizer.__new__(ArtistNormalizer)  # ohne schwere Initialisierung
    obj.config = SimpleNamespace(mapping_dir=mapping_dir)
    obj.logger = SimpleNamespace(debug=lambda *a, **k: None, warning=lambda *a, **k: None, info=lambda *a, **k: None)
    obj.case_preserve = {}
    return obj


def _auto_learn(mapping_dir: Path):
    from services.metadata.auto_learn import AutoLearnManager

    obj = AutoLearnManager.__new__(AutoLearnManager)
    obj._write_lock = threading.Lock()
    return obj


def test_case_preserve_writer_keeps_format_and_existing_entries(tmp_path):
    (tmp_path / "case_preserve.yaml").write_text(
        yaml.dump({"case_preserve": {"sdp": "SDP"}}, **_FORMAT_KW), encoding="utf-8")
    assert _normalizer(tmp_path)._save_case_preserve_entry("RAF", "RAF") is True
    text = (tmp_path / "case_preserve.yaml").read_text(encoding="utf-8")
    assert yaml.safe_load(text) == {"case_preserve": {"raf": "RAF", "sdp": "SDP"}}
    assert text == yaml.dump({"case_preserve": {"raf": "RAF", "sdp": "SDP"}}, **_FORMAT_KW)
    assert not list(tmp_path.glob(".*.tmp"))


def test_case_preserve_writer_waits_for_foreign_lock(tmp_path):
    path = tmp_path / "case_preserve.yaml"
    path.write_text(yaml.dump({"case_preserve": {"sdp": "SDP"}}, **_FORMAT_KW), encoding="utf-8")
    done, started = threading.Event(), threading.Event()

    def target():
        started.set()
        _normalizer(tmp_path)._save_case_preserve_entry("raf", "RAF")
        done.set()

    with cross_process_lock(path):
        t = threading.Thread(target=target)
        t.start()
        assert started.wait(5)
        finished_while_locked = done.wait(0.5)
    assert done.wait(5)
    t.join(5)
    assert not finished_while_locked


def test_known_artist_writer_waits_for_foreign_lock(tmp_path):
    path = tmp_path / "known_artists.yaml"
    path.write_text(yaml.dump({"known_artists": ["Bonobo"]}, **_FORMAT_KW), encoding="utf-8")
    done, started = threading.Event(), threading.Event()
    manager = _auto_learn(tmp_path)

    def target():
        started.set()
        manager._write_known_artist_sync(path, "Kygo")
        done.set()

    with cross_process_lock(path):
        t = threading.Thread(target=target)
        t.start()
        assert started.wait(5)
        finished_while_locked = done.wait(0.5)
    assert done.wait(5)
    t.join(5)
    assert not finished_while_locked
    assert yaml.safe_load(path.read_text(encoding="utf-8"))["known_artists"] == ["Bonobo", "Kygo"]


@pytest.mark.parametrize("area,fname,seed,add", [
    ("case-preserve", "case_preserve.yaml", {"case_preserve": {"sdp": "SDP"}}, lambda d: _normalizer(d)._save_case_preserve_entry("raf", "RAF")),
    ("known-artists", "known_artists.yaml", {"known_artists": ["Bonobo"]}, lambda d: _auto_learn(d)._write_known_artist_sync(d / "known_artists.yaml", "Kygo")),
])
def test_control_center_and_bot_writers_do_not_lose_each_other(tmp_path, area, fname, seed, add):
    """Gleichzeitige Writer beider Seiten: kein verlorener Eintrag, Datei bleibt lesbar."""
    (tmp_path / fname).write_text(yaml.dump(seed, **_FORMAT_KW), encoding="utf-8")
    backups = tmp_path / "backups"

    def cc_writer(i):
        for attempt in range(20):
            etag = svc.get_entries(area, tmp_path)["etag"]
            try:
                svc.create_entry(area, tmp_path, f"cc{i}", "CC" if area == "case-preserve" else None, etag, backup_dir=backups)
                return
            except svc.ArtistMappingConflictError:
                continue

    threads = [threading.Thread(target=cc_writer, args=(i,)) for i in range(4)] + [threading.Thread(target=add, args=(tmp_path,))]
    [t.start() for t in threads]
    [t.join(timeout=20) for t in threads]
    names = {e["name"] for e in svc.get_entries(area, tmp_path)["results"]}
    assert {"cc0", "cc1", "cc2", "cc3"} <= names
    assert ("raf" in names) if area == "case-preserve" else ("Kygo" in names)
