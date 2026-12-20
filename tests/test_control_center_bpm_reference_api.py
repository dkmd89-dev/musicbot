# -*- coding: utf-8 -*-
"""BPM Analyzer -> Referenz-Abgleich API: Berechtigung, CSRF, Vorschau/Import,
Zuordnung, Fehlerpfade und Nachweis, dass keine Musikdatei und kein tmpo-Wert
veraendert wird. Echte Router, echter Service, echte M4A-Dateien (temporaer)."""

import hashlib
import json
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from mutagen.mp4 import MP4

import control_center.routers.bpm as bpm_router
import services.library_repair.doctor_runner as doctor_runner
import services.bpm.reference_store as rstore
from config import Config
from services.access_control import AccessLevel
from services.bpm import cache as bcache
from services.bpm import scanner
from services.bpm import service as bsvc
from services.library_repair import run_tracking as rt
from tests.test_bpm_apply_service import cache_entry, inproc_runner
from tests.test_bpm_executor import make_m4a, requires_ffmpeg

pytestmark = requires_ffmpeg
ORIGIN = {"Origin": "http://testserver"}
REF = "/api/v1/music-intelligence/bpm/reference"
HEADER = "Title,Mix Name,Artists,Release,BPM,ISRC,Length,Track URL"


def csv_text(*rows):
    return "\n".join([HEADER, *rows]) + "\n"


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def snapshot(root: Path):
    return {str(p): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns,
                     (MP4(p).tags or {}).get("tmpo")) for p in root.rglob("*.m4a")}


@pytest.fixture
def env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    root = tmp_path / "library"
    for name, artist, title in (("a", "Artist A", "Song One"), ("b", "Artist B", "Song Two")):
        make_m4a(root / f"X/{name}.m4a", title=title)
        t = MP4(root / f"X/{name}.m4a")
        t["\xa9ART"] = [artist]
        t.save()
    make_m4a(root / "X/v.m4a", tmpo=[90])
    monkeypatch.setattr(Config, "DATA_DIR", data)
    monkeypatch.setattr(Config, "LIBRARY_DIR", root)
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: True))
    scan = scanner.scan_library(root)
    scanner.save_scan(bsvc.scan_path(), scan)
    bcache.save_cache(bsvc.cache_path(), {
        "X/a.m4a": cache_entry("X/a.m4a", root / "X/a.m4a", 128.0),
        "X/b.m4a": cache_entry("X/b.m4a", root / "X/b.m4a", 65.0)})

    class E:
        pass

    e = E()
    e.root, e.data, e.scan = root, data, scan
    e.ids = {t["rel"].split("/")[-1][:-4]: t["id"] for t in scan["tracks"]}
    return e


@pytest_asyncio.fixture
async def client_factory():
    from control_center.app import create_app
    from control_center.dependencies import get_current_access_level

    clients = []

    def make(level=AccessLevel.ADMIN):
        app = create_app()
        app.dependency_overrides[get_current_access_level] = lambda: level
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        clients.append(c)
        return c

    yield make
    for c in clients:
        await c.aclose()


async def do_import(c, text, policy="skip", confirmed=True, content_sha=None):
    return await c.post(f"{REF}/import/commit", headers=ORIGIN, json={
        "filename": "ref.csv", "content": text, "content_sha256": content_sha or sha(text),
        "confirmed": confirmed, "conflict_policy": policy})


class TestAccess:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("method,path", [("get", "/overview"), ("get", "/tracks"), ("post", "/import/preview"),
                                              ("post", "/import/commit"), ("post", "/link"), ("post", "/link/bulk"), ("post", "/apply")])
    async def test_non_admin_is_forbidden(self, env, client_factory, method, path):
        c = client_factory(AccessLevel.USER)
        r = await getattr(c, method)(f"{REF}{path}", headers=ORIGIN, **({"json": {}} if method == "post" else {}))
        assert r.status_code == 403

    @pytest.mark.asyncio
    @pytest.mark.parametrize("path", ["/import/preview", "/import/commit", "/link", "/link/bulk", "/apply"])
    async def test_post_without_same_origin_is_refused(self, env, client_factory, path):
        r = await client_factory().post(f"{REF}{path}", json={"content": "x"})
        assert r.status_code == 403 and r.json()["error"]["code"] == "ORIGIN_CHECK_FAILED"


