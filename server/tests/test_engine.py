from types import SimpleNamespace

import pytest

from game import GameConflict
from game.engine import GameEngine


@pytest.fixture
def engine():
    return GameEngine(epochs=60, timestep=1)


@pytest.fixture
def idle(monkeypatch):
    monkeypatch.setattr(GameEngine, "run", lambda self: None)


def test_a_new_game_cannot_start_without_players(engine):
    with pytest.raises(GameConflict, match="no players"):
        engine.start([])
    assert engine.status == "waiting"


@pytest.mark.usefixtures("idle")
def test_start_opens_an_account_per_player_and_only_once(engine):
    engine.start(["a", "b"])

    assert engine.status == "running"
    assert set(engine.exchange.accounts) == {"a", "b"}
    with pytest.raises(GameConflict, match="Game is running; expected waiting"):
        engine.start(["c"])


def test_trading_needs_a_running_game(engine):
    with pytest.raises(GameConflict, match="Game is waiting; expected running"):
        engine.trade("a", 1)


@pytest.mark.usefixtures("idle")
def test_trades_reach_the_exchange(engine):
    engine.start(["a"])

    assert engine.trade("a", 2) == (0, 2)


@pytest.mark.usefixtures("idle")
def test_a_game_can_be_stopped_repeatedly_but_not_once_done(engine):
    engine.start(["a"])
    engine.stop()
    engine.stop()
    assert engine.status == "stopped"

    finished = GameEngine(epochs=60, timestep=1)
    finished.status = "done"
    with pytest.raises(GameConflict):
        finished.stop()


def test_stop_interrupts_the_tick_loop(engine):
    engine.start(["a"])
    engine.stop()

    assert engine.status == "stopped"
    assert not engine.thread.is_alive()


def test_run_plays_every_epoch_and_finishes(engine):
    engine.exchange.add_player_account("a")
    engine.status = "running"
    engine._stop_event = SimpleNamespace(wait=lambda delay: False)

    engine.run()

    assert engine.status == "done"
    assert engine.exchange.market.epoch == 60


def test_run_marks_an_interrupted_game_stopped(engine):
    waits = iter([False, False, True])
    engine.status = "running"
    engine._stop_event = SimpleNamespace(wait=lambda delay: next(waits))

    engine.run()

    assert engine.status == "stopped"
    assert engine.exchange.market.epoch == 2
