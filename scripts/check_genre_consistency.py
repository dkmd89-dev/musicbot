#!/usr/bin/env python3
"""
Genre-YAML Konsistenz-Check.

Prueft die Genre-Konfiguration in mapping/:
  genre_hierarchy.yaml    - Hierarchie (Genre -> Parent)
  genre_aliases.yaml      - Alias-Normalisierung
  genre_filters.yaml      - IGNORE_SECONDARY-Liste
  channel_genre.yaml      - Channel -> Genre-Zuordnung
  genre_rules.yaml        - Keyword/Artist/Title-Regeln

Checks:
  hierarchy_orphan_parent     - Hierarchy-Parent existiert nicht
  hierarchy_cycle             - Zyklus in Parent-Kette
  alias_orphan_target         - Alias-Target loest nicht auf
  routing_hierarchy_conflict  - Alias routet auf anderen Branch
  yaml_duplicate_key          - Doppelter Mapping-Key in YAML
  case_variant_conflict       - Case-Varianten mit verschiedenen Targets
  channel_orphan_genre        - Channel-Genre loest nicht auf
  rule_orphan_genre           - Rule-Genre loest nicht auf

Aktionen:
  k = keep     Whitelist (Befund ist korrekt)
  d = delete   Auto-Delete (nur bei YAML-Duplikaten)
  e = edit     Editor
  s = skip     ueberspringen
  a = alle     Batch-Whitelist
  q = quit

CLI:
  --explain NAME           Aufloesungskette fuer Genre zeigen
  --whitelist              Whitelist anzeigen
  --whitelist-clear        Bestaetigungen der Genre-Checks loeschen

Die Whitelist (data/consistency_whitelist.json) gilt gemeinsam mit dem Control
Center: Was dort bestaetigt ist, ist es auch hier, und umgekehrt.
  --log-tail               letzte Log-Zeilen
  --no-interactive         CI-Modus
  --debug                  DEBUG auch auf stderr
"""

import logging
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import yaml

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from services.mapping_check_actions import (  # noqa: E402
    add_known_confirmations,
    clear_confirmations,
    read_confirmations,
)
from services.mapping_check_genres import GENRE_CHECKS  # noqa: E402

# ─── Paths ───────────────────────────────────────────────────────────

MAPPING_DIR = BASE_DIR / "mapping"
DATA_DIR = BASE_DIR / "data"
LOGS_DIR = BASE_DIR / "logs"

DATA_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)

WHITELIST_PATH = DATA_DIR / "consistency_whitelist.json"
# Fruehere eigene Whitelist dieses Skripts, wird einmalig uebernommen.
OLD_WHITELIST_PATH = DATA_DIR / "genre_consistency_whitelist.json"
LOG_FILE = LOGS_DIR / "genre_consistency.log"

HIERARCHY_PATH = MAPPING_DIR / "genre_hierarchy.yaml"
ALIASES_PATH = MAPPING_DIR / "genre_aliases.yaml"
FILTERS_PATH = MAPPING_DIR / "genre_filters.yaml"
CHANNELS_PATH = MAPPING_DIR / "channel_genre.yaml"
RULES_PATH = MAPPING_DIR / "genre_rules.yaml"

# ─── Logging ─────────────────────────────────────────────────────────

logger = logging.getLogger("genre_consistency")
logger.setLevel(logging.DEBUG)
logger.propagate = False

_fh = logging.FileHandler(LOG_FILE, encoding="utf-8")
_fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
logger.addHandler(_fh)

if "--debug" in sys.argv:
    _ch = logging.StreamHandler(sys.stderr)
    _ch.setLevel(logging.DEBUG)
    _ch.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    logger.addHandler(_ch)

# ─── Finding ─────────────────────────────────────────────────────────

@dataclass
class Finding:
    check: str
    key: str
    message: str
    file: Optional[Path] = None
    line: Optional[int] = None
    delete_fn: Optional[Callable[[], tuple]] = None
    # Namen desselben Befunds in der Pruefung des Control Centers als (check, key).
    # Leer, wenn es dort keine entsprechende Regel gibt.
    shared: tuple = ()

    @property
    def identities(self):
        return self.shared or ((self.check, self.key),)

# ─── Whitelist ───────────────────────────────────────────────────────

