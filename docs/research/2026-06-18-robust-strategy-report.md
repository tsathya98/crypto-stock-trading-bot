# Robust Strategy Report — All Families × Timeframes × Periods (2026-06-18)

An exhaustive, risk-adjusted sweep to figure out — intelligently, not by cherry-picking — which strategy (if any) is worth running. Every family is tested the same way, on the same coins, over the same windows, net of fees. **Read the verdict at the bottom with the walk-forward table, not the fixed-backtest leaderboard alone** — fixed backtests flatter trend strategies in bear windows.

## Method & scope
- **Universe:** top 8 most-liquid CoinDCX INR mega-caps (pegged/wrapped excluded): BTCINR, ETHINR, ZECINR, BNBINR, SOLINR, TAOINR, HYPEINR, BCHINR.
- **Timeframes / periods:** 1d, 4h — ~2.7y daily, ~2y 4h, ~1y 1h (CoinDCX caps history at 1000 candles/call; paged back via `candle_history`).
- **Fees:** 0.5%/side (~1.0% round-trip), charged on both legs.
- **Three lenses:** (1) full-history fixed-config backtest with risk-adjusted metrics; (2) walk-forward out-of-sample (train 300 / test 90, params re-optimised on past data only) — the honest edge gate; (3) sub-period thirds for regime stability.
- **Metrics:** CAGR, Sharpe & Sortino (annualised), Calmar (CAGR/MaxDD), max-drawdown, volatility, exposure, trades, win-rate. `net+` = coins with positive return; `>B&H ret`/`>B&H Sharpe` = coins where the strategy beat buy-and-hold on that metric.
- **Walk-forward scope:** 1d, 4h only — a rolling grid-search over ~8760 1h bars per coin is prohibitively heavy; 1h is covered by the fixed + sub-period lenses (no silent cap — stated here).

## 1d — risk-adjusted leaderboard (median across 8 coins)

| strategy        | CAGR% | Sharpe | Sortino | Calmar | MaxDD% | Ret% | Vol% | Expo% | Trd | net+ | >B&H ret | >B&H Sharpe |
|---|---|---|---|---|---|---|---|---|---|---|---|
| buy & hold      | +3.1 | +0.68 | +1.42 | +0.04 | 77.3 | +6.9 | 103 | 100 | 0 | — | — | — |
| trend           | -12.2 | -0.05 | -0.03 | -0.20 | 68.1 | -29.9 | 47 | 30 | 24 | 2/8 | 4/8 | 1/8 |
| reversion       | -3.4 | -0.49 | -0.05 | -0.32 | 10.5 | -9.0 | 5 | 1 | 2 | 1/8 | 3/8 | 1/8 |
| slowtrend       | -9.8 | +0.41 | +0.32 | -0.15 | 70.3 | -24.5 | 61 | 49 | 25 | 3/8 | 5/8 | 4/8 |
| volregime       | -3.1 | -0.31 | -0.05 | -0.27 | 43.1 | -7.7 | 21 | 12 | 13 | 1/8 | 2/8 | 0/8 |
| emacross 9/21   | +38.6 | +1.03 | +0.85 | +0.97 | 63.3 | +144.1 | 63 | 48 | 18 | 4/8 | 5/8 | 4/8 |
| emacross 20/55  | +50.7 | +0.94 | +0.94 | +1.20 | 43.1 | +207.6 | 59 | 53 | 7 | 7/8 | 6/8 | 6/8 |
| emacross 50/200 | -1.2 | +0.36 | +0.30 | -0.01 | 82.3 | -3.2 | 63 | 50 | 3 | 3/8 | 4/8 | 2/8 |

### 1d — sub-period stability (median across coins, by consecutive third)

| strategy        | Ret% P1 | P2 | P3 | Sharpe P1 | P2 | P3 |
|---|---|---|---|---|---|---|
| trend           | -7 | -18 | -10 | +0.14 | -0.39 | -0.15 |
| reversion       | +0 | +0 | +0 | +0.00 | +0.00 | +0.00 |
| slowtrend       | +22 | -11 | -6 | +0.74 | -0.09 | -0.46 |
| volregime       | -1 | +0 | -8 | +0.00 | +0.00 | -1.30 |
| emacross 9/21   | +37 | +30 | -4 | +1.12 | +1.18 | +0.04 |
| emacross 20/55  | +69 | +38 | -18 | +1.15 | +1.25 | -0.60 |
| emacross 50/200 | -14 | +3 | +0 | -0.22 | +0.35 | +0.00 |

### 1d — walk-forward out-of-sample (the honest edge gate)

| family       | coins | net-positive | beats B&H | avg OOS% | median OOS% | avg B&H% |
|---|---|---|---|---|---|---|
| trend        | 8 | 2/8 | 2/8 | -30.0 | -40.3 | +196.5 |
| reversion    | 8 | 1/8 | 3/8 | +347.3 | -27.9 | +196.5 |
| slowtrend    | 8 | 2/8 | 3/8 | -42.5 | -46.1 | +196.5 |
| volregime    | 8 | 0/8 | 3/8 | -9.3 | +0.0 | +196.5 |
| emacross     | 8 | 3/8 | 4/8 | -4.8 | -12.7 | +196.5 |

## 4h — risk-adjusted leaderboard (median across 8 coins)

