# -*- coding: utf-8 -*-
"""BPM Analyzer: Werte unsicherer Tracks vormerken und gemeinsam schreiben."""

import json

import pytest

from tests import test_bpm_apply_service as apply_service
from tests.test_bpm_apply_service import cache_entry, env, req, tmpo  # noqa: F401
from tests.test_bpm_executor import make_m4a, requires_ffmpeg
from tests.test_bpm_track_details import API, APPLY, CHECK, CONFIRM, REVIEW, open_, posts, run

KEY = "cc-bpm-collected"
SECOND = {**REVIEW, "track_id": "second", "rel": "A/second.m4a", "title": "Zweiter", "candidates": [70, 140]}
ROWS = [REVIEW, SECOND]
OPEN = {"op": "nav", "id": "bpm-collect-review"}


def pick(tid, bpm):
    return {"op": "list", "cls": "bpm-review-pick", "data": {"id": tid, "bpm": str(bpm)}}


def stored(out):
    return json.loads(out["store"].get(KEY, "{}"))


BOTH = [pick("review", 80), pick("second", 140)]


class TestCollect:
    def test_tapping_a_value_only_marks_it(self, tmp_path):
        out = run(tmp_path, BOTH, rows=ROWS)
        assert stored(out) == {"review": 80, "second": 140} and out["collected"] == "2 Werte vorgemerkt"
        assert posts(out) == [] and out["confirms"] == [] and "bpm-apply-panel" not in out["shown"]

    def test_same_value_unmarks_and_other_value_replaces(self, tmp_path):
        out = run(tmp_path, [pick("review", 80), pick("review", 160), pick("second", 70), pick("second", 70)], rows=ROWS)
        assert stored(out) == {"review": 160} and out["collected"] == "1 Wert vorgemerkt"

    def test_preview_checkbox_confirmation_then_one_request_for_all(self, tmp_path):
        out = run(tmp_path, BOTH + [OPEN], rows=ROWS)
        assert "Zweiter" in out["release"] and "140 BPM" in out["release"] and "Alternative 70 BPM" in out["release"]
        assert out["steps"][-1]["disabled"] and posts(out) == []
        out = run(tmp_path, BOTH + [OPEN, CHECK, CONFIRM], rows=ROWS)
        assert len(out["confirms"]) == 1 and out["confirms"][0]["title"].startswith("2 BPM-Werte")
        flags = {"individually_confirmed": True, "overwrite_confirmed": False}
        assert posts(out) == [{"call": APPLY, "body": {"scan_id": "s1", "confirmed": True, "items": [
            {"track_id": "review", "new_bpm": 80, **flags}, {"track_id": "second", "new_bpm": 140, **flags}]}}]

    def test_deselected_track_is_not_sent_and_stays_marked(self, tmp_path):
        out = run(tmp_path, BOTH + [OPEN, {"op": "unpick", "id": "review"}, CHECK, CONFIRM], rows=ROWS)
        assert [i["track_id"] for i in posts(out)[0]["body"]["items"]] == ["second"]
        assert "review" in stored(out)

    def test_declined_or_rejected_request_keeps_the_marks(self, tmp_path):
        ops = BOTH + [OPEN, CHECK, CONFIRM]
        assert len(stored(run(tmp_path, ops, rows=ROWS, confirm=False))) == 2
        out = run(tmp_path, ops, rows=ROWS, responses={APPLY: {"status": 409, "body": {"error": {"message": "läuft"}}}})
        assert len(stored(out)) == 2 and any("nicht gestartet" in t for t in out["toasts"])

    def test_marks_survive_reload_filters_and_show_as_pressed(self, tmp_path):
        out = run(tmp_path, [], rows=ROWS, store={KEY: '{"review": 160}'})
        assert out["collected"] == "1 Wert vorgemerkt" and out["list"].count('aria-pressed="true"') == 1
        out = run(tmp_path, BOTH + [{"op": "set", "id": "bpm-search", "type": "input", "value": "Zweiter"}, OPEN], rows=ROWS)
        assert "Titel review" in out["release"] and "Zweiter" in out["release"]

    def test_written_tracks_drop_out_silently(self, tmp_path):
        done = {**REVIEW, "existing_state": "VALID", "existing_bpm": 80, "action": "NONE", "issue_code": None}
        out = run(tmp_path, BOTH + [{"op": "reload", "rows": [done, SECOND]}], rows=ROWS)
        assert stored(out) == {"second": 140} and not any("entfallen" in t for t in out["toasts"])

    def test_changed_or_missing_tracks_drop_out_with_a_notice(self, tmp_path):
        out = run(tmp_path, BOTH + [{"op": "reload", "rows": [{**REVIEW, "candidates": [90]}]}], rows=ROWS)
        assert stored(out) == {} and any("2 Vormerkungen entfallen" in t for t in out["toasts"])

    @pytest.mark.parametrize("raw", ["kaputt", "null", "[]", '{"review": "80"}', '{"review": 81}'])
    def test_damaged_or_foreign_storage_is_never_offered(self, tmp_path, raw):
        out = run(tmp_path, [OPEN], rows=ROWS, store={KEY: raw})
        assert out["collected"] == "" and "bpm-apply-panel" not in out["shown"]

    def test_discard_asks_first(self, tmp_path):
        clear = {"op": "nav", "id": "bpm-collect-clear"}
        assert len(stored(run(tmp_path, BOTH + [clear], rows=ROWS, confirm=False))) == 2
        assert stored(run(tmp_path, BOTH + [clear], rows=ROWS)) == {}

    def test_details_can_mark_too_and_keep_the_direct_way(self, tmp_path):
        out = run(tmp_path, [open_("review"), {"op": "mark", "id": "review", "bpm": 160}], rows=ROWS)
        assert stored(out) == {"review": 160} and posts(out) == [] and out["steps"][-1]["details_open"]
        assert "Vormerken und später gemeinsam schreiben" in out["details"] and "160 BPM prüfen …" in out["details"]


