import unittest

from marketmayhem.api import Quote, read_scoreboard
from marketmayhem.chart import INTERVAL, PriceHistory, market_charts


def history(ticks: int, *, volume: bool = True) -> PriceHistory:
    prices = [100.0 + tick for tick in range(ticks + 1)]
    if ticks >= INTERVAL:
        # An interior spike and dip, so high and low differ from open and close.
        prices[10], prices[20] = 500.0, 1.0
    result = PriceHistory()
    result.add_history(
        tuple(prices), tuple(float(tick) for tick in range(ticks + 1)) if volume else ()
    )
    return result


class CandleTests(unittest.TestCase):
    def test_candles_chain_and_split_volume_at_the_boundary(self) -> None:
        first, second = history(2 * INTERVAL).candles()

        self.assertEqual((first.start, first.end), (1, 30))
        self.assertEqual(
            (first.open, first.high, first.low, first.close), (100, 500, 1, 130)
        )
        self.assertEqual((second.start, second.end), (31, 60))
        self.assertEqual(
            (second.open, second.high, second.low, second.close), (130, 160, 130, 160)
        )
        # Tick 30 is traded in the first candle only.
        self.assertEqual(
            (first.volume, second.volume), (sum(range(1, 31)), sum(range(31, 61)))
        )

    def test_candle_appears_only_when_its_interval_is_finished(self) -> None:
        self.assertEqual(history(INTERVAL - 1).candles(), [])
        self.assertEqual(len(history(2 * INTERVAL - 1).candles()), 1)
        self.assertEqual(len(history(2 * INTERVAL).candles()), 2)

    def test_incomplete_interval_is_skipped_and_missing_volume_is_unknown(self) -> None:
        gap = history(2 * INTERVAL)
        del gap.points[15]
        self.assertEqual([c.end for c in gap.candles()], [60])
        self.assertIsNone(history(INTERVAL, volume=False).candles()[0].volume)

    def test_live_window_slides_over_the_latest_ticks(self) -> None:
        self.assertEqual(list(history(45).recent()), list(range(16, 46)))
        self.assertEqual(list(history(10).recent()), list(range(11)))


class RefreshTests(unittest.TestCase):
    def test_history_is_refetched_once_when_a_candle_closes(self) -> None:
        prices = PriceHistory()
        prices.add_history(tuple(100.0 for _ in range(INTERVAL)))
        self.assertFalse(prices.incomplete)

        prices.add_quote(Quote(INTERVAL, 101.0))
        self.assertTrue(prices.incomplete)

        # A server without volume must not cause endless refetching.
        prices.add_history(tuple(100.0 for _ in range(INTERVAL + 1)))
        self.assertFalse(prices.incomplete)
        for tick in range(INTERVAL + 1, 2 * INTERVAL):
            prices.add_quote(Quote(tick, 100.0))
        self.assertFalse(prices.incomplete)
        prices.add_quote(Quote(2 * INTERVAL, 100.0))
        self.assertTrue(prices.incomplete)

    def test_scoreboard_volume_is_optional(self) -> None:
        price = {"series": [100, 101], "volume": [0, 3]}
        self.assertEqual(
            read_scoreboard({"players": {}, "price": price}).volume, (0.0, 3.0)
        )
        del price["volume"]
        self.assertEqual(read_scoreboard({"players": {}, "price": price}).volume, ())


class LayoutTests(unittest.TestCase):
    def test_both_charts_fit_the_space_they_are_given(self) -> None:
        for width, rows in ((80, 17), (120, 40), (40, 17), (80, 15)):
            lines = market_charts(history(95), width - 1, rows)
            self.assertLessEqual(len(lines), rows)
            self.assertTrue(all(len(line) <= width - 1 for line in lines))
            self.assertTrue(
                any(line.startswith(f"{INTERVAL}-TICK OHLCV") for line in lines)
            )
            self.assertTrue(
                any(line.lstrip().startswith("30  60  90") for line in lines)
            )

    def test_short_terminals_keep_the_live_chart_and_a_candle_readout(self) -> None:
        lines = market_charts(history(95), 79, 11)
        self.assertEqual(lines[0], f"LATEST {INTERVAL} TICKS")
        self.assertTrue(lines[-1].startswith(f"{INTERVAL}-TICK OHLCV  ticks 61-90"))
        self.assertEqual(len(lines), 11)

    def test_first_candle_placeholder_before_any_interval_finishes(self) -> None:
        lines = "\n".join(market_charts(history(12), 79, 17))
        self.assertIn(f"First candle closes at tick {INTERVAL}", lines)

    def test_nothing_is_drawn_before_there_are_two_prices(self) -> None:
        self.assertEqual(market_charts(history(0), 79, 17), [])


if __name__ == "__main__":
    unittest.main()