def migrate_old_whitelist():
    """Uebernimmt die fruehere eigene Whitelist und legt sie danach unter data/backups ab.

    `override:`-Eintraege entfallen: Die Genre-Overrides gibt es nicht mehr.
    """
    if not OLD_WHITELIST_PATH.exists():
        return
    entries = []
    for entry in read_confirmations(OLD_WHITELIST_PATH):
        check, key = str(entry.get("check")), str(entry.get("key"))
        if check == "routing_hierarchy_conflict":
            source, _, alias = key.partition(":")
            if source != "alias":
                continue
            check, key = "genre_alias_shadows_genre", alias
        entries.append({**entry, "check": check, "key": key})
    added = add_known_confirmations(WHITELIST_PATH, entries)
    backup_dir = OLD_WHITELIST_PATH.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"{OLD_WHITELIST_PATH.stem}-{datetime.now():%Y%m%d-%H%M%S-%f}.json"
    shutil.move(OLD_WHITELIST_PATH, target)
    logger.info(f"Whitelist zusammengefuehrt: {added} Eintraege uebernommen, alte Datei: {target}")
    print(f"Whitelist zusammengefuehrt: {added} uebernommen, alte Datei: {target}", flush=True)

def load_wl():
    return {"confirmed": read_confirmations(WHITELIST_PATH)}

def is_confirmed(wl, finding):
    known = {(e.get("check"), e.get("key")) for e in wl["confirmed"]}
    return all(identity in known for identity in finding.identities)

def confirm(findings):
    add_known_confirmations(WHITELIST_PATH, [
        {"check": check, "key": key}
        for finding in findings for check, key in finding.identities
    ])

# ─── Loader ──────────────────────────────────────────────────────────

def _load(path, key=None):
    if not path.exists():
        return {} if key else None
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data.get(key, {}) if key else data

# ─── Resolver ────────────────────────────────────────────────────────

def _build_resolver(hierarchy, aliases):
    al_lower = {str(k).lower(): str(v) for k, v in aliases.items()}
    hi_lower = {str(k).lower(): k for k in hierarchy.keys()}

    def _depth(genre_key):
        depth = 0
        visited = set()
        cur = genre_key
        while cur is not None:
            if cur in visited:
                return -1
            visited.add(cur)
            parent = hierarchy.get(cur)
            if parent is None:
                return depth
            cur = hi_lower.get(str(parent).lower())
            depth += 1
        return depth

    def resolve(name):
        path = []
        cur = name
        seen = set()
        for _ in range(10):
            cl = str(cur).lower()
            if cl in seen:
                return None, -1, path + ["cycle"]
            seen.add(cl)

            if cl in al_lower:
                tgt = al_lower[cl]
                path.append(f"alias:{cur}->{tgt}")
                if tgt.lower() == cl:
                    if cl in hi_lower:
                        k = hi_lower[cl]
                        return k, _depth(k), path
                    return None, -1, path + ["self, not in hierarchy"]
                cur = tgt
                continue

            if cl in hi_lower:
                k = hi_lower[cl]
                return k, _depth(k), path + [f"hierarchy:{k}"]

            return None, -1, path + [f"orphan:{cur}"]

        return None, -1, path + ["depth-limit"]

    return resolve

# ─── Checks ──────────────────────────────────────────────────────────

def check_hierarchy_parents(hierarchy):
    out = []
    hi_lower = {str(k).lower(): k for k in hierarchy.keys()}
    for genre, parent in sorted(hierarchy.items()):
        if parent is None:
            continue
        if str(parent).lower() not in hi_lower:
            out.append(Finding(
                check="hierarchy_orphan_parent",
                key=f"{genre}->{parent}",
                message=f"'{genre}' hat Parent '{parent}' — existiert nicht in Hierarchy",
                file=HIERARCHY_PATH,
                shared=(("genre_hierarchy_structure", str(genre)),),
            ))
    return out

def check_hierarchy_cycles(hierarchy):
    out = []
    hi_lower = {str(k).lower(): k for k in hierarchy.keys()}
    for genre in sorted(hierarchy.keys()):
        visited = set()
        cur = genre
        chain = [genre]
        while cur is not None:
            if cur in visited:
                out.append(Finding(
                    check="hierarchy_cycle",
                    key=genre,
                    message=f"Zyklus: {' -> '.join(chain)}",
                    file=HIERARCHY_PATH,
                    shared=(("genre_hierarchy_structure", str(genre)),),
                ))
                break
            visited.add(cur)
            parent = hierarchy.get(cur)
            if parent is None:
                break
            chain.append(parent)
            cur = hi_lower.get(str(parent).lower())
    return out

def check_orphan_targets(aliases, resolve):
    out = []
    for name, target in sorted(aliases.items()):
        resolved, _, path = resolve(target)
        if resolved is None:
            out.append(Finding(
                check="alias_orphan_target",
                key=str(name),
                message=f"Alias '{name}' -> '{target}' loest nicht auf: {' | '.join(path)}",
                file=ALIASES_PATH,
                shared=(("genre_alias_target", str(name)),),
            ))
    return out
