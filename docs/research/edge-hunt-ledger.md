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

**Standing verdict (2026-06-17): no hypothesis has cleared the bar.** Every price-signal family
tested loses out-of-sample, net of fees, across a 10-coin universe. Independently corroborated by
the literature review in [2026-06-17-edge-verdict.md](2026-06-17-edge-verdict.md). The bot stays
on paper (`CRYPTO_DRY_RUN=true`).

## Queued (not yet tested) — structurally different, in priority order

5. **Low-turnover trend-following** — the one family the literature says survives *gross*; test at
   minimal trade frequency so ~1% fees don't eat it (long lookback, rare rebalances).
6. **Funding-rate / basis as a directional signal** — perp funding as crowd-positioning sentiment
   (the one genuinely large crypto effect), used to bias long exposure — *not* arbitraging it.
7. **Volatility-regime gating** — only deploy in volatility regimes where edge has historically existed.
8. **Alternative data** (harder access) — on-chain flows, exchange net-flows, or social sentiment;
   the literature locates surviving edge *outside* price-derived TA.

When a hypothesis is tested, add a ledger row (with its OOS numbers and PASS/FAIL) and, on a PASS,
do **not** deploy — escalate to a deeper out-of-sample / purged test first.
