# Deep-Research Report — Features to Add to the CoinDCX × Claude Crypto Agent

**Date:** 2026-06-17
**Method:** `/deep-research` multi-agent harness — 5 search angles, 20 sources fetched,
93 claims extracted, 25 adversarially verified (3-vote, need 2/3 to kill). 23 confirmed,
2 killed.
**Scope:** What features can be added to *this* local, Claude-Code-driven CoinDCX spot bot,
and which open-source crypto projects (especially Indian / CoinDCX) are worth borrowing from.

> This is the raw research record. The **actionable, prioritized plan** distilled from it
> lives in [`PROGRESS.md`](../../PROGRESS.md). Read that to execute; read this for the
> evidence behind each decision.

---

## Headline

The cheapest, safest, highest-value additions, in order:
**paper-trading/backtest harness → position & PnL tracking → locally-emulated trailing
stop / take-profit → bounded DCA → hard cost & runaway rails on the loop.**

Borrow the *designs* from **Freqtrade** (GPLv3 — study, don't copy code; it does **not**
support CoinDCX). Keep the bespoke CoinDCX HMAC client (nobody else supports CoinDCX).
Treat the reference article's profit numbers as marketing.

With ~₹1,100 capital and a ₹500/order cap, **no feature will make meaningful money** —
optimize for *learning safely and not losing the ₹1,100*, not for alpha.

---

## 1. CoinDCX reality that constrains every feature (verified)

- **Spot API = market + limit orders only.** There is **no native OCO**. `stop_limit` /
  `take_profit` are documented for **margin/futures**, not reliably exposed on spot. The
  order-type question was the one genuinely ambiguous finding (**2-1 vote** — CoinDCX docs
  conflict). **Build defensively: assume spot = market + limit; emulate everything else
  locally.**
- **No withdrawal endpoint** — a leaked key can trade but never move funds off the
  exchange (already known; confirmed).
- **Per-market `min_quantity` + `min_notional` floors are real** — the bot's existing
  enforcement maps to genuine exchange constraints.
- Spot orders: `POST /exchange/v1/orders/create` (batch at `/create_multiple`), requiring
  `market`, `side`, `order_type`, `total_quantity`, `timestamp`, and `price_per_unit`
  (limit only).

**Implication:** trailing stop-loss, take-profit, and OCO must all be **local polling
logic** — watch price, fire a market/limit order on trigger. No server-side bracket.

**Open questions (could not resolve from docs — verify on the live account):**
- Does the CoinDCX **spot** trading API actually accept `stop_limit` / `take_profit`
  `order_type` values, or only via margin/UI?
- Does CoinDCX expose a **websocket** price feed (to avoid REST polling latency / rate
  limits in a 24/7 loop)? What are the documented per-endpoint REST rate limits?

---

## 2. Prioritized feature list (safety × effort × value)

| # | Feature | Why this priority | Borrow from | Effort |
|---|---------|-------------------|-------------|--------|
| 1 | **Backtest + paper-trade harness** | Cannot judge any strategy on ₹1,100 live. Only safe way to test. | Freqtrade dry-run + backtesting design | Med |
| 2 | **Position & PnL tracking** | Bot logs *orders*, not *positions*. Need open-position state, avg entry, unrealized/realized PnL → the JSON the frontend reads. | Freqtrade Trade model; `svamja/coindcx-python` for balances | Low |
| 3 | **Local trailing stop + take-profit** | Spot can't short, no native stops — only real risk control once live. | Freqtrade's 5 stoploss modes | Med |
| 4 | **Max-drawdown kill switch** | One file flag that halts trading if equity drops X% from peak. Trivial, huge safety. | Freqtrade `max_drawdown` protection | Low |
| 5 | **HTF trend filter + richer indicators (MACD, ATR, volume)** | Sharpen EMA/RSI; ATR gives volatility-aware stops (currently raw candle range). | Freqtrade strategy patterns | Low–Med |
| 6 | **Bounded DCA** | Average into dips — but dangerous (see hazard). | Freqtrade `adjust_trade_position()` | Med |

### DCA landmine (verified 3-0)
Freqtrade's DCA callback fires every few seconds, and loose logic causes repeated
re-entries *"until you run out of money, hit the max-position-adjustment limit, or a new
candle arrives."* **If DCA is added: cap max adjustments per position AND gate every
re-entry on a new candle.** Non-negotiable.

---

## 3. What to borrow, from where (verified)

