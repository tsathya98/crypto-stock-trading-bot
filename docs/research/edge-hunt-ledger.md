# Edge-Hunt Ledger

The living record of our search for a **real, deployable trading edge** — what's been
tested, the verdict, and what's queued. Driven by the **`edge-hunt` skill**
(`.claude/skills/edge-hunt/SKILL.md`). Read this before proposing or testing a strategy so
we don't re-test dead ends or fool ourselves.

## The protocol (non-negotiable — this is what keeps us honest)

"Keep trying formulas until one backtests well" **manufactures false winners** (data-snooping):
try enough, and one looks great by luck, then dies on real money. To avoid that:

1. **Change the *input*, not the formula.** Price-derived indicators (EMA/RSI/MACD) are a
   picked-clean space (see #1–#4 below). New hypotheses must use a *different mechanism or
   data source*, not the Nth parameter tweak.
2. **Pre-register the bar before looking:** a hypothesis PASSES only if, **out-of-sample,
   across ≥10 coins, net of fees (~0.5%/side)**, it both (a) **beats buy-and-hold** and
   (b) is **net-positive**. Decided up front so the goalposts can't move.
3. **Walk-forward is the only truth-gate.** Optimise params on an in-sample slice, score on
   the next *unseen* slice (`crypto_walkforward` / `crypto_xsectional`). In-sample returns are
   meaningless — only out-of-sample (OOS) counts.
4. **Paper-only until something PASSES.** Real money never enters the hunt. Even after a PASS,
   the first live step is a ₹50 plumbing test, never the full ₹1,100.
5. **Fixed hypothesis list, then stop.** Work the queued list below. If all fail, the
   evidence-backed conclusion is "no deployable edge at this scale" — and we stop, having lost ₹0.

Honest odds (stated up front): finding a real edge is *low-probability*; and even a real
statistical edge may be **unharvestable at ₹1,100 net of ~1% round-trip fees**. Both are wins to
*know* — both cost nothing on paper.

## Ledger

| # | Hypothesis | Mechanism / input | Tool | Verdict | Out-of-sample result |
|---|---|---|---|---|---|
| 1 | EMA9/21 + RSI + EMA50 regime + ATR trailing stop | per-coin momentum timing | `run_walkforward.py --mode trend --top 10` | **FAIL** | made money **1/10** coins; avg OOS **−7.9%** vs B&H +0.6% |
| 2 | + MACD / volume confirmation | momentum filters | (toggled in the trend grid) | **FAIL** | did not help; still 1/10 |
| 3 | Mean-reversion (buy oversold dips, take-profit at mean) | counter-trend timing | `run_walkforward.py --mode reversion --top 10` | **FAIL** | made money **2/10**; avg OOS **−4.9%** vs B&H +2.4% |
| 4 | Cross-sectional rotation (hold strongest coins, rotate) | relative strength across coins | `run_rotation.py --top 10` | **FAIL** | OOS **−31.4%** vs universe-hold +6.4%; train **+1375%** → test −27% (textbook overfit, caught by walk-forward) |
| 5 | Low-turnover trend (hold above long EMA, exit on cross, no trailing stop) | minimal-turnover regime following | `run_walkforward.py --mode slowtrend` | **FAIL** | daily: net-positive **2/10**, avg OOS **−10.1%** vs B&H −5.0% (beats B&H 6/10 *defensively* — sits in cash through bears, loses less — but not net-positive); 4h whipsaws (PAXG/XAUT churned 80+ trades to −86%) |
| 6 | Funding-rate / basis as a directional signal | perp funding (different *data source*) | `scripts/log_funding.py` (forward-collecting) | **BLOCKED → collecting** | no historical funding series exists; **as of 2026-06-17 we forward-log the real-time snapshot** to `data/crypto/funding.jsonl` (`client.funding_rates()`). Schedule it ~every 4h; once ~weeks of history accumulate, walk-forward funding-as-signal for real. Until then it stays unverified — **no deploying on it** |
| 7 | Volatility-regime gating (trade only when ATR/price ≤ ceiling) | volatility conditioning variable | `run_walkforward.py --mode volregime` | **FAIL** | 4h: beat B&H **4/10**, net-positive **2/10**, avg OOS **−9.0%** vs +2.5% (BTC's +84% is one lucky window; cross-section negative) |
| 8 | Alternative data (on-chain flows, exchange net-flows, social sentiment) | non-price external data | — | **BLOCKED (data)** | requires external/paid feeds with backtestable history; irrational to subscribe at ₹1,100 capital |
| 9 | Dual-EMA crossover — **9/21, 20/55, 50/200** (H4 + daily, the classics) | moving-average crossover trend-following | `benchmark_strategies.py` + `run_walkforward.py --mode emacross` | **FAIL** | **The clearest data-snooping lesson yet.** Fixed *daily* backtest looked brilliant — emacross 9/21 **+67% avg**, beat B&H **7/7** — but that is hindsight (I picked the pair *knowing* it won this −50% bear window). Walk-forward (re-pick the pair from past data only, daily): made money **2/7**, avg OOS **−12.4%** vs B&H +7.5%. On **4h over 2 years** the same crossovers are whipsawed to death by fees: fixed **−83% avg**, walk-forward wiped **3/7 coins to −100%** (one XRP window compounded to a fake +887,000% — pure noise). Crossover lag + ~1% round-trip fee drag = no robust OOS edge. |

**Standing verdict (2026-06-18): the fixed hypothesis list is exhausted — no hypothesis cleared the bar.**
Seven price/portfolio families (now including the classic EMA crossovers #9) were walk-forwarded out-of-sample,
net of fees; **all seven FAIL** to be both net-positive and beat buy-and-hold. The two remaining queued ideas
(funding-rate, alternative data) are **data-blocked** — the free CoinDCX spot/futures API gives no backtestable
history for them, and buying a data feed is irrational at this capital. Per protocol rule 5, **we stop here**:
the evidence-backed conclusion is **no deployable edge at this scale**, reached having lost ₹0. Independently
corroborated by the literature review in [2026-06-17-edge-verdict.md](2026-06-17-edge-verdict.md). The bot
stays on paper (`CRYPTO_DRY_RUN=true`) as a risk-controlled platform. A fresh **skeptical
literature sweep (2026-06-18)** independently reaches the same verdict and is recorded with
citations in [2026-06-18-strategy-edge-research.md](2026-06-18-strategy-edge-research.md):
academic studies find EMA crossovers collapse out-of-sample (BTC EMA 18/47 116%→3.6%, ETH EMA
10/35 144%→**−9.4%** OOS), the "best of many rules" is a data-snooping mirage (White's Reality
Check), and the *only* durable crypto-TA advantage is **risk-adjusted/drawdown-avoidance, not
raw return** — exactly our slowtrend property. LLM/agent bots are debunked as alpha sources
(most fail to beat buy-and-hold; 1/19 studies even modelled fees), so **Brain B will not conjure
edge** either.

The EMA-crossover test (#9) is worth keeping front-of-mind because it is the **most seductive trap**: on a
single daily window a crossover can look like a 60%+ winner that beats holding on every coin — and it is
entirely an artefact of choosing the pair after seeing the result, in a market that happened to fall. The
moment you (a) re-choose the pair from past data only or (b) move to a faster timeframe where fees bite, the
"edge" turns negative. This is exactly why the protocol forbids fixed-backtest bragging and demands
walk-forward.

One honest, useful by-product: **#5 slowtrend is defensively better than holding** (it beat buy-and-hold on
6/10 coins by going to cash in downtrends) — it just doesn't manufacture positive expectancy after fees. That
is a *risk-reduction* property, not alpha.

### Robustness check (2026-06-17): bigger universe + longer windows — verdict holds
Re-ran every testable mode on the **top 20** liquid coins over **4h / 2000 bars (~11 months), train 500 /
test 150**. The FAIL is not a small-sample artefact — it gets *firmer* with more data:

| Mode | Beat B&H | Net-positive | Avg OOS | Avg B&H |
|---|---|---|---|---|
| trend | 9/20 | **1/20** | −14.3% | +4.5% |
| slowtrend | 4/20 | **2/20** | −27.1% | +4.5% |
| reversion | 11/20 | **7/20** | −4.0% | +4.5% |
| volregime | 11/20 | **3/20** | −4.3% | +4.5% |
| rotation | — | no | −2.5% | +0.2% (universe-hold) |

A wider universe pulls in more flat/choppy assets (PAXG, XAUT, USDT) that whipsaw the trend modes harder
(slowtrend worsened to −27%). Reversion is the "least bad" (7/20 net-positive) but still net-negative on
average and loses to simply holding. **No mode clears the pre-registered bar at any scale tested.**

## Queue: exhausted (one item now forward-collecting)

All eight queued hypotheses are resolved: #1–#5 and #7 **tested (all FAIL)**; #8 **data-blocked**; #6
**reopened as forward-collection** — we can't backtest funding without history, so we started logging it
(`scripts/log_funding.py`) to build that history honestly. The only legitimate way to keep the hunt alive
without data-snooping is exactly this: collect a *new data source* forward, then test it once enough exists.

To re-open any other line, a hypothesis must clear rule 1 (a genuinely different mechanism or data source)
**and** be backtestable on data we can actually obtain for free — not the Nth price-indicator tweak. If a
future hypothesis ever returns a PASS, do **not** deploy: escalate to a deeper purged out-of-sample test
first, then a ₹50 live plumbing test, never the full balance.

### Next action when funding history has accumulated (~weeks)
Read `data/crypto/funding.jsonl`, align each market's funding series to its candles, and walk-forward a
signal that biases long exposure by the funding sign/percentile (crowd-positioning sentiment — *not*
arbitraging the carry). Apply the same pre-registered bar. Add a ledger row with the verdict.

## Project parked (2026-06-18)

Two final pieces close the hunt; full write-up in
[`2026-06-18-final-experiment-report.md`](2026-06-18-final-experiment-report.md).

**1. Exhaustive risk-adjusted sweep — verdict holds.** Ran every family through three lenses
(fixed-config, walk-forward OOS, sub-period thirds) on the top-8 liquid INR mega-caps over 1d (~2.7y)
and 4h (~2y), net of fees, scored on CAGR/Sharpe/Sortino/Calmar/MaxDD — not just raw return
(`scripts/strategy_report.py`; tables in [`2026-06-18-robust-strategy-report.md`](2026-06-18-robust-strategy-report.md)).
**No family clears the pre-registered bar out-of-sample.** Crossovers top the *fixed* leaderboard
(emacross 20/55: +207% return) purely by hindsight in a bear window; they collapse under walk-forward.
The only honest property remains *defensive* (better Calmar/MaxDD by sitting in cash), not alpha —
exactly the literature's prediction.

**2. Controlled go-live attempt — blocked by CoinDCX, not by us.** Deployed the honest strategy
(hold/DCA on BTC+ETH). The attempt found and fixed **two real integration bugs** that paper mode hid —
lot-step quantization and scientific-notation serialization (both now in `execute_order`/`place_order`,
tested). But every API order returns a contentless `400 "Invalid request"`, while **balance reads and
manual-UI trading both work** (a manual 0.00017 BTC buy executed). Diagnosed exhaustively: our request
matches CoinDCX's live docs *and* the `svamja/coindcx-python` reference library byte-for-byte; the key
shows order permissions; key integrity, order type, quantity format, and order size are all ruled out.
The conclusion is an **account-level gate on the public order endpoint** — requires CoinDCX support /
API-trading activation, outside what the code can fix. **Zero rupees moved via the bot.**

**Standing conclusion: no deployable edge at this scale, reached having lost ₹0 to the hunt.** The repo
is parked as a paper-safe, fully-tested research platform + hold/DCA tool. Reopen only per rule 1
(a genuinely new mechanism *and* obtainable free data) — funding-rate-as-signal once enough forward-logged
history accrues is the one live candidate.
