from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import count
from math import isfinite
from queue import Empty, PriorityQueue, SimpleQueue
from threading import Event, Thread
from typing import Literal
from urllib.parse import urlsplit

import requests

type GameStatus = Literal["waiting", "running", "done", "stopped"]
type Payload = dict[str, str | int]

DEFAULT_SERVER = "http://127.0.0.1:5000"
REQUEST_TIMEOUT = (2.0, 3.0)


class APIError(Exception):
    def __init__(
        self, message: str, *, status: int | None = None, uncertain: bool = False
    ) -> None:
        super().__init__(message)
        self.status = status
        self.uncertain = uncertain


@dataclass(frozen=True)
class Lobby:
    server: str
    key: str
    credential: str = field(repr=False)
    alias: str | None = None

    @property
    def is_host(self) -> bool:
        return self.alias is None

    def auth(self) -> Payload:
        role_key = "admin_key" if self.is_host else "player_key"
        return {"game_key": self.key, role_key: self.credential}


@dataclass(frozen=True)
class Quote:
    epoch: int
    price: float


@dataclass(frozen=True)
class Order:
    epoch: int
    leverage: int


@dataclass(frozen=True)
class Standing:
    alias: str
    score: float


@dataclass(frozen=True)
class Scoreboard:
    prices: tuple[float, ...]
    players: tuple[Standing, ...]
    volume: tuple[float, ...] = ()


def normalize_server(value: str) -> str:
    value = value.strip()
    if "://" not in value:
        value = f"http://{value}"
    message = "Enter a server URL such as http://127.0.0.1:5000 or host:port."
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError as error:
        raise ValueError(message) from error
    if (
        url.scheme not in {"http", "https"}
        or not url.hostname
        or url.username is not None
        or url.path not in {"", "/"}
        or port == 0
        or any(char.isspace() or not char.isprintable() for char in value)
        or any(char in value for char in "?#\\")
    ):
        raise ValueError(message)
    return f"{url.scheme}://{url.netloc}"


