# tests/test_control_center_music_intelligence.py
# -*- coding: utf-8 -*-
"""/api/v1/music-intelligence und die zugehörigen Seiten (Navidrome gemockt)."""

from __future__ import annotations

from datetime import datetime

import httpx
import pytest
import pytest_asyncio

from config import Config
from services.clients.navidrome_api import NavidromeAPI
from services.clients.audiomuse_client import AudioMuseError, SimilarHit, TextSearchOff, TrackNotAnalyzed
from services.music_intelligence import audio_similarity
from services.music_intelligence import catalog as cat

_SAME_ORIGIN = {"Origin": "http://testserver"}
_BASE = "/api/v1/music-intelligence"

_SONGS = [
    {"id": "1", "title": "Schnell", "artist": "A", "bpm": 140, "genres": [{"name": "Deutschrap"}]},
    {"id": "2", "title": "Langsam", "artist": "B", "bpm": 80, "genres": [{"name": "Pop"}]},
]


def _use_audio(monkeypatch, client):
    source = audio_similarity.AudioSource(client)
    monkeypatch.setattr("control_center.routers.music_intelligence.get_source", lambda: source)


@pytest.fixture(autouse=True)
def _setup(monkeypatch, tmp_path):
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: True))
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(Config, "PLAY_HISTORY_FILE", tmp_path / "histories")
    calls = []

    def _fake(self, endpoint, params=None):
        calls.append((endpoint, params))
        if endpoint == "search3":
            return {"subsonic-response": {"status": "ok", "searchResult3": {"song": _SONGS}}}
        return {"subsonic-response": {"status": "ok", "playlist": {"id": "p1"}}}

    monkeypatch.setattr(NavidromeAPI, "make_request", _fake)
    # Auch mit eingerichtetem AudioMuse in der .env geht von hier keine Anfrage hinaus.
    _use_audio(monkeypatch, None)
    cat.clear_cache()
    yield calls
    cat.clear_cache()


@pytest_asyncio.fixture
async def client():
    from control_center.app import create_app

    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


@pytest.mark.asyncio
async def test_options_and_preview(client):
    options = (await client.get(f"{_BASE}/playlists/options")).json()
    assert options["total_tracks"] == 2 and not options["history_available"]
    assert {g["name"] for g in options["genres"]} == {"Deutschrap", "Pop"}

    preview = await client.post(f"{_BASE}/playlists/preview", json={"bpm_min": 100}, headers=_SAME_ORIGIN)
    assert [t["id"] for t in preview.json()["tracks"]] == ["1"]


@pytest.mark.asyncio
async def test_save_creates_playlist(client, _setup):
    res = await client.post(f"{_BASE}/playlists/save", json={"track_ids": ["2"], "name": "Mix"}, headers=_SAME_ORIGIN)
    assert res.json() == {"success": True, "playlist_id": "p1", "song_count": 1}
    assert ("createPlaylist", {"songId": ["2"], "name": "Mix"}) in _setup


@pytest.mark.asyncio
async def test_write_requires_same_origin_and_known_ids(client, _setup):
    body = {"track_ids": ["2"], "name": "Mix"}
    assert (await client.post(f"{_BASE}/playlists/save", json=body)).status_code == 403
    bad = {"track_ids": ["999"], "name": "Mix"}
    assert (await client.post(f"{_BASE}/playlists/save", json=bad, headers=_SAME_ORIGIN)).status_code == 422
    assert not [c for c in _setup if c[0] == "createPlaylist"]


@pytest.mark.asyncio
async def test_invalid_rules_are_rejected(client):
    for body in ({"limit": 500}, {"sort": "kaputt"}, {"unbekannt": 1}):
        res = await client.post(f"{_BASE}/playlists/preview", json=body, headers=_SAME_ORIGIN)
        assert res.status_code == 422, body


@pytest.mark.asyncio
async def test_navidrome_failure_is_502(client, monkeypatch):
    def _down(self, endpoint, params=None):
        raise RuntimeError("down")

    monkeypatch.setattr(NavidromeAPI, "make_request", _down)
    assert (await client.get(f"{_BASE}/playlists/options")).status_code == 502


@pytest.mark.asyncio
async def test_endpoints_require_login(client, monkeypatch):
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: False))
    assert (await client.get(f"{_BASE}/playlists/options")).status_code == 401


@pytest.mark.asyncio
async def test_smart_playlists_page(client):
    page = await client.get("/smart-playlists", follow_redirects=True)
    assert page.status_code == 200 and 'href="/discover?tab=smart-playlists"' in page.text
    assert "/static/pages/smart_playlists.js" in page.text and 'id="sp-form"' in page.text
    js = (await client.get("/static/pages/smart_playlists.js")).text
    assert f"{_BASE}/playlists/preview" in js and "ccConfirm" in js


@pytest.mark.asyncio
async def test_discovery_and_similar_artists(client):
    data = (await client.get(f"{_BASE}/discovery")).json()
    assert data["artists"] == ["A", "B"] and not data["history_available"]
    assert (await client.get(f"{_BASE}/similar-artists?artist=A")).json()["artist"] == "A"
    assert (await client.get(f"{_BASE}/similar-artists?artist=Z")).status_code == 404