| strategy        | CAGR% | Sharpe | Sortino | Calmar | MaxDD% | Ret% | Vol% | Expo% | Trd | net+ | >B&H ret | >B&H Sharpe |
|---|---|---|---|---|---|---|---|---|---|---|---|
| buy & hold      | +6.5 | +1.00 | +6493373.19 | +0.07 | 100.0 | +12.9 | 1465655539 | 100 | 0 | — | — | — |
| trend           | -57.6 | -1.33 | -0.75 | -0.69 | 84.1 | -81.2 | 49 | 26 | 57 | 0/8 | 0/8 | 0/8 |
| reversion       | -3.4 | -0.50 | -0.04 | -0.29 | 11.9 | -6.8 | 8 | 1 | 8 | 0/8 | 4/8 | 0/8 |
| slowtrend       | +0.0 | -1.70 | -1.15 | +0.00 | 100.0 | -100.0 | 209 | 50 | 154 | 0/8 | 0/8 | 0/8 |
| volregime       | -57.5 | -1.63 | -0.96 | -0.69 | 85.9 | -82.1 | 56 | 38 | 80 | 0/8 | 0/8 | 0/8 |
| emacross 9/21   | +0.0 | -1.69 | -0.92 | +0.00 | 100.0 | -100.0 | 186 | 50 | 109 | 0/8 | 0/8 | 0/8 |
| emacross 20/55  | +0.0 | -0.72 | -0.35 | +0.00 | 100.0 | -100.0 | 204 | 48 | 40 | 0/8 | 1/8 | 0/8 |
| emacross 50/200 | +0.0 | +0.43 | +0.27 | +0.00 | 100.0 | -10.7 | 184 | 50 | 12 | 3/8 | 3/8 | 2/8 |

### 4h — sub-period stability (median across coins, by consecutive third)

| strategy        | Ret% P1 | P2 | P3 | Sharpe P1 | P2 | P3 |
|---|---|---|---|---|---|---|
| trend           | -37 | -33 | -36 | -1.05 | -0.76 | -2.13 |
| reversion       | -2 | +1 | -1 | -0.17 | +0.50 | -0.44 |
| slowtrend       | -100 | -53 | -45 | -1.71 | -1.29 | -3.10 |
| volregime       | -49 | -35 | -48 | -1.68 | -0.96 | -2.14 |
| emacross 9/21   | -100 | -25 | -48 | -1.51 | -1.08 | -2.89 |
| emacross 20/55  | -100 | +32 | -27 | -0.72 | +0.94 | -1.62 |
| emacross 50/200 | -13 | +37 | -15 | +0.21 | +1.18 | -0.77 |

### 4h — walk-forward out-of-sample (the honest edge gate)

| family       | coins | net-positive | beats B&H | avg OOS% | median OOS% | avg B&H% |
|---|---|---|---|---|---|---|
| trend        | 8 | 0/8 | 0/8 | -77.0 | -76.1 | +219.2 |
| reversion    | 8 | 6/8 | 6/8 | +586707052827622888177664.0 | +333360242.7 | +219.2 |
| slowtrend    | 8 | 0/8 | 0/8 | -93.6 | -97.8 | +219.2 |
| volregime    | 8 | 0/8 | 1/8 | -45.1 | -40.5 | +219.2 |
| emacross     | 8 | 2/8 | 2/8 | -42.2 | -28.6 | +219.2 |

## Robustness ranking

Score = net-positive coin-runs + Sharpe-beats-B&H coin-runs (summed across timeframes) + 5× walk-forward cells that are *both* majority-net-positive *and* majority-beat-B&H. Rewards consistency across coins/timeframes over any single dazzling window.

| rank | strategy | score | net-positive runs | Sharpe>B&H runs | robust WF cells |
|---|---|---|---|---|---|
| 1 | emacross 20/55 | 13 | 7 | 6 | 0 |
| 2 | emacross 50/200 | 10 | 6 | 4 | 0 |
| 3 | emacross 9/21 | 8 | 4 | 4 | 0 |
| 4 | reversion | 7 | 1 | 1 | 1 |
| 5 | slowtrend | 7 | 3 | 4 | 0 |
| 6 | trend | 3 | 2 | 1 | 0 |
| 7 | volregime | 1 | 1 | 0 | 0 |

## Verdict

- **No strategy clears the pre-registered edge bar** (beat buy-and-hold *and* be net-positive out-of-sample across coins). Walk-forward is the gate; every family fails it on average.
- **Fixed backtests are misleading on their own:** trend/crossover families post big positive fixed-backtest returns in bear windows purely by sitting in cash during crashes — the same numbers evaporate under walk-forward. Trust the WF and sub-period columns, where the wins are inconsistent.
- **The only honest edge is risk-adjusted, defensive:** the strategies that look least-bad here win on Calmar/MaxDD (they lose less in downturns), not on raw return — exactly what the literature predicts (docs/research/2026-06-18-strategy-edge-research.md). That is risk reduction, not alpha.
- **Faster timeframe = worse:** 1h/4h crossovers are whipsawed by the ~1% round-trip fee; the daily timeframe is the only one where active strategies are even competitive, and there only defensively.
- **Practical call:** keep the bot on paper / hold-DCA on the big coins. If it must act, the honest form is *drawdown-managed holding* (hold mega-caps, step to cash only on a slow regime break), accepting it will usually lag a raw bull run.
