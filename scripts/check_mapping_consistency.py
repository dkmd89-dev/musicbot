#!/usr/bin/env python3
"""
Konsistenz-Check fuer mapping/-Dateien — mit interaktiver Bearbeitung.

Aktionen:
  k = keep     Befund ist korrekt → Whitelist
  d = delete   Befund entfernen (Auto-Delete wo moeglich)
  m = manual   manual-Genre aus artist_genre.yaml uebernehmen
  x = custom   eigenes Genre eingeben
  e = edit     Datei im Editor oeffnen
  s = skip     ueberspringen
  a = alle     alle verbleibenden als korrekt
  q = quit     beenden

Pfade:
  Whitelist: /mnt/128ssd/musicbot/data/consistency_whitelist.json
  Log:       /mnt/128ssd/musicbot/logs/consistency_check.log

CLI-Modi:
  --list-observed              alle OBSERVED-Eintraege zeigen
  --set-genre NAME PRIMARY [--secondary "A,B"] [--confidence LEARNED]
  --whitelist                  Whitelist anzeigen
  --whitelist-clear            Whitelist loeschen
  --log-tail                   letzte 30 Log-Zeilen zeigen
  --reset-log                  Log-Datei leeren
  --no-interactive             CI-Modus (nur Report)
  --debug                      DEBUG-Level auch auf stderr
"""

import json
import logging
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import yaml

# ─── Paths ────────────────────────────────────────────────────────────

BASE_DIR = Path("/mnt/128ssd/musicbot")
MAPPING_DIR = BASE_DIR / "mapping"
DATA_DIR = BASE_DIR / "data"
LOGS_DIR = BASE_DIR / "logs"

DATA_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)

WHITELIST_PATH = DATA_DIR / "consistency_whitelist.json"
OLD_WHITELIST_PATH = MAPPING_DIR / ".consistency_whitelist.json"
LOG_FILE = LOGS_DIR / "consistency_check.log"

AUTO_GENRE_PATH = MAPPING_DIR / "auto_learned_genre.json"
AUTO_FEATURED_PATH = MAPPING_DIR / "auto_learned_featured_artists.json"
GENRE_FILTERS_PATH = MAPPING_DIR / "genre_filters.yaml"
ARTIST_GENRE_PATH = MAPPING_DIR / "artist_genre.yaml"


# ─── Logging ──────────────────────────────────────────────────────────

logger = logging.getLogger("consistency_check")
logger.setLevel(logging.DEBUG)
logger.propagate = False

_file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
_file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
logger.addHandler(_file_handler)

if "--debug" in sys.argv:
    _console_handler = logging.StreamHandler(sys.stderr)
    _console_handler.setLevel(logging.DEBUG)
    _console_handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    )
    logger.addHandler(_console_handler)


# ─── Finding ──────────────────────────────────────────────────────────


@dataclass
class Finding:
    check: str
    key: str
    message: str
    file: Optional[Path] = None
    line: Optional[int] = None
    delete_fn: Optional[Callable[[], tuple[bool, str]]] = None
    resolve_fn: Optional[Callable[[], tuple[bool, str]]] = None
    custom_fn: Optional[Callable[[str, Optional[list]], tuple[bool, str]]] = None


# ─── Whitelist ────────────────────────────────────────────────────────


def load_whitelist() -> dict:
    if WHITELIST_PATH.exists():
        try:
            data = json.loads(WHITELIST_PATH.read_text(encoding="utf-8"))
            logger.debug(
                f"Whitelist geladen: {len(data.get('confirmed', []))} Eintraege"
            )
            return data
        except Exception as e:
            logger.warning(f"Whitelist unlesbar ({WHITELIST_PATH}): {e}")
    if OLD_WHITELIST_PATH.exists():
        try:
            data = json.loads(OLD_WHITELIST_PATH.read_text(encoding="utf-8"))
            logger.info(f"Whitelist migriert: {OLD_WHITELIST_PATH} → {WHITELIST_PATH}")
            save_whitelist(data)
            return data
        except Exception as e:
            logger.warning(f"Alte Whitelist unlesbar: {e}")
    return {"confirmed": []}


