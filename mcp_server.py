"""CoinDCX MCP server — the local "eyes + hands" for the Claude trading agent.

Run locally; Claude Code connects over stdio and calls these tools to read the
market, reason over a fused EMA/RSI signal, and place spot orders on CoinDCX.
Your keys stay in ``.env`` and never leave the machine.

The signal (``app/engine/crypto_signal.py``), the guarded order path
(``app/engine/crypto_trader.py``), and the paper book
(``app/engine/crypto_book.py``) are shared with the autonomous loop — these
tools are thin wrappers so the manual (Claude-driven) and automated paths behave
identically. Defence in depth (dry-run default, value cap, audit log,
withdrawal-off key) lives in ``crypto_trader``.

Register it with Claude Code (~/.claude/.mcp.json or `.mcp.json` in the repo):

    {
      "mcpServers": {
        "coindcx": {"command": "uv", "args": ["run", "python", "mcp_server.py"]}
      }
    }
"""

import json

from mcp.server.fastmcp import FastMCP

from app.config.settings import settings
from app.engine.coindcx import CoinDCXClient
from app.engine.crypto_book import load_book, mark
from app.engine.crypto_scanner import scan_markets
from app.engine.crypto_signal import analyze_candles
from app.engine.crypto_trader import ORDER_LOG, execute_order, pair_for

mcp = FastMCP("coindcx")


@mcp.tool()
async def get_markets(quote: str = "") -> list[dict]:
    """List active spot markets, optionally filtered by quote currency.

    Args:
        quote: Quote currency filter, e.g. ``"INR"`` or ``"USDT"``. Empty =
            use ``crypto_quote`` from settings.

    Returns:
        Compact rows ``{market, base, quote, min_quantity, min_notional}``.
    """
    quote = (quote or settings.crypto_quote).upper()
    client = CoinDCXClient()
    try:
        rows = await client.markets()
    finally:
        await client.close()
    # CoinDCX reverses the usual convention: base_currency is the pay-with
    # currency (INR/USDT), target_currency is the coin (BTC).
    return [
        {
            "market": r.get("coindcx_name"),
            "base": r.get("target_currency_short_name"),  # the coin, e.g. BTC
            "quote": r.get("base_currency_short_name"),  # pay-with ccy, e.g. INR
            "min_quantity": r.get("min_quantity"),
            "min_notional": r.get("min_notional"),  # min order value in quote ccy
        }
        for r in rows
        if r.get("base_currency_short_name", "").upper() == quote and r.get("status") == "active"
    ]


@mcp.tool()
async def get_ticker(market: str) -> dict:
    """Latest price and 24h move for one market.

    Args:
        market: Market symbol, e.g. ``"BTCINR"``.

    Returns:
        ``{market, last_price, bid, ask, change_24h, volume}``.
    """
    market = market.upper()
    client = CoinDCXClient()
    try:
        t = await client.ticker(market)
    finally:
        await client.close()
    return {
        "market": market,
        "last_price": float(t.get("last_price", 0)),
        "bid": float(t.get("bid", 0)),
        "ask": float(t.get("ask", 0)),
        "change_24h": t.get("change_24_hour"),
        "volume": t.get("volume"),
    }


@mcp.tool()
async def analyze(market: str, interval: str = "1h") -> dict:
    """Read a market and return a fused EMA/RSI signal with stop and target.

    Args:
        market: Market symbol, e.g. ``"BTCINR"``.
        interval: Candle interval (1m/5m/15m/1h/1d). Default 1h.

    Returns:
        The signal dict (side, confidence, stop, target, ...) with ``market``
        and ``interval`` echoed back.
    """
    market = market.upper()
    client = CoinDCXClient()
    try:
        pair = await pair_for(client, market)
        candles = await client.candles(pair, interval=interval, limit=120)
    finally:
        await client.close()
    return {"market": market, "interval": interval, **analyze_candles(candles)}


