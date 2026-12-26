"""Nebenwirkungsfreie Konsistenzanalyse der Mapping-Dateien.

Dieses Modul ist für CLI und Control Center importierbar:
- keine Verzeichnisse werden beim Import angelegt
- keine Logger oder FileHandler werden global initialisiert
- analyze() liest ausschließlich
- Whitelist wird ausschließlich gelesen
- keine automatischen Dateiänderungen
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import yaml

from services.mapping_check_genres import GENRE_CHECKS


CHECK_LABELS = {
    "case_preserve_vs_overrides": "case_preserve vs artist_overrides",
    "genre_filters_duplicates": "genre_filters — Duplikate",
    "featured_artists_bad_names": "featured_artists — kaputte Namen",
    "featured_artists_status": "featured_artists — Status/observations",
    "auto_learned_vs_manual": "auto_learned vs manual — Genre-Drift",
    "auto_learned_observed_with_manual": "OBSERVED mit manual-Alternative",
    "featured_artists_self_reference": "featured_artists — Selbstreferenz",
    "case_preserve_solo_group_mapping": "case_preserve — Solo→Gruppe",
    **{check: label for check, (label, _severity, _fn) in GENRE_CHECKS.items()},
}

# Schweregrad je Regel: "error" (wirkt falsch), "warning" (prüfen), "info" (Hinweis).
CHECK_SEVERITY = {
    "genre_filters_duplicates": "info",
    "featured_artists_status": "info",
    "auto_learned_observed_with_manual": "info",
    **{check: severity for check, (_label, severity, _fn) in GENRE_CHECKS.items()},
}


@dataclass(frozen=True)
class Finding:
    check: str
    label: str
    key: str
    message: str
    filename: str | None = None
    line: int | None = None
    whitelisted: bool = False
    severity: str = "warning"
    # Eintrag, nach dem die Verwaltungsseite suchen kann.
    subject: str | None = None
    # Vermerk zur Bestätigung: "deferred", "ignored" oder None (als gewollt bestätigt).
    decision: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CheckError:
    check: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class AnalysisResult:
    findings: tuple[Finding, ...]
    errors: tuple[CheckError, ...]
    whitelist_count: int
    open_count: int
    confirmed_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "findings": [item.to_dict() for item in self.findings],
            "errors": [item.to_dict() for item in self.errors],
            "summary": {
                "total": len(self.findings),
                "open": self.open_count,
                "confirmed": self.confirmed_count,
                "whitelist_entries": self.whitelist_count,
                "check_errors": len(self.errors),
            },
        }


def _read_yaml(mapping_dir: Path, filename: str) -> Any:
    path = mapping_dir / filename
    if not path.is_file():
        return None
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _read_json(mapping_dir: Path, filename: str) -> Any:
    path = mapping_dir / filename
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _mapping(data: Any, key: str) -> dict:
    if not isinstance(data, dict):
        return {}
    value = data.get(key, data)
    return value if isinstance(value, dict) else {}


def _list(data: Any) -> list:
    return data if isinstance(data, list) else []


def _whitelist_entries(path: Path | None) -> list[dict]:
    if path is None or not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Whitelist muss ein JSON-Objekt sein.")
    entries = data.get("confirmed", [])
    if not isinstance(entries, list):
        raise ValueError("Whitelist-Feld 'confirmed' muss eine Liste sein.")
    return [entry for entry in entries if isinstance(entry, dict)]


def _mark(finding: Finding, entries: list[dict]) -> Finding:
    """Übernimmt Bestätigung und Vermerk aus der Whitelist."""
    entry = next((e for e in entries if e.get("check") == finding.check and e.get("key") == finding.key), None)
    return finding if entry is None else replace(finding, whitelisted=True, decision=entry.get("reason"))


def _finding(check: str, key: str, message: str, filename: str | None = None) -> Finding:
    return Finding(
        check=check,
        label=CHECK_LABELS[check],
        key=str(key),
        message=message,
        filename=filename,
        severity=CHECK_SEVERITY.get(check, "warning"),
        subject=str(key),
    )


def _genre_check(check: str, check_fn):
    """Bindet eine Regel aus mapping_check_genres an das Befund-Format."""
    def run(mapping_dir: Path) -> list[Finding]:
        return [
            replace(
                _finding(check, raw.key, raw.message, raw.filename),
                line=raw.line,
                severity=raw.severity or CHECK_SEVERITY[check],
                subject=raw.key if raw.subject is None else raw.subject,
            )
            for raw in check_fn(mapping_dir)
        ]
    return run


def _check_case_preserve_vs_overrides(mapping_dir: Path) -> list[Finding]:
    cp = _mapping(_read_yaml(mapping_dir, "case_preserve.yaml"), "case_preserve")
    overrides = _read_json(mapping_dir, "artist_overrides.json") or {}
    if not isinstance(overrides, dict):
        overrides = {}

    cp_lower = {str(key).lower(): value for key, value in cp.items()}
    ov_lower = {str(key).lower(): value for key, value in overrides.items()}
    result = []

    for key in sorted(set(cp_lower) & set(ov_lower)):
        if cp_lower[key] != ov_lower[key]:
            result.append(_finding(
                "case_preserve_vs_overrides",
                key,
                f"'{key}': case_preserve → {cp_lower[key]!r} "
                f"vs overrides → {ov_lower[key]!r}",
                "case_preserve.yaml",
            ))
    return result


def _check_genre_filter_duplicates(mapping_dir: Path) -> list[Finding]:
    data = _read_yaml(mapping_dir, "genre_filters.yaml") or {}
    items = _list(data.get("IGNORE_SECONDARY", [])) if isinstance(data, dict) else []
    seen: dict[str, list] = {}

    for item in items:
        seen.setdefault(str(item).lower(), []).append(item)

    result = []
    for key, occurrences in sorted(seen.items()):
        if len(occurrences) > 1:
            result.append(_finding(
                "genre_filters_duplicates",
                f"{key}:{len(occurrences)}x",
                f"'{key}' — {len(occurrences)}x in IGNORE_SECONDARY",
                "genre_filters.yaml",
            ))
            result[-1] = replace(result[-1], subject=key)
    return result


def _check_featured_artists_bad_names(mapping_dir: Path) -> list[Finding]:
    data = _read_json(mapping_dir, "auto_learned_featured_artists.json") or {}
    featured = _mapping(data, "featured_artists")
    patterns = [
        (r" - ", "enthaelt ' - ' (Track-Trenner)"),
        (r"Type Beat", "'Type Beat' (YouTube-Producer-Kanal)"),
        (r"\bVEVO\b", "'VEVO' (YouTube-Kanal)"),
        (r"\bTopic\b", "'Topic' (YouTube-Auto-Channel)"),
        (r"\.", "enthaelt '.' (moegliche Fehl-Erkennung)"),
    ]
    result = []

    for name in sorted(featured):
        reason = None
        for pattern, description in patterns:
            if re.search(pattern, str(name)):
                reason = description
                break
        if reason is None and 0 < len(str(name).strip()) <= 2:
            reason = f"nur {len(str(name).strip())} Zeichen (zu kurz)"
        if reason:
            result.append(_finding(
                "featured_artists_bad_names",
                str(name),
                f"'{name}' — {reason}",
                "auto_learned_featured_artists.json",
            ))
    return result


def _check_featured_artists_status(mapping_dir: Path) -> list[Finding]:
    data = _read_json(mapping_dir, "auto_learned_featured_artists.json") or {}
    featured = _mapping(data, "featured_artists")
    result = []

    for name in sorted(featured):
        entry = featured[name]
        if not isinstance(entry, dict):
            continue
        status = str(entry.get("status", "")).upper()
        observations = entry.get("observations", 0)
        # Manuell im Control Center hochgestuft (manual_confidence_floor):
        # der Status ist dann bewusst hoeher als die Beobachtungszahl.
        if str(entry.get("manual_confidence_floor", "")).upper() == status:
            continue
        if status in ("LEARNED", "CONFIRMED") and (
            not isinstance(observations, int) or observations < 2
        ):
            result.append(_finding(
                "featured_artists_status",
                str(name),
                f"'{name}' — status={status} aber observations={observations}",
                "auto_learned_featured_artists.json",
            ))
    return result


def _manual_map(mapping_dir: Path) -> dict:
    data = _read_yaml(mapping_dir, "artist_genre.yaml") or {}
    return _mapping(data, "ARTIST_GENRE_MAP")


def _auto_genre_map(mapping_dir: Path) -> dict:
    data = _read_json(mapping_dir, "auto_learned_genre.json") or {}
    return _mapping(data, "ARTIST_GENRE_MAP")


def _check_auto_learned_vs_manual(
    mapping_dir: Path, *, observed_only: bool
) -> list[Finding]:
    manual = _manual_map(mapping_dir)
    manual_lower = {str(key).lower(): value for key, value in manual.items()}
    auto = _auto_genre_map(mapping_dir)
    result = []

    check = (
        "auto_learned_observed_with_manual"
        if observed_only else "auto_learned_vs_manual"
    )

    for name in sorted(auto):
        entry = auto[name]
        if not isinstance(entry, dict):
            continue

        confidence = str(entry.get("confidence", "")).upper()
        if observed_only:
            if confidence != "OBSERVED":
                continue
        elif confidence not in ("LEARNED", "CONFIRMED"):
            continue

        manual_entry = manual_lower.get(str(name).lower())
        if manual_entry is None:
            continue

        if isinstance(manual_entry, dict):
            manual_primary = manual_entry.get("primary", "")
        else:
            manual_primary = str(manual_entry)

        auto_primary = entry.get("primary", "")
        if manual_primary and auto_primary and manual_primary != auto_primary:
            status = "OBSERVED" if observed_only else confidence
            result.append(_finding(
                check,
                str(name),
                f"'{name}': auto={auto_primary!r} ({status}) "
                f"vs manual={manual_primary!r}",
                "auto_learned_genre.json",
            ))
    return result


def _check_featured_artists_self_reference(mapping_dir: Path) -> list[Finding]:
    data = _read_json(mapping_dir, "auto_learned_featured_artists.json") or {}
    featured = _mapping(data, "featured_artists")
    result = []

    for name in sorted(featured):
        entry = featured[name]
        if not isinstance(entry, dict):
            continue
        primaries = _list(entry.get("primary_artists", []))
        if str(name).lower() in {str(item).lower() for item in primaries}:
            result.append(_finding(
                "featured_artists_self_reference",
                str(name),
                f"'{name}' — erscheint in eigenen primary_artists",
                "auto_learned_featured_artists.json",
            ))
    return result


def _check_case_preserve_solo_group(mapping_dir: Path) -> list[Finding]:
    data = _read_yaml(mapping_dir, "case_preserve.yaml") or {}
    cp = _mapping(data, "case_preserve")
    result = []

    for key, value in sorted(cp.items()):
        if not isinstance(key, str) or not isinstance(value, str):
            continue
        if key.lower() == value.lower():
            continue
        if any(separator in value for separator in (" & ", "/", ",")):
            result.append(_finding(
                "case_preserve_solo_group_mapping",
                key,
                f"'{key}' → '{value}'",
                "case_preserve.yaml",
            ))
    return result


_CHECKS = (
    ("case_preserve_vs_overrides", _check_case_preserve_vs_overrides),
    ("genre_filters_duplicates", _check_genre_filter_duplicates),
    ("featured_artists_bad_names", _check_featured_artists_bad_names),
    ("featured_artists_status", _check_featured_artists_status),
    (
        "auto_learned_vs_manual",
        lambda path: _check_auto_learned_vs_manual(path, observed_only=False),
    ),
    (
        "auto_learned_observed_with_manual",
        lambda path: _check_auto_learned_vs_manual(path, observed_only=True),
    ),
    ("featured_artists_self_reference", _check_featured_artists_self_reference),
    ("case_preserve_solo_group_mapping", _check_case_preserve_solo_group),
    *((check, _genre_check(check, check_fn)) for check, (_label, _severity, check_fn) in GENRE_CHECKS.items()),
)


def analyze(
    mapping_dir: Path,
    whitelist_path: Path | None = None,
    checks: Collection[str] | None = None,
) -> AnalysisResult:
    """Führt alle Konsistenzprüfungen read-only aus; `checks` beschränkt sie auf die genannten.

    Fehler eines einzelnen Prüfbereichs stoppen die übrigen Prüfungen nicht.
    """
    mapping_dir = Path(mapping_dir)
    entries = _whitelist_entries(Path(whitelist_path) if whitelist_path else None)

    findings: list[Finding] = []
    errors: list[CheckError] = []

    for check_name, check_fn in _CHECKS:
        if checks is not None and check_name not in checks:
            continue
        try:
            findings.extend(check_fn(mapping_dir))
        except Exception as exc:
            errors.append(CheckError(check=check_name, message=str(exc)))

    marked = tuple(_mark(item, entries) for item in findings)

    confirmed = sum(item.whitelisted for item in marked)
    return AnalysisResult(
        findings=marked,
        errors=tuple(errors),
        # Entscheidungen der Genre-Analyse liegen in derselben Datei, zaehlen hier aber nicht.
        whitelist_count=sum(not str(e.get("check", "")).startswith("genre_analysis_") for e in entries),
        open_count=len(marked) - confirmed,
        confirmed_count=confirmed,
    )
