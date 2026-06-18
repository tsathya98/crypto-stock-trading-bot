"""Walk-forward analysis — the honest version of "simulate our logic over history".

A single backtest over one year is easy to fool yourself with: tune the knobs
until that one year looks green and you've just memorised the past (overfitting).
Walk-forward fixes that. It rolls a window across the series: **optimise** the
signal parameters on an in-sample *train* slice, then **evaluate the chosen
parameters on the next, unseen *test* slice**, and step forward. Stitching the
out-of-sample test slices together gives a realistic estimate of what re-tuning
+ trading forward would actually have earned — the only backtest that licenses
real money.

Pure and deterministic (no network): hand it candles, get out-of-sample metrics.
"""

from collections.abc import Callable
from itertools import product

from app.engine.crypto_backtest import backtest_market

# Parameter grid searched on each train slice. Keep it small — a wide grid on a
# short window overfits harder, which is the very thing walk-forward guards against.
# ``use_macd``/``use_volume`` let the harness decide if those confirmations earn their keep.
DEFAULT_GRID: dict[str, list] = {
    "ema_regime": [50, 100],  # regime-filter EMA period
    "rsi_buy": [50, 55, 60],  # momentum gate
    "atr_trail_mult": [2.0, 3.0],
    "min_confidence": [0.5, 0.6],
    "use_macd": [False, True],  # require MACD line > signal line
    "use_volume": [False, True],  # require above-average volume
}

# Mean-reversion grid (buy oversold dips, bank the bounce via take-profit). The
# opposite hypothesis to momentum — run with ``take_profit=True``.
REVERSION_GRID: dict[str, list] = {
    "mode": ["reversion"],
    "rsi_oversold": [25, 30, 35],
    "reversion_regime": [False, True],  # buy any oversold dip vs. only dips in an uptrend
    "ema_regime": [50, 100],
    "atr_trail_mult": [2.0, 3.0],
    "min_confidence": [0.4],  # reversion confidence is inherently modest; don't over-gate
}

# Low-turnover trend-following (edge-hunt #5): hold while price is above a long regime
# EMA, exit on the cross — minimal trades so ~1% round-trip fees don't eat the trend.
# Run with ``exit_on_signal=True``; the long EMA is the only real knob.
SLOWTREND_GRID: dict[str, list] = {
    "mode": ["slowtrend"],
    "ema_regime": [50, 100, 150, 200],  # long regime EMA (the trend filter)
    "atr_trail_mult": [3.0],  # unused (slowtrend carries no stop) — kept for the shared signature
    "min_confidence": [0.0],  # take every regime BUY
}

# Volatility-regime gating (edge-hunt #7): the momentum trend, but only allowed to enter
# when ATR/price is below a ceiling (skip high-volatility chaos). A different *conditioning
# variable* (volatility), not another price-direction indicator.
VOLREGIME_GRID: dict[str, list] = {
    "ema_regime": [50, 100],
    "rsi_buy": [50, 55],
    "atr_trail_mult": [2.0, 3.0],
    "min_confidence": [0.5],
    "use_vol_regime": [True],
    "vol_regime_max": [0.02, 0.035, 0.05],  # ATR/price ceiling to trade under
}

# Pure dual-EMA crossover (edge-hunt #9): long while the fast EMA > slow EMA, exit on the
# down-cross — the classic 9/21, 20/55 and 50/200 "golden cross" systems, no RSI/regime/stop.
# Run with ``exit_on_signal=True``; the crossover pair is the only knob (slow EMA sets warmup).
EMACROSS_GRID: dict[str, list] = {
    "mode": ["emacross"],
    "ema_fast": [9, 20, 50],
    "ema_slow": [21, 55, 200],
    "atr_trail_mult": [3.0],  # unused (no stop) — kept for the shared signature
    "min_confidence": [0.0],  # take every crossover
}

# Which grid keys are signal-shape params (passed to analyze_candles) vs execution params.
_SIGNAL_KEYS = {
    "ema_regime",
    "ema_fast",
    "ema_slow",
    "rsi_buy",
    "use_macd",
    "use_volume",
    "mode",
    "rsi_oversold",
    "reversion_regime",
    "use_vol_regime",
    "vol_regime_max",
}


def _run(
    candles: list[dict],
    combo: dict,
    fee_pct: float,
    start_cash: float,
    warmup: int,
    take_profit: bool,
    exit_on_signal: bool,
) -> dict:
    """Backtest one parameter combo, splitting signal params from execution params.

    Args:
        candles: Candle slice to replay.
        combo: One grid point (signal keys + ``atr_trail_mult``/``min_confidence``).
        fee_pct: Per-side fee %.
        start_cash: Starting cash for the slice.
        warmup: Bars to skip before trading.
        take_profit: Honour the signal's target as a take-profit exit (reversion).
        exit_on_signal: Exit on a regime flip rather than a trailing stop (slowtrend).

    Returns:
        The ``backtest_market`` metrics dict for this combo.
    """
    return backtest_market(
        candles,
        params={k: combo[k] for k in combo if k in _SIGNAL_KEYS},
        atr_trail_mult=combo["atr_trail_mult"],
        min_confidence=combo["min_confidence"],
        fee_pct=fee_pct,
        start_cash=start_cash,
        warmup=warmup,
        take_profit=take_profit,
        exit_on_signal=exit_on_signal,
    )


