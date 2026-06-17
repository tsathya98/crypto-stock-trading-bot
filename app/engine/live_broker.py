"""Live (real-money) order placement via InvestRight — guarded, audited.

This is the ONLY place in the codebase that can move real money, so it is
defended in depth:

1. ``settings.live_trading_enabled`` is False by default — orders are impossible
   until it is explicitly turned on in ``.env``.
2. ``settings.live_trading_dry_run`` is True by default — even when enabled,
   every guardrail and the security-id / token resolution run, but the final
   POST to the broker is short-circuited. A dry run therefore surfaces real
   preconditions (expired token, unresolved security id, IP not whitelisted)
   *before* you ever send a live order.
3. The caller must pass ``confirm=True`` per order — no accidental fires.
4. The investment hard limit (shared with the paper recommendation sizing),
   market-hours, and entry-cutoff checks all apply.
5. Every attempt — dry or live, success or failure — is appended to
   ``data/live_orders.json``.

Exit semantics are deliberately simple (the autonomous orchestrator is out of
scope): an order here is **entry only**. INTRADAY positions exit via the
broker's auto square-off or a manual opposite-side order; DELIVERY (normal/CNC)
buys land in the demat and are sold whenever you choose. There is no
bot-managed stop watching the position, so this module never places a
stop-loss leg.
"""

import json
import logging
from datetime import datetime, time

from app.config.runtime import get_runtime
from app.config.settings import settings
from app.data.live import IST, is_market_open, resolve_security_ids
from app.data.yf_live import quote_one
from app.engine.investright import InvestRightClient, InvestRightError, TOKEN_FILE, load_access_token

logger = logging.getLogger(__name__)

ENTRY_CUTOFF = time(15, 0)  # mirrors risk.py — no fresh entries near square-off
AUDIT_PATH = settings.data_dir / "live_orders.json"

# InvestRight REJECTS market orders from API ("merchant") clients — only LIMIT
# is allowed. We therefore place a marketable limit: LTP nudged by a small
# buffer in the order's favour so it fills immediately like a market order,
# rounded to the NSE tick so the exchange accepts the price.
TICK_SIZE = 0.05
LIMIT_BUFFER_PCT = 0.25
PRODUCTS = ("INTRADAY", "DELIVERY")


def _marketable_limit(ltp: float, side: str) -> float:
    """Limit price that should fill immediately at/near the live price.

    Args:
        ltp: Last traded price.
        side: "BUY" (price nudged up) or "SELL" (nudged down).

    Returns:
        Tick-aligned limit price.
    """
    import math

    if side == "BUY":
        return round(math.ceil(ltp * (1 + LIMIT_BUFFER_PCT / 100) / TICK_SIZE) * TICK_SIZE, 2)
    return round(math.floor(ltp * (1 - LIMIT_BUFFER_PCT / 100) / TICK_SIZE) * TICK_SIZE, 2)


class LiveOrderError(RuntimeError):
    """Raised when a live order is blocked by a guardrail or rejected."""


def _audit(record: dict) -> None:
    """Append one order attempt to the live-order audit log.

    Args:
        record: The order attempt outcome to persist.
    """
    AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
    log = json.loads(AUDIT_PATH.read_text()) if AUDIT_PATH.exists() else []
    log.append(record)
    AUDIT_PATH.write_text(json.dumps(log, indent=2))


def live_status() -> dict:
    """Return the current live-trading posture for the dashboard.

    Returns:
        {enabled, dry_run, token_present, market_open}.
    """
    return {
        "enabled": settings.live_trading_enabled,
        "dry_run": settings.live_trading_dry_run,
        "token_present": TOKEN_FILE.exists(),
        "market_open": is_market_open(),
    }


