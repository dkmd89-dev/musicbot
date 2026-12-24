# MusicBot Engineering Baseline v16

> **Status: 🟡 DRAFT (angelegt 2026-12-24) — nicht eingefroren.**
>
> Zwischenstand nach dem v15-Freeze. Die eingefrorene
> `docs/engineering/MusicBot_ENGINEERING_BASELINE_v15.md` bleibt unverändert.
> Der laufende Stand aller offenen Punkte bleibt `docs/FINDINGS_INDEX.md`.

---

## 1. Metadaten

| Feld | Wert |
|---|---|
| Baseline | v16 (DRAFT, 2026-12-24) |
| Vorgänger | `docs/engineering/MusicBot_ENGINEERING_BASELINE_v15.md` (FROZEN 2026-12-24) |
| Letzte Full-Suite-Zahl | 9307 passed, 1 skipped, 11 subtests passed (2026-12-24, mit Genre-Analyse) |

---

## 2. Recent Major Changes (seit v15-Freeze)

| Bereich | Referenz | Beschreibung |
|---|---|---|
| Genre/Control Center | PR #466, [Mappings](../control-center/MAPPINGS.md) 2.5/2.6 | Genre-Analyse (nur lesend, neue Variable `NAVIDROME_DB_PATH`) und Entfernen einzelner Genre-Aliase mit Vorschau |
| Control Center | PR #467, [Mappings](../control-center/MAPPINGS.md) 2.5 | Genre-Analyse Schritt 1: Abschnitte, zwei Filterebenen, Sortierung, Seitengröße, „/“ für die Suche (reine Darstellung, `ccList` additiv erweitert) |
| Genre/Control Center | PR #468, [Mappings](../control-center/MAPPINGS.md) 2.5 | Genre-Analyse Schritt 2: Konfliktursachen als Feld `conflict_kinds` und als Badge, Zusammenfassung oben im Seitenpanel |
| Control Center | [Mappings](../control-center/MAPPINGS.md) 2.5 | Genre-Analyse Schritt 3: Neustart-Banner aus dem vom Bot gemeldeten Ladestand, Neustart mit Bestätigung und Rückmeldung (keine neue API) |

## Zugehörige Dokumentationen

[Dokumentations-Index](../INDEX.md) · [Findings-Index](../FINDINGS_INDEX.md)
