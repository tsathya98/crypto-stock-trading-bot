# Crypto + Stock Trading Bot — 24/7 Crypto Agent (CoinDCX, MCP) + NSE Stock Engine

This repo has **two surfaces**:

1. **Crypto MCP agent (primary, 24/7)** — a local [MCP](https://modelcontextprotocol.io)
   server (`mcp_server.py`) that gives Claude **eyes + hands** on CoinDCX: read
   markets, get a fused EMA/RSI signal, and place guarded spot orders. Crypto
   needs **no static IP** (the SEBI rule applies to stocks only) and trades
   24/7, so this is the path that actually runs unattended on your machine.
2. **NSE stock engine (forked from `nse-trading-bot`)** — the original intraday
   recommendation/paper/backtest stack, reused here for its proven indicators
   and signal logic. See the sections below; everything still works.

## Crypto MCP agent — quickstart

```bash
uv sync                                   # installs deps incl. the MCP SDK
cp .env.example .env                      # add COINDCX_API_KEY / COINDCX_API_SECRET
# keep CRYPTO_DRY_RUN=true for the first session (orders are simulated)
uv run python mcp_server.py               # smoke-run the server (Ctrl-C to stop)
```

`.mcp.json` registers the server with Claude Code automatically. Then in Claude:
*"analyze BTCINR, and if it's a BUY with confidence > 0.6, place a 300 INR
order."* Claude calls `analyze` → `place_order` (dry-run simulates the fill).

**Safety, by default:**
- `CRYPTO_DRY_RUN=true` — orders are simulated, the live endpoint is never hit
  until you flip it off after a clean rehearsal.
- `CRYPTO_MAX_ORDER_VALUE` — hard per-order value cap (rejected above it).
- Create the CoinDCX key **withdrawal-OFF**; the trading API has no withdrawal
  endpoint, so a leaked key can trade but can never move funds off the exchange.
- Every order attempt (dry or live) is appended to `data/crypto/orders.json`.

---

## NSE stock engine (forked baseline)

An intraday trading assistant for Indian (NSE) stocks. It pulls **free** Indian
market news, fuses it with a technical read to produce **buy/sell
recommendations with risk-sized quantities**, lets you **search any NSE ticker
and paper-trade it with real live prices**, and tracks a paper portfolio with a
scoreboard. The same strategy code also runs in backtest and paper-replay modes.
Real-money order placement via HDFC InvestRight is wired but **off by default**
and gated behind multiple safeguards.

> ⚠️ **Educational/research tool. Paper trading by default.** Backtest results do
> not guarantee future performance. Live order placement is disabled out of the
> box; review SEBI algo-trading rules before enabling it with real capital.

## What it does

- **Live prices, no broker login** — yfinance public quotes refresh NSE prices
  every ~20s (~15s fresh during market hours). Falls back to the last stored
  candle close (tagged DELAYED) when the market is closed.
- **News → recommendations (two selectable modes)** — **Agent** mode fuses
  keyless Indian news sentiment with a technical score (ORB/EMA/VWAP replay +
  EMA trend + RSI + VWAP distance); **Quant** mode is pure formula on daily
  history (volatility-adjusted 6m/12-1m momentum à la Nifty200 Momentum 30,
  200-DMA trend, 52-week-high proximity, RSI) with news/AI fully off. Both
  produce ranked BUY/SELL ideas with an ATR stop, R:R ≥ 1.5 target, and a
  risk-sized quantity. Toggle on the Config page.
- **Stock discovery** — the full searchable NSE list ranked by the proven quant
  factors, with the full per-stock reasoning and yfinance analyst buy/hold/sell
  counts; surfaced on the Dashboard (`GET /discover`), click-through to Trade.
- **Search & trade any ticker** — type a ticker (or company name), see the live
  quote and a **multi-timeframe chart** (5m / 15m / 1h / 1D, with an optional
  SMA/EMA smoothing overlay), and place a **paper** buy/sell. Candles backfill
  on demand for symbols outside the core universe.
- **Instant research** — opening a ticker auto-loads its research from a cache
  (a background pre-warmer keeps the universe + open positions fresh during
  market hours), so there's no 1–2 min wait. Keyless Google-News headlines load
  in ~1s; the billed OpenAI cited brief is one button away and cached after.
- **Paper portfolio + scoreboard** — accepted ideas and manual trades open
  simulated positions priced at the live market, marked-to-market, auto-exited
  on stop/target/15:20 square-off, with win-rate / avg-R / P&L stats.
- **Guarded live orders** (optional) — `InvestRightClient.place_order()` behind
  a live broker that is disabled by default, dry-run by default, requires
  per-order confirmation, enforces the investment hard limit, and audits every
  attempt. A **Trading Mode** toggle (Config page) switches the whole site to
  clean live-only: paper tickets and reco-accepts are rejected server-side.
- **Real broker portfolio** — the Portfolio page shows your actual InvestRight
  account: funds & margins, demat holdings, day positions, order book, and
  trade book (needs the daily broker login).
- **Real Indian cost model** — brokerage, STT, exchange, SEBI, stamp, GST, and
  slippage on every round-trip, so strategies are judged net of costs.
- **Risk as code** — 1% constant-rupee sizing, max 5 positions / 2 per sector,
  no late entries, 3% daily-loss kill switch — all enforced in `risk.py`.

## Quick start

Dependencies are managed with [**uv**](https://docs.astral.sh/uv/). Install it
once (`brew install uv` or `curl -LsSf https://astral.sh/uv/install.sh | sh`),
then:

```bash
cd trading-bot
uv sync                            # creates .venv + installs from uv.lock (incl. dev)

# Backend (terminal 1)
uv run uvicorn app.api.main:app --port 8000

# Frontend (terminal 2)
cd frontend && npm install && npm run dev   # → http://localhost:5173
```

`uv run <cmd>` auto-syncs the environment, so you never have to activate the
venv manually. The React dashboard talks to the API via a dev proxy
(`/api` → `:8000`), so just open http://localhost:5173. Live prices work
immediately — no broker account or keys needed (yfinance is the default source).

Optional backtest / paper-replay tooling:

```bash
uv run python scripts/bootstrap_data.py   # one-shot: backfill 5m + daily candles
uv run python scripts/run_backtest.py     # backtest all strategies over stored data
uv run python scripts/run_paper.py --speed 60   # replay the latest stored day at 60x
```

## Dashboard pages

Five tabs, one job each:

| Page | What it shows |
|---|---|
| **Dashboard** | All insight: live LTP ticker, Trade Ideas (accept / modify-qty / reject, or hand-off to the Trade ticket in live mode), Discover — the NSE-wide factor ranking with full per-stock reasoning, paper scoreboard |
| **Trade** | Pure execution: search any NSE ticker → live quote + multi-timeframe chart (5m/15m/1h/1D + SMA/EMA overlay) + auto-loaded research → paper/live order ticket (live: Intraday or Delivery) |
| **Portfolio** | What you own: paper book (simulated) + your REAL InvestRight account — funds & margins, demat holdings, day positions, orders & executions |
| **News** | Indian market news, sentiment, categories, billionaire watch |
| **Config** | Investment hard limit, trading mode (paper/live), recommendation mode (agent/quant), risk parameters, instrument universe; links to saved Backtests |

## What's inside

| Piece | Where | Notes |
|---|---|---|
| Live prices | `app/data/live.py`, `yf_live.py` | yfinance (default) or InvestRight LTP; read-only |
| News & research | `app/news/` | RSS + Google News + GDELT (keyless); OpenAI web-search optional; per-symbol research is TTL-cached + pre-warmed |
| Recommendations | `app/reco/engine.py` | Technical + news fusion (agent) or pure quant formula, risk-sized, hard-limit capped |
| Quant scoring | `app/reco/quant.py` | Vol-adjusted momentum + 200-DMA + 52w-high + RSI on daily history |
| Stock discovery | `app/reco/discovery.py` | NSE-wide quant rank + yfinance analyst ratings |
| Paper portfolio | `app/reco/portfolio.py` | Accepted recos + manual trades, marked-to-market, scoreboard |
| Ticker search | `app/data/symbols.py` | NSE ticker/name autocomplete; any yfinance ticker tradable |
| Strategies | `app/strategies/intraday.py` | ORB, EMA 9/21 crossover, VWAP mean-reversion |
| Risk (code) | `app/engine/risk.py` | Constant-risk sizing, sector cap, kill switch, square-off |
| Engine | `app/engine/core.py` | One `on_candle()` loop shared by backtest + paper |
| Costs | `app/engine/broker.py` | Indian intraday charge stack + slippage |
| Live broker | `app/engine/live_broker.py` | Guarded, audited real-money orders (off by default) |
| Broker client | `app/engine/investright.py` | InvestRight auth, LTP, security master, orders, holdings/positions/funds/order book |
| API | `app/api/main.py` | REST + WebSocket; see endpoint list in CLAUDE.md |
| Frontend | `frontend/` | React 18 + Vite + TS + Tailwind + TanStack Query |
| Packaging | `pyproject.toml`, `uv.lock` | uv-managed (`uv sync` / `uv run`); Python pinned by `.python-version` |

## InvestRight broker integration (optional)

yfinance covers live prices for free. InvestRight adds broker quotes, your real
account (Broker page), and real orders. One-time: register an API app at
developer.hdfcsec.com (key/secret/redirect URL) and **whitelist your static IP**.
Sessions expire daily:

```bash
uv run python scripts/ir_login.py        # daily: password + OTP → caches a token
uv run python scripts/collect_live.py    # optional: build 5m candles from LTP polling
```

Set `PRICE_SOURCE=investright` in `.env` to use broker quotes instead of yfinance.
With a valid token the **Portfolio** page shows holdings/funds/positions/orders live.

## Live (real-money) orders — disabled by default

Order placement is code-complete but **never enabled out of the box**:

1. `LIVE_TRADING_ENABLED=false` — no live order is possible until you set this true.
2. `LIVE_TRADING_DRY_RUN=true` — even when enabled, orders are rehearsed (all
   guardrails + security-id/token resolution run) but not sent until you set this false.
3. Every order requires explicit per-request confirmation, fits the investment
   hard limit, respects market hours and the 15:00 entry cutoff, and is logged to
   `data/live_orders.json`.

Go-live checklist: register the API app + IP whitelist → `ir_login.py` →
Portfolio page shows your account (pre-flight check) → Config → Trading Mode →
**Live** (this also strips all paper trading from the site) → dry-run an order →
flip `LIVE_TRADING_DRY_RUN=false`. Orders are sent as **marketable LIMIT**
(InvestRight rejects API market orders) for **Intraday** (broker auto square-off)
or **Delivery** (lands in your demat), and are **entry-only** — exits are the
broker's square-off or a manual opposite-side order.
**Review SEBI algo-trading regulations before going live with real capital.**

## Configuration

Copy `.env.example` to `.env`. Everything has a sensible default; useful keys:

| Key | Purpose | Default |
|---|---|---|
| `PRICE_SOURCE` | `yfinance` or `investright` | `yfinance` |
| `CAPITAL`, `RISK_PER_TRADE_PCT`, `MAX_DAILY_LOSS_PCT` | Capital & risk | 100000 / 1% / 3% |
| `INVESTRIGHT_API_KEY` / `_SECRET` / `_REDIRECT_URL` | Broker (live data/orders) | — |
| `OPENAI_API_KEY` | AI agent + web-search research | empty (optional) |
| `TELEGRAM_BOT_TOKEN` / `_CHAT_ID` | Daily reports | empty (optional) |
| `LIVE_TRADING_ENABLED` / `LIVE_TRADING_DRY_RUN` | Real-money gate | false / true |

Runtime settings (editable on the Config page, persisted in `data/settings.json`):
the **investment hard limit** (default ₹100, applies to paper AND live orders),
**trading mode** (`paper`/`live`), and **recommendation mode** (`agent`/`quant`).

## Tests

```bash
uv run pytest                 # 180 tests
uv run pytest --cov=app       # with coverage
```

InvestRight and OpenAI are fully mocked — tests never hit a real API.

## Project status

See **PROGRESS.md** for the full phase log and the **Pending / Not Done** table
(autonomous orchestrator, Telegram push for recos, and firing live orders for
real are the main outstanding items). See **CLAUDE.md** for architecture and the
full endpoint list.
