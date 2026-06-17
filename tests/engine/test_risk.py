"""Tests for app/engine/risk.py."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.config.enums import Side
from app.config.settings import settings
from app.engine.broker import PaperBroker, Trade
from app.engine.risk import RiskManager
from app.strategies.base import Signal

IST = ZoneInfo("Asia/Kolkata")
MORNING = datetime(2026, 6, 5, 10, 0, tzinfo=IST)
LATE = datetime(2026, 6, 5, 15, 5, tzinfo=IST)


def _signal(symbol="RELIANCE", entry=100.0, stop=99.0):
    """Build a test signal with a 1-rupee stop distance by default."""
    return Signal(symbol=symbol, side=Side.BUY, entry=entry, stop=stop, target=0.0, reason="test")


def _loss_trade(net_pnl):
    """Build a closed trade with the given net P&L."""
    return Trade(
        symbol="RELIANCE", side=Side.BUY, qty=1, entry_price=100, exit_price=99,
        entry_ts=MORNING, exit_ts=MORNING, gross_pnl=net_pnl, costs=0.0,
        net_pnl=net_pnl, exit_reason="STOP_LOSS", strategy="orb", reason="test",
    )


def test_sizing_is_constant_rupee_risk():
    """qty = capital * risk% / stop distance (ATR-aware via the stop)."""
    risk = RiskManager()
    risk.on_new_day(date(2026, 6, 5))
    qty = risk.size_signal(_signal(stop=99.0), PaperBroker(), MORNING)
    expected = int(settings.capital * settings.risk_per_trade_pct / 100 / 1.0)
    assert qty == min(expected, int(settings.capital / 100.0))


def test_rejections():
    """Late entries, zero stop distance, and duplicate symbols are rejected."""
    risk = RiskManager()
    risk.on_new_day(date(2026, 6, 5))
    broker = PaperBroker()
    assert risk.size_signal(_signal(), broker, LATE) == 0
    assert risk.size_signal(_signal(stop=100.0), broker, MORNING) == 0
    broker.open_position(_signal(), qty=10, ts=MORNING, strategy="orb")
    assert risk.size_signal(_signal(), broker, MORNING) == 0


def test_max_open_positions_cap(monkeypatch):
    """No new entries once the position count limit is hit."""
    monkeypatch.setattr(settings, "max_open_positions", 1)
    risk = RiskManager()
    risk.on_new_day(date(2026, 6, 5))
    broker = PaperBroker()
    broker.open_position(_signal("INFY"), qty=10, ts=MORNING, strategy="ema_cross")
    assert risk.size_signal(_signal("RELIANCE"), broker, MORNING) == 0


def test_sector_correlation_filter(monkeypatch):
    """The bank-sector cap blocks stacking correlated longs."""
    monkeypatch.setattr(settings, "max_positions_per_sector", 1)
    risk = RiskManager()
    risk.on_new_day(date(2026, 6, 5))
    broker = PaperBroker()
    broker.open_position(_signal("HDFCBANK"), qty=10, ts=MORNING, strategy="vwap_reversion")
    assert risk.size_signal(_signal("ICICIBANK"), broker, MORNING) == 0
    assert risk.size_signal(_signal("INFY"), broker, MORNING) > 0  # other sector fine


def test_kill_switch_trips_and_resets():
    """Breaching the daily loss limit halts trading until the next day."""
    risk = RiskManager()
    risk.on_new_day(date(2026, 6, 5))
    risk.on_trade(_loss_trade(-settings.capital * settings.max_daily_loss_pct / 100 - 1))
    assert risk.halted
    assert risk.size_signal(_signal(), PaperBroker(), MORNING) == 0
    risk.on_new_day(date(2026, 6, 6))
    assert not risk.halted
    assert risk.day_pnl == 0.0
