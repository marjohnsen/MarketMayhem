import threading
import time

import pytest
import requests

from marketmayhem.api import (
    APIError,
    HTTPWorker,
    Lobby,
    MarketAPI,
    Order,
    Quote,
    Scoreboard,
    Standing,
    normalize_server,
)

NOT_JSON = object()
HOST = Lobby("http://s", "game", "admin-secret")
PLAYER = Lobby("http://s", "game", "player-secret", "alice")


class Response:
    def __init__(self, body=None, status=200):
        self.body = {} if body is None else body
        self.status_code = status

    def json(self):
        if self.body is NOT_JSON:
            raise requests.exceptions.JSONDecodeError("Expecting value", "", 0)
        return self.body


class Session:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def post(self, url, *, json, timeout, allow_redirects):
        assert not allow_redirects
        self.calls.append((url, json))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def api(*replies):
    session = Session(*replies)
    return MarketAPI(session), session


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("127.0.0.1:5000", "http://127.0.0.1:5000"),
        ("  localhost  ", "http://localhost"),
        ("http://example.org/", "http://example.org"),
        ("https://example.org:8443", "https://example.org:8443"),
    ],
)
def test_server_addresses_are_normalized(value, expected):
    assert normalize_server(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "",
        "ftp://example.org",
        "http://user@example.org",
        "http://example.org/path",
        "http://example.org?x=1",
        "http://example.org#top",
        "http://exa mple.org",
        "http://example.org:0",
        "http://example.org:99999",
        "http://",
    ],
)
def test_bad_server_addresses_are_rejected(value):
    with pytest.raises(ValueError, match="Enter a server URL"):
        normalize_server(value)


def test_lobby_authenticates_with_the_credential_of_its_role():
    assert HOST.is_host
    assert HOST.auth() == {"game_key": "game", "admin_key": "admin-secret"}
    assert not PLAYER.is_host
    assert PLAYER.auth() == {"game_key": "game", "player_key": "player-secret"}
    assert "secret" not in repr(HOST)


def test_create_checks_the_admin_key_before_creating_the_game():
    market, session = api(Response(), Response({"game_key": "abc123"}))

    assert market.create("http://s", "admin-secret", 60, 1) == Lobby(
        "http://s", "abc123", "admin-secret"
    )
    assert session.calls == [
        ("http://s/check_admin_connection", {"admin_key": "admin-secret"}),
        ("http://s/create_game", {"admin_key": "admin-secret", "epochs": 60, "timestep": 1}),
    ]


def test_join_checks_the_game_before_joining():
    market, session = api(Response(), Response({"player_key": "p9"}))

    assert market.join("http://s", "game", "alice") == Lobby("http://s", "game", "p9", "alice")
    assert session.calls == [
        ("http://s/check_game_connection", {"game_key": "game"}),
        ("http://s/join_game", {"game_key": "game", "player_name": "alice"}),
    ]


def test_host_and_player_calls_use_their_own_credentials():
    market, session = api(Response(), Response(), Response({"status": "running"}))

    market.start(HOST)
    market.stop(HOST)
    market.status(PLAYER)

    assert session.calls == [
        ("http://s/start_game", HOST.auth()),
        ("http://s/stop_game", HOST.auth()),
        ("http://s/game_status", PLAYER.auth()),
    ]


@pytest.mark.parametrize(
    ("method", "body", "expected"),
    [
        ("status", {"status": "done"}, "done"),
        ("roster", {"players": ["alice", "bob"]}, ("alice", "bob")),
        ("quote", {"epoch": 3, "price": 101.5}, Quote(3, 101.5)),
        (
            "scoreboard",
            {
                "players": {"alice": {"score": 120.5}},
                "price": {"series": [100, 101.5], "volume": [0, 4]},
            },
            Scoreboard((100.0, 101.5), (Standing("alice", 120.5),), (0.0, 4.0)),
        ),
        (
            "scoreboard",
            {"players": {}, "price": {"series": [100]}},
            Scoreboard((100.0,), (), ()),
        ),
    ],
)
def test_replies_are_parsed(method, body, expected):
    market, _ = api(Response(body))

    assert getattr(market, method)(PLAYER) == expected


def test_trade_posts_the_signed_position_and_parses_the_order():
    market, session = api(Response({"epoch": 4, "leverage": -2}))

    assert market.trade(PLAYER, -2) == Order(4, -2)
    assert session.calls == [("http://s/trade", {**PLAYER.auth(), "position": -2})]


