"""Tests for app/data/collector.py — tick-to-candle building."""

from datetime import datetime
from zoneinfo import ZoneInfo

from app.data.collector import CandleBuilder

IST = ZoneInfo("Asia/Kolkata")


def _ts(minute: int, second: int = 0) -> datetime:
    return datetime(2026, 6, 5, 9, minute, second, tzinfo=IST)


def test_builder_accumulates_ohlc_within_a_bucket():
    """Ticks inside one 5m bucket form a single OHLC bar on rollover."""
    b = CandleBuilder("RELIANCE", "5m")
    b.update(100.0, _ts(15, 5))
    b.update(102.0, _ts(16, 0))
    b.update(99.0, _ts(18, 30))
    b.update(101.0, _ts(19, 55))
    assert b.pop_completed() is None  # bucket still open
    b.update(101.5, _ts(20, 1))  # next bucket -> closes the first
    done = b.pop_completed()
    assert len(done) == 1
    row = done.iloc[0]
    assert (row.open, row.high, row.low, row.close, row.volume) == (100.0, 102.0, 99.0, 101.0, 0.0)
    assert done.index[0] == _ts(15)


def test_flush_closes_the_open_bucket():
    """flush() emits the in-progress candle at session end."""
    b = CandleBuilder("INFY", "5m")
    b.update(50.0, _ts(15, 10))
    done = b.flush()
    assert len(done) == 1 and done.iloc[0].close == 50.0
    assert b.flush() is None  # nothing left
