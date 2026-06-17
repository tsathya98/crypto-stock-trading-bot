"""Tests for app/engine/core.py."""

from app.config.enums import ExitReason, Side
from app.config.settings import settings
from app.engine.core import TradingEngine


def _orb_entry_candles(make_candle, symbol="RELIANCE"):
    """Candles that make an ORB-assigned symbol enter long at ~102."""
    opening = [
        make_candle(symbol=symbol, minutes=i * 5, high=101.0, low=99.0, close=100.0)
        for i in range(3)
    ]
    breakout = make_candle(symbol=symbol, minutes=15, high=102.5, low=101.5, close=102.0)
    return opening + [breakout]


async def test_entry_then_stop_loss_exit(make_candle):
    """An ORB breakout opens a position; a dip through the stop closes it."""
    engine = TradingEngine()
    for candle in _orb_entry_candles(make_candle):
        await engine.on_candle(candle)
    assert "RELIANCE" in engine.broker.positions
    position = engine.broker.positions["RELIANCE"]
    assert position.side is Side.BUY
    assert position.stop == 99.0

    crash = make_candle(minutes=20, high=101.0, low=98.0, close=98.5)
    closed = await engine.on_candle(crash)
    assert len(closed) == 1
    assert closed[0].exit_reason is ExitReason.STOP_LOSS
    assert closed[0].exit_price < closed[0].entry_price
    assert engine.broker.positions == {}


async def test_square_off_closes_at_cutoff(make_candle):
    """An open position is force-closed at the 15:20 square-off."""
    engine = TradingEngine()
    for candle in _orb_entry_candles(make_candle):
        await engine.on_candle(candle)
    # 9:15 + 365 min = 15:20; price drifts inside stop/target bounds
    square_off = make_candle(minutes=365, high=103.0, low=101.0, close=102.5)
    closed = await engine.on_candle(square_off)
    assert len(closed) == 1
    assert closed[0].exit_reason is ExitReason.SQUARE_OFF


async def test_target_exit_books_profit(make_candle):
    """A rally through the target exits with TARGET and positive gross P&L."""
    engine = TradingEngine()
    for candle in _orb_entry_candles(make_candle):
        await engine.on_candle(candle)
    target = engine.broker.positions["RELIANCE"].target
    rally = make_candle(minutes=20, high=target + 1, low=101.5, close=target + 0.5)
    closed = await engine.on_candle(rally)
    assert closed[0].exit_reason is ExitReason.TARGET
    assert closed[0].gross_pnl > 0


async def test_kill_switch_flattens_other_positions(make_candle, monkeypatch):
    """A loss breaching the daily limit closes every open position."""
    monkeypatch.setattr(settings, "max_daily_loss_pct", 0.001)
    engine = TradingEngine()
    # Two ORB symbols enter long on the same breakout pattern
    for symbol in ("RELIANCE", "TATASTEEL"):
        for candle in _orb_entry_candles(make_candle, symbol):
            await engine.on_candle(candle)
    assert len(engine.broker.positions) == 2
    crash = make_candle(symbol="RELIANCE", minutes=20, high=101.0, low=98.0, close=98.5)
    closed = await engine.on_candle(crash)
    assert len(closed) == 2
    assert {t.exit_reason for t in closed} == {ExitReason.STOP_LOSS, ExitReason.KILL_SWITCH}
    assert engine.broker.positions == {}
    assert engine.risk.halted


async def test_late_signal_rejected_by_risk(make_candle):
    """A breakout after the 15:00 entry cutoff produces no position."""
    engine = TradingEngine()
    for i in range(3):
        await engine.on_candle(make_candle(minutes=i * 5, high=101.0, low=99.0, close=100.0))
    # 9:15 + 350 min = 15:05 - after entry cutoff, before square-off
    late_breakout = make_candle(minutes=350, high=102.5, low=101.5, close=102.0)
    await engine.on_candle(late_breakout)
    assert engine.broker.positions == {}


async def test_unknown_symbol_is_ignored(make_candle):
    """Candles for symbols outside the universe never open positions."""
    engine = TradingEngine()
    for i in range(10):
        await engine.on_candle(make_candle(symbol="NOTINUNIVERSE", minutes=i * 5, close=100 + i))
    assert engine.broker.positions == {}
    assert engine.broker.trades == []
