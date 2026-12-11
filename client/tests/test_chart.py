import pytest

from marketmayhem.api import Quote
from marketmayhem.chart import (
    INTERVAL,
    Candle,
    PriceHistory,
    candle_chart,
    format_price,
    format_volume,
    market_charts,
    price_chart,
)


def history(ticks, *, volume=True):
    prices = [100.0 + tick for tick in range(ticks + 1)]
    if ticks >= INTERVAL:
        prices[10], prices[20] = 500.0, 1.0
    result = PriceHistory()
    result.add_history(
        tuple(prices), tuple(float(tick) for tick in range(ticks + 1)) if volume else ()
    )
    return result


def test_candles_chain_and_split_volume_at_the_boundary():
    first, second = history(2 * INTERVAL).candles()

    assert (first.start, first.end) == (1, 30)
    assert (first.open, first.high, first.low, first.close) == (100, 500, 1, 130)
    assert (second.start, second.end) == (31, 60)
    assert (second.open, second.high, second.low, second.close) == (130, 160, 130, 160)
    assert (first.volume, second.volume) == (sum(range(1, 31)), sum(range(31, 61)))


@pytest.mark.parametrize(
    ("ticks", "count"), [(INTERVAL - 1, 0), (2 * INTERVAL - 1, 1), (2 * INTERVAL, 2)]
)
def test_candle_appears_only_when_its_interval_is_finished(ticks, count):
    assert len(history(ticks).candles()) == count


def test_interval_with_missing_prices_is_skipped():
    gap = history(2 * INTERVAL)
    del gap.points[15]

    assert [candle.end for candle in gap.candles()] == [60]


def test_candle_volume_is_unknown_without_server_volume():
    assert history(INTERVAL, volume=False).candles()[0].volume is None


@pytest.mark.parametrize(("ticks", "window"), [(45, range(16, 46)), (10, range(11))])
def test_live_window_slides_over_the_latest_ticks(ticks, window):
    assert list(history(ticks).recent()) == list(window)


def test_quotes_extend_the_history_but_never_rewind_it():
    prices = PriceHistory()
    assert prices.latest is None

    prices.add_quote(Quote(2, 101.0))
    prices.add_quote(Quote(1, 99.0))

    assert prices.latest == Quote(2, 101.0)
    assert 1 not in prices.points
    assert prices.incomplete
    prices.add_history((100.0, 100.5, 101.0))
    assert not prices.incomplete


def test_history_is_refetched_once_when_a_candle_closes():
    prices = PriceHistory()
    prices.add_history(tuple(100.0 for _ in range(INTERVAL)))
    assert not prices.incomplete

    prices.add_quote(Quote(INTERVAL, 101.0))
    assert prices.incomplete

    prices.add_history(tuple(100.0 for _ in range(INTERVAL + 1)))
    for tick in range(INTERVAL + 1, 2 * INTERVAL):
        prices.add_quote(Quote(tick, 100.0))
    assert not prices.incomplete
    prices.add_quote(Quote(2 * INTERVAL, 100.0))
    assert prices.incomplete


def test_numbers_are_formatted_for_the_status_lines():
    assert format_price(1234.5) == "$1,234.50"
    assert format_price(2_500_000) == "$2.5e+06"
    assert format_volume(1234.4) == "1,234"
    assert format_volume(None) == "n/a"


def test_price_chart_marks_the_latest_tick_and_the_price_range():
    lines = price_chart({tick: 100.0 + tick for tick in range(10)}, 60, 8)

    assert len(lines) == 8
    assert max(len(line) for line in lines) == 60
    assert sum(line.count("@") for line in lines) == 1
    assert lines[0].startswith("$109.00")
    assert lines[5].startswith("$100.00")
    assert lines[-1].lstrip().startswith("Tick 0")
    assert lines[-1].endswith("9")


def test_price_chart_handles_a_flat_price():
    lines = price_chart({0: 5.0, 1: 5.0, 2: 5.0}, 40, 7)

    assert [index for index, line in enumerate(lines) if "@" in line] == [2]


@pytest.mark.parametrize(
    ("points", "width", "height"),
    [({0: 1.0}, 60, 8), ({0: 1.0, 1: 2.0}, 29, 8), ({0: 1.0, 1: 2.0}, 60, 4)],
)
def test_price_chart_needs_two_points_and_some_room(points, width, height):
    assert price_chart(points, width, height) == []


def test_candles_show_direction_range_and_volume():
    up = Candle(30, 100, 110, 95, 108, 40)
    down = Candle(60, 108, 109, 90, 92, 20)

    lines = candle_chart([up, down], 60, price_rows=6, volume_rows=2)

    assert len(lines) == 6 + 1 + 2 + 2
    assert lines[0].lstrip().startswith("$110.00")
    assert lines[5].lstrip().startswith("$90.00")
    assert any("###" in line for line in lines[:6])
    assert any(":::" in line for line in lines[:6])
    assert lines[7].count("###") == 1
    assert lines[8].count("###") == 2
    assert lines[-1].split() == ["30", "60"]


def test_candle_chart_keeps_only_the_newest_candles_that_fit():
    old = [Candle(30 * n, 1000, 1000, 1000, 1000, 1) for n in range(1, 31)]
    new = [Candle(900 + 30 * n, 100, 101, 99, 100.5, 1) for n in range(1, 21)]

    lines = candle_chart(old + new, 40, price_rows=4, volume_rows=0)

    assert lines[0].lstrip().startswith("$101.00")
    assert not any("1,000" in line for line in lines)
    assert max(len(line) for line in lines) <= 40


def test_candle_chart_without_volume_or_candles():
    assert len(candle_chart([Candle(30, 1, 2, 0, 1, None)], 60, price_rows=4, volume_rows=0)) == 6

    empty = candle_chart([], 60, price_rows=4, volume_rows=2)
    assert any(f"First candle closes at tick {INTERVAL}" in line for line in empty)
    assert not any("$" in line for line in empty)


@pytest.mark.parametrize(("width", "rows"), [(80, 17), (120, 40), (40, 17), (80, 15)])
def test_both_charts_fit_the_space_they_are_given(width, rows):
    lines = market_charts(history(95), width - 1, rows)

    assert len(lines) <= rows
    assert all(len(line) <= width - 1 for line in lines)
    assert any(line.startswith(f"{INTERVAL}-TICK OHLCV") for line in lines)
    assert any(line.lstrip().startswith("30  60  90") for line in lines)


def test_short_terminals_keep_the_live_chart_and_a_candle_readout():
    lines = market_charts(history(95), 79, 11)

    assert lines[0] == f"LATEST {INTERVAL} TICKS"
    assert lines[-1].startswith(f"{INTERVAL}-TICK OHLCV  ticks 61-90")
    assert len(lines) == 11


def test_first_candle_placeholder_before_any_interval_finishes():
    lines = "\n".join(market_charts(history(12), 79, 17))

    assert f"First candle closes at tick {INTERVAL}" in lines


def test_nothing_is_drawn_before_there_are_two_prices():
    assert market_charts(history(0), 79, 17) == []
