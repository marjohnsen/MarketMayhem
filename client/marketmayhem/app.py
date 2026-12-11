import curses
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum, auto
from textwrap import wrap
from threading import Event
from time import monotonic
from typing import Literal

from .api import (
    DEFAULT_SERVER,
    APIError,
    GameStatus,
    HTTPWorker,
    Lobby,
    MarketAPI,
    Order,
    Quote,
    Scoreboard,
    normalize_server,
)
from .chart import PriceHistory, format_price, market_charts
from .terminal import DOWN, ENTER, ESCAPE, UP, Input, Key, Row, Terminal, View, art_rows

OPTIONS = ("Host Game", "Join Game", "Controls", "Quit")
POLL_INTERVAL = 0.75
HISTORY_INTERVAL = 1.5


class Screen(Enum):
    MENU = auto()
    HOST_SETUP = auto()
    JOIN_SETUP = auto()
    GAME = auto()


class Overlay(Enum):
    STOP = auto()
    LEAVE = auto()
    ORDER_SIZE = auto()
    STANDINGS = auto()


@dataclass
class Match:
    lobby: Lobby
    status: GameStatus = "waiting"
    roster: tuple[str, ...] = ()
    expired: bool = False
    prices: PriceHistory = field(default_factory=PriceHistory)
    board: Scoreboard | None = None
    final_scores: bool = False
    leverage: int | None = 0
    order_size: int = 1
    last_order: str = "No orders submitted."

    @property
    def finished(self) -> bool:
        return self.status in ("done", "stopped")


def whole_number(value: str, minimum: int, maximum: int, label: str) -> int:
    value = value.strip()
    if (
        not value.isascii()
        or not value.isdecimal()
        or len(value) > len(str(maximum))
        or not minimum <= int(value) <= maximum
    ):
        raise ValueError(f"{label} must be a whole number from {minimum} to {maximum}.")
    return int(value)


def visible_choices(rows: list[Row], selected: int, capacity: int) -> list[Row]:
    capacity = max(0, capacity)
    start = max(0, selected - capacity + 1)
    return rows[start : start + capacity]


