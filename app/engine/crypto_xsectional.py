"""Cross-sectional rotation — hold the strongest coins, rotate. (Edge-hunt #1.)

A structurally different mechanism from per-coin timing (``crypto_signal`` /
``crypto_backtest``): instead of asking "is *this* coin a buy?", it ranks the whole
universe by trailing momentum each period and holds the top few equal-weight, rotating
as the ranking changes. If any edge exists, it comes from **relative strength across
coins**, not from timing a single market.

Pure and deterministic (no network). The honest benchmark is **equal-weight buy-and-hold
of the same universe** — beating that (net of fees, out-of-sample) is the bar; otherwise
the rotation is just churning fees for nothing.
"""

from itertools import product

# Rotation parameter grid for the walk-forward optimiser.
ROTATION_GRID: dict[str, list] = {
    "lookback": [14, 30, 60],  # trailing-return ranking window (bars)
    "hold_top": [1, 2, 3],  # how many top coins to hold equal-weight
    "rebalance_every": [7, 14],  # bars between re-rankings
}


def _closes_aligned(
    candles_by_market: dict[str, list[dict]],
) -> tuple[list[str], dict[str, list[float]], int]:
    """Align all markets to a common length (trimmed from the most-recent end).

    Args:
        candles_by_market: ``{market: [candle dicts oldest-first]}``.

    Returns:
        ``(markets_sorted, {market: closes}, n)`` where every close series has length ``n``.
    """
    markets = sorted(candles_by_market)
    n = min(len(candles_by_market[m]) for m in markets)
    closes = {m: [float(c["close"]) for c in candles_by_market[m][-n:]] for m in markets}
    return markets, closes, n


def backtest_rotation(
    candles_by_market: dict[str, list[dict]],
    *,
    lookback: int = 30,
    hold_top: int = 2,
    rebalance_every: int = 7,
    fee_pct: float = 0.5,
    start_cash: float = 1000.0,
    warmup: int | None = None,
) -> dict:
    """Replay a momentum-rotation portfolio over aligned multi-coin candles.

    Every ``rebalance_every`` bars (after ``warmup``), rank markets by their trailing
    ``lookback``-bar return and hold the top ``hold_top`` with **positive** momentum,
    equal-weight (all-cash when none qualify). Rotation only trades when the held set
    changes, charging ``fee_pct`` on both the liquidation and the re-purchase.

    Args:
        candles_by_market: ``{market: [OHLCV dicts oldest-first]}`` (aligned to common length).
        lookback: Trailing-return ranking window in bars.
        hold_top: Number of top-ranked coins to hold equal-weight.
        rebalance_every: Bars between re-rankings.
        fee_pct: Per-side fee % charged on each leg of a rotation.
        start_cash: Starting quote-currency cash.
        warmup: Bars to skip before trading (defaults to ``lookback + 1``).

    Returns:
        ``{periods, rebalances, return_pct, universe_hold_pct, beats_hold,
        max_drawdown_pct, equity}`` — ``universe_hold_pct`` is equal-weight
        buy-and-hold of the whole universe over the same span (the benchmark to beat).
    """
    markets, closes, n = _closes_aligned(candles_by_market)
    warmup = warmup if warmup is not None else lookback + 1
    cash = start_cash
    holdings: dict[str, float] = {}
    current: list[str] = []
    equity: list[float] = []
    rebalances = 0

    for i in range(n):
        equity.append(round(cash + sum(holdings[m] * closes[m][i] for m in holdings), 2))
        if i < warmup or (i - warmup) % rebalance_every != 0:
            continue
        scores = {m: closes[m][i] / closes[m][i - lookback] - 1 for m in markets}
        target = [
            m
            for m in sorted(markets, key=lambda x: scores[x], reverse=True)[:hold_top]
            if scores[m] > 0
        ]
        if target == current:
            continue
        for m in list(holdings):  # liquidate to cash (fee)
            cash += holdings[m] * closes[m][i] * (1 - fee_pct / 100)
        holdings = {}
        if target:  # buy new set equal-weight (fee)
            alloc = cash / len(target)
            holdings = {m: (alloc * (1 - fee_pct / 100)) / closes[m][i] for m in target}
            cash = 0.0
        current, rebalances = target, rebalances + 1

    final = cash + sum(holdings[m] * closes[m][-1] for m in holdings)
    universe_hold = sum(closes[m][-1] / closes[m][warmup] for m in markets) / len(markets)
    peak, maxdd = (equity[0] if equity else start_cash), 0.0
    for v in equity:
        peak = max(peak, v)
        maxdd = max(maxdd, (peak - v) / peak * 100 if peak > 0 else 0.0)
    return_pct = (final / start_cash - 1) * 100
    universe_hold_pct = (universe_hold - 1) * 100
    return {
        "periods": n,
        "rebalances": rebalances,
        "return_pct": round(return_pct, 2),
        "universe_hold_pct": round(universe_hold_pct, 2),
        "beats_hold": return_pct > universe_hold_pct,
        "max_drawdown_pct": round(maxdd, 2),
        "equity": equity,
    }


