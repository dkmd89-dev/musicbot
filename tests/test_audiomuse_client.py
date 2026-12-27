# tests/test_audiomuse_client.py
# -*- coding: utf-8 -*-
"""AudioMuse-Adapter gegen einen lokalen Testserver, der wie AudioMuse 3.8.3 antwortet."""

from __future__ import annotations

import json
import logging
import threading
import traceback
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from services.clients import audiomuse_client as am

_PASSWORD = "streng-geheim-42"


def _row(item_id="a", distance=0.1, **extra):
    return {"item_id": item_id, "title": f"Titel {item_id}", "author": "Künstler", "album": "Album", "distance": distance,
            "mood_vector": "rock:0.9", "top_genre": "Rock", **extra}


class _Server:
    """`answers`: vorbereitete (Status, Inhalt) für die Suche, danach immer `default`."""

    def __init__(self):
        self.answers, self.default = deque(), (200, [_row()])
        self.login = (200, True)  # (Status, Cookie setzen?)
        self.calls, self.token = [], None
        self.need_login = True
        self.gate = None
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _reply(self, status, body, headers=()):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                for name, value in headers:
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.calls.append(("POST", self.path, body, dict(self.headers)))
                if self.path != "/auth":
                    if outer.need_login and (not outer.token or outer.token not in (self.headers["Cookie"] or "")):
                        self._reply(401, {"error": "Unauthorized"})
                        return
                    if outer.gate:
                        outer.gate.wait(5)
                    self._reply(*(outer.answers.popleft() if outer.answers else outer.default))
                    return
                status, cookie = outer.login
                headers = []
                if cookie:
                    outer.token = f"sitzung{len(outer.calls)}"
                    headers = [("Set-Cookie", f"audiomuse_jwt={outer.token}; Path=/; HttpOnly; SameSite=Strict")]
                self._reply(status, {"status": "ok"}, headers)

            def do_GET(self):
                parts = urlsplit(self.path)
                outer.calls.append(("GET", parts.path, parse_qs(parts.query), dict(self.headers)))
                if outer.gate:
                    outer.gate.wait(5)
                if outer.need_login and (not outer.token or outer.token not in (self.headers["Cookie"] or "")):
                    self._reply(401, {"error": "Unauthorized"})
                    return
                status, body = outer.answers.popleft() if outer.answers else outer.default
                self._reply(status, body, [("Location", "/login")] if status == 302 else [])

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def count(self, method):
        return sum(1 for c in self.calls if c[0] == method)


@pytest.fixture
def server():
    server = _Server()
    yield server
    server.http.shutdown()
    server.http.server_close()


class _Time:
    now = 1000.0

    def __init__(self):
        self.pauses = []


@pytest.fixture
def client(server):
    time = _Time()
    made = am.AudioMuseClient(server.url + "/", "musicbot", _PASSWORD, clock=lambda: time.now, sleep=time.pauses.append)
    made.time = time
    return made


def _reason(call):
    with pytest.raises(am.AudioMuseError) as caught:
        call()
    return caught.value.reason


# --- Abruf ------------------------------------------------------------------------------

def test_standard_is_sorted_and_radius_keeps_its_order(client, server):
    server.default = (200, [_row("c", 0.3), _row("a", 0.1), _row("b", 0.2)])
    assert [h.item_id for h in client.similar("x", 100)] == ["a", "b", "c"]
    assert [h.item_id for h in client.radius("x", 60)] == ["c", "a", "b"]
    assert client.radius("x", 60)[1] == am.SimilarHit("a", "Titel a", "Künstler", "Album", 0.1)


def test_every_switch_is_sent_and_ids_are_encoded(client, server):
    client.similar("a&n=1 ü", 100)
    client.radius("x", 9999)
    standard, radius = [c[2] for c in server.calls if c[0] == "GET"][-2:]
    assert standard == {"item_id": ["a&n=1 ü"], "n": ["100"], "radius_similarity": ["false"],
                        "eliminate_duplicates": ["false"], "mood_similarity": ["false"]}
    assert radius["radius_similarity"] == radius["eliminate_duplicates"] == ["true"] and radius["n"] == ["500"]
    with pytest.raises(ValueError):
        client.similar("", 10)


def test_duplicates_appear_once_and_unusable_rows_are_left_out():
    rows = [_row("a", 0.1), _row("a", 0.4), "text", None, {}, _row("", 0.1), _row("b", None), _row("c", -1), _row("d", True),
            _row("e", float("nan")), _row("f", float("inf")), _row("g", title=None), _row("h", author=""), _row("i", album=None), _row(7)]
    assert [(h.item_id, h.distance, h.album) for h in am.parse_hits(rows)] == [("a", 0.1, "Album"), ("i", 0.1, "")]
    assert am.parse_hits([]) == [] and len(am.parse_hits([_row(str(i)) for i in range(900)])) == am.MAX_HITS


