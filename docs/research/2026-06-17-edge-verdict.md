# Does this bot have a trading edge? — Verdict (2026-06-17)

**TL;DR — No.** Two independent lines of evidence converge: our own walk-forward
testing across 10 coins, and a deep review of the rigorous academic + practitioner
literature. Simple technical-analysis signals (EMA/RSI/MACD, momentum, mean-reversion)
have **no exploitable out-of-sample edge** in liquid crypto once realistic fees are
applied — and the disadvantage is *worst* at tiny capital (~₹1,100 / ~$13). The bot is
a genuinely good 24/7 paper-trading + risk-control system; it is **not** a money-maker.
**Decision: keep it on paper. Do not risk real capital expecting profit.**

---

## 1. What we measured ourselves (walk-forward, out-of-sample)

We built a walk-forward harness (`app/engine/crypto_walkforward.py`): on each rolling
window it optimises the signal parameters on an in-sample *train* slice, then scores the
chosen parameters on the next, **unseen** *test* slice, and compounds the out-of-sample
test results. This is the honest version of "simulate over a year" — it cannot overfit
to the test data because the parameters never see it.

Tested across the **10 most-liquid INR coins**, daily candles (~1 year), net of a
0.5%/side fee:

| Strategy | Made money | Beat buy-and-hold | Avg OOS return | Avg buy-and-hold |
|---|---|---|---|---|
| **Momentum** (EMA9/21 + RSI + EMA50 regime, ATR trailing stop) | **1/10** | 6/10 | **−7.9%** | +0.6% |
| **Mean-reversion** (buy oversold dips, take-profit at the mean) | **2/10** | 7/10 | **−4.9%** | +2.4% |

Adding MACD and volume confirmations to momentum did not help. Flipping the entire entry
logic to mean-reversion (the opposite hypothesis) moved the result from "clearly failing"
to "still failing, slightly slower." The "beats buy-and-hold" cases win only by *losing
less* in crashes (defensive risk-control working), not by generating profit. The handful
of per-coin winners (e.g. ZEC, TAO) are small-sample and coin-specific, not a repeatable
edge.

**Conclusion:** the problem is not *which* direction we trade — it is that simple
indicator strategies on liquid coins have no edge to exploit at this scale.

---

## 2. What the literature says (deep research, 22 primary sources, fact-checked)

A fan-out review (5 search angles → 22 sources → 25 claims adversarially verified, 23
confirmed / 2 refuted) reached the same conclusion from first principles.

### Deterministic strategies — mostly dead ends, one narrow survivor
- **Trend-following (time-series momentum)** has the strongest academic support, **but
  most momentum profits lose statistical significance once transaction costs and realistic
  execution are imposed.** Cross-sectional / relative-strength momentum is weak.
  — Han, Kang & Ryu (2024), *Time-Series and Cross-Sectional Momentum in the Cryptocurrency
  Market under Realistic Assumptions*, [SSRN 4675565](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4675565).
