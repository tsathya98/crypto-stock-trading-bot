"""Deterministic crypto signal — fuses trend (EMA 9/21) and momentum (RSI 14).

A pure function over candle dicts (oldest first), so the same candles always
yield the same signal — unit-tested and backtestable, with no LLM in the loop.
Shared by the MCP ``analyze`` tool and the autonomous loop so both read the
market the exact same way. Widening the "eyes" (MACD, Bollinger, volume) means
extending this, not adding a chart scraper.
"""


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
    for prev, cur in zip(candles[-period - 1:-1], candles[-period:]):
        high, low, prev_close = float(cur["high"]), float(cur["low"]), float(prev["close"])
        trs.append(max(high - low, abs(high - prev_close), abs(low - prev_close)))
    return sum(trs) / period


def analyze_candles(candles: list[dict]) -> dict:
    """Fuse trend (EMA 9/21) and momentum (RSI 14) into a directional signal.

    Three gates must agree to go long (the regime filter is what the first
    version lacked — it kept buying into downtrends and lost to buy-and-hold):
      1. **Regime** — price above the EMA50 (only trade with the higher trend).
      2. **Trend** — EMA9 above EMA21.
      3. **Momentum** — RSI(14) ≥ 55.
    Stops/targets are **ATR-based** (volatility-aware), not raw candle range.

    Args:
        candles: OHLCV dicts, oldest first (>= 50 needed for the EMA50 regime).

    Returns:
        ``{price, ema9, ema21, ema50, rsi, atr, side, confidence, stop, target,
        reason}``. ``side`` is BUY/SELL/FLAT; ``confidence`` reflects how much the
        gates agree. On thin history, ``{side: FLAT, ...}``.
    """
    closes = [float(c["close"]) for c in candles if float(c.get("close") or 0) > 0]
    if len(closes) < 50:
        return {"side": "FLAT", "confidence": 0.0, "reason": "insufficient history"}
    price = closes[-1]
    ema9, ema21, ema50, r = ema(closes, 9), ema(closes, 21), ema(closes, 50), rsi(closes, 14)
    atr_val = atr(candles, 14) or price * 0.01  # absolute price units; small fallback
    trend_up = ema9 > ema21
    regime_up = price > ema50          # higher-timeframe trend filter
    bull = regime_up and trend_up and r >= 55
    bear = (not trend_up) and r <= 45  # informational only — spot is long-only
    if bull:
        side, conf = "BUY", min(1.0, 0.4 + (r - 55) / 90 + abs(ema9 - ema21) / price)
        stop, target = price - 1.5 * atr_val, price + 2.25 * atr_val   # R:R ≈ 1.5
    elif bear:
        side, conf = "SELL", min(1.0, 0.4 + (45 - r) / 90 + abs(ema9 - ema21) / price)
        stop, target = price + 1.5 * atr_val, price - 2.25 * atr_val
    else:
        side, conf, stop, target = "FLAT", 0.25, 0.0, 0.0
    return {
        "price": round(price, 4),
        "ema9": round(ema9, 4),
        "ema21": round(ema21, 4),
        "ema50": round(ema50, 4),
        "rsi": round(r, 1),
        "atr": round(atr_val, 4),
        "side": side,
        "confidence": round(conf, 2),
        "stop": round(stop, 4),
        "target": round(target, 4),
        "reason": f"{'above' if regime_up else 'below'} EMA50, "
                  f"EMA9 {'>' if trend_up else '<='} EMA21, RSI {r:.0f}",
    }
