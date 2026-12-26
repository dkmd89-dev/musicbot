# -*- coding: utf-8 -*-
"""Der gemeinsame Entscheidungsdialog in allen Bereichen.

Die Oberfläche bekommt die Antworten der echten Endpunkte (echte Dateien, echte Prüfungen);
nur Browser und Netz sind durch node und einen Fake-DOM ersetzt. Dazu der Schreibweg über die API.
"""
from __future__ import annotations

import json

import pytest
import pytest_asyncio

from config import Config
from services.access_control import AccessLevel
from tests.genre_analysis_fixtures import HIERARCHY, write_mappings, write_navidrome_db
from tests.test_control_center_mapping_list_pages import _reads, _run, _writes, ok

_CHECKS = "/api/v1/admin/mapping-checks"
_CONSISTENCY = f"{_CHECKS}/consistency"
_DECISION = f"{_CHECKS}/decision"
_PROFILE = f"{_CHECKS}/artist-profile"
_GENRES = "/api/v1/admin/genre-analysis"
_DRIFT = "auto_learned_vs_manual Ellice"
_ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    mapping = write_mappings(
        tmp_path / "mapping", hierarchy={**HIERARCHY, "Contemporary R&B": "Pop"},
        artists={"ellice": {"primary": "Indie Pop", "secondary": ["Contemporary"]}},
        learned={"Ellice": {"primary": "Pop", "secondary": [], "confidence": "LEARNED", "observations": 2}})
    (mapping / "case_preserve.yaml").write_text("case_preserve:\n  sido: SIDO\n", encoding="utf-8")
    (mapping / "artist_overrides.json").write_text(json.dumps({"sido": "Sido"}), encoding="utf-8")
    db = write_navidrome_db(tmp_path / "navidrome.db", [(["Contemporary"], "Ellice", "a"), (["Garage"], "CARY", "b")])
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(Config, "GENRE_MAPPING_DIR", mapping)
    monkeypatch.setenv("NAVIDROME_DB_PATH", str(db))
    return tmp_path


@pytest_asyncio.fixture
async def client(dirs):
    import httpx

    from control_center.app import create_app
    from control_center.dependencies import get_current_access_level, get_current_user_id

    app = create_app()
    app.dependency_overrides[get_current_user_id] = lambda: 42
    app.dependency_overrides[get_current_access_level] = lambda: client.level
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver", headers=_ORIGIN) as client:
        client.level = AccessLevel.ADMIN
        yield client


async def _get(client, path, **params):
    response = await client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _files(dirs):
    return {p.name: p.read_bytes() for p in (dirs / "mapping").iterdir() if p.is_file() and p.suffix != ".lock"}


async def _finding(client, check, key):
    return next(f for f in (await _get(client, _CONSISTENCY))["findings"] if (f["check"], f["key"]) == (check, key))


async def _post(client, finding, option, reason="", **overrides):
    body = {"check": finding["check"], "key": finding["key"], "option_id": option, "reason": reason,
            "etag": finding["decision_dialog"]["etag"], **overrides}
    return await client.post(_DECISION, json=body)


# ── API ──────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_every_open_finding_in_every_area_carries_the_contract(client, dirs):
    (dirs / "mapping" / "special_channel.yaml").write_text("a: [", encoding="utf-8")
    yaml_data, json_data = await _get(client, f"{_CHECKS}/yaml"), await _get(client, f"{_CHECKS}/json")
    dialogs = [f["decision_dialog"] for f in (await _get(client, _CONSISTENCY))["findings"] + yaml_data["findings"] + json_data["findings"]]
    dialogs += [r["decision_dialog"] for r in yaml_data["results"] if not r["ok"]]
    dialogs += [f["decision_dialog"] for f in (await _get(client, _PROFILE, artist="Ellice"))["findings"]]
    dialogs += [r["decision_dialog"] for r in (await _get(client, _GENRES))["rows"] if r["open"]]
    assert len(dialogs) > 8
    for dialog in dialogs:
        assert {"recommended_option_id", "confidence", "is_fallback", "reason", "rule_trace", "options", "etag"} <= set(dialog)
        assert dialog["is_fallback"] == (dialog["confidence"] == "fallback") and dialog["rule_trace"]
        assert [o["id"] for o in dialog["options"]].count(dialog["recommended_option_id"]) == 1
        for option in dialog["options"]:
            assert {"id", "label", "kind", "badge", "effect", "diff", "requires_reason", "destructive"} <= set(option)
            assert option["requires_reason"] or not (option["destructive"] or option["kind"] == "ignore")
            if option["run"]["via"] == "link":
                assert option["run"]["link"].startswith("/")
    assert {f["filename"].rsplit(".")[-1] for f in yaml_data["findings"]} == {"yaml"}
    assert {f["filename"].rsplit(".")[-1] for f in json_data["findings"]} == {"json"}