- **The equity "factor zoo" does not carry over to crypto** — "just two to three factors
  eliminate all significant portfolio alphas" across 36 predictors.
  — Mercik, Zaremba & Demir (2026), *Crypto Factor Zoo*, [IRFA S1057521926000645](https://www.sciencedirect.com/science/article/abs/pii/S1057521926000645).
- **Crypto's risk-adjusted performance ≈ equities**; the large raw returns are explained by
  ~10× higher volatility — i.e. compensated risk, not free alpha.
  — Borri, Liu, Tsyvinski & Wu, *Cryptocurrency as an Investable Asset Class*, [arXiv 2510.14435](https://arxiv.org/pdf/2510.14435).
- **Mean-reversion / RSI / Bollinger / public bot strategies:** no durable support. Most
  public strategies are poor performers; impressive backtests are not achievable in practice.
  — Freqtrade official docs, [strategy-101](https://www.freqtrade.io/en/stable/strategy-101/).
- **Funding-rate / basis carry** is the one genuinely large effect (>40%/yr) — but it is
  **not riskless**: it persists *because* limits-to-arbitrage (regulatory/margin frictions,
  liquidation risk) stop it being closed, and **only ~40% of cross-exchange/funding
  opportunities are net-positive after costs**. It requires perps + multiple exchanges +
  real capital, so it is structurally unreachable from ₹1,100 spot.
  — Schmeling, Schrimpf & Todorov, *Crypto Carry* (BIS WP 1087 / Mgmt Science 2024), [CEPR VoxEU](https://cepr.org/voxeu/columns/crypto-carry-market-segmentation-and-price-distortions-digital-asset-markets);
  Zhivkov (2026), *The Two-Tiered Structure of Cryptocurrency Funding Rate Markets*, [MDPI 14(2):346](https://www.mdpi.com/2227-7390/14/2/346).

### LLM / agent-based trading — the clearest dead end
- **"Profit mirage":** backtested LLM alpha "evaporates once the model's knowledge window
  ends, because of inherent information leakage… almost every published LLM-based agent
  fails to beat a random baseline once its knowledge cutoff is passed."
  — Li et al. (2025), *Profit Mirage*, [arXiv 2510.07920](https://arxiv.org/pdf/2510.07920).
- Under bias-mitigated evaluation (20 yrs, 100+ symbols incl. delisted), LLM agents produce
  **no statistically significant alpha (all p > 0.34)** and **lose to plain buy-and-hold**
  (B&H Sharpe 0.703 vs FinAgent 0.241). Reported advantages are a methodological artifact.
  — Li, Kim, Cucuringu & Ma, *FINSABER* (KDD 2026), [arXiv 2505.07078](https://arxiv.org/pdf/2505.07078).
- **Five evaluation biases** (look-ahead, survivorship, overfitting, transaction-cost
  neglect, regime-shift blindness) are severe enough to **reverse the sign of reported
  returns** (e.g. FinMem MSFT +23% → −22% under a defensible window with costs).
  — *Toward Reliable Evaluation of LLM-Based Financial Multi-Agent Systems* (2026), [arXiv 2603.27539](https://arxiv.org/pdf/2603.27539).
- LLM edge is **regime-dependent** (agents underperform passive baselines in downturns), and
  strong financial reasoning does **not** translate into trading skill.
  — *StockBench* (2026), [arXiv 2510.02209](https://arxiv.org/html/2510.02209v2).

### The retail "MCP eyes + brain + hands / $3,800-a-week" setup
- **No rigorous source verifies the $3,800/week figure — treat it as marketing.** Durable
  edge lives in **execution, cost control, risk sizing, regime-awareness and infrastructure
  — not in the signal-generation or LLM-reasoning layer.** The MCP automation is clerical
  orchestration on top of an *assumed-already-profitable* strategy; it does not create alpha.
  At ~$13 capital, fees, minimum order sizes, and slippage dominate.
  — Synthesis across the sources above (medium confidence; the specific claim is unverified).

### Two claims that were *refuted* during verification (do not cite)
- That liquidity variables (turnover volatility, bid-ask spreads) are *the* dominant crypto
  return predictors — refuted 1-2.
- A specific "Kimi-K2 LLM returned 1.9% vs 0.4% buy-and-hold" number — refuted 0-3.

### Caveats
Most LLM-trading evidence is from equities (S&P 500 / NASDAQ-100); the bias arguments are
asset-class-agnostic but crypto generalisation is inference. The deterministic findings rest
on recent working papers (some 2026-dated, not all peer-reviewed). Carry magnitudes are
regime-dependent. No study directly measured trading economics at ~₹1,100 capital — that
conclusion is extrapolation from fee/minimum/slippage structure.

---

## 3. Why "the bot is better than me" does not imply profit

The bot does not trade against its operator; it trades against the market — the aggregate of
millions of other 24/7 bots, funds, and HFT firms using the same public formulas (and better
private ones), with faster execution, lower fees, and vastly more capital. Being better than a
single manual retail trader is true and irrelevant.

- **24/7 uptime is table stakes, not an edge** — every competitor is also 24/7.
- **"SOTA / proven formula" ≠ "profitable formula."** EMA/RSI/MACD are proven *popular*; the
  more public and standard a signal is, the more it is already priced in.
- **Profit = Edge × Execution.** The bot beats a human on Execution (no FOMO/panic, instant
  stops) — but we measured Edge ≤ 0, and anything × 0 = 0. Flawless 24/7 execution of a
  no-edge strategy loses money *reliably*.

---

## 4. Decision

- **Keep the bot on paper** (`CRYPTO_DRY_RUN=true`). Do not risk real capital on EMA/RSI-class
  signals at ₹1,100 spot — the measured expectation is a slow bleed to fees.
- **Reframe the win:** this is a robust 24/7 paper-trading + risk-control + backtest/walk-forward
  platform, and the walk-forward harness *correctly refused to greenlight real money*. That is
  the most valuable outcome — it protected the capital.
- **If edge-hunting continues**, the only intellectually honest paths are (a) a *different,
  non-price data source* (on-chain flows, order-book microstructure, funding/basis) tested under
  purged walk-forward, or (b) the carry trade with futures + adequate capital. Neither is viable
  at ₹1,100 spot, and most attempts fail. Treat further work as paid education, not expected income.

---

*Method: walk-forward (`scripts/run_walkforward.py --mode {trend,reversion} --top 10`) +
a fact-checked deep-research review (5 angles, 22 primary sources, 25 claims verified, 23
confirmed). Generated 2026-06-17.*
