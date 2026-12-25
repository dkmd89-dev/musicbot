"""Control Center und Kommandozeilen-Prüfungen teilen sich eine Whitelist."""

import importlib
import json
import logging

import pytest

from services.mapping_check_actions import (
    WhitelistActionError,
    add_confirmation,
    add_known_confirmations,
    clear_confirmations,
)
from services.mapping_check_consistency import analyze

HIERARCHY = "GENRE_HIERARCHY:\n  Pop: null\n  Rock: null\n  Indie Pop: Pop\n"
CONFLICT = "GENRE_ALIASES:\n  Indie Pop: Rock\n"


def _isolate(monkeypatch, tmp_path, name):
    module = importlib.import_module(f"scripts.{name}")
    mapping, data = tmp_path / "mapping", tmp_path / "data"
    mapping.mkdir(exist_ok=True)
    data.mkdir(exist_ok=True)
    for attribute in dir(module):
        value = getattr(module, attribute)
        if not attribute.endswith("_PATH"):
            continue
        base = data if value.parent.name == "data" else mapping
        monkeypatch.setattr(module, attribute, base / value.name)
    monkeypatch.setattr(module, "MAPPING_DIR", mapping)
    monkeypatch.setattr(module, "logger", logging.getLogger("test.consistency"))
    return module


@pytest.fixture
def genre_cli(monkeypatch, tmp_path):
    return _isolate(monkeypatch, tmp_path, "check_genre_consistency")


@pytest.fixture
def mapping_cli(monkeypatch, tmp_path):
    return _isolate(monkeypatch, tmp_path, "check_mapping_consistency")


def _write(module, **files):
    for name, text in files.items():
        (module.MAPPING_DIR / f"{name}.yaml").write_text(text, encoding="utf-8")


def _run(module, monkeypatch, *args):
    monkeypatch.setattr("sys.argv", ["check", *args])
    return module.main()


def _confirmed(module):
    entries = json.loads(module.WHITELIST_PATH.read_text(encoding="utf-8"))["confirmed"]
    return {(e["check"], e["key"]) for e in entries}


def test_both_scripts_and_the_control_center_use_the_same_file():
    genre = importlib.import_module("scripts.check_genre_consistency")
    mapping = importlib.import_module("scripts.check_mapping_consistency")
    assert genre.WHITELIST_PATH == mapping.WHITELIST_PATH
    assert genre.WHITELIST_PATH.name == "consistency_whitelist.json"


def test_control_center_confirmation_counts_on_the_command_line(genre_cli, monkeypatch, capsys):
    _write(genre_cli, genre_hierarchy=HIERARCHY, genre_aliases=CONFLICT)
    assert _run(genre_cli, monkeypatch, "--no-interactive") == 1
    add_confirmation(genre_cli.MAPPING_DIR, genre_cli.WHITELIST_PATH, "genre_alias_shadows_genre", "Indie Pop")
    assert _run(genre_cli, monkeypatch, "--no-interactive") == 0
    assert "Offen: 0  |  Bestaetigt: 1" in capsys.readouterr().out


@pytest.mark.parametrize("files", [
    {"genre_aliases": CONFLICT},
    {"genre_aliases": "GENRE_ALIASES:\n  neo pop: Fehlt\n"},
    {"genre_aliases": "GENRE_ALIASES:\n  x: Pop\n  x: Rock\n"},
    {"genre_aliases": "GENRE_ALIASES:\n  ab: Pop\n  AB: Rock\n  aB: Rock\n"},
    {"genre_aliases": "GENRE_ALIASES: {}\n", "genre_hierarchy": HIERARCHY + "  Dub: Reggae\n"},
    {"genre_aliases": "GENRE_ALIASES: {}\n", "genre_hierarchy": HIERARCHY + "  A: B\n  B: A\n"},
    {"genre_aliases": "GENRE_ALIASES: {}\n",
     "channel_genre": "CHANNEL_GENRE_MAP:\n  kanal: {primary: Fehlt, secondary: [Auch Weg]}\n"},
], ids=["zweig", "ziel", "doppelt", "schreibweise", "eltern", "zyklus", "kanal"])
def test_command_line_confirmation_counts_in_the_control_center(genre_cli, monkeypatch, files):
    _write(genre_cli, **{"genre_hierarchy": HIERARCHY, **files})
    before = analyze(genre_cli.MAPPING_DIR, genre_cli.WHITELIST_PATH)
    assert before.open_count and not before.errors
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr(genre_cli, "_prompt", lambda _text: "a")
    _run(genre_cli, monkeypatch)
    assert analyze(genre_cli.MAPPING_DIR, genre_cli.WHITELIST_PATH).open_count == 0
    assert _run(genre_cli, monkeypatch, "--no-interactive") == 0


