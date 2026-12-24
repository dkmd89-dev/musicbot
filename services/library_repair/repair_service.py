# services/library_repair/repair_service.py
# -*- coding: utf-8 -*-
"""
Repair MusicBot — Orchestrierungsservice (Aufgabe "Repair MusicBot", Teil C).

Verantwortlichkeit (Aufgabe Abschnitt 1/7):

    Findings lesen
    → Reparierbarkeit bestimmen
    → Repair Plan erstellen
    → Preview erzeugen
    → (Bestätigung verlangen — Telegram-/CLI-Schicht, nicht hier)
    → Repair Executor ausführen
    → Verification durchführen
    → Findings nach erfolgreicher Verification aktualisieren
    → Repair History speichern

Reine Orchestrierung um BEREITS BESTEHENDE Komponenten (Abschnitt 30) -
keine zweite Repair-Engine, kein zweiter Safety-/Rollback-Mechanismus:

    services/library_repair/doctor_runner.py::run_health_scan()/
        run_safe_automatic_repair()   — bereits gehärteter Subprozess-Pfad
                                         (derselbe, den MusicBot Doctor
                                         nutzt); der Scan-Aufruf triggert
                                         intern bereits den Findings-Merge
                                         (scripts/library_health_check.py).
    services/library_repair/planner.py::plan_repairs()/filter_plan()
                                       — bestehender, read-only Planner.
    services/library_repair/journal.py::RepairJournal
                                       — bestehende Repair-History-Quelle
                                         (append-only JSONL, ein Eintrag
                                         pro tatsächlich geänderter Datei).
    services/library_health/findings.py::FindingsRegistry
                                       — Status-Änderung AUSSCHLIESSLICH
                                         nach erfolgreicher Verification,
                                         NIE automatisch FALSE_POSITIVE
                                         (Abschnitt 39).

Über Telegram bewusst NUR SAFE_AUTOMATIC ausführbar - identische
Sicherheitsgrenze wie MusicBot Doctor (siehe
handlers/library_doctor_handler.py, docs/library/LIBRARY_REPAIR.md §3). Das Control
Center führt zusätzlich L3 pro Artist (execute_level3_repair()) und die
Cover-Reparatur der vier ARTWORK_*-Codes (execute_cover_repair(), arbeitet
auf dem gespeicherten Report ohne Health-Scan) aus. LOUDNESS/DUPLICATE/
EXTERNAL_METADATA außerhalb von L3 bleiben CLI-only. Repair MusicBot ist
KEINE Ausweitung dieser Grenzen, sondern eine reichhaltigere Oberfläche
(Plan/Preview/History/Statistik) für dieselben, bereits etablierten
Ausführungspfade.

Lock/Journal-Fenster/Run-Index/History/Statistik sind seit ARCH-032
Phase 3 (ADR-0004) nach services/library_repair/run_tracking.py
ausgelagert - geteilte Infrastruktur mit dem neuen Command-getriebenen
Maintenance-Flow (services/library_repair/maintenance_service.py). Diese
Datei re-exportiert die dort definierten Namen fuer Rueckwaertskompatibilitaet
bestehender Importe (z. B. handlers/repair_musicbot_handler.py).
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from config import Config
from logger import get_module_logger
from services.library_health.findings import (
    STATUS_OPEN,
    STATUS_RESOLVED,
    FindingsRegistry,
    generate_finding_id,
)
from services.library_health.findings import DEFAULT_FILENAME as FINDINGS_DEFAULT_FILENAME
from services.library_repair.cover_repairs import HANDLED_ISSUE_CODES as COVER_ARTWORK_CODES
from services.library_repair.external_metadata import HANDLED_ISSUE_CODES as EXTERNAL_MB_ISSUE_CODES
from services.library_repair.doctor_runner import (
    run_cover_repair,
    run_health_scan,
    run_metadata_repair,
    run_level3_repair,
    run_safe_automatic_repair,
)
from services.library_repair.models import RepairCandidate, RepairPlan
from services.library_repair.planner import filter_plan, plan_repairs
from services.library_repair.run_tracking import (
    KIND_REPAIR,
    RUNS_INDEX_FILENAME,
    LOCK_FILENAME,
    JOURNAL_FILENAME,
    STATUS_SUCCESS,
    STATUS_FAILED,
    STATUS_SKIPPED,
    STATUS_UNRESOLVED,
    RepairAlreadyRunningError,
    RepairServiceError,
    acquire_repair_lock,
    append_run_record,
    compute_repair_statistics,
    data_dir,
    is_repair_running,
    journal_path,
    load_repair_history,
    load_runs_index,
    lock_path,
    now_iso,
    read_journal_window,
    release_repair_lock,
    runs_index_path,
    write_json_atomic,
)

logger = get_module_logger("RepairService")


class HealthScanFailedError(RepairServiceError):
    """Der zugrunde liegende Health-Scan (Plan-Grundlage) ist fehlgeschlagen."""


def _findings_registry_path():
    return data_dir() / FINDINGS_DEFAULT_FILENAME


def _candidate_to_issue_dict(candidate: RepairCandidate) -> dict:
    """Bildet einen RepairCandidate auf dasselbe Dict-Schema ab, das
    generate_finding_id() erwartet (Issue.to_dict()-Schema) - RepairPlan
    trägt bewusst KEIN eigenes finding_id-Feld (Abschnitt 30: bestehende
    Modelle in services/library_repair/models.py bleiben unverändert),
    die Identität wird bei Bedarf aus denselben Feldern neu abgeleitet,
    die auch der Scanner für dasselbe Issue geliefert hat."""
    return {
        "issue_code": candidate.issue_code,
        "scope": candidate.scope,
        "artist": candidate.artist,
        "album": candidate.album,
        "title": candidate.title,
        "path": candidate.path,
        "related_files": candidate.related_files,
    }


def _open_issues(report: dict) -> list[dict]:
    """Filtert die (bereits vom Scan-Lauf Findings-annotierten) Issues auf
    aktuell OFFENE Befunde (Abschnitt 28/39) - Repair darf niemals
    FALSE_POSITIVE- oder bereits RESOLVED-Findings als Reparaturkandidaten
    anbieten. Ein Issue ohne 'finding_status'-Feld (Report ohne Findings-
    Integration) gilt als offen - identische Konvention wie
    report.py::_split_issues_by_finding_status()."""
    return [
        i for i in report.get("issues", [])
        if i.get("finding_status", STATUS_OPEN) == STATUS_OPEN
    ]


# ─────────────────────────────────────────────────────────────────────────
# Plan / Preview (Abschnitt 28/29/31/32)
# ─────────────────────────────────────────────────────────────────────────


async def build_repair_plan(*, scan_timeout: float = 900.0) -> RepairPlan:
    """Führt einen frischen, read-only Health-Scan aus (identischer,
    bereits gehärteter Subprozess-Pfad wie MusicBot Doctor - inkl. dem
    darin bereits integrierten Findings-Merge) und baut daraus einen
    RepairPlan AUSSCHLIESSLICH aus aktuell OFFENEN Findings (Abschnitt 28).

    Wirft HealthScanFailedError, wenn der Scan selbst fehlschlägt - kein
    Plan wird ohne einen tatsächlich erfolgreichen Scan erzeugt."""
    scan_result = await run_health_scan(timeout=scan_timeout)
    if not scan_result.success or scan_result.report is None:
        raise HealthScanFailedError(
            scan_result.error_message or f"Exit-Code {scan_result.exit_code}"
        )
    open_report = dict(scan_result.report)
    open_report["issues"] = _open_issues(scan_result.report)
    return plan_repairs(open_report)


def get_safe_automatic_candidates(plan: RepairPlan) -> list[RepairCandidate]:
    """Nur SAFE_AUTOMATIC ist über Telegram tatsächlich ausführbar
    (Abschnitt 34, identische Grenze wie MusicBot Doctor) - alle anderen
    Level werden im Plan zwar angezeigt (Abschnitt 29: nicht reparierbare/
    nicht-Telegram-ausführbare Findings müssen gekennzeichnet werden),
    aber nie automatisch gestartet."""
    return filter_plan(plan, level="SAFE_AUTOMATIC").candidates


@dataclass
class RepairPreview:
    """Read-only Vorschau (Abschnitt 32) - identifiziert Executor,
    betroffene Findings/Dateien und Safety-Level, OHNE etwas zu verändern."""

    level: str
    executor_components: list[str]
    candidates: list[RepairCandidate]
    affected_files: list[str]
    read_only: bool = True

    @property
    def candidate_count(self) -> int:
        return len(self.candidates)


def build_preview(candidates: list[RepairCandidate], *, level: str = "SAFE_AUTOMATIC") -> RepairPreview:
    """Reines Rendering-Dict aus bereits vorhandenen Plan-Daten - kein
    Dateisystemzugriff, keine Änderung (Abschnitt 32: 'Preview MUSS
    read-only sein')."""
    components = sorted({c.reuses_component for c in candidates if c.reuses_component})
    files = sorted({c.path for c in candidates if c.path})
    return RepairPreview(
        level=level, executor_components=components, candidates=list(candidates),
        affected_files=files,
    )


# ─────────────────────────────────────────────────────────────────────────
# Execute + Verification (Abschnitt 35/38/39/40/41)
# ─────────────────────────────────────────────────────────────────────────


def _wrote_to_disk(entry: dict) -> bool:
    """ARCH-033-F1 Fix (b), seit Finding #4/#6 für SAFE_AUTOMATIC und
    L3 gemeinsam: ein Journal-Eintrag zählt als tatsächliche Änderung
    auf der Platte bei SUCCESS/UNRESOLVED IMMER, bei jedem anderen Status
    (v. a. SKIPPED) zusätzlich wenn sha256_before != sha256_after
    (der frühere L2-Pfad markierte pro Issue-Code SKIPPED, obwohl die
    volle Pipeline andere Felder geschrieben haben konnte; L2 ist seit
    CC-LIB-FINAL entfernt, der defensive sha-Vergleich bleibt erhalten,
    siehe docs/library/LIBRARY_REPAIR.md §12/§5. Der sha-Vergleich fängt bewusst auch
    FAILED-mit-fehlgeschlagenem-Rollback ab - die Datei bleibt dabei real
    verändert). UNRESOLVED zählt als geändert, weil die Datei geschrieben
    wurde - nur die Verifikation schlug fehl (identische Definition wie
    scripts/library_repair.py::wrote_to_disk für den Navidrome-Scan)."""
    if entry.get("status") in (STATUS_SUCCESS, STATUS_UNRESOLVED):
        return True
    sha_before, sha_after = entry.get("sha256_before"), entry.get("sha256_after")
    return bool(sha_before) and bool(sha_after) and sha_before != sha_after


def _changed_files(entries: list) -> list:
    """Tatsächlich geänderte Dateien (siehe _wrote_to_disk()) - bewusst
    getrennt von affected_files (alle berührten Dateien, auch SKIPPED)."""
    return sorted({e.get("file") for e in entries if e.get("file") and _wrote_to_disk(e)})


def _process_error_message(repair_result, entries: list) -> Optional[str]:
    """ARCH-033-F1 Fix (c), seit Finding #5 auch für SAFE_AUTOMATIC: ein
    Subprozess, der VOR dem ersten Journal-Write abbricht
    (scripts/library_repair.py Exit-Code 2/3 - Report-Ladefehler/SCHWERER
    FEHLER), liefert weder Journal-Eintrag noch doctor_runner-
    error_message - ohne diesen Zweig würde das als leerer, harmloser
    Lauf angezeigt statt als Fehler."""
    if repair_result.error_message:
        return repair_result.error_message
    crashed_without_journal = (
        not entries and not repair_result.timed_out
        and repair_result.exit_code not in (0, None)
    )
    if not crashed_without_journal:
        return None
    stderr_tail = (repair_result.stderr_tail or "").strip()
    return (
        f"Repair-Subprozess beendete sich mit Exit-Code "
        f"{repair_result.exit_code} ohne Journal-Einträge."
        + (f" stderr: {stderr_tail[-500:]}" if stderr_tail else "")
    )


def _overall_status(
    status_counts: dict, *, exit_code: Optional[int], timed_out: bool,
    error_message: Optional[str],
) -> str:
    """Gemeinsamer Gesamtstatus für SAFE_AUTOMATIC und L3 (Findings
    #4/#5/#6): Prozess-Exit-Code + Journal-Einträge (+ Verifikation, die
    sich pro Eintrag bereits als UNRESOLVED niederschlägt) ergeben den
    Status. Ein vorhandenes Journal bedeutet NICHT automatisch Erfolg.

    - FAILED:     Timeout/Start-/Absturzfehler (error_message), ODER nur
                  FAILED ohne SUCCESS, ODER Exit-Code != 0 ohne jede
                  geschriebene Datei.
    - UNRESOLVED: Exit-Code != 0 (scripts/library_repair.py: 1 =
                  Verification-Regression - neue/gestiegene Issue-Codes -
                  oder Abbruch mitten im Lauf) trotz geschriebener
                  Einträge, ODER geschriebene Einträge ohne verifizierten
                  SUCCESS (nur UNRESOLVED). "Überprüfung nötig".
    - SUCCESS:    mindestens ein verifizierter SUCCESS bei Exit-Code 0
                  (einzelne FAILED/UNRESOLVED/SKIPPED bleiben in den
                  Zählern sichtbar - Partial-Success wie bisher).
    - SKIPPED:    nichts geschrieben, nichts fehlgeschlagen.
    """
    if timed_out or error_message:
        return STATUS_FAILED
    success = status_counts.get(STATUS_SUCCESS, 0)
    failed = status_counts.get(STATUS_FAILED, 0)
    unresolved = status_counts.get(STATUS_UNRESOLVED, 0)
    if exit_code not in (0, None):
        return STATUS_UNRESOLVED if (success or unresolved) else STATUS_FAILED
    if failed and not success:
        return STATUS_FAILED
    if success:
        return STATUS_SUCCESS
    if unresolved:
        return STATUS_UNRESOLVED
    return STATUS_SKIPPED


@dataclass
class RepairRunResult:
    repair_id: str
    status: str  # SUCCESS | UNRESOLVED | FAILED | SKIPPED (_overall_status())
    started_at: str
    finished_at: str
    candidates_total: int
    resolved_count: int
    status_counts: dict = field(default_factory=dict)
    affected_files: list = field(default_factory=list)
    entries: list = field(default_factory=list)
    error_message: Optional[str] = None
    # Production-Audit 2026-09-08 (Verification-Asymmetrie CLI vs. Telegram):
    # Issue-Codes, die NICHT von dieser Reparatur berührt wurden, aber nach
    # dem Verification-Scan MEHR offene Findings zeigen als davor - Signal
    # für eine unerwartete Nebenwirkung, analog zu scripts/library_repair.py
    # ::_verification_scan()'s regressed-Erkennung, hier zusätzlich pro
    # Issue-Code statt nur aggregiert über die ganze Library.
    regressed_issue_codes: list = field(default_factory=list)
    # Finding #4: tatsächlich geänderte Dateien (_changed_files()) - im
    # Gegensatz zu affected_files (alle berührten, auch SKIPPED).
    changed_files: list = field(default_factory=list)
    # Finding #5: Exit-Code des Repair-Subprozesses (None = kein Prozess
    # gestartet/kein Code verfügbar) - Präsentation weist bei != 0 auf
    # Verification-Regression/Abbruch hin.
    exit_code: Optional[int] = None

    @property
    def unresolved(self) -> int:
        return (self.status_counts or {}).get(STATUS_UNRESOLVED, 0)


async def execute_safe_automatic_repair(
    *, triggered_by: str, scan_timeout: float = 900.0,
) -> RepairRunResult:
    """Führt den bestehenden SAFE_AUTOMATIC-Executor-Pfad aus
    (doctor_runner.run_safe_automatic_repair(), identisch zu MusicBot
    Doctor) und markiert Findings ausschließlich nach erfolgreicher
    Verification als RESOLVED (Abschnitt 38/40) - niemals automatisch
    FALSE_POSITIVE (Abschnitt 39).

    Baut UNMITTELBAR vor der Ausführung einen komplett frischen Plan
    (Abschnitt 41: 'Stale Repair Plan') - es wird nie ein an anderer
    Stelle zuvor erzeugter Plan wiederverwendet, die Ausführung kann
    daher strukturell nicht auf einem veralteten Plan basieren.
    """
    acquire_repair_lock()
    try:
        started_at = now_iso()

        try:
            plan = await build_repair_plan(scan_timeout=scan_timeout)
        except HealthScanFailedError as e:
            return RepairRunResult(
                repair_id=str(uuid.uuid4()), status=STATUS_FAILED,
                started_at=started_at, finished_at=now_iso(),
                candidates_total=0, resolved_count=0,
                error_message=f"Health-Scan fehlgeschlagen: {e}",
            )

        safe_candidates = get_safe_automatic_candidates(plan)
        if not safe_candidates:
            return RepairRunResult(
                repair_id=str(uuid.uuid4()), status=STATUS_SKIPPED,
                started_at=started_at, finished_at=now_iso(),
                candidates_total=0, resolved_count=0,
            )

        pre_finding_ids = {
            generate_finding_id(_candidate_to_issue_dict(c)) for c in safe_candidates
        }
        issue_codes = sorted({c.issue_code for c in safe_candidates})
        # Baseline für die Regressionserkennung unten - kostenlos aus dem
        # bereits vorhandenen Plan abgeleitet (build_repair_plan() hat den
        # Scan bereits durchgeführt, kein zusätzlicher I/O nötig).
        pre_open_counts = Counter(c.issue_code for c in plan.candidates)

        jpath = journal_path()
        offset_before = jpath.stat().st_size if jpath.exists() else 0

        repair_result = await run_safe_automatic_repair(timeout=scan_timeout)

        offset_after = jpath.stat().st_size if jpath.exists() else offset_before
        entries = read_journal_window(offset_before, offset_after)
        status_counts = dict(Counter(e.get("status") for e in entries))
        finished_at = now_iso()

        # ── Verification (Abschnitt 38/40): erneuter Health-Scan ─────────
        resolved_ids: list[str] = []
        regressed_issue_codes: list[str] = []
        try:
            post_scan = await run_health_scan(timeout=scan_timeout)
        except Exception as e:  # noqa: BLE001
            logger.error(f"💥 Verification-Scan fehlgeschlagen: {e}", exc_info=True)
            post_scan = None

        if post_scan is not None and post_scan.success and post_scan.report is not None:
            post_open_ids = {
                i.get("finding_id") for i in post_scan.report.get("issues", [])
                if i.get("finding_status", STATUS_OPEN) == STATUS_OPEN
            }
            try:
                registry = FindingsRegistry(_findings_registry_path())
            except Exception as e:  # noqa: BLE001
                logger.error(f"💥 Findings-Registry nicht ladbar für Verification: {e}")
                registry = None

            if registry is not None:
                # Regressionserkennung (Production-Audit 2026-09-08): ein
                # Issue-Code, den diese Reparatur nicht berührt hat, aber
                # der nach dem Scan MEHR offene Findings zeigt als vorher,
                # ist ein Hinweis auf eine unerwartete Nebenwirkung. Vor dem
                # Resolve-Loop unten berechnet, damit das eigene Setzen von
                # RESOLVED die Zählung nicht verfälscht.
                post_open_counts = Counter(f.code for f in registry.get_open_findings())
                regressed_issue_codes.extend(sorted(
                    code for code, n in post_open_counts.items()
                    if code not in issue_codes and n > pre_open_counts.get(code, 0)
                ))
                for fid in pre_finding_ids:
                    finding = registry.get(fid)
                    if finding is None or finding.status != STATUS_OPEN:
                        continue
                    if fid in post_open_ids:
                        continue  # weiterhin erkannt -> NICHT verifiziert behoben
                    registry.review_finding(
                        fid, STATUS_RESOLVED, reviewed_by=f"repair:{triggered_by}",
                        note="Automatisch verifiziert nach SAFE_AUTOMATIC-Reparatur "
                             "(erneuter Health-Scan bestätigt Behebung).",
                    )
                    resolved_ids.append(fid)
                registry.save()

        repair_id = str(uuid.uuid4())
        affected_files = sorted({e.get("file") for e in entries if e.get("file")})
        changed_files = _changed_files(entries)
        error_message = _process_error_message(repair_result, entries)
        overall_status = _overall_status(
            status_counts, exit_code=repair_result.exit_code,
            timed_out=repair_result.timed_out, error_message=error_message,
        )

        append_run_record({
            "repair_id": repair_id,
            "started_at": started_at,
            "finished_at": finished_at,
            "triggered_by": triggered_by,
            "level": "SAFE_AUTOMATIC",
            "kind": KIND_REPAIR,
            "exit_code": repair_result.exit_code,
            "status": overall_status,
            "finding_ids": sorted(pre_finding_ids),
            "resolved_finding_ids": resolved_ids,
            "issue_codes": issue_codes,
            "status_counts": status_counts,
            "affected_files": affected_files,
            "changed_files": changed_files,
            "regressed_issue_codes": regressed_issue_codes,
        })

        return RepairRunResult(
            repair_id=repair_id, status=overall_status,
            started_at=started_at, finished_at=finished_at,
            candidates_total=len(pre_finding_ids), resolved_count=len(resolved_ids),
            status_counts=status_counts, affected_files=affected_files, entries=entries,
            error_message=error_message,
            regressed_issue_codes=regressed_issue_codes,
            changed_files=changed_files, exit_code=repair_result.exit_code,
        )
    finally:
        release_repair_lock()


# ─────────────────────────────────────────────────────────────────────────
# Level 3 — Pro-Artist-Reparatur (ARCH-033, ADR-0003/ADR-0004)
#
# Level 2 (METADATA_REPROCESSING) wurde in CC-LIB-FINAL entfernt (siehe
# docs/audits/CC-LIB-FINAL_PHASE_C_SERVICE_LAYER_AUDIT_2026-09-27.md); geblieben ist die Pro-Artist-
# Ausfuehrung von L3 (EXTERNAL_METADATA: nur MusicBrainz-IDs/ISRC
# nachtragen, ueberschreibt keine manuellen Tags). execute_safe_automatic_
# repair() oben bleibt unveraendert.
#
# Subprozess-Ausfuehrung (doctor_runner.run_level3_repair()) statt direktem
# In-Process-Aufruf von executor.py::apply_external_metadata() - bewusst
# beibehalten: gleicher, bereits gehaerteter Subprozess-Pfad wie
# run_safe_automatic_repair(); apply_external_metadata() laeuft weiterhin
# nur innerhalb des scripts/library_repair.py-Subprozesses.
# ─────────────────────────────────────────────────────────────────────────

_LEVEL_LABELS = {"l3": "EXTERNAL_METADATA"}


@dataclass
class LevelRepairResult:
    """Ergebnis eines Pro-Artist L3-Laufs (ARCH-033; L2 in CC-LIB-FINAL entfernt)."""

    repair_id: str
    artist: str
    level: str  # "l3"
    status: str  # SUCCESS | UNRESOLVED | FAILED | SKIPPED (_overall_status())
    started_at: str
    finished_at: str
    total: int
    success: int = 0
    failed: int = 0
    skipped: int = 0
    unresolved: int = 0
    resolved_count: int = 0
    entries: list = field(default_factory=list)
    affected_files: list = field(default_factory=list)
    # ARCH-033-F1: affected_files zaehlt ALLE beruehrten Dateien (auch
    # SKIPPED) und bleibt aus Kompatibilitaet unveraendert erhalten.
    # changed_files (_changed_files()) ist seit Finding #6 die einzige
    # "geaendert"-Quelle fuer Telegram UND Control Center (Job-Ergebnis).
    changed_files: list = field(default_factory=list)
    # Bewusst nie berechnet (ARCH-033): kein verlaessliches maschinenlesbares
    # Signal ueber die Subprozess-Grenze hinweg, wie viele Auto-Learn-
    # Mapping-Eintraege sich geaendert haben, ohne fragile Pfad-/Diff-
    # Heuristiken gegen mapping/auto_learned_*.json einzufuehren. Bleibt
    # None - der pauschale Preview-Hinweis (Auftrag §2) deckt die
    # eigentliche Anforderung ("Nutzer weiss, dass es passieren kann") ab.
    auto_learn_changed: Optional[int] = None
    rescan_triggered: bool = False
    error_message: Optional[str] = None
    # Finding #5: siehe RepairRunResult.exit_code.
    exit_code: Optional[int] = None


async def _execute_level_repair(
    level: str, artist: str, *, triggered_by: str, scan_timeout: float = 900.0,
) -> LevelRepairResult:
    """Implementierung fuer execute_level3_repair() - siehe dort fuer die
    oeffentliche API. `level` ist "l3" (intern gemappt auf den echten
    RepairLevel-Wert fuer filter_plan()). Die Parametrisierung nach Level
    bleibt bewusst erhalten (kleinster Schritt); L2 wurde in CC-LIB-FINAL
    entfernt."""
    repair_level = _LEVEL_LABELS[level]
    # Namens-Lookup im Modul-Globalstate zur AUFRUFZEIT (nicht ein beim
    # Import einmalig gebautes Dict!) - nur so wirkt
    # patch.object(rs, "run_level3_repair", ...) in
    # Tests (identisches Prinzip wie der bare-name-Aufruf von
    # run_safe_automatic_repair() oben in execute_safe_automatic_repair()).
    # Ein Dict mit frueh gebundenen Funktionsreferenzen wuerde Mocks
    # stillschweigend ignorieren und stattdessen den echten Subprozess
    # gegen die Produktions-Library starten.
    run_repair = globals()["run_level3_repair"]

    acquire_repair_lock()
    try:
        started_at = now_iso()
        repair_id = str(uuid.uuid4())

        # Stale-Plan-Schutz (ADR-0003/Abschnitt 41, identisch zu
        # execute_safe_automatic_repair()): immer ein frischer Scan+Plan
        # unmittelbar vor der Ausfuehrung.
        try:
            plan = await build_repair_plan(scan_timeout=scan_timeout)
        except HealthScanFailedError as e:
            return LevelRepairResult(
                repair_id=repair_id, artist=artist, level=level, status=STATUS_FAILED,
                started_at=started_at, finished_at=now_iso(), total=0,
                error_message=f"Health-Scan fehlgeschlagen: {e}",
            )

        candidates = filter_plan(plan, artist=artist, level=repair_level).candidates
        if not candidates:
            return LevelRepairResult(
                repair_id=repair_id, artist=artist, level=level, status=STATUS_SKIPPED,
                started_at=started_at, finished_at=now_iso(), total=0,
            )

        pre_finding_ids = {
            generate_finding_id(_candidate_to_issue_dict(c)) for c in candidates
        }
        issue_codes = sorted({c.issue_code for c in candidates})

        jpath = journal_path()
        offset_before = jpath.stat().st_size if jpath.exists() else 0

        repair_result = await run_repair(artist, timeout=scan_timeout)

        offset_after = jpath.stat().st_size if jpath.exists() else offset_before
        entries = read_journal_window(offset_before, offset_after)
        status_counts = dict(Counter(e.get("status") for e in entries))
        finished_at = now_iso()

        # ── Verification (identisch zu execute_safe_automatic_repair) ────
        resolved_ids: list[str] = []
        rescan_triggered = False
        if status_counts.get(STATUS_SUCCESS, 0) > 0:
            rescan_triggered = True
            try:
                post_scan = await run_health_scan(timeout=scan_timeout)
            except Exception as e:  # noqa: BLE001
                logger.error(f"💥 Verification-Scan fehlgeschlagen: {e}", exc_info=True)
                post_scan = None

            if post_scan is not None and post_scan.success and post_scan.report is not None:
                post_open_ids = {
                    i.get("finding_id") for i in post_scan.report.get("issues", [])
                    if i.get("finding_status", STATUS_OPEN) == STATUS_OPEN
                }
                try:
                    registry = FindingsRegistry(_findings_registry_path())
                except Exception as e:  # noqa: BLE001
                    logger.error(f"💥 Findings-Registry nicht ladbar für Verification: {e}")
                    registry = None

                if registry is not None:
                    for fid in pre_finding_ids:
                        finding = registry.get(fid)
                        if finding is None or finding.status != STATUS_OPEN:
                            continue
                        if fid in post_open_ids:
                            continue
                        registry.review_finding(
                            fid, STATUS_RESOLVED, reviewed_by=f"repair:{triggered_by}",
                            note=f"Automatisch verifiziert nach {repair_level}-Reparatur "
                                 "(erneuter Health-Scan bestätigt Behebung).",
                        )
                        resolved_ids.append(fid)
                    registry.save()

        affected_files = sorted({e.get("file") for e in entries if e.get("file")})
        # ARCH-033-F1 Fix (b)/(c) - seit Findings #4/#5 als gemeinsame
        # Helfer mit execute_safe_automatic_repair() geteilt.
        changed_files = _changed_files(entries)
        error_message = _process_error_message(repair_result, entries)
        overall_status = _overall_status(
            status_counts, exit_code=repair_result.exit_code,
            timed_out=repair_result.timed_out, error_message=error_message,
        )

        append_run_record({
            "repair_id": repair_id,
            "started_at": started_at,
            "finished_at": finished_at,
            "triggered_by": triggered_by,
            "level": repair_level,
            "kind": KIND_REPAIR,
            "artist": artist,
            "exit_code": repair_result.exit_code,
            "status": overall_status,
            "finding_ids": sorted(pre_finding_ids),
            "resolved_finding_ids": resolved_ids,
            "issue_codes": issue_codes,
            "status_counts": status_counts,
            "affected_files": affected_files,
            "changed_files": changed_files,
        })

        return LevelRepairResult(
            repair_id=repair_id, artist=artist, level=level, status=overall_status,
            started_at=started_at, finished_at=finished_at, total=len(candidates),
            success=status_counts.get(STATUS_SUCCESS, 0),
            failed=status_counts.get(STATUS_FAILED, 0),
            skipped=status_counts.get(STATUS_SKIPPED, 0),
            unresolved=status_counts.get(STATUS_UNRESOLVED, 0),
            resolved_count=len(resolved_ids),
            entries=entries, affected_files=affected_files, changed_files=changed_files,
            rescan_triggered=rescan_triggered,
            error_message=error_message, exit_code=repair_result.exit_code,
        )
    finally:
        release_repair_lock()


async def execute_level3_repair(
    artist: str, *, triggered_by: str, scan_timeout: float = 900.0,
) -> LevelRepairResult:
    """Pro-Artist L3-Reparatur (EXTERNAL_METADATA, ARCH-033/ADR-0003).
    Ruft scripts/library_repair.py --artist <artist> --level
    EXTERNAL_METADATA --apply als Subprozess auf (doctor_runner.
    run_level3_repair()) und nutzt denselben Lock/Journal/Run-Index wie
    SAFE_AUTOMATIC und die Library-Wartung (run_tracking.py, ADR-0004);
    Run-Record-`kind` bleibt "repair" (nicht "maintenance") - dies ist
    Finding-getriebene Reparatur, keine Command-getriebene Maintenance-
    Action. Netzwerk-/Rate-Limit-Fehler
    gegen MusicBrainz schlagen sichtbar als FAILED nieder (im Journal-
    Eintrag der jeweiligen Datei dokumentiert durch
    apply_external_metadata() selbst) - kein stilles SKIPPED."""
    return await _execute_level_repair(
        "l3", artist, triggered_by=triggered_by, scan_timeout=scan_timeout,
    )


# ─────────────────────────────────────────────────────────────────────────
# Cover-Reparatur (Control Center, Health-Reiter "Cover")
#
# Arbeitet AUSSCHLIESSLICH auf dem bereits gespeicherten Health-Report
# (Config.DATA_DIR/library_health_report.json) - kein build_repair_plan(),
# kein run_health_scan() weder vor noch nach dem Lauf, keine Verification-
# Scans. Die Findings-Registry wird nur gelesen, nie auf RESOLVED gesetzt:
# ohne frischen Scan gibt es keinen Beleg, dass ein Finding behoben ist.
# Ausfuehrung im Subprozess (doctor_runner.run_cover_repair()), der den
# vorhandenen Executor apply_cover_repairs() nutzt (Backup/Rollback/
# Per-Datei-Verifikation dort).
# ─────────────────────────────────────────────────────────────────────────

REPORT_FILENAME = "library_health_report.json"

COVER_REPAIR_NOTE = (
    "Die Cover-Reparatur wurde ausgeführt. Der gespeicherte Health-Report und "
    "die Findings werden erst beim nächsten manuell gestarteten Health-Scan "
    "aktualisiert."
)


class CoverReportMissingError(RepairServiceError):
    """Kein (lesbarer) gespeicherter Health-Report vorhanden."""


class CoverReportChangedError(RepairServiceError):
    """Der gespeicherte Report ist nicht mehr der, den die Vorschau gezeigt hat."""


class InvalidCoverIssueCodeError(RepairServiceError):
    """Issue-Code gehört nicht zu den vier unterstützten ARTWORK_*-Codes."""


def validate_cover_issue_code(issue_code: Optional[str]) -> Optional[str]:
    """None = alle vier ARTWORK_*-Codes; sonst muss der Code unterstützt sein."""
    if issue_code is not None and issue_code not in COVER_ARTWORK_CODES:
        raise InvalidCoverIssueCodeError(f"Ungültiger Cover-Issue-Code: {issue_code!r}")
    return issue_code


def report_path() -> Path:
    return data_dir() / REPORT_FILENAME


def load_stored_report() -> dict:
    """Liest den persistenten Report ohne Scan. Wirft CoverReportMissingError."""
    path = report_path()
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise CoverReportMissingError(
            "Kein gespeicherter Health-Report vorhanden oder lesbar. Bitte "
            "zuerst einen Health-Scan ausführen."
        ) from e


def stored_report_scanned_at(report: dict) -> Optional[str]:
    return (report.get("scan") or {}).get("completed_at") or None


def filter_open_cover_issues(report: dict, issue_code: Optional[str] = None) -> list[dict]:
    """Offene ARTWORK_*-Issues des Reports. Offen heißt: Report-Status OPEN
    UND (falls vorhanden) in der aktuellen Findings-Registry noch OPEN - ein
    nach dem Scan akzeptiertes/aufgelöstes Finding wird so nicht mehr als
    Kandidat angeboten. Findings, die die Registry nicht kennt, gelten nach
    Report-Stand. Die Registry wird nur gelesen."""
    validate_cover_issue_code(issue_code)
    wanted = {issue_code} if issue_code else set(COVER_ARTWORK_CODES)
    open_issues = [i for i in _open_issues(report) if i.get("issue_code") in wanted]
    if not open_issues:
        return []
    return _drop_non_open_in_registry(open_issues)


def _drop_non_open_in_registry(open_issues: list[dict]) -> list[dict]:
    """Entfernt Issues, deren Finding in der aktuellen Registry nicht mehr
    OPEN ist (nur lesen). Unbekannte Findings gelten nach Report-Stand."""
    try:
        registry = FindingsRegistry(_findings_registry_path())
    except Exception as e:  # noqa: BLE001
        raise RepairServiceError(f"Findings-Registry nicht lesbar: {e}") from e
    result = []
    for issue in open_issues:
        finding = registry.get(generate_finding_id(issue))
        if finding is not None and finding.status != STATUS_OPEN:
            continue
        result.append(issue)
    return result


def select_cover_candidates(
    report: dict, issue_code: Optional[str] = None,
) -> list[RepairCandidate]:
    """Plan-Kandidaten für die Cover-Reparatur (Preview und Ausführung nutzen
    dieselbe Auswahl)."""
    return _candidates_from_issues(report, filter_open_cover_issues(report, issue_code))


_TRACK_PREFIX_RE = re.compile(r"^\s*\d{1,3}(?:[-.]\d{1,3})?\s*[-._]\s*")


def _title_from_filename(filename: str) -> Optional[str]:
    """Titel aus einem Library-Dateinamen („13 - Muss weh tun.m4a“)."""
    stem = Path(filename).stem
    title = _TRACK_PREFIX_RE.sub("", stem).strip()
    return title or None


def cover_display_metadata(report: dict) -> dict[str, tuple[Optional[str], Optional[str]]]:
    """Artist/Titel je Dateipfad für die Cover-Vorschau (nur Anzeige).

    ARTWORK_*-Issues tragen im Report kein artist/title (leer bei
    ARTWORK_NON_SQUARE). Der Abschnitt `files` des GESPEICHERTEN Reports
    kennt die Tags je `relative_path`; fehlen sie dort, wird Artist aus dem
    Artist-Verzeichnis und Titel aus dem Dateinamen abgeleitet. Kein Scan,
    kein Dateizugriff — reine Auswertung des geladenen Reports.
    """
    out: dict[str, tuple[Optional[str], Optional[str]]] = {}
    for f in report.get("files") or []:
        rel = f.get("relative_path")
        if not rel:
            continue
        artist = f.get("artist") or f.get("album_artist") or f.get("artist_directory")
        title = f.get("title") or _title_from_filename(f.get("filename") or rel)
        out[rel] = (artist, title)
    return out


def _candidates_from_issues(report: dict, issues: list[dict]) -> list[RepairCandidate]:
    cover_report = dict(report)
    cover_report["issues"] = issues
    return list(plan_repairs(cover_report).candidates)


@dataclass
class CoverRepairResult:
    repair_id: str
    status: str  # SUCCESS | UNRESOLVED | FAILED | SKIPPED (_overall_status())
    started_at: str
    finished_at: str
    issue_code: Optional[str]
    candidates_total: int
    success: int = 0
    failed: int = 0
    skipped: int = 0
    unresolved: int = 0
    entries: list = field(default_factory=list)
    affected_files: list = field(default_factory=list)
    changed_files: list = field(default_factory=list)
    exit_code: Optional[int] = None
    error_message: Optional[str] = None
    stdout_tail: str = ""
    stderr_tail: str = ""
    note: str = COVER_REPAIR_NOTE


async def execute_cover_repair(
    *, report_scanned_at: str, issue_code: Optional[str] = None,
    triggered_by: str, timeout: Optional[float] = None,
) -> CoverRepairResult:
    """Führt die Cover-Reparatur auf dem gespeicherten Report aus (alle vier
    ARTWORK_*-Typen oder genau `issue_code`). Kein Health-Scan, keine
    Findings-Statusänderung.

    Ablauf: Lock → Report laden → Zeitstempel gegen die Vorschau prüfen →
    Snapshot (nur die ausgewählten offenen Issues) in temporäre Datei →
    Subprozess mit --report → Journal-Fenster auswerten → Run-Record.
    Lock und Snapshot-Datei werden in jedem Fall freigegeben/entfernt."""
    validate_cover_issue_code(issue_code)
    acquire_repair_lock()
    snapshot_path: Optional[Path] = None
    try:
        started_at = now_iso()
        repair_id = str(uuid.uuid4())

        report = load_stored_report()
        if report_scanned_at != stored_report_scanned_at(report):
            raise CoverReportChangedError(
                "Der gespeicherte Report hat sich seit der Vorschau geändert. "
                "Bitte die Vorschau aktualisieren."
            )

        issues = filter_open_cover_issues(report, issue_code)
        candidates = _candidates_from_issues(report, issues)
        if not candidates:
            return CoverRepairResult(
                repair_id=repair_id, status=STATUS_SKIPPED, started_at=started_at,
                finished_at=now_iso(), issue_code=issue_code, candidates_total=0,
                note="Keine offenen Cover-Kandidaten im gespeicherten Report.",
            )

        snapshot = dict(report)
        snapshot["issues"] = issues
        fd, tmp_name = tempfile.mkstemp(
            prefix="cover_repair_report_", suffix=".json", dir=str(data_dir()),
        )
        snapshot_path = Path(tmp_name)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, ensure_ascii=False)

        pre_finding_ids = {
            generate_finding_id(_candidate_to_issue_dict(c)) for c in candidates
        }
        issue_codes = sorted({c.issue_code for c in candidates})

        jpath = journal_path()
        offset_before = jpath.stat().st_size if jpath.exists() else 0

        run_kwargs = {} if timeout is None else {"timeout": timeout}
        repair_result = await run_cover_repair(snapshot_path, issue_code, **run_kwargs)

        offset_after = jpath.stat().st_size if jpath.exists() else offset_before
        entries = read_journal_window(offset_before, offset_after)
        status_counts = dict(Counter(e.get("status") for e in entries))
        finished_at = now_iso()

        affected_files = sorted({e.get("file") for e in entries if e.get("file")})
        changed_files = _changed_files(entries)
        error_message = _process_error_message(repair_result, entries)
        overall_status = _overall_status(
            status_counts, exit_code=repair_result.exit_code,
            timed_out=repair_result.timed_out, error_message=error_message,
        )

        append_run_record({
            "repair_id": repair_id,
            "started_at": started_at,
            "finished_at": finished_at,
            "triggered_by": triggered_by,
            "level": "COVER",
            "kind": KIND_REPAIR,
            "exit_code": repair_result.exit_code,
            "status": overall_status,
            "finding_ids": sorted(pre_finding_ids),
            "resolved_finding_ids": [],
            "issue_codes": issue_codes,
            "status_counts": status_counts,
            "affected_files": affected_files,
            "changed_files": changed_files,
        })

        return CoverRepairResult(
            repair_id=repair_id, status=overall_status, started_at=started_at,
            finished_at=finished_at, issue_code=issue_code,
            candidates_total=len(candidates),
            success=status_counts.get(STATUS_SUCCESS, 0),
            failed=status_counts.get(STATUS_FAILED, 0),
            skipped=status_counts.get(STATUS_SKIPPED, 0),
            unresolved=status_counts.get(STATUS_UNRESOLVED, 0),
            entries=entries, affected_files=affected_files,
            changed_files=changed_files, exit_code=repair_result.exit_code,
            error_message=error_message,
            stdout_tail=repair_result.stdout_tail, stderr_tail=repair_result.stderr_tail,
        )
    finally:
        if snapshot_path is not None:
            snapshot_path.unlink(missing_ok=True)
        release_repair_lock()


