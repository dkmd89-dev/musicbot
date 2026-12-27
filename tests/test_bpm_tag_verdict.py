# -*- coding: utf-8 -*-
"""Urteil ueber gueltige, unsicher analysierte BPM-Tags: Takt, Tempoebene, Referenz und Folgen fuer die Tag-Pruefung."""

import pytest

from services.bpm import engine, fine_tempo
from services.bpm import tag_verdict as tv
from tests.test_bpm_tag_audit import audit, entry, ref_entry, store_with, track


def fine(value, second=None):
    """Feinmessung, fuer die alle Belege stimmen."""
    return {"revision": fine_tempo.FINE_REVISION, "bpm": float(value), "sharpness": 20.0,
            "second_bpm": float(second or value), "halves": [float(value)] * 2}


def segments(primary, percival, count=6):
    return {"revision": engine.SEGMENT_ANALYSIS_REVISION, "status": "STABLE", "segments": [
        {"index": i, "primary": primary, "percival": percival, "status": "VALID"} for i in range(count)]}


def judge(tag, primary, secondary, measured=None, quality=None, ref=None):
    analysis = {"raw_bpm": primary, "secondary_bpm": secondary, "segment_quality": quality}
    return tv.judge(tag, analysis, fine(measured) if measured else None, {"bpm": ref} if ref else None)


@pytest.mark.parametrize("args,state,bpm,basis", [
    # Takt genau gemessen, nur eine uebliche Zaehlweise
    ((85, 85.1, 85.0, 85), "CONFIRMED", 85, "EXACT"),
    ((170, 172.0, 84.7, 85), "CHANGE", 85, "EXACT"),
    # Beispiel aus dem Bestand: beide Schaetzer nennen das halbe Tempo, die Messung den Tag
    ((156, 78.0, 78.3, 156), "PLAUSIBLE", 156, "LEVEL_FAST"),
    ((73, 73.0, 73.1, 146), "CHANGE", 146, "LEVEL_FAST"),
    # ohne Feinmessung zaehlen nur Schaetzer, die denselben Takt nennen
    ((100, 100.2, 100.0), "CONFIRMED", 100, "EXACT"),
    ((86, 172.0, 86.0), "PLAUSIBLE", 86, "EXACT"),
    ((85, 85.0, 113.0), "OPEN", None, "NO_PULSE"),
    ((85, None, None), "OPEN", None, "NO_PULSE"),
    ((100, 130.0, 130.0, 130), "OPEN", None, "OTHER_PULSE"),
    ((87, 85.0, 85.0, 85), "OPEN", None, "IMPRECISE"),
])
def test_verdict_by_measurement(args, state, bpm, basis):
    v = judge(*args)
    assert (v["state"], v["bpm"], v["basis"]) == (state, bpm, basis)


def test_segments_make_the_usual_level_certain():
    assert judge(156, 78.0, 156.0, 156)["state"] == "PLAUSIBLE"
    v = judge(156, 78.0, 156.0, 156, segments(156.0, 156.0))
    assert v["state"] == "CONFIRMED" and v["segments"] == {"fits": [True] * 6, "matching": 6, "valid": 6}


def test_undecided_level_keeps_the_tag_but_does_not_confirm_it():
    v = judge(162, 81.0, 81.0, 162, segments(81.0, 81.0))
    assert (v["state"], v["bpm"], v["certainty"], v["basis"]) == ("PLAUSIBLE", 162, None, "UNDECIDED")


@pytest.mark.parametrize("tag,ref,state,bpm", [
    (100, 100.0, "CONFIRMED", 100), (100, 103.0, "PLAUSIBLE", 100), (170, 85.0, "CHANGE", 85),
    (170, 85.4, "OPEN", None), (100, 130.0, "OPEN", None)])
def test_reference_goes_before_the_measurement(tag, ref, state, bpm):
    v = judge(tag, tag, tag, tag, ref=ref)
    assert (v["state"], v["bpm"]) == (state, bpm)


def test_unusable_segments_say_nothing():
    q = segments(100.0, 100.0, 3)
    q["segments"][1]["status"] = "ERROR"
    q["segments"][2].update(primary=130.0, percival=130.0)
    assert judge(100, 100, 100, 100, q)["segments"] == {"fits": [True, None, False], "matching": 1, "valid": 2}
    assert judge(100, 100, 100, 100, {**q, "revision": -1})["segments"] is None


class TestAudit:
    def row(self, tag, primary, secondary, measured=None, store=None):
        t = track(1, artist="Artist", title="Song", tag=tag)
        e = entry(t, primary, conf=0.5, secondary=secondary)
        return audit([t], [{**e, "fine": fine(measured) if measured else None}], store)["rows"][0]

    def test_confirmed_tag_is_done_without_a_note(self):
        r = self.row(85, 85.0, 85.0, 85)
        assert not r["open"] and not r["reviewed"] and not r["confirmable"] and r["bulk_value"] is None

    def test_clear_change_is_offered_and_may_be_written_together(self):
        r = self.row(170, 172.0, 84.7, 85)
        assert r["options"] == [{"bpm": 85, "kinds": ["MEASURED"]}] and r["bulk_value"] == 85 and r["open"]

    def test_uncertain_change_is_offered_only_one_by_one(self):
        r = self.row(73, 73.0, 73.1, 146)
        assert r["verdict"]["state"] == "CHANGE" and {"bpm": 146, "kinds": ["MEASURED"]} in r["options"] and r["bulk_value"] is None

    def test_estimators_alone_never_allow_a_common_change(self):
        r = self.row(172, 172.0, 86.0)
        assert r["verdict"]["state"] == "CHANGE" and r["bulk_value"] is None

    def test_recommendation_is_always_a_value_the_server_accepts(self):
        for args in ((170, 172.0, 84.7, 85), (73, 73.0, 73.1, 146), (172, 172.0, 86.0), (170, 85.0, 85.0)):
            r = self.row(*args)
            assert r["verdict"]["state"] != "CHANGE" or r["verdict"]["bpm"] in {o["bpm"] for o in r["options"]}

    def test_reference_conflict_ignores_the_measured_rule_for_common_changes(self):
        r = self.row(170, 172.0, 84.7, 85, store_with(ref_entry("Artist", "Song", 130.0)))
        assert r["verdict"]["state"] == "OPEN" and r["bulk_value"] is None

    def test_decisions_count_every_row_once(self):
        ts = [track(1, tag=85), track(2, tag=170), track(3, tag=100)]
        es = [{**entry(t, 85.0, conf=0.5), "fine": fine(85)} for t in ts]
        d = audit(ts, es)["decisions"]
        assert d == {"CHANGE": 1, "PLAUSIBLE": 0, "OPEN": 1, "CONFIRMED": 1, "REVIEWED": 0}
