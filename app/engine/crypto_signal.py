"""Deterministic crypto signal — fuses trend (EMA 9/21) and momentum (RSI 14).

A pure function over candle dicts (oldest first), so the same candles always
yield the same signal — unit-tested and backtestable, with no LLM in the loop.
Shared by the MCP ``analyze`` tool and the autonomous loop so both read the
market the exact same way. Widening the "eyes" (MACD, Bollinger, volume) means
extending this, not adding a chart scraper.
"""

from typing import Any


def ema(values: list[float], period: int) -> float:
    """Exponential moving average at the end of a series (oldest first).

    Args:
        values: Price series, oldest first; needs at least ``period`` items.
        period: EMA lookback period.

    Returns:
        The EMA value at the end of the series.
    """
    k = 2.0 / (period + 1)
    avg = sum(values[:period]) / period
    for value in values[period:]:
        avg = value * k + avg * (1 - k)
    return avg


def ema_series(values: list[float], period: int) -> list[float]:
    """Full EMA series, one value per step from index ``period - 1`` onward.

    Args:
        values: Price series, oldest first; needs at least ``period`` items.
        period: EMA lookback period.

    Returns:
        The EMA at each step (length ``len(values) - period + 1``), oldest first.
    """
    k = 2.0 / (period + 1)
    avg = sum(values[:period]) / period
    out = [avg]
    for value in values[period:]:
        avg = value * k + avg * (1 - k)
        out.append(avg)
    return out


def macd(
    values: list[float], fast: int = 12, slow: int = 26, signal: int = 9
) -> tuple[float, float]:
    """MACD line and signal line at the end of a series (oldest first).

    MACD line = EMA(fast) − EMA(slow); signal line = EMA(MACD line, ``signal``).
    Computed in O(n) via ``ema_series`` so it's cheap inside a backtest replay.

    Args:
        values: Close-price series, oldest first.
        fast: Fast EMA period.
        slow: Slow EMA period.
        signal: Signal-line EMA period.

    Returns:
        ``(macd_line, signal_line)``; ``(0.0, 0.0)`` on insufficient history.
    """
    if len(values) < slow + signal:
        return 0.0, 0.0
    fast_s, slow_s = ema_series(values, fast), ema_series(values, slow)
    offset = slow - fast  # align the fast series to the slow series' start index
    line = [fast_s[i + offset] - slow_s[i] for i in range(len(slow_s))]
    return line[-1], ema_series(line, signal)[-1]


def rsi(values: list[float], period: int = 14) -> float:
    """Wilder-smoothed Relative Strength Index of a price series (oldest first).

    Args:
        values: Close-price series, oldest first; needs at least ``period + 1``.
        period: RSI lookback period.

    Returns:
        RSI in [0, 100]; 50.0 (neutral) on insufficient history.
    """
    if len(values) < period + 1:
        return 50.0
    gains, losses = 0.0, 0.0
    for prev, cur in zip(values[-period - 1 : -1], values[-period:]):
        change = cur - prev
        gains += max(change, 0.0)
        losses += max(-change, 0.0)
    if losses == 0:
        return 100.0
    rs = (gains / period) / (losses / period)
    return 100.0 - 100.0 / (1.0 + rs)


def atr(candles: list[dict], period: int = 14) -> float:
    """Average True Range over the last ``period`` candles (absolute price units).

    Args:
        candles: OHLCV dicts, oldest first; needs at least ``period + 1``.
        period: ATR lookback.

    Returns:
        The ATR value, or 0.0 on insufficient history.
    """
    if len(candles) < period + 1:
        return 0.0
    trs = []
    for prev, cur in zip(candles[-period - 1 : -1], candles[-period:]):
        high, low, prev_close = float(cur["high"]), float(cur["low"]), float(prev["close"])
        trs.append(max(high - low, abs(high - prev_close), abs(low - prev_close)))
    return sum(trs) / period