def check_routing_conflicts(aliases, hierarchy):
    """Alias routet auf anderen Branch als Hierarchy."""
    out = []
    hi_lower = {str(k).lower(): (k, v) for k, v in hierarchy.items()}

    effective = {}
    for k, v in aliases.items():
        effective[str(k).lower()] = (str(k), str(v), "alias")

    for nl in sorted(effective):
        orig, target, source = effective[nl]
        if nl not in hi_lower:
            continue
        h_key, h_parent = hi_lower[nl]
        allowed = {nl}
        if h_parent is not None:
            allowed.add(str(h_parent).lower())
        if target.lower() not in allowed:
            out.append(Finding(
                check="routing_hierarchy_conflict",
                key=f"{source}:{orig}",
                message=(
                    f"[{source}] '{orig}' -> '{target}' aber Hierarchy: "
                    f"'{h_key}' -> {h_parent!r}. Anderer Zweig."
                ),
                file=ALIASES_PATH,
                shared=(("genre_alias_shadows_genre", orig),),
            ))
    return out

def _find_yaml_dups(node, result=None):
    if result is None:
        result = []
    if isinstance(node, yaml.MappingNode):
        seen = {}
        for kn, _ in node.value:
            key = kn.value
            if key in seen:
                result.append((key, seen[key], kn.start_mark.line + 1))
            else:
                seen[key] = kn.start_mark.line + 1
        for _, vn in node.value:
            _find_yaml_dups(vn, result)
    elif isinstance(node, yaml.SequenceNode):
        for it in node.value:
            _find_yaml_dups(it, result)
    return result

def _delete_yaml_line(path, key, line_num):
    try:
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        if line_num < 1 or line_num > len(lines):
            return False, f"Zeile {line_num} out of range"
        target_line = lines[line_num - 1]
        pat = re.compile(r'^\s*["\']?' + re.escape(str(key)) + r'["\']?\s*:')
        if not pat.match(target_line):
            return False, f"Zeile passt nicht: {target_line[:60]!r}"
        del lines[line_num - 1]
        path.write_text("".join(lines), encoding="utf-8")
        return True, ""
    except Exception as e:
        return False, str(e)

def check_yaml_duplicates():
    out = []
    for path in (HIERARCHY_PATH, ALIASES_PATH, CHANNELS_PATH):
        if not path.exists():
            continue
        try:
            node = yaml.compose(path.read_text(encoding="utf-8"))
        except Exception as e:
            logger.warning(f"compose fail {path.name}: {e}")
            continue
        for key, first_line, dup_line in _find_yaml_dups(node):
            out.append(Finding(
                check="yaml_duplicate_key",
                key=f"{path.name}:{key}",
                message=f"{path.name}: '{key}' doppelt (Z.{first_line} und Z.{dup_line})",
                file=path,
                line=dup_line,
                shared=(("mapping_duplicate_keys", f"{path.name}:{key}"),),
                delete_fn=lambda p=path, k=key, l=dup_line: _delete_yaml_line(p, k, l),
            ))
    return out

def check_case_variants(aliases):
    out = []
    for fname, data, fpath in [
        ("aliases", aliases, ALIASES_PATH),
    ]:
        by_lower = {}
        for k, v in data.items():
            by_lower.setdefault(str(k).lower(), []).append((k, v))
        for kl, entries in by_lower.items():
            if len(entries) < 2:
                continue
            targets = {str(v).lower() for _, v in entries}
            if len(targets) > 1:
                out.append(Finding(
                    check="case_variant_conflict",
                    key=f"{fname}:{kl}",
                    message=f"[{fname}] Case-Varianten, versch. Targets: {entries}",
                    file=fpath,
                    # Das Control Center meldet jede vom ersten Eintrag abweichende Variante einzeln.
                    shared=tuple(("genre_alias_target", str(k)) for k, v in entries[1:] if v != entries[0][1]),
                ))
    return out

def check_channel_genres(channels, resolve):
    out = []
    for name, entry in sorted(channels.items()):
        if not isinstance(entry, dict):
            continue
        primary = entry.get("primary")
        secondary = entry.get("secondary", []) or []
        if primary:
            resolved, _, path = resolve(primary)
            if resolved is None:
                out.append(Finding(
                    check="channel_orphan_genre",
                    key=f"{name}.primary",
                    message=f"Channel '{name}' primary '{primary}': {' | '.join(path)}",
                    file=CHANNELS_PATH,
                    shared=(("channel_genre_unknown", f"{name}:{primary}"),),
                ))
        for sec in secondary:
            resolved, _, path = resolve(sec)
            if resolved is None:
                out.append(Finding(
                    check="channel_orphan_genre",
                    key=f"{name}.secondary.{sec}",
                    message=f"Channel '{name}' secondary '{sec}': {' | '.join(path)}",
                    file=CHANNELS_PATH,
                    shared=(("channel_genre_unknown", f"{name}:{sec}"),),
                ))
    return out

