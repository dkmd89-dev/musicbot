"""Handlungsempfehlungen zu den Befunden der Konsistenzprüfung (nur Texte).

Jeder Befund beantwortet dieselben sechs Fragen: Was ist los? Warum ist das
relevant? Welche Quellen sind betroffen? Welche Auswirkungen hat es? Was ist zu
tun? Welche Aktion steht dafür bereit? Die erste Antwort ist die Meldung des
Befunds, die übrigen hängen nur vom Prüfbereich ab.

Die Texte beschreiben ausschließlich belegtes Verhalten des Bots. Ob ein Befund
fachlich falsch ist, entscheidet der Benutzer.
"""

from __future__ import annotations

from typing import Any

# Ein Widerspruch, bei dem die manuelle Zuordnung ohnehin Vorrang hat.
MANUAL_PRIORITY_CHECKS = ("auto_learned_vs_manual", "auto_learned_observed_with_manual")

_CONFIRM = "„Als korrekt bestätigen“ (ändert keine Mapping-Datei)"

# check -> (warum, Quellen, Auswirkungen, was tun, Aktion)
_GUIDANCE: dict[str, tuple[str, tuple[str, ...], str, str, str]] = {
    "auto_learned_vs_manual": (
        "Auto Learn hat ein anderes Primary-Genre gelernt als manuell hinterlegt.",
        ("artist_genre.yaml", "auto_learned_genre.json"),
        "Der Bot verwendet das manuelle Mapping. Der gelernte Wert wirkt nicht, solange es besteht.",
        "Entscheiden, welche Angabe stimmt.",
        "Manuelles Mapping behalten, manuelles Mapping bearbeiten oder den Auto-Learn-Eintrag bearbeiten bzw. löschen",
    ),
    "auto_learned_observed_with_manual": (
        "Eine einzelne Beobachtung weicht vom manuellen Mapping ab.",
        ("artist_genre.yaml", "auto_learned_genre.json"),
        "Keine: OBSERVED wird nicht verwendet, und das manuelle Mapping hat Vorrang.",
        "Nur prüfen, falls das manuelle Genre zweifelhaft ist.",
        "Manuelles Mapping behalten oder den Auto-Learn-Eintrag löschen",
    ),
    "case_preserve_vs_overrides": (
        "Zwei manuelle Dateien nennen für denselben Namen verschiedene Schreibweisen.",
        ("case_preserve.yaml", "artist_overrides.json"),
        "Der Artist kann je nach Verarbeitungsschritt unterschiedlich geschrieben werden.",
        "Beide Einträge auf dieselbe Schreibweise bringen.",
        "Eintrag in Artist-Identität bearbeiten oder " + _CONFIRM,
    ),
    "case_preserve_solo_group_mapping": (
        "Ein einzelner Name wird auf eine Gruppe mehrerer Artists abgebildet.",
        ("case_preserve.yaml",),
        "Tracks des Solo-Artists können der Gruppe zugeordnet werden.",
        "Prüfen, ob der Name wirklich nur gemeinsam auftritt.",
        "Eintrag in Case Preserve ändern oder " + _CONFIRM,
    ),
    "featured_artists_bad_names": (
        "Der gelernte Name sieht nach einem Titel- oder Kanalrest aus.",
        ("auto_learned_featured_artists.json",),
        "Featured Artists werden nur beobachtet; die Datei enthält möglicherweise falsche Namen.",
        "Namen prüfen und korrigieren oder verwerfen.",
        "Eintrag unter Auto Learn › Featured Artists oder " + _CONFIRM,
    ),
    "featured_artists_status": (
        "Der Lernstatus ist höher, als die Zahl der Beobachtungen erklärt.",
        ("auto_learned_featured_artists.json",),
        "Keine auf die Verarbeitung von Downloads; die Angaben sind nur uneinheitlich.",
        "Kein Handeln nötig, wenn der Name stimmt.",
        _CONFIRM,
    ),
    "featured_artists_self_reference": (
        "Ein Featured Artist steht in seiner eigenen Liste der Haupt-Artists.",
        ("auto_learned_featured_artists.json",),
        "Die gelernten Verbindungen sind verfälscht.",
        "Den Namen aus den Haupt-Artists entfernen.",
        "Eintrag unter Auto Learn › Featured Artists bearbeiten",
    ),
    "genre_filters_duplicates": (
        "Ein Filtereintrag steht mehrfach in der Liste.",
        ("genre_filters.yaml",),
        "Keine: Der Filter wirkt trotzdem einmal.",
        "Die Dopplung entfernen.",
        "Genre-Filter bearbeiten",
    ),
    "mapping_duplicate_keys": (
        "Ein Schlüssel steht in einer YAML-Datei mehrfach.",
        ("betroffene YAML-Datei",),
        "Beim Laden gilt nur der letzte Eintrag, die übrigen gehen verloren.",
        "Die Einträge zu einem zusammenführen.",
        "Datei an der genannten Zeile korrigieren",
    ),
    "genre_hierarchy_structure": (
        "Die Genre-Hierarchie ist in sich widersprüchlich.",
        ("genre_hierarchy.yaml",),
        "Ober- und Untergenres werden falsch oder gar nicht aufgelöst.",
        "Die Zuordnung in der Hierarchie korrigieren.",
        "Genre-Hierarchie bearbeiten",
    ),
    "genre_alias_target": (
        "Ein Alias zeigt auf ein Genre, das die Hierarchie nicht kennt.",
        ("genre_aliases.yaml", "genre_hierarchy.yaml"),
        "Der Alias führt zu einem Genre ohne Einordnung.",
        "Ziel korrigieren oder das Genre in die Hierarchie aufnehmen.",
        "Genre-Aliase oder Genre-Hierarchie bearbeiten, oder " + _CONFIRM,
    ),
    "genre_alias_shadows_genre": (
        "Ein Alias trägt den Namen eines eigenständigen Genres.",
        ("genre_aliases.yaml", "genre_hierarchy.yaml"),
        "Das Genre wird beim Auflösen durch das Alias-Ziel ersetzt.",
        "Prüfen, ob die Ersetzung gewollt ist.",
        "Alias entfernen oder " + _CONFIRM,
    ),
    "channel_genre_unknown": (
        "Ein Kanal-Genre ist der Hierarchie nicht bekannt.",
        ("channel_genre.yaml", "genre_hierarchy.yaml"),
        "Downloads dieses Kanals erhalten ein nicht eingeordnetes Genre.",
        "Genre korrigieren oder in die Hierarchie aufnehmen.",
        "Channel-Genre bearbeiten oder " + _CONFIRM,
    ),
    "genre_filter_child_genre": (
        "Ein gefiltertes Wort ist zugleich ein Untergenre der Hierarchie.",
        ("genre_filters.yaml", "genre_hierarchy.yaml"),
        "Das Untergenre wird nie als Secondary-Genre übernommen.",
        "Prüfen, ob das Filtern gewollt ist.",
        "Genre-Filter bearbeiten oder " + _CONFIRM,
    ),
    "special_channels_conflict": (
        "Die Angaben zu einem Spezialkanal widersprechen sich.",
        ("special_channel.yaml",),
        "Der Kanal kann der falschen Kategorie folgen.",
        "Den Kanal nur einer Zuordnung zuweisen.",
        "Spezialkanäle bearbeiten oder " + _CONFIRM,
    ),
    "artist_genre_reference": (
        "Eine manuelle Zuordnung verweist auf kein gültiges Genre oder nennt es doppelt.",
        ("artist_genre.yaml", "genre_hierarchy.yaml", "genre_aliases.yaml", "genre_filters.yaml"),
        "Der Bot übernimmt manuelle Genres wörtlich; Tracks bekommen ein nicht eingeordnetes Genre.",
        "Den Verweis ersetzen, korrigieren oder entfernen.",
        "Manuelles Mapping bearbeiten oder " + _CONFIRM,
    ),
    "artist_genre_duplicate": (
        "Ein Artist steht in unterschiedlicher Schreibung mehrfach in den manuellen Zuordnungen.",
        ("artist_genre.yaml",),
        "Welcher Eintrag gilt, hängt von der Reihenfolge in der Datei ab.",
        "Entscheiden, welcher Eintrag bleibt.",
        "Artist-Genres bearbeiten oder " + _CONFIRM,
    ),
    "learned_genre_orphan": (
        "Ein gelernter Eintrag verweist auf kein verwertbares Genre.",
        ("auto_learned_genre.json", "genre_hierarchy.yaml", "genre_aliases.yaml"),
        "Ein LEARNED- oder CONFIRMED-Eintrag kann ein nicht eingeordnetes Genre liefern.",
        "Den Eintrag löschen oder sein Genre korrigieren.",
        "Auto-Learn-Eintrag löschen oder bearbeiten",
    ),
}


def describe_finding(finding: dict[str, Any]) -> dict[str, Any]:
    """Empfehlung und Entscheidungsstand zu einem Befund.

    @example describe_finding({"check": "auto_learned_vs_manual", "whitelisted": True})["state"]
    """
    check = finding.get("check")
    if not finding.get("whitelisted"):
        state = "open"
    elif finding.get("decision") in ("deferred", "ignored"):
        state = finding["decision"]
    else:
        state = "manual_priority" if check in MANUAL_PRIORITY_CHECKS else "confirmed"
    entry = _GUIDANCE.get(check)
    if entry is None:
        return {"state": state, "guidance": None}
    why, sources, impact, todo, action = entry
    return {
        "state": state,
        "guidance": {
            "why": why, "sources": list(sources), "impact": impact, "todo": todo, "action": action,
        },
    }