def roll_walk_forward(
    combos: list[dict],
    n_bars: int,
    run: Callable[[int, int, dict], dict],
    *,
    train: int,
    test: int,
    step: int,
    warmup: int,
) -> list[tuple[int, dict, dict, dict]]:
    """Roll a train→test window across a series, optimising in-sample, scoring out-of-sample.

    The shared skeleton behind both the per-coin and cross-sectional walk-forwards: for each
    window, grid-search ``combos`` on the train slice (objective = in-sample ``return_pct``),
    then apply the winning combo to the next, unseen test slice (warmed up with the preceding
    ``warmup`` bars). Callers supply ``run(lo, hi, combo)`` to backtest the ``[lo:hi]`` slice
    however they slice it, and post-process the rows into their own result schema.

    Args:
        combos: All parameter combinations to grid-search on each train slice.
        n_bars: Length of the (aligned) series being rolled over.
        run: ``run(lo, hi, combo) -> metrics dict`` (must contain ``"return_pct"``).
        train: In-sample bars per window.
        test: Out-of-sample bars per window.
        step: Bars to advance the window each iteration.
        warmup: Indicator warmup bars prepended to each test slice.

    Returns:
        One ``(start, best_combo, train_metrics, test_metrics)`` tuple per window.
    """
    rows: list[tuple[int, dict, dict, dict]] = []
    start = 0
    while start + train + test <= n_bars:
        best_combo, best_m = max(
            ((c, run(start, start + train, c)) for c in combos),
            key=lambda cm: cm[1]["return_pct"],
        )
        test_m = run(start + train - warmup, start + train + test, best_combo)
        rows.append((start, best_combo, best_m, test_m))
        start += step
    return rows


def walk_forward(
    candles: list[dict],
    *,
    grid: dict[str, list] | None = None,
    train: int = 300,
    test: int = 90,
    step: int | None = None,
    fee_pct: float = 0.5,
    start_cash: float = 1000.0,
    take_profit: bool = False,
    exit_on_signal: bool = False,
) -> dict:
    """Roll a train→test window across candles, optimising in-sample and scoring out-of-sample.

    Each window: grid-search ``grid`` on the train slice (objective = in-sample
    return), take the best combo, and apply it to the following ``test`` bars
    (warmed up with the preceding bars so indicators are valid from bar one). The
    out-of-sample test returns are **compounded** across windows; buy-and-hold is
    compounded over the same test spans for an apples-to-apples benchmark.

    Args:
        candles: OHLCV dicts, oldest first.
        grid: Parameter grid (defaults to ``DEFAULT_GRID``).
        train: In-sample bars per window.
        test: Out-of-sample bars per window (also the default roll step).
        step: Bars to advance each window (defaults to ``test``, i.e. non-overlapping OOS).
        fee_pct: Per-side fee %.
        start_cash: Notional starting cash per slice (returns are scale-free).
        take_profit: Pass through to the backtest (True for the reversion grid, which
            banks the bounce at its target instead of trailing).
        exit_on_signal: Pass through to the backtest (True for the slowtrend grid, which
            exits on the regime cross instead of a trailing stop).

    Returns:
        ``{n_windows, oos_return_pct, oos_buy_hold_pct, oos_trades, oos_win_rate,
        beats_buy_hold, windows}`` where ``windows`` lists each window's chosen
        params, in-sample return, and out-of-sample return vs buy-and-hold.
    """
    grid = grid or DEFAULT_GRID
    combos = [dict(zip(grid, vals)) for vals in product(*grid.values())]
    step = step or test
    warmup = (
        max(max(grid.get(k, [0])) for k in ("ema_regime", "ema_slow", "ema_fast")) + 1
    )  # deepest EMA in the grid

    def run(lo: int, hi: int, combo: dict) -> dict:
        return _run(candles[lo:hi], combo, fee_pct, start_cash, warmup, take_profit, exit_on_signal)

    windows: list[dict] = []
    eq_mult, bh_mult, oos_trades, oos_wins = 1.0, 1.0, 0, 0
    for start, best_combo, best_m, tm in roll_walk_forward(
        combos, len(candles), run, train=train, test=test, step=step, warmup=warmup
    ):
        eq_mult *= 1 + tm["return_pct"] / 100
        bh_mult *= 1 + tm["buy_hold_pct"] / 100
        oos_trades += tm["trades"]
        oos_wins += tm["wins"]
        windows.append(
            {
                "start": start,
                "params": best_combo,
                "train_return_pct": best_m["return_pct"],
                "test_return_pct": tm["return_pct"],
                "test_buy_hold_pct": tm["buy_hold_pct"],
                "test_trades": tm["trades"],
            }
        )

    oos_return = (eq_mult - 1) * 100
    oos_bh = (bh_mult - 1) * 100
    return {
        "n_windows": len(windows),
        "oos_return_pct": round(oos_return, 2),
        "oos_buy_hold_pct": round(oos_bh, 2),
        "oos_trades": oos_trades,
        "oos_win_rate": round(oos_wins / oos_trades * 100, 1) if oos_trades else 0.0,
        "beats_buy_hold": oos_return > oos_bh,
        "windows": windows,
    }
