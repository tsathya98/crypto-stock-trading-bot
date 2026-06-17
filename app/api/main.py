"""FastAPI server for the trading bot — paper state, backtests, candles, and live WebSocket.

Start with: uvicorn app.api.main:app --port 8000
"""

import asyncio
import json
from contextlib import asynccontextmanager

import pandas as pd
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.config.instruments import INSTRUMENTS
from app.config.runtime import get_runtime, update_runtime
from app.config.settings import settings
from app.data.fetcher import ensure_history
from app.data.live import feed_status, get_prices, run_price_service
from app.data.store import RESAMPLE_RULES, resample_candles
from app.data.symbols import search_symbols
from app.data.yf_live import quote_one
from app.engine.agent_trader import agent_state, agent_tick, run_agent_loop
from app.engine.investright import InvestRightClient, InvestRightError, load_access_token
from app.engine.live_broker import LiveOrderError, live_status, place_live_order
from app.news.engine import billionaire_news, fetch_news
from app.news.research import available_agents, cached_research, prewarm_research, research_symbol
from app.reco.discovery import discover
from app.reco.engine import generate_recommendations
from app.reco.portfolio import accept_reco, close_position, open_manual, portfolio_view, reject_reco
from app.reco.quant import daily_history


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Run the live-price poller, research pre-warmer, and Agent loop."""
    tasks = [
        asyncio.create_task(run_price_service()),
        asyncio.create_task(prewarm_research()),
        asyncio.create_task(run_agent_loop()),
    ]
    yield
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(title="Trading Bot API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

PAPER_DIR = settings.data_dir / "paper"
BACKTESTS_DIR = settings.data_dir / "backtests"


def read_csv_records(path) -> list[dict]:
    """Load a persisted CSV as JSON-safe records.

    Args:
        path: pathlib.Path of the CSV file.

    Returns:
        List of row dicts; empty list if the file does not exist yet.
    """
    if not path.exists():
        return []
    df = pd.read_csv(path)
    return json.loads(df.to_json(orient="records", date_format="iso"))


@app.get("/health")
async def health() -> dict:
    """Liveness probe.

    Returns:
        Static ok payload.
    """
    return {"status": "ok"}


@app.get("/strategies")
async def strategies() -> dict:
    """Return the instrument universe with sector and strategy assignments.

    Returns:
        Symbol -> {sector, strategy} mapping plus key risk settings.
    """
    return {
        "instruments": INSTRUMENTS,
        "risk": {
            "capital": settings.capital,
            "risk_per_trade_pct": settings.risk_per_trade_pct,
            "max_daily_loss_pct": settings.max_daily_loss_pct,
            "max_open_positions": settings.max_open_positions,
            "square_off": settings.square_off.strftime("%H:%M"),
        },
    }


@app.get("/positions")
async def positions() -> dict:
    """Return live paper account state (cash, equity, open positions).

    Returns:
        Contents of data/paper/state.json.

    Raises:
        HTTPException: 404 if no paper session has run yet.
    """
    state_path = PAPER_DIR / "state.json"
    if not state_path.exists():
        raise HTTPException(404, "No paper session state yet - run scripts/run_paper.py")
    return json.loads(state_path.read_text())


@app.get("/trades")
async def trades() -> list[dict]:
    """Return the paper session trade ledger.

    Returns:
        List of closed trades (empty before any trade closes).
    """
    return read_csv_records(PAPER_DIR / "trades.csv")


@app.get("/pnl")
async def pnl() -> dict:
    """Return realised P&L summary for the paper session.

    Returns:
        Net/gross P&L, costs, and trade count from the ledger.
    """
    records = read_csv_records(PAPER_DIR / "trades.csv")
    return {
        "trades": len(records),
        "net_pnl": round(sum(r["net_pnl"] for r in records), 2),
        "gross_pnl": round(sum(r["gross_pnl"] for r in records), 2),
        "costs": round(sum(r["costs"] for r in records), 2),
    }


@app.get("/equity-curve")
async def equity_curve() -> list[dict]:
    """Return the paper session equity curve.

    Returns:
        List of {ts, equity} points.
    """
    return read_csv_records(PAPER_DIR / "equity.csv")


@app.get("/backtests")
async def backtests() -> list[dict]:
    """List saved backtest runs with their metrics.

    Returns:
        One entry per run directory under data/backtests/, newest first.
    """
    if not BACKTESTS_DIR.exists():
        return []
    runs = []
    for run_dir in sorted(BACKTESTS_DIR.iterdir(), reverse=True):
        metrics_path = run_dir / "metrics.json"
        if metrics_path.exists():
            runs.append({"run_id": run_dir.name, "metrics": json.loads(metrics_path.read_text())})
    return runs


@app.get("/backtests/{run_id}/trades")
async def backtest_trades(run_id: str) -> list[dict]:
    """Return the trade ledger of one backtest run.

    Args:
        run_id: Backtest run directory name (from GET /backtests).

    Returns:
        List of closed trades for that run.

    Raises:
        HTTPException: 404 for an unknown run id.
    """
    path = BACKTESTS_DIR / run_id / "trades.csv"
    if not path.exists():
        raise HTTPException(404, f"Unknown backtest run {run_id}")
    return read_csv_records(path)


@app.get("/backtests/{run_id}/equity")
async def backtest_equity(run_id: str) -> list[dict]:
    """Return the equity curve of one backtest run.

    Args:
        run_id: Backtest run directory name.

    Returns:
        List of {ts, equity} points.

    Raises:
        HTTPException: 404 for an unknown run id.
    """
    path = BACKTESTS_DIR / run_id / "equity.csv"
    if not path.exists():
        raise HTTPException(404, f"Unknown backtest run {run_id}")
    return read_csv_records(path)


CHART_INTERVALS = (settings.candle_interval, *RESAMPLE_RULES, "1d")


@app.get("/candles/{symbol}")
async def candles(symbol: str, interval: str = "5m", limit: int = 200) -> list[dict]:
    """Return recent OHLCV candles for a symbol at a chartable interval.

    "5m" serves the stored candles directly; "15m" and "1h" are resampled from
    them; "1d" reads (and refreshes) the daily history the quant factors use.
    All paths backfill on a miss so any searched ticker charts, not just the
    universe.

    Args:
        symbol: NSE ticker, e.g. "RELIANCE".
        interval: One of "5m", "15m", "1h", "1d" (default "5m").
        limit: Max candles to return (default 200).

    Returns:
        List of {ts, open, high, low, close, volume} records.

    Raises:
        HTTPException: 422 for an unsupported interval.
    """
    if interval not in CHART_INTERVALS:
        raise HTTPException(422, f"interval must be one of {', '.join(CHART_INTERVALS)}")
    symbol = symbol.upper()
    if interval == "1d":
        df = await daily_history(symbol)
    else:
        df = await ensure_history(symbol, settings.candle_interval)
        if interval != settings.candle_interval:
            df = resample_candles(df, interval)
    if df.empty:
        return []
    tail = df.tail(limit).copy()
    tail.index.name = "ts"
    tail = tail.reset_index()
    return json.loads(tail.to_json(orient="records", date_format="iso"))


class Decision(BaseModel):
    """User decision on an agent recommendation."""

    action: str  # "accept" | "reject"
    qty: int | None = None


class RuntimeSettings(BaseModel):
    """Dashboard-editable settings."""

    max_investment: float | None = None
    reco_mode: str | None = None  # "agent" | "quant"
    trading_mode: str | None = None  # "paper" | "live"
    agent_enabled: bool | None = None
    agent_max_positions: int | None = None
    agent_per_trade_budget: float | None = None


@app.get("/settings")
async def settings_get() -> dict:
    """Return runtime-tunable settings (investment hard limit, etc.).

    Returns:
        Current values from data/settings.json merged over defaults.
    """
    return get_runtime()


@app.post("/settings")
async def settings_post(body: RuntimeSettings) -> dict:
    """Update runtime settings from the dashboard.

    Args:
        body: Fields to update; max_investment must be positive.

    Returns:
        The full settings dict after the update.

    Raises:
        HTTPException: 422 when max_investment is zero or negative.
    """
    if body.max_investment is not None and body.max_investment <= 0:
        raise HTTPException(422, "max_investment must be positive")
    if body.reco_mode is not None and body.reco_mode not in ("agent", "quant"):
        raise HTTPException(422, "reco_mode must be 'agent' or 'quant'")
    if body.trading_mode is not None and body.trading_mode not in ("paper", "live"):
        raise HTTPException(422, "trading_mode must be 'paper' or 'live'")
    if body.agent_max_positions is not None and not 1 <= body.agent_max_positions <= 10:
        raise HTTPException(422, "agent_max_positions must be between 1 and 10")
    if body.agent_per_trade_budget is not None and body.agent_per_trade_budget <= 0:
        raise HTTPException(422, "agent_per_trade_budget must be positive")
    return update_runtime(
        max_investment=body.max_investment, reco_mode=body.reco_mode,
        trading_mode=body.trading_mode, agent_enabled=body.agent_enabled,
        agent_max_positions=body.agent_max_positions,
        agent_per_trade_budget=body.agent_per_trade_budget,
    )


@app.get("/agent")
async def agent_get() -> dict:
    """Return the autonomous Agent's live state (positions, P&L, action log).

    Read-only and safe to poll — open positions are marked to the live price.

    Returns:
        {enabled, posture, halted, day_pnl, unrealised_pnl, daily_loss_limit,
        config, open, closed_today, actions}.
    """
    return agent_state()


@app.post("/agent/tick")
async def agent_tick_post() -> dict:
    """Force one Agent observe→reason→act cycle now (manual nudge / testing).

    No-ops when the Agent is disabled or the market is closed. Returns the
    refreshed Agent state.
    """
    await agent_tick()
    return agent_state()


@app.get("/discover")
async def discover_stocks(limit: int = 10, refresh: bool = False) -> dict:
    """Ranked stock ideas across the searchable NSE list.

    Quant factor rank (volatility-adjusted momentum, 200-DMA trend, 52-week-high
    proximity, RSI) decorated with yfinance analyst recommendation counts.
    Cached in-process for an hour; pass refresh=true to force a rebuild.

    Args:
        limit: How many top-ranked symbols to return (max 30).
        refresh: Bypass the cache.

    Returns:
        {generated_at, source, items} sorted by score descending.
    """
    return await discover(min(limit, 30), refresh)


@app.get("/news")
async def news(limit: int = 60) -> list[dict]:
    """Return latest Indian financial news from free RSS feeds (cached 5 min).

    Args:
        limit: Max items to return.

    Returns:
        News items with sentiment scores, matched symbols, and billionaire tags.
    """
    return (await fetch_news())[:limit]


@app.get("/news/billionaires")
async def news_billionaires(limit: int = 20) -> list[dict]:
    """Return news mentioning tracked billionaires / marquee investors.

    Args:
        limit: Max items to return.

    Returns:
        Billionaire-tagged items sorted by Indian-market relevance.
    """
    return billionaire_news(await fetch_news())[:limit]


@app.get("/news/agents")
async def news_agents() -> list[dict]:
    """Return the news/search agents wired into the app and their status.

    Returns:
        Agent descriptors with active flags (key-dependent agents show
        inactive when the key is missing — everything else stays keyless).
    """
    return available_agents()


@app.get("/research/{symbol}")
async def research_cached(symbol: str) -> dict:
    """Return the cached research report for a symbol, if one is fresh.

    Cheap and instant — the Trade page calls this on every ticker open so a
    pre-warmed or previously generated report renders with zero wait.

    Args:
        symbol: Any NSE ticker.

    Returns:
        The cached report.

    Raises:
        HTTPException: 404 when nothing fresh is cached (run POST /research).
    """
    report = cached_research(symbol.upper())
    if report is None:
        raise HTTPException(404, f"No cached research for {symbol.upper()}")
    return report


@app.post("/research/{symbol}")
async def research(symbol: str, deep: bool = True, refresh: bool = False) -> dict:
    """Run research for one symbol (served from cache when fresh).

    ``deep=true`` (default) includes the OpenAI web_search brief when
    OPENAI_API_KEY is set — billed per call, 60–150s. ``deep=false`` fetches
    just the keyless Google News headlines in ~1s (any earlier AI brief is
    kept). ``refresh=true`` bypasses the cache.

    Args:
        symbol: Any NSE ticker — the Trade page allows the full searchable list,
            so research is not restricted to the trading universe.
        deep: Include the AI brief (slow, billed) or headlines-only (fast, free).
        refresh: Force a rebuild even when a fresh report is cached.

    Returns:
        {symbol, agent, summary, citations, headlines, generated_at, cached}.
    """
    return await research_symbol(symbol.upper(), deep=deep, refresh=refresh)


@app.get("/recommendations")
async def recommendations() -> list[dict]:
    """Return news-driven buy/sell recommendations with risk-sized quantities.

    Returns:
        Recommendations carrying any saved accept/reject decision.
    """
    return await generate_recommendations()


@app.post("/recommendations/{rec_id}")
async def recommendation_decision(rec_id: str, decision: Decision) -> dict:
    """Accept (optionally with a modified qty) or reject a recommendation.

    Accepting opens a paper position at the live price; rejecting just records
    the decision. No real order is ever placed.

    Args:
        rec_id: Recommendation id.
        decision: {action: "accept"|"reject", qty: final quantity if accepted}.

    Returns:
        The persisted decision.

    Raises:
        HTTPException: 422 on an unknown action; 404 if the id is no longer live.
    """
    if decision.action not in ("accept", "reject"):
        raise HTTPException(422, "action must be 'accept' or 'reject'")
    if decision.action == "accept" and get_runtime().get("trading_mode") == "live":
        raise HTTPException(
            403, "Accepting opens a PAPER position, but trading_mode is 'live'. "
                 "Switch back to paper in Config or trade via POST /live/order."
        )
    if decision.action == "reject":
        return reject_reco(rec_id)
    reco = next((r for r in await generate_recommendations() if r["id"] == rec_id), None)
    if reco is None:
        raise HTTPException(404, "Recommendation no longer available")
    if decision.qty is not None:
        reco["qty"] = decision.qty
    if reco["qty"] < 1:
        raise HTTPException(422, "Quantity is below 1 — raise the investment limit in Config")
    return accept_reco(reco)


@app.get("/ltp")
async def ltp() -> dict:
    """Return live (or delayed) prices for the universe plus feed status.

    Returns:
        {prices: {symbol: {price, change_pct, live}}, status: {...}}.
    """
    return {"prices": get_prices(), "status": feed_status()}


@app.get("/portfolio")
async def portfolio() -> dict:
    """Return the paper portfolio: open positions, closed trades, scoreboard.

    Open positions are marked to live prices and auto-exited on stop/target/
    square-off before returning.

    Returns:
        {open, closed, scoreboard, live_marks}.
    """
    return portfolio_view()


@app.get("/search")
async def search(q: str, limit: int = 10) -> list[dict]:
    """Search the NSE equity list by ticker or company name (autocomplete).

    Args:
        q: Search text (ticker or company-name fragment).
        limit: Max matches to return.

    Returns:
        List of {symbol, name}, best matches first. Any ticker not listed is
        still tradable if yfinance recognises it (see GET /quote/{symbol}).
    """
    return search_symbols(q, limit)


@app.get("/quote/{symbol}")
async def quote(symbol: str) -> dict:
    """Return a live yfinance quote for any NSE ticker (validates existence).

    Args:
        symbol: NSE ticker, e.g. "TATASTEEL".

    Returns:
        {symbol, price, prev_close, change_pct, live}.

    Raises:
        HTTPException: 404 when the ticker is unknown/unavailable on yfinance.
    """
    symbol = symbol.upper()
    q = await quote_one(symbol)
    if q is None:
        raise HTTPException(404, f"No market data for {symbol}")
    price, prev = q["ltp"], q["prev_close"]
    change_pct = round((price - prev) / prev * 100, 2) if prev else None
    return {
        "symbol": symbol,
        "price": round(price, 2),
        "prev_close": round(prev, 2) if prev else None,
        "change_pct": change_pct,
        "live": feed_status().get("market_open", False),
    }


class TradeTicket(BaseModel):
    """A manual paper buy/sell ticket for any ticker."""

    symbol: str
    side: str  # "BUY" | "SELL"
    qty: int
    stop: float = 0.0
    target: float = 0.0


@app.post("/trade")
async def trade(ticket: TradeTicket) -> dict:
    """Open a manual paper position at the live price for any NSE ticker.

    Sizing is bounded by the investment hard limit (qty x price must fit). No
    real order is placed — see POST /live/order for live trading.

    Args:
        ticket: {symbol, side, qty, stop?, target?}.

    Returns:
        The persisted decision {status, id, qty, decided_at}.

    Raises:
        HTTPException: 422 for a bad side/qty or over-limit notional; 404 if the
            ticker has no market data.
    """
    if get_runtime().get("trading_mode") == "live":
        raise HTTPException(
            403, "Paper trading is disabled — trading_mode is 'live'. "
                 "Use POST /live/order, or switch back to paper in Config."
        )
    symbol = ticket.symbol.upper()
    if ticket.side not in ("BUY", "SELL"):
        raise HTTPException(422, "side must be 'BUY' or 'SELL'")
    if ticket.qty < 1:
        raise HTTPException(422, "qty must be at least 1")
    q = await quote_one(symbol)
    if q is None:
        raise HTTPException(404, f"No market data for {symbol}")
    price = q["ltp"]
    max_investment = get_runtime()["max_investment"]
    if price * ticket.qty > max_investment:
        raise HTTPException(
            422,
            f"Notional ₹{price * ticket.qty:,.0f} exceeds the ₹{max_investment:,.0f} "
            f"investment limit — reduce qty or raise the limit in Config",
        )
    return open_manual(symbol, ticket.side, ticket.qty, round(price, 2), ticket.stop, ticket.target)


async def _broker_call(fetch):
    """Run one authenticated broker call with uniform error mapping.

    Args:
        fetch: async callable taking an InvestRightClient.

    Returns:
        The call's payload.

    Raises:
        HTTPException: 401 when no/expired token (re-run ir_login.py); 503 for
            other broker failures (typically the IP whitelist).
    """
    try:
        client = InvestRightClient(load_access_token())
    except InvestRightError as exc:
        raise HTTPException(401, str(exc))
    try:
        return await fetch(client)
    except InvestRightError as exc:
        detail = str(exc)
        if "401" in detail:
            raise HTTPException(401, "Broker session expired — re-run scripts/ir_login.py")
        raise HTTPException(503, f"Broker call failed (check whitelisted IP): {detail}")
    finally:
        await client.close()


@app.get("/broker/portfolio")
async def broker_portfolio() -> dict:
    """REAL broker account snapshot: demat holdings, day positions, and funds.

    Requires a fresh daily token (scripts/ir_login.py) and the whitelisted IP.

    Returns:
        {holdings, positions, funds} straight from InvestRight.
    """
    async def fetch(client: InvestRightClient) -> dict:
        return {
            "holdings": await client.holdings(),
            "positions": await client.positions(),
            "funds": await client.funds(),
        }
    return await _broker_call(fetch)


@app.get("/broker/orders")
async def broker_orders() -> dict:
    """REAL order book and trade book for the day from InvestRight.

    Returns:
        {orders, trades} straight from the broker.
    """
    async def fetch(client: InvestRightClient) -> dict:
        return {"orders": await client.order_book(), "trades": await client.trade_book()}
    return await _broker_call(fetch)


@app.post("/portfolio/{rec_id}/close")
async def portfolio_close(rec_id: str) -> dict:
    """Close an open paper position on demand at the current live price.

    Args:
        rec_id: Id of the open position (manual or accepted recommendation).

    Returns:
        The closed-trade record.

    Raises:
        HTTPException: 404 if no open position has that id.
    """
    view = portfolio_view()  # marks to market / settles any auto-exits first
    pos = next((p for p in view["open"] if p["id"] == rec_id), None)
    if pos is None:
        raise HTTPException(404, "No open position with that id")
    price = pos.get("last_price") or pos["entry_price"]
    return close_position(rec_id, price)


@app.get("/live/status")
async def live_status_get() -> dict:
    """Return the live-trading posture (enabled, dry-run, token, market hours).

    Returns:
        {enabled, dry_run, token_present, market_open}.
    """
    return live_status()


class LiveOrder(BaseModel):
    """A real-money order request (guarded; see app/engine/live_broker.py)."""

    symbol: str
    side: str  # "BUY" | "SELL"
    qty: int
    confirm: bool = False
    product: str = "INTRADAY"  # "INTRADAY" | "DELIVERY"


@app.post("/live/order")
async def live_order(order: LiveOrder) -> dict:
    """Place (or dry-run) a real-money INTRADAY order via InvestRight.

    Disabled (403) unless ``LIVE_TRADING_ENABLED=true``. Even when enabled,
    ``LIVE_TRADING_DRY_RUN`` (default true) rehearses every guardrail and
    resolves the broker security id + token without sending the final order.

    Args:
        order: {symbol, side, qty, confirm}. ``confirm`` must be true.

    Returns:
        The order outcome record (dry-run or placed).

    Raises:
        HTTPException: 403 when live trading is off; 422 when a guardrail blocks
            it or the broker rejects the order.
    """
    if not settings.live_trading_enabled:
        raise HTTPException(403, "Live trading is disabled (set LIVE_TRADING_ENABLED=true)")
    try:
        return await place_live_order(
            order.symbol.upper(), order.side, order.qty, order.confirm, order.product
        )
    except (LiveOrderError, InvestRightError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.websocket("/ws/live")
async def ws_live(websocket: WebSocket) -> None:
    """WebSocket feed: pushes paper session state every 2 seconds.

    Emits {"state": {...}, "equity": [...last 50 points], "trades": [...last 20]}
    or {"error": "no_session"} when no session has run yet.
    """
    await websocket.accept()
    try:
        while True:
            state_path = PAPER_DIR / "state.json"
            if state_path.exists():
                payload = {
                    "state": json.loads(state_path.read_text()),
                    "equity": read_csv_records(PAPER_DIR / "equity.csv")[-50:],
                    "trades": read_csv_records(PAPER_DIR / "trades.csv")[-20:],
                }
            else:
                payload = {"error": "no_session"}
            await websocket.send_json(payload)
            await asyncio.sleep(2)
    except (WebSocketDisconnect, Exception):
        pass
