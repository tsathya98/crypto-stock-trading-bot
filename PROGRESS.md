# PROGRESS — Crypto Agent Roadmap & Build Log

> **Read this first when picking up on another machine.** This is the active plan for the
> **crypto agent** (the primary app). It is distilled from the deep-research report at
> [`docs/research/2026-06-17-feature-research.md`](docs/research/2026-06-17-feature-research.md)
> — that report has the evidence and sources behind every decision here.
>
> The original NSE stock-bot progress log is preserved below under
> **[Inherited stock engine — historical progress log](#inherited-stock-engine--historical-progress-log)**.

**Repo:** `crypto-stock-trading-bot` (private) · **Exchange:** CoinDCX spot, INR ·
**Capital:** ~₹1,100 · **Per-order cap:** ₹500 · **Mode:** `CRYPTO_DRY_RUN=true`
**Updated:** 2026-06-17

---

## Guiding principle

With ~₹1,100 and a ₹500/order cap, **no feature makes meaningful money.** Build for
**safety, learning, and not losing the ₹1,100** — not alpha. Prove every signal on paper
before a single rupee goes live.

---

## Current state (done ✅)

- ✅ CoinDCX client (`app/engine/coindcx.py`) — HMAC-SHA256 signing, public market data,
  signed balances/orders, retries + backoff. No withdrawal endpoint = funds safe.
- ✅ MCP server (`mcp_server.py`, FastMCP/stdio) — `get_markets`, `get_ticker`, `analyze`,
  `get_balance`, `place_order`, `get_open_orders`, `cancel_order`, `trade_log`.
- ✅ Deterministic signal (`_analyze`) — EMA9/21 trend + RSI14 momentum → BUY/SELL/FLAT +
  confidence + stop + target. Reuses `app/strategies/base.py` indicators.
- ✅ Order safety: dry-run default, per-order value cap, min_quantity/min_notional
  enforcement, audit log to `data/crypto/orders.json`.
- ✅ Tests pass; docs (README/CLAUDE/AGENTS) rewritten crypto-first; CoinDCX API skill.
- ✅ Live keys in `.env` (gitignored). Balance read works (~₹1,100). Dry-run order flow
  verified.
- ✅ **Position & PnL tracking** (`app/engine/crypto_book.py`) — long-only spot paper book:
  cash, weighted-avg entry, realised + unrealised PnL, equity. Every fill from `place_order`
  flows through it; `get_positions` MCP tool marks to live prices. Persists to
  `data/crypto/positions.json` + `data/crypto/equity.json` (the JSON the frontend will read).
  Fees netted on both legs (`crypto_fee_pct`). Module 100% covered. (Phase C1 #2)
- ✅ **Autonomous 24/7 loop** (`app/engine/crypto_loop.py`, `scripts/run_crypto_agent.py`) —
  **deterministic, no LLM in the hot path** (so it costs ~₹0 to run forever, the only sane
  design at ₹1,100). Each tick: manage **trailing-stop / take-profit exits** → **max-drawdown
  kill switch** (halt + flatten) → scan the watchlist and enter BUY signals within slot/cash/cap
  limits. Routes every order through the same guarded `execute_order`, so it is **paper-safe
  until `crypto_dry_run` is flipped off**. State in `data/crypto/agent.json`. Verified against
  live CoinDCX data. (Phase C2 #3–#4 + Phase C5 #9 deterministic variant)
- ✅ **Refactor for reuse** — extracted the signal (`crypto_signal.analyze_candles`) and the
  guarded order path (`crypto_trader.execute_order` + market cache) out of `mcp_server.py`, so
  the MCP tools and the loop share one implementation. MCP server is now thin wrappers.
- ✅ **234 tests pass** (was 175). New: `crypto_book`, `crypto_signal`, `crypto_trader`,
  `crypto_loop` test files; book/signal 100%, trader 96%, loop 96%.

---

## Hard constraints (do NOT design around these wrong)

1. **Spot = market + limit orders only. No native OCO.** `stop_limit`/`take_profit` are
   margin/futures (spot-API exposure is ambiguous). → **Emulate trailing stop / TP / OCO
   as local polling logic** that fires a market/limit order on trigger.
2. **Spot can't short.** SELL is only actionable if the coin is already held.
3. **CoinDCX is NOT in ccxt or Freqtrade.** Keep the bespoke HMAC client. Borrow signing
   patterns from `svamja/coindcx-python`.
4. **Freqtrade is GPLv3** — study/reimplement patterns, never copy code into this repo.
5. **No-backend loop security:** `--dangerously-skip-permissions` = unrestricted shell.
   Sandbox it. Keep withdrawal off (done) and `CRYPTO_DRY_RUN=true` until paper-proven.

---

## Roadmap (priority order — safety × effort × value)

### Phase C1 — Foundation (do first; zero real-money risk)
- [ ] **1. Paper-trade + backtest harness.** Replay stored candles through `_analyze`,
      simulate fills against the position model, report win rate / PnL / max drawdown.
      *Borrow Freqtrade dry-run + backtesting design.* Effort: Med.
- [x] **2. Position & PnL tracking.** ✅ `app/engine/crypto_book.py` — long-only spot book
      (cash, weighted-avg entry, realised+unrealised PnL, equity), fed by every `place_order`
      fill, marked to live prices by the `get_positions` MCP tool, persisted to
      `data/crypto/positions.json` + `data/crypto/equity.json`. Fees netted both legs.
      **Next: item #1 (backtest harness) can now replay candles through `_analyze` → this book.**

### Phase C2 — Risk controls (before going live)
- [x] **3. Local trailing stop + take-profit.** ✅ In `crypto_loop.tick`: a trailing stop
      ratchets up under the high-water mark (`crypto_trail_pct`) and fires a market exit on a
      stop or target hit. (Static/positive-offset modes not yet split out.)
- [x] **4. Max-drawdown kill switch.** ✅ `crypto_loop` halts + flattens all positions if
      equity drops `crypto_max_drawdown_pct` from its peak (persisted in `agent.json`).

### Phase C3 — Signal & sizing quality
- [ ] **5. HTF trend filter + richer indicators** (MACD, ATR-based stops, volume). Extend
      `_analyze` — NOT a chart scraper. ATR replaces raw candle-range stop sizing.
      Effort: Low–Med.
- [ ] **6. Risk-per-trade sizing.** `qty = (capital × risk%) / stop_distance` (mirror the
      stock engine's `RiskManager`). Effort: Low.

### Phase C4 — Advanced (optional, higher risk)
- [ ] **7. Bounded DCA** via an `adjust_trade_position()`-style callback. **MUST** cap max
      adjustments per position AND gate every re-entry on a new candle (DCA landmine — see
      report). Effort: Med.
- [ ] **8. Multi-symbol scanning** — rank `analyze()` across a watchlist; act on the best.

### Phase C5 — 24/7 loop + frontend (last; needs cost rails)
- [x] **9. Autonomous loop.** ✅ Built as a **deterministic** sleep-based loop
      (`crypto_loop.run_loop`, `crypto_loop_interval`, default 5 min) with JSON state per tick
      (`agent.json`). **Chose deterministic over the Claude/"Ralph" LLM loop** — at ₹1,100 an
      Opus-driven loop's API cost dwarfs the capital (see research report). Resilient: a failed
      tick is logged and the loop continues.
- [~] **10. Cost & runaway rails.** Largely **N/A** for the deterministic loop (no per-tick LLM
      spend). Done: resilient tick (won't die on one error), kill switch, value cap. Not done:
      external watchdog / max-runtime gate. Revisit only if a Claude-driven loop is ever added.
- [ ] **11. No-backend frontend.** Static dashboard reads `positions.json` / `equity.json`
      / `orders.json`. Surface cost via a `claude-dashboard`-style file reader (display
      only; the hard cap is `--max-cost`).

---

## Borrow-from map

| Need | Source | Note |
|---|---|---|
| Paper trade, backtest, hyperopt, whitelist, PnL, plotting | **Freqtrade** | GPLv3; patterns only; no CoinDCX |
| 5 stoploss modes, DCA `adjust_trade_position()` | **Freqtrade** | watch the DCA re-entry hazard |
| CoinDCX HMAC signing & order placement reference | **`svamja/coindcx-python`** | unofficial; directly readable |
| 24/7 loop, external-file state, exit gates | **`continuous-claude`, `ralph-claude-code`** | `--max-cost`/`--max-runs`/`--max-duration` |
| No-backend cost/state dashboard | **`claude-dashboard`** | display-only |

---

## Open questions to resolve on the live account

1. Does the CoinDCX **spot** trading API accept `stop_limit`/`take_profit` `order_type`,
   or only margin/UI? (docs conflict) → test with a tiny order.
2. Does CoinDCX expose a **websocket** price feed? Documented REST rate limits per endpoint?
   (decides poll vs stream for Phase C5)
3. Real Claude Code monthly cost of the loop at a given poll interval — does it stay under
   $1,500/mo, or must it idle most of the time? (measure)

---

## Going-live checklist (only after Phase C1–C4 paper-proven)

1. Signal proven on paper (Phase C1 harness, positive over a meaningful sample).
2. Trailing stop + max-drawdown kill switch in place (Phase C2).
3. Set `CRYPTO_DRY_RUN=false`.
4. Place **one tiny real order** (~₹50, well under cap) as a deliberate live smoke test
   (CoinDCX has no testnet — this is the real-API rehearsal).
5. Only then let the loop run, with all Phase C5 cost rails active.

---
---

# Inherited stock engine — historical progress log

> Everything below is the original **NSE intraday stock-bot** progress log, preserved
> from the fork. The crypto agent reuses its indicators (`strategies/base.py`) and
> paper-book pattern, but this engine is **secondary** now. See the crypto roadmap above
> for active work.

## What This Is

An intraday trading bot for Indian NSE stocks. Same strategy code runs in
backtest, paper trading, and (future) live mode — only the data feed and broker
swap. Built with Python + FastAPI + Streamlit. **Free APIs only.**

---

## Architecture Summary

```
yfinance (backfill) ──┐
                       ├──► Parquet store ──► TradingEngine ──► PaperBroker
InvestRight LTP poll ──┘         │                  │
                                  │           AI Agent (GPT-5.5)
                                  │                  │
                             Strategies         RiskManager
                          ORB / EMA / VWAP    ATR sizing, kill switch
                                  │
                        FastAPI ──┤
                                  └──► Streamlit dashboard
```

---

## Stack

| Layer | Tech |
|---|---|
| Language | Python 3.14 (pinned via `.python-version`; `requires-python >= 3.11`) |
| Packaging | **uv** (`uv.lock` committed; `uv sync` / `uv run`) |
| Broker | HDFC InvestRight Open API (free, your existing account) |
| Historical data | yfinance (free, no account, backfill only ~55 days 5m) |
| Live data | yfinance quotes (default, ~15s, no login) or InvestRight LTP |
| Live candles | InvestRight LTP polling → 5m OHLC candle builder |
| AI agent | OpenAI GPT-5.5 (optional, signal filter) |
| API | FastAPI |
| Dashboard | React 18 + Vite + TS (primary); legacy Streamlit still present |
| Config | pydantic-settings + `.env` |
| Tests | pytest + pytest-asyncio, 186 tests |

---

## Completed Work

### Phase 1 — Data Pipeline ✅
- `app/data/fetcher.py` — async yfinance historical fetch (semaphore, retries)
- `app/data/store.py` — Parquet store, idempotent upserts, per symbol/interval
- `app/data/feed.py` — replay feed (paper mode) + merged candle iterator (backtest)
- `app/data/collector.py` — live candle builder from InvestRight LTP poll ticks
- `app/data/models.py` — `Candle` dataclass
- Script: `scripts/fetch_history.py` — backfills ~55 days of 5m candles via yfinance

### Phase 2 — Strategies ✅
- `app/strategies/base.py` — `Strategy` ABC, `Signal` dataclass, `ema()`, `atr()` helpers
- `app/strategies/intraday.py` — three strategies:
  - **ORB** (Opening Range Breakout): enters on breakout above/below first 3 candles' range
  - **EMA Crossover**: 9/21 EMA cross with ATR-based stop
  - **VWAP Mean-Reversion**: fade moves >1.5 ATR from VWAP
- `app/config/instruments.py` — 10 NSE tickers mapped to sector + strategy regime:
  ```
  RELIANCE → ENERGY → ORB        HDFCBANK → BANK → VWAP
  TATASTEEL → METAL → ORB        ICICIBANK → BANK → VWAP
  INFY → IT → EMA                SBIN → BANK → EMA
  TCS → IT → ORB                 AXISBANK → BANK → ORB
  WIPRO → IT → EMA               BAJFINANCE → FINANCE → VWAP
  ```

### Phase 3 — Engine ✅
- `app/engine/broker.py` — `PaperBroker` (virtual fills, position tracking) +
  `transaction_costs()` models full Indian intraday cost stack:
  brokerage (0.03% capped ₹20/leg) + STT + exchange txn + SEBI + stamp duty + GST
- `app/engine/risk.py` — `RiskManager`:
  - ATR-aware constant rupee risk sizing: `qty = (capital × 1%) / stop_distance`
  - Hard stop enforced at signal time, no overrides
  - Sector correlation cap (max 2 positions per sector)
  - Max 5 open positions total
  - No new entries after 15:00 IST
  - Mandatory 15:20 IST square-off
  - 3% daily loss kill switch (flattens all positions)
- `app/engine/core.py` — `TradingEngine.on_candle()` (async): exits → kill switch → AI agent → entry
- `app/engine/backtester.py` — event-driven replay, saves trades/equity/metrics
- `app/engine/paper.py` — paced replay with state persistence for API/dashboard

### Phase 4 — AI Agent ✅
- `app/engine/agent.py` — `TradingAgent` powered by GPT-5.5:
  - Gets called on every entry signal with: last 10 candles, ATR, time of day,
    portfolio state (open positions, day P&L, capital)
  - Returns **APPROVE** / **SKIP** / **MODIFY** (with optional stop/target overrides)
  - APPROVE criteria: clear momentum, >90 min to square-off, R:R ≥ 1.5
  - SKIP criteria: choppy action, <60 min left, R:R < 1.0, 4+ positions open
  - MODIFY: directionally valid but stop/target poorly placed
  - **Robustness**: per-attempt 5s timeout, exponential-backoff retries (0 → 2s → 4s),
    circuit breaker disables after 5 consecutive failures, decision cache prevents
    re-calls on replay, structured JSON output via OpenAI response_format
  - **Graceful degradation**: any failure → APPROVE (never blocks a valid trade)
  - Auto-enabled in paper mode when `OPENAI_API_KEY` is set; disabled in backtest
    (too expensive for thousands of historical candles)

### Phase 5 — InvestRight Broker Client ✅
- `app/engine/investright.py` — full HDFC InvestRight Open API client:
  - 5-step auth: tokenId → login → 2FA OTP → authorise → access token
  - LTP fetch (unusual PUT method)
  - Security master CSV download + symbol→id mapping
  - Order placement (INTRADAY product, MARKET/LIMIT/SL order types)
  - Token cached at `data/ir_token.json`, expires daily
- `scripts/ir_login.py` — interactive daily login (prompts password + OTP, never stores password)
- `scripts/collect_live.py` — resolves security IDs, runs LTP collector until market close
- `scripts/scrape_ir_docs.py` — headless Playwright scraper for the JS-only docs portal
- `.claude/skills/investright-api/SKILL.md` — project-level Claude skill with full API reference
- Raw scraped docs at `reference/ir-docs/` (gitignored)

### Phase 6 — API + Dashboard + Notifications ✅
- `app/api/main.py` — FastAPI endpoints: `/health`, `/strategies`, `/positions`,
  `/trades`, `/pnl`, `/equity-curve`, `/backtests`, `/backtests/{run_id}/trades`,
  `/backtests/{run_id}/equity`
- `dashboard/app.py` — Streamlit: Live tab (positions, P&L, equity curve),
  Backtests tab (run selector, metrics, trade log), Config tab
- `app/notify.py` — Telegram pre-market (8:45 AM) + post-market (4:00 PM) reports

### Phase 7 — Tests ✅
- **87 tests, 98% overall coverage**
- `tests/engine/test_agent.py` — 10 tests covering APPROVE/SKIP/MODIFY paths,
  timeout fallback, circuit breaker, cache hit, no-key passthrough
- `tests/engine/test_core.py` — entry, stop-loss, target, square-off, kill switch,
  late signal rejection, unknown symbol
- All other modules covered at ≥91%

### Phase 8 — React Dashboard (replaces Streamlit) ✅
- `frontend/` — React 18 + Vite + TypeScript + Tailwind v3 + TanStack Query v5 +
  Framer Motion + TradingView Lightweight Charts + Recharts
- Pages: **Dashboard** (live WS metrics, equity curve, positions, trades),
  **Markets** (per-symbol candlestick charts), **News Radar**, **Agent Desk**,
  **Backtests**, **Config**, **Login**
- Backend additions: CORS, `GET /candles/{symbol}`, `WebSocket /ws/live` (2s push)
- Fancy bits: cursor glow, 3D card tilt, animated numbers, glassmorphism,
  aurora login page with parallax + live news ticker
- **Fully responsive**: desktop sidebar → mobile bottom nav (`md:` breakpoint)

### Phase 9 — News Agent (no API keys needed) ✅
- `app/news/engine.py` — RSS monitor over 6 free Indian-market feeds
  (Economic Times, Moneycontrol, Livemint, Business Standard); 5-min TTL cache
- Keyword sentiment scoring + symbol-alias matching against the instrument universe
- **Billionaire watch** — filters stories mentioning marquee investors/promoters
  (Ambani, Adani, Buffett, Musk, Damani, Kamath, …), ranked by India relevance
- **News-driven recommendations** — strong-sentiment stories on universe symbols
  become BUY/SELL ideas, risk-sized via the same constant-rupee rule
  (`capital × 1% / 1.5% stop`); 48h recency filter
- Accept / modify-qty / reject from the Agent Desk; decisions persisted at
  `data/news/recommendations.json`
- Endpoints: `GET /news`, `GET /news/billionaires`, `GET /recommendations`,
  `POST /recommendations/{id}`
- Login gate is cosmetic (localStorage flag) — paper trading only

### Phase 10 — Web-Search Agent Fleet (purely Indian news) ✅
- **Zero-key guarantee**: API/website never touch InvestRight; OpenAI optional
- Four agents (`app/news/research.py available_agents()`):
  1. Indian RSS Monitor (ET/MC/Livemint/BS) — keyless
  2. Google News India (`hl=en-IN&gl=IN&ceid=IN:en` topic + search feeds,
     plus per-symbol search) — keyless
  3. GDELT DOC 2.0 (`sourcecountry:IN`, 24h) — keyless
  4. OpenAI Web Search (Responses API `web_search` tool) — needs
     `OPENAI_API_KEY`; on-demand only (billed per call), 150s budget,
     graceful fallback to headlines
- **India-only filter**: FOREIGN_HINTS (kospi/nasdaq/fed/…) + india_relevance
  scoring; Google News aggregator items require an explicit India angle
- `POST /research/{symbol}` + `GET /news/agents`; UI: "AI Research" button on
  Markets (cited markdown brief + Google News headlines), agent-status strip
  on News page
- Project skill: `.claude/skills/news-agents/SKILL.md`
- Rejected after research: DuckDuckGo scraping (CAPTCHA-fragile),
  Tavily/Brave/NewsAPI (need new keys)

### Phase 11 — Investment Hard Limit (dashboard-tunable) ✅
- `app/config/runtime.py` — runtime settings persisted to `data/settings.json`;
  `max_investment` defaults to **₹100** (deliberately tiny safety default)
- `GET/POST /settings` (422 on non-positive values)
- Recommendation sizing: `qty = min(risk_qty, floor(max_investment / price))`
- Config page: red "Investment Hard Limit" panel — input + Set limit button +
  quick picks (₹100 / ₹1k / ₹10k / ₹50k / ₹1L)
- Agent Desk: limit chip in header (links to Config); qty stepper clamps to the
  cap; when one share exceeds the limit the accept button is replaced with a
  lock notice pointing to Config
- Browser-verified: ₹100 → all ideas blocked; ₹10,000 → RELIANCE 7 (₹8,810),
  SBIN 9 (₹9,009), HDFCBANK 13 (₹9,721); invalid values rejected

### Phase 12 — News categories + performance ✅
- **Categories**: keyword classifier (`CATEGORY_RULES`, first match wins) —
  IPO & Deals, Earnings, Commodities, Currency, Economy & Policy, Stocks,
  Markets. Color-coded badges per card + filter chips with live counts,
  stackable with the sentiment filters
- **Caching**: news already in-memory (5 min TTL, single-flight lock); added a
  2-min price cache so /recommendations stops re-reading Parquet per request
  (241ms cold → 5ms warm)
- **News page lag fix**: list cards use `.card-flat` (no backdrop-filter —
  ~88 blurred elements → 8) + `content-visibility: auto`; entrance animation
  only on the first 12 cards. 30 scroll+forced-layout passes now take ~3ms

### Phase 13 — Multi-signal recommendation engine + live LTP + command center ✅
- **Live LTP service** (`app/data/live.py`) — polls InvestRight `fetch-ltp` for the
  universe during market hours (IST, weekday) as a FastAPI lifespan task;
  degrades to the last stored candle close (tagged DELAYED) with no token,
  outside hours, or on any API error. **Strictly read-only** — only
  `fetch-ltp` + security master, never orders. `GET /ltp` exposes prices +
  feed status. Unified `resolve_security_ids` here (collect_live.py imports it)
  and the candle-close cache into `store.last_close` (one cache, used by news +
  reco + live fallback).
- **Multi-signal engine** (`app/reco/engine.py`) — per symbol fuses **technical**
  (assigned ORB/EMA/VWAP strategy replayed on candles + EMA9/21 trend + RSI(14) +
  VWAP distance) with **news** sentiment (India-filtered) into one score.
  **Confidence = signal agreement**: aligned signals raise it, conflicting ones
  flag the idea low-conviction. Priced off live LTP, ATR stop, R:R ≥ 1.5 target,
  qty risk-sized and capped by the hard limit. Replaced the old news-only
  `generate_recommendations`. `rsi()` added to `strategies/base.py`.
- **Paper portfolio + scoreboard** (`app/reco/portfolio.py`) — accepting a reco
  opens a simulated position at the live price (persisted to
  `data/reco/portfolio.json`), marked-to-market every view, auto-exited on
  stop/target/15:20 square-off (reuses `transaction_costs`). Scoreboard: win
  rate, avg R, net P&L, exit-reason breakdown. `GET /portfolio`. Source of truth
  for accept/reject decisions. **No real orders.**
- **Command center homepage** (`Dashboard.tsx`) — live LTP ticker strip
  (LIVE/DELAYED per symbol), ranked idea cards with a TECH/NEWS score-breakdown
  bar + confidence ring + inline accept/modify/reject, open paper positions with
  live P&L and a stop↔target meter, and a scoreboard row. Shared `RecoCard`
  (forwardRef) reused by Dashboard + Agent Desk.
- Tests: `test_live.py`, `reco/test_engine.py`, `reco/test_portfolio.py`, `rsi`
  in `test_base.py` — **126 tests pass**; new modules at 99% / 94% / 93%
  coverage (InvestRight fully mocked, never hit).
- Browser-verified end-to-end: login → command center → accept INFY SELL ×8 →
  position tracked live in the paper book.

### Phase 14 — Real-values live prices via yfinance (no broker login) ✅
- **`app/data/yf_live.py`** — fetches NSE last price + previous close from
  yfinance `Ticker.fast_info` (`poll_yf_quotes`). Verified empirically during
  market hours: ~13–15s fresh, not the "15-min delayed" reputation — real values.
- **`app/data/live.py`** — `run_price_service()` now dispatches on
  `settings.price_source`: **`yfinance`** (default, no token/IP, polls every
  `yf_poll_seconds`=20s) or **`investright`** (broker LTP). Both fill the same
  `_live` cache, so `get_prices()`/`price_of()` — and therefore the
  recommendation engine and paper portfolio — mark-to-market against real
  market prices with zero broker setup. `feed_status()` now reports `source`.
- Settings: `price_source="yfinance"`, `yf_poll_seconds=20.0`. `.env` knob
  `PRICE_SOURCE`.
- Tests: `tests/data/test_yf_live.py` (fetch mapping, skip-on-error) +
  yfinance-path service tests in `test_live.py`. **131 tests pass.**
- End-to-end verified live: RELIANCE/INFY/HDFCBANK quotes flowed through with
  correct change% and `live: true`.

### Phase 15 — Ticker search + manual paper buy/sell (any NSE stock) ✅
- **`app/data/symbols.py`** — searchable NSE list (Nifty-100-ish, symbol+name)
  with `search_symbols()` (prefix > substring > name ranking). Any ticker not
  listed is still tradable if yfinance recognises it.
- **`app/data/yf_live.quote_one()`** — live quote for an arbitrary ticker;
  yfinance `fast_info` *raises* for unknown/delisted symbols (verified), which
  is the 404 trigger.
- **`app/data/fetcher.ensure_history()`** — backfill-on-miss so `/candles/{symbol}`
  charts any searched ticker, not just the universe (verified: WIPRO backfilled
  3,879 candles on first request).
- **`app/reco/portfolio.open_manual()` / `close_position()`** — manual trades
  share the same paper book / mark-to-market / scoreboard as recos. Stop/target
  optional (0 = buy-and-hold to square-off). **Fixed a latent bug**: `_exit_reason`
  treated stop/target 0 as a hit and would instantly liquidate a no-level
  position — now 0/None means "no level on that side."
- Endpoints: `GET /search`, `GET /quote/{symbol}`, `POST /trade`
  (hard-limit-enforced), `POST /portfolio/{id}/close`.
- Frontend: new **Trade** page (`pages/Trade.tsx`) — ticker autocomplete →
  live quote + candle chart → paper/live order ticket (qty, optional stop/target,
  hard-limit guard) → open positions with close buttons. Wired into the sidebar.
- Verified live end-to-end: search "tata" → ranked matches; TATASTEEL quote
  ₹197.68; over-limit ₹100 trade correctly rejected (422).

### Phase 16 — Live (real-money) orders via InvestRight — guarded, audited ✅ (code-complete)
- **`app/engine/live_broker.py`** — `place_live_order()` wraps
  `InvestRightClient.place_order()` with defence-in-depth:
  1. `live_trading_enabled=False` by default — orders impossible until set in `.env`.
  2. `live_trading_dry_run=True` by default — even when enabled, every guardrail
     and the security-id/token resolution run, but the final POST is
     short-circuited (a dry run faithfully surfaces token/IP/security-id failures).
  3. Caller must pass `confirm=True` per order.
  4. Investment hard limit + market-hours + 15:00 entry-cutoff all enforced.
  5. Every attempt logged to `data/live_orders.json`.
- **Exit semantics: entry-only.** No bot-managed stop (orchestrator is out of
  scope) — exits rely on the broker's INTRADAY auto square-off or a manual close.
- Endpoints: `GET /live/status`, `POST /live/order` (403 unless enabled).
  Frontend Trade page exposes a Live mode (only when enabled) behind a red
  real-money confirmation modal.
- **NOT fired against the real API** — no token/IP in dev. Code-complete,
  fully mock-tested (`tests/engine/test_live_broker.py`), dry-run posture
  verified. **Review SEBI algo-trading rules before going live with capital.**
- Suite now **155 tests pass** (was 131).

### Phase 17 — Quant mode + stock discovery ✅ (2026-06-11)

- **Runtime `reco_mode` toggle** (`agent` / `quant`, Config page): recommendations
  flow in BOTH modes. `quant` is pure formula on daily history — volatility-adjusted
  6m/12-1m momentum (Nifty200-Momentum-30 methodology), 200-DMA trend, 52-week-high
  proximity, RSI(14) — news and AI fully off (`app/reco/quant.py`).
- **Stock discovery** (`app/reco/discovery.py`, `GET /discover`): full searchable NSE
  list ranked by the quant composite (one bulk yfinance download), top names decorated
  with yfinance analyst recommendation counts (InvestRight has no recos endpoint).
  Cached 1h. Surfaced on the Trade page when no ticker is selected (click-to-load).
- Fixed `fetcher._yf_download` for daily data (yfinance returns tz-naive daily
  indexes; localize instead of convert).
- Verified live: discovery ranked APOLLOHOSP/ADANIPORTS/NESTLEIND with real analyst
  counts; quant mode produced 9 priced, sized BUY/SELL recos with news off.
- Suite now **167 tests pass** (was 155).

### Phase 18 — Live-only mode + real broker portfolio ✅ (2026-06-11)

- **`trading_mode` runtime toggle** (`paper`/`live`, Config page): in `live`,
  paper `/trade` and recommendation-accepts return 403 server-side; the Trade
  page hides the paper ticket/positions and shows a LIVE badge — a clean
  real-money site. Default remains `paper`.
- **Broker page** (`/broker`, sidebar): real InvestRight account — funds &
  margins, demat holdings, day positions, order book, trade book. New client
  methods (`holdings/positions/funds/order_book/trade_book`) per the official
  docs; `GET /broker/portfolio` + `GET /broker/orders` with mapped errors
  (401 = run `ir_login.py`; 503 = IP whitelist).
- Runtime `max_investment` set to ₹2000 (user's live-trading cap).
- Suite now **172 tests pass** (was 167). Broker endpoints mock-tested; real
  calls need the daily token + whitelisted IP.

### Phase 19 — LIMIT orders, Delivery product, quant top-10, 5-tab UI ✅ (2026-06-11)

- **Real-order fix**: InvestRight rejected the first live order — API ("merchant")
  clients may only send LIMIT orders. `place_live_order` now sends a **marketable
  LIMIT** (LTP ± 0.25% in the order's favour, 0.05-tick aligned). First real order
  flow unblocked.
- **Intraday + Delivery**: live ticket gained a product choice — `INTRADAY`
  (broker auto square-off, 15:00 cutoff) or `DELIVERY` (CNC into demat, no cutoff).
- **Quant top-10 revamp**: quant mode now scans the FULL NSE list (bulk download,
  1h cache) and emits the best **5 DELIVERY + 5 INTRADAY** ideas with live price,
  horizon-scaled ATR stop, target, and risk-sized qty (`quant.scan_all`,
  `quant.intraday_score`, `engine._quant_recommendations`). Verified live: 10
  ideas, both horizons. Agent-mode ideas now carry `horizon: "INTRADAY"`.
- **UI simplified to 5 tabs**: Dashboard (ideas Pending/Decided + accept/reject,
  absorbed Agent Desk), Trade (absorbed Markets' AI research; Discover panel),
  **Portfolio** (new: paper book + REAL broker account, absorbed Broker page),
  News, Config (links to off-nav Backtests). Deleted Markets/AgentDesk/Broker
  pages; `/broker` redirects to `/portfolio`.
- Suite now **177 tests pass** (was 172).

### Phase 20 — First real trade + live-data hardening + page-role cleanup ✅ (2026-06-11)

- **First real order executed end-to-end** 🎉 — SELL 1 × GMR Airports @ ₹100.20
  (DELIVERY, status Traded). Auth, IP whitelist, security-id resolution, and the
  marketable-LIMIT format all verified against the real exchange.
- **Portfolio page crash fixed**: the live cumulative-positions API wraps rows in
  `{"net": [...]}` (docs show a bare list) — `InvestRightClient.positions()` now
  normalises both shapes; the Portfolio page guards every broker payload with
  `Array.isArray` so shape drift degrades to an empty panel, never a blank page.
  Trade-book executions now render under the Orders panel.
- **AI research unblocked for any ticker**: `POST /research/{symbol}` no longer
  404s outside the 10-stock universe; research agents resolve the proper company
  name from the NSE symbols list (`_display_name`) for better search queries.
- **Live-mode UX coherence**: in live trading mode, Dashboard idea cards swap the
  paper accept/reject buttons for a "Buy/Sell N on the Trade ticket →" hand-off
  (`/trade?symbol=X&qty=N` pre-fills the ticket); the paper book column and paper
  scoreboard hide on the Dashboard.
- **Page-role cleanup (Dashboard vs Trade overlap)**: Discover moved from Trade
  to the Dashboard and now shows the full WHY per stock (complete factor readout
  + analyst breakdown); rows link to the Trade ticket. Dashboard = all insight
  (ticker strip, Trade Ideas, Discover); Trade = pure execution (search, chart,
  AI research, order ticket); Portfolio = what you own.
- Suite now **180 tests pass** (was 177).

### Phase 21 — Recovery, multi-timeframe charts, instant research, uv ✅ (2026-06-11)

A maintenance + features batch. Five distinct pieces:

**21a — Recovered the lost `app/data/` package.** The `.gitignore` rule `data/`
was unanchored, so git silently ignored not just the runtime `data/` store but
the entire `app/data/` *source* package and `tests/data/` — 13 modules import
from it, so a fresh clone couldn't even import. Fixed the rule to `/data/`
(root-anchored) and reconstructed all 8 modules from their call sites + the
docs: `models.py` (`Candle`), `store.py` (Parquet + `last_close` cache),
`fetcher.py` (yfinance backfill + `ensure_history`), `feed.py`
(`merged_candles`/`replay_feed`), `yf_live.py` (`quote_one`/`poll_yf_quotes`),
`live.py` (price service, `is_market_open`, `resolve_security_ids`),
`collector.py` (`CandleBuilder`/`collect_live`), `symbols.py`
(`NSE_SYMBOLS`/`search_symbols`). Re-added the lost data tests
(`tests/data/`). **142 pre-existing tests stayed green on the rebuild.**

**21b — `scripts/bootstrap_data.py`.** One command repopulates the regenerable
data: ~55d of 5m candles + ~400d of daily candles for the universe, and seeds
`data/settings.json`. (Not covered, by design: `ir_token.json`, the paper
portfolio, the in-memory discovery scan.) Verified: 20 Parquet files written, a
full backtest then ran over them.

**21c — Multi-timeframe charts + smoothing (Trade page).** `GET /candles/{symbol}`
now takes `interval=5m|15m|1h|1d`: `5m` serves stored candles, `15m`/`1h` are
**resampled server-side** from them (`store.resample_candles` — proper OHLCV
agg, hourly buckets offset to the 09:15 IST session open), `1d` reads the daily
store via `quant.daily_history`; unsupported intervals 422. `CandleChart.tsx`
gained an SMA/EMA overlay (computed client-side) and `Trade.tsx` a chip toolbar
(interval + smoothing kind + period 9/21/50). Verified live across all four
intervals; the 1h buckets land on xx:15.

**21f — Intraday chart freshness (stale-graph fix).** Charts were freezing at the
last backfill: the candle store is only written by `bootstrap_data`/`fetch_history`
or the (rarely-running) InvestRight collector, while the live *quote* kept moving —
so a chart could show yesterday's last candle under today's live price.
`ensure_history` now **tops up** stale intraday candles from yfinance (short
`INTRADAY_REFRESH_DAYS=5` window, idempotent upsert, market-aware gate via
`_should_topup`, 45s per-symbol throttle); `daily_history` likewise refreshes
today's weekday-session bar (5-min throttle). Verified live on 2026-06-12 12:33
IST: M&M went from ending 06-11 15:25 → 06-12 12:30 across 5m/15m/1h, and the 1d
bar became today (close ₹2999, matching the live quote). +4 fetcher tests →
**175 tests pass**.

**21d — Instant, cached, pre-warmed research.** Research was on-click-only and
took 1–2 min every time. Now: an in-process **TTL cache** (`research_cache_minutes`,
default 30) keyed by symbol; a **background pre-warmer** (FastAPI lifespan task)
keeps the keyless headlines fresh for the universe + open paper positions during
market hours; research **splits into light** (keyless headlines, ~1s, auto-run
on ticker open) **and deep** (the billed OpenAI brief, button-only); per-symbol
single-flight locks stop a click and the warmer double-paying. New `GET
/research/{symbol}` (cached, instant; 404 on a miss) alongside the existing
`POST /research/{symbol}?deep=&refresh=`. Also fixed three real bugs surfaced
along the way: tickers with `&` (e.g. **M&M**) split the query string —
URL-encoded the Dashboard/Discover hand-off links *and* the Google-News query
(`quote_plus`); a TLS-intercepting corporate proxy broke every Python HTTPS call
(certifi rejects the self-signed root) — `app/__init__.py` injects `truststore`
to use the OS trust store; and that same gateway 403s Python clients by TLS
fingerprint — added a system-`curl` fallback in `research.py`. Settings:
`research_cache_minutes`, `research_prewarm`, `research_prewarm_deep`.

**21e — Migrated pip → uv.** Added the missing `[build-system]` (setuptools),
a PEP 735 `[dependency-groups].dev` (kept `optional-dependencies.dev` as a
pip-compat alias), pinned Python 3.14 via `.python-version`, generated
`uv.lock` (83 packages), and refreshed every version floor to the modern stack
it resolves to — **pandas 3.0, numpy 2.4, openai 2.41, fastapi 0.136, pytest
9.0, streamlit 1.58**. All docs now use `uv sync` / `uv run`.

- Suite now **175 tests pass** (the count dropped from 180 because the rebuilt
  `app/data` tests are a fresh, leaner set; 20 new data/research/fetcher tests
  added). Full suite green on the new library versions.

**21g — Live-order security-id resolution fixed (every stock "not found").**
Placing a live order failed with "<SYM> not found in the InvestRight security
master" for every ticker. Two root causes: (1) the reconstructed resolver
guessed the wrong symbol column — the real master uses `symbol_name`, not
`symbol`/`trading_symbol`, so the column wasn't found and resolution returned
`{}`; (2) a corporate SASE/secure-web-gateway 403-blocks Python httpx to
`developer.hdfcsec.com` (curl is allowed through). Verified the real schema
against the live 136k-row master and rewrote `resolve_from_master` (pure,
tolerant column matching) with two real-money-critical rules: it filters to
`instrument_segment=EQUITY` (a symbol like `M&M` has ~560 option/future rows —
without the filter a live order could hit a Mahindra option) and returns the
**alphanumeric** `security_id` for orders (`M&M→MAHMAHEQNR`,
`RELIANCE→RELINDEQNR`) vs the **numeric** `exch_security_id` for LTP (`for_ltp`).
`security_master()` now falls back to system `curl` when httpx is gateway-blocked
and raises a clear "blocked by proxy" error on a block page; `_request` flags
the same. Added `scripts/inspect_security_master.py` to dump the real schema.
Verified end-to-end through the curl fallback: `M&M→MAHMAHEQNR`,
`RELIANCE→RELINDEQNR`, `GMRAIRPORT→GMRAIRPORT` (the id that traded on 06-11).
+5 resolver tests → **180 tests pass**.

### Phase 22 — Autonomous intraday Agent ✅ (2026-06-12)

The "tireless orchestrator" from the Pending table, built as an opt-in **Agent**
that holds up to N intraday stocks (default 3) sized to a per-trade budget
(default ₹10k), both runtime-configurable on the Config page.

- **`app/engine/agent_trader.py`** — a FastAPI lifespan loop (`run_agent_loop`,
  30s ticks during market hours). Each `agent_tick()`: exits stop/target/15:20
  positions → kill-switch (halt + flatten if the day's realised loss ≥
  `max_daily_loss_pct` of total budget) → fills free slots from
  `generate_recommendations()` INTRADAY ideas, sized to
  `min(per_trade_budget, max_investment)`.
- **Every order routes through `place_live_order`**, so the Agent inherits the
  full guard stack: it does nothing until `LIVE_TRADING_ENABLED=true`, rehearses
  (dry-run) until `LIVE_TRADING_DRY_RUN=false`, respects the hard limit, and
  audits. Added an `is_exit` flag to `place_live_order` so exits/square-offs
  bypass the 15:00 *entry* cutoff. Master switch `agent_enabled` (default off).
- State persists to `data/agent/state.json`; `GET /agent` (marked-to-live,
  read-only) + `POST /agent/tick`. New runtime keys `agent_enabled`,
  `agent_max_positions`, `agent_per_trade_budget`.
- **Frontend**: new **Agent** page (6th nav tab) — posture banner
  (DISABLED/DRYRUN/LIVE), daily-loss kill-switch meter, open positions with live
  P&L, and an action log; `AgentPanel` on Config (toggle + max positions +
  budget). +6 agent tests → **186 tests pass**.
- Verified live: enabling the Agent and ticking during market hours generated
  intraday candidates and attempted real entries — all correctly **blocked by
  the SASE proxy** and logged as SKIP, so nothing executed. **The strategy
  backtests negative net of costs — evaluate in dry-run before arming real money.**

---

## Pending / Not Done

| Area | Status | Notes |
|---|---|---|
| **Autonomous Agent fired for real** | ⚠️ Built, never executed a real order | Phase 22 Agent is code-complete and guarded. Real fires need an unproxied network (SASE gateway currently blocks the broker) + `LIVE_TRADING_*` gates. SEBI review outstanding. |
| **Telegram push for recommendations/fills** | ❌ Not started | `app/notify.py` only does pre/post-market reports; recos are pull-only via the dashboard. |
| **Live orders fired for real** | ⚠️ Code-complete, never fired | Needs InvestRight daily login + whitelisted static IP, then `LIVE_TRADING_ENABLED=true` and `LIVE_TRADING_DRY_RUN=false`. SEBI review outstanding. |
| **Bot-managed live stops** | ❌ Out of scope | Live orders are entry-only; no live stop-loss leg. Tied to the orchestrator above. |
| **Candle engine driving live trades** | ❌ Not wired | `TradingEngine.on_candle()` runs backtest/paper only; the live path is the recommendation portal + manual trade, not the candle engine. |
| **OpenAI model name** | ⚠️ Check | `openai_model` defaults to `gpt-5.5`; confirm a valid model before enabling the AI agent. |
| **VWAP on live-collected candles** | ⚠️ Limitation | LTP-built candles have volume=0, so VWAP stays inert there (yfinance backfill has real volume). |

---

## Project Structure

```
trading-bot/
├── app/
│   ├── __init__.py           # truststore SSL shim (OS trust store, for TLS-proxy networks)
│   ├── config/
│   │   ├── enums.py          # Side, ExitReason, StrategyName, OrderStatus
│   │   ├── instruments.py    # 10 NSE tickers → sector + strategy regime
│   │   ├── runtime.py        # Dashboard-editable settings (investment hard limit)
│   │   └── settings.py       # All config via .env (pydantic-settings)
│   ├── data/
│   │   ├── collector.py      # CandleBuilder: LTP ticks → 5m OHLC
│   │   ├── feed.py           # replay_feed (paper) + merged_candles (backtest)
│   │   ├── fetcher.py        # yfinance async historical fetch
│   │   ├── live.py           # Live price service (yfinance/InvestRight) + DELAYED fallback
│   │   ├── yf_live.py        # yfinance public NSE quotes (real values, no login)
│   │   ├── symbols.py        # Searchable NSE ticker/name list (manual trade autocomplete)
│   │   ├── models.py         # Candle dataclass
│   │   └── store.py          # Parquet store, idempotent upserts, last_close cache
│   ├── engine/
│   │   ├── agent.py          # GPT-5.5 signal filter (APPROVE/SKIP/MODIFY)
│   │   ├── backtester.py     # Event-driven replay + metrics
│   │   ├── broker.py         # PaperBroker + Indian cost model
│   │   ├── core.py           # TradingEngine.on_candle() — shared by all modes
│   │   ├── investright.py    # HDFC InvestRight API client
│   │   ├── live_broker.py    # Guarded real-money order placement + audit log
│   │   ├── paper.py          # Paper session runner + state persistence
│   │   └── risk.py           # RiskManager: sizing, limits, kill switch
│   ├── news/
│   │   ├── engine.py         # RSS/GDELT monitor, sentiment, billionaires, categories
│   │   └── research.py       # Symbol research: TTL cache + pre-warmer, light/deep, curl fallback
│   ├── reco/
│   │   ├── engine.py         # Multi-signal recommendation engine (technical + news fusion)
│   │   ├── quant.py          # Pure-formula daily-factor scoring (quant reco_mode)
│   │   ├── discovery.py      # NSE-wide quant rank + yfinance analyst ratings
│   │   └── portfolio.py      # Paper portfolio for accepted recos + scoreboard
│   ├── strategies/
│   │   ├── base.py           # Strategy ABC, Signal, ema(), rsi(), atr()
│   │   └── intraday.py       # ORB, EMACross, VWAPReversion
│   ├── analytics/metrics.py  # Sharpe, drawdown, win rate, profit factor
│   ├── api/main.py           # FastAPI REST + /ws/live + live-price lifespan task
│   └── notify.py             # Telegram reports
├── frontend/                 # React 18 + Vite + TS dashboard (Command Center homepage)
├── dashboard/app.py          # Legacy Streamlit dashboard
├── scripts/
│   ├── bootstrap_data.py     # One-shot: backfill 5m + daily candles, seed settings
│   ├── collect_live.py       # Live candle collection (InvestRight LTP)
│   ├── fetch_history.py      # Backfill historical candles (yfinance)
│   ├── inspect_security_master.py  # Dump real security-master schema + look up tickers
│   ├── ir_login.py           # Interactive daily InvestRight login
│   ├── run_backtest.py       # Run full backtest + print metrics
│   ├── run_paper.py          # Paper trade a replayed day
│   └── scrape_ir_docs.py     # Scrape InvestRight docs portal (Playwright)
├── tests/                    # Mirrors app/ structure (incl. tests/data, tests/news), 186 tests
├── .claude/skills/
│   ├── investright-api/SKILL.md  # InvestRight API reference (Claude skill)
│   └── news-agents/SKILL.md      # News/web-search agent fleet reference
├── .env.example              # Template — copy to .env and fill in
├── .python-version           # Pins Python 3.14 for uv
├── .gitignore                # Excludes .env, /data/, reference/, .venv/ (note: /data/ is root-anchored)
├── pyproject.toml            # Deps + build-system + dependency-groups + pytest config
├── uv.lock                   # Locked dependency graph (committed)
└── README.md
```

---

## How to Run

Dependencies are managed with **uv** (`uv.lock` is committed; `.python-version`
pins 3.14). `uv run` auto-syncs the env, so no manual venv activation.

```bash
cd trading-bot
uv sync                          # creates .venv + installs deps + dev group

# 1. Backfill historical candles (5m + daily, one shot)
uv run python scripts/bootstrap_data.py

# 2. Backtest all strategies
uv run python scripts/run_backtest.py

# 3. Paper trade a replay (60x speed)
uv run python scripts/run_paper.py --speed 60

# 4. Dashboard (two terminals)
uv run uvicorn app.api.main:app --port 8000
cd frontend; npm install; npm run dev   # React dashboard → http://localhost:5173
# (legacy Streamlit still works: uv run streamlit run dashboard/app.py)
```

**InvestRight live data** (once per day before market open):
```bash
uv run python scripts/ir_login.py        # enter password + OTP → saves token
uv run python scripts/collect_live.py    # polls LTP until 15:30, builds 5m candles
```

---

## .env Keys Needed

| Key | Purpose | Required |
|---|---|---|
| `INVESTRIGHT_API_KEY` | InvestRight broker auth | For live data + orders |
| `INVESTRIGHT_API_SECRET` | InvestRight broker auth | For live data + orders |
| `INVESTRIGHT_REDIRECT_URL` | Must match portal app registration | For live data + orders |
| `OPENAI_API_KEY` | GPT-5.5 signal filter | Optional (bot runs without it) |
| `TELEGRAM_BOT_TOKEN` | Daily reports | Optional |
| `TELEGRAM_CHAT_ID` | Daily reports | Optional |

---

## What's Next

> Live order placement is now code-complete (Phase 16) but has never been fired
> for real. Validate with paper trading first; see the Pending table above.

- [x] Real market values without a broker login (Phase 14 — yfinance)
- [x] Search any NSE ticker + manual paper buy/sell (Phase 15)
- [x] Wire `InvestRightClient.place_order()` into a guarded live broker (Phase 16)
- [x] Quant (formula-only) recommendation mode + NSE-wide stock discovery (Phase 17)
- [x] Live-only trading mode toggle + real broker portfolio page (Phase 18)
- [x] Fire a real order — DONE 2026-06-11: SELL 1 × GMR Airports @ ₹100.20
      (DELIVERY, Traded). Daily ritual remains: `python scripts/ir_login.py`
      each morning; update the portal IP whitelist when the home IP rotates
- [ ] **Review SEBI algo-trading regulations before going live with real capital**
- [ ] Autonomous orchestrator (tireless agent): pre-market backfill → 09:15 start
      → regenerate recos on events → 15:20 square-off (skipped in current scope)
- [ ] Telegram push for recommendations and order fills/rejections
- [ ] Order reconciliation: cross-check positions vs the broker order book

---

## Known Limitations

| Issue | Impact |
|---|---|
| InvestRight has no historical data API | yfinance used for backfill; live candles have `volume=0` (VWAP strategy stays inert on collected data) |
| InvestRight requires a static IP | Home connections rotate; must update portal app when IP changes |
| InvestRight session expires daily | Must run `scripts/ir_login.py` each morning before market open |
| AI agent adds ~2–5s latency per signal | Fallback to APPROVE on timeout — never blocks a trade |
| GPT-5.5 API cost | ~150 tokens/decision; disabled for backtest; cost depends on signal frequency |
| yfinance 5m data limit | ~55 days lookback maximum |

---

## Repo

- **GitHub**: https://github.com/tsathya98/nse-trading-bot (private)
- **Local**: `C:\Users\you\Documents\Projects\trading-bot`
