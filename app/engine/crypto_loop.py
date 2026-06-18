"""Autonomous 24/7 crypto loop — deterministic, no LLM in the hot path.

The "tireless brain" that ties the eyes (``crypto_signal``), hands
(``crypto_trader.execute_order``), and book (``crypto_book``) together so the
bot trades unattended on an always-on machine. ``crypto_strategy`` picks the tick:

**"signal"** — the deterministic active loop:
  1. **Manage exits** — for every open position, ratchet a trailing stop up
     under the high-water mark and fire a market sell on a stop or target hit.
  2. **Kill switch** — mark equity; if it has dropped ``crypto_max_drawdown_pct``
     from its peak, flatten everything and halt for safety.
  3. **Enter** — scan the whole quote-currency market by liquidity (or the fixed
     watchlist if ``crypto_scan_enabled`` is off); on a BUY signal at/above
     ``crypto_min_confidence`` with a free slot and cash, buy up to the per-order
     budget and record the stop/target plan.

**"hold"** (the default) — buy-and-hold / DCA: on a fixed cadence, buy the top
liquid large-caps and hold, with no stop-loss and no kill switch. Walk-forward
across 20 coins showed every active strategy loses to buy-and-hold net of fees
(``docs/research/edge-hunt-ledger.md``), so holding *is* the honest strategy.

Every order routes through ``execute_order``, so the loop inherits the full
guard stack: it only **simulates** fills while ``crypto_dry_run`` is True (the
default), caps order value, and audits — i.e. it is safe to run 24/7 on paper
before a single rupee is risked. Spot is long-only, so the loop opens on BUY and
exits via stops/targets/kill-switch; it never shorts. Running cost is ~₹0 (no
model calls). State (exit plans, equity peak, halt flag, recent actions) persists
to ``data/crypto/agent.json``.
"""

import asyncio
import json
import time

from app.config.settings import settings
from app.engine import crypto_book
from app.engine.coindcx import CoinDCXClient, CoinDCXError
from app.engine.crypto_scanner import liquid_markets, scan_markets
from app.engine.crypto_signal import analyze_candles
from app.engine.crypto_trader import execute_order, pair_for

STATE_PATH = settings.data_dir / "crypto" / "agent.json"
SIGNALS_PATH = (
    settings.data_dir / "crypto" / "signals.json"
)  # last per-coin read, for the dashboard
_CASH_BUFFER = 0.97  # size buys below the budget to leave room for fee + slippage
_LOG_CAP = 200  # recent tick records kept in the state file
# Stable / gold-pegged bases give no crypto-market exposure — never DCA into them.
_PEGGED = frozenset({"USDT", "USDC", "DAI", "TUSD", "BUSD", "FDUSD", "PAXG", "XAUT", "WBTC"})


def _load_state() -> dict:
    """Load the loop's persisted state, seeding the equity peak on first run.

    Returns:
        ``{"halted": bool, "peak_equity": float, "plans": {market: {stop,
        target}}, "log": [tick records]}``.
    """
    if STATE_PATH.exists():
        return json.loads(STATE_PATH.read_text())
    return {"halted": False, "peak_equity": settings.crypto_paper_cash, "plans": {}, "log": []}


def _save_state(state: dict) -> None:
    """Persist the loop state to ``data/crypto/agent.json``.

    Args:
        state: The full state dict to write.
    """
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=2))


async def _live_prices(client: CoinDCXClient, markets: list[str]) -> dict[str, float]:
    """Fetch the last price for each market (0.0 on a missing/failed quote).

    Args:
        client: An open CoinDCX client.
        markets: Market symbols to price.

    Returns:
        ``{market: last_price}``.
    """
    prices: dict[str, float] = {}
    for market in markets:
        prices[market] = float((await client.ticker(market)).get("last_price", 0))
    return prices


