import threading
import time
from typing import List, Literal, Optional

from game import GameConflict
from game.exchange import Exchange
from game.market import Market

GameStatus = Literal["waiting", "running", "done", "stopped"]


class GameEngine:
    """Orchestrates the game loop."""

    def __init__(self, epochs: int, timestep: int) -> None:
        self.timestep: int = timestep
        self.status: GameStatus = "waiting"
        self.thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

        market = Market(epochs)
        self.exchange: Exchange = Exchange(market)
        self.lock = self.exchange.lock

    def require_status(self, *allowed: GameStatus) -> None:
        if self.status not in allowed:
            raise GameConflict(f"Game is {self.status}; expected {' or '.join(allowed)}.")

    def run(self) -> None:
        try:
            while True:
                delay = ((self.timestep - 0.1) - (time.time() % self.timestep)) % self.timestep
                if self._stop_event.wait(delay):
                    return

                with self.lock:
                    if self.status != "running":
                        return
                    self.exchange.update_market()
                    if self.exchange.market.epoch >= self.exchange.market.epochs:
                        self.status = "done"
                        return
        finally:
            with self.lock:
                if self.status == "running":
                    self.status = "stopped"

    def start(self, player_keys: List[str]) -> None:
        with self.lock:
            self.require_status("waiting")
            if not player_keys:
                raise GameConflict("Cannot start the game with no players.")

            for key in player_keys:
                self.exchange.add_player_account(key)

            thread = threading.Thread(target=self.run, daemon=True)
            thread.start()
            self.thread = thread
            self.status = "running"

    def trade(self, player_key: str, position: int) -> tuple[int, int]:
        with self.lock:
            self.require_status("running")
            return self.exchange.trade(player_key, position)

    def stop(self) -> None:
        with self.lock:
            if self.status == "stopped":
                return
            self.require_status("waiting", "running")
            self.status = "stopped"
            self._stop_event.set()
            thread = self.thread

        if thread:
            thread.join()
