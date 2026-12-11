import curses
import io
import sys
from unittest.mock import create_autospec

import pytest

import marketmayhem.app as app_module
from main import main
from marketmayhem.api import APIError, Lobby, MarketAPI, Order, Quote, Scoreboard, Standing
from marketmayhem.app import OPTIONS, Application, Overlay, Screen, visible_choices, whole_number
from marketmayhem.terminal import ESCAPE, Row

HOST = Lobby("http://s", "game", "admin")
PLAYER = Lobby("http://s", "game", "pkey", "alice")


class Worker:
    def __init__(self, api):
        self.api = api
        self.done = []
        self.closed = False

    def submit(self, request, complete, scope, *, action=False):
        if scope.is_set():
            return
        try:
            result = request(self.api)
        except APIError as error:
            result = error
        self.done.append(lambda: complete(result))

    def drain(self):
        done, self.done = self.done, []
        for complete in done:
            complete()

    def close(self):
        self.closed = True


class FakeTerminal:
    def __init__(self, *keys):
        self.keys = iter(keys)
        self.frames = []

    def size(self):
        return 24, 80

    def draw(self, view):
        self.frames.append(view)

    def read(self):
        return next(self.keys, None)


@pytest.fixture
def api():
    market = create_autospec(MarketAPI, instance=True)
    market.status.return_value = "waiting"
    market.roster.return_value = ()
    market.quote.return_value = Quote(0, 100.0)
    market.scoreboard.return_value = Scoreboard((100.0,), ())
    return market


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(app_module, "monotonic", lambda: now[0])
    return now


@pytest.fixture
def app(api, clock):
    return Application(Worker(api))


@pytest.fixture
def host(app):
    app.open_match(HOST)
    return app


@pytest.fixture
def player(app):
    app.open_match(PLAYER)
    return app


@pytest.fixture
def trader(player):
    player.match.status = "running"
    return player


def press(app, *keys):
    for key in keys:
        app.handle(key)


def poll(app, clock, seconds=2.0):
    clock[0] += seconds
    app.poll()
    app.worker.drain()


def lines(view):
    return [row.text for row in view.rows]


@pytest.mark.parametrize(
    ("value", "valid"),
    [("60", True), (" 600 ", True), ("59", False), ("601", False), ("6 0", False), ("６０", False)],
)
def test_whole_numbers_are_strict(value, valid):
    if valid:
        assert whole_number(value, 60, 600, "Epochs") == int(value)
    else:
        with pytest.raises(ValueError, match="Epochs must be a whole number from 60 to 600."):
            whole_number(value, 60, 600, "Epochs")


def test_choices_scroll_to_keep_the_selection_visible():
    rows = [Row(name) for name in "abcdef"]

    assert [row.text for row in visible_choices(rows, 1, 3)] == ["a", "b", "c"]
    assert [row.text for row in visible_choices(rows, 5, 3)] == ["d", "e", "f"]
    assert visible_choices(rows, 5, -2) == []


def test_menu_selection_wraps(app):
    press(app, "j")
    assert app.selected == 1
    press(app, "k", "k")
    assert app.selected == len(OPTIONS) - 1
    press(app, curses.KEY_DOWN)
    assert app.selected == 0


def test_menu_opens_forms_help_and_quits(app):
    press(app, "\n")
    assert app.screen is Screen.HOST_SETUP
    press(app, ESCAPE, "j", "\n")
    assert app.screen is Screen.JOIN_SETUP
    press(app, ESCAPE, "j", "j", "\n")
    assert app.help
    press(app, ESCAPE)
    assert not app.help
    press(app, "j", "\n")
    assert not app.running


def test_help_toggles_and_swallows_other_keys(app):
    press(app, curses.KEY_F1, "j")
    assert app.help
    assert app.selected == 0
    press(app, "?")
    assert not app.help
    press(app, "\n", "?")
    assert not app.help


def test_form_fields_are_edited_modally(app):
    press(app, "j", "\n")
    assert [field.label for field in app.fields] == ["Server URL", "Game key", "Alias"]

    press(app, "j", "x")
    assert app.fields[1].value == ""
    press(app, "i", "a", "b", "?")
    assert app.editing
    assert app.fields[1].value == "ab?"
    press(app, ESCAPE)
    assert not app.editing
    assert (app.screen, app.selected) == (Screen.JOIN_SETUP, 1)
    press(app, "\x15")
    assert app.fields[1].value == ""
    press(app, "a", "z", "\n")
    assert app.fields[1].value == "z"
    assert (app.selected, app.editing) == (2, False)


