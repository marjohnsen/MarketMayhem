from dataclasses import dataclass, field

from .api import Quote

# Ticks per candle, and the span of the live chart.
INTERVAL = 30
MIN_GUTTER = len("$100.00") + 2
MAX_ROWS = 36


@dataclass(frozen=True)
class Candle:
    end: int
    open: float
    high: float
    low: float
    close: float
    volume: float | None

    @property
    def start(self) -> int:
        return self.end - INTERVAL + 1


@dataclass
class PriceHistory:
    points: dict[int, float] = field(default_factory=dict)
    volume: dict[int, float] = field(default_factory=dict)
    epoch: int = -1
    synced: int = -1

    @property
    def latest(self) -> Quote | None:
        if self.epoch < 0:
            return None
        return Quote(self.epoch, self.points[self.epoch])

    @property
    def incomplete(self) -> bool:
        return (
            not self.points
            or len(self.points) < self.epoch + 1
            # Volume only arrives with the scoreboard, so refresh once a candle closes.
            or self.synced < self.epoch // INTERVAL * INTERVAL
        )

    def add_quote(self, quote: Quote) -> None:
        if quote.epoch > self.epoch:
            self.points[quote.epoch] = quote.price
            self.epoch = quote.epoch

    def add_history(
        self, prices: tuple[float, ...], volume: tuple[float, ...] = ()
    ) -> None:
        self.points.update(enumerate(prices))
        self.volume.update(enumerate(volume))
        self.epoch = max(self.epoch, len(prices) - 1)
        self.synced = max(self.synced, len(prices) - 1)

    def recent(self) -> dict[int, float]:
        first = max(0, self.epoch - INTERVAL + 1)
        return {
            tick: self.points[tick]
            for tick in range(first, self.epoch + 1)
            if tick in self.points
        }

    def candles(self) -> list[Candle]:
        """One candle per finished interval, opening at the previous close."""
        result = []
        for end in range(INTERVAL, self.epoch + 1, INTERVAL):
            ticks = range(end - INTERVAL, end + 1)
            if not all(tick in self.points for tick in ticks):
                continue
            prices = [self.points[tick] for tick in ticks]
            traded = [self.volume.get(tick) for tick in ticks[1:]]
            result.append(
                Candle(
                    end,
                    prices[0],
                    max(prices),
                    min(prices),
                    prices[-1],
                    None if None in traded else sum(traded),
                )
            )
        return result


def format_price(price: float) -> str:
    return f"${price:,.2f}" if abs(price) < 1_000_000 else f"${price:.3g}"


def format_volume(volume: float | None) -> str:
    return "n/a" if volume is None else f"{volume:,.0f}"


def price_chart(points: dict[int, float], width: int, height: int) -> list[str]:
    if len(points) < 2 or width < 30 or height < 5:
        return []

    ticks = sorted(points)
    first, last = ticks[0], ticks[-1]
    low, high = min(points.values()), max(points.values())
    top, bottom = format_price(high), format_price(low)
    gutter = max(MIN_GUTTER, len(top) + 2, len(bottom) + 2)
    columns, rows = width - gutter - 1, height - 2
    grid = [[" "] * columns for _ in range(rows)]

    def coordinates(epoch: int) -> tuple[int, int]:
        column = round((epoch - first) / (last - first) * (columns - 1))
        row = (
            rows // 2
            if low == high
            else round((high - points[epoch]) / (high - low) * (rows - 1))
        )
        return column, row

    previous = None
    for epoch in ticks:
        x, y = coordinates(epoch)
        if previous is not None and epoch == previous + 1:
            px, py = coordinates(previous)
            steps = max(x - px, abs(y - py), 1)
            for step in range(steps):
                row = round(py + (y - py) * step / steps)
                column = round(px + (x - px) * step / steps)
                grid[row][column] = "."
        grid[y][x] = "@" if epoch == last else "*"
        previous = epoch

    lines = []
    for y, row in enumerate(grid):
        label = top if y == 0 else bottom if y == rows - 1 else ""
        lines.append(f"{label:>{gutter - 2}} |{''.join(row)}|")
    lines.append(" " * (gutter - 1) + "+" + "-" * columns + "+")
    times = f"Tick {first}"
    lines.append(" " * gutter + f"{times:<{columns - len(str(last))}}{last}")
    return lines


def extremes(candles: list[Candle]) -> tuple[float, float, float]:
    return (
        max((c.high for c in candles), default=0.0),
        min((c.low for c in candles), default=0.0),
        max((c.volume or 0 for c in candles), default=0),
    )


