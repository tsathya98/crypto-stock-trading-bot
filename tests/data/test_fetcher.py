"""Tests for app/data/fetcher.ensure_history — backfill + intraday top-up."""

import pandas as pd
import pytest

import app.data.fetcher as fetcher
from app.data.store import load_candles, save_candles


def _intraday_df(start: str, periods: int) -> pd.DataFrame:
    idx = pd.date_range(start, periods=periods, freq="5min", tz="Asia/Kolkata")
    base = pd.Series(range(100, 100 + periods), index=idx, dtype=float)
    return pd.DataFrame(
        {"open": base, "high": base + 1, "low": base - 1, "close": base, "volume": 100.0},
        index=idx,
    )


@pytest.fixture(autouse=True)
def clear_throttle(monkeypatch):
    monkeypatch.setattr(fetcher, "_last_refresh", {})


async def test_backfills_on_empty_store(tmp_store, monkeypatch):
    """An empty store triggers a full backfill via fetch_history."""
    async def fake_fetch(symbols, interval, days):
        assert days == fetcher.settings.history_days  # full window on a miss
        return {symbols[0]: _intraday_df("2026-06-12 09:15", 5)}

    monkeypatch.setattr(fetcher, "fetch_history", fake_fetch)
    df = await fetcher.ensure_history("INFY", "5m")
    assert len(df) == 5


async def test_tops_up_stale_store_when_market_open(tmp_store, monkeypatch):
    """Stale stored candles get a short recent window appended (idempotent)."""
    save_candles("INFY", "5m", _intraday_df("2026-06-11 09:15", 10))  # yesterday only
    import app.data.live as live
    monkeypatch.setattr(live, "is_market_open", lambda: True)

    async def fake_fetch(symbols, interval, days):
        assert days == fetcher.INTRADAY_REFRESH_DAYS  # short window, not full
        return {symbols[0]: _intraday_df("2026-06-12 09:15", 6)}  # today

    monkeypatch.setattr(fetcher, "fetch_history", fake_fetch)
    df = await fetcher.ensure_history("INFY", "5m")
    assert df.index[-1].date().isoformat() == "2026-06-12"
    assert len(df) == 16  # 10 old + 6 new, no duplicates


async def test_fresh_store_skips_refetch(tmp_store, monkeypatch):
    """When the latest bar is current, no network call is made."""
    now = pd.Timestamp.now(tz="Asia/Kolkata").floor("5min")
    idx = pd.date_range(end=now, periods=5, freq="5min", tz="Asia/Kolkata")
    base = pd.Series(range(100, 105), index=idx, dtype=float)
    save_candles("INFY", "5m", pd.DataFrame(
        {"open": base, "high": base + 1, "low": base - 1, "close": base, "volume": 1.0}, index=idx))

    async def boom(*a, **k):
        raise AssertionError("fetch_history must not be called for fresh data")

    monkeypatch.setattr(fetcher, "fetch_history", boom)
    df = await fetcher.ensure_history("INFY", "5m")
    assert len(df) == 5


async def test_throttle_blocks_back_to_back_refetch(tmp_store, monkeypatch):
    """A second call within the throttle window does not refetch."""
    save_candles("INFY", "5m", _intraday_df("2026-06-11 09:15", 10))
    import app.data.live as live
    monkeypatch.setattr(live, "is_market_open", lambda: True)
    calls = {"n": 0}

    async def counting_fetch(symbols, interval, days):
        calls["n"] += 1
        return {symbols[0]: _intraday_df("2026-06-12 09:15", 6)}

    monkeypatch.setattr(fetcher, "fetch_history", counting_fetch)
    await fetcher.ensure_history("INFY", "5m")
    await fetcher.ensure_history("INFY", "5m")  # throttled
    assert calls["n"] == 1