def test_form_navigation_wraps_through_the_submit_button(app):
    press(app, "\n", "k")
    assert app.selected == len(app.fields)
    press(app, "j")
    assert app.selected == 0
    press(app, curses.KEY_DOWN, "\t", curses.KEY_UP, curses.KEY_BTAB)
    assert app.selected == 0


def test_arrows_and_tab_move_on_while_editing(app):
    press(app, "\n", "i", "x", curses.KEY_DOWN)
    assert (app.selected, app.editing) == (1, False)
    assert app.fields[0].value.endswith("x")
    press(app, "i", "\t")
    assert app.selected == 2
    press(app, "i", curses.KEY_UP)
    assert app.selected == 1


def test_escape_leaves_a_form_only_when_not_editing(app):
    press(app, "\n", "i", ESCAPE)
    assert app.screen is Screen.HOST_SETUP
    press(app, ESCAPE)
    assert app.screen is Screen.MENU


@pytest.mark.parametrize(
    ("values", "notice"),
    [
        (
            ("ftp://x", "k", "60", "1"),
            "Enter a server URL such as http://127.0.0.1:5000 or host:port.",
        ),
        (("127.0.0.1:5000", "", "60", "1"), "Enter the server's admin key."),
        (("127.0.0.1:5000", "k", "59", "1"), "Epochs must be a whole number from 60 to 600."),
        (("127.0.0.1:5000", "k", "60", "11"), "Tick interval must be a whole number from 1 to 10."),
    ],
)
def test_host_form_rejects_bad_input(app, api, values, notice):
    press(app, "\n")
    for field, value in zip(app.fields, values, strict=True):
        field.value = value
    app.submit_form()

    assert app.notice == notice
    api.create.assert_not_called()


@pytest.mark.parametrize(
    ("game_key", "alias", "notice"),
    [
        ("", "alice", "Enter a game key."),
        ("game", "bad name", "Alias must contain 3 to 20 letters or digits."),
    ],
)
def test_join_form_rejects_bad_input(app, api, game_key, alias, notice):
    press(app, "j", "\n")
    app.fields[1].value, app.fields[2].value = game_key, alias
    app.submit_form()

    assert app.notice == notice
    api.join.assert_not_called()


def test_host_form_creates_a_game_and_opens_its_lobby(app, api):
    api.create.return_value = HOST
    press(app, "\n")
    app.fields[1].value = "admin"

    app.submit_form()
    assert app.notice == "Connecting to server..."
    app.worker.drain()

    api.create.assert_called_once_with("http://127.0.0.1:5000", "admin", 60, 1)
    assert app.screen is Screen.GAME
    assert app.match.lobby == HOST


def test_join_form_joins_with_a_trimmed_game_key(app, api):
    api.join.return_value = PLAYER
    press(app, "j", "\n")
    app.fields[1].value, app.fields[2].value = " game ", "alice"

    app.submit_form()
    app.worker.drain()

    api.join.assert_called_once_with("http://127.0.0.1:5000", "game", "alice")
    assert app.match.lobby == PLAYER


@pytest.mark.parametrize(
    ("error", "notice"),
    [
        (APIError("Invalid admin key.", status=403), "Invalid admin key."),
        (APIError("Timed out.", uncertain=True), "Outcome unknown: Timed out."),
    ],
)
def test_connection_failures_keep_the_form_and_explain(app, api, error, notice):
    api.create.side_effect = error
    press(app, "\n")
    app.fields[1].value = "admin"

    app.submit_form()
    app.worker.drain()

    assert app.screen is Screen.HOST_SETUP
    assert app.notice == notice
    assert "connect" not in app.pending


def test_lobby_polls_status_and_roster_at_a_steady_pace(host, api, clock):
    api.roster.return_value = ("alice",)

    host.poll()
    host.worker.drain()
    assert host.match.roster == ("alice",)
    host.poll()
    host.worker.drain()
    assert api.roster.call_count == 1

    poll(host, clock, 1.0)
    assert (api.status.call_count, api.roster.call_count) == (2, 2)


def test_host_starts_once_a_player_has_joined(host, api, clock):
    press(host, "\n")
    assert host.notice == "Start requires a waiting game with at least one player."
    api.roster.return_value = ("alice",)
    poll(host, clock)

    press(host, "\n")
    assert host.notice == "Starting game..."
    host.worker.drain()

    api.start.assert_called_once_with(HOST)
    assert host.match.status == "running"
    assert host.notice == "Game started."


def test_host_confirms_before_stopping(host, api):
    host.match.status = "running"
    press(host, "x")
    assert host.overlay is Overlay.STOP
    press(host, ESCAPE)
    assert host.overlay is None
    api.stop.assert_not_called()

    press(host, "x", "\n")
    host.worker.drain()

    api.stop.assert_called_once_with(HOST)
    assert host.match.status == "stopped"
    assert host.notice == "Game stopped."