def check_rule_genres(rules, resolve):
    out = []
    for i, rule in enumerate(rules.get("keyword_rules", []) or []):
        g = rule.get("genre")
        if g:
            resolved, _, path = resolve(g)
            if resolved is None:
                out.append(Finding(
                    check="rule_orphan_genre",
                    key=f"kw-rule[{i}]:{g}",
                    message=f"keyword_rules[{i}] -> '{g}': {' | '.join(path)}",
                    file=RULES_PATH,
                ))
    for artist, rule in (rules.get("artist_rules") or {}).items():
        if not isinstance(rule, dict):
            continue
        p = rule.get("primary")
        if p:
            resolved, _, path = resolve(p)
            if resolved is None:
                out.append(Finding(
                    check="rule_orphan_genre",
                    key=f"artist:{artist}.primary",
                    message=f"artist_rules['{artist}'].primary -> '{p}': {' | '.join(path)}",
                    file=RULES_PATH,
                ))
        for sec in rule.get("secondary", []) or []:
            resolved, _, path = resolve(sec)
            if resolved is None:
                out.append(Finding(
                    check="rule_orphan_genre",
                    key=f"artist:{artist}.sec:{sec}",
                    message=f"artist_rules['{artist}'].secondary -> '{sec}': {' | '.join(path)}",
                    file=RULES_PATH,
                ))
    return out

# ─── Report ──────────────────────────────────────────────────────────

CHECK_LABELS = {
    "hierarchy_orphan_parent":    "Hierarchy — Parent existiert nicht",
    "hierarchy_cycle":            "Hierarchy — Zyklus",
    "alias_orphan_target":        "Alias-Target loest nicht auf",
    "routing_hierarchy_conflict": "Alias routet auf anderen Zweig",
    "yaml_duplicate_key":         "YAML — doppelte Keys",
    "case_variant_conflict":      "Case-Varianten mit versch. Targets",
    "channel_orphan_genre":       "Channel-Genre loest nicht auf",
    "rule_orphan_genre":          "Rule-Genre loest nicht auf",
}

def report(findings, wl):
    by_check = {}
    for f in findings:
        by_check.setdefault(f.check, []).append(f)
    total_open = 0
    total_wl = 0
    for check, label in CHECK_LABELS.items():
        items = by_check.get(check, [])
        if not items:
            print(f"✅ {label}", flush=True)
            continue
        open_items = [f for f in items if not is_confirmed(wl, f)]
        wl_items = [f for f in items if is_confirmed(wl, f)]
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

# ─── Interactive ─────────────────────────────────────────────────────

def _prompt(text):
    try:
        return input(text)
    except (EOFError, KeyboardInterrupt):
        print()
        return None

def run_interactive(findings, wl):
    open_findings = [f for f in findings if not is_confirmed(wl, f)]
    if not open_findings:
        print("Alle Befunde bereits bestaetigt.", flush=True)
        return
    print(f"\n{len(open_findings)} offene Befunde", flush=True)
    print("  k=keep  d=delete  e=edit  s=skip  a=alle  q=quit", flush=True)
    print(flush=True)
    for i, f in enumerate(open_findings, 1):
        print(f"[{i}/{len(open_findings)}] {CHECK_LABELS.get(f.check, f.check)}", flush=True)
        print(f"    {f.message}", flush=True)
        while True:
            raw = _prompt("    Aktion [k/d/e/s/a/q]: ")
            if raw is None:
                return
            act = raw.strip().lower()
            if act == "k":
                confirm([f])
                print("    ✅ in Whitelist", flush=True)
                break
            elif act == "d":
                if f.delete_fn is None:
                    print("    ⚠️  kein Auto-Delete — 'e' nutzen", flush=True)
                    continue
                ok, err = f.delete_fn()
                print("    ✅ geloescht" if ok else f"    ❌ {err}", flush=True)
                break
            elif act == "e":
                if f.file is None:
                    print("    ⚠️  keine Datei", flush=True)
                    continue
                editor = os.environ.get("EDITOR") or "nano"
                subprocess.run([editor, str(f.file)])
                print("    ✅ Editor beendet", flush=True)
                break
            elif act == "s":
                print("    ⏭  skip", flush=True)
                break
            elif act == "a":
                confirm(open_findings[i-1:])
                print(f"    ✅ {len(open_findings)-i+1} verbleibende bestaetigt", flush=True)
                return
            elif act == "q":
                return
            elif act == "":
                continue
            else:
                print("    Ungueltig.", flush=True)

