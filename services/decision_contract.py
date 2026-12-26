# services/decision_contract.py
# -*- coding: utf-8 -*-
"""Gemeinsamer Vertrag der Entscheidungsdialoge: Empfehlung, Optionen und Begründungspflicht.

Jeder Befund (YAML, JSON, Konsistenz, Genre-Analyse) liefert dieselbe Struktur. Die Empfehlung
entsteht hier im Backend aus festen Regeln; Oberflächen zeigen sie nur an. Sie wird nie
automatisch ausgeführt. Trifft keine fachliche Regel, ist das als Fallback gekennzeichnet.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

# Sicherheit der Empfehlung
RULE, HEURISTIC, FALLBACK, NONE = "rule", "heuristic", "fallback", "none"

# Was eine Option verändert. Jede Art schreibt nur an ihrer eigenen Stelle:
NOOP = "noop"  # nur Whitelist, keine Mapping-Datei
IGNORE = "ignore"  # nur Whitelist, Befund gilt als belanglos
MUTATE_MANUAL = "mutate_manual"  # manuell gepflegte Artist-Dateien
MUTATE_AUTO = "mutate_auto"  # gelernte Daten
DELETE_AUTO = "delete_auto"  # Datensatz in auto_learned_genre.json
MUTATE_GENRE = "mutate_genre"  # Genre-Dateien

DEFER = "defer"
MAX_REASON_LENGTH = 500


class DecisionError(ValueError):
    """Die Entscheidung ist ungültig oder ließ sich nicht ausführen."""


class DecisionConflictError(DecisionError):
    """Befund oder Daten haben sich seit der Anzeige geändert; es wurde nichts geschrieben."""


class DecisionReasonError(DecisionError):
    """Die gewählte Option verlangt eine Begründung."""


@dataclass(frozen=True)
class Diff:
    before: str
    after: str


@dataclass(frozen=True)
class Option:
    """Eine wählbare Option.

    `run` sagt, wie sie ausgeführt wird: `execute` (Entscheidungs-Endpunkt), `genre-decision`,
    `solution` (Vorschau der Genre-Analyse), `artist-editor`, `link` oder `none`.
    """

    id: str
    label: str
    kind: str
    effect: str
    diff: Diff
    run: Dict[str, Any]
    badge: str = "Neutral"
    destructive: bool = False
    requires_reason: bool = False
    blocked: Optional[str] = None


@dataclass(frozen=True)
class Decision:
    finding_type: str
    severity: str
    subject: str
    sources: List[str]
    etag: str
    recommended_option_id: str
    confidence: str
    is_fallback: bool
    reason: str
    rule_trace: List[str]
    options: List[Option] = field(default_factory=list)

    def option(self, option_id: str) -> Optional[Option]:
        return next((option for option in self.options if option.id == option_id), None)


def _finish(option: Option, recommended: str, confidence: str) -> Option:
    """Badge und Begründungspflicht; beides folgt für alle Befunde derselben Regel.

    Eine Begründung verlangen destruktive Optionen und „Ignorieren“. Wer gegen eine
    regelbasierte Empfehlung einen Befund ohne Korrektur schließt, muss das ebenfalls
    begründen. Zurückstellen schließt nichts ab und bleibt frei. Eine Option kann die
    Begründung auch selbst verlangen, wenn ihre Regel unabhängig von der Empfehlung gilt.
    """
    is_recommended = option.id == recommended
    closes_unfixed = option.kind == NOOP and option.id != DEFER and option.run["via"] != "none"
    required = (option.requires_reason or option.destructive or option.kind == IGNORE
                or (closes_unfixed and confidence == RULE and not is_recommended))
    if is_recommended:
        badge = "★ Empfohlen"
    elif option.destructive:
        badge = "Destruktiv"
    elif option.id == DEFER:
        badge = "Temporär"
    elif option.kind == IGNORE or required:
        badge = "Vorsicht"
    else:
        badge = "Neutral"
    return replace(option, badge=badge, requires_reason=required)


def build_decision(
    *, finding_type: str, severity: str, subject: str, sources: Iterable[str], etag: str, recommended: str,
    confidence: str, reason: str, rule_trace: Iterable[str], options: Iterable[Option],
) -> Decision:
    """Setzt den Vertrag zusammen und sorgt dafür, dass die Empfehlung wählbar ist."""
    options = [_finish(option, recommended, confidence) for option in options]
    if not any(option.id == recommended and not option.blocked for option in options):
        raise ValueError(f"Empfohlene Option {recommended!r} ist nicht wählbar.")
    return Decision(
        finding_type, severity, subject, list(sources), etag, recommended, confidence, confidence == FALLBACK,
        reason, list(rule_trace), options)


def check_reason(option: Option, reason: object) -> str:
    """Bereinigte Begründung; fehlt eine vorgeschriebene oder ist sie zu lang, ein Fehler."""
    text = " ".join(reason.split()) if isinstance(reason, str) else ""
    if option.requires_reason and not text:
        raise DecisionReasonError(f"„{option.label}“ verlangt eine Begründung.")
    if len(text) > MAX_REASON_LENGTH:
        raise DecisionReasonError(f"Die Begründung darf höchstens {MAX_REASON_LENGTH} Zeichen haben.")
    return text


def files_etag(mapping_dir: Path, filenames: Iterable[str]) -> str:
    """Fingerabdruck der Quelldateien. Fehlende Dateien zählen mit, damit ihr Auftauchen auffällt."""
    digest = hashlib.sha256()
    for name in sorted(set(filenames)):
        path = Path(mapping_dir) / name
        digest.update(name.encode("utf-8") + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest() if path.is_file() else b"-")
    return digest.hexdigest()
