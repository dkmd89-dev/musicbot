# -*- coding: utf-8 -*-
"""services/artist_mapping_admin.py: artist_overrides, known_artists, case_preserve verwalten."""
from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path

import pytest
import yaml

from services import artist_mapping_admin as svc
from services.mapping_backups import list_versions
from utils.file_lock import cross_process_lock

REPO_MAPPING = Path(__file__).resolve().parent.parent / "mapping"

OVERRIDES = {"2pac": "2Pac", "makko": "makko", "miksu": "Miksu & Macloud", "christina sturmer": "Christina Stürmer"}
KNOWN = ["Gentleman", "Beyoncé", "Coldplay", "BHZ"]
CASE = {"ac/dc": "AC/DC", "miksu": "Miksu & Macloud", "sdp": "SDP"}

PROTECTED = {
    "artist_genre.yaml": "ARTIST_GENRE_MAP:\n  X: {primary: Pop}\n",
    "special_channel.yaml": "SPECIAL_CHANNELS: {}\n",
    "auto_learned_genre.json": json.dumps({"ARTIST_GENRE_MAP": {}}),
    "auto_learned_featured_artists.json": json.dumps({"featured_artists": {}}),
    "auto_learned_artist_aliases.json": json.dumps({"auto_learned": {"a": "B"}}),
}


def _write_all(mapping: Path) -> None:
    (mapping / "artist_overrides.json").write_text(json.dumps(OVERRIDES, indent=2, ensure_ascii=False), encoding="utf-8")
    (mapping / "known_artists.yaml").write_text(
        yaml.dump({"known_artists": KNOWN}, allow_unicode=True, default_flow_style=False, sort_keys=True), encoding="utf-8")
    (mapping / "case_preserve.yaml").write_text(
        yaml.dump({"case_preserve": CASE}, allow_unicode=True, default_flow_style=False, sort_keys=True), encoding="utf-8")


@pytest.fixture
def env(tmp_path):
    mapping = tmp_path / "mapping"
    mapping.mkdir()
    _write_all(mapping)
    for name, text in PROTECTED.items():
        (mapping / name).write_text(text, encoding="utf-8")
    hashes = {n: hashlib.sha256((mapping / n).read_bytes()).hexdigest() for n in PROTECTED}
    return mapping, tmp_path / "backups", hashes


def _etag(area, mapping):
    return svc.get_entries(area, mapping)["etag"]


def _names(area, mapping):
    return [e["name"] for e in svc.get_entries(area, mapping)["results"]]


# ── Characterization: Roundtrip ─────────────────────────────────────────────


@pytest.mark.parametrize("area", svc.AREAS)
def test_roundtrip_of_current_format_is_byte_identical(env, area):
    mapping, _b, _h = env
    spec = svc._spec(area)
    data, raw = svc._read(spec, mapping / spec.filename)
    assert svc._serialize(spec, data).encode("utf-8") == raw


@pytest.mark.parametrize("area", svc.AREAS)
def test_roundtrip_of_real_repository_file(area):
    spec = svc._spec(area)
    path = REPO_MAPPING / spec.filename
    if not path.is_file() or b"#" in path.read_bytes():
        pytest.skip("Produktionsdatei nicht vorhanden oder von Hand kommentiert")
    data, raw = svc._read(spec, path)
    assert svc._serialize(spec, data).encode("utf-8") == raw


def test_norm_key_matches_artist_normalizer():
    from utils.artist_map import ArtistNormalizer

    for value in ("Christina Stürmer", "  BHZ ", "Beyoncé", "Ünal", "ac/dc"):
        assert svc.norm_key(value) == ArtistNormalizer._normalize_key(None, value)


# ── Laden ───────────────────────────────────────────────────────────────────