@pytest.mark.asyncio
async def test_new_fields_are_additive(client, monkeypatch, tmp_path):
    """`long_unplayed` und `genre_distribution` kommen hinzu, alle bisherigen Felder bleiben."""
    monkeypatch.setattr(Config, "GENRE_MAPPING_DIR", tmp_path)
    history = [(datetime(2026, 1, 1), {"artist": "A", "title": "Schnell"})] * 6 \
        + [(datetime(2026, 6, 1), {"artist": "B", "title": "Langsam"})]
    monkeypatch.setattr(cat, "load_user_history", lambda username: history)
    data = (await client.get(f"{_BASE}/discovery")).json()
    assert {"history_available", "favorites", "new_artists", "rediscover", "artists"} <= set(data)
    assert data["long_unplayed"] == [{"kind": "track", "name": "Schnell", "artist": "A", "cover_id": "1",
                                      "bpm": 140, "plays": 6, "last_played": "2026-01-01"}]
    profile = (await client.get(f"{_BASE}/artist-profile?artist=A")).json()
    assert profile["genre_distribution"] == [{"name": "Deutschrap", "count": 1}]


@pytest.mark.asyncio
async def test_period_changes_the_data_and_is_validated(client, monkeypatch):
    songs = [{"id": f"{a}{i}", "title": f"{a}{i}", "artist": a, "genres": [{"name": g}]}
             for a, g in (("A", "Rap"), ("B", "Pop")) for i in range(2)]
    monkeypatch.setattr(cat, "fetch_tracks", lambda api: [cat._to_track(s) for s in songs])
    history = [(datetime(2026, 5, 10), {"artist": "B", "title": "B0"})] * 3 + [(datetime(2026, 6, 1), {"artist": "A", "title": "A0"})]
    monkeypatch.setattr(cat, "load_user_history", lambda username: history)
    cat.clear_cache()
    week, month = [(await client.get(f"{_BASE}/discovery?days={d}")).json() for d in (7, 30)]
    assert week["period"] == {"days": 7, "start": "2026-05-25", "end": "2026-06-01", "plays": 1}
    assert month["period"]["plays"] == 4
    assert [t["title"] for t in week["for_you"]] == ["A1"]
    assert {t["title"] for t in month["for_you"]} == {"A1", "B1"}
    assert week["for_you"][0]["reasons"] == ["A: 1 Play in den letzten 7 Tagen", "1 Genre, das du gerade hörst: Rap",
                                             "Noch nie abgespielt"]
    assert week["unheard_total"] == 2
    for bad in ("12", "0", "-7", "x"):
        assert (await client.get(f"{_BASE}/discovery?days={bad}")).status_code == 422, bad


@pytest.mark.asyncio
async def test_hearts_count_only_for_the_configured_account(client, monkeypatch):
    songs = [{"id": "1", "title": "Eins", "artist": "A"}, {"id": "2", "title": "Zwei", "artist": "A", "starred": "2026-01-01T00:00:00Z"}]
    monkeypatch.setattr(cat, "fetch_tracks", lambda api: [cat._to_track(s) for s in songs])
    monkeypatch.setattr(cat, "load_user_history", lambda username: [(datetime(2026, 6, 1), {"artist": "A", "title": "Eins"})])
    for own in (True, False):
        cat.clear_cache()
        monkeypatch.setattr(cat, "is_configured_account", lambda username: own)
        reasons = (await client.get(f"{_BASE}/discovery")).json()["for_you"][0]["reasons"]
        assert ("Von dir mit Herz markiert" in reasons) is own


@pytest.mark.asyncio
async def test_artist_covers_maps_names_to_ids(client, monkeypatch):
    songs = [{"id": "1", "title": "T", "artist": "Aa", "artists": [{"id": "ar1", "name": "Aa"}, {"name": "Ohne"}]}]
    monkeypatch.setattr(cat, "fetch_tracks", lambda api: [cat._to_track(s) for s in songs])
    cat.clear_cache()
    assert (await client.get(f"{_BASE}/artist-covers")).json() == {"artists": {"aa": "ar1"}}


@pytest.mark.asyncio
async def test_discovery_page(client):
    page = await client.get("/discovery", follow_redirects=True)
    assert page.status_code == 200 and 'href="/discover?tab=recommendations"' in page.text
    assert "/static/pages/discovery.js" in page.text and 'id="dc-new"' in page.text
    assert f"{_BASE}/discovery" in (await client.get("/static/pages/discover.js")).text
    assert f"{_BASE}/similar-artists" in (await client.get("/static/pages/discovery.js")).text


@pytest.mark.asyncio
async def test_artist_profile_and_library_summary(client, monkeypatch, tmp_path):
    monkeypatch.setattr(Config, "GENRE_MAPPING_DIR", tmp_path)
    assert (await client.get(f"{_BASE}/artist-profile?artist=A")).json()["own_tracks"] == 1
    assert (await client.get(f"{_BASE}/artist-profile?artist=Z")).status_code == 404
    assert (await client.get(f"{_BASE}/library-summary")).json()["tracks"] == 2


@pytest.mark.asyncio
async def test_artist_intelligence_card_is_not_inside_the_editor(client):
    """Die Karte muss im Seiteninhalt liegen, nicht im Offcanvas des Editors."""
    html = (await client.get("/library/A")).text
    assert html.index('id="artist-content"') < html.index('id="artist-intelligence"') < html.index('id="md-editor"')


