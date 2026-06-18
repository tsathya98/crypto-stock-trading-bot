# PROGRESS — Crypto Agent Roadmap & Build Log

> **Read this first when picking up on another machine.** This is the active plan for the
> **crypto agent** (the primary app). It is distilled from the deep-research report at
> [`docs/research/2026-06-17-feature-research.md`](docs/research/2026-06-17-feature-research.md)
> — that report has the evidence and sources behind every decision here.
>
> This repo is now **crypto-only**: the inherited NSE stock engine (broker client, reco
> engine, yfinance data layer, React dashboard) was removed on 2026-06-17. Only the proven
> `ema`/`rsi` math was kept (inlined into `crypto_signal.py`).

**Repo:** `crypto-stock-trading-bot` (private) · **Exchange:** CoinDCX spot, INR ·
**Capital:** ~₹1,100 · **Per-order cap:** ₹500 · **Mode:** `CRYPTO_DRY_RUN=true`
**Updated:** 2026-06-18

> ## 🅿️ PROJECT PARKED (2026-06-18)
> Closed as a **documented negative result** — capstone in
> [`docs/research/2026-06-18-final-experiment-report.md`](docs/research/2026-06-18-final-experiment-report.md).
> **No deployable edge at this scale** (7 families FAIL out-of-sample, net of fees — confirmed by
> our walk-forward, an exhaustive risk-adjusted sweep, and an adversarial literature review; only
> *defensive* drawdown-avoidance holds up, not alpha). A controlled go-live attempt fixed two real
> integration bugs (lot-step quantization, sci-notation serialization) but hit an **account-level
> CoinDCX gate**: the public order API returns `400` for every order though balance reads and
> manual-UI trading both work — needs CoinDCX support, not a code change. **₹0 moved via the bot.**
> The roadmap below is preserved as historical record. Reopen only per edge-hunt rule 1 (a genuinely
> new mechanism *and* obtainable free data — funding-rate-as-signal is the one live candidate).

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
  confidence + stop + target. EMA/RSI math lives in `crypto_signal.py`.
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
- ✅ **Claude-Code brain** (`agent/PLAYBOOK.md`, `scripts/run_claude_agent.py`) — the LLM
  alternative to the deterministic loop: invokes `claude` (Opus 4.8) headless on an interval to
  read the market via the MCP tools, research coins with WebSearch, place **dry-run** orders, and
  journal each cycle to `agent/JOURNAL.md` (its cross-cycle memory + the human-readable feed).
  The "$3,800/week" article's eyes+brain+hands pattern, adapted to CoinDCX and paper-safe.
- ✅ **Crypto-only repo** — removed the entire inherited NSE stock engine (broker, reco, news,
  data, API, React dashboard, ~40 files); kept only `ema`/`rsi` (inlined). Deps trimmed to 5.
- ✅ **Auto-mode brain** — the Claude loop runs under `--permission-mode auto` (classifier vets
  every action; pre-allow only dry-run-guarded tools), not `--dangerously-skip-permissions`.
- ✅ **Dashboard** (`scripts/run_dashboard.py` `/state` API + `frontend/` Vite/React/Tailwind v4)
  — live read-only viewer: interactive equity curve (Recharts, gradient + start baseline + time
  axis + 1h/24h/7d/All toggle + hover tooltip), animated stat cards, scoreboard, agent-liveness
  chip + auto-refresh pulse, open positions w/ stop, **per-coin signal strip** (BUY/SELL/FLAT +
  RSI + conf bar, from `signals.json` the loop writes each tick), **order log**, and a
  **markdown-rendered** journal + optional `--narrate` LLM summary. Polls `/state` every 5s.
  Decoupled from the trader; the Python server never serves `.env` (path-traversal guarded).
- ✅ **Backtest harness** (`app/engine/crypto_backtest.py`, `scripts/run_crypto_backtest.py`) —
  replays real CoinDCX candles through the signal + trailing-stop/target/fee rules and reports
  return vs **buy-and-hold**, net of fees.
