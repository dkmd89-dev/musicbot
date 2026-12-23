# MusicBot Engineering Baseline v15

> **Status: 🟡 DRAFT (angelegt 2026-12-23) — nicht eingefroren.**
>
> Zwischenstand nach dem v14-Freeze (2026-12-23, `main` = `7555674`).
> Die eingefrorene `docs/MusicBot_ENGINEERING_BASELINE_v14.md` bleibt
> unverändert. Der laufende Stand aller offenen/zurückgestellten Punkte
> bleibt `docs/FINDINGS_INDEX.md`.

---

## 1. Metadaten

| Feld | Wert |
|---|---|
| Baseline | v15 (DRAFT, 2026-12-23) |
| Vorgänger | `docs/MusicBot_ENGINEERING_BASELINE_v14.md` (FROZEN 2026-12-23, 8930 passed / 1 skipped / 11 subtests passed / 0 failed) |
| Stand `main` | `7555674` (2026-12-23); noch keine Commits seit dem v14-Freeze |
| Letzte Full-Suite-Zahl | 8930 passed, 0 failed (2026-12-23); gilt, bis ein neuer Volllauf gemeldet wird |

---

## 2. Recent Major Changes (seit v14-Freeze, 2026-12-23)

| Bereich | Referenz | Beschreibung |
|---|---|---|
| **v14-Freeze und Nacharbeit** | PR #438 (2026-12-23) | v14 FROZEN, v13 nach `docs/archive/`, DRAFT-v15 angelegt. Im selben Zeitraum: Mapping-/Genre-Tests an die neue `genre_aliases.yaml` angepasst (#433), Genre-Override-Schicht entfernt (#437), Log-Secret-Check ohne Fund (#435), Top-Listen im Statistik-Tab zeigen 8 Einträge (#436). Live-Datei (git-ignoriert): `party schlager` → `Party-Schlager`; Konsistenz-Skript meldet 0 offen (zwei Alias-Hierarchie-Meldungen bestätigt) |
| **Dokumentation neu geordnet** | 2026-12-23 | Hauptdokumente je Funktionsbereich, `control-center/`, `music-pipeline/`, API-/Konfigurations-/Test-Doku. Kein Code geändert. Bericht: `docs/audits/DOCUMENTATION_MODERNIZATION_REPORT_2026-12-23.md` |

---

## 3. Offen vor einem Freeze

- [ ] Vollsuite `python3 -m pytest tests/ -q` nach dem Freeze (8930 passed galt vor der Alias-Zeile `party schlager`); Zahlen in Abschnitt 1 eintragen
- [ ] Control Center und Bot neu starten (Genre-Änderungen wirken erst danach)
- [ ] Freeze-Gate-Audit (Abschnitt 6 nach v14-Vorbild) und Statuswechsel auf FROZEN
- [ ] Referenzen in `README.md`, `docs/INDEX.md`, `CLAUDE.md` §30 auf v15 umstellen, v14 nach `docs/archive/`
