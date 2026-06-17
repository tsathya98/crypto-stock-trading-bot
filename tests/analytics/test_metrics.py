"""Tests for app/analytics/metrics.py."""

import pandas as pd
import pytest

from app.analytics.metrics import compute_metrics
from app.config.settings import settings


def test_empty_trades_zero_metrics():
    """No trades yields a zeroed summary at starting capital."""
    metrics = compute_metrics(pd.DataFrame(), pd.DataFrame())
    assert metrics["trades"] == 0
    assert metrics["net_pnl"] == 0.0
    assert metrics["final_equity"] == settings.capital


def test_metrics_math():
    """Win rate, profit factor, drawdown, and return are computed correctly."""
    trades = pd.DataFrame(
        {
            "net_pnl": [500.0, -250.0, 1000.0, -250.0],
            "gross_pnl": [600.0, -200.0, 1100.0, -200.0],
            "costs": [100.0, 50.0, 100.0, 50.0],
        }
    )
    idx = pd.date_range("2026-06-01 09:15", periods=4, freq="1D", tz="Asia/Kolkata")
    equity = pd.DataFrame(
        {"equity": [100_500.0, 100_250.0, 101_250.0, 101_000.0]}, index=idx
    )
    metrics = compute_metrics(trades, equity)
    assert metrics["trades"] == 4
    assert metrics["win_rate_pct"] == 50.0
    assert metrics["net_pnl"] == 1000.0
    assert metrics["profit_factor"] == 3.0  # 1500 win / 500 loss
    assert metrics["avg_win"] == 750.0
    assert metrics["avg_loss"] == -250.0
    assert metrics["max_drawdown_pct"] == pytest.approx(-0.247, abs=0.01)
    assert metrics["final_equity"] == 101_000.0
    assert metrics["return_pct"] == 1.0


def test_profit_factor_infinite_when_no_losses():
    """All-winning ledgers report an infinite profit factor."""
    trades = pd.DataFrame({"net_pnl": [100.0], "gross_pnl": [120.0], "costs": [20.0]})
    idx = pd.date_range("2026-06-01", periods=1, tz="Asia/Kolkata")
    metrics = compute_metrics(trades, pd.DataFrame({"equity": [100_100.0]}, index=idx))
    assert metrics["profit_factor"] == float("inf")
    assert metrics["win_rate_pct"] == 100.0
