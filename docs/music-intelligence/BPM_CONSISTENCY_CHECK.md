# BPM-Konsistenztest (zweites, unabhängiges Verfahren)

Stand: 2026-12-20 · Werkzeug: `scripts/bpm_consistency_check.py` · Tests: `tests/test_bpm_consistency_check.py`

Der Test prüft, ob ein zweites, anders gebautes Verfahren die Essentia-Werte der Gruppe
„Schätzer einig, aber Confidence zu niedrig" bestätigt. Er ist ein **Konsistenztest und kein
Beweis für den musikalisch richtigen Wert**. Es werden keine Grenzwerte geändert und kein Track
freigegeben. Die Musikbibliothek wird nur gelesen.

## 1. Gruppe und Stichprobe

| Punkt | Festlegung |
|---|---|
| Grundgesamtheit | 185 Tracks: Status `MISSING`, Analyse `LOW_CONFIDENCE`, RhythmExtractor2013 und Percival höchstens 4 % auseinander, Abstand höchstens 0,5 BPM, Confidence unter 1,5 |
| Nicht enthalten | 38 Tracks mit gleichem Abstand, aber Confidence ab 1,5 (sie scheitern nur an der Beat-Streuung über 0,08) |
| Verfahren | Geschichtet nach Confidence-Terzil (3) × Tempoklasse (unter 95, 95–125, ab 125 BPM), proportionale Zuteilung (Largest Remainder), Ziehung je Schicht mit `random.Random(20261220)` aus der nach Pfad sortierten Schicht |
| Umfang | 40 Tracks, Wiederholung mit gleichem Seed liefert dieselbe Auswahl (geprüft: Auswahl, Werte und SHA-256 identisch) |
| Kontrollgruppe | 40 Tracks, gleiches Verfahren, gezogen aus den 463 bereits freigegebenen und geschriebenen Tracks (Journal `BPM_WRITE`/`SUCCESS`). Sie zeigt, wie oft das zweite Verfahren selbst bei Tracks mit hoher Confidence abweicht |
| Roh-Ergebnis | `data/bpm_consistency_result.json` (lokal, git-ignoriert) |

Dateipfade: Bibliothekswurzel `/mnt/musik_bilder/library`, dazu der Pfad aus der Tabelle in Abschnitt 4.

## 2. Zweites Verfahren

| Aspekt | Essentia (bisher) | Zweites Verfahren |
|---|---|---|
| Dekodierung | Essentia-Loader, 44,1 kHz, bis 6 min | `ffmpeg` per Pipe, mono 22,05 kHz |
| Signalausschnitt | Beginn des Tracks | 5 Fenster à ≤ 24 s um 15, 32, 50, 68, 85 % der Spieldauer, Intro und Outro (je 8 %) ausgespart |
| Algorithmus | Beat-Tracking (multifeature) bzw. Percival | Spektralfluss über 24 logarithmische Bänder, Autokorrelation, Score = Mittel der Autokorrelation bei 1–4 Schlagperioden |
| Oktav-Entscheidung | – | schwacher Tempo-Prior (Log-Normal, Zentrum 110 BPM, σ 1,5 Oktaven) nur als Tiebreaker, der Wert ohne Prior steht zusätzlich in der Tabelle |
| Streuung | Beat-CV | Anteil der Fenster, die mit dem Gesamtwert übereinstimmen (Toleranz 3 %) |

Validierung an synthetischen Pulsen mit bekanntem Tempo: 75, 100, 117,5, 128 und 140 BPM werden auf 1 % genau
getroffen, 174 BPM wird als Treffer oder als Halb-/Doppeltempo gekennzeichnet (bei perfekt regelmäßigen Pulsen
ist die Oktave ein echtes Unentschieden), Stille liefert keinen Wert.

Beziehung zum Essentia-Kandidaten (Hauptschätzer):

| Klasse | Bedingung |
|---|---|
| Übereinstimmung | Abweichung höchstens 3 % und mindestens 60 % der Fenster stimmen überein |
| Halb-/Doppeltempo | Verhältnis 2:1 oder 1:2 (±4 %) |
| 3:2 / 4:3 | Verhältnis 3:2, 2:3, 4:3 oder 3:4 (±4 %), also eine andere metrische Ebene |
| unklar | weniger als 60 % der Fenster stimmen überein |
| Widerspruch | anderes Verhältnis |

