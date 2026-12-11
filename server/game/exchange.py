import threading
from typing import TypedDict

import numpy as np
from numpy.typing import NDArray

from game import GameConflict
from game.market import Market

MAX_LEVERAGE = 10

type Series = NDArray[np.float64]


class Account(TypedDict):
    changes: Series
    leverage: int


class Exchange:
    def __init__(self, market: Market) -> None:
        self.accounts: dict[str, Account] = {}
        self.market = market
        self.sum_log_return = 0.0
        self.start_price = 100.0
        self._buy_volume = 0
        self._sell_volume = 0
        self.lock = threading.RLock()

    def add_player_account(self, player_key: str) -> None:
        self.accounts[player_key] = {
            "changes": np.zeros(self.market.epochs + 1, dtype=float),
            "leverage": 0,
        }

    def update_market(self) -> None:
        with self.lock:
            self.sum_log_return += self.market.update_state(self._buy_volume, self._sell_volume)
            self._buy_volume = self._sell_volume = 0

    def get_latest_price(self) -> tuple[int, float]:
        with self.lock:
            return self.market.epoch, float(np.exp(self.sum_log_return) * self.start_price)

    def get_history(self) -> tuple[Series, dict[str, Series], Series]:
        with self.lock:
            end = self.market.epoch + 1
            changes = {
                key: account["changes"][:end].copy() for key, account in self.accounts.items()
            }
            return (
                self.market.log_return[:end].copy(),
                changes,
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

            account["changes"][self.market.epoch + 1] += position
            account["leverage"] = leverage
            if position > 0:
                self._buy_volume += position
            else:
                self._sell_volume -= position
            return self.market.epoch, leverage