# Tunable signal parameters — defaults reproduce the live signal exactly. The
# walk-forward optimiser grid-searches a subset of these; the live loop uses defaults.
SIGNAL_DEFAULTS: dict[str, Any] = {
    "ema_fast": 9,
    "ema_slow": 21,
    "ema_regime": 50,  # trend / regime EMA periods
    "rsi_period": 14,
    "rsi_buy": 55,
    "rsi_sell": 45,  # momentum gate thresholds
    "atr_period": 14,
    "atr_stop_mult": 1.5,
    "atr_target_mult": 2.25,
    "macd_fast": 12,
    "macd_slow": 26,
    "macd_signal": 9,
    "use_macd": False,  # MACD line > signal confirms a BUY
    "vol_period": 20,
    "use_volume": False,  # last volume above its average confirms a BUY
    "mode": "trend",  # "trend" (momentum) | "reversion" (oversold dips) | "slowtrend" (regime hold) | "emacross" (dual-EMA crossover)
    "rsi_oversold": 30,
    "reversion_regime": True,  # reversion: BUY when RSI ≤ oversold (optionally only in an uptrend)
    "use_vol_regime": False,
    "vol_regime_max": 0.05,  # volatility gating: only BUY when ATR/price ≤ ceiling (skip chaos)
}


