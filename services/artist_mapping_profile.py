"""Gesamtbild eines Artists über alle Mapping-Dateien (nur lesend).

Führt zusammen, was die vorhandenen Services ohnehin liefern: manuelles
Mapping, Auto-Learn-Eintrag, Herkunft und Schreibweisen (Artist-Genre-Übersicht)
sowie die Befunde der Konsistenzprüfung. Es gibt keine eigene Datenhaltung;
geschrieben wird ausschließlich über die bestehenden Endpunkte, deren ETags
hier mitgeliefert werden.
"""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

from services import artist_mapping_admin as ama
from services.artist_genre_overview import get_overview
from services.learn_genre_actions import LearnGenreActionError, get_learn_genre_etag
from services.library_repair.genre import GenreDomainError, get_genre_mapping
from services.mapping_check_consistency import analyze
from services.mapping_check_guidance import describe_finding
from services.mapping_decisions import DecisionBuilder
from services.mapping_checks import get_learn_genre
from utils.file_lock import cross_process_lock

# Befunde, deren Betreff ein Artist-Name ist. Bei den übrigen ist es ein Genre
# oder Kanal, der zufällig gleich heißen könnte.
ARTIST_CHECKS = (
    "auto_learned_vs_manual",
    "auto_learned_observed_with_manual",
    "case_preserve_vs_overrides",
    "case_preserve_solo_group_mapping",
    "featured_artists_bad_names",
    "featured_artists_status",
    "featured_artists_self_reference",
    "artist_genre_reference",
    "learned_genre_orphan",
    "artist_genre_duplicate",
)

# Stufen, die der Bot verwendet (utils/genre_map.py lädt OBSERVED nicht).
ACTIVE_CONFIDENCE = ("LEARNED", "CONFIRMED")


class ArtistProfileError(ValueError):
    """Das manuelle Mapping ist nicht lesbar oder der Name ungültig."""


def _learned(artist: str, mapping_dir: Path) -> tuple[dict[str, Any] | None, str | None, str | None]:
    """(Eintrag, Datei-ETag, Fehlertext). ETag und Eintrag stammen vom selben Stand."""
    path = mapping_dir / "auto_learned_genre.json"
    with cross_process_lock(path):
        data = get_learn_genre(mapping_dir, include_confirmed=True)
        if data.get("error"):
            return None, None, data["error"]
        try:
            etag = get_learn_genre_etag(mapping_dir)
        except LearnGenreActionError as exc:
            return None, None, str(exc)
    wanted = artist.casefold()
    entry = next((item for item in data["results"] if item["artist"].casefold() == wanted), None)
    if entry is not None:
        entry["editable"] = entry["confidence"] in ("OBSERVED", "LEARNED")
        entry["deletable"] = entry["confidence"] in ("OBSERVED", "LEARNED", "CONFIRMED")
    return entry, etag, None


def _effective(manual: dict[str, Any] | None, learned: dict[str, Any] | None) -> dict[str, Any]:
    """Welche Artist-Zuordnung der Bot verwendet (manuell vor bestätigt gelernt)."""
    if manual and manual["primary"]:
        return {"source": "manual", "primary": manual["primary"], "secondary": manual["secondary"]}
    if learned and learned["confidence"] in ACTIVE_CONFIDENCE and learned["primary"]:
        return {"source": "auto-learn", "primary": learned["primary"], "secondary": learned["secondary"]}
    return {"source": "none", "primary": "", "secondary": []}


def build_artist_profile(artist: str, mapping_dir: Path, whitelist_path: Path | None = None) -> dict[str, Any]:
    """Alles über einen Artist. Ein unbekannter Name ergibt ein leeres Profil.

    @example build_artist_profile("Ellice", Path("mapping"))["effective"]["source"]
    """
    mapping_dir = Path(mapping_dir)
    name = str(artist).strip()
    try:
        entry, etag = get_genre_mapping(name, mapping_dir)
        overview = get_overview(mapping_dir, whitelist_path)
    except GenreDomainError as exc:
        raise ArtistProfileError(str(exc)) from exc

    wanted = ama.norm_key(name)
    row = next(
        (item for item in (*overview.rows, *overview.unmapped)
         if ama.norm_key(item.key) == wanted or ama.norm_key(item.display_name) == wanted),
        None,
    )
    spellings = list(row.spellings) if row else []
    manual = None
    if entry is not None:
        manual = {
            "key": entry.key, "primary": entry.primary, "secondary": entry.secondary,
            "description": entry.description or "",
        }
    learned, learned_etag, learned_error = _learned(name, mapping_dir)

    names = {wanted, *(ama.norm_key(item) for item in spellings)}
    analysis = analyze(mapping_dir, whitelist_path, checks=ARTIST_CHECKS)
    findings = []
    decisions = DecisionBuilder(mapping_dir)
    for finding in analysis.findings:
        if ama.norm_key(finding.subject or finding.key) not in names:
            continue
        data = finding.to_dict()
        data.update(describe_finding(data))
        data["decision_dialog"] = asdict(decisions.consistency(data))
        findings.append(data)

    errors = list(overview.source_errors) + [error.check for error in analysis.errors]
    if learned_error:
        errors.append("auto_learned_genre.json")

    return {
        "artist": name,
        "display_name": row.display_name if row else name,
        "known": bool(row or manual or learned),
        "manual": manual,
        "manual_etag": etag,
        "learned": learned,
        "learned_etag": learned_etag,
        "effective": _effective(manual, learned),
        "spellings": spellings,
        "sources": [asdict(source) for source in row.sources] if row else [],
        "issues": [asdict(issue) for issue in row.issues if not issue.conflict] if row else [],
        "findings": findings,
        "known_genres": list(overview.known_genres),
        "source_errors": list(dict.fromkeys(errors)),
    }
