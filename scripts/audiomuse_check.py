#!/usr/bin/env python3
# scripts/audiomuse_check.py
# -*- coding: utf-8 -*-
"""
Prüft nur lesend, ob AudioMuse-AI zum Katalog von MusicBot passt: Anteil
analysierter Titel, Übereinstimmung der IDs und Antwortzeiten.

Zugangsdaten kommen aus AUDIOMUSE_URL, AUDIOMUSE_USER und AUDIOMUSE_PASSWORD.
Sinnvoll nach der Einrichtung und nach jedem Update von AudioMuse.

Aufruf (aus dem Repo-Root):

    python3 scripts/audiomuse_check.py [--titel 50]     (0 = alle Titel)
"""

from __future__ import annotations

import argparse
import random
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.clients.audiomuse_client import AudioMuseClient, AudioMuseError, TrackNotAnalyzed  # noqa: E402
from services.music_intelligence.catalog import CatalogError, get_catalog  # noqa: E402
from services.music_intelligence.play_matching import PlayMatcher  # noqa: E402

# Bei diesen Störungen bringt der nächste Titel nichts Neues.
_FATAL = ("auth", "config", "unreachable")


def check(client: AudioMuseClient, catalog, sample) -> dict:
    """Fragt je Titel beide Suchen ab und zählt, was zurückkommt."""
    known, matcher = {t.id for t in catalog.tracks}, PlayMatcher(catalog)
    result = {"analysiert": 0, "fehlend": [], "fehler": Counter(), "ids": Counter(), "zeiten": {"Standard": [], "Radius": []}}
    seen: dict = {}
    for track in sample:
        try:
            for name, search, n in (("Standard", client.similar, 100), ("Radius", client.radius, 60)):
                start = time.perf_counter()
                hits = search(track.id, n)
                result["zeiten"][name].append(time.perf_counter() - start)
                seen.update({h.item_id: h for h in hits})
            result["analysiert"] += 1
        except TrackNotAnalyzed:
            result["fehlend"].append(track)
        except AudioMuseError as err:
            result["fehler"][str(err)] += 1
            if err.reason in _FATAL:
                break
    for hit in seen.values():
        if hit.item_id in known:
            result["ids"]["gleiche ID"] += 1
        else:
            track, unclear = matcher.match({"artist": hit.artist, "title": hit.title, "album": hit.album})
            result["ids"]["über Künstler und Titel" if track else "mehrdeutig" if unclear else "nicht im Katalog"] += 1
    return result


def report(result: dict, asked: int) -> None:
    print(f"\nAnalysiert: {result['analysiert']} von {asked}")
    for track in result["fehlend"][:10]:
        print(f"  ohne Ergebnis: {track.artist} - {track.title}")
    print("Gelieferte Titel: " + (", ".join(f"{n} {name}" for name, n in result["ids"].most_common()) or "keine"))
    for name, times in result["zeiten"].items():
        if times:
            print(f"Antwortzeit {name}: Median {statistics.median(times) * 1000:.0f} ms, höchstens {max(times) * 1000:.0f} ms")
    for message, count in result["fehler"].items():
        print(f"Fehler: {message} ({count}-mal)")


def main() -> int:
    parser = argparse.ArgumentParser(description="AudioMuse-AI nur lesend prüfen")
    parser.add_argument("--titel", type=int, default=50, help="Zahl zufälliger Titel, 0 = alle")
    args = parser.parse_args()
    try:
        client = AudioMuseClient.from_config()
        if client is None:
            print("AudioMuse ist nicht eingerichtet: AUDIOMUSE_URL, AUDIOMUSE_USER und AUDIOMUSE_PASSWORD in .env setzen.")
            return 2
        catalog = get_catalog()
    except (AudioMuseError, CatalogError) as err:
        print(f"Abgebrochen: {err}")
        return 2
    tracks = [t for t in catalog.tracks if t.id]
    sample = random.sample(tracks, min(args.titel, len(tracks))) if args.titel > 0 else tracks
    print(f"Prüfe {len(sample)} von {len(tracks)} Titeln …")
    result = check(client, catalog, sample)
    report(result, len(sample))
    return 1 if result["fehler"] else 0


if __name__ == "__main__":
    sys.exit(main())
