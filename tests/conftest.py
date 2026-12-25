import shutil
from pathlib import Path

import pytest
from config import Config


@pytest.fixture
def config():
    return Config()


@pytest.fixture(scope="session", autouse=True)
def _safe_config_defaults(tmp_path_factory):
    """
    Patcht Config.LIBRARY_DIR/ARTIST_OVERRIDE_FILE/GENRE_MAPPING_DIR
    session-weit auf sichere tmp-Pfade.

    Hintergrund: mehrere Produktionsklassen fallen bei fehlendem/
    unvollstaendigem injiziertem Config automatisch auf die ECHTE
    config.Config() zurueck (PlaylistProcessor.__init__,
    MusicBrainzClient._get_artist_normalizer(),
    EnhancedDownloadProcessor.__init__). ArtistNormalizer ist ein
    SingletonMixin und scannt bei der ERSTEN Konstruktion automatisch
    Config.LIBRARY_DIR. Bis ARCH Artist-Identity Phase C schrieb
    utils/artist_map.py neu gefundene Library-Artists dabei synchron in
    Config.ARTIST_OVERRIDE_FILE (damals _update_overrides_from_library_async())
    - unabhaengig davon, ob der aufrufende Test das beabsichtigt hat. Phase C:
    nur noch in-memory-Spiegel; Phase D/E: dieser Spiegel und der zugehoerige
    Schreib-Pfad sind komplett entfernt - artist_map.py schreibt
    artist_overrides.json ueberhaupt nicht mehr. Der Schutz hier bleibt fuer
    das case_preserve.yaml-Auto-Save + Fallback-Pfade auf die echte Config
    sinnvoll.

    Dieser Mechanismus hat bereits zweimal real mapping/case_preserve.yaml
    verunreinigt (siehe ISOLATION-001-Kommentar in
    enhanced_metadata_processor.py und die Doku in
    tests/test_musicbrainz_client.py) und einmal real
    mapping/artist_overrides.json (zwei zusaetzliche Artist-Eintraege aus
    der echten Produktionsbibliothek, entdeckt und zurueckgesetzt waehrend
    der Arbeit an DOC-01/download_pipeline_stability). Eine gezielte
    Bisektion der Verdachtsdateien konnte die exakte ausloesende Testzeile
    nicht isolieren (vermutlich Interaktionseffekt) - dieser Fix schliesst
    daher den Mechanismus zentral, statt jede betroffene Stelle einzeln
    nachzuruesten (bereits das dritte Auftreten desselben Musters).

    Viertes Auftreten (2026-09-15, beim Vorbereiten von P2.3 Stufe B
    entdeckt): services/downloader/download_quality_guard.py berechnet
    QUALITY_OBSERVATIONS_PATH als MODUL-LEVEL-Konstante aus Config.DATA_DIR
    beim Import - ein reines Config.DATA_DIR-Patchen danach haette also
    ohnehin nicht gegriffen. tests/test_download_quality_guard.py sowie
    tests/test_download_utils_playlist_track_retry_config.py/
    test_download_utils_single_download_cleanup.py rufen check_download_
    quality() ueber den echten Produktionscode auf, ohne diesen Pfad zu
    patchen - jeder Testlauf haengte dadurch ~20 synthetische Zeilen
    (song.m4a/broken.m4a/T1-T3.m4a/Song.webm u.ae.) an die ECHTE
    data/quality_observations.jsonl an und vermischte sie mit echten
    Download-Beobachtungen - fuer eine spaetere Stufe-B-Schwellenwert-
    Ableitung aus "realen" Daten (siehe Modul-Docstring dort) fatal, da
    unbemerkt.

    LIBRARY_DIR zeigt auf ein LEERES tmp-Verzeichnis (verhindert jeden
    "neue Artists gelernt"-Schreibzugriff bereits dadurch, dass es nichts
    zu scannen gibt). GENRE_MAPPING_DIR zeigt auf eine KOPIE des echten
    mapping/-Verzeichnisses (nicht leer), damit Tests, die absichtlich
    echten Mapping-Inhalt lesen (z.B.
    test_genre_alias_characterization.py::Config().GENRE_MAPPING_DIR),
    unveraendert funktionieren - Schreibzugriffe landen dabei in der
    Kopie, nie in den echten Dateien.
    """
    real_mapping_dir = Path(__file__).resolve().parent.parent / "mapping"
    safe_mapping_dir = tmp_path_factory.mktemp("safe_config_mapping")
    shutil.copytree(real_mapping_dir, safe_mapping_dir, dirs_exist_ok=True)
    safe_library_dir = tmp_path_factory.mktemp("safe_config_library")
    safe_data_dir = tmp_path_factory.mktemp("safe_config_data")

    from services.downloader import download_quality_guard

    mp = pytest.MonkeyPatch()
    mp.setattr(Config, "LIBRARY_DIR", safe_library_dir)
    mp.setattr(Config, "ARTIST_OVERRIDE_FILE", safe_mapping_dir / "artist_overrides.json")
    mp.setattr(Config, "GENRE_MAPPING_DIR", safe_mapping_dir)
    # Basisschicht fuer Code, der ausserhalb eines Funktions-Fixtures laeuft
    # (Collection, modul-/klassenweite Fixtures). Pro Test uebernimmt
    # _isolated_data_dir ein eigenes Verzeichnis.
    mp.setattr(Config, "DATA_DIR", safe_data_dir)
    mp.setattr(
        download_quality_guard, "QUALITY_OBSERVATIONS_PATH",
        safe_data_dir / "quality_observations.jsonl",
    )
    yield
    mp.undo()


