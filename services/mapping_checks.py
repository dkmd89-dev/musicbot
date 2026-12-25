"""Zentraler, read-only Koordinator für Mapping-Prüfungen."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from services import mapping_check_yaml
from services import mapping_check_json
from services import mapping_check_consistency


def _yaml_result(result: Any) -> dict[str, Any]:
    return {
        "filename": result.path.name,
        "ok": result.ok,
        "size": result.size,
        "summary": result.summary,
        "error": result.error,
        "line": result.line,
        "column": result.column,
        "source_line": result.source_line,
    }


def _json_result(result: Any) -> dict[str, Any]:
    return {
        "filename": result.path.name,
        "ok": result.ok,
        "size": result.size,
        "error": result.error,
        "line": result.line,
        "column": result.column,
        "source_line": result.source_line,
    }


def check_yaml(mapping_dir: Path) -> dict[str, Any]:
    """Prüft alle YAML-Dateien im Mapping-Verzeichnis."""
    files = mapping_check_yaml.find_files(Path(mapping_dir))
    results = [
        _yaml_result(mapping_check_yaml.check_file(path))
        for path in files
    ]
    return {
        "kind": "yaml",
        "total": len(results),
        "valid": sum(item["ok"] for item in results),
        "invalid": sum(not item["ok"] for item in results),
        "results": results,
    }


def check_json(mapping_dir: Path) -> dict[str, Any]:
    """Prüft alle JSON-Dateien im Mapping-Verzeichnis."""
    files = mapping_check_json.find_files(Path(mapping_dir))
    results = [
        _json_result(mapping_check_json.check_file(path))
        for path in files
    ]
    return {
        "kind": "json",
        "total": len(results),
        "valid": sum(item["ok"] for item in results),
        "invalid": sum(not item["ok"] for item in results),
        "results": results,
    }


def check_consistency(
    mapping_dir: Path,
    whitelist_path: Path | None = None,
) -> dict[str, Any]:
    """Führt die nebenwirkungsfreie Konsistenzanalyse aus."""
    result = mapping_check_consistency.analyze(
        Path(mapping_dir),
        Path(whitelist_path) if whitelist_path is not None else None,
    )
    return {
        "kind": "consistency",
        **result.to_dict(),
    }


def check_all(
    mapping_dir: Path,
    whitelist_path: Path | None = None,
) -> dict[str, Any]:
    """Führt alle drei Prüfbereiche aus."""
    return {
        "yaml": check_yaml(mapping_dir),
        "json": check_json(mapping_dir),
        "consistency": check_consistency(mapping_dir, whitelist_path),
    }


def get_learn_genre(mapping_dir: Path, *, include_confirmed: bool = False) -> dict[str, Any]:
    """Liefert OBSERVED- und LEARNED-Einträge aus auto_learned_genre.json.

    `include_confirmed` ergänzt die CONFIRMED-Einträge und die Schwellenwerte
    der Lernstufen (für die reine Übersicht).
    """
    import json

    source_path = Path(mapping_dir) / "auto_learned_genre.json"

    if not source_path.is_file():
        return {
            "kind": "learn_genre",
            "total": 0,
            "observed": 0,
            "results": [],
            "error": "auto_learned_genre.json wurde nicht gefunden.",
        }

    try:
        payload = json.loads(source_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return {
            "kind": "learn_genre",
            "total": 0,
            "observed": 0,
            "results": [],
            "error": f"auto_learned_genre.json konnte nicht gelesen werden: {exc}",
        }

    artist_map = payload.get("ARTIST_GENRE_MAP") if isinstance(payload, dict) else None
    if not isinstance(artist_map, dict):
        return {
            "kind": "learn_genre",
            "total": 0,
            "observed": 0,
            "results": [],
            "error": "ARTIST_GENRE_MAP fehlt oder hat ein ungültiges Format.",
        }

    shown = {"OBSERVED", "LEARNED"} | ({"CONFIRMED"} if include_confirmed else set())
    results: list[dict[str, Any]] = []
    observed_count = 0
    counts: dict[str, int] = {}

    for artist, entry in artist_map.items():
        if not isinstance(artist, str) or not isinstance(entry, dict):
            continue

        confidence = entry.get("confidence")
        if not isinstance(confidence, str):
            continue

        confidence = confidence.upper()
        counts[confidence] = counts.get(confidence, 0) + 1
        if confidence not in shown:
            continue

        if confidence == "OBSERVED":
            observed_count += 1

        primary = entry.get("primary")
        secondary = entry.get("secondary")
        genre_counts = entry.get("genre_counts")
        observation_log = entry.get("observation_log")

        if not isinstance(primary, str):
            primary = ""
        if not isinstance(secondary, list):
            secondary = []
        if not isinstance(genre_counts, dict):
            genre_counts = {}
        if not isinstance(observation_log, list):
            observation_log = []

        safe_secondary = [
            value for value in secondary if isinstance(value, str) and value
        ]
        safe_genre_counts = {
            key: value
            for key, value in genre_counts.items()
            if isinstance(key, str) and isinstance(value, (int, float))
        }

        safe_log: list[dict[str, Any]] = []
        sources: list[str] = []

        for observation in observation_log:
            if not isinstance(observation, dict):
                continue

            log_primary = observation.get("primary")
            log_secondary = observation.get("secondary")
            log_source = observation.get("source")

            safe_log.append({
                "primary": log_primary if isinstance(log_primary, str) else "",
                "secondary": [
                    value for value in log_secondary
                    if isinstance(value, str) and value
                ] if isinstance(log_secondary, list) else [],
                "source": log_source if isinstance(log_source, str) else "",
            })

            if isinstance(log_source, str) and log_source.strip():
                if log_source not in sources:
                    sources.append(log_source)

        description = entry.get("description")
        if not sources and isinstance(description, str) and description.strip():
            sources.append(description)

        observations = entry.get("observations")
        if not isinstance(observations, int) or isinstance(observations, bool):
            observations = len(safe_log)

        results.append({
            "artist": artist,
            "confidence": confidence,
            "primary": primary,
            "secondary": safe_secondary,
            "genre_counts": safe_genre_counts,
            "sources": sources,
            "description": description if isinstance(description, str) else "",
            "observations": observations,
            "observation_log": safe_log,
        })

    results.sort(key=lambda item: item["artist"].casefold())

    result = {
        "kind": "learn_genre",
        "total": len(artist_map),
        "observed": observed_count,
        "counts": counts,
        "results": results,
        "error": None,
    }
    if include_confirmed:
        from services.metadata import auto_learn

        result["thresholds"] = {
            "learned": auto_learn._LEARNED_THRESHOLD,
            "confirmed": auto_learn._CONFIRMED_THRESHOLD,
            "observation_log": auto_learn._MAX_OBSERVATION_LOG,
        }
    return result