- ✅ **C3 signal v2 — regime filter + ATR stops** (`crypto_signal.py`). Added a higher-timeframe
  regime gate (only go long when **price > EMA50**) and **ATR-based** stops/targets. Backtest
  (1h × 1000 bars) before → after: BTC −16.5%→**−11.5%**, ETH −31.8%→**−19.7%**, SOL
  −32.5%→**−17.5%** — now **beats buy-and-hold on all three**, ~½ the trades, max drawdown cut
  (SOL 35%→19%). **Still net-negative in absolute terms because the test window is a broad
  downtrend** (long-only spot can't profit when everything falls — sitting out is the win). Keep
  on paper; absolute positivity needs a non-bearish regime.
- ✅ **C3 ATR trailing stop + robustness sweep.** Replaced the fixed 3% trailing stop with an
  **ATR-based** one (high-water − `crypto_atr_trail_mult`·ATR, trail-only — no fixed take-profit,
  so winners run). Then **swept 15m/1h/4h/1d × BTC/ETH/SOL** (this is the key learning):
  - **Fixed the catastrophic whipsaw** — 1d BTC went **−86% → +28%**, 1d ETH −86% → −18%;
    far fewer trades, lower drawdown across the board.
  - **Beats buy-and-hold in most bearish windows** (1h/4h) with ~⅓ the trades.
  - **But still loses to buy-and-hold in uptrends** (15m & 1d up-windows: makes some money but
    captures a fraction of the move) and is **inconsistent across coins/timeframes**.
  - **Honest verdict: it's a risk-reducing defensive overlay, not an alpha generator.** It avoids
    blow-ups and loses less in downturns, but does NOT reliably beat just holding. **Going live is
    still not justified on returns** — the ₹1,100 goal was always learn-safely, not profit.
- ✅ **Walk-forward harness + edge hunt** (`crypto_walkforward.py`, `crypto_xsectional.py`,
  `scripts/run_walkforward.py`, `scripts/run_rotation.py`; driven by the **`edge-hunt` skill**,
  logged in `docs/research/edge-hunt-ledger.md`). Honest out-of-sample testing across the 10
  most-liquid INR coins, net of fees. **Queue exhausted — all six testable families FAIL OOS:**
  momentum (1/10 green), momentum+MACD/volume, mean-reversion (2/10), cross-sectional rotation
  (OOS −31% vs hold +6%; +1375% train → −27% test = textbook overfit, caught by the harness),
  low-turnover slowtrend (`--mode slowtrend`: net-positive 2/10; *defensively* beats B&H 6/10 by
  sitting in cash through bears, but no positive expectancy), volatility-regime gating (`--mode
  volregime`: 2/10 net-positive). Funding-rate and alternative-data are **data-blocked** (CoinDCX
  gives no free backtestable history). Corroborated by a fact-checked literature review
  (`docs/research/2026-06-17-edge-verdict.md`): no easy edge in retail TA or LLM agents; edge lives
  in execution/cost/infra, unavailable at ₹1,100. **Conclusion: no deployable edge at this scale —
  stay on paper.** Verdicts surface in the dashboard's new **Strategy Lab** tab.
- ✅ **Pivot to Hold/DCA mode** (`crypto_strategy="hold"`, now the default in `crypto_loop`) — the
  honest response to the verdict. Each `crypto_dca_every_hours` it spreads `crypto_dca_amount` over
  the top `crypto_dca_basket_n` most-liquid **non-pegged** large-caps and holds; **no stop-loss, no
  kill switch** (holding through dips beat every active strategy net of fees). `CRYPTO_STRATEGY=signal`
  restores the active EMA/RSI loop.
- ✅ **74 tests pass** (crypto-only).

---

## Hard constraints (do NOT design around these wrong)

1. **Spot = market + limit orders only. No native OCO.** `stop_limit`/`take_profit` are
   margin/futures (spot-API exposure is ambiguous). → **Emulate trailing stop / TP / OCO
   as local polling logic** that fires a market/limit order on trigger.
2. **Spot can't short.** SELL is only actionable if the coin is already held.
3. **CoinDCX is NOT in ccxt or Freqtrade.** Keep the bespoke HMAC client. Borrow signing
   patterns from `svamja/coindcx-python`.
4. **Freqtrade is GPLv3** — study/reimplement patterns, never copy code into this repo.
5. **Loop security:** the Claude brain runs under **`--permission-mode auto`** (classifier
   vets every action), NOT `--dangerously-skip-permissions`. Pre-allow only the project's
   dry-run-guarded tools. Keep withdrawal off (done) and `CRYPTO_DRY_RUN=true` until paper-proven.

---

## Roadmap (priority order — safety × effort × value)

### Phase C1 — Foundation (do first; zero real-money risk)
- [x] **1. Paper-trade + backtest harness.** ✅ `crypto_backtest.py` replays candles through
      `analyze_candles` + trailing-stop/target/fee, reports win rate / return / max drawdown vs
      buy-and-hold. **Verdict so far: the signal is unprofitable — fix it (C3) before going live.**
- [x] **2. Position & PnL tracking.** ✅ `app/engine/crypto_book.py` — long-only spot book
      (cash, weighted-avg entry, realised+unrealised PnL, equity), fed by every `place_order`
      fill, marked to live prices by the `get_positions` MCP tool, persisted to
      `data/crypto/positions.json` + `data/crypto/equity.json`. Fees netted both legs.
      **Next: item #1 (backtest harness) can now replay candles through `_analyze` → this book.**

### Phase C2 — Risk controls (before going live)
- [x] **3. Local trailing stop.** ✅ In `crypto_loop.tick`: an **ATR-based** trailing stop
      ratchets up under the high-water mark (high-water − `crypto_atr_trail_mult`·ATR) and fires a
      market exit when breached. Trail-only (no fixed take-profit) so winners run.
- [x] **4. Max-drawdown kill switch.** ✅ `crypto_loop` halts + flattens all positions if
      equity drops `crypto_max_drawdown_pct` from its peak (persisted in `agent.json`).

### Phase C3 — Signal & sizing quality
- [x] **5. HTF trend filter + ATR stops + ATR trailing stop.** ✅ `analyze_candles` v2 gates longs
      on price > EMA50 (regime) and sizes the initial stop off ATR(14); `crypto_loop`/backtest use
      an ATR trailing stop. Swept across timeframes/coins (see done-list above): fixes the whipsaw
      and blow-ups, beats B&H in bear windows, but is a **defensive overlay, not alpha** — doesn't
      reliably beat holding. *Still optional: MACD/volume confirmation; multi-coin portfolio sim.*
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
- [x] **11. Frontend.** ✅ `scripts/run_dashboard.py` (`/state` API, zero Python deps) + a
      `frontend/` Vite + React + Tailwind v4 SPA that reads `marks/equity/positions/orders/
      signals.json` + the journal and renders an interactive equity curve / positions / trades /
      reasoning. `--narrate` adds an LLM summary panel (the "facts deterministic, narrator on top"
      design). `/state` whitelisted + static paths can't escape `dist` (no `.env` leak).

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

## Two brains (pick one to run the agent)

Both drive the **same** guarded `execute_order` + paper book, so both are dry-run-safe.

| | Deterministic (`scripts/run_crypto_agent.py`) | Claude-Code (`scripts/run_claude_agent.py`) |
|---|---|---|
| Decides with | pure EMA/RSI code, no LLM | Opus 4.8 reasoning + WebSearch news |
| Running cost | ~₹0 | your Claude Code session |
| Strengths | cheap, exhaustively unit-tested, never hallucinates | researches "what to invest", flexible judgment |
| Exits | trailing stop + target + kill switch in code | the model manages exits per the playbook |
| Watch it | stdout / `data/crypto/equity.json` | `agent/JOURNAL.md` (live feed) |

Run **one** at a time (don't let both trade the same book). Start either with
`CRYPTO_DRY_RUN=true`; the Claude runner refuses to start live without `--i-understand-live`.

---

**Repo:** https://github.com/tsathya98/crypto-stock-trading-bot (private) ·
**Local:** `C:\Users\you\Documents\Projects\crypto-stock-trading-bot`
