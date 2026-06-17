"""Paper portfolio for accepted recommendations — strictly simulated, no orders.

Accepting a recommendation opens a virtual position at the live price; every
view marks open positions to market and auto-exits any that hit their stop,
target, or the 15:20 IST square-off. Closed trades feed a scoreboard so the
recommendation engine's real-world accuracy is visible over time.

This module is the single source of truth for a recommendation's decision
state (pending / accepted / rejected), which the engine reads back when it
lists recommendations.

State persists to data/reco/portfolio.json. No InvestRight order endpoint is
ever touched here.
"""

import json
from datetime import datetime

from app.data.live import IST, get_prices
from app.engine.broker import transaction_costs
from app.config.settings import settings

PORTFOLIO_PATH = settings.data_dir / "reco" / "portfolio.json"


def _load() -> dict:
    """Load the persisted portfolio, or an empty skeleton on first run.

    Returns:
        {"open": {id: position}, "closed": [trade], "rejected": [id]}.
    """
    if PORTFOLIO_PATH.exists():
        return json.loads(PORTFOLIO_PATH.read_text())
    return {"open": {}, "closed": [], "rejected": []}


def _save(data: dict) -> None:
    """Persist the portfolio to data/reco/portfolio.json.

    Args:
        data: The full portfolio dict to write.
    """
    PORTFOLIO_PATH.parent.mkdir(parents=True, exist_ok=True)
    PORTFOLIO_PATH.write_text(json.dumps(data, indent=2))


def accept_reco(reco: dict) -> dict:
    """Open a paper position from an accepted recommendation.

    Args:
        reco: A recommendation dict from the engine (must carry price, side,
            stop, target, qty). A modified qty may already be applied by the
            caller.

    Returns:
        The decision payload {status, qty, decided_at}.
    """
    data = _load()
    data["rejected"] = [r for r in data["rejected"] if r != reco["id"]]
    data["open"][reco["id"]] = {
        "id": reco["id"],
        "symbol": reco["symbol"],
        "side": reco["side"],
        "qty": reco["qty"],
        "entry_price": reco["price"],
        "stop": reco["stop"],
        "target": reco["target"],
        "entry_ts": datetime.now(IST).isoformat(),
        "headline": reco.get("headline", ""),
    }
    _save(data)
    return {"status": "accepted", "qty": reco["qty"], "decided_at": data["open"][reco["id"]]["entry_ts"]}


def open_manual(
    symbol: str,
    side: str,
    qty: int,
    price: float,
    stop: float = 0.0,
    target: float = 0.0,
) -> dict:
    """Open a manual paper position for any ticker the user searched.

    Reuses the same paper book as accepted recommendations, so manual trades
    mark-to-market, auto-exit, and feed the scoreboard the same way. Stop and
    target are optional: leave them 0 for a buy-and-hold position that only
    closes on the 15:20 square-off or a manual close.

    Args:
        symbol: NSE ticker, e.g. "TATASTEEL".
        side: "BUY" or "SELL".
        qty: Shares to trade (already validated against the hard limit).
        price: Entry price (the live quote at order time).
        stop: Optional stop level (0 = none).
        target: Optional target level (0 = none).

    Returns:
        The decision payload {status, id, qty, decided_at}.
    """
    data = _load()
    entry_ts = datetime.now(IST)
    rec_id = f"manual-{symbol}-{entry_ts.strftime('%Y%m%d%H%M%S%f')}"
    data["open"][rec_id] = {
        "id": rec_id,
        "symbol": symbol,
        "side": side,
        "qty": qty,
        "entry_price": price,
        "stop": stop,
        "target": target,
        "entry_ts": entry_ts.isoformat(),
        "headline": "Manual trade",
    }
    _save(data)
    return {"status": "accepted", "id": rec_id, "qty": qty, "decided_at": entry_ts.isoformat()}


def close_position(rec_id: str, price: float) -> dict:
    """Close an open paper position on demand at the given price.

    Args:
        rec_id: Id of the open position (recommendation or manual).
        price: Price to close at (the live quote at close time).

    Returns:
        The closed-trade record.

    Raises:
        KeyError: If no open position has that id.
    """
    data = _load()
    pos = data["open"].pop(rec_id)
    trade = _close(pos, price, "MANUAL")
    data["closed"].append(trade)
    _save(data)
    return trade


def reject_reco(rec_id: str) -> dict:
    """Mark a recommendation as rejected (no position opened).

    Args:
        rec_id: Recommendation id.

    Returns:
        The decision payload {status, qty, decided_at}.
    """
    data = _load()
    if rec_id not in data["rejected"]:
        data["rejected"].append(rec_id)
    _save(data)
    return {"status": "rejected", "qty": None, "decided_at": datetime.now(IST).isoformat()}