@pytest.mark.asyncio
async def test_pages_follow_ui_standard(client):
    """Keine select-multiple-Felder, Schlagworte nicht als Badges."""
    html = (await client.get("/discover")).text
    assert " multiple" not in html and 'id="sp-presets"' in html and 'data-bs-target="#sp-more"' in html
    for name in ("smart_playlists", "discovery", "statistics_recap", "discover", "artist_intelligence", "overview_library"):
        js = (await client.get(f"/static/pages/{name}.js")).text
        assert 'class="badge' not in js and "confirm(" not in js.replace("ccConfirm(", ""), name


@pytest.mark.asyncio
async def test_discovery_states_follow_ui_standard(client):
    """Jeder Datenbereich hat Laden/Leer/Fehler/403, Retry nur bei 5xx/Netzwerk."""
    js = (await client.get("/static/pages/discovery.js")).text
    assert '"dc-new", "dc-rediscover", "dc-long"' in js
    assert "btn-primary" in js
    # Die Fehleranzeige liegt im Rahmen; alle drei Bereiche nutzen sie.
    shared = (await client.get("/static/pages/discover.js")).text
    assert "ccState.denied(" in shared and "card-status-start bg-danger" in shared
    assert "err.status >= 500" in shared
    for name in ("discovery", "smart_playlists", "artist_intelligence"):
        assert "_dsError(" in (await client.get(f"/static/pages/{name}.js")).text, name


@pytest.mark.asyncio
async def test_recap_is_a_sub_tab_of_statistics(client):
    """Rückblick liegt in einem eigenen Reiter und lädt erst beim Öffnen."""
    html = (await client.get("/statistics")).text
    assert 'id="stats-tabs"' in html and 'href="#stats-tab-recap"' in html
    overview, recap = html.index('id="stats-tab-overview"'), html.index('id="stats-tab-recap"')
    assert overview < html.index('id="kpi-header"') < recap < html.index('id="recap-tabs"')
    js = (await client.get("/static/pages/statistics_recap.js")).text
    assert '"shown.bs.tab", _recapLoad, { once: true }' in js and "ccState.denied(" in js
    # Bestenliste mit Reitern; eine überholte Antwort darf die Anzeige nicht überschreiben.
    assert "card-header-tabs" in js and "if (request !== _recapState.request) return;" in js
    for pane in ("recap-summary", "recap-profile", "recap-trends"):
        assert f'href="#{pane}"' in html and f'id="{pane}"' in html
    # Tageszeiten sind nicht nach Größe sortiert: Balken am größten Wert skalieren.
    widgets = (await client.get("/static/pages/statistics_widgets.js")).text
    details = (await client.get("/static/pages/statistics_recap_details.js")).text
    assert "Math.max(0, ...items.map((i) => i.count))" in widgets
    assert 'type: "bars", title: "Plays je Tempobereich in BPM"' in details


# --- Merkliste, Verlauf und Tagesvorschlag ------------------------------------------

@pytest.fixture
def taste(monkeypatch):
    """A lief oft, drei weitere Titel von A sind Vorschläge."""
    songs = [{"id": f"a{i}", "title": f"A{i}", "artist": "A", "genres": [{"name": "Rap"}]} for i in range(4)]
    monkeypatch.setattr(cat, "fetch_tracks", lambda api: [cat._to_track(s) for s in songs])
    history = [(datetime(2026, 6, 1), {"artist": "A", "title": "A0"})] * 3
    monkeypatch.setattr(cat, "load_user_history", lambda username: history)
    cat.clear_cache()
    return history


@pytest.fixture
def mixed(taste, monkeypatch):
    """Wie `taste`, aber jeder Titel von einem anderen Künstler."""
    songs = [{"id": f"a{i}", "title": f"A{i}", "artist": "ABCD"[i], "genres": [{"name": "Rap"}]} for i in range(4)]
    monkeypatch.setattr(cat, "fetch_tracks", lambda api: [cat._to_track(s) for s in songs])
    cat.clear_cache()


async def _put(client, content_type, content_id, status, headers=_SAME_ORIGIN):
    body = {"content_type": content_type, "content_id": content_id, "status": status}
    return await client.put(f"{_BASE}/discovery/state", json=body, headers=headers)


def _suggested(data):
    return {t["id"] for t in data["for_you"] + data["unheard"]}


@pytest.mark.asyncio
async def test_not_interested_removes_the_track_and_can_be_undone(client, taste):
    before = (await client.get(f"{_BASE}/discovery")).json()
    chosen = before["daily"]["id"]
    assert before["states"] == {} and before["state_available"] and chosen in _suggested(before)
    res = (await _put(client, "track", chosen, "not_interested")).json()
    assert res["keys"] == [f"track:{chosen}"] and res["state"]["status"] == "not_interested"
    after = (await client.get(f"{_BASE}/discovery")).json()
    assert chosen not in _suggested(after) and after["daily"]["id"] != chosen
    assert (await _put(client, "track", chosen, None)).json()["state"] is None
    assert chosen in _suggested((await client.get(f"{_BASE}/discovery")).json())


@pytest.mark.asyncio
async def test_later_and_discovered_stay_in_the_suggestions(client, taste):
    before = _suggested((await client.get(f"{_BASE}/discovery")).json())
    await _put(client, "track", "a1", "later")
    await _put(client, "artist", "a", "discovered")
    data = (await client.get(f"{_BASE}/discovery?days=7")).json()
    assert _suggested(data) == before
    assert {k: v["status"] for k, v in data["states"].items()} == {"track:a1": "later", "artist:a": "discovered"}


