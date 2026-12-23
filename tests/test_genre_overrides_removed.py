"""Die Genre-Override-Schicht (genre_overrides.yaml) ist abgeschafft.

Diese Tests sichern ab, dass
- GenreMapper ohne die Datei sauber laedt, normalisiert, die Hierarchie
  nutzt und neu geladen werden kann,
- die Mapping-Administration und die Control-Center-API keine
  Genre-Override-Funktion mehr anbieten,
- die uebrigen Mapping-Typen und artist_overrides.json unveraendert
  funktionieren.
"""

from pathlib import Path

import pytest
import yaml

from services import mapping_admin as ma
from utils.genre_map import GenreMapper


def _write(path: Path, root_key: str, data) -> None:
    path.write_text(yaml.safe_dump({root_key: data}, allow_unicode=True, sort_keys=False), encoding="utf-8")


@pytest.fixture
def mapping_dir(tmp_path):
    _write(tmp_path / "channel_genre.yaml", "CHANNEL_GENRE_MAP", {})
    _write(tmp_path / "artist_genre.yaml", "ARTIST_GENRE_MAP", {})
    _write(tmp_path / "genre_aliases.yaml", "GENRE_ALIASES", {"rnb": "R&B", "trap": "Trap"})
    _write(tmp_path / "genre_hierarchy.yaml", "GENRE_HIERARCHY", {"Trap": "Hip Hop", "Hip Hop": None})
    _write(tmp_path / "genre_rules.yaml", "GENRE_RULES", [])
    return tmp_path


def _mapper(mapping_dir: Path) -> GenreMapper:
    return GenreMapper(str(mapping_dir))


# ── GenreMapper ───────────────────────────────────────────────────────────


def test_mapper_works_without_the_overrides_file_and_raises_nothing(mapping_dir):
    assert not (mapping_dir / "genre_overrides.yaml").exists()

    mapper = _mapper(mapping_dir)

    assert not hasattr(mapper, "overrides")
    assert "overrides" not in mapper.get_statistics()["mappings"]


def test_alias_normalization_is_unchanged(mapping_dir):
    mapper = _mapper(mapping_dir)

    assert mapper.normalize_genre_name("RnB") == "R&B"
    assert mapper.normalize_genre_name("unbekanntes genre") == "Unbekanntes Genre"


def test_hierarchy_assignment_is_unchanged(mapping_dir):
    mapper = _mapper(mapping_dir)

    assert mapper.get_main_genre("Trap") == "Hip Hop"


def test_reload_works_without_the_overrides_file(mapping_dir):
    # reload() liest aus dem Repository-Verzeichnis mapping/ (nicht aus dem
    # Temp-Verzeichnis); dort existiert keine genre_overrides.yaml mehr.
    mapper = _mapper(mapping_dir)

    mapper.reload()

    assert not hasattr(mapper, "overrides")
    assert mapper.normalize_genre_name("trap") == "Trap"


def test_a_leftover_overrides_file_has_no_effect(mapping_dir):
    _write(mapping_dir / "genre_overrides.yaml", "GENRE_OVERRIDES", {"rnb": "Soul"})

    assert _mapper(mapping_dir).normalize_genre_name("rnb") == "R&B"


# ── Mapping-Administration ────────────────────────────────────────────────


def test_admin_service_has_no_genre_override_api():
    for name in (
        "MAPPING_ID_GENRE_OVERRIDES", "MAPPING_FILENAME_GENRE_OVERRIDES", "MAPPING_ROOT_KEY_GENRE_OVERRIDES",
        "GenreOverrideEntry", "GenreOverridePlan", "GenreOverrideSaveResult",
        "list_genre_overrides", "get_genre_override", "plan_genre_override_update",
        "apply_genre_override_update", "override_key_warnings",
    ):
        assert not hasattr(ma, name), name


def test_genre_overrides_is_not_an_editable_mapping():
    names = ma.mapping_file_names()

    assert "genre-overrides" not in names
    assert "genre_overrides.yaml" not in names.values()
    with pytest.raises(ma.MappingUnknownIdError):
        ma.list_mapping("genre-overrides", Path("."))


def test_remaining_mapping_types_are_still_registered():
    assert set(ma.mapping_file_names()) == {
        "channel-genre", "genre-aliases", "genre-filters", "special-channels", "genre-hierarchy",
    }


def test_alias_update_keeps_etag_conflict_detection_and_backup(tmp_path):
    mdir = tmp_path / "mapping"
    mdir.mkdir()
    bdir = tmp_path / "data" / "mapping_backups"
    _write(mdir / "genre_aliases.yaml", "GENRE_ALIASES", {"rnb": "R&B"})
    _, etag = ma.get_mapping_entry(ma.MAPPING_ID_GENRE_ALIASES, "rnb", mdir)

    ma.apply_mapping_update(ma.MAPPING_ID_GENRE_ALIASES, "soul", {"canonical": "Soul"}, mdir, etag, backup_dir=bdir)

    assert list(bdir.rglob("*.yaml")), "vor dem Schreiben muss ein Backup entstehen"
    with pytest.raises(ma.MappingConflictError):
        ma.apply_mapping_update(ma.MAPPING_ID_GENRE_ALIASES, "jazz", {"canonical": "Jazz"}, mdir, etag)


# ── Control-Center-API ────────────────────────────────────────────────────


def test_api_has_no_genre_override_endpoint():
    from control_center.app import create_app

    paths = {getattr(r, "path", "") for r in create_app().routes}

    assert not any("genre-overrides" in p for p in paths)
    router_src = Path("control_center/routers/mapping_admin.py").read_text(encoding="utf-8")
    assert "GenreOverride" not in router_src and "GENRE_OVERRIDES" not in router_src


def test_api_rejects_the_removed_mapping_id():
    from fastapi import HTTPException

    from control_center.routers.mapping_admin import _ensure_supported

    with pytest.raises(HTTPException) as info:
        _ensure_supported("genre-overrides")
    assert info.value.status_code in (404, 422)


# ── artist_overrides.json bleibt aktiv ───────────────────────────────────


def test_artist_overrides_are_untouched():
    from utils.artist_map import ArtistNormalizer

    assert ArtistNormalizer is not None
    src = Path("utils/artist_map.py").read_text(encoding="utf-8")
    assert "artist_overrides.json" in src and "self.overrides" in src
