# tests/test_music_intelligence_sound_terms.py
# -*- coding: utf-8 -*-
"""Deutsche Begriffe der Klangsuche: Übersetzung, Kombination, unbekannte Wörter."""

from __future__ import annotations

import pytest

from services.music_intelligence.sound_terms import GROUPS, TERMS, combine, find_term, read_text


@pytest.mark.parametrize("text, searched, unknown", [
    ("trauriger Hip-Hop mit Frauenstimme", "female vocal sad hip-hop", ()),
    ("TRAURIGES  Klavier", "sad piano", ()),
    ("starkem Bass und weiblicher Stimme", "female vocal heavy bass", ()),
    ("Gute Laune Musik", "cheerful feel-good summer song", ()),
    ("sad Klavier", "sad piano", ()),
    ("schneller Techno", "techno", ("schneller",)),
    ("fröhliche Weihnachtslieder, fröhliche Weihnachtslieder", "cheerful feel-good summer song", ("Weihnachtslieder",)),
    # Verneintes darf nie als Wunsch gelten.
    ("trauriger Song ohne Klavier", "sad melancholic song", ("ohne Klavier",)),
    ("rockig, nicht zu aggressiv", "rock", ("nicht zu aggressiv",)),
    ("ohne", "", ("ohne",)),
    ("Lieder für Kinder", "", ("Kinder",)),
])
def test_german_is_translated(text, searched, unknown):
    query = read_text(text)
    assert (query.text, query.unknown, query.label) == (searched, unknown, " ".join(text.split()))


@pytest.mark.parametrize("text", ["sad piano ballad", "warm jazz", "Techno", "female vocal sad hip-hop", "!!", "rock n roll", "songs in the dark"])
def test_other_text_stays_as_it_is(text):
    query = read_text(text)
    assert (query.text, query.unknown, query.mood) == (text, (), None)


def test_mood_is_checked_separately_only_in_combinations():
    sad, techno, piano = (find_term(key) for key in ("sad", "techno", "piano"))
    assert combine([sad]).mood is None and combine([sad]).text == "sad melancholic song"
    both = combine([techno, sad])
    assert (both.text, both.mood, both.label) == ("sad techno", "sad melancholic song", "Traurig, Techno")
    assert combine([techno, piano]).mood is None and combine([sad, sad]) == combine([sad])


def test_every_term_is_found_by_its_label_and_belongs_to_one_group():
    assert len({t.key for t in TERMS}) == len({t.label for t in TERMS}) == len(TERMS)
    assert {t.group for t in TERMS} == {key for key, _ in GROUPS}
    for term in TERMS:
        assert read_text(f"mit {term.label}").text == term.prompt, term.label
        assert term.prompt.isascii() and term.word.isascii()
    assert find_term("zauberei") is None
