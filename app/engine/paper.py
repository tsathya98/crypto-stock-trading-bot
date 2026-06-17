"""Paper trading runner: drives the TradingEngine off a paced candle feed.

Persists live state under data/paper/ after every candle so the FastAPI
server and dashboard can observe positions, trades, and the equity curve
while the session runs. Sends pre/post-market Telegram reports when enabled.

Today the feed is a historical-day replay (accelerated or wall-clock); a live
WebSocket feed plugs into the same loop later without engine changes.

The AI agent is auto-enabled when OPENAI_API_KEY and agent_enabled are set.
"""

import json
import logging
from dataclasses import asdict
from datetime import date, datetime

import pandas as pd

from app.config.settings import settings
from app.data.feed import replay_feed
from app.engine.agent import TradingAgent
from app.engine.core import TradingEngine
from app.notify import build_postmarket_report, build_premarket_report, send_telegram

logger = logging.getLogger(__name__)

PAPER_DIR = settings.data_dir / "paper"


def persist_state(engine: TradingEngine) -> None:
    """Write current account state to data/paper/state.json (atomic enough for one writer).

    Args:
        engine: The running TradingEngine.
    """
    PAPER_DIR.mkdir(parents=True, exist_ok=True)
    state = {
        "updated_at": datetime.now().isoformat(),
        "cash": round(engine.broker.cash, 2),
        "equity": round(engine.broker.equity(engine.last_prices), 2),
        "day_pnl": round(engine.risk.day_pnl, 2),
        "halted": engine.risk.halted,
        "agent_enabled": engine.agent is not None,
        "positions": [
            {**asdict(p), "entry_ts": p.entry_ts.isoformat(), "last_price": engine.last_prices.get(p.symbol)}
            for p in engine.broker.positions.values()
        ],
    }
    (PAPER_DIR / "state.json").write_text(json.dumps(state, indent=2, default=str))


def persist_ledger(engine: TradingEngine) -> pd.DataFrame:
    """Write the full trade ledger and equity snapshot to CSV for the API/dashboard.

    Args:
        engine: The running TradingEngine.

    Returns:
        The trade ledger as a DataFrame (used for the post-market report).
    """
    PAPER_DIR.mkdir(parents=True, exist_ok=True)
    trades = pd.DataFrame([asdict(t) for t in engine.broker.trades])
    trades.to_csv(PAPER_DIR / "trades.csv", index=False)
    return trades


async def run_paper_day(symbols: list[str], day: date, speed: float = 60.0) -> TradingEngine:
    """Run one paper-trading session over a replayed trading day.

    Creates a TradingAgent automatically when OPENAI_API_KEY is configured
    and agent_enabled is True. The agent filters every entry signal through
    GPT-5.5 before execution.

    Args:
        symbols: NSE tickers to trade (need stored candles for `day`).
        day: Trading date to replay.
        speed: Replay acceleration (60 = one 5m candle every 5s; 1 = real time).

    Returns:
        The TradingEngine after the session (positions flat, ledger complete).
    """
    await send_telegram(build_premarket_report())
    agent = TradingAgent() if (settings.openai_api_key and settings.agent_enabled) else None
    if agent:
        logger.info("AI agent enabled (model=%s)", settings.openai_model)
    engine = TradingEngine(agent=agent)
    equity_rows = []
    candle_count = 0
    async for candle in replay_feed(symbols, settings.candle_interval, day, speed):
        closed = await engine.on_candle(candle)
        candle_count += 1
        equity_rows.append({"ts": candle.ts, "equity": engine.broker.equity(engine.last_prices)})
        persist_state(engine)
        if closed:
            trades = persist_ledger(engine)
            for trade in closed:
                await send_telegram(
                    f"{'[+]' if trade.net_pnl > 0 else '[-]'} {trade.side} {trade.qty} {trade.symbol}: "
                    f"net Rs {trade.net_pnl:,.2f} ({trade.exit_reason})"
                )
    trades = persist_ledger(engine)
    pd.DataFrame(equity_rows).set_index("ts").to_csv(PAPER_DIR / "equity.csv")
    persist_state(engine)
    logger.info(
        "Paper session %s: %d candles, %d trades, day P&L %.2f, agent=%s",
        day, candle_count, len(trades), engine.risk.day_pnl, agent is not None,
    )
    await send_telegram(build_postmarket_report(trades, engine.risk.day_pnl, engine.risk.halted))
    if agent:
        await agent.close()
    return engine
