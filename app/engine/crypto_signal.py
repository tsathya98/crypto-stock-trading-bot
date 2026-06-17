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


def analyze_candles(candles: list[dict]) -> dict:
    """Fuse trend (EMA 9/21) and momentum (RSI 14) into a directional signal.

    Args:
        candles: OHLCV dicts, oldest first (>= 22 needed for a real read).

    Returns:
        ``{price, ema9, ema21, rsi, side, score, confidence, stop, target,
        reason}``. ``side`` is BUY/SELL/FLAT; ``confidence`` reflects how much
        trend and momentum agree. On thin history, ``{side: FLAT, ...}``.
    """
    closes = [float(c["close"]) for c in candles if float(c.get("close") or 0) > 0]
    if len(closes) < 22:
        return {"side": "FLAT", "confidence": 0.0, "reason": "insufficient history"}
    price = closes[-1]
    ema9, ema21, r = ema(closes, 9), ema(closes, 21), rsi(closes, 14)
    trend_up = ema9 > ema21
    mom_up = r >= 55
    mom_down = r <= 45
    # Volatility from recent candle ranges — drives the stop distance.
    recent = [c for c in candles[-14:] if float(c.get("close") or 0) > 0]
    vol = sum((float(c["high"]) - float(c["low"])) / float(c["close"]) for c in recent) / len(recent)
    bull = trend_up and mom_up
    bear = (not trend_up) and mom_down
    if bull:
        side, conf = "BUY", min(1.0, 0.5 + (r - 55) / 90 + abs(ema9 - ema21) / price)
        stop, target = price * (1 - 1.5 * vol), price * (1 + 2.25 * vol)
    elif bear:
        side, conf = "SELL", min(1.0, 0.5 + (45 - r) / 90 + abs(ema9 - ema21) / price)
        stop, target = price * (1 + 1.5 * vol), price * (1 - 2.25 * vol)
    else:
        # Trend and momentum disagree → low-conviction, no trade.
        side, conf, stop, target = "FLAT", 0.25, 0.0, 0.0
    return {
        "price": round(price, 4),
        "ema9": round(ema9, 4),
        "ema21": round(ema21, 4),
        "rsi": round(r, 1),
        "side": side,
        "confidence": round(conf, 2),
        "stop": round(stop, 4),
        "target": round(target, 4),
        "reason": f"EMA9 {'>' if trend_up else '<='} EMA21, RSI {r:.0f}",
    }