# ─────────────────────────────────────────────────────────────────────────
# Metadaten-Reparatur (Control Center, Health-Reiter "Musicbrainz")
#
# Gleiches Muster wie die Cover-Reparatur: nur der gespeicherte Report, kein
# Health-Scan vor/nach dem Lauf, Findings-Registry nur gelesen. Ausgefuehrt
# wird im Subprozess (doctor_runner.run_metadata_repair()) der bestehende
# Executor apply_external_metadata(); die Gruppierung auf Dateiebene (eine
# MusicBrainz-Suche pro Datei) bleibt dort erhalten.
# META_TRACK_NUMBER_MISSING ist bewusst NICHT enthalten.
# ─────────────────────────────────────────────────────────────────────────

METADATA_ISSUE_CODES = frozenset(EXTERNAL_MB_ISSUE_CODES)

METADATA_REPAIR_NOTE = (
    "Die Metadaten-Reparatur wurde ausgeführt. Der gespeicherte Health-Report "
    "und die Findings werden erst beim nächsten manuell gestarteten "
    "Health-Scan aktualisiert."
)


class InvalidMetadataIssueCodeError(RepairServiceError):
    """Issue-Code gehört nicht zu den drei unterstützten MusicBrainz-Codes."""


def validate_metadata_issue_code(issue_code: Optional[str]) -> Optional[str]:
    """None = alle drei Codes; sonst muss der Code unterstützt sein
    (META_TRACK_NUMBER_MISSING wird abgelehnt)."""
    if issue_code is not None and issue_code not in METADATA_ISSUE_CODES:
        raise InvalidMetadataIssueCodeError(
            f"Ungültiger Metadaten-Issue-Code: {issue_code!r}"
        )
    return issue_code