- **Freqtrade** — `github.com/freqtrade/freqtrade`. Primary pattern source for everything
  above. **Caveats:** (a) does **not** support CoinDCX (issue #11048 closed "not planned");
  (b) **GPLv3** — study/reimplement patterns, don't copy code into this repo.
- **`svamja/coindcx-python`** — unofficial CoinDCX SDK. **Directly borrowable reference**
  for HMAC signing and order placement (~18 public methods: markets, ticker, balances,
  spot/futures orders, candles, orderbook, positions). Cross-check the bespoke client
  against it.
- **ccxt** — confirmed it does **not** support CoinDCX (integration PR #22708 still an
  open draft). Don't wait for it; the bespoke client stays.

---

## 4. No-backend, Claude-Code-driven 24/7 architecture (verified: viable, with rails)

- The **"Ralph loop"** (`continuous-claude`, `ralph-claude-code`) runs Claude Code in a
  `while true` loop with `--dangerously-skip-permissions`, persisting state to an external
  markdown/JSON file each iteration — exactly the "Claude updates state files, frontend
  reads them" design. Without the flag the loop halts on the first file write.
- **File-reading dashboard with zero backend works**: `claude-dashboard` runs entirely off
  local files/cache, tracks daily spend vs a configurable budget, alerts at 80% / 95%.
  Validates the frontend approach. **It displays, it does not enforce.**

### Bounding cost & runaway risk (all verified)
- `--max-cost` (hard USD ceiling), `--max-runs` (iteration cap), `--max-duration` —
  combinable ("max $5 or 10 runs, whichever first").
- Rate limits (default ~100 calls/hr) + circuit breaker that opens after 3 no-progress or
  5 identical-error loops (30-min cooldown).
- Dual-condition exit gate: completion indicators **AND** explicit `EXIT_SIGNAL:true`.
- **Known failure mode:** ralph issue #113 — exit signal not detected in JSON mode →
  infinite loop. **Layer multiple guards** (hard `--max-cost` + duration cap + external
  watchdog); never rely on one.

### Security
- `--dangerously-skip-permissions` grants unrestricted shell access — **sandbox it**, since
  it runs next to API keys 24/7.
- **Keep `CRYPTO_DRY_RUN=true` until paper-traded thoroughly.** Withdrawal already off.

### Cost at $1,500/mo (open question)
Could **not** confirm a continuous Opus loop stays under $1,500/mo — depends entirely on
poll interval. A tight 1-min Opus loop burns fast. **Practical answer: the loop should
sleep most of the time** (check every 5–15 min, or only on candle close), not spin
continuously. Validate by measuring.

---

## 5. Verdict on the reference article ("$3,800/week" MCP trading post)

- The three named repos **exist** (`tradesdontlie/tradingview-mcp`,
  `AnalyticAce/BinanceMCPServer`, `Trade-With-Claude/cbt-framework` — all fetched as
  primary sources). The *mechanism* it describes (local MCP eyes+brain+hands, keys in
  `.env`, testnet-first, withdrawals off) is **legitimate and matches what's already
  built**.
- **"$197,600/year," "$3,800/week," "101 tools," "2–4s latency"** are **UNVERIFIED —
  treat as marketing.** The article itself admits the profit figure is "mine — yours will
  look different." Its honest line is the one to keep: *"Bad strategy + autonomous
  execution = faster losses, not slower."*
- It's **Binance + TradingView**, not CoinDCX/INR — its repos won't drop into this stack.
  The transferable part is the *architecture*, which is already in place.

---

## Verified findings (full evidence)

### Finding 1 — Borrow patterns from Freqtrade (confidence: high, vote 3-0)
Freqtrade is a free OSS Python 3.11+ crypto bot (98.5% Python). Its README enumerates the
reusable modules wanted: Backtesting, Dry-run (paper trading), Hyperopt (parameter
optimization), Whitelist/Blacklist, profit/loss in fiat, plotting. **Critical limitation:**
supported spot exchanges are Binance, BingX, Bitget, Bitmart, Bybit, Gate.io, HTX,
Hyperliquid, Kraken, OKX, MyOKX (+ community Bitvavo/Kucoin) — **no Indian exchange /
CoinDCX**. Issue #11048 (CoinDCX) closed "not planned". GPLv3 — borrow patterns, not code.
*Sources: github.com/freqtrade/freqtrade, freqtrade.io/en/stable/*

### Finding 2 — Copy Freqtrade's stop/DCA patterns (confidence: high, vote 3-0)
Five stoploss modes: static, trailing, trailing + custom positive loss, trailing only after
an offset, fully custom function. `stoploss_on_exchange` places a stop-limit on the exchange
right after the buy fills. DCA/partial exits via `adjust_trade_position()` (positive return
→ increase position, negative → decrease). **Hazard:** the callback fires every
`throttle_process_secs` (default 5s); loose logic re-enters repeatedly until funds run out /
max adjustments / new candle. Cap adjustments and gate on new candles.
*Sources: freqtrade.io/en/stable/stoploss/, freqtrade.io/en/stable/strategy-callbacks/*

### Finding 3 — Keep bespoke CoinDCX client; borrow from svamja (confidence: high, vote 3-0)
ccxt supports 105 exchanges but **not** CoinDCX (PR #22708 open draft, never merged; issues
#4878/#5034/#9816). The unofficial `svamja/coindcx-python` (PyPI: `coindcx`) is directly
borrowable: ~18-19 public methods + HMAC-SHA256 signing in `_generate_signature`.
*Sources: github.com/ccxt/ccxt, github.com/svamja/coindcx-python*

### Finding 4 — Spot = market + limit only, no native OCO (confidence: high; mixed votes)
Two primary signals: (a) CoinDCX API help lists four spot order types (market_order,
limit_order, stop_limit, take_profit); (b) docs.coindcx.com's spot New Order endpoint only
toggles market_order/limit_order with no stop/trigger/OCO fields, and ties
stop_limit/take_profit to **margin**. Conservative reading: spot API reliably exposes only
market + limit; native OCO absent. Whether `stop_limit` works for spot via API is genuinely
ambiguous (claim was 2-1). `min_quantity`/`min_notional` + precision confirmed via
`markets_details`. **Emulate trailing SL / TP / OCO as local polling that fires a
market/limit order.**
*Sources: docs.coindcx.com, coindcx.com/api/help/.../Spot Order, support.coindcx.com stop-loss article*

### Finding 5 — No-backend 24/7 loop is an established pattern (confidence: high, vote 3-0)
`continuous-claude` documents it verbatim: `while true; do claude
--dangerously-skip-permissions ...; sleep 1; done`. Without the flag the loop halts on the
first file write. External memory (shared markdown, default `SHARED_TASK_NOTES.md`) carries
state across iterations ("a relay race passing the baton") — mitigates context drift and
makes the file-state architecture work. Caveat: the flag grants unrestricted shell access;
sandbox it.
*Source: github.com/AnandChowdhary/continuous-claude*

### Finding 6 — Bound cost/runaway with explicit guardrails (confidence: high, vote 3-0)
`continuous-claude`: `--max-cost` (USD), `-m/--max-runs` (0 = infinite), `--max-duration`,
combinable. `ralph-claude-code`: rate limiting (default 100 calls/hr) + optional
`MAX_TOKENS_PER_HOUR`; circuit breaker after 3 no-progress / 5 identical-error loops
(30-min cooldown); dual-condition exit (≥2 completion indicators AND `EXIT_SIGNAL:true`).
**Caveats:** in ralph's JSON mode only `EXIT_SIGNAL` triggers exit; issue #113 reports it
not detected → infinite loop. Combine multiple guards.
*Sources: github.com/AnandChowdhary/continuous-claude, github.com/frankbria/ralph-claude-code*

### Finding 7 — Surface (not enforce) cost with a file-reading dashboard (confidence: high, vote 3-0)
`claude-dashboard` operates entirely on static local files/caches, no backend. Config in
`~/.claude/claude-dashboard.local.json` (displayMode, plan, dailyBudget, theme), cache in
`~/.cache/claude-dashboard/` (1h expiry). Tracks daily spend vs `dailyBudget`, alerts at
80%/95%, shows 5h/7d rate-limit usage. **Display-only** — does not block spend; complements
but does not replace `--max-cost`.
*Source: github.com/uppinote20/claude-dashboard*

---

## Refuted claims (killed in verification)

- **"CoinDCX supports advanced order types only on futures; spot is market/limit only, so
  native stop-loss/OCO cannot be built on spot."** — **0-3 refuted.** The picture is more
  nuanced (stop variants exist on the platform; spot-API exposure is ambiguous, not a clean
  "futures only"). *Source: github.com/svamja/coindcx-python*
- **"The only Indian exchange ccxt supports is Bitbns; CoinDCX is absent."** — **0-3
  refuted** (the Bitbns specific was not substantiated; the operative fact remains: ccxt
  does not support CoinDCX). *Source: github.com/ccxt/ccxt*

---

## Caveats (carry these forward)

1. Reference article's headline numbers ($197,600/yr, $3,800/week, "101 tools", 2–4s,
   $200/mo) are **unverified** — marketing until independently checked. With ~₹1,100 and a
   ₹500/order cap, any %-alpha figure is irrelevant in absolute terms.
2. CoinDCX spot order-type capability has **genuine doc ambiguity** (claim 2-1). Build
   assuming spot = market + limit; verify against the live account before relying on native
   stops.
3. Freqtrade is **GPLv3** — adapt patterns, don't copy code into a closed project.
4. Loop guardrails are documented features, **not independently benchmarked**; ralph #113
   shows exit detection can fail.
5. `--dangerously-skip-permissions` on a 24/7 loop with live keys is a real exposure —
   sandbox; keep withdrawal off (done); keep DRY_RUN on until paper-tested.
6. Some CoinDCX URLs returned 403; semantics cross-verified via docs.coindcx.com, the
   svamja SDK, and search corroboration.

---

## Sources (primary)

- github.com/freqtrade/freqtrade · freqtrade.io/en/stable/{,stoploss/,strategy-callbacks/}
- github.com/svamja/coindcx-python
- github.com/ccxt/ccxt
- docs.coindcx.com · coindcx.com/api/help/ · support.coindcx.com (stop-loss article)
- github.com/AnandChowdhary/continuous-claude
- github.com/frankbria/ralph-claude-code
- github.com/uppinote20/claude-dashboard
- (article fact-check) github.com/tradesdontlie/tradingview-mcp ·
  github.com/AnalyticAce/BinanceMCPServer · github.com/Trade-With-Claude/cbt-framework

**Stats:** 5 angles · 20 sources fetched · 93 claims · 25 verified · 23 confirmed · 2 killed
· 102 agent calls.
