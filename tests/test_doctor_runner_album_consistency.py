# -*- coding: utf-8 -*-
"""doctor_runner.run_album_consistency_repair(): exakte CLI-Argumente, immer
--report (kein Health-Scan), Validierung vor dem Prozessstart."""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock, patch

import pytest

import services.library_repair.doctor_runner as dr

RID = "11111111-1111-4111-8111-111111111111"


def _capture():
    captured = {}

    async def fake_exec(*cmd, **kwargs):
        captured["cmd"] = list(cmd)
        proc = Mock()
        proc.communicate = AsyncMock(return_value=(b"ok", b""))
        proc.returncode = 0
        return proc

    return captured, fake_exec


@pytest.mark.asyncio
async def test_cover_command_has_no_release_id_and_no_level():
    captured, fake = _capture()
    with patch("asyncio.create_subprocess_exec", new=fake):
        result = await dr.run_album_consistency_repair(
            "/tmp/snap.json", "ALBUM_COVER_INCONSISTENT", timeout=5,
        )

    assert captured["cmd"][2:] == [
        "--report", "/tmp/snap.json", "--album-consistency-only",
        "--issue", "ALBUM_COVER_INCONSISTENT", "--apply",
    ]
    assert result.success


@pytest.mark.asyncio
async def test_release_id_command_carries_release_id():
    captured, fake = _capture()
    with patch("asyncio.create_subprocess_exec", new=fake):
        await dr.run_album_consistency_repair(
            "/tmp/snap.json", "ALBUM_RELEASE_ID_INCONSISTENT", RID, timeout=5,
        )

    assert captured["cmd"][2:] == [
        "--report", "/tmp/snap.json", "--album-consistency-only",
        "--issue", "ALBUM_RELEASE_ID_INCONSISTENT", "--release-id", RID, "--apply",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "code,rid",
    [
        ("ARTWORK_MISSING", None),
        ("META_MB_RELEASE_MISSING", RID),
        ("ALBUM_RELEASE_ID_INCONSISTENT", None),
        ("ALBUM_COVER_INCONSISTENT", RID),
    ],
)
async def test_invalid_combination_raises_before_process_start(code, rid):
    with patch("asyncio.create_subprocess_exec", new=AsyncMock()) as spawn:
        with pytest.raises(ValueError):
            await dr.run_album_consistency_repair("/tmp/snap.json", code, rid, timeout=5)
    spawn.assert_not_called()