@pytest.mark.asyncio
async def test_daily_suggestion_is_the_same_for_every_period(client, taste):
    picks = {(await client.get(f"{_BASE}/discovery?days={d}")).json()["daily"]["id"] for d in (30, 7, 90, 30)}
    assert len(picks) == 1


@pytest.mark.asyncio
async def test_marks_and_history_are_listed_and_the_play_history_stays_untouched(client, taste):
    plays = list(taste)
    shown = {"event_type": "shown", "items": [{"content_type": "track", "content_id": i} for i in ("a1", "a2", "fehlt")]}
    events = f"{_BASE}/discovery/events"
    assert [(await client.post(events, json=shown, headers=_SAME_ORIGIN)).json()["recorded"] for _ in range(2)] == [2, 0]
    await client.post(events, json={"event_type": "viewed", "items": shown["items"][:1]}, headers=_SAME_ORIGIN)
    await _put(client, "track", "a1", "later")
    data = (await client.get(f"{_BASE}/discovery/state")).json()
    assert [(i["name"], i["status"], i["content_id"]) for i in data["items"]] == [("A1", "later", "a1")]
    assert [(e["event_type"], e["name"]) for e in data["events"]] == [("later", "A1"), ("viewed", "A1")]
    assert data["shown_total"] == 2 and taste == plays


@pytest.mark.asyncio
async def test_saved_playlist_marks_the_recommended_track(client, taste, _setup):
    shown = {"event_type": "shown", "items": [{"content_type": "track", "content_id": "a1"}]}
    await client.post(f"{_BASE}/discovery/events", json=shown, headers=_SAME_ORIGIN)
    res = await client.post(f"{_BASE}/playlists/save", json={"track_ids": ["a1", "a2"], "name": "Mix"}, headers=_SAME_ORIGIN)
    assert res.json()["song_count"] == 2
    states = (await client.get(f"{_BASE}/discovery")).json()["states"]
    assert {k: v["status"] for k, v in states.items()} == {"track:a1": "in_playlist"}


@pytest.mark.asyncio
async def test_state_belongs_to_the_logged_in_user_only(client, taste):
    from control_center.dependencies import get_current_user_id

    app = client._transport.app
    app.dependency_overrides[get_current_user_id] = lambda: 1
    await _put(client, "track", "a1", "later")
    app.dependency_overrides[get_current_user_id] = lambda: 2
    assert (await client.get(f"{_BASE}/discovery/state")).json()["items"] == []
    assert (await client.get(f"{_BASE}/discovery")).json()["states"] == {}


@pytest.mark.asyncio
async def test_state_input_is_validated(client, taste, monkeypatch):
    assert (await _put(client, "track", "a1", "later", headers={})).status_code == 403
    assert (await _put(client, "track", "fehlt", "later")).status_code == 404
    for bad in (("album", "a1", "later"), ("track", "a1", "in_playlist"), ("track", "a1", "x"), ("track", "", "later")):
        assert (await _put(client, *bad)).status_code == 422, bad
    extra = {"content_type": "track", "content_id": "a1", "status": "later", "user_id": 5}
    assert (await client.put(f"{_BASE}/discovery/state", json=extra, headers=_SAME_ORIGIN)).status_code == 422
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: False))
    assert (await _put(client, "track", "a1", "later")).status_code == 401


@pytest.mark.asyncio
async def test_damaged_state_file_does_not_break_the_page(client, taste):
    await _put(client, "track", "a1", "later")
    path, = (Config.DATA_DIR / "discovery_state").glob("*.json")
    path.write_text("{kaputt", encoding="utf-8")
    data = (await client.get(f"{_BASE}/discovery")).json()
    assert data["state_available"] is False and data["daily"] and data["for_you"]
    assert path.read_text(encoding="utf-8") == "{kaputt"
    await _put(client, "track", "a2", "later")
    assert [p.read_text(encoding="utf-8") for p in path.parent.glob("*.corrupt-*")] == ["{kaputt"]


# --- Phase 4: ähnliche Tracks und mehrere Artists ------------------------------------

@pytest.mark.asyncio
async def test_similar_tracks_endpoint(client, taste):
    body = (await client.get(f"{_BASE}/similar-tracks?track=a0")).json()
    assert body["track"]["id"] == "a0" and body["track"]["plays"] == 3
    assert len(body["tracks"]) == 2 and all(t["shared_genres"] == 1 and t["reasons"] for t in body["tracks"])
    assert {"album", "duration", "starred"} <= body["track"].keys()
    await _put(client, "track", "a1", "not_interested")
    assert {t["id"] for t in (await client.get(f"{_BASE}/similar-tracks?track=a0")).json()["tracks"]} == {"a2", "a3"}
    missing = await client.get(f"{_BASE}/similar-tracks?track=fehlt")
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "TRACK_NOT_FOUND")
    assert (await client.get(f"{_BASE}/similar-tracks")).status_code == 422
    assert (await client.get(f"{_BASE}/similar-tracks?track=a0&limit=99")).status_code == 422


