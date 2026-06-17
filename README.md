# Crypto Trading Agent — CoinDCX × Claude (MCP) + an inherited NSE stock engine

A **24/7 crypto trading agent** you run on your own machine. A local
[MCP](https://modelcontextprotocol.io) server gives Claude **eyes + hands** on
[CoinDCX](https://coindcx.com): it reads the live market, computes a deterministic
EMA/RSI signal, and places **guarded** spot orders. Your keys stay in `.env` and
never leave your computer; Anthropic gets the LLM call, CoinDCX gets the order,
nothing else gets anything.

Crypto needs **no static IP** (the SEBI static-IP rule applies to stocks only) and
trades round the clock — so this is the path that actually runs unattended.

This repo is a fork of an NSE intraday stock bot. That **stock engine still works**
and is documented further down, but the crypto agent is the primary app and reuses
the stock engine's proven indicators and paper-book patterns.

> ⚠️ **Educational/research tool. Dry-run by default — orders are simulated until
> you explicitly flip the switch.** A trading strategy you haven't validated will
> lose money faster on autopilot, not slower. Prove the signal on paper first.

> 📍 **Roadmap & next steps:** see [`PROGRESS.md`](PROGRESS.md) for the prioritized
> feature plan (paper-trading harness → position/PnL tracking → trailing stops → 24/7
> loop), and [`docs/research/2026-06-17-feature-research.md`](docs/research/2026-06-17-feature-research.md)
> for the deep-research report (what to borrow from Freqtrade / `svamja/coindcx-python`,
> CoinDCX spot constraints, and the honest verdict on the "$3,800/week MCP" article).

---

## How it works

```
                ┌─────────────── your machine ───────────────┐
   you  ───►   Claude Code  ◄──MCP(stdio)──►  mcp_server.py   │
 (plain                          │                            │
  english)                       ▼                            │
                         app/engine/coindcx.py                │
                                 │  HTTPS (keys from .env)     │
                └────────────────┼────────────────────────────┘
                                 ▼
                            CoinDCX API
                  (market data · balances · orders)
```

Claude reasons over the market read **and** your account in a single conversation:
it sees the EMA/RSI signal, your balances, and your open orders together, then acts
within the guardrails you set. The signal itself is computed in code (deterministic,
testable), not eyeballed off a chart — so you can trust and backtest it.

## Quick start

Dependencies use [**uv**](https://docs.astral.sh/uv/). Install it once, then:

```bash
cd crypto-stock-trading-bot
uv sync                                  # creates .venv, installs deps incl. the MCP SDK

cp .env.example .env                     # then paste your CoinDCX key + secret
# keep CRYPTO_DRY_RUN=true for the first session — orders are simulated

uv run python mcp_server.py              # smoke-run the server (Ctrl-C to stop)
```

`.mcp.json` registers the server with Claude Code automatically. Open Claude Code in
this folder and just talk to it:

> *"Analyze BTCINR and ETHINR. If either is a BUY with confidence above 0.6,
> dry-run a ₹300 order. Show me my balances first."*

Claude calls `get_balance` → `analyze` → `place_order` (simulated in dry-run, logged
to `data/crypto/orders.json`).

### Get a CoinDCX API key

coindcx.com → **API Dashboard** → create a key. Permissions: **Place Limit/Market
Orders + Funds Balance + Account Details** (there is no withdrawal permission — good).
Leave **Bind IP** off (dynamic home IP). Copy the **secret immediately** — it's shown
once. Paste both into `.env`.

## The MCP tools (what Claude can call)

| Tool | Auth | What it does |
|---|---|---|
| `get_markets(quote)` | public | List active spot markets for a quote currency (INR/USDT) |
| `get_ticker(market)` | public | Last price, bid/ask, 24h change for one market |
| `analyze(market, interval)` | public | Fused EMA9/21 + RSI(14) signal: side, confidence, stop, target |
| `get_balance()` | signed | Your non-zero balances |
| `place_order(market, side, quantity, ...)` | signed | **Guarded** spot order (dry-run + value cap + audit log) |
| `get_open_orders(market)` | signed | Your active (un-filled) orders |
| `cancel_order(order_id)` | signed | Cancel one open order |
| `trade_log()` | local | Every order attempt recorded (dry or live) |

## The signal logic (`mcp_server._analyze`)

Per market, on the chosen interval, from raw CoinDCX candles:

- **Trend** — EMA9 vs EMA21 (reuses `app/strategies/base.ema`).
- **Momentum** — RSI(14) (reuses `app/strategies/base.rsi`).
- **Decision** — `BUY` when trend is up **and** RSI ≥ 55; `SELL` when trend is down
  **and** RSI ≤ 45; otherwise **`FLAT`** (trend and momentum disagree → no trade).
- **Confidence** — scales with how strongly trend and momentum agree.
- **Stop / target** — sized from recent candle-range volatility, target at ~1.5× the
  stop distance (R:R ≈ 1.5).

It's deliberately conservative: when the read is mixed it returns `FLAT` rather than
forcing a coin-flip entry. Because it's pure code, the same candles always produce the
same signal — so it's unit-tested and can be backtested.

## Safety model (defense in depth)

1. **Dry-run by default** (`CRYPTO_DRY_RUN=true`) — `place_order` simulates the fill and
   **never calls the live endpoint**. Flip to `false` only after a clean rehearsal.
2. **Per-order value cap** (`CRYPTO_MAX_ORDER_VALUE`, quote ccy) — orders above it are
   rejected before any live call.
3. **Withdrawals impossible** — the CoinDCX trading API has no withdrawal endpoint, so a
   leaked key can trade but can never move funds off the exchange. (Create the key
   withdrawal-off anyway.)
4. **Full audit log** — every attempt (dry or live) is appended to
   `data/crypto/orders.json` with the reasoning/price.

**Going live** (after the signal proves itself on paper): set `CRYPTO_DRY_RUN=false`,
then place **one tiny real order** (e.g. ₹50, well under the cap) as a deliberate live
smoke test before letting Claude loop. CoinDCX has no testnet, so this is your real-API
rehearsal.

## What's inside (crypto)

| Piece | Where | Notes |
|---|---|---|
| CoinDCX client | `app/engine/coindcx.py` | HMAC-SHA256 signed private calls + public market data |
| MCP server | `mcp_server.py` | The tools above; FastMCP over stdio |
| Signal | `mcp_server._analyze` + `app/strategies/base.py` | EMA/RSI fusion, reuses the stock bot's indicators |
| Settings | `app/config/settings.py` | `coindcx_*`, `crypto_dry_run`, `crypto_max_order_value`, `crypto_quote` |
| MCP registration | `.mcp.json` | Auto-connects the server to Claude Code |
| API reference | `.claude/skills/coindcx-api/SKILL.md` | Auth, endpoints, signing, gotchas |
| Audit log | `data/crypto/orders.json` | Every order attempt |
| Tests | `tests/engine/test_coindcx.py`, `tests/test_mcp_server.py` | Signing, parsing, analyzer, order guards |

## Configuration

Copy `.env.example` to `.env`:

| Key | Purpose | Default |
|---|---|---|
| `COINDCX_API_KEY` / `COINDCX_API_SECRET` | CoinDCX trade-enabled key | — |
| `CRYPTO_DRY_RUN` | Simulate orders (safety gate) | `true` |
| `CRYPTO_MAX_ORDER_VALUE` | Per-order value cap (quote ccy) | `500` |
| `CRYPTO_QUOTE` | Default quote currency | `INR` |

## Tests

```bash
uv run pytest                 # full suite (crypto + inherited stock engine)
uv run pytest tests/engine/test_coindcx.py tests/test_mcp_server.py   # crypto only
uv run pytest --cov=app       # with coverage
```

CoinDCX (and InvestRight/OpenAI) are fully mocked — tests never hit a real API.

---

## Inherited: NSE stock engine (still functional)

The original intraday stock bot this repo was forked from. It pulls **free** Indian
market news, fuses it with a technical read to produce **buy/sell recommendations**,
lets you **paper-trade any NSE ticker with real live prices**, and runs the same
strategy code in backtest and paper-replay. Real-money orders via HDFC InvestRight are
wired but **off by default** behind multiple safeguards — and need the SEBI static IP
that pushed this project toward crypto in the first place.

It's kept because the crypto agent **reuses its building blocks**: the indicator
helpers (`app/strategies/base.py`), the paper-book/scoreboard pattern
(`app/reco/portfolio.py`), and the cost/risk discipline.

Run the stock dashboard (optional):

```bash
uv run uvicorn app.api.main:app --port 8000     # backend
cd frontend && npm install && npm run dev        # → http://localhost:5173
uv run python scripts/bootstrap_data.py          # backfill candles for backtest/paper
uv run python scripts/run_backtest.py            # backtest strategies over stored data
```

| Piece | Where |
|---|---|
| Recommendations (news + technical fusion / quant) | `app/reco/engine.py`, `app/reco/quant.py` |
| Paper portfolio + scoreboard | `app/reco/portfolio.py` |
| Strategies (ORB / EMA cross / VWAP reversion) | `app/strategies/intraday.py` |
| Risk as code (sizing, sector cap, kill switch) | `app/engine/risk.py` |
| Indian cost model | `app/engine/broker.py` |
| Guarded live orders (InvestRight) | `app/engine/live_broker.py`, `app/engine/investright.py` |
| REST + WebSocket API | `app/api/main.py` |
| React dashboard | `frontend/` |

Full architecture and the endpoint list are in **CLAUDE.md**; the InvestRight API
reference is in `.claude/skills/investright-api/SKILL.md`.
