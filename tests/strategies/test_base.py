"""Tests for app/strategies/base.py."""

import pytest

from app.strategies.base import Strategy, atr, ema, rsi


class _Recorder(Strategy):
    """Minimal strategy that records evaluate calls and never signals."""

    def __init__(self):
        super().__init__()
        self.new_days = 0

    def on_new_day(self, symbol):
        self.new_days += 1

    def evaluate(self, candle, candles):
        return None


def test_ema_constant_series():
    """EMA of a constant series equals the constant."""
    assert ema([100.0] * 30, 9) == pytest.approx(100.0)


def test_ema_moves_toward_recent_values():
    """EMA rises when the series ends higher."""
    assert ema([100.0] * 20 + [110.0] * 5, 9) > 100.0


@pytest.mark.parametrize(
    "series,expected",
    [
        ([100.0] * 5, 50.0),                       # too little history -> neutral
        ([100.0 + i for i in range(20)], 100.0),   # only gains -> 100
        ([100.0 - i for i in range(20)], 0.0),     # only losses -> 0
    ],
)
def test_rsi(series, expected):
    """RSI is neutral without history, 100 on pure gains, 0 on pure losses."""
    assert rsi(series) == pytest.approx(expected)


def test_atr_insufficient_history(make_candle):
    """ATR returns 0 without period+1 candles."""
    assert atr([make_candle(minutes=i * 5) for i in range(5)], period=14) == 0.0


def test_atr_constant_range(make_candle):
    """ATR equals the constant high-low range when closes are flat."""
    candles = [make_candle(minutes=i * 5, high=101.0, low=99.0) for i in range(20)]
    assert atr(candles, period=14) == pytest.approx(2.0)


def test_default_on_new_day_is_noop(make_candle):
    """Subclasses without per-day state use the base no-op rollover hook."""

    class _Bare(Strategy):
        def evaluate(self, candle, candles):
            return None

    strategy = _Bare()
    strategy.on_candle(make_candle())
    strategy.on_candle(make_candle(day_offset=1))
    assert len(strategy.history["RELIANCE"]) == 1


def test_history_resets_on_new_day(make_candle):
    """A date rollover clears history and fires on_new_day."""
    strategy = _Recorder()
    for i in range(5):
        strategy.on_candle(make_candle(minutes=i * 5))
    assert len(strategy.history["RELIANCE"]) == 5
    strategy.on_candle(make_candle(day_offset=1))
    assert len(strategy.history["RELIANCE"]) == 1
    assert strategy.new_days == 1
