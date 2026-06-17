"""Autonomous intraday Agent — observe → reason → act, guarded end to end.

The Agent holds up to ``agent_max_positions`` intraday stocks, each sized to
``agent_per_trade_budget`` (both runtime-configurable on the Config page). Once
per tick during market hours it:

1. **Exits** — flattens any open position that hit its stop, target, or the
   15:20 square-off (a closing order is sent even after the 15:00 entry cutoff).
2. **Kill switch** — if the day's realised loss breaches the limit it halts for
   the day and squares everything off.
3. **Entries** — fills free slots from the recommendation engine's ranked
   intraday ideas, sized to the per-trade budget.

Every order — entry or exit — goes through ``place_live_order``, so the whole
Agent inherits its defence in depth: it does nothing until
``LIVE_TRADING_ENABLED=true``, rehearses (dry-run) until
``LIVE_TRADING_DRY_RUN=false``, respects the investment hard limit, and audits
every attempt. The Agent adds its own master switch (``agent_enabled``, default
off), the position cap, the per-trade budget, and a daily-loss kill switch.

**This can place real orders.** A losing strategy run autonomously loses money
faster, not slower — evaluate in dry-run first.
"""

import asyncio
import json
import logging
import math
from datetime import datetime

from app.config.runtime import get_runtime
from app.config.settings import settings
from app.data.live import IST, get_prices, is_market_open
from app.engine.broker import transaction_costs
from app.engine.live_broker import ENTRY_CUTOFF, LiveOrderError, place_live_order
from app.reco.engine import generate_recommendations

logger = logging.getLogger(__name__)

STATE_PATH = settings.data_dir / "agent" / "state.json"
TICK_SECONDS = 30.0
IDLE_SECONDS = 60.0
MAX_ACTIONS = 100  # rolling action-log length kept on disk


def _empty_state() -> dict:
    return {"open": {}, "closed": [], "day": "", "day_pnl": 0.0, "halted": False, "actions": []}


def _load() -> dict:
    if STATE_PATH.exists():
        return {**_empty_state(), **json.loads(STATE_PATH.read_text())}
    return _empty_state()


def _save(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=2, default=str))


def _log_action(state: dict, kind: str, symbol: str, detail: str) -> None:
    """Append one entry to the rolling action log (newest last)."""
    state["actions"].append({
        "ts": datetime.now(IST).isoformat(), "kind": kind, "symbol": symbol, "detail": detail,
    })
    del state["actions"][:-MAX_ACTIONS]
    logger.info("AGENT %s %s — %s", kind, symbol, detail)


def _roll_day(state: dict) -> None:
    """Reset per-day counters (P&L, halt) when the trading date changes."""
    today = datetime.now(IST).date().isoformat()
    if state.get("day") != today:
        state.update(day=today, day_pnl=0.0, halted=False)


def _daily_loss_limit(runtime: dict) -> float:
    """Rupee loss that trips the kill switch: max_daily_loss_pct of total budget."""
    budget = runtime["agent_max_positions"] * runtime["agent_per_trade_budget"]
    return budget * settings.max_daily_loss_pct / 100.0


def _realised(pos: dict, exit_price: float, reason: str) -> dict:
    """Build a closed-trade record with full cost accounting (mirrors portfolio)."""
    qty, entry = pos["qty"], pos["entry_price"]
    if pos["side"] == "BUY":
        gross = (exit_price - entry) * qty
        buy_value, sell_value = entry * qty, exit_price * qty
    else:
        gross = (entry - exit_price) * qty
        buy_value, sell_value = exit_price * qty, entry * qty
    costs = transaction_costs(buy_value, sell_value)
    return {
        **pos,
        "exit_price": round(exit_price, 2),
        "exit_ts": datetime.now(IST).isoformat(),
        "exit_reason": reason,
        "gross_pnl": round(gross, 2),
        "costs": round(costs, 2),
        "net_pnl": round(gross - costs, 2),
    }


def _exit_reason(pos: dict, price: float, square_off: bool) -> str | None:
    """TARGET / STOP_LOSS / SQUARE_OFF for an open position, else None."""
    long = pos["side"] == "BUY"
    target, stop = pos.get("target") or 0, pos.get("stop") or 0
    if target and ((long and price >= target) or (not long and price <= target)):
        return "TARGET"
    if stop and ((long and price <= stop) or (not long and price >= stop)):
        return "STOP_LOSS"
    if square_off:
        return "SQUARE_OFF"
    return None


async def _flatten(state: dict, key: str, pos: dict, price: float, reason: str) -> None:
    """Send the closing order for one position and book the realised trade."""
    opposite = "SELL" if pos["side"] == "BUY" else "BUY"
    try:
        result = await place_live_order(pos["symbol"], opposite, pos["qty"],
                                        confirm=True, product="INTRADAY", is_exit=True)
    except LiveOrderError as exc:
        _log_action(state, "SKIP", pos["symbol"], f"exit blocked: {exc}")
        return
    fill = result.get("limit_price") or price
    trade = _realised(pos, fill, reason)
    state["closed"].append(trade)
    state["day_pnl"] = round(state["day_pnl"] + trade["net_pnl"], 2)
    del state["open"][key]
    _log_action(state, "EXIT", pos["symbol"],
                f"{reason} {pos['side']}->{opposite} {pos['qty']}@{fill} "
                f"net ₹{trade['net_pnl']:+.2f}{' [dry-run]' if result.get('dry_run') else ''}")