@pytest.mark.asyncio
async def test_whitelisting_is_audited_and_changes_no_mapping(client, dirs):
    before = _files(dirs)
    response = await _post(client, await _finding(client, *_DRIFT.split(" ")), "keep")
    assert response.status_code == 200 and response.json()["changed"] and not response.json()["restart_required"]
    assert _files(dirs) == before
    assert (await _finding(client, *_DRIFT.split(" ")))["state"] == "manual_priority"
    [entry] = (await _get(client, "/api/v1/admin/mapping-audit"))["entries"]
    assert (entry["area"], entry["action"], entry["subject"], entry["user_id"]) == ("mapping-checks", "confirmed", "Ellice", 42)


@pytest.mark.asyncio
async def test_deleting_through_the_dialog_is_backed_up_and_audited(client, dirs):
    before = _files(dirs)
    response = await _post(client, await _finding(client, *_DRIFT.split(" ")), "delete_auto", "falsch gelernt")
    assert response.status_code == 200 and response.json()["restart_required"]
    after = _files(dirs)
    assert {name for name in before if before[name] != after[name]} == {"auto_learned_genre.json"}
    assert (dirs / "mapping" / "backups" / response.json()["backup"]).read_bytes() == before["auto_learned_genre.json"]
    [entry] = (await _get(client, "/api/v1/admin/mapping-audit"))["entries"]
    assert (entry["area"], entry["action"], entry["reason"]) == ("learn-genre", "removed", "falsch gelernt")


@pytest.mark.asyncio
@pytest.mark.parametrize("option,overrides,headers,level,status,code", [
    ("delete_auto", {}, {}, AccessLevel.ADMIN, 422, "MAPPING_REASON_REQUIRED"),
    ("delete_auto", {"etag": "0" * 64, "reason": "x"}, {}, AccessLevel.ADMIN, 409, "DECISION_CONFLICT"),
    ("edit_manual", {}, {}, AccessLevel.ADMIN, 400, "DECISION_INVALID"),
    ("keep", {}, {"Origin": "http://fremd.example"}, AccessLevel.ADMIN, 403, None),
    ("keep", {}, {}, AccessLevel.MODERATOR, 403, None),
])
async def test_the_api_rejects_unsafe_decisions(client, dirs, option, overrides, headers, level, status, code):
    finding, before = await _finding(client, *_DRIFT.split(" ")), _files(dirs)
    client.level = level
    body = {"check": finding["check"], "key": finding["key"], "option_id": option, "reason": "", "etag": finding["decision_dialog"]["etag"], **overrides}
    response = await client.post(_DECISION, json=body, headers=headers)
    assert response.status_code == status, response.text
    assert code is None or response.json()["error"]["code"] == code
    assert _files(dirs) == before and not (dirs / "data" / "consistency_whitelist.json").exists()


@pytest.mark.asyncio
async def test_the_older_endpoints_do_not_bypass_the_reason(client, dirs):
    body = {"check": "artist_genre_reference", "key": "ellice:unbekannt:Contemporary"}
    assert (await client.post(f"{_CONSISTENCY}/confirm", json=body)).status_code == 422
    assert (await client.post(f"{_CONSISTENCY}/confirm", json={**body, "reason": "gewollt"})).status_code == 200
    ignore = {"check": "genre_analysis_unmapped", "key": "garage", "reason": "ignored"}
    assert (await client.post(f"{_GENRES}/decision", json=ignore)).status_code == 422
    assert (await client.post(f"{_GENRES}/decision", json={**ignore, "note": "Fehl-Tag"})).status_code == 200


# ── Oberfläche ───────────────────────────────────────────────────────────


def _choose(option):
    return f'await els["list-panel-body"].fire("change", {{ name: "decision-option", value: "{option}", dataset: {{}} }});'


_SHOWN = 'toasts.push("DIFF " + els["decision-diff"].innerHTML, "SAVE " + els["list-panel-save-label"].textContent, "HREF " + (window.location.href || ""), "ERR " + els["decision-reason-error"].textContent);'
_CLICK = 'await els["list-panel-body"].fire("click", target({ artistAction: "decide", index: "0" }));'