def test_all_entries_are_listed_sorted_with_etag(env):
    mapping, _b, _h = env
    result = svc.get_entries("overrides", mapping)
    assert result["total"] == 4 and [e["name"] for e in result["results"]] == sorted(OVERRIDES, key=str.casefold)
    assert len(result["etag"]) == 64
    known = svc.get_entries("known-artists", mapping)
    assert known["has_value"] is False and [e["name"] for e in known["results"]] == ["Beyoncé", "BHZ", "Coldplay", "Gentleman"]
    assert svc.get_entries("case-preserve", mapping)["results"][0] == {
        "name": "ac/dc", "value": "AC/DC", "warnings": [], "peer": None, "same_name": True}
    # Nur die Schreibweise unterscheidet sich, nicht der Name.
    assert {e["name"]: e["same_name"] for e in result["results"]} == {k: k.lower() == v.lower() for k, v in OVERRIDES.items()}


@pytest.mark.parametrize("area,fname", [("overrides", "artist_overrides.json"), ("known-artists", "known_artists.yaml"),
                                         ("case-preserve", "case_preserve.yaml")])
def test_missing_file_is_reported_not_raised(env, area, fname):
    mapping, _b, _h = env
    (mapping / fname).unlink()
    result = svc.get_entries(area, mapping)
    assert result["results"] == [] and "nicht gefunden" in result["error"]


@pytest.mark.parametrize("area,fname,content", [
    ("overrides", "artist_overrides.json", "{kaputt"),
    ("overrides", "artist_overrides.json", json.dumps(["a"])),
    ("overrides", "artist_overrides.json", json.dumps({"a": 1})),
    ("known-artists", "known_artists.yaml", "known_artists: [a\n"),
    ("known-artists", "known_artists.yaml", "known_artists: {a: b}\n"),
    ("known-artists", "known_artists.yaml", "andere: []\n"),
    ("case-preserve", "case_preserve.yaml", "case_preserve: [a]\n"),
    ("case-preserve", "case_preserve.yaml", "- nur eine liste\n"),
])
def test_invalid_json_and_yaml_are_reported_and_block_writes(env, area, fname, content):
    mapping, backups, _h = env
    (mapping / fname).write_text(content, encoding="utf-8")
    assert svc.get_entries(area, mapping)["error"]
    with pytest.raises(svc.ArtistMappingError):
        svc.create_entry(area, mapping, "x", "Y", "0" * 64, backup_dir=backups)
    assert (mapping / fname).read_text(encoding="utf-8") == content


def test_unknown_area_is_rejected(env):
    mapping, backups, _h = env
    with pytest.raises(svc.ArtistMappingNotFoundError):
        svc.get_entries("artist_genre", mapping)
    with pytest.raises(svc.ArtistMappingNotFoundError):
        svc.create_entry("../artist_genre", mapping, "a", "b", "0" * 64, backup_dir=backups)


# ── Anlegen / Bearbeiten / Löschen ──────────────────────────────────────────


def test_create_override_keeps_entered_spelling_and_order(env):
    mapping, backups, hashes = env
    result = svc.create_entry("overrides", mapping, "  Nicola Cruz ", " Nicola Cruz ", _etag("overrides", mapping), backup_dir=backups)
    assert result["changed"] and result["name"] == "Nicola Cruz" and result["backup_version"]
    data = json.loads((mapping / "artist_overrides.json").read_text(encoding="utf-8"))
    assert list(data) == [*OVERRIDES, "Nicola Cruz"] and data["Nicola Cruz"] == "Nicola Cruz"
    assert result["etag"] == _etag("overrides", mapping)


def test_create_known_artist_appends_and_keeps_umlauts(env):
    mapping, backups, _h = env
    svc.create_entry("known-artists", mapping, "Bonobö", None, _etag("known-artists", mapping), backup_dir=backups)
    listed = yaml.safe_load((mapping / "known_artists.yaml").read_text(encoding="utf-8"))["known_artists"]
    assert listed == [*KNOWN, "Bonobö"]
    assert "Bonobö" in (mapping / "known_artists.yaml").read_text(encoding="utf-8")


