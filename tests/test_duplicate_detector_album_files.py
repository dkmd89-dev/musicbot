"""Ein Einzel-Download erkennt denselben Titel auch in einem Album-Ordner."""

import pytest

from tests.test_duplicate_detector_playlist_singles_priority import make_detector


@pytest.fixture
def library(tmp_path):
    album = tmp_path / "library" / "Badchieff" / "2022 - I SEE YOU"
    album.mkdir(parents=True)
    (album / "06 - NUR EINMAL.m4a").write_bytes(b"x")
    return album


def _check(detector, title, **kwargs):
    return detector.check_for_duplicates(
        url="https://youtu.be/abcdefghijk", raw_artist="Badchieff", raw_title=title, **kwargs
    )


@pytest.mark.parametrize("title", ["NUR EINMAL", "badchieff x Chapo102 - NUR EINMAL"])
def test_single_link_finds_the_album_file(tmp_path, library, title):
    is_dup, entry, dup_type = _check(make_detector(tmp_path), title, include_album_files=True)
    assert (is_dup, dup_type) == (True, "library")
    assert entry.file_path == library / "06 - NUR EINMAL.m4a"


def test_playlist_track_is_not_blocked_by_another_album(tmp_path, library):
    is_dup, _, _ = _check(make_detector(tmp_path), "NUR EINMAL")
    assert is_dup is False


def test_other_title_is_no_duplicate(tmp_path, library):
    is_dup, _, _ = _check(make_detector(tmp_path), "NUR ZWEIMAL", include_album_files=True)
    assert is_dup is False


def test_number_in_a_single_title_stays(tmp_path):
    singles = tmp_path / "library" / "Badchieff" / "Singles"
    singles.mkdir(parents=True)
    (singles / "99 - Luftballons.m4a").write_bytes(b"x")
    is_dup, _, _ = _check(make_detector(tmp_path), "Luftballons", include_album_files=True)
    assert is_dup is False