def _note(out, kind):
    return [t[len(kind) + 1:] for t in out["toasts"] if t.startswith(kind + " ")][-1]


async def _areas(client):
    """Bereich → (Skripte, Inhaltselement, Antworten, Öffnen, Zusatz)."""
    consistency = ok(await _get(client, _CONSISTENCY))
    learn = "/api/v1/admin/mapping-checks/learn-genre"
    overrides = "/api/v1/admin/artist-mapping/overrides"
    genres = "/api/v1/library/artists/genre-mappings"
    act = lambda key, action="decide": f'await act("{action}", "{key}");'  # noqa: E731
    checks, auto = "mapping-checks-content", "auto-learn-content"
    shared = {f"GET {_CONSISTENCY}": consistency}
    return {
        "yaml": (["mapping_checks.js"], checks, {f"GET {_CHECKS}/yaml": ok(await _get(client, f"{_CHECKS}/yaml"))},
                 act("artist_genre_reference ellice:unbekannt:Contemporary"), {"tab": "yaml"}),
        "json": (["mapping_checks.js"], checks, {f"GET {_CHECKS}/json": ok(await _get(client, f"{_CHECKS}/json"))}, act(_DRIFT), {"tab": "json"}),
        "consistency": (["mapping_checks.js"], checks, shared, act(_DRIFT), {}),
        "genres": (["genre_solutions.js", "genre_analysis.js"], checks, {f"GET {_GENRES}": ok(await _get(client, _GENRES))},
                   act("Garage", "decision"), {"tab": "genres"}),
        "auto-learn": (["auto_learn_genre.js"], auto, {**shared, f"GET {learn}": ok(await _get(client, learn))}, act("Ellice"), {}),
        "overview": (["auto_learn_overview.js"], auto, {**shared, f"GET {learn}": ok(await _get(client, learn, include_confirmed="true"))}, act("Ellice"), {}),
        "identity": (["artist_mapping_common.js", "artist_overrides.js"], "artist-mapping-content",
                     {**shared, f"GET {overrides}": ok(await _get(client, overrides))}, act("sido"), {}),
        "artist-genres": (["artist_genres.js"], "artist-genres-content", {**shared, f"GET {genres}": ok(await _get(client, genres))}, act("ellice"), {}),
        "artist-detail": (["artist_detail.js"], auto, {f"GET {_PROFILE}": ok(await _get(client, _PROFILE, artist="Ellice"))}, _CLICK, {"search": "?artist=Ellice"}),
    }


def _show(area, steps="", responses=None):
    scripts, content, base, opening, extra = area
    return _run(["decision_dialog.js", *scripts], content, {**base, **(responses or {})}, opening + steps, **extra)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["yaml", "json", "consistency", "genres", "auto-learn", "overview", "identity", "artist-genres", "artist-detail"])
async def test_the_same_dialog_opens_in_every_area_with_the_recommendation_selected(client, name):
    out = _show((await _areas(client))[name], _SHOWN)
    panel = out["panel"]
    assert "★ Empfohlene Option" in panel and "Geprüft wurde" in panel and "Stand (ETag)" in panel
    assert panel.count(" checked") == 1
    chosen = next(part for part in panel.split("<label")[1:] if " checked" in part)
    assert "★ Empfohlen</span>" in chosen
    assert _note(out, "SAVE") == "Empfohlene Option übernehmen" and "Vorher" in _note(out, "DIFF")
    assert not _writes(out)  # Öffnen und Vorauswahl führen nichts aus


@pytest.mark.asyncio
async def test_choosing_an_option_updates_diff_and_enforces_the_reason(client):
    area = (await _areas(client))["consistency"]
    out = _show(area, _choose("delete_auto") + "await save();" + _SHOWN)
    assert "Datensatz entfernt" in _note(out, "DIFF") and _note(out, "SAVE") == "Ausgewählte Option ausführen"
    assert "verlangt eine Begründung" in _note(out, "ERR") and "decision-reason" in out["focused"] and not _writes(out)
    out = _show(area, _choose("delete_auto") + 'set("decision-reason", "falsch gelernt"); await save();',
                {f"POST {_DECISION}": ok({"changed": True, "message": "Gelöscht, Backup x.", "restart_required": True})})
    finding = await _finding(client, *_DRIFT.split(" "))
    assert _writes(out) == [{"call": f"POST {_DECISION}", "body": {
        "check": finding["check"], "key": "Ellice", "option_id": "delete_auto", "reason": "falsch gelernt", "etag": finding["decision_dialog"]["etag"]}}]
    assert _reads(out, _CONSISTENCY) == 2 and any("Bot-Neustart" in t for t in out["toasts"])


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["consistency", "artist-detail", "yaml", "auto-learn"])
async def test_a_conflict_reloads_and_needs_a_new_confirmation(client, name):
    conflict = {"status": 409, "body": {"error": {"code": "DECISION_CONFLICT", "message": "geändert"}}}
    out = _show((await _areas(client))[name], "await save();" if name != "yaml" else _choose("defer") + "await save();", {f"POST {_DECISION}": conflict})
    assert len(_writes(out)) == 1 and "bitte prüfen und erneut bestätigen" in out["panel"]
    assert any("Änderungskonflikt" in t for t in out["toasts"]) and not any("Entscheidung gespeichert" in t for t in out["toasts"])


