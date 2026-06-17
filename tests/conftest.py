"""Shared fixtures: candle factories, sample frames, and a temp data store."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from app.config.settings import settings
from app.data.models import Candle

IST = ZoneInfo("Asia/Kolkata")
DAY_OPEN = datetime(2026, 6, 5, 9, 15, tzinfo=IST)


@pytest.fixture
def make_candle():
    """Factory fixture building Candle objects with sensible defaults."""

    def _make(symbol="RELIANCE", minutes=0, open_=100.0, high=None, low=None, close=100.0, volume=1000.0, day_offset=0):
        ts = DAY_OPEN + timedelta(minutes=minutes, days=day_offset)
        return Candle(
            symbol=symbol,
            ts=ts,
            open=open_,
            high=high if high is not None else max(open_, close) + 0.5,
            low=low if low is not None else min(open_, close) - 0.5,
            close=close,
            volume=volume,
        )

    return _make


@pytest.fixture
def candle_df():
    """A small OHLCV DataFrame in the canonical store schema."""
    idx = pd.date_range("2026-06-05 09:15", periods=10, freq="5min", tz="Asia/Kolkata")
    base = pd.Series(range(100, 110), index=idx, dtype=float)
    return pd.DataFrame(
        {"open": base, "high": base + 1, "low": base - 1, "close": base + 0.5, "volume": 1000.0},
        index=idx,
    )


@pytest.fixture
def tmp_store(tmp_path, monkeypatch):
    """Point the candle store at a temp directory for the test."""
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    return tmp_path