@pytest.fixture(autouse=True)
def _isolated_data_dir(tmp_path_factory, monkeypatch):
    """
    Setzt Config.DATA_DIR fuer jeden Test auf ein eigenes tmp-Verzeichnis.

    Hintergrund: Produktionscode loest data/-Dateien zur LAUFZEIT ueber
    Config.DATA_DIR auf (z.B. scripts/library_repair.py -> Journal,
    services/library_repair/run_tracking.py -> Journal und Run-Index,
    control_center -> user_data.json). Ohne Umleitung schrieb ein Test, der
    das nicht selbst patchte, in die ECHTEN Dateien unter data/ (belegt:
    tests/test_library_repair_navidrome_automation.py haengte pro Lauf drei
    Journal-Eintraege fuer eine synthetische Datei an).

    Tests mit eigenem monkeypatch auf Config.DATA_DIR bleiben unveraendert
    wirksam: ihr Patch wird nach diesem Fixture gesetzt und vor ihm
    zurueckgenommen.

    NICHT abgedeckt (bewusst, nicht pauschal ueberschrieben): Pfade, die beim
    IMPORT aus Config.DATA_DIR berechnet werden, behalten den Wert zum
    Importzeitpunkt und brauchen einen eigenen Patch der Modulkonstante:
      - services/downloader/download_quality_guard.py::QUALITY_OBSERVATIONS_PATH
        (wird in _safe_config_defaults umgeleitet).
    Eigene Projekt-Skripte mit fest verdrahtetem data/ (scripts/check_*_consistency.py)
    sind keine Testziele dieses Fixtures.
    """
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path_factory.mktemp("isolated_data"))


@pytest.fixture(autouse=True)
def reset_singletons():
    """
    Leert den SingletonMixin-Instanzcache vor und nach jedem Test.

    EnhancedMetadataProcessor, GenreMapper und FilenameFixerTool sind
    SingletonMixin-basiert (utils/singleton.py) und besitzen keinen eigenen
    Reset-Mechanismus. Ohne diesen Reset wuerde die erste in einem Testlauf
    konstruierte Instanz (z.B. mit einem tmp_path-Config) fuer alle
    nachfolgenden Tests weiterverwendet.
    """
    from utils.singleton import SingletonMixin

    SingletonMixin._instances.clear()
    yield
    SingletonMixin._instances.clear()