def decisions() -> dict[str, dict]:
    """Return the decision state of every recommendation the user has acted on.

    Returns:
        rec_id -> {status, qty, decided_at}. Covers open positions, already
        closed trades, and rejected ids; absent ids are treated as pending.
    """
    data = _load()
    out: dict[str, dict] = {}
    for rec_id, pos in data["open"].items():
        out[rec_id] = {"status": "accepted", "qty": pos["qty"], "decided_at": pos["entry_ts"]}
    for trade in data["closed"]:
        out[trade["id"]] = {"status": "accepted", "qty": trade["qty"], "decided_at": trade["exit_ts"]}
    for rec_id in data["rejected"]:
        out.setdefault(rec_id, {"status": "rejected", "qty": None, "decided_at": None})
    return out


def _close(pos: dict, exit_price: float, reason: str) -> dict:
    """Build a closed-trade record from an open position and an exit fill.

    Args:
        pos: The open position dict.
        exit_price: Price the position is closed at.
        reason: Exit reason — TARGET, STOP_LOSS, or SQUARE_OFF.

    Returns:
        A closed-trade dict with full cost accounting and R multiple.
    """
    qty, entry = pos["qty"], pos["entry_price"]
    if pos["side"] == "BUY":
        gross = (exit_price - entry) * qty
        buy_value, sell_value = entry * qty, exit_price * qty
    else:
        gross = (entry - exit_price) * qty
        buy_value, sell_value = exit_price * qty, entry * qty
    costs = transaction_costs(buy_value, sell_value)
    risk = abs(entry - pos["stop"]) or entry * 0.015
    return {
        **pos,
        "exit_price": round(exit_price, 2),
        "exit_ts": datetime.now(IST).isoformat(),
        "exit_reason": reason,
        "gross_pnl": round(gross, 2),
        "costs": round(costs, 2),
        "net_pnl": round(gross - costs, 2),
        "r_multiple": round((gross / qty) / risk, 2) if qty else 0.0,
    }


def _exit_reason(pos: dict, price: float) -> str | None:
    """Decide whether an open position should close at the current price.

    A stop or target of 0 / None means "no level on that side" — used by manual
    buy-and-hold trades — so it must not trigger an exit. (Without this guard a
    long with target 0 would satisfy ``price >= 0`` and close instantly.)

    Args:
        pos: The open position dict.
        price: Latest known price for the symbol.

    Returns:
        TARGET / STOP_LOSS / SQUARE_OFF, or None to stay open.
    """
    long = pos["side"] == "BUY"
    target = pos.get("target") or 0
    stop = pos.get("stop") or 0
    if target and ((long and price >= target) or (not long and price <= target)):
        return "TARGET"
    if stop and ((long and price <= stop) or (not long and price >= stop)):
        return "STOP_LOSS"
    if datetime.now(IST).time() >= settings.square_off:
        return "SQUARE_OFF"
    return None


def portfolio_view() -> dict:
    """Mark open positions to market, settle any exits, and return the view.

    Returns:
        {open: [...marked positions], closed: [...trades newest-first],
        scoreboard: {...}, live_marks: int}.
    """
    data = _load()
    prices = get_prices()
    still_open: dict[str, dict] = {}
    live_marks = 0
    for rec_id, pos in data["open"].items():
        price = prices.get(pos["symbol"], {}).get("price")
        if price is None:
            still_open[rec_id] = pos
            continue
        if prices[pos["symbol"]]["live"]:
            live_marks += 1
        reason = _exit_reason(pos, price)
        if reason:
            data["closed"].append(_close(pos, price, reason))
        else:
            direction = 1 if pos["side"] == "BUY" else -1
            unrealised = round((price - pos["entry_price"]) * pos["qty"] * direction, 2)
            still_open[rec_id] = {
                **pos,
                "last_price": round(price, 2),
                "live": prices[pos["symbol"]]["live"],
                "unrealised_pnl": unrealised,
            }
    data["open"] = {rid: {k: v for k, v in p.items() if k not in ("last_price", "live", "unrealised_pnl")}
                    for rid, p in still_open.items()}
    _save(data)
    return {
        "open": list(still_open.values()),
        "closed": list(reversed(data["closed"])),
        "scoreboard": _scoreboard(data["closed"]),
        "live_marks": live_marks,
    }


def _scoreboard(closed: list[dict]) -> dict:
    """Summarise closed paper trades into accuracy/P&L stats.

    Args:
        closed: All closed-trade dicts.

    Returns:
        {trades, wins, win_rate, net_pnl, avg_r, by_reason}.
    """
    if not closed:
        return {"trades": 0, "wins": 0, "win_rate": 0.0, "net_pnl": 0.0, "avg_r": 0.0, "by_reason": {}}
    wins = sum(1 for t in closed if t["net_pnl"] > 0)
    by_reason: dict[str, int] = {}
    for t in closed:
        by_reason[t["exit_reason"]] = by_reason.get(t["exit_reason"], 0) + 1
    return {
        "trades": len(closed),
        "wins": wins,
        "win_rate": round(wins / len(closed) * 100, 1),
        "net_pnl": round(sum(t["net_pnl"] for t in closed), 2),
        "avg_r": round(sum(t["r_multiple"] for t in closed) / len(closed), 2),
        "by_reason": by_reason,
    }