class _FakeAudio:
    """Liefert die Titel in der angegebenen Folge, dazu einen unbekannten."""

    def __init__(self, ids=(), error=None):
        self.ids, self.error, self.calls = ids, error, []

    def _answer(self, name, track_id, n):
        self.calls.append((name, track_id, n))
        if self.error:
            raise self.error
        hits = [SimilarHit(i, "Fremder Text", "Fremd", "", 0.1 * n) for n, i in enumerate(self.ids, 1)]
        return [*hits, SimilarHit("weg", "Gibt es nicht", "Niemand", "", 0.9)] if hits else []

    def similar(self, track_id, n):
        return self._answer("similar", track_id, n)

    def radius(self, track_id, n):
        return self._answer("radius", track_id, n)

    def matching_text(self, text, n):
        return self._answer("text", text, n)


async def _similar(client, **params):
    res = await client.get(f"{_BASE}/similar-tracks", params={"track": "a0", **params})
    assert res.status_code == 200, res.text
    return res.json()


@pytest.mark.asyncio
async def test_without_strategy_audiomuse_is_never_asked(client, taste, monkeypatch):
    plain = await _similar(client)
    assert (plain["requested"], plain["strategy"], plain["fallback_reason"], plain["strategies"], plain["sources"]) == (
        "local", "local", None, ["local"], [])
    audio = _FakeAudio(["a1"])
    _use_audio(monkeypatch, audio)
    now = await _similar(client)
    assert now["strategies"] == ["local", "similarity", "flow", "hybrid"] and audio.calls == []
    assert {**now, "strategies": ["local"]} == plain == {**await _similar(client, strategy="local"), "strategies": ["local"]}


@pytest.mark.asyncio
async def test_combined_strategies_name_sources_and_true_reasons(client, taste, monkeypatch):
    audio = _FakeAudio(["a3", "a2", "a1"])
    _use_audio(monkeypatch, audio)
    everything = await _similar(client, strategy="similarity")
    assert everything["strategy"] == "similarity" and everything["fallback_reason"] is None
    assert {t["id"] for t in everything["tracks"]} >= {"a1", "a2", "a3"}
    first = next(t for t in everything["tracks"] if t["id"] == "a3")
    assert first["sources"] == ["local", "audiomuse"] and first["match"] == "exact"
    assert first["reasons"][0] == "Klingt ähnlich, Platz 1 von 3" and "Ebenfalls von A" in " ".join(first["reasons"])
    assert "Fremd" not in str(everything) and "distance" not in str(everything) and "score" not in str(everything)
    assert everything["sources"][1] == {"name": "audiomuse", "status": "ok", "candidates": 4, "matched": 3, "ambiguous": 0, "unmatched": 1}

    few = await _similar(client, strategy="hybrid")
    assert len([t for t in few["tracks"] if t["artist"] == "A"]) == 2
    assert audio.calls == [("similar", "a0", 100)] * 2
    assert len((await _similar(client, strategy="similarity", limit=1))["tracks"]) == 1


@pytest.mark.asyncio
async def test_flow_keeps_the_order_and_claims_transitions_only_when_true(client, mixed, monkeypatch):
    audio = _FakeAudio(["a3", "a1", "a2"])
    _use_audio(monkeypatch, audio)
    flow = await _similar(client, strategy="flow")
    assert [t["id"] for t in flow["tracks"]] == ["a3", "a1", "a2"] and audio.calls == [("radius", "a0", 60)]
    titles = {t["id"]: t["title"] for t in [flow["track"], *flow["tracks"]]}
    assert [t["reasons"][0] for t in flow["tracks"]] == [
        f"Folgt im Klangverlauf direkt auf „{titles[i]}“" for i in ("a0", "a3", "a1")]
    await _put(client, "track", "a1", "not_interested")
    flow = await _similar(client, strategy="flow")
    assert [t["id"] for t in flow["tracks"]] == ["a3", "a2"]
    assert flow["tracks"][1]["reasons"][0] == f"Teil des Klangverlaufs ab „{titles['a0']}“"


@pytest.mark.asyncio
async def test_flow_holds_three_tracks_of_an_artist_with_the_start(client, taste, monkeypatch):
    _use_audio(monkeypatch, _FakeAudio(["a3", "a1", "a2"]))
    assert [t["id"] for t in (await _similar(client, strategy="flow"))["tracks"]] == ["a3", "a1"]


@pytest.mark.asyncio
async def test_refused_tracks_are_gone_at_once_in_every_strategy(client, taste, monkeypatch):
    _use_audio(monkeypatch, _FakeAudio(["a1", "a2"]))
    await _put(client, "track", "a1", "not_interested")
    for strategy in ("local", "similarity", "flow", "hybrid"):
        assert "a1" not in [t["id"] for t in (await _similar(client, strategy=strategy))["tracks"]], strategy


@pytest.mark.parametrize("audio, reason", [
    (None, "not_configured"),
    (_FakeAudio(error=TrackNotAnalyzed()), "not_analyzed"),
    (_FakeAudio(), "not_analyzed"),                                  # leere Liste
    (_FakeAudio(["fremd1", "fremd2"]), "unavailable"),               # nichts passt zur Library
    *[(_FakeAudio(error=AudioMuseError(r, "gestört")), "unavailable")
      for r in ("unreachable", "timeout", "auth", "server_error", "bad_response")],
])
@pytest.mark.asyncio
async def test_every_problem_leads_to_the_local_list(client, taste, monkeypatch, audio, reason):
    local = await _similar(client)
    _use_audio(monkeypatch, audio)
    for strategy in ("similarity", "flow", "hybrid"):
        body = await _similar(client, strategy=strategy)
        assert (body["requested"], body["strategy"], body["fallback_reason"]) == (strategy, "local", reason)
        assert body["tracks"] == local["tracks"] and body["sources"][0]["status"] == reason