@pytest.mark.parametrize("body", [b"", b"{", b"<html>", b"\xff\xfe", b"[" * 100_000, {"error": "x"}, "text", None, [{"item_id": "a"}],
                                  b'"' + b"x" * (2 * 1024 * 1024) + b'"'])
def test_broken_answers_are_reported(client, server, body):
    server.default = (200, body)
    assert _reason(lambda: client.similar("x", 10)) == "bad_response"


# --- Textsuche --------------------------------------------------------------------------

def _found(*pairs):
    return {"query": "x", "count": len(pairs), "results": [
        {"item_id": i, "title": f"Titel {i}", "author": "Künstler", "similarity": value} for i, value in pairs]}


def test_text_search_logs_in_and_turns_similarity_into_distance(client, server):
    server.default = (200, _found(("b", 0.25), ("a", 0.5), ("c", 1.0000001)))
    hits = client.matching_text(" sad song ", 9999)
    assert [(h.item_id, h.distance) for h in hits] == [("c", 0.0), ("a", 0.5), ("b", 0.75)]
    assert [(c[1], c[2]) for c in server.calls if c[1] != "/auth"] == [
        ("/api/clap/search", {"query": "sad song", "limit": 500})] * 2  # vor und nach der Anmeldung
    with pytest.raises(ValueError):
        client.matching_text("  ", 10)


def test_text_search_leaves_out_unusable_rows():
    rows = [{"item_id": "a", "title": "T", "author": "K", "similarity": v} for v in (None, True, "0.5", float("nan"))]
    good = {"item_id": "g", "title": "T", "author": "K", "similarity": 0.4}
    assert [h.item_id for h in am.parse_text_hits({"results": [*rows, None, good]})] == ["g"]
    assert am.parse_text_hits({"results": []}) == []
    for broken in ({"results": rows[:2]}, {"results": "x"}, {}, [], None):
        with pytest.raises(am.AudioMuseError):
            am.parse_text_hits(broken)


@pytest.mark.parametrize("status, reason", [
    (400, "search_off"), (404, "search_off"), (503, "search_off"), (403, "auth"), (500, "server_error"), (302, "bad_response")])
def test_text_search_status_codes(client, server, status, reason):
    server.need_login, server.default = False, (status, {"error": "x"})
    assert _reason(lambda: client.matching_text("sad", 10)) == reason


def test_text_search_may_take_longer_than_the_comparison(client, server, monkeypatch):
    monkeypatch.setattr(am, "READ_TIMEOUT", 0.05)
    server.need_login, server.default = False, (200, _found(("a", 0.5)))
    server.gate = threading.Event()
    threading.Timer(0.3, server.gate.set).start()
    assert len(client.matching_text("sad", 10)) == 1


# --- Störungen --------------------------------------------------------------------------

@pytest.mark.parametrize("status, reason, requests", [
    (400, "bad_response", 1), (403, "auth", 1), (404, "not_analyzed", 1), (302, "bad_response", 1),
    (500, "server_error", 1), (502, "server_error", 2), (503, "server_error", 2), (504, "server_error", 2),
])
def test_status_codes(client, server, status, reason, requests):
    server.need_login, server.default = False, (status, {"error": "x"})
    assert _reason(lambda: client.similar("x", 10)) == reason
    assert [c[1] for c in server.calls] == ["/api/similar_tracks"] * requests  # auch einer Weiterleitung nie gefolgt
    assert len(client.time.pauses) == requests - 1


def test_short_outage_is_bridged(client, server):
    server.need_login = False
    server.answers.append((503, {}))
    assert len(client.similar("x", 10)) == 1 and client.time.pauses == [0.3]


def test_unknown_track_is_its_own_error(client, server):
    server.default = (404, {"error": "x"})
    with pytest.raises(am.TrackNotAnalyzed):
        client.similar("x", 10)


def test_unreachable_server_is_tried_twice(client, server):
    server.http.shutdown()
    server.http.server_close()
    assert _reason(lambda: client.similar("x", 10)) == "unreachable" and len(client.time.pauses) == 1


def test_slow_answer_is_not_repeated(client, server, monkeypatch):
    monkeypatch.setattr(am, "READ_TIMEOUT", 0.1)
    server.gate = threading.Event()
    try:
        assert _reason(lambda: client.similar("x", 10)) == "timeout"
        assert server.count("GET") == 1 and client.time.pauses == []
    finally:
        server.gate.set()


# --- Anmeldung --------------------------------------------------------------------------

def test_login_happens_once_and_is_renewed_when_the_session_ends(client, server):
    client.similar("x", 10)
    client.radius("x", 10)
    assert server.count("POST") == 1
    login = next(c for c in server.calls if c[0] == "POST")
    assert login[1:3] == ("/auth", {"user": "musicbot", "password": _PASSWORD})
    assert login[3]["X-Requested-With"] == "XMLHttpRequest"
    server.token = "abgelaufen"
    assert client.similar("x", 10) and server.count("POST") == 2


