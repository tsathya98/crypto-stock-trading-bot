# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

Dependencies are managed with **uv** (`uv.lock` is the source of truth; `.python-version` pins 3.14). Use `uv run <cmd>` instead of activating a venv — it syncs the env first.

```bash
# Install / sync (creates .venv, installs deps + dev group from uv.lock)
uv sync

# Tests
uv run pytest                                        # all tests
uv run pytest tests/engine/test_agent.py            # single file
uv run pytest tests/engine/test_core.py::test_entry_then_stop_loss_exit  # single test
uv run pytest --cov=app --cov-report=term-missing   # with coverage

# Run
uv run python scripts/bootstrap_data.py      # one-shot: backfill 5m + daily candles
uv run python scripts/fetch_history.py       # backfill ~55 days of 5m candles
uv run python scripts/run_backtest.py        # backtest all instruments
uv run python scripts/run_paper.py --speed 60  # paper trade a replayed day
uv run python scripts/ir_login.py            # daily InvestRight auth (interactive)
uv run python scripts/collect_live.py        # live candle collection during market hours

# Dependency management
uv add <pkg>                                  # add a runtime dep (updates lock)
uv add --dev <pkg>                            # add a dev dep
uv lock --upgrade                             # bump everything to latest compatible

# Dashboard (two terminals)
uv run uvicorn app.api.main:app --port 8000
cd frontend && npm run dev        # React dashboard → http://localhost:5173
# legacy: uv run streamlit run dashboard/app.py
```

## Architecture

### Crypto MCP agent (PRIMARY surface — start here)
This repo is a fork of `nse-trading-bot` adapted for **24/7 crypto** trading on
**CoinDCX**, driven by a local **MCP server + Claude** (no static IP needed;
crypto trades round the clock). Two new pieces sit on top of the reused engine:

- **`app/engine/coindcx.py`** — async CoinDCX client. HMAC-SHA256 signs the JSON
  body of every private call (key+signature in headers); public endpoints
  (`markets`, `ticker`, `candles`) need no auth. `candles()` reverses CoinDCX's
  newest-first data to **oldest-first** to match the indicator helpers. The
  client is a faithful API wrapper — **the dry-run guard and value cap live in
  the MCP layer, not here**, so it stays testable. The trading API has **no
  withdrawal endpoint** (funds can't leave via a leaked key).
- **`mcp_server.py`** (repo root, FastMCP) — the tools Claude calls: `get_markets`,
  `get_ticker`, `analyze`, `get_balance`, `place_order`, `get_open_orders`,
  `cancel_order`, `trade_log`. `_analyze()` **reuses `strategies.base.ema/rsi`**
  on the close series (don't re-implement) and fuses EMA9/21 trend + RSI(14)
  momentum into side/confidence/stop/target; volatility for the stop comes from
  recent candle ranges. `_pair_for()` maps a market symbol (`BTCINR`) to the
  public candles pair code (`I-BTC_INR`) via a cached `markets_details` lookup.
- **`place_order` defence in depth** (mirrors the stock `live_broker`): (1)
  `settings.crypto_dry_run=True` by default → simulates the fill, never calls the
  live endpoint; (2) `quantity × ref_price` must be ≤ `settings.crypto_max_order_value`
  (quote ccy) or it raises; (3) every attempt (dry or live) is appended to
  `data/crypto/orders.json`. Settings: `coindcx_api_key/secret`, `crypto_dry_run`,
  `crypto_max_order_value`, `crypto_quote`.
- **Run:** `uv run python mcp_server.py`; `.mcp.json` auto-registers it with
  Claude Code. Tests: `tests/engine/test_coindcx.py`, `tests/test_mcp_server.py`.

Everything below is the **inherited NSE stock engine** — still functional, and
the source of the reused indicators/paper-book patterns.

### The core invariant
`TradingEngine.on_candle()` is **async** and is the single entry point for all modes. Backtester drives it synchronously over stored candles; paper runner drives it with a paced replay feed. Same strategy code, same risk rules, same cost model in every mode.

### Candle flow
```
yfinance ──► store.py (Parquet) ──► merged_candles() ──► TradingEngine   [backtest]
InvestRight LTP poll ──► CandleBuilder ──► store.py ──► replay_feed()    [paper]
```

Each symbol has a strategy regime assigned in `app/config/instruments.py`. The engine looks up the regime, calls the strategy, optionally filters through the AI agent, then hands the signal to `RiskManager.size_signal()` before executing via `PaperBroker`.

### Signal pipeline (per candle)
```
Strategy.evaluate() → Signal
    → TradingAgent.evaluate() → APPROVE / SKIP / MODIFY   (if OPENAI_API_KEY set)
    → RiskManager.size_signal() → qty (0 = rejected)
    → PaperBroker.open_position()
```

### AI agent (`app/engine/agent.py`)
Wraps GPT-5.5 via `AsyncOpenAI`. Receives last 10 candles + ATR + portfolio state + time-to-square-off. Returns structured JSON (enforced via `response_format` schema). Resilience: per-attempt 5s timeout with `asyncio.wait_for`, exponential-backoff retries, circuit breaker after 5 consecutive failures, decision cache keyed on `(symbol, side, entry)`. Falls back to APPROVE on any failure — never blocks a trade. Disabled in backtest mode (cost); auto-enabled in paper mode when `OPENAI_API_KEY` is present.

### Risk rules (all enforced in `app/engine/risk.py`, not in strategies)
- `qty = (capital × 1%) / stop_distance` — ATR-aware constant rupee risk
- No entries after 15:00 IST; mandatory square-off at 15:20 IST
- Max 5 positions total; max 2 per sector (correlation cap)
- 3% daily loss kill switch — flattens all positions, halts for the day

### Two distinct flows — don't conflate them
1. **Candle-driven engine** (backtest / `run_paper.py`): the `TradingEngine.on_candle()` pipeline above. Strategy → AI agent → RiskManager → PaperBroker, over stored/replayed candles.
2. **Recommendation portal** (the live dashboard): the `app/reco/` package. Scores the universe on demand, surfaces ranked ideas, and tracks user-accepted **paper** positions. This is what the React homepage ("Command Center") drives. It does **not** run the candle engine and never places a real order.

### Recommendation modes (runtime `reco_mode`, Config-page toggle)
- **`agent`** (default) — the fusion below: technical + news sentiment (+ optional AI),
  over the 10-symbol trading universe; every idea carries `horizon: "INTRADAY"`.
- **`quant`** — pure formula, news/AI fully off, scanning the FULL searchable NSE list
  (`quant.scan_all()`, one bulk yfinance daily download, 1h cache). Emits **top 10 =
  best 5 DELIVERY + best 5 INTRADAY** (`engine._quant_recommendations`): delivery ranks
  by the positional composite (vol-adjusted 6m/12-1m momentum à la Nifty200-Momentum-30,
  200-DMA, 52-week-high, RSI); intraday ranks by short-horizon momentum (5-day return +
  RSI, `quant.intraday_score`). Stops scale per horizon (`QUANT_STOPS`: 1×ATR intraday,
  2×ATR delivery), priced at the live quote, qty risk-sized under the hard limit. Same
  reco shape as agent mode plus `horizon`, so the dashboard renders both identically.
  Daily candles for single-symbol `quant_score` are stored under interval "1d" and
  refreshed when >3 days stale or when today's weekday-session bar is missing
  (throttled — see Multi-timeframe charts).
  NOTE: yfinance returns tz-naive indexes for daily data — `fetcher._yf_download`
  localizes instead of converting in that case; don't regress this.

### Stock discovery (`app/reco/discovery.py`, `GET /discover`)
Ranks the full searchable NSE list (`app/data/symbols.py`) by the same quant composite
via ONE bulk yfinance download, then decorates the top names with yfinance analyst
recommendation counts (InvestRight has no recommendations endpoint). Cached in-process
1h (`refresh=true` to rebuild). Surfaced on the **Dashboard** via
`components/DiscoverPanel.tsx` — each row shows the full factor readout (the WHY) +
analyst breakdown and links to `/trade?symbol=X` for execution.

### Recommendation portal (`app/reco/`)
- `engine.py` `generate_recommendations()` — per symbol, fuses a **technical** score (the symbol's assigned ORB/EMA/VWAP strategy replayed on stored candles, blended with EMA9/21 trend, RSI(14), VWAP distance) with a **news** sentiment score (from `news/engine.py`, India-filtered). `score = 0.6·tech + 0.4·news`; **confidence = signal agreement** (aligned → higher, conflicting → flagged low-conviction). Priced off live LTP, ATR stop, R:R ≥ 1.5 target, qty risk-sized then capped by the runtime hard limit. Skips symbols below `MIN_ABS_SCORE`.
- `portfolio.py` — source of truth for accept/reject decisions. Accepting opens a simulated position at the live price (persisted to `data/reco/portfolio.json`); `portfolio_view()` marks open positions to market and auto-exits on stop / target / 15:20 square-off (reuses `broker.transaction_costs`). Produces the scoreboard (win rate, avg R, P&L, exit-reason counts).
- Indicators live in `strategies/base.py` (`ema`, `rsi`, `atr`) — reuse them, don't re-implement.

### Live price service (`app/data/live.py`)
Runs as a FastAPI **lifespan** background task. The source is selected by `settings.price_source`:
- **`yfinance`** (default) — free public NSE quotes via `app/data/yf_live.py` (`Ticker.fast_info`), ~15s fresh during market hours, **no broker login or IP whitelist**. Polls every `settings.yf_poll_seconds` (default 20s). This is what makes paper trading / recos mark-to-market against real values out of the box.
- **`investright`** — broker `fetch-ltp` polling; needs a daily token + whitelisted IP.

Either way it populates the same in-memory `_live` cache; on closed market / fetch error / no token it idles and `get_prices()` falls back to `store.last_close` tagged `live: false` (DELAYED). **Strictly read-only.** `is_market_open()` and `resolve_security_ids()` (shared with `collect_live.py`) live here. `store.last_close()` is the single cached candle-close lookup (used by news, reco, and the live fallback — don't add a second cache).

### Runtime settings (`app/config/runtime.py`)
Dashboard-editable settings persisted to `data/settings.json`, separate from the `.env`-backed `settings`. Keys: `max_investment` (the investment hard limit, default ₹100) — enforced server-side in reco sizing, paper trades, AND live orders; `reco_mode` (`agent`/`quant`, see Recommendation modes); `trading_mode` (`paper`/`live`) — in `live`, paper `/trade` and reco-accepts are REJECTED 403 server-side and the Trade page becomes live-only (clean real-money site). `GET/POST /settings`.

### Broker account endpoints (`GET /broker/portfolio`, `GET /broker/orders`)
Read the REAL InvestRight account: demat holdings (`/portfolio/holdings`), day
positions (`/portfolio/cumulative-positions`), funds (`/user/margins`), order book
(`/orders`), trade book (`/trades`) — client methods `holdings()/positions()/funds()/
order_book()/trade_book()` in `investright.py`. GOTCHA: the live API wraps
cumulative positions in `{"net": [...]}` though the docs show a bare list —
`positions()` normalises both; the Portfolio page additionally `Array.isArray`-guards
every broker payload so shape drift never blanks the page. Mapped errors: 401 =
missing/expired daily token (re-run `scripts/ir_login.py`), 503 = usually
IP-whitelist mismatch. Rendered by the React **Portfolio** page
(`frontend/src/pages/Portfolio.tsx`).

### API endpoints (`app/api/main.py`)
Candle-engine/backtest: `/positions /trades /pnl /equity-curve /backtests* /candles/{symbol} /ws/live`. `GET /candles/{symbol}?interval=` accepts `5m|15m|1h|1d` (default 5m): 5m serves stored candles, 15m/1h are resampled server-side from them, 1d reads the daily store; bad intervals 422 (see Multi-timeframe charts). Portal: `/recommendations` + `POST /recommendations/{id}` (accept→paper position / reject; accept is 403 in live trading_mode), `/ltp`, `/portfolio`, `/settings`, `/news*`, research (`GET /research/{symbol}` cached-or-404, `POST /research/{symbol}?deep=&refresh=` — ANY NSE ticker, name resolved via `research._display_name`; see Symbol research), `GET /discover` (quant-ranked NSE list + analyst ratings). Manual trade: `GET /search` (NSE ticker/name autocomplete), `GET /quote/{symbol}` (live yfinance quote for *any* ticker, 404 if unknown), `POST /trade` (manual paper buy/sell, hard-limit enforced, 403 in live trading_mode), `POST /portfolio/{id}/close` (on-demand close). Live (real-money) orders: `GET /live/status`, `POST /live/order` (403 unless enabled — see below). Broker account: `GET /broker/portfolio`, `GET /broker/orders` (see Broker account endpoints).

### Multi-timeframe charts (`store.resample_candles`, `GET /candles`)
The Trade-page chart is not a single fixed timeframe. `5m` returns the stored candles; `15m`/`1h` are aggregated from them by `resample_candles` (proper OHLCV: first/max/min/last/sum, hourly buckets offset to the 09:15 IST session open via `RESAMPLE_RULES`, not the clock hour); `1d` reads/refreshes the daily store through `quant.daily_history`. `CandleChart.tsx` computes the SMA/EMA overlay client-side (toggling kind/period never refetches); `Trade.tsx` holds the interval + smoothing chip toolbar.

**Intraday freshness — don't regress.** The candle store is only written by manual backfill (`bootstrap_data`/`fetch_history`) and the InvestRight `collect_live` collector (rarely running), so charts would otherwise freeze at the last backfill while the live *quote* moves. `ensure_history` therefore **tops up** stale intraday candles: when the stored tail trails the live session it refetches a short recent window (`INTRADAY_REFRESH_DAYS=5`) and upserts it (idempotent — older history preserved), gated by `_should_topup` (only when the market is open or a weekday session bar is missing — never after-hours/weekends) and a per-symbol throttle (`REFRESH_THROTTLE_SECONDS=45`). `daily_history` mirrors this: it refreshes when >3 days stale **or** today's weekday-session bar is missing (5-min throttle). This covers any searched ticker, not just the universe.

### Symbol research — cached, pre-warmed, light/deep (`app/news/research.py`)
Two layers so the Trade page is instant without re-paying for the billed OpenAI call:
- **TTL cache** keyed by symbol (`research_cache_minutes`, default 30). `GET /research/{symbol}` serves it instantly or 404s; `POST /research/{symbol}` runs it (cache-first unless `refresh=true`). Per-symbol single-flight locks stop a click and the pre-warmer double-running.
- **light vs deep** (`POST ...?deep=`): light = keyless Google-News headlines only (~1s, auto-run by the Trade page on ticker open); deep = also the OpenAI `web_search` brief (60–150s, billed — button-only). A light refresh keeps any existing brief.
- **Background pre-warmer** — FastAPI lifespan task (`prewarm_research`) keeps the keyless headlines fresh for the universe + open paper positions during market hours. Deep pre-warm is off by default (`research_prewarm_deep`, billed). Toggle the whole thing with `research_prewarm`.
- **Network hardening**: corporate TLS-intercepting proxies break Python HTTPS (certifi rejects the self-signed root) — `app/__init__.py` injects `truststore` to use the OS trust store. Such gateways also 403 Python clients by TLS fingerprint — `_curl_fallback` shells out to the system `curl` when httpx is blocked. The Google-News query and all `symbol=` hand-off links are URL-encoded so tickers with `&` (e.g. `M&M`) don't truncate.

### Manual ticker trade (any NSE stock)
`GET /candles/{symbol}` backfills on a miss via `fetcher.ensure_history()`, so you can chart/trade symbols outside the 10-name universe (any interval; 1d via the daily store). `app/data/symbols.py` holds the searchable Nifty-100-ish list (`search_symbols`); any ticker yfinance recognises is tradable even if unlisted there. `portfolio.open_manual()` opens a manual paper position in the same book as recommendations (stop/target optional → square-off-only exit); `portfolio.close_position()` closes one on demand. The React **Trade** page (`frontend/src/pages/Trade.tsx`) drives search/Discover → live quote + multi-timeframe chart + auto-loaded research → paper/live ticket (live: Intraday/Delivery product choice) → open positions with close buttons.

### Frontend pages (6 tabs — one job per page, keep it lean)
- **Dashboard = all insight**: price ticker, Trade Ideas (Pending/Decided tabs + accept/reject), Discover (NSE-wide factor rank with full reasoning), paper scoreboard/book. In live trading_mode the paper book/scoreboard hide and idea cards swap accept/reject for a "Buy/Sell N on the Trade ticket →" hand-off (`/trade?symbol=X&qty=N`, read via `useSearchParams` in Trade.tsx).
- **Agent = autonomous intraday trader**: posture banner (DISABLED/DRYRUN/LIVE), kill-switch meter, open positions marked to live, action log. See Autonomous Agent.
- **Trade = pure execution**: ticker search → chart (5m/15m/1h/1d interval + SMA/EMA smoothing toolbar) + quote + research (auto-loads cached/light on open, deep AI brief on button) → paper/live ticket (live: Intraday/Delivery product choice). No recommendation lists here.
- **Portfolio = what you own**: paper book section (hidden in live mode) + REAL broker account (funds/holdings/positions/orders+executions).
- **News**, **Config** (hard limit, trading mode, reco mode, risk view, link to Backtests).
`/backtests` is off-nav (linked from Config); `/broker` redirects to `/portfolio`. Former Markets and Agent Desk pages were merged into Trade and Dashboard respectively — don't reintroduce tabs without strong reason.

### Autonomous Agent (`app/engine/agent_trader.py`) — observe → reason → act
The intraday auto-trader: a FastAPI lifespan loop (`run_agent_loop`, ticks every 30s during market hours) that holds up to `agent_max_positions` (default 3) intraday stocks, each sized to `agent_per_trade_budget` (default ₹10k). Per `agent_tick()`: (1) **exit** any open position on stop/target/15:20 square-off (closing order via `place_live_order(..., is_exit=True)`, which bypasses the 15:00 entry cutoff); (2) **kill switch** — halt + flatten for the day if realised loss ≥ `max_daily_loss_pct` of total budget; (3) **enter** free slots from `generate_recommendations()` (INTRADAY ideas), sized to `min(per_trade_budget, max_investment)`. **Every order routes through `place_live_order`**, so the Agent inherits its full defence in depth — it does nothing until `LIVE_TRADING_ENABLED=true`, rehearses (dry-run) until `LIVE_TRADING_DRY_RUN=false`, and respects the hard limit + audit log. Master switch `agent_enabled` (default off). State (open/closed/day_pnl/halted/actions) persists to `data/agent/state.json`. `GET /agent` (marked-to-live state, read-only), `POST /agent/tick` (manual cycle). UI: the **Agent** page (`pages/Agent.tsx`, 6th nav tab) with posture banner, kill-switch meter, open positions, and an action log; configured on the Config page (`AgentPanel`). **A losing strategy run autonomously loses money faster — evaluate in dry-run first.**

### Live (real-money) orders (`app/engine/live_broker.py`) — guarded, audited
The ONLY path that can move real money, defended in depth: (1) `settings.live_trading_enabled=False` by default — orders impossible until set in `.env`; (2) `settings.live_trading_dry_run=True` by default — even when enabled, every guardrail and the security-id/token resolution run but the final POST is short-circuited (a dry run faithfully surfaces token/IP/security-id failures); (3) caller must pass `confirm=True` per order; (4) the investment hard limit + market-hours checks apply (the 15:00 entry cutoff applies to INTRADAY only); (5) every attempt (dry or live, success or fail) is appended to `data/live_orders.json`.
**Orders are sent as marketable LIMIT, never MARKET** — InvestRight rejects API market orders ("algo orders from merchant can only of Limit type"). `_marketable_limit()` prices at LTP ± `LIMIT_BUFFER_PCT` (0.25%) in the order's favour, tick-aligned to 0.05, so it fills immediately. `product` is `"INTRADAY"` (broker auto square-off) or `"DELIVERY"` (CNC — lands in demat, shows under Portfolio→Holdings). Exits are **entry-only** — no bot-managed stop; INTRADAY exits via broker square-off or a manual opposite order, DELIVERY sells whenever the user chooses. `place_live_order()` wraps `InvestRightClient.place_order()`. **Review SEBI algo-trading rules before going live.**

### InvestRight client (`app/engine/investright.py`)
5-step auth flow: `GET /login` → `POST /login/validate` → `POST /twofa/validate` → `GET /authorise?consent=true` → `POST /access-token`. Token cached at `data/ir_token.json`. Every request requires `api_key` in query string, browser-style `User-Agent` header, and raw token in `Authorization` (no `Bearer` prefix). LTP uses unusual `PUT /fetch-ltp`. Account reads: `holdings()`, `positions()`, `funds()`, `order_book()`, `trade_book()`. No historical data endpoint exists — yfinance fills that gap. `security_master()` falls back to system `curl` when httpx is blocked by a corporate SASE/secure-web-gateway (which 403s Python clients), and raises a clear "blocked by proxy" error if a block page comes back; broker `_request` does the same detection. Full reference in `.claude/skills/investright-api/SKILL.md`.

### Symbol → security-id resolution (`live.resolve_from_master`) — real-money critical
The security-master CSV columns are `exchange, security_id, instrument_segment, …, exch_security_id, symbol_name, underline_symbol, …`. Resolution is pure/testable (`resolve_from_master`, network split into `resolve_security_ids`) and matches columns tolerantly (case/space/underscore-insensitive) so portal drift doesn't silently break it. **Two non-obvious rules, verified against the live master:** (1) for an EQUITY row, `security_id` is the **alphanumeric order id** (`RELIANCE→RELINDEQNR`, `M&M→MAHMAHEQNR`) that `place_order` needs, while `exch_security_id` is the **numeric LTP token** (`RELIANCE→2885`) — `resolve_security_ids(..., for_ltp=True)` returns the latter for the LTP poller, the default returns the former for orders; (2) a symbol like `M&M` has ~560 option/future rows sharing the same `symbol_name`, so filtering to `instrument_segment=EQUITY` is **mandatory** — otherwise a live order could land on a Mahindra option. `scripts/inspect_security_master.py <SYMS>` dumps the real schema + what the resolver would pick (run it if a symbol ever fails to resolve).

### Async throughout
`on_candle`, `run_backtest`, `run_paper_day`, all fetchers, the InvestRight client, and the AI agent are all `async`. `pytest-asyncio` with `asyncio_mode = "auto"` means test functions just need `async def` — no decorator needed. The backtester uses a sync `for` loop over `merged_candles()` but `await`s `engine.on_candle()` inside it.

### Cost model (`app/engine/broker.py`)
`transaction_costs(buy_value, sell_value)` models: brokerage (0.03% capped ₹20/leg) + STT on sell + NSE exchange txn + SEBI charge + stamp duty on buy + 18% GST on brokerage/exchange/SEBI. Applied on every round-trip; strategies that look profitable pre-cost often aren't.

### Data store
One Parquet file per `(symbol, interval)` under `data/candles/` (`data/<SYM>_<interval>.parquet`). `save_candles` does idempotent upserts — safe to re-run fetchers. `load_candles` returns a DatetimeIndex DataFrame in IST. `resample_candles(df, "15m"|"1h")` aggregates 5m up to coarser display intervals (used by `GET /candles`). **`data/` is root-anchored in `.gitignore` (`/data/`, not `data/`)** — an unanchored `data/` also ignores the `app/data/` source package and `tests/data/`; don't regress this. Run `scripts/bootstrap_data.py` to repopulate the store on a fresh checkout.

### Settings
All config via `.env` → `app/config/settings.py` (pydantic-settings). Key fields: `capital`, `risk_per_trade_pct`, `max_daily_loss_pct`, `square_off`, `openai_api_key`, `openai_model`, `agent_enabled`, `investright_api_key`, `price_source` (`yfinance`/`investright`), `yf_poll_seconds`, `live_trading_enabled` (default False), `live_trading_dry_run` (default True), research knobs `research_cache_minutes` (30), `research_prewarm` (True), `research_prewarm_deep` (False). Runtime (`runtime.py`, data/settings.json): `agent_enabled` (False), `agent_max_positions` (3), `agent_per_trade_budget` (10000) — see Autonomous Agent. Copy `.env.example` to `.env` to start.

### Packaging (uv)
Dependencies are managed by **uv** — `uv.lock` is the source of truth, `.python-version` pins Python 3.14. `pyproject.toml` carries the `[build-system]` (setuptools), the runtime deps, and a PEP 735 `[dependency-groups].dev` (with `[project.optional-dependencies].dev` kept as a pip-compat alias). Use `uv sync` to install and `uv run <cmd>` for everything (auto-syncs first); `uv add` / `uv lock --upgrade` to change deps. Current locked stack is modern (pandas 3.0, numpy 2.4, openai 2.x, pytest 9).