@pytest.mark.parametrize(
    ("method", "body"),
    [
        ("status", {"status": "paused"}),
        ("status", []),
        ("roster", {"players": ["alice", ""]}),
        ("roster", {"players": "alice"}),
        ("quote", {"epoch": -1, "price": 100}),
        ("quote", {"epoch": 1.5, "price": 100}),
        ("quote", {"epoch": True, "price": 100}),
        ("quote", {"epoch": 1, "price": -1}),
        ("quote", {"epoch": 1, "price": float("nan")}),
        ("scoreboard", {"players": {}, "price": {"series": [1, "x"]}}),
        ("scoreboard", {"players": {"a": {}}, "price": {"series": [1]}}),
        ("scoreboard", {"players": {}, "price": {"series": [1], "volume": [-1]}}),
    ],
)
def test_malformed_replies_are_certain_failures_for_reads(method, body):
    market, _ = api(Response(body))

    with pytest.raises(APIError, match="invalid response") as error:
        getattr(market, method)(PLAYER)
    assert not error.value.uncertain


@pytest.mark.parametrize(
    "call",
    [
        lambda market: market.trade(PLAYER, 1),
        lambda market: market.create("http://s", "k", 60, 1),
        lambda market: market.join("http://s", "game", "alice"),
    ],
)
def test_malformed_replies_to_mutations_are_uncertain(call):
    market, _ = api(
        Response(), Response({"epoch": -1, "leverage": "x", "game_key": "", "player_key": ""})
    )

    with pytest.raises(APIError, match="invalid response") as error:
        call(market)
    assert error.value.uncertain


@pytest.mark.parametrize(
    ("reply", "message", "uncertain"),
    [
        (Response({"error": "Invalid admin key."}, 403), "Invalid admin key.", False),
        (Response({"error": "Boom."}, 500), "Boom.", True),
        (Response(NOT_JSON, 502), "The server returned HTTP 502.", True),
        (Response({"error": ""}, 404), "The server returned HTTP 404.", False),
        (Response({"error": "Bad key admin-secret."}, 400), "Bad key [redacted].", False),
    ],
)
def test_http_errors_carry_the_server_message(reply, message, uncertain):
    market, _ = api(reply)

    with pytest.raises(APIError) as error:
        market.start(HOST)
    assert str(error.value) == message
    assert error.value.status == reply.status_code
    assert error.value.uncertain is uncertain


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (requests.Timeout(), "The server request timed out."),
        (requests.ConnectionError(), "Could not reach the server."),
    ],
)
def test_network_failures_are_uncertain_only_for_mutations(failure, message):
    market, _ = api(failure, failure)

    with pytest.raises(APIError, match=message) as read:
        market.status(HOST)
    with pytest.raises(APIError, match=message) as write:
        market.start(HOST)
    assert not read.value.uncertain
    assert write.value.uncertain


def drain_until(worker, done):
    deadline = time.monotonic() + 2
    while not done() and time.monotonic() < deadline:
        worker.drain()
        time.sleep(0.005)


def test_worker_hands_results_and_errors_back_on_drain():
    worker = HTTPWorker()
    results = []
    error = APIError("nope")

    def fail(_):
        raise error

    worker.submit(lambda _: 42, results.append, threading.Event())
    worker.submit(fail, results.append, threading.Event())
    drain_until(worker, lambda: len(results) == 2)
    worker.close()

    assert results == [42, error]


def test_worker_skips_cancelled_requests():
    worker = HTTPWorker()
    ran, results = [], []
    cancelled = threading.Event()
    cancelled.set()

    worker.submit(lambda _: ran.append(1), results.append, cancelled)
    worker.submit(lambda _: "live", results.append, threading.Event())
    drain_until(worker, lambda: results)
    worker.close()

    assert results == ["live"]
    assert not ran


def test_worker_runs_user_actions_before_queued_polls():
    worker = HTTPWorker()
    started, release = threading.Event(), threading.Event()
    order = []

    def blocker(_):
        started.set()
        release.wait(2)

    worker.submit(blocker, lambda _: None, threading.Event(), action=True)
    assert started.wait(2)
    worker.submit(lambda _: order.append("poll"), lambda _: None, threading.Event())
    worker.submit(lambda _: order.append("action"), lambda _: None, threading.Event(), action=True)
    release.set()
    deadline = time.monotonic() + 2
    while len(order) < 2 and time.monotonic() < deadline:
        time.sleep(0.005)
    worker.close()
    worker.thread.join(2)

    assert order == ["action", "poll"]
    assert not worker.thread.is_alive()
