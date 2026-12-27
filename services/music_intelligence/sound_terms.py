# services/music_intelligence/sound_terms.py
# -*- coding: utf-8 -*-
"""
Deutsche Begriffe für die Klangsuche und ihre englischen Suchwörter.

AudioMuse liefert zu deutschen Texten unpassende Titel, meldet das aber nicht.
Deshalb übersetzt MusicBot bekannte Wörter und nennt die unbekannten, statt sie
mitzuschicken.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

GROUPS = (("mood", "Stimmung"), ("style", "Stil"), ("voice", "Stimme"), ("sound", "Klang"))
# In dieser Folge stehen die Wörter im Suchtext. Die Stimme vorn wirkt am zuverlässigsten.
_TEXT_ORDER = {"voice": 0, "mood": 1, "style": 2, "sound": 3}


@dataclass(frozen=True)
class Term:
    """`word`: Wort im zusammengesetzten Suchtext. `alone`: Suchtext, wenn der Begriff allein steht.
    `stems`: Adjektive, erkannt mit jeder Endung. `words`: weitere Schreibweisen, auch aus mehreren Wörtern."""

    key: str
    group: str
    label: str
    word: str
    alone: str = ""
    stems: Tuple[str, ...] = ()
    words: Tuple[str, ...] = ()

    @property
    def prompt(self) -> str:
        return self.alone or self.word


# Auswahl an der eigenen Library gemessen. Nicht dabei, weil die Treffer schwach waren:
# R&B, House, Autotune, Saxophon, Trompete, Chor, Reggae, Männerstimme, tiefe Stimme.
TERMS = (
    Term("sad", "mood", "Traurig", "sad", "sad melancholic song", ("traurig", "melancholisch", "wehmütig"), ("melancholic",)),
    Term("happy", "mood", "Fröhlich", "happy", "cheerful feel-good summer song", ("fröhlich", "glücklich", "heiter"),
         ("cheerful", "gute laune")),
    Term("romantic", "mood", "Romantisch", "romantic", "romantic love song", ("romantisch", "verliebt"), ("liebeslied", "liebeslieder")),
    Term("dreamy", "mood", "Verträumt", "dreamy", "dreamy atmospheric synth song", ("verträumt", "atmosphärisch")),
    Term("relaxed", "mood", "Entspannt", "relaxed", "calm relaxing music", ("entspannt", "ruhig", "sanft", "chillig"), ("calm", "chill")),
    Term("aggressive", "mood", "Aggressiv", "aggressive", "aggressive hard rap with heavy bass", ("aggressiv", "wütend"), ("angry",)),
    Term("hiphop", "style", "Hip-Hop", "hip-hop", words=("hiphop", "hip hop", "rap", "deutschrap")),
    Term("trap", "style", "Trap", "trap"),
    Term("indiepop", "style", "Indie-Pop", "indie pop", words=("indie-pop", "indiepop", "indie")),
    Term("rock", "style", "Rock", "rock", stems=("rockig",)),
    Term("techno", "style", "Techno", "techno"),
    Term("female", "voice", "Frauenstimme", "female vocal",
         words=("frauenstimme", "frauenstimmen", "frauengesang", "weibliche stimme", "weiblicher stimme", "weiblichen stimme",
                "weiblicher gesang", "weiblichem gesang", "sängerin", "sängerinnen", "female vocals", "female voice", "female")),
    Term("whispered", "voice", "Geflüstert", "whispered", stems=("geflüstert", "flüsternd"), words=("flüstern",)),
    Term("piano", "sound", "Klavier", "piano", words=("klavier", "klaviermusik", "klavierballade", "klavierballaden", "pianomusik")),
    Term("acoustic", "sound", "Akustikgitarre", "acoustic guitar", stems=("akustisch",),
         words=("akustikgitarre", "akustikgitarren", "akustische gitarre", "akustischer gitarre", "akustischen gitarre",
                "gitarre", "gitarren", "acoustic", "guitar")),
    Term("synth", "sound", "Synthesizer", "synthesizer", words=("synth", "synthie", "synthies", "synths")),
    Term("strings", "sound", "Streicher", "strings", "strings orchestra",
         words=("streicher", "streichern", "geige", "geigen", "orchester", "orchestra")),
    Term("bass", "sound", "Starker Bass", "heavy bass",
         words=("bass", "starker bass", "starkem bass", "starken bass", "viel bass", "fetter bass", "fettem bass")),
)
_BY_KEY: Dict[str, Term] = {term.key: term for term in TERMS}

_ENDINGS = ("", "e", "er", "es", "en", "em")
_FORMS: Dict[str, Term] = {}
for _term in TERMS:
    for _form in (_term.word, *_term.words, *(stem + end for stem in _term.stems for end in _ENDINGS)):
        _FORMS[_form] = _term
# Wörter ohne eigenen Klang. Die der ersten Gruppe gibt es nur im Deutschen.
_GERMAN_FILLERS = frozenset(
    "mit und oder ein eine einer eines einem einen der das den dem des von vom für zu zum zur im auf aus bei wie etwas sehr "
    "viel eher lied lieder liedern musik stimme stimmen gesang ballade balladen titel stück stücke".split())
_FILLERS = _GERMAN_FILLERS | frozenset("die in am an so song songs music a the with and".split())
_NEGATIONS = frozenset("ohne nicht kein keine keiner keinen keinem".split())
# Kein Klangbegriff: Das Tempo kommt aus den eigenen Tags, nicht aus der Klangsuche.
_TEMPO = frozenset(stem + end for stem in ("schnell", "langsam") for end in _ENDINGS)
_ENGLISH = frozenset(word for term in TERMS for word in (term.word, *f"{term.word} {term.alone}".split())) | {
    "melancholic", "cheerful", "calm", "chill", "angry", "female vocals", "female voice", "female", "acoustic", "guitar",
    "orchestra", "synth", "synths", "rap", "indie", "bass"}
_TOKEN = re.compile(r"[^\W_]+(?:[-&'’][^\W_]+)*")


@dataclass(frozen=True)
class SoundQuery:
    """`text`: Suchtext für AudioMuse, leer wenn nichts verstanden wurde. `mood`: Suchtext der Stimmung, zu der
    jeder Titel zusätzlich passen muss. `unknown`: weggelassene Wörter."""

    text: str
    label: str
    mood: Optional[str] = None
    unknown: Tuple[str, ...] = ()


def find_term(key: str) -> Optional[Term]:
    return _BY_KEY.get(key)


def combine(terms: Sequence[Term], label: str = "", unknown: Sequence[str] = ()) -> SoundQuery:
    """
    @example
        combine([find_term("sad"), find_term("female")]).text  # "female vocal sad"
    """
    ordered = sorted(dict.fromkeys(terms), key=lambda term: _TEXT_ORDER[term.group])
    label = label or ", ".join(term.label for term in ordered)
    if len(ordered) == 1:
        return SoundQuery(ordered[0].prompt, label, unknown=tuple(unknown))
    # Im gemeinsamen Text setzen sich Stil und Stimme gegen die Stimmung durch, daher wird sie eigens geprüft.
    mood = next((term.prompt for term in ordered if term.group == "mood"), None)
    return SoundQuery(" ".join(term.word for term in ordered), label, mood, tuple(unknown))


def _is_german(word: str) -> bool:
    if re.search("[äöüß]", word) or word in _GERMAN_FILLERS | _NEGATIONS | _TEMPO:
        return True
    return word in _FORMS and word not in _ENGLISH


def read_text(text: str) -> SoundQuery:
    """Übersetzt bekannte deutsche Wörter. Text ohne erkennbares Deutsch geht unverändert an AudioMuse.

    @example
        read_text("trauriger Hip-Hop mit Frauenstimme").text  # "female vocal sad hip-hop"
        read_text("warm jazz").text                           # "warm jazz"
    """
    text = " ".join(text.split())
    tokens = _TOKEN.findall(text)
    words = [token.lower() for token in tokens]
    pairs = [" ".join(words[i:i + 2]) for i in range(len(words))]
    if not any(_is_german(part) for part in (*words, *pairs)):
        return SoundQuery(text, text)
    terms: List[Term] = []
    unknown: List[str] = []
    negated: List[str] = []  # ab "ohne" gesammelt, bis klar ist, worauf es sich bezieht
    i = 0
    while i < len(words):
        size = 2 if i + 1 < len(words) and pairs[i] in _FORMS else 1
        term = _FORMS.get(pairs[i] if size == 2 else words[i])
        original = " ".join(tokens[i:i + size])
        if negated:
            negated.append(original)
            if term:
                unknown.append(" ".join(negated))
                negated = []
        elif words[i] in _NEGATIONS:
            negated = [original]
        elif term:
            terms.append(term)
        elif words[i] not in _FILLERS:
            unknown.append(original)
        i += size
    if negated:
        unknown.append(" ".join(negated))
    unknown = list(dict.fromkeys(unknown))
    return combine(terms, text, unknown) if terms else SoundQuery("", text, unknown=tuple(unknown))
