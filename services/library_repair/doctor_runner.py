# services/library_repair/doctor_runner.py
# -*- coding: utf-8 -*-
"""
Reine Subprozess-Orchestrierung fuer scripts/library_health_check.py und
scripts/library_repair.py (Phase 3, P1.3 "MusicBot Doctor").

Ruft beide Skripte AUSSCHLIESSLICH als eigenstaendige Subprozesse auf,
importiert sie nie. Beide Ziel-Skripte sind rein
synchron (kein `async def`); der Subprozess-Weg haelt den Bot-Event-Loop
frei und isoliert einen Scanner-/Executor-Absturz vom Bot-Prozess.

Keine Telegram-Importe (CLAUDE.md Abschnitt 4, Schichtgrenze services/).
Der Telegram-seitige Aufrufer ist handlers/library_doctor_handler.py.
"""

from __future__ import annotations

import asyncio
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from config import Config
from logger import get_module_logger

logger = get_module_logger("LibraryDoctorRunner")

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
HEALTH_CHECK_SCRIPT = SCRIPTS_DIR / "library_health_check.py"
REPAIR_SCRIPT = SCRIPTS_DIR / "library_repair.py"

# Ein Health-Scan gegen die reale Library kann laut LIBRARY_HEALTH.md
# mehrere Minuten dauern (insbesondere mit --measure-loudness, hier bewusst
# NICHT gesetzt - Doctor macht einen schnellen Tag-/Struktur-Scan, keine
# Loudness-Analyse). Grosszuegiger Timeout als Sicherheitsnetz gegen einen
# haengenden Subprozess, keine realistische Normalerwartung.
DEFAULT_TIMEOUT_SECONDS = 900.0

# Cover-Suchen laufen extern und pro Album/Track; ein ganzer Cover-Lauf ist
# deutlich laenger als ein Tag-Fix-Lauf. Nur Sicherheitsnetz gegen Haenger.
COVER_REPAIR_TIMEOUT_SECONDS = 3600.0

# MusicBrainz-Metadaten-Reparatur: eine Suche pro Datei bei ca. 1 Anfrage/s
# (Rate-Limit im MusicBrainzClient). Rund 1000 Dateien dauern 15-20 Minuten;
# der Timeout ist nur das aeusserste Sicherheitsnetz gegen einen Haenger.
METADATA_REPAIR_TIMEOUT_SECONDS = 10800.0

# Album-Konsistenz: EIN Album pro Lauf, rein lokal (kein Netzwerk). Nur
# Sicherheitsnetz gegen einen Haenger.
ALBUM_CONSISTENCY_TIMEOUT_SECONDS = 1800.0


@dataclass
class DoctorScanResult:
    """Ergebnis eines library_health_check.py-Subprozess-Laufs."""

    exit_code: Optional[int]
    report: Optional[Dict[str, Any]]
    stdout_tail: str = ""
    stderr_tail: str = ""
    timed_out: bool = False
    error_message: Optional[str] = None

    @property
    def success(self) -> bool:
        return self.exit_code == 0 and self.report is not None


@dataclass
class DoctorRepairResult:
    """Ergebnis eines library_repair.py --level SAFE_AUTOMATIC --apply-Laufs."""

    exit_code: Optional[int]
    stdout_tail: str = ""
    stderr_tail: str = ""
    timed_out: bool = False
    error_message: Optional[str] = None

    @property
    def success(self) -> bool:
        return self.exit_code == 0


