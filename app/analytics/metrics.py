"""Performance metrics computed from a trade ledger and an equity curve."""

import numpy as np
import pandas as pd

from app.config.settings import settings

TRADING_MINUTES_PER_DAY = 375  # 9:15 to 15:30 IST
TRADING_DAYS_PER_YEAR = 252


def compute_metrics(trades: pd.DataFrame, equity: pd.DataFrame) -> dict:
    """Summarise a run's performance.

    Args:
        trades: Trade ledger with at least net_pnl/gross_pnl/costs columns.
        equity: Equity curve with an `equity` column indexed by timestamp.

    Returns:
        Dict with: trades, win_rate_pct, net_pnl, gross_pnl, total_costs,
        profit_factor, avg_win, avg_loss, max_drawdown_pct, sharpe,
        return_pct, final_equity.
    """
    if trades.empty:
        return {
            "trades": 0, "win_rate_pct": 0.0, "net_pnl": 0.0, "gross_pnl": 0.0,
            "total_costs": 0.0, "profit_factor": 0.0, "avg_win": 0.0, "avg_loss": 0.0,
            "max_drawdown_pct": 0.0, "sharpe": 0.0, "return_pct": 0.0,
            "final_equity": settings.capital,
        }
    pnl = trades["net_pnl"]
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    gross_win, gross_loss = wins.sum(), -losses.sum()

    curve = equity["equity"]
    running_max = curve.cummax()
    max_drawdown_pct = ((curve - running_max) / running_max).min() * 100

    # Sharpe from daily equity changes, annualised
    daily = curve.resample("1D").last().dropna().pct_change().dropna()
    sharpe = (
        float(daily.mean() / daily.std() * np.sqrt(TRADING_DAYS_PER_YEAR))
        if len(daily) > 1 and daily.std() > 0
        else 0.0
    )

    final_equity = float(curve.iloc[-1])
    return {
        "trades": int(len(trades)),
        "win_rate_pct": round(len(wins) / len(trades) * 100, 2),
        "net_pnl": round(float(pnl.sum()), 2),
        "gross_pnl": round(float(trades["gross_pnl"].sum()), 2),
        "total_costs": round(float(trades["costs"].sum()), 2),
        "profit_factor": round(float(gross_win / gross_loss), 2) if gross_loss > 0 else float("inf"),
        "avg_win": round(float(wins.mean()), 2) if len(wins) else 0.0,
        "avg_loss": round(float(losses.mean()), 2) if len(losses) else 0.0,
        "max_drawdown_pct": round(float(max_drawdown_pct), 2),
        "sharpe": round(sharpe, 2),
        "return_pct": round((final_equity / settings.capital - 1) * 100, 2),
        "final_equity": round(final_equity, 2),
    }
