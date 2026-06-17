"""Backtest the crypto signal on historical candles — the "does it actually work?" tool.

Replays a candle series through the **same** `analyze_candles` signal and the
**same** trailing-stop / take-profit / fee rules the live loop uses, long-only,
one position at a time, and reports whether the strategy made money **net of
CoinDCX's spot fee** — and crucially, whether it beat simply buying and holding.

Pure and deterministic (no network, no I/O): hand it candles, get metrics back.
This is the gate the guiding principle demands — prove the signal on paper here
before a single rupee goes live. A strategy that loses to buy-and-hold in backtest
will lose faster on autopilot, not slower.
"""

from app.engine.crypto_signal import analyze_candles, atr


def backtest_market(
    candles: list[dict],
    *,
    fee_pct: float = 0.5,
    atr_trail_mult: float = 3.0,
    min_confidence: float = 0.6,
    start_cash: float = 1000.0,
    warmup: int = 50,
    params: dict | None = None,
    take_profit: bool = False,
    exit_on_signal: bool = False,
) -> dict:
    """Replay one market's candles through the signal with realistic exits and fees.

    Long-only, one position at a time, all-in up to ``start_cash``. On a BUY
    signal at/above ``min_confidence`` it enters at the close with an initial
    ATR stop from the signal; each later bar an **ATR trailing stop** ratchets up
    to (high-water − ``atr_trail_mult``·ATR), and the position exits when a bar's
    low breaches the stop (no fixed take-profit — winners run). Fees both legs.

    Args:
        candles: OHLCV dicts, oldest first (keys ``open/high/low/close`` + optional ``time``).
        fee_pct: Per-side spot fee % (charged on entry and exit).
        atr_trail_mult: Trailing stop distance in ATRs below the high-water mark.
        min_confidence: Minimum signal confidence to act on a BUY.
        start_cash: Starting quote-currency cash.
        warmup: Bars to skip before trading (the signal needs ≥ its regime EMA period).
        params: Optional signal-parameter overrides passed to ``analyze_candles``
            (used by the walk-forward optimiser).
        take_profit: If True, also exit when a bar's high reaches the signal's
            ``target`` (sell into strength) — used by mean-reversion, where you bank
            the bounce rather than let it run. Trend mode leaves this off.
        exit_on_signal: If True, exit at the close whenever the signal stops being a
            BUY (regime flip) — used by low-turnover ``slowtrend``, which holds the
            trend and exits on the cross rather than via a trailing stop.

    Returns:
        ``{bars, trades, wins, win_rate, net_pnl, return_pct, buy_hold_pct,
        max_drawdown_pct, beats_buy_hold, equity}`` — ``equity`` is the
        ``[{ts, equity}]`` mark-to-market series.
    """
    cash = start_cash
    pos = None  # {entry, qty, cost, stop, target}
    trades: list[dict] = []
    equity: list[dict] = []

    for i, c in enumerate(candles):
        price, high, low = float(c["close"]), float(c["high"]), float(c["low"])
        ts = c.get("time", i)
        if i >= warmup:
            sig = analyze_candles(candles[:i + 1], params) if (not pos or exit_on_signal) else None
            if pos:
                pos["hw"] = max(pos["hw"], high)
                if pos["stop"]:                                         # ratchet only a real stop (slowtrend uses none)
                    pos["stop"] = max(pos["stop"], pos["hw"] - atr_trail_mult * pos["atr"])
                exit_price = None
                if pos["stop"] and low <= pos["stop"]:                  # stop first (pessimistic)
                    exit_price = pos["stop"]
                elif take_profit and pos["target"] and high >= pos["target"]:
                    exit_price = pos["target"]                          # bank the reversion bounce
                elif exit_on_signal and sig["side"] != "BUY":
                    exit_price = price                                  # regime flipped — exit at close
                if exit_price is not None:
                    proceeds = pos["qty"] * exit_price
                    cash = proceeds - proceeds * fee_pct / 100
                    trades.append({"entry": round(pos["entry"], 4), "exit": round(exit_price, 4),
                                   "net_pnl": round(cash - pos["cost"], 2)})
                    pos = None
            if not pos:
                if sig is None:                                        # just closed a stop/TP exit this bar
                    sig = analyze_candles(candles[:i + 1], params)
                if sig["side"] == "BUY" and sig["confidence"] >= min_confidence:
                    qty = (cash - cash * fee_pct / 100) / price
                    pos = {"entry": price, "qty": qty, "cost": cash, "stop": sig["stop"],
                           "target": sig["target"], "atr": sig["atr"] or price * 0.01, "hw": price}
                    cash = 0.0
        equity.append({"ts": ts, "equity": round(cash + (pos["qty"] * price if pos else 0.0), 2)})

    if pos:  # close any open position at the last close
        price = float(candles[-1]["close"])
        proceeds = pos["qty"] * price
        cash = proceeds - proceeds * fee_pct / 100
        trades.append({"entry": round(pos["entry"], 4), "exit": round(price, 4),
                       "net_pnl": round(cash - pos["cost"], 2)})

    return _metrics(trades, equity, start_cash, cash, candles, warmup)


def _metrics(trades, equity, start_cash, final_cash, candles, warmup) -> dict:
    """Reduce a backtest run to headline metrics + a buy-and-hold benchmark.

    Args:
        trades: Closed-trade records.
        equity: Mark-to-market series.
        start_cash: Starting cash.
        final_cash: Ending cash (all positions closed).
        candles: The full candle series (for the buy-and-hold benchmark).
        warmup: Warmup bars skipped (benchmark starts after it).

    Returns:
        The metrics dict (see ``backtest_market``).
    """
    eqs = [e["equity"] for e in equity]
    peak, maxdd = eqs[0] if eqs else start_cash, 0.0
    for v in eqs:
        peak = max(peak, v)
        maxdd = max(maxdd, (peak - v) / peak * 100 if peak > 0 else 0.0)
    wins = sum(1 for t in trades if t["net_pnl"] > 0)
    n = len(trades)
    ref = float(candles[warmup]["close"]) if len(candles) > warmup else 0.0
    buy_hold = (float(candles[-1]["close"]) / ref - 1) * 100 if ref else 0.0
    return_pct = (final_cash / start_cash - 1) * 100 if start_cash else 0.0
    return {
        "bars": len(candles),
        "trades": n,
        "wins": wins,
        "win_rate": round(wins / n * 100, 1) if n else 0.0,
        "net_pnl": round(final_cash - start_cash, 2),
        "return_pct": round(return_pct, 2),
        "buy_hold_pct": round(buy_hold, 2),
        "max_drawdown_pct": round(maxdd, 2),
        "beats_buy_hold": return_pct > buy_hold,
        "equity": equity,
    }
