# Strategy-Edge Research — Literature vs. Our Backtests (2026-06-18)

A deep, skeptical literature sweep (21 sources, 25 claims adversarially verified, 5 killed)
run to answer: **do systematic crypto strategies — especially the EMA crossovers — have real
out-of-sample edge net of fees, and which family is least likely to be a dead end?** It is
paired here with our own walk-forward + benchmark results so the two can be checked against
each other. They agree.

## Headline

Simple deterministic TA — **especially the EMA-crossover family (dual-EMA like 20/55,
golden/death cross 50/200, fast H4 crosses)** — does **not** show reliable out-of-sample,
net-of-fee edge on liquid crypto once curve-fitting and data-snooping are controlled for.
This is exactly what our own tests found. The single durable advantage the rigorous
literature concedes to crypto TA is **risk-adjusted (drawdown avoidance), not raw return** —
which matches our "slowtrend is defensive-only" result precisely.

## What the literature says (verified findings, with sources)

1. **EMA crossovers collapse out-of-sample.** A study on BTC/ETH (2017–2023, *with* slippage +
   commission) found top in-sample rules fail OOS: best BTC EMA 18/47 went 116% in-sample →
   insignificant **3.6% OOS**; best ETH EMA 10/35 went 144% in-sample → **−9.4% OOS**, the
   authors attributing any apparent OOS gain to chance. Corroborated by 2025 walk-forward
   studies finding EMA rules merely *match* buy-and-hold OOS.
   — pubs.sciepub.com/jfe/11/4/2 ; arxiv.org/html/2511.00665v1
   *(Caveat: the sciepub journal is low-tier/possibly predatory and uses a single split, not
   rolling walk-forward — but its BTC/ETH numbers are independently corroborated.)*

2. **Across 69 MA/breakout rules (BTC/ETH/XRP/LTC/BCH, 2016–2021), they beat buy-and-hold only
   for some alts (ETH/XRP/LTC), and the best BTC breakout rule went *negative* in walk-forward**
   ("may not be profitable to trade using technical analysis out-of-sample").
   — Hudson & Urquhart, sciencedirect S1042443122000816 ; centaur.reading.ac.uk/85715

3. **The "best backtested rule" is a statistical mirage** unless you correct for data-snooping
   across the *whole* rule universe (White's Reality Check). The best of many rules is inflated
   by the number searched and shows no superior post-sample performance.
   — Sullivan, Timmermann & White (1999), kevinsheppard.com/.../Sullivan_Timmermann_White.pdf

4. **The only durable crypto-TA edge is risk-adjusted, not raw return.** Hudson-Urquhart
   (14,919 rules): only a small minority beat B&H on raw return, but substantially more beat it
   on Sortino/Calmar — the advantage is *drawdown avoidance*. Deprez-Frommel (75,360 rules, BTC,
   realistic costs + multiple-hypothesis control): rules can beat B&H OOS "**especially from a
   risk-return perspective**" — the qualifier signals raw-return outperformance is weak.
   — sciencedirect S1059056024003010

5. **Momentum is only partially alive and dies at retail fees.** Time-series momentum posted
   Sharpe 1.51 — but net of only **15 bps**/trade; "many momentum portfolios are liquidated
   [or] earn insignificant profits" under realistic costs. At our **50 bps/side** the surviving
   edge shrinks or vanishes.
   — Han, Kang & Ryu (2024), acfr.aut.ac.nz/.../Time_Series_and_Cross_Sectional_Momentum...

6. **LLM/agent trading bots do not reliably beat buy-and-hold.** FINSABER (20 yrs, 100+ symbols):
   reported LLM advantages "deteriorate significantly" under broader cross-section/longer
   horizon; regime-dependent failure (too conservative in bull, too aggressive in bear).
   StockBench (contamination-free): "most models struggle to outperform the simple buy-and-hold
   baseline." The literature is contaminated by survivorship/data-snooping and **temporal
   lookahead/pretraining leakage**, and of 19 LLM-trading-agent studies only **1** modeled
   transaction costs. → The retail "MCP eyes+brain+hands / $3,800-a-week" claim is **clerical
   automation atop an assumed-profitable strategy, not demonstrated edge**.
   — arxiv 2505.07078 ; arxiv 2510.02209 ; openreview fn9cJkB86T ; arxiv 2605.19337
   *(Caveat: this strongest LLM evidence is on US equities; the mechanism plausibly transfers to
   crypto but is not directly demonstrated on BTC/ETH.)*

### Claims that were *refuted* during verification (kept for honesty)
- "TA outperformance is concentrated in bubble periods" — **refuted (0-3)**.
- "BTC has no OOS predictability while alts do" — **refuted (1-2)**; don't treat BTC as special.
- "MA breakeven cost is ~50 bps" — **refuted (0-3)**; don't rely on precise breakeven figures.
- "Time-series momentum is strong while cross-sectional is weak" — **refuted (0-3)**; don't rank them.

## How this matches our own results (edge-hunt ledger)

| Literature finding | Our empirical result |
|---|---|
| EMA crossover: huge in-sample, collapses OOS | emacross 9/21 daily: **+67% fixed-backtest → −12.4% walk-forward** (#9) |
| Faster timeframe → fees dominate | emacross **4h** over 2y: fixed −83%, walk-forward wiped 3/7 coins to −100% |
| Best-of-many-rules is data-snooping | We refused to report the +67%; walk-forward killed it (same as rotation +1375%→−27%) |
| Only durable edge is drawdown avoidance, not alpha | **slowtrend** beats B&H defensively (cash in bears) but is **not net-positive** (#5) |
| Momentum dies at retail fees | trend/momentum modes net-negative OOS at 0.5%/side across all scales (#1, #2) |
| LLM bots don't conjure edge | Brain B shares one paper book and the same edgeless signal space — no independent alpha |

## Decision

- **Raw-return edge at ₹1,100 / 0.5%-per-side: a dead end.** Confirmed both empirically and by
  the rigorous literature. Stop hunting for a price-indicator formula that "beats the market."
- **The one direction that is *not* a dead end** (per the literature's own surviving result) is a
  **risk-adjusted / drawdown-managed** framing — evaluated on Sharpe/Sortino/Calmar/max-drawdown,
  not raw return — tested under strict walk-forward with realistic costs. Expect *lose-less-in-
  crashes*, **not** market-beating alpha. Our slowtrend already shows this property.
- **Practical posture is unchanged:** stay on paper / hold-DCA on the big coins. If we ever want
  the bot to "do something," the honest version is **drawdown-managed holding** (hold the mega-
  caps, step to cash only on a slow regime break), accepting it will usually lag a raw bull run.
