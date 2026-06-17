"""Strategy framework: Signal model, indicator helpers, and the Strategy base.

A strategy receives candles one at a time (same code path in backtest, paper,
and future live mode) and may emit a Signal. Position sizing is NOT a strategy
concern - the risk manager sizes every signal from its stop distance.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.config.enums import Side
from app.data.models import Candle

MAX_HISTORY = 200  # candles kept per symbol; enough for any indicator here


@dataclass(frozen=True, slots=True)
class Signal:
    """An entry intention emitted by a strategy.

    Attributes:
        symbol: NSE ticker.
        side: BUY (long) or SELL (short).
        entry: Reference entry price (candle close at signal time).
        stop: Hard stop-loss price - mandatory, used for ATR-aware sizing.
        target: Take-profit price (0 means no fixed target).
        reason: Human-readable rationale, stored in the trade journal.
    """

    symbol: str
    side: Side
    entry: float
    stop: float
    target: float
    reason: str


def ema(values: list[float], period: int) -> float:
    """Compute the exponential moving average of a series.

    Args:
        values: Price series, oldest first. Must have at least `period` items.
        period: EMA lookback period.

    Returns:
        The EMA value at the end of the series.
    """
    k = 2.0 / (period + 1)
    avg = sum(values[:period]) / period
    for value in values[period:]:
        avg = value * k + avg * (1 - k)
    return avg


def rsi(values: list[float], period: int = 14) -> float:
    """Compute the Wilder-smoothed Relative Strength Index of a price series.

    Args:
        values: Close-price series, oldest first. Needs at least `period + 1`.
        period: RSI lookback period.

    Returns:
        RSI in [0, 100]; 50.0 (neutral) when there is insufficient history.
    """
    if len(values) < period + 1:
        return 50.0
    gains, losses = 0.0, 0.0
    for prev, cur in zip(values[-period - 1 : -1], values[-period:]):
        change = cur - prev
        gains += max(change, 0.0)
        losses += max(-change, 0.0)
    if losses == 0:
        return 100.0
    rs = (gains / period) / (losses / period)
    return 100.0 - 100.0 / (1.0 + rs)


def atr(candles: list[Candle], period: int = 14) -> float:
    """Compute the Average True Range over the last `period` candles.

    Args:
        candles: Candle history, oldest first. Needs `period + 1` candles.
        period: ATR lookback period.

    Returns:
        ATR value; 0.0 if there is insufficient history.
    """
    if len(candles) < period + 1:
        return 0.0
    true_ranges = []
    for previous, current in zip(candles[-period - 1 : -1], candles[-period:]):
        true_ranges.append(
            max(
                current.high - current.low,
                abs(current.high - previous.close),
                abs(current.low - previous.close),
            )
        )
    return sum(true_ranges) / period


class Strategy(ABC):
    """Base class for intraday strategies.

    Maintains a rolling per-symbol candle history and resets per-day state when
    a new trading date begins, so subclasses only implement `evaluate`.
    """

    def __init__(self) -> None:
        """Initialise empty per-symbol history."""
        self.history: dict[str, list[Candle]] = {}

    def on_candle(self, candle: Candle) -> Signal | None:
        """Ingest a candle, manage history/day-rollover, and evaluate.

        Args:
            candle: The latest candle for one symbol.

        Returns:
            A Signal to enter a trade, or None.
        """
        candles = self.history.setdefault(candle.symbol, [])
        if candles and candles[-1].ts.date() != candle.ts.date():
            candles.clear()
            self.on_new_day(candle.symbol)
        candles.append(candle)
        if len(candles) > MAX_HISTORY:
            del candles[: len(candles) - MAX_HISTORY]
        return self.evaluate(candle, candles)

    def on_new_day(self, symbol: str) -> None:
        """Reset any per-day state for a symbol. Subclasses override as needed.

        Args:
            symbol: NSE ticker whose trading date just rolled over.
        """

    @abstractmethod
    def evaluate(self, candle: Candle, candles: list[Candle]) -> Signal | None:
        """Decide whether the latest candle triggers an entry.

        Args:
            candle: The latest candle.
            candles: Intraday history for the symbol (oldest first, today only
                after a day rollover, capped at MAX_HISTORY).

        Returns:
            A Signal to enter a trade, or None.
        """
