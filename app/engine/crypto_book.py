"""Paper position & PnL book for the CoinDCX crypto agent — simulated, no orders.

Every fill the MCP server records (dry-run or live) flows through ``record_fill``
to maintain a long-only spot book: cash in the quote currency, open positions
with a weighted-average entry, and a realised-PnL ledger of closed (or partially
closed) trades. ``mark`` values the open positions against live prices and
appends an equity snapshot, so the agent can prove a signal on paper before any
real rupee is risked.

Three JSON files under ``data/crypto/`` — the source of truth the dashboard reads:
  * ``positions.json`` — the authoritative book (cash, open, closed, realised PnL).
  * ``equity.json``    — the equity time series (one snapshot per ``mark``).
  * ``marks.json``     — the last marked view (per-position live PnL).

Spot crypto is long-only: you can only ``sell`` what you ``buy`` first, so a sell
beyond the held quantity is rejected (no shorting). Fees (``crypto_fee_pct``) are
charged on both legs so realised PnL is net, not gross. Everything is keyed by
the CoinDCX market symbol (``BTCINR``) and stamped with millisecond epoch time
(crypto trades 24/7 in UTC, not the stock book's IST session clock).
"""

import json
import time

from app.config.settings import settings
from app.engine.coindcx import CoinDCXError

POSITIONS_PATH = settings.data_dir / "crypto" / "positions.json"
EQUITY_PATH = settings.data_dir / "crypto" / "equity.json"
MARKS_PATH = settings.data_dir / "crypto" / "marks.json"  # last marked view, for the dashboard
_EQUITY_CAP = 5000  # keep the equity curve bounded
_DUST = 1e-9  # quantities below this count as fully closed


def load_book() -> dict:
    """Load the persisted paper book, seeding starting cash on first run.

    Returns:
        ``{"cash": float, "starting_cash": float, "realised_pnl": float,
        "open": {market: position}, "closed": [trade]}``. A position is
        ``{market, qty, avg_entry, fees, opened_ts}``; ``fees`` is the
        accumulated, not-yet-realised entry fee for the held quantity.
    """
    if POSITIONS_PATH.exists():
        return json.loads(POSITIONS_PATH.read_text())
    return {
        "cash": settings.crypto_paper_cash,
        "starting_cash": settings.crypto_paper_cash,
        "realised_pnl": 0.0,
        "open": {},
        "closed": [],
    }


def _save_book(book: dict) -> None:
    """Persist the paper book to ``data/crypto/positions.json``.

    Args:
        book: The full book dict to write.
    """
    POSITIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
    POSITIONS_PATH.write_text(json.dumps(book, indent=2))


def record_fill(market: str, side: str, qty: float, price: float) -> dict:
    """Apply one fill to the paper book and persist it.

    Buys spend cash and raise the position's weighted-average entry; sells free
    cash, realise PnL net of fees, and close (or shrink) the position. Spot is
    long-only, so a sell beyond the held quantity is rejected.

    Args:
        market: CoinDCX market symbol, e.g. ``"BTCINR"``.
        side: ``"buy"`` or ``"sell"``.
        qty: Base-asset quantity filled (> 0).
        price: Fill price in the quote currency.

    Returns:
        A summary dict — for a buy ``{action, market, qty, avg_entry, cash}``;
        for a sell the closed-trade record (see ``_close_trade``) plus ``cash``.

    Raises:
        CoinDCXError: On a non-positive fill, a buy that exceeds available cash,
            or a sell beyond the held quantity (no shorting on spot).
    """
    if qty <= 0 or price <= 0:
        raise CoinDCXError("a fill needs a positive quantity and price")
    book = load_book()
    pos = book["open"].get(market)
    value = qty * price
    fee = value * settings.crypto_fee_pct / 100

    if side == "buy":
        if value + fee > book["cash"] + _DUST:
            raise CoinDCXError(
                f"buy needs {value + fee:.2f} but only {book['cash']:.2f} {settings.crypto_quote} cash is free"
            )
        if pos is None:
            pos = {
                "market": market,
                "qty": 0.0,
                "avg_entry": 0.0,
                "fees": 0.0,
                "opened_ts": int(time.time() * 1000),
            }
            book["open"][market] = pos
        new_qty = pos["qty"] + qty
        pos["avg_entry"] = (pos["avg_entry"] * pos["qty"] + value) / new_qty
        pos["qty"] = new_qty
        pos["fees"] += fee
        book["cash"] -= value + fee
        result = {
            "action": "buy",
            "market": market,
            "qty": round(qty, 8),
            "avg_entry": round(pos["avg_entry"], 4),
        }
    else:
        if pos is None or qty > pos["qty"] + _DUST:
            held = pos["qty"] if pos else 0.0
            raise CoinDCXError(
                f"cannot sell {qty} {market}: only {held} held (spot has no shorting)"
            )
        entry_fee_share = pos["fees"] * (qty / pos["qty"])
        trade = _close_trade(pos, qty, price, fee + entry_fee_share)
        book["cash"] += value - fee
        book["realised_pnl"] += trade["net_pnl"]
        pos["qty"] -= qty
        pos["fees"] -= entry_fee_share
        book["closed"].append(trade)
        if pos["qty"] <= _DUST:
            book["open"].pop(market)
        result = {"action": "sell", **trade}

    _save_book(book)
    return {**result, "cash": round(book["cash"], 2)}


