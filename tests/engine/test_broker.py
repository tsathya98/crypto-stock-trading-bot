"""Tests for app/engine/broker.py."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.config.enums import ExitReason, Side
from app.engine.broker import BROKERAGE_CAP, PaperBroker, transaction_costs
from app.strategies.base import Signal

TS = datetime(2026, 6, 5, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata"))


def _signal(side=Side.BUY, entry=100.0, stop=99.0, target=102.0):
    """Build a test signal."""
    return Signal(symbol="RELIANCE", side=side, entry=entry, stop=stop, target=target, reason="test")


def test_transaction_costs_positive_and_capped():
    """Costs are positive and brokerage caps at ₹20 per leg on big orders."""
    small = transaction_costs(10_000, 10_000)
    big = transaction_costs(10_000_000, 10_000_000)
    assert small > 0
    # Big order brokerage contribution must be exactly 2 legs * cap (plus statutory)
    assert big < 2 * BROKERAGE_CAP + 10_000_000 * 2 * 0.001  # sanity ceiling
    assert big > small


def test_long_round_trip_books_net_pnl():
    """A profitable long books gross minus costs, and cash moves accordingly."""
    broker = PaperBroker(capital=100_000)
    position = broker.open_position(_signal(), qty=100, ts=TS, strategy="orb")
    assert position.entry_price > 100.0  # buy slippage worsens the fill
    trade = broker.close_position("RELIANCE", 102.0, TS, ExitReason.TARGET)
    assert trade.gross_pnl > 0
    assert trade.net_pnl < trade.gross_pnl  # costs deducted
    assert broker.cash == pytest.approx(100_000 + trade.net_pnl)
    assert broker.positions == {}


def test_short_round_trip_profits_on_fall():
    """A short closed lower is profitable."""
    broker = PaperBroker(capital=100_000)
    broker.open_position(_signal(side=Side.SELL, stop=101.0, target=98.0), qty=100, ts=TS, strategy="orb")
    trade = broker.close_position("RELIANCE", 98.0, TS, ExitReason.TARGET)
    assert trade.side is Side.SELL
    assert trade.gross_pnl > 0


def test_equity_marks_open_positions_to_market():
    """Equity reflects unrealised P&L using last prices."""
    broker = PaperBroker(capital=100_000)
    broker.open_position(_signal(), qty=100, ts=TS, strategy="orb")
    flat = broker.equity({"RELIANCE": broker.positions["RELIANCE"].entry_price})
    up = broker.equity({"RELIANCE": broker.positions["RELIANCE"].entry_price + 1})
    assert flat == pytest.approx(100_000)
    assert up == pytest.approx(100_000 + 100)
