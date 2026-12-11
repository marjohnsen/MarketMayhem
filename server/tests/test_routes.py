import pytest


def test_create_game_registers_the_game(app, call, admin_key):
    key = call("create_game", admin_key=admin_key, epochs=60, timestep=1)["game_key"]

    assert key in app.extensions["games"]


@pytest.mark.parametrize(
    ("override", "status", "message"),
    [
        ({"admin_key": "wrong"}, 403, "Invalid admin key."),
        ({"admin_key": None}, 400, "Missing field: admin_key."),
        ({"epochs": 59}, 400, "Epochs must be between 60 and 600."),
        ({"epochs": 601}, 400, "Epochs must be between 60 and 600."),
        ({"epochs": "60"}, 400, "epochs must be an integer."),
        ({"timestep": 0}, 400, "Timestep must be between 1 and 10."),
        ({"timestep": 11}, 400, "Timestep must be between 1 and 10."),
    ],
)
def test_create_game_rejects_bad_requests(call, admin_key, override, status, message):
    payload = {"admin_key": admin_key, "epochs": 60, "timestep": 1} | override

    assert call("create_game", status=status, **payload) == {"error": message}


def test_bodies_must_be_json_objects(app):
    response = app.test_client().post("/check_admin_connection", data="not json")

    assert response.status_code == 400
    assert response.get_json() == {"error": "Request body must be a JSON object."}


def test_multiprocess_servers_are_refused(app, admin_key):
    response = app.test_client().post(
        "/check_admin_connection",
        json={"admin_key": admin_key},
        environ_overrides={"wsgi.multiprocess": True},
    )

    assert response.status_code == 503


def test_connection_checks(call, lobby, admin_key):
    call("check_admin_connection", admin_key=admin_key)
    call("check_admin_connection", status=403, admin_key="wrong")
    call("check_game_connection", game_key=lobby.key)
    call("check_game_connection", status=404, game_key="nope")


@pytest.mark.parametrize(
    ("alias", "status"),
    [("alice", 409), ("ab", 400), ("a" * 21, 400), ("bad name", 400), ("émile", 400)],
)
def test_join_game_validates_the_alias(call, lobby, alias, status):
    call("join_game", status=status, game_key=lobby.key, player_name=alias)


def test_joining_closes_once_the_game_starts(call, running):
    call("join_game", status=409, game_key=running.key, player_name="carol")
    call("join_game", status=404, game_key="nope", player_name="carol")


def test_start_needs_a_player(call, admin_key):
    key = call("create_game", admin_key=admin_key, epochs=60, timestep=1)["game_key"]

    call("start_game", status=409, admin_key=admin_key, game_key=key)


def test_start_needs_the_admin_key_and_happens_once(call, lobby, admin_key):
    call("start_game", status=403, admin_key="wrong", game_key=lobby.key)
    call("start_game", admin_key=admin_key, game_key=lobby.key)
    call("start_game", status=409, admin_key=admin_key, game_key=lobby.key)

    assert lobby.engine.status == "running"


def test_stop_ends_the_game_and_trading(call, running, admin_key):
    call("stop_game", status=403, admin_key="wrong", game_key=running.key)
    call("stop_game", admin_key=admin_key, game_key=running.key)

    assert call("game_status", game_key=running.key, admin_key=admin_key) == {"status": "stopped"}
    call("trade", status=409, game_key=running.key, player_key=running.players["alice"], position=1)


def test_status_and_roster_need_a_credential(call, lobby, admin_key):
    alice = lobby.players["alice"]

    assert call("game_status", game_key=lobby.key, player_key=alice) == {"status": "waiting"}
    assert call("game_status", game_key=lobby.key, admin_key=admin_key) == {"status": "waiting"}
    roster = call("list_players", game_key=lobby.key, player_key=alice)
    assert sorted(roster["players"]) == ["alice", "bob"]
    call("game_status", status=400, game_key=lobby.key)
    call("game_status", status=403, game_key=lobby.key, player_key="nope")
    call("list_players", status=403, game_key=lobby.key, admin_key="wrong")


def test_latest_price_follows_the_market(call, running):
    alice = running.players["alice"]

    reply = call("get_latest_price", game_key=running.key, player_key=alice)
    assert reply == {"epoch": 0, "price": 100.0}
    running.engine.exchange.update_market()
    assert call("get_latest_price", game_key=running.key, player_key=alice)["epoch"] == 1
    call("get_latest_price", status=403, game_key=running.key, player_key="nope")


def test_trade_reports_the_tick_and_leverage(call, running):
    order = {"game_key": running.key, "player_key": running.players["alice"]}

    assert call("trade", position=3, **order) == {"epoch": 0, "leverage": 3}
    call("trade", status=409, position=8, **order)
    call("trade", status=400, position="1", **order)
    call("trade", status=403, position=1, game_key=running.key, player_key="nope")


def test_trading_is_closed_until_the_game_starts(call, lobby):
    call("trade", status=409, game_key=lobby.key, player_key=lobby.players["alice"], position=1)


def test_scoreboard_before_the_start_only_has_the_opening_price(call, lobby):
    board = call("get_scoreboard", game_key=lobby.key)

    assert board["players"] == {}
    assert board["price"] == {"series": [100.0], "volume": [0.0], "start_price": 100.0}


def test_scoreboard_reports_prices_volume_and_standings(call, running):
    alice, bob = running.players["alice"], running.players["bob"]
    for key, position in ((alice, 3), (alice, -2), (bob, 2)):
        call("trade", game_key=running.key, player_key=key, position=position)
    running.engine.exchange.update_market()
    running.engine.exchange.update_market()

    board = call("get_scoreboard", game_key=running.key)

    assert len(board["price"]["series"]) == 3
    assert board["price"]["series"][0] == 100.0
    assert board["price"]["volume"] == [0, 7, 0]
    assert set(board["players"]) == {"alice", "bob"}
    assert board["players"]["alice"]["positions"] == [0, 1, 1]
    assert board["players"]["bob"]["positions"] == [0, 2, 2]
    for row in board["players"].values():
        assert set(row) == {"positions", "portfolio", "score", "name"}
        assert row["score"] == row["portfolio"][-1]
