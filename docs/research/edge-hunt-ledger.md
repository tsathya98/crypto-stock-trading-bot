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

**Standing verdict (2026-06-17): the fixed hypothesis list is exhausted — no hypothesis cleared the bar.**
Six price/portfolio families were walk-forwarded out-of-sample, net of fees, across a 10-coin universe;
**all six FAIL** to be both net-positive and beat buy-and-hold. The two remaining queued ideas (funding-rate,
alternative data) are **data-blocked** — the free CoinDCX spot/futures API gives no backtestable history for
them, and buying a data feed is irrational at this capital. Per protocol rule 5, **we stop here**: the
evidence-backed conclusion is **no deployable edge at this scale**, reached having lost ₹0. Independently
corroborated by the literature review in [2026-06-17-edge-verdict.md](2026-06-17-edge-verdict.md). The bot
stays on paper (`CRYPTO_DRY_RUN=true`) as a risk-controlled platform.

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
