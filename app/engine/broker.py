"""Paper broker: simulated fills with realistic Indian intraday costs.

Implements the broker interface the engine talks to. A future live adapter
(Angel One/Upstox) replaces this class without touching strategies or risk.
"""

from dataclasses import dataclass
from datetime import datetime

from app.config.enums import ExitReason, Side
from app.config.settings import settings

# Indian intraday equity charges (discount-broker style)
BROKERAGE_PCT = 0.03  # per leg, capped
BROKERAGE_CAP = 20.0  # INR per leg
STT_SELL_PCT = 0.025  # on sell value
EXCHANGE_TXN_PCT = 0.00297  # NSE, on turnover
SEBI_PCT = 0.0001  # on turnover
STAMP_BUY_PCT = 0.003  # on buy value
GST_PCT = 18.0  # on brokerage + exchange + SEBI


@dataclass(slots=True)
class Position:
    """An open intraday position."""

    symbol: str
    side: Side
    qty: int
    entry_price: float
    stop: float
    target: float
    entry_ts: datetime
    strategy: str
    reason: str


@dataclass(slots=True)
class Trade:
    """A closed round-trip trade with full cost accounting."""

    symbol: str
    side: Side
    qty: int
    entry_price: float
    exit_price: float
    entry_ts: datetime
    exit_ts: datetime
    gross_pnl: float
    costs: float
    net_pnl: float
    exit_reason: ExitReason
    strategy: str
    reason: str


def transaction_costs(buy_value: float, sell_value: float) -> float:
    """Compute total statutory + brokerage charges for one intraday round trip.

    Args:
        buy_value: Total buy-side trade value (price * qty).
        sell_value: Total sell-side trade value.

    Returns:
        Total charges in INR (brokerage, STT, exchange, SEBI, stamp, GST).
    """
    turnover = buy_value + sell_value
    brokerage = min(BROKERAGE_CAP, buy_value * BROKERAGE_PCT / 100) + min(
        BROKERAGE_CAP, sell_value * BROKERAGE_PCT / 100
    )
    stt = sell_value * STT_SELL_PCT / 100
    exchange = turnover * EXCHANGE_TXN_PCT / 100
    sebi = turnover * SEBI_PCT / 100
    stamp = buy_value * STAMP_BUY_PCT / 100
    gst = (brokerage + exchange + sebi) * GST_PCT / 100
    return brokerage + stt + exchange + sebi + stamp + gst


class PaperBroker:
    """Simulated broker holding virtual cash, open positions, and the ledger."""

    def __init__(self, capital: float = settings.capital) -> None:
        """Start a paper account.

        Args:
            capital: Opening virtual cash in INR.
        """
        self.cash = capital
        self.positions: dict[str, Position] = {}
        self.trades: list[Trade] = []

    def open_position(self, signal, qty: int, ts: datetime, strategy: str) -> Position:
        """Fill an entry at the signal price adjusted for slippage.

        Args:
            signal: The Signal being executed (symbol, side, entry, stop, target).
            qty: Shares to trade (already sized by the risk manager).
            ts: Fill timestamp.
            strategy: Name of the strategy that produced the signal.

        Returns:
            The newly opened Position (also tracked in `self.positions`).
        """
        slip = settings.slippage_pct / 100
        fill = signal.entry * (1 + slip) if signal.side is Side.BUY else signal.entry * (1 - slip)
        position = Position(
            symbol=signal.symbol,
            side=signal.side,
            qty=qty,
            entry_price=fill,
            stop=signal.stop,
            target=signal.target,
            entry_ts=ts,
            strategy=strategy,
            reason=signal.reason,
        )
        self.positions[signal.symbol] = position
        return position

    def close_position(
        self, symbol: str, price: float, ts: datetime, exit_reason: ExitReason
    ) -> Trade:
        """Fill an exit with slippage, charge costs, and book the trade.

        Args:
            symbol: Symbol of the open position to close.
            price: Raw exit price before slippage.
            ts: Exit timestamp.
            exit_reason: Why the position is being closed.

        Returns:
            The completed Trade (also appended to `self.trades`).
        """
        position = self.positions.pop(symbol)
        slip = settings.slippage_pct / 100
        fill = price * (1 - slip) if position.side is Side.BUY else price * (1 + slip)
        if position.side is Side.BUY:
            gross = (fill - position.entry_price) * position.qty
            buy_value, sell_value = position.entry_price * position.qty, fill * position.qty
        else:
            gross = (position.entry_price - fill) * position.qty
            buy_value, sell_value = fill * position.qty, position.entry_price * position.qty
        costs = transaction_costs(buy_value, sell_value)
        trade = Trade(
            symbol=symbol,
            side=position.side,
            qty=position.qty,
            entry_price=round(position.entry_price, 2),
            exit_price=round(fill, 2),
            entry_ts=position.entry_ts,
            exit_ts=ts,
            gross_pnl=round(gross, 2),
            costs=round(costs, 2),
            net_pnl=round(gross - costs, 2),
            exit_reason=exit_reason,
            strategy=position.strategy,
            reason=position.reason,
        )
        self.cash += trade.net_pnl
        self.trades.append(trade)
        return trade

    def equity(self, last_prices: dict[str, float]) -> float:
        """Mark the account to market.

        Args:
            last_prices: Latest known price per symbol.

        Returns:
            Cash plus unrealised P&L of open positions.
        """
        unrealised = 0.0
        for position in self.positions.values():
            price = last_prices.get(position.symbol, position.entry_price)
            direction = 1 if position.side is Side.BUY else -1
            unrealised += (price - position.entry_price) * position.qty * direction
        return self.cash + unrealised
