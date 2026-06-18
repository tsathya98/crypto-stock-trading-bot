"""Head-to-head: do the classic strategies beat just holding the mega-caps?

Fetches a long history (paging past CoinDCX's 1000-candle/call cap) for a basket of
large-cap coins and runs each strategy at **fixed settings** — no in-sample tuning,
because a moving-average crossover has nothing to tune once the pair is fixed — then
prints net-of-fee return next to buy-and-hold for every coin and timeframe.

Covers the crossovers the literature (and the user) keeps asking about — the H4 9/21,
the 20/55, and the 50/200 "golden cross" — plus our live trend signal, slowtrend, and
mean-reversion, so all families are benchmarked the same way over the same window.

Usage:
  uv run python scripts/benchmark_strategies.py                                  # 2y, 1d + 4h, default basket
  uv run python scripts/benchmark_strategies.py --markets BTCINR ETHINR --intervals 1d
  uv run python scripts/benchmark_strategies.py --years 2 --intervals 4h 1d
"""

import argparse
import asyncio
import datetime as dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config.settings import settings
from app.engine.coindcx import CoinDCXClient, CoinDCXError
from app.engine.crypto_backtest import backtest_market
from app.engine.crypto_trader import pair_for

# Candles per day per interval — turns a "years" target into a bar count to page back to.
_BARS_PER_DAY = {
    "1m": 1440,
    "5m": 288,
    "15m": 96,
    "30m": 48,
    "1h": 24,
    "2h": 12,
    "4h": 6,
    "6h": 4,
    "8h": 3,
    "12h": 2,
    "1d": 1,
}

# Default basket: the mega-caps plus a few liquid large alts (skipped silently if not on CoinDCX INR).
_DEFAULT_MARKETS = ["BTCINR", "ETHINR", "SOLINR", "BNBINR", "XRPINR", "ADAINR", "DOGEINR"]

# (label, signal params, take_profit, exit_on_signal, min_confidence). Each runs at fixed
# settings — a benchmark, not a parameter search — so what you see is the strategy's own honest
# expectancy. The crossover/slowtrend/reversion families take every signal (min_conf 0.0); "trend
# (live)" keeps the live 0.6 gate so the table shows the deployed config, not an idealised one.
_STRATEGIES = [
    ("emacross 9/21", {"mode": "emacross", "ema_fast": 9, "ema_slow": 21}, False, True, 0.0),
    ("emacross 20/55", {"mode": "emacross", "ema_fast": 20, "ema_slow": 55}, False, True, 0.0),
    ("emacross 50/200", {"mode": "emacross", "ema_fast": 50, "ema_slow": 200}, False, True, 0.0),
    ("trend (live)", {}, False, False, 0.6),
    ("slowtrend 100", {"mode": "slowtrend", "ema_regime": 100}, False, True, 0.0),
    ("reversion", {"mode": "reversion", "rsi_oversold": 30}, True, False, 0.0),
]


def _warmup(params: dict) -> int:
    """Bars to skip before trading = the deepest EMA period the strategy reads, + 1.

    Args:
        params: A strategy's ``analyze_candles`` parameter overrides.

    Returns:
        The warmup bar count (so the deepest EMA is valid from the first traded bar).
    """
    return (
        max(params.get("ema_regime", 50), params.get("ema_slow", 21), params.get("ema_fast", 9)) + 1
    )


async def main() -> None:
    """Fetch a long history per market and print a fixed-config strategy-vs-B&H table."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--markets", nargs="*", default=_DEFAULT_MARKETS, help="markets to benchmark"
    )
    parser.add_argument(
        "--intervals", nargs="*", default=["1d", "4h"], help="candle intervals to test"
    )
    parser.add_argument("--years", type=float, default=2.0, help="years of history to assemble")
    parser.add_argument("--start-cash", type=float, default=1000.0)
    args = parser.parse_args()
    fee = settings.crypto_fee_pct
    labels = [s[0] for s in _STRATEGIES]
    max_warmup = max(_warmup(s[1]) for s in _STRATEGIES)

    client = CoinDCXClient()
    try:
        for interval in args.intervals:
            target = int(args.years * 365 * _BARS_PER_DAY[interval])
            print(
                f"\n=== {interval} · target {target} bars (~{args.years:g}y) · fee {fee}%/side ==="
            )
            header = f"{'COIN':<8}{'BARS':>6}{'SPAN':>13}{'B&H%':>9}" + "".join(
                f"{lbl:>16}" for lbl in labels
            )
            print(header)
            print("-" * len(header))
            totals = {lbl: [] for lbl in labels}
            bh_all: list[float] = []
            for market in args.markets:
                try:
                    pair = await pair_for(client, market)
                    candles = await client.candle_history(pair, interval, target)
                except CoinDCXError as exc:
                    print(f"{market:<8} skipped — {exc}")
                    continue
                if len(candles) <= max_warmup:
                    print(f"{market:<8} too few bars ({len(candles)})")
                    continue
                ref = float(candles[max_warmup]["close"])  # common post-warmup reference
                bh = (float(candles[-1]["close"]) / ref - 1) * 100  # one fair B&H per coin
                bh_all.append(bh)
                span = (
                    dt.datetime.fromtimestamp(candles[-1]["time"] / 1000, dt.UTC)
                    - dt.datetime.fromtimestamp(candles[0]["time"] / 1000, dt.UTC)
                ).days
                cells = []
                for lbl, params, take_profit, exit_on_signal, min_conf in _STRATEGIES:
                    m = backtest_market(
                        candles,
                        fee_pct=fee,
                        start_cash=args.start_cash,
                        warmup=_warmup(params),
                        params=params or None,
                        min_confidence=min_conf,
                        take_profit=take_profit,
                        exit_on_signal=exit_on_signal,
                    )
                    totals[lbl].append(m["return_pct"])
                    cells.append(f"{m['return_pct']:>+15.1f}")
                print(f"{market:<8}{len(candles):>6}{span:>11}d{bh:>+9.1f}" + "".join(cells))
            if bh_all:
                avg_bh = sum(bh_all) / len(bh_all)
                print("-" * len(header))
                summ = [
                    f"{(sum(v) / len(v)):>+15.1f}" if v else f"{'-':>15}" for v in totals.values()
                ]
                print(f"{'AVG':<8}{'':>6}{'':>13}{avg_bh:>+9.1f}" + "".join(summ))
                beat = [sum(1 for r in v if r > avg_bh) for v in totals.values()]
                pos = [sum(1 for r in v if r > 0) for v in totals.values()]
                n = len(bh_all)
                print(
                    "\n  beat B&H (coins): "
                    + "  ".join(f"{lbl} {b}/{n}" for lbl, b in zip(labels, beat))
                )
                print(
                    "  net-positive    : "
                    + "  ".join(f"{lbl} {p}/{n}" for lbl, p in zip(labels, pos))
                )
    finally:
        await client.close()

    print(
        "\nFixed-config backtest (no tuning). A crossover with nothing to tune that still can't beat "
        "holding the mega-caps net of fees has no edge — exactly the walk-forward verdict, now per-strategy."
    )


if __name__ == "__main__":
    asyncio.run(main())
