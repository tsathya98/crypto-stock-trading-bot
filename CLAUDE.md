# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this project is

A **24/7 crypto trading agent** for [CoinDCX](https://coindcx.com), driven by a local
**MCP server + Claude** (the "eyes + brain + hands" pattern). It is a fork of an NSE
intraday **stock** bot; that stock engine still works and is documented under *Inherited
stock engine* below, but **crypto is the primary app** and reuses the stock engine's
indicators (`ema`/`rsi`) and paper-book patterns.

Why crypto: it needs **no static IP** (SEBI's static-IP mandate applies to Indian stock
APIs only) and trades 24/7, so it can run unattended on an always-on machine.

## Roadmap & research (read before adding features)

The prioritized build plan is in **`PROGRESS.md`** (crypto roadmap at the top; the
inherited stock log below it). The evidence behind it — what to borrow from Freqtrade /
`svamja/coindcx-python`, CoinDCX spot constraints (market+limit only, no native OCO →
emulate stops locally), the 24/7 no-backend loop pattern with cost rails, and the verdict
on the reference "$3,800/week MCP" article — is in
**`docs/research/2026-06-17-feature-research.md`**. Next up: paper-trade/backtest harness +
position/PnL tracking (`data/crypto/positions.json`, `data/crypto/equity.json`).

## Commands

Dependencies are managed with **uv** (`uv.lock` is the source of truth; `.python-version`
pins 3.14 — use 3.14 *stable*, not the 3.14.0b3 beta which breaks pydantic). `uv run <cmd>`
syncs the env first, so never activate a venv manually.

```bash
# Install / sync (creates .venv, installs deps + dev group from uv.lock)
uv sync

# --- Crypto agent (primary) ---
uv run python mcp_server.py                 # run the CoinDCX MCP server (Claude connects over stdio)
#   .mcp.json auto-registers it with Claude Code in this folder.
uv run python scripts/run_crypto_agent.py   # run the autonomous 24/7 loop (deterministic, paper-safe by default)

# Tests
uv run pytest                                            # full suite
uv run pytest tests/engine/test_coindcx.py tests/test_mcp_server.py  # crypto only
uv run pytest tests/engine/test_core.py::test_entry_then_stop_loss_exit  # single test
uv run pytest --cov=app --cov-report=term-missing        # with coverage

# Dependency management
uv add <pkg>          # runtime dep (updates lock)
uv add --dev <pkg>    # dev dep
uv lock --upgrade     # bump everything to latest compatible

# --- Inherited stock engine (optional) ---
uv run uvicorn app.api.main:app --port 8000      # stock dashboard backend
cd frontend && npm run dev                        # React dashboard → http://localhost:5173
uv run python scripts/bootstrap_data.py           # backfill 5m + daily candles
uv run python scripts/run_backtest.py             # backtest all instruments
uv run python scripts/run_paper.py --speed 60     # paper-replay a stored day
uv run python scripts/ir_login.py                 # daily InvestRight auth (interactive)
```

---

## Crypto architecture (PRIMARY)

### CoinDCX client (`app/engine/coindcx.py`)
Async client. **Public** data (`markets`, `ticker`, `candles`) needs no auth. **Private**
calls (`balances`, `place_order`, `active_orders`, `cancel_order`) are signed:
HMAC-SHA256 over the **exact JSON body string** sent (keyed by the secret), with
`X-AUTH-APIKEY` / `X-AUTH-SIGNATURE` / `Content-Type` headers and a millisecond
`timestamp` in the body. **Sign and send the same bytes** — re-serializing the dict for
the request breaks the signature. `candles()` reverses CoinDCX's newest-first data to
**oldest-first** so the indicator helpers read it correctly. The client is a faithful API
wrapper — **the dry-run guard and value cap live in the MCP layer, not here**, keeping it
testable. The trading API has **no withdrawal endpoint** (funds can't leave via a key).
Full endpoint/signing reference: `.claude/skills/coindcx-api/SKILL.md`.

### MCP server (`mcp_server.py`, FastMCP over stdio)
The tools Claude calls: `get_markets`, `get_ticker`, `analyze`, `get_balance`,
`place_order`, `get_open_orders`, `cancel_order`, `get_positions`, `trade_log`. Run with
`uv run python mcp_server.py`; `.mcp.json` registers it with Claude Code. The tools are thin
wrappers over the shared core (signal / trader / book) below.
- `crypto_trader.pair_for(client, market)` maps a **market symbol** (`BTCINR`, used by
  orders/ticker) to the **public candles pair code** (`I-BTC_INR`) via a cached
  `markets_details` lookup. **These are different namespaces** — the #1 candles bug is
  passing the market symbol where the pair code is needed.

### Shared core (so the MCP tools and the loop behave identically)
Three engine modules are shared between the manual (Claude/MCP) and automated paths — the
MCP tools are thin wrappers over them, **don't duplicate this logic**:
- **`crypto_signal.analyze_candles`** — the deterministic EMA/RSI signal (below).
- **`crypto_trader.execute_order`** — the one guarded order path (dry-run, value cap, exchange
  minimums, audit log, paper-book fill). Takes an open client so a loop tick reuses one
  connection. `is_exit=True` skips the cap/minimums so a position can always be flattened.
  Also owns the markets cache + `market_row`/`pair_for`.
- **`crypto_book`** — the paper position & PnL book (below).

### Autonomous 24/7 loop (`crypto_loop.py`, `scripts/run_crypto_agent.py`)
The deterministic "tireless brain" — **no LLM in the hot path**, so it runs forever for ~₹0
(the only sane design at ₹1,100; a Claude-driven loop's API cost dwarfs the capital). Each
`tick`: (1) manage exits — a **trailing stop** ratchets up under the high-water mark
(`crypto_trail_pct`) and fires a market exit on a stop/target hit; (2) **max-drawdown kill
switch** — halt + flatten if equity drops `crypto_max_drawdown_pct` from its peak; (3) **enter**
BUY signals from the watchlist within slot/cash/cap limits. **Spot is long-only** — the loop
opens on BUY and exits via stops/targets/kill-switch; it never shorts (a SELL signal just means
"don't hold"). Every order routes through `execute_order`, so it is **paper-safe until
`crypto_dry_run` is flipped off**. State persists to `data/crypto/agent.json`; `run_loop` sleeps
`crypto_loop_interval` between ticks and survives a failed tick. Loop knobs:
`crypto_watchlist`, `crypto_loop_interval`, `crypto_min_confidence`, `crypto_max_positions`,
`crypto_trail_pct`, `crypto_max_drawdown_pct`.

### Signal logic (`crypto_signal.analyze_candles`) — deterministic, reuses `strategies.base`
Pure function over candle dicts (oldest first), so the same candles always yield the same
signal (unit-tested, backtestable). Fuses **trend** (EMA9 vs EMA21, via
`strategies.base.ema`) and **momentum** (RSI 14, via `strategies.base.rsi`):
- `BUY` when trend up **and** RSI ≥ 55; `SELL` when trend down **and** RSI ≤ 45;
  otherwise **`FLAT`** (disagreement → no trade, low conviction).
- `confidence` scales with trend/momentum agreement.
- `stop`/`target` sized from recent candle-range volatility (target ≈ 1.5× stop distance).
**Reuse `ema`/`rsi` from `app/strategies/base.py` — don't re-implement them.** Widening
the "eyes" (MACD, Bollinger, volume, multi-timeframe) means extending `analyze_candles`, not
adding a chart scraper.

### Order safety model (`crypto_trader.execute_order`) — defense in depth
Mirrors the stock `live_broker` philosophy:
1. `settings.crypto_dry_run=True` by default → the fill is **simulated**, the live
   endpoint is never called. Flip to False only after a clean rehearsal.
2. `quantity × ref_price` must be ≤ `settings.crypto_max_order_value` (quote ccy) or it
   raises — checked before any live call. `ref_price` is the live ticker when not given.
3. Every attempt (dry or live) is appended to `data/crypto/orders.json`.
4. The key itself is withdrawal-off (no withdrawal endpoint exists), so funds are safe
   even if it leaks.
Going live: set `crypto_dry_run=False`, then place one tiny real order as a live smoke
test (CoinDCX has no testnet) before letting Claude loop.

### Crypto settings (`app/config/settings.py`)
`coindcx_api_key`, `coindcx_api_secret`, `crypto_dry_run` (True), `crypto_max_order_value`
(500, quote ccy), `crypto_quote` ("INR"), `crypto_paper_cash` (1100), `crypto_fee_pct` (0.5).
Loop knobs: `crypto_watchlist`, `crypto_loop_interval` (300s), `crypto_min_confidence` (0.6),
`crypto_max_positions` (2), `crypto_trail_pct` (3.0), `crypto_max_drawdown_pct` (10.0). All
overridable in `.env`. Market symbols are CoinDCX names like `BTCINR`, `ETHINR`, `BTCUSDT`.

### Paper position & PnL book (`app/engine/crypto_book.py`)
The crypto analogue of the stock `reco/portfolio.py`. A **long-only spot** paper book
(you can only `sell` what you `buy` — no shorting): quote-ccy cash, open positions with a
weighted-average entry, and a realised-PnL ledger. Every `place_order` fill (dry-run or
live) calls `record_fill()`, which spends/frees cash, recomputes the average entry,
realises PnL net of `crypto_fee_pct` on both legs, and closes (or shrinks) the position.
`mark(prices)` values open positions, computes equity, and appends an equity snapshot.
Two JSON files under `data/crypto/` are the source of truth the no-backend frontend will
read: **`positions.json`** (the book) and **`equity.json`** (the time series). Keyed by
market symbol (`BTCINR`), stamped in **millisecond UTC epoch** (crypto is 24/7 — not the
stock book's IST session clock). The `get_positions` MCP tool fetches tickers for the open
markets and returns the marked view. Pure except for those two files — pass `prices` in,
so it's unit-tested without the network.

### Crypto data & async
The market path is **stateless per call** — each tool opens a fresh `CoinDCXClient`,
does its work, and closes it (no background poller, no candle store; CoinDCX is the live
source). The paper book (above) is the one piece of crypto *state*. Everything is `async`;
`pytest-asyncio` with `asyncio_mode = "auto"` means test functions just need `async def`.
Crypto persistence is `data/crypto/orders.json` (audit log) + `positions.json` /
`equity.json` (paper book); `data/` is root-anchored in `.gitignore` (`/data/`).

---

## Inherited stock engine (still functional; source of the reused parts)

The original NSE intraday bot. **Crypto reuses its `strategies/base.py` indicators and
`reco/portfolio.py` paper-book pattern.** Everything below still runs (dashboard,
backtest, paper, guarded InvestRight live orders) but is secondary to the crypto agent.
The InvestRight live path needs the SEBI static IP that motivated the crypto pivot.

### The core invariant
`TradingEngine.on_candle()` is **async** and the single entry point for all stock modes.
Backtester drives it synchronously over stored candles; the paper runner drives it with a
paced replay feed. Same strategy code, risk rules, and cost model in every mode.

### Candle flow
```
yfinance ──► store.py (Parquet) ──► merged_candles() ──► TradingEngine   [backtest]
InvestRight LTP poll ──► CandleBuilder ──► store.py ──► replay_feed()    [paper]
```
Each symbol maps to a strategy regime in `app/config/instruments.py`; the engine looks it
up, calls the strategy, optionally filters through the AI agent, then sizes via
`RiskManager.size_signal()` before executing on `PaperBroker`.

### Signal pipeline (per candle)
```
Strategy.evaluate() → Signal
    → TradingAgent.evaluate() → APPROVE / SKIP / MODIFY   (if OPENAI_API_KEY set)
    → RiskManager.size_signal() → qty (0 = rejected)
    → PaperBroker.open_position()
```

### Risk rules (`app/engine/risk.py`, not in strategies)
- `qty = (capital × 1%) / stop_distance` — ATR-aware constant-rupee risk.
- No entries after 15:00 IST; mandatory square-off at 15:20 IST.
- Max 5 positions total; max 2 per sector (correlation cap).
- 3% daily-loss kill switch — flattens all positions, halts for the day.

### Recommendation portal (`app/reco/`) — the stock dashboard's brain
- `engine.py` `generate_recommendations()` fuses a **technical** score (the symbol's
  assigned ORB/EMA/VWAP strategy replayed on stored candles + EMA9/21 + RSI(14) + VWAP
  distance) with a **news** sentiment score (`news/engine.py`, India-filtered):
  `score = 0.6·tech + 0.4·news`; **confidence = signal agreement**. Priced off live LTP,
  ATR stop, R:R ≥ 1.5 target, qty risk-sized then capped by the hard limit. Two runtime
  modes (`reco_mode`): `agent` (fusion, 10-symbol universe) and `quant` (pure formula,
  full NSE list, vol-adjusted momentum + 200-DMA + 52w-high + RSI).
- `portfolio.py` — source of truth for accept/reject; opens simulated positions at the
  live price (`data/reco/portfolio.json`), marks to market, auto-exits on
  stop/target/15:20 square-off (reuses `broker.transaction_costs`), produces the
  scoreboard. **`open_manual`/`close_position`** back manual paper trades.
- Indicators live in `strategies/base.py` (`ema`, `rsi`, `atr`) — reuse, don't reimplement.

### Live price service (`app/data/live.py`)
FastAPI **lifespan** background task. Source per `settings.price_source`: `yfinance`
(default, free public NSE quotes, no login/IP) or `investright` (broker LTP, needs daily
token + whitelisted IP). Populates an in-memory `_live` cache; falls back to
`store.last_close` tagged DELAYED. **Read-only.** `resolve_from_master` maps NSE tickers
to security ids (the alphanumeric `security_id` for orders vs the numeric
`exch_security_id` for LTP; filter to `instrument_segment=EQUITY`).

### Live (real-money) stock orders (`app/engine/live_broker.py`) — guarded, audited
The only path that can move real money: `live_trading_enabled=False` and
`live_trading_dry_run=True` by default; per-order `confirm=True`; hard-limit + market-hours
checks; every attempt logged to `data/live_orders.json`. Orders are **marketable LIMIT**
(InvestRight rejects API market orders), Intraday or Delivery, entry-only. Wraps
`InvestRightClient.place_order()`. **Review SEBI algo rules before going live.**

### InvestRight client (`app/engine/investright.py`)
5-step auth (`/login` → `/login/validate` → `/twofa/validate` → `/authorise?consent=true`
→ `/access-token`); token cached at `data/ir_token.json` (expires daily — re-run
`scripts/ir_login.py` on 401). `api_key` in query string, browser `User-Agent`, raw token
in `Authorization` (no `Bearer`). LTP via `PUT /fetch-ltp`. No historical endpoint —
yfinance fills it. Full reference: `.claude/skills/investright-api/SKILL.md`.

### API endpoints (`app/api/main.py`)
Engine/backtest: `/positions /trades /pnl /equity-curve /backtests* /candles/{symbol}
/ws/live`. Portal: `/recommendations` + `POST /recommendations/{id}`, `/ltp`,
`/portfolio`, `/settings`, `/news*`, `/research/{symbol}`, `/discover`. Manual trade:
`/search`, `/quote/{symbol}`, `POST /trade`, `POST /portfolio/{id}/close`. Live:
`/live/status`, `POST /live/order`. Broker account: `/broker/portfolio`, `/broker/orders`.

### Cost model (`app/engine/broker.py`)
`transaction_costs(buy_value, sell_value)`: brokerage (0.03% capped ₹20/leg) + STT + NSE
txn + SEBI + stamp + 18% GST. Applied every round-trip. (Crypto fees are not modelled
here — CoinDCX charges its own spot fee; factor it in before trusting net P&L.)

### Data store (`app/data/store.py`)
One Parquet file per `(symbol, interval)` under `data/candles/`. `save_candles` does
idempotent upserts; `load_candles` returns an IST DatetimeIndex frame;
`resample_candles` aggregates 5m → 15m/1h. **`data/` is root-anchored in `.gitignore`
(`/data/`, not `data/`)** so the `app/data/` and `tests/data/` packages aren't ignored —
don't regress this.

### Settings (`app/config/settings.py`, pydantic-settings)
`.env`-backed. Stock keys: `capital`, `risk_per_trade_pct`, `max_daily_loss_pct`,
`square_off`, `openai_api_key`, `investright_*`, `price_source`, `live_trading_enabled`
(False), `live_trading_dry_run` (True). Crypto keys: see *Crypto settings* above. Runtime
(`runtime.py`, `data/settings.json`): `max_investment`, `reco_mode`, `trading_mode`,
agent knobs. Copy `.env.example` to `.env` to start.

### Packaging (uv)
`uv.lock` is the source of truth; `.python-version` pins 3.14 (stable). `pyproject.toml`
carries setuptools build config, runtime deps (incl. `mcp`), and a PEP 735
`[dependency-groups].dev`. `uv sync` to install, `uv run <cmd>` for everything.
