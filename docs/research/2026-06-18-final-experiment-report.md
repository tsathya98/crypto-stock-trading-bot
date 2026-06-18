# Can a Retail Crypto Bot Find Real Edge at ₹1,100? — A Robust Negative Result

**A self-contained experiment report.** This document is the capstone of the
`crypto-stock-trading-bot` project. It records, in one place, what we set out to test, how we
tested it, what we found, and why we are **parking the project**. The headline is a *negative
result* — and a deliberately rigorous one. Negative results are rarely written down; this repo
is published as a pseudo-research artifact so the next person (or the next us) does not have to
re-walk the dead ends we already mapped.

- **Author / operator:** [@tsathya98](https://github.com/tsathya98)
- **Period:** 2026-06-16 → 2026-06-18
- **Exchange / market:** CoinDCX spot, INR pairs
- **Capital:** ₹1,100 real · per-order cap ₹500 · fees ~0.5%/side (~1.0% round-trip)
- **Status at close:** **PARKED.** No deployable edge found; live API order placement blocked at the account level (reads + manual trading work; the public order endpoint does not).

---

## Abstract

We asked a simple, falsifiable question: **does a small retail crypto bot, trading liquid
INR spot pairs on CoinDCX with ~₹1,100, have any real, repeatable, out-of-sample edge net of
fees?** We tested seven strategy families under a pre-registered walk-forward protocol across
the most-liquid coins, ran an exhaustive risk-adjusted sweep (8 coins × 2 timeframes × 7
strategies × 3 analysis lenses), and cross-checked every conclusion against the academic and
practitioner literature via an adversarially-verified deep-research pass. **Every active
strategy failed** the pre-registered bar (beat buy-and-hold *and* be net-positive,
out-of-sample, net of fees). The only honest, durable property we found is *defensive*
(drawdown avoidance), not alpha — exactly what the rigorous literature predicts. We then
attempted a controlled live deployment and discovered, separately, that CoinDCX's **public
order API is blocked for this account** (manual trading and balance reads both work; the
`orders/create` endpoint returns a contentless `400` for every order variant). We fixed two
genuine integration bugs along the way. We conclude there is **no deployable edge at this
scale**, document everything, and park the project as a working, well-tested research platform.

---

## 1. Motivation

The project began as a fork of an NSE intraday stock bot. Crypto was chosen because it needs
**no static IP** (India's SEBI static-IP mandate applies to stock APIs only) and trades 24/7,
so it can run unattended. The popular framing — the "$3,800/week, three-MCP-server" setup of
*eyes + brain + hands* (read the market, reason with an LLM, place orders) — promises that
clerical automation plus an LLM equals income. Our prior reading concluded that framing is
**clerical automation layered on top of an *assumed-already-profitable* strategy**; the
automation is real, the assumed edge is the unexamined part. This project examines that part.

**Pre-registered success bar (decided before looking, to prevent moving goalposts):**
a strategy *passes* only if, **out-of-sample, across multiple liquid coins, net of ~0.5%/side
fees**, it both (a) **beats buy-and-hold** and (b) is **net-positive**. Anything less is not a
deployable edge.

**Guiding principle (operator's standing rule):** with ₹1,100 and a ₹500/order cap, *no
feature makes meaningful money*. Build for safety, learning, and not losing the ₹1,100 — not
alpha. Prove every signal on paper before a single rupee goes live.

---

## 2. System under test

A deterministic, testable trading stack (no LLM in the hot path; ~₹0/day to run):

| Component | File | Role |
|---|---|---|
| Exchange client | `app/engine/coindcx.py` | HMAC-SHA256 signed REST client; public market data + signed balances/orders; retries/backoff; candle pagination past the 1000/call cap |
| Signal | `app/engine/crypto_signal.py` | Pure EMA/RSI regime-filtered signal → side, confidence, stop, target |
| Guarded orders | `app/engine/crypto_trader.py` | The single order path: dry-run guard, value cap, exchange-minimum + lot-step enforcement, audit log, paper-book fill |
| Paper book | `app/engine/crypto_book.py` | Long-only spot book: cash, weighted-avg entry, realised/unrealised PnL, equity series |
| Backtester | `app/engine/crypto_backtest.py` | Replays history through the *same* signal + fee/stop rules; risk-adjusted metrics + buy-and-hold benchmark |
| Walk-forward | `app/engine/crypto_walkforward.py` | Optimise in-sample, score out-of-sample — the honest edge gate |
| Cross-sectional | `app/engine/crypto_xsectional.py` | Relative-strength rotation across the universe |
| Loop / brains | `app/engine/crypto_loop.py`, `scripts/run_*_agent.py` | 24/7 deterministic loop + an LLM (Opus) alternative; both paper-safe |

Everything is unit-tested with CoinDCX fully mocked. The market path is stateless per call; the
paper book is the only persistent state.

---

## 3. Methods

### 3.1 The anti-overfitting protocol

"Keep trying formulas until one backtests well" manufactures false winners (data-snooping). To
avoid fooling ourselves:

1. **Change the *input*, not the formula.** Price-derived indicators (EMA/RSI/MACD) are a
   picked-clean space; a genuinely new hypothesis must use a *different mechanism or data
   source*, not the Nth parameter tweak.
2. **Walk-forward is the only truth-gate.** Grid-search parameters on an in-sample *train*
   slice, then score them on the next *unseen* *test* slice, and step forward. In-sample
   returns are meaningless (rotation showed **+1375% train → −27% test** — textbook overfit
   caught only by walk-forward).
3. **Pre-register the bar** (§1) before looking.
4. **Paper-only until something passes.** Real money never enters the hunt.
5. **Fixed hypothesis list, then stop.** Work the list; if all fail, the evidence-backed
   conclusion is "no deployable edge at this scale," reached having lost ₹0.

### 3.2 The exhaustive risk-adjusted sweep

To avoid leaning on a single dazzling backtest window, every family is evaluated through
**three lenses** on the same coins and windows, net of fees:

1. **Fixed-config full-history backtest** with risk-adjusted metrics (CAGR, Sharpe, Sortino,
   Calmar = CAGR/MaxDD, max-drawdown, volatility, exposure) — median across coins.
2. **Walk-forward out-of-sample** (train 300 / test 90, params re-optimised on past data only)
   — the honest edge gate.
3. **Sub-period thirds** — does a strategy hold across regimes, or is one window luck?

- **Universe:** top-8 most-liquid CoinDCX INR mega-caps, pegged/wrapped excluded
  (BTC, ETH, ZEC, BNB, SOL, TAO, HYPE, BCH; BTC/ETH guaranteed present).
- **Timeframes:** 1d (~2.7y) and 4h (~2y), paged back via `candle_history`. 1h was scoped out
  of walk-forward as prohibitively heavy and the timeframe where fees bite hardest — stated, not
  silently dropped.
- **Fees:** 0.5%/side on both legs.
- Reproduced by `scripts/strategy_report.py`; raw numbers in
  [`robust-strategy-results.json`](robust-strategy-results.json); full tables in
  [`2026-06-18-robust-strategy-report.md`](2026-06-18-robust-strategy-report.md).

### 3.3 Literature cross-check

An adversarially-verified deep-research pass (fan-out web search → claim extraction → 3-vote
refutation, killing any claim ≥2/3 verifiers refuted) tested whether our empirical findings
match the published evidence. Recorded with citations in
[`2026-06-18-strategy-edge-research.md`](2026-06-18-strategy-edge-research.md).

---

## 4. Results — strategy edge

### 4.1 The edge-hunt ledger (walk-forward, net of fees)

| # | Hypothesis | Mechanism | Verdict | Out-of-sample result |
|---|---|---|---|---|
| 1 | EMA9/21 + RSI + EMA50 regime + ATR trailing stop | per-coin momentum | **FAIL** | made money **1/10** coins; avg OOS **−7.9%** vs B&H +0.6% |
| 2 | + MACD / volume confirmation | momentum filters | **FAIL** | did not help; still 1/10 |
| 3 | Mean-reversion (buy oversold, take-profit at mean) | counter-trend | **FAIL** | **2/10**; avg OOS **−4.9%** vs B&H +2.4% |
| 4 | Cross-sectional rotation (hold strongest, rotate) | relative strength | **FAIL** | OOS **−31.4%** vs hold +6.4%; train **+1375%** → test −27% |
| 5 | Low-turnover trend (hold above long EMA, exit on cross) | regime following | **FAIL** | net-positive **2/10**; beats B&H 6/10 *defensively* (sits in cash through bears) but not net-positive |
| 6 | Funding-rate / basis as a directional signal | perp funding (new data source) | **BLOCKED** | no historical funding series exists; we forward-log it (`scripts/log_funding.py`) — untested until weeks accrue |
| 7 | Volatility-regime gating | volatility conditioning | **FAIL** | beat B&H 4/10, net-positive 2/10; one lucky BTC window, cross-section negative |
| 8 | Alternative data (on-chain, sentiment) | non-price external data | **BLOCKED** | needs paid feeds with backtestable history; irrational at ₹1,100 |
| 9 | Dual-EMA crossover — 9/21, 20/55, 50/200 (the classics) | MA crossover | **FAIL** | **The clearest data-snooping lesson.** Fixed daily looked brilliant (9/21 +67% avg, beat B&H 7/7) — but that is hindsight pair-selection in a bear window. Walk-forward (re-pick the pair from past data only): money **2/7**, avg OOS **−12.4%**. On 4h: fixed **−83%**, walk-forward wiped **3/7 coins to −100%** on fees. |

### 4.2 The risk-adjusted sweep (8 coins, 1d, walk-forward — the honest gate)

| Family | net-positive | beats B&H | avg OOS% | avg B&H% |
|---|---|---|---|---|
| trend | 2/8 | 2/8 | −30.0 | +196.5 |
| reversion | 1/8 | 3/8 | +347.3¹ | +196.5 |
| slowtrend | 2/8 | 3/8 | −42.5 | +196.5 |
| volregime | 0/8 | 3/8 | −9.3 | +196.5 |
| emacross | 3/8 | 4/8 | −4.8 | +196.5 |

¹ The reversion "average" is dominated by one explosive compounding window on a newer coin —
median OOS is **−27.9%**. This is noise, not edge, and is flagged as such.

**No family clears the pre-registered bar** (majority net-positive *and* majority beats B&H,
out-of-sample). The fixed-backtest leaderboard *looks* great for crossovers (emacross 20/55:
+207% return, +50% CAGR, best Sharpe) — but that is the hindsight trap: those numbers come from
sitting in cash through a bear market with a pair chosen *after* seeing the outcome. They
evaporate under walk-forward.

The 4h sweep additionally produced **numerical-overflow artifacts** on the youngest coins
(TAO, HYPE) whose launch-window bars compound to absurd magnitudes; these are documented as
noise in the full report, not treated as signal.

### 4.3 The single most important chart we *didn't* get to plot

The pattern repeats across every family and every prior session: **spectacular fixed backtest →
collapse under walk-forward.** Rotation: +1375% → −27%. emacross 9/21: +67% → −12.4%.
slowtrend: +42% → −5.5%. This is the signature of data-snooping, and it is exactly why the
protocol forbids fixed-backtest bragging and demands out-of-sample scoring.

### 4.4 Literature corroboration (independent, same verdict)

- **EMA crossovers collapse OOS.** BTC EMA(18/47): in-sample +116% → OOS **+3.6%**. ETH
  EMA(10/35): +144% → **−9.4%**. (Matches our #1, #9.)
- **"Best of many rules" is a mirage.** White's Reality Check / data-snooping literature: pick
  enough rules and one looks great by luck. (Matches our protocol's reason to exist.)
- **The only durable crypto-TA advantage is risk-adjusted / drawdown avoidance, not raw
  return.** (Matches our slowtrend's defensive-but-not-profitable property.)
- **LLM/agent trading bots are debunked as alpha sources** — most fail to beat buy-and-hold;
  in one survey only **1 of 19** studies even modelled fees. So "Brain B will conjure edge" is
  not supported. (Sources: Hudson–Urquhart; Sullivan–Timmermann–White; Deprez–Frommel;
  Han–Kang–Ryu; FINSABER; StockBench. Full citations in the cited-research doc.)

---

## 5. Results — live-deployment engineering

After concluding "no edge," the operator elected to deploy the **honest** strategy anyway
(buy-and-hold / DCA on BTC + ETH — there is nothing left to validate on paper for pure
holding, and ₹1,100 is acceptable experiment money). The attempt surfaced two real bugs and one
hard external blocker.

### 5.1 Two genuine integration bugs (found, fixed, tested)

Paper mode never exercised the live order endpoint, so these were invisible until go-live:

1. **Lot-step quantization.** The loop passed raw float quantities (e.g. `0.0000188 BTC`).
   CoinDCX requires the quantity rounded to the market's `step` (BTCINR step = `1e-5`).
   **Fix:** `execute_order` now quantizes to the step — *nearest* on a buy, *floor* on a sell
   (never exceed holdings). Also surfaced that 1 BTC step (~₹64) is *below* the ₹100
   `min_notional`, so a BTC order must be ≥2 steps.
2. **Scientific-notation serialization.** Python serializes `0.00002` as `"2e-05"`; CoinDCX's
   JSON parser rejects scientific notation with `400`. **Fix:** `place_order` formats
   quantity/price as plain decimal strings via a `_decimal()` helper.

Both fixes are covered by new tests; the full suite passes.

### 5.2 The hard blocker — public order API is account-gated

With clean code, a permitted key, and a spec-perfect request, **every** order still returned a
contentless `{"code":400,"message":"Invalid request"}`. We diagnosed exhaustively:

| Hypothesis | How tested | Verdict |
|---|---|---|
| Missing trade permission | Dashboard "API allows access to" panel | ❌ Ruled out — *Place Market/Limit Orders* ✓; CoinDCX keys are full-access (no per-key selector exists) |
| Wrong order type | Tried market **and** limit | ❌ Both fail identically |
| Quantity format | Tried sci-notation number, decimal string, decimal number | ❌ All `400` |
| Missing field (`ecode`, etc.) | Compared to live docs **and** reference lib `svamja/coindcx-python` | ❌ Our body matches exactly; `ecode` is margin-only |
| Order too small / min amount | Placed ₹128 **and** ₹470 | ❌ Both fail identically — a size gate would discriminate by size |
| Key/secret integrity in `.env` | Length/charset/whitespace/swap check | ❌ Clean, well-formed (48-hex key, 64-hex secret) |
| Signing / auth / IP | `balances()` (signed) works from this machine | ❌ Auth path proven good |
| **Account can't trade at all** | **Manual UI market buy** | ✅ **Executed — 0.00017 BTC bought.** Account *can* trade. |

The decisive datum: **a manual UI market order executed successfully, but the public
`POST /exchange/v1/orders/create` endpoint rejects every API order**, while signed balance reads
on the same key succeed. This is an **API-order-placement gate specific to the account** — not
a code defect (our request matches CoinDCX's own live docs and their reference library
byte-for-byte), not permissions, not key integrity, not order size. Resolution requires CoinDCX
support / explicit API-trading activation on the account. That is outside what the codebase can
fix, and — given the no-edge conclusion — not worth pursuing further now.

> **Real money touched:** one manual buy of **0.00017 BTC (~₹1,084)** placed via the CoinDCX
> web UI (the operator's own action, to test the account). **Zero rupees** moved via the bot /
> API — every API order attempt was rejected before execution.

---

## 6. Discussion

- **The edge question is settled, negatively, and robustly.** Three independent lines —
  our walk-forward, the three-lens sweep, and the adversarial literature review — converge on the
  same answer: no price/portfolio strategy family delivers out-of-sample, fee-net, cross-coin
  edge at this scale. The wins are inconsistent single windows; the losses are systematic.
- **Fees dominate at small scale.** ₹1,100 × ~1% round-trip = ~₹11/trade. A signal must be
  reliably right by more than that *every* trade. None is. Faster timeframes (4h/1h) make this
  strictly worse — whipsaw × fee drag.
- **The one honest property is defensive.** "Slowtrend" beats buy-and-hold on a majority of
  coins by *sitting in cash through downturns* — it loses less, it does not earn more. That is
  risk reduction, not alpha, and it is the only thing both our data and the literature endorse.
- **The deployable conclusion is boring and correct:** hold/DCA the two mega-caps (BTC, ETH),
  accept you will lag a raw bull run, and pay ₹0 in churn. The bot already defaults to this
  (`crypto_strategy="hold"`).
- **The live blocker is orthogonal to the edge result.** Even with a working order API, the
  strategy verdict would be unchanged. The API gate simply means the bot cannot *act*
  autonomously on this account without CoinDCX enabling API order placement.

---

## 7. Conclusion

**No deployable trading edge exists for a retail bot at ₹1,100 on CoinDCX INR spot, net of
fees — reached having lost ₹0 to the strategy hunt.** The honest use of this stack is as a
**risk-controlled hold/DCA platform and a learning/research artifact**, not an income stream.
We are parking the project here, fully documented.

**What would have to change to reopen it** (per protocol rule 1 — a genuinely new mechanism
*and* obtainable data):
- Funding-rate-as-signal, once enough forward-collected history accrues
  (`data/crypto/funding.jsonl`) to walk-forward it honestly.
- A free, backtestable alternative-data source (on-chain flows, exchange net-flows) — none
  currently exists for free at this scale.
- Materially more capital, where fee drag stops dominating and risk-adjusted/defensive
  properties become economically meaningful.

And operationally: **CoinDCX support must enable API order placement** for the account before
any autonomous live trading is even mechanically possible.

---

## 8. Reproducibility

```bash
uv sync                                              # Python 3.14, deps from uv.lock
uv run pytest                                        # full suite, CoinDCX mocked

# Edge gate (the honest test), per family, across coins, net of fees:
uv run python scripts/run_walkforward.py --top 10 --mode trend
uv run python scripts/run_walkforward.py --top 10 --mode reversion
uv run python scripts/run_walkforward.py --top 10 --mode slowtrend
uv run python scripts/run_walkforward.py --top 10 --mode volregime
uv run python scripts/run_walkforward.py --top 10 --mode emacross
uv run python scripts/run_rotation.py     --top 10

# The exhaustive risk-adjusted sweep (regenerates the robust report + JSON):
uv run python scripts/strategy_report.py --top 8 --intervals 1d 4h
```

**Artifacts:**
- This report — `docs/research/2026-06-18-final-experiment-report.md`
- Full sweep tables — `docs/research/2026-06-18-robust-strategy-report.md` (+ `robust-strategy-results.json`)
- Edge-hunt ledger — `docs/research/edge-hunt-ledger.md` (+ `edge-results.json`)
- Cited literature review — `docs/research/2026-06-18-strategy-edge-research.md`
- Feature/architecture research — `docs/research/2026-06-17-feature-research.md`

---

## 9. Limitations & threats to validity

- **History depth.** CoinDCX caps candles at 1000/call; daily history is ~2.7y, 4h ~2y. We
  paginate, but the windows still span mostly one macro regime (a broad drawdown). A full
  bull-cycle re-test could change *magnitudes* (not, we expect, the direction — the literature
  agrees across regimes).
- **Numerical artifacts on young coins.** TAO/HYPE launch-window bars produce overflow-scale
  compounding on 4h; flagged and excluded from interpretation, but they show the fragility of
  return-based metrics on thin history.
- **Survivorship / universe.** We test the *currently* most-liquid coins; coins that delisted
  are absent. This biases *toward* strategies looking better, not worse — so it strengthens the
  negative result.
- **Single venue, single quote.** CoinDCX INR spot only. Other venues/quotes/fees may differ;
  the fee-drag argument, however, generalises to any retail-scale account.
- **The live blocker is unresolved**, so end-to-end autonomous execution was never demonstrated
  on this account — only the order *path* (proven correct against spec) and the *account's*
  ability to trade (proven via manual UI).

---

## 10. What we'd tell the next person

1. **Write the protocol before the code.** The pre-registered bar and walk-forward gate are the
   only reasons we didn't fool ourselves into "deploying" a +1375% rotation that was −27% live.
2. **A great fixed backtest is the default, not the exception.** Assume it's hindsight until
   walk-forward says otherwise.
3. **Model fees from line one.** At small capital they are the dominant term, not a footnote.
4. **Negative results are results.** This repo cost ₹0 in strategy losses and produced a
   durable, defensible "no." That is a successful experiment.
5. **Smoke-test the live path early** — paper mode hides real integration bugs (lot steps,
   serialization, account gates). Better to learn them on a ₹128 test than a full balance.

*— Parked 2026-06-18. The platform remains runnable, paper-safe, and fully tested.*
