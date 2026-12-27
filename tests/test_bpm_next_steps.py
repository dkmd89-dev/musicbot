# -*- coding: utf-8 -*-
"""BPM Analyzer: nächster Schritt, veraltete Analysen, Sammelvermerk, Segmentlauf und Arbeitsliste für offene Tracks."""

import asyncio
import json
import threading

import pytest

from services.bpm import cache as bcache
from services.bpm import engine, next_steps, runner, scanner, tag_audit, tag_reviews
from services.bpm import reference_csv, reference_worksheet
from services.bpm import service as bsvc
from services.library_repair import bpm_repairs as b
from tests.test_bpm_executor import make_m4a, requires_ffmpeg
from tests.test_bpm_segment_start import library, make_client, seg, start  # noqa: F401
from tests.test_bpm_segment_start import env as seg_env  # noqa: F401
from tests.test_bpm_segment_valid_tags import calls, lib, script  # noqa: F401
from tests.test_bpm_segment_valid_tags import make_entry as file_entry
from tests.test_bpm_segment_valid_tags import make_track as file_track
from tests.test_bpm_tag_audit import payload, ui_row, ui_verdict
from tests.test_bpm_tag_correction import ORIGIN, client, env  # noqa: F401
from tests.test_bpm_track_details import API as API_PATH
from tests.test_bpm_track_details import CONFIRM, posts, run
from tests.test_control_center_bpm_reference_page import overview as ref_overview

API = API_PATH
STATES = (b.EXISTING_MISSING, b.EXISTING_INVALID)


# ── Reihenfolge der Aufgaben ──────────────────────────────────────────


def overview(**kw):
    return {"scanned": True, "pending": 0, "disagreements": 0, "stale": 0, **kw}


def audit_row(level, state="OPEN", reviewed=False):
    return {"audit_level": level, "confirmable": state == "PLAUSIBLE" and not reviewed, "reviewed": reviewed,
            "verdict": {"state": state}, "open": not reviewed and state != "CONFIRMED"}


def codes(result):
    return [(s["code"], s["count"]) for s in result["steps"]]


class TestOrder:
    def test_without_scan_only_the_scan_is_offered(self):
        r = next_steps.build_next_steps({"scanned": False}, None, {"rows": []})
        assert codes(r) == [("SCAN", 0)]

    def test_everything_in_recommended_order(self):
        rows = [audit_row("REFERENCE_CONFLICT", "CHANGE")] * 2 + [audit_row("REFERENCE_CONFLICT", reviewed=True)] \
            + [audit_row("WEAK_QUALITY", "PLAUSIBLE")] * 3 + [audit_row("LEVEL_UNCLEAR", "CHANGE")] * 9 \
            + [audit_row("WEAK_QUALITY", "CONFIRMED")] * 6 + [audit_row("WEAK_QUALITY")] * 5
        r = next_steps.build_next_steps(overview(pending=1, disagreements=5, stale=6), {"ready": 7, "review": 8}, {"rows": rows})
        assert codes(r) == [("ANALYSE_OPEN", 1), ("RELEASE_READY", 7), ("TAG_CONFLICTS", 2), ("DISAGREEMENTS", 5),
                            ("TAG_CHANGE", 9), ("CONFIRM_PLAUSIBLE", 3), ("STALE_ANALYSES", 6), ("REVIEW_OPEN", 8), ("TAG_REVIEW", 5)]
        assert r["open_conflicts"] == 2 and r["open_reviews"] == 19

    def test_nothing_open(self):
        assert next_steps.build_next_steps(overview(), {"ready": 0}, {"rows": []})["steps"] == []

    def test_measuring_comes_first_and_tags_without_a_beat_are_not_called_plausible(self):
        beatless = {**audit_row("WEAK_QUALITY"), "confirmable": True}
        r = next_steps.build_next_steps(overview(), {"ready": 1}, {"rows": [beatless]}, measurable=4)
        assert [(s["code"], s["count"]) for s in r["steps"]] == [("MEASURE_TAGS", 4), ("RELEASE_READY", 1), ("TAG_REVIEW", 1)]