def candle_chart(
    candles: list[Candle], width: int, price_rows: int, volume_rows: int
) -> list[str]:
    """Candles on top, with a volume bar per candle underneath when requested."""
    # Size the gutter for every candle so the plot stays put as old candles scroll off.
    high, low, peak = extremes(candles)
    gutter = max(
        MIN_GUTTER,
        *(len(label) + 2 for label in map(format_price, (high, low))),
        len(format_volume(peak)) + 2,
    )
    columns = width - gutter - 1
    pitch = 4 if columns // 4 >= len(candles) else 2
    shown = candles[max(0, len(candles) - columns // pitch) :]
    high, low, peak = extremes(shown)

    def row_of(price: float) -> int:
        if high == low:
            return price_rows // 2
        return round((high - price) / (high - low) * (price_rows - 1))

    grid = [[" "] * columns for _ in range(price_rows)]
    bars = [[" "] * columns for _ in range(volume_rows)]
    ticks = [" "] * columns
    previous = -1
    for slot, candle in enumerate(shown):
        left = 1 + slot * pitch
        body = range(left, left + pitch - 1)
        center = left + (pitch - 2) // 2
        for y in range(row_of(candle.high), row_of(candle.low) + 1):
            grid[y][center] = "|"
        top, bottom = sorted((row_of(candle.open), row_of(candle.close)))
        for y in range(top, bottom + 1):
            for x in body:
                grid[y][x] = "#" if candle.close >= candle.open else ":"
        if volume_rows and candle.volume:
            for y in range(
                volume_rows - max(1, round(candle.volume / peak * volume_rows)),
                volume_rows,
            ):
                for x in body:
                    bars[y][x] = "#"
        label = str(candle.end)
        start = center - len(label) // 2
        if previous < start and start + len(label) <= columns:
            ticks[start : start + len(label)] = label
            previous = start + len(label)

    if not shown:
        message = f"First candle closes at tick {INTERVAL}"
        start = max(0, (columns - len(message)) // 2)
        grid[price_rows // 2][start : start + len(message)] = message[:columns]

    def framed(label: str, cells: list[str]) -> str:
        return f"{label:>{gutter - 2}} |{''.join(cells)}|"

    rule = " " * (gutter - 1) + "+" + "-" * columns + "+"
    lines = []
    for y, cells in enumerate(grid):
        label = ""
        if shown and y in (0, price_rows - 1):
            label = format_price(high if y == 0 else low)
        lines.append(framed(label, cells))
    if volume_rows:
        lines.append(rule)
        for y, cells in enumerate(bars):
            label = ""
            if shown and y in (0, volume_rows - 1):
                label = format_volume(peak) if y == 0 else "0"
            lines.append(framed(label, cells))
    lines.append(rule)
    lines.append(" " * gutter + "".join(ticks))
    return lines


def candle_title(candles: list[Candle]) -> str:
    title = f"{INTERVAL}-TICK OHLCV"
    if not candles:
        return title
    c = candles[-1]
    return (
        f"{title}  ticks {c.start}-{c.end}  O {format_price(c.open)}"
        f"  H {format_price(c.high)}  L {format_price(c.low)}"
        f"  C {format_price(c.close)}  V {format_volume(c.volume)}"
    )


def market_charts(history: PriceHistory, width: int, height: int) -> list[str]:
    """The live window above the finished candles, sized to the room available."""
    recent = history.recent()
    if len(recent) < 2 or width < 30:
        return []
    height = min(height, MAX_ROWS)
    candles = history.candles()
    with_volume = not candles or any(c.volume is not None for c in candles)

    # Titles, axes and tick labels take 3 rows for the live chart and 3-4 for candles.
    plot = height - 3 - (4 if with_volume else 3)
    volume_rows = max(2, min(5, plot // 4)) if with_volume else 0
    live_rows = (plot - volume_rows + 1) // 2
    candle_rows = plot - volume_rows - live_rows
    if live_rows < 3 or candle_rows < 3:
        # Too short for both charts: keep the live one and a one-line candle readout.
        readout = [candle_title(candles)[:width]] if candles else []
        live = price_chart(recent, width, height - 1 - len(readout))
        return [f"LATEST {INTERVAL} TICKS", *live, *readout] if live else []
    return [
        f"LATEST {INTERVAL} TICKS",
        *price_chart(recent, width, live_rows + 2),
        candle_title(candles)[:width],
        *candle_chart(candles, width, candle_rows, volume_rows),
    ]
