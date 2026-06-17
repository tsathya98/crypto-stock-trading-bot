"""Backfill historical candles for the instrument universe into the store.

Usage:  python scripts/fetch_history.py [--days 55] [--interval 5m]
Uses Angel One SmartAPI when .env credentials exist, else yfinance (delayed).
"""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config.instruments import INSTRUMENTS
from app.config.settings import settings
from app.data.fetcher import fetch_history
from app.data.store import save_candles

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


async def main() -> None:
    """Fetch candles for every instrument and upsert them into the Parquet store."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=settings.history_days)
    parser.add_argument("--interval", default=settings.candle_interval)
    args = parser.parse_args()

    symbols = list(INSTRUMENTS)
    print(f"Fetching {args.days}d of {args.interval} candles for {len(symbols)} symbols...")
    data = await fetch_history(symbols, args.interval, args.days)
    for symbol, df in data.items():
        total = save_candles(symbol, args.interval, df)
        print(f"  {symbol}: +{len(df)} candles fetched, {total} stored")
    missing = set(symbols) - set(data)
    if missing:
        print(f"WARNING - no data for: {', '.join(sorted(missing))}")


if __name__ == "__main__":
    asyncio.run(main())
