"""Tests for app/strategies/intraday.py."""

import pytest

from app.config.enums import Side, StrategyName
from app.strategies.intraday import (
    EmaCrossover,
    OpeningRangeBreakout,
    VwapReversion,
    build_strategies,
)


def _feed(strategy, candles):
    """Run candles through a strategy and return the last emitted signal."""
    signal = None
    for candle in candles:
        signal = strategy.on_candle(candle) or signal
    return signal


@pytest.mark.parametrize(
    ("breakout_close", "expected_side", "expected_stop"),
    [(102.0, Side.BUY, 99.0), (97.0, Side.SELL, 101.0)],
)
def test_orb_breakout_signals(make_candle, breakout_close, expected_side, expected_stop):
    """A close beyond the opening range signals with the far side as stop."""
    strategy = OpeningRangeBreakout()
    opening = [make_candle(minutes=i * 5, high=101.0, low=99.0, close=100.0) for i in range(3)]
    breakout = make_candle(minutes=15, close=breakout_close)
    signal = _feed(strategy, opening + [breakout])
    assert signal is not None
    assert signal.side is expected_side
    assert signal.stop == expected_stop
    assert abs(signal.target - signal.entry) == pytest.approx(2 * abs(signal.entry - signal.stop))


def test_orb_only_once_per_day(make_candle):
    """ORB never fires twice on the same day but re-arms the next day."""
    strategy = OpeningRangeBreakout()
    opening = [make_candle(minutes=i * 5, high=101.0, low=99.0, close=100.0) for i in range(3)]
    assert _feed(strategy, opening + [make_candle(minutes=15, close=102.0)]) is not None
    assert strategy.on_candle(make_candle(minutes=20, close=103.0)) is None
    next_day = [make_candle(minutes=i * 5, high=101.0, low=99.0, close=100.0, day_offset=1) for i in range(3)]
    assert _feed(strategy, next_day + [make_candle(minutes=15, close=102.0, day_offset=1)]) is not None


def test_orb_inside_range_is_quiet(make_candle):
    """No signal while price stays inside the opening range."""
    strategy = OpeningRangeBreakout()
    candles = [make_candle(minutes=i * 5, high=101.0, low=99.0, close=100.0) for i in range(6)]
    assert _feed(strategy, candles) is None


@pytest.mark.parametrize(
    ("last_close", "expected_side"), [(110.0, Side.BUY), (90.0, Side.SELL)]
)
def test_ema_crossover_signals(make_candle, last_close, expected_side):
    """A fast/slow EMA cross fires a momentum signal with an ATR stop."""
    strategy = EmaCrossover()
    flat = [make_candle(minutes=i * 5, high=100.5, low=99.5, close=100.0) for i in range(22)]
    cross = make_candle(minutes=110, close=last_close)
    signal = _feed(strategy, flat + [cross])
    assert signal is not None
    assert signal.side is expected_side
    assert signal.stop != signal.entry


def test_ema_crossover_needs_history(make_candle):
    """No signal before the slow EMA has enough candles."""
    strategy = EmaCrossover()
    assert _feed(strategy, [make_candle(minutes=i * 5, close=100 + i) for i in range(10)]) is None


@pytest.mark.parametrize(
    ("last_close", "expected_side"), [(99.0, Side.BUY), (101.0, Side.SELL)]
)
def test_vwap_reversion_fades_extension(make_candle, last_close, expected_side):
    """Price stretched beyond the band from VWAP gets faded toward VWAP."""
    strategy = VwapReversion()
    flat = [make_candle(minutes=i * 5, high=100.5, low=99.5, close=100.0) for i in range(16)]
    stretched = make_candle(minutes=80, high=last_close + 0.5, low=last_close - 0.5, close=last_close)
    signal = _feed(strategy, flat + [stretched])
    assert signal is not None
    assert signal.side is expected_side
    assert signal.target == pytest.approx(100.0, abs=0.2)  # target is VWAP


def test_vwap_reversion_quiet_near_vwap(make_candle):
    """No fade while price hugs VWAP."""
    strategy = VwapReversion()
    candles = [make_candle(minutes=i * 5, high=100.5, low=99.5, close=100.0) for i in range(20)]
    assert _feed(strategy, candles) is None


def test_ema_crossover_quiet_with_zero_atr(make_candle):
    """Zero-range candles (ATR 0) suppress EMA signals."""
    strategy = EmaCrossover()
    flat = [make_candle(minutes=i * 5, high=100.0, low=100.0, close=100.0) for i in range(23)]
    assert _feed(strategy, flat) is None


def test_vwap_reversion_quiet_with_zero_volume(make_candle):
    """No VWAP can be computed without volume, so no signal."""
    strategy = VwapReversion()
    candles = [make_candle(minutes=i * 5, close=100.0, volume=0.0) for i in range(16)]
    assert _feed(strategy, candles) is None


def test_build_strategies_registry():
    """The registry exposes one instance per StrategyName."""
    registry = build_strategies()
    assert set(registry) == set(StrategyName)
