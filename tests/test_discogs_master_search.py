"""Master-Suche, Release-Level-Credits, Genre-Evidenz und Cooldown des Resolvers."""

from datetime import datetime, timedelta, timezone

from services.metadata.discogs_artist_id_resolver import DiscogsArtistIdResolver


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class BoomResponse:
    def raise_for_status(self):
        raise RuntimeError("Discogs nicht erreichbar")

    def json(self):
        return {}


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.headers = {}
        self.urls = []

    def get(self, url, *args, **kwargs):
        self.urls.append(url)
        return self.responses.pop(0)


def make_resolver(tmp_path, responses):
    session = FakeSession(responses)
    resolver = DiscogsArtistIdResolver(
        mapping_dir=tmp_path,
        consumer_key="key",
        consumer_secret="secret",
        session=session,
    )
    return resolver, session


def release_search(*ids):
    return FakeResponse({
        "results": [{"type": "release", "id": rid} for rid in ids],
        "pagination": {"pages": 1},
    })


def master_search(*ids):
    return FakeResponse({
        "results": [{"type": "master", "id": mid} for mid in ids],
        "pagination": {"pages": 1},
    })


def master(master_id, main_release):
    return FakeResponse({"id": master_id, "main_release": main_release})


def release_level_release(release_id, artist_id, name, genres=None, styles=None,
                          formats=None, title="My Track", release_artists=None):
    """Track ohne eigene artists: Discogs vererbt das Release-Credit."""
    return FakeResponse({
        "id": release_id,
        "title": "Release %s" % release_id,
        "artists": release_artists
        or [{"id": artist_id, "name": name}],
        "genres": genres or [],
        "styles": styles or [],
        "formats": formats or [],
        "tracklist": [{"title": title, "artists": []}],
    })


def profile(artist_id, name):
    return FakeResponse({"id": artist_id, "name": name, "namevariations": []})


def incomplete_release_search(resolver):
    """Zwei Treffer bei Grenze 1 -> Release-Suche gilt als unvollständig."""
    resolver.MAX_RELEASE_DETAILS = 1
    return release_search(900, 901)


def test_master_path_confirms_when_release_search_is_incomplete(tmp_path):
    resolver, session = make_resolver(tmp_path, [])
    session.responses = [
        incomplete_release_search(resolver),
        master_search(50),
        master(50, 700),
        release_level_release(700, 1234, "Example"),
        profile(1234, "Example"),
    ]

    result = resolver.resolve("Example", "My Track")

    assert result["status"] == "confirmed"
    assert result["discogs_artist_id"] == 1234
    assert result["evidence_type"] == "track_credit"
    assert result["evidence"]["release_id"] == 700
    # Die 25-Release-Detailabfragen der unvollständigen Suche entfallen.
    assert not any("/releases/900" in url or "/releases/901" in url
                   for url in session.urls)


def test_master_search_error_falls_back_to_search_incomplete(tmp_path):
    resolver, session = make_resolver(tmp_path, [])
    session.responses = [
        incomplete_release_search(resolver),
        BoomResponse(),
        release_level_release(900, 1234, "Example"),
    ]

    result = resolver.resolve("Example", "My Track")

    assert result["status"] == "unresolved"
    assert result["reason"] == "search_incomplete"
    assert result["candidates"][0]["id"] == 1234


def test_too_many_masters_stay_incomplete(tmp_path):
    resolver, session = make_resolver(tmp_path, [])
    resolver.MAX_MASTERS = 1
    session.responses = [
        incomplete_release_search(resolver),
        master_search(50, 51),
        release_level_release(900, 1234, "Example"),
    ]

    result = resolver.resolve("Example", "My Track")

    assert result["status"] == "unresolved"
    assert result["reason"] == "search_incomplete"


def test_twelve_masters_of_a_prolific_artist_are_still_resolved(tmp_path):
    """Live-Fund: Unheilig - 'Geboren um zu leben' hat 12 Master (Singles,
    Alben, Live-Alben, Best-Ofs); mit dem frueheren Limit 8 blieb die Suche
    dauerhaft unvollstaendig."""
    resolver, session = make_resolver(tmp_path, [])
    master_ids = list(range(50, 62))
    release_ids = list(range(700, 712))
    session.responses = (
        [incomplete_release_search(resolver), master_search(*master_ids)]
        + [master(m, r) for m, r in zip(master_ids, release_ids)]
        + [release_level_release(r, 1234, "Example") for r in release_ids]
        + [profile(1234, "Example")]
    )

    result = resolver.resolve("Example", "My Track")

    assert result["status"] == "confirmed"
    assert result["search_source"] == "master"
    assert result["genre_evidence"]["release_count"] == 12


def test_master_without_main_release_stays_incomplete(tmp_path):
    resolver, session = make_resolver(tmp_path, [])
    session.responses = [
        incomplete_release_search(resolver),
        master_search(50),
        FakeResponse({"id": 50}),
        release_level_release(900, 1234, "Example"),
    ]

    result = resolver.resolve("Example", "My Track")

    assert result["reason"] == "search_incomplete"
    assert result["discogs_artist_id"] is None


def test_master_path_with_different_artist_ids_is_ambiguous(tmp_path):
    resolver, session = make_resolver(tmp_path, [])
    session.responses = [
        incomplete_release_search(resolver),
        master_search(50, 51),
        master(50, 700),
        master(51, 701),
        release_level_release(700, 1234, "Example"),
        release_level_release(701, 5678, "Example"),
    ]

    result = resolver.resolve("Example", "My Track")

    assert result["status"] == "ambiguous"
    assert result["discogs_artist_id"] is None


