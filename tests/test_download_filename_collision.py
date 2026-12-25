"""
Zwei Videos mit gleichem YouTube-Titel duerfen im Download-Ordner nicht
dieselbe Datei belegen: Bei parallelen Downloads verschiebt sonst der erste
Job die Datei, und der zweite findet seine Quelle nicht mehr.
"""

import logging
from pathlib import Path
from types import SimpleNamespace

import yt_dlp

from services.downloader.download.download_executor import DownloadExecutor


def _paths(tmp_path, *infos):
    config = SimpleNamespace(DOWNLOAD_DIR=tmp_path, COOKIES_FILE=tmp_path / "none")
    opts = DownloadExecutor(logging.getLogger("test")).build_ydl_opts(config)
    with yt_dlp.YoutubeDL({"outtmpl": opts["outtmpl"], "quiet": True}) as ydl:
        return [Path(ydl.prepare_filename(info)) for info in infos]


def test_same_title_different_videos_get_different_files(tmp_path):
    first, second = _paths(
        tmp_path,
        {"id": "aaaaaaaaaaa", "title": "Goodbye Eyes", "ext": "m4a"},
        {"id": "bbbbbbbbbbb", "title": "Goodbye Eyes", "ext": "m4a"},
    )

    assert first != second
    assert first.with_suffix(".info.json") != second.with_suffix(".info.json")


def test_download_file_stays_a_direct_child_of_the_download_dir(tmp_path):
    """Der Artefakt-Cleanup betrachtet nur direkte Kinder von DOWNLOAD_DIR."""
    (path,) = _paths(
        tmp_path, {"id": "aaaaaaaaaaa", "title": "A / B", "ext": "m4a"}
    )

    assert path.parent == tmp_path