def test_case_preserve_keeps_original_spelling_of_value(env):
    mapping, backups, _h = env
    svc.create_entry("case-preserve", mapping, "sin davis", "SIN Davis", _etag("case-preserve", mapping), backup_dir=backups)
    svc.create_entry("case-preserve", mapping, "makko", "makko", _etag("case-preserve", mapping), backup_dir=backups)
    data = yaml.safe_load((mapping / "case_preserve.yaml").read_text(encoding="utf-8"))["case_preserve"]
    assert data["sin davis"] == "SIN Davis" and data["makko"] == "makko"
    assert {k: v for k, v in data.items() if k in CASE} == CASE


def test_case_preserve_rejects_uppercase_key_instead_of_lowering(env):
    mapping, backups, _h = env
    before = (mapping / "case_preserve.yaml").read_bytes()
    with pytest.raises(svc.ArtistMappingError, match="kleingeschrieben"):
        svc.create_entry("case-preserve", mapping, "RAF", "RAF", _etag("case-preserve", mapping), backup_dir=backups)
    assert (mapping / "case_preserve.yaml").read_bytes() == before


def test_update_override_value_and_rename_keep_position(env):
    mapping, backups, _h = env
    svc.update_entry("overrides", mapping, "makko", None, "MAKKO", _etag("overrides", mapping), backup_dir=backups)
    svc.update_entry("overrides", mapping, "miksu", "miksu & macloud", None, _etag("overrides", mapping), backup_dir=backups)
    data = json.loads((mapping / "artist_overrides.json").read_text(encoding="utf-8"))
    assert list(data) == ["2pac", "makko", "miksu & macloud", "christina sturmer"]
    assert data["makko"] == "MAKKO" and data["miksu & macloud"] == "Miksu & Macloud"


def test_update_known_artist_renames_in_place(env):
    mapping, backups, _h = env
    result = svc.update_entry("known-artists", mapping, "BHZ", "Bhz", None, _etag("known-artists", mapping), backup_dir=backups)
    assert result["previous_name"] == "BHZ"
    assert yaml.safe_load((mapping / "known_artists.yaml").read_text(encoding="utf-8"))["known_artists"] == [
        "Gentleman", "Beyoncé", "Coldplay", "Bhz"]


def test_update_without_change_is_noop_without_backup(env):
    mapping, backups, _h = env
    before = (mapping / "artist_overrides.json").read_bytes()
    result = svc.update_entry("overrides", mapping, "2pac", "2pac", "2Pac", _etag("overrides", mapping), backup_dir=backups)
    assert result["changed"] is False and (mapping / "artist_overrides.json").read_bytes() == before
    assert list_versions(backups, "artist-overrides") == []


def test_delete_removes_exactly_one_entry_and_names_it(env):
    mapping, backups, _h = env
    for area, name in (("overrides", "2pac"), ("known-artists", "Coldplay"), ("case-preserve", "sdp")):
        before = _names(area, mapping)
        result = svc.delete_entry(area, mapping, name, _etag(area, mapping), backup_dir=backups)
        assert result["name"] == name
        assert _names(area, mapping) == [n for n in before if n != name]


def test_delete_requires_exact_name_no_partial_match(env):
    mapping, backups, _h = env
    with pytest.raises(svc.ArtistMappingNotFoundError):
        svc.delete_entry("overrides", mapping, "2PAC", _etag("overrides", mapping), backup_dir=backups)
    with pytest.raises(svc.ArtistMappingNotFoundError):
        svc.delete_entry("known-artists", mapping, "Cold", _etag("known-artists", mapping), backup_dir=backups)
    assert len(_names("overrides", mapping)) == 4


def test_backup_contains_previous_version(env):
    mapping, backups, _h = env
    before = (mapping / "known_artists.yaml").read_text(encoding="utf-8")
    result = svc.delete_entry("known-artists", mapping, "BHZ", _etag("known-artists", mapping), backup_dir=backups)
    versions = list_versions(backups, "known-artists")
    assert [v.version_id for v in versions] == [result["backup_version"]]
    from services.mapping_backups import read_version

    assert read_version(backups, "known-artists", versions[0].version_id) == before


# ── Validierung und Duplikate ───────────────────────────────────────────────


