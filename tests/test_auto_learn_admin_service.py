# -*- coding: utf-8 -*-
"""services/auto_learn_admin.py: Featured Artists und Artist Aliases verwalten."""
from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path

import pytest

from services import auto_learn_admin as svc
from services.mapping_backups import list_versions
from utils.file_lock import cross_process_lock

PROTECTED = {
    "artist_genre.yaml": "ARTIST_GENRE_MAP:\n  X: {primary: Pop}\n",
    "artist_overrides.json": json.dumps({"fiji": "Toobrokeforfiji", "casper": "CASPER"}),
    "known_artists.yaml": "known_artists:\n- Marteria\n",
    "special_channel.yaml": "SPECIAL_CHANNELS: {}\n",
    "auto_learned_genre.json": json.dumps({"ARTIST_GENRE_MAP": {}}),
}


def _featured(name="Noah", status="OBSERVED", obs=1, primaries=("Gustav",)):
    return {
        "canonical": name, "last_observed_track": "Gustav - Track", "observations": obs,
        "primary_artists": list(primaries), "role": "featured_artist",
        "sources": ["metadata"], "status": status,
    }


@pytest.fixture
def env(tmp_path):
    mapping = tmp_path / "mapping"
    mapping.mkdir()
    for name, text in PROTECTED.items():
        (mapping / name).write_text(text, encoding="utf-8")
    (mapping / svc.FEATURED_FILE).write_text(json.dumps({"featured_artists": {
        "Noah": _featured("Noah"),
        "Sido": _featured("Sido", "LEARNED", 2),
        "Rihanna": _featured("Rihanna", "CONFIRMED", 5),
    }}, indent=2), encoding="utf-8")
    (mapping / svc.ALIASES_FILE).write_text(json.dumps({"auto_learned": {
        "EminemMusic": "Eminem", "bausashaus": "BAUSA",
    }}, indent=2), encoding="utf-8")
    protected_hashes = {n: hashlib.sha256((mapping / n).read_bytes()).hexdigest() for n in PROTECTED}
    return mapping, tmp_path / "backups", protected_hashes


def _assert_protected_untouched(mapping, hashes):
    for name, digest in hashes.items():
        assert hashlib.sha256((mapping / name).read_bytes()).hexdigest() == digest, name


# ── Laden ───────────────────────────────────────────────────────────────────


def test_load_featured_and_aliases(env):
    mapping, _b, _h = env
    feat = svc.get_featured_artists(mapping)
    assert feat["total"] == 3 and feat["counts"] == {"OBSERVED": 1, "LEARNED": 1, "CONFIRMED": 1}
    assert len(feat["etag"]) == 64
    alias = svc.get_artist_aliases(mapping)
    assert [r["raw"] for r in alias["results"]] == ["bausashaus", "EminemMusic"]
    assert alias["results"][0]["warnings"] == []


@pytest.mark.parametrize("getter,fname", [
    (svc.get_featured_artists, svc.FEATURED_FILE), (svc.get_artist_aliases, svc.ALIASES_FILE)])
def test_invalid_json_and_missing_file_are_reported_not_raised(env, getter, fname):
    mapping, _b, _h = env
    (mapping / fname).write_text("{kaputt", encoding="utf-8")
    assert "nicht lesbar" in getter(mapping)["error"]
    (mapping / fname).unlink()
    assert "nicht gefunden" in getter(mapping)["error"]


def test_wrong_root_shape_is_rejected(env):
    mapping, _b, _h = env
    (mapping / svc.FEATURED_FILE).write_text(json.dumps({"featured_artists": []}), encoding="utf-8")
    assert "kein Objekt" in svc.get_featured_artists(mapping)["error"]


# ── Featured: bearbeiten / Status / verwerfen ───────────────────────────────


