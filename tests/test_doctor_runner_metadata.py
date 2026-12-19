# -*- coding: utf-8 -*-
"""doctor_runner.run_metadata_repair(): exakte CLI-Argumente, immer --report
(kein Health-Scan), Issue-Code-Validierung vor dem Prozessstart."""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock, patch

import pytest

import services.library_repair.doctor_runner as dr

CODES = ["META_MB_RECORDING_MISSING", "META_MB_RELEASE_MISSING", "META_ISRC_MISSING"]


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
async def test_all_types_command_uses_report_and_metadata_repair_only():
    captured, fake = _capture()
    with patch("asyncio.create_subprocess_exec", new=fake):
        result = await dr.run_metadata_repair("/tmp/snap.json", timeout=5)

    cmd = captured["cmd"]
    assert cmd[1].endswith("scripts/library_repair.py")
    assert cmd[2:] == [
        "--report", "/tmp/snap.json", "--level", "METADATA_REPAIR",
        "--metadata-repair-only", "--apply",
    ]
    assert result.success


@pytest.mark.asyncio
@pytest.mark.parametrize("code", CODES)
async def test_single_type_command_carries_issue_code(code):
    captured, fake = _capture()
    with patch("asyncio.create_subprocess_exec", new=fake):
        await dr.run_metadata_repair("/tmp/snap.json", code, timeout=5)

    cmd = captured["cmd"]
    assert cmd[cmd.index("--issue") + 1] == code
    assert "--report" in cmd and "--metadata-repair-only" in cmd and cmd[-1] == "--apply"
    assert "--level" not in cmd


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["META_TRACK_NUMBER_MISSING", "ARTWORK_MISSING", "meta_isrc_missing"])
async def test_invalid_issue_code_raises_before_process_start(bad):
    with patch("asyncio.create_subprocess_exec", new=AsyncMock()) as spawn:
        with pytest.raises(ValueError):
            await dr.run_metadata_repair("/tmp/snap.json", bad)
    spawn.assert_not_called()


@pytest.mark.asyncio
async def test_start_failure_is_reported_not_raised():
    with patch("asyncio.create_subprocess_exec", new=AsyncMock(side_effect=OSError("x"))):
        result = await dr.run_metadata_repair("/tmp/snap.json", timeout=5)

    assert result.exit_code is None and "konnte nicht gestartet werden" in result.error_message


def test_default_timeout_is_generous_for_rate_limited_lookups():
    assert dr.METADATA_REPAIR_TIMEOUT_SECONDS >= 3 * 3600