## 3. Ergebnis

| Klasse | Stichprobe (n = 40) | Kontrollgruppe (n = 40) |
|---|---|---|
| Übereinstimmung, Fenster ≥ 80 % einig | 25 | 27 |
| Übereinstimmung, Fenster 60 % einig | 2 | 6 |
| Halb-/Doppeltempo | 5 | 4 |
| 3:2 oder 4:3 | 3 | 1 |
| unklar | 5 | 2 |
| Widerspruch (fremdes Tempo) | 0 | 0 |
| Fehler beim Dekodieren | 0 | 0 |
| **Übereinstimmung gesamt** | **27 (68 %, 95-%-Intervall 52–80 %)** | **33 (82 %, 68–91 %)** |
| Übereinstimmung oder Oktave | 32 (80 %) | 37 (92 %) |

| Messwert | Stichprobe | Kontrolle |
|---|---|---|
| Abweichung bei Übereinstimmung (Median / Maximum) | 0,16 / 1,02 BPM | 0,16 / 2,05 BPM |
| Übereinstimmungen innerhalb 1 BPM | 26 von 27 | 31 von 33 |
| Unterschied Stichprobe gegen Kontrolle | Fisher-Test p = 0,20 (nicht signifikant, bei n = 40 je Gruppe) | |

Beobachtungen:

- Das zweite Verfahren bestätigt bei 27 von 40 Tracks den Kandidaten, bei allen 27 bis auf 1 BPM genau.
- Als Gesamtwert liefert es in keinem Fall ein fremdes Tempo (einzelne Fenster weichen vereinzelt ab). Jede Abweichung ist eine metrische Verwandtschaft (Oktave 2:1 bei 5 Tracks, 3:2 bei 1, 4:3 bei 2) oder unklar (5).
  Bei 3 der 5 unklaren Tracks (Nr. 7, 10, 18) zeigen die Fenster zwei Gruppen im Verhältnis 4:3 zum Kandidaten, kein fremdes Tempo.
- Alle 5 Oktav-Fälle der Stichprobe und alle 4 der Kontrolle sind „zweites Verfahren = halber Wert". Das ist eine Eigenheit des zweiten Verfahrens, die auch bei den bestätigten Tracks (Confidence 2,0–3,1) auftritt. Sie sagt nichts gegen den Essentia-Kandidaten.
- Die Stichprobe liegt 14 Prozentpunkte unter der Kontrolle. Der Unterschied ist bei dieser Größe nicht belastbar. Eine Verschlechterung bei niedriger Confidence ist plausibel, aber nicht gezeigt.

## 4. Grenzen

- Beide Verfahren hören dasselbe Audiosignal. Mehrdeutigkeiten der Musik (Oktave, Triolen, Halftime-Trap) betreffen beide. Gerade diese Fälle bleiben mit dem Test unentschieden.
- Das zweite Verfahren löst Halb-/Doppeltempo nicht auf, es kennzeichnet es nur.
- Die Stichprobe von 40 aus 185 erlaubt nur grobe Hochrechnungen (Übereinstimmung 52–80 %).
- `tmpo` ist ganzzahlig. Das zweite Verfahren bestätigt die Größenordnung (3 %), nicht die Ganzzahl.
- Der Konsistenztest ersetzt weder Hörprüfung noch Tap-Tempo.

## 5. Einzelergebnisse der Stichprobe

BPM-Angaben in der Reihenfolge: Essentia (RhythmExtractor2013), Percival, zweites Verfahren (mit Prior), zweites Verfahren ohne Prior.
„Fenster" ist der Anteil einiger Fenster, „Support" der Score beim Kandidaten relativ zum Maximum (1,0 = der Kandidat ist die Spitze).