def test_update_featured_saves_backup_and_keeps_observations(env):
    mapping, backups, hashes = env
    etag = svc.get_featured_artists(mapping)["etag"]
    result = svc.update_featured_artist(mapping, "noah", "Noah Neu", ["Gustav", "Anderer"], etag, backup_dir=backups)
    assert result["changed"] and result["backup"]
    data = json.loads((mapping / svc.FEATURED_FILE).read_text(encoding="utf-8"))["featured_artists"]
    assert "Noah" not in data and data["Noah Neu"]["canonical"] == "Noah Neu"
    assert data["Noah Neu"]["observations"] == 1 and data["Noah Neu"]["status"] == "OBSERVED"
    assert data["Noah Neu"]["primary_artists"] == ["Gustav", "Anderer"]
    assert len(list_versions(backups, svc.FEATURED_BACKUP_ID)) == 1
    assert result["etag"] == svc.get_featured_artists(mapping)["etag"]
    _assert_protected_untouched(mapping, hashes)


def test_update_featured_identical_is_noop_without_backup(env):
    mapping, backups, _h = env
    etag = svc.get_featured_artists(mapping)["etag"]
    result = svc.update_featured_artist(mapping, "Noah", "Noah", ["Gustav"], etag, backup_dir=backups)
    assert result["changed"] is False and not list_versions(backups, svc.FEATURED_BACKUP_ID)


@pytest.mark.parametrize("canonical,primaries,fragment", [
    ("Sido", ["Gustav"], "existiert bereits"),
    ("", ["Gustav"], "leer oder ungültig"),
    ("Noah\x00", ["Gustav"], "leer oder ungültig"),
    ("Noah", ["A", "a"], "doppelt"),
    ("Noah", [str(i) for i in range(11)], "Maximal"),
    ("Noah", "Gustav", "Liste"),
    ("Gustav", ["Gustav"], "eigenen Primary"),
])
def test_update_featured_validation(env, canonical, primaries, fragment):
    mapping, backups, _h = env
    etag = svc.get_featured_artists(mapping)["etag"]
    before = (mapping / svc.FEATURED_FILE).read_bytes()
    with pytest.raises(svc.AutoLearnAdminError, match=fragment):
        svc.update_featured_artist(mapping, "Noah", canonical, primaries, etag, backup_dir=backups)
    assert (mapping / svc.FEATURED_FILE).read_bytes() == before


def test_confirmed_featured_is_not_editable_or_deletable(env):
    mapping, backups, _h = env
    etag = svc.get_featured_artists(mapping)["etag"]
    with pytest.raises(svc.AutoLearnAdminError, match="nicht mehr OBSERVED oder LEARNED"):
        svc.update_featured_artist(mapping, "Rihanna", "Rihanna", [], etag, backup_dir=backups)
    with pytest.raises(svc.AutoLearnAdminError, match="nicht mehr OBSERVED oder LEARNED"):
        svc.delete_featured_artist(mapping, "Rihanna", etag, backup_dir=backups)


def test_promote_sets_floor_without_inventing_observations(env):
    mapping, backups, _h = env
    etag = svc.get_featured_artists(mapping)["etag"]
    svc.promote_featured_artist(mapping, "Noah", etag, "42", backup_dir=backups)
    entry = json.loads((mapping / svc.FEATURED_FILE).read_text(encoding="utf-8"))["featured_artists"]["Noah"]
    assert entry["status"] == "LEARNED" and entry["manual_confidence_floor"] == "LEARNED"
    assert entry["manual_confidence"]["updated_by"] == "42"
    assert entry["observations"] == 1


def test_promote_rejects_non_observed(env):
    mapping, backups, _h = env
    etag = svc.get_featured_artists(mapping)["etag"]
    with pytest.raises(svc.AutoLearnAdminError, match="nicht mehr OBSERVED"):
        svc.promote_featured_artist(mapping, "Sido", etag, "1", backup_dir=backups)