@mcp.tool()
async def scan(quote: str = "", interval: str = "1h", top_n: int = 8) -> list[dict]:
    """Scan the whole quote-currency market and rank it by signal strength.

    Ranks every spot pair in the quote currency by 24h liquidity, reads the most
    liquid slice through the EMA/RSI signal, and returns them best-first (BUY
    candidates by confidence, then the rest) — so you can decide what to trade
    across the market instead of a fixed watchlist.

    Args:
        quote: Quote currency, e.g. ``"INR"`` or ``"USDT"``. Empty = ``crypto_quote``.
        interval: Candle interval for the signal read. Default 1h.
        top_n: Number of ranked candidates to return.

    Returns:
        Up to ``top_n`` signal dicts (each with ``market``, side, confidence,
        stop, target, ...), sorted best-first.
    """
    client = CoinDCXClient()
    try:
        return await scan_markets(
            client,
            quote=(quote or settings.crypto_quote).upper(),
            interval=interval,
            universe=settings.crypto_scan_universe,
            top_n=top_n,
            min_confidence=settings.crypto_min_confidence,
        )
    finally:
        await client.close()


@mcp.tool()
async def get_balance() -> list[dict]:
    """Account balances per currency (only non-zero rows).

    Returns:
        List of ``{currency, balance, locked}`` for currencies you hold.
    """
    client = CoinDCXClient()
    try:
        rows = await client.balances()
    finally:
        await client.close()
    return [
        {
            "currency": r["currency"],
            "balance": float(r["balance"]),
            "locked": float(r["locked_balance"]),
        }
        for r in rows
        if float(r["balance"]) or float(r["locked_balance"])
    ]


@mcp.tool()
async def place_order(
    market: str,
    side: str,
    quantity: float,
    order_type: str = "market_order",
    price: float = 0.0,
) -> dict:
    """Place a spot order — guarded by dry-run, a value cap, and an audit log.

    The order value (``quantity × price``) must not exceed
    ``crypto_max_order_value``. When ``crypto_dry_run`` is on (default), the
    fill is simulated and the live endpoint is never called.

    Args:
        market: Market symbol, e.g. ``"BTCINR"``.
        side: ``"buy"`` or ``"sell"``.
        quantity: Amount of the base asset to trade.
        order_type: ``"market_order"`` or ``"limit_order"``.
        price: Limit price (required for limit orders; for market orders it only
            values the order against the cap — omit to fetch the live last price).

    Returns:
        The order record from ``crypto_trader.execute_order`` (status, value,
        dry_run, the paper-book position result, and the live order if placed).
    """
    client = CoinDCXClient()
    try:
        return await execute_order(client, market, side, quantity, order_type, price)
    finally:
        await client.close()


@mcp.tool()
async def get_open_orders(market: str) -> dict:
    """Open (un-filled) orders for a market.

    Args:
        market: Market symbol, e.g. ``"BTCINR"``.

    Returns:
        The active-orders payload from CoinDCX.
    """
    market = market.upper()
    client = CoinDCXClient()
    try:
        return await client.active_orders(market)
    finally:
        await client.close()


@mcp.tool()
async def cancel_order(order_id: str) -> dict:
    """Cancel one open order by id.

    Args:
        order_id: The order id from ``place_order``/``get_open_orders``.

    Returns:
        The cancel-confirmation payload.
    """
    client = CoinDCXClient()
    try:
        return await client.cancel_order(order_id)
    finally:
        await client.close()


@mcp.tool()
async def get_positions() -> dict:
    """Paper book: open positions marked to live prices, realised/unrealised PnL.

    Marks every open position against its current ticker, appends an equity
    snapshot to ``data/crypto/equity.json``, and returns the full book view.

    Returns:
        ``{cash, starting_cash, equity, realised_pnl, unrealised_pnl,
        return_pct, open, closed, scoreboard}`` from the paper book.
    """
    open_markets = list(load_book()["open"])
    prices: dict[str, float] = {}
    if open_markets:
        client = CoinDCXClient()
        try:
            for m in open_markets:
                prices[m] = float((await client.ticker(m)).get("last_price", 0))
        finally:
            await client.close()
    return mark(prices)


@mcp.tool()
def trade_log() -> list[dict]:
    """Return every order attempt recorded so far (newest first).

    Returns:
        The contents of ``data/crypto/orders.json``, or an empty list.
    """
    if not ORDER_LOG.exists():
        return []
    return list(reversed(json.loads(ORDER_LOG.read_text())))


if __name__ == "__main__":
    mcp.run()
