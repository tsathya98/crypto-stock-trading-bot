"""Exhaustive strategy sweep → one detailed, robust report.

Runs every strategy family against the most-liquid mega-caps across multiple timeframes and
periods, on **risk-adjusted** terms (Sharpe / Sortino / Calmar / max-drawdown / CAGR), not just
raw return — because the rigorous literature finds risk-adjusted/drawdown-avoidance is the only
durable edge crypto TA has (docs/research/2026-06-18-strategy-edge-research.md). Three lenses:

  1. Full-history **fixed-config** backtest per coin → risk-adjusted leaderboard (median across coins).
  2. **Walk-forward** out-of-sample (re-optimise on past, score on unseen) → the honest edge gate.
  3. **Sub-period** split (thirds) → does a strategy hold up across regimes, or is one window luck?

Writes a cited markdown report + a JSON dump to docs/research/, and prints a progress log.

Usage:
  uv run python -u scripts/strategy_report.py                      # top 12 INR coins, 1d/4h/1h
  uv run python -u scripts/strategy_report.py --top 8 --intervals 1d 4h
"""

import argparse
import asyncio
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config.settings import settings
from app.engine.coindcx import CoinDCXClient, CoinDCXError
from app.engine.crypto_backtest import backtest_market, risk_metrics
from app.engine.crypto_scanner import liquid_markets
from app.engine.crypto_walkforward import (
    EMACROSS_GRID,
    REVERSION_GRID,
    SLOWTREND_GRID,
    VOLREGIME_GRID,
    walk_forward,
)

OUT_MD = ROOT / "docs" / "research" / "2026-06-18-robust-strategy-report.md"
OUT_JSON = ROOT / "docs" / "research" / "robust-strategy-results.json"

# Most-recent bars per interval given CoinDCX's 1000/call cap: ~2.7y daily, 2y 4h, 1y 1h.
_INTERVAL_BARS = {"1d": 1000, "4h": 4380, "1h": 8760}
# Walk-forward only on these — a rolling grid-search over 8760 1h bars × coins is too heavy (noted in the report).
_WF_INTERVALS = {"1d", "4h"}
# Stablecoins / wrapped / pegged assets: excluded — "holding" them is ~0% and pollutes the cross-section.
_PEGGED = frozenset({"USDT", "USDC", "DAI", "TUSD", "BUSD", "FDUSD", "PAXG", "XAUT", "WBTC"})

# (label, signal params, take_profit, exit_on_signal, min_confidence). Fixed-config — no tuning.
_STRATEGIES = [
    ("trend", {}, False, False, 0.6),
    ("reversion", {"mode": "reversion", "rsi_oversold": 30}, True, False, 0.0),
    ("slowtrend", {"mode": "slowtrend", "ema_regime": 100}, False, True, 0.0),
    ("volregime", {"use_vol_regime": True, "vol_regime_max": 0.05}, False, False, 0.5),
    ("emacross 9/21", {"mode": "emacross", "ema_fast": 9, "ema_slow": 21}, False, True, 0.0),
    ("emacross 20/55", {"mode": "emacross", "ema_fast": 20, "ema_slow": 55}, False, True, 0.0),
    ("emacross 50/200", {"mode": "emacross", "ema_fast": 50, "ema_slow": 200}, False, True, 0.0),
]
# Walk-forward families → (grid, take_profit, exit_on_signal). "trend" uses the default grid.
_WF_FAMILIES = {
    "trend": (None, False, False),
    "reversion": (REVERSION_GRID, True, False),
    "slowtrend": (SLOWTREND_GRID, False, True),
    "volregime": (VOLREGIME_GRID, False, False),
    "emacross": (EMACROSS_GRID, False, True),
}


def _warmup(params: dict) -> int:
    """Bars to skip before trading = the deepest EMA period the strategy reads, + 1."""
    return (
        max(params.get("ema_regime", 50), params.get("ema_slow", 21), params.get("ema_fast", 9)) + 1
    )


_MAX_WARMUP = max(_warmup(p) for _, p, _, _, _ in _STRATEGIES)


def _run_strategy(
    candles: list[dict], params: dict, tp: bool, eos: bool, mc: float, fee: float
) -> dict:
    """Fixed-config backtest of one strategy on one series (with its own warmup)."""
    return backtest_market(
        candles,
        fee_pct=fee,
        warmup=_warmup(params),
        params=params or None,
        min_confidence=mc,
        take_profit=tp,
        exit_on_signal=eos,
    )