@pytest.mark.parametrize("name,value", [("", "x"), ("   ", "x"), ("a\nb", "x"), ("a" * 201, "x"), ("a", ""), ("a", "x\x00")])
def test_invalid_input_is_rejected_without_write(env, name, value):
    mapping, backups, _h = env
    before = (mapping / "artist_overrides.json").read_bytes()
    with pytest.raises(svc.ArtistMappingError):
        svc.create_entry("overrides", mapping, name, value, _etag("overrides", mapping), backup_dir=backups)
    assert (mapping / "artist_overrides.json").read_bytes() == before


@pytest.mark.parametrize("bad", [None, 5, ["a"]])
def test_non_text_input_is_rejected(env, bad):
    mapping, backups, _h = env
    with pytest.raises(svc.ArtistMappingError):
        svc.create_entry("overrides", mapping, bad, "x", _etag("overrides", mapping), backup_dir=backups)


@pytest.mark.parametrize("area,name,value", [
    ("overrides", "2PAC", "2Pac"),
    ("overrides", "Christina Sturmer", "x"),
    ("known-artists", "beyonce", None),
    ("known-artists", "BHZ", None),
    ("case-preserve", "sdp", "SDP"),
])
def test_duplicates_are_detected_case_and_accent_insensitive(env, area, name, value):
    mapping, backups, _h = env
    with pytest.raises(svc.ArtistMappingError, match="existiert bereits"):
        svc.create_entry(area, mapping, name, value, _etag(area, mapping), backup_dir=backups)


def test_rename_onto_existing_entry_is_rejected(env):
    mapping, backups, _h = env
    with pytest.raises(svc.ArtistMappingError, match="existiert bereits"):
        svc.update_entry("overrides", mapping, "makko", "2PAC", None, _etag("overrides", mapping), backup_dir=backups)


@pytest.mark.parametrize("bad", [None, "", "abc", "G" * 64, "0" * 63])
def test_missing_or_malformed_etag_rejected(env, bad):
    mapping, backups, _h = env
    with pytest.raises(svc.ArtistMappingError, match="ETag"):
        svc.delete_entry("overrides", mapping, "2pac", bad, backup_dir=backups)


# ── Warnungen ───────────────────────────────────────────────────────────────


def test_warnings_mirror_the_consistency_checks(env):
    mapping, _b, _h = env
    ov = {e["name"]: e["warnings"] for e in svc.get_entries("overrides", mapping)["results"]}
    assert ov["makko"] == ["identity"] and ov["2pac"] == ["identity"] and ov["miksu"] == []
    cp = {e["name"]: e["warnings"] for e in svc.get_entries("case-preserve", mapping)["results"]}
    assert cp["miksu"] == ["solo_group"] and cp["sdp"] == []
    (mapping / "case_preserve.yaml").write_text("case_preserve:\n  2pac: 2PAC\n", encoding="utf-8")
    assert "case_preserve_differs" in {w for e in svc.get_entries("overrides", mapping)["results"] for w in e["warnings"]}
    assert svc.get_entries("case-preserve", mapping)["results"][0]["warnings"] == ["overrides_differs"]


def test_peer_names_the_exact_key_of_the_contradicting_entry(env):
    mapping, _b, _h = env
    (mapping / "artist_overrides.json").write_text('{"Fiji": "Toobrokeforfiji", "sdp": "SDP"}', encoding="utf-8")
    (mapping / "case_preserve.yaml").write_text("case_preserve:\n  fiji: FIJI\n  sdp: SDP\n", encoding="utf-8")
    assert {e["name"]: e["peer"] for e in svc.get_entries("overrides", mapping)["results"]} == {"Fiji": "fiji", "sdp": None}
    assert {e["name"]: e["peer"] for e in svc.get_entries("case-preserve", mapping)["results"]} == {"fiji": "Fiji", "sdp": None}


# ── ETag, Locks, Backup- und Schreibfehler ──────────────────────────────────


def test_stale_etag_conflict_does_not_overwrite(env):
    mapping, backups, _h = env
    stale = _etag("known-artists", mapping)
    svc.create_entry("known-artists", mapping, "Neu", None, stale, backup_dir=backups)
    snapshot = (mapping / "known_artists.yaml").read_bytes()
    with pytest.raises(svc.ArtistMappingConflictError):
        svc.delete_entry("known-artists", mapping, "BHZ", stale, backup_dir=backups)
    assert (mapping / "known_artists.yaml").read_bytes() == snapshot


