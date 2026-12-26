# services/mapping_decisions.py
# -*- coding: utf-8 -*-
"""Entscheidungsdialoge zu YAML-, JSON- und Konsistenzbefunden und ihre Ausführung.

Beschreiben und Ausführen verwenden dieselbe Berechnung: Vor jedem Schreiben entsteht der Befund
neu aus dem aktuellen Dateistand. Weicht er von der Anzeige ab, wird nichts geschrieben. Die
Schreibwege selbst sind die vorhandenen Services mit Sperre, Backup und atomarem Schreiben.
"""

from __future__ import annotations

from dataclasses import replace
from functools import cached_property
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from services import decision_contract as dc
from services import mapping_admin as ma
from services import mapping_check_actions as actions
from services.genre_candidates import Suggestion, suggest
from services.learn_genre_actions import (
    LearnGenreActionError, LearnGenreConflictError, delete_learned_genre, get_learn_genre_etag,
)
from services.library_repair.genre import (
    GenreDomainError, GenreMappingConflictError, apply_manual_genre_mapping, get_genre_mapping,
)
from services.mapping_check_consistency import _auto_genre_map, _manual_map, analyze
from services.mapping_check_genres import DUPLICATE, UNKNOWN, alias_targets, load_genres
from services.mapping_check_guidance import MANUAL_PRIORITY_CHECKS, describe_finding

LEARNED_ORPHAN = "learned_genre_orphan"
ARTIST_REFERENCE = "artist_genre_reference"
_EDITABLE = ("OBSERVED", "LEARNED")
_DELETABLE = (*_EDITABLE, "CONFIRMED")
_RESTART = "Wirkt erst nach einem Bot-Neustart."


class _Fix(NamedTuple):
    """Korrektur eines Befunds in der zuständigen Verwaltung."""

    label: str
    kind: str
    confidence: str
    reason: str
    recommended: str = "edit"


_FIXES: Dict[str, _Fix] = {
    "case_preserve_vs_overrides": _Fix(
        "Manuell entscheiden: Schreibweise bearbeiten", dc.MUTATE_MANUAL, dc.NONE,
        "Beide Schreibweisen sind manuell gepflegt. Welche stimmt, geht aus den Daten nicht hervor; zusammengeführt wird nichts."),
    "case_preserve_solo_group_mapping": _Fix(
        "Getrennt führen: Eintrag bearbeiten", dc.MUTATE_MANUAL, dc.NONE,
        "Ob Solo-Name und Gruppe derselbe Artist sind, geht aus den Daten nicht hervor; zusammengeführt wird nichts."),
    "artist_genre_duplicate": _Fix(
        "Manuell entscheiden: Einträge bearbeiten", dc.MUTATE_MANUAL, dc.NONE,
        "Alle Einträge sind manuell gepflegt. Welcher gilt, geht aus den Daten nicht hervor; zusammengeführt wird nichts."),
    "featured_artists_bad_names": _Fix(
        "Eintrag prüfen: korrigieren oder verwerfen", dc.MUTATE_AUTO, dc.HEURISTIC,
        "Der Name enthält ein Muster, das meist aus Titeln oder Kanalnamen stammt."),
    "featured_artists_status": _Fix(
        "Eintrag prüfen", dc.MUTATE_AUTO, dc.HEURISTIC,
        "Nur der Lernstatus passt nicht zur Zahl der Beobachtungen; auf Downloads wirkt das nicht.", "keep"),
    "featured_artists_self_reference": _Fix(
        "Selbstreferenz entfernen", dc.MUTATE_AUTO, dc.RULE, "Ein Artist kann nicht sein eigener Haupt-Artist sein."),
    "genre_filters_duplicates": _Fix(
        "Dopplung entfernen", dc.MUTATE_GENRE, dc.RULE, "Der Eintrag wirkt nur einmal; die Dopplung ist überflüssig."),
    "mapping_duplicate_keys": _Fix(
        "Doppelten Schlüssel zusammenführen", dc.MUTATE_GENRE, dc.RULE,
        "Beim Laden gilt nur der letzte Eintrag, die übrigen gehen verloren."),
    "genre_hierarchy_structure": _Fix(
        "Parent-Zuordnung korrigieren oder entfernen", dc.MUTATE_GENRE, dc.RULE,
        "Ohne gültige Eltern-Zuordnung löst die Hierarchie das Genre nicht richtig auf."),
    "genre_alias_target": _Fix(
        "Verweis korrigieren", dc.MUTATE_GENRE, dc.RULE, "Das Alias-Ziel löst nicht auf ein Genre der Hierarchie auf."),
    "genre_alias_shadows_genre": _Fix(
        "Alias prüfen: ändern oder entfernen", dc.MUTATE_GENRE, dc.NONE,
        "Alias und Genre schließen einander aus. Welche Regel gewollt ist, geht aus den Daten nicht hervor."),
    "channel_genre_unknown": _Fix(
        "Verweis korrigieren", dc.MUTATE_GENRE, dc.RULE, "Das Kanal-Genre steht nicht unter diesem Namen in der Hierarchie."),
    "genre_filter_child_genre": _Fix(
        "Genre-Filter bearbeiten", dc.MUTATE_GENRE, dc.FALLBACK,
        "Ob das Untergenre absichtlich gefiltert wird, sagt keine Regel; deshalb gilt die vorsichtige Vorgabe.", dc.DEFER),
    "special_channels_conflict": _Fix(
        "Kanal-Zuordnung korrigieren", dc.MUTATE_GENRE, dc.RULE, "Ein Kanal wirkt nur in der ersten Kategorie."),
}


