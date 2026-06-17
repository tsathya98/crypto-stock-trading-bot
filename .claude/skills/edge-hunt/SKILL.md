---
name: edge-hunt
description: Rigorously test a crypto trading strategy hypothesis for real, deployable edge — walk-forward, out-of-sample, net of fees, across many coins — and log the verdict. Use when asked to find/test/improve a trading strategy, hunt for alpha, or decide whether a signal is worth real money. Enforces anti-overfitting discipline so we don't manufacture false winners.
---

# Edge Hunt

The disciplined process for searching for a **real, deployable trading edge** in this bot —
and, just as importantly, for *not fooling ourselves* while doing it. The standing record of
hypotheses tried and their verdicts is **`docs/research/edge-hunt-ledger.md`** — read it first.

## Why this skill exists

"Keep trying strategies until one backtests well" **manufactures false winners**: test enough
variants and one looks great by pure luck (data-snooping / overfitting), then loses real money.
The whole job here is to separate genuine out-of-sample edge from noise. The verdict so far: the
fixed queue is **exhausted** — six families (momentum, momentum+MACD/volume, mean-reversion,
cross-sectional rotation, low-turnover slowtrend, volatility-regime gating) all FAIL out-of-sample,
and funding-rate / alternative-data are data-blocked. Full ledger in `docs/research/edge-hunt-ledger.md`.

## The five rules (do not break)

1. **Change the input, not the formula.** Price-derived indicators (EMA/RSI/MACD/Bollinger) are a
   picked-clean space here. A new hypothesis must be a *different mechanism or data source*, not a
   parameter tweak of a dead one.
2. **Pre-register the bar before looking:** PASS requires, **out-of-sample, across ≥10 coins, net
   of fees (~0.5%/side)**, both (a) beats buy-and-hold and (b) net-positive. Write the bar down
   before running.
3. **Walk-forward is the only truth-gate.** Optimise on an in-sample train slice, score on the
   next *unseen* test slice; compound OOS. **In-sample returns are meaningless** — a +1375% train
   that tests −27% is overfit, not edge (this literally happened — rotation, ledger #4).
4. **Paper-only until something PASSES.** Real money never enters the hunt. After a PASS, the first
   live step is a ₹50 plumbing test, never the full balance.
5. **Fixed hypothesis list, then stop.** Work the queued list in the ledger. If all fail, conclude
   "no deployable edge at this scale" and stop — having lost ₹0.

State the honest odds every time: edge is low-probability, and even a real edge may be
**unharvestable at ~₹1,100 net of ~1% round-trip fees**. Knowing either is a win on paper.

## How to run one experiment

1. **Pick the next queued hypothesis** from `docs/research/edge-hunt-ledger.md` (or, for a new
   idea, confirm it's a genuinely different mechanism — rule 1).
2. **Implement it** as a tunable option in the engine, not a one-off script:
   - Signal-shaped ideas → extend `app/engine/crypto_signal.analyze_candles` (params in
     `SIGNAL_DEFAULTS`) and add a grid in `app/engine/crypto_walkforward.py`.
   - Portfolio / cross-coin ideas → follow `app/engine/crypto_xsectional.py` (its own backtest +
     `walk_forward_*`).
3. **Walk-forward it across the universe**, net of fees:
   - `uv run python scripts/run_walkforward.py --mode {trend,reversion,slowtrend,volregime} --top 10 --interval 1d --limit 400 --train 200 --test 40 [--verbose]`
   - `uv run python scripts/run_rotation.py --top 10 --interval 1d --limit 400 --verbose`
   - Sanity-check on 4h too (`--interval 4h --limit 1000 --train 300 --test 90`) for more windows.
4. **Apply the pre-registered bar.** Report OOS return vs buy-and-hold across the coins, PASS/FAIL.
   Watch the **train-vs-test gap** — a large positive train with negative test is overfitting, report it.
5. **Add a ledger row** to `docs/research/edge-hunt-ledger.md` (hypothesis, mechanism, tool, verdict,
   OOS numbers). On a PASS, do **not** deploy — escalate to a deeper purged out-of-sample test and
   tell the user; on FAIL, move to the next queued hypothesis.
6. **Add tests** for any new engine code (`tests/engine/test_*.py`), keep `uv run pytest` green, and
   **never flip `CRYPTO_DRY_RUN`** as part of the hunt.

## Optional: literature first

For a new strategy *family* (not a variant), run the `deep-research` skill on whether it has
documented out-of-sample edge in liquid crypto net of costs before building — cheaper than coding a
dead end. The standing literature verdict is in `docs/research/2026-06-17-edge-verdict.md`.