def test_delete_featured(env):
    mapping, backups, _h = env
    etag = svc.get_featured_artists(mapping)["etag"]
    svc.delete_featured_artist(mapping, "Noah", etag, backup_dir=backups)
    names = [r["artist"] for r in svc.get_featured_artists(mapping)["results"]]
    assert "Noah" not in names and "Sido" in names


def test_unknown_artist_is_not_found(env):
    mapping, backups, _h = env
    etag = svc.get_featured_artists(mapping)["etag"]
    with pytest.raises(svc.AutoLearnNotFoundError):
        svc.delete_featured_artist(mapping, "Gibtsnicht", etag, backup_dir=backups)


# ── ETag / Konflikte / Nebenläufigkeit / Backup-Fehler ──────────────────────


@pytest.mark.parametrize("bad", [None, "", "abc", "Z" * 64, 123])
def test_missing_or_malformed_etag_rejected(env, bad):
    mapping, backups, _h = env
    with pytest.raises(svc.AutoLearnAdminError, match="ETag"):
        svc.delete_featured_artist(mapping, "Noah", bad, backup_dir=backups)


def test_stale_etag_conflict_does_not_overwrite(env):
    mapping, backups, _h = env
    stale = svc.get_featured_artists(mapping)["etag"]
    svc.delete_featured_artist(mapping, "Noah", stale, backup_dir=backups)
    before = (mapping / svc.FEATURED_FILE).read_bytes()
    with pytest.raises(svc.AutoLearnConflictError):
        svc.delete_featured_artist(mapping, "Sido", stale, backup_dir=backups)
    assert (mapping / svc.FEATURED_FILE).read_bytes() == before


def test_alias_stale_etag_conflict(env):
    mapping, backups, _h = env
    stale = svc.get_artist_aliases(mapping)["etag"]
    svc.create_artist_alias(mapping, "neu", "Ziel Eins", stale, backup_dir=backups)
    with pytest.raises(svc.AutoLearnConflictError):
        svc.create_artist_alias(mapping, "neu2", "Ziel Zwei", stale, backup_dir=backups)


def test_parallel_writes_with_same_etag_only_one_wins(env):
    mapping, backups, _h = env
    etag = svc.get_artist_aliases(mapping)["etag"]
    outcomes: list = []

    def worker(raw):
        try:
            svc.create_artist_alias(mapping, raw, "Ziel", etag, backup_dir=backups)
            outcomes.append("ok")
        except svc.AutoLearnConflictError:
            outcomes.append("conflict")

    threads = [threading.Thread(target=worker, args=(f"alias{i}",)) for i in range(6)]
    [t.start() for t in threads]
    [t.join(timeout=10) for t in threads]
    assert outcomes.count("ok") == 1 and outcomes.count("conflict") == 5
    assert len(svc.get_artist_aliases(mapping)["results"]) == 3


def test_writer_waits_for_foreign_process_lock(env):
    mapping, backups, _h = env
    path = mapping / svc.FEATURED_FILE
    etag = svc.get_featured_artists(mapping)["etag"]
    done = threading.Event()
    started = threading.Event()

    def target():
        started.set()
        svc.delete_featured_artist(mapping, "Noah", etag, backup_dir=backups)
        done.set()

    with cross_process_lock(path):
        t = threading.Thread(target=target)
        t.start()
        assert started.wait(5)
        finished_while_locked = done.wait(0.5)
    assert done.wait(5)
    t.join(5)
    assert not finished_while_locked


def test_backup_failure_prevents_write(env, monkeypatch):
    mapping, backups, _h = env
    etag = svc.get_featured_artists(mapping)["etag"]
    before = (mapping / svc.FEATURED_FILE).read_bytes()

    def boom(*a, **k):
        raise OSError("disk voll")

    monkeypatch.setattr(svc.mapping_backups, "snapshot", boom)
    with pytest.raises(OSError):
        svc.delete_featured_artist(mapping, "Noah", etag, backup_dir=backups)
    assert (mapping / svc.FEATURED_FILE).read_bytes() == before


