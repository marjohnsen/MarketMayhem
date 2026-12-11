import numpy as np


class Market:
    """Simulates price movements in a financial market."""

    def __init__(self, epochs: int, volatility: float = 0.01, decay: float = 0.7) -> None:
        self.epoch: int = 0
        self.epochs: int = epochs

        self.volatility = volatility
        self.decay = decay

        size = epochs + 1
        self.log_return = np.zeros(size)
        self.trading_volume = np.zeros(size)
        self.order_flow = np.zeros(size)
        self.jitter = np.zeros(size)
        self.surge = np.zeros(size)
        self.dispersion = np.zeros(size)
        self.sentiment = np.zeros(size)

    def update_state(self, buy_volume: int, sell_volume: int) -> float:
        trading_volume = buy_volume + sell_volume
        order_flow = buy_volume - sell_volume

        history = self.trading_volume[1 : self.epoch + 1]
        nonzero_volume = history[history > 0]
        reference_volume = (
            np.percentile(nonzero_volume, 90) if nonzero_volume.size else max(trading_volume, 1)
        )
        trading_volume_ratio = min(trading_volume / reference_volume, 1)
        order_flow_ratio = np.clip(order_flow / reference_volume, -1, 1)

        jitter = self.volatility * (1 - trading_volume_ratio)
        surge = 0.5 * self.volatility * order_flow_ratio
        dispersion = self.dispersion[self.epoch] * self.decay + jitter * (1 - self.decay)
        sentiment = self.sentiment[self.epoch] * self.decay + surge * (1 - self.decay)

        log_return = np.random.normal(surge + sentiment, jitter + dispersion)

        self.epoch += 1
        self.trading_volume[self.epoch] = trading_volume
        self.order_flow[self.epoch] = order_flow
        self.jitter[self.epoch] = jitter
        self.surge[self.epoch] = surge
        self.dispersion[self.epoch] = dispersion
        self.sentiment[self.epoch] = sentiment
        self.log_return[self.epoch] = log_return

        return log_return
