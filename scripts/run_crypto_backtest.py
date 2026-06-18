"""Backtest the crypto signal on real CoinDCX history and print the verdict.

Fetches candles for each watchlist market (public API, no auth) and replays them
through the same signal + trailing-stop/target/fee rules the live loop uses, then
prints per-market metrics and whether the strategy beat buy-and-hold. This is the
gate before going live — if it loses to buy-and-hold here, don't run it for real.

Usage:
  uv run python scripts/run_crypto_backtest.py                       # watchlist, 1h, 1000 bars
  uv run python scripts/run_crypto_backtest.py --markets BTCINR ETHINR --interval 5m --limit 500
"""

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config.settings import settings
from app.engine.coindcx import CoinDCXClient, CoinDCXError
from app.engine.crypto_backtest import backtest_market
from app.engine.crypto_trader import pair_for


async def main() -> None:
    """Fetch candles per market, backtest each, and print a metrics table."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--markets", nargs="*", help="markets (default: CRYPTO_WATCHLIST)")
    parser.add_argument("--interval", default="1h", help="candle interval (1m/5m/15m/1h/1d)")
    parser.add_argument("--limit", type=int, default=1000, help="candles to fetch per market")
    parser.add_argument("--start-cash", type=float, default=1000.0)
    args = parser.parse_args()

    markets = args.markets or [
        m.strip().upper() for m in settings.crypto_watchlist.split(",") if m.strip()
    ]
    print(
        f"Backtest — interval {args.interval}, {args.limit} bars, fee {settings.crypto_fee_pct}%/side, "
        f"trail {settings.crypto_atr_trail_mult}×ATR, min_conf {settings.crypto_min_confidence}\n"
    )
    header = f"{'MARKET':<9}{'BARS':>6}{'TRADES':>7}{'WIN%':>6}{'RET%':>8}{'B&H%':>8}{'MAXDD%':>8}  VERDICT"
    print(header)
    print("-" * len(header))

    client = CoinDCXClient()
    try:
        for market in markets:
            try:
                candles = await client.candles(
                    await pair_for(client, market), interval=args.interval, limit=args.limit
                )
                m = backtest_market(
                    candles,
                    fee_pct=settings.crypto_fee_pct,
                    atr_trail_mult=settings.crypto_atr_trail_mult,
                    min_confidence=settings.crypto_min_confidence,
                    start_cash=args.start_cash,
                )
            except CoinDCXError as exc:
                print(f"{market:<9} skipped — {exc}")
                continue
            verdict = "beats B&H" if m["beats_buy_hold"] else "loses to B&H"
            if m["return_pct"] <= 0:
                verdict += " · LOSES MONEY"
            print(
                f"{market:<9}{m['bars']:>6}{m['trades']:>7}{m['win_rate']:>6}"
                f"{m['return_pct']:>8}{m['buy_hold_pct']:>8}{m['max_drawdown_pct']:>8}  {verdict}"
            )
    finally:
        await client.close()

    print(
        "\nNote: net of fees, no slippage modelled. A positive return that still loses to "
        "buy-and-hold means the signal isn't adding value — keep it on paper."
    )


if __name__ == "__main__":
    asyncio.run(main())