def _genres(entry: Any) -> str:
    if not isinstance(entry, dict):
        return str(entry or "–")
    secondary = entry.get("secondary")
    names = [entry.get("primary"), *(secondary if isinstance(secondary, list) else [])]
    return ", ".join(str(name) for name in names if name) or "–"


def _execute(action: str) -> Dict[str, Any]:
    return {"via": "execute", "action": action}


def _keep(label: str, effect: str) -> dc.Option:
    return dc.Option("keep", label, dc.NOOP, effect, dc.Diff("Befund offen", "Befund bestätigt, Mapping-Dateien unverändert"),
                     _execute("confirm"))


def _defer() -> dc.Option:
    return dc.Option(
        dc.DEFER, "Zurückstellen", dc.NOOP, "Keine Mapping-Datei ändert sich. Der Befund lässt sich jederzeit wieder öffnen.",
        dc.Diff("Befund offen", "Befund zurückgestellt, Mapping-Dateien unverändert"), _execute("defer"))


def _ignore() -> dc.Option:
    return dc.Option(
        "ignore", "Ignorieren", dc.IGNORE, "Für Fehl-Tags und Rauschen. Gespeichert wird nur die Entscheidung.",
        dc.Diff("Befund offen", "Befund ignoriert, Mapping-Dateien unverändert"), _execute("ignore"))