async def _tick_hold(client: CoinDCXClient) -> dict:
    """Buy-and-hold / DCA tick: on a fixed cadence, buy the top large-caps and hold.

    No signal scan, no stop-loss, no kill switch — holding through volatility is the
    point (active strategies all lose to buy-and-hold net of fees). When a DCA round
    is due, spread ``crypto_dca_amount`` equally across the top ``crypto_dca_basket_n``
    most-liquid **non-pegged** markets, each buy capped by the per-order value and the
    cash on hand. Every tick marks equity so the curve/dashboard stay live.

    Args:
        client: An open CoinDCX client, reused across all calls this tick.

    Returns:
        ``{halted, equity, peak_equity, open, actions}`` — ``actions`` lists any
        ``dca_buy``/``skip`` (empty on ticks where no DCA round was due).
    """
    state = _load_state()
    book = crypto_book.load_book()
    actions: list[dict] = []
    now_ms = int(time.time() * 1000)

    if (
        now_ms - state.get("last_dca_ts", 0) >= settings.crypto_dca_every_hours * 3_600_000
        and book["cash"] > 1
    ):
        quote = settings.crypto_quote
        if settings.crypto_hold_markets.strip():  # fixed basket (the trusted big coins)
            basket = [
                m.strip().upper() for m in settings.crypto_hold_markets.split(",") if m.strip()
            ]
        else:  # else auto-scan top-liquidity non-pegged large-caps
            candidates = await liquid_markets(
                client, quote=quote, n=settings.crypto_dca_basket_n + 8
            )
            basket = [m for m, _ in candidates if m[: -len(quote)] not in _PEGGED][
                : settings.crypto_dca_basket_n
            ]
        per_coin = (
            min(
                min(settings.crypto_dca_amount, book["cash"]) / max(len(basket), 1),
                settings.crypto_max_order_value,
            )
            * _CASH_BUFFER
        )
        for market in basket:
            if book["cash"] < per_coin or per_coin <= 0:
                break
            price = float((await client.ticker(market)).get("last_price", 0))
            if price <= 0:
                continue
            try:
                await execute_order(client, market, "buy", per_coin / price)
            except CoinDCXError as exc:
                actions.append({"action": "skip", "market": market, "why": str(exc)})
                continue
            book = crypto_book.load_book()
            actions.append(
                {
                    "action": "dca_buy",
                    "market": market,
                    "qty": round(per_coin / price, 8),
                    "price": price,
                }
            )
        state["last_dca_ts"] = now_ms

    view = crypto_book.mark(await _live_prices(client, list(book["open"])))
    state["peak_equity"] = max(state.get("peak_equity", view["equity"]), view["equity"])
    SIGNALS_PATH.parent.mkdir(
        parents=True, exist_ok=True
    )  # no signals in hold mode — clear stale churn
    SIGNALS_PATH.write_text(json.dumps({"ts": now_ms, "mode": "hold", "signals": {}}, indent=2))
    state["log"] = (state["log"] + [{"ts": now_ms, "actions": actions}])[-_LOG_CAP:]
    _save_state(state)
    return {
        "halted": False,
        "equity": view["equity"],
        "peak_equity": round(state["peak_equity"], 2),
        "open": list(book["open"]),
        "actions": actions,
    }