@pytest.mark.asyncio
async def test_order_of_the_flow_reaches_navidrome(client, mixed, monkeypatch, _setup):
    _use_audio(monkeypatch, _FakeAudio(["a3", "a1", "a2"]))
    flow = await _similar(client, strategy="flow")
    ids = [t["id"] for t in [flow["track"], *flow["tracks"]]]
    shown = {"event_type": "shown", "items": [{"content_type": "track", "content_id": "a3"}]}
    await client.post(f"{_BASE}/discovery/events", json=shown, headers=_SAME_ORIGIN)
    res = await client.post(f"{_BASE}/playlists/save", json={"track_ids": ids, "name": "Klangverlauf"}, headers=_SAME_ORIGIN)
    assert res.json()["song_count"] == 4
    assert [p for e, p in _setup if e == "createPlaylist"] == [{"songId": ["a0", "a3", "a1", "a2"], "name": "Klangverlauf"}]
    assert (await client.get(f"{_BASE}/discovery")).json()["states"]["track:a3"]["status"] == "in_playlist"


@pytest.mark.asyncio
async def test_strategy_input_and_access(client, taste, monkeypatch, _setup):
    audio = _FakeAudio(["a1"])
    _use_audio(monkeypatch, audio)
    assert (await client.get(f"{_BASE}/similar-tracks?track=a0&strategy=zauberei")).status_code == 422
    assert (await client.get(f"{_BASE}/similar-tracks?track=fehlt&strategy=hybrid")).status_code == 404
    assert audio.calls == []  # nur Titel der Library gehen an AudioMuse
    await _similar(client, strategy="hybrid")
    assert not [c for c in _setup if "Playlist" in c[0]]
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: False))
    assert (await client.get(f"{_BASE}/similar-tracks?track=a0&strategy=hybrid")).status_code == 401


@pytest.mark.asyncio
async def test_similar_artists_accept_several_names(client):
    one = (await client.get(f"{_BASE}/similar-artists?artist=A")).json()
    assert (one["artist"], one["artists"]) == ("A", ["A"])
    # Derselbe Name in anderer Schreibweise zählt einmal.
    assert (await client.get(f"{_BASE}/similar-artists?artist=A&artist=a")).json()["artists"] == ["A"]
    two = (await client.get(f"{_BASE}/similar-artists?artist=A&artist=B")).json()
    assert two["artists"] == ["A", "B"] and two["similar"] == []
    assert (await client.get(f"{_BASE}/similar-artists?artist=A&artist=fehlt")).status_code == 404
    assert (await client.get(f"{_BASE}/similar-artists?" + "&".join(["artist=A"] * 6))).status_code == 422
    assert (await client.get(f"{_BASE}/similar-artists?artist=")).status_code == 422


@pytest.mark.asyncio
async def test_daily_suggestion_shows_the_current_heart(client, taste, monkeypatch):
    first = (await client.get(f"{_BASE}/discovery")).json()["daily"]
    assert first["starred"] is False
    songs = [{"id": f"a{i}", "title": f"A{i}", "artist": "A", "genres": [{"name": "Rap"}], "starred": "2026-12-26"} for i in range(4)]
    monkeypatch.setattr(cat, "fetch_tracks", lambda api: [cat._to_track(s) for s in songs])
    cat.clear_cache()
    again = (await client.get(f"{_BASE}/discovery")).json()["daily"]
    assert again["id"] == first["id"] and again["starred"] is True


# --- Bestehende Playlists ergänzen und ersetzen -------------------------------------

@pytest.fixture
def playlist(monkeypatch, _setup):
    """Playlist mit Song 1; `_setup` zeichnet alle Aufrufe auf."""
    current = {"id": "p1", "name": "Mix", "changed": "c1", "entry": [_SONGS[0]]}
    before = NavidromeAPI.make_request

    def _fake(self, endpoint, params=None):
        answer = before(self, endpoint, params)
        return {"subsonic-response": {"status": "ok", "playlist": current}} if endpoint == "getPlaylist" else answer

    monkeypatch.setattr(NavidromeAPI, "make_request", _fake)
    return current


def _writes(calls):
    return [c for c in calls if c[0] in ("createPlaylist", "updatePlaylist")]


@pytest.mark.asyncio
async def test_plan_shows_duplicates_and_writes_nothing(client, playlist, _setup):
    body = {"track_ids": ["1", "2"], "playlist_id": "p1"}
    assert (await client.post(f"{_BASE}/playlists/plan", json=body)).status_code == 403
    res = await client.post(f"{_BASE}/playlists/plan", json=body, headers=_SAME_ORIGIN)
    assert res.json() == {"name": "Mix", "song_count": 1, "changed": "c1", "readonly": False,
                          "new_tracks": 1, "already_in": ["A – Schnell"]}
    assert _writes(_setup) == []


