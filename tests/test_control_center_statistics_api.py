# tests/test_control_center_statistics_api.py
# -*- coding: utf-8 -*-
"""
GET /api/v1/statistics/me — eigene Play-History-Statistik.

Testet den echten Produktionscode-Pfad (CLAUDE.md Abschnitt 7): der
Router löst über services/user_data.py::get_navidrome_user() den
Navidrome-Username auf und ruft dann
services/statistik_service.py::StatistikService.generate_stats()
unverändert auf.

StatistikService.CHARTS_DIR/USER_HISTORY_DIR sind Klassenattribute (an
Config.STATS_DIR/Config.PLAY_HISTORY_FILE gebunden bei Modul-Import) -
hier wie in tests/test_statistik_service.py per monkeypatch auf tmp_path
umgebogen, BEVOR der Router seine eigene StatistikService()-Instanz
konstruiert (beide teilen sich dieselben, monkeypatchten Klassenattribute).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import httpx
import pytest
import pytest_asyncio

from config import Config
from services.statistik_service import StatistikService


def _entry(artist: str, title: str, days_ago: int = 0):
    timestamp = (datetime.now() - timedelta(days=days_ago)).isoformat()
    return {
        "timestamp": timestamp,
        "tracks": [
            {
                "title": title, "artist": artist, "album": "Album",
                "id": "1", "duration": 180, "player": "test-player",
                "username": "alice",
            }
        ],
    }


@pytest.fixture(autouse=True)
def _authenticated(monkeypatch):
    """Dieses Testfile prüft die Statistics-Fachlogik, nicht die
    Authentifizierung (dafür: tests/test_control_center_auth.py)."""
    monkeypatch.setattr(Config, "CONTROL_CENTER_DEV_AUTH_BYPASS", property(lambda self: True))


@pytest.fixture(autouse=True)
def _isolated_statistik_dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(StatistikService, "CHARTS_DIR", tmp_path / "stats_charts")
    monkeypatch.setattr(StatistikService, "USER_HISTORY_DIR", tmp_path / "user_histories")


@pytest.fixture
def user_data_dir(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.setattr(Config, "DATA_DIR", data_dir)
    return data_dir


def _write_user_data(data_dir, telegram_id: int, navidrome_user: str):
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "user_data.json").write_text(
        json.dumps({str(telegram_id): {"navidrome_user": navidrome_user}}),
        encoding="utf-8",
    )


@pytest_asyncio.fixture
async def client():
    from control_center.app import create_app

    app = create_app()
    transport = httpx.ASGITransport(app=app)
    c = httpx.AsyncClient(transport=transport, base_url="http://testserver")
    try:
        yield c
    finally:
        await c.aclose()


@pytest.mark.asyncio
async def test_get_statistics_404_when_no_navidrome_user_configured(client, user_data_dir):
    # OWNER_USER_ID aus dem Dev-Bypass hat keinen Eintrag in user_data.json
    response = await client.get("/api/v1/statistics/me")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NAVIDROME_USER_NOT_CONFIGURED"


@pytest.mark.asyncio
async def test_get_statistics_has_data_false_when_no_history(client, user_data_dir, monkeypatch):
    config = Config()
    _write_user_data(user_data_dir, config.OWNER_USER_ID, "alice")

    response = await client.get("/api/v1/statistics/me")

    assert response.status_code == 200
    body = response.json()
    assert body["has_data"] is False
    assert body["navidrome_username"] == "alice"


@pytest.mark.asyncio
async def test_get_statistics_returns_top_artists_ranked_by_play_count(client, user_data_dir):
    config = Config()
    _write_user_data(user_data_dir, config.OWNER_USER_ID, "alice")
    service = StatistikService()
    service._save_history(
        [
            _entry("Bausa", "Song A"),
            _entry("Bausa", "Song B"),
            _entry("Kollegah", "Song C"),
        ],
        "alice",
    )

    response = await client.get("/api/v1/statistics/me")

    assert response.status_code == 200
    body = response.json()
    assert body["has_data"] is True
    assert body["total_plays"] == 3
    assert body["top_artists"][0] == {"label": "Bausa", "count": 2}
    assert body["top_artists"][1] == {"label": "Kollegah", "count": 1}


@pytest.mark.asyncio
async def test_get_statistics_accepts_period_query_param(client, user_data_dir):
    config = Config()
    _write_user_data(user_data_dir, config.OWNER_USER_ID, "alice")
    service = StatistikService()
    service._save_history([_entry("Bausa", "Song A")], "alice")

    response = await client.get("/api/v1/statistics/me", params={"period": "week"})

    assert response.status_code == 200
    assert response.json()["period"] == "week"


@pytest.mark.asyncio
async def test_get_statistics_rejects_invalid_period(client, user_data_dir):
    config = Config()
    _write_user_data(user_data_dir, config.OWNER_USER_ID, "alice")

    response = await client.get("/api/v1/statistics/me", params={"period": "decade"})

    assert response.status_code == 422


# ─────────────────────────────────────────────────────────────────────────
# GET /api/v1/statistics/{navidrome_username} — Cross-User-Admin-Ansicht
# (Auth-Schwelle selbst: tests/test_control_center_auth.py)
# ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_user_statistics_returns_top_artists_for_given_user(client):
    service = StatistikService()
    service._save_history(
        [_entry("Bausa", "Song A"), _entry("Bausa", "Song B"), _entry("Kollegah", "Song C")],
        "alice",
    )

    response = await client.get("/api/v1/statistics/alice")

    assert response.status_code == 200
    body = response.json()
    assert body["navidrome_username"] == "alice"
    assert body["has_data"] is True
    assert body["total_plays"] == 3
    assert body["top_artists"][0] == {"label": "Bausa", "count": 2}


@pytest.mark.asyncio
async def test_get_user_statistics_has_data_false_for_unknown_user(client):
    response = await client.get("/api/v1/statistics/does-not-exist")

    assert response.status_code == 200
    body = response.json()
    assert body["has_data"] is False
    assert body["navidrome_username"] == "does-not-exist"


@pytest.mark.asyncio
async def test_get_user_statistics_accepts_period_query_param(client):
    service = StatistikService()
    service._save_history([_entry("Bausa", "Song A")], "alice")

    response = await client.get("/api/v1/statistics/alice", params={"period": "week"})

    assert response.status_code == 200
    assert response.json()["period"] == "week"


@pytest.mark.asyncio
async def test_get_user_statistics_does_not_require_own_user_data_configured(client, user_data_dir):
    """Anders als /me: die Cross-User-Ansicht braucht keinen Eintrag in
    user_data.json fuer den ANFRAGENDEN Admin - der Navidrome-Username
    kommt direkt aus dem Pfad, nicht aus der eigenen Zuordnung."""
    service = StatistikService()
    service._save_history([_entry("Bausa", "Song A")], "alice")

    response = await client.get("/api/v1/statistics/alice")

    assert response.status_code == 200
    assert response.json()["has_data"] is True


# ─────────────────────────────────────────────────────────────────────────
# GET /api/v1/statistics/me/genres, GET /api/v1/statistics/me/music-dna
# ─────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_genre_stats_404_when_no_navidrome_user_configured(client, user_data_dir):
    response = await client.get("/api/v1/statistics/me/genres")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NAVIDROME_USER_NOT_CONFIGURED"


@pytest.mark.asyncio
async def test_get_genre_stats_has_data_false_when_no_history(client, user_data_dir):
    config = Config()
    _write_user_data(user_data_dir, config.OWNER_USER_ID, "alice")

    response = await client.get("/api/v1/statistics/me/genres")

    assert response.status_code == 200
    body = response.json()
    assert body["has_data"] is False
    assert body["navidrome_username"] == "alice"


@pytest.mark.asyncio
async def test_get_genre_stats_counts_by_genre(client, user_data_dir):
    config = Config()
    _write_user_data(user_data_dir, config.OWNER_USER_ID, "alice")
    service = StatistikService()
    entry_a = _entry("Bausa", "Song A")
    entry_a["tracks"][0]["genres"] = ["Hip-Hop"]
    entry_b = _entry("Kollegah", "Song B")
    entry_b["tracks"][0]["genres"] = ["Hip-Hop", "Deutschrap"]
    service._save_history([entry_a, entry_b], "alice")

    response = await client.get("/api/v1/statistics/me/genres")

    assert response.status_code == 200
    body = response.json()
    assert body["has_data"] is True
    assert body["total_plays_with_genre"] == 2
    by_genre = {e["label"]: e["count"] for e in body["top_genres"]}
    assert by_genre == {"Hip-Hop": 2, "Deutschrap": 1}


@pytest.mark.asyncio
async def test_get_genre_stats_respects_top_n_query_param(client, user_data_dir):
    config = Config()
    _write_user_data(user_data_dir, config.OWNER_USER_ID, "alice")
    service = StatistikService()
    entries = []
    for i in range(3):
        e = _entry(f"Artist{i}", f"Song{i}")
        e["tracks"][0]["genres"] = [f"Genre{i}"]
        entries.append(e)
    service._save_history(entries, "alice")

    response = await client.get("/api/v1/statistics/me/genres", params={"top_n": 1})

    assert response.status_code == 200
    assert len(response.json()["top_genres"]) == 1


@pytest.mark.asyncio
async def test_get_music_dna_404_when_no_navidrome_user_configured(client, user_data_dir):
    response = await client.get("/api/v1/statistics/me/music-dna")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NAVIDROME_USER_NOT_CONFIGURED"


@pytest.mark.asyncio
async def test_get_music_dna_has_data_false_when_no_history(client, user_data_dir):
    config = Config()
    _write_user_data(user_data_dir, config.OWNER_USER_ID, "alice")

    response = await client.get("/api/v1/statistics/me/music-dna")

    assert response.status_code == 200
    body = response.json()
    assert body["has_data"] is False
    assert body["navidrome_username"] == "alice"


@pytest.mark.asyncio
async def test_get_music_dna_returns_profile(client, user_data_dir):
    config = Config()
    _write_user_data(user_data_dir, config.OWNER_USER_ID, "alice")
    service = StatistikService()
    entry_a = _entry("Bausa", "Song A")
    entry_a["tracks"][0]["genres"] = ["Hip-Hop"]
    entry_b = _entry("Bausa", "Song B")
    entry_b["tracks"][0]["genres"] = ["Hip-Hop"]
    service._save_history([entry_a, entry_b], "alice")

    response = await client.get("/api/v1/statistics/me/music-dna")

    assert response.status_code == 200
    body = response.json()
    assert body["has_data"] is True
    assert body["total_plays"] == 2
    assert body["unique_songs"] == 2
    by_artist = {e["label"]: e["pct"] for e in body["top_artists_pct"]}
    assert by_artist == {"Bausa": 100.0}
    by_genre = {e["label"]: e["pct"] for e in body["top_genres_pct"]}
    assert by_genre == {"Hip-Hop": 100.0}
    assert body["time_of_day_pct"].keys() == {"morgens", "nachmittags", "abends", "nachts"}


@pytest.mark.asyncio
async def test_get_music_dna_respects_top_n_query_param(client, user_data_dir):
    config = Config()
    _write_user_data(user_data_dir, config.OWNER_USER_ID, "alice")
    service = StatistikService()
    entries = [_entry(f"Artist{i}", f"Song{i}", days_ago=i) for i in range(8)]
    service._save_history(entries, "alice")

    response = await client.get("/api/v1/statistics/me/music-dna", params={"top_n": 2})

    assert response.status_code == 200
    assert len(response.json()["top_artists_pct"]) == 2


# --- Dashboard-Felder -------------------------------------------------------

def _use_catalog(monkeypatch, *, fails=False):
    from control_center.routers import statistics as router_module
    from services.music_intelligence.catalog import Catalog, CatalogError, Track

    calls = []

    def _get():
        calls.append(1)
        if fails:
            raise CatalogError("Navidrome ist nicht erreichbar")
        return Catalog((Track(id="s9", title="Song", artist="A • B", artists=("A", "B"),
                              album="Album", bpm=130, duration=240, artist_ids=("x", "y")),), {})

    monkeypatch.setattr(router_module.catalog_service, "get_catalog", _get)
    return calls


@pytest.mark.asyncio
async def test_dashboard_fields_are_additive(client, user_data_dir):
    _write_user_data(user_data_dir, Config().OWNER_USER_ID, "alice")
    StatistikService()._save_history([_entry("A • B", "Song"), _entry("A", "Solo")], "alice")

    body = (await client.get("/api/v1/statistics/me?period=week")).json()
    assert {e["label"]: e["count"] for e in body["top_artists"]} == {"A • B": 1, "A": 1}
    assert body["top_artists_split"][0] == {"label": "A", "count": 2}
    assert len(body["activity"]) == 7 and sum(b["plays"] or 0 for b in body["activity"]) == 2

    timeline = (await client.get("/api/v1/statistics/me/timeline")).json()
    assert len(timeline["recent_tracks"]) == 2
    assert timeline["recent_tracks"][0]["cover_id"] == "1" and timeline["recent_tracks"][0]["played_at"]


@pytest.mark.asyncio
async def test_recap_covers_come_from_catalog_and_are_optional(client, user_data_dir, monkeypatch):
    _write_user_data(user_data_dir, Config().OWNER_USER_ID, "alice")
    StatistikService()._save_history([_entry("A • B", "Song"), _entry("Weg", "Fort")], "alice")

    _use_catalog(monkeypatch)
    recap = (await client.get("/api/v1/statistics/me/recap")).json()
    assert {t["title"]: t["cover_id"] for t in recap["top_tracks"]} == {"Song": "s9", "Fort": None}
    assert {a["artist"]: a["cover_id"] for a in recap["top_albums"]} == {"A • B": "s9", "Weg": None}
    assert recap["previous"] is None and sum(recap["time_of_day"].values()) == 2

    _use_catalog(monkeypatch, fails=True)
    recap = (await client.get("/api/v1/statistics/me/recap")).json()
    assert recap["total_plays"] == 2 and all(t["cover_id"] is None for t in recap["top_tracks"])


@pytest.mark.asyncio
async def test_missing_durations_are_filled_from_catalog_without_changing_history(client, user_data_dir, monkeypatch):
    _write_user_data(user_data_dir, Config().OWNER_USER_ID, "alice")
    entries = [_entry("A • B", "Song"), _entry("Weg", "Fort")]
    for entry in entries:
        entry["tracks"][0]["duration"] = None
        entry["tracks"][0]["id"] = "veraltet"
    service = StatistikService()
    service._save_history(entries, "alice")
    before = service._get_history_file_for_user("alice").read_bytes()

    _use_catalog(monkeypatch)
    recap = (await client.get("/api/v1/statistics/me/recap")).json()
    assert (recap["listening_seconds"], recap["plays_with_duration"]) == (240, 1)
    activity = (await client.get("/api/v1/statistics/me?period=week")).json()["activity"]
    assert sum(b["listening_seconds"] or 0 for b in activity) == 240
    assert sum(b["plays_with_duration"] or 0 for b in activity) == 1

    _use_catalog(monkeypatch, fails=True)
    response = await client.get("/api/v1/statistics/me?period=week")
    assert response.status_code == 200 and sum(b["plays_with_duration"] or 0 for b in response.json()["activity"]) == 0
    assert service._get_history_file_for_user("alice").read_bytes() == before


@pytest.mark.asyncio
async def test_catalog_is_not_loaded_when_all_durations_are_recorded(client, user_data_dir, monkeypatch):
    _write_user_data(user_data_dir, Config().OWNER_USER_ID, "alice")
    entry = _entry("A", "Solo")
    entry["tracks"][0]["duration"] = 100
    StatistikService()._save_history([entry], "alice")
    calls = _use_catalog(monkeypatch)
    await client.get("/api/v1/statistics/me?period=week")
    assert calls == []