def _close_trade(pos: dict, qty: float, exit_price: float, fees: float) -> dict:
    """Build a realised-trade record for a (partial or full) sell.

    Args:
        pos: The open position being sold from.
        qty: Quantity sold.
        exit_price: Sell price in the quote currency.
        fees: Total fees attributed to this trade (entry share + exit fee).

    Returns:
        ``{market, qty, avg_entry, exit_price, gross_pnl, fees, net_pnl,
        opened_ts, closed_ts}``.
    """
    gross = (exit_price - pos["avg_entry"]) * qty
    return {
        "market": pos["market"],
        "qty": round(qty, 8),
        "avg_entry": round(pos["avg_entry"], 4),
        "exit_price": round(exit_price, 4),
        "gross_pnl": round(gross, 2),
        "fees": round(fees, 2),
        "net_pnl": round(gross - fees, 2),
        "opened_ts": pos["opened_ts"],
        "closed_ts": int(time.time() * 1000),
    }


def mark(prices: dict[str, float]) -> dict:
    """Mark open positions to market, append an equity snapshot, return the view.

    Args:
        prices: ``{market: last_price}`` for the open markets. A market missing
            here (no live quote) falls back to its average entry — marked, but
            flagged ``priced: False``.

    Returns:
        ``{cash, starting_cash, equity, realised_pnl, unrealised_pnl,
        return_pct, open: [marked positions], closed: [trades newest-first],
        scoreboard}``.
    """
    book = load_book()
    open_marked = []
    positions_value = unrealised = 0.0
    for market, pos in book["open"].items():
        priced = market in prices and prices[market] > 0
        last = prices[market] if priced else pos["avg_entry"]
        value = pos["qty"] * last
        pnl = (last - pos["avg_entry"]) * pos["qty"]
        positions_value += value
        unrealised += pnl
        open_marked.append(
            {
                **pos,
                "last_price": round(last, 4),
                "value": round(value, 2),
                "unrealised_pnl": round(pnl, 2),
                "priced": priced,
            }
        )
    equity = book["cash"] + positions_value
    snap = {
        "ts": int(time.time() * 1000),
        "cash": round(book["cash"], 2),
        "positions_value": round(positions_value, 2),
        "unrealised_pnl": round(unrealised, 2),
        "realised_pnl": round(book["realised_pnl"], 2),
        "equity": round(equity, 2),
    }
    EQUITY_PATH.parent.mkdir(parents=True, exist_ok=True)
    curve = json.loads(EQUITY_PATH.read_text()) if EQUITY_PATH.exists() else []
    curve.append(snap)
    EQUITY_PATH.write_text(json.dumps(curve[-_EQUITY_CAP:], indent=2))
    view = {
        "ts": snap["ts"],
        "cash": round(book["cash"], 2),
        "starting_cash": book["starting_cash"],
        "equity": round(equity, 2),
        "realised_pnl": round(book["realised_pnl"], 2),
        "unrealised_pnl": round(unrealised, 2),
        "return_pct": round((equity / book["starting_cash"] - 1) * 100, 2)
        if book["starting_cash"]
        else 0.0,
        "open": open_marked,
        "closed": list(reversed(book["closed"])),
        "scoreboard": _scoreboard(book["closed"]),
    }
    MARKS_PATH.write_text(json.dumps(view, indent=2))  # last marked snapshot for the dashboard
    return view


def _scoreboard(closed: list[dict]) -> dict:
    """Summarise closed trades into win rate and net PnL.

    Args:
        closed: All realised-trade records.

    Returns:
        ``{trades, wins, win_rate, net_pnl}``.
    """
    if not closed:
        return {"trades": 0, "wins": 0, "win_rate": 0.0, "net_pnl": 0.0}
    wins = sum(1 for t in closed if t["net_pnl"] > 0)
    return {
        "trades": len(closed),
        "wins": wins,
        "win_rate": round(wins / len(closed) * 100, 1),
        "net_pnl": round(sum(t["net_pnl"] for t in closed), 2),
    }
