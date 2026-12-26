# -*- coding: utf-8 -*-
"""Genre mit seinem Alias-Ziel zusammenführen: zwei Dateien, alles oder nichts, umkehrbar."""
from __future__ import annotations

import pytest
import yaml

from services import genre_merge
from services import mapping_admin as ma
from services.access_control import AccessLevel
from services.genre_analysis import analyze_genres
from services.library_repair import genre as artist_genres
from tests.genre_analysis_fixtures import ALIASES, HIERARCHY, write_mappings, write_navidrome_db
from tests.test_control_center_genre_analysis_api import _A, _AL, _SAME_ORIGIN, env  # noqa: F401
from utils.navidrome_db import read_genre_usage

ARTISTS = {
    "lilith": {"primary": "Deutsch Pop", "secondary": ["Pop"], "description": "Sängerin"},
    "Beides": {"primary": "Deutscher Pop", "secondary": ["deutsch pop", "Indie"], "description": "x"},
    "andere": {"primary": "Pop", "secondary": [], "description": "y"},
}
MAPPINGS = {"hierarchy": {**HIERARCHY, "Deutsch Pop": "Pop"}, "aliases": {**ALIASES, "deutsch pop": "Deutscher Pop"}, "artists": ARTISTS}
TRACKS = [(["Deutsch Pop"], "LILITH", "al1"), (["Pop"], "B", "al2")]


@pytest.fixture
def world(tmp_path):
    return write_mappings(tmp_path / "mapping", **MAPPINGS), str(write_navidrome_db(tmp_path / "n.db", TRACKS)), tmp_path / "backups"


def _artists(mapping_dir):
    return yaml.safe_load((mapping_dir / "artist_genre.yaml").read_text(encoding="utf-8"))["ARTIST_GENRE_MAP"]


def _hierarchy(mapping_dir):
    return yaml.safe_load((mapping_dir / "genre_hierarchy.yaml").read_text(encoding="utf-8"))["GENRE_HIERARCHY"]


def _bytes(mapping_dir):
    return {p.name: p.read_bytes() for p in mapping_dir.iterdir() if p.suffix != ".lock"}


def _merge(world, **kwargs):
    mapping_dir, db, backups = world
    etag = kwargs.pop("etag", None) or genre_merge.preview_merge(mapping_dir, db, "Deutsch Pop").etag
    return genre_merge.merge_genre(mapping_dir, db, "Deutsch Pop", reason=kwargs.pop("reason", "Einheitlich"),
                                   expected_etag=etag, backup_dir=backups)


def _undo(world, result):
    return genre_merge.undo_merge(
        world[0], result.plan.genre, result.plan.target, hierarchy_version=result.hierarchy_version,
        artists_version=result.artists_version, expected_etag=result.undo_etag, backup_dir=world[2])


def test_preview_names_every_change_and_writes_nothing(world):
    before = _bytes(world[0])
    plan = genre_merge.preview_merge(world[0], world[1], "Deutsch Pop")
    assert (plan.genre, plan.target, plan.parent, plan.tracks) == ("Deutsch Pop", "Deutscher Pop", "Pop", 1)
    assert {m.artist: m.after for m in plan.artists} == {"lilith": ["Deutscher Pop", "Pop"], "Beides": ["Deutscher Pop", "Indie"]}
    assert _bytes(world[0]) == before and not world[2].exists()


def test_merge_changes_both_files_and_closes_the_finding(world):
    mapping_dir, db, _ = world
    others = {n: b for n, b in _bytes(mapping_dir).items() if n not in ("artist_genre.yaml", "genre_hierarchy.yaml")}
    result = _merge(world)
    artists = _artists(mapping_dir)
    assert artists["lilith"] == {"primary": "Deutscher Pop", "secondary": ["Pop"], "description": "Sängerin"}
    assert artists["Beides"]["secondary"] == ["Indie"] and artists["andere"] == ARTISTS["andere"]
    assert _hierarchy(mapping_dir) == {g: p for g, p in MAPPINGS["hierarchy"].items() if g != "Deutsch Pop"}
    assert result.hierarchy_version and result.artists_version
    row = {r.genre: r for r in analyze_genres(mapping_dir, read_genre_usage(db))}["Deutsch Pop"]
    assert not row.open and row.recommendation.action == "tags_stale" and not row.manual_artists
    assert {n: b for n, b in _bytes(mapping_dir).items() if n in others} == others