def filter_open_metadata_issues(report: dict, issue_code: Optional[str] = None) -> list[dict]:
    """Offene MusicBrainz-Issues des Reports (Report-Status OPEN und, falls
    bekannt, in der aktuellen Registry noch OPEN). Nur lesen."""
    validate_metadata_issue_code(issue_code)
    wanted = {issue_code} if issue_code else set(METADATA_ISSUE_CODES)
    open_issues = [i for i in _open_issues(report) if i.get("issue_code") in wanted]
    if not open_issues:
        return []
    return _drop_non_open_in_registry(open_issues)


def select_metadata_candidates(
    report: dict, issue_code: Optional[str] = None,
) -> list[RepairCandidate]:
    """Plan-Kandidaten der Metadaten-Reparatur (Preview und Ausführung
    nutzen dieselbe Auswahl)."""
    cands = _candidates_from_issues(report, filter_open_metadata_issues(report, issue_code))
    return [c for c in cands if c.issue_code in METADATA_ISSUE_CODES]


@dataclass
class MetadataRepairResult:
    repair_id: str
    status: str  # SUCCESS | UNRESOLVED | FAILED | SKIPPED (_overall_status())
    started_at: str
    finished_at: str
    issue_code: Optional[str]
    candidates_total: int
    success: int = 0
    failed: int = 0
    skipped: int = 0
    unresolved: int = 0
    entries: list = field(default_factory=list)
    affected_files: list = field(default_factory=list)
    changed_files: list = field(default_factory=list)
    exit_code: Optional[int] = None
    error_message: Optional[str] = None
    stdout_tail: str = ""
    stderr_tail: str = ""
    note: str = METADATA_REPAIR_NOTE