def analyze_candles(candles: list[dict], params: dict | None = None) -> dict:
    """Fuse trend (fast/slow EMA) and momentum (RSI) into a directional signal.

    Three gates must agree to go long (the regime filter is what the first
    version lacked — it kept buying into downtrends and lost to buy-and-hold):
      1. **Regime** — price above the regime EMA (only trade with the higher trend).
      2. **Trend** — fast EMA above slow EMA.
      3. **Momentum** — RSI ≥ ``rsi_buy``.
    Stops/targets are **ATR-based** (volatility-aware), not raw candle range.

    Args:
        candles: OHLCV dicts, oldest first (>= ``ema_regime`` needed for the regime EMA).
        params: Optional overrides for ``SIGNAL_DEFAULTS`` (used by the walk-forward
            optimiser); ``None`` uses the live defaults.

    Returns:
        ``{price, ema9, ema21, ema50, rsi, atr, side, confidence, stop, target,
        reason}`` — the ``ema9/ema21/ema50`` keys carry the fast/slow/regime EMA
        values (kept for the dashboard). ``side`` is BUY/SELL/FLAT; ``confidence``
        reflects how much the gates agree. On thin history, ``{side: FLAT, ...}``.
    """
    p = SIGNAL_DEFAULTS if params is None else {**SIGNAL_DEFAULTS, **params}
    closes = [float(c["close"]) for c in candles if float(c.get("close") or 0) > 0]
    if len(closes) < max(p["ema_regime"], p["ema_slow"], p["ema_fast"]):  # deepest EMA in play
        return {"side": "FLAT", "confidence": 0.0, "reason": "insufficient history"}
    price = closes[-1]
    ema_fast, ema_slow = ema(closes, p["ema_fast"]), ema(closes, p["ema_slow"])
    ema_regime, r = ema(closes, p["ema_regime"]), rsi(closes, p["rsi_period"])
    atr_val = atr(candles, p["atr_period"]) or price * 0.01  # absolute price units; small fallback
    trend_up = ema_fast > ema_slow
    regime_up = price > ema_regime  # higher-timeframe trend filter
    if p["mode"] == "emacross":
        # Pure dual-EMA crossover (no regime/RSI/stop): long while the fast EMA is above
        # the slow EMA, exit on the down-cross. The classic 9/21, 20/55 and 50/200 "golden
        # cross" systems. exit_on_signal drives the exit; stop/target are unused here.
        if trend_up:
            side, conf, stop, target = (
                "BUY",
                min(1.0, 0.5 + abs(ema_fast - ema_slow) / price),
                0.0,
                0.0,
            )
        else:
            side, conf, stop, target = "SELL", 0.5, 0.0, 0.0
        reason = f"emacross: EMA{p['ema_fast']} {'>' if trend_up else '<='} EMA{p['ema_slow']}"
    elif p["mode"] == "slowtrend":
        # Low-turnover trend-following: hold while price is above the long regime EMA,
        # exit when it drops below — no fast-EMA/RSI churn, no ATR trailing stop. The one
        # family the literature says survives *gross*; the test is whether trading this
        # rarely keeps ~1% round-trip fees from eating it. Exit is signal-driven
        # (regime flip), so stop/target are unused here (backtest runs exit_on_signal).
        if regime_up:
            side, conf, stop, target = "BUY", min(1.0, 0.5 + (price / ema_regime - 1)), 0.0, 0.0
        else:
            side, conf, stop, target = "SELL", 0.5, 0.0, 0.0
        reason = f"slowtrend: price {'>' if regime_up else '<='} EMA{p['ema_regime']}"
    elif p["mode"] == "reversion":
        # Mean-reversion: buy oversold dips expecting a bounce back toward the mean
        # (optionally only when the higher-timeframe trend is still up — buy the dip,
        # don't catch a falling knife). The opposite instinct to the momentum mode.
        bull = r <= p["rsi_oversold"] and (regime_up if p["reversion_regime"] else True)
        if bull:
            side, conf = "BUY", min(1.0, 0.4 + (p["rsi_oversold"] - r) / 90)
            stop = price - p["atr_stop_mult"] * atr_val
            target = ema_slow if ema_slow > price else price + p["atr_target_mult"] * atr_val
        else:
            side, conf, stop, target = "FLAT", 0.25, 0.0, 0.0
        reason = f"reversion: RSI {r:.0f} {'≤' if bull else '>'} {p['rsi_oversold']}" + (
            f", {'above' if regime_up else 'below'} EMA{p['ema_regime']}"
            if p["reversion_regime"]
            else ""
        )
    else:
        confirms = True  # optional MACD / volume confirmation on the long side
        if p["use_macd"]:
            macd_line, macd_sig = macd(closes, p["macd_fast"], p["macd_slow"], p["macd_signal"])
            confirms = confirms and macd_line > macd_sig
        if p["use_volume"]:
            vols = [float(c.get("volume") or 0) for c in candles]
            if len(vols) > p["vol_period"]:
                confirms = (
                    confirms and vols[-1] >= sum(vols[-p["vol_period"] - 1 : -1]) / p["vol_period"]
                )
        if p["use_vol_regime"]:  # only trade when volatility is calm enough
            confirms = confirms and atr_val / price <= p["vol_regime_max"]
        bull = regime_up and trend_up and r >= p["rsi_buy"] and confirms
        bear = (not trend_up) and r <= p["rsi_sell"]  # informational only — spot is long-only
        if bull:
            side, conf = (
                "BUY",
                min(1.0, 0.4 + (r - p["rsi_buy"]) / 90 + abs(ema_fast - ema_slow) / price),
            )
            stop, target = (
                price - p["atr_stop_mult"] * atr_val,
                price + p["atr_target_mult"] * atr_val,
            )
        elif bear:
            side, conf = (
                "SELL",
                min(1.0, 0.4 + (p["rsi_sell"] - r) / 90 + abs(ema_fast - ema_slow) / price),
            )
            stop, target = (
                price + p["atr_stop_mult"] * atr_val,
                price - p["atr_target_mult"] * atr_val,
            )
        else:
            side, conf, stop, target = "FLAT", 0.25, 0.0, 0.0
        reason = (
            f"{'above' if regime_up else 'below'} EMA{p['ema_regime']}, "
            f"EMA{p['ema_fast']} {'>' if trend_up else '<='} EMA{p['ema_slow']}, RSI {r:.0f}"
        )
    return {
        "price": round(price, 4),
        "ema9": round(ema_fast, 4),
        "ema21": round(ema_slow, 4),
        "ema50": round(ema_regime, 4),
        "rsi": round(r, 1),
        "atr": round(atr_val, 4),
        "side": side,
        "confidence": round(conf, 2),
        "stop": round(stop, 4),
        "target": round(target, 4),
        "reason": reason,
    }
