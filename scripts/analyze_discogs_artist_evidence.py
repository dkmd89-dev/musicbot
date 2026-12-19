#!/usr/bin/env python3
"""Read-only analysis of Discogs artist/release/master evidence."""

import json
from collections import Counter, defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]

DETAILED_FILE = BASE / "discogs_artist_releases_detailed_result.json"
MASTER_FILE = BASE / "discogs_master_links_result.json"

JSON_OUTPUT = BASE / "discogs_artist_evidence_report.json"
MD_OUTPUT = BASE / "discogs_artist_evidence_report.md"


def load_json(path):
    if not path.is_file():
        raise FileNotFoundError(f"Datei nicht gefunden: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def strings(value):
    if not isinstance(value, list):
        return []
    return sorted({
        str(item).strip()
        for item in value
        if isinstance(item, str) and item.strip()
    })


def release_id(value):
    if value is None:
        return None
    return str(value)


def classification_of(release):
    return (
        release.get("classification")
        or release.get("classification_result")
        or "not_confirmed"
    )


def collect_master_versions(master_data):
    result = []

    for master in master_data.get("masters", []):
        details = master.get("master_details") or {}

        for version in master.get("versions_examined", []):
            release = version.get("release_details")

            if not isinstance(release, dict):
                continue

            item = dict(release)
            item["_master_id"] = master.get("id")
            item["_master_title"] = master.get("source_title")
            item["_version_id"] = version.get("id")
            item["_master_artist_match"] = details.get("artist_match")
            item["_master_artists"] = details.get("artists", [])
            item["_known_in_previous_probe"] = version.get(
                "known_in_previous_probe", False
            )
            result.append(item)

    return result


def main():
    detailed = load_json(DETAILED_FILE)
    master_data = load_json(MASTER_FILE)

    artist_id = detailed.get("artist_id")

    # The detailed release probe is the canonical source for release
    # classification and compilation filtering.
    canonical = {}

    for release in detailed.get("releases", []):
        rid = release_id(release.get("id"))
        if rid:
            canonical[rid] = dict(release)

    master_versions = collect_master_versions(master_data)

    # Keep master-version evidence separately. It can supplement a release,
    # but must not overwrite the canonical classification.
    master_evidence = defaultdict(list)

    for release in master_versions:
        rid = release_id(
            release.get("id") or release.get("_version_id")
        )
        if rid:
            master_evidence[rid].append(release)

    # Main artist releases: explicit eligibility, no compilation.
    eligible = []
    excluded_compilations = []
    other_releases = []

    for release in canonical.values():
        is_compilation = bool(release.get("compilation"))
        is_eligible = bool(release.get("eligible_for_artist_tags"))

        if is_compilation:
            excluded_compilations.append(release)
        elif is_eligible:
            eligible.append(release)
        else:
            other_releases.append(release)

    eligible_genres = Counter()
    eligible_styles = Counter()

    for release in eligible:
        eligible_genres.update(strings(release.get("genres")))
        eligible_styles.update(strings(release.get("styles")))

    # Master-level artist matches are useful only as corroborating evidence.
    master_artist_matches = []
    master_artist_nonmatches = []

    for master in master_data.get("masters", []):
        details = master.get("master_details") or {}
        entry = {
            "id": master.get("id"),
            "title": master.get("source_title"),
            "artist_match": details.get("artist_match"),
            "artists": details.get("artists", []),
            "genres": strings(details.get("genres")),
            "styles": strings(details.get("styles")),
            "versions_examined": master.get("versions_examined", []),
        }

        if details.get("artist_match") is True:
            master_artist_matches.append(entry)
        else:
            master_artist_nonmatches.append(entry)

    # Classifications from master-linked release versions.
    version_classifications = Counter()
    version_genres = defaultdict(Counter)
    version_styles = defaultdict(Counter)
    version_release_ids = set()
    version_errors = []

    for release in master_versions:
        rid = release_id(
            release.get("id") or release.get("_version_id")
        )
        classification = classification_of(release)

        version_classifications[classification] += 1

        if rid:
            version_release_ids.add(rid)

        version_genres[classification].update(
            strings(release.get("genres"))
        )
        version_styles[classification].update(
            strings(release.get("styles"))
        )

        if release.get("error"):
            version_errors.append({
                "release_id": rid,
                "error": release.get("error"),
            })

    # Merge evidence without counting the same release twice.
    merged = []

    all_ids = sorted(set(canonical) | set(master_evidence))

    for rid in all_ids:
        base = canonical.get(rid, {})
        linked = master_evidence.get(rid, [])

        merged.append({
            "release_id": rid,
            "title": base.get("title")
                     or (linked[0].get("title") if linked else None),
            "canonical_classification": (
                classification_of(base) if base else None
            ),
            "canonical_eligible": (
                base.get("eligible_for_artist_tags") if base else None
            ),
            "canonical_compilation": (
                base.get("compilation") if base else None
            ),
            "canonical_genres": strings(base.get("genres")),
            "canonical_styles": strings(base.get("styles")),
            "master_evidence_count": len(linked),
            "master_ids": sorted({
                str(item.get("_master_id"))
                for item in linked
                if item.get("_master_id") is not None
            }),
            "master_classifications": sorted({
                classification_of(item) for item in linked
            }),
            "known_in_previous_probe": any(
                item.get("_known_in_previous_probe") for item in linked
            ),
        })

    mapping_reference = (
        detailed.get("existing_mapping_reference") or {}
    )

    mapping_genres = strings(mapping_reference.get("genres"))
    mapping_styles = strings(mapping_reference.get("styles"))

    confirmed_genres = sorted(set(eligible_genres) & set(mapping_genres))
    confirmed_styles = sorted(set(eligible_styles) & set(mapping_styles))

    additional_genres = sorted(set(eligible_genres) - set(mapping_genres))
    additional_styles = sorted(set(eligible_styles) - set(mapping_styles))

    missing_genres = sorted(set(mapping_genres) - set(eligible_genres))
    missing_styles = sorted(set(mapping_styles) - set(eligible_styles))

    report = {
        "artist_id": artist_id,
        "source_files": [
            DETAILED_FILE.name,
            MASTER_FILE.name,
        ],
        "read_only": True,
        "canonical_release_count": len(canonical),
        "eligible_main_artist_release_count": len(eligible),
        "excluded_compilation_count": len(excluded_compilations),
        "other_release_count": len(other_releases),
        "master_count": len(master_data.get("masters", [])),
        "master_artist_matches": len(master_artist_matches),
        "master_artist_nonmatches": len(master_artist_nonmatches),
        "master_version_count": len(master_versions),
        "unique_master_version_release_count": len(version_release_ids),
        "version_classifications": dict(version_classifications),
        "eligible_release_genres": dict(eligible_genres),
        "eligible_release_styles": dict(eligible_styles),
        "mapping_comparison": {
            "genres": {
                "mapping": mapping_genres,
                "confirmed_by_eligible_releases": confirmed_genres,
                "additional_candidates": additional_genres,
                "not_found_in_eligible_releases": missing_genres,
            },
            "styles": {
                "mapping": mapping_styles,
                "confirmed_by_eligible_releases": confirmed_styles,
                "additional_candidates": additional_styles,
                "not_found_in_eligible_releases": missing_styles,
            },
        },
        "master_version_tags_by_classification": {
            "genres": {
                key: dict(value)
                for key, value in version_genres.items()
            },
            "styles": {
                key: dict(value)
                for key, value in version_styles.items()
            },
        },
        "master_artist_matches_detail": master_artist_matches,
        "master_artist_nonmatches_detail": master_artist_nonmatches,
        "merged_releases": merged,
        "excluded_compilations": [
            {
                "id": item.get("id"),
                "title": item.get("title"),
                "genres": strings(item.get("genres")),
                "styles": strings(item.get("styles")),
            }
            for item in excluded_compilations
        ],
        "version_errors": version_errors,
        "api_errors_detailed_probe": detailed.get("api_errors", []),
        "api_errors_master_probe": master_data.get("errors", []),
    }

    JSON_OUTPUT.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    lines = [
        "# Discogs Artist Evidence Report",
        "",
        f"- Artist-ID: `{artist_id}`",
        "- Modus: read-only, keine API-Abfragen",
        f"- Kanonische Releases: {len(canonical)}",
        f"- Für Artist-Tags geeignete Releases: {len(eligible)}",
        f"- Ausgeschlossene Compilations: {len(excluded_compilations)}",
        f"- Sonstige Releases: {len(other_releases)}",
        f"- Master: {len(master_data.get('masters', []))}",
        f"- Master mit passender Artist-ID: {len(master_artist_matches)}",
        f"- Master-Versionen geprüft: {len(master_versions)}",
        "",
        "## Genres aus geeigneten Releases",
        "",
    ]

    lines.extend(
        f"- {name}: {count}"
        for name, count in eligible_genres.most_common()
    )
    if not eligible_genres:
        lines.append("- Keine")

    lines += ["", "## Styles aus geeigneten Releases", ""]
    lines.extend(
        f"- {name}: {count}"
        for name, count in eligible_styles.most_common()
    )
    if not eligible_styles:
        lines.append("- Keine")

    lines += ["", "## Mapping-Abgleich", ""]

    for category in ("genres", "styles"):
        comparison = report["mapping_comparison"][category]
        lines += [
            f"### {category.title()}",
            "",
            f"- Im Mapping bestätigt: {', '.join(comparison['confirmed_by_eligible_releases']) or 'Keine'}",
            f"- Zusätzliche Kandidaten: {', '.join(comparison['additional_candidates']) or 'Keine'}",
            f"- Im Test nicht gefunden: {', '.join(comparison['not_found_in_eligible_releases']) or 'Keine'}",
            "",
        ]

    lines += [
        "## Master-Versionen nach Klassifizierung",
        "",
    ]

    for classification, count in version_classifications.most_common():
        lines.append(f"- {classification}: {count}")

    lines += [
        "",
        "## Ausgeschlossene Compilations",
        "",
    ]

    for item in excluded_compilations:
        lines.append(
            f"- {item.get('title')} (ID {item.get('id')})"
        )

    if not excluded_compilations:
        lines.append("- Keine")

    lines += [
        "",
        "## Interpretation",
        "",
        "- Master-Tags werden nicht automatisch als Artist-Tags gewertet.",
        "- Gast- und Track-Credits sind kein Beleg für den Stil des Hauptkünstlers.",
        "- Compilation-Tags bleiben ausgeschlossen.",
        "- Zusätzliche Kandidaten sind Prüfhinweise, keine automatischen Mapping-Änderungen.",
        "- Fehlende Tags bedeuten nicht, dass ein Genre oder Style falsch ist.",
        "",
    ]

    MD_OUTPUT.write_text("\n".join(lines), encoding="utf-8")

    print("Discogs-Auswertung abgeschlossen.")
    print(f"Artist-ID: {artist_id}")
    print(f"Kanonische Releases: {len(canonical)}")
    print(f"Geeignete Releases: {len(eligible)}")
    print(f"Compilations ausgeschlossen: {len(excluded_compilations)}")
    print(f"Master-Versionen: {len(master_versions)}")
    print(f"Master mit passender Artist-ID: {len(master_artist_matches)}")
    print()
    print("Genres:", dict(eligible_genres))
    print("Styles:", dict(eligible_styles))
    print()
    print("JSON:", JSON_OUTPUT)
    print("Markdown:", MD_OUTPUT)


if __name__ == "__main__":
    main()
