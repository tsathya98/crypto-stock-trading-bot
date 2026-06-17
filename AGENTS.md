# AGENTS.md

This file provides guidance to Codex (and other coding agents) when working with code in this repository.

## What this project is

A **24/7 crypto trading agent** for [CoinDCX](https://coindcx.com) spot (INR), driven by a
local **MCP server + an LLM** (the "eyes + brain + hands" pattern). It began as a fork of an
NSE intraday stock bot; the inherited stock engine was **removed on 2026-06-17** and the repo
is now crypto-only (only the `ema`/`rsi` math survived, inlined into `crypto_signal.py`).

Why crypto: it needs **no static IP** (SEBI's static-IP mandate applies to Indian stock
APIs only) and trades 24/7, so it can run unattended on an always-on machine.

**Two interchangeable brains** drive the same guarded order path + paper book: the
**deterministic loop** (`crypto_loop.py`, pure code) and the **Claude-Code brain**
(`scripts/run_claude_agent.py` + `agent/PLAYBOOK.md`). Run one at a time; both are dry-run-safe.

## Roadmap & research (read before adding features)

The prioritized build plan is in **`PROGRESS.md`** (crypto-only now). The evidence behind it
— what to borrow from Freqtrade /
`svamja/coindcx-python`, CoinDCX spot constraints (market+limit only, no native OCO →
emulate stops locally), the 24/7 no-backend loop pattern with cost rails, and the verdict
on the reference "$3,800/week MCP" article — is in
**`docs/research/2026-06-17-feature-research.md`**. Done: position/PnL tracking
(`app/engine/crypto_book.py` → `data/crypto/positions.json`, `data/crypto/equity.json`).
Also done: the autonomous deterministic 24/7 loop (`crypto_loop.py`) with trailing-stop +
kill-switch (paper-safe). Next up: the paper-trade/backtest harness (replay stored candles
through `analyze_candles` into the book to prove the signal before going live).

## Commands

Dependencies are managed with **uv** (`uv.lock` is the source of truth; `.python-version`
pins 3.14 — use 3.14 *stable*, not the 3.14.0b3 beta which breaks pydantic). `uv run <cmd>`
syncs the env first, so never activate a venv manually.

```bash
# Install / sync (creates .venv, installs deps + dev group from uv.lock)
uv sync

uv run python mcp_server.py                 # run the CoinDCX MCP server (agent connects over stdio)
#   .mcp.json auto-registers it with MCP-aware clients in this folder.

# Run the agent 24/7 — pick ONE brain (both paper-safe via CRYPTO_DRY_RUN):
uv run python scripts/run_crypto_agent.py   # deterministic loop (pure EMA/RSI, ~₹0 cost)
uv run python scripts/run_claude_agent.py   # Claude-Code brain (Opus 4.8 + WebSearch over the MCP)

uv run python scripts/run_dashboard.py      # local dashboard → http://127.0.0.1:8787 (--narrate for LLM summary)
uv run python scripts/run_crypto_backtest.py # backtest the signal on real history vs buy-and-hold (net of fees)
uv run python scripts/run_walkforward.py --top 10 --mode trend      # honest out-of-sample edge test (edge-hunt)
uv run python scripts/run_rotation.py --top 10                      # cross-sectional rotation walk-forward (edge-hunt)

# Tests
uv run pytest                                            # full suite (crypto-only)
uv run pytest tests/engine/test_crypto_loop.py           # one module
uv run pytest --cov=app --cov-report=term-missing        # with coverage

# Dependency management
uv add <pkg>          # runtime dep (updates lock)
uv lock --upgrade     # bump everything to latest compatible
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
Full endpoint/signing reference: `.agents/skills/coindcx-api/SKILL.md`.

### MCP server (`mcp_server.py`, FastMCP over stdio)
The tools the agent calls: `get_markets`, `get_ticker`, `analyze`, `get_balance`,
`place_order`, `get_open_orders`, `cancel_order`, `get_positions`, `trade_log`. Run with
`uv run python mcp_server.py`; `.mcp.json` registers it with MCP-aware clients. The tools are
thin wrappers over the shared core (signal / trader / book).
- `crypto_trader.pair_for(client, market)` maps a **market symbol** (`BTCINR`, used by
  orders/ticker) to the **public candles pair code** (`I-BTC_INR`) via a cached
  `markets_details` lookup. **These are different namespaces** — the #1 candles bug is
  passing the market symbol where the pair code is needed.

### Brain A — deterministic loop (`crypto_loop.py`, `scripts/run_crypto_agent.py`)
The "tireless brain" with **no LLM in the hot path**, so it runs forever for ~₹0. `crypto_strategy`
picks the tick. **`"hold"` (default)** — buy-and-hold / DCA: every `crypto_dca_every_hours`, spread
`crypto_dca_amount` over the top `crypto_dca_basket_n` most-liquid **non-pegged** large-caps and hold;
**no stop-loss, no kill switch** (the edge hunt proved holding beats every active strategy net of fees).
**`"signal"`** — the active loop: **ATR trailing-stop exit** → **max-drawdown kill switch** (halt +
flatten) → enter **BUY** signals within slot/cash/cap limits (spot long-only, never shorts). Every order
routes through `execute_order`, so both are **paper-safe until `crypto_dry_run` is off**. State in
`data/crypto/agent.json`; `run_loop` sleeps `crypto_loop_interval` and survives a failed tick.

### Brain B — Claude-Code loop (`scripts/run_claude_agent.py`, `agent/PLAYBOOK.md`)
The LLM alternative (the "$3,800/week" article pattern for CoinDCX). The runner invokes `claude`
headless (`-p --permission-mode auto --model opus`) on an interval; each cycle Claude reads
`agent/PLAYBOOK.md` (standing orders) + `agent/JOURNAL.md` (its memory), uses the **MCP tools** +
**WebSearch** to manage positions and place **dry-run** orders, then appends a cycle entry to the
journal (its memory + the human-readable feed). Same `execute_order` guards; refuses to start live
without `--i-understand-live`. **Run only one brain at a time** (shared paper book).

**Auto mode, not `--dangerously-skip-permissions`:** an LLM classifier vets each action, so
real-money transactions, push-to-main, secret edits, and unsafe-agent spawns stay blocked even
unattended. The runner pre-allows only the project's dry-run-guarded tools (`ALLOWED_TOOLS`:
`mcp__coindcx`, `WebSearch`/`WebFetch`, `Read`/`Edit`/`Write`); the classifier governs the rest.
Inspect rules via `claude auto-mode config`. A real (non-dry-run) order is soft-denied by the
classifier unless `place_order` is explicitly pre-allowed — revisit before going live.

### Signal logic (`crypto_signal.analyze_candles`) — deterministic, regime-filtered EMA/RSI
Pure function over candle dicts (oldest first); needs ≥ 50 candles. `ema`/`rsi`/`atr` live in
this module. **Three gates to go long** (the regime gate is the C3 fix that beat buy-and-hold):
price > **EMA50** (regime), **EMA9 > EMA21** (trend), **RSI(14) ≥ 55** (momentum). `BUY` when all
hold; `SELL` (informational — spot is long-only) when trend down and RSI ≤ 45; else **`FLAT`**.
`stop`/`target` are **ATR(14)-based** (1.5·ATR / 2.25·ATR, R:R ≈ 1.5). Backtested to beat
buy-and-hold on BTC/ETH/SOL with lower drawdown; still net-negative in a pure-downtrend window.
Widening the "eyes" (MACD, volume, ATR trailing stop) means extending `analyze_candles`.
The signal is parameterised (`SIGNAL_DEFAULTS`, incl. `mode="trend"|"reversion"`, MACD/volume toggles).

### Edge hunt — finding (or ruling out) a real strategy
Follow the **`edge-hunt` skill** (`.claude/skills/edge-hunt/SKILL.md`); the ledger of what's been
tested is **`docs/research/edge-hunt-ledger.md`** (read first). Discipline against false winners:
change the *input* not the formula; pre-register the bar (beat buy-and-hold AND net-positive,
out-of-sample, ≥10 coins, net of fees); **walk-forward is the only truth-gate** (in-sample is
meaningless — rotation hit +1375% train / −27% test); paper-only until a PASS; fixed list then stop.
Tools: `crypto_walkforward` + `scripts/run_walkforward.py --mode {trend,reversion,slowtrend,volregime}`,
and `crypto_xsectional` + `scripts/run_rotation.py` (cross-sectional rotation). **The fixed queue is
exhausted — all six testable families FAIL out-of-sample** (momentum, momentum+MACD/volume,
mean-reversion, rotation, low-turnover slowtrend, volatility-regime gating); funding-rate and
alternative-data are data-blocked (no free backtestable history). **Conclusion: no deployable edge at
this scale — stay on paper.** The dashboard's **Strategy Lab** tab (`/strategies`, from
`docs/research/edge-results.json`) shows the ledger; the cited literature review is in `docs/research/`.

### Order safety model (`crypto_trader.execute_order`) — defense in depth
The one guarded order path, shared by the MCP `place_order` tool and both brains. Defence in
depth:
1. `settings.crypto_dry_run=True` by default → the fill is **simulated**, the live
   endpoint is never called. Flip to False only after a clean rehearsal.
2. `quantity × ref_price` must be ≤ `settings.crypto_max_order_value` (quote ccy) or it
   raises — checked before any live call. `ref_price` is the live ticker when not given.
   `is_exit=True` skips the cap + exchange minimums so a held position can always be flattened.
3. Every attempt (dry or live) is appended to `data/crypto/orders.json` **and** applied to the
   paper book (`crypto_book.record_fill`).
4. The key itself is withdrawal-off (no withdrawal endpoint exists), so funds are safe
   even if it leaks.
Going live: set `crypto_dry_run=False`, then place one tiny real order as a live smoke
test (CoinDCX has no testnet) before letting the agent loop.

### Paper position & PnL book (`app/engine/crypto_book.py`)
A **long-only spot** paper book (you can only `sell` what you `buy` — no shorting):
quote-ccy cash, open positions with a weighted-average entry, and a realised-PnL ledger.
Every `place_order` fill calls `record_fill()` (spend/free cash, recompute avg entry,
realise PnL net of `crypto_fee_pct` both legs, close/shrink the position); `mark(prices)`
values the book, computes equity, and appends an equity snapshot. **`positions.json`** (the
book) + **`equity.json`** (time series) under `data/crypto/` are the source of truth the
no-backend frontend will read. Keyed by market symbol, stamped in millisecond UTC epoch.
The `get_positions` tool marks the open markets to live tickers. `mark()` also writes the
marked view to `marks.json` for the dashboard. Pure given `prices` — unit-tested without the network.

### Dashboard (`scripts/run_dashboard.py` API + `frontend/` React app)
Read-only, deterministic viewer decoupled from the trader. The stdlib `http.server` (zero Python
deps) serves a `/state` endpoint reading the whitelisted state files
(`marks/equity/positions/orders/signals.json` + `agent/JOURNAL.md` + `agent/SUMMARY.md`) and the
built SPA from `frontend/dist` for everything else. **Never serves `.env`** — `/state` is fixed and
static paths can't escape `dist`. The frontend is **Vite + React + TS + Tailwind v4** (Recharts,
Framer Motion, react-markdown) and polls `/state` every 5s. Build once: `npm install && npm run
build` in `frontend/` (output `frontend/dist`, gitignored); dev with `npm run dev` (port 5173,
proxies `/state` → 8787). Optional `--narrate`: a background thread has `claude` (auto mode,
read-only) periodically rewrite `agent/SUMMARY.md` (the LLM "narrator" panel); its failure never
stops serving.

### Crypto settings (`app/config/settings.py`)
`coindcx_api_key`, `coindcx_api_secret`, `crypto_dry_run` (True), `crypto_max_order_value`
(500, quote ccy), `crypto_quote` ("INR"), `crypto_paper_cash` (1100, starting book cash),
`crypto_fee_pct` (0.5, per-side spot fee). Loop knobs: `crypto_watchlist`,
`crypto_loop_interval` (300s), `crypto_min_confidence` (0.6), `crypto_max_positions` (2),
`crypto_atr_trail_mult` (3.0), `crypto_max_drawdown_pct` (10.0). All overridable in `.env` (see
`.env.example`). Market symbols are CoinDCX names like `BTCINR`, `ETHINR`, `BTCUSDT`.

### Crypto data & async
The market path is **stateless per call** — each tool opens a fresh `CoinDCXClient`,
does its work, and closes it (no background poller, no candle store; CoinDCX is the live
source). The paper book is the one piece of crypto *state*. Everything is `async`;
`pytest-asyncio` with `asyncio_mode = "auto"` means test functions just need `async def`.
Crypto persistence: `data/crypto/orders.json` (audit log) + `positions.json` / `equity.json`
(paper book); `data/` is root-anchored in `.gitignore` (`/data/`).