async def tick(client: CoinDCXClient) -> dict:
    """Run one loop iteration. Dispatches on ``crypto_strategy`` (hold vs signal).

    Args:
        client: An open CoinDCX client, reused across all calls this tick.

    Returns:
        ``{halted, equity, peak_equity, open, actions}`` — ``actions`` is the
        list of what happened (dca_buy / enter / exit / kill_exit / halt / skip).
    """
    if settings.crypto_strategy == "hold":
        return await _tick_hold(client)

    state = _load_state()
    book = crypto_book.load_book()
    actions: list[dict] = []
    prices = await _live_prices(client, list(book["open"]))

    # 1) Exits — ATR trailing stop only (let winners run; no fixed take-profit cap).
    for market, pos in list(book["open"].items()):
        price = prices.get(market, 0.0)
        if price <= 0:
            continue
        plan = state["plans"].setdefault(market, {"stop": 0.0, "atr": 0.0, "high_water": price})
        plan["high_water"] = max(plan.get("high_water", price), price)
        if plan.get("atr"):  # ratchet the stop up to (high-water − N·ATR)
            plan["stop"] = max(
                plan["stop"],
                round(plan["high_water"] - settings.crypto_atr_trail_mult * plan["atr"], 4),
            )
        if plan["stop"] and price <= plan["stop"]:
            rec = await execute_order(client, market, "sell", pos["qty"], is_exit=True)
            state["plans"].pop(market, None)
            actions.append(
                {
                    "action": "exit",
                    "market": market,
                    "reason": "TRAIL_STOP",
                    "price": price,
                    "net_pnl": rec["position"].get("net_pnl"),
                }
            )

    # 2) Kill switch — recompute equity after exits, halt + flatten on drawdown.
    book = crypto_book.load_book()
    view = crypto_book.mark({m: prices.get(m, 0.0) for m in book["open"]})
    equity = view["equity"]
    state["peak_equity"] = max(state["peak_equity"], equity)
    drawdown = (
        (state["peak_equity"] - equity) / state["peak_equity"] * 100
        if state["peak_equity"]
        else 0.0
    )
    if not state["halted"] and drawdown >= settings.crypto_max_drawdown_pct:
        for market, pos in list(book["open"].items()):
            price = prices.get(market, 0.0)
            if price <= 0:
                continue
            await execute_order(client, market, "sell", pos["qty"], is_exit=True)
            state["plans"].pop(market, None)
            actions.append({"action": "kill_exit", "market": market, "price": price})
        state["halted"] = True
        actions.append({"action": "halt", "drawdown": round(drawdown, 2)})
        book = crypto_book.load_book()

    # 3) Pick the universe — scan the whole market by liquidity (or the fixed
    #    watchlist if scanning is off), read each through the signal, persist the snapshot.
    signals: dict[str, dict] = {}
    if settings.crypto_scan_enabled:
        for sig in await scan_markets(
            client,
            quote=settings.crypto_quote,
            interval=settings.crypto_candle_interval,
            universe=settings.crypto_scan_universe,
            top_n=settings.crypto_scan_top_n,
            min_confidence=settings.crypto_min_confidence,
        ):
            signals[sig["market"]] = sig
    else:
        for market in [
            m.strip().upper() for m in settings.crypto_watchlist.split(",") if m.strip()
        ]:
            try:
                candles = await client.candles(
                    await pair_for(client, market),
                    interval=settings.crypto_candle_interval,
                    limit=120,
                )
                signals[market] = analyze_candles(candles)
            except CoinDCXError:
                continue
    SIGNALS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SIGNALS_PATH.write_text(
        json.dumps({"ts": int(time.time() * 1000), "signals": signals}, indent=2)
    )

    # 4) Entries — BUY-only (spot can't short), within slots, cash, and the cap.
    if not state["halted"]:
        open_markets = set(book["open"])
        free_slots = settings.crypto_max_positions - len(open_markets)
        for market, sig in signals.items():
            if free_slots <= 0:
                break
            if market in open_markets:
                continue
            if sig["side"] != "BUY" or sig["confidence"] < settings.crypto_min_confidence:
                continue
            budget = min(settings.crypto_max_order_value, book["cash"]) * _CASH_BUFFER
            if budget <= 0:
                break
            qty = budget / sig["price"]
            try:
                await execute_order(client, market, "buy", qty)
            except CoinDCXError as exc:
                actions.append({"action": "skip", "market": market, "why": str(exc)})
                continue
            state["plans"][market] = {
                "stop": sig["stop"],
                "target": sig["target"],
                "atr": sig["atr"],
                "high_water": sig["price"],
            }
            open_markets.add(market)
            free_slots -= 1
            book = crypto_book.load_book()
            actions.append(
                {
                    "action": "enter",
                    "market": market,
                    "qty": round(qty, 8),
                    "price": sig["price"],
                    "confidence": sig["confidence"],
                }
            )

    state["log"] = (state["log"] + [{"ts": int(time.time() * 1000), "actions": actions}])[
        -_LOG_CAP:
    ]
    _save_state(state)
    return {
        "halted": state["halted"],
        "equity": equity,
        "peak_equity": round(state["peak_equity"], 2),
        "open": list(book["open"]),
        "actions": actions,
    }


async def run_loop() -> None:
    """Run ``tick`` forever, sleeping ``crypto_loop_interval`` between iterations.

    Resilient: a failed tick (network blip, bad quote) is logged and the loop
    keeps going — it must not die unattended. One fresh client per tick, always
    closed.
    """
    mode = "DRY-RUN (paper)" if settings.crypto_dry_run else "LIVE (real money)"
    if settings.crypto_strategy == "hold":
        basket = (
            settings.crypto_hold_markets.strip()
            or f"top {settings.crypto_dca_basket_n} liquid {settings.crypto_quote}"
        )
        plan = (
            f"HOLD/DCA — {settings.crypto_quote}{settings.crypto_dca_amount:.0f} across {basket} "
            f"every {settings.crypto_dca_every_hours:.0f}h"
        )
    else:
        plan = "SIGNAL — " + (
            f"scan top {settings.crypto_scan_top_n}/{settings.crypto_scan_universe} liquid "
            f"{settings.crypto_quote}"
            if settings.crypto_scan_enabled
            else f"watchlist {settings.crypto_watchlist}"
        )
    print(
        f"[crypto-loop] starting — {mode} · {plan}, every {settings.crypto_loop_interval:.0f}s",
        flush=True,
    )
    while True:
        client = CoinDCXClient()
        try:
            summary = await tick(client)
            print(
                f"[crypto-loop] equity={summary['equity']:.2f} open={summary['open']} "
                f"halted={summary['halted']} actions={summary['actions']}",
                flush=True,
            )
        except Exception as exc:  # never let one bad tick kill the 24/7 loop
            print(f"[crypto-loop] tick error: {exc!r}", flush=True)
        finally:
            await client.close()
        await asyncio.sleep(settings.crypto_loop_interval)


if __name__ == "__main__":
    asyncio.run(run_loop())