@pytest.mark.parametrize("area,name,value", [("overrides", "p{}", "P"), ("known-artists", "P{}", None), ("case-preserve", "p{}", "P")])
def test_parallel_writes_with_same_etag_only_one_wins(env, area, name, value):
    mapping, backups, _h = env
    etag = _etag(area, mapping)
    outcomes: list[str] = []

    def worker(i):
        try:
            svc.create_entry(area, mapping, name.format(i), value, etag, backup_dir=backups)
            outcomes.append("ok")
        except svc.ArtistMappingConflictError:
            outcomes.append("conflict")

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    [t.start() for t in threads]
    [t.join(timeout=10) for t in threads]
    assert outcomes.count("ok") == 1 and outcomes.count("conflict") == 5


def test_writer_waits_for_foreign_process_lock(env):
    mapping, backups, _h = env
    path = mapping / "case_preserve.yaml"
    etag = _etag("case-preserve", mapping)
    done, started = threading.Event(), threading.Event()

    def target():
        started.set()
        svc.delete_entry("case-preserve", mapping, "sdp", etag, backup_dir=backups)
        done.set()

    with cross_process_lock(path):
        t = threading.Thread(target=target)
        t.start()
        assert started.wait(5)
        finished_while_locked = done.wait(0.5)
    assert done.wait(5)
    t.join(5)
    assert not finished_while_locked


@pytest.mark.parametrize("area,fname", [("overrides", "artist_overrides.json"), ("known-artists", "known_artists.yaml"),
                                         ("case-preserve", "case_preserve.yaml")])
def test_backup_failure_prevents_write(env, monkeypatch, area, fname):
    mapping, backups, _h = env
    etag = _etag(area, mapping)
    before = (mapping / fname).read_bytes()
    monkeypatch.setattr(svc.mapping_backups, "snapshot", lambda *a, **k: (_ for _ in ()).throw(OSError("disk voll")))
    first = svc.get_entries(area, mapping)["results"][0]["name"]
    with pytest.raises(OSError):
        svc.delete_entry(area, mapping, first, etag, backup_dir=backups)
    assert (mapping / fname).read_bytes() == before


def test_failed_write_leaves_file_unchanged_and_no_tmp_files(env, monkeypatch):
    mapping, backups, _h = env
    etag = _etag("overrides", mapping)
    before = (mapping / "artist_overrides.json").read_bytes()
    monkeypatch.setattr(svc, "atomic_write_text", lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    with pytest.raises(OSError):
        svc.delete_entry("overrides", mapping, "2pac", etag, backup_dir=backups)
    assert (mapping / "artist_overrides.json").read_bytes() == before
    assert not list(mapping.glob(".*.tmp"))


# ── Schutz der übrigen Dateien ──────────────────────────────────────────────


def test_services_only_write_their_own_file(env):
    mapping, backups, hashes = env
    own = {"overrides": "artist_overrides.json", "known-artists": "known_artists.yaml", "case-preserve": "case_preserve.yaml"}
    for area, fname in own.items():
        others = {n: (mapping / n).read_bytes() for n in own.values() if n != fname}
        etag = _etag(area, mapping)
        first = svc.get_entries(area, mapping)["results"][0]["name"]
        svc.create_entry(area, mapping, "zz neu", "Zz Neu" if area != "known-artists" else None, etag, backup_dir=backups)
        svc.update_entry(area, mapping, first, None, "Anders" if area != "known-artists" else None,
                         _etag(area, mapping), backup_dir=backups) if area != "known-artists" else None
        svc.delete_entry(area, mapping, "zz neu", _etag(area, mapping), backup_dir=backups)
        assert {n: (mapping / n).read_bytes() for n in others} == others
    for name, digest in hashes.items():
        assert hashlib.sha256((mapping / name).read_bytes()).hexdigest() == digest, name
