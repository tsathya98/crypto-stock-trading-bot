"""Tests for app/data/store.py."""

import pandas as pd

from app.data.store import last_close, load_candles, save_candles


def test_load_empty_store_returns_empty_frame(tmp_store):
    """A missing file loads as an empty frame with the canonical columns."""
    df = load_candles("RELIANCE", "5m")
    assert df.empty
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]


def test_save_then_load_roundtrip(tmp_store, candle_df):
    """Saved candles load back identically, IST-indexed and sorted."""
    total = save_candles("RELIANCE", "5m", candle_df)
    assert total == len(candle_df)
    df = load_candles("RELIANCE", "5m")
    assert len(df) == 10
    assert str(df.index.tz) == "Asia/Kolkata"
    assert df.index.is_monotonic_increasing
    assert df["close"].iloc[0] == candle_df["close"].iloc[0]


def test_save_is_idempotent_upsert(tmp_store, candle_df):
    """Re-saving the same frame never duplicates rows; new rows append."""
    save_candles("RELIANCE", "5m", candle_df)
    total = save_candles("RELIANCE", "5m", candle_df)
    assert total == len(candle_df)
    extra_idx = pd.date_range("2026-06-05 10:05", periods=2, freq="5min", tz="Asia/Kolkata")
    extra = pd.DataFrame(
        {"open": 110.0, "high": 111.0, "low": 109.0, "close": 110.5, "volume": 500.0},
        index=extra_idx,
    )
    assert save_candles("RELIANCE", "5m", extra) == len(candle_df) + 2


def test_save_localizes_naive_daily_index(tmp_store):
    """tz-naive (daily yfinance style) indexes are LOCALIZED to IST."""
    idx = pd.date_range("2026-01-01", periods=5, freq="D")  # tz-naive
    df = pd.DataFrame(
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 0.0}, index=idx
    )
    save_candles("INFY", "1d", df)
    loaded = load_candles("INFY", "1d")
    assert str(loaded.index.tz) == "Asia/Kolkata"
    assert loaded.index[0].day == 1  # localized, not shifted by a UTC conversion


def test_resample_aggregates_ohlcv(candle_df):
    """5m candles roll up into correct 15m OHLCV bars."""
    from app.data.store import resample_candles

    out = resample_candles(candle_df, "15m")
    assert len(out) == 4  # 10 x 5m bars starting 09:15 -> 09:15/30/45, 10:00
    first = out.iloc[0]
    src = candle_df.iloc[:3]
    assert first.open == src["open"].iloc[0]
    assert first.high == src["high"].max()
    assert first.low == src["low"].min()
    assert first.close == src["close"].iloc[-1]
    assert first.volume == src["volume"].sum()


def test_resample_1h_aligns_to_session_open(candle_df):
    """Hourly buckets start on xx:15 (NSE session), not on the clock hour."""
    from app.data.store import resample_candles
    import pytest

    out = resample_candles(candle_df, "1h")
    assert out.index[0].minute == 15
    with pytest.raises(ValueError):
        resample_candles(candle_df, "2h")


def test_last_close_prefers_working_interval(tmp_store, candle_df):
    """last_close reads the stored 5m close, None when nothing is stored."""
    assert last_close("NOSUCH") is None
    save_candles("RELIANCE", "5m", candle_df)
    assert last_close("RELIANCE") == candle_df["close"].iloc[-1]