async def _enter(state: dict, reco: dict, budget_cap: float) -> None:
    """Size a candidate to the budget and send the entry order."""
    price = reco["price"]
    qty = math.floor(budget_cap / price)
    if qty < 1:
        _log_action(state, "SKIP", reco["symbol"], f"1 share ₹{price:.0f} exceeds budget ₹{budget_cap:.0f}")
        return
    try:
        result = await place_live_order(reco["symbol"], reco["side"], qty, confirm=True,
                                        product="INTRADAY", is_exit=False)
    except LiveOrderError as exc:
        _log_action(state, "SKIP", reco["symbol"], f"entry blocked: {exc}")
        return
    fill = result.get("limit_price") or price
    state["open"][reco["symbol"]] = {
        "symbol": reco["symbol"], "side": reco["side"], "qty": qty,
        "entry_price": fill, "stop": reco["stop"], "target": reco["target"],
        "entry_ts": datetime.now(IST).isoformat(), "order_id": result.get("order_id"),
        "dry_run": result.get("dry_run", True), "reason": reco.get("rationale", ""),
    }
    _log_action(state, "ENTRY", reco["symbol"],
                f"{reco['side']} {qty}@{fill} stop {reco['stop']} target {reco['target']}"
                f"{' [dry-run]' if result.get('dry_run') else ''}")


async def agent_tick() -> dict:
    """Run one observe→reason→act cycle and return the persisted state.

    Safe to call any time: it no-ops (idle) when the Agent is disabled or the
    market is closed. Exits run before entries; the kill switch flattens all.
    """
    state = _load()
    _roll_day(state)
    runtime = get_runtime()
    if not runtime["agent_enabled"]:
        _save(state)
        return state
    if not is_market_open():
        _save(state)
        return state

    prices = get_prices()
    now = datetime.now(IST).time()
    square_off = now >= settings.square_off

    # 1. Exits — stop / target / square-off.
    for key, pos in list(state["open"].items()):
        price = prices.get(pos["symbol"], {}).get("price")
        if price is None:
            continue
        reason = _exit_reason(pos, price, square_off)
        if reason:
            await _flatten(state, key, pos, price, reason)

    # 2. Kill switch — halt + flatten for the day on a breach.
    if not state["halted"] and state["day_pnl"] <= -_daily_loss_limit(runtime):
        state["halted"] = True
        _log_action(state, "HALT", "-", f"daily loss ₹{state['day_pnl']:.2f} hit the kill switch")
        for key, pos in list(state["open"].items()):
            price = prices.get(pos["symbol"], {}).get("price") or pos["entry_price"]
            await _flatten(state, key, pos, price, "KILL_SWITCH")

    # 3. Entries — fill free slots before the cutoff, if not halted.
    free = runtime["agent_max_positions"] - len(state["open"])
    if not state["halted"] and free > 0 and now < ENTRY_CUTOFF:
        budget_cap = min(runtime["agent_per_trade_budget"], runtime["max_investment"])
        recos = await generate_recommendations()
        held = set(state["open"])
        candidates = [r for r in recos
                      if r.get("horizon") == "INTRADAY" and r["symbol"] not in held
                      and r["side"] in ("BUY", "SELL") and r.get("qty", 0) >= 0]
        for reco in candidates[:free]:
            await _enter(state, reco, budget_cap)

    _save(state)
    return state


def agent_state() -> dict:
    """Return the Agent's current state, open positions marked to live price.

    Read-only (no orders); safe for the dashboard to poll. Adds `posture`
    (DISABLED / DRYRUN / LIVE), live P&L per open position, and the config +
    kill-switch context.
    """
    state = _load()
    _roll_day(state)
    runtime = get_runtime()
    prices = get_prices()

    open_view, unrealised = [], 0.0
    for pos in state["open"].values():
        price = prices.get(pos["symbol"], {}).get("price")
        live = prices.get(pos["symbol"], {}).get("live", False)
        pnl = None
        if price is not None:
            pnl = (price - pos["entry_price"]) * pos["qty"] if pos["side"] == "BUY" \
                else (pos["entry_price"] - price) * pos["qty"]
            unrealised += pnl
        open_view.append({**pos, "last_price": price, "live": live,
                          "unrealised_pnl": round(pnl, 2) if pnl is not None else None})

    if not settings.live_trading_enabled:
        posture = "DISABLED"
    elif settings.live_trading_dry_run:
        posture = "DRYRUN"
    else:
        posture = "LIVE"

    closed_today = [t for t in state["closed"] if t.get("exit_ts", "")[:10] == state["day"]]
    return {
        "enabled": runtime["agent_enabled"],
        "posture": posture,
        "market_open": is_market_open(),
        "halted": state["halted"],
        "day": state["day"],
        "day_pnl": state["day_pnl"],
        "unrealised_pnl": round(unrealised, 2),
        "daily_loss_limit": round(_daily_loss_limit(runtime), 2),
        "config": {
            "max_positions": runtime["agent_max_positions"],
            "per_trade_budget": runtime["agent_per_trade_budget"],
            "effective_budget": min(runtime["agent_per_trade_budget"], runtime["max_investment"]),
            "max_investment": runtime["max_investment"],
        },
        "open": open_view,
        "closed_today": sorted(closed_today, key=lambda t: t.get("exit_ts", ""), reverse=True),
        "actions": list(reversed(state["actions"]))[:40],
    }


async def run_agent_loop() -> None:
    """Background task: tick the Agent every TICK_SECONDS during market hours."""
    logger.info("Agent loop started (enabled=%s)", get_runtime()["agent_enabled"])
    try:
        while True:
            try:
                if get_runtime()["agent_enabled"] and is_market_open():
                    await agent_tick()
                    await asyncio.sleep(TICK_SECONDS)
                else:
                    await asyncio.sleep(IDLE_SECONDS)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # never let one bad tick kill the loop
                logger.warning("Agent tick failed: %s", exc)
                await asyncio.sleep(IDLE_SECONDS)
    except asyncio.CancelledError:
        pass