@pytest.mark.asyncio
async def test_a_failed_decision_is_not_reported_as_success(client):
    out = _show((await _areas(client))["consistency"], "await save();")
    assert any("Entscheidung nicht ausgeführt" in t for t in out["toasts"]) and not any("gespeichert" in t for t in out["toasts"])


@pytest.mark.asyncio
async def test_genre_decisions_keep_their_endpoint_and_send_note_and_etag(client):
    row = next(r for r in (await _get(client, _GENRES))["rows"] if r["genre"] == "Garage")
    out = _show((await _areas(client))["genres"], _choose("ignore") + 'set("decision-reason", "Fehl-Tag"); await save();',
                {f"POST {_GENRES}/decision": ok({"changed": True})})
    assert _writes(out) == [{"call": f"POST {_GENRES}/decision", "body": {
        "check": row["check"], "key": "garage", "reason": "ignored", "note": "Fehl-Tag", "etag": row["decision_dialog"]["etag"]}}]


@pytest.mark.asyncio
async def test_a_similar_genre_goes_through_the_existing_preview(client):
    area = (await _areas(client))["genres"]
    aliases = "/api/v1/admin/mappings/genre-aliases"
    steps = 'await act("decision", "Contemporary");' + _choose("alias:Contemporary R&B") + "await save();"
    out = _show(area, steps, {f"POST {aliases}/preview": ok({"etag": "a1", "warnings": []}), f"PUT {aliases}": ok({"written": True, "new_etag": "a2"})})
    assert [(c["call"], c["body"]) for c in _writes(out)] == [
        (f"POST {aliases}/preview?key=Contemporary", {"canonical": "Contemporary R&B"}),
        (f"PUT {aliases}?key=Contemporary", {"canonical": "Contemporary R&B", "etag": "a1", "reason": ""})]


@pytest.mark.asyncio
async def test_editing_leads_to_the_existing_editor_and_links(client):
    areas = await _areas(client)
    out = _show(areas["artist-detail"], _choose("edit_manual") + "await save();")
    assert 'id="artist-primary"' in out["panel"] and 'value="Indie Pop"' in out["panel"] and not _writes(out)
    out = _show(areas["identity"], "await save();" + _SHOWN)
    assert _note(out, "HREF") == "/artist-identity/case-preserve?q=sido" and not _writes(out)


@pytest.mark.asyncio
async def test_the_dialog_escapes_file_contents(client, dirs):
    path = dirs / "mapping" / "artist_genre.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("Contemporary", "<img src=x>"), encoding="utf-8")
    data = ok(await _get(client, f"{_CHECKS}/yaml"))
    out = _run(["decision_dialog.js", "mapping_checks.js"], "mapping-checks-content", {f"GET {_CHECKS}/yaml": data},
               'await act("decide", "artist_genre_reference ellice:unbekannt:<img src=x>");' + _SHOWN, tab="yaml")
    assert "&lt;img src=x&gt;" in out["panel"] and "<img" not in out["panel"] and "<img" not in _note(out, "DIFF")


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/mapping-checks?tab=yaml", "/mapping-checks?tab=json", "/mapping-checks?tab=consistency", "/mapping-checks?tab=genres",
                                  "/auto-learn/learn-genre", "/auto-learn/overview", "/auto-learn/featured-artists",
                                  "/artist-identity/case-preserve", "/artist-genres"])
async def test_every_page_loads_the_dialog_after_its_panel(client, path):
    html = (await client.get(path)).text
    assert html.index("mapping_list.js") < html.index("decision_dialog.js") and html.count("decision_dialog.js") == 1
    assert 'id="list-panel-back"' in html and 'id="mapping-restart-banner"' in html