| Nr. | Pfad (relativ zur Bibliothek) | Essentia | Percival | 2. Verf. | ohne Prior | Beziehung | Conf. | Beat-CV | Fenster | Support | Werte je Fenster |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `01099/2022 - Altbau/08 - Dies & Das.m4a` | 128.8 | 129.2 | 129.2 | 129.2 | Übereinstimmung | 1.27 | 0.031 | 1.0 | 1.00 | 129.2, 129.2, 129.2, 129.2, 129.2 |
| 2 | `01099/2022 - Altbau/13 - nullzehnneunundneunzig ist die family.m4a` | 85.0 | 84.7 | 85.0 | 85.0 | Übereinstimmung | 0.73 | 0.028 | 1.0 | 1.00 | 85.1, 85.1, 85.1, 85, 85 |
| 3 | `01099/2023 - Blaue Stunden/10 - Neustadt.m4a` | 125.9 | 126.0 | 126.0 | 63.0 | Übereinstimmung | 1.47 | 0.040 | 1.0 | 0.96 | 126, 126, 126, 126, 126 |
| 4 | `01099/2024 - Kinder der Nacht/04 - Flasche kreist.m4a` | 135.0 | 135.1 | 135.1 | 135.1 | Übereinstimmung | 1.27 | 0.064 | 0.8 | 1.00 | 135.1, 89.9, 135.1, 135.1, 135.1 |
| 5 | `01099/2024 - Kinder der Nacht/06 - Verschwendete Zeit.m4a` | 135.4 | 135.1 | 135.1 | 135.1 | Übereinstimmung | 1.47 | 0.039 | 1.0 | 1.00 | 135.1, 135.1, 135.1, 135.1, 135.1 |
| 6 | `01099/2024 - Kinder der Nacht/11 - Weil du mir fehlst.m4a` | 110.2 | 110.0 | 110.0 | 55.0 | Übereinstimmung | 1.46 | 0.027 | 1.0 | 0.88 | 110, 110, 110, 110, 110 |
| 7 | `1986zig/2022 - Zweite Chance/06 - Zweite Chance.m4a` | 77.4 | 77.7 | 77.5 | 77.5 | unklar | 0.67 | 0.148 | 0.4 | 1.00 | 77.5, 103.4, 103.4, 103.4, 77.9 |
| 8 | `1986zig/2022 - Zweite Chance/14 - Goldraub.m4a` | 87.0 | 86.9 | 86.9 | 86.9 | Übereinstimmung | 1.06 | 0.202 | 0.8 | 1.00 | 86.9, 86.9, 86.9, 86.9, 116.1 |
| 9 | `1986zig/2024 - Einer von Euch/02 - Gewitter.m4a` | 105.0 | 104.9 | 104.9 | 52.5 | Übereinstimmung | 1.21 | 0.070 | 1.0 | 0.96 | 105, 104.9, 104.9, 104.9, 104.9 |
| 10 | `1986zig/2024 - Einer von Euch/16 - Hör nicht auf.m4a` | 80.0 | 80.1 | 80.1 | 80.1 | unklar | 1.27 | 0.012 | 0.4 | 1.00 | 80.1, 106.6, 106.6, 106.6, 80.1 |
| 11 | `1986zig/2024 - Einer von Euch/18 - Ich schwör bei Gott.m4a` | 86.0 | 86.1 | 86.1 | 172.3 | Übereinstimmung | 1.04 | 0.109 | 0.8 | 1.00 | 86.1, 172.3, 86.1, 86.1, 86.1 |
| 12 | `Alligatoah/Singles/2015 - Narben.m4a` | 100.3 | 100.3 | 100.0 | 50.0 | Übereinstimmung | 1.33 | 0.054 | 0.8 | 0.92 | 100, 100, 99.9, 50, 102 |
| 13 | `Alligatoah/Singles/2019 - WILLST DU.m4a` | 126.1 | 126.0 | 63.0 | 63.0 | unklar | 0.95 | 0.105 | 0.4 | 0.83 | 126, 126, 63, 63, 102 |
| 14 | `Clueso/2014 - Stadtrandlichter/12 - Still.m4a` | 139.5 | 139.7 | 139.7 | 139.7 | Übereinstimmung | 1.38 | 0.018 | 0.8 | 1.00 | 139.7, 139.7, 139.7, 139.7, 69.8 |
| 15 | `Eli Preiss/2024 - fuck (ich liebe dich)/03 - Ohne Dich.m4a` | 129.6 | 130.0 | 130.0 | 65.0 | Übereinstimmung | 1.38 | 0.027 | 0.8 | 0.93 | 130, 130, 130, 65, 130 |
| 16 | `Gustav/2023 - Luftballon EP/02 - Luftballon.m4a` | 123.0 | 123.0 | 123.0 | 123.0 | Übereinstimmung | 1.36 | 0.067 | 1.0 | 1.00 | 123, 123, 123, 123, 123 |
| 17 | `Gustav/2023 - Luftballon EP/04 - Acryl.m4a` | 131.9 | 131.7 | 132.5 | 66.0 | Übereinstimmung | 1.14 | 0.036 | 0.8 | 0.96 | 131.7, 132.5, 132.5, 66, 132.5 |
| 18 | `KASIMIR1441/2020 - ROTZLÖFFEL/04 - PUSSY AS F4CK.m4a` | 94.0 | 94.0 | 94.0 | 94.0 | unklar | 0.65 | 0.110 | 0.2 | 1.00 | 94, 125.3, 125.3, 125.3, 188 |
| 19 | `KitschKrieg/2023 - German Engineering 1/01 - BABY (GE1).m4a` | 132.0 | 132.1 | 66.0 | 66.0 | Halb-/Doppeltempo | 0.98 | 0.025 | 1.0 | 0.79 | 66, 66, 66, 66, 66 |
| 20 | `KitschKrieg/2023 - German Engineering 1/06 - SEARCHING (GE1).m4a` | 88.0 | 88.0 | 88.0 | 88.0 | Übereinstimmung | 1.42 | 0.052 | 1.0 | 1.00 | 88.1, 88, 88, 88, 88 |
| 21 | `Kygo/Singles/2026 - That's When You Know.m4a` | 123.7 | 123.8 | 124.0 | 62.0 | unklar | 0.59 | 0.122 | 0.4 | 0.87 | 105.5, 124, 62, 123.8, 62 |
| 22 | `LEA/2024 - Von der Schönheit und Zerbrechlichkeit der Dinge/08 - Ich mag dich.m4a` | 84.0 | 84.0 | 84.0 | 84.0 | Übereinstimmung | 1.09 | 0.022 | 1.0 | 1.00 | 84, 84, 84, 84, 84 |
| 23 | `Nina Chuba/2024 - Farbenblind EP/03 - Fliegen.m4a` | 117.4 | 117.5 | 117.5 | 117.5 | Übereinstimmung | 0.54 | 0.092 | 0.8 | 1.00 | 116.8, 117.4, 117.4, 77.2, 118.1 |
| 24 | `Paula Hartmann/2024 - kleine Feuer/08 - schwarze SUVs.m4a` | 114.6 | 114.8 | 114.9 | 114.9 | Übereinstimmung | 0.92 | 0.090 | 1.0 | 1.00 | 114.9, 114.9, 114.9, 114.9, 114.9 |
| 25 | `Paula Hartmann/2026 - Kinder mit Kippen/02 - zwei Punkte.m4a` | 95.1 | 94.8 | 94.9 | 94.9 | Übereinstimmung | 1.12 | 0.070 | 0.8 | 1.00 | 79.1, 94.9, 94.9, 94.9, 94.9 |
| 26 | `Symba/2024 - Liebe & Hass/14 - Ohne Schlaf.m4a` | 128.9 | 129.2 | 129.2 | 64.6 | Übereinstimmung | 1.30 | 0.019 | 0.8 | 0.96 | 64.6, 129.2, 129.2, 129.2, 129.2 |
| 27 | `Tom Odell/2024 - Black Friday/06 - The End Of The Summer.m4a` | 93.4 | 93.1 | 94.4 | 94.4 | Übereinstimmung | 0.75 | 0.041 | 1.0 | 1.00 | 93.5, 94, 94, 94.8, 93.6 |
| 28 | `Toobrokeforfiji/2023 - Schwarzgeld EP 2/05 - 2k19 Freestyle.m4a` | 139.6 | 139.7 | 93.4 | 93.4 | 3:2 | 0.88 | 0.127 | 0.6 | 0.99 | 93.4, 139.7, 93.4, 70, 93.4 |
| 29 | `Toobrokeforfiji/2023 - Schwarzgeld EP 2/15 - (D)ein Lächeln.m4a` | 129.8 | 130.0 | 130.0 | 65.0 | Übereinstimmung | 1.33 | 0.051 | 0.6 | 0.97 | 130, 86.7, 130, 86.8, 130.3 |
| 30 | `Trettmann/2024 - Your Love Is King 3/10 - Was Es Braucht.m4a` | 139.9 | 139.7 | 139.7 | 139.7 | Übereinstimmung | 1.39 | 0.023 | 0.6 | 1.00 | 93.4, 139.7, 139.7, 139.7, 93.4 |
| 31 | `Trettmann/Singles/2019 - STOLPERSTEINE.m4a` | 120.0 | 120.2 | 60.0 | 60.0 | Halb-/Doppeltempo | 1.21 | 0.112 | 0.8 | 0.81 | 60, 60, 120.2, 60, 60 |
| 32 | `UFO361/Singles/2024 - TÖTE MICH.m4a` | 110.3 | 110.0 | 110.0 | 55.0 | Übereinstimmung | 0.76 | 0.039 | 1.0 | 0.97 | 109.9, 109.4, 110, 110, 110 |
| 33 | `XAVER/2024 - ÜBER2 EP/07 - Phase.m4a` | 114.8 | 114.8 | 114.9 | 114.9 | Übereinstimmung | 0.74 | 0.024 | 1.0 | 1.00 | 114.8, 114.9, 114.9, 114.9, 114.9 |
| 34 | `Zartmann/2021 - 2 Blocks/01 - 2 BLOCKS.m4a` | 135.8 | 136.0 | 136.0 | 68.0 | Übereinstimmung | 1.02 | 0.058 | 0.8 | 0.95 | 136, 136, 136, 68, 136 |
| 35 | `makko/2020 - Leb es oder lass es/01 - Coco.m4a` | 80.0 | 80.1 | 80.1 | 80.1 | Übereinstimmung | 1.46 | 0.011 | 0.8 | 1.00 | 80.1, 80.1, 80.1, 80.1, 160.2 |
| 36 | `makko/2021 - Leb es oder lass es 2/04 - Feuerwerk im Kopf.m4a` | 91.9 | 91.9 | 123.0 | 123.0 | 4:3 | 1.02 | 0.145 | 0.6 | 0.98 | 91.9, 123, 91.9, 123, 123 |
| 37 | `makko/2021 - Leb es oder lass es 2/08 - Narben feat. Okfella.m4a` | 129.9 | 130.0 | 65.0 | 65.0 | Halb-/Doppeltempo | 1.04 | 0.020 | 0.8 | 0.88 | 65, 65, 130, 65, 65 |
| 38 | `makko/2023 - Lieb mich oder lass es, Pt.1+2/12 - Meine Mom meinte du wärst unsicher.m4a` | 108.1 | 108.2 | 54.0 | 54.0 | Halb-/Doppeltempo | 1.42 | 0.041 | 0.6 | 0.74 | 54, 54, 215.3, 54, 215.4 |
| 39 | `makko/2023 - Lieb mich oder lass es, Pt.1+2/23 - Congrats.m4a` | 132.1 | 131.7 | 66.0 | 66.0 | Halb-/Doppeltempo | 1.42 | 0.032 | 0.8 | 0.84 | 66, 66, 132.5, 66, 66 |
| 40 | `souly/2023 - Ich wünschte, es würd' mich kümmern/14 - HERBST.m4a` | 89.9 | 89.9 | 120.2 | 89.9 | 4:3 | 1.39 | 0.021 | 0.8 | 1.00 | 89.9, 120.2, 120.2, 120.2, 120.2 |

## Zugehörige Dokumentationen

[BPM Analyzer](BPM_ANALYZER.md) · [Index](../INDEX.md)
