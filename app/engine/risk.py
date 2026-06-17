"""Risk manager: every entry passes through here, no exceptions.

Risk rules are code, not discipline:
- Constant rupee risk per trade (sized from the strategy's ATR-aware stop).
- Daily loss kill switch.
- Max open positions and per-sector correlation cap.
- No fresh entries near the mandatory square-off.
"""

import logging
from datetime import date, datetime, time

from app.config.instruments import sector_of
from app.config.settings import settings
from app.engine.broker import PaperBroker, Trade
from app.strategies.base import Signal

logger = logging.getLogger(__name__)

ENTRY_CUTOFF = time(15, 0)  # no new entries in the last stretch before square-off


class RiskManager:
    """Sizes signals and enforces account-level risk limits for one trading day at a time."""

    def __init__(self) -> None:
        """Initialise day-scoped state (realised P&L, kill switch)."""
        self.day: date | None = None
        self.day_pnl = 0.0
        self.halted = False

    def on_new_day(self, day: date) -> None:
        """Reset daily P&L and the kill switch at the start of a trading date.

        Args:
            day: The new trading date.
        """
        self.day = day
        self.day_pnl = 0.0
        self.halted = False

    def on_trade(self, trade: Trade) -> None:
        """Record a closed trade against the daily loss budget.

        Trips the kill switch when the day's realised loss exceeds the limit.

        Args:
            trade: The trade that just closed.
        """
        self.day_pnl += trade.net_pnl
        if self.day_pnl <= -settings.capital * settings.max_daily_loss_pct / 100:
            self.halted = True
            logger.warning("KILL SWITCH: day P&L %.2f breached daily loss limit", self.day_pnl)

    def size_signal(self, signal: Signal, broker: PaperBroker, ts: datetime) -> int:
        """Validate a signal against all limits and compute position size.

        Sizing: qty = (capital * risk%) / stop distance, capped so notional
        never exceeds capital (no leverage assumed). ATR-aware because the
        strategy's stop distance scales with volatility - constant rupee risk
        regardless of how wild the instrument is that day.

        Args:
            signal: The entry signal to size.
            broker: The broker (for open-position counts).
            ts: Current candle timestamp.

        Returns:
            Quantity to trade; 0 if the signal is rejected by any rule.
        """
        stop_distance = abs(signal.entry - signal.stop)
        if self.halted or stop_distance <= 0:
            return 0
        if ts.time() >= ENTRY_CUTOFF:
            return 0
        if signal.symbol in broker.positions:
            return 0
        if len(broker.positions) >= settings.max_open_positions:
            return 0
        sector = sector_of(signal.symbol)
        sector_count = sum(
            1 for p in broker.positions.values() if sector_of(p.symbol) == sector
        )
        if sector_count >= settings.max_positions_per_sector:
            logger.info("Correlation filter blocked %s (%s sector full)", signal.symbol, sector)
            return 0
        risk_amount = settings.capital * settings.risk_per_trade_pct / 100
        qty = int(risk_amount / stop_distance)
        max_affordable = int(settings.capital / signal.entry)
        return max(0, min(qty, max_affordable))
