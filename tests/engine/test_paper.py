"""Tests for app/engine/paper.py."""

import json
from datetime import date

import pandas as pd

import app.engine.paper as paper
from app.data.store import save_candles


def _seed_quiet_day():
    """Store a flat RELIANCE day (no breakout, so no trades)."""
    idx = pd.date_range("2026-06-05 09:15", periods=10, freq="5min", tz="Asia/Kolkata")
    df = pd.DataFrame(
        {"open": 100.0, "high": 100.5, "low": 99.5, "close": 100.0, "volume": 1000.0},
        index=idx,
    )
    save_candles("RELIANCE", "5m", df)


async def test_run_paper_day_persists_state_and_ledger(tmp_store, monkeypatch):
    """A paper session writes state.json, trades.csv, and equity.csv."""
    monkeypatch.setattr(paper, "PAPER_DIR", tmp_store / "paper")
    _seed_quiet_day()
    engine = await paper.run_paper_day(["RELIANCE"], date(2026, 6, 5), speed=1e6)

    state = json.loads((tmp_store / "paper" / "state.json").read_text())
    assert state["cash"] == engine.broker.cash
    assert state["positions"] == []
    assert not state["halted"]
    assert (tmp_store / "paper" / "trades.csv").exists()
    equity = pd.read_csv(tmp_store / "paper" / "equity.csv")
    assert len(equity) == 10


async def test_run_paper_day_executes_trades(tmp_store, monkeypatch):
    """A breakout day produces journaled trades through the replay feed."""
    monkeypatch.setattr(paper, "PAPER_DIR", tmp_store / "paper")
    idx = pd.date_range("2026-06-05 09:15", periods=75, freq="5min", tz="Asia/Kolkata")
    close = [100.0] * 3 + [102.0] + [102.5] * 71
    df = pd.DataFrame(
        {
            "open": close,
            "high": [101.0] * 3 + [c + 0.5 for c in close[3:]],
            "low": [99.0] * 3 + [101.5] * 72,
            "close": close,
            "volume": 1000.0,
        },
        index=idx,
    )
    save_candles("RELIANCE", "5m", df)
    engine = await paper.run_paper_day(["RELIANCE"], date(2026, 6, 5), speed=1e6)
    assert len(engine.broker.trades) == 1
    trades = pd.read_csv(tmp_store / "paper" / "trades.csv")
    assert len(trades) == 1
    assert trades.iloc[0]["symbol"] == "RELIANCE"
