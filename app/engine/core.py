"""TradingEngine: the one candle-processing loop shared by backtest and paper.

The backtester drives it with an instant historical stream; the paper trader
drives it with a paced replay (and later a live WebSocket feed). Identical
logic in every mode is the core design guarantee against backtest/live drift.

If a TradingAgent is wired in, it acts as a pre-execution filter: every entry
signal passes through the agent before the broker sees it. No agent = full
passthrough, so backtest runs (where agent calls are too expensive) are
unaffected.
"""

import logging
from dataclasses import replace
from datetime import date

from app.config.enums import ExitReason, Side, StrategyName
from app.config.instruments import INSTRUMENTS
from app.config.settings import settings
from app.data.models import Candle
from app.engine.agent import TradingAgent
from app.engine.broker import PaperBroker, Trade
from app.engine.risk import RiskManager
from app.strategies.base import Strategy
from app.strategies.intraday import build_strategies

logger = logging.getLogger(__name__)


class TradingEngine:
    """Routes candles to per-instrument strategies and manages positions."""

    def __init__(
        self,
        broker: PaperBroker | None = None,
        agent: TradingAgent | None = None,
    ) -> None:
        """Wire up broker, risk manager, strategy registry, and optional AI agent.

        Args:
            broker: Broker to execute against; a fresh PaperBroker by default.
            agent: AI signal-filter agent; None disables AI evaluation (default).
        """
        self.broker = broker or PaperBroker()
        self.risk = RiskManager()
        self.strategies: dict[StrategyName, Strategy] = build_strategies()
        self.last_prices: dict[str, float] = {}
        self.current_day: date | None = None
        self.agent = agent

    async def on_candle(self, candle: Candle) -> list[Trade]:
        """Process one candle: handle exits, then evaluate a possible entry.

        Exit priority within a candle is conservative: stop-loss first, then
        target, then time-based square-off. The entry candle itself is never
        used to stop out the position it opened (entry fills at its close).

        Args:
            candle: The next candle in chronological order across all symbols.

        Returns:
            Trades closed on this candle (empty list most of the time).
        """
        self.last_prices[candle.symbol] = candle.close
        day = candle.ts.date()
        if day != self.current_day:
            self.current_day = day
            self.risk.on_new_day(day)

        closed = self._handle_exits(candle)
        for trade in closed:
            self.risk.on_trade(trade)
        if self.risk.halted and self.broker.positions:
            flattened = self._flatten(candle, ExitReason.KILL_SWITCH)
            for trade in flattened:
                self.risk.on_trade(trade)
            closed += flattened

        if not self.risk.halted:
            await self._handle_entry(candle)
        return closed

    def _handle_exits(self, candle: Candle) -> list[Trade]:
        """Check the symbol's open position for stop/target/square-off exits.

        Args:
            candle: The latest candle.

        Returns:
            Trades closed on this candle for this symbol.
        """
        position = self.broker.positions.get(candle.symbol)
        if position is None or position.entry_ts == candle.ts:
            return []
        long = position.side is Side.BUY
        stop_hit = candle.low <= position.stop if long else candle.high >= position.stop
        target_hit = position.target > 0 and (
            candle.high >= position.target if long else candle.low <= position.target
        )
        if stop_hit:
            exit_price, reason = position.stop, ExitReason.STOP_LOSS
        elif target_hit:
            exit_price, reason = position.target, ExitReason.TARGET
        elif candle.ts.time() >= settings.square_off:
            exit_price, reason = candle.close, ExitReason.SQUARE_OFF
        else:
            return []
        trade = self.broker.close_position(candle.symbol, exit_price, candle.ts, reason)
        logger.info("EXIT %s %s @ %.2f (%s) net %.2f", trade.side, trade.symbol, trade.exit_price, reason, trade.net_pnl)
        return [trade]

    def _flatten(self, candle: Candle, reason: ExitReason) -> list[Trade]:
        """Close every open position at last known prices (kill switch).

        Args:
            candle: The candle that triggered the flatten.
            reason: Exit reason recorded on all closed trades.

        Returns:
            All trades closed by the flatten.
        """
        trades = []
        for symbol in list(self.broker.positions):
            price = self.last_prices.get(symbol, self.broker.positions[symbol].entry_price)
            trades.append(self.broker.close_position(symbol, price, candle.ts, reason))
        logger.warning("Flattened %d positions (%s)", len(trades), reason)
        return trades

    async def _handle_entry(self, candle: Candle) -> None:
        """Run the symbol's assigned strategy, optionally filter through the AI
        agent, and execute a sized signal if approved.

        Args:
            candle: The latest candle.
        """
        assignment = INSTRUMENTS.get(candle.symbol)
        if assignment is None or candle.ts.time() >= settings.square_off:
            return
        signal = self.strategies[assignment["strategy"]].on_candle(candle)
        if signal is None:
            return

        if self.agent is not None:
            history = self.strategies[assignment["strategy"]].history.get(candle.symbol, [])
            decision = await self.agent.evaluate(
                signal,
                candle.ts,
                history,
                len(self.broker.positions),
                self.risk.day_pnl,
            )
            logger.info(
                "Agent %s %s: signal=%s — %s",
                decision.action, signal.symbol, signal.reason, decision.reason,
            )
            if decision.action == "SKIP":
                return
            if decision.action == "MODIFY":
                signal = replace(
                    signal,
                    stop=decision.stop_override if decision.stop_override is not None else signal.stop,
                    target=decision.target_override if decision.target_override is not None else signal.target,
                )

        qty = self.risk.size_signal(signal, self.broker, candle.ts)
        if qty <= 0:
            return
        position = self.broker.open_position(signal, qty, candle.ts, assignment["strategy"])
        logger.info(
            "ENTRY %s %d x %s @ %.2f stop %.2f target %.2f",
            position.side, qty, position.symbol, position.entry_price, position.stop, position.target,
        )
