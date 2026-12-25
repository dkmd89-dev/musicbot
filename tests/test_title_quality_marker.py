"""Hinweise des Uploaders auf die Tonqualität gehören nicht zum Songtitel."""

import pytest

from utils.title_cleanup import light_title_cleanup, strip_quality_marker
from utils.youtube_parser import parse_youtube_title


@pytest.mark.parametrize(
    "title, expected",
    [
        ("Blueberry Yum Yum BEST QUALITY", "Blueberry Yum Yum"),
        ("Song (High Quality)", "Song"),
        ("Song [HQ]", "Song"),
        ("Song HQ", "Song"),
        ("Song (HQ Audio)", "Song"),
        ("Song (beste Qualität)", "Song"),
        ("Song | High Quality Sound", "Song"),
        ("Song HQ (feat. Sia)", "Song (feat. Sia)"),
    ],
)
def test_quality_marker_is_removed(title, expected):
    assert strip_quality_marker(title) == expected


@pytest.mark.parametrize(
    "title",
    [
        "Best Quality",
        "HQ",
        "Artist - High Quality",
        "Quality Control",
        "Quality",
        "High Quality Love",
        "Sound Quality",
        "HQs",
        "",
    ],
)
def test_real_titles_stay_unchanged(title):
    assert strip_quality_marker(title) == title


def test_pipeline_and_cleanup_use_the_rule():
    parsed = parse_youtube_title("Ludacris - Blueberry Yum Yum BEST QUALITY")

    assert (parsed["artist"], parsed["song_title"]) == ("Ludacris", "Blueberry Yum Yum")
    assert light_title_cleanup("Blueberry Yum Yum BEST QUALITY", "Ludacris") == "Blueberry Yum Yum"
    assert parse_youtube_title("Song BEST QUALITY")["song_title"] == "Song"