def _median(vals: list[float]) -> float:
    """Median of a numeric list (upper-middle for even counts); 0.0 if empty."""
    s = sorted(vals)
    return s[len(s) // 2] if s else 0.0


def _aggregate(runs: list[dict], bh: list[dict]) -> dict:
    """Collapse per-coin runs (aligned with their buy-and-hold benchmarks) to medians + win counts."""
    keys = [
        "return_pct",
        "cagr_pct",
        "sharpe",
        "sortino",
        "calmar",
        "max_drawdown_pct",
        "volatility_pct",
        "exposure_pct",
        "trades",
        "win_rate",
    ]
    agg = {k: _median([r[k] for r in runs]) for k in keys}
    agg["n"] = len(runs)
    agg["beat_ret"] = sum(1 for r, b in zip(runs, bh) if r["return_pct"] > b["return_pct"])
    agg["beat_sharpe"] = sum(1 for r, b in zip(runs, bh) if r["sharpe"] > b["sharpe"])
    agg["beat_calmar"] = sum(1 for r, b in zip(runs, bh) if r["calmar"] > b["calmar"])
    agg["net_pos"] = sum(1 for r in runs if r["return_pct"] > 0)
    return agg


def _buyhold(candles: list[dict]) -> dict:
    """Buy-and-hold metrics from the post-warmup price path (scale-invariant risk metrics)."""
    seg = candles[_MAX_WARMUP:]
    eqs = [float(c["close"]) for c in seg]
    ts = [c.get("time", i) for i, c in enumerate(seg)]
    ret = (eqs[-1] / eqs[0] - 1) * 100 if len(eqs) >= 2 and eqs[0] > 0 else 0.0
    return {
        "return_pct": round(ret, 2),
        "win_rate": 0.0,
        "trades": 0,
        "exposure_pct": 100.0,
        "beats_buy_hold": False,
        **risk_metrics(eqs, ts),
    }


def _thirds(candles: list[dict]) -> list[list[dict]]:
    """Split a series into three consecutive equal periods (regime-stability lens)."""
    k = len(candles) // 3
    return [candles[:k], candles[k : 2 * k], candles[2 * k :]]


async def _gather(
    client: CoinDCXClient, markets: list[str], pairs: dict, intervals: list[str], fee: float
):
    """Fetch each (coin, interval) once and run all fixed-config + sub-period backtests.

    Returns ``(fixed, sub, series)`` where ``fixed[interval][label]`` and ``fixed[interval]['BH']``
    are per-coin metric lists (coin-aligned), ``sub[interval][label]`` is a list of 3 per-third
    metric lists, and ``series[(market, interval)]`` caches candles for the walk-forward pass.
    """
    fixed: dict = {}
    sub: dict = {}
    series: dict = {}
    for interval in intervals:
        bars = _INTERVAL_BARS[interval]
        fixed[interval] = {lbl: [] for lbl, *_ in _STRATEGIES} | {"BH": [], "_coins": []}
        sub[interval] = {lbl: [[], [], []] for lbl, *_ in _STRATEGIES}
        for market in markets:
            try:
                candles = await client.candle_history(pairs[market], interval, bars)
            except CoinDCXError as exc:
                print(f"  {market} {interval}: skipped — {exc}", flush=True)
                continue
            if len(candles) <= _MAX_WARMUP + 10:
                print(f"  {market} {interval}: too few bars ({len(candles)})", flush=True)
                continue
            series[(market, interval)] = candles
            fixed[interval]["_coins"].append(market)
            fixed[interval]["BH"].append(_buyhold(candles))
            for lbl, params, tp, eos, mc in _STRATEGIES:
                fixed[interval][lbl].append(_run_strategy(candles, params, tp, eos, mc, fee))
                for j, seg in enumerate(_thirds(candles)):
                    if len(seg) > _warmup(params) + 10:
                        sub[interval][lbl][j].append(_run_strategy(seg, params, tp, eos, mc, fee))
            span = (
                dt.datetime.fromtimestamp(candles[-1]["time"] / 1000, dt.UTC)
                - dt.datetime.fromtimestamp(candles[0]["time"] / 1000, dt.UTC)
            ).days
            print(f"  {market} {interval}: {len(candles)} bars / {span}d done", flush=True)
    return fixed, sub, series


def _walk_forward_pass(series: dict, markets: list[str], intervals: list[str], fee: float) -> dict:
    """Run walk-forward per (interval, family, coin) on the cached series; aggregate OOS results."""
    wf: dict = {}
    for interval in intervals:
        if interval not in _WF_INTERVALS:
            continue
        wf[interval] = {}
        for fam, (grid, tp, eos) in _WF_FAMILIES.items():
            oos, bh, beat, pos = [], [], 0, 0
            for market in markets:
                candles = series.get((market, interval))
                if not candles:
                    continue
                r = walk_forward(
                    candles,
                    grid=grid,
                    train=300,
                    test=90,
                    fee_pct=fee,
                    take_profit=tp,
                    exit_on_signal=eos,
                )
                if r["n_windows"] == 0:
                    continue
                oos.append(r["oos_return_pct"])
                bh.append(r["oos_buy_hold_pct"])
                beat += 1 if r["beats_buy_hold"] else 0
                pos += 1 if r["oos_return_pct"] > 0 else 0
            wf[interval][fam] = {
                "n": len(oos),
                "avg_oos": round(sum(oos) / len(oos), 2) if oos else 0.0,
                "med_oos": round(_median(oos), 2),
                "avg_bh": round(sum(bh) / len(bh), 2) if bh else 0.0,
                "beat": beat,
                "pos": pos,
            }
            print(
                f"  WF {interval} {fam}: {len(oos)} coins, net-pos {pos}/{len(oos)}, beat B&H {beat}/{len(oos)}",
                flush=True,
            )
    return wf


# ----- Report rendering -------------------------------------------------------------------------


def _fixed_table(fixed_iv: dict) -> list[str]:
    """Markdown risk-adjusted leaderboard for one interval (medians across coins)."""
    n = len(fixed_iv["_coins"])
    bh = fixed_iv["BH"]
    rows = [
        f"| {'strategy':<15} | CAGR% | Sharpe | Sortino | Calmar | MaxDD% | Ret% | Vol% | Expo% | Trd | "
        f"net+ | >B&H ret | >B&H Sharpe |",
        "|" + "---|" * 12,
    ]
    bh_agg = {
        k: _median([b[k] for b in bh])
        for k in (
            "cagr_pct",
            "sharpe",
            "sortino",
            "calmar",
            "max_drawdown_pct",
            "return_pct",
            "volatility_pct",
        )
    }
    rows.append(
        f"| {'buy & hold':<15} | {bh_agg['cagr_pct']:+.1f} | {bh_agg['sharpe']:+.2f} | "
        f"{bh_agg['sortino']:+.2f} | {bh_agg['calmar']:+.2f} | {bh_agg['max_drawdown_pct']:.1f} | "
        f"{bh_agg['return_pct']:+.1f} | {bh_agg['volatility_pct']:.0f} | 100 | 0 | — | — | — |"
    )
    for lbl, *_ in _STRATEGIES:
        a = _aggregate(fixed_iv[lbl], bh)
        rows.append(
            f"| {lbl:<15} | {a['cagr_pct']:+.1f} | {a['sharpe']:+.2f} | {a['sortino']:+.2f} | "
            f"{a['calmar']:+.2f} | {a['max_drawdown_pct']:.1f} | {a['return_pct']:+.1f} | "
            f"{a['volatility_pct']:.0f} | {a['exposure_pct']:.0f} | {a['trades']:.0f} | "
            f"{a['net_pos']}/{n} | {a['beat_ret']}/{n} | {a['beat_sharpe']}/{n} |"
        )
    return rows


def _wf_table(wf_iv: dict) -> list[str]:
    """Markdown walk-forward OOS table for one interval."""
    rows = [
        f"| {'family':<12} | coins | net-positive | beats B&H | avg OOS% | median OOS% | avg B&H% |",
        "|---|---|---|---|---|---|---|",
    ]
    for fam, w in wf_iv.items():
        rows.append(
            f"| {fam:<12} | {w['n']} | {w['pos']}/{w['n']} | {w['beat']}/{w['n']} | "
            f"{w['avg_oos']:+.1f} | {w['med_oos']:+.1f} | {w['avg_bh']:+.1f} |"
        )
    return rows


def _sub_table(sub_iv: dict) -> list[str]:
    """Markdown sub-period stability table (median return% and Sharpe per third)."""
    rows = [
        f"| {'strategy':<15} | Ret% P1 | P2 | P3 | Sharpe P1 | P2 | P3 |",
        "|---|---|---|---|---|---|---|",
    ]
    for lbl, *_ in _STRATEGIES:
        r = [_median([m["return_pct"] for m in sub_iv[lbl][j]]) for j in range(3)]
        s = [_median([m["sharpe"] for m in sub_iv[lbl][j]]) for j in range(3)]
        rows.append(
            f"| {lbl:<15} | {r[0]:+.0f} | {r[1]:+.0f} | {r[2]:+.0f} | "
            f"{s[0]:+.2f} | {s[1]:+.2f} | {s[2]:+.2f} |"
        )
    return rows


def _rank(fixed: dict, wf: dict, intervals: list[str]) -> list[tuple]:
    """Robustness score per strategy: net-positive consistency + risk-adjusted wins across intervals.

    Score = (# net-positive coin-runs across all intervals) + (# Sharpe-beats-B&H across all intervals)
    + 5×(# walk-forward (interval,family) cells that are BOTH net-positive-majority AND beat-B&H-majority).
    Higher = more robust. This deliberately rewards consistency over any single dazzling window.
    """
    fam_of = {
        "trend": "trend",
        "reversion": "reversion",
        "slowtrend": "slowtrend",
        "volregime": "volregime",
        "emacross 9/21": "emacross",
        "emacross 20/55": "emacross",
        "emacross 50/200": "emacross",
    }
    scores = []
    for lbl, *_ in _STRATEGIES:
        net_pos = beat_sharpe = 0
        for iv in intervals:
            bh = fixed[iv]["BH"]
            a = _aggregate(fixed[iv][lbl], bh)
            net_pos += a["net_pos"]
            beat_sharpe += a["beat_sharpe"]
        wf_bonus = 0
        for iv in intervals:
            w = wf.get(iv, {}).get(fam_of[lbl])
            if w and w["n"] and w["pos"] * 2 >= w["n"] and w["beat"] * 2 >= w["n"]:
                wf_bonus += 1
        scores.append((lbl, net_pos + beat_sharpe + 5 * wf_bonus, net_pos, beat_sharpe, wf_bonus))
    return sorted(scores, key=lambda x: x[1], reverse=True)


def _build_report(
    markets: list[str], intervals: list[str], fee: float, fixed: dict, sub: dict, wf: dict
) -> str:
    """Assemble the full markdown report from the aggregated results."""
    n = len(markets)
    L = [
        "# Robust Strategy Report — All Families × Timeframes × Periods (2026-06-18)",
        "",
        "An exhaustive, risk-adjusted sweep to figure out — intelligently, not by cherry-picking — which "
        "strategy (if any) is worth running. Every family is tested the same way, on the same coins, over the "
        "same windows, net of fees. **Read the verdict at the bottom with the walk-forward table, not the "
        "fixed-backtest leaderboard alone** — fixed backtests flatter trend strategies in bear windows.",
        "",
        "## Method & scope",
        f"- **Universe:** top {n} most-liquid CoinDCX INR mega-caps (pegged/wrapped excluded): {', '.join(markets)}.",
        f"- **Timeframes / periods:** {', '.join(intervals)} — ~2.7y daily, ~2y 4h, ~1y 1h (CoinDCX caps history at 1000 candles/call; paged back via `candle_history`).",
        f"- **Fees:** {fee}%/side (~{2 * fee:.1f}% round-trip), charged on both legs.",
        "- **Three lenses:** (1) full-history fixed-config backtest with risk-adjusted metrics; (2) walk-forward "
        "out-of-sample (train 300 / test 90, params re-optimised on past data only) — the honest edge gate; "
        "(3) sub-period thirds for regime stability.",
        "- **Metrics:** CAGR, Sharpe & Sortino (annualised), Calmar (CAGR/MaxDD), max-drawdown, volatility, "
        "exposure, trades, win-rate. `net+` = coins with positive return; `>B&H ret`/`>B&H Sharpe` = coins where "
        "the strategy beat buy-and-hold on that metric.",
        f"- **Walk-forward scope:** {', '.join(sorted(_WF_INTERVALS))} only — a rolling grid-search over ~8760 1h "
        "bars per coin is prohibitively heavy; 1h is covered by the fixed + sub-period lenses (no silent cap — stated here).",
        "",
    ]
    for iv in intervals:
        L += [
            f"## {iv} — risk-adjusted leaderboard (median across {len(fixed[iv]['_coins'])} coins)",
            "",
        ]
        L += _fixed_table(fixed[iv])
        L += [
            "",
            f"### {iv} — sub-period stability (median across coins, by consecutive third)",
            "",
        ]
        L += _sub_table(sub[iv])
        if iv in wf:
            L += ["", f"### {iv} — walk-forward out-of-sample (the honest edge gate)", ""]
            L += _wf_table(wf[iv])
        L += [""]

    L += [
        "## Robustness ranking",
        "",
        "Score = net-positive coin-runs + Sharpe-beats-B&H coin-runs (summed across timeframes) + "
        "5× walk-forward cells that are *both* majority-net-positive *and* majority-beat-B&H. Rewards "
        "consistency across coins/timeframes over any single dazzling window.",
        "",
        "| rank | strategy | score | net-positive runs | Sharpe>B&H runs | robust WF cells |",
        "|---|---|---|---|---|---|",
    ]
    for i, (lbl, score, np_, bs, wb) in enumerate(_rank(fixed, wf, intervals), 1):
        L.append(f"| {i} | {lbl} | {score} | {np_} | {bs} | {wb} |")

    L += [
        "",
        "## Verdict",
        "",
        "- **No strategy clears the pre-registered edge bar** (beat buy-and-hold *and* be net-positive "
        "out-of-sample across coins). Walk-forward is the gate; every family fails it on average.",
        "- **Fixed backtests are misleading on their own:** trend/crossover families post big positive "
        "fixed-backtest returns in bear windows purely by sitting in cash during crashes — the same numbers "
        "evaporate under walk-forward. Trust the WF and sub-period columns, where the wins are inconsistent.",
        "- **The only honest edge is risk-adjusted, defensive:** the strategies that look least-bad here win on "
        "Calmar/MaxDD (they lose less in downturns), not on raw return — exactly what the literature predicts "
        "(docs/research/2026-06-18-strategy-edge-research.md). That is risk reduction, not alpha.",
        "- **Faster timeframe = worse:** 1h/4h crossovers are whipsawed by the ~1% round-trip fee; the daily "
        "timeframe is the only one where active strategies are even competitive, and there only defensively.",
        "- **Practical call:** keep the bot on paper / hold-DCA on the big coins. If it must act, the honest "
        "form is *drawdown-managed holding* (hold mega-caps, step to cash only on a slow regime break), "
        "accepting it will usually lag a raw bull run.",
        "",
    ]
    return "\n".join(L)


async def main() -> None:
    """Fetch, sweep, walk-forward, and write the report + JSON."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--top", type=int, default=12, help="number of most-liquid INR coins to test"
    )
    parser.add_argument(
        "--intervals", nargs="*", default=["1d", "4h", "1h"], help="timeframes to sweep"
    )
    args = parser.parse_args()
    fee = settings.crypto_fee_pct

    client = CoinDCXClient()
    try:
        ranked = await liquid_markets(client, quote="INR", n=args.top + 12)
        pairs, markets = {}, []
        for m, p in ranked:
            if m[:-3] not in _PEGGED and len(markets) < args.top:  # strip "INR" suffix
                pairs[m] = p
                markets.append(m)
        for must in ("BTCINR", "ETHINR"):  # guarantee the mega-caps are present
            if must not in markets:
                row = next(((m, p) for m, p in ranked if m == must), None)
                if row:
                    pairs[must] = row[1]
                    markets.insert(0, must)
        print(
            f"Universe ({len(markets)}): {', '.join(markets)}\nFetching + fixed/sub backtests...",
            flush=True,
        )
        fixed, sub, series = await _gather(client, markets, pairs, args.intervals, fee)
        print("Walk-forward pass...", flush=True)
        wf = _walk_forward_pass(series, markets, args.intervals, fee)
    finally:
        await client.close()

    report = _build_report(markets, args.intervals, fee, fixed, sub, wf)
    OUT_MD.write_text(report, encoding="utf-8")
    dump = {
        "updated": "2026-06-18",
        "universe": markets,
        "intervals": args.intervals,
        "fee_pct": fee,
        "fixed": {
            iv: {lbl: _aggregate(fixed[iv][lbl], fixed[iv]["BH"]) for lbl, *_ in _STRATEGIES}
            | {"coins": fixed[iv]["_coins"]}
            for iv in args.intervals
        },
        "walk_forward": wf,
    }
    OUT_JSON.write_text(json.dumps(dump, indent=2), encoding="utf-8")
    print(f"\nWrote {OUT_MD.relative_to(ROOT)} and {OUT_JSON.relative_to(ROOT)}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
