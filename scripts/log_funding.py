"""Forward-collect CoinDCX perpetual funding rates — the honest way to unblock edge-hunt #6.

CoinDCX exposes only a *real-time* funding snapshot, no history, so funding-as-a-directional
-signal can't be backtested today. This appends one timestamped snapshot per run to
``data/crypto/funding.jsonl``; scheduled every few hours it accumulates the history a future
walk-forward needs. Until weeks of data exist, #6 stays BLOCKED in the ledger — this is the
no-data-snooping route to eventually testing it for real.

Usage:
  uv run python scripts/log_funding.py        # append one snapshot now
  # then schedule every ~4h (Windows Task Scheduler) to build history
"""

import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config.settings import settings
from app.engine.coindcx import CoinDCXClient

FUNDING_LOG = settings.data_dir / "crypto" / "funding.jsonl"


async def main() -> None:
    """Fetch the current funding snapshot and append it as one JSONL record."""
    client = CoinDCXClient()
    try:
        rates = await client.funding_rates()
    finally:
        await client.close()
    FUNDING_LOG.parent.mkdir(parents=True, exist_ok=True)
    with FUNDING_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"ts": int(time.time() * 1000), "rates": rates}) + "\n")
    print(f"[funding] logged {len(rates)} markets -> {FUNDING_LOG}")


if __name__ == "__main__":
    asyncio.run(main())