def save_whitelist(wl: dict) -> None:
    WHITELIST_PATH.write_text(
        json.dumps(wl, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def is_confirmed(wl: dict, check: str, key: str) -> bool:
    return any(
        e.get("check") == check and e.get("key") == key for e in wl.get("confirmed", [])
    )


def confirm(wl: dict, check: str, key: str) -> None:
    wl.setdefault("confirmed", []).append(
        {
            "check": check,
            "key": key,
            "at": datetime.now().isoformat(timespec="seconds"),
        }
    )
    save_whitelist(wl)


# ─── Loader ───────────────────────────────────────────────────────────


def _yaml(name: str):
    p = MAPPING_DIR / name
    return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None


def _json(name: str):
    p = MAPPING_DIR / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


# ─── Auto-Delete ──────────────────────────────────────────────────────


def delete_featured_artist(name: str) -> tuple[bool, str]:
    logger.debug(f"delete_featured_artist: {name!r}")
    if not AUTO_FEATURED_PATH.exists():
        return False, "Datei nicht gefunden"
    original = AUTO_FEATURED_PATH.read_text(encoding="utf-8")
    data = json.loads(original)
    featured = data.get("featured_artists", {})
    if name not in featured:
        return False, f"'{name}' nicht in featured_artists"
    del featured[name]
    text = json.dumps(data, indent=2, ensure_ascii=False)
    if original.endswith("\n"):
        text += "\n"
    AUTO_FEATURED_PATH.write_text(text, encoding="utf-8")
    logger.info(f"Geloescht: featured_artist {name!r}")
    return True, ""


def delete_duplicate_from_list(yaml_filename: str, value: str) -> tuple[bool, str]:
    logger.debug(f"delete_duplicate_from_list: {yaml_filename} {value!r}")
    path = MAPPING_DIR / yaml_filename
    if not path.exists():
        return False, "Datei nicht gefunden"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    pattern = re.compile(r"^(\s*-\s+)['\"]?" + re.escape(value) + r"['\"]?\s*$")
    matches = [i for i, line in enumerate(lines) if pattern.match(line.rstrip("\n"))]
    if len(matches) < 2:
        return False, f"weniger als 2 Treffer ({len(matches)})"
    del lines[matches[-1]]
    path.write_text("".join(lines), encoding="utf-8")
    logger.info(f"Duplikat geloescht: {value!r} aus {yaml_filename}")
    return True, ""


# ─── Genre-Resolution ─────────────────────────────────────────────────


def _bump_observations(entry: dict) -> None:
    current = int(entry.get("observations", 0))
    entry["observations"] = max(current + 1, 4)


def _append_log_entry(entry: dict, primary: str, secondary: list, source: str) -> None:
    if not isinstance(entry.get("observation_log"), list):
        entry["observation_log"] = []
    entry["observation_log"].append(
        {
            "primary": primary,
            "secondary": list(secondary),
            "source": source,
            "at": datetime.now().isoformat(timespec="seconds"),
        }
    )


def _bump_genre_counts(entry: dict, primary: str) -> None:
    gc = entry.get("genre_counts")
    if not isinstance(gc, dict):
        gc = {}
    gc[primary] = int(gc.get(primary, 0)) + 1
    entry["genre_counts"] = gc


def _write_auto_genre(data: dict) -> tuple[bool, str]:
    try:
        original = (
            AUTO_GENRE_PATH.read_text(encoding="utf-8")
            if AUTO_GENRE_PATH.exists()
            else ""
        )
        text = json.dumps(data, indent=2, ensure_ascii=False)
        if original.endswith("\n"):
            text += "\n"
        AUTO_GENRE_PATH.write_text(text, encoding="utf-8")
        try:
            verify = json.loads(AUTO_GENRE_PATH.read_text(encoding="utf-8"))
            if verify != data:
                return False, "Verifikation fehlgeschlagen: gelesene Daten weichen ab"
        except Exception as ve:
            return False, f"Verifikation fehlgeschlagen: {ve}"
        logger.info(f"auto_learned_genre.json geschrieben ({len(text)} bytes)")
        return True, ""
    except Exception as e:
        logger.exception(f"Schreibfehler: {e}")
        return False, f"Schreibfehler: {e}"


def resolve_auto_genre_with_manual(
    name: str, manual_primary: str, manual_secondary: list
) -> tuple[bool, str]:
    logger.info(f"resolve_auto_genre_with_manual: {name!r} -> {manual_primary!r}")
    if not manual_primary or not manual_primary.strip():
        return False, "leeres manual primary"
    if not AUTO_GENRE_PATH.exists():
        return False, "auto_learned_genre.json nicht gefunden"

    data = json.loads(AUTO_GENRE_PATH.read_text(encoding="utf-8"))
    auto_map = data.get("ARTIST_GENRE_MAP", data)

    if name not in auto_map:
        return False, f"'{name}' nicht in auto_learned_genre.json"
    entry = auto_map[name]
    if not isinstance(entry, dict):
        return False, f"'{name}' Eintrag ist kein Dict"

    entry["primary"] = manual_primary.strip()
    entry["secondary"] = list(manual_secondary or [])
    entry["confidence"] = "CONFIRMED"
    entry["locked_primary"] = manual_primary.strip()
    _bump_observations(entry)
    _append_log_entry(
        entry, manual_primary.strip(), manual_secondary or [], "manual_override"
    )
    _bump_genre_counts(entry, manual_primary.strip())

    return _write_auto_genre(data)


def set_auto_genre(
    name: str,
    primary: str,
    secondary: Optional[list] = None,
    confidence: str = "CONFIRMED",
) -> tuple[bool, str]:
    logger.info(f"set_auto_genre: {name!r} -> {primary!r} (conf={confidence})")
    if not primary or not primary.strip():
        return False, "leeres primary"
    if not AUTO_GENRE_PATH.exists():
        return False, "auto_learned_genre.json nicht gefunden"

    data = json.loads(AUTO_GENRE_PATH.read_text(encoding="utf-8"))
    auto_map = data.get("ARTIST_GENRE_MAP", data)

    if name not in auto_map:
        return False, f"'{name}' nicht in auto_learned_genre.json"
    entry = auto_map[name]
    if not isinstance(entry, dict):
        return False, f"'{name}' Eintrag ist kein Dict"

    entry["primary"] = primary.strip()
    if secondary is not None:
        entry["secondary"] = list(secondary)
    entry["confidence"] = confidence
    entry["locked_primary"] = primary.strip()
    _bump_observations(entry)
    _append_log_entry(
        entry, primary.strip(), list(entry.get("secondary", [])), "user_input"
    )
    _bump_genre_counts(entry, primary.strip())

    return _write_auto_genre(data)


# ─── Edit ─────────────────────────────────────────────────────────────


def edit_at(path: Path, line: Optional[int] = None) -> None:
    editor = os.environ.get("EDITOR") or os.environ.get("VISUAL") or "nano"
    base = os.path.basename(editor)
    if base in ("code", "codium", "code-insiders"):
        cmd = [editor, "--goto", f"{path}:{line or 1}"]
    elif line:
        cmd = [editor, f"+{line}", str(path)]
    else:
        cmd = [editor, str(path)]
    logger.info(f"Editor aufrufen: {cmd}")
    subprocess.run(cmd)


# ─── Checks ───────────────────────────────────────────────────────────


def check_case_preserve_vs_overrides() -> list[Finding]:
    out = []
    cp = _yaml("case_preserve.yaml") or {}
    cp_map = cp.get("case_preserve", {}) or {}
    ov = _json("artist_overrides.json") or {}
    cp_lower = {str(k).lower(): v for k, v in cp_map.items()}
    ov_lower = {str(k).lower(): v for k, v in ov.items()}
    for k in sorted(set(cp_lower) & set(ov_lower)):
        if cp_lower[k] != ov_lower[k]:
            out.append(
                Finding(
                    check="case_preserve_vs_overrides",
                    key=k,
                    message=f"'{k}': case_preserve → {cp_lower[k]!r} vs overrides → {ov_lower[k]!r}",
                    file=MAPPING_DIR / "case_preserve.yaml",
                )
            )
    return out


def check_genre_filters_duplicates() -> list[Finding]:
    out = []
    gf = _yaml("genre_filters.yaml") or {}
    items = gf.get("IGNORE_SECONDARY", []) or []
    seen: dict = {}
    for item in items:
        seen.setdefault(str(item).lower(), []).append(item)
    for k, occ in sorted(seen.items()):
        if len(occ) > 1:
            out.append(
                Finding(
                    check="genre_filters_duplicates",
                    key=f"{k}:{len(occ)}x",
                    message=f"'{k}' — {len(occ)}x in IGNORE_SECONDARY",
                    file=GENRE_FILTERS_PATH,
                    delete_fn=lambda k=k: delete_duplicate_from_list(
                        "genre_filters.yaml", k
                    ),
                )
            )
    return out


def check_featured_artists_bad_names() -> list[Finding]:
    out = []
    fa = _json("auto_learned_featured_artists.json") or {}
    featured = fa.get("featured_artists", {}) or {}
    bad_patterns = [
        (r" - ", "enthaelt ' - ' (Track-Trenner)"),
        (r"Type Beat", "'Type Beat' (YouTube-Producer-Kanal)"),
        (r"\bVEVO\b", "'VEVO' (YouTube-Kanal)"),
        (r"\bTopic\b", "'Topic' (YouTube-Auto-Channel)"),
        (r"\.", "enthaelt '.' (moegliche Fehl-Erkennung)"),
    ]
    for name in sorted(featured):
        matched_reason = None
        for pattern, reason in bad_patterns:
            if re.search(pattern, name):
                matched_reason = reason
                break
        if matched_reason is None and 0 < len(name.strip()) <= 2:
            matched_reason = f"nur {len(name.strip())} Zeichen (zu kurz)"
        if matched_reason:
            out.append(
                Finding(
                    check="featured_artists_bad_names",
                    key=name,
                    message=f"'{name}' — {matched_reason}",
                    file=AUTO_FEATURED_PATH,
                    delete_fn=lambda n=name: delete_featured_artist(n),
                )
            )
    return out


def check_featured_artists_status() -> list[Finding]:
    out = []
    fa = _json("auto_learned_featured_artists.json") or {}
    featured = fa.get("featured_artists", {}) or {}
    for name in sorted(featured):
        data = featured[name]
        if not isinstance(data, dict):
            continue
        status = str(data.get("status", "")).upper()
        obs = data.get("observations", 0)
        if status in ("LEARNED", "CONFIRMED") and (not isinstance(obs, int) or obs < 2):
            out.append(
                Finding(
                    check="featured_artists_status",
                    key=name,
                    message=f"'{name}' — status={status} aber observations={obs}",
                    file=AUTO_FEATURED_PATH,
                )
            )
    return out


def check_auto_learned_vs_manual() -> list[Finding]:
    out = []
    ag = _yaml("artist_genre.yaml") or {}
    manual = ag.get("ARTIST_GENRE_MAP", ag) or {}
    manual_lower = {str(k).lower(): v for k, v in manual.items()}
    alg = _json("auto_learned_genre.json") or {}
    auto = alg.get("ARTIST_GENRE_MAP", alg) or {}
    for name in sorted(auto):
        data = auto[name]
        if not isinstance(data, dict):
            continue
        status = str(data.get("confidence", "")).upper()
        if status not in ("LEARNED", "CONFIRMED"):
            continue
        nl = name.lower()
        if nl not in manual_lower:
            continue
        m = manual_lower[nl]
        manual_primary = m.get("primary", "") if isinstance(m, dict) else str(m)
        manual_secondary = m.get("secondary", []) if isinstance(m, dict) else []
        auto_primary = data.get("primary", "")
        if manual_primary and auto_primary and manual_primary != auto_primary:
            out.append(
                Finding(
                    check="auto_learned_vs_manual",
                    key=name,
                    message=(
                        f"'{name}': auto={auto_primary!r} ({status}) vs "
                        f"manual={manual_primary!r}"
                    ),
                    file=AUTO_GENRE_PATH,
                    resolve_fn=lambda n=name, p=manual_primary, s=manual_secondary: resolve_auto_genre_with_manual(
                        n, p, s
                    ),
                    custom_fn=lambda p, s, n=name: set_auto_genre(n, p, s),
                )
            )
    return out


def check_auto_learned_observed_with_manual() -> list[Finding]:
    out = []
    ag = _yaml("artist_genre.yaml") or {}
    manual = ag.get("ARTIST_GENRE_MAP", ag) or {}
    manual_lower = {str(k).lower(): v for k, v in manual.items()}
    alg = _json("auto_learned_genre.json") or {}
    auto = alg.get("ARTIST_GENRE_MAP", alg) or {}
    for name in sorted(auto):
        data = auto[name]
        if not isinstance(data, dict):
            continue
        if str(data.get("confidence", "")).upper() != "OBSERVED":
            continue
        nl = name.lower()
        if nl not in manual_lower:
            continue
        m = manual_lower[nl]
        manual_primary = m.get("primary", "") if isinstance(m, dict) else str(m)
        manual_secondary = m.get("secondary", []) if isinstance(m, dict) else []
        auto_primary = data.get("primary", "")
        if manual_primary and auto_primary and manual_primary != auto_primary:
            out.append(
                Finding(
                    check="auto_learned_observed_with_manual",
                    key=name,
                    message=(
                        f"'{name}': auto={auto_primary!r} (OBSERVED) — "
                        f"manual={manual_primary!r}"
                    ),
                    file=AUTO_GENRE_PATH,
                    resolve_fn=lambda n=name, p=manual_primary, s=manual_secondary: resolve_auto_genre_with_manual(
                        n, p, s
                    ),
                    custom_fn=lambda p, s, n=name: set_auto_genre(n, p, s),
                )
            )
    return out


def check_featured_artists_self_reference() -> list[Finding]:
    out = []
    fa = _json("auto_learned_featured_artists.json") or {}
    featured = fa.get("featured_artists", {}) or {}
    for name in sorted(featured):
        data = featured[name]
        if not isinstance(data, dict):
            continue
        primaries = data.get("primary_artists", []) or []
        if name.lower() in {str(p).lower() for p in primaries}:
            out.append(
                Finding(
                    check="featured_artists_self_reference",
                    key=name,
                    message=f"'{name}' — erscheint in eigenen primary_artists",
                    file=AUTO_FEATURED_PATH,
                )
            )
    return out


def check_case_preserve_solo_group_mapping() -> list[Finding]:
    out = []
    cp = _yaml("case_preserve.yaml") or {}
    cp_map = cp.get("case_preserve", {}) or {}
    for key, val in sorted(cp_map.items()):
        if not isinstance(key, str) or not isinstance(val, str):
            continue
        if key.lower() == val.lower():
            continue
        if any(m in val for m in (" & ", "/", ",")):
            out.append(
                Finding(
                    check="case_preserve_solo_group_mapping",
                    key=key,
                    message=f"'{key}' → '{val}'",
                    file=MAPPING_DIR / "case_preserve.yaml",
                )
            )
    return out


# ─── Report ───────────────────────────────────────────────────────────

CHECK_LABELS = {
    "case_preserve_vs_overrides": "case_preserve vs artist_overrides",
    "genre_filters_duplicates": "genre_filters — Duplikate",
    "featured_artists_bad_names": "featured_artists — kaputte Namen",
    "featured_artists_status": "featured_artists — Status/observations",
    "auto_learned_vs_manual": "auto_learned vs manual — Genre-Drift",
    "auto_learned_observed_with_manual": "OBSERVED mit manual-Alternative",
    "featured_artists_self_reference": "featured_artists — Selbstreferenz",
    "case_preserve_solo_group_mapping": "case_preserve — Solo→Gruppe",
}


def report(findings: list[Finding], wl: dict) -> tuple[int, int]:
    by_check: dict = {}
    for f in findings:
        by_check.setdefault(f.check, []).append(f)
    total_open = 0
    total_wl = 0
    for check, label in CHECK_LABELS.items():
        items = by_check.get(check, [])
        if not items:
            print(f"✅ {label}", flush=True)
            print(flush=True)
            continue
        open_items = [f for f in items if not is_confirmed(wl, f.check, f.key)]
        wl_items = [f for f in items if is_confirmed(wl, f.check, f.key)]
        total_open += len(open_items)
        total_wl += len(wl_items)
        if not open_items:
            print(f"✅ {label} — {len(wl_items)} als korrekt bestaetigt", flush=True)
        else:
            suffix = f" ({len(wl_items)} bestaetigt)" if wl_items else ""
            print(f"⚠️  {label} — {len(open_items)} Fund(e){suffix}", flush=True)
            for f in open_items:
                print(f"    • {f.message}", flush=True)
        print(flush=True)
    return total_open, total_wl


# ─── Interaktiv ───────────────────────────────────────────────────────


def _prompt(text: str) -> Optional[str]:
    try:
        raw = input(text)
    except (EOFError, KeyboardInterrupt):
        print()
        logger.info("input() abgebrochen")
        return None
    except Exception as e:
        logger.exception(f"Unerwarteter input()-Fehler: {e}")
        print(f"\n    💥 input() Fehler: {e}", flush=True)
        return None
    logger.debug(f"raw input: {raw!r}")
    return raw


def run_interactive(findings: list[Finding], wl: dict) -> None:
    open_findings = [f for f in findings if not is_confirmed(wl, f.check, f.key)]
    if not open_findings:
        print("Alle Befunde sind bereits als korrekt bestaetigt.", flush=True)
        return

    logger.info(f"Interaktiv: {len(open_findings)} offene Befunde")
    print(
        f"\n{len(open_findings)} offene Befunde — interaktive Bearbeitung", flush=True
    )
    print("Aktionen:", flush=True)
    print("  k = keep     Befund ist korrekt → Whitelist", flush=True)
    print("  d = delete   Befund entfernen (Auto-Delete wo moeglich)", flush=True)
    print("  m = manual   manual-Genre aus artist_genre.yaml uebernehmen", flush=True)
    print("  x = custom   eigenes Genre eingeben", flush=True)
    print("  e = edit     Datei im Editor oeffnen", flush=True)
    print("  s = skip     ueberspringen", flush=True)
    print("  a = alle     alle verbleibenden als korrekt", flush=True)
    print("  q = quit     beenden", flush=True)
    print(flush=True)

    for i, f in enumerate(open_findings, 1):
        logger.info(f"[{i}/{len(open_findings)}] {f.check}: {f.key}")
        print(
            f"[{i}/{len(open_findings)}] {CHECK_LABELS.get(f.check, f.check)}",
            flush=True,
        )
        print(f"    {f.message}", flush=True)

        while True:
            raw = _prompt("    Aktion [k/d/m/x/e/s/a/q]: ")
            if raw is None:
                return
            action = raw.strip().lower()
            logger.debug(f"action={action!r} (finding={f.key})")

            if action == "k":
                try:
                    confirm(wl, f.check, f.key)
                    print("    ✅ in Whitelist", flush=True)
                    logger.info(f"Whitelisted: {f.check}:{f.key}")
                except Exception as e:
                    logger.exception(f"confirm() Fehler: {e}")
                    print(f"    💥 {e}", flush=True)
                break

            elif action == "d":
                if f.delete_fn is None:
                    print("    ⚠️  kein Auto-Delete — 'e' nutzen", flush=True)
                    continue
                try:
                    ok, err = f.delete_fn()
                    print("    ✅ geloescht" if ok else f"    ❌ {err}", flush=True)
                    logger.info(f"delete result: ok={ok} err={err!r}")
                except Exception as e:
                    logger.exception(f"delete_fn Fehler: {e}")
                    print(f"    💥 {e}", flush=True)
                    continue
                break

            elif action == "m":
                if f.resolve_fn is None:
                    print("    ⚠️  keine manual-Alternative — 'x' nutzen", flush=True)
                    continue
                try:
                    ok, err = f.resolve_fn()
                    print(
                        "    ✅ manual uebernommen" if ok else f"    ❌ {err}",
                        flush=True,
                    )
                    logger.info(f"resolve result: ok={ok} err={err!r}")
                except Exception as e:
                    logger.exception(f"resolve_fn Fehler: {e}")
                    print(f"    💥 {e}", flush=True)
                    continue
                break

            elif action == "x":
                if f.custom_fn is None:
                    print("    ⚠️  custom nicht verfuegbar", flush=True)
                    continue
                print("    Neues primary Genre (leer = abbrechen):", flush=True)
                primary = _prompt("    > ")
                if primary is None:
                    return
                primary = primary.strip()
                if not primary:
                    print("    ⏭  abgebrochen", flush=True)
                    continue
                print(
                    "    Neue secondary Genres (comma-separiert, '-' = leeren, leer = unveraendert):",
                    flush=True,
                )
                sec_in = _prompt("    > ")
                if sec_in is None:
                    return
                sec_in = sec_in.strip()
                if sec_in == "-":
                    secondary = []
                elif sec_in == "":
                    secondary = None
                else:
                    secondary = [s.strip() for s in sec_in.split(",") if s.strip()]
                try:
                    ok, err = f.custom_fn(primary, secondary)
                    print("    ✅ Genre gesetzt" if ok else f"    ❌ {err}", flush=True)
                    logger.info(f"custom result: ok={ok} err={err!r}")
                except Exception as e:
                    logger.exception(f"custom_fn Fehler: {e}")
                    print(f"    💥 {e}", flush=True)
                    continue
                break

            elif action == "e":
                if f.file is None:
                    print("    ⚠️  keine Datei-Referenz", flush=True)
                    continue
                try:
                    edit_at(f.file, f.line)
                    print("    ✅ Editor beendet", flush=True)
                except Exception as e:
                    logger.exception(f"edit Fehler: {e}")
                    print(f"    💥 {e}", flush=True)
                    continue
                break

            elif action == "s":
                print("    ⏭  uebersprungen", flush=True)
                break

            elif action == "a":
                try:
                    for r in open_findings[i - 1 :]:
                        confirm(wl, r.check, r.key)
                    print(
                        f"    ✅ {len(open_findings) - i + 1} verbleibende als korrekt markiert",
                        flush=True,
                    )
                except Exception as e:
                    logger.exception(f"batch confirm Fehler: {e}")
                    print(f"    💥 {e}", flush=True)
                return

            elif action == "q":
                print("    Beende.", flush=True)
                return

            elif action == "":
                continue

            else:
                print("    Ungueltig.", flush=True)


# ─── CLI-Modi ─────────────────────────────────────────────────────────


def cmd_list_observed() -> int:
    alg = _json("auto_learned_genre.json") or {}
    auto = alg.get("ARTIST_GENRE_MAP", alg) or {}
    ag = _yaml("artist_genre.yaml") or {}
    manual = ag.get("ARTIST_GENRE_MAP", ag) or {}
    manual_lower = {str(k).lower(): v for k, v in manual.items()}

    observed = []
    for name in sorted(auto):
        data = auto[name]
        if not isinstance(data, dict):
            continue
        if str(data.get("confidence", "")).upper() != "OBSERVED":
            continue
        manual_entry = manual_lower.get(name.lower())
        observed.append((name, data, manual_entry))

    print(f"OBSERVED-Eintraege: {len(observed)}")
    print()
    for i, (name, data, manual_entry) in enumerate(observed, 1):
        primary = data.get("primary", "")
        secondary = data.get("secondary", [])
        obs = data.get("observations", 0)
        note = ""
        if manual_entry:
            mp = (
                manual_entry.get("primary", "")
                if isinstance(manual_entry, dict)
                else str(manual_entry)
            )
            if mp and mp != primary:
                note = f"  → manual: {mp!r}"
        print(
            f"  [{i}] {name}: primary={primary!r}, secondary={secondary}, obs={obs}{note}"
        )
    return 0


def cmd_set_genre(argv: list[str]) -> int:
    if len(argv) < 2:
        print(
            "Verwendung: --set-genre NAME PRIMARY [--secondary 'A,B,C'] [--confidence LEARNED]"
        )
        return 2
    name = argv[0]
    primary = argv[1]
    secondary = None
    confidence = "CONFIRMED"
    i = 2
    while i < len(argv):
        if argv[i] == "--secondary" and i + 1 < len(argv):
            secondary = [s.strip() for s in argv[i + 1].split(",") if s.strip()]
            i += 2
        elif argv[i] == "--confidence" and i + 1 < len(argv):
            confidence = argv[i + 1]
            i += 2
        else:
            i += 1
    ok, err = set_auto_genre(name, primary, secondary, confidence)
    if ok:
        print(
            f"✅ {name} → primary={primary!r}, secondary={secondary if secondary is not None else '<unveraendert>'}, confidence={confidence}"
        )
        return 0
    print(f"❌ {err}")
    return 1


def show_whitelist() -> None:
    wl = load_whitelist()
    entries = wl.get("confirmed", [])
    if not entries:
        print("Whitelist ist leer.")
        return
    print(f"Whitelist ({len(entries)} Eintraege) — {WHITELIST_PATH}")
    for e in entries:
        print(f"  [{e.get('check')}] {e.get('key')}  (bestaetigt {e.get('at', '?')})")


def clear_whitelist() -> None:
    if WHITELIST_PATH.exists():
        WHITELIST_PATH.unlink()
        print(f"Whitelist geloescht: {WHITELIST_PATH}")
    else:
        print("Whitelist existiert nicht.")


def show_log_tail() -> int:
    if not LOG_FILE.exists():
        print(f"Log-Datei existiert nicht: {LOG_FILE}")
        return 1
    lines = LOG_FILE.read_text(encoding="utf-8").splitlines()
    for line in lines[-30:]:
        print(line)
    return 0


def reset_log() -> int:
    if LOG_FILE.exists():
        LOG_FILE.unlink()
        print(f"Log geloescht: {LOG_FILE}")
    else:
        print("Log existiert nicht.")
    return 0


# ─── Main ─────────────────────────────────────────────────────────────


def main() -> int:
    args = set(sys.argv[1:])
    if "--whitelist" in args:
        show_whitelist()
        return 0
    if "--whitelist-clear" in args:
        clear_whitelist()
        return 0
    if "--list-observed" in args:
        return cmd_list_observed()
    if "--set-genre" in sys.argv:
        idx = sys.argv.index("--set-genre")
        return cmd_set_genre(sys.argv[idx + 1 :])
    if "--log-tail" in args:
        return show_log_tail()
    if "--reset-log" in args:
        return reset_log()

    interactive = "--interactive" in args or "-i" in args
    if not interactive and "--no-interactive" not in args and sys.stdin.isatty():
        interactive = True

    logger.info("=" * 60)
    logger.info(f"Start: {datetime.now().isoformat(timespec='seconds')}")
    logger.info(f"Whitelist: {WHITELIST_PATH}")
    logger.info(f"Log: {LOG_FILE}")
    logger.info(f"interactive={interactive}")

    wl = load_whitelist()
    print(f"🔍 Konsistenz-Checks fuer {MAPPING_DIR}", flush=True)
    print("=" * 70, flush=True)
    print(flush=True)

    all_findings: list[Finding] = []
    for check_fn in (
        check_case_preserve_vs_overrides,
        check_genre_filters_duplicates,
        check_featured_artists_bad_names,
        check_featured_artists_status,
        check_auto_learned_vs_manual,
        check_auto_learned_observed_with_manual,
        check_featured_artists_self_reference,
        check_case_preserve_solo_group_mapping,
    ):
        try:
            findings = check_fn()
            logger.info(f"{check_fn.__name__}: {len(findings)} Findings")
            all_findings.extend(findings)
        except Exception as e:
            logger.exception(f"Check {check_fn.__name__} Fehler: {e}")
            print(f"❌ {check_fn.__name__}: {e}", flush=True)

    total_open, total_wl = report(all_findings, wl)
    print("=" * 70, flush=True)
    print(f"Offen: {total_open}  |  Bestaetigt (Whitelist): {total_wl}", flush=True)
    print(f"Whitelist: {WHITELIST_PATH}", flush=True)
    print(f"Log: {LOG_FILE}", flush=True)

    if interactive and total_open > 0:
        run_interactive(all_findings, wl)

    return 0 if total_open == 0 else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        logger.exception(f"FATAL: {e}")
        print(f"\n💥 FATAL: {e}", flush=True)
        print(f"   Traceback im Log: {LOG_FILE}", flush=True)
        sys.exit(2)
