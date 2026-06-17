"""Collect live candles from InvestRight LTP polling during market hours.

Usage:  python scripts/collect_live.py [--interval 5m] [--poll 5]
Requires a valid access token (run scripts/ir_login.py first). Resolves the
universe's security ids from the security master, then polls until market
close, storing finished candles into the same Parquet store the backtester
and paper trader read.
"""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config.instruments import INSTRUMENTS
from app.config.settings import settings
from app.data.collector import collect_live
from app.data.live import resolve_security_ids

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


async def main() -> None:
    """Resolve the universe and run the live collector until market close."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval", default=settings.candle_interval)
    parser.add_argument("--poll", type=float, default=5.0)
    args = parser.parse_args()

    symbol_tokens = await resolve_security_ids(list(INSTRUMENTS))
    if not symbol_tokens:
        print("No symbols resolved - check the security master output above.")
        return
    print(f"Collecting {args.interval} candles for {len(symbol_tokens)} symbols until "
          f"{settings.market_close.strftime('%H:%M')} IST (poll every {args.poll}s)...")
    await collect_live(symbol_tokens, args.interval, args.poll)
    print("Done - candles stored. They feed backtests and paper replays like any other data.")


if __name__ == "__main__":
    asyncio.run(main())
