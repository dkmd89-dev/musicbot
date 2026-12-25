import asyncio
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from services.metadata import enhanced_metadata_processor as processor_module


def make_cache_hit_processor(cache_result):
    """Erzeugt einen Processor ohne echte externe Clients."""
    proc = object.__new__(
        processor_module.EnhancedMetadataProcessor
    )

    proc.logger = Mock()
    # Der Cache-Treffer-Pfad benötigt DOWNLOAD_DIR für das Cleanup.
    # object.__new__() umgeht die reguläre Processor-Initialisierung.
    proc.config = SimpleNamespace(DOWNLOAD_DIR=None)
    proc.artist_normalizer = SimpleNamespace(library_artists=set())

    proc.processing_stats = SimpleNamespace(
        total_processed=0,
        cache_hits=0,
        cache_misses=0,
    )

    proc.cache_handler = Mock()
    proc.cache_handler.check.return_value = cache_result

    resolver = Mock()
    proc.discogs_artist_id_resolver = SimpleNamespace(
        resolve=resolver
    )

    return proc, resolver


def run_cache_hit(proc, track_metadata):
    return asyncio.run(
        proc.process_single_track(
            track_metadata=track_metadata,
            filename_fixer=None,
        )
    )


@pytest.fixture
def disable_download_cleanup(monkeypatch):
    monkeypatch.setattr(
        processor_module,
        "cleanup_single_download_artifact",
        lambda *args, **kwargs: None,
    )


def test_cache_hit_resolves_explicit_featured_artist_separately(
    disable_download_cleanup,
):
    cache_result = SimpleNamespace(
        artist="Peter Fox",
        title="Zukunft Pink",
    )
    proc, resolver = make_cache_hit_processor(cache_result)

    track_metadata = {
        "id": "discogs-cache-feature-test",
        "title": (
            "Peter Fox - Zukunft Pink "
            "(NoooN Remix) feat. Inéz"
        ),
    }

    result = run_cache_hit(proc, track_metadata)

    assert result is cache_result

    assert resolver.call_args_list == [
        call("Peter Fox", "Zukunft Pink", "main"),
        call("Inéz", "Zukunft Pink", "featured"),
    ]


def test_cache_hit_does_not_resolve_main_artist_as_feature(
    monkeypatch,
    disable_download_cleanup,
):
    cache_result = SimpleNamespace(
        artist="Peter Fox",
        title="Zukunft Pink",
    )
    proc, resolver = make_cache_hit_processor(cache_result)

    # Kontrolliert den Deduplizierungsfall eindeutig:
    # Der Parser liefert den Hauptkünstler zusätzlich als Feature.
    monkeypatch.setattr(
        processor_module,
        "parse_youtube_title",
        lambda _title: {
            "featuring": [
                "Peter Fox",
                "Inéz",
                "Inéz",
            ]
        },
    )

    result = run_cache_hit(
        proc,
        {
            "id": "discogs-cache-feature-dedupe-test",
            "title": "Peter Fox - Zukunft Pink feat. Inéz",
        },
    )

    assert result is cache_result

    assert resolver.call_args_list == [
        call("Peter Fox", "Zukunft Pink", "main"),
        call("Inéz", "Zukunft Pink", "featured"),
    ]


def test_cache_hit_without_features_resolves_only_main_artist(
    disable_download_cleanup,
):
    cache_result = SimpleNamespace(
        artist="Peter Fox",
        title="Zukunft Pink",
    )
    proc, resolver = make_cache_hit_processor(cache_result)

    result = run_cache_hit(
        proc,
        {
            "id": "discogs-cache-no-feature-test",
            "title": "Peter Fox - Zukunft Pink",
        },
    )

    assert result is cache_result

    resolver.assert_called_once_with(
        "Peter Fox",
        "Zukunft Pink",
        "main",
    )