@pytest.mark.asyncio
async def test_append_reports_only_added_songs(client, playlist, _setup):
    body = {"track_ids": ["1", "2"], "playlist_id": "p1", "mode": "append", "expected_changed": "c1"}
    res = await client.post(f"{_BASE}/playlists/save", json=body, headers=_SAME_ORIGIN)
    assert res.json() == {"success": True, "playlist_id": "p1", "song_count": 1}
    assert _writes(_setup) == [("updatePlaylist", {"playlistId": "p1", "songIdToAdd": ["2"]})]


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["append", "replace"])
async def test_playlist_changed_meanwhile_is_a_conflict(client, playlist, _setup, mode):
    body = {"track_ids": ["2"], "playlist_id": "p1", "mode": mode, "expected_changed": "c0"}
    res = await client.post(f"{_BASE}/playlists/save", json=body, headers=_SAME_ORIGIN)
    assert res.status_code == 409 and res.json()["error"]["code"] == "PLAYLIST_CHANGED"
    assert _writes(_setup) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [
    {"mode": "create", "name": "Neu", "playlist_id": "p1"}, {"mode": "append", "name": "Neu"},
    {"mode": "replace", "name": "Neu"}, {"mode": "löschen", "playlist_id": "p1"},
])
async def test_mode_must_match_the_target(client, playlist, _setup, body):
    res = await client.post(f"{_BASE}/playlists/save", json={"track_ids": ["2"], **body}, headers=_SAME_ORIGIN)
    assert res.status_code == 422 and _writes(_setup) == []


@pytest.mark.asyncio
async def test_generated_playlist_cannot_be_changed(client, playlist, _setup):
    playlist["readonly"] = True
    body = {"track_ids": ["2"], "playlist_id": "p1", "mode": "replace"}
    res = await client.post(f"{_BASE}/playlists/save", json=body, headers=_SAME_ORIGIN)
    assert res.status_code == 422 and "Navidrome selbst" in res.json()["error"]["message"] and _writes(_setup) == []


# --- Neue Veröffentlichungen ----------------------------------------------------------

@pytest.fixture
def musicbrainz(monkeypatch, taste, _setup):
    """Artist A hat eine Kennung; `answer` ist das, was MusicBrainz liefert."""
    from control_center.routers import music_intelligence as router

    before = NavidromeAPI.make_request
    today = datetime.now().date().isoformat()
    answer = {"asked": 0, "groups": [
        {"id": f"g{i}", "title": title, "primary-type": "Single", "first-release-date": today, "artist-credit-phrase": "A",
         "artist-credit": [{"artist": {"id": "mb-a", "name": "A"}}]} for i, title in enumerate(["Neu", "Auch neu", "A1"])]}

    def _fake(self, endpoint, params=None):
        if endpoint == "getArtists":
            index = [{"artist": [{"name": "A", "musicBrainzId": "mb-a"}, {"name": "B"}]}]
            return {"subsonic-response": {"status": "ok", "artists": {"index": index}}}
        return before(self, endpoint, params)

    def _search(ids, since, until):
        answer["asked"] += 1
        if answer["groups"] is None:
            raise router.MusicBrainzUnavailable("MusicBrainz antwortet gerade nicht")
        return answer["groups"]

    monkeypatch.setattr(NavidromeAPI, "make_request", _fake)
    monkeypatch.setattr(router, "search_new_release_groups", _search)
    return answer


@pytest.mark.asyncio
async def test_releases_are_only_fetched_on_request(client, musicbrainz, _setup):
    url = f"{_BASE}/new-releases"
    first = (await client.get(url)).json()
    assert first["releases"] == [] and first["stale"] and first["checked_at"] is None and musicbrainz["asked"] == 0
    assert (await client.post(f"{url}/refresh")).status_code == 403
    data = (await client.post(f"{url}/refresh", headers=_SAME_ORIGIN)).json()
    # "A1" liegt schon in der Library.
    assert {r["title"] for r in data["releases"]} == {"Neu", "Auch neu"} and data["in_library"] == 1
    assert (data["artists_total"], data["artists_known"], data["stale"], data["complete"]) == (2, 1, False, True)
    again = (await client.post(f"{url}/refresh", headers=_SAME_ORIGIN)).json()
    assert again == data == (await client.get(url)).json() and musicbrainz["asked"] == 1
    assert _writes(_setup) == []


@pytest.mark.asyncio
async def test_silent_musicbrainz_is_no_server_error(client, musicbrainz):
    musicbrainz["groups"] = None
    res = await client.post(f"{_BASE}/new-releases/refresh", headers=_SAME_ORIGIN)
    assert res.status_code == 200 and res.json()["complete"] is False and res.json()["checked_at"] is None


@pytest.mark.asyncio
async def test_release_can_be_remembered_and_refused(client, musicbrainz):
    await client.post(f"{_BASE}/new-releases/refresh", headers=_SAME_ORIGIN)
    assert (await _put(client, "release", "g0", "later")).json()["keys"] == ["release:g0"]
    await _put(client, "release", "g1", "not_interested")
    assert [r["id"] for r in (await client.get(f"{_BASE}/new-releases")).json()["releases"]] == ["g0"]
    marks = (await client.get(f"{_BASE}/discovery/state")).json()
    assert {(i["content_type"], i["content_id"], i["name"], i["artist"]) for i in marks["items"]} == {
        ("release", "g0", "Neu", "A"), ("release", "g1", "Auch neu", "A")}
    found = (await client.get(f"{_BASE}/discovery")).json()
    assert found["states"]["release:g0"]["status"] == "later" and found["state_available"]
    assert (await _put(client, "release", "g1", None)).json()["state"] is None
    assert (await _put(client, "release", "fremd", "later")).status_code == 404