def test_undo_restores_both_files_but_keeps_later_changes_to_other_artists(world):
    mapping_dir = world[0]
    hierarchy = (mapping_dir / "genre_hierarchy.yaml").read_bytes()
    result = _merge(world)
    etag = artist_genres.get_genre_mapping("andere", mapping_dir)[1]
    artist_genres.apply_genre_updates([("andere", "Indie", [], etag)], mapping_dir, backup_dir=world[2])
    assert sorted(_undo(world, result)) == ["Beides", "lilith"]
    assert (mapping_dir / "genre_hierarchy.yaml").read_bytes() == hierarchy
    assert _artists(mapping_dir) == {**ARTISTS, "andere": {**ARTISTS["andere"], "primary": "Indie"}}


def test_undo_refuses_after_a_later_change_to_an_affected_artist(world):
    result = _merge(world)
    etag = artist_genres.get_genre_mapping("lilith", world[0])[1]
    artist_genres.apply_genre_updates([("lilith", "Indie", [], etag)], world[0], backup_dir=world[2])
    before = _bytes(world[0])
    with pytest.raises(ma.MappingConflictError):
        _undo(world, result)
    assert _bytes(world[0]) == before


def test_a_genre_without_artists_only_changes_the_hierarchy(world):
    write_mappings(world[0], **{**MAPPINGS, "artists": {"andere": ARTISTS["andere"]}})
    artists = (world[0] / "artist_genre.yaml").read_bytes()
    result = _merge(world)
    assert result.artists_version is None and (world[0] / "artist_genre.yaml").read_bytes() == artists
    assert _undo(world, result) == [] and "Deutsch Pop" in _hierarchy(world[0])


def test_failing_hierarchy_write_puts_the_artists_back(world, monkeypatch):
    before = {n: b for n, b in _bytes(world[0]).items()}
    for error, expected in ((OSError("voll"), ma.MappingUnavailableError), (ma.MappingConflictError("x"), ma.MappingConflictError)):
        def boom(*args, **kwargs):
            assert _artists(world[0])["lilith"]["primary"] == "Deutscher Pop"  # Artists waren schon geschrieben
            raise error
        monkeypatch.setattr(genre_merge, "apply_hierarchy_update", boom)
        with pytest.raises(expected):
            _merge(world)
        assert _artists(world[0]) == ARTISTS
        assert _bytes(world[0])["genre_hierarchy.yaml"] == before["genre_hierarchy.yaml"]


def test_failed_rollback_is_named_instead_of_hidden(world, monkeypatch):
    original, calls = genre_merge.apply_genre_updates, []

    def once(*args, **kwargs):
        calls.append(1)
        if len(calls) > 1:
            raise artist_genres.GenreMappingUnavailableError("voll")
        return original(*args, **kwargs)
    monkeypatch.setattr(genre_merge, "apply_genre_updates", once)
    monkeypatch.setattr(genre_merge, "apply_hierarchy_update", lambda *a, **k: (_ for _ in ()).throw(OSError("voll")))
    with pytest.raises(ma.MappingUnavailableError, match="lilith"):
        _merge(world)


@pytest.mark.parametrize("change", ["artist", "hierarchy"])
def test_changes_since_the_preview_are_a_conflict(world, change):
    mapping_dir, db, _ = world
    etag = genre_merge.preview_merge(mapping_dir, db, "Deutsch Pop").etag
    changed = {**MAPPINGS, "artists": {**ARTISTS, "neu": {"primary": "Deutsch Pop"}}} if change == "artist" \
        else {**MAPPINGS, "hierarchy": {**MAPPINGS["hierarchy"], "Neu": "Pop"}}
    write_mappings(mapping_dir, **changed)
    before = _bytes(mapping_dir)
    with pytest.raises(ma.MappingConflictError):
        _merge(world, etag=etag)
    assert _bytes(mapping_dir) == before


def test_missing_reason_blocked_and_unrelated_genres_are_refused(world):
    mapping_dir, db, _ = world
    with pytest.raises(ma.MappingInvalidInputError):
        _merge(world, reason="  ")
    with pytest.raises(ma.MappingConflictError):
        genre_merge.preview_merge(mapping_dir, db, "Pop")
    write_mappings(mapping_dir, **{**MAPPINGS, "hierarchy": {**MAPPINGS["hierarchy"], "Kind": "Deutsch Pop"}})
    with pytest.raises(ma.MappingInvalidInputError, match="Untergenres"):
        genre_merge.preview_merge(mapping_dir, db, "Deutsch Pop")


# ── API ──────────────────────────────────────────────────────────────────


