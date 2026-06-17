"""CoinDCX MCP server — the local "eyes + hands" for the Claude trading agent.

Run locally; Claude Code connects over stdio and calls these tools to read the
market, reason over a fused EMA/RSI signal, and place spot orders on CoinDCX.
Your keys stay in ``.env`` and never leave the machine.

Defence in depth (mirrors the stock bot's live-order guards):
  1. ``crypto_dry_run`` is True by default — ``place_order`` simulates the fill
     and never touches the live endpoint until you flip it off in ``.env``.
  2. Every order's value is capped at ``crypto_max_order_value`` (quote ccy).
  3. The key itself should be created withdrawal-OFF; the trading API has no
     withdrawal endpoint, so funds can never leave the exchange via this bot.
  4. Every attempt (dry or live) is appended to ``data/crypto/orders.json``.

Register it with Claude Code (~/.claude/.mcp.json or `.mcp.json` in the repo):

    {
      "mcpServers": {
        "coindcx": {"command": "uv", "args": ["run", "python", "mcp_server.py"]}
      }
    }
"""

import json
import time
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from app.config.settings import settings
from app.engine.coindcx import CoinDCXClient, CoinDCXError
from app.strategies.base import ema, rsi

mcp = FastMCP("coindcx")

ORDER_LOG = settings.data_dir / "crypto" / "orders.json"
_pair_cache: dict[str, str] = {}  # market symbol -> public candles pair code


async def _pair_for(client: CoinDCXClient, market: str) -> str:
    """Resolve a market symbol (BTCINR) to its public candles pair (I-BTC_INR).

    Args:
        client: An open CoinDCX client.
        market: Market symbol as used for orders/ticker, e.g. ``"BTCINR"``.

    Returns:
        The ``pair`` code the candles endpoint expects.

    Raises:
        CoinDCXError: If the market is not found in the exchange's market list.
    """
    if not _pair_cache:
        for row in await client.markets():
            if row.get("coindcx_name") and row.get("pair"):
                _pair_cache[row["coindcx_name"]] = row["pair"]
    pair = _pair_cache.get(market)
    if pair is None:
        raise CoinDCXError(f"unknown market {market!r} — call get_markets first")
    return pair


def _analyze(candles: list[dict]) -> dict:
    """Fuse trend (EMA 9/21) and momentum (RSI 14) into a directional signal.

    Args:
        candles: OHLCV dicts, oldest first (>= 22 needed for a real read).

    Returns:
        ``{price, ema9, ema21, rsi, side, score, confidence, stop, target,
        reason}``. ``side`` is BUY/SELL/FLAT; ``confidence`` reflects how much
        trend and momentum agree.
    """
    closes = [float(c["close"]) for c in candles]
    if len(closes) < 22:
        return {"side": "FLAT", "confidence": 0.0, "reason": "insufficient history"}
    price = closes[-1]
    ema9, ema21, r = ema(closes, 9), ema(closes, 21), rsi(closes, 14)
    trend_up = ema9 > ema21
    mom_up = r >= 55
    mom_down = r <= 45
    # Volatility from recent candle ranges — drives the stop distance.
    vol = sum((float(c["high"]) - float(c["low"])) / float(c["close"]) for c in candles[-14:]) / 14
    bull = trend_up and mom_up
    bear = (not trend_up) and mom_down
    if bull:
        side, conf = "BUY", min(1.0, 0.5 + (r - 55) / 90 + abs(ema9 - ema21) / price)
        stop, target = price * (1 - 1.5 * vol), price * (1 + 2.25 * vol)
    elif bear:
        side, conf = "SELL", min(1.0, 0.5 + (45 - r) / 90 + abs(ema9 - ema21) / price)
        stop, target = price * (1 + 1.5 * vol), price * (1 - 2.25 * vol)
    else:
        # Trend and momentum disagree → low-conviction, no trade.
        side, conf, stop, target = "FLAT", 0.25, 0.0, 0.0
    return {
        "price": round(price, 4),
        "ema9": round(ema9, 4),
        "ema21": round(ema21, 4),
        "rsi": round(r, 1),
        "side": side,
        "confidence": round(conf, 2),
        "stop": round(stop, 4),
        "target": round(target, 4),
        "reason": f"EMA9 {'>' if trend_up else '<='} EMA21, RSI {r:.0f}",
    }