def walk_forward_rotation(
    candles_by_market: dict[str, list[dict]],
    *,
    grid: dict[str, list] | None = None,
    train: int = 200,
    test: int = 40,
    step: int | None = None,
    fee_pct: float = 0.5,
    start_cash: float = 1000.0,
) -> dict:
    """Walk-forward the rotation: optimise params in-sample, score out-of-sample.

    Same honest protocol as the single-market harness — grid-search on a train slice,
    apply the winner to the next unseen test slice, compound out-of-sample. The
    benchmark compounded alongside is equal-weight buy-and-hold of the universe.

    Args:
        candles_by_market: ``{market: [OHLCV dicts oldest-first]}``.
        grid: Rotation parameter grid (defaults to ``ROTATION_GRID``).
        train: In-sample bars per window.
        test: Out-of-sample bars per window (also the default roll step).
        step: Bars to advance each window (defaults to ``test``).
        fee_pct: Per-side fee %.
        start_cash: Notional starting cash per slice.

    Returns:
        ``{n_windows, oos_return_pct, oos_universe_hold_pct, oos_rebalances,
        beats_hold, windows}``.
    """
    grid = grid or ROTATION_GRID
    combos = [dict(zip(grid, vals)) for vals in product(*grid.values())]
    step = step or test
    _, _, n = _closes_aligned(candles_by_market)
    warmup = max(grid["lookback"]) + 1

    def _slice(lo: int, hi: int) -> dict[str, list[dict]]:
        return {m: candles_by_market[m][-n:][lo:hi] for m in candles_by_market}

    windows: list[dict] = []
    eq_mult, bh_mult, oos_rebalances = 1.0, 1.0, 0
    start = 0
    while start + train + test <= n:
        train_slice = _slice(start, start + train)
        best_combo, best_m = max(
            (
                (
                    c,
                    backtest_rotation(
                        train_slice, **c, fee_pct=fee_pct, start_cash=start_cash, warmup=warmup
                    ),
                )
                for c in combos
            ),
            key=lambda cm: cm[1]["return_pct"],
        )
        test_slice = _slice(
            start + train - warmup, start + train + test
        )  # warmup prefix + test bars
        tm = backtest_rotation(
            test_slice, **best_combo, fee_pct=fee_pct, start_cash=start_cash, warmup=warmup
        )
        eq_mult *= 1 + tm["return_pct"] / 100
        bh_mult *= 1 + tm["universe_hold_pct"] / 100
        oos_rebalances += tm["rebalances"]
        windows.append(
            {
                "start": start,
                "params": best_combo,
                "train_return_pct": best_m["return_pct"],
                "test_return_pct": tm["return_pct"],
                "test_universe_hold_pct": tm["universe_hold_pct"],
            }
        )
        start += step

    oos_return = (eq_mult - 1) * 100
    oos_hold = (bh_mult - 1) * 100
    return {
        "n_windows": len(windows),
        "oos_return_pct": round(oos_return, 2),
        "oos_universe_hold_pct": round(oos_hold, 2),
        "oos_rebalances": oos_rebalances,
        "beats_hold": oos_return > oos_hold,
        "windows": windows,
    }
