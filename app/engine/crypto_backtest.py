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

from app.engine.crypto_signal import analyze_candles


def backtest_market(
    candles: list[dict],
    *,
    fee_pct: float = 0.5,
    trail_pct: float = 3.0,
    min_confidence: float = 0.6,
    start_cash: float = 1000.0,
    warmup: int = 22,
) -> dict:
    """Replay one market's candles through the signal with realistic exits and fees.

    Long-only, one position at a time, all-in up to ``start_cash``. On a BUY
    signal at/above ``min_confidence`` it enters at the close; each later bar a
    trailing stop ratchets up under the high-water mark, and the position exits
    when the bar's high clears the target or its low breaches the stop (stop wins
    ties — conservative). Fees are charged on both legs.

    Args:
        candles: OHLCV dicts, oldest first (keys ``open/high/low/close`` + optional ``time``).
        fee_pct: Per-side spot fee % (charged on entry and exit).
        trail_pct: Trailing-stop distance below the high-water mark.
        min_confidence: Minimum signal confidence to act on a BUY.
        start_cash: Starting quote-currency cash.
        warmup: Bars to skip before trading (the signal needs ~22 for a read).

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
            if pos:
                pos["stop"] = max(pos["stop"], high * (1 - trail_pct / 100))
                exit_price = (pos["target"] if pos["target"] and high >= pos["target"]
                              else pos["stop"] if low <= pos["stop"] else None)
                if exit_price:
                    proceeds = pos["qty"] * exit_price
                    cash = proceeds - proceeds * fee_pct / 100
                    trades.append({"entry": round(pos["entry"], 4), "exit": round(exit_price, 4),
                                   "net_pnl": round(cash - pos["cost"], 2)})
                    pos = None
            if not pos:
                sig = analyze_candles(candles[:i + 1])
                if sig["side"] == "BUY" and sig["confidence"] >= min_confidence and sig["target"] > price:
                    qty = (cash - cash * fee_pct / 100) / price
                    pos = {"entry": price, "qty": qty, "cost": cash, "stop": sig["stop"], "target": sig["target"]}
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