def _log_order(record: dict) -> None:
    """Append one order attempt (dry or live) to the audit log.

    Args:
        record: The order record to persist.
    """
    ORDER_LOG.parent.mkdir(parents=True, exist_ok=True)
    log = json.loads(ORDER_LOG.read_text()) if ORDER_LOG.exists() else []
    log.append(record)
    ORDER_LOG.write_text(json.dumps(log, indent=2))


@mcp.tool()
async def get_markets(quote: str = "") -> list[dict]:
    """List active spot markets, optionally filtered by quote currency.

    Args:
        quote: Quote currency filter, e.g. ``"INR"`` or ``"USDT"``. Empty =
            use ``crypto_quote`` from settings.

    Returns:
        Compact rows ``{market, base, quote, min_quantity}`` for each pair.
    """
    quote = (quote or settings.crypto_quote).upper()
    client = CoinDCXClient()
    try:
        rows = await client.markets()
    finally:
        await client.close()
    return [
        {
            "market": r.get("coindcx_name"),
            "base": r.get("base_currency_short_name"),
            "quote": r.get("target_currency_short_name"),
            "min_quantity": r.get("min_quantity"),
        }
        for r in rows
        if r.get("target_currency_short_name", "").upper() == quote
    ]


@mcp.tool()
async def get_ticker(market: str) -> dict:
    """Latest price and 24h move for one market.

    Args:
        market: Market symbol, e.g. ``"BTCINR"``.

    Returns:
        ``{market, last_price, bid, ask, change_24h, volume}``.
    """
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
async def analyze(market: str, interval: str = "5m") -> dict:
    """Read a market and return a fused EMA/RSI signal with stop and target.

    Args:
        market: Market symbol, e.g. ``"BTCINR"``.
        interval: Candle interval (1m/5m/15m/1h/1d). Default 5m.

    Returns:
        The signal dict from the analyzer (side, confidence, stop, target, ...),
        with ``market`` and ``interval`` echoed back.
    """
    client = CoinDCXClient()
    try:
        pair = await _pair_for(client, market)
        candles = await client.candles(pair, interval=interval, limit=120)
    finally:
        await client.close()
    return {"market": market, "interval": interval, **_analyze(candles)}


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
        {"currency": r["currency"], "balance": float(r["balance"]), "locked": float(r["locked_balance"])}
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
        price: Limit price (required for limit orders; for market orders it is
            only used to value the order against the cap — omit to fetch the
            live last price).

    Returns:
        ``{status, dry_run, market, side, quantity, value, order}`` where
        ``status`` is ``simulated`` (dry run) or ``placed`` (live).

    Raises:
        CoinDCXError: If the order value exceeds the cap.
    """
    side = side.lower()
    client = CoinDCXClient()
    try:
        ref_price = price or float((await client.ticker(market)).get("last_price", 0))
        value = quantity * ref_price
        if value > settings.crypto_max_order_value:
            raise CoinDCXError(
                f"order value {value:.2f} exceeds cap {settings.crypto_max_order_value:.2f} "
                f"({settings.crypto_quote}) — lower the quantity or raise crypto_max_order_value"
            )
        record = {
            "ts": int(time.time() * 1000),
            "market": market,
            "side": side,
            "quantity": quantity,
            "order_type": order_type,
            "ref_price": ref_price,
            "value": round(value, 2),
            "dry_run": settings.crypto_dry_run,
        }
        if settings.crypto_dry_run:
            record["status"] = "simulated"
            _log_order(record)
            return {**record, "order": None}
        order = await client.place_order(market, side, quantity, order_type, price)
        record["status"] = "placed"
        record["order"] = order
        _log_order(record)
        return record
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