def test_no_login_when_audiomuse_does_not_ask_for_it(client, server):
    server.need_login = False
    assert client.similar("x", 10) and server.count("POST") == 0


@pytest.mark.parametrize("login", [(401, False), (404, False), (302, False), (200, False)])  # 200: Anmeldeseite
def test_rejected_login_is_not_hammered(client, server, login):
    server.login = login
    assert _reason(lambda: client.similar("x", 10)) == "auth"
    assert _reason(lambda: client.similar("x", 10)) == "auth" and server.count("POST") == 1
    client.time.now += am.LOGIN_PAUSE
    server.login = (200, True)
    assert client.similar("x", 10) and server.count("POST") == 2


def test_outage_during_login_does_not_block_the_next_attempt(client, server):
    server.login = (500, False)
    assert _reason(lambda: client.similar("x", 10)) == "server_error"
    server.login = (200, True)
    assert client.similar("x", 10)


def test_parallel_requests_share_one_login(client, server):
    server.gate = threading.Event()
    results = []
    threads = [threading.Thread(target=lambda: results.append(client.similar("x", 10))) for _ in range(4)]
    for thread in threads:
        thread.start()
    while server.count("GET") < 4:
        threading.Event().wait(0.01)
    server.gate.set()
    for thread in threads:
        thread.join(5)
    assert len(results) == 4 and server.count("POST") == 1


# --- Einrichtung und Geheimnisse ----------------------------------------------------------

@pytest.mark.parametrize("url", ["", "127.0.0.1:8000", "ftp://127.0.0.1", "file:///etc/passwd", "http://", "http://a:b@127.0.0.1",
                                 "http://127.0.0.1/?x=1", "http://127.0.0.1:abc", "http://192.168.1.5:8000", "http://localhost.example.com"])
def test_unsafe_addresses_are_refused(url):
    assert _reason(lambda: am.AudioMuseClient(url, "u", "p")) == "config"


@pytest.mark.parametrize("url", ["http://127.0.0.1:8000", "http://localhost:8000/", "http://[::1]:8000", "https://musik.example.com/audiomuse"])
def test_safe_addresses_are_accepted(url):
    assert am.AudioMuseClient(url, "u", "p")


def test_without_complete_settings_there_is_no_client(monkeypatch):
    values = {"AUDIOMUSE_URL": "http://127.0.0.1:8000", "AUDIOMUSE_USER": "musicbot", "AUDIOMUSE_PASSWORD": _PASSWORD}
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    assert am.AudioMuseClient.from_config()
    for name, value in values.items():
        monkeypatch.setenv(name, "")
        assert am.AudioMuseClient.from_config() is None
        monkeypatch.setenv(name, value)


def test_environment_proxies_are_ignored(client, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("NO_PROXY", "")
    assert client.similar("x", 10)


@pytest.mark.parametrize("break_it", ["login", "status", "offline", "body"])
def test_no_secret_in_logs_errors_or_repr(client, server, caplog, capsys, break_it):
    caplog.set_level(logging.DEBUG)
    if break_it == "login":
        server.login = (401, False)
    elif break_it == "status":
        server.default = (500, {"error": _PASSWORD})
    elif break_it == "body":
        server.default = (200, {"error": _PASSWORD})
    else:
        server.http.shutdown()
        server.http.server_close()
    with pytest.raises(am.AudioMuseError) as caught:
        client.similar("x", 10)
    printed = capsys.readouterr()
    text = "".join(traceback.format_exception(caught.value)) + repr(client) + caplog.text + printed.out + printed.err
    assert _PASSWORD not in text and server.url not in str(caught.value) and "sitzung" not in text


# --- Prüfskript ---------------------------------------------------------------------------

def test_check_script_counts_what_comes_back():
    from scripts.audiomuse_check import check, report
    from services.music_intelligence.catalog import Catalog, Track

    tracks = [Track(id=i, title=f"Titel {i}", artist="Künstler", artists=("Künstler",)) for i in "abc"]

    class Fake:
        def similar(self, track_id, n):
            if track_id == "c":
                raise am.TrackNotAnalyzed()
            return [am.SimilarHit("b", "Titel b", "Künstler", "", 0.1), am.SimilarHit("alt", "Titel a", "Künstler", "", 0.2),
                    am.SimilarHit("fremd", "Unbekannt", "X", "", 0.3)]

        radius = similar

    result = check(Fake(), Catalog(tuple(tracks), {}), tracks)
    assert result["analysiert"] == 2 and [t.id for t in result["fehlend"]] == ["c"] and not result["fehler"]
    assert result["ids"] == {"gleiche ID": 1, "über Künstler und Titel": 1, "nicht im Katalog": 1}
    report(result, 3)

    class Broken:
        calls = 0

        def similar(self, track_id, n):
            Broken.calls += 1
            raise am.AudioMuseError("auth", "abgelehnt")

        radius = similar

    assert check(Broken(), Catalog(tuple(tracks), {}), tracks)["fehler"] == {"abgelehnt": 1} and Broken.calls == 1
