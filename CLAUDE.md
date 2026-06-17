# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this project is

A **24/7 crypto trading agent** for [CoinDCX](https://coindcx.com) spot (INR), driven by a
local **MCP server + Claude** (the "eyes + brain + hands" pattern). It began as a fork of an
NSE intraday stock bot; on 2026-06-17 the entire inherited stock engine was **removed** and
the repo is now crypto-only (only the `ema`/`rsi` math survived, inlined into
`crypto_signal.py`).

Why crypto: it needs **no static IP** (SEBI's static-IP mandate applies to Indian stock
APIs only) and trades 24/7, so it can run unattended on an always-on machine.

**Two interchangeable brains** drive the same guarded order path + paper book:
the **deterministic loop** (`crypto_loop.py`, pure code, ~₹0) and the **Claude-Code brain**
(`scripts/run_claude_agent.py` + `agent/PLAYBOOK.md`, Opus 4.8 reasoning + WebSearch). Run one
at a time; both are dry-run-safe.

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

uv run python mcp_server.py                 # run the CoinDCX MCP server (Claude connects over stdio)
#   .mcp.json auto-registers it with Claude Code in this folder.

# Run the agent 24/7 — pick ONE brain (both are paper-safe via CRYPTO_DRY_RUN):
uv run python scripts/run_crypto_agent.py   # deterministic loop (pure EMA/RSI, ~₹0 cost)
uv run python scripts/run_claude_agent.py   # Claude-Code brain (Opus 4.8 + WebSearch over the MCP)

uv run python scripts/run_dashboard.py      # local dashboard → http://127.0.0.1:8787 (add --narrate for the LLM summary)
uv run python scripts/run_crypto_backtest.py # single backtest on real history vs buy-and-hold (net of fees)
uv run python scripts/run_walkforward.py     # WALK-FORWARD: optimise in-sample, score out-of-sample (the honest gate)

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

### Brain A — deterministic loop (`crypto_loop.py`, `scripts/run_crypto_agent.py`)
The "tireless brain" with **no LLM in the hot path**, so it runs forever for ~₹0. `crypto_strategy`
selects the tick:

- **`"hold"` (the default)** — buy-and-hold / DCA: when a round is due (`crypto_dca_every_hours`),
  spread `crypto_dca_amount` equally across the basket and hold. The basket is `crypto_hold_markets`
  (default **`"BTCINR,ETHINR"`** — the trusted big coins); empty falls back to auto-scanning the top
  `crypto_dca_basket_n` most-liquid **non-pegged** large-caps (`_PEGGED` excludes USDT/PAXG/XAUT-style
  tokens). **No stop-loss, no kill switch** — holding through dips is the point, since walk-forward
  across 20 coins proved every active strategy loses to buy-and-hold net of fees
  (`docs/research/edge-hunt-ledger.md`); even on BTC/ETH alone, nothing beat holding out-of-sample.
- **`"signal"`** — the active loop: (1) **ATR trailing stop** ratchets up under the high-water mark
  and exits when breached; (2) **max-drawdown kill switch** halts + flattens if equity drops
  `crypto_max_drawdown_pct` from peak; (3) **enter** BUY signals (scanned or watchlist) within
  slot/cash/cap limits. Spot is long-only — opens on BUY, exits via stop/kill-switch, never shorts.

Every order routes through `execute_order`, so both modes are **paper-safe until `crypto_dry_run`
is flipped off**. State persists to `data/crypto/agent.json` (`last_dca_ts` for hold; plans with
stop/atr/high_water for signal); `run_loop` sleeps `crypto_loop_interval` and survives a failed tick.

### Brain B — Claude-Code loop (`scripts/run_claude_agent.py`, `agent/PLAYBOOK.md`)
The LLM alternative — the "$3,800/week" article's pattern for CoinDCX. The runner invokes
`claude` headless (`-p`, `--permission-mode auto`, `--model opus`) on an interval; each
cycle Claude reads `agent/PLAYBOOK.md` (standing orders) + `agent/JOURNAL.md` (its memory),
then uses the **MCP tools** (eyes/hands) + **WebSearch** (news/"what to invest") to manage
positions and place **dry-run** orders, and appends a cycle entry to the journal. The journal is
both cross-cycle memory and the human-readable feed (`tail -f agent/JOURNAL.md`). Same
`execute_order` guards as Brain A; the runner refuses to start live without `--i-understand-live`.
**Run only one brain at a time** — they share one paper book.

**Auto mode, not `--dangerously-skip-permissions`.** Claude's auto-mode classifier vets every
action, so dangerous moves (real-money transactions, push-to-main, editing secrets, spawning
unsafe agents) stay blocked even unattended. The runner pre-allows only this project's
dry-run-guarded tools (`mcp__coindcx`, `WebSearch`/`WebFetch`, `Read`/`Edit`/`Write` — see
`ALLOWED_TOOLS`) so the paper loop functions; the classifier governs the rest. Inspect the rule
set with `claude auto-mode config`. **Note:** because the classifier soft-denies "Real-World
Transactions", a *real* (non-dry-run) order would need `place_order` pre-allowed — revisit
`ALLOWED_TOOLS` and the in-code guards before ever going live.

### Backtest harness (`crypto_backtest.py`, `scripts/run_crypto_backtest.py`)
Pure, deterministic: `backtest_market(candles, ...)` replays a series through `analyze_candles`
+ the same trailing-stop/target/fee rules (long-only, one position), and returns return %,
win rate, max drawdown, and a **buy-and-hold benchmark** (`beats_buy_hold`). The gate before
going live. **After the C3 regime filter (2026-06-17) the signal beats buy-and-hold on
BTC/ETH/SOL with much lower drawdown, but is still net-negative in the bear test window — it
sits out downtrends (correct for long-only spot) rather than profiting. Keep on paper.**

### Market scanner (`crypto_scanner.scan_markets`) — "why only three coins?"
Replaces the fixed watchlist with a market-wide scan: **one** all-tickers call ranks every
spot pair in the quote currency by 24h liquidity, the most-liquid `crypto_scan_universe`
markets are read through `analyze_candles` concurrently (bounded by a semaphore), and the
results come back best-first (BUY-eligible by confidence, then the rest). Brain A builds its
trading universe from this each tick when `crypto_scan_enabled` (default on); the MCP `scan`
tool exposes the same to Brain B. Network-bounded: 1 markets + 1 ticker + ≤ universe candle
calls, and a market that errors is skipped (resilient).

### Walk-forward (`crypto_walkforward.walk_forward`, `scripts/run_walkforward.py`) — the honest gate
A single backtest over one year is trivial to overfit (tune until that year is green). Walk-forward
rolls a window across history: grid-search the signal params on an in-sample *train* slice, then
score the chosen params on the next, **unseen** *test* slice, and step forward — stitching the
out-of-sample test returns together. To enable the grid search, `analyze_candles` takes an optional
`params` override (`SIGNAL_DEFAULTS`: ema periods, `rsi_buy`, atr mults), threaded through
`backtest_market(params=...)`. The grid also toggles `use_macd` / `use_volume` (optional BUY
confirmations added to `analyze_candles`) so the harness decides if they earn their keep — they
didn't. **Verdict (2026-06-17): no out-of-sample edge, and it is NOT a BTC artefact** — walk-forward
across the **10 most-liquid INR coins** (daily, ~1yr) made money on only **1/10** (avg OOS −7.9% vs
B&H +0.6%); "beats B&H" cases just lose less by sitting out crashes. Keep on paper.

### Edge hunt — the disciplined search for a deployable strategy
The standing process for finding (or ruling out) a real trading edge lives in the **`edge-hunt`
skill** (`.claude/skills/edge-hunt/SKILL.md`); the running record is
**`docs/research/edge-hunt-ledger.md`** (read it before proposing a strategy). Rules exist to stop us
manufacturing false winners: change the *input* not the formula; **pre-register the bar** (beat
buy-and-hold AND net-positive, out-of-sample, ≥10 coins, net of fees); walk-forward is the only
truth-gate (in-sample is meaningless — rotation showed **+1375% train → −27% test**); **paper-only
until something PASSES**; fixed hypothesis list then stop. **Queue now exhausted — all six testable
families FAIL OOS:** momentum, momentum+MACD/volume, mean-reversion (`--mode trend/reversion`),
cross-sectional rotation (`crypto_xsectional`, `run_rotation.py`), low-turnover trend (`--mode
slowtrend`, defensively beats B&H 6/10 by sitting in cash but not net-positive), volatility-regime
gating (`--mode volregime`). Funding-rate and alternative-data are **data-blocked** (no free
backtestable history). **Conclusion: no deployable edge at this scale — stop, stay on paper.** The
dashboard's **Strategy Lab** tab (served from `docs/research/edge-results.json` at `/strategies`)
renders this ledger. Re-opening requires a genuinely new mechanism *and* obtainable data.

### Signal logic (`crypto_signal.analyze_candles`) — deterministic, regime-filtered EMA/RSI
Pure function over candle dicts (oldest first); needs ≥ its regime-EMA period of candles.
`ema`/`rsi`/`atr` are defined in this module. **Three gates must all agree to go long** (the
regime gate is the C3 fix that made it beat buy-and-hold):
- **Regime** — price > EMA50 (only trade with the higher-timeframe trend);
- **Trend** — EMA9 > EMA21;
- **Momentum** — RSI(14) ≥ 55.
→ `BUY` when all three hold; `SELL` (informational only — spot is long-only) when trend down
and RSI ≤ 45; otherwise **`FLAT`**. `stop`/`target` are **ATR(14)-based** (stop 1.5·ATR, target
2.25·ATR, R:R ≈ 1.5), not raw candle range. Widening the "eyes" (MACD, volume, ATR trailing
stop) means extending `analyze_candles`, not adding a chart scraper.

### Order safety model (`crypto_trader.execute_order`) — defense in depth
The one guarded order path, shared by the MCP `place_order` tool and both brains:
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
`crypto_max_positions` (2), `crypto_atr_trail_mult` (3.0), `crypto_max_drawdown_pct` (10.0). All
overridable in `.env`. Market symbols are CoinDCX names like `BTCINR`, `ETHINR`, `BTCUSDT`.

### Paper position & PnL book (`app/engine/crypto_book.py`)
A **long-only spot** paper book
(you can only `sell` what you `buy` — no shorting): quote-ccy cash, open positions with a
weighted-average entry, and a realised-PnL ledger. Every `place_order` fill (dry-run or
live) calls `record_fill()`, which spends/frees cash, recomputes the average entry,
realises PnL net of `crypto_fee_pct` on both legs, and closes (or shrinks) the position.
`mark(prices)` values open positions, computes equity, appends an equity snapshot, and
writes the marked view to `marks.json`. Three JSON files under `data/crypto/` are the
source of truth the dashboard reads: **`positions.json`** (the book), **`equity.json`** (the
time series), and **`marks.json`** (the last marked view — per-position live PnL). Keyed by
market symbol (`BTCINR`), stamped in **millisecond UTC epoch** (crypto is 24/7 — not the
stock book's IST session clock). The `get_positions` MCP tool fetches tickers for the open
markets and returns the marked view. Pure except for those files — pass `prices` in,
so it's unit-tested without the network.

### Crypto data & async
The market path is **stateless per call** — each tool opens a fresh `CoinDCXClient`,
does its work, and closes it (no background poller, no candle store; CoinDCX is the live
source). The paper book (above) is the one piece of crypto *state*. Everything is `async`;
`pytest-asyncio` with `asyncio_mode = "auto"` means test functions just need `async def`.
Crypto persistence is `data/crypto/orders.json` (audit log) + `positions.json` /
`equity.json` / `marks.json` (paper book); `data/` is root-anchored in `.gitignore` (`/data/`).

### Dashboard (`scripts/run_dashboard.py` API + `frontend/` React app)
A **read-only, deterministic** viewer — the "facts" layer, decoupled from the trader so
neither can crash the other. Two pieces:
- **Backend** (`scripts/run_dashboard.py`) — a stdlib `http.server` (zero Python deps) that
  serves a `/state` endpoint reading the whitelisted state files
  (`marks/equity/positions/orders/signals.json` + `agent/JOURNAL.md` + `agent/SUMMARY.md`) as
  JSON, and serves the **built SPA** from `frontend/dist` for everything else. **Never serves the
  repo/`.env`** — `/state` is fixed and static paths can't escape `dist` (path-traversal guarded).
- **Frontend** (`frontend/`) — a **Vite + React + TypeScript + Tailwind v4** app (charts via
  Recharts, animations via Framer Motion, markdown via react-markdown). It polls `/state` every
  5s and renders stat cards, an interactive equity curve, signals, positions, trades, the order
  log, and the journal. **Build once with `npm install && npm run build` in `frontend/`** (output
  `frontend/dist/`, gitignored); the Python server then serves it. Dev: `npm run dev` (port 5173,
  proxies `/state` → 8787) for HMR.

Optional **`--narrate`**: a background thread has `claude` (auto mode, read-only) periodically
rewrite `agent/SUMMARY.md` — the LLM "narrator" panel on top of the deterministic numbers.
Narrator failure is caught and never stops serving.