class DecisionBuilder:
    """Berechnet Dialoge zu Befunden aus einem Dateistand; Dateien werden höchstens einmal gelesen.

    @example DecisionBuilder(Path("mapping")).consistency(finding).recommended_option_id
    """

    def __init__(self, mapping_dir: Path) -> None:
        self.mapping_dir = Path(mapping_dir)
        self._etags: Dict[tuple, str] = {}

    @cached_property
    def _manual(self) -> Dict[str, Any]:
        return {str(key).lower(): value for key, value in _manual_map(self.mapping_dir).items()}

    @cached_property
    def _learned(self) -> Dict[str, Any]:
        return _auto_genre_map(self.mapping_dir)

    def _etag(self, sources: List[str]) -> str:
        key = tuple(sorted(sources))
        if key not in self._etags:
            self._etags[key] = dc.files_etag(self.mapping_dir, key)
        return self._etags[key]

    def _delete_learned(self, artist: str, entry: Any, label: str, effect: str) -> List[dc.Option]:
        if not isinstance(entry, dict) or str(entry.get("confidence", "")).upper() not in _DELETABLE:
            return []
        return [dc.Option(
            "delete_auto", label, dc.DELETE_AUTO, f"{effect} Vorher entsteht ein Backup. {_RESTART}",
            dc.Diff(f"{artist}: {_genres(entry)}", "Datensatz entfernt"), _execute("delete_auto"), destructive=True)]

    def _edit_learned(self, artist: str, entry: Any) -> List[dc.Option]:
        if not isinstance(entry, dict) or str(entry.get("confidence", "")).upper() not in _EDITABLE:
            return []  # CONFIRMED ist abgeschlossen und lässt sich nur löschen
        return [dc.Option(
            "edit_auto", "Auto-Learn-Eintrag bearbeiten", dc.MUTATE_AUTO,
            f"Öffnet den Editor. Geschrieben wird nur auto_learned_genre.json. {_RESTART}",
            dc.Diff(f"{artist}: {_genres(entry)}", "wird im Editor festgelegt"), {"via": "artist-editor", "editor": "learned"})]

    def _edit_manual(self, artist: str, label: str) -> dc.Option:
        return dc.Option(
            "edit_manual", label, dc.MUTATE_MANUAL, f"Öffnet den Editor. Geschrieben wird nur artist_genre.yaml. {_RESTART}",
            dc.Diff(f"{artist}: {_genres(self._manual.get(artist.lower()))}", "wird im Editor festgelegt"),
            {"via": "artist-editor", "editor": "manual"})

    def _priority(self, artist: str, observed: bool) -> dict:
        entry = self._learned.get(artist)
        return {
            "recommended": "keep", "confidence": dc.RULE,
            "reason": "Das manuelle Mapping hat Vorrang vor Auto Learn. Der gelernte Wert wirkt nicht, solange es besteht.",
            "trace": [
                f"Manuelles Mapping: {_genres(self._manual.get(artist.lower()))}",
                f"Auto Learn: {_genres(entry)} ({entry.get('confidence')})",
                "Vorrang: manuelles Mapping vor Auto Learn",
                "OBSERVED wird vom Bot nicht verwendet" if observed else "Der gelernte Wert ist übersteuert",
            ],
            "options": [
                _keep("Manuelles Mapping behalten (Whitelist)",
                      "Der Widerspruch gilt als übersteuert. Kein Genre-Datensatz wird geändert oder gelöscht."),
                self._edit_manual(artist, "Manuelles Mapping bearbeiten"), *self._edit_learned(artist, entry),
                *self._delete_learned(artist, entry, "Auto-Learn-Eintrag löschen",
                                      "Entfernt den gelernten Datensatz samt Beobachtungen; artist_genre.yaml bleibt unangetastet."),
            ],
        }

    def _orphan(self, artist: str, message: str) -> dict:
        entry = self._learned.get(artist)
        delete = self._delete_learned(
            artist, entry, "Verwaisten Eintrag löschen und neu lernen lassen (Backup)",
            "Entfernt den Datensatz samt Beobachtungen. Ohne manuelles Mapping beginnt Auto Learn beim nächsten Download neu.")
        trace = [message, f"Lernstatus: {entry.get('confidence') if isinstance(entry, dict) else 'fehlt'}"]
        if delete:
            recommended, confidence, reason = "delete_auto", dc.RULE, "Der gelernte Eintrag verweist auf kein verwertbares Genre."
        else:
            recommended, confidence = dc.DEFER, dc.NONE
            reason = "Der Eintrag ist so beschädigt, dass das Control Center ihn nicht sicher löschen kann. Bitte die Datei auf dem Server korrigieren."
        return {"recommended": recommended, "confidence": confidence, "reason": reason, "trace": trace,
                "options": [*delete, *self._edit_learned(artist, entry), _defer()]}

    @cached_property
    def _hierarchy(self) -> List[str]:
        return list(load_genres(self.mapping_dir))

    @cached_property
    def _aliases(self) -> Dict[str, str]:
        return alias_targets(self.mapping_dir)

    @cached_property
    def _filters(self) -> Optional[set]:
        """Kleingeschriebene Einträge des Genre-Filters; None, wenn die Datei nicht lesbar ist."""
        if not (self.mapping_dir / ma.MAPPING_FILENAME_GENRE_FILTERS).is_file():
            return set()
        try:
            return {str(value).lower().strip() for value in ma.list_genre_filters(self.mapping_dir)}
        except (ma.MappingDomainError, OSError, ValueError):
            return None  # meldet die YAML-Prüfung; die Entscheidung bleibt ohne diesen Schritt möglich

    def _replace_reference(self, entry: dict, name: str, target: str) -> dc.Option:
        return dc.Option(
            f"replace:{target}", f"„{name}“ durch „{target}“ ersetzen", dc.MUTATE_MANUAL,
            f"Ersetzt nur diesen Verweis in artist_genre.yaml. Vorher entsteht ein Backup. {_RESTART}",
            dc.Diff(_genres(entry), _genres(_replaced(entry, name, target))),
            {**_execute("replace_reference"), "target": target})

    def _reference(self, finding: dict) -> dict:
        artist = finding["subject"]
        problem, _, name = finding["key"][len(artist) + 1:].partition(":")
        entry = self._manual.get(artist.lower())
        entry = entry if isinstance(entry, dict) else {"primary": entry}
        secondary = entry["secondary"] if isinstance(entry.get("secondary"), list) else []
        present = {str(value).casefold() for value in (entry.get("primary"), *secondary) if value}
        filtered = problem == UNKNOWN and self._filters is not None and name.lower().strip() in self._filters
        found = suggest(name, self._hierarchy) if problem == UNKNOWN else Suggestion(None, [], None)
        # Steht der Artist in zwei Schreibweisen in der Datei, kann der Verweis im anderen Eintrag liegen.
        targets = ([target for target in found.names if target.casefold() not in present]
                   if name in (entry.get("primary"), *secondary) else [])
        trace = [finding["message"], f"Eintrag in artist_genre.yaml: {_genres(entry)}"]
        if problem == UNKNOWN:
            trace += [
                f"Schreibvariante eines Genres: {found.variant or 'nein'}",
                "Genre-Filter: " + ("nicht lesbar" if self._filters is None else "enthalten" if filtered else "nicht enthalten"),
                f"Ähnlich benannte Genres: {', '.join(found.names) or 'keine'}",
            ]

        options = [self._replace_reference(entry, name, target) for target in targets]
        removable = problem in (UNKNOWN, DUPLICATE) and bool(entry.get("primary")) and name in secondary
        if removable:
            after = {**entry, "secondary": _without(entry["primary"], secondary, name, problem)}
            options.append(dc.Option(
                "remove_reference", f"{'Doppeltes ' if problem == DUPLICATE else ''}Secondary-Genre „{name}“ entfernen", dc.MUTATE_MANUAL,
                f"Entfernt nur diesen Verweis aus artist_genre.yaml. Vorher entsteht ein Backup. {_RESTART}",
                dc.Diff(_genres(entry), _genres(after)), _execute("remove_reference"),
                destructive=problem == UNKNOWN))  # eine Dopplung zu entfernen verliert keine Angabe
        options.append(self._edit_manual(artist, "Verweis korrigieren"))

        recommended, confidence, reason = self._recommend_reference(name, problem, found, targets, removable, filtered)
        options.sort(key=lambda option: option.id != recommended)
        # Der Verweis bleibt ungültig, auch wenn das Ersatz-Genre nur ein Anhaltspunkt ist.
        keep = replace(_keep("Als gewollt bestätigen", "Keine Mapping-Datei ändert sich."), requires_reason=True)
        return {"recommended": recommended, "confidence": confidence, "reason": reason, "trace": trace,
                "options": [*options, _defer(), keep]}

    @staticmethod
    def _recommend_reference(
        name: str, problem: str, found: Suggestion, targets: List[str], removable: bool, filtered: bool,
    ) -> Tuple[str, str, str]:
        """(Option, Sicherheit, Begründung); die erste zutreffende Regel gilt."""
        if problem == DUPLICATE and removable:
            return "remove_reference", dc.RULE, "Das Genre ist bereits eingetragen; die Dopplung ist überflüssig."
        if found.variant in targets:
            return f"replace:{found.variant}", dc.RULE, f"„{name}“ und „{found.variant}“ unterscheiden sich nur in der Schreibweise."
        if found.variant and removable:
            return "remove_reference", dc.RULE, f"„{found.variant}“ ist bereits eingetragen; „{name}“ ist nur eine andere Schreibweise davon."
        if filtered and removable:
            hint = f" Ist {' oder '.join(f'„{target}“' for target in targets)} gemeint, wähle den Ersatz." if targets else ""
            return "remove_reference", dc.RULE, f"Dein Genre-Filter führt „{name}“ als unbrauchbares Secondary-Genre.{hint}"
        if len(found.similar) == 1 and found.similar[0] in targets:
            return f"replace:{found.similar[0]}", dc.HEURISTIC, (
                f"„{found.similar[0]}“ ist das einzige Genre der Hierarchie, das „{name}“ enthält. "
                "Ob es gemeint ist, ist nicht belegt; bitte prüfen.")
        hint = f" Mögliche Genres: {', '.join(targets)}; welches gemeint ist, ist nicht belegt." if targets else ""
        return "edit_manual", dc.RULE, f"Ein manueller Eintrag muss auf ein bekanntes Genre verweisen.{hint}"

    def _suggested_targets(self, finding: dict) -> List[str]:
        """Mögliche Genres für einen ungültigen Verweis eines Kanals oder Alias."""
        aliases = self._aliases
        if finding["check"] == "channel_genre_unknown":
            name = finding["key"][len(finding["subject"]) + 1:]
        elif finding["check"] == "genre_alias_target":
            name = aliases.get(finding["key"].strip().lower(), "")
        else:
            return []
        resolved = aliases.get(name.strip().lower())
        return [resolved] if resolved in self._hierarchy and resolved != name else suggest(name, self._hierarchy).names

    def _generic(self, finding: dict) -> dict:
        fix = _FIXES[finding["check"]]
        targets = ", ".join(self._suggested_targets(finding))
        edit = dc.Option(
            "edit", fix.label, fix.kind, "Öffnet den Eintrag in der zuständigen Verwaltung. Geschrieben wird erst dort nach deiner Bestätigung.",
            dc.Diff(finding["message"], f"Vorschlag: {targets}" if targets else "wird in der Verwaltung festgelegt"),
            {"via": "link", "filename": finding["filename"], "line": finding.get("line"), "subject": finding.get("subject"),
             "raw": finding["check"] == "mapping_duplicate_keys"})
        noise = [_ignore()] if finding["check"] == "featured_artists_bad_names" else []
        return {
            "recommended": fix.recommended, "confidence": fix.confidence,
            "reason": f"{fix.reason} Mögliche Genres: {targets}." if targets else fix.reason,
            "trace": [finding["message"], *([f"Mögliche Genres: {targets}"] if targets else [])],
            "options": [edit, _defer(), _keep("Als gewollt bestätigen", "Keine Mapping-Datei ändert sich."), *noise]}

    def consistency(self, finding: Dict[str, Any]) -> dc.Decision:
        """Dialog zu einem Befund der Konsistenzprüfung."""
        check = finding["check"]
        if check in MANUAL_PRIORITY_CHECKS:
            parts = self._priority(finding["key"], check == "auto_learned_observed_with_manual")
        elif check == LEARNED_ORPHAN:
            parts = self._orphan(finding["key"], finding["message"])
        elif check == ARTIST_REFERENCE:
            parts = self._reference(finding)
        else:
            parts = self._generic(finding)
        guidance = describe_finding(finding)["guidance"]
        sources = list(dict.fromkeys(
            [finding["filename"], *(name for name in guidance["sources"] if name.endswith((".yaml", ".json")))]))
        return dc.build_decision(
            finding_type=finding["label"], severity=finding["severity"], subject=finding.get("subject") or finding["key"],
            sources=sources, etag=self._etag(sources), recommended=parts["recommended"], confidence=parts["confidence"],
            reason=parts["reason"], rule_trace=[f"Prüfregel „{finding['label']}“ trifft zu", *parts["trace"]],
            options=parts["options"])

    def syntax(self, item: Dict[str, Any], repair_kinds: List[str]) -> dc.Decision:
        """Dialog zu einer syntaktisch fehlerhaften Datei. `repair_kinds`: Wege im Control Center (yaml, versions)."""
        name = item["filename"]
        where = f"Zeile {item['line']}" if item.get("line") else "Position unbekannt"
        broken = f"{where}: {item.get('error') or 'nicht lesbar'}"
        kind = dc.MUTATE_GENRE
        texts = {
            "yaml": ("Im Editor korrigieren", "Öffnet den YAML-Editor an der Fehlerstelle. Geschrieben wird erst nach der Prüfung dort.",
                     "wird im Editor festgelegt"),
            "versions": ("Version wiederherstellen", "Öffnet die gespeicherten Versionen. Der fehlerhafte Stand wird vorher gesichert.",
                         "Stand der gewählten Version"),
        }
        options = [dc.Option(way, texts[way][0], kind, texts[way][1], dc.Diff(broken, texts[way][2]), {"via": "repair", "kind": way})
                   for way in repair_kinds]
        if options:
            recommended, confidence, reason = options[0].id, dc.RULE, "Eine fehlerhafte Datei kann der Bot nicht laden; sie muss korrigiert werden."
        else:
            recommended, confidence = "server_fix", dc.NONE
            reason = "Für diese Datei gibt es im Control Center keinen Weg zur Korrektur."
            options = [dc.Option(
                "server_fix", "Datei auf dem Server korrigieren", dc.NOOP, "Hier wird nichts geändert. Danach die Prüfung erneut starten.",
                dc.Diff(broken, "unverändert, bis die Datei auf dem Server korrigiert ist"), {"via": "none"})]
        return dc.build_decision(
            finding_type="Syntaxfehler", severity="error", subject=name, sources=[name], etag=self._etag([name]),
            recommended=recommended, confidence=confidence, reason=reason,
            rule_trace=[f"Syntaxprüfung fehlgeschlagen: {broken}",
                        f"Wege im Control Center: {', '.join(texts[way][0] for way in repair_kinds) or 'keine'}"], options=options)


