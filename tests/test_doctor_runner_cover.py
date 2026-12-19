# -*- coding: utf-8 -*-
"""doctor_runner.run_cover_repair(): exakte CLI-Argumente, immer --report
(kein Health-Scan), Issue-Code-Validierung vor dem Prozessstart."""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock, patch

import pytest

import services.library_repair.doctor_runner as dr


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
async def test_all_types_command_uses_report_and_cover_artwork_only():
    captured, fake = _capture()
    with patch("asyncio.create_subprocess_exec", new=fake):
        result = await dr.run_cover_repair("/tmp/snap.json", timeout=5)

    cmd = captured["cmd"]
    assert cmd[1].endswith("scripts/library_repair.py")
    assert cmd[2:] == [
        "--report", "/tmp/snap.json", "--level", "COVER", "--cover-artwork-only", "--apply",
    ]
    assert result.success


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "code", ["ARTWORK_MISSING", "ARTWORK_INVALID", "ARTWORK_LOW_RESOLUTION", "ARTWORK_NON_SQUARE"],
)
async def test_single_type_command_carries_issue_code(code):
    captured, fake = _capture()
    with patch("asyncio.create_subprocess_exec", new=fake):
        await dr.run_cover_repair("/tmp/snap.json", code, timeout=5)

    cmd = captured["cmd"]
    assert cmd[cmd.index("--issue") + 1] == code
    assert "--report" in cmd and "--cover-artwork-only" in cmd and cmd[-1] == "--apply"


@pytest.mark.asyncio
async def test_invalid_issue_code_raises_before_process_start():
    with patch("asyncio.create_subprocess_exec", new=AsyncMock()) as spawn:
        with pytest.raises(ValueError):
            await dr.run_cover_repair("/tmp/snap.json", "ALBUM_COVER_INCONSISTENT")
    spawn.assert_not_called()


@pytest.mark.asyncio
async def test_start_failure_is_reported_not_raised():
    with patch("asyncio.create_subprocess_exec", new=AsyncMock(side_effect=OSError("x"))):
        result = await dr.run_cover_repair("/tmp/snap.json", timeout=5)

    assert result.exit_code is None and "konnte nicht gestartet werden" in result.error_message