# ─── Explain ─────────────────────────────────────────────────────────

def cmd_explain(name, resolve, hierarchy):
    resolved, depth, path = resolve(name)
    print(f"Resolution for {name!r}:")
    for i, step in enumerate(path, 1):
        print(f"  {i}. {step}")
    if resolved is None:
        print(f"  → ORPHAN (depth -1)")
    else:
        print(f"  → {resolved!r} (depth {depth})")
    # Hierarchie-Konflikt-Info
    hi_lower = {str(k).lower(): (k, v) for k, v in hierarchy.items()}
    nl = name.lower()
    if nl in hi_lower:
        h_key, h_parent = hi_lower[nl]
        print(f"  Hierarchy entry: '{h_key}' -> parent={h_parent!r}")
        if resolved is not None:
            allowed = {nl}
            if h_parent is not None:
                allowed.add(str(h_parent).lower())
            if resolved.lower() not in allowed and resolved.lower() != h_key.lower():
                print(f"  ⚠️  Routing weicht vom Hierarchy-Branch ab")
    return 0

# ─── Main ────────────────────────────────────────────────────────────

def main():
    args = set(sys.argv[1:])

    migrate_old_whitelist()

    if "--whitelist" in args:
        wl = load_wl()
        entries = wl.get("confirmed", [])
        if not entries:
            print("Whitelist ist leer.")
        else:
            print(f"Whitelist ({len(entries)}): {WHITELIST_PATH}")
            for e in entries:
                print(f"  [{e.get('check')}] {e.get('key')}")
        return 0

    if "--whitelist-clear" in args:
        removed = clear_confirmations(WHITELIST_PATH, {*GENRE_CHECKS, *CHECK_LABELS})
        print(f"{removed} Bestaetigung(en) der Genre-Checks geloescht: {WHITELIST_PATH}")
        return 0

    if "--log-tail" in args:
        if not LOG_FILE.exists():
            print("kein Log")
            return 1
        for line in LOG_FILE.read_text(encoding="utf-8").splitlines()[-30:]:
            print(line)
        return 0

    # Load
    hierarchy = _load(HIERARCHY_PATH, "GENRE_HIERARCHY") or {}
    aliases = _load(ALIASES_PATH, "GENRE_ALIASES") or {}
    channels = _load(CHANNELS_PATH, "CHANNEL_GENRE_MAP") or {}
    rules = _load(RULES_PATH) or {}

    resolve = _build_resolver(hierarchy, aliases)

    if "--explain" in sys.argv:
        idx = sys.argv.index("--explain")
        if idx + 1 < len(sys.argv):
            return cmd_explain(sys.argv[idx + 1], resolve, hierarchy)
        print("Verwendung: --explain NAME")
        return 2

    interactive = "--no-interactive" not in args and sys.stdin.isatty()

    logger.info("=" * 60)
    logger.info(f"Start: {datetime.now().isoformat(timespec='seconds')}")

    wl = load_wl()

    print(f"🔍 Genre-YAML Konsistenz-Check", flush=True)
    print(f"   Directory: {MAPPING_DIR}", flush=True)
    print(f"   Hierarchie: {len(hierarchy)} Eintraege", flush=True)
    print(f"   Aliases:    {len(aliases)}", flush=True)
    print(f"   Channels:   {len(channels)}", flush=True)
    print("=" * 70, flush=True)
    print(flush=True)

    all_findings = []
    for fn in (
        lambda: check_hierarchy_parents(hierarchy),
        lambda: check_hierarchy_cycles(hierarchy),
        lambda: check_orphan_targets(aliases, resolve),
        lambda: check_routing_conflicts(aliases, hierarchy),
        check_yaml_duplicates,
        lambda: check_case_variants(aliases),
        lambda: check_channel_genres(channels, resolve),
        lambda: check_rule_genres(rules, resolve),
    ):
        try:
            findings = fn()
            all_findings.extend(findings)
            logger.info(f"check: {len(findings)} findings")
        except Exception as e:
            logger.exception(f"check fail: {e}")
            print(f"❌ Check-Fehler: {e}", flush=True)

    total_open, total_wl = report(all_findings, wl)
    print("=" * 70, flush=True)
    print(f"Offen: {total_open}  |  Bestaetigt: {total_wl}", flush=True)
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
        sys.exit(2)
