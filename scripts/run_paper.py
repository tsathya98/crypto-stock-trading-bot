"""Run a paper-trading session replaying one stored trading day.

Usage:  python scripts/run_paper.py [--day 2026-06-05] [--speed 60]
Defaults to the most recent stored trading day. speed=60 means a 5-minute
candle arrives every 5 seconds; speed=1 replays in true real time.
"""

import argparse
import asyncio
import logging
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config.instruments import INSTRUMENTS
from app.config.settings import settings
from app.data.store import load_candles
from app.engine.paper import run_paper_day

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def latest_stored_day(symbols: list[str], interval: str) -> date | None:
    """Find the most recent trading date present in the candle store.

    Args:
        symbols: Universe to scan.
        interval: Candle interval, e.g. "5m".

    Returns:
        Latest date with stored candles, or None if the store is empty.
    """
    latest = None
    for symbol in symbols:
        df = load_candles(symbol, interval)
        if not df.empty:
            day = df.index.max().date()
            latest = day if latest is None or day > latest else latest
    return latest


async def main() -> None:
    """Parse args, pick the replay day, and run the paper session."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--day", type=date.fromisoformat, default=None)
    parser.add_argument("--speed", type=float, default=60.0)
    args = parser.parse_args()

    symbols = list(INSTRUMENTS)
    day = args.day or latest_stored_day(symbols, settings.candle_interval)
    if day is None:
        print("No stored candles - run scripts/fetch_history.py first.")
        return
    print(f"Paper trading replay of {day} at {args.speed}x speed...")
    engine = await run_paper_day(symbols, day, args.speed)
    print(f"\nSession done. Day P&L: Rs {engine.risk.day_pnl:,.2f}, trades: {len(engine.broker.trades)}")
    print("View live state at http://127.0.0.1:8000 (API) / streamlit run dashboard/app.py")


if __name__ == "__main__":
    asyncio.run(main())
