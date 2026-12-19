from services.metadata.discogs_artist_id_resolver import DiscogsArtistIdResolver

class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload

class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.headers = {}
        self.calls = []

    def get(self, url, *args, **kwargs):
        self.calls.append((url, kwargs))
        return self.responses.pop(0)

def release(release_id, artists, extraartists=None, title="My Track"):
    return {
        "id": release_id,
        "title": "Example Release",
        "tracklist": [{
            "title": title,
            "artists": artists,
            "extraartists": extraartists or [],
        }],
    }

def make_resolver(tmp_path, responses):
    session = FakeSession(responses)
    resolver = DiscogsArtistIdResolver(
        mapping_dir=tmp_path,
        consumer_key="key",
        consumer_secret="secret",
        session=session,
    )
    return resolver, session

def test_unique_exact_track_credit_is_confirmed(tmp_path):
    resolver, session = make_resolver(tmp_path, [
        FakeResponse({"results": [{"type": "release", "id": 900}]}),
        FakeResponse(release(900, [{"id": 1234, "name": "Example"}])),
        FakeResponse({"id": 1234, "name": "Example", "namevariations": []}),
    ])

    result = resolver.resolve("Example", "My Track")

    assert result["status"] == "confirmed"
    assert result["discogs_artist_id"] == 1234
    assert result["evidence_type"] == "track_credit"
    assert result["evidence"]["release_id"] == 900
    assert len(session.calls) == 3

def test_artist_name_match_without_track_credit_is_not_confirmed(tmp_path):
    resolver, _ = make_resolver(tmp_path, [
        FakeResponse({"results": [{"type": "release", "id": 900}]}),
        FakeResponse(release(900, [{"id": 1234, "name": "Other Artist"}])),
    ])

    result = resolver.resolve("Example", "My Track")

    assert result["status"] == "unresolved"
    assert result["reason"] == "no_matching_track_credit"

def test_featured_artist_is_resolved_separately(tmp_path):
    resolver, _ = make_resolver(tmp_path, [
        FakeResponse({"results": [{"type": "release", "id": 900}]}),
        FakeResponse(release(
            900,
            [{"id": 100, "name": "Main Artist"}],
            [{"id": 200, "name": "Feature Artist", "role": "Featuring"}],
        )),
        FakeResponse({"id": 200, "name": "Feature Artist", "namevariations": []}),
    ])

    result = resolver.resolve("Feature Artist", "My Track", role="featured")

    assert result["status"] == "confirmed"
    assert result["discogs_artist_id"] == 200
    assert result["credit_role"] == "featured"

def test_featured_artist_is_not_accepted_as_main_artist(tmp_path):
    resolver, _ = make_resolver(tmp_path, [
        FakeResponse({"results": [{"type": "release", "id": 900}]}),
        FakeResponse(release(
            900,
            [{"id": 100, "name": "Main Artist"}],
            [{"id": 200, "name": "Feature Artist"}],
        )),
    ])

    result = resolver.resolve("Feature Artist", "My Track", role="main")

    assert result["status"] == "unresolved"

def test_different_matching_artist_ids_are_ambiguous(tmp_path):
    resolver, _ = make_resolver(tmp_path, [
        FakeResponse({"results": [
            {"type": "release", "id": 900},
            {"type": "release", "id": 901},
        ]}),
        FakeResponse(release(900, [{"id": 100, "name": "Example"}])),
        FakeResponse(release(901, [{"id": 200, "name": "Example"}])),
    ])

    result = resolver.resolve("Example", "My Track")

    assert result["status"] == "ambiguous"
    assert result["discogs_artist_id"] is None
    assert len(result["candidates"]) == 2

def test_old_name_only_confirmation_is_not_trusted(tmp_path):
    resolver, session = make_resolver(tmp_path, [
        FakeResponse({"results": []}),
    ])
    resolver.store.upsert("Example", {
        "artist_name": "Example",
        "discogs_artist_id": 1234,
        "status": "confirmed",
    })

    result = resolver.resolve("Example", "My Track")

    assert result["status"] == "unresolved"
    assert result["reason"] == "no_matching_track_credit"
    assert len(session.calls) == 1

def test_track_title_is_required(tmp_path):
    resolver, session = make_resolver(tmp_path, [])

    result = resolver.resolve("Example")

    assert result["status"] == "unresolved"
    assert result["reason"] == "missing_track_title"
    assert session.calls == []

def test_missing_credentials_do_not_store_false_result(tmp_path, monkeypatch):
    monkeypatch.delenv("DISCOGS_CONSUMER_KEY", raising=False)
    monkeypatch.delenv("DISCOGS_CONSUMER_SECRET", raising=False)
    resolver = DiscogsArtistIdResolver(mapping_dir=tmp_path, session=FakeSession([]))

    result = resolver.resolve("Example", "My Track")

    assert result["status"] == "unresolved"
    assert result["reason"] == "missing_credentials"
    assert resolver.store.get("Example") is None


