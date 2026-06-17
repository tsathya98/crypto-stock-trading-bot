"""Run a backtest over all stored candles and print the metrics.

Usage:  python scripts/run_backtest.py [--interval 5m]
"""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config.instruments import INSTRUMENTS
from app.config.settings import settings
from app.engine.backtester import run_backtest

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


async def main() -> None:
    """Run the backtest and print metrics plus the artifact directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval", default=settings.candle_interval)
    args = parser.parse_args()

    result = await run_backtest(list(INSTRUMENTS), args.interval)
    print("\n=== Backtest metrics ===")
    for key, value in result.metrics.items():
        print(f"{key:>18}: {value}")
    if result.run_dir:
        print(f"\nArtifacts saved to {result.run_dir}")


if __name__ == "__main__":
    asyncio.run(main())