class TestReadEndpoints:
    @pytest.mark.asyncio
    async def test_overview_lists_providers_and_disabled_beatport(self, env, client_factory):
        r = await client_factory().get(f"{REF}/overview")
        assert r.status_code == 200
        body = r.json()
        prov = {p["name"]: p for p in body["providers"]}
        assert prov["manual_csv"]["available"] is True and prov["beatport_api"]["available"] is False
        assert "Genehmigung" in prov["beatport_api"]["reason"]
        assert body["open_tracks"] == 2 and body["entries_total"] == 0 and body["scan_has_isrc"] is True

    @pytest.mark.asyncio
    async def test_tracks_without_scan_or_references(self, env, client_factory):
        bsvc.scan_path().unlink()
        r = await client_factory().get(f"{REF}/tracks")
        assert r.status_code == 200 and r.json()["scanned"] is False and r.json()["rows"] == []

    @pytest.mark.asyncio
    async def test_tracks_without_reference_data(self, env, client_factory):
        rows = (await client_factory().get(f"{REF}/tracks")).json()["rows"]
        assert len(rows) == 2 and all(r["comparison"]["relation"] == "NO_REFERENCE" for r in rows)
        assert all(r["reference"] is None for r in rows)


class TestImportApi:
    @pytest.mark.asyncio
    async def test_preview_does_not_store_anything(self, env, client_factory):
        text = csv_text("Song One,,Artist A,Rel,128,,3:00,https://www.beatport.com/track/x/1", ",,,,abc,,,")
        r = await client_factory().post(f"{REF}/import/preview", headers=ORIGIN, json={"filename": "ref.csv", "content": text})
        body = r.json()
        assert r.status_code == 200 and body["valid"] and body["totals"]["new"] == 1 and body["totals"]["invalid"] == 1
        assert body["content_sha256"] == sha(text) and body["invalid_rows"][0]["line"] == 3
        assert not rstore.store_path().exists()

    @pytest.mark.asyncio
    async def test_preview_of_broken_csv_reports_errors_with_200(self, env, client_factory):
        r = await client_factory().post(f"{REF}/import/preview", headers=ORIGIN, json={"content": "a,b\n1,2\n"})
        assert r.status_code == 200 and r.json()["valid"] is False and r.json()["file_errors"]

    @pytest.mark.asyncio
    async def test_commit_requires_confirmation(self, env, client_factory):
        r = await do_import(client_factory(), csv_text("Song One,,Artist A,Rel,128,,,"), confirmed=False)
        assert r.status_code == 422 and r.json()["error"]["code"] == "CONFIRMATION_REQUIRED"
        assert not rstore.store_path().exists()

    @pytest.mark.asyncio
    async def test_commit_with_changed_content_is_409(self, env, client_factory):
        text = csv_text("Song One,,Artist A,Rel,128,,,")
        r = await do_import(client_factory(), text + "\n#", content_sha=sha(text))
        assert r.status_code == 409 and r.json()["error"]["code"] == "REFERENCE_CONTENT_CHANGED"

    @pytest.mark.asyncio
    async def test_commit_of_invalid_csv_is_422(self, env, client_factory):
        bad = "a,b\n1,2\n"
        r = await do_import(client_factory(), bad)
        assert r.status_code == 422 and r.json()["error"]["code"] == "REFERENCE_CSV_INVALID"

    @pytest.mark.asyncio
    async def test_invalid_policy_and_short_hash_are_rejected(self, env, client_factory):
        c = client_factory()
        text = csv_text("Song One,,Artist A,Rel,128,,,")
        assert (await do_import(c, text, policy="overwrite")).status_code == 422
        assert (await do_import(c, text, content_sha="abc")).status_code == 422

    @pytest.mark.asyncio
    async def test_import_then_reimport_is_idempotent(self, env, client_factory):
        c = client_factory()
        text = csv_text("Song One,,Artist A,Rel,128,,,", "Song Two,,Artist B,Rel,130,,,")
        first = (await do_import(c, text)).json()
        assert first["written"] and first["added"] == 2
        again = (await do_import(c, text)).json()
        assert again["written"] is False and again["already_present"] == 2
        assert len(rstore.load_store()["entries"]) == 2 and len(rstore.load_store()["imports"]) == 1

    @pytest.mark.asyncio
    async def test_store_write_failure_is_reported_and_nothing_is_changed(self, env, client_factory, monkeypatch):
        c = client_factory()

        def boom(*a, **k):
            raise OSError("voll")

        with monkeypatch.context() as m:
            m.setattr(rstore, "write_json_atomic", boom)
            r = await do_import(c, csv_text("Song One,,Artist A,Rel,128,,,"))
        assert r.status_code == 500 and r.json()["error"]["code"] == "REFERENCE_STORE_WRITE_FAILED"
        assert not rstore.store_path().exists()
        assert (await do_import(c, csv_text("Song One,,Artist A,Rel,128,,,"))).json()["added"] == 1

    @pytest.mark.asyncio
    async def test_import_works_while_a_repair_is_running_because_it_never_touches_the_library(self, env, client_factory, monkeypatch):
        monkeypatch.setattr(bpm_router, "is_repair_running", lambda: True)
        r = await do_import(client_factory(), csv_text("Song One,,Artist A,Rel,128,,,"))
        assert r.status_code == 200 and r.json()["written"]


