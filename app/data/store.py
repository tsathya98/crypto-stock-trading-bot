"""Parquet candle store: one file per (symbol, interval), idempotent upserts.

The store path is derived from ``settings.data_dir`` on every call so tests can
redirect it to a temp directory by monkeypatching the settings singleton.
"""

import logging
import time

import pandas as pd

from app.config.settings import settings

logger = logging.getLogger(__name__)

IST = "Asia/Kolkata"
COLUMNS = ["open", "high", "low", "close", "volume"]

# Single cached candle-close lookup, shared by news, reco, and the live-price
# fallback. Keyed by symbol with a short TTL — don't add a second cache.
_CLOSE_TTL_SECONDS = 120.0
_close_cache: dict[str, tuple[float, float | None]] = {}


def _path(symbol: str, interval: str):
    """Parquet file path for a symbol+interval (resolved per call).

    Args:
        symbol: NSE ticker.
        interval: Candle interval, e.g. "5m" or "1d".

    Returns:
        pathlib.Path under settings.data_dir/candles/.
    """
    return settings.data_dir / "candles" / f"{symbol}_{interval}.parquet"


def _normalise(df: pd.DataFrame) -> pd.DataFrame:
    """Coerce a candle frame into the canonical store schema.

    Args:
        df: OHLCV frame with a DatetimeIndex (tz-aware or naive).

    Returns:
        Frame with [open, high, low, close, volume] float columns and a
        sorted IST DatetimeIndex named "ts".
    """
    out = df[COLUMNS].astype(float).copy()
    idx = pd.DatetimeIndex(out.index)
    # Daily yfinance data arrives tz-naive — localize, don't convert.
    idx = idx.tz_localize(IST) if idx.tz is None else idx.tz_convert(IST)
    out.index = idx
    out.index.name = "ts"
    return out.sort_index()


def save_candles(symbol: str, interval: str, df: pd.DataFrame) -> int:
    """Upsert candles into the Parquet store (idempotent — safe to re-run).

    Args:
        symbol: NSE ticker.
        interval: Candle interval, e.g. "5m".
        df: OHLCV frame with a DatetimeIndex.

    Returns:
        Total candles stored for the symbol+interval after the upsert.
    """
    existing = load_candles(symbol, interval)
    if df is None or df.empty:
        return len(existing)
    new = _normalise(df)
    if not existing.empty:
        combined = pd.concat([existing, new])
        combined = combined[~combined.index.duplicated(keep="last")].sort_index()
    else:
        combined = new
    path = _path(symbol, interval)
    path.parent.mkdir(parents=True, exist_ok=True)
    combined.to_parquet(path)
    _close_cache.pop(symbol, None)
    return len(combined)


def load_candles(symbol: str, interval: str) -> pd.DataFrame:
    """Load stored candles for a symbol+interval.

    Args:
        symbol: NSE ticker.
        interval: Candle interval, e.g. "5m".

    Returns:
        OHLCV DataFrame with a sorted IST DatetimeIndex named "ts"; empty
        (with the canonical columns) when nothing is stored yet.
    """
    path = _path(symbol, interval)
    if not path.exists():
        return pd.DataFrame(columns=COLUMNS, index=pd.DatetimeIndex([], tz=IST, name="ts"))
    return _normalise(pd.read_parquet(path))


# Display intervals derived from the stored 5m candles (NSE session starts at
# 09:15, so hourly buckets are offset to land on xx:15 boundaries).
RESAMPLE_RULES = {"15m": ("15min", None), "1h": ("1h", "15min")}


def resample_candles(df: pd.DataFrame, interval: str) -> pd.DataFrame:
    """Aggregate 5m candles up to a coarser display interval.

    Args:
        df: 5m OHLCV frame from load_candles().
        interval: Target interval — one of RESAMPLE_RULES ("15m", "1h").

    Returns:
        Resampled OHLCV frame (gaps such as overnight buckets dropped).

    Raises:
        ValueError: For an unsupported target interval.
    """
    if interval not in RESAMPLE_RULES:
        raise ValueError(f"Cannot resample to {interval!r} — supported: {list(RESAMPLE_RULES)}")
    if df.empty:
        return df
    rule, offset = RESAMPLE_RULES[interval]
    return (
        df.resample(rule, offset=offset)
        .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
        .dropna()
    )


def last_close(symbol: str) -> float | None:
    """Most recent stored close for a symbol (cached briefly).

    Used as the DELAYED price fallback when no live quote is available.
    Checks the working interval first, then daily history.

    Args:
        symbol: NSE ticker.

    Returns:
        Last close price, or None when nothing is stored.
    """
    cached = _close_cache.get(symbol)
    if cached and time.time() < cached[0]:
        return cached[1]
    close: float | None = None
    for interval in (settings.candle_interval, "1d"):
        df = load_candles(symbol, interval)
        if not df.empty:
            close = float(df["close"].iloc[-1])
            break
    _close_cache[symbol] = (time.time() + _CLOSE_TTL_SECONDS, close)
    return close
