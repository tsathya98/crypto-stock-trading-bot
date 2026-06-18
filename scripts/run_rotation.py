"""Walk-forward a cross-sectional momentum-rotation strategy on real history (edge-hunt #1).

Fetches candles for the N most-liquid quote markets, then walk-forwards a rotation that
each period holds the strongest few coins by trailing momentum — optimising in-sample,
scoring out-of-sample, and comparing to equal-weight buy-and-hold of the same universe.
Pre-registered bar: OOS rotation must beat OOS universe-hold AND be net-positive after fees.

Usage:
  uv run python scripts/run_rotation.py                          # top 10 INR, daily ~1yr
  uv run python scripts/run_rotation.py --top 15 --interval 4h --limit 1000 --verbose
"""

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config.settings import settings
from app.engine.coindcx import CoinDCXClient, CoinDCXError
from app.engine.crypto_scanner import liquid_markets
from app.engine.crypto_xsectional import walk_forward_rotation


async def main() -> None:
    """Fetch the universe's candles, walk-forward the rotation, print the verdict."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--top", type=int, default=10, help="number of most-liquid quote markets in the universe"
    )
    parser.add_argument("--interval", default="1d", help="candle interval")
    parser.add_argument("--limit", type=int, default=400, help="candles per market")
    parser.add_argument("--train", type=int, default=200, help="in-sample bars per window")
    parser.add_argument("--test", type=int, default=40, help="out-of-sample bars per window")
    parser.add_argument("--start-cash", type=float, default=1000.0)
    parser.add_argument("--verbose", action="store_true", help="per-window detail")
    args = parser.parse_args()

    client = CoinDCXClient()
    try:
        universe = await liquid_markets(client, quote=settings.crypto_quote, n=args.top)
        candles_by_market: dict[str, list[dict]] = {}
        for market, pair in universe:
            try:
                candles_by_market[market] = await client.candles(
                    pair, interval=args.interval, limit=args.limit
                )
            except CoinDCXError:
                continue
    finally:
        await client.close()

    print(
        f"Cross-sectional rotation [walk-forward] — {args.interval}, {args.limit} bars, "
        f"train {args.train} / test {args.test}, fee {settings.crypto_fee_pct}%/side\n"
        f"Universe ({len(candles_by_market)}): {', '.join(candles_by_market)}\n"
    )
    wf = walk_forward_rotation(
        candles_by_market,
        train=args.train,
        test=args.test,
        fee_pct=settings.crypto_fee_pct,
        start_cash=args.start_cash,
    )
    if wf["n_windows"] == 0:
        print("Too few aligned bars for train+test — fetch more history or shorten the windows.")
        return

    verdict = "beats universe-hold" if wf["beats_hold"] else "loses to universe-hold"
    if wf["oos_return_pct"] <= 0:
        verdict += " · LOSES MONEY"
    print(
        f"Windows: {wf['n_windows']}   OOS rotation: {wf['oos_return_pct']:+}%   "
        f"OOS universe-hold: {wf['oos_universe_hold_pct']:+}%   "
        f"rebalances: {wf['oos_rebalances']}   ->  {verdict}"
    )
    if args.verbose:
        for w in wf["windows"]:
            p = w["params"]
            print(
                f"    @{w['start']:>4} lookback{p['lookback']} top{p['hold_top']} every{p['rebalance_every']} | "
                f"train {w['train_return_pct']:>7}%  ->  test {w['test_return_pct']:>7}% "
                f"(hold {w['test_universe_hold_pct']:>7}%)"
            )

    passed = wf["beats_hold"] and wf["oos_return_pct"] > 0
    print(
        f"\nPRE-REGISTERED BAR (beat universe-hold AND net-positive, out-of-sample): "
        f"{'PASS — investigate further' if passed else 'FAIL — no edge, do not deploy'}"
    )


if __name__ == "__main__":
    asyncio.run(main())
