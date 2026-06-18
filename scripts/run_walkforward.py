"""Walk-forward the crypto signal on real CoinDCX history and print the honest verdict.

For each watchlist market it fetches a long candle history, optimises the signal
parameters on rolling in-sample windows, and reports the **out-of-sample** return
(the parameters applied only to bars they were never tuned on) versus buy-and-hold.
This — not a single tuned backtest — is the gate before risking real money: a
strategy that can't beat buy-and-hold out-of-sample will lose on autopilot.

Usage:
  uv run python scripts/run_walkforward.py                                  # 4h, ~166 days, many windows
  uv run python scripts/run_walkforward.py --interval 1d --limit 400 --train 200 --test 40
  uv run python scripts/run_walkforward.py --markets BTCINR --verbose       # per-window detail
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
from app.engine.crypto_trader import pair_for
from app.engine.crypto_walkforward import (
    EMACROSS_GRID,
    REVERSION_GRID,
    SLOWTREND_GRID,
    VOLREGIME_GRID,
    walk_forward,
)

# Strategy family → (grid, take_profit, exit_on_signal). "trend" uses the default grid.
_MODES = {
    "trend": (None, False, False),
    "reversion": (REVERSION_GRID, True, False),
    "slowtrend": (SLOWTREND_GRID, False, True),
    "volregime": (VOLREGIME_GRID, False, False),
    "emacross": (EMACROSS_GRID, False, True),
}


async def main() -> None:
    """Fetch candles per market, walk-forward each, and print an out-of-sample table."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--markets", nargs="*", help="markets (default: CRYPTO_WATCHLIST)")
    parser.add_argument(
        "--top",
        type=int,
        default=0,
        help="instead, walk-forward the N most-liquid quote markets (unbiased multi-coin)",
    )
    parser.add_argument(
        "--mode",
        choices=list(_MODES),
        default="trend",
        help="strategy family: trend (momentum) | reversion | slowtrend (low-turnover) | volregime",
    )
    parser.add_argument("--interval", default="4h", help="candle interval (1m/5m/15m/1h/4h/1d)")
    parser.add_argument("--limit", type=int, default=1000, help="candles to fetch per market")
    parser.add_argument("--train", type=int, default=300, help="in-sample bars per window")
    parser.add_argument("--test", type=int, default=90, help="out-of-sample bars per window")
    parser.add_argument("--start-cash", type=float, default=1000.0)
    parser.add_argument("--verbose", action="store_true", help="print per-window detail")
    args = parser.parse_args()

    client = CoinDCXClient()
    if args.top:
        markets = [
            m for m, _ in await liquid_markets(client, quote=settings.crypto_quote, n=args.top)
        ]
    else:
        markets = args.markets or [
            m.strip().upper() for m in settings.crypto_watchlist.split(",") if m.strip()
        ]
    grid, take_profit, exit_on_signal = _MODES[args.mode]
    print(
        f"Walk-forward [{args.mode}] — {args.interval}, {args.limit} bars, train {args.train} / test {args.test}, "
        f"fee {settings.crypto_fee_pct}%/side, {len(markets)} markets\n"
    )
    header = (
        f"{'MARKET':<9}{'WINDOWS':>8}{'OOS_TRD':>8}{'WIN%':>6}{'OOS_RET%':>10}{'B&H%':>9}  VERDICT"
    )
    print(header)
    print("-" * len(header))

    done: list[dict] = []
    try:
        for market in markets:
            try:
                candles = await client.candle_history(
                    await pair_for(client, market), args.interval, args.limit
                )
                wf = walk_forward(
                    candles,
                    grid=grid,
                    train=args.train,
                    test=args.test,
                    fee_pct=settings.crypto_fee_pct,
                    start_cash=args.start_cash,
                    take_profit=take_profit,
                    exit_on_signal=exit_on_signal,
                )
            except CoinDCXError as exc:
                print(f"{market:<9} skipped — {exc}")
                continue
            if wf["n_windows"] == 0:
                print(f"{market:<9} too few bars for train+test (need > {args.train + args.test})")
                continue
            verdict = "beats B&H" if wf["beats_buy_hold"] else "loses to B&H"
            if wf["oos_return_pct"] <= 0:
                verdict += " · LOSES MONEY"
            print(
                f"{market:<9}{wf['n_windows']:>8}{wf['oos_trades']:>8}{wf['oos_win_rate']:>6}"
                f"{wf['oos_return_pct']:>10}{wf['oos_buy_hold_pct']:>9}  {verdict}"
            )
            done.append(wf)
            if args.verbose:
                for w in wf["windows"]:
                    chosen = " ".join(f"{k}={v}" for k, v in w["params"].items() if k != "mode")
                    print(
                        f"    @{w['start']:>4} {chosen} | "
                        f"train {w['train_return_pct']:>7}%  ->  test {w['test_return_pct']:>7}% "
                        f"(B&H {w['test_buy_hold_pct']:>7}%, {w['test_trades']} trades)"
                    )
    finally:
        await client.close()

    if done:
        beat = sum(1 for w in done if w["beats_buy_hold"])
        made_money = sum(1 for w in done if w["oos_return_pct"] > 0)
        avg_ret = sum(w["oos_return_pct"] for w in done) / len(done)
        avg_bh = sum(w["oos_buy_hold_pct"] for w in done) / len(done)
        print(
            f"\nAcross {len(done)} coins: beat buy-and-hold {beat}/{len(done)}, "
            f"made money {made_money}/{len(done)}, avg OOS {avg_ret:+.2f}% vs avg B&H {avg_bh:+.2f}%."
        )
    print(
        "OOS_RET% compounds the out-of-sample test slices (parameters re-optimised each window "
        "on prior data only). If this can't beat B&H across coins, the logic has no demonstrated edge — keep on paper."
    )


if __name__ == "__main__":
    asyncio.run(main())
