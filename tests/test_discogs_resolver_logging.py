"""Transparenz-Logging des DiscogsArtistIdResolver (inkl. Secret-Schutz)."""

import logging

import requests

from logger import get_module_logger
from services.metadata.discogs_artist_id_resolver import DiscogsArtistIdResolver

KEY = "KEYVAL123"
SECRET = "SECRETVAL456"


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class HttpErrorResponse:
    """Verhält sich wie requests: die Fehlermeldung enthält die komplette URL."""

    def raise_for_status(self):
        response = requests.Response()
        response.status_code = 401
        response.url = (
            "https://api.discogs.com/database/search"
            f"?type=release&key={KEY}&secret={SECRET}"
        )
        response.raise_for_status()

    def json(self):
        return {}


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.headers = {}

    def get(self, url, *args, **kwargs):
        return self.responses.pop(0)


def make_resolver(tmp_path, responses, key=KEY, secret=SECRET):
    return DiscogsArtistIdResolver(
        mapping_dir=tmp_path,
        consumer_key=key,
        consumer_secret=secret,
        session=FakeSession(responses),
    )


def release(release_id, artist_id, name):
    return {
        "id": release_id,
        "title": "Example Release",
        "tracklist": [
            {"title": "My Track", "artists": [{"id": artist_id, "name": name}]}
        ],
    }


def discogs_messages(caplog):
    return [
        record.getMessage()
        for record in caplog.records
        if record.name.endswith("DiscogsArtistIdResolver")
        or "discogs" in record.name.lower()
    ]


def test_default_logger_is_project_module_logger(tmp_path):
    resolver = DiscogsArtistIdResolver(mapping_dir=tmp_path, session=FakeSession([]))

    assert isinstance(resolver.logger, type(get_module_logger("DiscogsArtistIdResolver")))


def test_confirmed_result_is_logged(tmp_path, caplog):
    resolver = make_resolver(tmp_path, [
        FakeResponse({"results": [{"type": "release", "id": 900}]}),
        FakeResponse(release(900, 1234, "Example")),
        FakeResponse({"id": 1234, "name": "Example", "namevariations": []}),
    ])

    with caplog.at_level(logging.DEBUG):
        resolver.resolve("Example", "My Track")

    text = "\n".join(discogs_messages(caplog))
    assert "Example" in text and "My Track" in text
    assert "confirmed" in text and "1234" in text


def test_unresolved_reason_is_logged(tmp_path, caplog):
    resolver = make_resolver(tmp_path, [
        FakeResponse({"results": [{"type": "release", "id": 900}]}),
        FakeResponse(release(900, 1234, "Other Artist")),
    ])

    with caplog.at_level(logging.DEBUG):
        resolver.resolve("Example", "My Track")

    text = "\n".join(discogs_messages(caplog))
    assert "no_matching_track_credit" in text


def test_missing_credentials_is_logged_as_warning(tmp_path, caplog, monkeypatch):
    monkeypatch.delenv("DISCOGS_CONSUMER_KEY", raising=False)
    monkeypatch.delenv("DISCOGS_CONSUMER_SECRET", raising=False)
    resolver = make_resolver(tmp_path, [], key=None, secret=None)

    with caplog.at_level(logging.DEBUG):
        result = resolver.resolve("Example", "My Track")

    assert result["reason"] == "missing_credentials"
    warnings = [
        r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING
    ]
    assert any("missing_credentials" in message or "Zugangsdaten" in message
               for message in warnings)


def test_stored_confirmed_entry_hit_is_logged(tmp_path, caplog):
    first = make_resolver(tmp_path, [
        FakeResponse({"results": [{"type": "release", "id": 900}]}),
        FakeResponse(release(900, 1234, "Example")),
        FakeResponse({"id": 1234, "name": "Example", "namevariations": []}),
    ])
    first.resolve("Example", "My Track")

    second = make_resolver(tmp_path, [])
    with caplog.at_level(logging.DEBUG):
        result = second.resolve("Example", "Other Track")

    assert result["status"] == "confirmed"
    assert "1234" in "\n".join(discogs_messages(caplog))


def test_http_error_does_not_leak_credentials(tmp_path, caplog):
    resolver = make_resolver(tmp_path, [HttpErrorResponse()])

    with caplog.at_level(logging.DEBUG):
        result = resolver.resolve("Example", "My Track")

    assert result["reason"] == "api_error"
    everything = "\n".join(record.getMessage() for record in caplog.records)
    everything += repr(result)
    assert KEY not in everything
    assert SECRET not in everything
    assert "401" in everything