def _without(primary: str, secondary: List[str], name: str, problem: str) -> List[str]:
    """Secondary-Genres ohne den beanstandeten Verweis; bei Dopplungen bleibt das erste Vorkommen."""
    if problem == UNKNOWN:
        return [value for value in secondary if value != name]
    seen, result = {str(primary).casefold()}, []
    for value in secondary:
        if str(value).casefold() == name.casefold() and name.casefold() in seen:
            continue
        seen.add(str(value).casefold())
        result.append(value)
    return result


def _replaced(entry: dict, name: str, target: str) -> dict:
    """Eintrag mit `target` an der Stelle von `name`, als Primary oder Secondary."""
    swap = lambda value: target if value == name else value  # noqa: E731
    secondary = entry.get("secondary")
    return {**entry, "primary": swap(entry.get("primary")),
            "secondary": [swap(value) for value in secondary] if isinstance(secondary, list) else []}


def _replace_reference(mapping_dir: Path, finding: dict, target: str, backup_dir: Path) -> None:
    artist = finding["subject"]
    name = finding["key"][len(artist) + 1:].partition(":")[2]
    entry, etag = get_genre_mapping(artist, mapping_dir)
    if entry is None or name not in (entry.primary, *entry.secondary):
        raise dc.DecisionConflictError("Der Verweis ist nicht mehr vorhanden. Bitte neu laden.")
    after = _replaced({"primary": entry.primary, "secondary": entry.secondary}, name, target)
    apply_manual_genre_mapping(
        artist, after["primary"], after["secondary"], mapping_dir, expected_etag=etag,
        default_description="Manuell gesetzt via Control Center", backup_dir=backup_dir, description=entry.description)


