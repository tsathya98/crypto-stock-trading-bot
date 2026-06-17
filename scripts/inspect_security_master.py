"""Dump the InvestRight security-master schema and look up tickers in it.

The CSV header layout isn't documented anywhere, so this is how we learn the
real column names + how a symbol like ``M&M`` is actually stored — which is
what ``app/data/live.py:resolve_from_master`` needs to map a ticker to the
security_id used for live orders.

Run it with a valid daily token (``uv run python scripts/ir_login.py``) from a
whitelisted IP:

    uv run python scripts/inspect_security_master.py M&M GMRAIRPORT RELIANCE

For each query it prints every column whose value equals the ticker (and a few
"contains" hits), with the full matching rows, so the mapping can be made exact.
"""

import asyncio
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd

from app.data.live import resolve_from_master
from app.engine.investright import InvestRightClient, load_access_token

pd.set_option("display.max_columns", None)
pd.set_option("display.width", 200)


def _squash(v: object) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(v).upper())


async def main() -> None:
    """Download the master, print its schema, and locate each queried ticker."""
    queries = [a.upper() for a in sys.argv[1:]] or ["M&M", "RELIANCE", "GMRAIRPORT"]

    client = InvestRightClient(load_access_token())
    try:
        df = await client.security_master()
    finally:
        await client.close()

    print(f"\nSECURITY MASTER: {df.shape[0]} rows x {df.shape[1]} cols")
    print("COLUMNS:", list(df.columns))
    print("\nFirst 3 rows:")
    print(df.head(3).to_string())

    for q in queries:
        print("\n" + "=" * 70)
        print(f"QUERY: {q!r}")
        sq = _squash(q)
        found_any = False
        for col in df.columns:
            colvals = df[col].astype(str)
            exact = df[colvals.str.strip().str.upper() == q]
            squashed = df[colvals.map(_squash) == sq]
            if len(exact) or len(squashed):
                found_any = True
                print(f"  column {col!r}: {len(exact)} exact, {len(squashed)} squashed match(es)")
        if not found_any:
            print("  NOT FOUND in any column by exact/squashed match.")
        # what the resolver would pick today
        print(f"  resolve_from_master -> {resolve_from_master(df, [q])}")


if __name__ == "__main__":
    asyncio.run(main())