async def _run_subprocess(
    cmd: list, timeout: float
) -> Tuple[Optional[int], str, str, Optional[str], bool]:
    """Gemeinsame Subprozess-Mechanik fuer beide Doctor-Laeufe. Gibt
    (returncode, stdout, stderr, error_message, timed_out) zurueck -
    error_message gesetzt heisst: kein returncode verfuegbar (Start-
    Fehler oder Timeout)."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as e:
        return None, "", "", f"Subprozess konnte nicht gestartet werden: {e}", False

    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(), timeout=timeout
        )
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return (
            None, "", "",
            f"Timeout nach {timeout:.0f}s - Prozess wurde beendet.",
            True,
        )

    stdout_text = stdout_bytes.decode("utf-8", errors="replace")
    stderr_text = stderr_bytes.decode("utf-8", errors="replace")
    return proc.returncode, stdout_text, stderr_text, None, False


async def run_health_scan(timeout: float = DEFAULT_TIMEOUT_SECONDS) -> DoctorScanResult:
    """Startet scripts/library_health_check.py als Subprozess (read-only,
    siehe docs/library/LIBRARY_HEALTH.md) und persistiert den vollstaendigen,
    bestehenden JSON-Report am selben, bereits etablierten Pfad wie die
    CLI selbst und die Library-Statistics-Ansicht
    (handlers/mugge_statistik_handler.py::handle_library_overview()):
    `Config.DATA_DIR / "library_health_report.json"`. Kein zweiter
    Report-Mechanismus, keine eigene Pfadlogik - derselbe Ausdruck wie an
    den beiden anderen Stellen, explizit statt implizit an den Subprozess
    uebergeben, damit dieser Aufrufer denselben Pfad kennt, an dem er
    danach liest.

    Loggt den vollstaendigen Ablauf unter dem Praefix "🏥 [DOCTOR]"
    (START -> SCAN -> REPORT -> SAVE -> SUMMARY), damit ein per Telegram
    gestarteter Scan in bot.log eindeutig nachvollziehbar ist - bei einem
    Fehler ist an der Log-Stelle erkennbar, an welchem Schritt der Ablauf
    abgebrochen ist. Kein Schritt wird als erfolgreich geloggt, der nicht
    tatsaechlich stattgefunden hat."""
    json_path = Path(Config.DATA_DIR) / "library_health_report.json"
    cmd = [sys.executable, str(HEALTH_CHECK_SCRIPT), "--json", str(json_path)]

    logger.info("🏥 [DOCTOR] Health-Scan gestartet")
    returncode, stdout_text, stderr_text, error_message, timed_out = (
        await _run_subprocess(cmd, timeout)
    )

    if error_message:
        logger.error(f"🏥 [DOCTOR] Health-Scan fehlgeschlagen (Subprozess-Start/Timeout): {error_message}")
        return DoctorScanResult(
            exit_code=None, report=None, timed_out=timed_out,
            error_message=error_message,
        )

    if returncode != 0:
        logger.error(
            f"🏥 [DOCTOR] Health-Scan fehlgeschlagen (Exit-Code {returncode}): "
            f"{stderr_text[-500:] or 'kein stderr'}"
        )
        return DoctorScanResult(
            exit_code=returncode, report=None,
            stdout_tail=stdout_text[-2000:], stderr_tail=stderr_text[-2000:],
        )

    logger.info("🏥 [DOCTOR] Health-Scan abgeschlossen")

    report: Optional[Dict[str, Any]] = None
    if json_path.exists():
        try:
            report = json.loads(json_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            logger.error(f"🏥 [DOCTOR] Report-Datei unlesbar nach Scan: {e}")
    else:
        logger.error(f"🏥 [DOCTOR] Report-Datei fehlt nach Scan (Exit-Code 0): {json_path}")

    if report is not None:
        logger.info(f"🏥 [DOCTOR] Report gespeichert: {json_path}")
        stats = report.get("statistics", {})
        health = report.get("health", {})
        sev = stats.get("issues_by_severity", {})
        issues_count = sev.get("ERROR", 0) + sev.get("WARNING", 0) + sev.get("CRITICAL", 0)
        logger.info(
            f"🏥 [DOCTOR] Score: {health.get('score')} | "
            f"Files: {stats.get('total_files')} | Issues: {issues_count}"
        )

    return DoctorScanResult(
        exit_code=returncode, report=report,
        stdout_tail=stdout_text[-2000:], stderr_tail=stderr_text[-2000:],
    )


async def run_safe_automatic_repair(
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> DoctorRepairResult:
    """Startet scripts/library_repair.py --level SAFE_AUTOMATIC --apply als
    Subprozess - bewusst NUR dieser eine, verlustfreie Level (siehe
    docs/library/LIBRARY_REPAIR.md §3: kein Netzwerk, kein Re-Encode). Alle
    externen/destruktiven Level (COVER/EXTERNAL_METADATA/
    LOUDNESS/DUPLICATE) bleiben ueber diesen Weg
    bewusst unerreichbar - das ist keine Vereinfachung, sondern dieselbe
    Sicherheitsgrenze, die --apply auch auf der Kommandozeile hat. Die
    Cover-Reparatur (ARTWORK_*) hat einen eigenen, getrennten Einstieg:
    run_cover_repair()."""
    cmd = [
        sys.executable, str(REPAIR_SCRIPT),
        "--level", "SAFE_AUTOMATIC", "--apply",
    ]

    logger.info("🔧 Starte SAFE_AUTOMATIC-Repair (Doctor)")
    returncode, stdout_text, stderr_text, error_message, timed_out = (
        await _run_subprocess(cmd, timeout)
    )

    if error_message:
        logger.error(f"❌ Repair-Subprozess-Fehler: {error_message}")
        return DoctorRepairResult(
            exit_code=None, timed_out=timed_out, error_message=error_message,
        )

    if returncode == 0:
        logger.info("✅ Repair-Lauf erfolgreich beendet")
    else:
        logger.warning(f"⚠️ Repair-Lauf beendet mit Exit-Code {returncode}")

    return DoctorRepairResult(
        exit_code=returncode,
        stdout_tail=stdout_text[-2000:], stderr_tail=stderr_text[-2000:],
    )


async def _run_level_repair_subprocess(
    *, level: str, artist: str, timeout: float, log_label: str,
) -> DoctorRepairResult:
    """Subprozess-Mechanik fuer run_level3_repair() (ARCH-033) -
    `scripts/library_repair.py --artist <artist> --level <level> --apply`.
    `filter_plan(artist=, level=)` in der CLI selbst sorgt dafuer, dass NUR
    die Kandidaten dieses Levels fuer diesen Artist ausgefuehrt werden
    (kein L1/Cover/Loudness-Seiteneffekt, siehe scripts/library_repair.py::
    main()). Die Parametrisierung nach Level ist ein Erbe von ARCH-033
    (frueher zusaetzlich L2, seit CC-LIB-FINAL entfernt).

    Bewusst Subprozess statt In-Process-Aufruf von
    executor.py::apply_external_metadata(): gleicher, bereits etablierter
    Pfad wie run_safe_automatic_repair() - ein Executor-Absturz bleibt vom
    Bot-Prozess isoliert."""
    cmd = [
        sys.executable, str(REPAIR_SCRIPT),
        "--artist", artist, "--level", level, "--apply",
    ]

    logger.info(f"🔧 Starte {log_label}-Repair (Telegram, ARCH-033) für Artist={artist}")
    returncode, stdout_text, stderr_text, error_message, timed_out = (
        await _run_subprocess(cmd, timeout)
    )

    if error_message:
        logger.error(f"❌ {log_label}-Repair-Subprozess-Fehler ({artist}): {error_message}")
        return DoctorRepairResult(
            exit_code=None, timed_out=timed_out, error_message=error_message,
        )

    if returncode == 0:
        logger.info(f"✅ {log_label}-Repair-Lauf für {artist} erfolgreich beendet")
    else:
        logger.warning(
            f"⚠️ {log_label}-Repair-Lauf für {artist} beendet mit Exit-Code {returncode}"
        )

    return DoctorRepairResult(
        exit_code=returncode,
        stdout_tail=stdout_text[-2000:], stderr_tail=stderr_text[-2000:],
    )


async def run_level3_repair(
    artist: str, timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> DoctorRepairResult:
    """Startet scripts/library_repair.py --artist <artist> --level
    EXTERNAL_METADATA --apply als Subprozess (ARCH-033) - Pro-Artist-
    Gegenstueck zu run_safe_automatic_repair() fuer MusicBrainz-IDs/ISRC.
    Rate-Limit (1 req/s) und Netzwerk-Fehlerbehandlung bleiben vollstaendig
    in MusicBrainzClient (unveraendert) - ein Timeout hier ist nur das
    aeusserste Sicherheitsnetz gegen einen haengenden Subprozess."""
    return await _run_level_repair_subprocess(
        level="EXTERNAL_METADATA", artist=artist, timeout=timeout, log_label="L3",
    )


async def run_cover_repair(
    report_path,
    issue_code: Optional[str] = None,
    timeout: float = COVER_REPAIR_TIMEOUT_SECONDS,
) -> DoctorRepairResult:
    """Startet scripts/library_repair.py als Subprozess fuer die Cover-
    Reparatur des Control Centers - IMMER mit `--report <report_path>`, damit
    `_load_or_scan_report()` den vorhandenen Report laedt statt einen neuen
    Health-Scan auszufuehren.

        ohne issue_code: --level COVER --cover-artwork-only --apply
        mit issue_code:  --level COVER --cover-artwork-only --issue <CODE> --apply

    `--cover-artwork-only` schaltet Album-Cover-Unify und den abschliessenden
    Verification-Scan der CLI ab (docs/library/LIBRARY_REPAIR.md §5a). Der Subprozess
    bleibt die Ausfuehrungsgrenze; apply_cover_repairs() laeuft nie im
    Control-Center-Prozess. Ein ungueltiger issue_code wird abgelehnt, bevor
    ein Prozess gestartet wird."""
    from services.library_repair.cover_repairs import HANDLED_ISSUE_CODES

    if issue_code is not None and issue_code not in HANDLED_ISSUE_CODES:
        raise ValueError(f"Ungueltiger Cover-Issue-Code: {issue_code!r}")

    cmd = [
        sys.executable, str(REPAIR_SCRIPT),
        "--report", str(report_path),
        "--level", "COVER", "--cover-artwork-only",
    ]
    if issue_code:
        cmd += ["--issue", issue_code]
    cmd.append("--apply")

    label = issue_code or "alle ARTWORK_*"
    logger.info(f"🔧 Starte Cover-Repair ({label}, Report-Snapshot, kein Health-Scan)")
    returncode, stdout_text, stderr_text, error_message, timed_out = (
        await _run_subprocess(cmd, timeout)
    )

    if error_message:
        logger.error(f"❌ Cover-Repair-Subprozess-Fehler: {error_message}")
        return DoctorRepairResult(
            exit_code=None, timed_out=timed_out, error_message=error_message,
        )

    if returncode == 0:
        logger.info("✅ Cover-Repair-Lauf beendet")
    else:
        logger.warning(f"⚠️ Cover-Repair-Lauf beendet mit Exit-Code {returncode}")

    return DoctorRepairResult(
        exit_code=returncode,
        stdout_tail=stdout_text[-2000:], stderr_tail=stderr_text[-2000:],
    )


async def run_metadata_repair(
    report_path,
    issue_code: Optional[str] = None,
    timeout: float = METADATA_REPAIR_TIMEOUT_SECONDS,
) -> DoctorRepairResult:
    """Startet scripts/library_repair.py als Subprozess fuer die MusicBrainz-
    Metadaten-Reparatur des Control Centers - IMMER mit `--report
    <report_path>` (kein Health-Scan):

        ohne issue_code: --level METADATA_REPAIR --metadata-repair-only --apply
        mit issue_code:  --metadata-repair-only --issue <CODE> --apply

    `--metadata-repair-only` beschraenkt die CLI auf META_MB_RECORDING_MISSING,
    META_MB_RELEASE_MISSING und META_ISRC_MISSING und schaltet den
    Verification-Health-Scan ab. Ein ungueltiger issue_code (auch
    META_TRACK_NUMBER_MISSING) wird abgelehnt, bevor ein Prozess startet."""
    from services.library_repair.external_metadata import HANDLED_ISSUE_CODES

    if issue_code is not None and issue_code not in HANDLED_ISSUE_CODES:
        raise ValueError(f"Ungueltiger Metadaten-Issue-Code: {issue_code!r}")

    cmd = [sys.executable, str(REPAIR_SCRIPT), "--report", str(report_path)]
    if issue_code:
        cmd += ["--metadata-repair-only", "--issue", issue_code]
    else:
        cmd += ["--level", "METADATA_REPAIR", "--metadata-repair-only"]
    cmd.append("--apply")

    label = issue_code or "alle drei MusicBrainz-Typen"
    logger.info(f"🔧 Starte Metadaten-Repair ({label}, Report-Snapshot, kein Health-Scan)")
    returncode, stdout_text, stderr_text, error_message, timed_out = (
        await _run_subprocess(cmd, timeout)
    )

    if error_message:
        logger.error(f"❌ Metadaten-Repair-Subprozess-Fehler: {error_message}")
        return DoctorRepairResult(
            exit_code=None, timed_out=timed_out, error_message=error_message,
        )

    if returncode == 0:
        logger.info("✅ Metadaten-Repair-Lauf beendet")
    else:
        logger.warning(f"⚠️ Metadaten-Repair-Lauf beendet mit Exit-Code {returncode}")

    return DoctorRepairResult(
        exit_code=returncode,
        stdout_tail=stdout_text[-2000:], stderr_tail=stderr_text[-2000:],
    )


async def run_album_consistency_repair(
    report_path,
    issue_code: str,
    release_id: Optional[str] = None,
    timeout: float = ALBUM_CONSISTENCY_TIMEOUT_SECONDS,
) -> DoctorRepairResult:
    """Startet scripts/library_repair.py als Subprozess fuer den Control-
    Center-Reiter "Album-Konsistenz" - IMMER mit `--report <report_path>`
    (Snapshot mit genau einem Album, kein Health-Scan):

        ALBUM_COVER_INCONSISTENT:
            --album-consistency-only --issue ALBUM_COVER_INCONSISTENT --apply
        ALBUM_RELEASE_ID_INCONSISTENT:
            --album-consistency-only --issue ALBUM_RELEASE_ID_INCONSISTENT
            --release-id <MBID> --apply

    `--album-consistency-only` begrenzt die CLI auf diese zwei Codes und
    schaltet den Verification-Scan ab. Ein anderer Code oder eine fehlende
    bzw. ueberfluessige Release-ID wird abgelehnt, bevor ein Prozess startet."""
    from services.library_repair.executor import ALBUM_COVER_CODES, RELEASE_ID_CODES

    if issue_code in RELEASE_ID_CODES:
        if not release_id:
            raise ValueError("Release-ID fehlt")
    elif issue_code in ALBUM_COVER_CODES:
        if release_id:
            raise ValueError("Release-ID ist bei ALBUM_COVER_INCONSISTENT nicht erlaubt")
    else:
        raise ValueError(f"Ungueltiger Album-Konsistenz-Issue-Code: {issue_code!r}")

    cmd = [
        sys.executable, str(REPAIR_SCRIPT), "--report", str(report_path),
        "--album-consistency-only", "--issue", issue_code,
    ]
    if release_id:
        cmd += ["--release-id", release_id]
    cmd.append("--apply")

    logger.info(f"🔧 Starte Album-Konsistenz-Repair ({issue_code}, Report-Snapshot, kein Health-Scan)")
    returncode, stdout_text, stderr_text, error_message, timed_out = (
        await _run_subprocess(cmd, timeout)
    )

    if error_message:
        logger.error(f"❌ Album-Konsistenz-Subprozess-Fehler: {error_message}")
        return DoctorRepairResult(
            exit_code=None, timed_out=timed_out, error_message=error_message,
        )

    if returncode == 0:
        logger.info("✅ Album-Konsistenz-Lauf beendet")
    else:
        logger.warning(f"⚠️ Album-Konsistenz-Lauf beendet mit Exit-Code {returncode}")

    return DoctorRepairResult(
        exit_code=returncode,
        stdout_tail=stdout_text[-2000:], stderr_tail=stderr_text[-2000:],
    )


BPM_REPAIR_TIMEOUT_SECONDS = 3600.0


async def run_bpm_repair(
    snapshot_path,
    *,
    library_root,
    dry_run: bool = False,
    timeout: float = BPM_REPAIR_TIMEOUT_SECONDS,
) -> DoctorRepairResult:
    """Startet scripts/library_repair.py als Subprozess fuer den Control-
    Center-Bereich Music Intelligence -> BPM Analyzer:

        --bpm-only --bpm-snapshot <snapshot> --library <root>
        --lock-held-by-caller (--apply | --dry-run)

    Der Snapshot enthaelt ausschliesslich die serverseitig validierten,
    ausdruecklich freigegebenen Schreibauftraege. Kein Health-Scan, kein
    Verification-Scan. Der Aufrufer (bpm_service) haelt den Repair-Lock."""
    cmd = [
        sys.executable, str(REPAIR_SCRIPT), "--bpm-only", "--bpm-snapshot", str(snapshot_path),
        "--library", str(library_root), "--lock-held-by-caller",
        "--dry-run" if dry_run else "--apply",
    ]
    logger.info("🎵 Starte BPM-Schreiblauf (Snapshot, kein Health-Scan)")
    returncode, stdout_text, stderr_text, error_message, timed_out = (
        await _run_subprocess(cmd, timeout)
    )
    if error_message:
        logger.error(f"❌ BPM-Subprozess-Fehler: {error_message}")
        return DoctorRepairResult(exit_code=None, timed_out=timed_out, error_message=error_message)
    if returncode != 0:
        logger.warning(f"⚠️ BPM-Schreiblauf beendet mit Exit-Code {returncode}")
    return DoctorRepairResult(
        exit_code=returncode, stdout_tail=stdout_text[-2000:], stderr_tail=stderr_text[-2000:],
    )