def _remove_reference(mapping_dir: Path, finding: dict, backup_dir: Path) -> None:
    artist = finding["subject"]
    problem, _, name = finding["key"][len(artist) + 1:].partition(":")
    entry, etag = get_genre_mapping(artist, mapping_dir)
    if entry is None or name not in entry.secondary:
        raise dc.DecisionConflictError("Der Verweis ist nicht mehr vorhanden. Bitte neu laden.")
    apply_manual_genre_mapping(
        artist, entry.primary, _without(entry.primary, entry.secondary, name, problem), mapping_dir, expected_etag=etag,
        default_description="Manuell gesetzt via Control Center", backup_dir=backup_dir, description=entry.description)


def execute_decision(
    mapping_dir: Path, whitelist_path: Path, *, check: str, key: str, option_id: str, etag: Optional[str],
    reason: object, backup_dir: Path,
) -> Dict[str, Any]:
    """Führt eine gewählte Option aus, sofern der Befund noch genauso besteht.

    `etag=None` überspringt nur den Vergleich mit der Anzeige (Aufrufer ohne Dialog);
    Befund, Option und Begründung werden immer geprüft.
    """
    mapping_dir = Path(mapping_dir)
    # Vor der Prüfung gelesen: Ändert sich die Datei danach, lehnt der Löschvorgang ab.
    learned_etag = get_learn_genre_etag(mapping_dir) if option_id == "delete_auto" else ""
    finding = next((item.to_dict() for item in analyze(mapping_dir, whitelist_path, checks=[check]).findings
                    if item.key == key), None)
    if finding is None:
        raise dc.DecisionConflictError("Der Befund ist in der aktuellen Analyse nicht mehr vorhanden. Bitte die Prüfung aktualisieren.")
    decision = DecisionBuilder(mapping_dir).consistency(finding)
    if etag is not None and etag != decision.etag:
        raise dc.DecisionConflictError("Die Mapping-Dateien wurden zwischenzeitlich geändert. Es wurde nichts geschrieben.")
    option = decision.option(option_id)
    if option is None or option.run["via"] != "execute":
        raise dc.DecisionError("Diese Option lässt sich hier nicht ausführen.")
    text = dc.check_reason(option, reason)

    action = option.run["action"]
    try:
        if action == "delete_auto":
            result = delete_learned_genre(mapping_dir, key, learned_etag, text)
        elif action == "remove_reference":
            _remove_reference(mapping_dir, finding, Path(backup_dir))
            result = {"changed": True, "message": "Verweis entfernt; ein Backup wurde angelegt."}
        elif action == "replace_reference":
            target = option.run["target"]
            _replace_reference(mapping_dir, finding, target, Path(backup_dir))
            result = {"changed": True, "message": f"Verweis durch „{target}“ ersetzt; ein Backup wurde angelegt."}
        else:
            stored = {"defer": "deferred", "ignore": "ignored"}.get(action)
            result = actions.add_confirmation(mapping_dir, whitelist_path, check, key, reason=stored)
    except (LearnGenreConflictError, GenreMappingConflictError) as exc:
        raise dc.DecisionConflictError(str(exc)) from exc
    except (LearnGenreActionError, GenreDomainError, actions.WhitelistActionError) as exc:
        raise dc.DecisionError(str(exc)) from exc
    return {**result, "action": action, "reason": text, "subject": decision.subject, "label": option.label,
            "restart_required": action in ("delete_auto", "remove_reference", "replace_reference")}


def confirm_finding(mapping_dir: Path, whitelist_path: Path, check: str, key: str, reason: object) -> Dict[str, Any]:
    """Bestätigt einen Befund ohne Dialog, mit derselben Begründungspflicht wie die Option „keep“."""
    finding = next((item.to_dict() for item in analyze(mapping_dir, whitelist_path, checks=[check]).findings
                    if item.key == key), None)
    option = DecisionBuilder(mapping_dir).consistency(finding).option("keep") if finding and not finding["whitelisted"] else None
    if option is not None:
        dc.check_reason(option, reason)
    return actions.add_confirmation(mapping_dir, whitelist_path, check, key)