@requires_ffmpeg
class TestServer:
    @pytest.fixture
    def two(self, env):  # noqa: F811
        """Zweiter unsicherer Track neben ambiguous (80 oder 162)."""
        path = env.root / "A" / "unsure.m4a"
        make_m4a(path)
        scan = apply_service.scanner.scan_library(env.root)
        apply_service.scanner.save_scan(apply_service.bsvc.scan_path(), scan)
        cache = apply_service.bcache.load_cache(apply_service.bsvc.cache_path())
        cache["A/unsure.m4a"] = cache_entry("A/unsure.m4a", path, 120.0, conf=0.4)
        apply_service.bcache.save_cache(apply_service.bsvc.cache_path(), cache)
        env.scan, env.ids = scan, {t["rel"].split("/")[-1][:-4]: t["id"] for t in scan["tracks"]}
        return env

    def test_several_uncertain_tracks_in_one_run(self, two):
        res = apply_service.run(two, [req(two, "ambiguous", 80, individually_confirmed=True),
                                      req(two, "unsure", 120, individually_confirmed=True)])
        assert res.success == 2 and not res.rejected
        assert tmpo(two, "A/ambiguous.m4a") == [80] and tmpo(two, "A/unsure.m4a") == [120]
        assert len(apply_service.rt.load_runs_index()["runs"]) == 1

    def test_one_foreign_value_does_not_stop_the_others(self, two):
        res = apply_service.run(two, [req(two, "ambiguous", 99, individually_confirmed=True),
                                      req(two, "unsure", 120, individually_confirmed=True)])
        assert res.success == 1 and len(res.rejected) == 1
        assert tmpo(two, "A/ambiguous.m4a") is None and tmpo(two, "A/unsure.m4a") == [120]
