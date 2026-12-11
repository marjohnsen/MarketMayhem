import numpy as np
import pytest

from game.market import Market


@pytest.fixture
def draws(monkeypatch):
    calls = []

    def normal(loc, scale):
        calls.append((loc, scale))
        return loc

    monkeypatch.setattr(np.random, "normal", normal)
    return calls


def test_buying_pressure_lifts_the_price(draws):
    log_return = Market(60).update_state(buy_volume=5, sell_volume=0)

    assert log_return == pytest.approx(0.0065)
    assert draws == [(pytest.approx(0.0065), 0)]


def test_selling_pressure_lowers_the_price(draws):
    assert Market(60).update_state(buy_volume=0, sell_volume=5) == pytest.approx(-0.0065)


def test_a_quiet_market_is_volatile(draws):
    assert Market(60).update_state(0, 0) == 0
    assert draws == [(0, pytest.approx(0.013))]


def test_each_tick_is_recorded(draws):
    market = Market(60)
    log_return = market.update_state(buy_volume=3, sell_volume=1)

    assert market.epoch == 1
    assert market.trading_volume[1] == 4
    assert market.order_flow[1] == 2
    assert market.log_return[1] == log_return


def test_history_has_a_slot_for_every_tick_and_the_start():
    assert Market(60).log_return.shape == (61,)
