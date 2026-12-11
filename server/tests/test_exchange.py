import numpy as np
import pytest

from game import GameConflict
from game.exchange import MAX_LEVERAGE, Exchange
from game.market import Market


@pytest.fixture
def exchange():
    result = Exchange(Market(60))
    result.add_player_account("a")
    result.add_player_account("b")
    return result


def test_trades_adjust_leverage_and_report_the_current_tick(exchange):
    assert exchange.trade("a", 3) == (0, 3)
    assert exchange.trade("a", -1) == (0, 2)
    assert exchange.trade("b", -4) == (0, -4)


def test_volume_counts_every_order_even_when_a_player_nets_out(exchange):
    exchange.trade("a", 3)
    exchange.trade("a", -2)
    exchange.trade("b", 2)
    exchange.update_market()
    exchange.update_market()

    assert exchange.market.trading_volume[1] == 7
    assert exchange.market.order_flow[1] == 3
    assert exchange.market.trading_volume[2] == 0


def test_leverage_is_capped_in_both_directions(exchange):
    exchange.trade("a", MAX_LEVERAGE)
    with pytest.raises(GameConflict, match="leverage limit"):
        exchange.trade("a", 1)
    assert exchange.trade("a", -2 * MAX_LEVERAGE) == (0, -MAX_LEVERAGE)
    with pytest.raises(GameConflict, match="leverage limit"):
        exchange.trade("a", -1)


def test_rejected_trades_leave_no_trace(exchange):
    exchange.trade("a", MAX_LEVERAGE)
    with pytest.raises(GameConflict):
        exchange.trade("a", 1)
    exchange.update_market()

    assert exchange.market.trading_volume[1] == MAX_LEVERAGE


def test_trading_stops_after_the_last_tick():
    exchange = Exchange(Market(2))
    exchange.add_player_account("a")
    exchange.update_market()
    exchange.update_market()

    with pytest.raises(GameConflict, match="no ticks remaining"):
        exchange.trade("a", 1)


def test_latest_price_compounds_log_returns(exchange, monkeypatch):
    def update_state(self, buy_volume, sell_volume):
        self.epoch += 1
        return 0.1

    monkeypatch.setattr(Market, "update_state", update_state)
    exchange.update_market()
    exchange.update_market()

    epoch, price = exchange.get_latest_price()
    assert epoch == 2
    assert price == pytest.approx(100 * np.exp(0.2))


def test_history_covers_completed_ticks_and_is_a_copy(exchange):
    exchange.trade("a", 2)
    exchange.update_market()
    log_returns, changes, volume = exchange.get_history()

    assert len(log_returns) == len(volume) == len(changes["a"]) == 2
    assert list(changes["a"]) == [0, 2]
    assert list(volume) == [0, 2]
    volume[:] = 99
    assert exchange.get_history()[2][1] == 2
