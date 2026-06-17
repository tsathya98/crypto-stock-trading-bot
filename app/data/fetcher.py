"""Historical candle backfill from yfinance (free, no account).

InvestRight exposes no historical data API, so all backfill — 5m intraday
(~55-day lookback limit) and daily history for the quant factors — comes from
yfinance. Downloads run in threads behind a semaphore with retries.
"""

import asyncio
import logging
import time

import pandas as pd

import yfinance as yf

from app.config.settings import settings
from app.data.store import load_candles, save_candles

logger = logging.getLogger(__name__)

MAX_CONCURRENT_DOWNLOADS = 4
RETRIES = 2

# Top-up tuning for ensure_history(): when stored intraday candles are stale we
# refetch a short recent window (cheap; covers weekend gaps) and upsert it. A
# per-(symbol, interval) throttle stops the hot /candles path from hammering
# yfinance — the chart refetches every ~30s, the live poller every ~20s.
INTRADAY_REFRESH_DAYS = 5
REFRESH_THROTTLE_SECONDS = 45.0
_last_refresh: dict[tuple[str, str], float] = {}
_semaphore = asyncio.Semaphore(MAX_CONCURRENT_DOWNLOADS)


def _yf_download(symbol: str, interval: str, days: int) -> pd.DataFrame:
    """Blocking yfinance download for one NSE symbol (run via to_thread).

    Args:
        symbol: NSE ticker without suffix (".NS" is appended).
        interval: yfinance interval, e.g. "5m" or "1d".
        days: Calendar-day lookback.

    Returns:
        OHLCV frame in the canonical store schema (empty when yfinance has
        nothing for the ticker).
    """
    df = yf.download(
        f"{symbol}.NS",
        period=f"{days}d",
        interval=interval,
        progress=False,
        auto_adjust=False,
        threads=False,
    )
    if df is None or df.empty:
        return pd.DataFrame()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
    idx = pd.DatetimeIndex(df.index)
    # yfinance returns tz-naive indexes for DAILY data — localize, don't
    # convert (intraday comes tz-aware and is converted). Don't regress this.
    idx = idx.tz_localize("Asia/Kolkata") if idx.tz is None else idx.tz_convert("Asia/Kolkata")
    df.index = idx
    df.index.name = "ts"
    return df.dropna().sort_index()


async def _fetch_one(symbol: str, interval: str, days: int) -> pd.DataFrame:
    """Fetch one symbol with the shared semaphore and simple retries.

    Args:
        symbol: NSE ticker.
        interval: Candle interval.
        days: Calendar-day lookback.

    Returns:
        OHLCV frame (empty after exhausting retries).
    """
    async with _semaphore:
        for attempt in range(RETRIES + 1):
            try:
                return await asyncio.to_thread(_yf_download, symbol, interval, days)
            except Exception as exc:
                logger.warning("fetch %s %s failed (attempt %d): %s", symbol, interval, attempt + 1, exc)
                await asyncio.sleep(1.0 * (attempt + 1))
    return pd.DataFrame()


async def fetch_history(symbols: list[str], interval: str, days: int) -> dict[str, pd.DataFrame]:
    """Fetch historical candles for many symbols concurrently.

    Args:
        symbols: NSE tickers without suffix.
        interval: Candle interval, e.g. "5m" or "1d".
        days: Calendar-day lookback.

    Returns:
        Symbol -> OHLCV frame; symbols with no data are omitted entirely.
    """
    frames = await asyncio.gather(*(_fetch_one(s, interval, days) for s in symbols))
    return {symbol: df for symbol, df in zip(symbols, frames) if not df.empty}


def _interval_to_timedelta(interval: str) -> pd.Timedelta:
    """Approximate bar width for a yfinance interval string."""
    try:
        return pd.Timedelta(interval.replace("m", "min"))
    except ValueError:
        return pd.Timedelta("5min")


def _should_topup(df: pd.DataFrame, interval: str) -> bool:
    """Whether stored intraday candles are stale enough to warrant a refetch.

    True only when newer data plausibly exists — i.e. the market is open now
    (candles forming live) or it's a weekday session we have no bar for yet.
    Stays False after hours and on weekends so we don't poll yfinance for data
    that cannot have changed.

    Args:
        df: Currently stored (non-empty) frame.
        interval: Candle interval.

    Returns:
        True to refetch a short recent window and upsert.
    """
    from app.data.live import is_market_open  # local import: avoid an import cycle

    last = df.index[-1]
    now = pd.Timestamp.now(tz=last.tz)
    if now - last <= _interval_to_timedelta(interval):
        return False  # we already hold the latest possible bar
    if is_market_open():
        return True  # live candles are forming right now
    # Market closed: only worth a fetch if a weekday session has run since our
    # last bar (e.g. app opened midday with yesterday's data and a feed gap).
    return last.date() < now.date() and now.weekday() < 5 and now.time() >= settings.market_open


async def ensure_history(symbol: str, interval: str = settings.candle_interval) -> pd.DataFrame:
    """Return stored candles, backfilling on a miss and topping up when stale.

    Lets any searched ticker chart/trade — not just the 10-symbol universe — and
    keeps the chart current intraday: when the stored candles trail the live
    session, a short recent window is refetched from yfinance and upserted
    (idempotent, so older history is preserved). Throttled per symbol+interval.

    Args:
        symbol: NSE ticker.
        interval: Candle interval (default the working interval).

    Returns:
        Stored OHLCV frame (still empty when yfinance has nothing).
    """
    df = load_candles(symbol, interval)
    if df.empty:
        fetched = await fetch_history([symbol], interval, settings.history_days)
        if symbol in fetched:
            save_candles(symbol, interval, fetched[symbol])
            df = load_candles(symbol, interval)
            logger.info("Backfilled %d %s candles for %s on first request", len(df), interval, symbol)
        return df

    key = (symbol, interval)
    throttled = time.time() - _last_refresh.get(key, 0.0) < REFRESH_THROTTLE_SECONDS
    if not throttled and _should_topup(df, interval):
        _last_refresh[key] = time.time()
        fetched = await fetch_history([symbol], interval, INTRADAY_REFRESH_DAYS)
        if symbol in fetched:
            added = save_candles(symbol, interval, fetched[symbol]) - len(df)
            df = load_candles(symbol, interval)
            if added > 0:
                logger.info("Topped up %s %s with %d fresh candle(s)", symbol, interval, added)
    return df
