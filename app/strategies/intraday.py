"""Reference intraday strategies: ORB, EMA crossover, VWAP mean-reversion.

Each strategy is assigned per-instrument in app/config/instruments.py so one
bot runs multiple regimes (breakout, momentum, mean-reversion) side by side.
"""

from app.config.enums import Side, StrategyName
from app.data.models import Candle
from app.strategies.base import Signal, Strategy, atr, ema

ORB_RANGE_CANDLES = 3  # first 15 minutes on 5m candles
EMA_FAST, EMA_SLOW = 9, 21
ATR_PERIOD = 14
ATR_STOP_MULT = 1.5
REWARD_RISK = 2.0
VWAP_BAND_PCT = 0.6  # % deviation from VWAP that triggers a fade
VWAP_MIN_CANDLES = 6  # let VWAP stabilise before trading


class OpeningRangeBreakout(Strategy):
    """Long/short breakout of the first-15-minutes high/low, once per day."""

    def __init__(self) -> None:
        """Initialise per-day breakout state on top of base history."""
        super().__init__()
        self._done_today: set[str] = set()

    def on_new_day(self, symbol: str) -> None:
        """Re-arm the one-trade-per-day flag for a symbol."""
        self._done_today.discard(symbol)

    def evaluate(self, candle: Candle, candles: list[Candle]) -> Signal | None:
        """Signal a breakout beyond the opening range with the range as stop."""
        if candle.symbol in self._done_today or len(candles) <= ORB_RANGE_CANDLES:
            return None
        opening = candles[:ORB_RANGE_CANDLES]
        range_high = max(c.high for c in opening)
        range_low = min(c.low for c in opening)
        if candle.close > range_high:
            side, stop = Side.BUY, range_low
        elif candle.close < range_low:
            side, stop = Side.SELL, range_high
        else:
            return None
        self._done_today.add(candle.symbol)
        risk = abs(candle.close - stop)
        target = candle.close + risk * REWARD_RISK * (1 if side is Side.BUY else -1)
        return Signal(
            symbol=candle.symbol,
            side=side,
            entry=candle.close,
            stop=stop,
            target=target,
            reason=f"ORB {side}: close {candle.close:.2f} broke range [{range_low:.2f}, {range_high:.2f}]",
        )


class EmaCrossover(Strategy):
    """Momentum entry on a 9/21 EMA cross with an ATR-based stop."""

    def evaluate(self, candle: Candle, candles: list[Candle]) -> Signal | None:
        """Signal when the fast EMA crosses the slow EMA this candle."""
        if len(candles) < EMA_SLOW + 1:
            return None
        closes = [c.close for c in candles]
        fast_now, slow_now = ema(closes, EMA_FAST), ema(closes, EMA_SLOW)
        fast_prev, slow_prev = ema(closes[:-1], EMA_FAST), ema(closes[:-1], EMA_SLOW)
        candle_atr = atr(candles, ATR_PERIOD)
        if candle_atr <= 0:
            return None
        if fast_prev <= slow_prev and fast_now > slow_now:
            side, stop = Side.BUY, candle.close - ATR_STOP_MULT * candle_atr
        elif fast_prev >= slow_prev and fast_now < slow_now:
            side, stop = Side.SELL, candle.close + ATR_STOP_MULT * candle_atr
        else:
            return None
        risk = abs(candle.close - stop)
        target = candle.close + risk * REWARD_RISK * (1 if side is Side.BUY else -1)
        return Signal(
            symbol=candle.symbol,
            side=side,
            entry=candle.close,
            stop=stop,
            target=target,
            reason=f"EMA cross {side}: fast {fast_now:.2f} vs slow {slow_now:.2f}, ATR {candle_atr:.2f}",
        )


class VwapReversion(Strategy):
    """Fade overextensions away from intraday VWAP back toward it."""

    def evaluate(self, candle: Candle, candles: list[Candle]) -> Signal | None:
        """Signal a mean-reversion entry when price deviates beyond the band."""
        if len(candles) < VWAP_MIN_CANDLES:
            return None
        total_volume = sum(c.volume for c in candles)
        if total_volume <= 0:
            return None
        vwap = sum(((c.high + c.low + c.close) / 3) * c.volume for c in candles) / total_volume
        deviation_pct = (candle.close - vwap) / vwap * 100
        candle_atr = atr(candles, ATR_PERIOD)
        if candle_atr <= 0:
            return None
        if deviation_pct <= -VWAP_BAND_PCT:
            side, stop = Side.BUY, candle.close - candle_atr
        elif deviation_pct >= VWAP_BAND_PCT:
            side, stop = Side.SELL, candle.close + candle_atr
        else:
            return None
        return Signal(
            symbol=candle.symbol,
            side=side,
            entry=candle.close,
            stop=stop,
            target=vwap,
            reason=f"VWAP fade {side}: close {candle.close:.2f} is {deviation_pct:+.2f}% from VWAP {vwap:.2f}",
        )


def build_strategies() -> dict[StrategyName, Strategy]:
    """Instantiate one strategy object per registered strategy name.

    Returns:
        Mapping used by the engine to route each symbol's candles to the
        strategy assigned in INSTRUMENTS.
    """
    return {
        StrategyName.ORB: OpeningRangeBreakout(),
        StrategyName.EMA_CROSS: EmaCrossover(),
        StrategyName.VWAP_REVERSION: VwapReversion(),
    }