def test_leaving_a_live_lobby_needs_confirmation(player):
    press(player, ESCAPE)
    assert player.overlay is Overlay.LEAVE
    press(player, ESCAPE)
    assert (player.screen, player.overlay) == (Screen.GAME, None)

    press(player, ESCAPE, "\n")
    assert player.screen is Screen.MENU
    assert player.match is None


def test_a_vanished_lobby_is_marked_expired(player, api, clock):
    api.status.side_effect = APIError("Game not found.", status=404)
    poll(player, clock)

    assert player.match.expired
    assert player.notice == "This lobby no longer exists. Press Esc to return to the menu."
    assert "Lobby expired." in lines(player.view(24, 80))
    press(player, ESCAPE)
    assert player.screen is Screen.MENU


def test_refresh_failures_are_shown_while_the_lobby_stays(player, api, clock):
    api.roster.side_effect = APIError("Could not reach the server.")
    poll(player, clock)

    view = player.view(24, 80)
    assert view.notice == "Could not refresh game: Could not reach the server."
    assert any("Updates delayed" in text for text in lines(view))
    api.roster.side_effect = None
    poll(player, clock)
    assert player.view(24, 80).notice == ""


def test_orders_use_the_chosen_size_and_report_the_outcome(trader, api):
    api.trade.return_value = Order(4, 2)
    press(trader, "b")
    assert trader.match.last_order == "Submitting buy 1..."
    trader.worker.drain()
    assert trader.match.leverage == 2
    assert trader.match.last_order == "Buy 1 accepted for tick 5."

    api.trade.return_value = Order(5, -1)
    press(trader, "s")
    trader.worker.drain()
    assert trader.match.last_order == "Sell 1 accepted for tick 6."
    assert [call.args for call in api.trade.call_args_list] == [(PLAYER, 1), (PLAYER, -1)]


def test_order_size_is_validated_then_applied(trader, api):
    api.trade.return_value = Order(0, 7)
    press(trader, "e")
    assert trader.overlay is Overlay.ORDER_SIZE
    press(trader, "2", "5", "\n")
    assert trader.notice == "Order size must be a whole number from 1 to 20."
    assert trader.overlay is Overlay.ORDER_SIZE
    press(trader, "\x15", "7", "\n")
    assert (trader.match.order_size, trader.overlay, trader.notice) == (7, None, "")

    press(trader, "b")
    api.trade.assert_called_once_with(PLAYER, 7)


def test_rejected_orders_are_reported(trader, api):
    api.trade.side_effect = APIError("Trade would exceed the leverage limit of 10.", status=409)
    press(trader, "b")
    trader.worker.drain()

    assert trader.match.last_order == "Buy 1 rejected."
    assert trader.notice == "Trade would exceed the leverage limit of 10."
    assert trader.match.leverage == 0


def test_orders_with_an_unknown_outcome_are_not_retried(trader, api):
    api.trade.side_effect = APIError("Timed out.", uncertain=True)
    press(trader, "b")
    trader.worker.drain()

    assert trader.match.leverage is None
    assert trader.match.last_order == "Buy 1: outcome unknown; not retried."
    assert trader.notice == "Outcome unknown: Timed out."
    assert "Accepted leverage: unknown  |  Order size: 1" in lines(trader.view(40, 100))


@pytest.mark.parametrize("status", ["waiting", "done"])
def test_orders_need_a_running_game(player, api, status):
    player.match.status = status
    press(player, "b", "s")

    api.trade.assert_not_called()


def test_hosts_do_not_trade(host, api):
    host.match.status = "running"
    press(host, "b", "s")

    api.trade.assert_not_called()


def test_player_follows_quotes_and_backfills_the_history(trader, api, clock):
    api.status.return_value = "running"
    api.quote.return_value = Quote(3, 101.0)
    api.scoreboard.return_value = Scoreboard((100.0, 100.4, 100.8, 101.0), (), (0.0, 1.0, 2.0, 3.0))

    poll(trader, clock)

    prices = trader.match.prices
    assert prices.epoch == 3
    assert prices.points == {0: 100.0, 1: 100.4, 2: 100.8, 3: 101.0}
    assert prices.volume[3] == 3.0


def test_host_follows_the_scoreboard_instead_of_quotes(host, api, clock):
    host.match.status = "running"
    api.status.return_value = "running"
    api.scoreboard.return_value = Scoreboard((100.0, 101.0), ())

    poll(host, clock)

    api.quote.assert_not_called()
    assert host.match.prices.epoch == 1