class TestLinkApi:
    async def prepare(self, c, *rows):
        await do_import(c, csv_text(*rows))
        return (await c.get(f"{REF}/tracks")).json()["rows"]

    @pytest.mark.asyncio
    async def test_confirm_reject_and_clear(self, env, client_factory):
        c = client_factory()
        rows = await self.prepare(c, "Song One,,Artist A,Rel,128,,,")
        row = next(r for r in rows if r["track_id"] == env.ids["a"])
        assert row["assignment"]["status"] == "UNIQUE" and row["comparison"]["relation"] == "MATCH"
        ref_id = row["assignment"]["candidates"][0]["ref_id"]

        r = await c.post(f"{REF}/link", headers=ORIGIN, json={"track_id": env.ids["a"], "action": "confirm", "ref_id": ref_id})
        assert r.status_code == 200 and r.json()["confirmed"] == ref_id
        row = next(x for x in (await c.get(f"{REF}/tracks")).json()["rows"] if x["track_id"] == env.ids["a"])
        assert row["assignment"]["confirmed"] is True and row["assignment"]["status"] == "CONFIRMED"

        r = await c.post(f"{REF}/link", headers=ORIGIN, json={"track_id": env.ids["a"], "action": "reject", "ref_id": ref_id})
        assert r.json()["confirmed"] is None and r.json()["rejected"] == [ref_id]
        row = next(x for x in (await c.get(f"{REF}/tracks")).json()["rows"] if x["track_id"] == env.ids["a"])
        assert row["assignment"]["status"] == "NONE"

        r = await c.post(f"{REF}/link", headers=ORIGIN, json={"track_id": env.ids["a"], "action": "clear"})
        assert r.json() == {"track_id": env.ids["a"], "confirmed": None, "rejected": []}

    @pytest.mark.asyncio
    async def test_unknown_track_ref_or_action(self, env, client_factory):
        c = client_factory()
        rows = await self.prepare(c, "Song One,,Artist A,Rel,128,,,")
        ref_id = rows[0]["assignment"]["candidates"][0]["ref_id"] if rows[0]["assignment"]["candidates"] else "x"
        r = await c.post(f"{REF}/link", headers=ORIGIN, json={"track_id": "gibtsnicht", "action": "confirm", "ref_id": ref_id})
        assert r.status_code == 404 and r.json()["error"]["code"] == "REFERENCE_LINK_NOT_FOUND"
        r = await c.post(f"{REF}/link", headers=ORIGIN, json={"track_id": env.ids["a"], "action": "confirm", "ref_id": "unbekannt"})
        assert r.status_code == 404
        r = await c.post(f"{REF}/link", headers=ORIGIN, json={"track_id": env.ids["a"], "action": "delete"})
        assert r.status_code == 422

    @pytest.mark.asyncio
    async def test_link_without_scan_is_409(self, env, client_factory):
        bsvc.scan_path().unlink()
        r = await client_factory().post(f"{REF}/link", headers=ORIGIN, json={"track_id": "x", "action": "clear"})
        assert r.status_code == 409 and r.json()["error"]["code"] == "BPM_SCAN_REQUIRED"