def json_object(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object.")
    return value


def text(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("Expected nonempty text.")
    return value


def integer(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError("Expected an integer.")
    return value


def number(value: object) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError("Expected a number.")
    result = float(value)
    if not isfinite(result):
        raise ValueError("Expected a finite number.")
    return result


def price_value(value: object) -> float:
    price = number(value)
    if price < 0:
        raise ValueError("Expected a nonnegative price.")
    return price


def volume_value(value: object) -> float:
    volume = number(value)
    if volume < 0:
        raise ValueError("Expected a nonnegative volume.")
    return volume


def array(value: object) -> list[object]:
    if not isinstance(value, list):
        raise ValueError("Expected a JSON array.")
    return value


def decode[T](
    response: requests.Response,
    parse: Callable[[object], T],
    *,
    uncertain: bool = False,
) -> T:
    try:
        return parse(response.json())
    except (ValueError, OverflowError) as error:
        raise APIError(
            "The server returned an invalid response.", uncertain=uncertain
        ) from error


def read_status(value: object) -> GameStatus:
    match json_object(value).get("status"):
        case ("waiting" | "running" | "done" | "stopped") as status:
            return status
        case _:
            raise ValueError("Unrecognized game status.")


def read_quote(value: object) -> Quote:
    data = json_object(value)
    epoch = integer(data.get("epoch"))
    if epoch < 0:
        raise ValueError("Expected a nonnegative tick.")
    return Quote(epoch, price_value(data.get("price")))


def read_order(value: object) -> Order:
    data = json_object(value)
    epoch = integer(data.get("epoch"))
    if epoch < 0:
        raise ValueError("Expected a nonnegative tick.")
    return Order(epoch, integer(data.get("leverage")))


def read_scoreboard(value: object) -> Scoreboard:
    data = json_object(value)
    price = json_object(data.get("price"))
    players = json_object(data.get("players"))
    return Scoreboard(
        tuple(price_value(tick) for tick in array(price.get("series"))),
        tuple(
            Standing(alias, number(json_object(row).get("score")))
            for alias, row in players.items()
        ),
        # Servers that predate trading volume omit it; charts then skip the bars.
        tuple(volume_value(tick) for tick in array(price.get("volume", []))),
    )


class MarketAPI:
    def __init__(self, http: requests.Session) -> None:
        self.http = http

    def post(
        self, server: str, endpoint: str, payload: Payload, *, mutation: bool = False
    ) -> requests.Response:
        try:
            response = self.http.post(
                f"{server}/{endpoint}",
                json=payload,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
            )
        except requests.Timeout as error:
            raise APIError(
                "The server request timed out.", uncertain=mutation
            ) from error
        except requests.RequestException as error:
            raise APIError("Could not reach the server.", uncertain=mutation) from error

        if 200 <= response.status_code < 300:
            return response
        message = f"The server returned HTTP {response.status_code}."
        try:
            problem = response.json()
        except requests.exceptions.JSONDecodeError:
            problem = None
        if isinstance(problem, dict) and isinstance(
            detail := problem.get("error"), str
        ):
            message = detail or message
        for credential_field in ("admin_key", "player_key"):
            secret = payload.get(credential_field)
            if isinstance(secret, str) and secret:
                message = message.replace(secret, "[redacted]")
        raise APIError(
            message,
            status=response.status_code,
            uncertain=mutation and response.status_code >= 500,
        )

    def create(self, server: str, admin_key: str, epochs: int, timestep: int) -> Lobby:
        self.post(server, "check_admin_connection", {"admin_key": admin_key})
        response = self.post(
            server,
            "create_game",
            {"admin_key": admin_key, "epochs": epochs, "timestep": timestep},
            mutation=True,
        )
        key = decode(
            response,
            lambda value: text(json_object(value).get("game_key")),
            uncertain=True,
        )
        return Lobby(server, key, admin_key)

    def join(self, server: str, game_key: str, alias: str) -> Lobby:
        self.post(server, "check_game_connection", {"game_key": game_key})
        response = self.post(
            server,
            "join_game",
            {"game_key": game_key, "player_name": alias},
            mutation=True,
        )
        key = decode(
            response,
            lambda value: text(json_object(value).get("player_key")),
            uncertain=True,
        )
        return Lobby(server, game_key, key, alias)

    def start(self, lobby: Lobby) -> None:
        self.post(lobby.server, "start_game", lobby.auth(), mutation=True)

    def stop(self, lobby: Lobby) -> None:
        self.post(lobby.server, "stop_game", lobby.auth(), mutation=True)

    def status(self, lobby: Lobby) -> GameStatus:
        return decode(self.post(lobby.server, "game_status", lobby.auth()), read_status)

    def roster(self, lobby: Lobby) -> tuple[str, ...]:
        return decode(
            self.post(lobby.server, "list_players", lobby.auth()),
            lambda value: tuple(
                text(name) for name in array(json_object(value).get("players"))
            ),
        )

    def quote(self, lobby: Lobby) -> Quote:
        return decode(
            self.post(lobby.server, "get_latest_price", lobby.auth()), read_quote
        )

    def trade(self, lobby: Lobby, position: int) -> Order:
        response = self.post(
            lobby.server, "trade", {**lobby.auth(), "position": position}, mutation=True
        )
        return decode(response, read_order, uncertain=True)

    def scoreboard(self, lobby: Lobby) -> Scoreboard:
        return decode(
            self.post(lobby.server, "get_scoreboard", {"game_key": lobby.key}),
            read_scoreboard,
        )


class HTTPWorker:
    def __init__(self) -> None:
        self.jobs: PriorityQueue[
            tuple[int, int, Callable[[MarketAPI], None] | None]
        ] = PriorityQueue()
        self.results: SimpleQueue[Callable[[], None]] = SimpleQueue()
        self.sequence = count()
        self.thread = Thread(target=self.run, name="marketmayhem-http", daemon=True)
        self.thread.start()

    def submit[T](
        self,
        request: Callable[[MarketAPI], T],
        complete: Callable[[T | APIError], None],
        scope: Event,
        *,
        action: bool = False,
    ) -> None:
        def perform(api: MarketAPI) -> None:
            if scope.is_set():
                return
            result: T | APIError
            try:
                result = request(api)
            except APIError as error:
                result = error
            if not scope.is_set():
                self.results.put(lambda: complete(result))

        self.jobs.put((0 if action else 1, next(self.sequence), perform))

    def run(self) -> None:
        with requests.Session() as session:
            api = MarketAPI(session)
            while True:
                _, _, perform = self.jobs.get()
                if perform is None:
                    return
                perform(api)

    def drain(self) -> None:
        while True:
            try:
                complete = self.results.get_nowait()
            except Empty:
                return
            complete()

    def close(self) -> None:
        self.jobs.put((-1, next(self.sequence), None))
