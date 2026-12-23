# tests/test_statistics_recap.py
# -*- coding: utf-8 -*-
"""Jahres-/Monatsrückblick: nur aufgezeichnete Daten, Lücken werden benannt."""

from __future__ import annotations

from datetime import datetime

import pytest

from services.statistik.play_history_repository import PlayHistoryRepository
from services.statistik.statistics_calculator import StatisticsCalculator

NOW = datetime(2026, 12, 21)


def _entry(when, artist, title, genres=None):
    return {"timestamp": when, "tracks": [{
        "artist": artist, "title": title, "album": "Album", "duration": 60, "genres": genres or [],
    }]}


@pytest.fixture
def calculator(tmp_path):
    repository = PlayHistoryRepository(tmp_path)
    repository.save([
        _entry("2025-12-30T10:00:00", "Alt", "x"),
        _entry("2026-01-05T10:00:00", "Alt", "x"),
        _entry("2026-01-06T10:00:00", "Neu • Alt", "y", ["Pop"]),
        _entry("2026-03-01T10:00:00", "Neu", "z", ["Pop", "Rap"]),
    ], "u")
    return StatisticsCalculator(repository, tmp_path)


def test_year_recap(calculator):
    recap = calculator.generate_recap("u", year=2026, now=NOW, bpm_lookup=lambda t: 130 if t["title"] == "y" else None)
    assert recap["total_plays"] == 3 and recap["listening_seconds"] == 180
    assert recap["top_artists"] == [("Alt", 2), ("Neu", 2)]
    assert recap["new_artists"] == ["Neu"]
    assert not recap["new_artists_reliable"]  # nur zwei Tage Vorlauf
    assert recap["previous_total_plays"] is None  # 2025 nur teilweise aufgezeichnet
    assert recap["plays_with_genre"] == 2 and recap["top_genres"][0] == ("Pop", 2)
    assert recap["bpm_distribution"] == [("120–139", 1)] and recap["median_bpm"] == 130
    assert [(m["name"], m["plays"], m["new_artists"]) for m in recap["months"]] == [("Januar", 2, 1), ("März", 1, 0)]
    assert "Februar" in recap["coverage"]["missing_months"]
    assert recap["available_years"] == [2026, 2025]


def test_month_recap_compares_with_recorded_previous_month(calculator):
    recap = calculator.generate_recap("u", year=2026, month=3, now=NOW)
    assert recap["total_plays"] == 1 and recap["months"] == []
    assert recap["previous_total_plays"] == 0
    assert recap["bpm_distribution"] == [] and recap["median_bpm"] is None


def test_new_artists_reliable_with_enough_lookback(calculator):
    assert calculator.generate_recap("u", year=2026, month=5, now=NOW)["new_artists_reliable"]


def test_december_and_january_boundaries(calculator):
    assert calculator.generate_recap("u", year=2025, month=12, now=NOW)["total_plays"] == 1
    assert calculator.generate_recap("u", year=2026, month=1, now=NOW)["total_plays"] == 2


def test_no_history(calculator):
    assert calculator.generate_recap("niemand", now=NOW) is None