@pytest.fixture
def client(env):  # noqa: F811
    write_mappings(env[1], **MAPPINGS)
    return env[0](AccessLevel.ADMIN)


async def _post(client, path, body, origin=None):
    return await client.post(f"{_A}/{path}", json=body, headers=origin or _SAME_ORIGIN)


@pytest.mark.asyncio
async def test_api_merges_logs_and_undoes(env, client):  # noqa: F811
    before = _bytes(env[1])
    row = {r["genre"]: r for r in (await client.get(_A)).json()["rows"]}["Deutsch Pop"]
    assert [s["id"] for s in row["guidance"]["solutions"]] == ["merge", "separate"]
    preview = (await client.get(f"{_A}/merge-preview", params={"genre": "Deutsch Pop"})).json()
    r = await _post(client, "merge", {"genre": "Deutsch Pop", "etag": preview["etag"], "reason": " Einheitlich "})
    assert r.status_code == 200, r.text
    assert sorted(r.json()["artists"]) == ["Beides", "lilith"]
    [entry] = (await client.get(f"{_A}/audit")).json()["entries"]
    assert (entry["action"], entry["genre"], entry["reason"]) == ("merged", "Deutsch Pop", "Einheitlich")
    assert "Deutscher Pop" in entry["detail"] and "lilith" in entry["detail"]
    undone = await _post(client, "merge/undo", r.json()["undo"])
    assert undone.status_code == 200, undone.text
    assert _artists(env[1]) == ARTISTS and _bytes(env[1])["genre_hierarchy.yaml"] == before["genre_hierarchy.yaml"]
    assert (await client.get(f"{_A}/audit")).json()["entries"][0]["action"] == "restored"
    # Ein zweites Mal gibt es nichts mehr zurückzunehmen.
    assert (await _post(client, "merge/undo", r.json()["undo"])).status_code == 409


@pytest.mark.asyncio
async def test_api_refuses_missing_reason_foreign_origin_and_unknown_versions(env, client):  # noqa: F811
    before = _bytes(env[1])
    etag = (await client.get(f"{_A}/merge-preview", params={"genre": "Deutsch Pop"})).json()["etag"]
    body = {"genre": "Deutsch Pop", "etag": etag, "reason": ""}
    assert (await _post(client, "merge", body)).status_code == 422
    assert (await _post(client, "merge", {**body, "reason": "x"}, {"Origin": "http://fremd.example"})).status_code == 403
    undo = {"genre": "Deutsch Pop", "target": "Deutscher Pop", "hierarchy_version": "../../etc", "artists_version": "../x", "etag": "e"}
    assert (await _post(client, "merge/undo", undo)).status_code == 404
    assert (await _post(client, "merge/undo", {**undo, "artists_version": None})).status_code == 409
    assert _bytes(env[1]) == before and (await client.get(f"{_A}/audit")).json()["total"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("level", [AccessLevel.PUBLIC, AccessLevel.USER, AccessLevel.MODERATOR], ids=lambda l: l.name)
async def test_api_requires_admin(env, level):  # noqa: F811
    client = env[0](level)
    assert (await client.get(f"{_A}/merge-preview", params={"genre": "x"})).status_code == 403
    assert (await _post(client, "merge", {"genre": "x", "etag": "e", "reason": "x"})).status_code == 403
    undo = {"genre": "x", "target": "y", "hierarchy_version": "v", "etag": "e"}
    assert (await _post(client, "merge/undo", undo)).status_code == 403


@pytest.mark.asyncio
async def test_alias_and_filter_answers_name_the_version_before(client):
    preview = (await client.get(f"{_AL}/removal-preview", params={"key": "deutsch pop"})).json()
    r = await client.request("DELETE", _AL, params={"key": "deutsch pop", "etag": preview["etag"], "acknowledged": True},
                             json={"reason": " Eigenes Genre "}, headers=_SAME_ORIGIN)
    assert r.status_code == 200, r.text
    assert (await client.get(f"{_A}/audit")).json()["entries"][0]["reason"] == "Eigenes Genre"
    restored = await client.post(f"{_AL}/backups/{r.json()['backup_version_id']}/restore",
                                 json={"etag": r.json()["new_etag"]}, headers=_SAME_ORIGIN)
    assert restored.status_code == 200
    filters = "/api/v1/admin/mappings/genre-filters"
    state = (await client.get(filters)).json()
    r = await client.put(filters, 
                         json={"values": ["rock"], "etag": state["etag"], "reason": "Aufgeräumt"}, headers=_SAME_ORIGIN)
    assert r.status_code == 200 and r.json()["backup_version_id"], r.text
