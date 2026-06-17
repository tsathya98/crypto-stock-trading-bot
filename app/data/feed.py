"""Candle feeds: time-merged iteration (backtest) and paced replay (paper).

Both feeds read the Parquet store and emit the same ``Candle`` objects, so the
TradingEngine is oblivious to which mode is driving it.
"""

import asyncio
import heapq
from collections.abc import AsyncIterator, Iterator
from datetime import date

from app.data.models import Candle
from app.data.store import load_candles


def _symbol_candles(symbol: str, interval: str) -> list[Candle]:
    """Stored candles for one symbol as Candle objects, oldest first.

    Args:
        symbol: NSE ticker.
        interval: Candle interval.

    Returns:
        Candle list (empty when nothing is stored).
    """
    df = load_candles(symbol, interval)
    return [
        Candle(symbol, ts.to_pydatetime(), float(r.open), float(r.high),
               float(r.low), float(r.close), float(r.volume))
        for ts, r in df.iterrows()
    ]


def merged_candles(symbols: list[str], interval: str) -> Iterator[Candle]:
    """Iterate all stored candles for the symbols in global time order.

    Drives the backtester: every candle across every symbol arrives in the
    same chronological sequence the market produced them.

    Args:
        symbols: NSE tickers to include.
        interval: Candle interval, e.g. "5m".

    Yields:
        Candle objects ordered by timestamp across all symbols.
    """
    streams = [_symbol_candles(symbol, interval) for symbol in symbols]
    yield from heapq.merge(*streams, key=lambda c: c.ts)


async def replay_feed(
    symbols: list[str], interval: str, day: date, speed: float = 60.0
) -> AsyncIterator[Candle]:
    """Replay one stored trading day, paced to the requested speed.

    Args:
        symbols: NSE tickers to include.
        interval: Candle interval, e.g. "5m".
        day: Trading date to replay.
        speed: Acceleration factor — 60 means a 5-minute candle arrives every
            5 seconds; 1 replays in true real time.

    Yields:
        Candle objects for that day in time order, with wall-clock gaps of
        (market gap / speed) between distinct timestamps.
    """
    prev_ts = None
    for candle in merged_candles(symbols, interval):
        if candle.ts.date() != day:
            continue
        if prev_ts is not None and candle.ts > prev_ts:
            await asyncio.sleep((candle.ts - prev_ts).total_seconds() / max(speed, 1e-9))
        prev_ts = candle.ts
        yield candle
