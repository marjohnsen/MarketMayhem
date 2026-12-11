import threading
from typing import TypedDict

import numpy as np
from numpy.typing import NDArray

from game import GameConflict
from game.market import Market

MAX_LEVERAGE = 10


class Account(TypedDict):
    positions: NDArray[np.float64]
    leverage: int


class Exchange:
    """
    Manages interactions with the market.
    """

    def __init__(self, market: Market) -> None:
        self.accounts: dict[str, Account] = {}
        self.market: Market = market
        self.sum_log_return: float = 0
        self.start_price = 100.0
        self._buy_volume = 0
        self._sell_volume = 0

        self.lock = threading.RLock()

    def add_player_account(self, player_key: str) -> None:
        self.accounts[player_key] = {
            "positions": np.zeros(self.market.epochs + 1, dtype=float),
            "leverage": 0,
        }

    def update_market(self) -> None:
        with self.lock:
            self.sum_log_return += self.market.update_state(self._buy_volume, self._sell_volume)
            self._buy_volume = self._sell_volume = 0

    def get_latest_price(self) -> tuple[int, float]:
        with self.lock:
            return self.market.epoch, float(np.exp(self.sum_log_return) * self.start_price)

    def get_history(
        self,
    ) -> tuple[NDArray[np.float64], dict[str, NDArray[np.float64]], NDArray[np.float64]]:
        with self.lock:
            end = self.market.epoch + 1
            return (
                self.market.log_return[:end].copy(),
                {
                    player_key: account["positions"][:end].copy()
                    for player_key, account in self.accounts.items()
                },
                self.market.trading_volume[:end].copy(),
            )

    def trade(self, player_key: str, position: int) -> tuple[int, int]:
        with self.lock:
            if self.market.epoch >= self.market.epochs:
                raise GameConflict("There are no ticks remaining.")

            account = self.accounts[player_key]
            leverage = account["leverage"] + position
            if abs(leverage) > MAX_LEVERAGE:
                raise GameConflict(f"Trade would exceed the leverage limit of {MAX_LEVERAGE}.")

            account["positions"][self.market.epoch + 1] += position
            account["leverage"] = leverage
            if position > 0:
                self._buy_volume += position
            else:
                self._sell_volume -= position
            return self.market.epoch, leverage
