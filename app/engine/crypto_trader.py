"""Guarded CoinDCX order execution + market metadata — the bot's "hands".

The single place an order is placed, by anything (the MCP ``place_order`` tool
or the autonomous loop). Defence in depth, mirroring the stock ``live_broker``:

  1. ``crypto_dry_run`` (default True) → the fill is simulated; the live
     endpoint is never called. Flip to False only after a clean rehearsal.
  2. The order value (``quantity × ref_price``) is capped at
     ``crypto_max_order_value`` — except exits (``is_exit``), which must always
     be allowed through so a position can be flattened.
  3. The quantity is quantised to the market's lot ``step`` and exchange
     minimums (``min_quantity``/``min_notional``) are enforced on entries.
  4. Every attempt (dry or live) is appended to ``data/crypto/orders.json`` and
     applied to the paper book (``crypto_book.record_fill``).

Callers pass an already-open ``CoinDCXClient`` so a single loop tick reuses one
connection across many calls; the caller owns its lifecycle.
"""

import json
import time

from app.config.settings import settings
from app.engine.coindcx import CoinDCXClient, CoinDCXError
from app.engine.crypto_book import record_fill

ORDER_LOG = settings.data_dir / "crypto" / "orders.json"
_markets: dict[str, dict] = {}  # coindcx_name (e.g. BTCINR) -> full market-detail row


async def market_row(client: CoinDCXClient, market: str) -> dict:
    """Return the cached market-detail row for a market symbol (e.g. BTCINR).

    Populates the cache from ``markets_details`` on first use, then serves it for
    pair-code resolution and min-size checks.

    Args:
        client: An open CoinDCX client.
        market: Market symbol as used for orders/ticker, e.g. ``"BTCINR"``.

    Returns:
        The market-detail dict (carries ``pair``, ``min_quantity``, ``min_notional``).

    Raises:
        CoinDCXError: If the market is not found in the exchange's market list.
    """
    if not _markets:
        for entry in await client.markets():
            name = entry.get("coindcx_name")
            if name:
                _markets[name] = entry
    row = _markets.get(market)
    if row is None:
        raise CoinDCXError(f"unknown market {market!r} — call get_markets to list valid ones")
    return row


async def pair_for(client: CoinDCXClient, market: str) -> str:
    """Resolve a market symbol (BTCINR) to its public candles pair (I-BTC_INR)."""
    return (await market_row(client, market))["pair"]


def _log_order(record: dict) -> None:
    """Append one order attempt (dry or live) to the audit log.

    Args:
        record: The order record to persist.
    """
    ORDER_LOG.parent.mkdir(parents=True, exist_ok=True)
    log = json.loads(ORDER_LOG.read_text()) if ORDER_LOG.exists() else []
    log.append(record)
    ORDER_LOG.write_text(json.dumps(log, indent=2))


async def execute_order(
    client: CoinDCXClient,
    market: str,
    side: str,
    quantity: float,
    order_type: str = "market_order",
    price: float = 0.0,
    is_exit: bool = False,
) -> dict:
    """Place a spot order through the dry-run / value-cap / audit-log guards.

    Args:
        client: An open CoinDCX client (the caller owns its lifecycle).
        market: Market symbol, e.g. ``"BTCINR"``.
        side: ``"buy"`` or ``"sell"``.
        quantity: Base-asset quantity to trade.
        order_type: ``"market_order"`` or ``"limit_order"``.
        price: Limit price (required for limit orders; for market orders it only
            values the order against the cap — omit to fetch the live last price).
        is_exit: True for a position-closing sell — skips the value cap and
            exchange minimums so a held position can always be flattened.

    Returns:
        ``{ts, market, side, quantity, order_type, ref_price, value, dry_run,
        status, position, order}`` — ``status`` is ``simulated`` (dry run) or
        ``placed`` (live); ``position`` is the paper-book result of the fill.

    Raises:
        CoinDCXError: On invalid input, an entry below the exchange minimum, or
            an entry valued above ``crypto_max_order_value``.
    """
    side, market = side.lower(), market.upper()
    if side not in ("buy", "sell"):
        raise CoinDCXError(f"side must be 'buy' or 'sell', got {side!r}")
    if quantity <= 0:
        raise CoinDCXError("quantity must be positive")
    if order_type not in ("market_order", "limit_order"):
        raise CoinDCXError(
            f"order_type must be 'market_order' or 'limit_order', got {order_type!r}"
        )
    if order_type == "limit_order" and price <= 0:
        raise CoinDCXError("a limit_order needs a positive price")

    row = await market_row(client, market)
    ref_price = price or float((await client.ticker(market)).get("last_price", 0))
    step = float(row.get("step") or 0)
    if step:  # quantise to the exchange lot size — floor on a sell (never exceed holdings), nearest on a buy
        prec = int(row.get("target_currency_precision") or 8)
        steps = int(quantity / step) if side == "sell" else round(quantity / step)
        quantity = round(steps * step, prec)
        if quantity <= 0:
            raise CoinDCXError(f"quantity rounds to zero at {market}'s step size {step}")
    value = quantity * ref_price
    if not is_exit:
        min_qty = float(row.get("min_quantity") or 0)
        if min_qty and quantity < min_qty:
            raise CoinDCXError(f"quantity {quantity} is below {market}'s minimum {min_qty}")
        min_notional = float(row.get("min_notional") or 0)
        if min_notional and value < min_notional:
            raise CoinDCXError(
                f"order value {value:.2f} is below {market}'s minimum notional {min_notional}"
            )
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
        "is_exit": is_exit,
    }
    if settings.crypto_dry_run:
        record["status"] = "simulated"
        record["position"] = record_fill(market, side, quantity, ref_price)
        record["order"] = None
    else:
        order = await client.place_order(market, side, quantity, order_type, price)
        record["status"] = "placed"
        record["order"] = order
        record["position"] = record_fill(market, side, quantity, ref_price)
    _log_order(record)
    return record