@pytest.mark.asyncio
async def test_remembered_release_can_be_reset_after_it_left_the_list(client, musicbrainz, tmp_path):
    await client.post(f"{_BASE}/new-releases/refresh", headers=_SAME_ORIGIN)
    await _put(client, "release", "g0", "later")
    (tmp_path / "data" / "new_releases.json").unlink()
    assert (await client.get(f"{_BASE}/discovery/state")).json()["items"][0]["content_id"] == "g0"
    assert (await _put(client, "release", "g0", None)).status_code == 200
    events = (await client.get(f"{_BASE}/discovery/state")).json()["events"]
    assert {e["name"] for e in events} == {"Veröffentlichung"}


# --- Nach Stimmung ------------------------------------------------------------------------

async def _sound(client, **params):
    res = await client.get(f"{_BASE}/sound-search", params=params)
    assert res.status_code == 200, res.text
    return res.json()


@pytest.mark.asyncio
async def test_moods_say_whether_audiomuse_is_set_up(client, monkeypatch):
    body = (await client.get(f"{_BASE}/moods")).json()
    assert body["available"] is False and {"key": "calm", "label": "Ruhig"} in body["moods"]
    assert "prompt" not in str(body)
    audio = _FakeAudio(["1"])
    _use_audio(monkeypatch, audio)
    assert (await client.get(f"{_BASE}/moods")).json()["available"] is True and audio.calls == []


@pytest.mark.asyncio
async def test_mood_uses_its_prompt_and_the_tempo_from_the_tags(client, monkeypatch):
    audio = _FakeAudio(["1", "2"])
    _use_audio(monkeypatch, audio)
    found = await _sound(client, mood="sad")
    assert (found["status"], found["label"], [t["id"] for t in found["tracks"]]) == ("ok", "Traurig", ["1", "2"])
    assert found["tracks"][0]["reasons"][0] == "Klingt nach „Traurig“, Platz 1 von 3"
    slow = await _sound(client, mood="sad", bpm_min=70, bpm_max=100)
    assert [(t["id"], t["bpm"]) for t in slow["tracks"]] == [("2", 80)]
    assert slow["tracks"][0]["reasons"][0].endswith("Platz 2 von 3"), "der Platz gilt ohne Filter"
    assert audio.calls[0] == ("text", "sad melancholic song", 300)
    own = await _sound(client, q="  warm piano ", limit=1)
    assert own["label"] == "warm piano" and audio.calls[-1][1] == "warm piano" and len(own["tracks"]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("error, status", [(TextSearchOff(), "search_off"), (AudioMuseError("timeout", "x"), "unavailable"), (None, "not_configured")])
async def test_sound_search_never_guesses(client, monkeypatch, error, status):
    _use_audio(monkeypatch, _FakeAudio(error=error) if error else None)
    assert await _sound(client, mood="calm") == {
        "status": status, "label": "Ruhig", "searched": "slow gentle peaceful song", "unknown": [], "tracks": []}


@pytest.mark.asyncio
@pytest.mark.parametrize("params", [{}, {"mood": "calm", "q": "sad"}, {"term": "sad", "q": "sad"}, {"term": "zauberei"}, {"term": ["sad", "happy"]},
                                    {"term": ["sad", "sad"]}, {"term": ["sad", "techno", "female", "piano", "bass"]}, {"mood": "zauberei"}, {"q": " x "}, {"q": "x" * 201},
                                    {"mood": "calm", "bpm_min": 120, "bpm_max": 90}, {"mood": "calm", "bpm_min": -1}])
async def test_sound_search_rejects_unclear_requests(client, monkeypatch, params):
    audio = _FakeAudio(["1"])
    _use_audio(monkeypatch, audio)
    assert (await client.get(f"{_BASE}/sound-search", params=params)).status_code == 422 and audio.calls == []


@pytest.mark.asyncio
async def test_terms_are_offered_in_groups_and_searched_together(client, monkeypatch):
    groups = (await client.get(f"{_BASE}/moods")).json()["groups"]
    assert [g["label"] for g in groups] == ["Stimmung", "Stil", "Stimme", "Klang"] and all(g["terms"] for g in groups)
    audio = _FakeAudio(["1", "2"])
    _use_audio(monkeypatch, audio)
    found = await _sound(client, term=["hiphop", "sad", "female"])
    assert (found["searched"], found["label"]) == ("female vocal sad hip-hop", "Frauenstimme, Traurig, Hip-Hop")
    assert audio.calls == [("text", "female vocal sad hip-hop", 500), ("text", "sad melancholic song", 300)]
    assert [t["id"] for t in found["tracks"]] == ["1", "2"]


@pytest.mark.asyncio
async def test_german_words_are_translated_and_unknown_ones_named(client, monkeypatch):
    audio = _FakeAudio(["1"])
    _use_audio(monkeypatch, audio)
    found = await _sound(client, q="ruhiges Klavier mit Dudelsack")
    assert (found["searched"], found["unknown"], found["label"]) == ("relaxed piano", ["Dudelsack"], "ruhiges Klavier mit Dudelsack")
    asked = len(audio.calls)
    lost = await _sound(client, q="Lieder für Kinder")
    assert (lost["status"], lost["unknown"], lost["tracks"], len(audio.calls)) == ("not_understood", ["Kinder"], [], asked)
