# AGENTS.md

This file provides guidance to Codex (Codex.ai/code) when working with code in this repository.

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
  refreshed when >3 days stale.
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
Candle-engine/backtest: `/positions /trades /pnl /equity-curve /backtests* /candles/{symbol} /ws/live`. Portal: `/recommendations` + `POST /recommendations/{id}` (accept→paper position / reject; accept is 403 in live trading_mode), `/ltp`, `/portfolio`, `/settings`, `/news*`, `POST /research/{symbol}` (ANY NSE ticker, not just the universe — name resolved via `research._display_name`), `GET /discover` (quant-ranked NSE list + analyst ratings). Manual trade: `GET /search` (NSE ticker/name autocomplete), `GET /quote/{symbol}` (live yfinance quote for *any* ticker, 404 if unknown), `POST /trade` (manual paper buy/sell, hard-limit enforced, 403 in live trading_mode), `POST /portfolio/{id}/close` (on-demand close). Live (real-money) orders: `GET /live/status`, `POST /live/order` (403 unless enabled — see below). Broker account: `GET /broker/portfolio`, `GET /broker/orders` (see Broker account endpoints).

### Manual ticker trade (any NSE stock)
`GET /candles/{symbol}` backfills on a miss via `fetcher.ensure_history()`, so you can chart/trade symbols outside the 10-name universe. `app/data/symbols.py` holds the searchable Nifty-100-ish list (`search_symbols`); any ticker yfinance recognises is tradable even if unlisted there. `portfolio.open_manual()` opens a manual paper position in the same book as recommendations (stop/target optional → square-off-only exit); `portfolio.close_position()` closes one on demand. The React **Trade** page (`frontend/src/pages/Trade.tsx`) drives search/Discover → live quote + chart + on-demand AI research → paper/live ticket (live: Intraday/Delivery product choice) → open positions with close buttons.

### Frontend pages (5 tabs — one job per page, keep it lean)
- **Dashboard = all insight**: price ticker, Trade Ideas (Pending/Decided tabs + accept/reject), Discover (NSE-wide factor rank with full reasoning), paper scoreboard/book. In live trading_mode the paper book/scoreboard hide and idea cards swap accept/reject for a "Buy/Sell N on the Trade ticket →" hand-off (`/trade?symbol=X&qty=N`, read via `useSearchParams` in Trade.tsx).
- **Trade = pure execution**: ticker search → chart + quote + on-demand AI research → paper/live ticket (live: Intraday/Delivery product choice). No recommendation lists here.
- **Portfolio = what you own**: paper book section (hidden in live mode) + REAL broker account (funds/holdings/positions/orders+executions).
- **News**, **Config** (hard limit, trading mode, reco mode, risk view, link to Backtests).
`/backtests` is off-nav (linked from Config); `/broker` redirects to `/portfolio`. Former Markets and Agent Desk pages were merged into Trade and Dashboard respectively — don't reintroduce tabs without strong reason.

### Live (real-money) orders (`app/engine/live_broker.py`) — guarded, audited
The ONLY path that can move real money, defended in depth: (1) `settings.live_trading_enabled=False` by default — orders impossible until set in `.env`; (2) `settings.live_trading_dry_run=True` by default — even when enabled, every guardrail and the security-id/token resolution run but the final POST is short-circuited (a dry run faithfully surfaces token/IP/security-id failures); (3) caller must pass `confirm=True` per order; (4) the investment hard limit + market-hours checks apply (the 15:00 entry cutoff applies to INTRADAY only); (5) every attempt (dry or live, success or fail) is appended to `data/live_orders.json`.
**Orders are sent as marketable LIMIT, never MARKET** — InvestRight rejects API market orders ("algo orders from merchant can only of Limit type"). `_marketable_limit()` prices at LTP ± `LIMIT_BUFFER_PCT` (0.25%) in the order's favour, tick-aligned to 0.05, so it fills immediately. `product` is `"INTRADAY"` (broker auto square-off) or `"DELIVERY"` (CNC — lands in demat, shows under Portfolio→Holdings). Exits are **entry-only** — no bot-managed stop; INTRADAY exits via broker square-off or a manual opposite order, DELIVERY sells whenever the user chooses. `place_live_order()` wraps `InvestRightClient.place_order()`. **Review SEBI algo-trading rules before going live.**

### InvestRight client (`app/engine/investright.py`)
5-step auth flow: `GET /login` → `POST /login/validate` → `POST /twofa/validate` → `GET /authorise?consent=true` → `POST /access-token`. Token cached at `data/ir_token.json`. Every request requires `api_key` in query string, browser-style `User-Agent` header, and raw token in `Authorization` (no `Bearer` prefix). LTP uses unusual `PUT /fetch-ltp`. Account reads: `holdings()`, `positions()`, `funds()`, `order_book()`, `trade_book()`. No historical data endpoint exists — yfinance fills that gap. Full reference in `.Codex/skills/investright-api/SKILL.md`.

### Async throughout
`on_candle`, `run_backtest`, `run_paper_day`, all fetchers, the InvestRight client, and the AI agent are all `async`. `pytest-asyncio` with `asyncio_mode = "auto"` means test functions just need `async def` — no decorator needed. The backtester uses a sync `for` loop over `merged_candles()` but `await`s `engine.on_candle()` inside it.

### Cost model (`app/engine/broker.py`)
`transaction_costs(buy_value, sell_value)` models: brokerage (0.03% capped ₹20/leg) + STT on sell + NSE exchange txn + SEBI charge + stamp duty on buy + 18% GST on brokerage/exchange/SEBI. Applied on every round-trip; strategies that look profitable pre-cost often aren't.

### Data store
One Parquet file per `(symbol, interval)` under `data/candles/`. `save_candles` does idempotent upserts — safe to re-run fetchers. `load_candles` returns a DatetimeIndex DataFrame in IST. `data/` is gitignored.

### Settings
All config via `.env` → `app/config/settings.py` (pydantic-settings). Key fields: `capital`, `risk_per_trade_pct`, `max_daily_loss_pct`, `square_off`, `openai_api_key`, `openai_model`, `agent_enabled`, `investright_api_key`, `price_source` (`yfinance`/`investright`), `yf_poll_seconds`, `live_trading_enabled` (default False), `live_trading_dry_run` (default True). Copy `.env.example` to `.env` to start.
