# services/statistik/statistics_calculator.py
# -*- coding: utf-8 -*-
"""
StatisticsCalculator – reine Business-Logik zur Auswertung des
Wiedergabeverlaufs (Top-Artists/Songs/Albums, letzter Song, JSON-Export).

Verantwortlichkeit (Single Responsibility):
  - Ausschließlich Berechnung/Aufbereitung von Statistiken aus bereits
    geladenen Verlaufsdaten (via injiziertes PlayHistoryRepository).
  - KEIN Datei-Schreiben von Rohdaten, KEIN externer API-Zugriff,
    KEIN Chart-Rendering.

Extrahiert aus services/statistik_service.py (ARCH-003, P-6) - 1:1
übernommene Logik, keine Verhaltensänderung.

Statistics Menu UX & Architecture Optimization (Nutzer-Audit): generate_stats()
lief bisher über ein Rolling-N-Day-Window ("week"=7/"month"=30/"year"=365
Tage ab jetzt) statt echter Kalenderperioden - behoben, siehe
_calendar_period_bounds(). Song-/Album-Gruppierung lief bisher nur über
den Titel/Albumnamen (Kollisionsrisiko bei gleichnamigen Tracks
verschiedener Künstler) - behoben, siehe _track_identity().
"""

import json
import os
import re
import time
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

from logger import get_module_logger

from services.statistik.play_history_repository import PlayHistoryRepository

# Statistics Menu UX & Architecture Optimization: gültige Kalenderperioden
# für _calendar_period_bounds()/generate_stats() ("today" zusätzlich für
# generate_timeline_stats()).
_CALENDAR_PERIODS = ("today", "week", "month", "year")

# Statistics UX & Architecture (v Final): kanonische Quelle für deutsche
# Monatsnamen - wird sowohl vom Calculator selbst (generate_year_stats()'
# monthly_plays/highlights.strongest_month.name) als auch von
# handlers/mugge_statistik_handler.py (_format_period_label()) verwendet.
# EINE Quelle statt einer zweiten, potenziell abweichenden Konstante im
# Handler (siehe Master-Prompt Abschnitt 17).
GERMAN_MONTHS = [
    "Januar", "Februar", "März", "April", "Mai", "Juni",
    "Juli", "August", "September", "Oktober", "November", "Dezember",
]

# Verlaufs-Track -> Songdauer in Sekunden; None = unbekannt.
DurationLookup = Callable[[Dict[str, Any]], Optional[float]]

# Achsenbeschriftung der Höraktivität, Montag zuerst (datetime.weekday()).
_WEEKDAYS_SHORT = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")

# So viele heutige Wiedergaben liefert die Timeline höchstens einzeln.
_RECENT_TRACKS_LIMIT = 50

# Statistics UX & Architecture (v Final), Abschnitt 5: Artist-Strings
# werden NUR an " • " und " & " gesplittet (nicht an "/", ",", "feat.",
# "ft.") - siehe StatisticsCalculator._split_artists()-Docstring.
_ARTIST_SPLIT_RE = re.compile(r" • | & ")

# Erst mit so viel Vorlauf vor einer Periode ist "neu entdeckt" aussagekräftig -
# sonst gilt fast jeder Artist als neu.
_NEW_ARTIST_LOOKBACK = timedelta(days=90)