class Application:
    def __init__(self, worker: HTTPWorker) -> None:
        self.worker = worker
        self.screen = Screen.MENU
        self.match: Match | None = None
        self.overlay: Overlay | None = None
        self.help = False
        self.running = True
        self.selected = 0
        self.editing = False
        self.fields: list[Input] = []
        self.amount = Input("Units")
        self.score_offset = 0
        self.notice = ""
        self.scope = Event()
        self.pending: set[str] = set()
        self.next_poll: dict[str, float] = {}
        self.poll_errors: dict[str, str] = {}

    def cancel_requests(self) -> None:
        self.scope.set()
        self.scope = Event()
        self.pending.clear()
        self.next_poll.clear()
        self.poll_errors.clear()

    def close(self) -> None:
        self.scope.set()
        self.worker.close()

    def open(self, screen: Screen) -> None:
        self.cancel_requests()
        self.screen = screen
        self.match = None
        self.overlay = None
        self.help = False
        self.editing = False
        self.selected = 0
        self.score_offset = 0
        self.amount = Input("Units")
        self.notice = ""
        if screen is Screen.HOST_SETUP:
            self.fields = [
                Input("Server URL", DEFAULT_SERVER),
                Input("Admin key", masked=True),
                Input("Epochs", "60"),
                Input("Tick interval (seconds)", "1"),
            ]
        elif screen is Screen.JOIN_SETUP:
            self.fields = [
                Input("Server URL", DEFAULT_SERVER),
                Input("Game key"),
                Input("Alias"),
            ]
        else:
            self.fields = []

    def open_match(self, lobby: Lobby) -> None:
        self.open(Screen.GAME)
        self.match = Match(lobby)

    def send[T](
        self,
        key: str,
        request: Callable[[MarketAPI], T],
        success: Callable[[T], None],
        *,
        action: bool = False,
        failure: Callable[[APIError], None] | None = None,
    ) -> bool:
        if key in self.pending:
            return False
        self.pending.add(key)
        scope = self.scope

        def finish(result: T | APIError) -> None:
            if scope.is_set():
                return
            self.pending.remove(key)
            if not isinstance(result, APIError):
                self.poll_errors.pop(key, None)
                success(result)
            elif self.match is not None and result.status == 404:
                self.match.expired = True
                self.overlay = None
                self.cancel_requests()
                self.notice = (
                    "This lobby no longer exists. Press Esc to return to the menu."
                )
            elif action:
                prefix = "Outcome unknown: " if result.uncertain else ""
                self.notice = f"{prefix}{result}"
                if failure is not None:
                    failure(result)
            else:
                self.poll_errors[key] = str(result)

        self.worker.submit(request, finish, scope, action=action)
        return True

    def watch[T](
        self,
        key: str,
        request: Callable[[MarketAPI], T],
        success: Callable[[T], None],
        *,
        interval: float = POLL_INTERVAL,
    ) -> None:
        now = monotonic()
        if now >= self.next_poll.get(key, 0) and self.send(key, request, success):
            self.next_poll[key] = now + interval

    def set_status(self, game: Match, status: GameStatus) -> None:
        if game.status != status:
            game.status = status
            self.poll_errors.pop("roster", None)
            if game.finished:
                self.overlay = None
                self.score_offset = 0
                self.poll_errors.pop("price", None)
                self.next_poll.pop("scoreboard", None)

    def poll(self) -> None:
        game = self.match
        if game is None or game.expired:
            return
        if not game.finished:
            self.watch(
                "status",
                lambda api: api.status(game.lobby),
                lambda status: self.set_status(game, status),
            )
        if game.status == "waiting":
            self.watch(
                "roster",
                lambda api: api.roster(game.lobby),
                lambda roster: self.set_roster(game, roster),
            )
            return
        if game.status == "running" and not game.lobby.is_host:
            self.watch(
                "price",
                lambda api: api.quote(game.lobby),
                lambda quote: self.set_quote(game, quote),
            )
        if (game.finished and not game.final_scores) or (
            not game.finished
            and (
                game.lobby.is_host
                or self.overlay is Overlay.STANDINGS
                or game.prices.incomplete
            )
        ):
            final = game.finished
            self.watch(
                "scoreboard",
                lambda api: api.scoreboard(game.lobby),
                lambda board: self.set_scoreboard(game, board, final),
                interval=HISTORY_INTERVAL,
            )

    @staticmethod
    def set_roster(game: Match, roster: tuple[str, ...]) -> None:
        game.roster = roster

    def set_quote(self, game: Match, quote: Quote) -> None:
        previous = game.prices.epoch
        game.prices.add_quote(quote)
        if quote.epoch > previous + 1:
            self.next_poll.pop("scoreboard", None)

    @staticmethod
    def set_scoreboard(game: Match, board: Scoreboard, final: bool) -> None:
        game.board = board
        game.prices.add_history(board.prices, board.volume)
        game.final_scores = final

    def submit_form(self) -> None:
        try:
            server = normalize_server(self.fields[0].value)
            if self.screen is Screen.HOST_SETUP:
                admin_key, epochs, timestep = (field.value for field in self.fields[1:])
                if not admin_key:
                    raise ValueError("Enter the server's admin key.")
                epoch_count = whole_number(epochs, 60, 600, "Epochs")
                tick_interval = whole_number(timestep, 1, 10, "Tick interval")
                submitted = self.send(
                    "connect",
                    lambda api: api.create(
                        server, admin_key, epoch_count, tick_interval
                    ),
                    self.open_match,
                    action=True,
                )
            else:
                game_key, alias = (field.value.strip() for field in self.fields[1:])
                if not game_key:
                    raise ValueError("Enter a game key.")
                if not re.fullmatch(r"[a-zA-Z0-9]{3,20}", alias):
                    raise ValueError("Alias must contain 3 to 20 letters or digits.")
                submitted = self.send(
                    "connect",
                    lambda api: api.join(server, game_key, alias),
                    self.open_match,
                    action=True,
                )
        except ValueError as error:
            self.notice = str(error)
            return
        if submitted:
            self.notice = "Connecting to server..."

    def host_action(self, game: Match, command: Literal["start", "stop"]) -> None:
        if "host-action" in self.pending:
            self.notice = "A host action is already in progress."
            return
        if command == "start" and (game.status != "waiting" or not game.roster):
            self.notice = "Start requires a waiting game with at least one player."
            return
        if command == "stop" and (game.finished or game.expired):
            self.notice = "There is no active game to stop."
            return

        def accepted(_: None) -> None:
            self.set_status(game, "running" if command == "start" else "stopped")
            self.notice = "Game started." if command == "start" else "Game stopped."
            self.next_poll.pop("status", None)

        def failed(_: APIError) -> None:
            self.next_poll.pop("status", None)

        def request(api: MarketAPI) -> None:
            if command == "start":
                api.start(game.lobby)
            else:
                api.stop(game.lobby)

        if self.send("host-action", request, accepted, action=True, failure=failed):
            self.notice = (
                "Starting game..." if command == "start" else "Stopping game..."
            )

    def trade(self, game: Match, position: int) -> None:
        side = "Buy" if position > 0 else "Sell"
        order_name = f"{side} {abs(position)}"

        def accepted(order: Order) -> None:
            game.leverage = order.leverage
            game.last_order = f"{order_name} accepted for tick {order.epoch + 1}."
            self.notice = ""

        def failed(error: APIError) -> None:
            if error.uncertain:
                game.leverage = None
                game.last_order = f"{order_name}: outcome unknown; not retried."
            else:
                game.last_order = f"{order_name} rejected."

        if self.send(
            "trade",
            lambda api: api.trade(game.lobby, position),
            accepted,
            action=True,
            failure=failed,
        ):
            game.last_order = f"Submitting {order_name.lower()}..."
            self.notice = ""
        else:
            self.notice = "An order is already being submitted."

    def handle(self, key: Key) -> None:
        if key == curses.KEY_F1 or (
            key == "?" and self.screen in (Screen.MENU, Screen.GAME)
        ):
            self.help = not self.help
            return
        if self.help:
            if key == ESCAPE or key in ENTER:
                self.help = False
            return
        if self.overlay is not None:
            self.handle_overlay(key)
        elif key == ESCAPE and self.editing:
            self.editing = False
        elif key == ESCAPE:
            if self.match is not None and not (
                self.match.finished or self.match.expired
            ):
                self.overlay = Overlay.LEAVE
            elif self.screen is not Screen.MENU:
                self.open(Screen.MENU)
        elif self.screen is Screen.MENU:
            self.handle_menu(key)
        elif self.screen in (Screen.HOST_SETUP, Screen.JOIN_SETUP):
            self.handle_form(key)
        elif self.match is not None:
            self.handle_game(self.match, key)

    def handle_menu(self, key: Key) -> None:
        if key in UP:
            self.selected = (self.selected - 1) % len(OPTIONS)
        elif key in DOWN:
            self.selected = (self.selected + 1) % len(OPTIONS)
        elif key in ENTER:
            if self.selected == 0:
                self.open(Screen.HOST_SETUP)
            elif self.selected == 1:
                self.open(Screen.JOIN_SETUP)
            elif self.selected == 2:
                self.help = True
            else:
                self.running = False
        elif key in ("q", "Q"):
            self.running = False

    def handle_form(self, key: Key) -> None:
        if "connect" in self.pending:
            return
        steps = len(self.fields) + 1
        on_field = self.selected < len(self.fields)
        if self.editing:
            if key in ENTER or key in (curses.KEY_DOWN, "\t"):
                self.editing = False
                self.selected = (self.selected + 1) % steps
            elif key in (curses.KEY_UP, curses.KEY_BTAB):
                self.editing = False
                self.selected = (self.selected - 1) % steps
            else:
                self.fields[self.selected].edit(key)
        elif key in UP or key == curses.KEY_BTAB:
            self.selected = (self.selected - 1) % steps
        elif key in DOWN or key == "\t":
            self.selected = (self.selected + 1) % steps
        elif on_field and (key in ENTER or key in ("i", "a")):
            self.editing = True
            self.fields[self.selected].cursor = len(self.fields[self.selected].value)
        elif on_field and key == "\x15":
            self.fields[self.selected].edit(key)
        elif key in ENTER:
            self.submit_form()

    def handle_game(self, game: Match, key: Key) -> None:
        if game.expired:
            return
        if game.finished:
            self.scroll_scores(game, key)
        elif key == "\t" and game.status == "running":
            self.overlay = Overlay.STANDINGS
            self.score_offset = 0
            self.next_poll.pop("scoreboard", None)
        elif game.lobby.is_host:
            if key in ENTER and game.status == "waiting":
                self.host_action(game, "start")
            elif key in ("x", "X") and "host-action" not in self.pending:
                self.overlay = Overlay.STOP
        elif game.status == "running":
            if key in ("b", "B"):
                self.trade(game, game.order_size)
            elif key in ("s", "S"):
                self.trade(game, -game.order_size)
            elif key in ("e", "E"):
                self.amount = Input("Units")
                self.overlay = Overlay.ORDER_SIZE
                self.notice = ""

    def scroll_scores(self, game: Match, key: Key) -> None:
        if game.board is None or not game.board.players:
            return
        if key in UP:
            self.score_offset = max(0, self.score_offset - 1)
        elif key in DOWN:
            self.score_offset = min(len(game.board.players) - 1, self.score_offset + 1)

    def edit_amount(self, game: Match, key: Key) -> None:
        if key in ENTER:
            try:
                game.order_size = whole_number(self.amount.value, 1, 20, "Order size")
            except ValueError as error:
                self.notice = str(error)
            else:
                self.overlay = None
                self.notice = ""
        else:
            self.amount.edit(key)

    def handle_overlay(self, key: Key) -> None:
        if key == ESCAPE:
            if self.overlay is Overlay.ORDER_SIZE:
                self.notice = ""
            self.overlay = None
        elif self.overlay is Overlay.STANDINGS and self.match is not None:
            if key == "\t":
                self.overlay = None
            else:
                self.scroll_scores(self.match, key)
        elif self.overlay is Overlay.ORDER_SIZE and self.match is not None:
            self.edit_amount(self.match, key)
        elif key in ENTER:
            overlay = self.overlay
            self.overlay = None
            if overlay is Overlay.LEAVE:
                self.open(Screen.MENU)
            elif overlay is Overlay.STOP and self.match is not None:
                self.host_action(self.match, "stop")

    def game_view(self, game: Match, height: int, width: int) -> View:
        lobby = game.lobby
        title = Row(
            f"[ MARKET MAYHEM / {'HOST' if lobby.is_host else 'PLAYER'} ]",
            curses.A_BOLD,
            centered=True,
        )
        if game.expired:
            return View(
                (title, Row("Lobby expired.")), self.notice, "Esc Main menu | F1 Help"
            )
        status = f"Status: {game.status}"
        if lobby.alias is not None:
            status += f"  |  Alias: {lobby.alias}"
        if self.poll_errors:
            status += "  |  Updates delayed"
        if game.finished or self.overlay is Overlay.STANDINGS:
            return self.score_view(game, height, width)
        if game.status == "running":
            return self.market_view(game, [title, Row(status)], height, width)
        rows = [
            title,
            *art_rows("lobby", width, min(6, height - 9)),
            Row(status),
            Row(f"Server: {lobby.server}"),
            Row(f"Game key: {lobby.key}"),
        ]
        if lobby.is_host:
            ready = "Enter Start" if game.roster else "Waiting for at least one player"
            rows.append(Row(f"{ready}  |  X Stop"))
        else:
            rows.append(Row("Waiting for the host to start."))
        roster = "Players: " + (", ".join(game.roster) or "none yet")
        rows.extend(
            Row(line)
            for line in wrap(roster, width=max(1, width - 1), break_long_words=False)
        )
        return View(tuple(rows), self.notice, "Esc Back | F1 Help")

    def market_view(
        self, game: Match, rows: list[Row], height: int, width: int
    ) -> View:
        if (quote := game.prices.latest) is None:
            rows.append(Row("Waiting for market price..."))
        else:
            ticker = f"Price: {format_price(quote.price)}  |  Tick: {quote.epoch}"
            if (previous := game.prices.points.get(quote.epoch - 1)) is not None:
                change = quote.price - previous
                direction = "UP +" if change > 0 else "DN -" if change < 0 else "FLAT "
                ticker += f"  |  {direction}{format_price(abs(change))}"
            rows.append(Row(ticker, curses.A_BOLD))
        if game.lobby.is_host:
            keys = "X Stop"
        else:
            leverage = "unknown" if game.leverage is None else f"{game.leverage:+d}"
            rows.append(
                Row(f"Accepted leverage: {leverage}  |  Order size: {game.order_size}")
            )
            rows.append(Row(game.last_order))
            keys = "B Buy | S Sell | E Size"
        space = height - len(rows) - 2
        rows.extend(
            Row(line, curses.A_BOLD)
            for line in market_charts(game.prices, width - 1, space)
        )
        return View(
            tuple(rows), self.notice, f"Esc Back | F1 Help | {keys} | Tab Scores"
        )

    def score_view(self, game: Match, height: int, width: int) -> View:
        rows = [
            Row(
                "[ FINAL SCORES ]" if game.finished else "[ LIVE STANDINGS ]",
                curses.A_BOLD,
                centered=True,
            )
        ]
        if game.finished:
            rows.append(
                Row("Game completed." if game.status == "done" else "Game stopped.")
            )
        if game.board is None or (game.finished and not game.final_scores):
            rows.append(Row("Waiting for scores..."))
        elif not game.board.players:
            rows.append(Row("No scores yet."))
        else:
            places = sorted(
                game.board.players, key=lambda player: (-player.score, player.alias)
            )
            available = max(0, height - len(rows) - 2)
            offset = min(self.score_offset, len(places) - 1)
            name_width = max(3, min(20, width - 17))
            for rank, player in enumerate(
                places[offset : offset + available], offset + 1
            ):
                name = player.alias[:name_width]
                rows.append(
                    Row(
                        f"{rank:>3}. {name:<{name_width}} {format_price(player.score)}",
                        curses.A_REVERSE if player.alias == game.lobby.alias else 0,
                    )
                )
        back = "Esc Main menu" if game.finished else "Tab / Esc Back"
        return View(tuple(rows), self.notice, f"{back} | F1 Help | Arrows / j k Scroll")

    def view(self, height: int, width: int) -> View:
        heading = Row("[ MARKET MAYHEM ]", curses.A_BOLD, centered=True)
        if self.help:
            return View(
                (
                    Row("CONTROLS", curses.A_BOLD, centered=True),
                    Row("Menus: arrows or j/k, Enter to select", centered=True),
                    Row(
                        "Forms: j/k move, Enter or i edits, Esc stops, Ctrl-U clears",
                        centered=True,
                    ),
                    Row("Host: Enter starts; X asks to stop the match", centered=True),
                    Row(
                        "Trading: B buys, S sells, E changes the order size",
                        centered=True,
                    ),
                    Row(
                        "Tab opens live standings; arrows scroll the scores",
                        centered=True,
                    ),
                    Row(
                        "Charts: latest 30 ticks, then candles and volume (# up, : down)",
                        centered=True,
                    ),
                    Row(
                        "Esc goes back; Ctrl-C quits without stopping the game",
                        centered=True,
                    ),
                ),
                footer="Esc Close help | F1 Help",
            )
        if self.overlay is Overlay.STOP:
            return View(
                (heading, Row("Stop this game?")),
                footer="Enter Stop | Esc Cancel | F1 Help",
            )
        if self.overlay is Overlay.LEAVE:
            return View(
                (heading, Row("Leave this lobby view? The server game will continue.")),
                footer="Enter Leave | Esc Cancel | F1 Help",
            )
        if self.overlay is Overlay.ORDER_SIZE:
            return View(
                (
                    heading,
                    Row("Set order size (1-20 units)"),
                    Row(self.amount.display(width, True), curses.A_REVERSE),
                ),
                self.notice,
                "Enter Apply | Esc Cancel | F1 Help",
            )
        if self.screen is Screen.MENU:
            choices = [
                Row(
                    f" {'>' if i == self.selected else ' '} {option:<10} ",
                    curses.A_REVERSE | curses.A_BOLD if i == self.selected else 0,
                    centered=True,
                )
                for i, option in enumerate(OPTIONS)
            ]
            header = (
                heading,
                *art_rows("marketmayhem", width, height - len(choices) - 4),
            )
            return View(
                (
                    *header,
                    *visible_choices(choices, self.selected, height - len(header) - 2),
                ),
                footer="Arrows / j k | Enter Select | F1 Help | q Quit",
            )
        if self.screen in (Screen.HOST_SETUP, Screen.JOIN_SETUP):
            name = "Create Game" if self.screen is Screen.HOST_SETUP else "Join Game"
            span = max(10, min(44, width - 2))
            choices = [
                Row(
                    field.display(span, self.editing and i == self.selected).ljust(
                        span
                    )[:span],
                    curses.A_REVERSE if i == self.selected else 0,
                    centered=True,
                )
                for i, field in enumerate(self.fields)
            ]
            choices.append(
                Row(
                    f"[ {name} ]".center(span),
                    curses.A_REVERSE if self.selected == len(self.fields) else 0,
                    centered=True,
                )
            )
            header = (
                Row(f"[ {name.upper()} ]", curses.A_BOLD, centered=True),
                *art_rows(
                    name.lower().replace(" ", "_"), width, height - len(choices) - 4
                ),
            )
            return View(
                (
                    *header,
                    *visible_choices(choices, self.selected, height - len(header) - 2),
                ),
                self.notice,
                "Esc Done | Enter Next | Ctrl-U Clear"
                if self.editing
                else "Esc Back | F1 Help | j k Move | Enter / i Edit",
            )
        if self.match is not None:
            view = self.game_view(self.match, height, width)
            if self.poll_errors:
                error = next(iter(self.poll_errors.values()))
                prefix = f"{view.notice} | " if view.notice else ""
                return View(
                    view.rows, f"{prefix}Could not refresh game: {error}", view.footer
                )
            return view
        return View((heading,))

    def run(self, terminal: Terminal) -> None:
        try:
            while self.running:
                self.worker.drain()
                self.poll()
                terminal.draw(self.view(*terminal.size()))
                if (key := terminal.read()) is not None:
                    self.handle(key)
        finally:
            self.close()