# ── Veraltete Analysen ────────────────────────────────────────────────


def test_stale_scope_selects_only_outdated_analyses():
    old = {"entry": {"revision": engine.ANALYSIS_REVISION - 1}}
    scan, cache = library([(b.STATUS_OK, 1, {}), (b.STATUS_OK, 2, old), (None, 1, {}),
                           (b.STATUS_OK, 1, {**old, "state": b.EXISTING_MISSING}), (b.STATUS_OK, 1, {**old, "state": "UNREADABLE"})])
    chosen = bsvc.select_tracks(scan, "stale", None, False, cache)
    assert [t["id"] for t in chosen] == ["t2", "t3", "t5"]
    assert bsvc.build_overview(scan, cache)["stale"] == len(chosen)
    assert tag_audit.build_tag_audit(scan, cache, {"entries": {}, "decisions": {}, "imports": []})["totals"]["stale"] == 2


@pytest.mark.asyncio
async def test_stale_scope_over_the_api(seg_env, make_client):  # noqa: F811
    c = make_client()
    r = await c.post(f"{API}/analyze", headers=ORIGIN, json={"scope": "stale"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "BPM_NO_TRACKS"
    cache = bcache.load_cache(bsvc.cache_path())
    cache["A/00003.m4a"]["mtime_ns"] += 1
    bcache.save_cache(bsvc.cache_path(), cache)
    assert (await c.post(f"{API}/analyze", headers=ORIGIN, json={"scope": "stale"})).status_code == 200
    await asyncio.sleep(0)
    assert [t["rel"] for t in seg_env["started"][0]] == ["A/00003.m4a"]


# ── Sammelvermerk ─────────────────────────────────────────────────────


@pytest.fixture
def supported(env, monkeypatch):  # noqa: F811
    """half: Referenz widerspricht (85 zu 170). weak: Referenz bestätigt (120). near: geringe Abweichung."""
    make_m4a(env.root / "A" / "near.m4a", tmpo=[120])
    scan = scanner.scan_library(env.root)
    scanner.save_scan(bsvc.scan_path(), scan)
    cache = bcache.load_cache(bsvc.cache_path())
    from tests.test_bpm_apply_service import cache_entry

    cache["A/near.m4a"] = cache_entry("A/near.m4a", env.root / "A/near.m4a", 120.0, conf=0.5)
    bcache.save_cache(bsvc.cache_path(), cache)
    refs = {"A/half.m4a": 85.0, "A/weak.m4a": 120.0, "A/near.m4a": 123.0}
    real = tag_audit.rsvc.reference_row

    def fake(track, *args):
        row = real(track, *args)
        row["assignment"] = {**row["assignment"], "status": "CONFIRMED"}
        row["reference"] = {"bpm": refs[track["rel"]]}
        return row

    monkeypatch.setattr(tag_audit.rsvc, "reference_row", fake)
    env.scan, env.ids = scan, {t["rel"].split("/")[-1][:-4]: t["id"] for t in scan["tracks"]}
    return env


@requires_ffmpeg
class TestBulkReview:
    URL = f"{API}/tag-review/bulk"

    def body(self, e, *names, **kw):
        return {"scan_id": e.scan["scan_id"], "track_ids": [e.ids[n] for n in names], "confirmed": True, **kw}

    def test_match_is_done_and_a_near_reference_is_offered(self, supported):
        rows = {r["rel"]: r for r in tag_audit.current_tag_audit()["rows"]}
        assert rows["A/near.m4a"]["audit_level"] == "REFERENCE_SUPPORTED"
        assert {k for k, r in rows.items() if r["confirmable"]} == {"A/near.m4a"}
        assert rows["A/weak.m4a"]["verdict"]["state"] == "CONFIRMED" and not rows["A/weak.m4a"]["open"]
        assert rows["A/half.m4a"]["verdict"] == {**rows["A/half.m4a"]["verdict"], "state": "CHANGE", "bpm": 85}

    @pytest.mark.asyncio
    async def test_marks_matches_skips_the_rest_and_touches_no_audio(self, supported, client):  # noqa: F811
        before = {p: p.read_bytes() for p in supported.root.rglob("*.m4a")}
        tag_reviews.set_review("A/alt.m4a", 99, "x", True)
        c = client()
        r = (await c.post(self.URL, headers=ORIGIN, json=self.body(supported, "near", "near", "half", "weak", "sure"))).json()
        assert r == {"reviewed": 1, "skipped": [supported.ids[n] for n in ("half", "weak", "sure")]}
        reviews = tag_reviews.load_reviews()
        assert set(reviews) == {"A/alt.m4a", "A/near.m4a"} and reviews["A/near.m4a"]["bpm"] == 120
        assert before == {p: p.read_bytes() for p in supported.root.rglob("*.m4a")}
        steps = (await c.get(f"{API}/next-steps")).json()
        assert steps["open_conflicts"] == 1 and "CONFIRM_PLAUSIBLE" not in [s["code"] for s in steps["steps"]]
        # Zweiter Klick: schon vermerkt, nichts weiter
        assert (await c.post(self.URL, headers=ORIGIN, json=self.body(supported, "near"))).json()["reviewed"] == 0

    @pytest.mark.asyncio
    async def test_guards(self, supported, client):  # noqa: F811
        from services.access_control import AccessLevel

        c = client()
        assert (await c.post(self.URL, headers=ORIGIN, json=self.body(supported, "weak", confirmed=False))).status_code == 422
        assert (await c.post(self.URL, headers=ORIGIN, json=self.body(supported))).status_code == 422
        assert (await c.post(self.URL, headers=ORIGIN, json=self.body(supported, "weak", scan_id="alt"))).status_code == 409
        assert (await c.post(self.URL, headers={"origin": "http://evil"}, json=self.body(supported, "weak"))).status_code == 403
        low = client(AccessLevel.USER)
        assert (await low.post(self.URL, headers=ORIGIN, json=self.body(supported, "weak"))).status_code == 403
        assert (await low.get(f"{API}/next-steps")).status_code == 403
        assert tag_reviews.load_reviews() == {}

    def test_parallel_notes_do_not_overwrite_each_other(self, env):  # noqa: F811
        jobs = [threading.Thread(target=tag_reviews.set_review, args=(f"s{i}", 100, "x", True)) for i in range(15)]
        jobs += [threading.Thread(target=tag_reviews.add_reviews, args=({f"b{i}": 100, f"c{i}": 100}, "x")) for i in range(15)]
        for j in jobs:
            j.start()
        for j in jobs:
            j.join()
        assert len(tag_reviews.load_reviews()) == 45


# ── Segmentlauf für offene Tracks ─────────────────────────────────────


class TestOpenSegments:
    def test_scopes_do_not_overlap(self):
        scan, cache = library([(v, 1, {"state": s}) for v in (b.STATUS_LOW_CONFIDENCE, b.STATUS_HALF_DOUBLE, b.STATUS_OK)
                               for s in (*STATES, b.EXISTING_VALID)])
        tags = bsvc.select_segment_tracks(scan, cache)["tracks"]
        opened = bsvc.select_segment_tracks(scan, cache, scope="open")["tracks"]
        assert {t["existing_state"] for t in tags} == {b.EXISTING_VALID} and len(tags) == 2
        assert {t["existing_state"] for t in opened} == set(STATES) and len(opened) == 4
        assert all(t["segment_check"] for t in opened) and not any(t.get("segment_check") for t in tags)

    @pytest.mark.parametrize("state", STATES)
    @pytest.mark.parametrize("verdict", [b.STATUS_LOW_CONFIDENCE, b.STATUS_HALF_DOUBLE])
    def test_worker_measures_open_tracks_only_on_request(self, lib, calls, state, verdict):  # noqa: F811
        root, f = lib
        entry = file_entry(f, verdict)
        plain = {**file_track(f, state), "_cached_entry": entry}
        assert script._analyze_task(str(root), plain)["segment_quality"] is None and calls["seg"] == 0
        asked = {**plain, "segment_check": True}
        assert script._needs_segment_quality(entry, asked) and not script._needs_segment_quality(entry, plain)
        out = script._analyze_task(str(root), asked)
        assert out["segment_quality"]["status"] == "STABLE" and calls == {"full": 0, "seg": 1} and out["raw"] == entry["raw"]

    def test_request_never_extends_to_other_verdicts(self):
        for v in (b.STATUS_IMPLAUSIBLE, b.STATUS_FAILED):
            assert not script._wants_segment_quality(b.EXISTING_MISSING, v, True)
        assert not script._wants_segment_quality("UNREADABLE", b.STATUS_LOW_CONFIDENCE, True)

    @pytest.mark.parametrize("verdict", [b.STATUS_LOW_CONFIDENCE, b.STATUS_HALF_DOUBLE])
    def test_stable_segments_never_enable_the_bulk_release(self, verdict):
        scan, cache = library([(verdict, 1, {"state": b.EXISTING_MISSING, "quality": seg("STABLE")})])
        row = bsvc.build_preview(scan, cache)["rows"][0]
        assert not row["bulk_eligible"] and row["action"] == b.ACTION_REVIEW

    @pytest.mark.asyncio
    async def test_api_starts_the_open_tracks(self, seg_env, make_client):  # noqa: F811
        scan = scanner.load_scan(bsvc.scan_path())
        scan["tracks"][0]["existing_state"] = b.EXISTING_MISSING
        scanner.save_scan(bsvc.scan_path(), scan)
        c = make_client()
        assert (await c.get(f"{API}/segment-check?scope=open")).json()["selected"] == 1
        assert (await c.get(f"{API}/segment-check")).json()["selected"] == 1
        assert (await c.get(f"{API}/segment-check?scope=alles")).status_code == 422
        body = {"scan_id": "s1", "expected_count": 1, "confirmed": True, "scope": "open"}
        assert (await c.post(f"{API}/segment-check", headers=ORIGIN, json=body)).status_code == 200
        await asyncio.sleep(0)
        assert [t["rel"] for t in seg_env["started"][0]] == ["A/00001.m4a"]

    def test_runner_hands_the_request_to_the_script(self, seg_env, monkeypatch):  # noqa: F811
        seen = []

        async def fake_exec(*args, **kw):
            seen.append(json.loads(open(args[args.index("--manifest") + 1], encoding="utf-8").read()))
            raise OSError("nur Manifest")

        monkeypatch.setattr(runner.asyncio, "create_subprocess_exec", fake_exec)
        t = {"rel": "a", "size": 1, "mtime_ns": 1, "existing_state": "MISSING"}
        asyncio.run(runner.run_analysis([t, {**t, "segment_check": True}], seg_env["lib"]))
        assert [x["segment_check"] for x in seen[0]["tracks"]] == [False, True]


# ── Arbeitsliste ──────────────────────────────────────────────────────


class TestWorksheet:
    def data(self):
        return library([(b.STATUS_LOW_CONFIDENCE, 1, {"state": b.EXISTING_MISSING}), (b.STATUS_LOW_CONFIDENCE, 1, {}),
                        (b.STATUS_OK, 1, {"state": b.EXISTING_MISSING, "quality": seg("UNSTABLE")}),
                        (b.STATUS_OK, 1, {"state": b.EXISTING_MISSING, "quality": seg("STABLE")})])

    def test_open_only_lists_tracks_that_need_a_decision(self):
        rows = reference_worksheet.build_worksheet(*self.data(), open_only=True)["rows"]
        assert [r["track_id"] for r in rows] == ["t1", "t3"]
        assert [r["track_id"] for r in reference_worksheet.build_worksheet(*self.data())["rows"]] == ["t1", "t2"]

    @pytest.mark.asyncio
    async def test_download_is_accepted_by_the_importer(self, seg_env, make_client):  # noqa: F811
        scan, cache = self.data()
        scanner.save_scan(bsvc.scan_path(), scan)
        bcache.save_cache(bsvc.cache_path(), cache)
        r = await make_client().get(f"{API}/reference/worksheet")
        assert r.status_code == 200 and "attachment" in r.headers["content-disposition"] and r.content.startswith(b"\xef\xbb\xbf")
        parsed = reference_csv.parse_csv(r.content.decode("utf-8"))
        assert parsed.worksheet and parsed.unfilled == 2 and not parsed.file_errors
        from services.access_control import AccessLevel

        assert (await make_client(AccessLevel.USER).get(f"{API}/reference/worksheet")).status_code == 403


# ── Oberfläche ────────────────────────────────────────────────────────


def steps(*pairs, conflicts=0, reviews=0):
    return {f"GET {API}/next-steps": {"status": 200, "body": {
        "steps": [{"code": c, "count": n} for c, n in pairs], "open_conflicts": conflicts, "open_reviews": reviews}}}


DOM = {"op": "dom"}
PLAUSIBLE = ui_row(1, level="WEAK_QUALITY", title="Gleich", confirmable=True, verdict=ui_verdict("PLAUSIBLE", 172, "UNDECIDED", None),
                   options=[{"bpm": 86, "kinds": ["MEASURED"]}])
SECOND = {**PLAUSIBLE, "track_id": "id002", "title": "Zweiter"}
CONFLICT = ui_row(3, title="Streit", confirmable=False, reviewed=False)


class TestUi:
    AUDIT = {f"GET {API}/tag-audit": {"status": 200, "body": payload([PLAUSIBLE, SECOND, CONFLICT])}}
    BULK = f"POST {API}/tag-review/bulk"

    def test_next_step_first_then_the_rest_and_tab_counts(self, tmp_path):
        out = run(tmp_path, [DOM], responses=steps(("TAG_CONFLICTS", 13), ("STALE_ANALYSES", 1), ("UNBEKANNT", 4), conflicts=13, reviews=20))
        html = out["overview"]
        assert html.index("Nächster Schritt") < html.index("13 Widersprüche zur Referenz klären") < html.index("Danach") < html.index("1 veraltete Analyse erneuern")
        assert "UNBEKANNT" not in html and "undefined" not in html
        assert out["counts"][0].startswith("4<") and out["counts"][1].startswith("13<")

    def test_all_done_and_failure(self, tmp_path):
        assert "Alles erledigt" in run(tmp_path, [DOM], responses=steps())["overview"]
        html = run(tmp_path, [DOM])["overview"]
        assert "konnte nicht ermittelt werden" in html and "Mit BPM" in html

    def test_step_opens_the_matching_filter(self, tmp_path):
        out = run(tmp_path, [DOM, {"op": "go", "tab": "bpm-tab-preview", "filter": "review"}], responses=steps())
        assert "Titel review" in out["list"] and "Titel ready" not in out["list"]
        out = run(tmp_path, [DOM, {"op": "go", "tab": "bpm-tab-audit", "filter": "CONFLICT"}, {"op": "audit"}], responses={**steps(), **self.AUDIT})
        assert "Streit" in out["audit"] and "Gleich" not in out["audit"]
        assert "Plausibel <strong>2</strong>" in out["audit_pills"]

    def test_stale_button_starts_only_the_stale_analyses(self, tmp_path):
        out = run(tmp_path, [DOM, {"op": "stale"}], responses={f"POST {API}/analyze": {"status": 200, "body": {"job_id": "j"}}})
        assert posts(out) == [{"call": f"POST {API}/analyze", "body": {"scope": "stale"}}]

    def test_bulk_note_previews_confirms_and_sends_ids(self, tmp_path):
        resp = {**steps(), **self.AUDIT, self.BULK: {"status": 200, "body": {"reviewed": 1, "skipped": []}}}
        ops = [DOM, {"op": "audit"}, {"op": "supported"}]
        out = run(tmp_path, ops, responses=resp)
        assert "<strong>2</strong> plausible Tags" in out["audit_bulk"] and posts(out) == []
        assert "<th>Andere Zählweise</th>" in out["release"] and "86 BPM" in out["release"] and "noch nichts gespeichert" in out["release"]
        assert "Tempo-Atom" not in out["release"] and "Streit" not in out["release"]
        out = run(tmp_path, ops + [{"op": "unpick", "id": "id002"}, CONFIRM], responses=resp)
        assert out["confirms"][0]["danger"] is False and "Backup" not in out["confirms"][0]["text"]
        assert posts(out) == [{"call": self.BULK, "body": {"scan_id": "s", "track_ids": ["id001"], "confirmed": True}}]
        assert posts(run(tmp_path, ops + [CONFIRM], responses=resp, confirm=False)) == []

    def test_tags_without_a_beat_are_kept_together_without_claiming_they_are_right(self, tmp_path):
        beatless = ui_row(3, level="WEAK_QUALITY", title="Skit", confirmable=True, verdict=ui_verdict("OPEN", None, "NO_BEAT", None))
        resp = {**steps(), self.BULK: {"status": 200, "body": {"reviewed": 1, "skipped": []}},
                f"GET {API}/tag-audit": {"status": 200, "body": payload([PLAUSIBLE, beatless])}}
        ops = [DOM, {"op": "audit"}, {"op": "beatless"}]
        out = run(tmp_path, ops, responses=resp)
        assert "<strong>1</strong> Tag ohne messbaren Takt" in out["audit_bulk"] and "<strong>1</strong> plausibler Tag" in out["audit_bulk"]
        assert "Skit" in out["release"] and "Gleich" not in out["release"] and "nicht belegt" in out["release"]
        assert posts(run(tmp_path, ops + [CONFIRM], responses=resp)) == [
            {"call": self.BULK, "body": {"scan_id": "s", "track_ids": ["id003"], "confirmed": True}}]

    def test_open_segment_run_sends_its_scope(self, tmp_path):
        url = f"{API}/segment-check"
        data = {"scanned": True, "scan_id": "s1", "selected": 82, "startable": True, "by_status": {}, "excluded": {}, "segments": {}}
        resp = {f"GET {url}?scope=open": {"status": 200, "body": data}, f"POST {url}": {"status": 200, "body": {"job_id": "j"}}}
        out = run(tmp_path, [{"op": "seg", "scope": "open", "host": "bpm-segment-open", "start": True}], responses=resp)
        assert "<strong>82</strong>" in out["segments"][1] and out["segments"][0] == ""
        assert posts(out)[0]["body"] == {"scan_id": "s1", "expected_count": 82, "confirmed": True, "scope": "open"}
        empty = {f"GET {url}?scope=open": {"status": 200, "body": {**data, "selected": 0, "startable": False}}}
        assert run(tmp_path, [{"op": "seg", "scope": "open"}], responses=empty)["segments"][1] == ""

    @pytest.mark.parametrize("none,shown", [(90, True), (0, False)])
    def test_reference_guide_only_while_references_are_missing(self, tmp_path, none, shown):
        out = run(tmp_path, [{"op": "guide"}], responses={f"GET {API}/reference/overview": ref_overview(groups={"none": none})})
        assert ("90 offene Tracks haben keine Referenz" in out["guide"]) is shown
        assert ("/reference/worksheet" in out["guide"]) is shown