async def place_live_order(
    symbol: str, side: str, qty: int, confirm: bool = False, product: str = "INTRADAY",
    is_exit: bool = False,
) -> dict:
    """Place (or dry-run) a single real-money order as a marketable LIMIT.

    InvestRight only accepts LIMIT orders from API clients, so the order is
    priced at the live LTP plus a small buffer in its favour (fills like a
    market order). Runs every guardrail and resolves the broker security id +
    access token regardless of dry-run, so a dry run is a faithful rehearsal.
    Only the final network POST is skipped when dry-run is on.

    Args:
        symbol: NSE ticker, e.g. "RELIANCE".
        side: "BUY" or "SELL".
        qty: Shares to trade (must be >= 1).
        confirm: Must be True — explicit per-order acknowledgement.
        product: "INTRADAY" (broker auto square-off, 15:00 entry cutoff) or
            "DELIVERY" (normal/CNC — shares land in your demat, no cutoff).

    Returns:
        {dry_run, status, symbol, side, qty, product, price, limit_price,
        notional, security_id, order_id, ts} describing the outcome.

    Raises:
        LiveOrderError: If any guardrail blocks the order or the broker rejects it.
    """
    ts = datetime.now(IST)
    if not settings.live_trading_enabled:
        raise LiveOrderError("Live trading is disabled (set LIVE_TRADING_ENABLED=true to enable)")
    if not confirm:
        raise LiveOrderError("Live order requires explicit confirm=true")
    if side not in ("BUY", "SELL"):
        raise LiveOrderError("side must be 'BUY' or 'SELL'")
    if qty < 1:
        raise LiveOrderError("qty must be at least 1")
    if product not in PRODUCTS:
        raise LiveOrderError(f"product must be one of {PRODUCTS}")
    if not is_market_open():
        raise LiveOrderError("Market is closed")
    # The 15:00 cutoff blocks fresh INTRADAY *entries* only — an exit / square-off
    # must always be allowed to flatten an open position.
    if not is_exit and product == "INTRADAY" and ts.time() >= ENTRY_CUTOFF:
        raise LiveOrderError(
            "No new INTRADAY entries after 15:00 IST (square-off approaches) — use DELIVERY"
        )

    quote = await quote_one(symbol)
    if quote is None:
        raise LiveOrderError(f"No live price for {symbol} — cannot size the order")
    price = quote["ltp"]
    limit_price = _marketable_limit(price, side)
    notional = limit_price * qty
    max_investment = get_runtime()["max_investment"]
    if notional > max_investment:
        raise LiveOrderError(
            f"Notional {notional:.0f} exceeds investment hard limit {max_investment:.0f} "
            f"— raise it in Config or reduce qty"
        )

    # Resolved even in dry-run: this is where an expired token / un-whitelisted
    # IP / unknown security id would fail, so the rehearsal is faithful.
    token = load_access_token()  # raises InvestRightError if no token cached
    resolved = await resolve_security_ids([symbol])
    security_id = resolved.get(symbol)
    if security_id is None:
        raise LiveOrderError(f"{symbol} not found in the InvestRight security master")

    dry_run = settings.live_trading_dry_run
    record = {
        "ts": ts.isoformat(),
        "symbol": symbol,
        "side": side,
        "qty": qty,
        "product": product,
        "price": round(price, 2),
        "limit_price": limit_price,
        "notional": round(notional, 2),
        "security_id": security_id,
        "dry_run": dry_run,
        "order_id": None,
        "status": "dry_run" if dry_run else "pending",
        "error": None,
    }
    if dry_run:
        logger.warning(
            "DRY-RUN live order (not sent): %s %d x %s %s LIMIT @ %.2f",
            side, qty, symbol, product, limit_price,
        )
        _audit(record)
        return record

    client = InvestRightClient(access_token=token)
    try:
        order_id = await client.place_order(
            security_id=security_id,
            transaction_type="Buy" if side == "BUY" else "Sell",
            quantity=qty,
            order_type="LIMIT",
            price=limit_price,
            product=product,
        )
        record.update(order_id=order_id, status="placed")
        logger.warning("LIVE order placed: %s %d x %s -> order_id %s", side, qty, symbol, order_id)
        return record
    except InvestRightError as exc:
        record.update(status="rejected", error=str(exc))
        raise LiveOrderError(f"Broker rejected the order: {exc}") from exc
    finally:
        _audit(record)
        await client.close()