def test_rule_without_counterpart_keeps_its_own_name(genre_cli, monkeypatch):
    _write(genre_cli, genre_hierarchy=HIERARCHY, genre_rules="keyword_rules:\n  - {genre: Fehlt}\n")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr(genre_cli, "_prompt", lambda _text: "k")
    _run(genre_cli, monkeypatch)
    assert _confirmed(genre_cli) == {("rule_orphan_genre", "kw-rule[0]:Fehlt")}
    assert _run(genre_cli, monkeypatch, "--no-interactive") == 0


def test_old_whitelist_is_taken_over_once_and_kept_as_backup(genre_cli, monkeypatch):
    add_known_confirmations(genre_cli.WHITELIST_PATH, [{"check": "genre_analysis_unused", "key": "dub"}])
    old = json.dumps({"confirmed": [
        {"check": "routing_hierarchy_conflict", "key": "override:indie rock", "at": "2026-12-18T02:27:44"},
        {"check": "routing_hierarchy_conflict", "key": "alias:street rap", "at": "2026-12-23T20:42:41"}]})
    genre_cli.OLD_WHITELIST_PATH.write_text(old, encoding="utf-8")
    _run(genre_cli, monkeypatch, "--whitelist")
    _run(genre_cli, monkeypatch, "--whitelist")
    stored = json.loads(genre_cli.WHITELIST_PATH.read_text(encoding="utf-8"))["confirmed"]
    assert [e["key"] for e in stored] == ["dub", "street rap"]
    assert stored[1] == {"check": "genre_alias_shadows_genre", "key": "street rap", "at": "2026-12-23T20:42:41"}
    assert not genre_cli.OLD_WHITELIST_PATH.exists()
    backups = list((genre_cli.WHITELIST_PATH.parent / "backups").glob("genre_consistency_whitelist-*.json"))
    assert [b.read_text(encoding="utf-8") for b in backups] == [old]


def test_clearing_one_check_group_keeps_all_other_decisions(genre_cli, mapping_cli, monkeypatch):
    analysis = ("genre_analysis_unused", "dub")
    genre, artist = ("genre_alias_target", "neo pop"), ("auto_learned_vs_manual", "Unheilig")
    entries = [{"check": check, "key": key} for check, key in (analysis, genre, artist)]
    add_known_confirmations(genre_cli.WHITELIST_PATH, entries)
    _run(genre_cli, monkeypatch, "--whitelist-clear")
    assert _confirmed(genre_cli) == {analysis, artist}
    _run(mapping_cli, monkeypatch, "--whitelist-clear")
    assert _confirmed(genre_cli) == {analysis}


def test_confirming_keeps_entries_written_in_the_meantime(mapping_cli):
    mapping_cli.load_whitelist()
    add_known_confirmations(mapping_cli.WHITELIST_PATH, [{"check": "genre_analysis_unused", "key": "dub"}])
    mapping_cli.confirm([mapping_cli.Finding("auto_learned_vs_manual", "Unheilig", "")])
    assert _confirmed(mapping_cli) == {("genre_analysis_unused", "dub"), ("auto_learned_vs_manual", "Unheilig")}


def test_broken_file_is_never_overwritten(genre_cli, mapping_cli, monkeypatch):
    genre_cli.WHITELIST_PATH.write_text("{kaputt", encoding="utf-8")
    for module in (genre_cli, mapping_cli):
        with pytest.raises(WhitelistActionError):
            _run(module, monkeypatch, "--no-interactive")
    with pytest.raises(WhitelistActionError):
        clear_confirmations(genre_cli.WHITELIST_PATH, {"genre_alias_target"})
    assert genre_cli.WHITELIST_PATH.read_text(encoding="utf-8") == "{kaputt"


def test_repeated_confirmation_writes_nothing(tmp_path):
    path = tmp_path / "consistency_whitelist.json"
    entry = {"check": "genre_alias_target", "key": "neo pop"}
    assert add_known_confirmations(path, [entry, entry]) == 1
    before = path.read_bytes()
    assert add_known_confirmations(path, [entry]) == 0 and path.read_bytes() == before