class StatisticsCalculator:
    """Berechnet Wiedergabestatistiken aus dem persistierten Verlauf."""

    def __init__(
        self,
        repository: PlayHistoryRepository,
        export_dir: Union[str, Path],
        logger=None,
    ):
        self.repository = repository
        self.export_dir = Path(export_dir)
        self.logger = logger or get_module_logger("StatisticsCalculator")

    # ─────────────────────────────────────────────────────────────────
    # Kalenderlogik (Statistics Menu UX & Architecture Optimization):
    # EINZIGE Stelle im Projekt, die Kalenderperioden-Grenzen berechnet -
    # sowohl generate_stats() (week/month/year) als auch
    # generate_timeline_stats() (today/week/month) verwenden ausschließlich
    # diese Methode. Keine verstreuten/abweichenden Zeitberechnungen mehr.
    #
    # Bewusst naives, lokales datetime.now() (kein tzinfo) - konsistent mit
    # dem gesamten übrigen Projekt (kein TZ-Handling irgendwo, siehe
    # config.py und die F5-Charakterisierung im Family Hub). Montag ist
    # Wochenbeginn (datetime.weekday(): Montag=0). Kein Rolling-Window mehr
    # (vorheriges Verhalten: period_map={"week":7,"month":30,"year":365} +
    # "now - timedelta(days=…)" - das war ein reines Rolling-N-Day-Window,
    # keine Kalenderperiode, siehe Nutzer-Audit "Statistics Menu UX &
    # Architecture Optimization").
    # ─────────────────────────────────────────────────────────────────
    def _calendar_period_bounds(
        self, period: str, now: Optional[datetime] = None
    ) -> Tuple[datetime, datetime]:
        """Liefert (start, end) für die AKTUELLE Kalenderperiode - `end`
        ist exklusiv (Beginn der nächsten Periode). `now` optional
        injizierbar für deterministische Tests (Default: echtes
        datetime.now())."""
        if period not in _CALENDAR_PERIODS:
            raise ValueError(
                f"Unbekannte Kalenderperiode: {period!r} (erlaubt: {_CALENDAR_PERIODS})"
            )

        now = now or datetime.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

        if period == "today":
            return today_start, today_start + timedelta(days=1)

        if period == "week":
            start = today_start - timedelta(days=today_start.weekday())  # Montag
            return start, start + timedelta(days=7)

        if period == "month":
            start = today_start.replace(day=1)
            if start.month == 12:
                end = start.replace(year=start.year + 1, month=1)
            else:
                end = start.replace(month=start.month + 1)
            return start, end

        # period == "year"
        start = today_start.replace(month=1, day=1)
        return start, start.replace(year=start.year + 1)

    @staticmethod
    def _play_seconds(
        track: Dict[str, Any], duration_lookup: Optional[DurationLookup]
    ) -> Optional[float]:
        """Aufgezeichnete Dauer; nur wenn sie fehlt, die nachgeschlagene."""
        duration = track.get("duration")
        if isinstance(duration, (int, float)) and duration > 0:
            return duration
        return duration_lookup(track) if duration_lookup else None

    @classmethod
    def _activity_buckets(
        cls,
        period: str,
        start: datetime,
        end: datetime,
        now: datetime,
        entries: List[Tuple[datetime, Dict[str, Any]]],
        duration_lookup: Optional[DurationLookup] = None,
    ) -> List[Dict[str, Any]]:
        """Plays und Hörzeit je Tag (week/month) bzw. je Monat (year).

        `entries` enthält nur Plays innerhalb der Periode. Abschnitte, die
        noch in der Zukunft liegen, haben `None` statt 0 - "noch nicht
        gewesen" ist etwas anderes als "nichts gehört"."""
        if period == "year":
            starts = [start.replace(month=m) for m in range(1, 13)]
            labels = [name[:3] for name in GERMAN_MONTHS]
        else:
            starts = [start + timedelta(days=d) for d in range((end - start).days)]
            labels = (
                list(_WEEKDAYS_SHORT) if period == "week" else [str(d.day) for d in starts]
            )

        plays = [0] * len(starts)
        seconds = [0.0] * len(starts)
        with_duration = [0] * len(starts)
        for when, track in entries:
            index = when.month - 1 if period == "year" else (when.date() - start.date()).days
            plays[index] += 1
            duration = cls._play_seconds(track, duration_lookup)
            if duration:
                seconds[index] += duration
                with_duration[index] += 1
        return [
            {
                "label": label,
                "plays": plays[i] if starts[i].date() <= now.date() else None,
                "listening_seconds": int(seconds[i]) if starts[i].date() <= now.date() else None,
                "plays_with_duration": with_duration[i] if starts[i].date() <= now.date() else None,
            }
            for i, label in enumerate(labels)
        ]

    def _parse_history_entries(
        self,
        history: List[Dict[str, Any]],
        navidrome_username: str,
        now: Optional[datetime] = None,
    ) -> List[Tuple[datetime, Dict[str, Any]]]:
        """Parst die Roh-History EINMAL zu einer zeitlich sortierten Liste
        (entry_time, erster Track) - gemeinsame Datengrundlage für
        generate_stats() und generate_timeline_stats() (keine mehrfache
        Datei-/Parsing-Arbeit pro Aufruf, Phase 11 des Audits).

        Ungültige Timestamps werden übersprungen (geloggt, kein Crash).
        Timestamps mit einem KALENDERTAG nach `now` werden ebenfalls
        übersprungen und geloggt - reale History-Einträge werden
        ausschließlich beim tatsächlichen Abspielzeitpunkt geschrieben
        (PlayHistoryPoller), ein auf einen späteren Tag datierter Eintrag
        deutet auf korrupte/manipulierte Daten hin und darf keine
        Kalenderperiode künstlich befüllen.

        Bewusst tagesgenau (`.date()`), NICHT sekundengenau: für die
        Kalenderperioden-Zuordnung (today/week/month/year) macht die
        Uhrzeit innerhalb desselben Tages keinen Unterschied - ein
        sekundengenauer Vergleich gegen das exakte `datetime.now()`
        würde bereits einen legitimen, "heute Mittag" datierten Eintrag
        fälschlich verwerfen, wenn der Aufruf zufällig vormittags
        stattfindet (Regression, per Nutzer-Testlauf gefunden -
        `tests/test_family_challenge_service.py::_play_entry()` baut
        Test-Einträge bewusst mit fester Stunde 12:00, unabhängig von
        der tatsächlichen Ausführungszeit).
        """
        now = now or datetime.now()
        today = now.date()
        parsed: List[Tuple[datetime, Dict[str, Any]]] = []

        for entry in history:
            try:
                entry_time = datetime.fromisoformat(entry.get("timestamp"))
            except (ValueError, TypeError):
                self.logger.warning(
                    f"Ungültiger Timestamp im Verlauf von '{navidrome_username}': "
                    f"{entry.get('timestamp')}"
                )
                continue

            if entry_time.date() > today:
                self.logger.warning(
                    f"Zukunfts-Timestamp im Verlauf von '{navidrome_username}' "
                    f"übersprungen: {entry_time.isoformat()}"
                )
                continue

            if "tracks" in entry and entry["tracks"]:
                parsed.append((entry_time, entry["tracks"][0]))

        parsed.sort(key=lambda pair: pair[0])
        return parsed

    @staticmethod
    def _identity_key(track: Dict[str, Any], field: str) -> Tuple[str, str]:
        """Kollisionssichere INTERNE Gruppierungs-ID für `field`
        ("title"/"album") - immer mit Artist kombiniert (Phase 10 des
        Audits: "Artist A – Song X" und "Artist B – Song X" dürfen nicht
        als derselbe Track/dasselbe Album gelten und ihre Play-Counts
        nicht vermischt werden). Das im Track-Dict bereits vorhandene
        Navidrome-`id`-Feld (siehe play_history_poller.py) identifiziert
        zwar den konkreten Song eindeutig, eignet sich aber nicht als
        Gruppierungsschlüssel über verschiedene Wiedergaben desselben
        Songs hinweg (kann pro Wiedergabe variieren) - Artist+Feld bleibt
        daher der Gruppierungsschlüssel (keine neue ID-Infrastruktur,
        Master-Prompt Phase 10).

        NUR zur Gruppierung/Zählung - die nach außen sichtbaren Werte
        (top_songs/top_albums/most_replayed_track/top_album) bleiben
        bewusst der reine Klartext-Feldwert ohne Artist-Suffix: ein Live-
        Regressionstest zeigte, dass
        services/family/family_challenge_service.py (Family-Challenge-
        Typ "own_top_song_today") `most_replayed_track[0]` wörtlich mit
        einer Nutzer-Texteingabe vergleicht - diese Phase darf laut
        Auftrag keine Familien-Code-Datei anfassen, das externe
        Datenformat muss also unverändert (reiner Titel/Albumname)
        bleiben. Zwei kollidierende Einträge erscheinen dadurch bewusst
        als zwei separate Zeilen mit demselben sichtbaren Namen, aber
        korrekt getrennten Play-Counts, statt fälschlich zu einer
        Zeile vermischt zu werden."""
        # `or "Unbekannt"` statt nur .get(..., "Unbekannt"): faengt auch
        # einen vorhandenen, aber leeren/None-Feldwert ab (nicht nur den
        # fehlenden Schluessel) - Statistics UX & Architecture (v Final)
        # Abschnitt 10: "Wenn ein Song keinen verwertbaren Artist-Namen
        # besitzt: Unbekannt", konsistent an dieser EINEN Stelle statt
        # dupliziert im Renderer.
        return (track.get("artist") or "Unbekannt", track.get(field) or "Unbekannt")

    @staticmethod
    def _split_artists(artist: str) -> List[str]:
        """
        Zerlegt einen kombinierten Artist-String in einzelne Artists
        (Statistics UX & Architecture v Final, Abschnitt 5) - NUR für
        `top_artists_split`/`total_artists`, NICHT für `top_artists`
        (das bleibt unverändert kombiniert-String-basiert, siehe
        generate_stats()-Docstring).

        Splittet AUSSCHLIESSLICH an " • " und " & " (siehe
        _ARTIST_SPLIT_RE). Bewusst NICHT an "/", ",", "feat.", "ft." -
        das sind keine Multi-Artist-Trenner in den vorliegenden Daten
        (z. B. "Miksu/Macloud" ist ein einzelnes Kollab-Projekt, "Artist
        feat. Artist" bleibt eine primäre Artist-Angabe mit Feature-
        Hinweis). Muss VOR jeder Ranking-/Aggregations-Auswahl (Top-5)
        angewendet werden, nicht danach auf bereits gekürzte Strings.

        Ein einzelner Play kann dadurch mehreren Artists gutgeschrieben
        werden - die Summe der `top_artists_split`-Play-Counts kann daher
        größer als `total_plays` sein (das ist beabsichtigt, keine
        Inkonsistenz).

        Akzeptierter Grenzfall (siehe docs/FINDINGS_INDEX.md): ein
        Bandname, der selbst " & " enthält (z. B. "Simon & Garfunkel"),
        wird fälschlich in zwei Artists zerlegt - bewusst nicht
        behoben, siehe `test_split_artists_breaks_ampersand_band_names()`
        in tests/test_statistics_calculator.py.
        """
        if not artist or not artist.strip():
            return ["Unbekannt"]
        parts = [p.strip() for p in _ARTIST_SPLIT_RE.split(artist) if p.strip()]
        return parts if parts else ["Unbekannt"]

    def generate_stats(
        self,
        period: str = "month",
        navidrome_username: str = None,
        now: Optional[datetime] = None,
        duration_lookup: Optional[DurationLookup] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Generiert Wiedergabestatistiken für eine ECHTE Kalenderperiode
        ("week"/"month"/"year" - Montag als Wochenbeginn, 1. als
        Monatsbeginn, 1.1. als Jahresbeginn) für einen bestimmten
        Navidrome-Benutzer. Kein Rolling-Window mehr (siehe
        _calendar_period_bounds()-Docstring).

        `now` optional injizierbar für deterministische Tests.

        Statistics Menu UX & Output Optimization: `top_albums` entfernt
        (einziger Konsument war die Rückblick-Anzeige, die Alben nicht
        mehr zeigt - siehe mugge_statistik_handler.py). `top_songs`
        zeigt jetzt "Titel — Artist" statt reinem Titel (im Gegensatz zu
        generate_timeline_stats()' most_replayed_track NICHT durch
        services/family/family_challenge_service.py eingeschränkt, siehe
        _identity_key()-Docstring - dort geprüft, hier kein Konflikt).

        Rückgabe-Semantik bei leerem Ergebnis: `None` nur noch, wenn für
        `navidrome_username` überhaupt KEINE Verlaufsdaten existieren
        (Account hat noch nie etwas abgespielt). Existiert Verlauf, aber
        keiner der Einträge fällt in die angefragte Periode (z. B. 0
        Plays in der aktuellen Kalenderwoche), wird stattdessen ein
        gültiges Dict mit `total_plays=0` und leeren Top-Listen
        zurückgegeben - `period_start`/`period_end` bleiben dabei gesetzt,
        damit der Aufrufer eine periodenbezogene "noch keine Wiedergaben"-
        Meldung anzeigen kann, statt einer generischen Fehlermeldung.

        Statistics UX & Architecture (v Final): zwei ADDITIVE, strukturierte
        Felder ergänzt - `top_artists`/`top_songs` bleiben dabei semantisch
        UNVERÄNDERT (bestehende Consumer, z. B. get_play_count_by_artist(),
        weiterhin unangetastet):
          - `top_songs_detailed`: List[(title, artists, count)] - `artists`
            ist der vollständige, unveränderte Artist-Roh-String (keine
            Aufsplittung, keine "title — artist"-Kombination zum späteren
            Reparsen - siehe Master-Prompt Abschnitt 4).
          - `top_artists_split`: wie `top_artists`, aber mit
            _split_artists() VOR der Aggregation angewendet - ein Play mit
            "A • B" zählt für BEIDE Artists, die Summe kann daher >
            total_plays sein (siehe _split_artists()-Docstring).

        `duration_lookup` liefert die Songdauer für Plays, die ohne Dauer
        aufgezeichnet wurden (nur für die Hörzeit in `activity`).
        """
        if not navidrome_username:
            self.logger.error(
                "❌ generate_stats ohne navidrome_username aufgerufen. Abbruch."
            )
            return None

        if period not in ("week", "month", "year"):
            self.logger.warning(
                f"⚠️ Unbekannte Periode '{period}' für generate_stats() - "
                "verwende 'month'."
            )
            period = "month"

        self.logger.debug(
            f"📈 Starte Statistik-Generierung für '{navidrome_username}' (Zeitraum: {period})"
        )
        history = self.repository.load(navidrome_username)

        if not history:
            self.logger.warning(
                f"⚠️ Keine Verlaufsdaten für '{navidrome_username}' verfügbar."
            )
            return None

        now = now or datetime.now()
        period_start, period_end = self._calendar_period_bounds(period, now=now)
        parsed_entries = self._parse_history_entries(
            history, navidrome_username, now=now
        )

        in_period = [(w, t) for w, t in parsed_entries if period_start <= w < period_end]
        artist_counts: Dict[str, int] = defaultdict(int)
        artist_split_counts: Dict[str, int] = defaultdict(int)
        song_counts: Dict[Tuple[str, str], int] = defaultdict(int)
        total_plays_in_period = 0

        for _entry_time, track_info in in_period:
            total_plays_in_period += 1
            artist_raw = track_info.get("artist") or "Unbekannt"
            artist_counts[artist_raw] += 1
            song_counts[self._identity_key(track_info, "title")] += 1
            for split_artist in self._split_artists(artist_raw):
                artist_split_counts[split_artist] += 1

        top_songs_ranked = sorted(song_counts.items(), key=lambda x: x[1], reverse=True)[:10]
        top_artists_split_ranked = sorted(
            artist_split_counts.items(), key=lambda x: x[1], reverse=True
        )[:10]

        stats_result = {
            "period": period,
            "period_start": period_start,
            "period_end": period_end,
            "total_plays": total_plays_in_period,
            "top_artists": sorted(
                artist_counts.items(), key=lambda x: x[1], reverse=True
            )[:10],
            # (artist, title) -> "Titel — Artist" für die Anzeige.
            "top_songs": [
                (f"{title} — {artist}", count)
                for (artist, title), count in top_songs_ranked
            ],
            # (title, artists, count) - keine String-Kombination, siehe
            # Docstring oben.
            "top_songs_detailed": [
                (title, artist, count)
                for (artist, title), count in top_songs_ranked
            ],
            "top_artists_split": top_artists_split_ranked,
            "activity": self._activity_buckets(
                period, period_start, period_end, now, in_period, duration_lookup
            ),
            "navidrome_username": navidrome_username,
        }

        if total_plays_in_period == 0:
            self.logger.info(
                f"ℹ️ Keine Wiedergaben im Zeitraum '{period}' für '{navidrome_username}' gefunden."
            )
        else:
            self.logger.info(
                f"✅ Statistiken für '{navidrome_username}' ({period}) generiert: "
                f"{stats_result['total_plays']} Wiedergaben."
            )

        return stats_result

    def generate_timeline_stats(
        self, navidrome_username: str = None, now: Optional[datetime] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Erstellt eine Music-Timeline-Übersicht für den AKTUELLEN Tag
        (Daily-Music-Übersicht) mit Track-Anzahl, Hörzeit, Top-Artist,
        Top-Album, Top-Genre, meistgespieltem Track und Anzahl neuer
        Tracks.

        MASTER PHASE — MUSIC TIMELINE — FINAL CLOSURE: Timeline deckt nur
        noch "today" ab (siehe _calendar_period_bounds(): ab lokaler
        Mitternacht bis zum nächsten Tagesbeginn, exklusiv). "week"/
        "month" wurden aus dem Timeline-Contract entfernt - beide bleiben
        unverändert über generate_stats()/generate_year_stats() verfügbar,
        das sind separate, hiervon unabhängige Konzepte (Timeline = reine
        Tagesübersicht, keine Periodenauswahl mehr).

        `now` optional injizierbar für deterministische Tests.

        `top_artist` wird über _split_artists() ermittelt - identische
        Aggregationslogik wie generate_stats()' top_artists_split (Music
        Timeline Consistency & UX). `top_album`/`most_replayed_track`
        bleiben unverändert unsplitted/Klartext (Family-Challenge-
        Kompatibilität, siehe _identity_key()-Docstring) -
        services/family/family_challenge_service.py liest
        `most_replayed_track` weiterhin als `(title, plays)`-Tupel, nur
        über den neuen `timeline["today"]`-Pfad statt vormals
        `timeline["periods"]["today"]`.

        `top_genre` zählt Plays je Genre AUSSCHLIESSLICH über das
        strukturierte `"genres"`-Feld (`List[str]`, wie von
        PlayHistoryPoller aus Navidromes Genre-Response extrahiert) -
        dieselbe Datenquelle/Dedup-Regel (ein Genre zählt pro Play
        höchstens einmal) wie generate_genre_stats(), hier inline auf
        "today" beschränkt statt All-Time. Kein String-Splitting eines
        einfachen "genre"-Felds. Kein verwertbares Genre -> `None`.

        Returns:
            Optional[Dict[str, Any]]: {
                "navidrome_username": str,
                "today": {
                    "period_start": datetime,
                    "period_end": datetime,
                    "track_count": int,
                    "listening_seconds": int,
                    "top_artist": tuple[str, int] | None,
                    "top_album": tuple[str, int] | None,
                    "top_genre": tuple[str, int] | None,
                    "most_replayed_track": tuple[str, int] | None,
                    "new_track_count": int,
                    "recent_tracks": list[dict],  # neueste zuerst, gedeckelt
                },
            } oder None, wenn keine (gültige) Historie vorhanden ist.
        """
        if not navidrome_username:
            self.logger.error(
                "❌ generate_timeline_stats ohne navidrome_username aufgerufen. Abbruch."
            )
            return None

        history = self.repository.load(navidrome_username)
        if not history:
            self.logger.warning(
                f"⚠️ Keine Verlaufsdaten für '{navidrome_username}' verfügbar (Timeline)."
            )
            return None

        start_bound, end_bound = self._calendar_period_bounds("today", now=now)

        parsed_entries = self._parse_history_entries(
            history, navidrome_username, now=now
        )

        if not parsed_entries:
            self.logger.info(
                f"ℹ️ Keine gültigen Verlaufseinträge für '{navidrome_username}' (Timeline)."
            )
            return None

        # Erstes Auftreten je Track-Identität (Artist+Titel, siehe
        # _identity_key()) über die GESAMTE Historie - Grundlage für
        # "neue Musik" heute. Titel-only würde "Artist A - Song X" und
        # "Artist B - Song X" faelschlich als denselben Track behandeln
        # (Phase 10 des Audits).
        first_seen: Dict[Tuple[str, str], datetime] = {}
        for entry_time, track in parsed_entries:
            key = self._identity_key(track, "title")
            if key not in first_seen:
                first_seen[key] = entry_time

        track_count = 0
        listening_seconds = 0
        artist_counts: Dict[str, int] = defaultdict(int)
        album_counts: Dict[Tuple[str, str], int] = defaultdict(int)
        song_counts: Dict[Tuple[str, str], int] = defaultdict(int)
        genre_counts: Dict[str, int] = defaultdict(int)
        new_track_keys: set = set()

        for entry_time, track in parsed_entries:
            if entry_time < start_bound:
                continue

            track_count += 1
            duration = track.get("duration")
            if isinstance(duration, (int, float)):
                listening_seconds += duration

            key = self._identity_key(track, "title")
            for split_artist in self._split_artists(track.get("artist") or "Unbekannt"):
                artist_counts[split_artist] += 1
            album_counts[self._identity_key(track, "album")] += 1
            song_counts[key] += 1

            genres_raw = track.get("genres") or []
            if isinstance(genres_raw, list):
                genres_for_play = {
                    g.strip() for g in genres_raw if isinstance(g, str) and g.strip()
                }
                for genre in genres_for_play:
                    genre_counts[genre] += 1

            if first_seen.get(key, start_bound) >= start_bound:
                new_track_keys.add(key)

        # top_artist wird über dieselben gesplitteten Artist-Identitäten
        # wie generate_stats()' top_artists_split ermittelt (siehe
        # _split_artists()-Aufruf oben) - ein Play mit "A • B • C" zählt
        # für jeden Teil-Artist. top_album/most_replayed_track bleiben
        # BEWUSST unverändert titel-/albumname-basiert (kein Split) -
        # most_replayed_track wird von
        # services/family/family_challenge_service.py wörtlich mit einer
        # Nutzer-Texteingabe verglichen (siehe _identity_key()-Docstring),
        # dieser Vertrag darf durch diese Phase nicht verändert werden.
        top_artist = max(artist_counts.items(), key=lambda x: x[1], default=None)
        top_album_raw = max(album_counts.items(), key=lambda x: x[1], default=None)
        top_genre = max(genre_counts.items(), key=lambda x: x[1], default=None)
        most_replayed_raw = max(song_counts.items(), key=lambda x: x[1], default=None)
        # (artist, album)/(artist, title) -> reiner Name für die Anzeige
        # (siehe _identity_key()-Docstring).
        top_album = (top_album_raw[0][1], top_album_raw[1]) if top_album_raw else None
        most_replayed = (
            (most_replayed_raw[0][1], most_replayed_raw[1])
            if most_replayed_raw
            else None
        )

        # Neueste zuerst. Der Zeitpunkt ist der Moment, in dem der Poller den
        # Play erkannt hat, nicht der sekundengenaue Start des Songs.
        recent_tracks = [
            {
                "title": track.get("title") or "Unbekannt",
                "artist": track.get("artist") or "Unbekannt",
                "album": track.get("album") or "",
                "id": track.get("id"),
                "played_at": entry_time,
            }
            for entry_time, track in reversed(parsed_entries)
            if entry_time >= start_bound
        ][:_RECENT_TRACKS_LIMIT]

        today_result = {
            "period_start": start_bound,
            "period_end": end_bound,
            "track_count": track_count,
            "listening_seconds": listening_seconds,
            "top_artist": top_artist,
            "top_album": top_album,
            "top_genre": top_genre,
            "most_replayed_track": most_replayed,
            "new_track_count": len(new_track_keys),
            "recent_tracks": recent_tracks,
        }

        self.logger.info(
            f"✅ Timeline-Statistik für '{navidrome_username}' erstellt "
            f"(heute: {today_result['track_count']})"
        )

        return {
            "navidrome_username": navidrome_username,
            "today": today_result,
        }

    def generate_year_stats(
        self, navidrome_username: str = None, now: Optional[datetime] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Statistics UX & Architecture (v Final), Abschnitt 14: eigener
        Jahres-Datensatz (KPIs, Monatsaktivität, Jahres-Highlight) - KEIN
        paralleler Business-Logic-Calculator, sondern eine weitere Methode
        auf DERSELBEN Klasse, die dieselbe Kalender-/Parsing-/Identity-
        Infrastruktur wiederverwendet (_calendar_period_bounds(),
        _parse_history_entries(), _identity_key(), _split_artists()).

        `period_start`/`period_end` folgen exakt derselben Konvention wie
        generate_stats() (1.1. 00:00 - 1.1. Folgejahr 00:00, exklusiv,
        siehe _calendar_period_bounds()) - keine zweite Zeitraum-Definition.

        `total_songs`/`total_artists`/`total_albums` werden aus der
        VOLLSTÄNDIGEN Jahres-History bestimmt (nicht aus den Top-10/Top-5-
        Listen abgeleitet):
          - total_songs: Anzahl eindeutiger _identity_key("title")
          - total_artists: Anzahl eindeutiger, gesplitteter Artist-Namen
            (_split_artists(), dieselben Regeln wie top_artists_split)
          - total_albums: Anzahl eindeutiger _identity_key("album")

        `monthly_plays` enthält IMMER genau 12 Einträge (Januar-Dezember,
        fehlende Monate 0), aus demselben Durchlauf über parsed_entries
        wie `total_plays` berechnet - die Invariante
        `sum(plays for _, plays in monthly_plays) == total_plays` ist
        dadurch strukturell garantiert (keine zweite Datenquelle, siehe
        Master-Prompt Abschnitt 16.1).

        `highlights` enthält in v1 AUSSCHLIESSLICH `strongest_month`
        (Monat mit den meisten Plays, bei Gleichstand der chronologisch
        erste - `max()` über eine in Jan-Dez-Reihenfolge iterierte Liste
        liefert bereits den ersten Treffer bei Ties). `delta_pct` ist
        `None` bei < 3 aktiven Monaten oder `total_plays == 0`, sonst ein
        nicht-negativer, gerundeter Prozentwert über dem Monatsdurchschnitt
        (structural garantiert nicht-negativ, da der stärkste Monat per
        Definition >= Durchschnitt liegt). KEINE weiteren Highlights
        (kein top_artist/top_song-Alias auf Ranking-Daten - das
        Datenmodell bleibt frei von Ranking-Duplikaten, siehe Abschnitt 18).

        `None` nur, wenn für `navidrome_username` überhaupt keine
        Verlaufsdaten existieren (identische Semantik zu generate_stats()).
        """
        if not navidrome_username:
            self.logger.error(
                "❌ generate_year_stats ohne navidrome_username aufgerufen. Abbruch."
            )
            return None

        history = self.repository.load(navidrome_username)
        if not history:
            self.logger.warning(
                f"⚠️ Keine Verlaufsdaten für '{navidrome_username}' verfügbar (Jahr)."
            )
            return None

        period_start, period_end = self._calendar_period_bounds("year", now=now)
        parsed_entries = self._parse_history_entries(
            history, navidrome_username, now=now
        )

        song_identities_seen: set = set()
        album_identities_seen: set = set()
        artist_identities_seen: set = set()
        song_counts: Dict[Tuple[str, str], int] = defaultdict(int)
        artist_split_counts: Dict[str, int] = defaultdict(int)
        monthly_counts: List[int] = [0] * 12
        total_plays = 0

        for entry_time, track_info in parsed_entries:
            if not (period_start <= entry_time < period_end):
                continue

            total_plays += 1
            monthly_counts[entry_time.month - 1] += 1

            song_key = self._identity_key(track_info, "title")
            song_identities_seen.add(song_key)
            song_counts[song_key] += 1

            album_identities_seen.add(self._identity_key(track_info, "album"))

            for split_artist in self._split_artists(
                track_info.get("artist") or "Unbekannt"
            ):
                artist_identities_seen.add(split_artist)
                artist_split_counts[split_artist] += 1

        top_songs_ranked = sorted(
            song_counts.items(), key=lambda x: x[1], reverse=True
        )[:10]
        top_artists_split_ranked = sorted(
            artist_split_counts.items(), key=lambda x: x[1], reverse=True
        )[:10]

        monthly_plays = [
            (GERMAN_MONTHS[i], monthly_counts[i]) for i in range(12)
        ]

        # Chronologisch erster Treffer bei Gleichstand (Abschnitt 19):
        # max() über eine Jan->Dez geordnete Sequenz liefert bereits den
        # ersten Index mit dem Maximalwert, kein zusätzlicher Tie-Break
        # nötig.
        strongest_idx = max(range(12), key=lambda i: monthly_counts[i])
        active_months = sum(1 for c in monthly_counts if c > 0)
        average_monthly_plays = total_plays / 12
        if active_months >= 3 and average_monthly_plays > 0:
            delta_pct = round(
                (monthly_counts[strongest_idx] - average_monthly_plays)
                / average_monthly_plays
                * 100
            )
        else:
            delta_pct = None

        year_stats = {
            "year": period_start.year,
            "period_start": period_start,
            "period_end": period_end,
            "total_plays": total_plays,
            "total_songs": len(song_identities_seen),
            "total_artists": len(artist_identities_seen),
            "total_albums": len(album_identities_seen),
            "monthly_plays": monthly_plays,
            "highlights": {
                "strongest_month": {
                    "name": GERMAN_MONTHS[strongest_idx],
                    "plays": monthly_counts[strongest_idx],
                    "delta_pct": delta_pct,
                },
            },
            "top_songs_detailed": [
                (title, artist, count)
                for (artist, title), count in top_songs_ranked
            ],
            "top_artists_split": top_artists_split_ranked,
            "navidrome_username": navidrome_username,
        }

        self.logger.info(
            f"✅ Jahresstatistik für '{navidrome_username}' ({year_stats['year']}) "
            f"generiert: {total_plays} Wiedergaben, "
            f"{year_stats['total_songs']} Songs, {year_stats['total_artists']} Artists."
        )

        return year_stats

    def get_last_played_song(
        self, navidrome_username: str = None
    ) -> Optional[Dict[str, Any]]:
        """
        Gibt den zuletzt gespielten Song für einen bestimmten Navidrome-Benutzer zurück.
        """
        if not navidrome_username:
            self.logger.error(
                "❌ get_last_played_song ohne navidrome_username aufgerufen. Abbruch."
            )
            return None

        history = self.repository.load(navidrome_username)
        if not history:
            self.logger.debug(
                f"📭 Keine Verlaufsdaten für '{navidrome_username}' verfügbar."
            )
            return None

        last_entry = history[-1]
        timestamp = last_entry.get("timestamp")

        if "tracks" in last_entry and last_entry["tracks"]:
            last_song = last_entry["tracks"][0].copy()
            last_song["timestamp"] = timestamp

            self.logger.debug(
                f"🔍 Letzter Song für '{navidrome_username}': '{last_song.get('title')}'"
            )
            return last_song

        self.logger.debug(
            f"⚠️ Letzter Verlaufseintrag für '{navidrome_username}' enthält keine Tracks."
        )
        return None

    def get_play_count_by_artist(
        self, artist_name: str, navidrome_username: str = None, period: str = "month"
    ) -> int:
        """Gibt die Anzahl der Wiedergaben für einen bestimmten Künstler zurück."""
        if not navidrome_username:
            self.logger.error(
                "❌ get_play_count_by_artist ohne navidrome_username aufgerufen. Abbruch."
            )
            return 0

        self.logger.debug(
            f"🔍 Zähle Wiedergaben für Künstler '{artist_name}' bei '{navidrome_username}' ({period})"
        )
        stats = self.generate_stats(period, navidrome_username)

        if not stats or "top_artists" not in stats:
            self.logger.debug(
                f"ℹ️ Keine Statistikdaten für '{navidrome_username}' ({period}) verfügbar."
            )
            return 0

        for artist, count in stats["top_artists"]:
            if artist.lower() == artist_name.lower():
                self.logger.debug(
                    f"🎵 Künstler '{artist_name}' hat {count} Wiedergaben bei '{navidrome_username}' im Zeitraum '{period}'"
                )
                return count

        self.logger.debug(
            f"ℹ️ Künstler '{artist_name}' nicht in Top-Liste für '{navidrome_username}' ({period}) gefunden (könnte 0 Plays haben)."
        )
        return 0

    def generate_genre_stats(
        self, navidrome_username: str = None, top_n: int = 10
    ) -> Optional[Dict[str, Any]]:
        """Zählt Plays je Genre über den gesamten Wiedergabeverlauf (NAV-F8,
        Navidrome Menu System Audit). V1 bewusst einfach gehalten
        (Nutzer-Vorgabe): kein Kalenderzeitraum wie bei generate_stats()
        (All-Time, analog zu get_last_played_song()), absteigend nach
        Plays, Top `top_n` (Default 10). Reine Wiederverwendung von
        `_parse_history_entries()`/`self.repository` - keine neue
        Statistics-Pipeline.

        Nutzt AUSSCHLIESSLICH das strukturierte `"genres"`-Feld
        (`List[str]`, von `PlayHistoryPoller` aus Navidromes
        `[{"name": "Hip Hop"}, ...]`-Response extrahiert) - NICHT das
        einfache `"genre"`-Feld (bleibt für andere/künftige Consumer
        unverändert erhalten, wird hier bewusst ignoriert). Ein Multi-
        Genre-Track zählt für JEDES ihm zugeordnete Genre einmal (z. B.
        "Hip Hop"+"Deutschrap"+"Emo Rap"+"Cloud Rap" bei einem einzigen
        Play → alle vier +1) - die Summe aller `top_genres`-Counts kann
        daher GRÖSSER als `total_plays_with_genre` sein, das ist
        erwartetes Verhalten (analog zu `_split_artists()`/
        `top_artists_split`). Doppelte Genre-Namen INNERHALB desselben
        Plays werden nur einmal gezählt (Set-Deduplizierung pro Play,
        zusätzlich zur bereits in `PlayHistoryPoller._extract_genre_names()`
        erfolgten Deduplizierung - robust auch gegen älteren/nicht
        deduplizierten Bestand).

        Tracks ohne (nicht-leere) `"genres"`-Liste werden übersprungen -
        weder in `total_plays_with_genre` noch in `top_genres` gezählt.
        Betrifft ältere Verlaufseinträge (vor NAV-F8) und Navidrome-
        Instanzen/-Konfigurationen ohne strukturierte Genre-Daten. Keine
        "Unbekannt"-Sammelkategorie, keine Aufsplittung von String-
        Trennzeichen (`;`/`,`/`/`) - Navidrome liefert bereits eine
        strukturierte Liste, ein zusätzliches String-Parsing wäre
        fehleranfällig und unnötig. Keine rückwirkende Rekonstruktion aus
        Datei-Tags oder der aktuellen Library - ausschließlich bereits
        persistierte PlayHistory-Daten. Der
        Verlauf bleibt vollständig erhalten, ältere Plays ohne Genre
        bleiben daher dauerhaft ohne Genre-Angabe.

        Returns:
            Optional[Dict[str, Any]]: {
                "navidrome_username": str,
                "total_plays_with_genre": int,  # Plays mit >=1 Genre (nicht Summe der Genre-Counts)
                "top_genres": List[Tuple[str, int]],  # (genre, count), absteigend
            } oder `None`, wenn für `navidrome_username` überhaupt keine
            Verlaufsdaten existieren (Account hat noch nie etwas
            abgespielt) - existiert Verlauf, aber ohne verwertbare
            Genre-Angaben, wird stattdessen ein gültiges Dict mit leerer
            `top_genres`-Liste zurückgegeben.
        """
        if not navidrome_username:
            self.logger.error(
                "❌ generate_genre_stats ohne navidrome_username aufgerufen. Abbruch."
            )
            return None

        history = self.repository.load(navidrome_username)
        if not history:
            self.logger.debug(
                f"📭 Keine Verlaufsdaten für '{navidrome_username}' verfügbar (Genre-Stats)."
            )
            return None

        parsed_entries = self._parse_history_entries(history, navidrome_username)

        genre_counts: Dict[str, int] = defaultdict(int)
        total_plays_with_genre = 0

        for _entry_time, track_info in parsed_entries:
            genres_raw = track_info.get("genres") or []
            if not isinstance(genres_raw, list):
                continue
            # Set-Deduplizierung pro Play: dieselbe Genre-Zeichenkette darf
            # innerhalb EINES Plays nicht doppelt gezaehlt werden.
            genres_for_play = {
                g.strip() for g in genres_raw if isinstance(g, str) and g.strip()
            }
            if not genres_for_play:
                continue
            total_plays_with_genre += 1
            for genre in genres_for_play:
                genre_counts[genre] += 1

        top_genres = sorted(
            genre_counts.items(), key=lambda x: x[1], reverse=True
        )[:top_n]

        return {
            "navidrome_username": navidrome_username,
            "total_plays_with_genre": total_plays_with_genre,
            "top_genres": top_genres,
        }

    @staticmethod
    def _time_of_day_bucket(hour: int) -> str:
        """Ordnet eine Stunde (0-23) einem von vier Tageszeit-Buckets zu
        (Music DNA v1): Morgens 6-11, Nachmittags 12-17, Abends 18-22,
        Nachts 23-5. Feste, unkonfigurierbare Grenzen - für v1 bewusst
        einfach gehalten (Chat-Charakterisierung 2026-09-15)."""
        if 6 <= hour <= 11:
            return "morgens"
        if 12 <= hour <= 17:
            return "nachmittags"
        if 18 <= hour <= 22:
            return "abends"
        return "nachts"

    def generate_music_dna(
        self, navidrome_username: str = None, top_n: int = 5,
    ) -> Optional[Dict[str, Any]]:
        """Music DNA v1 (Chat-Charakterisierung 2026-09-15): All-Time-
        Hörprofil aus bereits vorhandenen Play-History-Daten - reine
        Wiederverwendung von `_parse_history_entries()`/`_identity_key()`/
        `_split_artists()`, keine neue Statistics-Pipeline.

        Bewusst NICHT Teil von v1 (siehe Charakterisierung):
          - Erscheinungsjahr/-jahrzehnt: die Play-History speichert nur den
            Play-Zeitpunkt, nicht das Erscheinungsjahr des Tracks - dafür
            wäre ein zusätzlicher Metadaten-Join pro Track nötig (eigene,
            spätere Entscheidung).
          - Skip-Verhalten: der Poller erkennt nur "läuft gerade" per
            Intervall-Polling, kein Start/Skip/Ende-Ereignis - mit dem
            aktuellen Datenmodell nicht messbar.
          - Favoriten-Abgleich (Navidrome `getStarred2`): diese Klasse
            macht laut Klassen-Docstring bewusst KEINEN externen API-
            Zugriff; ein Abgleich müsste in `StatistikService`/im Handler
            erfolgen und funktioniert dort ohnehin nur für den EINEN in
            `Config.NAVIDROME_USER` hinterlegten Account, nicht pro
            `navidrome_username` - für v1 deshalb ganz weggelassen statt
            eines irreführenden Teil-Ergebnisses.
          - Rolling-Window (z. B. "letzte 90 Tage"): All-Time only (analog
            zu `generate_genre_stats()`) - ein neues Rolling-Window wäre
            exakt das Muster, das `_calendar_period_bounds()` bewusst
            abgelöst hat (siehe Klassen-Docstring oben).

        Genre-Prozente beziehen sich auf `total_plays_with_genre` (Plays
        mit mind. einer Genre-Angabe), nicht auf `total_plays` - identische
        Konvention wie `generate_genre_stats()` (keine "Unbekannt"-
        Sammelkategorie). Artist-/Tageszeit-/Repeat-Prozente beziehen sich
        auf `total_plays`. Ein Multi-Genre-Play zählt für jedes Genre
        einmal, die Summe der Genre-Prozente kann daher > 100 sein
        (identisch zu `generate_genre_stats()`/`top_artists_split`).

        `repeat_rate_pct`: Anteil der Plays, die auf bereits zuvor
        gespielte Songs entfallen (`(total_plays - unique_songs) /
        total_plays`) - 0% bedeutet "jeder Play war ein anderer Song",
        hohe Werte bedeuten viel Wiederholung derselben Songs.

        `None` nur, wenn für `navidrome_username` überhaupt keine
        Verlaufsdaten existieren (identische Semantik zu den übrigen
        generate_*-Methoden dieser Klasse).
        """
        if not navidrome_username:
            self.logger.error(
                "❌ generate_music_dna ohne navidrome_username aufgerufen. Abbruch."
            )
            return None

        history = self.repository.load(navidrome_username)
        if not history:
            self.logger.debug(
                f"📭 Keine Verlaufsdaten für '{navidrome_username}' verfügbar (Music DNA)."
            )
            return None

        parsed_entries = self._parse_history_entries(history, navidrome_username)
        total_plays = len(parsed_entries)

        empty_time_of_day = {"morgens": 0.0, "nachmittags": 0.0, "abends": 0.0, "nachts": 0.0}

        if total_plays == 0:
            return {
                "navidrome_username": navidrome_username,
                "total_plays": 0,
                "unique_songs": 0,
                "top_genres_pct": [],
                "top_artists_pct": [],
                "time_of_day_pct": empty_time_of_day,
                "repeat_rate_pct": 0.0,
            }

        genre_counts: Dict[str, int] = defaultdict(int)
        total_plays_with_genre = 0
        artist_split_counts: Dict[str, int] = defaultdict(int)
        song_counts: Dict[Tuple[str, str], int] = defaultdict(int)
        time_bucket_counts: Dict[str, int] = defaultdict(int)

        for entry_time, track_info in parsed_entries:
            genres_raw = track_info.get("genres") or []
            if isinstance(genres_raw, list):
                genres_for_play = {
                    g.strip() for g in genres_raw if isinstance(g, str) and g.strip()
                }
                if genres_for_play:
                    total_plays_with_genre += 1
                    for genre in genres_for_play:
                        genre_counts[genre] += 1

            for split_artist in self._split_artists(track_info.get("artist") or "Unbekannt"):
                artist_split_counts[split_artist] += 1

            song_counts[self._identity_key(track_info, "title")] += 1
            time_bucket_counts[self._time_of_day_bucket(entry_time.hour)] += 1

        top_genres = sorted(genre_counts.items(), key=lambda x: x[1], reverse=True)[:top_n]
        top_artists = sorted(
            artist_split_counts.items(), key=lambda x: x[1], reverse=True
        )[:top_n]

        top_genres_pct = [
            (genre, round(count / total_plays_with_genre * 100, 1))
            for genre, count in top_genres
        ] if total_plays_with_genre else []

        top_artists_pct = [
            (artist, round(count / total_plays * 100, 1))
            for artist, count in top_artists
        ]

        time_of_day_pct = {
            bucket: round(time_bucket_counts.get(bucket, 0) / total_plays * 100, 1)
            for bucket in empty_time_of_day
        }

        unique_songs = len(song_counts)
        repeat_rate_pct = round((total_plays - unique_songs) / total_plays * 100, 1)

        result = {
            "navidrome_username": navidrome_username,
            "total_plays": total_plays,
            "unique_songs": unique_songs,
            "top_genres_pct": top_genres_pct,
            "top_artists_pct": top_artists_pct,
            "time_of_day_pct": time_of_day_pct,
            "repeat_rate_pct": repeat_rate_pct,
        }

        self.logger.info(
            f"✅ Music DNA für '{navidrome_username}' generiert: {total_plays} Plays, "
            f"{unique_songs} eindeutige Songs, Repeat-Rate {repeat_rate_pct}%."
        )
        return result

    def generate_recap(
        self,
        navidrome_username: str = None,
        year: Optional[int] = None,
        month: Optional[int] = None,
        bpm_lookup: Optional[Callable[[Dict[str, Any]], Optional[int]]] = None,
        now: Optional[datetime] = None,
        duration_lookup: Optional[DurationLookup] = None,
    ) -> Optional[Dict[str, Any]]:
        """Rückblick auf ein Kalenderjahr oder einen Monat, für Jahre zusätzlich
        mit der Entwicklung je Monat.

        Nichts wird geschätzt: fehlende Daten werden in `coverage` ausgewiesen.
        "Neu" heißt "erstmals im aufgezeichneten Verlauf" und ist nur belastbar,
        wenn die Aufzeichnung deutlich vor der Periode beginnt
        (`new_artists_reliable`).
        Der Vergleich zur Vorperiode entfällt, wenn diese nicht vollständig
        aufgezeichnet ist.

        `bpm_lookup` liefert das Tempo eines Verlaufs-Tracks (der Calculator
        greift selbst auf keine Library zu); ohne ihn fehlt die BPM-Auswertung.
        `duration_lookup` ergänzt ebenso die Dauer von Plays, die ohne Dauer
        aufgezeichnet wurden. `plays_with_duration` nennt, für wie viele Plays
        die Hörzeit gilt.

        `None`, wenn es für den Nutzer keinen Verlauf gibt.
        """
        if not navidrome_username:
            self.logger.error("❌ generate_recap ohne navidrome_username aufgerufen. Abbruch.")
            return None
        history = self.repository.load(navidrome_username)
        if not history:
            return None
        now = now or datetime.now()
        entries = self._parse_history_entries(history, navidrome_username, now=now)
        if not entries:
            return None

        year = year or now.year
        start = datetime(year, month or 1, 1)
        if month:
            end = datetime(year + (month == 12), month % 12 + 1, 1)
            previous_start = datetime(year - (month == 1), (month - 2) % 12 + 1, 1)
        else:
            end = datetime(year + 1, 1, 1)
            previous_start = datetime(year - 1, 1, 1)
        first_entry = entries[0][0]

        first_seen_artist: Dict[str, datetime] = {}
        for when, track in entries:
            for artist in self._split_artists(track.get("artist") or "Unbekannt"):
                first_seen_artist.setdefault(artist, when)

        in_period = [(w, t) for w, t in entries if start <= w < end]
        summary = self._summarize_plays(in_period, bpm_lookup, duration_lookup)
        new_artists = [a for a, when in first_seen_artist.items() if start <= when < end]
        play_counts = dict(summary["artists"])
        new_artists.sort(key=lambda a: (-play_counts.get(a, 0), a.casefold()))

        months = []
        if not month:
            for number in range(1, 13):
                in_month = [(w, t) for w, t in in_period if w.month == number]
                if not in_month:
                    continue
                part = self._summarize_plays(in_month, bpm_lookup, duration_lookup)
                months.append({
                    "month": number,
                    "name": GERMAN_MONTHS[number - 1],
                    "plays": part["total_plays"],
                    "listening_seconds": part["listening_seconds"],
                    "plays_with_duration": part["plays_with_duration"],
                    "top_artists": part["artists"][:3],
                    "top_genres": part["genres"][:3],
                    "plays_with_genre": part["plays_with_genre"],
                    "new_artists": sum(
                        1 for a, w in first_seen_artist.items()
                        if start <= w < end and w.month == number
                    ),
                    "median_bpm": part["median_bpm"],
                })

        last_month = 12 if year < now.year else now.month
        wanted = [month] if month else range(1, last_month + 1)
        recorded = {(w.year, w.month) for w, _ in entries}
        previous = None
        if first_entry <= previous_start:
            before = self._summarize_plays(
                [(w, t) for w, t in entries if previous_start <= w < start], None, duration_lookup
            )
            previous = {
                "total_plays": before["total_plays"],
                "listening_seconds": before["listening_seconds"],
                "plays_with_duration": before["plays_with_duration"],
                "total_artists": len(before["artists"]),
                "total_albums": len(before["albums"]),
            }
        return {
            "navidrome_username": navidrome_username,
            "year": year,
            "month": month,
            "total_plays": summary["total_plays"],
            "listening_seconds": summary["listening_seconds"],
            "plays_with_duration": summary["plays_with_duration"],
            "total_songs": len(summary["tracks"]),
            "total_artists": len(summary["artists"]),
            "total_albums": len(summary["albums"]),
            "top_artists": summary["artists"][:50],
            "top_tracks": [(title, artist, n) for (artist, title), n in summary["tracks"][:100]],
            "top_albums": [(album, artist, n) for (artist, album), n in summary["albums"][:20]],
            "top_genres": summary["genres"][:15],
            "plays_with_genre": summary["plays_with_genre"],
            "bpm_distribution": summary["bpm_distribution"],
            "plays_with_bpm": summary["plays_with_bpm"],
            "median_bpm": summary["median_bpm"],
            "new_artists": new_artists[:50],
            "new_artist_count": len(new_artists),
            "new_artists_reliable": first_entry <= start - _NEW_ARTIST_LOOKBACK,
            "previous_total_plays": previous["total_plays"] if previous else None,
            "previous": previous,
            "time_of_day": summary["time_of_day"],
            "months": months,
            "available_years": sorted({w.year for w, _ in entries}, reverse=True),
            "coverage": {
                "first_entry": first_entry,
                "missing_months": [
                    GERMAN_MONTHS[m - 1] for m in wanted
                    if (year, m) >= (first_entry.year, first_entry.month) and (year, m) not in recorded
                ],
            },
        }

    def _summarize_plays(
        self,
        entries: List[Tuple[datetime, Dict[str, Any]]],
        bpm_lookup: Optional[Callable[[Dict[str, Any]], Optional[int]]],
        duration_lookup: Optional[DurationLookup] = None,
    ) -> Dict[str, Any]:
        artists: Dict[str, int] = defaultdict(int)
        tracks: Dict[Tuple[str, str], int] = defaultdict(int)
        albums: Dict[Tuple[str, str], int] = defaultdict(int)
        genres: Dict[str, int] = defaultdict(int)
        tempos: List[int] = []
        time_of_day = {"morgens": 0, "nachmittags": 0, "abends": 0, "nachts": 0}
        plays_with_genre = 0
        plays_with_duration = 0
        seconds = 0
        for when, track in entries:
            time_of_day[self._time_of_day_bucket(when.hour)] += 1
            for artist in self._split_artists(track.get("artist") or "Unbekannt"):
                artists[artist] += 1
            tracks[self._identity_key(track, "title")] += 1
            albums[self._identity_key(track, "album")] += 1
            raw = track.get("genres")
            names = {g.strip() for g in raw if isinstance(g, str) and g.strip()} if isinstance(raw, list) else set()
            plays_with_genre += bool(names)
            for genre in names:
                genres[genre] += 1
            duration = self._play_seconds(track, duration_lookup)
            if duration:
                seconds += duration
                plays_with_duration += 1
            bpm = bpm_lookup(track) if bpm_lookup else None
            if bpm:
                tempos.append(bpm)

        def ranked(counts):
            return sorted(counts.items(), key=lambda item: (-item[1], str(item[0]).casefold()))

        buckets: Dict[int, int] = defaultdict(int)
        for bpm in tempos:
            buckets[bpm // 20 * 20] += 1
        return {
            "total_plays": len(entries),
            "listening_seconds": int(seconds),
            "plays_with_duration": plays_with_duration,
            "time_of_day": time_of_day,
            "artists": ranked(artists),
            "tracks": ranked(tracks),
            "albums": ranked(albums),
            "genres": ranked(genres),
            "plays_with_genre": plays_with_genre,
            "bpm_distribution": [(f"{low}–{low + 19}", buckets[low]) for low in sorted(buckets)],
            "plays_with_bpm": len(tempos),
            "median_bpm": round(median(tempos)) if tempos else None,
        }

    def export_stats_to_json(
        self, navidrome_username: str = None, period: str = "month"
    ) -> Optional[Path]:
        """Exportiert die Statistiken als JSON-Datei."""
        if not navidrome_username:
            self.logger.error(
                "❌ export_stats_to_json ohne navidrome_username aufgerufen. Abbruch."
            )
            return None

        stats = self.generate_stats(period, navidrome_username)
        if not stats:
            self.logger.warning(
                f"⚠️ Keine Statistiken für '{navidrome_username}' zum Export verfügbar (Zeitraum: {period})"
            )
            return None

        safe_username = self.repository.sanitize_username(navidrome_username)
        export_file = (
            self.export_dir
            / f"statistics_{period}_{safe_username}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )

        # Baseline v5/v6 Technical Debt: vorher direktes open(export_file, "w")
        # - ein Prozessabbruch/Fehler waehrend json.dump() konnte eine
        # unvollstaendige/korrupte Export-Datei hinterlassen (export_file
        # selbst ist dank des Sekunden-Zeitstempels im Dateinamen immer neu,
        # ueberschreibt also keinen vorherigen Export - das Risiko betrifft
        # nur diese eine, gerade erst erzeugte Datei). Jetzt: write-tmp +
        # atomarer os.replace(), analog zu DuplicateCache._write_json_atomic()/
        # MetadataCache.store().
        tmp_file = export_file.with_name(f"{export_file.name}.tmp_{int(time.time() * 1000)}")
        try:
            self.export_dir.mkdir(exist_ok=True)

            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(stats, f, indent=2, ensure_ascii=False, default=str)
            os.replace(tmp_file, export_file)

            self.logger.info(
                f"📤 Statistiken für '{navidrome_username}' erfolgreich exportiert: {export_file}"
            )
            return export_file

        except Exception as e:
            self.logger.error(
                f"❌ Fehler beim Export der Statistiken für '{navidrome_username}': {e}",
                exc_info=True,
            )
            try:
                tmp_file.unlink(missing_ok=True)
            except OSError:
                pass
            return None