def test_complete_release_search_does_not_use_master_search(tmp_path):
    resolver, session = make_resolver(tmp_path, [
        release_search(900),
        release_level_release(900, 1234, "Example"),
        profile(1234, "Example"),
    ])

    result = resolver.resolve("Example", "My Track")

    assert result["status"] == "confirmed"
    assert not any(url.endswith("/database/search") and "master" in url
                   for url in session.urls)
    assert len(session.urls) == 3


def test_release_level_credit_applies_only_to_main_role(tmp_path):
    resolver, _ = make_resolver(tmp_path, [
        release_search(900),
        release_level_release(900, 1234, "Example"),
    ])

    result = resolver.resolve("Example", "My Track", role="featured")

    assert result["status"] == "unresolved"
    assert result["reason"] == "no_matching_track_credit"


def test_release_level_featuring_join_is_not_a_main_credit(tmp_path):
    resolver, _ = make_resolver(tmp_path, [
        release_search(900),
        release_level_release(
            900, 0, "",
            release_artists=[
                {"id": 100, "name": "Main Artist", "join": "feat."},
                {"id": 200, "name": "Guest"},
            ],
        ),
    ])

    result = resolver.resolve("Guest", "My Track", role="main")

    assert result["reason"] == "no_matching_track_credit"


def test_genre_evidence_is_stored_for_main_without_compilations(tmp_path):
    resolver, _ = make_resolver(tmp_path, [
        release_search(900, 901, 902),
        release_level_release(
            900, 1234, "Example", genres=["Hip Hop"], styles=["Pop Rap"]
        ),
        release_level_release(
            901, 1234, "Example", genres=["Hip Hop", "Pop"]
        ),
        release_level_release(
            902, 1234, "Example", genres=["Electronic"],
            formats=[{"name": "CD", "descriptions": ["Compilation"]}],
        ),
        profile(1234, "Example"),
    ])

    result = resolver.resolve("Example", "My Track")

    evidence = result["genre_evidence"]
    assert evidence["genres"] == {"Hip Hop": 2, "Pop": 1}
    assert evidence["styles"] == {"Pop Rap": 1}
    assert evidence["release_count"] == 2
    assert evidence["excluded_compilations"] == 1
    assert "Electronic" not in evidence["genres"]


def test_various_artists_release_is_excluded_from_genre_evidence(tmp_path):
    resolver, _ = make_resolver(tmp_path, [
        release_search(900, 901),
        release_level_release(900, 1234, "Example", genres=["Pop"]),
        FakeResponse({
            "id": 901,
            "title": "Hits",
            "artists": [{"id": 194, "name": "Various"}],
            "genres": ["Rock"],
            "tracklist": [{
                "title": "My Track",
                "artists": [{"id": 1234, "name": "Example"}],
            }],
        }),
        profile(1234, "Example"),
    ])

    result = resolver.resolve("Example", "My Track")

    assert result["status"] == "confirmed"
    assert result["genre_evidence"]["genres"] == {"Pop": 1}
    assert result["genre_evidence"]["excluded_compilations"] == 1


def test_featured_artist_gets_no_genre_evidence(tmp_path):
    resolver, _ = make_resolver(tmp_path, [
        release_search(900),
        FakeResponse({
            "id": 900,
            "title": "Release",
            "genres": ["Hip Hop"],
            "tracklist": [{
                "title": "My Track",
                "artists": [{"id": 100, "name": "Main", "join": "feat."},
                            {"id": 200, "name": "Guest"}],
            }],
        }),
        profile(200, "Guest"),
    ])

    result = resolver.resolve("Guest", "My Track", role="featured")

    assert result["status"] == "confirmed"
    assert "genre_evidence" not in result


def recent(hours):
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()


def seed_unresolved(tmp_path, reason, track="My Track", hours=1):
    resolver, _ = make_resolver(tmp_path, [])
    resolver.store.upsert("Example", {
        "artist_name": "Example",
        "status": "unresolved",
        "discogs_artist_id": None,
        "candidates": [],
        "reason": reason,
        "track_title": track,
        "last_checked": recent(hours),
    }, role="main")


def test_recent_search_incomplete_for_same_track_is_not_repeated(tmp_path):
    seed_unresolved(tmp_path, "search_incomplete")
    resolver, session = make_resolver(tmp_path, [])

    result = resolver.resolve("Example", "my  track")

    assert result["reason"] == "search_incomplete"
    assert session.urls == []


def test_cooldown_does_not_apply_to_other_track(tmp_path):
    seed_unresolved(tmp_path, "search_incomplete")
    resolver, session = make_resolver(tmp_path, [
        release_search(900),
        release_level_release(900, 1234, "Example", title="Other Track"),
        profile(1234, "Example"),
    ])

    result = resolver.resolve("Example", "Other Track")

    assert result["status"] == "confirmed"
    assert session.urls


def test_expired_cooldown_searches_again(tmp_path):
    seed_unresolved(tmp_path, "no_matching_track_credit", hours=48)
    resolver, session = make_resolver(tmp_path, [release_search()])

    resolver.resolve("Example", "My Track")

    assert session.urls


def test_cooldown_does_not_apply_to_api_errors(tmp_path):
    seed_unresolved(tmp_path, "api_error")
    resolver, session = make_resolver(tmp_path, [release_search()])

    resolver.resolve("Example", "My Track")

    assert session.urls
