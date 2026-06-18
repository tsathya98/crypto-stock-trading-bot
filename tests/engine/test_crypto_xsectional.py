"""Tests for app/engine/crypto_xsectional.py — cross-sectional momentum rotation."""

from app.engine import crypto_xsectional


def _candles(closes):
    """OHLCV dicts (oldest first) from a close series."""
    return [
        {"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1, "time": i}
        for i, c in enumerate(closes)
    ]


def test_rotation_holds_the_strongest_and_beats_equal_weight():
    """Rotation concentrates in the uptrending coin and beats holding the whole basket."""
    data = {
        "A": _candles([100.0 * 1.01**i for i in range(120)]),  # strong uptrend
        "B": _candles([100.0] * 120),  # flat
        "C": _candles([100.0 - 0.2 * i for i in range(120)]),  # decline
    }
    m = crypto_xsectional.backtest_rotation(
        data, lookback=20, hold_top=1, rebalance_every=10, fee_pct=0.0
    )
    assert m["beats_hold"] and m["return_pct"] > m["universe_hold_pct"]


def test_rotation_sits_in_cash_when_all_momentum_negative():
    """With every coin falling, no positive-momentum coin qualifies → stays in cash, no loss."""
    data = {name: _candles([100.0 - i for i in range(80)]) for name in ("A", "B")}
    res = crypto_xsectional.backtest_rotation(
        data, lookback=10, hold_top=1, rebalance_every=5, fee_pct=0.0
    )
    assert res["return_pct"] == 0.0 and res["rebalances"] == 0


def test_walk_forward_rotation_returns_oos_metrics():
    """Walk-forward rotation produces out-of-sample metrics + a per-window log."""
    data = {
        "A": _candles([100.0 * 1.005**i for i in range(300)]),
        "B": _candles([100.0 + (i % 20) for i in range(300)]),
        "C": _candles([120.0 - 0.05 * i for i in range(300)]),
    }
    wf = crypto_xsectional.walk_forward_rotation(data, train=120, test=40)
    assert wf["n_windows"] >= 1
    assert {"oos_return_pct", "oos_universe_hold_pct", "beats_hold", "windows"} <= wf.keys()