class TestBulkConfirmApi:
    async def prepare(self, c, *rows):
        await do_import(c, csv_text(*rows))
        return {r["track_id"]: r for r in (await c.get(f"{REF}/tracks")).json()["rows"]}

    @staticmethod
    def item(rows, tid):
        return {"track_id": tid, "ref_id": rows[tid]["assignment"]["candidates"][0]["ref_id"]}

    @pytest.mark.asyncio
    async def test_requires_explicit_confirmation(self, env, client_factory):
        c = client_factory()
        rows = await self.prepare(c, "Song One,,Artist A,Rel,128,,,")
        r = await c.post(f"{REF}/link/bulk", headers=ORIGIN, json={"items": [self.item(rows, env.ids["a"])]})
        assert r.status_code == 422 and r.json()["error"]["code"] == "CONFIRMATION_REQUIRED"
        assert rstore.load_store()["decisions"] == {}

    @pytest.mark.asyncio
    async def test_empty_and_malformed_requests_are_rejected(self, env, client_factory):
        c = client_factory()
        for body in ({"items": [], "confirmed": True}, {"items": [{"track_id": "x"}], "confirmed": True}, {}):
            assert (await c.post(f"{REF}/link/bulk", headers=ORIGIN, json=body)).status_code == 422

    @pytest.mark.asyncio
    async def test_without_scan_is_409(self, env, client_factory):
        bsvc.scan_path().unlink()
        r = await client_factory().post(f"{REF}/link/bulk", headers=ORIGIN, json={
            "items": [{"track_id": "x", "ref_id": "y"}], "confirmed": True})
        assert r.status_code == 409 and r.json()["error"]["code"] == "BPM_SCAN_REQUIRED"

    @pytest.mark.asyncio
    async def test_confirms_only_unique_matches_and_reports_the_rest(self, env, client_factory):
        c = client_factory()
        # a: 128 passt zu Essentia 128.0 (Uebereinstimmung); b: 140 passt nicht zu 65.0 (Abweichung)
        rows = await self.prepare(c, "Song One,,Artist A,Rel,128,,,", "Song Two,,Artist B,Rel,140,,,")
        a, b = env.ids["a"], env.ids["b"]
        assert rows[a]["filter_class"] == "match" and rows[b]["filter_class"] != "match"
        r = await c.post(f"{REF}/link/bulk", headers=ORIGIN, json={
            "items": [self.item(rows, a), self.item(rows, b)], "confirmed": True})
        assert r.status_code == 200
        body = r.json()
        assert body["requested"] == 2 and body["confirmed"] == 1
        assert [s["track_id"] for s in body["skipped"]] == [b]
        dec = rstore.load_store()["decisions"]
        assert set(dec) == {a} and dec[a]["confirmed"] == rows[a]["assignment"]["candidates"][0]["ref_id"]
        assert dec[a]["decided_by"].startswith("control_center:")
        again = (await c.get(f"{REF}/tracks")).json()["rows"]
        assert next(x for x in again if x["track_id"] == a)["assignment"]["status"] == "CONFIRMED"

    @pytest.mark.asyncio
    async def test_repeat_is_harmless_and_does_not_reconfirm(self, env, client_factory):
        c = client_factory()
        rows = await self.prepare(c, "Song One,,Artist A,Rel,128,,,")
        payload = {"items": [self.item(rows, env.ids["a"])], "confirmed": True}
        assert (await c.post(f"{REF}/link/bulk", headers=ORIGIN, json=payload)).json()["confirmed"] == 1
        second = (await c.post(f"{REF}/link/bulk", headers=ORIGIN, json=payload)).json()
        assert second["confirmed"] == 0 and len(second["skipped"]) == 1

    @pytest.mark.asyncio
    async def test_stale_or_foreign_ref_id_is_skipped_never_applied(self, env, client_factory):
        c = client_factory()
        rows = await self.prepare(c, "Song One,,Artist A,Rel,128,,,", "Song Two,,Artist B,Rel,65,,,")
        a, b = env.ids["a"], env.ids["b"]
        # Track a mit dem Eintrag von b zu verknuepfen ist keine Uebereinstimmung des Matchings
        wrong = {"track_id": a, "ref_id": rows[b]["assignment"]["candidates"][0]["ref_id"]}
        unknown = {"track_id": "gibtsnicht", "ref_id": "x"}
        r = await c.post(f"{REF}/link/bulk", headers=ORIGIN, json={"items": [wrong, unknown], "confirmed": True})
        assert r.json()["confirmed"] == 0 and len(r.json()["skipped"]) == 2
        assert rstore.load_store()["decisions"] == {}

    @pytest.mark.asyncio
    async def test_ambiguous_and_suggestions_are_never_bulk_confirmed(self, env, client_factory):
        c = client_factory()
        rows = await self.prepare(c, "Song One,,Artist A,Single,128,,,", "Song One,,Artist A,Album,100,,,",
                                  "Song Two,Extended Mix,Artist B,Other,65,,9:00,")
        a, b = env.ids["a"], env.ids["b"]
        assert rows[a]["assignment"]["status"] == "AMBIGUOUS" and rows[b]["assignment"]["status"] == "SUGGESTION"
        items = [{"track_id": a, "ref_id": rows[a]["assignment"]["candidates"][0]["ref_id"]},
                 {"track_id": b, "ref_id": rows[b]["assignment"]["candidates"][0]["ref_id"]}]
        r = await c.post(f"{REF}/link/bulk", headers=ORIGIN, json={"items": items, "confirmed": True})
        assert r.json()["confirmed"] == 0 and len(r.json()["skipped"]) == 2
        assert rstore.load_store()["decisions"] == {}

    @pytest.mark.asyncio
    async def test_duplicate_items_in_one_request_count_once(self, env, client_factory):
        c = client_factory()
        rows = await self.prepare(c, "Song One,,Artist A,Rel,128,,,")
        it = self.item(rows, env.ids["a"])
        r = await c.post(f"{REF}/link/bulk", headers=ORIGIN, json={"items": [it, it], "confirmed": True})
        assert r.json()["confirmed"] == 1 and len(r.json()["skipped"]) == 1

    @pytest.mark.asyncio
    async def test_write_failure_changes_nothing(self, env, client_factory, monkeypatch):
        c = client_factory()
        rows = await self.prepare(c, "Song One,,Artist A,Rel,128,,,")
        before = rstore.store_path().read_bytes()

        def boom(*a, **k):
            raise OSError("Platte voll")

        monkeypatch.setattr(rstore, "save_store", boom)
        r = await c.post(f"{REF}/link/bulk", headers=ORIGIN, json={"items": [self.item(rows, env.ids["a"])], "confirmed": True})
        assert r.status_code == 500 and r.json()["error"]["code"] == "REFERENCE_STORE_WRITE_FAILED"
        assert rstore.store_path().read_bytes() == before

    @pytest.mark.asyncio
    async def test_bulk_confirm_leaves_music_files_tmpo_scan_and_cache_untouched(self, env, client_factory):
        c = client_factory()
        rows = await self.prepare(c, "Song One,,Artist A,Rel,128,,,")
        files = snapshot(env.root)
        scan_b, cache_b = bsvc.scan_path().read_bytes(), bsvc.cache_path().read_bytes()
        await c.post(f"{REF}/link/bulk", headers=ORIGIN, json={"items": [self.item(rows, env.ids["a"])], "confirmed": True})
        assert snapshot(env.root) == files
        assert bsvc.scan_path().read_bytes() == scan_b and bsvc.cache_path().read_bytes() == cache_b
        assert not (env.data / "library_repair_journal.jsonl").exists()


