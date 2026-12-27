# -*- coding: utf-8 -*-
"""BPM Analyzer: ungenaue gueltige Tags finden und gesammelt korrigieren (echter Executor, API, UI)."""

import asyncio
import json

import pytest

from config import Config
from services.access_control import AccessLevel
from services.bpm import cache as bcache
from services.bpm import fine_tempo, next_steps, scanner, tag_precision, tag_reviews
from services.bpm import service as bsvc
from services.library_repair import bpm_repairs as b
from services.library_repair import bpm_service as svc
from services.library_repair import run_tracking as rt
from tests.test_bpm_apply_service import cache_entry, inproc_runner
from tests.test_bpm_executor import make_m4a, requires_ffmpeg
from tests.test_bpm_segment_start import make_entry, make_track
from tests.test_bpm_segment_valid_tags import script
from tests.test_bpm_tag_correction import API, ORIGIN, client, tmpo  # noqa: F401
from tests.test_bpm_track_details import APPLY, posts, run


def fine(bpm, sharp=20.0):
    return {"revision": 1, "bpm": bpm, "sharpness": sharp, "second_bpm": bpm, "halves": [bpm, bpm]}


def value(tag, exact, review=None, state=b.EXISTING_VALID, sharp=20.0, status=b.STATUS_LOW_CONFIDENCE):
    t = {**make_track(1, "A/1.m4a", state=state), "existing_bpm": tag}
    return tag_precision.precise_value(t, make_entry(t, status, fine=fine(exact, sharp)), review)


class TestRule:
    @pytest.mark.parametrize("tag,exact,want", [
        (162, 160.0, 160), (81, 160.0, 80), (79, 160.0, 80), (171, 86.0, 172),
        (160, 160.0, None), (80, 160.0, None),
        (82, 165.0, None), (83, 165.0, None), (81, 165.0, 83),   # 82,5 darf 82 oder 83 heissen
        (120, 160.0, None), (150, 160.0, None),                  # anderer Puls oder zu weit weg
    ])
    def test_only_small_errors_on_the_same_level(self, tag, exact, want):
        assert value(tag, exact) == want

    def test_needs_proof_and_respects_the_users_decision(self):
        assert value(162, 160.0, sharp=5.0) is None
        assert value(162, 160.0, review={"bpm": 162}) is None and value(162, 160.0, review={"bpm": 150}) == 160
        assert value(None, 160.0, state=b.EXISTING_MISSING) is None

    def test_safe_analyses_are_covered_too(self):
        assert value(121, 120.0, status=b.STATUS_OK) == 120


class TestMeasureScope:
    def test_selects_valid_current_unmeasured_tags(self):
        tracks = [make_track(i, f"A/{i}.m4a") for i in range(4)] + [make_track(4, "A/4.m4a", state=b.EXISTING_MISSING)]
        cache = {t["rel"]: make_entry(t, b.STATUS_LOW_CONFIDENCE) for t in tracks}
        cache["A/1.m4a"]["fine"] = fine(120.0)
        cache["A/2.m4a"]["size"] = 99
        del cache["A/3.m4a"]
        got = bsvc.select_tracks({"tracks": tracks}, "precision", None, False, cache)
        assert [(t["rel"], t["fine_check"]) for t in got] == [("A/0.m4a", True)]

    def test_uncertain_tags_without_exact_value_are_searched_once(self):
        states = (b.STATUS_LOW_CONFIDENCE, b.STATUS_OK, b.STATUS_LOW_CONFIDENCE, b.STATUS_LOW_CONFIDENCE)
        tracks = [make_track(i, f"A/{i}.m4a") for i in range(4)]
        unclear = {**fine(120.0), "sharpness": 2.0}
        done = {**unclear, "wide": {"revision": fine_tempo.WIDE_REVISION, "bpm": None}}
        cache = {t["rel"]: make_entry(t, s, fine=f) for t, s, f in zip(tracks, states, (unclear, unclear, done, fine(120.0)))}
        got = bsvc.select_tracks({"tracks": tracks}, "precision", None, False, cache)
        assert [(t["rel"], t["wide_check"]) for t in got] == [("A/0.m4a", True)]

    def test_worker_measures_valid_tags_only_on_request(self):
        t = {"existing_state": b.EXISTING_VALID}
        assert script._needs_fine_tempo({}, {**t, "fine_check": True}) and not script._needs_fine_tempo({}, t)


@pytest.fixture
def env(tmp_path, monkeypatch):
    data, root = tmp_path / "data", tmp_path / "library"
    data.mkdir()
    monkeypatch.setattr(Config, "DATA_DIR", data)
    monkeypatch.setattr(Config, "LIBRARY_DIR", root)
    for name, tag in (("off", 162), ("off2", 121), ("good", 100)):
        make_m4a(root / "A" / f"{name}.m4a", tmpo=[tag])
    scan = scanner.scan_library(root)
    scanner.save_scan(bsvc.scan_path(), scan)
    cache = {}
    for name, exact in (("off", 160.0), ("off2", 120.0), ("good", 100.0)):
        rel = f"A/{name}.m4a"
        cache[rel] = {**cache_entry(rel, root / rel, primary=exact + 1, conf=0.5), "fine": fine(exact)}
    bcache.save_cache(bsvc.cache_path(), cache)
    ids = {t["rel"].split("/")[-1][:-4]: t["id"] for t in scan["tracks"]}
    return type("Env", (), {"root": root, "scan": scan, "ids": ids})()


