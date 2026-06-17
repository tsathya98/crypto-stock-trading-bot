"""Tests for app/data/feed.py."""

from datetime import date

import pandas as pd

from app.data.feed import merged_candles, replay_feed
from app.data.store import save_candles


def _seed(symbol: str, start: str, closes: list[float]) -> None:
    idx = pd.date_range(start, periods=len(closes), freq="5min", tz="Asia/Kolkata")
    base = pd.Series(closes, index=idx, dtype=float)
    save_candles(symbol, "5m", pd.DataFrame(
        {"open": base, "high": base + 1, "low": base - 1, "close": base, "volume": 100.0},
        index=idx,
    ))


def test_merged_candles_interleaves_symbols_in_time_order(tmp_store):
    """Candles from multiple symbols arrive globally time-sorted."""
    _seed("RELIANCE", "2026-06-05 09:15", [100, 101, 102])
    _seed("INFY", "2026-06-05 09:15", [200, 201, 202])
    out = list(merged_candles(["RELIANCE", "INFY"], "5m"))
    assert len(out) == 6
    timestamps = [c.ts for c in out]
    assert timestamps == sorted(timestamps)
    assert {c.symbol for c in out[:2]} == {"RELIANCE", "INFY"}  # same first bucket


async def test_replay_feed_filters_to_the_requested_day(tmp_store):
    """Only candles of the replay day are yielded, in order."""
    _seed("RELIANCE", "2026-06-04 09:15", [99, 99.5])
    _seed("RELIANCE", "2026-06-05 09:15", [100, 101, 102])
    out = [c async for c in replay_feed(["RELIANCE"], "5m", date(2026, 6, 5), speed=1e6)]
    assert len(out) == 3
    assert all(c.ts.date() == date(2026, 6, 5) for c in out)
    assert out[0].close == 100