@pytest.fixture
def mapping_dir_copy(tmp_path):
    """
    Kopie des echten mapping/-Verzeichnisses in tmp_path.

    Fuer Tests, die reale Genre-/Artist-Mapping-Logik (GenreMapper,
    ArtistNormalizer, AutoLearnManager) mit Schreibzugriff ausueben sollen,
    ohne die echten YAML-Dateien im Repo zu veraendern (Regel 3: Mapping-
    Aenderungen wie Codeaenderungen behandeln, niemals als Testnebenwirkung).
    """
    real_mapping_dir = Path(__file__).resolve().parent.parent / "mapping"
    dest = tmp_path / "mapping"
    shutil.copytree(real_mapping_dir, dest)
    return dest


def _seed_yaml_mapping(mapping_dir, filename, root_key, update):
    """Ergaenzt `root_key` in einer YAML-Datei der tmp-Mapping-Kopie.

    Nur fuer die Kopie aus `mapping_dir_copy` gedacht - die echten, vom
    Nutzer kuratierten Dateien werden nie angefasst.
    """
    import yaml

    path = mapping_dir / filename
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    update(data.setdefault(root_key, {}) or {}, data, root_key)
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )


@pytest.fixture
def mapping_dir_with_podcasts(mapping_dir_copy):
    """`mapping_dir_copy` mit festen Podcast-Kanaelen in special_channel.yaml.

    Die Tests pruefen die Sonderkanal-LOGIK (Router, Auto-Learn-Gate) und
    brauchen dafuer bekannte Podcast-Namen. Die kuratierte Live-Liste darf
    sich aendern (Stand 2026-12-19 ist sie leer), ohne dass diese Tests
    kippen.
    """

    def update(section, data, root_key):
        section = dict(section)
        podcasts = list(section.get("Podcast") or [])
        for name in ("Gemischtes Hack", "Mordlust"):
            if name not in podcasts:
                podcasts.append(name)
        section["Podcast"] = podcasts
        data[root_key] = section

    _seed_yaml_mapping(mapping_dir_copy, "special_channel.yaml", "SPECIAL_CHANNELS", update)
    return mapping_dir_copy


@pytest.fixture
def mapping_dir_with_channel_genres(mapping_dir_copy):
    """`mapping_dir_copy` mit festen channel_genre-Eintraegen (Fuzzy-Tests)."""
    seeded = {
        "kontor.tv": "Electronic",
        "vibe music": "Electronic",
        "trap nation": "Hip Hop",
    }

    def update(section, data, root_key):
        section = dict(section)
        for key, primary in seeded.items():
            section[key] = {"primary": primary, "secondary": [], "description": "Test-Seed"}
        data[root_key] = section

    _seed_yaml_mapping(mapping_dir_copy, "channel_genre.yaml", "CHANNEL_GENRE_MAP", update)
    return mapping_dir_copy


@pytest.fixture
def sample_track_metadata():
    """Minimaler track_metadata-Dict, wie er aus dem YouTube-Download kommt."""
    return {
        "title": "Testartist - Testsong (Official Video)",
        "uploader": "Testartist",
        "channel": "Testartist",
        "genre": "Hip Hop",
        "duration": 180,
        "webpage_url": "https://www.youtube.com/watch?v=TEST12345",
        "id": "TEST12345",
    }


@pytest.fixture(autouse=True)
def _no_live_protected_names(tmp_path):
    """Die Trennstellen sollen in Tests nicht von der echten Override-Datei abhaengen."""
    from utils import protected_artist_names

    protected_artist_names.set_override_file(tmp_path / "keine_overrides.json")
    yield
    protected_artist_names.set_override_file(None)


@pytest.fixture(autouse=True)
def _no_musicbrainz_recording_search(monkeypatch):
    """Die Suche nach Artist-Namen darf in Tests nie das echte MusicBrainz ansprechen."""
    import musicbrainzngs

    monkeypatch.setattr(
        musicbrainzngs,
        "search_recordings",
        lambda *args, **kwargs: {"recording-list": []},
        raising=False,
    )


@pytest.fixture(autouse=True)
def _no_musicbrainz_release_group_search(monkeypatch):
    """Die Jahressuche darf in Tests nie das echte MusicBrainz ansprechen."""
    import musicbrainzngs

    monkeypatch.setattr(
        musicbrainzngs,
        "search_release_groups",
        lambda *args, **kwargs: {"release-group-list": []},
        raising=False,
    )