def item(env, name, bpm, overwrite=True, source=svc.TAG_PRECISION_SOURCE):
    return svc.ApplyItem(env.ids[name], bpm, False, overwrite, source)


def apply(env, *items):
    return asyncio.run(svc.execute_bpm_apply(scan_id=env.scan["scan_id"], items=list(items), triggered_by="control_center:1",
                                             library_root=env.root, runner=inproc_runner))


@requires_ffmpeg
class TestWrite:
    def test_corrects_several_tags_with_backup_and_journal(self, env):
        assert [(r["tag_bpm"], r["exact_bpm"]) for r in tag_precision.current_tag_precision()["rows"]] == [(162, 160), (121, 120)]
        res = apply(env, item(env, "off", 160), item(env, "off2", 120))
        assert res.status == "SUCCESS" and res.success == 2 and (tmpo(env, "off"), tmpo(env, "off2")) == ([160], [120])
        last = json.loads(rt.journal_path().read_text().splitlines()[-1])
        assert last["after"]["decision"]["source"] == "tag_precision" and last["backup_path"]
        # Die Messung bleibt gueltig; es ist nichts mehr zu tun.
        after = tag_precision.current_tag_precision()
        assert after["rows"] == [] and after["measurable"] == 0

    @pytest.mark.parametrize("name,bpm,overwrite", [("off", 161, True), ("off", 80, True), ("off", 160, False), ("good", 101, True)])
    def test_rejects_everything_else(self, env, name, bpm, overwrite):
        before = (env.root / "A" / f"{name}.m4a").read_bytes()
        assert apply(env, item(env, name, bpm, overwrite)).rejected
        assert (env.root / "A" / f"{name}.m4a").read_bytes() == before

    def test_reviewed_tag_is_protected(self, env):
        tag_reviews.set_review("A/off.m4a", 162, "x", True)
        assert apply(env, item(env, "off", 160)).rejected and tmpo(env, "off") == [162]

    def test_mixed_sources_are_no_way_around_the_single_overwrite_rule(self, env):
        with pytest.raises(svc.BpmApplyError):
            apply(env, item(env, "off", 160), item(env, "off2", 120, source=None))

    @pytest.mark.asyncio
    async def test_api(self, env, client):  # noqa: F811
        body = (await client().get(f"{API}/tag-precision")).json()
        assert [r["exact_bpm"] for r in body["rows"]] == [160, 120] and body["scan_id"] == env.scan["scan_id"]
        steps = (await client().get(f"{API}/next-steps")).json()["steps"]
        assert {"code": next_steps.TAG_PRECISION, "count": 2} in steps
        assert (await client(AccessLevel.USER).get(f"{API}/tag-precision")).status_code == 403
        r = await client().post(f"{API}/analyze", json={"scope": "precision"}, headers=ORIGIN)
        assert r.status_code in (422, 503)  # alles gemessen, oder Engine fehlt


ROWS = [{"track_id": "p1", "rel": "A/1.m4a", "artist": "<b>A</b>", "title": "T1", "album": "Al", "tag_bpm": 162, "exact_bpm": 160, "reference_bpm": 162.0},
        {"track_id": "p2", "rel": "A/2.m4a", "artist": "A", "title": "T2", "album": "Al", "tag_bpm": 121, "exact_bpm": 120, "reference_bpm": None}]


def ui(tmp_path, ops, rows=ROWS, measurable=0, **kw):
    resp = {f"GET {API}/tag-precision": {"status": 200, "body": {"scanned": True, "scan_id": "s1", "measurable": measurable, "rows": rows}}}
    return run(tmp_path, [{"op": "precision"}, *ops], responses=resp, **kw)


class TestUi:
    FIX = {"op": "precise", "cls": ".bpre-fix"}

    def test_card_names_the_next_step(self, tmp_path):
        out = ui(tmp_path, [], measurable=1266)["precision"]
        assert "<strong>2</strong> Tags liegen" in out and "1266" in out and "ungefähr 32 Minuten" in out
        assert "Alle Tags sind gemessen" in ui(tmp_path, [], rows=[])["precision"]

    def test_measuring_only_starts_an_analysis(self, tmp_path):
        out = ui(tmp_path, [{"op": "precise", "cls": ".bpre-measure"}], measurable=3)
        assert [c["body"] for c in out["calls"] if c["call"] == f"POST {API}/analyze"] == [{"scope": "precision"}]
        assert APPLY not in [c["call"] for c in out["calls"]]

    def test_release_shows_both_values_and_sends_after_confirmation(self, tmp_path):
        shown = ui(tmp_path, [self.FIX])
        assert "162 BPM" in shown["release"] and "160 BPM" in shown["release"] and "Referenz 162" in shown["release"]
        assert "<b>A</b>" not in shown["release"] and posts(shown) == []
        out = ui(tmp_path, [self.FIX, {"op": "unpick", "id": "p2"}, {"op": "confirm"}])
        body = next(c["body"] for c in out["calls"] if c["call"] == APPLY)
        assert body["items"] == [{"track_id": "p1", "new_bpm": 160, "individually_confirmed": False, "overwrite_confirmed": True, "source": "tag_precision"}]

    def test_declined_confirmation_writes_nothing(self, tmp_path):
        assert posts(ui(tmp_path, [self.FIX, {"op": "confirm"}], confirm=False)) == []
