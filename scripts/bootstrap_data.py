"""Populate the data/ folder from scratch on a fresh machine.

Usage:  python scripts/bootstrap_data.py [--skip-daily] [--days 55]

One command regenerates everything regenerable under data/:

  1. data/candles/<SYM>_5m.parquet  — ~55 days of 5m candles for the
     10-symbol trading universe (backtests, paper replay, technical scores).
  2. data/candles/<SYM>_1d.parquet  — ~400 days of daily candles for the
     universe (quant_score / Config-page factor readouts).
  3. data/settings.json             — runtime defaults (created on first read).

NOT covered (not regenerable or fetched lazily on use):
  - data/ir_token.json       — run scripts/ir_login.py (needs password + OTP)
  - data/reco/portfolio.json — your paper positions; created on first trade
  - the NSE-wide discovery/quant scan — cached in memory on first request,
    no files needed
"""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config.instruments import INSTRUMENTS
from app.config.runtime import get_runtime
from app.config.settings import settings
from app.data.fetcher import fetch_history
from app.data.store import load_candles, save_candles
from app.reco.quant import DAILY_INTERVAL, DAILY_LOOKBACK_DAYS

logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")


async def backfill(symbols: list[str], interval: str, days: int) -> None:
    """Fetch and store candles for the symbols, printing a per-symbol summary.

    Args:
        symbols: NSE tickers.
        interval: Candle interval ("5m" or "1d").
        days: Calendar-day lookback.
    """
    print(f"\nBackfilling {days}d of {interval} candles for {len(symbols)} symbols...")
    data = await fetch_history(symbols, interval, days)
    for symbol in symbols:
        if symbol in data:
            total = save_candles(symbol, interval, data[symbol])
            print(f"  {symbol:12s} +{len(data[symbol]):5d} fetched  ({total} stored)")
        else:
            print(f"  {symbol:12s} WARNING — yfinance returned nothing")


async def main() -> None:
    """Populate candles (5m + daily) and seed the runtime settings file."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=settings.history_days,
                        help="5m lookback in days (yfinance caps at ~60)")
    parser.add_argument("--skip-daily", action="store_true",
                        help="skip the daily-candle backfill (quant factors)")
    args = parser.parse_args()

    symbols = list(INSTRUMENTS)
    settings.data_dir.mkdir(parents=True, exist_ok=True)

    await backfill(symbols, settings.candle_interval, args.days)
    if not args.skip_daily:
        await backfill(symbols, DAILY_INTERVAL, DAILY_LOOKBACK_DAYS)

    runtime = get_runtime()  # creating/reading seeds data/settings.json defaults
    print(f"\nRuntime settings: {runtime}")

    stored = sorted(p.name for p in (settings.data_dir / "candles").glob("*.parquet"))
    print(f"\ndata/candles/ now holds {len(stored)} files:")
    for name in stored:
        print(f"  {name}")
    sample = load_candles(symbols[0], settings.candle_interval)
    if not sample.empty:
        print(f"\nSanity check — {symbols[0]} 5m: {len(sample)} rows, "
              f"{sample.index[0]} → {sample.index[-1]}")
    print("\nDone. Next steps: scripts/run_backtest.py, or start the API + frontend.")


if __name__ == "__main__":
    asyncio.run(main())