async def execute_metadata_repair(
    *, report_scanned_at: str, issue_code: Optional[str] = None,
    triggered_by: str, timeout: Optional[float] = None,
) -> MetadataRepairResult:
    """Führt die MusicBrainz-Metadaten-Reparatur auf dem gespeicherten Report
    aus (alle drei Typen oder genau `issue_code`). Kein Health-Scan, keine
    Findings-Statusänderung.

    Ablauf wie execute_cover_repair(): Lock → Report laden → Zeitstempel
    gegen die Vorschau prüfen → Snapshot (nur die ausgewählten offenen
    Issues) in temporäre Datei → Subprozess mit --report → Journal-Fenster →
    Run-Record. Lock und Snapshot werden in jedem Fall freigegeben/entfernt."""
    validate_metadata_issue_code(issue_code)
    acquire_repair_lock()
    snapshot_path: Optional[Path] = None
    try:
        started_at = now_iso()
        repair_id = str(uuid.uuid4())

        report = load_stored_report()
        if report_scanned_at != stored_report_scanned_at(report):
            raise CoverReportChangedError(
                "Der gespeicherte Report hat sich seit der Vorschau geändert. "
                "Bitte die Vorschau aktualisieren."
            )

        issues = filter_open_metadata_issues(report, issue_code)
        candidates = _candidates_from_issues(report, issues)
        if not candidates:
            return MetadataRepairResult(
                repair_id=repair_id, status=STATUS_SKIPPED, started_at=started_at,
                finished_at=now_iso(), issue_code=issue_code, candidates_total=0,
                note="Keine offenen Metadaten-Kandidaten im gespeicherten Report.",
            )

        snapshot = dict(report)
        snapshot["issues"] = issues
        fd, tmp_name = tempfile.mkstemp(
            prefix="metadata_repair_report_", suffix=".json", dir=str(data_dir()),
        )
        snapshot_path = Path(tmp_name)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, ensure_ascii=False)

        pre_finding_ids = {
            generate_finding_id(_candidate_to_issue_dict(c)) for c in candidates
        }
        issue_codes = sorted({c.issue_code for c in candidates})

        jpath = journal_path()
        offset_before = jpath.stat().st_size if jpath.exists() else 0

        run_kwargs = {} if timeout is None else {"timeout": timeout}
        repair_result = await run_metadata_repair(snapshot_path, issue_code, **run_kwargs)

        offset_after = jpath.stat().st_size if jpath.exists() else offset_before
        entries = read_journal_window(offset_before, offset_after)
        status_counts = dict(Counter(e.get("status") for e in entries))
        finished_at = now_iso()

        affected_files = sorted({e.get("file") for e in entries if e.get("file")})
        changed_files = _changed_files(entries)
        error_message = _process_error_message(repair_result, entries)
        overall_status = _overall_status(
            status_counts, exit_code=repair_result.exit_code,
            timed_out=repair_result.timed_out, error_message=error_message,
        )

        append_run_record({
            "repair_id": repair_id,
            "started_at": started_at,
            "finished_at": finished_at,
            "triggered_by": triggered_by,
            "level": "METADATA",
            "kind": KIND_REPAIR,
            "exit_code": repair_result.exit_code,
            "status": overall_status,
            "finding_ids": sorted(pre_finding_ids),
            "resolved_finding_ids": [],
            "issue_codes": issue_codes,
            "status_counts": status_counts,
            "affected_files": affected_files,
            "changed_files": changed_files,
        })

        return MetadataRepairResult(
            repair_id=repair_id, status=overall_status, started_at=started_at,
            finished_at=finished_at, issue_code=issue_code,
            candidates_total=len(candidates),
            success=status_counts.get(STATUS_SUCCESS, 0),
            failed=status_counts.get(STATUS_FAILED, 0),
            skipped=status_counts.get(STATUS_SKIPPED, 0),
            unresolved=status_counts.get(STATUS_UNRESOLVED, 0),
            entries=entries, affected_files=affected_files,
            changed_files=changed_files, exit_code=repair_result.exit_code,
            error_message=error_message,
            stdout_tail=repair_result.stdout_tail, stderr_tail=repair_result.stderr_tail,
        )
    finally:
        if snapshot_path is not None:
            snapshot_path.unlink(missing_ok=True)
        release_repair_lock()