def test_failed_write_leaves_file_unchanged_and_no_tmp_files(env, monkeypatch):
    mapping, backups, _h = env
    etag = svc.get_featured_artists(mapping)["etag"]
    before = (mapping / svc.FEATURED_FILE).read_bytes()
    monkeypatch.setattr(svc, "atomic_write_text", lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    with pytest.raises(OSError):
        svc.delete_featured_artist(mapping, "Noah", etag, backup_dir=backups)
    assert (mapping / svc.FEATURED_FILE).read_bytes() == before
    assert not list(mapping.glob(".*.tmp"))


# ── Aliase ──────────────────────────────────────────────────────────────────


def test_alias_create_update_delete_roundtrip(env):
    mapping, backups, hashes = env
    etag = svc.get_artist_aliases(mapping)["etag"]
    etag = svc.create_artist_alias(mapping, "casperofficial", "CASPER", etag, backup_dir=backups)["etag"]
    etag = svc.update_artist_alias(mapping, "casperofficial", "Casper", etag, backup_dir=backups)["etag"]
    data = json.loads((mapping / svc.ALIASES_FILE).read_text(encoding="utf-8"))["auto_learned"]
    assert data["casperofficial"] == "Casper" and data["EminemMusic"] == "Eminem"
    svc.delete_artist_alias(mapping, "CASPEROFFICIAL", etag, backup_dir=backups)
    assert "casperofficial" not in json.loads((mapping / svc.ALIASES_FILE).read_text())["auto_learned"]
    assert len(list_versions(backups, svc.ALIASES_BACKUP_ID)) == 3
    _assert_protected_untouched(mapping, hashes)


@pytest.mark.parametrize("raw,canonical,fragment", [
    ("Same", "same", "sich selbst"),
    ("eminemmusic", "Eminem2", "existiert bereits"),
    ("Neu", "EminemMusic", "Alias-Kette"),
    ("Eminem", "Xyz", "Alias-Kette"),
    ("fiji", "Toobrokeforfiji", "manuelle Zuordnung"),
    ("marteria", "Marteria Official", "manuelle Zuordnung"),
    ("", "X", "leer oder ungültig"),
])
def test_alias_validation_never_overrides_manual_identity(env, raw, canonical, fragment):
    mapping, backups, hashes = env
    etag = svc.get_artist_aliases(mapping)["etag"]
    before = (mapping / svc.ALIASES_FILE).read_bytes()
    with pytest.raises(svc.AutoLearnAdminError, match=fragment):
        svc.create_artist_alias(mapping, raw, canonical, etag, backup_dir=backups)
    assert (mapping / svc.ALIASES_FILE).read_bytes() == before
    _assert_protected_untouched(mapping, hashes)


def test_alias_listing_marks_conflicts_read_only(env):
    mapping, _b, _h = env
    (mapping / svc.ALIASES_FILE).write_text(json.dumps({"auto_learned": {
        "fiji": "Toobrokeforfiji", "Marteria": "Marteria Official", "A": "B", "B": "C",
    }}), encoding="utf-8")
    warns = {r["raw"]: r["warnings"] for r in svc.get_artist_aliases(mapping)["results"]}
    assert "raw_in_overrides" in warns["fiji"]
    assert "raw_in_known_artists" in warns["Marteria"]
    assert "canonical_is_alias" in warns["A"] and "raw_is_target" in warns["B"]


def test_services_only_write_their_own_files(env):
    mapping, backups, hashes = env
    f_etag = svc.get_featured_artists(mapping)["etag"]
    svc.promote_featured_artist(mapping, "Noah", f_etag, "1", backup_dir=backups)
    a_etag = svc.get_artist_aliases(mapping)["etag"]
    svc.delete_artist_alias(mapping, "EminemMusic", a_etag, backup_dir=backups)
    _assert_protected_untouched(mapping, hashes)
