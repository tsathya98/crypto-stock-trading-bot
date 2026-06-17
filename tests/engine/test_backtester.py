"""Tests for app/engine/backtester.py."""

from pathlib import Path

import pandas as pd

from app.data.store import save_candles
from app.engine.backtester import run_backtest


def _seed_orb_day(tmp_store):
    """Store one RELIANCE day where ORB enters long and squares off."""
    idx = pd.date_range("2026-06-05 09:15", periods=75, freq="5min", tz="Asia/Kolkata")
    close = [100.0, 100.0, 100.0, 102.0] + [102.5] * 71  # range, breakout, drift
    df = pd.DataFrame(
        {
            "open": close,
            "high": [c + 0.5 for c in close],
            "low": [99.0] * 3 + [101.5] * 72,  # opening range low 99, never re-hits stop
            "close": close,
            "volume": 1000.0,
        },
        index=idx,
    )
    df.iloc[:3, df.columns.get_loc("high")] = 101.0
    save_candles("RELIANCE", "5m", df)


async def test_run_backtest_produces_trades_and_metrics(tmp_store):
    """A seeded ORB day yields one square-off trade, an equity curve, and metrics."""
    _seed_orb_day(tmp_store)
    result = await run_backtest(["RELIANCE"], "5m", save=False)
    assert len(result.trades) == 1
    assert result.trades.iloc[0]["exit_reason"] == "SQUARE_OFF"
    assert not result.equity.empty
    assert result.metrics["trades"] == 1
    assert result.run_dir == ""


async def test_run_backtest_saves_artifacts(tmp_store):
    """save=True writes trades/equity/metrics under data/backtests/<run_id>/."""
    _seed_orb_day(tmp_store)
    result = await run_backtest(["RELIANCE"], "5m", save=True)
    run_dir = Path(result.run_dir)
    assert (run_dir / "trades.csv").exists()
    assert (run_dir / "equity.csv").exists()
    assert (run_dir / "metrics.json").exists()


async def test_run_backtest_empty_store(tmp_store):
    """No stored data yields an empty, zero-metric result."""
    result = await run_backtest(["RELIANCE"], "5m", save=False)
    assert result.trades.empty
    assert result.metrics["trades"] == 0
