"""Deterministic crypto signal — fuses trend (EMA 9/21) and momentum (RSI 14).

A pure function over candle dicts (oldest first), so the same candles always
yield the same signal — unit-tested and backtestable, with no LLM in the loop.
Shared by the MCP ``analyze`` tool and the autonomous loop so both read the
market the exact same way. Reuses ``ema``/``rsi`` from ``strategies.base`` —
widening the "eyes" (MACD, Bollinger, volume) means extending this, not adding
a chart scraper.
"""

from app.strategies.base import ema, rsi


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
