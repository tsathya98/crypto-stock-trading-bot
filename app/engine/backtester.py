"""Event-driven backtester: replays stored candles through the TradingEngine.

Produces a trade ledger, an equity curve, and performance metrics, and saves
them under data/backtests/<run_id>/ for the dashboard to pick up.

The agent is intentionally not wired here: backtesting thousands of historical
candles would incur significant OpenAI API cost. Use paper mode to evaluate
agent behaviour on a single replayed day.
"""

import logging
from dataclasses import asdict, dataclass
from datetime import datetime

import pandas as pd

from app.analytics.metrics import compute_metrics
from app.config.settings import settings
from app.data.feed import merged_candles
from app.engine.core import TradingEngine

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class BacktestResult:
    """Everything a backtest run produces.

    Attributes:
        trades: One row per closed trade.
        equity: Equity curve indexed by candle timestamp.
        metrics: Summary statistics (see analytics.metrics.compute_metrics).
        run_dir: Directory where artifacts were saved ("" if not saved).
    """

    trades: pd.DataFrame
    equity: pd.DataFrame
    metrics: dict
    run_dir: str


async def run_backtest(
    symbols: list[str], interval: str = settings.candle_interval, save: bool = True
) -> BacktestResult:
    """Run a full backtest over all stored candles for the given symbols.

    Args:
        symbols: NSE tickers to include (must have data in the store).
        interval: Candle interval to replay, e.g. "5m".
        save: Whether to persist trades/equity/metrics under data/backtests/.

    Returns:
        BacktestResult with the trade ledger, equity curve, and metrics.
    """
    engine = TradingEngine()
    equity_points: dict[datetime, float] = {}
    candle_count = 0
    for candle in merged_candles(symbols, interval):
        await engine.on_candle(candle)
        equity_points[candle.ts] = engine.broker.equity(engine.last_prices)
        candle_count += 1

    trades = pd.DataFrame([asdict(t) for t in engine.broker.trades])
    equity = pd.DataFrame(
        {"equity": list(equity_points.values())},
        index=pd.DatetimeIndex(list(equity_points.keys()), name="ts"),
    )
    metrics = compute_metrics(trades, equity)
    logger.info("Backtest done: %d candles, %d trades, net P&L %.2f", candle_count, len(trades), metrics["net_pnl"])

    run_dir = ""
    if save and not equity.empty:
        run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        out = settings.data_dir / "backtests" / run_id
        out.mkdir(parents=True, exist_ok=True)
        trades.to_csv(out / "trades.csv", index=False)
        equity.to_csv(out / "equity.csv")
        pd.Series(metrics).to_json(out / "metrics.json")
        run_dir = str(out)
    return BacktestResult(trades=trades, equity=equity, metrics=metrics, run_dir=run_dir)