def test_producer_is_not_accepted_as_featured_artist(tmp_path):
    resolver, _ = make_resolver(tmp_path, [
        FakeResponse({"results": [{"type": "release", "id": 900}]}),
        FakeResponse(release(
            900,
            [{"id": 100, "name": "Main Artist"}],
            [{"id": 300, "name": "Producer", "role": "Producer"}],
        )),
    ])

    result = resolver.resolve("Producer", "My Track", role="featured")

    assert result["status"] == "unresolved"
    assert result["reason"] == "no_matching_track_credit"


def test_second_primary_artist_is_not_accepted_as_featured(tmp_path):
    resolver, _ = make_resolver(tmp_path, [
        FakeResponse({"results": [{"type": "release", "id": 900}]}),
        FakeResponse(release(
            900,
            [
                {"id": 100, "name": "Main Artist", "join": "&"},
                {"id": 200, "name": "Second Main Artist"},
            ],
        )),
    ])

    result = resolver.resolve(
        "Second Main Artist", "My Track", role="featured"
    )

    assert result["status"] == "unresolved"
    assert result["reason"] == "no_matching_track_credit"


def test_explicit_featuring_join_is_accepted(tmp_path):
    resolver, _ = make_resolver(tmp_path, [
        FakeResponse({"results": [{"type": "release", "id": 900}]}),
        FakeResponse(release(
            900,
            [
                {"id": 100, "name": "Main Artist", "join": "Featuring"},
                {"id": 200, "name": "Feature Artist"},
            ],
        )),
        FakeResponse({
            "id": 200,
            "name": "Feature Artist",
            "namevariations": [],
        }),
    ])

    result = resolver.resolve(
        "Feature Artist", "My Track", role="featured"
    )

    assert result["status"] == "confirmed"
    assert result["discogs_artist_id"] == 200
    assert result["credit_role"] == "featured"


def test_search_uses_second_page(tmp_path):
    resolver, _ = make_resolver(tmp_path, [
        FakeResponse({
            "results": [{"type": "release", "id": 900}],
            "pagination": {"pages": 2},
        }),
        FakeResponse({
            "results": [{"type": "release", "id": 901}],
            "pagination": {"pages": 2},
        }),
        FakeResponse(release(
            900, [{"id": 200, "name": "Feature Artist"}]
        )),
        FakeResponse(release(
            901, [{"id": 200, "name": "Feature Artist"}]
        )),
        FakeResponse({
            "id": 200,
            "name": "Feature Artist",
            "namevariations": [],
        }),
    ])

    result = resolver.resolve("Feature Artist", "My Track")

    assert result["status"] == "confirmed"
    assert result["discogs_artist_id"] == 200


def test_incomplete_search_never_confirms_artist_id(tmp_path):
    resolver, _ = make_resolver(tmp_path, [
        FakeResponse({
            "results": [
                {"type": "release", "id": 900},
                {"type": "release", "id": 901},
                {"type": "release", "id": 902},
            ],
            "pagination": {"pages": 1},
        }),
        # Master-Suche ohne Treffer: Master-Weg nicht verfügbar, die
        # unvollständige Release-Suche bleibt maßgeblich.
        FakeResponse({"results": [], "pagination": {"pages": 1}}),
        FakeResponse(release(
            900, [{"id": 200, "name": "Feature Artist"}]
        )),
        FakeResponse(release(
            901, [{"id": 200, "name": "Feature Artist"}]
        )),
    ])

    # Kleine Grenze simuliert, damit der Abbruch ohne viele API-Aufrufe
    # reproduzierbar getestet werden kann.
    resolver.MAX_RELEASE_DETAILS = 2

    result = resolver.resolve("Feature Artist", "My Track")

    assert result["status"] == "unresolved"
    assert result["discogs_artist_id"] is None
    assert result["reason"] == "search_incomplete"
    # Beide Releases verweisen auf dieselbe Artist-ID.
    # Kandidaten werden nach Artist-ID dedupliziert.
    assert len(result["candidates"]) == 1
    assert result["candidates"][0]["id"] == 200



def test_confirmed_main_artist_is_not_reused_as_featured(tmp_path):
    resolver, session = make_resolver(tmp_path, [
        # Auflösung als Hauptkünstler
        FakeResponse({"results": [{"type": "release", "id": 900}]}),
        FakeResponse(release(
            900, [{"id": 100, "name": "Example"}]
        )),
        FakeResponse({
            "id": 100,
            "name": "Example",
            "namevariations": [],
        }),

        # Dieselbe Person wird separat als Featured Artist geprüft
        FakeResponse({"results": [{"type": "release", "id": 901}]}),
        FakeResponse(release(
            901,
            [{"id": 300, "name": "Main Artist"}],
            [{"id": 200, "name": "Example", "role": "Featuring"}],
        )),
        FakeResponse({
            "id": 200,
            "name": "Example",
            "namevariations": [],
        }),
    ])

    main_result = resolver.resolve(
        "Example", "My Track", role="main"
    )
    featured_result = resolver.resolve(
        "Example", "My Track", role="featured"
    )

    assert main_result["status"] == "confirmed"
    assert main_result["discogs_artist_id"] == 100

    assert featured_result["status"] == "confirmed"
    assert featured_result["discogs_artist_id"] == 200

    assert len(session.calls) == 6
    assert resolver.store.get("Example", role="main")["discogs_artist_id"] == 100
    assert resolver.store.get("Example", role="featured")["discogs_artist_id"] == 200