async def wait_job(c, job_id, timeout=20):
    for _ in range(int(timeout / 0.05)):
        j = (await c.get(f"/api/v1/jobs/{job_id}")).json()
        if j["status"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            return j
        await asyncio.sleep(0.05)
    raise AssertionError("Job wurde nicht fertig")


def tmpo(root, name):
    return (MP4(root / f"X/{name}.m4a").tags or {}).get("tmpo")


class TestApplyConfirmed:
    """Schreiben bestaetigter Uebereinstimmungen: ueber den bestehenden Executor (echte M4A-Dateien)."""

    @pytest.fixture(autouse=True)
    def real_executor(self, monkeypatch):
        monkeypatch.setattr(doctor_runner, "run_bpm_repair", inproc_runner)

    async def confirm(self, c, env, name, ref_row_csv):
        await do_import(c, csv_text(ref_row_csv))
        row = next(r for r in (await c.get(f"{REF}/tracks")).json()["rows"] if r["track_id"] == env.ids[name])
        ref_id = row["assignment"]["candidates"][0]["ref_id"]
        r = await c.post(f"{REF}/link", headers=ORIGIN, json={"track_id": env.ids[name], "action": "confirm", "ref_id": ref_id})
        assert r.status_code == 200

    async def rows(self, c):
        return {r["track_id"]: r for r in (await c.get(f"{REF}/tracks")).json()["rows"]}

    def body(self, env, *names, confirmed=True, scan_id=None):
        return {"scan_id": scan_id or env.scan["scan_id"], "track_ids": [env.ids[n] for n in names], "confirmed": confirmed}

    @pytest.mark.asyncio
    async def test_confirmed_match_is_written_through_the_real_executor(self, env, client_factory):
        c = client_factory()
        await self.confirm(c, env, "a", "Song One,,Artist A,Rel,128.4,,,")
        row = (await self.rows(c))[env.ids["a"]]
        assert row["reference_apply"] == 128            # der Analyse-Wert, nicht der Referenzwert 128.4
        before_b = snapshot(env.root)[str(env.root / "X/b.m4a")]
        r = await c.post(f"{REF}/apply", headers=ORIGIN, json=self.body(env, "a"))
        assert r.status_code == 200, r.text
        res = r.json()
        assert res["planned"] == 1 and res["skipped"] == [] and res["remaining"] == 0
        job = await wait_job(c, res["job"]["job_id"])
        assert job["status"] == "SUCCEEDED" and job["result"]["success"] == 1
        assert tmpo(env.root, "a") == [128]
        assert tmpo(env.root, "v") == [90]
        assert snapshot(env.root)[str(env.root / "X/b.m4a")] == before_b
        # Herkunft im Journal, Original-Entscheidung des Executors bleibt vollstaendig
        entries = [json.loads(x) for x in rt.journal_path().read_text().splitlines() if x.strip()]
        dec = entries[-1]["after"]["decision"]
        assert dec["source"] == "reference_match" and dec["new_bpm"] == 128 and dec["individually_confirmed"] is True
        assert list((env.data.parent / "bak").rglob("*.bak"))      # Backup vorhanden
        assert env.ids["a"] not in await self.rows(c)             # Track ist nicht mehr offen

    @pytest.mark.asyncio
    async def test_low_confidence_track_with_confirmed_match_is_written(self, env, client_factory):
        bcache.save_cache(bsvc.cache_path(), {
            "X/a.m4a": cache_entry("X/a.m4a", env.root / "X/a.m4a", 128.2, conf=1.0),
            "X/b.m4a": cache_entry("X/b.m4a", env.root / "X/b.m4a", 65.0)})
        c = client_factory()
        await self.confirm(c, env, "a", "Song One,,Artist A,Rel,128,,,")
        row = (await self.rows(c))[env.ids["a"]]
        assert row["existing_state"] == "MISSING" and row["reference_apply"] == 128
        res = (await c.post(f"{REF}/apply", headers=ORIGIN, json=self.body(env, "a"))).json()
        assert (await wait_job(c, res["job"]["job_id"]))["result"]["success"] == 1
        assert tmpo(env.root, "a") == [128]

    @pytest.mark.asyncio
    async def test_half_double_analysis_is_resolved_by_the_confirmed_reference(self, env, client_factory):
        bcache.save_cache(bsvc.cache_path(), {
            "X/a.m4a": cache_entry("X/a.m4a", env.root / "X/a.m4a", 150.1, secondary=74.9),
            "X/b.m4a": cache_entry("X/b.m4a", env.root / "X/b.m4a", 65.0)})
        c = client_factory()
        await self.confirm(c, env, "a", "Song One,,Artist A,Rel,150,,,")
        assert (await self.rows(c))[env.ids["a"]]["reference_apply"] == 150
        res = (await c.post(f"{REF}/apply", headers=ORIGIN, json=self.body(env, "a"))).json()
        assert (await wait_job(c, res["job"]["job_id"]))["result"]["success"] == 1
        assert tmpo(env.root, "a") == [150]            # nicht 75: gewaehlt wird der zur Referenz passende Kandidat

    @pytest.mark.asyncio
    async def test_reference_at_half_tempo_of_the_estimators_is_not_a_match_and_not_written(self, env, client_factory):
        bcache.save_cache(bsvc.cache_path(), {
            "X/a.m4a": cache_entry("X/a.m4a", env.root / "X/a.m4a", 150.1, secondary=74.9),
            "X/b.m4a": cache_entry("X/b.m4a", env.root / "X/b.m4a", 65.0)})
        c = client_factory()
        await self.confirm(c, env, "a", "Song One,,Artist A,Rel,75,,,")
        row = (await self.rows(c))[env.ids["a"]]
        assert row["comparison"]["relation"] == "HALF_DOUBLE" and row["comparison"]["supports_candidate"] == 75
        assert row["reference_apply"] is None
        r = await c.post(f"{REF}/apply", headers=ORIGIN, json=self.body(env, "a"))
        assert r.status_code == 422 and tmpo(env.root, "a") is None

    async def direct_apply(self, c, env, tid, value, source="reference_match"):
        """Wie ein manipulierter Client: Auftrag direkt an den normalen Apply-Endpunkt."""
        r = await c.post("/api/v1/music-intelligence/bpm/apply", headers=ORIGIN, json={
            "scan_id": env.scan["scan_id"], "confirmed": True,
            "items": [{"track_id": tid, "new_bpm": value, "individually_confirmed": True, "source": source}]})
        assert r.status_code == 200, r.text
        return await wait_job(c, r.json()["job_id"])

    @pytest.mark.asyncio
    async def test_small_deviation_writes_the_reference_value_not_the_candidate(self, env, client_factory):
        c = client_factory()
        await self.confirm(c, env, "a", "Song One,,Artist A,Rel,130,,,")          # Analyse 128.0, Abweichung 1,6 %
        row = (await self.rows(c))[env.ids["a"]]
        assert row["comparison"]["relation"] == "SMALL_DEVIATION" and row["reference_apply"] == 130
        res = (await c.post(f"{REF}/apply", headers=ORIGIN, json=self.body(env, "a"))).json()
        assert (await wait_job(c, res["job"]["job_id"]))["result"]["success"] == 1
        assert tmpo(env.root, "a") == [130]
        entries = [json.loads(x) for x in rt.journal_path().read_text().splitlines() if x.strip()]
        assert entries[-1]["after"]["decision"]["source"] == "reference_match"
        assert entries[-1]["after"]["decision"]["analysis"]["candidates"] == [128]

    @pytest.mark.asyncio
    async def test_larger_deviation_is_not_offered_and_not_accepted_from_a_manipulated_client(self, env, client_factory):
        c = client_factory()
        await self.confirm(c, env, "a", "Song One,,Artist A,Rel,140,,,")          # 9 % Abweichung
        row = (await self.rows(c))[env.ids["a"]]
        assert row["comparison"]["relation"] == "OTHER_DEVIATION" and row["reference_apply"] is None
        job = await self.direct_apply(c, env, env.ids["a"], 140)
        assert job["result"]["success"] == 0 and job["result"]["rejected"] and tmpo(env.root, "a") is None

    @pytest.mark.asyncio
    async def test_manipulated_client_cannot_write_without_confirmed_reference(self, env, client_factory):
        c = client_factory()
        await do_import(c, csv_text("Song One,,Artist A,Rel,130,,,"))             # nur UNIQUE, nicht bestaetigt
        job = await self.direct_apply(c, env, env.ids["a"], 130)
        assert job["result"]["success"] == 0 and "Referenz" in job["result"]["rejected"][0]["reason"]
        job = await self.direct_apply(c, env, env.ids["b"], 99)                   # gar keine Referenz
        assert job["result"]["success"] == 0 and tmpo(env.root, "a") is None and tmpo(env.root, "b") is None

    @pytest.mark.asyncio
    async def test_manipulated_client_cannot_choose_a_different_value(self, env, client_factory):
        c = client_factory()
        await self.confirm(c, env, "a", "Song One,,Artist A,Rel,130,,,")
        job = await self.direct_apply(c, env, env.ids["a"], 131)
        assert job["result"]["success"] == 0 and "bestaetigten Referenz (130)" in job["result"]["rejected"][0]["reason"]
        assert tmpo(env.root, "a") is None

    @pytest.mark.asyncio
    async def test_existing_valid_value_is_never_overwritten_by_a_reference(self, env, client_factory):
        bcache.save_cache(bsvc.cache_path(), {
            "X/a.m4a": cache_entry("X/a.m4a", env.root / "X/a.m4a", 128.0),
            "X/v.m4a": cache_entry("X/v.m4a", env.root / "X/v.m4a", 128.0)})
        c = client_factory()
        await do_import(c, csv_text("Song One,,Artist A,Rel,130,,,"))
        store = rstore.load_store()
        ref_id = next(iter(store["entries"]))
        link = await c.post(f"{REF}/link", headers=ORIGIN, json={"track_id": env.ids["v"], "action": "confirm", "ref_id": ref_id})
        assert link.status_code == 200
        job = await self.direct_apply(c, env, env.ids["v"], 130)
        assert job["result"]["success"] == 0 and tmpo(env.root, "v") == [90]

    @pytest.mark.asyncio
    async def test_unconfirmed_match_is_never_written(self, env, client_factory):
        c = client_factory()
        await do_import(c, csv_text("Song One,,Artist A,Rel,128,,,"))
        row = (await self.rows(c))[env.ids["a"]]
        assert row["assignment"]["status"] == "UNIQUE" and row["reference_apply"] is None
        r = await c.post(f"{REF}/apply", headers=ORIGIN, json=self.body(env, "a"))
        assert r.status_code == 422 and r.json()["error"]["code"] == "REFERENCE_APPLY_EMPTY"
        assert tmpo(env.root, "a") is None

    @pytest.mark.asyncio
    async def test_half_double_and_deviation_are_never_written(self, env, client_factory):
        c = client_factory()
        await self.confirm(c, env, "a", "Song One,,Artist A,Rel,64,,,")          # halbes Tempo
        await self.confirm(c, env, "b", "Song Two,,Artist B,Rel,140,,,")         # Abweichung zu 65
        rows = await self.rows(c)
        assert rows[env.ids["a"]]["reference_apply"] is None and rows[env.ids["b"]]["reference_apply"] is None
        r = await c.post(f"{REF}/apply", headers=ORIGIN, json=self.body(env, "a", "b"))
        assert r.status_code == 422 and tmpo(env.root, "a") is None and tmpo(env.root, "b") is None

    @pytest.mark.asyncio
    async def test_client_cannot_add_tracks_that_are_not_eligible(self, env, client_factory):
        c = client_factory()
        await self.confirm(c, env, "a", "Song One,,Artist A,Rel,128,,,")
        body = self.body(env, "a", "b")
        body["track_ids"] += ["gibtsnicht", env.ids["v"]]
        res = (await c.post(f"{REF}/apply", headers=ORIGIN, json=body)).json()
        assert res["planned"] == 1 and len(res["skipped"]) == 3
        await wait_job(c, res["job"]["job_id"])
        assert tmpo(env.root, "b") is None and tmpo(env.root, "v") == [90]

    @pytest.mark.asyncio
    async def test_requires_confirmation_and_current_scan(self, env, client_factory):
        c = client_factory()
        await self.confirm(c, env, "a", "Song One,,Artist A,Rel,128,,,")
        r = await c.post(f"{REF}/apply", headers=ORIGIN, json=self.body(env, "a", confirmed=False))
        assert r.status_code == 422 and r.json()["error"]["code"] == "CONFIRMATION_REQUIRED"
        r = await c.post(f"{REF}/apply", headers=ORIGIN, json=self.body(env, "a", scan_id="alt"))
        assert r.status_code == 409 and r.json()["error"]["code"] == "BPM_SCAN_CHANGED"
        assert tmpo(env.root, "a") is None

    @pytest.mark.asyncio
    async def test_running_repair_gives_409_and_writes_nothing(self, env, client_factory, monkeypatch):
        c = client_factory()
        await self.confirm(c, env, "a", "Song One,,Artist A,Rel,128,,,")
        monkeypatch.setattr(bpm_router, "is_repair_running", lambda: True)
        r = await c.post(f"{REF}/apply", headers=ORIGIN, json=self.body(env, "a"))
        assert r.status_code == 409 and r.json()["error"]["code"] == "REPAIR_ALREADY_RUNNING"
        assert tmpo(env.root, "a") is None

    @pytest.mark.asyncio
    async def test_stale_analysis_is_rejected_by_the_executor_not_written(self, env, client_factory):
        c = client_factory()
        await self.confirm(c, env, "a", "Song One,,Artist A,Rel,128,,,")
        t = MP4(env.root / "X/a.m4a")
        t["\xa9nam"] = ["Geaendert"]            # Datei nach dem Scan veraendert
        t.save()
        res = (await c.post(f"{REF}/apply", headers=ORIGIN, json=self.body(env, "a"))).json()
        job = await wait_job(c, res["job"]["job_id"])
        assert job["result"]["success"] == 0 and job["result"]["rejected"]
        assert tmpo(env.root, "a") is None

    @pytest.mark.asyncio
    async def test_limit_reports_remaining(self, env, client_factory, monkeypatch):
        import services.library_repair.bpm_service as bsv
        monkeypatch.setattr(bsv, "MAX_ITEMS", 1)
        c = client_factory()
        await self.confirm(c, env, "a", "Song One,,Artist A,Rel,128,,,")
        await self.confirm(c, env, "b", "Song Two,,Artist B,Rel,65,,,")
        res = (await c.post(f"{REF}/apply", headers=ORIGIN, json=self.body(env, "a", "b"))).json()
        assert res["planned"] == 1 and res["remaining"] == 1
        await wait_job(c, res["job"]["job_id"])


class TestSourceMarker:
    @pytest.mark.asyncio
    async def test_only_the_reference_marker_is_accepted_on_the_normal_apply_endpoint(self, env, client_factory):
        c = client_factory()
        r = await c.post("/api/v1/music-intelligence/bpm/apply", headers=ORIGIN, json={
            "scan_id": env.scan["scan_id"], "confirmed": True,
            "items": [{"track_id": env.ids["a"], "new_bpm": 128, "source": "irgendwas"}]})
        assert r.status_code == 422


class TestNoSideEffectsOnLibrary:
    @pytest.mark.asyncio
    async def test_complete_flow_leaves_music_files_tmpo_scan_and_cache_untouched(self, env, client_factory):
        c = client_factory()
        before = snapshot(env.root)
        scan_raw, cache_raw = bsvc.scan_path().read_bytes(), bsvc.cache_path().read_bytes()
        preview_before = (await c.get("/api/v1/music-intelligence/bpm/preview")).json()

        text = csv_text("Song One,,Artist A,Rel,128,,,", "Song Two,,Artist B,Rel,130,,,", "Song One,,Artist A,Rel,120,,,")
        await c.post(f"{REF}/import/preview", headers=ORIGIN, json={"content": text})
        await do_import(c, text)
        rows = (await c.get(f"{REF}/tracks")).json()["rows"]
        b = next(r for r in rows if r["track_id"] == env.ids["b"])
        assert b["comparison"]["relation"] == "HALF_DOUBLE"
        await c.post(f"{REF}/link", headers=ORIGIN, json={"track_id": env.ids["b"], "action": "confirm",
                                                          "ref_id": b["assignment"]["candidates"][0]["ref_id"]})

        assert snapshot(env.root) == before
        assert bsvc.scan_path().read_bytes() == scan_raw and bsvc.cache_path().read_bytes() == cache_raw
        # bestehende Vorschau (Analyse, Schreibvorschlag, Schwellen) ist unveraendert
        assert (await c.get("/api/v1/music-intelligence/bpm/preview")).json() == preview_before
        assert not (env.data / "library_repair_journal.jsonl").exists()
        assert not list(env.root.parent.glob(".library_repair_backups*"))
        assert {p.name for p in env.data.iterdir()} == {"bpm_scan.json", "bpm_analysis_cache.json", "bpm_reference.json"}

    @pytest.mark.asyncio
    async def test_reference_value_cannot_reach_the_apply_endpoint(self, env, client_factory):
        c = client_factory()
        text = csv_text("Song One,,Artist A,Rel,170,,,")
        await do_import(c, text)
        # ein Referenzwert ausserhalb der erlaubten Kandidaten wird vom Apply-Pfad weiterhin abgelehnt
        r = await c.post("/api/v1/music-intelligence/bpm/apply", headers=ORIGIN, json={
            "scan_id": env.scan["scan_id"], "confirmed": True,
            "items": [{"track_id": env.ids["a"], "new_bpm": 170}]})
        assert r.status_code in (200, 202)
        job = r.json()
        import asyncio
        for _ in range(400):
            j = (await c.get(f"/api/v1/jobs/{job['job_id']}")).json()
            if j["status"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
                break
            await asyncio.sleep(0.05)
        res = j.get("result") or {}
        assert res.get("success", 0) == 0 and (res.get("rejected") or j["status"] == "FAILED")
        assert (MP4(env.root / "X/a.m4a").tags or {}).get("tmpo") is None