def test_standings_overlay_ranks_players_and_scrolls(trader, api, clock):
    api.status.return_value = "running"
    api.scoreboard.return_value = Scoreboard(
        (100.0,), (Standing("bob", 90.0), Standing("carol", 120.0), Standing("alice", 120.0))
    )
    press(trader, "\t")
    assert trader.overlay is Overlay.STANDINGS
    poll(trader, clock)

    view = trader.view(24, 80)
    assert lines(view)[0] == "[ LIVE STANDINGS ]"
    assert [text.split() for text in lines(view)[1:]] == [
        ["1.", "alice", "$120.00"],
        ["2.", "carol", "$120.00"],
        ["3.", "bob", "$90.00"],
    ]
    assert [row.style for row in view.rows[1:]] == [curses.A_REVERSE, 0, 0]
    press(trader, "j", "j", "j")
    assert lines(trader.view(24, 80))[1].split()[:2] == ["3.", "bob"]
    press(trader, "\t")
    assert trader.overlay is None


@pytest.mark.parametrize(
    ("status", "caption"), [("done", "Game completed."), ("stopped", "Game stopped.")]
)
def test_a_finished_game_opens_the_final_scores(trader, api, clock, status, caption):
    api.status.return_value = status
    api.scoreboard.return_value = Scoreboard((100.0, 110.0), (Standing("alice", 110.0),))

    poll(trader, clock, 0.0)
    assert lines(trader.view(24, 80))[:3] == ["[ FINAL SCORES ]", caption, "Waiting for scores..."]
    poll(trader, clock)

    assert trader.match.final_scores
    assert lines(trader.view(24, 80))[:2] == ["[ FINAL SCORES ]", caption]
    assert lines(trader.view(24, 80))[2].split() == ["1.", "alice", "$110.00"]
    press(trader, ESCAPE)
    assert trader.screen is Screen.MENU


def test_menu_view_marks_the_selection(app):
    press(app, "j")

    view = app.view(24, 80)

    texts = [text.strip() for text in lines(view)]
    assert "> Join Game" in texts
    assert "Host Game" in texts
    assert [row.style for row in view.rows if "Join Game" in row.text] == [
        curses.A_REVERSE | curses.A_BOLD
    ]
    assert view.footer == "Arrows / j k | Enter Select | F1 Help | q Quit"


def test_form_view_masks_secrets_and_shows_the_cursor_while_editing(app):
    def admin_row():
        return next(text.strip() for text in lines(app.view(40, 100)) if "Admin key" in text)

    press(app, "\n", "j")
    app.fields[1].value = "secret"

    assert admin_row() == "Admin key: ******"
    assert app.view(40, 100).footer == "Esc Back | F1 Help | j k Move | Enter / i Edit"

    press(app, "i")
    assert admin_row() == "Admin key: ******|"
    assert app.view(40, 100).footer == "Esc Done | Enter Next | Ctrl-U Clear"


def test_lobby_view_for_the_host(host):
    assert "Players: none yet" in lines(host.view(40, 100))
    assert "Waiting for at least one player  |  X Stop" in lines(host.view(40, 100))

    host.match.roster = ("alice", "bob")
    texts = lines(host.view(40, 100))

    assert "Status: waiting" in texts
    assert "Server: http://s" in texts
    assert "Game key: game" in texts
    assert "Enter Start  |  X Stop" in texts
    assert "Players: alice, bob" in texts


def test_market_view_shows_the_ticker_and_both_charts(trader):
    trader.match.prices.add_history(
        tuple(100.0 + n / 2 for n in range(40)), tuple(float(n) for n in range(40))
    )

    view = trader.view(40, 100)

    texts = lines(view)
    assert texts[0] == "[ MARKET MAYHEM / PLAYER ]"
    assert "Price: $119.50  |  Tick: 39  |  UP +$0.50" in texts
    assert "Accepted leverage: +0  |  Order size: 1" in texts
    assert "LATEST 30 TICKS" in texts
    assert any(text.startswith("30-TICK OHLCV") for text in texts)
    assert view.footer == "Esc Back | F1 Help | B Buy | S Sell | E Size | Tab Scores"


def test_market_view_for_the_host_has_no_order_lines(host):
    host.match.status = "running"

    view = host.view(40, 100)

    assert "Waiting for market price..." in lines(view)
    assert not any(text.startswith("Accepted leverage") for text in lines(view))
    assert view.footer == "Esc Back | F1 Help | X Stop | Tab Scores"


def test_run_draws_each_frame_and_closes_the_worker(app):
    terminal = FakeTerminal("j", "q")

    app.run(terminal)

    assert len(terminal.frames) == 2
    assert app.worker.closed


def test_main_needs_an_interactive_terminal(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO())

    assert main() == 1
    assert "needs an interactive terminal" in capsys.readouterr().err
